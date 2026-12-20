"""Reading the Scenic-ZHA blueprint automations: names, zone selects and automation entities."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
import functools
import logging
from pathlib import PurePosixPath
import re
from typing import TYPE_CHECKING, Any, Final, Literal

from homeassistant.components.automation import entities_in_automation
from homeassistant.components.automation.const import (
    DATA_COMPONENT as AUTOMATION_DATA_COMPONENT,
    DOMAIN as AUTOMATION_DOMAIN,
)
from homeassistant.components.script import entities_in_script
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.entity import Entity

from .const import (
    DOMAIN,
    EVENT_ROUTINE,
    SERVICE_ACTIVATE,
    SERVICE_ACTIVATE_SCENE,
    SERVICE_FIRE_ROUTINE_EVENT,
)
from .models import ZoneConfig

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)

_ACTIVATE_ACTION: Final = f"{DOMAIN}.{SERVICE_ACTIVATE}"
_ACTIVATE_SCENE_ACTION: Final = f"{DOMAIN}.{SERVICE_ACTIVATE_SCENE}"
_FIRE_EVENT_ACTION: Final = f"{DOMAIN}.{SERVICE_FIRE_ROUTINE_EVENT}"
_ACTIONS: Final = (_ACTIVATE_ACTION, _ACTIVATE_SCENE_ACTION, _FIRE_EVENT_ACTION)
# blueprint file -> (zone variable, scene variable, default scene name)
_ROUTINE_SCENES: Final[dict[str, tuple[str, str, str]]] = {
    "evening_lights.yaml": ("zones_input", "scene_key", "Natural light"),
    "coming_home.yaml": ("zones_input", "scene_key", "Natural light"),
    "away.yaml": ("away_zones_input", "away_scene", "Natural light"),
    "bedtime.yaml": ("nightlight_zones_input", "nightlight_scene", "Nightlight"),
}
_SWITCH_KINDS: Final[dict[str, Literal["hue_dimmer", "tap_dial"]]] = {
    "dimmer_switch.yaml": "hue_dimmer",
    "tap_dial.yaml": "tap_dial",
}
_DIMMER_SLOTS: Final = 10
# The helpers the dashboard shows on a routine's page, in this order
_HELPER_DOMAINS: Final = ("input_datetime", "time", "input_number", "input_select", "input_boolean")
# Each routine blueprint's helper inputs, in the order the page shows them
_BLUEPRINT_HELPER_INPUTS: Final = {
    "wake_up.yaml": ("wake_time_helper", "auto_off_helper", "off_after_helper"),
    "evening_lights.yaml": ("sunset_minutes_helper", "fade_in_helper"),
    "bedtime.yaml": (
        "bedtime_helper",
        "use_nightlights_helper",
        "nightlight_auto_off_helper",
        "nightlight_minutes_helper",
    ),
    "coming_home.yaml": ("sunset_minutes_helper",),
    "away.yaml": ("stop_time_helper",),
}
_HELPER_ID: Final = re.compile(rf"(?:{'|'.join(_HELPER_DOMAINS)})\.[a-z0-9_]+")


@functools.cache
def _warn_automations_changed(error: str) -> None:
    """Log once per error that Home Assistant's automations changed under Scenic-ZHA."""
    _LOGGER.warning(
        "Can't read Home Assistant's automations (%s): routines show without their scenes "
        "and helpers until Scenic-ZHA is updated",
        error,
    )


def _automation_configs(hass: HomeAssistant) -> Iterator[tuple[Entity, Any, Mapping[str, Any]]]:
    """
    Yield each automation entity with its blueprint path and its config as written.

    These are internals of Home Assistant's automation integration; if they change, this logs
    and yields nothing.
    """
    if (component := hass.data.get(AUTOMATION_DATA_COMPONENT)) is None:
        return
    for entity in component.entities:
        try:
            blueprint, raw_config = entity.referenced_blueprint, entity.raw_config
        except AttributeError as err:
            _warn_automations_changed(str(err))
            return
        if isinstance(raw_config, Mapping):
            yield entity, blueprint, raw_config


