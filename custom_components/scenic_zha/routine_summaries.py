"""Compact dashboard summary extraction and shared config-parsing helpers for routines."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import time, timedelta
import math
from pathlib import PurePosixPath
import re
from typing import TYPE_CHECKING, Any, Final, Literal

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    DOMAIN,
    EVENT_ROUTINE,
    SERVICE_ACTIVATE,
    SERVICE_ACTIVATE_SCENE,
    SERVICE_FIRE_ROUTINE_EVENT,
)

if TYPE_CHECKING:
    from .manager import ScenicZhaManager
    from .routines import RoomTarget

_ACTIVATE_ACTION: Final = f"{DOMAIN}.{SERVICE_ACTIVATE}"
_ACTIVATE_SCENE_ACTION: Final = f"{DOMAIN}.{SERVICE_ACTIVATE_SCENE}"
_FIRE_EVENT_ACTION: Final = f"{DOMAIN}.{SERVICE_FIRE_ROUTINE_EVENT}"
_ACTIONS: Final = (_ACTIVATE_ACTION, _ACTIVATE_SCENE_ACTION, _FIRE_EVENT_ACTION)

# The helpers the dashboard shows on a routine's page, in this order
HELPER_DOMAINS: Final = ("input_datetime", "time", "input_number", "input_select", "input_boolean")
_HELPER_DOMAIN_PATTERN: Final = "|".join(HELPER_DOMAINS)
HELPER_ID: Final = re.compile(rf"(?:{_HELPER_DOMAIN_PATTERN})\.[a-z0-9_]+")


_ROUTINE_BLUEPRINTS: Final[frozenset[str]] = frozenset(
    {
        "wake_up.yaml",
        "evening_lights.yaml",
        "coming_home.yaml",
        "bedtime.yaml",
        "nightlight.yaml",
        "leaving_home.yaml",
        "away.yaml",
    }
)
_WEEKDAY_ORDER: Final[tuple[str, ...]] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_WEEKDAY_SET: Final[frozenset[str]] = frozenset(_WEEKDAY_ORDER)
_TIME_STR_RE: Final = re.compile(r"(?:^|[\sT])(\d{1,2}):(\d{2})(?::\d{2})?(?:\.\d+)?$")
_DURATION_STR_RE: Final = re.compile(r"^([+-]?)(\d+):(\d{2})(?::(\d{2}))?$")
_DURATION_FACTORS: Final[dict[str, float]] = {
    "days": 86400.0,
    "hours": 3600.0,
    "minutes": 60.0,
    "seconds": 1.0,
    "milliseconds": 0.001,
}
_MAX_HOUR: Final = 23
_MAX_MINUTE: Final = 59
_MAX_SCHEDULE_TRIGGERS: Final = 2
_MIN_ALL_LIGHTS_ZONES: Final = 2
_MIN_EXTRA_TARGETS: Final = 2


def submap(mapping: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    """Return `mapping[key]` when it is a mapping, else an empty dict."""
    value = mapping.get(key)
    return value if isinstance(value, Mapping) else {}


def pick(
    primary: Mapping[str, Any],
    key: str,
    fallback: Mapping[str, Any],
    fallback_key: str | None = None,
) -> object:
    """Return `primary[key]` when present, else `fallback[fallback_key or key]`."""
    return primary.get(key) if key in primary else fallback.get(fallback_key or key)


def normalize_entity_ids(value: object) -> tuple[str, ...]:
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


def config_references_scenic_zha(node: object) -> bool:
    """Return whether a raw automation config references Scenic-ZHA events or activation."""
    if isinstance(node, Mapping):
        if (
            node.get("event") == EVENT_ROUTINE
            or node.get("action") in _ACTIONS
            or node.get("service") in _ACTIONS
        ):
            return True
        return any(config_references_scenic_zha(value) for value in node.values())
    if isinstance(node, Sequence) and not isinstance(node, str | bytes):
        return any(config_references_scenic_zha(item) for item in node)
    return False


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
    if not raw or any(key not in _DURATION_FACTORS for key in raw):
        return None
    total = 0.0
    seen = False
    for key, val in raw.items():
        if val is None:
            continue
        if isinstance(val, bool) or not isinstance(val, int | float) or not math.isfinite(val):
            return None
        seen = True
        total += float(val) * _DURATION_FACTORS[key]
    return round(total) if seen else None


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
    if isinstance(raw, str) and HELPER_ID.fullmatch(raw) and raw.partition(".")[0] in domains:
        return raw
    return None


def _descriptor(
    value: object,
    raw_helper: object,
    domains: tuple[str, ...],
) -> dict[str, Any]:
    """Build a sparse descriptor `{value, helper?}` with a validated helper id."""
    out: dict[str, Any] = {"value": value}
    if (helper := _valid_helper_id(raw_helper, domains)) is not None:
        out["helper"] = helper
    return out


def _bp_input(raw_config: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return `use_blueprint.input` when present, else an empty mapping."""
    if (use := submap(raw_config, "use_blueprint")) and (raw_inputs := submap(use, "input")):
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
    targets: Sequence[RoomTarget],
    entity_ids: Sequence[str],
    format_label: Callable[[Sequence[str]], str],
) -> str | None:
    """Format the room/light/switch targets of a Leaving Home routine."""
    deduped = list(dict.fromkeys(eid for eid in entity_ids if isinstance(eid, str) and eid))
    if not deduped:
        return None
    non_umbrella_lights = {t.entity_ids[0] for t in targets if not t.umbrella and t.entity_ids}
    if len(non_umbrella_lights) >= _MIN_ALL_LIGHTS_ZONES and set(deduped) == non_umbrella_lights:
        return "all lights"
    return format_label(deduped)


