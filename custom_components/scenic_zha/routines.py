"""Reading Scenic-ZHA blueprint automations, remote switches, dashboard routines and helpers."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass
from datetime import time, timedelta
import functools
import logging
import math
from pathlib import PurePosixPath
import re
from typing import TYPE_CHECKING, Any, Final, Literal

from homeassistant.components.automation import (
    areas_in_automation,
    devices_in_automation,
    entities_in_automation,
)
from homeassistant.components.automation.const import (
    DATA_COMPONENT as AUTOMATION_DATA_COMPONENT,
    DOMAIN as AUTOMATION_DOMAIN,
)
from homeassistant.components.script import (
    areas_in_script,
    devices_in_script,
    entities_in_script,
)
from homeassistant.components.script.const import DOMAIN as SCRIPT_DOMAIN
from homeassistant.const import ATTR_RESTORED
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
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
from .zigbee import entity_area_id

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)

_ACTIVATE_ACTION: Final = f"{DOMAIN}.{SERVICE_ACTIVATE}"
_ACTIVATE_SCENE_ACTION: Final = f"{DOMAIN}.{SERVICE_ACTIVATE_SCENE}"
_FIRE_EVENT_ACTION: Final = f"{DOMAIN}.{SERVICE_FIRE_ROUTINE_EVENT}"
_ACTIONS: Final = (_ACTIVATE_ACTION, _ACTIVATE_SCENE_ACTION, _FIRE_EVENT_ACTION)
# blueprint file -> (zone variable, scene variable, default scene name);
# coming_home also checks late_scene_key.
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
_ZONE_REF_DOMAINS: Final = "light|scene|select|switch"
_TEMPLATE_ZONE_REF_ID: Final = re.compile(
    rf"""(?P<q>['"])(?P<quoted>(?:{_ZONE_REF_DOMAINS})\.[a-z0-9_]+)(?P=q)"""
    rf"""|(?<![a-z0-9_.])states\.(?P<attr>(?:{_ZONE_REF_DOMAINS})\.[a-z0-9_]+)(?![a-z0-9_])"""
)
_MIN_UMBRELLA_MATCHES: Final = 2
_MIN_UMBRELLA_LAMPS: Final = 2
_ROUTINE_BLUEPRINTS: Final[frozenset[str]] = frozenset(
    {
        "wake_up.yaml",
        "evening_lights.yaml",
        "coming_home.yaml",
        "bedtime.yaml",
        "leaving_home.yaml",
        "away.yaml",
    }
)
_WEEKDAY_ORDER: Final[tuple[str, ...]] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_WEEKDAY_SET: Final[frozenset[str]] = frozenset(_WEEKDAY_ORDER)
_DEFAULT_SORT_TIER: Final[dict[str, int]] = {
    "wake_up": 0,
    "evening_lights": 1,
    "bedtime": 2,
    "schedule": 3,
    "coming_home": 4,
    "leaving_home": 5,
    "away": 6,
}
_TIME_STR_RE: Final = re.compile(r"(?:^|[\sT])(\d{1,2}):(\d{2})(?::\d{2})?(?:\.\d+)?$")
_DURATION_STR_RE: Final = re.compile(r"^([+-]?)(\d+):(\d{2})(?::(\d{2}))?$")
_MAX_HOUR = 23
_MAX_MINUTE = 59
_MAX_SCHEDULE_TRIGGERS = 2
_MIN_ALL_LIGHTS_ZONES = 2
_MIN_EXTRA_TARGETS = 2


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


def _iter_config_strings(node: object) -> Iterator[str]:
    """Yield non-metadata string values from a nested automation or script config."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, Mapping):
        for key, value in node.items():
            # an action name such as "input_boolean.turn_on" is not a reference, but an
            # old-style "action:" key holds the whole list of steps
            if key in ("action", "service", "alias", "description") and isinstance(value, str):
                continue
            yield from _iter_config_strings(value)
    elif isinstance(node, Sequence) and not isinstance(node, bytes):
        for item in node:
            yield from _iter_config_strings(item)


def _helper_ids_in(node: object) -> Iterator[str]:
    """Yield every helper entity id found directly or inside a template in a raw config."""
    for text in _iter_config_strings(node):
        if _HELPER_ID.fullmatch(text):
            yield text
        elif ("{{" in text or "{%" in text) and "." in text:
            for match in _TEMPLATE_HELPER_ID.finditer(text):
                yield match.group("quoted") or match.group("attr")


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
        entity_id: object = entities.async_get_entity_id(
            AUTOMATION_DOMAIN, AUTOMATION_DOMAIN, unique_id
        )
    else:
        entity_id = getattr(entity, "entity_id", None)
    if not isinstance(entity_id, str) or not entity_id:
        return None
    entry = entities.async_get(entity_id)
    return None if entry is not None and entry.disabled_by is not None else entity_id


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
    # Deduplicated light/switch entity IDs turned off by each Tap Dial button
    button_off: tuple[tuple[str, ...], ...] = ()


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


def _normalize_entity_ids(value: object) -> tuple[str, ...]:
    """Return deduplicated non-empty stripped entity IDs from a string or sequence."""
    if isinstance(value, str):
        stripped = value.strip()
        return (stripped,) if stripped else ()
    if isinstance(value, Sequence) and not isinstance(value, bytes):
        return tuple(
            dict.fromkeys(
                stripped for item in value if isinstance(item, str) and (stripped := item.strip())
            )
        )
    return ()


def _zone_owned_entities(
    manager: ScenicZhaManager, zone: ZoneConfig
) -> tuple[str | None, set[str], set[str], set[str]]:
    """Return `(light_id, lamp_ids, lamp_ieees, plug_ids)` for a zone safely."""
    light_id = manager.zone_light_entity_id(zone)
    try:
        lamps = manager.zone_lamps(zone, include_unavailable=True)
    except HomeAssistantError:
        lamps = []
    try:
        plugs = manager.zone_plugs(zone)
    except HomeAssistantError:
        plugs = []
    return (
        light_id,
        {lamp.entity_id for lamp in lamps},
        {lamp.ieee for lamp in lamps},
        set(plugs),
    )


def _umbrella_zone_ids(
    zones: Sequence[ZoneConfig], ieees_by_zone: Mapping[str, AbstractSet[str]]
) -> set[str]:
    """Return group zone IDs whose lamps strictly contain another zone's lamps."""
    return {
        zone.zone_id
        for zone in zones
        if zone.group_id is not None
        and len(own := ieees_by_zone[zone.zone_id]) >= _MIN_UMBRELLA_LAMPS
        and any((other := ieees_by_zone[o.zone_id]) and other < own for o in zones)
    }


def _off_entity_zones(manager: ScenicZhaManager, off_ids: Iterable[str]) -> tuple[str, ...]:
    """Resolve zone IDs owning any of `off_ids` (non-umbrella rooms take precedence)."""
    wanted = set(off_ids)
    if not wanted:
        return ()
    zones = tuple(manager.zones.values())
    info = {zone.zone_id: _zone_owned_entities(manager, zone) for zone in zones}
    umbrellas = _umbrella_zone_ids(zones, {zid: data[2] for zid, data in info.items()})
    matched: list[str] = []
    non_umbrella_entities: set[str] = set()
    for zone_id, (light_id, lamps, _ieees, plugs) in info.items():
        if zone_id in umbrellas:
            continue
        owned = lamps | plugs
        if light_id is not None:
            owned.add(light_id)
        non_umbrella_entities.update(owned)
        if wanted & owned:
            matched.append(zone_id)
    for zone_id in umbrellas:
        light_id, lamps, _ieees, plugs = info[zone_id]
        fallback = (lamps | plugs) - non_umbrella_entities
        if light_id is not None:
            fallback.add(light_id)
        if wanted & fallback:
            matched.append(zone_id)
    return tuple(dict.fromkeys(matched))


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
        button_offs: dict[str, tuple[str, ...]] = {}
        for trigger in raw_config.get("triggers") or ():
            if not isinstance(trigger, Mapping):
                continue
            button, variables = trigger.get("id"), trigger.get("variables")
            if isinstance(button, str) and button.startswith("button_") and button not in buttons:
                scene = variables.get("scene") if isinstance(variables, Mapping) else None
                turn_off = variables.get("turn_off") if isinstance(variables, Mapping) else None
                buttons[button] = _scene_of_entity(entities, manager, scene)
                button_offs[button] = _normalize_entity_ids(turn_off)
        zone_ids = tuple(dict.fromkeys(ref[0] for ref in buttons.values() if ref is not None))
        if not zone_ids:
            zone_ids = _off_entity_zones(
                manager, (eid for off in button_offs.values() for eid in off)
            )
        if not zone_ids:
            continue
        switches.append(
            Switch(
                entity_id,
                name,
                kind,
                zone_ids,
                tuple(buttons.values()),
                button_off=tuple(button_offs.values()),
            )
        )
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
    """Resolved room metadata used to match room, lamp, plug, device, and area automations."""

    zone_id: str
    is_group: bool
    umbrella: bool
    area_id: str | None
    entity_ids: tuple[str, ...]
    lamp_entity_ids: tuple[str, ...]
    plug_entity_ids: tuple[str, ...]
    inner_zone_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RoomAutomation:
    """A labelled automation or script matched to one or more rooms."""

    entity_id: str
    zone_ids: tuple[str, ...]
    helpers: tuple[str, ...]
    summary: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class _RoomLookup:
    """Lookup tables derived from `RoomTarget` entries for matching room automations."""

    zone_order: tuple[str, ...]
    umbrellas: tuple[tuple[str, frozenset[str]], ...]
    area_to_zones: dict[str, list[str]]
    entity_to_zones: dict[str, set[str]]
    device_to_zones: dict[str, set[str]]
    known_entities: set[str]
    known_devices: set[str]
    known_areas: set[str]


def _map_entity_device(
    entities: er.EntityRegistry,
    entity_id: str,
    zone_id: str,
    device_to_zones: dict[str, set[str]],
    non_umbrella_devices: set[str],
    *,
    is_umbrella: bool,
) -> None:
    """Map `entity_id`'s device to `zone_id` without letting umbrellas steal room devices."""
    if (entry := entities.async_get(entity_id)) is None or entry.device_id is None:
        return
    if is_umbrella and entry.device_id in non_umbrella_devices:
        return
    device_to_zones.setdefault(entry.device_id, set()).add(zone_id)
    if not is_umbrella:
        non_umbrella_devices.add(entry.device_id)


def _index_non_umbrella_target(
    target: RoomTarget,
    entities: er.EntityRegistry,
    *,
    group_areas: set[str],
    area_to_zones: dict[str, list[str]],
    entity_to_zones: dict[str, set[str]],
    device_to_zones: dict[str, set[str]],
    non_umbrella_entities: set[str],
    non_umbrella_devices: set[str],
) -> None:
    """Index a non-umbrella room's area, own entities, lamps, plugs, and devices."""
    if target.area_id is not None and (target.is_group or target.area_id not in group_areas):
        area_to_zones.setdefault(target.area_id, []).append(target.zone_id)
    for eid in (*target.entity_ids, *target.lamp_entity_ids, *target.plug_entity_ids):
        non_umbrella_entities.add(eid)
        entity_to_zones.setdefault(eid, set()).add(target.zone_id)
        _map_entity_device(
            entities, eid, target.zone_id, device_to_zones, non_umbrella_devices, is_umbrella=False
        )


def _index_umbrella_target(
    target: RoomTarget,
    entities: er.EntityRegistry,
    *,
    entity_to_zones: dict[str, set[str]],
    device_to_zones: dict[str, set[str]],
    non_umbrella_entities: set[str],
    non_umbrella_devices: set[str],
) -> None:
    """Index an umbrella room's own entities and any member lamps/plugs not in another room."""
    for eid in target.entity_ids:
        entity_to_zones.setdefault(eid, set()).add(target.zone_id)
        _map_entity_device(
            entities, eid, target.zone_id, device_to_zones, non_umbrella_devices, is_umbrella=True
        )
    for eid in (*target.lamp_entity_ids, *target.plug_entity_ids):
        if eid in non_umbrella_entities:
            continue
        entity_to_zones.setdefault(eid, set()).add(target.zone_id)
        _map_entity_device(
            entities, eid, target.zone_id, device_to_zones, non_umbrella_devices, is_umbrella=True
        )


def _build_room_lookup(targets: Sequence[RoomTarget], entities: er.EntityRegistry) -> _RoomLookup:
    """Build entity, device, area, and umbrella lookup tables for `targets`."""
    group_areas = {
        t.area_id for t in targets if not t.umbrella and t.is_group and t.area_id is not None
    }
    area_to_zones: dict[str, list[str]] = {}
    entity_to_zones: dict[str, set[str]] = {}
    device_to_zones: dict[str, set[str]] = {}
    non_umbrella_entities: set[str] = set()
    non_umbrella_devices: set[str] = set()

    for target in targets:
        if not target.umbrella:
            _index_non_umbrella_target(
                target,
                entities,
                group_areas=group_areas,
                area_to_zones=area_to_zones,
                entity_to_zones=entity_to_zones,
                device_to_zones=device_to_zones,
                non_umbrella_entities=non_umbrella_entities,
                non_umbrella_devices=non_umbrella_devices,
            )
    for target in targets:
        if target.umbrella:
            _index_umbrella_target(
                target,
                entities,
                entity_to_zones=entity_to_zones,
                device_to_zones=device_to_zones,
                non_umbrella_entities=non_umbrella_entities,
                non_umbrella_devices=non_umbrella_devices,
            )

    return _RoomLookup(
        zone_order=tuple(t.zone_id for t in targets),
        umbrellas=tuple(
            (t.zone_id, frozenset(t.inner_zone_ids))
            for t in targets
            if t.umbrella and t.inner_zone_ids
        ),
        area_to_zones=area_to_zones,
        entity_to_zones=entity_to_zones,
        device_to_zones=device_to_zones,
        known_entities=set(entity_to_zones),
        known_devices=set(device_to_zones),
        known_areas=set(area_to_zones),
    )


def _iter_config_area_ids(node: object) -> Iterator[str]:
    """Yield string `area_id` values found anywhere inside a nested automation/script config."""
    if isinstance(node, Mapping):
        raw_area = node.get("area_id")
        if isinstance(raw_area, str):
            yield raw_area
        elif isinstance(raw_area, Sequence) and not isinstance(raw_area, bytes):
            yield from (item for item in raw_area if isinstance(item, str))
        for value in node.values():
            yield from _iter_config_area_ids(value)
    elif isinstance(node, Sequence) and not isinstance(node, str | bytes):
        for item in node:
            yield from _iter_config_area_ids(item)


def _collect_str_refs(
    text: str,
    lookup: _RoomLookup,
    *,
    ref_entities: set[str],
    ref_devices: set[str],
) -> None:
    """Record known room/lamp/plug/device ids found directly or inside a template string."""
    if text in lookup.known_entities:
        ref_entities.add(text)
        return
    if text in lookup.known_devices:
        ref_devices.add(text)
        return
    if ("{{" in text or "{%" in text) and "." in text:
        for match in _TEMPLATE_ZONE_REF_ID.finditer(text):
            eid = match.group("quoted") or match.group("attr")
            if eid in lookup.known_entities:
                ref_entities.add(eid)
    elif "," in text and "." in text:
        for part in text.split(","):
            if (candidate := part.strip()) in lookup.known_entities:
                ref_entities.add(candidate)


def _collect_routine_refs(
    hass: HomeAssistant,
    entity_id: str,
    raw_config: Mapping[str, Any] | None,
    lookup: _RoomLookup,
) -> tuple[set[str], set[str], set[str]]:
    """Return `(ref_entities, ref_devices, ref_areas)` referenced by a routine."""
    if entity_id.startswith("script."):
        ref_entities = set(entities_in_script(hass, entity_id))
        ref_devices = set(devices_in_script(hass, entity_id))
        ref_areas = set(areas_in_script(hass, entity_id))
    else:
        ref_entities = set(entities_in_automation(hass, entity_id))
        ref_devices = set(devices_in_automation(hass, entity_id))
        ref_areas = set(areas_in_automation(hass, entity_id))
    if raw_config is not None:
        for area_id in _iter_config_area_ids(raw_config):
            if area_id in lookup.known_areas:
                ref_areas.add(area_id)
        for text in _iter_config_strings(raw_config):
            _collect_str_refs(text, lookup, ref_entities=ref_entities, ref_devices=ref_devices)
    return ref_entities, ref_devices, ref_areas


def _propagate_umbrellas(matched: set[str], lookup: _RoomLookup) -> tuple[str, ...]:
    """Apply Hue-style umbrella propagation and return zone ids ordered by `lookup.zone_order`."""
    direct = frozenset(matched)
    result = set(matched)
    for umbrella_id, inner in lookup.umbrellas:
        if umbrella_id in direct:
            result.update(inner)
        elif len(direct & inner) >= _MIN_UMBRELLA_MATCHES:
            result.add(umbrella_id)
    return tuple(zone_id for zone_id in lookup.zone_order if zone_id in result)


def _match_routine_zones(
    hass: HomeAssistant,
    entry: er.RegistryEntry,
    raw_config: Mapping[str, Any] | None,
    lookup: _RoomLookup,
    *,
    entities: er.EntityRegistry,
    devices: dr.DeviceRegistry,
) -> tuple[str, ...]:
    """Match a routine to room zone ids with area fallback and umbrella propagation."""
    ref_entities, ref_devices, ref_areas = _collect_routine_refs(
        hass, entry.entity_id, raw_config, lookup
    )
    matched: set[str] = set()
    for eid in ref_entities:
        matched.update(lookup.entity_to_zones.get(eid, ()))
    for device_id in ref_devices:
        matched.update(lookup.device_to_zones.get(device_id, ()))
    for area_id in ref_areas:
        matched.update(lookup.area_to_zones.get(area_id, ()))
    if not matched and (own_area := entity_area_id(entry.entity_id, entities, devices)) is not None:
        matched.update(lookup.area_to_zones.get(own_area, ()))
    return _propagate_umbrellas(matched, lookup) if matched else ()


def _labelled_candidates(
    hass: HomeAssistant, entities: er.EntityRegistry, label_id: str
) -> tuple[list[er.RegistryEntry], dict[str, tuple[Any, Mapping[str, Any]]]]:
    """Collect enabled automation/script entries with `label_id` and blueprint/config pairs."""
    configs: dict[str, tuple[Any, Mapping[str, Any]]] = {}
    for entity, blueprint, raw_config in _automation_configs(hass):
        if (entity_id := _resolve_automation_entity_id(entity, entities)) is not None:
            configs[entity_id] = (blueprint, raw_config)
    entries = [
        entry
        for entry in entities.entities.values()
        if entry.domain in ("automation", "script")
        and entry.disabled_by is None
        and label_id in entry.labels
    ]
    return entries, configs


def _parse_hhmm(raw: object) -> str | None:
    """Parse a time value or datetime string into canonical `HH:MM`, or None."""
    if isinstance(raw, time):
        return f"{raw.hour:02d}:{raw.minute:02d}"
    if not isinstance(raw, str):
        return None
    if (match := _TIME_STR_RE.search(raw.strip())) is None:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= _MAX_HOUR and 0 <= minute <= _MAX_MINUTE):
        return None
    return f"{hour:02d}:{minute:02d}"