def _helper_ids_in(node: object) -> Iterator[str]:
    """Yield every string in a raw config that is a helper entity id."""
    if isinstance(node, str):
        if _HELPER_ID.fullmatch(node):
            yield node
    elif isinstance(node, Mapping):
        for key, value in node.items():
            # an action name such as "input_boolean.turn_on" is not a helper, but an old-style
            # "action:" key holds the whole list of steps
            if key in ("action", "service") and isinstance(value, str):
                continue
            yield from _helper_ids_in(value)
    elif isinstance(node, Sequence) and not isinstance(node, bytes):
        for item in node:
            yield from _helper_ids_in(item)


def _config_helper_order(raw_config: object) -> list[str]:
    """Return an automation's helpers: its blueprint's helper inputs, then order of appearance."""
    inputs: Mapping[str, Any] = {}
    if isinstance(raw_config, Mapping) and isinstance(
        use := raw_config.get("use_blueprint"), Mapping
    ):
        path = use.get("path")
        raw_inputs = use.get("input")
        if isinstance(path, str) and isinstance(raw_inputs, Mapping):
            inputs = {
                k: raw_inputs.get(k)
                for k in _BLUEPRINT_HELPER_INPUTS.get(PurePosixPath(path).name, ())
            }
    first = [v for v in inputs.values() if isinstance(v, str) and _HELPER_ID.fullmatch(v)]
    return list(dict.fromkeys([*first, *_helper_ids_in(raw_config)]))


@callback
def routine_helpers(hass: HomeAssistant, entity_id: str) -> list[str]:
    """
    Return the time, number, list and toggle helpers a linked automation or script uses.

    These are the entities it references, plus, for an automation, any helper id in its
    config. A blueprint automation's config has its inputs filled in, so this finds helpers
    the blueprint only reads inside templates.

    An automation's helpers come in its own order: a Scenic-ZHA blueprint's helper inputs
    first, then the rest as they appear in its config, then any found only by reference.
    """
    ordered: list[str] = []
    if entity_id.startswith("script."):
        found = set(entities_in_script(hass, entity_id))
    else:
        found = set(entities_in_automation(hass, entity_id))
        ordered = next(
            (
                _config_helper_order(raw_config)
                for entity, _, raw_config in _automation_configs(hass)
                if entity.entity_id == entity_id
            ),
            [],
        )
        found.update(ordered)
    helpers = (e for e in found if e.partition(".")[0] in _HELPER_DOMAINS)
    rest = sorted(helpers, key=lambda e: (_HELPER_DOMAINS.index(e.partition(".")[0]), e))
    return list(dict.fromkeys([*ordered, *rest]))


def _config_references_scenic_zha(node: object) -> bool:
    """Return whether a raw automation config references Scenic-ZHA events or activation."""
    if isinstance(node, Mapping):
        if (
            node.get("event") == EVENT_ROUTINE
            or node.get("action") in _ACTIONS
            or node.get("service") in _ACTIONS
        ):
            return True
        return any(_config_references_scenic_zha(value) for value in node.values())
    if isinstance(node, Sequence) and not isinstance(node, str | bytes):
        return any(_config_references_scenic_zha(item) for item in node)
    return False


def _extract_zone_selects(variables: Mapping[str, Any], zone_vars: tuple[str, ...]) -> list[str]:
    """Normalize configured zone select entity IDs from automation blueprint variables."""
    selects: list[str] = []
    for var_name in zone_vars:
        value = variables.get(var_name)
        if isinstance(value, str):
            stripped = value.strip()
            if stripped:
                selects.append(stripped)
        elif isinstance(value, Sequence) and not isinstance(value, str | bytes):
            selects.extend(
                stripped for item in value if isinstance(item, str) and (stripped := item.strip())
            )
    return list(dict.fromkeys(selects))


