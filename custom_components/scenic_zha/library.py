"""Pure library parsing, built-in settings lookup, scene ordering, and label helpers."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass, replace
import logging
from typing import Any, Final, Literal

from .builtin import (
    BUILTIN_EFFECT_KEYS,
    BUILTIN_EFFECT_SCENES,
    SMART_SCENES,
    STANDARD_SCENES,
)
from .const import MAX_CUSTOM_EFFECTS, MAX_CUSTOM_PALETTES, MAX_CUSTOM_SMART_SCENES
from .models import (
    DEFAULT_SMART_TRANSITION,
    MAX_NAME_LENGTH,
    SMART_SCENE_KEYS,
    BuiltinSceneOverrides,
    EffectScene,
    EffectSettings,
    LampScene,
    Palette,
    PaletteSettings,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSettings,
    StandardScene,
    StandardSceneSettings,
    ZoneConfig,
    ZoneStateRecord,
    smart_schedule_error,
    valid_raw_slot_ints,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class OfferedScene:
    """
    A scene a zone offers.

    :param kind: What kind of scene it is.
    :param key: Key of the scene: of a built-in or custom 24-hour smart scene, standard scene,
        saved scene or Hue effect, or id of a palette.
    :param label: Name the zone's select lists it by, unique in the zone.
    :param custom_name: Own name of a custom 24-hour smart scene, custom palette, saved scene or
        room-renamed built-in scene; other scenes show their translated name.
    """

    kind: SceneKind
    key: str
    label: str
    custom_name: str | None = None


type SceneAttr = Literal["palettes", "smart_scenes", "effects", "standard_scenes"]
SETTINGS_ATTR_BY_SCENE_ATTR: Final[dict[SceneAttr, str]] = {
    "effects": "effect_settings",
    "palettes": "palette_settings",
    "standard_scenes": "standard_settings",
    "smart_scenes": "smart_scene_settings",
}
SETTINGS_TYPE_BY_ATTR: Final[dict[SceneAttr, type[BuiltinSceneSettings]]] = {
    "effects": EffectSettings,
    "palettes": PaletteSettings,
    "standard_scenes": StandardSceneSettings,
    "smart_scenes": SmartSceneSettings,
}
type BuiltinSceneSettings = (
    EffectSettings | PaletteSettings | StandardSceneSettings | SmartSceneSettings
)


def _builtin_scene_attr(key: str, palettes: Mapping[str, Palette]) -> SceneAttr | None:
    """Return the category attribute for a built-in scene key, else None."""
    if key in SMART_SCENES:
        return "smart_scenes"
    if key in STANDARD_SCENES:
        return "standard_scenes"
    if key in BUILTIN_EFFECT_SCENES:
        return "effects"
    if (palette := palettes.get(key)) is not None and palette.source is PaletteSource.BUILTIN:
        return "palettes"
    return None


def builtin_settings_map(
    zone: ZoneConfig,
    key: str,
    palettes: Mapping[str, Palette],
) -> tuple[SceneAttr, dict[str, Any]] | None:
    """Return `(zone_attr, settings_map)` for a built-in scene key on `zone`, else None."""
    if (attr := _builtin_scene_attr(key, palettes)) is None:
        return None
    settings_map: dict[str, Any] = getattr(zone, SETTINGS_ATTR_BY_SCENE_ATTR[attr])
    return attr, settings_map


def builtin_override_map(
    overrides: BuiltinSceneOverrides,
    key: str,
    palettes: Mapping[str, Palette],
) -> tuple[SceneAttr, dict[str, Any]] | None:
    """Return `(attr, settings_map)` for a built-in scene key in `overrides`, else None."""
    if (attr := _builtin_scene_attr(key, palettes)) is None:
        return None
    settings_map: dict[str, Any] = getattr(overrides, attr)
    return attr, settings_map


def apply_palette_settings(palette: Palette, settings: PaletteSettings) -> Palette:
    """Return `palette` with `settings` layered on top."""
    return replace(
        palette,
        colors=list(settings.colors) if settings.colors is not None else list(palette.colors),
        speed=settings.speed if settings.speed is not None else palette.speed,
        color_temperature=(
            settings.color_temperature if settings.has_ct else palette.color_temperature
        ),
        name=settings.name if settings.name is not None else palette.name,
    )


def apply_effect_settings(effect: EffectScene, settings: EffectSettings) -> EffectScene:
    """Return `effect` with `settings` layered on top (`xy` XOR `mireds`)."""
    if settings.mireds is not None:
        xy: tuple[float, float] | None = None
        mireds: int | None = settings.mireds
    elif settings.xy is not None:
        xy = settings.xy
        mireds = None
    else:
        xy, mireds = effect.xy, effect.mireds
    return replace(
        effect,
        xy=xy,
        mireds=mireds,
        brightness=(settings.brightness if settings.brightness is not None else effect.brightness),
        speed=settings.speed if settings.speed is not None else effect.speed,
        name=settings.name if settings.name is not None else effect.name,
    )


def apply_standard_settings(
    scene: StandardScene, settings: StandardSceneSettings
) -> tuple[StandardScene, bool]:
    """Return `(resolved, ct_overridden)` with `settings` layered on top of `scene`."""
    ct_overridden = settings.mireds is not None or settings.xy is not None or settings.clear_xy
    if settings.clear_xy:
        xy: tuple[float, float] | None = None
    elif settings.xy is not None:
        xy = settings.xy
    else:
        xy = scene.xy
    resolved = replace(
        scene,
        brightness=settings.brightness if settings.brightness is not None else scene.brightness,
        mireds=settings.mireds if settings.mireds is not None else scene.mireds,
        xy=xy,
    )
    return resolved, ct_overridden


def apply_smart_settings(
    schedule: SmartSceneSchedule, settings: SmartSceneSettings
) -> SmartSceneSchedule:
    """Return `schedule` with `settings` layered on top."""
    return replace(
        schedule,
        slots=settings.slots if settings.slots is not None else schedule.slots,
        transition=(
            settings.transition if settings.transition is not None else schedule.transition
        ),
        name=settings.name if settings.name is not None else schedule.name,
    )


def effect_signature(
    effect: EffectScene,
) -> tuple[tuple[float, float] | None, int | None, float, float | None]:
    """Return the comparable lamp-output signature of an `EffectScene`."""
    return (effect.xy, effect.mireds, effect.brightness, effect.speed)


def strip_zone_non_name_override(zone: ZoneConfig, scene_key: str, attr: SceneAttr) -> bool:
    """Clear non-name per-room overrides for `scene_key`, preserving any room-local name."""
    settings_map: dict[str, Any] = getattr(zone, SETTINGS_ATTR_BY_SCENE_ATTR[attr])
    if (existing := settings_map.get(scene_key)) is None:
        return False
    if existing.name is None:
        settings_map.pop(scene_key, None)
        return True
    name_only = SETTINGS_TYPE_BY_ATTR[attr](name=existing.name)
    if existing == name_only:
        return False
    settings_map[scene_key] = name_only
    return True


def drop_zone_attr_key(zone: ZoneConfig, key: str, attr: SceneAttr | None) -> bool:
    """Remove `key` from `zone.<attr>` and any matching per-zone settings; return if changed."""
    if attr is None:
        return False
    changed = False
    current: list[str] = getattr(zone, attr)
    if key in current:
        setattr(zone, attr, [item for item in current if item != key])
        changed = True
    settings_map: dict[str, Any] = getattr(zone, SETTINGS_ATTR_BY_SCENE_ATTR[attr])
    if settings_map.pop(key, None) is not None:
        changed = True
    return changed


def zone_stored_scene_ids(
    zone: ZoneConfig,
    custom_smart_scenes: Mapping[str, SmartSceneSchedule] | None = None,
    global_smart_settings: Mapping[str, SmartSceneSettings] | None = None,
) -> set[int]:
    """Return the ZCL scene ids of the standard and saved scenes a zone stores in its lamps."""
    custom = custom_smart_scenes or {}
    global_smart = global_smart_settings or {}
    smart_standard_ids: set[int] = set()
    for smart_key in zone.smart_scenes:
        override = zone.smart_scene_settings.get(smart_key)
        global_override = global_smart.get(smart_key)
        schedule = custom.get(smart_key, SMART_SCENES.get(smart_key))
        if override is not None and override.slots is not None:
            slots = override.slots
        elif global_override is not None and global_override.slots is not None:
            slots = global_override.slots
        else:
            slots = schedule.slots if schedule is not None else ()
        smart_standard_ids.update(
            STANDARD_SCENES[slot.scene_key].scene_id
            for slot in slots
            if slot.scene_key in STANDARD_SCENES
        )
    return (
        {STANDARD_SCENES[key].scene_id for key in zone.standard_scenes if key in STANDARD_SCENES}
        | smart_standard_ids
        | {scene.scene_id for scene in zone.captured_scenes}
    )


def parse_custom_palettes(raw: object, builtin_ids: Collection[str] = ()) -> dict[str, Palette]:
    """Defensively parse stored custom palettes, skipping and logging malformed entries."""
    if not isinstance(raw, list):
        return {}
    reserved = {*SMART_SCENES, *STANDARD_SCENES, *BUILTIN_EFFECT_SCENES, *builtin_ids}
    palettes: dict[str, Palette] = {}
    for item in raw:
        if len(palettes) >= MAX_CUSTOM_PALETTES:
            break
        if not isinstance(item, dict):
            _LOGGER.warning("Skipping malformed stored palette entry: %r", item)
            continue
        try:
            palette = Palette.from_dict(item)
        except (KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Skipping malformed stored palette entry: %s", err)
            continue
        if palette.source is not PaletteSource.CUSTOM or palette.palette_id in reserved:
            _LOGGER.warning(
                "Skipping invalid or colliding stored palette id: %r", palette.palette_id
            )
            continue
        palettes[palette.palette_id] = palette
    return palettes


def _parse_one_custom_effect(item: object) -> EffectScene | None:
    """Parse one stored custom Hue effect entry, returning None if malformed."""
    if not isinstance(item, dict):
        return None
    key = item.get("key")
    if (
        not isinstance(key, str)
        or key in SMART_SCENES
        or key in STANDARD_SCENES
        or key in BUILTIN_EFFECT_SCENES
    ):
        return None
    try:
        return EffectScene.from_dict(item)
    except KeyError, TypeError, ValueError:
        return None


def parse_custom_effects(raw: object) -> dict[str, EffectScene]:
    """Defensively parse stored custom Hue effects, skipping malformed entries."""
    if not isinstance(raw, list):
        return {}
    effects: dict[str, EffectScene] = {}
    seen_names: set[str] = set()
    for item in raw:
        if len(effects) >= MAX_CUSTOM_EFFECTS:
            break
        if (effect := _parse_one_custom_effect(item)) is None:
            continue
        folded_name = effect.name.casefold()
        if effect.key in effects or folded_name in seen_names:
            continue
        seen_names.add(folded_name)
        effects[effect.key] = effect
    return effects


def _parse_one_custom_smart_scene(item: object) -> SmartSceneSchedule | None:
    """Parse one stored custom smart scene schedule, returning None if malformed."""
    if not isinstance(item, dict):
        return None
    key = item.get("key")
    raw_slots = item.get("slots")
    raw_transition = item.get("transition", DEFAULT_SMART_TRANSITION)
    if (
        not isinstance(key, str)
        or not key.startswith("smart:")
        or len(key) <= len("smart:")
        or key in SMART_SCENES
        or key in STANDARD_SCENES
        or key in BUILTIN_EFFECT_SCENES
        or not isinstance(raw_slots, list | tuple)
        or not all(isinstance(slot, dict) and valid_raw_slot_ints(slot) for slot in raw_slots)
        or isinstance(raw_transition, bool)
        or not isinstance(raw_transition, int)
    ):
        return None
    try:
        schedule = SmartSceneSchedule.from_dict(item)
    except KeyError, TypeError, ValueError:
        return None
    if (
        not schedule.name.strip()
        or len(schedule.name) > MAX_NAME_LENGTH
        or smart_schedule_error(schedule.slots, schedule.transition) is not None
    ):
        return None
    return schedule


def parse_custom_smart_scenes(raw: object) -> dict[str, SmartSceneSchedule]:
    """Defensively parse stored custom shared smart scenes, skipping malformed entries."""
    if not isinstance(raw, list):
        return {}
    schedules: dict[str, SmartSceneSchedule] = {}
    seen_names: set[str] = set()
    for item in raw:
        if len(schedules) >= MAX_CUSTOM_SMART_SCENES:
            break
        if (schedule := _parse_one_custom_smart_scene(item)) is None:
            continue
        folded_name = schedule.name.strip().casefold()
        if schedule.key in schedules or folded_name in seen_names:
            continue
        seen_names.add(folded_name)
        schedules[schedule.key] = schedule
    return schedules


def parse_zone_records(raw: object, valid_zone_ids: AbstractSet[str]) -> dict[str, ZoneStateRecord]:
    """Parse stored zone state records, dropping deleted zones."""
    zones_data = raw if isinstance(raw, dict) else {}
    return {
        zone_id: ZoneStateRecord.from_dict(record)
        for zone_id, record in zones_data.items()
        if isinstance(zone_id, str) and zone_id in valid_zone_ids
    }


def parse_lamp_scenes(raw: object, valid_zone_ids: AbstractSet[str]) -> dict[str, LampScene]:
    """Parse stored per-lamp Own Scenes, dropping malformed or deleted-zone entries."""
    lamp_data = raw if isinstance(raw, dict) else {}
    return {
        ieee: scene
        for ieee, entry in lamp_data.items()
        if isinstance(ieee, str)
        and (scene := LampScene.from_dict(entry)) is not None
        and scene.zone_id in valid_zone_ids
    }


def by_name[T: (EffectScene, SmartSceneSchedule)](items: Iterable[T]) -> list[T]:
    """Return `items` sorted by name, ignoring case."""
    return sorted(items, key=lambda item: item.name.casefold())


def match_scene_label(pairs: Iterable[tuple[str, str]], raw: str, raw_folded: str) -> str | None:
    """Return the key matching `raw` exactly, or the first case-insensitive match."""
    folded_match: str | None = None
    for key, label in pairs:
        if label == raw:
            return key
        if folded_match is None and label.casefold() == raw_folded:
            folded_match = key
    return folded_match


def _unique_labels(scenes: list[OfferedScene]) -> list[OfferedScene]:
    """
    Return the scenes with labels that are unique ignoring case, keeping their order.

    A label shared by several scenes gets the kind of each appended, and a number when that
    still clashes; other labels stay as they are.
    """
    counts = Counter(scene.label.casefold() for scene in scenes)
    taken = {label for label, count in counts.items() if count == 1}
    unique: list[OfferedScene] = []
    for scene in scenes:
        if counts[scene.label.casefold()] == 1:
            unique.append(scene)
            continue
        label = f"{scene.label} ({scene.kind.value})"
        number = 1
        while label.casefold() in taken:
            number += 1
            label = f"{scene.label} ({scene.kind.value} {number})"
        taken.add(label.casefold())
        unique.append(replace(scene, label=label))
    return unique


def ordered_effect_keys(
    effects: Mapping[str, EffectScene], allowed: AbstractSet[str] | None = None
) -> list[str]:
    """Return effect keys in canonical built-in order followed by custom effects by name."""
    builtin = [key for key in BUILTIN_EFFECT_KEYS if allowed is None or key in allowed]
    custom = by_name(
        effect
        for effect in effects.values()
        if effect.source is PaletteSource.CUSTOM and (allowed is None or effect.key in allowed)
    )
    return [*builtin, *(effect.key for effect in custom)]


def is_library_key(
    key: str,
    custom_smart_scenes: Mapping[str, SmartSceneSchedule],
    effects: Mapping[str, EffectScene],
    palettes: Mapping[str, Palette],
) -> bool:
    """Return whether `key` identifies a scene in the shared library."""
    return (
        key in SMART_SCENES
        or key in custom_smart_scenes
        or key in STANDARD_SCENES
        or key in effects
        or key in palettes
    )


def ordered_library_keys(
    chosen: Sequence[str],
    custom_smart_scenes: Mapping[str, SmartSceneSchedule],
    effects: Mapping[str, EffectScene],
    palettes: Mapping[str, Palette],
) -> list[str]:
    """Return valid library keys from `chosen`, deduplicated in the given order."""
    return [
        key
        for key in dict.fromkeys(chosen)
        if is_library_key(key, custom_smart_scenes, effects, palettes)
    ]


def partition_zone_scenes(
    zone: ZoneConfig,
    chosen: Sequence[str],
    custom_smart_scenes: Mapping[str, SmartSceneSchedule],
    effects: Mapping[str, EffectScene],
    palettes: Mapping[str, Palette],
) -> None:
    """Set the smart scenes, standard scenes, effects and palettes a zone offers."""
    chosen_set = set(chosen)
    custom_smart = by_name(
        schedule for key, schedule in custom_smart_scenes.items() if key in chosen_set
    )
    zone.smart_scenes = [
        *(key for key in SMART_SCENE_KEYS if key in chosen_set),
        *(schedule.key for schedule in custom_smart),
    ]
    zone.standard_scenes = [key for key in STANDARD_SCENES if key in chosen_set]
    zone.effects = ordered_effect_keys(effects, chosen_set)
    non_palette = {*zone.smart_scenes, *zone.standard_scenes, *zone.effects}
    zone.palettes = [
        key for key in dict.fromkeys(chosen) if key in palettes and key not in non_palette
    ]
    for attr, settings_attr in SETTINGS_ATTR_BY_SCENE_ATTR.items():
        offered = set(getattr(zone, attr))
        settings_map: dict[str, Any] = getattr(zone, settings_attr)
        pruned = {
            skey: settings
            for skey, settings in settings_map.items()
            if skey in offered
            and (found := builtin_settings_map(zone, skey, palettes)) is not None
            and found[0] == attr
        }
        setattr(zone, settings_attr, pruned)


def ordered_zone_scenes(
    zone: ZoneConfig,
    *,
    smart_names: Mapping[str, str],
    standard_names: Mapping[str, str],
    effect_names: Mapping[str, str],
    custom_smart_scenes: Mapping[str, SmartSceneSchedule],
    effects: Mapping[str, EffectScene],
    zone_palettes: Sequence[Palette],
    custom_name: Callable[[str], str | None],
    palette_label: Callable[[Palette], str],
) -> list[OfferedScene]:
    """Return the scenes a zone offers in canonical display order with unique labels."""
    offered_custom_smart = by_name(
        schedule
        for key in dict.fromkeys(zone.smart_scenes)
        if (schedule := custom_smart_scenes.get(key)) is not None
    )
    scenes = [
        *(
            OfferedScene(SceneKind.SMART, key, custom or smart_names[key], custom)
            for key in SMART_SCENE_KEYS
            if key in zone.smart_scenes
            for custom in (custom_name(key),)
        ),
        *(
            OfferedScene(SceneKind.SMART, schedule.key, schedule.name, schedule.name)
            for schedule in offered_custom_smart
        ),
        *(
            OfferedScene(SceneKind.STANDARD, key, custom or standard_names[key], custom)
            for key in STANDARD_SCENES
            if key in zone.standard_scenes
            for custom in (custom_name(key),)
        ),
        *(
            OfferedScene(SceneKind.SAVED, scene.key, scene.name, scene.name)
            for scene in zone.captured_scenes
        ),
        *(
            OfferedScene(
                SceneKind.EFFECT,
                key,
                custom or effect_names[key],
                effect.name if effect.source is PaletteSource.CUSTOM else custom,
            )
            for key in ordered_effect_keys(effects, set(zone.effects))
            for effect in (effects[key],)
            for custom in (custom_name(key),)
        ),
        *(
            OfferedScene(
                SceneKind.PALETTE,
                palette.palette_id,
                palette_label(palette),
                palette.name if palette.source is PaletteSource.CUSTOM else custom,
            )
            for palette in zone_palettes
            for custom in (custom_name(palette.palette_id),)
        ),
    ]
    return _unique_labels(scenes)


def available_scene_options(
    *,
    smart_names: Mapping[str, str],
    standard_names: Mapping[str, str],
    effect_names: Mapping[str, str],
    effects: Mapping[str, EffectScene],
    palettes: Mapping[str, Palette],
    palette_name: Callable[[Palette], str],
) -> list[tuple[SceneKind, str, str]]:
    """Return the scenes of the library a zone can offer, as `(kind, key, label)`."""
    sorted_palettes = sorted(
        palettes.values(), key=lambda palette: palette_name(palette).casefold()
    )
    return [
        *((SceneKind.SMART, key, name) for key, name in smart_names.items()),
        *((SceneKind.STANDARD, key, name) for key, name in standard_names.items()),
        *((SceneKind.EFFECT, key, effect_names[key]) for key in ordered_effect_keys(effects)),
        *(
            (SceneKind.PALETTE, palette.palette_id, palette_name(palette))
            for palette in sorted_palettes
        ),
    ]


def merge_rooms(
    zones: Mapping[str, ZoneConfig],
    found: Mapping[str, ZoneConfig],
    known: AbstractSet[str],
) -> dict[str, ZoneConfig]:
    """
    Return the zones that fit the rooms ZHA has, in stored order, new rooms last.

    A stored zone of a found room keeps its data and takes the found light entity. One of a room
    that is known but not found yet is kept as it is; one of any other room is dropped.
    """
    merged = {
        zone_id: replace(zone, entity_id=found[zone_id].entity_id) if zone_id in found else zone
        for zone_id, zone in zones.items()
        if zone_id in found or zone_id in known
    }
    return {**merged, **{zone_id: zone for zone_id, zone in found.items() if zone_id not in zones}}
