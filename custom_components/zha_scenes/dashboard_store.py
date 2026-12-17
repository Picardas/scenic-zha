"""Dashboard store normalization and parsing for zone scene layouts and linked automations."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any, TypeGuard

from homeassistant.core import valid_entity_id

MAX_LAYOUTS = 500
MAX_AUTOMATIONS = 50
MAX_AUTOMATION_CONTROLS = 8
AUTOMATION_ENTITY_DOMAINS = frozenset({"automation", "script"})
AUTOMATION_CONTROL_DOMAINS = frozenset(
    {
        "input_datetime",
        "time",
        "input_number",
        "number",
        "input_boolean",
        "switch",
        "input_select",
        "select",
    }
)


def is_domain_entity_id(value: object, domains: Collection[str]) -> TypeGuard[str]:
    """Return whether `value` is a valid Home Assistant entity id in `domains`."""
    return isinstance(value, str) and valid_entity_id(value) and value.partition(".")[0] in domains


def sanitize_scene_layout(
    value: object, valid_keys: Collection[str] | None = None
) -> dict[str, list[str]] | None:
    """
    Validate and normalize a zone scene layout (`{order, hidden, more?}`).

    Deduplicates keys while preserving order, drops keys not in `valid_keys` when supplied,
    omits `"more"` unless explicitly saved as a list, and places `"more"` keys at the end of
    `"order"`. Returns None when `value` is malformed.
    """
    if not isinstance(value, dict):
        return None
    raw_order = value.get("order")
    raw_hidden = value.get("hidden")
    if not isinstance(raw_order, list) or not isinstance(raw_hidden, list):
        return None

    def _clean(items: list[object]) -> list[str]:
        return list(
            dict.fromkeys(
                item
                for item in items
                if isinstance(item, str) and item and (valid_keys is None or item in valid_keys)
            )
        )

    order = _clean(raw_order)
    hidden = _clean(raw_hidden)
    raw_more = value.get("more")
    if not isinstance(raw_more, list):
        return {"order": order, "hidden": hidden}
    behind = _clean(raw_more)
    return {
        "order": [*(key for key in order if key not in behind), *behind],
        "hidden": hidden,
        "more": behind,
    }


def append_visible_to_layout(layout: dict[str, list[str]], key: str) -> dict[str, list[str]]:
    """Return a layout copy with `key` appended visibly (not hidden and before any `more` keys)."""
    candidate: dict[str, list[str]] = {
        "order": [*(item for item in layout["order"] if item != key), key],
        "hidden": [item for item in layout["hidden"] if item != key],
    }
    if "more" in layout:
        candidate["more"] = [item for item in layout["more"] if item != key]
    cleaned = sanitize_scene_layout(candidate)
    assert cleaned is not None
    return cleaned


def drop_from_layout(layout: dict[str, list[str]], key: str) -> dict[str, list[str]]:
    """Return a layout copy with `key` removed from order, hidden and optional more."""
    valid = {item for values in layout.values() for item in values if item != key}
    cleaned = sanitize_scene_layout(layout, valid)
    assert cleaned is not None
    return cleaned


def parse_dashboard_store(
    raw: object, valid_zone_ids: Collection[str]
) -> tuple[bool, dict[str, dict[str, list[str]]]]:
    """Parse stored dashboard settings, pruning deleted zones and malformed layouts."""
    if not isinstance(raw, dict):
        return False, {}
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
    return added, layouts


def sanitize_dashboard_automations(value: object) -> list[dict[str, Any]] | None:
    """
    Validate and normalize linked dashboard automations and scripts.

    Returns None when `value` is not a sequence. Drops malformed entries, keeps unique valid
    `automation.*`/`script.*` entity IDs preserving first-seen order up to `MAX_AUTOMATIONS`,
    and normalizes optional `controls` to unique valid control entity IDs up to
    `MAX_AUTOMATION_CONTROLS`.
    """
    if not isinstance(value, Sequence) or isinstance(value, str | bytes):
        return None
    cleaned: list[dict[str, Any]] = []
    seen_entities: set[str] = set()
    for entry in value:
        if len(cleaned) >= MAX_AUTOMATIONS:
            break
        if not isinstance(entry, Mapping):
            continue
        entity_id = entry.get("entity_id")
        if (
            not is_domain_entity_id(entity_id, AUTOMATION_ENTITY_DOMAINS)
            or entity_id in seen_entities
        ):
            continue
        raw_controls = entry.get("controls")
        if isinstance(raw_controls, Sequence) and not isinstance(raw_controls, str | bytes):
            controls = list(
                dict.fromkeys(
                    ctrl
                    for ctrl in raw_controls
                    if is_domain_entity_id(ctrl, AUTOMATION_CONTROL_DOMAINS)
                )
            )[:MAX_AUTOMATION_CONTROLS]
        else:
            controls = []
        seen_entities.add(entity_id)
        cleaned.append({"entity_id": entity_id, "controls": controls})
    return cleaned


def parse_dashboard_automations(raw: object) -> list[dict[str, Any]]:
    """Parse stored linked dashboard automations, returning an empty list on malformed data."""
    if (
        isinstance(raw, dict)
        and (cleaned := sanitize_dashboard_automations(raw.get("automations"))) is not None
    ):
        return cleaned
    return []