def _parse_duration_mapping(raw: Mapping[str, Any]) -> int | None:
    """Parse a Home Assistant duration mapping into rounded seconds, or None."""
    total = 0.0
    for key, factor in (
        ("days", 86400.0),
        ("hours", 3600.0),
        ("minutes", 60.0),
        ("seconds", 1.0),
        ("milliseconds", 0.001),
    ):
        val = raw.get(key)
        if val is None:
            continue
        if isinstance(val, bool) or not isinstance(val, int | float) or not math.isfinite(val):
            return None
        total += float(val) * factor
    return round(total)


def _parse_duration_sec(raw: object) -> int | None:
    """Parse a duration (timedelta, seconds, mapping, or `[+-]HH:MM[:SS]`) into seconds."""
    result: int | None = None
    if isinstance(raw, timedelta):
        result = round(raw.total_seconds())
    elif not isinstance(raw, bool) and isinstance(raw, int | float):
        result = round(raw) if math.isfinite(raw) else None
    elif isinstance(raw, Mapping):
        result = _parse_duration_mapping(raw)
    elif isinstance(raw, str) and (match := _DURATION_STR_RE.fullmatch(raw.strip())) is not None:
        sign = -1 if match.group(1) == "-" else 1
        hours, minutes = int(match.group(2)), int(match.group(3))
        seconds = int(match.group(4) or 0)
        result = sign * (hours * 3600 + minutes * 60 + seconds)
    return result


