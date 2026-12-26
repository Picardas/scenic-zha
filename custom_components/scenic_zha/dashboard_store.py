"""Dashboard store normalization and parsing for zone scene layouts and room order."""

from __future__ import annotations

from collections.abc import Collection

MAX_LAYOUTS = 500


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
