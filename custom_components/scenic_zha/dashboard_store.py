"""Dashboard store normalization and parsing for zone scene layouts and dashboard ordering."""

from __future__ import annotations

from collections.abc import Collection
import re
from typing import TypeGuard

MAX_LAYOUTS = 500
MAX_AUTOMATION_ORDER = 500
_ROUTINE_ENTITY_ID = re.compile(r"^(?:automation|script)\.(?!_)(?!.*__)[a-z0-9_]+(?<!_)$")
_ACCESSORY_ENTITY_ID = re.compile(r"^(?:automation|switch)\.(?!_)(?!.*__)[a-z0-9_]+(?<!_)$")


def is_routine_entity_id(value: object) -> TypeGuard[str]:
    """Return whether `value` is a valid `automation.*` or `script.*` entity id."""
    return isinstance(value, str) and bool(_ROUTINE_ENTITY_ID.fullmatch(value))


def is_accessory_entity_id(value: object) -> TypeGuard[str]:
    """Return whether `value` is a valid `automation.*` or `switch.*` entity id."""
    return isinstance(value, str) and bool(_ACCESSORY_ENTITY_ID.fullmatch(value))


def sanitize_automation_order(value: object) -> list[str]:
    """Return deduplicated valid routine entity ids capped at `MAX_AUTOMATION_ORDER`."""
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(eid for eid in value if is_routine_entity_id(eid)))[
        :MAX_AUTOMATION_ORDER
    ]


def sanitize_accessory_order(value: object) -> list[str]:
    """Return deduplicated valid accessory entity ids capped at `MAX_AUTOMATION_ORDER`."""
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(eid for eid in value if is_accessory_entity_id(eid)))[
        :MAX_AUTOMATION_ORDER
    ]


def parse_automation_order(raw: object) -> list[str]:
    """Parse stored Overview automation order, falling back to an empty list."""
    if not isinstance(raw, dict):
        return []
    return sanitize_automation_order(raw.get("automation_order"))


def _parse_zone_entity_orders(
    raw: object,
    key: str,
    valid_zone_ids: Collection[str],
    sanitize: object,
) -> dict[str, list[str]]:
    """Parse stored per-zone entity id orders, pruning deleted zones and empty lists."""
    if not isinstance(raw, dict) or not isinstance(raw_orders := raw.get(key), dict):
        return {}
    assert callable(sanitize)
    parsed: dict[str, list[str]] = {}
    for zone_id, value in raw_orders.items():
        if len(parsed) >= MAX_LAYOUTS:
            break
        if not isinstance(zone_id, str) or zone_id not in valid_zone_ids:
            continue
        if cleaned := sanitize(value):
            parsed[zone_id] = cleaned
    return parsed


def parse_zone_accessory_orders(
    raw: object, valid_zone_ids: Collection[str]
) -> dict[str, list[str]]:
    """Parse stored per-zone accessory orders, pruning deleted zones and empty lists."""
    return _parse_zone_entity_orders(
        raw, "zone_accessory_orders", valid_zone_ids, sanitize_accessory_order
    )


def parse_zone_automation_orders(
    raw: object, valid_zone_ids: Collection[str]
) -> dict[str, list[str]]:
    """Parse stored per-zone automation orders, pruning deleted zones and empty lists."""
    return _parse_zone_entity_orders(
        raw, "zone_automation_orders", valid_zone_ids, sanitize_automation_order
    )


def sanitize_scene_layout(
    value: object, valid_keys: Collection[str] | None = None
) -> dict[str, list[str]] | None:
    """
    Validate and normalize a zone scene layout (`{"order": [...]}`).

    Deduplicates keys while preserving order and drops keys not in `valid_keys` when supplied.
    Returns None when `value` is malformed.
    """
    if not isinstance(value, dict):
        return None
    raw_order = value.get("order")
    if not isinstance(raw_order, list):
        return None
    order = list(
        dict.fromkeys(
            item
            for item in raw_order
            if isinstance(item, str) and item and (valid_keys is None or item in valid_keys)
        )
    )
    return {"order": order}


def append_to_layout(layout: dict[str, list[str]], key: str) -> dict[str, list[str]]:
    """Return a layout copy with `key` appended to order."""
    candidate: dict[str, list[str]] = {
        "order": [*(item for item in layout["order"] if item != key), key],
    }
    cleaned = sanitize_scene_layout(candidate)
    assert cleaned is not None
    return cleaned


def drop_from_layout(layout: dict[str, list[str]], key: str) -> dict[str, list[str]]:
    """Return a layout copy with `key` removed from order."""
    valid = {item for item in layout["order"] if item != key}
    cleaned = sanitize_scene_layout(layout, valid)
    assert cleaned is not None
    return cleaned


def parse_dashboard_store(
    raw: object, valid_zone_ids: Collection[str]
) -> tuple[bool, dict[str, dict[str, list[str]]], list[str]]:
    """Parse stored dashboard settings, pruning deleted zones and malformed layouts and order."""
    if not isinstance(raw, dict):
        return False, {}, []
    added = raw.get("added") is True
    raw_layouts = raw.get("layouts")
    layouts: dict[str, dict[str, list[str]]] = {}
    if isinstance(raw_layouts, dict):
        for zone_id, value in raw_layouts.items():
            if len(layouts) >= MAX_LAYOUTS:
                break
            if not isinstance(zone_id, str) or zone_id not in valid_zone_ids:
                continue
            if (cleaned := sanitize_scene_layout(value)) is not None:
                layouts[zone_id] = cleaned
    raw_order = raw.get("room_order")
    room_order = (
        list(
            dict.fromkeys(
                zone_id
                for zone_id in raw_order
                if isinstance(zone_id, str) and zone_id in valid_zone_ids
            )
        )
        if isinstance(raw_order, list)
        else []
    )
    return added, layouts, room_order
