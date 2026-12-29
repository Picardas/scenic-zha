"""Dashboard store normalization, ordering parsers and scene image folder scanning."""

from __future__ import annotations

from collections.abc import Callable, Collection
import os
from pathlib import Path
import re
from typing import Final, TypeGuard
from urllib.parse import quote

MAX_LAYOUTS = 500
MAX_AUTOMATION_ORDER = 500
MAX_SCENE_IDS: Final[int] = 500
MAX_SCENE_IMAGES_PATH_LENGTH: Final[int] = 255
SCENE_IMAGE_EXTENSIONS: Final[tuple[str, ...]] = (".webp", ".avif", ".jpg", ".jpeg", ".png")
_ROUTINE_ENTITY_ID = re.compile(r"^(?:automation|script)\.(?!_)(?!.*__)[a-z0-9_]+(?<!_)$")
_ACCESSORY_ENTITY_ID = re.compile(r"^(?:automation|switch)\.(?!_)(?!.*__)[a-z0-9_]+(?<!_)$")
_IMAGE_PATH_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_IMAGE_STEM = re.compile(r"^[A-Za-z0-9_-]+$")
_URL_PREFIXES: Final[tuple[str, ...]] = ("/local/", "local/", "/www/", "www/")


def is_routine_entity_id(value: object) -> TypeGuard[str]:
    """Return whether `value` is a valid `automation.*` or `script.*` entity id."""
    return isinstance(value, str) and bool(_ROUTINE_ENTITY_ID.fullmatch(value))


def is_accessory_entity_id(value: object) -> TypeGuard[str]:
    """Return whether `value` is a valid `automation.*` or `switch.*` entity id."""
    return isinstance(value, str) and bool(_ACCESSORY_ENTITY_ID.fullmatch(value))


def _sanitize_entity_order(value: object, predicate: Callable[[object], bool]) -> list[str]:
    """Return deduplicated entity ids matching `predicate`, capped at `MAX_AUTOMATION_ORDER`."""
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(eid for eid in value if isinstance(eid, str) and predicate(eid)))[
        :MAX_AUTOMATION_ORDER
    ]


def sanitize_automation_order(value: object) -> list[str]:
    """Return deduplicated valid routine entity ids capped at `MAX_AUTOMATION_ORDER`."""
    return _sanitize_entity_order(value, is_routine_entity_id)


def sanitize_accessory_order(value: object) -> list[str]:
    """Return deduplicated valid accessory entity ids capped at `MAX_AUTOMATION_ORDER`."""
    return _sanitize_entity_order(value, is_accessory_entity_id)


def parse_automation_order(raw: object) -> list[str]:
    """Parse stored shared automation order, migrating legacy `zone_automation_orders`."""
    if not isinstance(raw, dict):
        return []
    if cleaned := sanitize_automation_order(raw.get("automation_order")):
        return cleaned
    legacy = raw.get("zone_automation_orders")
    if isinstance(legacy, dict):
        flattened: list[object] = []
        for value in legacy.values():
            if isinstance(value, list):
                flattened.extend(value)
        return sanitize_automation_order(flattened)
    return []


def merge_automation_order(
    current: Collection[str],
    subset: Collection[str],
    baseline: Collection[str] = (),
) -> list[str]:
    """Merge a reordered room slice into the shared order without demoting unseen items."""
    cleaned = sanitize_automation_order(list(subset))
    if not cleaned:
        return []
    seeded = list(dict.fromkeys([*current, *baseline, *cleaned]))
    subset_set = set(cleaned)
    replacement = iter(cleaned)
    return [next(replacement) if eid in subset_set else eid for eid in seeded][
        :MAX_AUTOMATION_ORDER
    ]


def parse_zone_accessory_orders(
    raw: object, valid_zone_ids: Collection[str]
) -> dict[str, list[str]]:
    """Parse stored per-zone accessory orders, pruning deleted zones and empty lists."""
    if not isinstance(raw, dict) or not isinstance(
        raw_orders := raw.get("zone_accessory_orders"), dict
    ):
        return {}
    parsed: dict[str, list[str]] = {}
    for zone_id, value in raw_orders.items():
        if len(parsed) >= MAX_LAYOUTS:
            break
        if not isinstance(zone_id, str) or zone_id not in valid_zone_ids:
            continue
        if cleaned := sanitize_accessory_order(value):
            parsed[zone_id] = cleaned
    return parsed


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
    )[:MAX_SCENE_IDS]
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
        )[:MAX_LAYOUTS]
        if isinstance(raw_order, list)
        else []
    )
    return added, layouts, room_order


