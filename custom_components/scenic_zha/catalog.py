"""Scene library lookup, key/kind resolution, labels, and built-in overrides."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError

from .builtin import (
    BUILTIN_EFFECT_KEYS,
    HUE_EFFECTS,
    SMART_SCENES,
    STANDARD_SCENES,
)
from .const import CONF_DEFAULT_SCENES, DOMAIN
from .library import (
    OfferedScene,
    apply_effect_settings,
    apply_palette_settings,
    apply_smart_settings,
    apply_standard_settings,
    available_scene_options,
    builtin_override_map,
    builtin_settings_map,
    by_name,
    is_library_key,
    match_scene_label,
    ordered_library_keys,
    ordered_zone_scenes,
    partition_zone_scenes,
)
from .models import (
    DEFAULT_ZONE_SCENES,
    SMART_SCENE_KEYS,
    BuiltinSceneOverrides,
    EffectScene,
    Lamp,
    Palette,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    StandardScene,
    ZoneConfig,
    effect_translation_key,
)

# canonical English fallbacks for routine/dimmer display names when HA runs in another locale
_ENGLISH_SCENE_ALIASES: Final[dict[str, str]] = {
    "natural light": "natural_light",
    "nightlight": "nightlight",
    "dimmed": "dimmed",
}


class SceneCatalog:
    """Resolves scene definitions, global/per-zone overrides, labels, and offered ordering."""

    def __init__(
        self,
        *,
        entry: ConfigEntry,
        zones: Mapping[str, ZoneConfig],
        palettes: Mapping[str, Palette],
        custom_smart_scenes: Mapping[str, SmartSceneSchedule],
        effects: Mapping[str, EffectScene],
        global_overrides: BuiltinSceneOverrides,
        names: Mapping[str, str],
    ) -> None:
        """
        Initialize the catalog bound to the manager's live library and zone maps.

        :param entry: Config entry holding `CONF_DEFAULT_SCENES`.
        :param zones: Live map of zone configs by zone id.
        :param palettes: Live map of built-in and custom palettes.
        :param custom_smart_scenes: Live map of custom 24hr smart scene schedules.
        :param effects: Live map of built-in and custom Hue effects.
        :param global_overrides: Live global built-in scene override container.
        :param names: Translated built-in scene names by id.
        """
        self._entry = entry
        self._zones = zones
        self._palettes = palettes
        self._custom_smart_scenes = custom_smart_scenes
        self._effects = effects
        self._global_overrides = global_overrides
        self._names = names

    @callback
    def zone_palette(self, zone: ZoneConfig | None, palette: Palette) -> Palette:
        """Apply global and per-zone overrides to a built-in palette."""
        if palette.source is not PaletteSource.BUILTIN:
            return palette
        resolved = palette
        if (global_set := self._global_overrides.palettes.get(palette.palette_id)) is not None:
            resolved = apply_palette_settings(resolved, global_set)
        if (
            zone is not None
            and (zone_set := zone.palette_settings.get(palette.palette_id)) is not None
        ):
            resolved = apply_palette_settings(resolved, zone_set)
        return resolved

    @callback
    def zone_effect(self, zone: ZoneConfig | None, effect: EffectScene) -> EffectScene:
        """Apply global and per-zone overrides to a built-in Hue effect (`xy` XOR `mireds`)."""
        if effect.source is not PaletteSource.BUILTIN:
            return effect
        resolved = effect
        if (global_set := self._global_overrides.effects.get(effect.key)) is not None:
            resolved = apply_effect_settings(resolved, global_set)
        if zone is not None and (zone_set := zone.effect_settings.get(effect.key)) is not None:
            resolved = apply_effect_settings(resolved, zone_set)
        return resolved

    @callback
    def zone_standard_scene(
        self, zone: ZoneConfig | None, scene: StandardScene
    ) -> tuple[StandardScene, bool]:
        """Apply global and per-zone overrides to a standard scene and return if CT changed."""
        resolved = scene
        ct_overridden = False
        if (global_set := self._global_overrides.standard_scenes.get(scene.key)) is not None:
            resolved, ct_overridden = apply_standard_settings(resolved, global_set)
        if zone is not None and (zone_set := zone.standard_settings.get(scene.key)) is not None:
            resolved, zone_ct = apply_standard_settings(resolved, zone_set)
            ct_overridden |= zone_ct
        return resolved, ct_overridden

    @callback
    def resolve_smart_schedule(
        self, key: str, zone: ZoneConfig | None = None
    ) -> SmartSceneSchedule | None:
        """Return the custom or globally/zone-resolved built-in smart scene schedule."""
        if (custom := self._custom_smart_scenes.get(key)) is not None:
            return custom
        if (builtin := SMART_SCENES.get(key)) is None:
            return None
        resolved = builtin
        if (global_set := self._global_overrides.smart_scenes.get(key)) is not None:
            resolved = apply_smart_settings(resolved, global_set)
        if zone is not None and (zone_set := zone.smart_scene_settings.get(key)) is not None:
            resolved = apply_smart_settings(resolved, zone_set)
        return resolved

    @callback
    def has_global_scene_override(self, key: str) -> bool:
        """Return whether a built-in scene has an active global override."""
        return (
            target := builtin_override_map(self._global_overrides, key, self._palettes)
        ) is not None and key in target[1]

    @callback
    def global_builtin_override_keys(self) -> list[str]:
        """Return keys of globally overridden built-in scenes in library order."""
        return [
            key
            for _, key, _ in self.available_scene_options()
            if self.has_global_scene_override(key)
        ]

    @callback
    def zone_custom_name(self, zone: ZoneConfig | None, key: str) -> str | None:
        """Return the room-local custom name override for a built-in scene on `zone`, or None."""
        if zone is None or (target := builtin_settings_map(zone, key, self._palettes)) is None:
            return None
        settings = target[1].get(key)
        return settings.name if settings is not None else None

    @callback
    def zone_has_scene_override(self, zone: ZoneConfig | None, key: str) -> bool:
        """Return whether a built-in scene has any active per-zone override on `zone`."""
        return zone is not None and (
            key in zone.scene_excluded_lamps
            or (
                (target := builtin_settings_map(zone, key, self._palettes)) is not None
                and key in target[1]
            )
        )

    @callback
    def scene_included_lamps(
        self, zone: ZoneConfig, lamps: Sequence[Lamp], scene_key: str | None
    ) -> list[Lamp]:
        """Return `lamps` minus any IEEEs excluded from `scene_key` in `zone`."""
        if scene_key is None or not (excluded := zone.excluded_lamps_for(scene_key)):
            return list(lamps)
        return [lamp for lamp in lamps if lamp.ieee not in excluded]

    @callback
    def smart_scene_names(self) -> dict[str, str]:
        """Return the names of the built-in and custom smart scenes by key."""
        custom = by_name(self._custom_smart_scenes.values())
        return {
            **{key: self._names.get(key, key) for key in SMART_SCENE_KEYS},
            **{schedule.key: schedule.name for schedule in custom},
        }

    @callback
    def standard_scene_names(self) -> dict[str, str]:
        """Return the names of the standard scenes by key, in Home Assistant's language."""
        return {key: self._names.get(key, key) for key in STANDARD_SCENES}

    @callback
    def effect_names(self) -> dict[str, str]:
        """Return the names of the built-in and custom Hue effects by key."""
        custom = by_name(
            effect for effect in self._effects.values() if effect.source is PaletteSource.CUSTOM
        )
        return {
            **{
                key: self._names.get(effect_translation_key(key), key)
                for key in BUILTIN_EFFECT_KEYS
            },
            **{effect.key: effect.name for effect in custom},
        }

    @callback
    def palette_name(self, palette: Palette) -> str:
        """Return the name to show for a palette, translated for a built-in one."""
        return self._names.get(palette.palette_id, palette.name)

    @callback
    def _resolved_palette_label(self, zone: ZoneConfig | None, palette: Palette) -> str:
        """Return the display label for `palette` on `zone`, honoring room-local renames."""
        if (custom_name := self.zone_custom_name(zone, palette.palette_id)) is not None:
            return custom_name
        return self.palette_name(palette)

    @callback
    def scene_label(self, zone: ZoneConfig | None, key: str) -> str | None:
        """
        Return the display name of any scene key on `zone` (or the shared library when None).

        Resolves smart scenes, standard scenes, saved scenes, Hue effects and palettes even when
        the scene is not individually offered on `zone` (such as a smart scene's slot target).
        """
        if (custom_name := self.zone_custom_name(zone, key)) is not None:
            return custom_name
        if key in SMART_SCENES or key in STANDARD_SCENES:
            return self._names.get(key, key)
        if (effect := self._effects.get(key)) is not None:
            return (
                effect.name
                if effect.source is PaletteSource.CUSTOM
                else self._names.get(effect_translation_key(key), key)
            )
        if (schedule := self._custom_smart_scenes.get(key)) is not None:
            return schedule.name
        if zone is not None:
            for captured in zone.captured_scenes:
                if captured.key == key:
                    return captured.name
        return (
            self.palette_name(palette) if (palette := self._palettes.get(key)) is not None else None
        )

    @callback
    def is_name_taken(
        self, name: str, exclude_key: str | None, zones: Iterable[ZoneConfig]
    ) -> bool:
        """Return whether a smart, standard, effect, palette or saved scene already uses `name`."""
        target = name.casefold()
        library_names = (
            *(label for key, label in self.smart_scene_names().items() if key != exclude_key),
            *(label for key, label in self.standard_scene_names().items() if key != exclude_key),
            *(label for key, label in self.effect_names().items() if key != exclude_key),
            *(
                self.palette_name(palette)
                for palette in self._palettes.values()
                if palette.palette_id != exclude_key
            ),
        )
        if any(other.casefold() == target for other in library_names):
            return True
        for zone in zones:
            if any(
                scene.key != exclude_key and scene.name.casefold() == target
                for scene in zone.captured_scenes
            ):
                return True
            for settings_map in (
                zone.smart_scene_settings,
                zone.standard_settings,
                zone.effect_settings,
                zone.palette_settings,
            ):
                if any(
                    key != exclude_key
                    and settings.name is not None
                    and settings.name.casefold() == target
                    for key, settings in settings_map.items()
                ):
                    return True
        return False

    @callback
    def is_scene_in_smart_schedules(self, scene_key: str) -> bool:
        """Return whether `scene_key` is a slot of a custom, global, or room smart scene."""
        return (
            any(
                slot.scene_key == scene_key
                for schedule in self._custom_smart_scenes.values()
                for slot in schedule.slots
            )
            or any(
                slot.scene_key == scene_key
                for settings in self._global_overrides.smart_scenes.values()
                if settings.slots is not None
                for slot in settings.slots
            )
            or any(
                slot.scene_key == scene_key
                for zone in self._zones.values()
                for settings in zone.smart_scene_settings.values()
                if settings.slots is not None
                for slot in settings.slots
            )
        )

    @callback
    def resolve_effect_preset(
        self, zone: ZoneConfig, key: str, color_preset: int | None
    ) -> tuple[str, int | None]:
        """Validate an effect's colour preset and remap offered preset keys."""
        if color_preset is None:
            return key, None
        effect = self._effects[key]
        if effect.source is PaletteSource.CUSTOM or not 1 <= color_preset <= len(
            HUE_EFFECTS[effect.base].chips
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_color_preset"
            )
        target_key = effect.base if color_preset == 1 else f"{effect.base}:{color_preset}"
        if target_key in zone.effects:
            return target_key, None
        return key, color_preset

    @callback
    def zone_palettes(self, zone: ZoneConfig) -> list[Palette]:
        """Return the palettes a zone offers, resolved for `zone` and sorted by label."""
        palettes = [
            self.zone_palette(zone, self._palettes[p])
            for p in dict.fromkeys(zone.palettes)
            if p in self._palettes
        ]
        return sorted(
            palettes, key=lambda palette: self._resolved_palette_label(zone, palette).casefold()
        )

    @callback
    def resolve_scene_kind(self, zone: ZoneConfig | None, key: str) -> SceneKind | None:
        """
        Return what kind of scene a key names in a zone (or the shared library when None).

        :return: None for a key that names no scene, like a deleted saved scene or palette.
        """
        if key in SMART_SCENES or key in self._custom_smart_scenes:
            return SceneKind.SMART
        if key in STANDARD_SCENES:
            return SceneKind.STANDARD
        if zone is not None and any(captured.key == key for captured in zone.captured_scenes):
            return SceneKind.SAVED
        if key in self._effects:
            return SceneKind.EFFECT
        if key in self._palettes:
            return SceneKind.PALETTE
        return None

    @callback
    def resolve_scene_key(self, zone: ZoneConfig | None, scene: str) -> str | None:
        """
        Resolve a scene key or display name into a canonical key for `zone` (or shared library).

        Checks canonical keys first, then zone-offered and saved labels (exact before
        case-insensitive), then shared library labels, and finally English aliases.
        """
        raw = scene.strip()
        if not raw:
            return None
        if self.resolve_scene_kind(zone, raw) is not None:
            return raw
        raw_folded = raw.casefold()
        sources: tuple[Iterable[tuple[str, str]], ...] = (
            (
                ((item.key, item.label) for item in self.zone_ordered_scenes(zone)),
                ((captured.key, captured.name) for captured in zone.captured_scenes),
            )
            if zone is not None
            else ()
        ) + (((key, label) for _kind, key, label in self.available_scene_options()),)
        for pairs in sources:
            if (match := match_scene_label(pairs, raw, raw_folded)) is not None:
                return match
        if (alias := _ENGLISH_SCENE_ALIASES.get(raw_folded)) is not None and (
            self.resolve_scene_kind(zone, alias) is not None
        ):
            return alias
        return None

    @callback
    def zone_ordered_scenes(self, zone: ZoneConfig) -> list[OfferedScene]:
        """
        Return the scenes a zone offers, in the order every view lists them.

        Smart scenes in the order of `SMART_SCENE_KEYS`, then standard scenes in the order of the
        Hue app, then saved scenes, then native Hue effects in `BUILTIN_EFFECT_KEYS` order
        followed by custom effects by name, then palettes by name. Labels that would clash,
        ignoring case, get the kind of their scene appended, so the zone's select lists every
        scene.
        """
        return ordered_zone_scenes(
            zone,
            smart_names=self.smart_scene_names(),
            standard_names=self.standard_scene_names(),
            effect_names=self.effect_names(),
            custom_smart_scenes=self._custom_smart_scenes,
            effects=self._effects,
            zone_palettes=self.zone_palettes(zone),
            custom_name=lambda key: self.zone_custom_name(zone, key),
            palette_label=lambda palette: self._resolved_palette_label(zone, palette),
        )

    @callback
    def available_scene_options(self) -> list[tuple[SceneKind, str, str]]:
        """
        Return the scenes of the library a zone can offer, as kind, key and label.

        Smart scenes in the order of `SMART_SCENE_KEYS`, then standard scenes in the order of the
        Hue app, then built-in Hue effects in `BUILTIN_EFFECT_KEYS` order and custom effects by
        name, then palettes by name; saved scenes belong to a zone and are left out.
        """
        return available_scene_options(
            smart_names=self.smart_scene_names(),
            standard_names=self.standard_scene_names(),
            effect_names=self.effect_names(),
            effects=self._effects,
            palettes=self._palettes,
            palette_name=self.palette_name,
        )

    @callback
    def is_library_key(self, key: str) -> bool:
        """Return whether `key` identifies a scene in the shared library."""
        return is_library_key(key, self._custom_smart_scenes, self._effects, self._palettes)

    @callback
    def ordered_library_keys(self, chosen: Sequence[str]) -> list[str]:
        """Return valid library keys from `chosen`, deduplicated in the given order."""
        return ordered_library_keys(
            chosen, self._custom_smart_scenes, self._effects, self._palettes
        )

    @callback
    def default_zone_scenes(self) -> list[str]:
        """Return the configured default scenes (in order) for newly added or reset zones."""
        raw = self._entry.options.get(CONF_DEFAULT_SCENES)
        if not isinstance(raw, list):
            return list(DEFAULT_ZONE_SCENES)
        return self.ordered_library_keys([item for item in raw if isinstance(item, str)])

    @callback
    def partition_zone_scenes(self, zone: ZoneConfig, chosen: Sequence[str]) -> None:
        """Set the smart scenes, standard scenes, effects and palettes a zone offers."""
        partition_zone_scenes(
            zone, chosen, self._custom_smart_scenes, self._effects, self._palettes
        )