def _normalize_weekdays(raw: object) -> list[str] | None:
    """Return deduplicated weekday codes in Mon-Sun order, or None when not a collection."""
    if isinstance(raw, str):
        folded = raw.strip().lower()
        return [folded] if folded in _WEEKDAY_SET else None
    if not isinstance(raw, list | tuple | set | frozenset):
        return None
    seen = {item.strip().lower() for item in raw if isinstance(item, str)}
    return [day for day in _WEEKDAY_ORDER if day in seen]


def _valid_helper_id(raw: object, domains: tuple[str, ...]) -> str | None:
    """Return `raw` when it is a valid helper entity id in `domains`, else None."""
    if isinstance(raw, str) and _HELPER_ID.fullmatch(raw) and raw.partition(".")[0] in domains:
        return raw
    return None


def _time_val(raw_val: object, raw_helper: object, default: str) -> dict[str, str]:
    """Build a sparse time descriptor `{value, helper?}`."""
    value = _parse_hhmm(raw_val) or default
    out: dict[str, str] = {"value": value}
    if (helper := _valid_helper_id(raw_helper, ("input_datetime", "time"))) is not None:
        out["helper"] = helper
    return out


def _num_val(
    value: float,
    raw_helper: object,
    domains: tuple[str, ...] = ("input_number",),
) -> dict[str, Any]:
    """Build a sparse numeric descriptor `{value, helper?}`."""
    out: dict[str, Any] = {"value": value}
    if (helper := _valid_helper_id(raw_helper, domains)) is not None:
        out["helper"] = helper
    return out