def normalize_scene_images_path(value: object) -> str | None:
    """
    Validate and normalize a relative folder under Home Assistant's `www` directory.

    Returns None when blank or None. Strips optional `/local/` or `/www/` prefixes and
    outer slashes. Raises ValueError for traversal segments, schemes, or unsafe characters.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError("Scene images folder must be a string")
    raw = value.strip()
    if not raw:
        return None
    if len(raw) > MAX_SCENE_IMAGES_PATH_LENGTH:
        raise ValueError(
            f"Scene images folder must be at most {MAX_SCENE_IMAGES_PATH_LENGTH} characters"
        )
    if (
        "\\" in raw
        or "\x00" in raw
        or ":" in raw
        or raw.startswith("~")
        or raw.strip("/").lower() in ("local", "www")
    ):
        raise ValueError("Scene images folder must name a valid subfolder under /config/www")
    raw = next((raw.removeprefix(p) for p in _URL_PREFIXES if raw.startswith(p)), raw).strip("/")
    if not raw:
        raise ValueError("Scene images folder must name a subfolder under /config/www")
    segments = raw.split("/")
    for seg in segments:
        if not seg or seg.startswith(".") or not _IMAGE_PATH_SEGMENT.fullmatch(seg):
            raise ValueError(f"Invalid scene images folder segment: {seg!r}")
    return "/".join(segments)


def _resolve_scene_images_dir(www_root: Path, rel_path: str) -> Path | None:
    """Resolve `www_root / rel_path`, returning None when missing or outside `www_root`."""
    try:
        root = www_root.resolve()
        target = (www_root / rel_path).resolve()
    except OSError:
        return None
    if not target.is_relative_to(root) or not target.is_dir():
        return None
    return target


def _scene_image_mtime(entry: os.DirEntry[str], root: Path) -> int | None:
    """Return `entry`'s mtime in nanoseconds if it is a file within `root`, else None."""
    try:
        if entry.is_symlink():
            resolved = Path(entry.path).resolve()
            if not resolved.is_relative_to(root) or not resolved.is_file():
                return None
            return entry.stat().st_mtime_ns
        if not entry.is_file(follow_symlinks=False):
            return None
        return entry.stat(follow_symlinks=False).st_mtime_ns
    except OSError:
        return None


def scan_scene_images(www_root: Path, rel_path: str) -> dict[str, str]:
    """
    Scan `www_root / rel_path` for `<scene_key>.<ext>` images (executor thread only).

    Prefers `.webp` > `.avif` > `.jpg` > `.jpeg` > `.png`, then exact lowercase names,
    ignores `*_original.*` and hidden files, and rejects symlinks escaping `www_root`.
    """
    if (target := _resolve_scene_images_dir(www_root, rel_path)) is None:
        return {}
    try:
        root = www_root.resolve()
        best: dict[str, tuple[tuple[int, bool, str], str]] = {}
        url_dir = quote(rel_path, safe="/")
        with os.scandir(target) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                name_path = Path(entry.name)
                stem, ext_low = name_path.stem, name_path.suffix.lower()
                stem_key = stem.lower()
                if (
                    ext_low not in SCENE_IMAGE_EXTENSIONS
                    or stem_key.endswith("_original")
                    or not _IMAGE_STEM.fullmatch(stem)
                ):
                    continue
                if (mtime_ns := _scene_image_mtime(entry, root)) is None:
                    continue
                rank = SCENE_IMAGE_EXTENSIONS.index(ext_low)
                priority = (rank, entry.name != entry.name.lower(), entry.name)
                if stem_key not in best or priority < best[stem_key][0]:
                    best[stem_key] = (
                        priority,
                        f"/local/{url_dir}/{quote(entry.name)}?v={mtime_ns:x}",
                    )
    except OSError:
        return {}
    return {stem: url for stem, (_, url) in best.items()}