def _lookup_display_name(
    hass: HomeAssistant,
    entity_id: str,
    *,
    include_device: bool = False,
) -> str | None:
    """Resolve a display name from state friendly_name, entity registry, or device registry."""
    if (state := hass.states.get(entity_id)) is not None:
        friendly = state.attributes.get("friendly_name")
        if isinstance(friendly, str) and friendly:
            return friendly
    entry = er.async_get(hass).async_get(entity_id)
    if entry is None:
        return None
    if entry.name or entry.original_name:
        return entry.name or entry.original_name
    if (
        include_device
        and entry.device_id
        and (device := dr.async_get(hass).async_get(entry.device_id)) is not None
    ):
        return device.name_by_user or device.name or None
    return None


@callback
def display_name(hass: HomeAssistant, entity_id: str, *, include_device: bool = False) -> str:
    """Return a human-readable display name for `entity_id`, falling back to the entity id."""
    return _lookup_display_name(hass, entity_id, include_device=include_device) or entity_id


def _blueprint_automations(hass: HomeAssistant) -> Iterator[tuple[str, str, Mapping[str, Any]]]:
    """Yield `(entity_id, blueprint file, raw config)` for each enabled Scenic-ZHA automation."""
    entities = er.async_get(hass)
    for entity, blueprint, raw_config in _automation_configs(hass):
        if not isinstance(blueprint, str):
            continue
        name = PurePosixPath(blueprint).name
        if (
            (name in _ROUTINE_SCENES or name in _SWITCH_KINDS)
            and (blueprint.startswith(f"{DOMAIN}/") or _config_references_scenic_zha(raw_config))
            and (entity_id := _resolve_automation_entity_id(entity, entities)) is not None
        ):
            yield entity_id, name, raw_config


def _resolve_automation_entity_id(entity: object, entities: er.EntityRegistry) -> str | None:
    """Resolve current entity ID for an automation, returning None if removed or disabled."""
    unique_id = getattr(entity, "unique_id", None)
    if isinstance(unique_id, str) and unique_id:
        current_id = entities.async_get_entity_id(AUTOMATION_DOMAIN, AUTOMATION_DOMAIN, unique_id)
        if current_id is None:
            return None
        entry = entities.async_get(current_id)
        if entry is not None and entry.disabled_by is not None:
            return None
        return current_id
    entity_id = getattr(entity, "entity_id", None)
    if not isinstance(entity_id, str) or not entity_id:
        return None
    entry = entities.async_get(entity_id)
    if entry is not None and entry.disabled_by is not None:
        return None
    return entity_id


def _select_to_zone_map(
    entities: er.EntityRegistry, manager: ScenicZhaManager
) -> dict[str, ZoneConfig]:
    """Map each zone's current select entity ID to its `ZoneConfig`."""
    mapping: dict[str, ZoneConfig] = {}
    for zone in manager.zones.values():
        if (
            select_id := entities.async_get_entity_id("select", DOMAIN, zone.unique_id)
        ) is not None:
            mapping[select_id] = zone
    return mapping


@dataclass(frozen=True, slots=True)
class Switch:
    """A Hue Dimmer or Tap Dial automation and the scenes its buttons start."""

    entity_id: str
    name: str
    kind: Literal["hue_dimmer", "tap_dial"]
    zone_ids: tuple[str, ...]
    # (zone_id, key) per press or button; None where unset or not found
    scenes: tuple[tuple[str, str] | None, ...]
    # False for a dimmer without a list: it cycles the room's scenes and so uses none in particular
    explicit: bool = True


def _dimmer_scenes(
    manager: ScenicZhaManager, zone: ZoneConfig, variables: Mapping[str, Any]
) -> tuple[tuple[tuple[str, str] | None, ...], bool]:
    """Return a dimmer's scenes and whether they come from an explicit list."""
    names: list[str] = []
    for slot in range(1, _DIMMER_SLOTS + 1):
        value = variables.get(f"scene_{slot}")
        if not isinstance(value, str) or not (stripped := value.strip()):
            break
        names.append(stripped)
    if not names:
        return tuple(
            (zone.zone_id, scene.key) for scene in manager.zone_ordered_scenes(zone)
        ), False
    return (
        tuple(
            (zone.zone_id, key) if (key := manager.resolve_scene_key(zone, name)) else None
            for name in names
        ),
        True,
    )


