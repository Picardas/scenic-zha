"""Reading the Scenic-ZHA blueprint automations: names, zone selects and automation entities."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass
import functools
import logging
from pathlib import PurePosixPath
import re
from typing import TYPE_CHECKING, Any, Final, Literal

from homeassistant.components.automation import devices_in_automation, entities_in_automation
from homeassistant.components.automation.const import (
    DATA_COMPONENT as AUTOMATION_DATA_COMPONENT,
    DOMAIN as AUTOMATION_DOMAIN,
)
from homeassistant.components.script import devices_in_script, entities_in_script
from homeassistant.components.script.const import DOMAIN as SCRIPT_DOMAIN
from homeassistant.const import ATTR_RESTORED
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
    "coming_home.yaml": ("sunset_minutes_helper", "fade_in_helper", "late_start_helper"),
    "away.yaml": ("stop_time_helper",),
}
_HELPER_DOMAIN_PATTERN: Final = "|".join(_HELPER_DOMAINS)
_HELPER_ID: Final = re.compile(rf"(?:{_HELPER_DOMAIN_PATTERN})\.[a-z0-9_]+")
_TEMPLATE_HELPER_ID: Final = re.compile(
    rf"""(?P<q>['"])(?P<quoted>(?:{_HELPER_DOMAIN_PATTERN})\.[a-z0-9_]+)(?P=q)"""
    rf"""|(?<![a-z0-9_.])states\.(?P<attr>(?:{_HELPER_DOMAIN_PATTERN})\.[a-z0-9_]+)(?![a-z0-9_])"""
)
_ZONE_REF_ENTITY_ID: Final = re.compile(r"(?<![a-z0-9_.])(?:light|scene|select|switch)\.[a-z0-9_]+")


@functools.lru_cache(maxsize=8)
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
            continue
        if isinstance(raw_config, Mapping):
            yield entity, blueprint, raw_config


def _script_raw_config(hass: HomeAssistant, entity_id: str) -> Mapping[str, Any] | None:
    """Return a script entity's raw config when available."""
    if (component := hass.data.get(SCRIPT_DOMAIN)) is None:
        return None
    if (entity := component.get_entity(entity_id)) is None:
        return None
    try:
        raw_config = entity.raw_config
    except AttributeError as err:
        _warn_automations_changed(str(err))
        return None
    return raw_config if isinstance(raw_config, Mapping) else None


def _helper_ids_in(node: object) -> Iterator[str]:
    """Yield every helper entity id found directly or inside a template in a raw config."""
    if isinstance(node, str):
        if _HELPER_ID.fullmatch(node):
            yield node
        elif ("{{" in node or "{%" in node) and "." in node:
            for match in _TEMPLATE_HELPER_ID.finditer(node):
                yield match.group("quoted") or match.group("attr")
    elif isinstance(node, Mapping):
        for key, value in node.items():
            # an action name such as "input_boolean.turn_on" is not a helper, but an old-style
            # "action:" key holds the whole list of steps
            if key in ("action", "service", "alias", "description") and isinstance(value, str):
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


def _routine_helpers_from_config(
    hass: HomeAssistant, entity_id: str, raw_config: Mapping[str, Any] | None
) -> list[str]:
    """Return an automation or script's helpers given its already-resolved raw config, if any."""
    found = set(
        entities_in_script(hass, entity_id)
        if entity_id.startswith("script.")
        else entities_in_automation(hass, entity_id)
    )
    ordered = _config_helper_order(raw_config) if raw_config is not None else []
    found.update(ordered)
    helpers = (e for e in found if e.partition(".")[0] in _HELPER_DOMAINS)
    rest = sorted(helpers, key=lambda e: (_HELPER_DOMAINS.index(e.partition(".")[0]), e))
    return list(dict.fromkeys([*ordered, *rest]))


def _collect_str_refs(
    text: str,
    lookup: _RoomLookup,
    entities: er.EntityRegistry,
    hass: HomeAssistant,
    *,
    ref_entities: set[str],
    ref_devices: set[str],
) -> None:
    """Record known zone/lamp/device ids and existing light/scene ids from a string."""
    if text in lookup.known_entities:
        ref_entities.add(text)
        return
    if text in lookup.known_devices:
        ref_devices.add(text)
        return
    if text.startswith(("light.", "scene.")) and (
        entities.async_get(text) is not None or hass.states.get(text) is not None
    ):
        ref_entities.add(text)
        return
    if "." in text and any(p in text for p in ("light.", "scene.", "select.", "switch.")):
        for match in _ZONE_REF_ENTITY_ID.findall(text):
            if match in lookup.known_entities or (
                match.startswith(("light.", "scene."))
                and (entities.async_get(match) is not None or hass.states.get(match) is not None)
            ):
                ref_entities.add(match)


def _collect_config_refs(
    node: object,
    lookup: _RoomLookup,
    entities: er.EntityRegistry,
    hass: HomeAssistant,
    *,
    ref_entities: set[str],
    ref_devices: set[str],
) -> None:
    """Collect entity and device references from an automation's raw config."""
    if isinstance(node, str):
        _collect_str_refs(
            node, lookup, entities, hass, ref_entities=ref_entities, ref_devices=ref_devices
        )
    elif isinstance(node, Mapping):
        for key, value in node.items():
            if key in ("action", "service", "alias", "description") and isinstance(value, str):
                continue
            _collect_config_refs(
                value, lookup, entities, hass, ref_entities=ref_entities, ref_devices=ref_devices
            )
    elif isinstance(node, Sequence) and not isinstance(node, bytes):
        for item in node:
            _collect_config_refs(
                item, lookup, entities, hass, ref_entities=ref_entities, ref_devices=ref_devices
            )


@callback
def routine_helpers(hass: HomeAssistant, entity_id: str) -> list[str]:
    """
    Return the time, number, list and toggle helpers an automation or script uses.

    These are the entities it references, plus any helper id in its raw config (including inside
    templates). A blueprint automation's config has its inputs filled in, so this finds helpers
    the blueprint only reads inside templates.

    Helpers come in the routine's own order: a Scenic-ZHA blueprint's helper inputs first, then
    the rest as they appear in its raw config, then any found only by reference.
    """
    if entity_id.startswith("script."):
        return _routine_helpers_from_config(hass, entity_id, _script_raw_config(hass, entity_id))
    raw_config = next(
        (raw for entity, _, raw in _automation_configs(hass) if entity.entity_id == entity_id),
        None,
    )
    return _routine_helpers_from_config(hass, entity_id, raw_config)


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
    seen: set[str] = set()
    for slot in range(1, _DIMMER_SLOTS + 1):
        value = variables.get(f"scene_{slot}")
        if not isinstance(value, str) or not (stripped := value.strip()):
            break
        folded = stripped.casefold()
        if folded not in seen:
            seen.add(folded)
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
        if not zone_ids:
            continue
        switches.append(Switch(entity_id, name, kind, zone_ids, tuple(buttons.values())))
    return switches


def _scene_of_entity(
    entities: er.EntityRegistry, manager: ScenicZhaManager, scene_entity_id: object
) -> tuple[str, str] | None:
    """Map one of our scene entities back to `(zone_id, key)`."""
    if (
        not isinstance(scene_entity_id, str)
        or (entry := entities.async_get(scene_entity_id)) is None
        or entry.domain != "scene"
        or entry.platform != DOMAIN
    ):
        return None
    for zone in manager.zones.values():
        if entry.unique_id.startswith(prefix := f"{zone.unique_id}_"):
            return zone.zone_id, entry.unique_id[len(prefix) :]
    return None


@dataclass(frozen=True, slots=True)
class RoomTarget:
    """Resolved room metadata used to match light-group, bulb, and area automations."""

    zone_id: str
    is_group: bool
    umbrella: bool
    area_id: str | None
    entity_ids: tuple[str, ...]
    lamp_entity_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OverviewAutomation:
    """A labelled automation or script routed to the Overview Automations section."""

    entity_id: str
    helpers: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RoomAutomation:
    """A labelled automation or script matched to room(s) or one individual lamp."""

    entity_id: str
    zone_ids: tuple[str, ...]
    light_entity_ids: tuple[str, ...]
    helpers: tuple[str, ...]


def _entry_area_id(entry: er.RegistryEntry | None, devices: dr.DeviceRegistry) -> str | None:
    """Return an entity's effective HA area id, falling back to its device's area."""
    if entry is None:
        return None
    if entry.area_id is not None:
        return entry.area_id
    if entry.device_id is not None and (device := devices.async_get(entry.device_id)) is not None:
        return device.area_id
    return None


@dataclass(frozen=True, slots=True)
class _RoomLookup:
    non_umbrella_ids: set[str]
    single_light_zone_ids: set[str]
    area_to_zones: dict[str, list[str]]
    entity_to_zones: dict[str, set[str]]
    device_to_zones: dict[str, set[str]]
    zone_entities: dict[str, set[str]]
    zone_allowed_lights: dict[str, set[str]]
    lamp_to_zones: dict[str, set[str]]
    lamp_to_single_zones: dict[str, set[str]]
    all_lamp_ids: set[str]
    device_to_all_lights: dict[str, set[str]]
    known_entities: set[str]
    known_devices: set[str]


def _build_room_lookup(targets: Sequence[RoomTarget], entities: er.EntityRegistry) -> _RoomLookup:
    """Build zone-entity, area, single-light, and device-to-light lookup tables for `targets`."""
    non_umbrella_ids = {t.zone_id for t in targets if not t.umbrella}
    single_light_zone_ids = {
        t.zone_id
        for t in targets
        if not t.umbrella and (not t.is_group or len(t.lamp_entity_ids) == 1)
    }
    group_areas = {
        t.area_id for t in targets if not t.umbrella and t.is_group and t.area_id is not None
    }
    area_to_zones: dict[str, list[str]] = {}
    entity_to_zones: dict[str, set[str]] = {}
    device_to_zones: dict[str, set[str]] = {}
    zone_entities: dict[str, set[str]] = {}
    zone_allowed_lights: dict[str, set[str]] = {}
    lamp_to_zones: dict[str, set[str]] = {}
    lamp_to_single_zones: dict[str, set[str]] = {}

    for target in targets:
        zone_entities[target.zone_id] = set(target.entity_ids)
        zone_allowed_lights[target.zone_id] = {
            eid for eid in target.entity_ids if eid.startswith("light.")
        } | set(target.lamp_entity_ids)
        for eid in target.entity_ids:
            entity_to_zones.setdefault(eid, set()).add(target.zone_id)
            if (entry := entities.async_get(eid)) is not None and entry.device_id is not None:
                device_to_zones.setdefault(entry.device_id, set()).add(target.zone_id)
        if not target.umbrella:
            if target.area_id is not None and (
                target.is_group or target.area_id not in group_areas
            ):
                area_to_zones.setdefault(target.area_id, []).append(target.zone_id)
            for lamp_id in target.lamp_entity_ids:
                lamp_to_zones.setdefault(lamp_id, set()).add(target.zone_id)
                if target.zone_id in single_light_zone_ids:
                    lamp_to_single_zones.setdefault(lamp_id, set()).add(target.zone_id)

    all_lamp_ids = {lamp_id for target in targets for lamp_id in target.lamp_entity_ids}
    device_to_all_lights: dict[str, set[str]] = {}
    for entry in entities.entities.values():
        if entry.domain == "light" and entry.device_id is not None:
            device_to_all_lights.setdefault(entry.device_id, set()).add(entry.entity_id)

    return _RoomLookup(
        non_umbrella_ids=non_umbrella_ids,
        single_light_zone_ids=single_light_zone_ids,
        area_to_zones=area_to_zones,
        entity_to_zones=entity_to_zones,
        device_to_zones=device_to_zones,
        zone_entities=zone_entities,
        zone_allowed_lights=zone_allowed_lights,
        lamp_to_zones=lamp_to_zones,
        lamp_to_single_zones=lamp_to_single_zones,
        all_lamp_ids=all_lamp_ids,
        device_to_all_lights=device_to_all_lights,
        known_entities=set(entity_to_zones) | all_lamp_ids,
        known_devices=set(device_to_zones) | set(device_to_all_lights),
    )


def _labelled_candidates(
    hass: HomeAssistant, entities: er.EntityRegistry, label_id: str
) -> tuple[list[er.RegistryEntry], dict[str, Mapping[str, Any]]]:
    """Collect enabled automation/script entries with `label_id` and automation raw configs."""
    raw_configs: dict[str, Mapping[str, Any]] = {}
    for entity, _, raw_config in _automation_configs(hass):
        if (entity_id := _resolve_automation_entity_id(entity, entities)) is not None:
            raw_configs[entity_id] = raw_config
    entries = [
        entry
        for entry in entities.entities.values()
        if entry.domain in ("automation", "script")
        and entry.disabled_by is None
        and label_id in entry.labels
    ]
    return entries, raw_configs


def _automation_refs(
    hass: HomeAssistant,
    entity_id: str,
    raw_config: Mapping[str, Any] | None,
    lookup: _RoomLookup,
    entities: er.EntityRegistry,
) -> tuple[set[str], set[str], set[str], set[str]]:
    """Return `(direct_zones, matched_lamps, ref_lights, ref_scenes)` for a routine."""
    if entity_id.startswith("script."):
        ref_entities = set(entities_in_script(hass, entity_id))
        ref_devices = set(devices_in_script(hass, entity_id))
    else:
        ref_entities = set(entities_in_automation(hass, entity_id))
        ref_devices = set(devices_in_automation(hass, entity_id))
    if raw_config is not None:
        _collect_config_refs(
            raw_config,
            lookup,
            entities,
            hass,
            ref_entities=ref_entities,
            ref_devices=ref_devices,
        )
    direct_zones: set[str] = set()
    for eid in ref_entities:
        direct_zones.update(lookup.entity_to_zones.get(eid, ()))
    for device_id in ref_devices:
        direct_zones.update(lookup.device_to_zones.get(device_id, ()))
    ref_lights = {eid for eid in ref_entities if eid.startswith("light.")}
    for device_id in ref_devices:
        ref_lights.update(lookup.device_to_all_lights.get(device_id, ()))
    matched_lamps = ref_lights & lookup.all_lamp_ids
    for lamp_id in matched_lamps:
        direct_zones.update(lookup.lamp_to_single_zones.get(lamp_id, ()))
    ref_scenes = {eid for eid in ref_entities if eid.startswith("scene.")}
    return direct_zones, matched_lamps, ref_lights, ref_scenes


def _match_room_automation(
    direct_zones: set[str],
    matched_lamps: set[str],
    ref_lights: set[str],
    ref_scenes: set[str],
    lookup: _RoomLookup,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Match an automation or script to at most one non-umbrella zone or one member lamp."""
    if direct_zones:
        if len(direct_zones) == 1:
            (zone_id,) = direct_zones
            if (
                zone_id in lookup.non_umbrella_ids
                and ref_lights <= lookup.zone_allowed_lights[zone_id]
                and ref_scenes <= lookup.zone_entities[zone_id]
            ):
                single_lamp = (
                    tuple(sorted(matched_lamps))
                    if len(matched_lamps) == 1 and zone_id in lookup.single_light_zone_ids
                    else ()
                )
                return (zone_id,), single_lamp
        return (), ()
    if matched_lamps and not (ref_lights - matched_lamps) and not ref_scenes:
        if len(matched_lamps) == 1:
            (lamp_id,) = matched_lamps
            return (), (lamp_id,)
        common_zones = set.intersection(
            *(lookup.lamp_to_zones.get(lamp_id, set()) for lamp_id in matched_lamps)
        )
        if len(common_zones) == 1:
            (zone_id,) = common_zones
            return (zone_id,), ()
    return (), ()


@callback
def collect_dashboard_automations(
    hass: HomeAssistant,
    targets: Sequence[RoomTarget],
    *,
    label_id: str | None,
    excluded_entity_ids: AbstractSet[str] = frozenset(),
) -> tuple[list[OverviewAutomation], list[RoomAutomation]]:
    """Route enabled, non-restored routines with `label_id` to Overview or Room/Light views."""
    if not label_id:
        return [], []
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    lookup = _build_room_lookup(targets, entities)
    candidates, raw_configs = _labelled_candidates(hass, entities, label_id)

    overview: list[OverviewAutomation] = []
    rooms: list[RoomAutomation] = []
    for entry in candidates:
        entity_id = entry.entity_id
        if entity_id in excluded_entity_ids:
            continue
        state = hass.states.get(entity_id)
        if state is not None and state.attributes.get(ATTR_RESTORED) is True:
            continue
        raw_config = (
            _script_raw_config(hass, entity_id)
            if entry.domain == "script"
            else raw_configs.get(entity_id)
        )
        helpers = tuple(_routine_helpers_from_config(hass, entity_id, raw_config))
        direct_zones, matched_lamps, ref_lights, ref_scenes = _automation_refs(
            hass, entity_id, raw_config, lookup, entities
        )
        zone_ids, light_entity_ids = _match_room_automation(
            direct_zones, matched_lamps, ref_lights, ref_scenes, lookup
        )
        if zone_ids or light_entity_ids:
            rooms.append(RoomAutomation(entity_id, zone_ids, light_entity_ids, helpers))
            continue
        if not direct_zones and not matched_lamps and not ref_lights and not ref_scenes:
            area_id = _entry_area_id(entry, devices)
            if area_id is not None and (area_zones := lookup.area_to_zones.get(area_id)):
                rooms.append(RoomAutomation(entity_id, tuple(area_zones), (), helpers))
                continue
        overview.append(OverviewAutomation(entity_id, helpers))

    def sort_key(item: OverviewAutomation | RoomAutomation) -> tuple[str, str]:
        return display_name(hass, item.entity_id).casefold(), item.entity_id

    return sorted(overview, key=sort_key), sorted(rooms, key=sort_key)


def _routine_scene_names(blueprint: str, variables: Mapping[str, Any]) -> list[str]:
    """Return the scene names a routine blueprint automation uses."""
    zone_var, scene_var, default = _ROUTINE_SCENES[blueprint]
    del zone_var
    names: list[Any] = [variables.get(scene_var, default)]
    if blueprint == "coming_home.yaml" and variables.get("late_night_mode") == "scene":
        names.append(variables.get("late_scene_key", "Dimmed"))
    return [name for name in names if isinstance(name, str) and name.strip()]


def _iter_routine_scenes(
    hass: HomeAssistant, manager: ScenicZhaManager
) -> Iterator[tuple[str, list[ZoneConfig], list[str]]]:
    """Yield `(display_name, target_zones, scene_names)` for each routine automation."""
    select_to_zone = _select_to_zone_map(er.async_get(hass), manager)
    for entity_id, blueprint, raw_config in _blueprint_automations(hass):
        if (spec := _ROUTINE_SCENES.get(blueprint)) is None:
            continue
        variables = raw_config.get("variables")
        if not isinstance(variables, Mapping):
            continue
        zones = [
            zone
            for select_id in _extract_zone_selects(variables, (spec[0],))
            if (zone := select_to_zone.get(select_id)) is not None
        ]
        if zones and (scene_names := _routine_scene_names(blueprint, variables)):
            yield display_name(hass, entity_id), zones, scene_names


def _routine_matches_key(
    manager: ScenicZhaManager,
    key: str,
    zones: list[ZoneConfig],
    scene_names: list[str],
    *,
    zone_id: str | None,
    custom_name_only: bool,
) -> bool:
    """Return whether a routine's scene names match `key` for the given zone filter."""
    if not zones:
        return False
    if zone_id is None:
        return any(
            manager.resolve_scene_key(zone, scene) == key for scene in scene_names for zone in zones
        )
    if not any(zone.zone_id == zone_id for zone in zones):
        return False
    target_zone = manager.zones.get(zone_id)
    if custom_name_only:
        return target_zone is not None and any(
            manager.resolve_scene_key(target_zone, scene) == key
            and manager.resolve_scene_key(None, scene) != key
            for scene in scene_names
        )
    return any(manager.resolve_scene_key(target_zone, scene) == key for scene in scene_names)


def scene_users(
    hass: HomeAssistant,
    manager: ScenicZhaManager,
    key: str,
    *,
    zone_id: str | None = None,
    check_routines: bool = False,
    custom_name_only: bool = False,
    for_rename: bool = False,
) -> list[str]:
    """
    Return the names of the automations that use scene `key`.

    With `zone_id` only switches that start it in that room count unless `check_routines` is
    set, in which case routines targeting that room (or all rooms when untargeted) are also
    checked. When `custom_name_only` is set alongside `check_routines`, only routines that
    resolve to `key` on `zone_id` solely via that room's custom name match. When `for_rename`
    is set, Tap Dial switches are skipped because they bind scene entities by entity ID.
    """
    users = [
        switch.name
        for switch in collect_switches(hass, manager)
        if switch.explicit
        and not (for_rename and switch.kind == "tap_dial")
        and any(
            ref is not None and ref[1] == key and zone_id in (None, ref[0]) for ref in switch.scenes
        )
    ]
    if zone_id is not None and not check_routines:
        return users
    for name, zones, scene_names in _iter_routine_scenes(hass, manager):
        if _routine_matches_key(
            manager,
            key,
            zones,
            scene_names,
            zone_id=zone_id,
            custom_name_only=custom_name_only,
        ):
            users.append(name)
    return users