def _sunset_offset_sec(raw_config: Mapping[str, Any], bp: Mapping[str, Any], default: int) -> int:
    """Read `sunset_offset` from variables, sunset trigger, or blueprint input."""
    variables = submap(raw_config, "variables")
    raw_offset: object = variables.get("sunset_offset") if "sunset_offset" in variables else None
    if raw_offset is None and (trig := _trigger_by_id(raw_config, "sunset")) is not None:
        options = submap(trig, "options")
        raw_offset = pick(options, "offset", trig)
    if raw_offset is None:
        raw_offset = bp.get("sunset_offset")
    parsed = _parse_duration_sec(raw_offset)
    return default if parsed is None else parsed


def _summary_wake_up(raw_config: Mapping[str, Any], bp: Mapping[str, Any]) -> dict[str, Any]:
    """Build the compact summary descriptor for a Wake Up routine."""
    tv_map = submap(raw_config, "trigger_variables")
    weekdays = _normalize_weekdays(pick(tv_map, "weekdays", bp))
    return {
        "kind": "wake_up",
        "time": _descriptor(
            _parse_hhmm(pick(tv_map, "wake_time", bp)) or "07:00",
            tv_map.get("wake_time_helper") or bp.get("wake_time_helper"),
            ("input_datetime", "time"),
        ),
        "weekdays": (list(_WEEKDAY_ORDER[:5]) if weekdays is None else weekdays),
    }


def _summary_bedtime(raw_config: Mapping[str, Any], bp: Mapping[str, Any]) -> dict[str, Any]:
    """Build the compact summary descriptor for a Bedtime routine."""
    tv_map = submap(raw_config, "trigger_variables")
    weekdays = _normalize_weekdays(pick(tv_map, "weekdays", bp))
    return {
        "kind": "bedtime",
        "time": _descriptor(
            _parse_hhmm(pick(tv_map, "bedtime", bp)) or "23:00",
            tv_map.get("bedtime_helper") or bp.get("bedtime_helper"),
            ("input_datetime", "time"),
        ),
        "weekdays": list(_WEEKDAY_ORDER) if weekdays is None else weekdays,
    }