def collect_switches(hass: HomeAssistant, manager: ScenicZhaManager) -> list[Switch]:
    """Return the Hue Dimmer and Tap Dial automations that control one of our rooms."""
    entities = er.async_get(hass)
    select_to_zone = _select_to_zone_map(entities, manager)
    switches: list[Switch] = []
    for entity_id, blueprint, raw_config in _blueprint_automations(hass):
        if (kind := _SWITCH_KINDS.get(blueprint)) is None:
            continue
        name = display_name(hass, entity_id)
        if kind == "hue_dimmer":
            variables = raw_config.get("variables")
            if (
                not isinstance(variables, Mapping)
                or (zone := select_to_zone.get(str(variables.get("scene_select", "")).strip()))
                is None
            ):
                continue
            scenes, explicit = _dimmer_scenes(manager, zone, variables)
            switches.append(Switch(entity_id, name, kind, (zone.zone_id,), scenes, explicit))
            continue
        buttons: dict[str, tuple[str, str] | None] = {}
        for trigger in raw_config.get("triggers") or ():
            if not isinstance(trigger, Mapping):
                continue
            button, variables = trigger.get("id"), trigger.get("variables")
            if isinstance(button, str) and button.startswith("button_") and button not in buttons:
                scene = variables.get("scene") if isinstance(variables, Mapping) else None
                buttons[button] = _scene_of_entity(entities, manager, scene)
        zone_ids = tuple(dict.fromkeys(ref[0] for ref in buttons.values() if ref is not None))
        switches.append(Switch(entity_id, name, kind, zone_ids, tuple(buttons.values())))
    return switches


def _scene_of_entity(
    entities: er.EntityRegistry, manager: ScenicZhaManager, scene_entity_id: object
) -> tuple[str, str] | None:
    """Map one of our scene entities back to `(zone_id, key)`."""
    if (
        not isinstance(scene_entity_id, str)
        or (entry := entities.async_get(scene_entity_id)) is None
        or entry.platform != DOMAIN
    ):
        return None
    for zone in manager.zones.values():
        if entry.unique_id.startswith(prefix := f"{zone.unique_id}_"):
            return zone.zone_id, entry.unique_id[len(prefix) :]
    return None


def scene_users(
    hass: HomeAssistant, manager: ScenicZhaManager, key: str, *, zone_id: str | None = None
) -> list[str]:
    """
    Return the names of the automations that use scene `key`.

    With `zone_id` only switches that start it in that room count. Without, switches in any room
    and the routines whose scene resolves to it do.
    """
    users = [
        switch.name
        for switch in collect_switches(hass, manager)
        if switch.explicit
        and any(
            ref is not None and ref[1] == key and zone_id in (None, ref[0]) for ref in switch.scenes
        )
    ]
    if zone_id is not None:
        return users
    select_to_zone = _select_to_zone_map(er.async_get(hass), manager)
    for entity_id, blueprint, raw_config in _blueprint_automations(hass):
        if (spec := _ROUTINE_SCENES.get(blueprint)) is None:
            continue
        variables = raw_config.get("variables")
        if not isinstance(variables, Mapping):
            continue
        zone_var, scene_var, default = spec
        scene = variables.get(scene_var, default)
        zones: list[ZoneConfig | None] = [
            zone
            for select_id in _extract_zone_selects(variables, (zone_var,))
            if (zone := select_to_zone.get(select_id)) is not None
        ]
        if isinstance(scene, str) and scene.strip():
            for zone in zones or [None]:
                if manager.resolve_scene_key(zone, scene) == key:
                    users.append(display_name(hass, entity_id))
                    break
    return users