def _bool_val(raw_helper: object, *, value: bool) -> dict[str, Any]:
    """Build a sparse boolean descriptor `{value, helper?}`."""
    out: dict[str, Any] = {"value": value}
    if (helper := _valid_helper_id(raw_helper, ("input_boolean",))) is not None:
        out["helper"] = helper
    return out


def _bp_input(raw_config: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return `use_blueprint.input` when present, else an empty mapping."""
    if isinstance(use := raw_config.get("use_blueprint"), Mapping) and isinstance(
        raw_inputs := use.get("input"), Mapping
    ):
        return raw_inputs
    return {}


def _as_list(value: object) -> list[Any]:
    """Normalize a single value or list/tuple into a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _trigger_by_id(raw_config: Mapping[str, Any], trigger_id: str) -> Mapping[str, Any] | None:
    """Return the first top-level trigger mapping matching `trigger_id`, else None."""
    raw_triggers = (
        raw_config.get("triggers") if "triggers" in raw_config else raw_config.get("trigger")
    )
    for item in _as_list(raw_triggers):
        if isinstance(item, Mapping) and item.get("id") == trigger_id:
            return item
    return None


def _resolve_scene_ref(
    manager: ScenicZhaManager | None, raw: str, matched_zone_ids: Sequence[str]
) -> dict[str, Any]:
    """Resolve a scene name/key into `{label, by_zone?}` honoring per-room renames."""
    if manager is None:
        return {"label": raw}
    base_key = manager.resolve_scene_key(None, raw)
    base_label = (manager.scene_label(None, base_key) or raw) if base_key is not None else raw
    by_zone: dict[str, str] = {}
    for zid in matched_zone_ids:
        if (zone := manager.zones.get(zid)) is None:
            continue
        z_key = manager.resolve_scene_key(zone, raw)
        z_label = manager.scene_label(zone, z_key) if z_key is not None else None
        if z_label is not None and z_label != base_label:
            by_zone[zid] = z_label
    if base_key is None and by_zone and len(set(by_zone.values())) == 1:
        sole = next(iter(by_zone.values()))
        return {"label": sole}
    out: dict[str, Any] = {"label": base_label}
    if by_zone:
        out["by_zone"] = by_zone
    return out


def _leaving_target_label(
    hass: HomeAssistant, targets: Sequence[RoomTarget], entity_ids: Sequence[str]
) -> str | None:
    """Format the room/light/switch targets of a Leaving Home routine."""
    deduped = list(dict.fromkeys(eid for eid in entity_ids if isinstance(eid, str) and eid))
    if not deduped:
        return None
    non_umbrella_lights = {t.entity_ids[0] for t in targets if not t.umbrella and t.entity_ids}
    if len(non_umbrella_lights) >= _MIN_ALL_LIGHTS_ZONES and set(deduped) == non_umbrella_lights:
        return "all lights"
    names = [display_name(hass, eid, include_device=True) for eid in deduped]
    if len(names) == 1:
        return names[0]
    if len(names) == _MIN_EXTRA_TARGETS:
        return f"{names[0]}, {names[1]}"
    return f"{names[0]} +{len(names) - 1} more"


def _sunset_offset_sec(raw_config: Mapping[str, Any], bp: Mapping[str, Any], default: int) -> int:
    """Read `sunset_offset` from variables, sunset trigger, or blueprint input."""
    variables = raw_config.get("variables")
    raw_offset: object = (
        variables.get("sunset_offset")
        if isinstance(variables, Mapping) and "sunset_offset" in variables
        else None
    )
    if raw_offset is None and (trig := _trigger_by_id(raw_config, "sunset")) is not None:
        options = trig.get("options")
        raw_offset = (
            options.get("offset")
            if isinstance(options, Mapping) and "offset" in options
            else trig.get("offset")
        )
    if raw_offset is None:
        raw_offset = bp.get("sunset_offset")
    parsed = _parse_duration_sec(raw_offset)
    return default if parsed is None else parsed


def _summary_wake_up(raw_config: Mapping[str, Any], bp: Mapping[str, Any]) -> dict[str, Any]:
    tv = raw_config.get("trigger_variables")
    tv_map = tv if isinstance(tv, Mapping) else {}
    raw_days = tv_map.get("weekdays") if "weekdays" in tv_map else bp.get("weekdays")
    weekdays = _normalize_weekdays(raw_days)
    return {
        "kind": "wake_up",
        "time": _time_val(
            tv_map.get("wake_time") if "wake_time" in tv_map else bp.get("wake_time"),
            tv_map.get("wake_time_helper") or bp.get("wake_time_helper"),
            "07:00",
        ),
        "weekdays": (list(_WEEKDAY_ORDER[:5]) if weekdays is None else weekdays),
    }


def _summary_bedtime(
    raw_config: Mapping[str, Any],
    bp: Mapping[str, Any],
    *,
    targets: Sequence[RoomTarget],
    entities: er.EntityRegistry,
    manager: ScenicZhaManager | None,
) -> dict[str, Any]:
    tv = raw_config.get("trigger_variables")
    tv_map = tv if isinstance(tv, Mapping) else {}
    variables = raw_config.get("variables")
    vars_map = variables if isinstance(variables, Mapping) else {}
    raw_days = tv_map.get("weekdays") if "weekdays" in tv_map else bp.get("weekdays")
    weekdays = _normalize_weekdays(raw_days)
    out: dict[str, Any] = {
        "kind": "bedtime",
        "time": _time_val(
            tv_map.get("bedtime") if "bedtime" in tv_map else bp.get("bedtime"),
            tv_map.get("bedtime_helper") or bp.get("bedtime_helper"),
            "23:00",
        ),
        "weekdays": list(_WEEKDAY_ORDER) if weekdays is None else weekdays,
    }
    raw_nl_zones = (
        vars_map.get("nightlight_zones_input")
        if "nightlight_zones_input" in vars_map
        else bp.get("nightlight_zones")
    )
    select_to_zone_id: dict[str, str] = (
        {eid: zone.zone_id for eid, zone in _select_to_zone_map(entities, manager).items()}
        if manager is not None
        else {eid: t.zone_id for t in targets for eid in t.entity_ids if eid.startswith("select.")}
    )
    nl_ids: list[str] = []
    for select_id in _as_list(raw_nl_zones):
        if (
            isinstance(select_id, str)
            and (mapped := select_to_zone_id.get(select_id)) is not None
            and mapped not in nl_ids
        ):
            nl_ids.append(mapped)
    if nl_ids:
        raw_scene = vars_map.get("nightlight_scene") or bp.get("nightlight_scene") or "Nightlight"
        scene_str = (
            raw_scene.strip() if isinstance(raw_scene, str) and raw_scene.strip() else "Nightlight"
        )
        out["nightlight_zone_ids"] = nl_ids
        out["use_nightlights"] = _bool_val(
            vars_map.get("use_nightlights_helper") or bp.get("use_nightlights_helper"),
            value=True,
        )
        out["nightlight_scene"] = _resolve_scene_ref(manager, scene_str, nl_ids)
    return out


def _summary_evening_or_coming(
    kind: Literal["evening_lights", "coming_home"],
    raw_config: Mapping[str, Any],
    bp: Mapping[str, Any],
) -> dict[str, Any]:
    variables = raw_config.get("variables")
    vars_map = variables if isinstance(variables, Mapping) else {}
    offset_sec = _sunset_offset_sec(raw_config, bp, -3600)
    raw_helper = vars_map.get("sunset_minutes_helper") or bp.get("sunset_minutes_helper")
    return {"kind": kind, "offset_sec": _num_val(offset_sec, raw_helper)}


def _summary_leaving_home(
    hass: HomeAssistant,
    raw_config: Mapping[str, Any],
    bp: Mapping[str, Any],
    targets: Sequence[RoomTarget],
) -> dict[str, Any]:
    variables = raw_config.get("variables")
    vars_map = variables if isinstance(variables, Mapping) else {}
    lights = _as_list(
        vars_map.get("turn_off_lights_input")
        if "turn_off_lights_input" in vars_map
        else bp.get("turn_off_lights")
    )
    switches = _as_list(
        vars_map.get("switches_input") if "switches_input" in vars_map else bp.get("switches")
    )
    label = _leaving_target_label(hass, targets, [*lights, *switches])
    out: dict[str, Any] = {"kind": "leaving_home"}
    if label:
        out["target_label"] = label
    return out


def _summary_away(raw_config: Mapping[str, Any], bp: Mapping[str, Any]) -> dict[str, Any]:
    variables = raw_config.get("variables")
    vars_map = variables if isinstance(variables, Mapping) else {}
    offset_sec = _sunset_offset_sec(raw_config, bp, 0)
    raw_stop = vars_map.get("stop_time") if "stop_time" in vars_map else bp.get("stop_time")
    raw_helper = vars_map.get("stop_time_helper") or bp.get("stop_time_helper")
    return {
        "kind": "away",
        "offset_sec": offset_sec,
        "stop_time": _time_val(raw_stop, raw_helper, "23:00"),
    }


def _extract_blueprint_summary(
    hass: HomeAssistant,
    bp_name: str,
    raw_config: Mapping[str, Any],
    *,
    targets: Sequence[RoomTarget],
    entities: er.EntityRegistry,
    manager: ScenicZhaManager | None,
) -> dict[str, Any] | None:
    """Extract a compact summary descriptor for one of the 6 Scenic-ZHA routine blueprints."""
    bp = _bp_input(raw_config)
    result: dict[str, Any] | None = None
    if bp_name == "wake_up.yaml":
        result = _summary_wake_up(raw_config, bp)
    elif bp_name == "bedtime.yaml":
        result = _summary_bedtime(
            raw_config, bp, targets=targets, entities=entities, manager=manager
        )
    elif bp_name == "evening_lights.yaml":
        result = _summary_evening_or_coming("evening_lights", raw_config, bp)
    elif bp_name == "coming_home.yaml":
        result = _summary_evening_or_coming("coming_home", raw_config, bp)
    elif bp_name == "leaving_home.yaml":
        result = _summary_leaving_home(hass, raw_config, bp, targets)
    elif bp_name == "away.yaml":
        result = _summary_away(raw_config, bp)
    return result


def _parse_time_at_entry(item: object) -> dict[str, str] | None:
    """Parse one `time` trigger `at` entry into `{kind: 'time', value|helper}`, or None."""
    if (hhmm := _parse_hhmm(item)) is not None:
        return {"kind": "time", "value": hhmm}
    if (helper := _valid_helper_id(item, ("input_datetime", "time"))) is not None:
        return {"kind": "time", "helper": helper}
    if isinstance(item, Mapping):
        offset_sec = _parse_duration_sec(item.get("offset")) if "offset" in item else 0
        if offset_sec not in (None, 0):
            return None
        if (
            helper := _valid_helper_id(item.get("entity_id"), ("input_datetime", "time"))
        ) is not None:
            return {"kind": "time", "helper": helper}
    return None


def _parse_schedule_trigger(trig: object) -> list[dict[str, Any]] | None:
    """Parse one generic `time` or `sun` trigger into 1..N descriptors, or None if unsupported."""
    if not isinstance(trig, Mapping):
        return None
    kind = trig.get("trigger") or trig.get("platform")
    result: list[dict[str, Any]] | None = None
    if kind == "time":
        parsed: list[dict[str, Any]] = []
        for entry in _as_list(trig.get("at")):
            if (item := _parse_time_at_entry(entry)) is None:
                return None
            parsed.append(item)
        result = parsed or None
    elif kind == "sun":
        event = trig.get("event")
        offset = _parse_duration_sec(trig.get("offset")) if "offset" in trig else 0
        if event in ("sunrise", "sunset") and offset is not None:
            result = [{"kind": "sun", "event": event, "offset_sec": offset}]
    elif kind in ("sun.sunrise", "sun.sunset"):
        options = trig.get("options")
        raw_offset = (
            options.get("offset")
            if isinstance(options, Mapping) and "offset" in options
            else trig.get("offset")
        )
        offset = _parse_duration_sec(raw_offset) if raw_offset is not None else 0
        if offset is not None:
            result = [{"kind": "sun", "event": kind.partition(".")[2], "offset_sec": offset}]
    return result


def _extract_schedule_day_filter(
    raw_config: Mapping[str, Any], entities: er.EntityRegistry
) -> tuple[list[str] | None, str | None]:
    """Extract optional weekday list or Workday binary_sensor filter from flat AND conditions."""
    raw_conds = (
        raw_config.get("conditions") if "conditions" in raw_config else raw_config.get("condition")
    )
    weekdays: list[str] | None = None
    workday: str | None = None
    for cond in _as_list(raw_conds):
        if not isinstance(cond, Mapping):
            continue
        c_type = cond.get("condition")
        if c_type in ("or", "not"):
            return None, None
        if c_type == "time" and "weekday" in cond:
            parsed_days = _normalize_weekdays(cond.get("weekday"))
            if parsed_days is None:
                continue
            if weekdays is not None and weekdays != parsed_days:
                return None, workday
            weekdays = parsed_days
        elif c_type == "state":
            eid = cond.get("entity_id")
            state = cond.get("state")
            if (
                isinstance(eid, str)
                and state in ("on", "off")
                and (entry := entities.async_get(eid)) is not None
                and entry.platform == "workday"
            ):
                if workday is not None and workday != state:
                    return weekdays, None
                workday = state
    return weekdays, workday


def _extract_generic_schedule_summary(
    raw_config: Mapping[str, Any], entities: er.EntityRegistry
) -> dict[str, Any] | None:
    """Return a compact schedule summary when every top-level trigger is `time` or `sun`."""
    raw_triggers = (
        raw_config.get("triggers") if "triggers" in raw_config else raw_config.get("trigger")
    )
    trigger_list = _as_list(raw_triggers)
    if not trigger_list:
        return None
    parsed: list[dict[str, Any]] = []
    for trig in trigger_list:
        if (items := _parse_schedule_trigger(trig)) is None:
            return None
        parsed.extend(items)
        if len(parsed) > _MAX_SCHEDULE_TRIGGERS:
            return None
    weekdays, workday = _extract_schedule_day_filter(raw_config, entities)
    out: dict[str, Any] = {"kind": "schedule", "triggers": parsed}
    if weekdays is not None:
        out["weekdays"] = weekdays
    if workday is not None:
        out["workday"] = workday
    return out


def _extract_automation_summary(
    hass: HomeAssistant,
    blueprint: object,
    raw_config: Mapping[str, Any] | None,
    *,
    targets: Sequence[RoomTarget],
    entities: er.EntityRegistry,
    manager: ScenicZhaManager | None,
) -> dict[str, Any] | None:
    """Extract a Hue-style summary for Scenic-ZHA blueprints or simple time/sun automations."""
    if raw_config is None:
        return None
    bp_name = PurePosixPath(blueprint).name if isinstance(blueprint, str) else ""
    if (
        isinstance(blueprint, str)
        and bp_name in _ROUTINE_BLUEPRINTS
        and (blueprint.startswith(f"{DOMAIN}/") or _config_references_scenic_zha(raw_config))
    ):
        return _extract_blueprint_summary(
            hass,
            bp_name,
            raw_config,
            targets=targets,
            entities=entities,
            manager=manager,
        )
    return _extract_generic_schedule_summary(raw_config, entities)


def _room_automation_sort_key(hass: HomeAssistant, item: RoomAutomation) -> tuple[int, str, str]:
    """Sort room automations by daily usefulness tier, then display name and entity id."""
    kind = item.summary.get("kind") if item.summary is not None else None
    if isinstance(kind, str) and kind in _DEFAULT_SORT_TIER:
        tier = _DEFAULT_SORT_TIER[kind]
    elif item.entity_id.startswith("script."):
        tier = 9
    elif item.helpers:
        tier = 7
    else:
        tier = 8
    return (tier, display_name(hass, item.entity_id).casefold(), item.entity_id)


@callback
def collect_room_automations(
    hass: HomeAssistant,
    *,
    label_id: str | None,
    targets: Sequence[RoomTarget],
    excluded_entity_ids: AbstractSet[str] = frozenset(),
    manager: ScenicZhaManager | None = None,
) -> list[RoomAutomation]:
    """Return enabled, non-restored labelled automations and scripts matched to rooms."""
    if not label_id or not targets:
        return []
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    lookup = _build_room_lookup(targets, entities)
    candidates, auto_configs = _labelled_candidates(hass, entities, label_id)

    matched_items: list[RoomAutomation] = []
    for entry in candidates:
        entity_id = entry.entity_id
        if entity_id in excluded_entity_ids:
            continue
        state = hass.states.get(entity_id)
        if state is not None and state.attributes.get(ATTR_RESTORED) is True:
            continue
        if entry.domain == "script":
            blueprint: Any = None
            raw_config = _script_raw_config(hass, entity_id)
        else:
            blueprint, raw_config = auto_configs.get(entity_id, (None, None))
        zone_ids = _match_routine_zones(
            hass, entry, raw_config, lookup, entities=entities, devices=devices
        )
        if not zone_ids:
            continue
        helpers = tuple(_routine_helpers_from_config(hass, entity_id, raw_config))
        summary = (
            None
            if entry.domain == "script"
            else _extract_automation_summary(
                hass,
                blueprint,
                raw_config,
                targets=targets,
                entities=entities,
                manager=manager,
            )
        )
        matched_items.append(RoomAutomation(entity_id, zone_ids, helpers, summary))

    return sorted(matched_items, key=lambda item: _room_automation_sort_key(hass, item))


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