def _summary_nightlight(
    raw_config: Mapping[str, Any],
    bp: Mapping[str, Any],
    *,
    targets: Sequence[RoomTarget],
    entities: er.EntityRegistry,
    manager: ScenicZhaManager | None,
) -> dict[str, Any]:
    """Build the compact summary descriptor for a Nightlight routine."""
    vars_map = submap(raw_config, "variables")
    raw_zones = pick(vars_map, "zones_input", bp, "zones")
    select_to_zone_id: dict[str, str] = (
        {
            eid: zone.zone_id
            for zone in manager.zones.values()
            if (eid := entities.async_get_entity_id("select", DOMAIN, zone.unique_id)) is not None
        }
        if manager is not None
        else {eid: t.zone_id for t in targets for eid in t.entity_ids if eid.startswith("select.")}
    )
    zone_ids = list(
        dict.fromkeys(
            mapped
            for select_id in normalize_entity_ids(raw_zones)
            if (mapped := select_to_zone_id.get(select_id)) is not None
        )
    )
    raw_scene = vars_map.get("scene_key") or bp.get("scene") or "Nightlight"
    scene_str = (
        raw_scene.strip() if isinstance(raw_scene, str) and raw_scene.strip() else "Nightlight"
    )
    raw_auto_off = pick(vars_map, "auto_off", bp)
    auto_off_val = True if raw_auto_off is None else bool(raw_auto_off)
    raw_minutes = pick(vars_map, "auto_off_minutes_typed", bp, "auto_off_minutes")
    minutes_val = 30
    if isinstance(raw_minutes, (int, float)) and not isinstance(raw_minutes, bool):
        minutes_val = max(0, int(raw_minutes))
    return {
        "kind": "nightlight",
        "scene": _resolve_scene_ref(manager, scene_str, zone_ids),
        "auto_off": _descriptor(
            value=auto_off_val,
            raw_helper=vars_map.get("auto_off_helper") or bp.get("auto_off_helper"),
            domains=("input_boolean",),
        ),
        "auto_off_minutes": _descriptor(
            value=minutes_val,
            raw_helper=vars_map.get("auto_off_minutes_helper") or bp.get("auto_off_minutes_helper"),
            domains=("input_number",),
        ),
    }


def _summary_evening_or_coming(
    kind: Literal["evening_lights", "coming_home"],
    raw_config: Mapping[str, Any],
    bp: Mapping[str, Any],
) -> dict[str, Any]:
    """Build the compact summary descriptor for an Evening Lights or Coming Home routine."""
    vars_map = submap(raw_config, "variables")
    offset_sec = _sunset_offset_sec(raw_config, bp, -3600)
    raw_helper = vars_map.get("sunset_minutes_helper") or bp.get("sunset_minutes_helper")
    return {"kind": kind, "offset_sec": _descriptor(offset_sec, raw_helper, ("input_number",))}


def _summary_leaving_home(
    raw_config: Mapping[str, Any],
    bp: Mapping[str, Any],
    targets: Sequence[RoomTarget],
    format_label: Callable[[Sequence[str]], str],
) -> dict[str, Any]:
    """Build the compact summary descriptor for a Leaving Home routine."""
    vars_map = submap(raw_config, "variables")
    lights = _as_list(pick(vars_map, "turn_off_lights_input", bp, "turn_off_lights"))
    switches = _as_list(pick(vars_map, "switches_input", bp, "switches"))
    label = _leaving_target_label(targets, [*lights, *switches], format_label)
    out: dict[str, Any] = {"kind": "leaving_home"}
    if label:
        out["target_label"] = label
    return out


def _summary_away(raw_config: Mapping[str, Any], bp: Mapping[str, Any]) -> dict[str, Any]:
    """Build the compact summary descriptor for an Away routine."""
    vars_map = submap(raw_config, "variables")
    offset_sec = _sunset_offset_sec(raw_config, bp, 0)
    raw_stop = pick(vars_map, "stop_time", bp)
    raw_helper = vars_map.get("stop_time_helper") or bp.get("stop_time_helper")
    return {
        "kind": "away",
        "offset_sec": offset_sec,
        "stop_time": _descriptor(
            _parse_hhmm(raw_stop) or "23:00",
            raw_helper,
            ("input_datetime", "time"),
        ),
    }


def _extract_blueprint_summary(
    bp_name: str,
    raw_config: Mapping[str, Any],
    *,
    targets: Sequence[RoomTarget],
    entities: er.EntityRegistry,
    manager: ScenicZhaManager | None,
    format_label: Callable[[Sequence[str]], str],
) -> dict[str, Any] | None:
    """Extract a compact summary descriptor for one of the Scenic-ZHA routine blueprints."""
    bp = _bp_input(raw_config)
    result: dict[str, Any] | None = None
    if bp_name == "wake_up.yaml":
        result = _summary_wake_up(raw_config, bp)
    elif bp_name == "bedtime.yaml":
        result = _summary_bedtime(raw_config, bp)
    elif bp_name == "nightlight.yaml":
        result = _summary_nightlight(
            raw_config, bp, targets=targets, entities=entities, manager=manager
        )
    elif bp_name == "evening_lights.yaml":
        result = _summary_evening_or_coming("evening_lights", raw_config, bp)
    elif bp_name == "coming_home.yaml":
        result = _summary_evening_or_coming("coming_home", raw_config, bp)
    elif bp_name == "leaving_home.yaml":
        result = _summary_leaving_home(raw_config, bp, targets, format_label)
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
        raw_offset = item.get("offset")
        if raw_offset is not None and _parse_duration_sec(raw_offset) != 0:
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
        options = submap(trig, "options")
        raw_offset = pick(options, "offset", trig)
        offset = _parse_duration_sec(raw_offset) if raw_offset is not None else 0
        if offset is not None:
            result = [{"kind": "sun", "event": kind.partition(".")[2], "offset_sec": offset}]
    return result


def _workday_cond_state(cond: Mapping[str, Any], entities: er.EntityRegistry) -> str | None:
    """Return `'on'` or `'off'` for a workday binary_sensor state condition, else None."""
    eid = cond.get("entity_id")
    state = cond.get("state")
    if (
        isinstance(eid, str)
        and state in ("on", "off")
        and (entry := entities.async_get(eid)) is not None
        and entry.platform == "workday"
    ):
        return str(state)
    return None


def _update_day_filter[T](current: T | None, new: T, conflict: bool) -> tuple[T | None, bool]:
    """Update a day filter value, latching `conflict` when a different value appears."""
    if current is not None and current != new:
        return current, True
    return new, conflict


def _extract_schedule_day_filter(
    raw_config: Mapping[str, Any], entities: er.EntityRegistry
) -> tuple[list[str] | None, str | None]:
    """Extract optional weekday list or Workday binary_sensor filter from flat AND conditions."""
    raw_conds = (
        raw_config.get("conditions") if "conditions" in raw_config else raw_config.get("condition")
    )
    weekdays: list[str] | None = None
    workday: str | None = None
    weekdays_conflict = False
    workday_conflict = False
    for cond in _as_list(raw_conds):
        if not isinstance(cond, Mapping):
            continue
        c_type = cond.get("condition")
        if c_type in ("or", "not"):
            return None, None
        if (
            c_type == "time"
            and "weekday" in cond
            and (parsed_days := _normalize_weekdays(cond.get("weekday"))) is not None
        ):
            weekdays, weekdays_conflict = _update_day_filter(
                weekdays, parsed_days, weekdays_conflict
            )
        elif c_type == "state" and (state := _workday_cond_state(cond, entities)) is not None:
            workday, workday_conflict = _update_day_filter(workday, state, workday_conflict)
    return (None if weekdays_conflict else weekdays), (None if workday_conflict else workday)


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


def extract_automation_summary(
    hass: HomeAssistant,
    blueprint: object,
    raw_config: Mapping[str, Any] | None,
    *,
    targets: Sequence[RoomTarget],
    entities: er.EntityRegistry,
    manager: ScenicZhaManager | None,
    format_label: Callable[[Sequence[str]], str],
) -> dict[str, Any] | None:
    """Extract a Hue-style summary for Scenic-ZHA blueprints or simple time/sun automations."""
    if raw_config is None:
        return None
    bp_name = PurePosixPath(blueprint).name if isinstance(blueprint, str) else ""
    if (
        isinstance(blueprint, str)
        and bp_name in _ROUTINE_BLUEPRINTS
        and (blueprint.startswith(f"{DOMAIN}/") or config_references_scenic_zha(raw_config))
    ):
        return _extract_blueprint_summary(
            bp_name,
            raw_config,
            targets=targets,
            entities=entities,
            manager=manager,
            format_label=format_label,
        )
    return _extract_generic_schedule_summary(raw_config, entities)
