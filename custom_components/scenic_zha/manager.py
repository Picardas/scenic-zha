"""Runtime of the integration: palette library, zones and activation of their scenes."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
import contextlib
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
import logging
from types import MappingProxyType
from typing import Any, Final

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    COLOR_MODES_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import (
    Context,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.color import (
    color_temperature_kelvin_to_mired,
    color_temperature_mired_to_kelvin,
)
from homeassistant.util.ulid import ulid_now

from .builtin import (
    BUILTIN_EFFECT_KEYS,
    BUILTIN_EFFECT_SCENES,
    CT_SUPPORTED_EFFECTS,
    HUE_EFFECTS,
    SMART_SCENES,
    STANDARD_SCENES,
    async_builtin_palettes,
    async_scene_names,
)
from .const import (
    CONF_AUTOMATIONS_LABEL,
    CONF_CORRECTIONS,
    CONF_DEFAULT_SCENES,
    CONF_SCENE_IMAGES_PATH,
    CONF_ZONES,
    DOMAIN,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
    SIGNAL_ZONE_ACTIVATED,
    SIGNAL_ZONE_CLEARED,
    SIGNAL_ZONE_LAMPS_UPDATED,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from .dashboard_state import DashboardState
from .dashboard_store import normalize_scene_images_path, scan_scene_images
from .engine import (
    CAPTURED_SCENE_IDS,
    SCENE_TRANSITION,
    ActivationOutcome,
    LampTarget,
    PaletteContent,
    SceneCache,
    SceneEngine,
    TransportError,
    assign_targets,
    corrected_mireds,
)
from .health import LampHealthTracker
from .library import (
    SETTINGS_TYPE_BY_ATTR,
    BuiltinSceneSettings,
    OfferedScene,
    SceneAttr,
    apply_effect_settings,
    apply_palette_settings,
    apply_smart_settings,
    apply_standard_settings,
    available_scene_options,
    builtin_override_map,
    builtin_settings_map,
    by_name,
    drop_zone_attr_key,
    effect_signature,
    is_library_key,
    match_scene_label,
    merge_rooms,
    ordered_library_keys,
    ordered_zone_scenes,
    parse_custom_effects,
    parse_custom_palettes,
    parse_custom_smart_scenes,
    parse_lamp_scenes,
    parse_zone_records,
    partition_zone_scenes,
    strip_zone_non_name_override,
    zone_stored_scene_ids,
)
from .models import (
    DEFAULT_ZONE_SCENES,
    SMART_SCENE_KEYS,
    BuiltinSceneOverrides,
    CapturedScene,
    ColorTemperature,
    EffectColorChip,
    EffectScene,
    EffectSettings,
    HueEffect,
    Lamp,
    LampKind,
    LampScene,
    LampState,
    Palette,
    PaletteColor,
    PaletteSettings,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSettings,
    StandardScene,
    StandardSceneSettings,
    ZoneConfig,
    ZoneStateRecord,
    effect_translation_key,
    resolve_effect_speed,
)
from .preview import PreviewRunner, captured_content
from .protocol import (
    MAX_LEVEL,
    GradientSceneContent,
    SceneContent,
    StaticSceneContent,
    deciseconds,
    hue_effect_payload,
    level_from_percent,
    nearest_planckian_mireds,
    planckian_xy,
)
from .smart_scenes import (
    ALLOWED_SMART_SLOT_KINDS,
    CATCHUP_SUPPRESS_SECONDS,
    CATCHUP_TRANSITION_SECONDS,
    SmartSceneRunner,
)
from .tracker import (
    FADE_POLL_MIN_TRANSITION,
    FadePoller,
    ZoneStateTracker,
    expected_lamps,
    zone_is_definitely_off,
)
from .zigbee import (
    ZhaSceneTransport,
    async_find_rooms,
    async_zha_ready,
    async_zone_lamps,
    async_zone_plugs,
    entity_area_id,
    send_failed,
)

_LOGGER = logging.getLogger(__name__)

type _ZoneSignature = tuple[
    str | None,
    str | None,
    tuple[tuple[str, str | None], ...],
    tuple[str, ...],
]

SAVE_DELAY: Final = 5
# longest wait for the starts in flight when the entry unloads, in seconds
SHUTDOWN_DRAIN: Final = 10
# lowest brightness sent through `light.turn_on` (see `_ha_brightness`)
MIN_LIGHT_TURN_ON_BRIGHTNESS: Final = 2
# cap concurrent `light.turn_on`/`turn_off` calls so previews and fallbacks do not flood ZHA
_MAX_CONCURRENT_TURN_ON: Final = 4
# ids of the standard and saved scenes, stored under the zone's group
ZONE_SCENE_IDS: Final[list[int]] = [
    *(scene.scene_id for scene in STANDARD_SCENES.values()),
    *CAPTURED_SCENE_IDS,
]
# optional additive store keys (absent keys load as empty defaults): zone records, active
# 0xFC03 effect lamp/base maps, dashboard state, custom smart scenes/effects, lamp Own Scenes,
# and global built-in overrides
STORE_KEY_ZONES: Final = "zones"
STORE_KEY_EFFECT_LAMPS: Final = "effect_lamps"
STORE_KEY_EFFECT_BASES: Final = "effect_bases"
STORE_KEY_DASHBOARD: Final = "dashboard"
STORE_KEY_CUSTOM_SMART_SCENES: Final = "smart_scenes"
STORE_KEY_CUSTOM_EFFECTS: Final = "custom_effects"
STORE_KEY_LAMP_SCENES: Final = "lamp_scenes"
STORE_KEY_BUILTIN_OVERRIDES: Final = "builtin_overrides"
# palettes with fewer than two colours recall statically instead of animating
_MIN_ANIMATED_COLORS: Final = 2
# empty zone used to evaluate built-in smart scene schedules without zone overrides
_DEFAULT_ZONE: Final = ZoneConfig(group_id=None, entity_id="")
# canonical English fallbacks for routine/dimmer display names when HA runs in another locale
_ENGLISH_SCENE_ALIASES: Final[dict[str, str]] = {
    "natural light": "natural_light",
    "nightlight": "nightlight",
    "dimmed": "dimmed",
}


def _ha_brightness(level: int) -> int:
    """
    Return the brightness to send through `light.turn_on` for a ZCL level.

    Home Assistant sends brightness 1 as a Move to Level with On/Off, which shuts Hue LCA008
    lamps off; direct ZCL scene and level frames are not affected and keep level 1.

    :param level: Level 1..254.
    :return: The level, at least `MIN_LIGHT_TURN_ON_BRIGHTNESS`.
    """
    return max(MIN_LIGHT_TURN_ON_BRIGHTNESS, level)


@dataclass(frozen=True, slots=True)
class Activation:
    """
    Resolved parameters and context of one scene start on a zone.

    :param zone: Target zone.
    :param lamps: Available lamps of the zone at the time of the start.
    :param key: Key of the scene being started on the lamps.
    :param kind: Kind of `key`.
    :param owner_key: Key the zone should record for the start (equals `key` unless owned by
        another scene such as a smart scene).
    :param owner_kind: Kind of `owner_key`.
    :param emit_activated: Whether to send `SIGNAL_ZONE_ACTIVATED`.
    :param dynamic: Whether a palette animates, passed as input to lifecycle hooks; None for
        non-palette activations.
    :param color_preset: Optional 1-based colour chip index for a Hue effect.
    :param verify_owner: Whether owner_key resolved before dispatch and must still resolve in
        `_after_dispatch`.
    """

    zone: ZoneConfig
    lamps: list[Lamp]
    key: str
    kind: SceneKind
    speed: float | None
    brightness: int | None
    transition: float | None
    context: Context
    owner_key: str
    owner_kind: SceneKind | None
    emit_activated: bool
    brightness_scale: float | None = None
    dynamic: bool | None = None
    color_preset: int | None = None
    verify_owner: bool = True


class ScenicZhaManager:
    """Palette library, zone configuration and activation of scenes on zones."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        store: Store[dict[str, Any]],
        data: dict[str, Any],
        *,
        builtin: dict[str, Palette],
        names: dict[str, str],
    ) -> None:
        """
        Initialize the manager.

        :param entry: The config entry; its options hold the zones and lamp corrections.
        :param store: Store holding the custom library, scene cache, zone records, overrides
            and dashboard state.
        :param data: Loaded store data, or an empty dict.
        :param builtin: The built-in palettes by id.
        :param names: Names of the built-in palettes, standard scenes and Hue effects by id, in
            Home Assistant's language.
        """
        self.hass = hass
        self._closed = False
        self._draining = False
        self._subscribe_cache_token = 0
        self._config_revision: int = 0
        # zones with a start in flight, which a shutdown waits for
        self._starting: set[str] = set()
        self._entry = entry
        self.palettes: dict[str, Palette] = {
            **builtin,
            **parse_custom_palettes(data.get("palettes"), builtin),
        }
        self.custom_smart_scenes: dict[str, SmartSceneSchedule] = parse_custom_smart_scenes(
            data.get(STORE_KEY_CUSTOM_SMART_SCENES)
        )
        self.effects: dict[str, EffectScene] = {
            **BUILTIN_EFFECT_SCENES,
            **parse_custom_effects(data.get(STORE_KEY_CUSTOM_EFFECTS)),
        }
        self._global_overrides = BuiltinSceneOverrides.from_dict(
            data.get(STORE_KEY_BUILTIN_OVERRIDES)
        )
        for palette_id in list(self._global_overrides.palettes):
            if (pal := self.palettes.get(palette_id)) is None or (
                pal.source is not PaletteSource.BUILTIN
            ):
                self._global_overrides.palettes.pop(palette_id, None)
        raw_zones = entry.options.get(CONF_ZONES, [])
        self.zones: dict[str, ZoneConfig] = {
            zone.zone_id: zone for zone in map(ZoneConfig.from_dict, raw_zones)
        }
        # zones dropped by the room sync, whose lamps still hold their scenes
        self._dropped_zones: list[ZoneConfig] = []
        added_zone_ids = self._sync_rooms(async_find_rooms(hass, self.zones.keys()))
        self._names = names
        self._store = store
        self._cache = SceneCache(data, self._schedule_save)
        self._transport = ZhaSceneTransport(hass)
        self._engine = SceneEngine(self._transport, self._cache)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._turn_on_sem = asyncio.Semaphore(_MAX_CONCURRENT_TURN_ON)
        # records of deleted zones are dropped; malformed entries load as defaults
        self._zone_records: dict[str, ZoneStateRecord] = parse_zone_records(
            data.get(STORE_KEY_ZONES), set(self.zones)
        )
        self._tracker = ZoneStateTracker(
            hass, self.zones, self.async_clear_zone, self._handle_lamp_cleared
        )
        self._fade_poller = FadePoller(hass, self.zones, self._transport.async_read_level)
        self._smart_scenes = SmartSceneRunner(hass, self)
        self._health = LampHealthTracker(
            hass,
            self.zones,
            lambda zone: self.zone_lamps(zone, include_unavailable=True),
            self._notify_playback_updated,
        )
        raw_effect_lamps = data.get(STORE_KEY_EFFECT_LAMPS)
        effect_lamps_data = raw_effect_lamps if isinstance(raw_effect_lamps, dict) else {}
        # keep lamps even from deleted zones so a surviving overlapping zone still stops them
        self._active_effect_lamps: dict[str, str] = {
            ieee: zone_id
            for ieee, zone_id in effect_lamps_data.items()
            if isinstance(ieee, str) and isinstance(zone_id, str)
        }
        raw_effect_bases = data.get(STORE_KEY_EFFECT_BASES)
        effect_bases_data = raw_effect_bases if isinstance(raw_effect_bases, dict) else {}
        self._active_effect_bases: dict[str, str] = {
            ieee: base
            for ieee, base in effect_bases_data.items()
            if ieee in self._active_effect_lamps and isinstance(base, str) and base in HUE_EFFECTS
        }
        # zones whose running effect lamps were stopped by an activation in progress
        self._stopped_effect_zones: dict[str, set[str]] = {}
        self._lamp_scenes: dict[str, LampScene] = parse_lamp_scenes(
            data.get(STORE_KEY_LAMP_SCENES), set(self.zones)
        )
        # in-memory last scene key per lamp IEEE (includes unoffered scenes for routine tracking)
        self._lamp_active_keys: dict[str, tuple[str, str]] = {
            ieee: (own.zone_id, own.key) for ieee, own in self._lamp_scenes.items()
        }
        self._seed_active_effect_bases()
        self._dashboard = DashboardState(
            hass,
            data.get(STORE_KEY_DASHBOARD),
            self.zones,
            schedule_save=self._schedule_save,
            on_change=self.bump_subscribe_cache,
            is_closed=lambda: self.is_closed,
            get_scene_images_path=lambda: self.scene_images_path,
            get_automations_label=lambda: self.automations_label,
            on_entry_images_changed=lambda: self.schedule_scene_images_refresh(force=True),
        )
        self._seed_default_layouts(added_zone_ids)
        self._previews = PreviewRunner(hass, self)
        self._membership_signature = self._zone_membership_signature()

    @classmethod
    async def async_load(cls, hass: HomeAssistant, entry: ConfigEntry) -> ScenicZhaManager:
        """Create the manager with the palette library, the scene cache and the zone records."""
        store = Store[dict[str, Any]](
            hass, STORAGE_VERSION, DOMAIN, minor_version=STORAGE_MINOR_VERSION
        )
        manager = cls(
            hass,
            entry,
            store,
            await store.async_load() or {},
            builtin=await async_builtin_palettes(hass),
            names=await async_scene_names(hass, hass.config.language),
        )
        await manager.async_refresh_scene_images(notify=False)
        return manager

    @callback
    def _seed_default_layouts(self, zone_ids: Iterable[str]) -> None:
        """Seed default dashboard layout order for newly discovered zones when configured."""
        if not isinstance(self._entry.options.get(CONF_DEFAULT_SCENES), list):
            return
        for zone_id in zone_ids:
            if zone_id not in self._dashboard.layouts and (zone := self.zones.get(zone_id)):
                self._dashboard.set_layout(
                    zone_id, {"order": self._default_layout_order(zone)}, notify=False
                )

    @callback
    def _sync_rooms(self, scan: tuple[dict[str, ZoneConfig], frozenset[str]] | None) -> list[str]:
        """
        Make the zones the rooms ZHA has, keeping the data of the rooms that stay.

        :param scan: The result of `async_find_rooms`; None leaves the zones alone.
        :return: Newly discovered zone ids.
        """
        if scan is None:
            return []
        merged = merge_rooms(self.zones, *scan)
        added_zone_ids: list[str] = []
        for zone_id, zone in merged.items():
            if zone_id not in self.zones:
                self.partition_zone_scenes(zone, self.default_zone_scenes())
                added_zone_ids.append(zone_id)
        self._dropped_zones = [
            zone for zone_id, zone in self.zones.items() if zone_id not in merged
        ]
        changed = _room_entities(merged) != _room_entities(self.zones)
        self.zones.clear()
        self.zones.update(merged)
        if hasattr(self, "_dashboard"):
            self._seed_default_layouts(added_zone_ids)
        if (
            changed
            and self.hass.config_entries.async_get_entry(self._entry.entry_id) is self._entry
        ):
            self._persist_zones()
        return added_zone_ids

    @callback
    def _remove_dropped_zone_scenes(self) -> None:
        """Remove the palettes of dropped rooms, and the scenes of dropped single lights."""
        for zone in self._dropped_zones:
            if zone.ieee:
                # a single light stores its scenes under the shared group
                self._entry.async_create_background_task(
                    self.hass,
                    self.async_remove_scenes_best_effort(
                        zone,
                        zone_stored_scene_ids(
                            zone,
                            self.custom_smart_scenes,
                            self._global_overrides.smart_scenes,
                        ),
                    ),
                    f"{DOMAIN} remove scenes of {zone.zone_id}",
                )
        if self._dropped_zones:
            self._entry.async_create_background_task(
                self.hass,
                self._async_release_palettes(self._dropped_zones),
                f"{DOMAIN} free palettes of dropped rooms",
            )
        self._dropped_zones = []

    async def _async_release_palettes(
        self, zones: Sequence[ZoneConfig], palette_ids: Collection[str] | None = None
    ) -> None:
        """
        Free the palette slots of zones and remove their scenes from the lamps that store them.

        :param palette_ids: The palettes to free; None frees all of each zone's.
        """
        lamps: dict[str, Lamp] = {}
        for zone in {**self.zones, **{zone.zone_id: zone for zone in zones}}.values():
            try:
                lamps.update((lamp.ieee, lamp) for lamp in self.zone_lamps(zone))
            except HomeAssistantError:
                # a removed room's group is gone; its lamps are found in other rooms
                continue
        for zone in zones:
            await self._engine.async_release(zone.zone_id, list(lamps.values()), palette_ids)

    @property
    def config_revision(self) -> int:
        """Return a monotonic revision bumped when zone lamp or plug membership changes."""
        return self._config_revision

    @callback
    def _zone_membership_signature(self) -> dict[str, _ZoneSignature] | None:
        """Return `(entity_id, area_id, lamps, plugs)` per zone when ZHA is ready, else None."""
        if not async_zha_ready(self.hass):
            return None
        entities = er.async_get(self.hass)
        devices = dr.async_get(self.hass)
        signature: dict[str, _ZoneSignature] = {}
        for zone_id, zone in self.zones.items():
            zone_entity_id = er.async_resolve_entity_id(entities, zone.entity_id)
            zone_area = (
                entity_area_id(zone_entity_id, entities, devices) if zone_entity_id else None
            )
            try:
                lamps = tuple(
                    sorted(
                        (
                            (lamp.entity_id, entity_area_id(lamp.entity_id, entities, devices))
                            for lamp in self.zone_lamps(zone, include_unavailable=True)
                        ),
                        key=lambda item: (item[0], item[1] is not None, item[1] or ""),
                    )
                )
                plugs = tuple(sorted(self.zone_plugs(zone)))
            except HomeAssistantError:
                signature[zone_id] = (zone_entity_id, zone_area, (), ())
            else:
                signature[zone_id] = (zone_entity_id, zone_area, lamps, plugs)
        return signature

    @callback
    def async_check_rooms(self) -> None:
        """Reload the entry on room changes, or push live config updates on member changes."""
        if (scan := async_find_rooms(self.hass, self.zones.keys())) is None:
            return
        if _room_entities(merge_rooms(self.zones, *scan)) != _room_entities(self.zones):
            self.hass.config_entries.async_schedule_reload(self._entry.entry_id)
            return
        if (membership := self._zone_membership_signature()) is None:
            return
        if self._membership_signature is None:
            self._membership_signature = membership
            self._emit_zone_lamps_updated(membership)
        elif membership != self._membership_signature:
            changed_zones = [
                zid
                for zid in membership.keys() | self._membership_signature.keys()
                if membership.get(zid) != self._membership_signature.get(zid)
            ]
            self._membership_signature = membership
            self._health.refresh_listeners()
            for zid in changed_zones:
                if (zone := self.zones.get(zid)) is not None:
                    self._smart_scenes.refresh_zone_recovery(zone)
            self._config_revision += 1
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
            self._emit_zone_lamps_updated(changed_zones)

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
        if (custom := self.custom_smart_scenes.get(key)) is not None:
            return custom
        if (builtin := SMART_SCENES.get(key)) is None:
            return None
        resolved = builtin
        if (global_set := self._global_overrides.smart_scenes.get(key)) is not None:
            resolved = apply_smart_settings(resolved, global_set)
        if zone is not None and (zone_set := zone.smart_scene_settings.get(key)) is not None:
            resolved = apply_smart_settings(resolved, zone_set)
        return resolved

    @property
    def global_smart_settings(self) -> Mapping[str, SmartSceneSettings]:
        """Return a read-only view of global built-in smart scene overrides."""
        return MappingProxyType(self._global_overrides.smart_scenes)

    @property
    def global_standard_settings(self) -> Mapping[str, StandardSceneSettings]:
        """Return a read-only view of global built-in standard scene overrides."""
        return MappingProxyType(self._global_overrides.standard_scenes)

    @property
    def global_effect_settings(self) -> Mapping[str, EffectSettings]:
        """Return a read-only view of global built-in Hue effect overrides."""
        return MappingProxyType(self._global_overrides.effects)

    @property
    def global_palette_settings(self) -> Mapping[str, PaletteSettings]:
        """Return a read-only view of global built-in palette overrides."""
        return MappingProxyType(self._global_overrides.palettes)

    @callback
    def has_global_scene_override(self, key: str) -> bool:
        """Return whether a built-in scene has an active global override."""
        return (
            target := builtin_override_map(self._global_overrides, key, self.palettes)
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
        if zone is None or (target := builtin_settings_map(zone, key, self.palettes)) is None:
            return None
        settings = target[1].get(key)
        return settings.name if settings is not None else None

    @callback
    def zone_has_scene_override(self, zone: ZoneConfig | None, key: str) -> bool:
        """Return whether a built-in scene has any active per-zone override on `zone`."""
        return (
            zone is not None
            and (target := builtin_settings_map(zone, key, self.palettes)) is not None
            and key in target[1]
        )

    @callback
    def smart_scene_names(self) -> dict[str, str]:
        """Return the names of the built-in and custom smart scenes by key."""
        custom = by_name(self.custom_smart_scenes.values())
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
            effect for effect in self.effects.values() if effect.source is PaletteSource.CUSTOM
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
        if (effect := self.effects.get(key)) is not None:
            return (
                effect.name
                if effect.source is PaletteSource.CUSTOM
                else self._names.get(effect_translation_key(key), key)
            )
        if (schedule := self.custom_smart_scenes.get(key)) is not None:
            return schedule.name
        if zone is not None:
            for captured in zone.captured_scenes:
                if captured.key == key:
                    return captured.name
        return (
            self.palette_name(palette) if (palette := self.palettes.get(key)) is not None else None
        )

    @callback
    def zone_lamps(self, zone: ZoneConfig, *, include_unavailable: bool = False) -> list[Lamp]:
        """Return the lamps of a zone through ZHA."""
        return async_zone_lamps(self.hass, zone, include_unavailable=include_unavailable)

    @callback
    def zone_plugs(self, zone: ZoneConfig) -> list[str]:
        """Return the entity ids of the plugs in a zone's group through ZHA."""
        return async_zone_plugs(self.hass, zone)

    @callback
    def _seed_active_effect_bases(self) -> None:
        """Best-effort seed missing effect bases from loaded lamp scenes and zone records."""
        for ieee, zone_id in self._active_effect_lamps.items():
            if ieee in self._active_effect_bases:
                continue
            keys: list[str | None] = []
            if (own := self._lamp_scenes.get(ieee)) is not None:
                keys.append(own.key)
            if (record := self._zone_records.get(zone_id)) is not None:
                keys.append(record.active_key)
            for other_id, other_record in self._zone_records.items():
                if (
                    other_id != zone_id
                    and other_record.active_kind is SceneKind.EFFECT
                    and (other := self.zones.get(other_id)) is not None
                    and ieee in self._zone_ieees(other)
                ):
                    keys.append(other_record.active_key)
            for key in keys:
                if key is not None and (effect := self.effects.get(key)) is not None:
                    self._active_effect_bases[ieee] = effect.base
                    break

    @property
    def lamp_scenes(self) -> Mapping[str, LampScene]:
        """Return the Own Scenes by lamp IEEE address."""
        return MappingProxyType(self._lamp_scenes)

    @property
    def lamp_effects(self) -> Mapping[str, str]:
        """Return the active Hue effect base by lamp IEEE address."""
        return MappingProxyType(self._active_effect_bases)

    @callback
    def _notify_playback_updated(self) -> None:
        """Invalidate the subscribe cache and notify playback listeners."""
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)

    @property
    def dashboard_added(self) -> bool:
        """Return whether the Lights dashboard has already been claimed."""
        return self._dashboard.added

    @property
    def dashboard_layouts(self) -> Mapping[str, dict[str, list[str]]]:
        """Return a read-only view of stored dashboard scene layouts by zone id."""
        return MappingProxyType(self._dashboard.layouts)

    @property
    def room_order(self) -> tuple[str, ...]:
        """Return the shared stored room order (zone ids); empty means the default order."""
        return tuple(self._dashboard.room_order)

    @property
    def automation_order(self) -> tuple[str, ...]:
        """Return the shared stored automation order; empty means default usefulness order."""
        return tuple(self._dashboard.automation_order)

    @property
    def zone_accessory_orders(self) -> Mapping[str, tuple[str, ...]]:
        """Return a read-only view of stored per-zone accessory orders."""
        return MappingProxyType(
            {z: tuple(ids) for z, ids in self._dashboard.zone_accessory_orders.items()}
        )

    @property
    def is_closed(self) -> bool:
        """Return whether the manager is draining for shutdown or already closed."""
        return self._closed or self._draining

    @property
    def automations_label(self) -> str | None:
        """Return the configured Home Assistant label id for dashboard automations, if set."""
        value = self._entry.options.get(CONF_AUTOMATIONS_LABEL)
        return value.strip() if isinstance(value, str) and value.strip() else None

    @property
    def scene_images_path(self) -> str | None:
        """Return the normalized relative `www` folder for custom scene images, if configured."""
        try:
            return normalize_scene_images_path(self._entry.options.get(CONF_SCENE_IMAGES_PATH))
        except ValueError, TypeError:
            return None

    @property
    def subscribe_cache_token(self) -> int:
        """Return a monotonic token bumped whenever shared subscription snapshot data changes."""
        return self._subscribe_cache_token

    @callback
    def bump_subscribe_cache(self) -> None:
        """Invalidate the shared dashboard subscription snapshot cache."""
        self._subscribe_cache_token += 1

    @property
    def scene_images(self) -> Mapping[str, str]:
        """Return a read-only map of `<scene_key>` to its cache-busted `/local/...` image URL."""
        return MappingProxyType(self._dashboard.scene_images)

    async def async_refresh_scene_images(self, *, notify: bool = False) -> None:
        """Rescan the configured `www` scene images folder in the executor when changed."""
        await self._dashboard.async_refresh_scene_images(notify=notify, scan_fn=scan_scene_images)

    @callback
    def schedule_scene_images_refresh(self, *, force: bool = False) -> None:
        """Coalesce a background refresh of the scene images folder when enabled or clearing."""
        self._dashboard.schedule_scene_images_refresh(force=force, scan_fn=scan_scene_images)

    @callback
    def claim_dashboard(self, *, release: bool = False) -> bool:
        """Claim (or release) the one-time auto-dashboard creation lock."""
        return self._dashboard.claim(release=release)

    @callback
    def reset_dashboard_added(self) -> None:
        """Clear the dashboard-added flag so the dashboard can be added again."""
        self._dashboard.claim(release=True)

    @callback
    def set_dashboard_layout(self, zone_id: str, layout: dict[str, list[str]] | None) -> None:
        """Store a zone's dashboard scene layout, or reset it to defaults with None."""
        self._dashboard.set_layout(zone_id, layout)

    @callback
    def set_room_order(self, order: Sequence[str]) -> None:
        """Store the shared room order and notify subscribers."""
        self._dashboard.set_room_order(order)

    @callback
    def set_automation_order(self, order: Sequence[str], *, baseline: Sequence[str] = ()) -> None:
        """Merge a reordered routine slice into the shared automation order, or clear when empty."""
        self._dashboard.set_automation_order(order, baseline=baseline)

    @callback
    def set_zone_accessory_order(self, zone_id: str, order: Sequence[str]) -> None:
        """Store a room's accessory order, or clear it when empty."""
        self._dashboard.set_zone_accessory_order(zone_id, order)

    @callback
    def has_preview(self, zone_id: str, *, owner: object | None = None) -> bool:
        """Return whether `zone_id` holds an active preview snapshot (optionally for `owner`)."""
        return self._previews.has_preview(zone_id, owner=owner)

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
                for palette in self.palettes.values()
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
    def is_zone_name_taken(self, zone: ZoneConfig, name: str, exclude_key: str) -> bool:
        """Return whether `name` clashes in `zone`, with a custom scene, or another built-in."""
        return self.is_name_taken(name, exclude_key, (zone,))

    @callback
    def is_scene_in_smart_schedules(self, scene_key: str) -> bool:
        """Return whether `scene_key` is a slot of a custom, global, or room smart scene."""
        return (
            any(
                slot.scene_key == scene_key
                for schedule in self.custom_smart_scenes.values()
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
                for zone in self.zones.values()
                for settings in zone.smart_scene_settings.values()
                if settings.slots is not None
                for slot in settings.slots
            )
        )

    @callback
    def zones_sharing_lamps(self, zone: ZoneConfig) -> list[ZoneConfig]:
        """Return the other zones that have at least one lamp in common with `zone`."""
        if not (own := self._zone_ieees(zone)):
            return []
        return [
            other
            for other in self.zones.values()
            if other.zone_id != zone.zone_id and own & self._zone_ieees(other)
        ]

    @callback
    def _zone_ieees(self, zone: ZoneConfig) -> set[str]:
        """Return the IEEE addresses of a zone's lamps; empty when ZHA can't resolve them."""
        try:
            return {lamp.ieee for lamp in self.zone_lamps(zone, include_unavailable=True)}
        except HomeAssistantError:
            return set()

    @callback
    def _default_layout_order(self, zone: ZoneConfig) -> list[str]:
        """Return `zone`'s scenes in `default_zone_scenes()` order, with any extras after."""
        ordered = [item.key for item in self.zone_ordered_scenes(zone)]
        offered = set(ordered)
        return list(
            dict.fromkeys(
                [*(key for key in self.default_zone_scenes() if key in offered), *ordered]
            )
        )

    def _append_to_layout(self, zone: ZoneConfig, key: str) -> None:
        """Append `key` to a zone's layout, first creating one from the default scene order."""
        self._dashboard.append_layout_key(zone.zone_id, key, self._default_layout_order(zone))

    @callback
    def _add_keys_to_zone(self, zone: ZoneConfig, keys: Iterable[str]) -> bool:
        """Add missing library `keys` to `zone` and its dashboard layout; return if changed."""
        new_keys = [key for key in dict.fromkeys(keys) if key not in zone.offered_keys]
        if not new_keys:
            return False
        self.partition_zone_scenes(
            zone,
            [
                *zone.smart_scenes,
                *zone.standard_scenes,
                *zone.effects,
                *zone.palettes,
                *new_keys,
            ],
        )
        for key in new_keys:
            self._append_to_layout(zone, key)
        return True

    @callback
    def _offer_on_zones(self, zone_id: str, key: str, *, add_to_zone: bool) -> bool:
        """Add `key` to `zone_id` and the zones sharing its lamps; return if changed."""
        if not add_to_zone or (zone := self.zones.get(zone_id)) is None:
            return False
        zones_changed = False
        for target in (zone, *self.zones_sharing_lamps(zone)):
            zones_changed |= self._add_keys_to_zone(target, (key,))
        return zones_changed

    @callback
    def _withdraw_from_zones(
        self,
        zones: Iterable[ZoneConfig],
        key: str,
        *,
        attr: SceneAttr | None = None,
        context: Context | None = None,
        schedule_layout_save: bool = False,
    ) -> bool:
        """Remove `key` from zones' scene list, active records and layouts; return if changed."""
        zones_changed = False
        for zone in zones:
            if drop_zone_attr_key(zone, key, attr):
                zones_changed = True
            if self.zone_record(zone.zone_id).active_key == key:
                self.async_clear_zone(zone.zone_id, context)
            self._dashboard.drop_layout_keys(
                zone.zone_id, (key,), schedule_save=schedule_layout_save
            )
        return zones_changed

    @callback
    def async_save_custom_palette(
        self,
        zone_id: str,
        palette: Palette,
        *,
        add_to_zone: bool = False,
    ) -> None:
        """Save a custom palette, optionally adding it to its zone without reloading."""
        self.palettes[palette.palette_id] = palette
        if self._offer_on_zones(zone_id, palette.palette_id, add_to_zone=add_to_zone):
            self._persist_zones()
        self.async_update_palettes([palette])
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    async def async_save_custom_smart_scene(
        self,
        zone_id: str,
        schedule: SmartSceneSchedule,
        *,
        add_to_zone: bool = False,
    ) -> None:
        """Save a custom shared smart scene, optionally adding it to its zone."""
        self.custom_smart_scenes[schedule.key] = schedule
        if self._offer_on_zones(zone_id, schedule.key, add_to_zone=add_to_zone):
            self._persist_zones()
        self._library_updated()
        self._restart_lamp_timers()
        await self._async_refresh_smart_scene(schedule.key)
        if not self.is_closed:
            self._sync_smart_timers()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    def _is_covered_smart_refresh(
        self,
        candidate_zone: ZoneConfig,
        lamps: frozenset[str],
        schedule_key: str,
        slot_scene: str | None,
        refreshed: Sequence[tuple[ZoneConfig, frozenset[str]]],
    ) -> bool:
        """Return whether an already-refreshed outer zone covers `candidate_zone` on the slot."""
        if not lamps:
            return False
        return any(
            lamps <= other_lamps
            and (other_rec := self.zone_record(other_zone.zone_id)).active_kind is SceneKind.SMART
            and other_rec.active_key == schedule_key
            and slot_scene == other_rec.smart_slot_scene
            and self._zone_scene_matches(candidate_zone, other_zone, schedule_key)
            for other_zone, other_lamps in refreshed
        )

    async def _async_refresh_smart_scene(self, schedule_key: str) -> None:
        """Refresh zones offering or running a built-in or custom smart scene outermost-first."""
        candidates = {
            zone.zone_id: frozenset(lamp.entity_id for lamp in self._tracked_lamps(zone, []))
            for zone in self.zones.values()
            if schedule_key in zone.smart_scenes
            or (
                (rec := self.zone_record(zone.zone_id)).active_kind is SceneKind.SMART
                and rec.active_key == schedule_key
            )
        }
        refreshed: list[tuple[ZoneConfig, frozenset[str]]] = []
        for candidate_zone_id in sorted(
            candidates, key=lambda target: len(candidates[target]), reverse=True
        ):
            lamps = candidates[candidate_zone_id]
            async with self._locks[candidate_zone_id]:
                if self.is_closed or (candidate_zone := self.zones.get(candidate_zone_id)) is None:
                    continue
                rec = self.zone_record(candidate_zone_id)
                if rec.active_kind is not SceneKind.SMART or rec.active_key != schedule_key:
                    continue
                if self._is_covered_smart_refresh(
                    candidate_zone, lamps, schedule_key, rec.smart_slot_scene, refreshed
                ):
                    self._smart_scenes.stop_zone(candidate_zone_id)
                    continue
                await self._smart_scenes.async_refresh_zone_locked(candidate_zone, schedule_key)
                after = self.zone_record(candidate_zone_id)
                if after.active_kind is SceneKind.SMART and after.active_key == schedule_key:
                    try:
                        expected_slot = self._smart_scenes.current_window(
                            candidate_zone, schedule_key
                        ).current_slot.scene_key
                    except KeyError, ValueError:
                        continue
                    if after.smart_slot_scene == expected_slot:
                        refreshed.append((candidate_zone, lamps))

    async def async_delete_custom_smart_scene(
        self, scene_key: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom smart scene from all zones, active records, layouts and the library."""
        self.custom_smart_scenes.pop(scene_key, None)
        zones_changed = False
        for target_zone_id in list(self.zones):
            async with self._locks[target_zone_id]:
                if self.is_closed or (zone := self.zones.get(target_zone_id)) is None:
                    continue
                zones_changed |= self._withdraw_from_zones(
                    [zone], scene_key, attr="smart_scenes", context=context
                )
                if self.zone_record(target_zone_id).active_key is None:
                    self._smart_scenes.stop_zone(target_zone_id)
        if self.is_closed:
            return
        if zones_changed:
            self._persist_zones()
        self._library_updated()

    @callback
    def async_delete_custom_palette(
        self, palette_id: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom palette from all zones, active records, layouts and the library."""
        self.palettes.pop(palette_id, None)
        if self._withdraw_from_zones(
            self.zones.values(), palette_id, attr="palettes", context=context
        ):
            self._persist_zones()
        self.async_remove_palettes([palette_id])
        self._entry.async_create_background_task(
            self.hass,
            self._async_release_palettes(list(self.zones.values()), [palette_id]),
            f"{DOMAIN} free {palette_id}",
        )

    @callback
    def async_save_captured_scene(
        self,
        zone_id: str,
        scene: CapturedScene,
        *,
        is_new: bool,
        replaced: bool = False,
    ) -> None:
        """Save or update a captured scene on `zone_id` without reloading the entry."""
        zone = self.zones[zone_id]
        if is_new:
            zone.captured_scenes.append(scene)
            self._append_to_layout(zone, scene.key)
        else:
            for index, existing in enumerate(zone.captured_scenes):
                if existing.key == scene.key:
                    zone.captured_scenes[index] = scene
                    break
            if replaced:
                self._cache.forget_scenes(zone.scene_group, [scene.scene_id], zone.ieee)
        self._persist_zones()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_LIBRARY_UPDATED)
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    async def async_delete_captured_scene(
        self,
        zone_id: str,
        scene_key: str,
        *,
        context: Context | None = None,
    ) -> None:
        """Delete a captured scene from `zone_id` and best-effort remove it from lamps."""
        async with self._locks[zone_id]:
            if self.is_closed or (zone := self.zones.get(zone_id)) is None:
                return
            scene = next((other for other in zone.captured_scenes if other.key == scene_key), None)
            if scene is None:
                raise KeyError(scene_key)
            zone.captured_scenes.remove(scene)
            self._withdraw_from_zones([zone], scene.key, context=context, schedule_layout_save=True)
            self._persist_zones()
            self._library_updated()
            await self.async_remove_scenes_best_effort(zone, {scene.scene_id})

    async def async_set_zone_scenes(
        self,
        zone_id: str,
        chosen: Sequence[str],
        *,
        context: Context | None = None,
    ) -> None:
        """Replace the library scenes offered by `zone_id` without reloading the entry."""
        async with self._locks[zone_id]:
            if self.is_closed or (zone := self.zones.get(zone_id)) is None:
                return
            deduped = self.ordered_library_keys(chosen)
            old_stored_ids = zone_stored_scene_ids(
                zone, self.custom_smart_scenes, self._global_overrides.smart_scenes
            )
            old_keys = zone.offered_keys
            self.partition_zone_scenes(zone, deduped)
            new_keys = zone.offered_keys
            removed_keys = old_keys - new_keys
            if self.zone_record(zone_id).active_key in removed_keys:
                self.async_clear_zone(zone_id, context)
            self._dashboard.drop_layout_keys(zone_id, removed_keys)
            added = [key for key in deduped if key not in old_keys]
            for key in added:
                self._append_to_layout(zone, key)
            for other in self.zones_sharing_lamps(zone):
                self._add_keys_to_zone(other, added)
            self._persist_zones()
            self._drop_stale_lamp_scenes()
            self._sync_smart_timers()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_LIBRARY_UPDATED)
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
            removed_ids = old_stored_ids - zone_stored_scene_ids(
                zone, self.custom_smart_scenes, self._global_overrides.smart_scenes
            )
        if not self.is_closed:
            await self.async_remove_scenes_best_effort(zone, removed_ids)

    async def async_reset_zone_scenes(
        self,
        zone_id: str,
        *,
        context: Context | None = None,
    ) -> None:
        """Reset a zone's scenes, per-room overrides and dashboard layout back to defaults."""
        async with self._locks[zone_id]:
            if self.is_closed or (zone := self.zones.get(zone_id)) is None:
                return
            old_stored_ids = zone_stored_scene_ids(
                zone, self.custom_smart_scenes, self._global_overrides.smart_scenes
            )
            old_keys = zone.offered_keys
            chosen = list(self.default_zone_scenes())
            self.partition_zone_scenes(zone, chosen)
            new_keys = zone.offered_keys
            removed_keys = old_keys - new_keys
            reset_smart_keys = sorted(zone.smart_scene_settings.keys() & new_keys)
            zone.effect_settings = {}
            zone.palette_settings = {}
            zone.standard_settings = {}
            zone.smart_scene_settings = {}
            if self.zone_record(zone_id).active_key in removed_keys:
                self.async_clear_zone(zone_id, context)
            order = self._default_layout_order(zone)
            self._dashboard.set_layout(zone_id, {"order": order} if order else None, notify=False)
            self._persist_zones()
            self._drop_stale_lamp_scenes()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_LIBRARY_UPDATED)
            await self._async_refresh_reset_smart_scenes_locked(zone, reset_smart_keys)
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
            removed_ids = old_stored_ids - zone_stored_scene_ids(
                zone, self.custom_smart_scenes, self._global_overrides.smart_scenes
            )
        if not self.is_closed:
            await self.async_remove_scenes_best_effort(zone, removed_ids)

    async def _async_refresh_reset_smart_scenes_locked(
        self, zone: ZoneConfig, smart_keys: Sequence[str]
    ) -> None:
        """Restart lamp timers and refresh any active default smart scenes after a zone reset."""
        if smart_keys:
            self._restart_lamp_timers()
            for smart_key in smart_keys:
                await self._smart_scenes.async_refresh_zone_locked(zone, smart_key)
        self._sync_smart_timers()

    @callback
    def _effect_apply_brightness(
        self,
        lamps: Sequence[Lamp],
        brightness_pct: float,
        record: ZoneStateRecord,
        base: str,
    ) -> int | None:
        """Preserve a uniform manual dim level when re-applying an active effect."""
        candidates = [lamp for lamp in lamps if _runs_native_effect(lamp, base)]
        if not candidates:
            candidates = [lamp for lamp in lamps if lamp.kind is not LampKind.ON_OFF]
        on_states = [
            state
            for lamp in candidates
            if (state := self.hass.states.get(lamp.entity_id)) is not None
            and state.state == STATE_ON
        ]
        default_level = level_from_percent(brightness_pct)
        return _kept_uniform_level(on_states, record, [default_level] * len(on_states))

    async def _async_apply_updated_effect_locked(
        self,
        zone: ZoneConfig,
        effect: EffectScene,
        *,
        only_if_active: bool,
        previous_brightness: float | None = None,
        context: Context | None,
    ) -> None:
        """Apply updated settings or custom definition to `zone` under its lock."""
        record = self.zone_record(zone.zone_id)
        is_active = record.active_key == effect.key and record.active_kind is SceneKind.EFFECT
        if only_if_active and not is_active:
            return
        zone_lamps = self.zone_lamps(zone)
        if is_active:
            on_lamps = [
                lamp
                for lamp in zone_lamps
                if (state := self.hass.states.get(lamp.entity_id)) is not None
                and state.state == STATE_ON
            ]
            if not on_lamps:
                return
            only: list[Lamp] | None = on_lamps if len(on_lamps) < len(zone_lamps) else None
            if previous_brightness is not None and level_from_percent(
                previous_brightness
            ) != level_from_percent(effect.brightness):
                apply_brightness = None
            else:
                apply_brightness = self._effect_apply_brightness(
                    on_lamps,
                    effect.brightness if previous_brightness is None else previous_brightness,
                    record,
                    effect.base,
                )
            use_groupcast = only is None
        else:
            only = None
            apply_brightness = None
            use_groupcast = True
        await self._async_activate_locked(
            zone.zone_id,
            effect.key,
            brightness=apply_brightness,
            context=context,
            lamps=zone_lamps,
            only=only,
            groupcast=use_groupcast,
        )

    @callback
    def _ensure_builtin_offered(self, zone: ZoneConfig, key: str, attr: SceneAttr) -> bool:
        """Ensure built-in `key` is offered on `zone` and propagate uncustomized to siblings."""
        if key in getattr(zone, attr):
            return False
        for target in (zone, *self.zones_sharing_lamps(zone)):
            self._add_keys_to_zone(target, (key,))
        return True

    @callback
    def _builtin_settings_target(
        self,
        zone: ZoneConfig,
        scene_key: str,
        settings: BuiltinSceneSettings,
    ) -> tuple[SceneAttr, dict[str, Any]]:
        """Validate `(scene_key, settings)` pair and return `(zone_attr, settings_map)`."""
        target = builtin_settings_map(zone, scene_key, self.palettes)
        if target is None or not isinstance(settings, SETTINGS_TYPE_BY_ATTR[target[0]]):
            raise KeyError(scene_key)
        return target

    async def _async_finish_zone_builtin_locked(
        self,
        zone: ZoneConfig,
        attr: SceneAttr,
        scene_key: str,
        before_standard: StandardScene | None,
        before_effect: EffectScene | None,
        *,
        apply: bool,
        only_if_active: bool,
        context: Context | None,
    ) -> None:
        """Persist, clear caches, notify, and optionally reapply after a zone built-in edit."""
        if before_standard is not None:
            self._forget_changed_standards(scene_key, {zone.zone_id: before_standard})
        self._persist_zones()
        self._library_updated()
        if attr == "smart_scenes":
            self._restart_lamp_timers()
            await self._smart_scenes.async_refresh_zone_locked(zone, scene_key)
            self._sync_smart_timers()
        elif attr in ("standard_scenes", "palettes"):
            self._sync_smart_timers()
        if not self.is_closed:
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
        if apply and attr == "effects" and not self.is_closed:
            await self._async_apply_updated_effect_locked(
                zone,
                self.zone_effect(zone, BUILTIN_EFFECT_SCENES[scene_key]),
                only_if_active=only_if_active,
                previous_brightness=before_effect.brightness if before_effect is not None else None,
                context=context,
            )

    async def async_save_zone_scene(
        self,
        zone_id: str,
        scene_key: str,
        settings: BuiltinSceneSettings,
        *,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """
        Save per-zone overrides for a built-in scene, offering it first when absent.

        Overrides are persisted before any lamp re-apply, so a send failure leaves the saved
        settings intact.

        :raises KeyError: `zone_id` is unknown or `scene_key` does not match a built-in scene of
            `settings`'s kind.
        :raises HomeAssistantError: `apply` is True for an effect and sending to lamps failed.
        """
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            zone = self.zones.get(zone_id)
            if zone is None:
                raise KeyError(zone_id)
            attr, _ = self._builtin_settings_target(zone, scene_key, settings)
            before_standard = (
                self.zone_standard_scene(zone, STANDARD_SCENES[scene_key])[0]
                if attr == "standard_scenes"
                else None
            )
            before_effect = (
                self.zone_effect(zone, BUILTIN_EFFECT_SCENES[scene_key])
                if attr == "effects"
                else None
            )
            self._ensure_builtin_offered(zone, scene_key, attr)
            _, settings_map = self._builtin_settings_target(zone, scene_key, settings)
            if settings.is_default():
                settings_map.pop(scene_key, None)
            else:
                settings_map[scene_key] = settings
            await self._async_finish_zone_builtin_locked(
                zone,
                attr,
                scene_key,
                before_standard,
                before_effect,
                apply=apply,
                only_if_active=False,
                context=context,
            )

    @callback
    def _global_settings_target(
        self,
        scene_key: str,
        settings: BuiltinSceneSettings,
    ) -> tuple[SceneAttr, dict[str, Any]]:
        """Validate global `(scene_key, settings)` pair and return `(attr, settings_map)`."""
        target = builtin_override_map(self._global_overrides, scene_key, self.palettes)
        if target is None or not isinstance(settings, SETTINGS_TYPE_BY_ATTR[target[0]]):
            raise KeyError(scene_key)
        return target

    @callback
    def _snapshot_builtins(
        self, attr: SceneAttr, scene_key: str
    ) -> tuple[dict[str, StandardScene], dict[str, EffectScene]]:
        """Snapshot per-zone resolved standard or effect definitions before a global mutation."""
        before_standards = (
            {
                zid: self.zone_standard_scene(zone, STANDARD_SCENES[scene_key])[0]
                for zid, zone in self.zones.items()
            }
            if attr == "standard_scenes"
            else {}
        )
        before_effects = (
            {
                zid: self.zone_effect(zone, BUILTIN_EFFECT_SCENES[scene_key])
                for zid, zone in self.zones.items()
            }
            if attr == "effects"
            else {}
        )
        return before_standards, before_effects

    @callback
    def _forget_changed_standards(
        self, scene_key: str, before: Mapping[str, StandardScene]
    ) -> None:
        """Invalidate cached standard scenes for zones whose resolved state changed."""
        raw = STANDARD_SCENES[scene_key]
        for zid, prev in before.items():
            if (zone := self.zones.get(zid)) is None:
                continue
            after, _ = self.zone_standard_scene(zone, raw)
            if (prev.brightness, prev.mireds, prev.xy) != (
                after.brightness,
                after.mireds,
                after.xy,
            ):
                self._cache.forget_scenes(zone.scene_group, [prev.scene_id], zone.ieee)

    def _effect_refresh_sig(self, zone: ZoneConfig, effect: EffectScene) -> tuple[Any, ...]:
        """Return a comparable signature for an effect's resolved output on `zone`."""
        return (
            effect.base,
            effect.brightness,
            resolve_effect_speed(zone, effect, HUE_EFFECTS[effect.base]),
            effect.xy,
            effect.mireds,
        )

    @staticmethod
    def _is_covered_effect_refresh(
        target_ieees: set[str],
        target_sig: tuple[Any, ...],
        refreshed: Sequence[tuple[tuple[Any, ...], set[str]]],
    ) -> bool:
        """Return whether an already-refreshed outer zone applied the same effect to all lamps."""
        return bool(target_ieees) and any(
            target_ieees <= ieees and target_sig == applied_sig for applied_sig, ieees in refreshed
        )

    async def _async_refresh_active_effects(
        self,
        running: Mapping[str, set[str]],
        resolve_effect: Callable[[ZoneConfig], EffectScene],
        previous_brightness: Callable[[str], float | None],
        *,
        apply_zone_id: str | None = None,
        context: Context | None = None,
    ) -> None:
        """Refresh active effect rooms outermost-first; re-raise only for `apply_zone_id`."""
        refreshed: list[tuple[tuple[Any, ...], set[str]]] = []
        refreshed_zones: set[str] = set()
        for target_zone_id in sorted(running, key=lambda zid: len(running[zid]), reverse=True):
            if (zone := self.zones.get(target_zone_id)) is None:
                continue
            target_ieees = running[target_zone_id]
            target_sig = self._effect_refresh_sig(zone, resolve_effect(zone))
            if self._is_covered_effect_refresh(target_ieees, target_sig, refreshed):
                refreshed_zones.add(target_zone_id)
                continue
            applied_sig = await self._async_refresh_one_effect_zone(
                target_zone_id,
                resolve_effect,
                previous_brightness(target_zone_id),
                only_if_active=True,
                reraise=target_zone_id == apply_zone_id,
                context=context,
            )
            if applied_sig is not None:
                refreshed.append((applied_sig, target_ieees))
                refreshed_zones.add(target_zone_id)
        if apply_zone_id is not None and apply_zone_id not in refreshed_zones:
            await self._async_refresh_one_effect_zone(
                apply_zone_id,
                resolve_effect,
                previous_brightness(apply_zone_id),
                only_if_active=False,
                reraise=True,
                context=context,
            )

    async def _async_refresh_one_effect_zone(
        self,
        target_zone_id: str,
        resolve_effect: Callable[[ZoneConfig], EffectScene],
        prev_brightness: float | None,
        *,
        only_if_active: bool,
        reraise: bool,
        context: Context | None,
    ) -> tuple[Any, ...] | None:
        """Refresh a single effect zone under its lock; return the applied signature or None."""
        async with self._locks[target_zone_id]:
            if self.is_closed or (zone := self.zones.get(target_zone_id)) is None:
                return None
            effect = resolve_effect(zone)
            try:
                await self._async_apply_updated_effect_locked(
                    zone,
                    effect,
                    only_if_active=only_if_active,
                    previous_brightness=prev_brightness,
                    context=context,
                )
            except HomeAssistantError as err:
                if reraise:
                    raise
                _LOGGER.warning("Could not refresh effect on zone %s: %s", target_zone_id, err)
                return None
            return self._effect_refresh_sig(zone, effect)

    async def _async_refresh_changed_effects(
        self,
        scene_key: str,
        before: Mapping[str, EffectScene],
        *,
        apply_zone_id: str | None = None,
        context: Context | None = None,
    ) -> None:
        """Refresh active rooms whose resolved built-in effect changed, outermost-first."""
        raw = BUILTIN_EFFECT_SCENES[scene_key]
        running = {
            zone.zone_id: self._zone_ieees(zone)
            for zone in self.zones.values()
            if self.zone_record(zone.zone_id).active_key == scene_key
            and (prev := before.get(zone.zone_id)) is not None
            and effect_signature(self.zone_effect(zone, raw)) != effect_signature(prev)
        }

        def _prev_brightness(zid: str) -> float | None:
            prev_effect = before.get(zid)
            return None if prev_effect is None else prev_effect.brightness

        await self._async_refresh_active_effects(
            running,
            lambda zone: self.zone_effect(zone, raw),
            _prev_brightness,
            apply_zone_id=apply_zone_id,
            context=context,
        )

    async def _async_finish_builtin_change(
        self,
        attr: SceneAttr,
        scene_key: str,
        before_standards: Mapping[str, StandardScene],
        before_effects: Mapping[str, EffectScene],
        *,
        apply_zone_id: str | None = None,
        context: Context | None = None,
    ) -> None:
        """Invalidate caches, notify listeners, and live-refresh rooms after a global edit."""
        if attr == "standard_scenes":
            self._forget_changed_standards(scene_key, before_standards)
        self._library_updated()
        if attr == "smart_scenes":
            self._restart_lamp_timers()
            await self._async_refresh_smart_scene(scene_key)
            self._sync_smart_timers()
        elif attr in ("standard_scenes", "palettes"):
            self._sync_smart_timers()
        if not self.is_closed:
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
        if attr == "effects" and not self.is_closed:
            await self._async_refresh_changed_effects(
                scene_key,
                before_effects,
                apply_zone_id=apply_zone_id,
                context=context,
            )

    async def async_reset_zone_scene(
        self,
        zone_id: str,
        scene_key: str,
        *,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """Clear per-room overrides for one built-in scene without adding it when absent."""
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            zone = self.zones.get(zone_id)
            if zone is None:
                raise KeyError(zone_id)
            target = builtin_settings_map(zone, scene_key, self.palettes)
            if target is None:
                raise KeyError(scene_key)
            attr, settings_map = target
            before_standard = (
                self.zone_standard_scene(zone, STANDARD_SCENES[scene_key])[0]
                if attr == "standard_scenes"
                else None
            )
            before_effect = (
                self.zone_effect(zone, BUILTIN_EFFECT_SCENES[scene_key])
                if attr == "effects"
                else None
            )
            if settings_map.pop(scene_key, None) is None:
                return
            await self._async_finish_zone_builtin_locked(
                zone,
                attr,
                scene_key,
                before_standard,
                before_effect,
                apply=apply,
                only_if_active=True,
                context=context,
            )

    async def async_save_builtin_scene(
        self,
        scene_key: str,
        settings: BuiltinSceneSettings,
        *,
        zone_id: str | None = None,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """Save global (all-room) overrides for a built-in scene and refresh affected rooms."""
        if self.is_closed:
            return
        attr, settings_map = self._global_settings_target(scene_key, settings)
        zone: ZoneConfig | None = None
        if zone_id is not None and (zone := self.zones.get(zone_id)) is None:
            raise KeyError(zone_id)
        cleaned: BuiltinSceneSettings = (
            replace(settings, name=None) if settings.name is not None else settings
        )
        before_standards, before_effects = self._snapshot_builtins(attr, scene_key)
        if cleaned.is_default():
            settings_map.pop(scene_key, None)
        else:
            settings_map[scene_key] = cleaned
        if zone is not None:
            offered_changed = self._ensure_builtin_offered(zone, scene_key, attr)
            stripped_changed = strip_zone_non_name_override(zone, scene_key, attr)
            if offered_changed or stripped_changed:
                self._persist_zones()
        await self._async_finish_builtin_change(
            attr,
            scene_key,
            before_standards,
            before_effects,
            apply_zone_id=zone_id if apply else None,
            context=context,
        )

    async def async_reset_builtin_scene(
        self,
        scene_key: str,
        *,
        zone_id: str | None = None,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """Clear global overrides for one built-in scene and refresh affected rooms."""
        if self.is_closed:
            return
        target = builtin_override_map(self._global_overrides, scene_key, self.palettes)
        if target is None:
            raise KeyError(scene_key)
        if zone_id is not None and zone_id not in self.zones:
            raise KeyError(zone_id)
        attr, settings_map = target
        if scene_key not in settings_map:
            return
        before_standards, before_effects = self._snapshot_builtins(attr, scene_key)
        settings_map.pop(scene_key, None)
        await self._async_finish_builtin_change(
            attr,
            scene_key,
            before_standards,
            before_effects,
            apply_zone_id=zone_id if apply else None,
            context=context,
        )

    async def async_reset_builtin_scenes(
        self,
        scene_keys: Sequence[str],
        *,
        context: Context | None = None,
    ) -> None:
        """Reset each specified built-in scene that currently has a global override."""
        for key in dict.fromkeys(scene_keys):
            if self.has_global_scene_override(key):
                await self.async_reset_builtin_scene(key, context=context)

    async def async_save_custom_effect(
        self,
        zone_id: str,
        effect: EffectScene,
        *,
        add_to_zone: bool = False,
        context: Context | None = None,
    ) -> None:
        """Save a custom Hue effect, optionally offering it and refreshing the rooms running it."""
        previous_effect = self.effects.get(effect.key)
        self.effects[effect.key] = effect
        if self._offer_on_zones(zone_id, effect.key, add_to_zone=add_to_zone):
            self._persist_zones()
        self._library_updated()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
        if previous_effect is None:
            return
        running = {
            zone.zone_id: self._zone_ieees(zone)
            for zone in self.zones.values()
            if self.zone_record(zone.zone_id).active_key == effect.key
        }
        await self._async_refresh_active_effects(
            running,
            lambda _zone: effect,
            lambda _zid: previous_effect.brightness,
            context=context,
        )

    @callback
    def async_delete_custom_effect(
        self, effect_key: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom effect from all zones, active records, layouts and the library."""
        self.effects.pop(effect_key, None)
        if self._withdraw_from_zones(
            self.zones.values(), effect_key, attr="effects", context=context
        ):
            self._persist_zones()
        self._library_updated()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    async def _async_stop_tracked_effect_lamps(self, zone_id: str, lamps: Sequence[Lamp]) -> None:
        """Stop any `0xFC03` Hue effects currently tracked for `lamps`."""
        to_stop = [lamp for lamp in lamps if lamp.ieee in self._active_effect_lamps]
        if not to_stop:
            return
        await self._engine.async_stop_effect(zone_id, to_stop)
        for lamp in to_stop:
            self._active_effect_lamps.pop(lamp.ieee, None)
            self._active_effect_bases.pop(lamp.ieee, None)
        self._schedule_save()
        self._notify_playback_updated()

    async def async_preview_palette(
        self,
        zone_id: str,
        colors: list[PaletteColor],
        *,
        color_temperature: ColorTemperature | None = None,
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Preview palette colours on `zone_id`, capturing a restore snapshot on first preview.

        :raises HomeAssistantError: The zone's group or light is unknown, or sending failed.
        """
        await self._previews.async_preview_palette(
            zone_id,
            colors,
            color_temperature=color_temperature,
            owner=owner,
            context=context,
        )

    async def async_preview_effect(
        self,
        zone_id: str,
        effect: EffectScene,
        *,
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Preview a Hue effect live on `zone_id`, capturing a restore snapshot on first preview.

        :raises HomeAssistantError: The zone's group or light is unknown, or sending failed.
        """
        await self._previews.async_preview_effect(zone_id, effect, owner=owner, context=context)

    async def async_end_preview(
        self,
        zone_id: str,
        *,
        restore: bool,
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """Finish a palette or effect preview on `zone_id`, restoring prior state when requested."""
        await self._previews.async_end_preview(
            zone_id, restore=restore, owner=owner, context=context
        )

    @callback
    def set_zone_clusters(self, zone_id: str, clusters: list[list[str]]) -> None:
        """Set the matched lights of a zone and save; start colours are worked out at each start."""
        self.zones[zone_id].clusters = clusters
        self._persist_zones()

    @callback
    def _persist_zones(self) -> None:
        """Persist current zones to config entry options without reloading the entry."""
        self.bump_subscribe_cache()
        self.hass.config_entries.async_update_entry(
            self._entry,
            options={
                **self._entry.options,
                CONF_ZONES: [zone.to_dict() for zone in self.zones.values()],
            },
        )

    @callback
    def smart_scene_current_slot(
        self, zone: ZoneConfig | None, smart_key: str
    ) -> tuple[str | None, str | None]:
        """Return `(slot_key, slot_label)` for `smart_key` on `zone` or its default schedule."""
        if zone is not None:
            record = self.zone_record(zone.zone_id)
            if (
                record.active_kind is SceneKind.SMART
                and record.active_key == smart_key
                and record.smart_slot_scene is not None
            ):
                slot_key = record.smart_slot_scene
                return slot_key, self.scene_label(zone, slot_key)
        effective_zone = _DEFAULT_ZONE if zone is None else zone
        try:
            slot_key = self._smart_scenes.current_window(
                effective_zone, smart_key
            ).current_slot.scene_key
        except KeyError, ValueError:
            return None, None
        return slot_key, self.scene_label(zone, slot_key)

    @callback
    def next_smart_slot_boundary(self) -> datetime | None:
        """Return the earliest upcoming UTC smart scene transition across all zones."""
        earliest: datetime | None = None
        for zone in self.zones.values():
            for smart_key in zone.smart_scenes:
                if smart_key not in SMART_SCENES and smart_key not in self.custom_smart_scenes:
                    continue
                try:
                    next_utc = self._smart_scenes.current_window(zone, smart_key).next_fire_utc
                except KeyError, ValueError:
                    continue
                if next_utc is not None and (earliest is None or next_utc < earliest):
                    earliest = next_utc
        return earliest

    @callback
    def zone_expected_on(self, zone_id: str) -> frozenset[str]:
        """Return the lamps the zone's scene switched on; empty when the zone is not watched."""
        return self._tracker.expected_on(zone_id)

    @callback
    def zone_light_entity_id(self, zone: ZoneConfig) -> str | None:
        """Resolve the entity id of a zone's group or single light."""
        return er.async_resolve_entity_id(er.async_get(self.hass), zone.entity_id)

    @callback
    def zone_device_entry(self, zone: ZoneConfig) -> dr.AnyDeviceEntry | None:
        """Return the device of a zone's group or light, None while its light entity is gone."""
        if (entity_id := self.zone_light_entity_id(zone)) is None:
            return None
        return async_entity_id_to_device(self.hass, entity_id)

    @callback
    def zone_area_id(self, zone: ZoneConfig) -> str | None:
        """Return the area id of `zone`, falling back to a single shared member-lamp area."""
        entities = er.async_get(self.hass)
        devices = dr.async_get(self.hass)
        light_entity_id = self.zone_light_entity_id(zone)
        if (
            light_entity_id is not None
            and (area_id := entity_area_id(light_entity_id, entities, devices)) is not None
        ):
            return area_id
        try:
            lamps = self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return None
        distinct_areas = {
            area_id
            for lamp in lamps
            if (area_id := entity_area_id(lamp.entity_id, entities, devices)) is not None
        }
        return next(iter(distinct_areas)) if len(distinct_areas) == 1 else None

    @callback
    def zone_palettes(self, zone: ZoneConfig) -> list[Palette]:
        """Return the palettes a zone offers, resolved for `zone` and sorted by label."""
        palettes = [
            self.zone_palette(zone, self.palettes[p])
            for p in dict.fromkeys(zone.palettes)
            if p in self.palettes
        ]
        return sorted(
            palettes, key=lambda palette: self._resolved_palette_label(zone, palette).casefold()
        )

    @callback
    def zone_record(self, zone_id: str) -> ZoneStateRecord:
        """
        Return what a zone shows without keeping a default.

        Callers must not mutate the returned record.
        """
        if (record := self._zone_records.get(zone_id)) is not None:
            return record
        return ZoneStateRecord()

    @callback
    def _ensure_record(self, zone_id: str) -> ZoneStateRecord:
        """Return the live record of a zone, creating one if missing."""
        return self._zone_records.setdefault(zone_id, ZoneStateRecord())

    @callback
    def resolve_scene_kind(self, zone: ZoneConfig | None, key: str) -> SceneKind | None:
        """
        Return what kind of scene a key names in a zone (or the shared library when None).

        :return: None for a key that names no scene, like a deleted saved scene or palette.
        """
        if key in SMART_SCENES or key in self.custom_smart_scenes:
            return SceneKind.SMART
        if key in STANDARD_SCENES:
            return SceneKind.STANDARD
        if zone is not None and any(captured.key == key for captured in zone.captured_scenes):
            return SceneKind.SAVED
        if key in self.effects:
            return SceneKind.EFFECT
        if key in self.palettes:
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
            custom_smart_scenes=self.custom_smart_scenes,
            effects=self.effects,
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
            effects=self.effects,
            palettes=self.palettes,
            palette_name=self.palette_name,
        )

    @callback
    def is_library_key(self, key: str) -> bool:
        """Return whether `key` identifies a scene in the shared library."""
        return is_library_key(key, self.custom_smart_scenes, self.effects, self.palettes)

    @callback
    def ordered_library_keys(self, chosen: Sequence[str]) -> list[str]:
        """Return valid library keys from `chosen`, deduplicated in the given order."""
        return ordered_library_keys(chosen, self.custom_smart_scenes, self.effects, self.palettes)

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
        partition_zone_scenes(zone, chosen, self.custom_smart_scenes, self.effects, self.palettes)

    @callback
    def capture_lamp_states(self, zone: ZoneConfig) -> dict[str, LampState]:
        """
        Return the current state of a zone's lamps by IEEE, to save as a scene.

        Unavailable lamps are left out.

        :raises HomeAssistantError: The zone's group or light is unknown.
        """
        return {
            lamp.ieee: _lamp_state(lamp, state)
            for lamp in self.zone_lamps(zone)
            if (state := self.hass.states.get(lamp.entity_id)) is not None
            and state.state in (STATE_ON, STATE_OFF)
        }

    @callback
    def build_captured_scene(
        self,
        zone: ZoneConfig,
        existing: CapturedScene | None,
        name: str,
        *,
        replace: bool = False,
    ) -> CapturedScene | None:
        """
        Build a new or updated `CapturedScene` from the zone's lamps, or None if ids are full.

        :raises HomeAssistantError: The zone's group or light is unknown.
        """
        if existing is None:
            used_ids = {scene.scene_id for scene in zone.captured_scenes}
            scene_id = next((sid for sid in CAPTURED_SCENE_IDS if sid not in used_ids), None)
            if scene_id is None:
                return None
            return CapturedScene(
                key=f"captured:{ulid_now()}",
                name=name,
                scene_id=scene_id,
                lamps=self.capture_lamp_states(zone),
            )
        lamps = self.capture_lamp_states(zone) if replace else existing.lamps
        return CapturedScene(
            key=existing.key,
            name=name,
            scene_id=existing.scene_id,
            lamps=lamps,
        )

    async def async_activate(
        self,
        zone_id: str,
        key: str,
        *,
        speed: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
        transition: float | None = None,
        dynamic: bool | None = None,
        color_preset: int | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Start a smart scene, standard scene, saved scene, native Hue effect or palette on a zone.

        The lamps recall a standard or saved scene; it is stored in lamps that do not store it
        yet. On/off lights store no such scene and are switched on or off instead. Dynamic
        lamps animate a palette unless recalled statically; the other lights get a static colour
        or colour temperature from it. Hue effects lamps play native effects on `0xFC03`; other
        lights get a static colour or white from the chosen colour chip. Then sends
        `SIGNAL_ZONE_ACTIVATED` for the zone.

        :param zone_id: `ZoneConfig.zone_id` of the zone.
        :param key: Key of a built-in or custom 24-hour smart scene, standard scene, saved scene or
            Hue effect, or id of a palette.
        :param speed: Animation speed 0..1 instead of the palette's or effect's default; not
            used by a standard or saved scene.
        :param brightness: Brightness 1..255 for all lamps instead of the scene's.
        :param brightness_scale: Multiplier 0.01..1 applied to the scene's own brightness; ignored
            when `brightness` is set.
        :param transition: Transition time in seconds.
        :param dynamic: Whether a palette animates instead of recalling its start colours
            statically; None defaults to True when the palette has at least two colours. Ignored
            for other scene kinds.
        :param color_preset: 1-based colour preset index for a Hue effect.
        :raises HomeAssistantError: The zone's group or light is unknown, `color_preset` is
            invalid, or the command could not be sent.
        """
        # one activation per zone at a time, so the lights and the zone's signal end up with
        # the start that came last; a closed manager starts nothing
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            await self._async_activate_locked(
                zone_id,
                key,
                speed=speed,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                dynamic=dynamic,
                color_preset=color_preset,
                context=context,
            )

    @callback
    def lamp_can_pause(self, lamp: Lamp, own: LampScene) -> bool:
        """Return whether the lamp is a dynamic one running a palette of two or more colours."""
        zone = self.zones.get(own.zone_id)
        raw_palette = self.palettes.get(own.key)
        palette = self.zone_palette(zone, raw_palette) if raw_palette is not None else None
        return (
            lamp.kind is LampKind.DYNAMIC
            and palette is not None
            and len(palette.colors) >= _MIN_ANIMATED_COLORS
        )

    @callback
    def lamp_scene_zone_id(self, zone_id: str, entity_id: str) -> str | None:
        """Return the room a light's Own Scene was started from, or None when it has none."""
        lamp = self._resolve_zone_lamp(self.zone_lamps(self.zones[zone_id]), entity_id)
        return own.zone_id if (own := self._lamp_scenes.get(lamp.ieee)) else None

    async def _async_set_lamp_playing(
        self,
        zone_id: str,
        entity_id: str,
        playing: bool,
        *,
        context: Context | None,
    ) -> None:
        """Play or pause a single lamp's Own Scene, retrying once if its owning zone moved."""
        target_zone_id = self.lamp_scene_zone_id(zone_id, entity_id) or zone_id
        for attempt in range(2):
            async with self._locks[target_zone_id]:
                if self.is_closed:
                    return
                zone = self.zones[target_zone_id]
                all_lamps = self.zone_lamps(zone)
                lamp = self._resolve_zone_lamp(all_lamps, entity_id)
                own = self._lamp_scenes.get(lamp.ieee)
                if own is None or own.zone_id not in self.zones:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_own_scene"
                    )
                if own.zone_id != target_zone_id:
                    if attempt == 0:
                        target_zone_id = own.zone_id
                        continue
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_own_scene"
                    )
                if not self.lamp_can_pause(lamp, own):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_own_scene"
                    )
                activation_context = context or Context()
                self._tracker.begin_lamp_activation((lamp.ieee,), activation_context.id)
                try:
                    try:
                        outcome = await self._async_start(
                            zone,
                            all_lamps,
                            self.zone_palette(zone, self.palettes[own.key]),
                            speed=None,
                            brightness=None,
                            transition=None,
                            dynamic=playing,
                            context=activation_context,
                            only=[lamp],
                            groupcast=False,
                        )
                        self._filter_reached([lamp], outcome)
                    except TransportError as err:
                        self.mark_lamps_unresponsive((lamp.ieee,))
                        raise send_failed(err) from err
                    if self._closed or self._lamp_scenes.get(lamp.ieee) is not own:
                        return
                    own.paused = not playing
                    self._tracker.record_lamp_activation(
                        zone.zone_id,
                        [lamp],
                        outcome,
                        transition=None,
                        context=activation_context,
                        clear_on_off=True,
                    )
                    self._schedule_save()
                    self.bump_subscribe_cache()
                    async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)
                finally:
                    unmarked_lamps = self._tracker.end_lamp_activation(
                        (lamp.ieee,), activation_context.id
                    )
                    for ieee in unmarked_lamps:
                        self._tracker.check_lamp_off(ieee)
                return

    async def async_set_playing(
        self,
        zone_id: str,
        playing: bool,
        *,
        entity_id: str | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Play or pause the palette a zone runs, or the one a single lamp runs as its Own Scene.

        For a zone, does nothing unless it runs a palette that can animate. Records the state
        without sending anything when all of the zone's dynamic lamps are off. Leaves the state
        unchanged when applying fails.

        :param zone_id: `ZoneConfig.zone_id` of the zone.
        :param playing: Whether the palette plays (True) or is paused on its start colours.
        :param entity_id: Light whose Own Scene to play or pause; None for the zone's scene.
        :raises HomeAssistantError: The zone's group or light is unknown or could not be
            reached, or the light has no moving Own Scene.
        """
        if entity_id is not None:
            await self._async_set_lamp_playing(zone_id, entity_id, playing, context=context)
            return
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            zone = self.zones[zone_id]
            record = self.zone_record(zone_id)
            palette = (
                self.zone_palette(zone, self.palettes[record.active_key])
                if record.active_key is not None and record.active_key in self.palettes
                else None
            )
            if (
                record.active_key is None
                or record.active_kind is not SceneKind.PALETTE
                or palette is None
                or record.dynamic is None
                or record.dynamic == playing
                or (
                    len(palette.colors) < _MIN_ANIMATED_COLORS
                    and not (record.dynamic is True and not playing)
                )
            ):
                return
            all_lamps = self.zone_lamps(zone)
            all_dynamic = [lamp for lamp in all_lamps if lamp.kind is LampKind.DYNAMIC]
            on_dynamic = [
                (lamp, state)
                for lamp in all_dynamic
                if (state := self.hass.states.get(lamp.entity_id)) is not None
                and state.state == STATE_ON
            ]
            if on_dynamic:
                targets = assign_targets(all_lamps, zone.clusters, palette)
                brightness = self._toggle_brightness(record, targets, on_dynamic)
                await self._async_activate_locked(
                    zone_id,
                    record.active_key,
                    speed=record.speed,
                    brightness=brightness,
                    dynamic=playing,
                    context=context,
                    emit_activated=False,
                    lamps=all_lamps,
                    only=[lamp for lamp, _ in on_dynamic],
                    groupcast=len(on_dynamic) == len(all_dynamic),
                )
            else:
                # the rooms inside the zone that show the palette pause or play with it
                nested = self._nested_zones(
                    zone_id,
                    self._tracked_lamps(zone, all_lamps),
                    palette.palette_id,
                    palette.palette_id,
                    partial=True,
                )
                for shown in (zone, *(nested_zone for nested_zone, _ in nested)):
                    self._ensure_record(shown.zone_id).dynamic = playing
            self._schedule_save()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)

    @callback
    def _live_smart_slot_key(self, zone: ZoneConfig, smart_key: str) -> str | None:
        """Return the schedule's current slot scene key on `zone`, or None if unresolvable."""
        try:
            return self._smart_scenes.current_window(zone, smart_key).current_slot.scene_key
        except KeyError, ValueError:
            return None

    @callback
    def zone_lamp_entity_ids(self, zone: ZoneConfig) -> list[str]:
        """Return all lamp entity ids currently belonging to `zone`, or `[]` if unavailable."""
        try:
            lamps = self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return []
        return [lamp.entity_id for lamp in lamps]

    @callback
    def lamp_active_scene_keys(self, zone: ZoneConfig) -> dict[str, str]:
        """Return `{light_entity_id: scene_key}` for lamps in `zone` with an active lamp scene."""
        if not self._lamp_active_keys and not self._lamp_scenes:
            return {}
        try:
            lamps = self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return {}
        result: dict[str, str] = {}
        for lamp in lamps:
            if (active := self._lamp_active_keys.get(lamp.ieee)) is not None:
                if active[0] == zone.zone_id:
                    result[lamp.entity_id] = active[1]
            elif (
                own := self._lamp_scenes.get(lamp.ieee)
            ) is not None and own.zone_id == zone.zone_id:
                result[lamp.entity_id] = own.key
        return result

    @property
    def unresponsive_lamps(self) -> frozenset[str]:
        """Return lamp IEEEs currently marked unresponsive."""
        return self._health.unresponsive_ieees

    @callback
    def unresponsive_lamp_entity_ids(self) -> list[str]:
        """Return sorted entity ids marked unresponsive while still available in HA."""
        return self._health.unresponsive_entity_ids()

    @callback
    def mark_lamps_unresponsive(self, ieees: Iterable[str], *, notify: bool = True) -> bool:
        """Record lamp IEEEs as unresponsive and arm ZDO/state recovery listeners."""
        if self.is_closed:
            return False
        return self._health.mark(ieees, notify=notify)

    @callback
    def clear_lamps_unresponsive(self, ieees: Iterable[str], *, notify: bool = True) -> bool:
        """Clear unresponsive status for lamp IEEEs and refresh recovery listeners."""
        return self._health.clear(ieees, notify=notify and not self.is_closed)

    @callback
    def report_lamp_unresponsive(self, entity_id: str) -> bool:
        """Mark a zone lamp unresponsive after a failed dashboard service call."""
        if self.is_closed:
            return False
        return self._health.report_entity(entity_id)

    async def async_ping_lamp(self, entity_id: str) -> bool:
        """Ping a zone lamp via ZCL On/Off read; clear unresponsive on reply, mark on failure."""
        if (lamp := self._health.resolve_lamp(entity_id)) is None:
            raise KeyError(entity_id)
        if self.is_closed:
            return False
        try:
            await self._transport.async_ping(lamp)
        except TransportError:
            self.mark_lamps_unresponsive((lamp.ieee,))
            return False
        self.clear_lamps_unresponsive((lamp.ieee,))
        return True

    @callback
    def _record_dispatch_health(
        self, failed_ieees: Iterable[str], ok_ieees: Iterable[str] = ()
    ) -> None:
        """Update unresponsive tracking from per-lamp dispatch outcomes."""
        if self.is_closed:
            return
        self._health.record_dispatch(failed_ieees, ok_ieees)

    async def async_start_lamp_scene(
        self, zone_id: str, entity_id: str, key: str, *, context: Context | None = None
    ) -> None:
        """
        Start a scene on one light of a zone as its Own Scene.

        Clears the scene of every room holding the light, as a hand change, and sends by unicast
        to that light only. The Own Scene lasts until the next room scene press.

        :param zone_id: `ZoneConfig.zone_id` of the zone the scene is offered by.
        :param entity_id: Light to start the scene on.
        :param key: Key of a scene the zone offers.
        :raises HomeAssistantError: The light is not in the zone, the scene has nothing for it,
            or the command could not be sent.
        :raises KeyError: `zone_id` is unknown or the zone does not offer `key`.
        """
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            zone = self.zones[zone_id]
            all_lamps = self.zone_lamps(zone)
            lamp = self._resolve_zone_lamp(all_lamps, entity_id)
            if not any(scene.key == key for scene in self.zone_ordered_scenes(zone)):
                raise KeyError(key)
            key, kind, _ = self._validate_lamps_activation(zone, [lamp], key, None)
            activation_context = context or Context()
            await self._async_run_lamps_activation(
                zone,
                [lamp],
                activation_context,
                send=lambda: self._async_send_lamps_scene(
                    zone,
                    [lamp],
                    all_lamps,
                    key,
                    kind,
                    speed=None,
                    brightness=None,
                    brightness_scale=None,
                    transition=None,
                    dynamic=None,
                    color_preset=None,
                    context=activation_context,
                ),
                on_committed=lambda succeeded: self._commit_lamps_scene(
                    zone, succeeded, key, kind, offered=True, dynamic=None
                ),
                kind=kind,
            )

    async def async_activate_lamps(
        self,
        zone_id: str,
        entity_ids: Sequence[str],
        key: str,
        *,
        speed: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
        transition: float | None = None,
        dynamic: bool | None = None,
        color_preset: int | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Start a library or room scene on specific light(s) of a zone by unicast.

        Leaves every other light in the zone untouched, skips unavailable lamps when other
        targets remain, clears active scene records on rooms holding any targeted light, and
        records Own Scene state (plus 24hr lamp timers) when the scene is offered by the zone.

        :param zone_id: `ZoneConfig.zone_id` of the zone holding `entity_ids`.
        :param entity_ids: Light entity ids in the zone to activate.
        :param key: Key of a smart scene, standard scene, saved scene, effect, or palette.
        :raises HomeAssistantError: Any light is not in the zone, `color_preset` is invalid,
            the scene has nothing for the targeted lights, or sending failed.
        """
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            zone = self.zones[zone_id]
            all_zone_lamps = self.zone_lamps(zone, include_unavailable=True)
            resolved_targets = [
                self._resolve_zone_lamp(all_zone_lamps, eid) for eid in dict.fromkeys(entity_ids)
            ]
            if not resolved_targets:
                return
            available_ieees = {lamp.ieee for lamp in self.zone_lamps(zone)}
            target_lamps = [lamp for lamp in resolved_targets if lamp.ieee in available_ieees]
            if not target_lamps:
                return
            key, kind, color_preset = self._validate_lamps_activation(
                zone, target_lamps, key, color_preset
            )
            offered = any(scene.key == key for scene in self.zone_ordered_scenes(zone))
            activation_context = context or Context()
            await self._async_run_lamps_activation(
                zone,
                target_lamps,
                activation_context,
                send=lambda: self._async_send_lamps_scene(
                    zone,
                    target_lamps,
                    all_zone_lamps,
                    key,
                    kind,
                    speed=speed,
                    brightness=brightness,
                    brightness_scale=brightness_scale,
                    transition=transition,
                    dynamic=dynamic,
                    color_preset=color_preset,
                    context=activation_context,
                ),
                on_committed=lambda succeeded: self._commit_lamps_scene(
                    zone, succeeded, key, kind, offered=offered, dynamic=dynamic
                ),
                can_commit=lambda: (
                    zone.zone_id in self.zones and self.resolve_scene_kind(zone, key) is not None
                ),
                kind=kind,
                transition=transition,
                brightness=brightness,
                brightness_scale=brightness_scale,
            )

    def _validate_lamps_activation(
        self,
        zone: ZoneConfig,
        target_lamps: Sequence[Lamp],
        key: str,
        color_preset: int | None,
    ) -> tuple[str, SceneKind, int | None]:
        """Validate target lamps, effect colour preset, and saved/smart availability."""
        kind = self.resolve_scene_kind(zone, key)
        if kind is None:
            raise KeyError(key)
        if kind is SceneKind.EFFECT and color_preset is not None:
            effect = self.effects[key]
            if effect.source is PaletteSource.CUSTOM or not 1 <= color_preset <= len(
                HUE_EFFECTS[effect.base].chips
            ):
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="invalid_color_preset"
                )
            target_key = effect.base if color_preset == 1 else f"{effect.base}:{color_preset}"
            if target_key in zone.effects:
                key = target_key
                color_preset = None
        if (
            kind is SceneKind.SAVED
            and not any(
                scene.key == key and any(lamp.ieee in scene.lamps for lamp in target_lamps)
                for scene in zone.captured_scenes
            )
        ) or (kind is SceneKind.SMART and self._live_smart_slot_key(zone, key) is None):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="nothing_for_light",
                translation_placeholders={"scene": self.scene_label(zone, key) or key},
            )
        return key, kind, color_preset

    async def _async_run_lamps_activation(
        self,
        zone: ZoneConfig,
        target_lamps: Sequence[Lamp],
        context: Context,
        *,
        send: Callable[[], Awaitable[tuple[ActivationOutcome, list[Lamp]] | None]],
        on_committed: Callable[[list[Lamp]], None],
        can_commit: Callable[[], bool] | None = None,
        kind: SceneKind | None = None,
        transition: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
    ) -> None:
        """Run a multi-lamp unicast activation with effect teardown, clearing, and tracking."""
        zone_id = zone.zone_id
        target_ieees = {lamp.ieee for lamp in target_lamps}
        overlapping = [
            other.zone_id
            for other in self.zones.values()
            if other is not zone and bool(target_ieees & self._zone_ieees(other))
        ]
        self._starting.add(zone_id)
        self._tracker.begin_activation(zone_id, context.id, nested=overlapping)
        self._tracker.begin_lamp_activation(target_ieees, context.id)
        try:
            stopped_prior = False
            for lamp in target_lamps:
                if await self._async_stop_prior_lamp_effect(zone_id, lamp):
                    stopped_prior = True
            try:
                result = await send()
            except TransportError as err:
                self.mark_lamps_unresponsive(target_ieees)
                self._finish_aborted_lamp_stop(stopped_prior)
                raise send_failed(err) from err
            except HomeAssistantError:
                self._finish_aborted_lamp_stop(stopped_prior)
                raise
            if self._closed:
                self._finish_aborted_lamp_stop(stopped_prior)
                return
            succeeded = result[1] if result is not None else list(target_lamps)
            self.clear_lamps_unresponsive((lamp.ieee for lamp in succeeded), notify=False)
            if can_commit is not None and not can_commit():
                self._finish_aborted_lamp_stop(stopped_prior)
                return
            for cleared_id in self._cleared_overlapping_zones(zone_id, overlapping, succeeded):
                self.async_clear_zone(cleared_id, context)
            on_committed(succeeded)
            if result is not None and kind is not None and succeeded:
                self._track_lamps_activation(
                    zone_id,
                    succeeded,
                    result[0],
                    kind=kind,
                    context=context,
                    transition=transition,
                    brightness=brightness,
                    brightness_scale=brightness_scale,
                )
            self._schedule_save()
            self._notify_playback_updated()
        finally:
            self._end_lamps_activation(zone_id, target_ieees, context.id)

    @callback
    def _end_lamps_activation(self, zone_id: str, target_ieees: set[str], context_id: str) -> None:
        """Clear in-flight activation tracking and check for zones/lamps switched off meanwhile."""
        self._starting.discard(zone_id)
        unmarked = self._tracker.end_activation(zone_id, context_id)
        for zid in unmarked:
            self._tracker.check_zone_off(zid)
        unmarked_lamps = self._tracker.end_lamp_activation(target_ieees, context_id)
        for ieee in unmarked_lamps:
            self._tracker.check_lamp_off(ieee)

    def _cleared_overlapping_zones(
        self, zone_id: str, overlapping: Sequence[str], succeeded: Sequence[Lamp]
    ) -> list[str]:
        """Return `zone_id` plus any overlapping zones touched by `succeeded` lamps."""
        succeeded_ieees = {lamp.ieee for lamp in succeeded}
        return [
            zone_id,
            *(
                other_id
                for other_id in overlapping
                if (other := self.zones.get(other_id)) is not None
                and succeeded_ieees & self._zone_ieees(other)
            ),
        ]

    @callback
    def _track_lamps_activation(
        self,
        zone_id: str,
        succeeded: Sequence[Lamp],
        outcome: ActivationOutcome,
        *,
        kind: SceneKind,
        context: Context,
        transition: float | None,
        brightness: int | None,
        brightness_scale: float | None,
    ) -> None:
        """Record per-lamp state tracking and start per-lamp fade polling when long enough."""
        self._tracker.record_lamp_activation(
            zone_id,
            succeeded,
            outcome,
            transition=transition,
            context=context,
            allow_animating_color_temp=kind is SceneKind.EFFECT,
            clear_on_off=kind is not SceneKind.SMART,
        )
        self._fade_poller.stop_lamps(lamp.ieee for lamp in succeeded)
        if transition is None or transition < FADE_POLL_MIN_TRANSITION:
            return
        poll_targets = _fade_poll_targets(
            succeeded,
            outcome,
            brightness,
            None if kind is SceneKind.EFFECT else brightness_scale,
        )
        for lamp, level in poll_targets:
            self._fade_poller.start_fade(
                zone_id,
                [(lamp, level)],
                transition,
                context_id=context.id,
                session_key=f"lamp:{lamp.ieee}",
            )

    @callback
    def _commit_lamps_scene(
        self,
        zone: ZoneConfig,
        target_lamps: Sequence[Lamp],
        key: str,
        kind: SceneKind,
        *,
        offered: bool,
        dynamic: bool | None,
    ) -> None:
        """Update Own Scene tracking and 24hr lamp timers after a targeted unicast activation."""
        paused = (
            kind is SceneKind.PALETTE
            and len(self.zone_palette(zone, self.palettes[key]).colors) >= _MIN_ANIMATED_COLORS
            and dynamic is False
        )
        affected_zones: set[str] = {zone.zone_id}
        for lamp in target_lamps:
            if (prev_own := self._lamp_scenes.get(lamp.ieee)) is not None:
                affected_zones.add(prev_own.zone_id)
            if (prev_active := self._lamp_active_keys.get(lamp.ieee)) is not None:
                affected_zones.add(prev_active[0])
            self._smart_scenes.stop_lamp(lamp.ieee)
            self._lamp_active_keys[lamp.ieee] = (zone.zone_id, key)
            if offered:
                self._lamp_scenes[lamp.ieee] = LampScene(zone.zone_id, key, paused=paused)
                if kind is SceneKind.SMART:
                    self._smart_scenes.start_lamp(zone, key, lamp.ieee)
            else:
                self._lamp_scenes.pop(lamp.ieee, None)
        self._emit_zone_lamps_updated(affected_zones)

    def _scaled_slot_lamp_brightness(
        self,
        zone: ZoneConfig,
        slot_key: str,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        brightness_scale: float,
    ) -> int | None:
        """Compute scaled brightness `1..MAX_LEVEL` for one lamp on a smart scene slot."""
        if self.resolve_scene_kind(zone, slot_key) is SceneKind.PALETTE:
            palette = self.zone_palette(zone, self.palettes[slot_key])
            target = assign_targets(all_lamps, zone.clusters, palette)[lamp.ieee]
            return _static_target_brightness(lamp, target, None, brightness_scale)
        recall = self._static_contents(zone, [lamp], slot_key)
        if recall is not None and recall[1]:
            _, content = recall[1][0]
            if lamp.kind is not LampKind.ON_OFF and content.on:
                return _scale_level(content.level, brightness_scale)
        return None

    @staticmethod
    def _filter_reached(targets: Sequence[Lamp], outcome: ActivationOutcome) -> list[Lamp]:
        """Return lamps from `targets` that were reached; raise if none of them were."""
        succeeded = [lamp for lamp in targets if lamp.entity_id not in outcome.unreached]
        if targets and not succeeded:
            raise TransportError(f"could not set {', '.join(lamp.entity_id for lamp in targets)}")
        return succeeded

    async def _async_send_lamps_smart(
        self,
        zone: ZoneConfig,
        target_lamps: list[Lamp],
        all_lamps: list[Lamp],
        key: str,
        slot_key: str,
        *,
        brightness: int | None,
        brightness_scale: float | None,
        transition: float | None,
        context: Context,
    ) -> tuple[ActivationOutcome, list[Lamp]]:
        """Dispatch a 24hr scene slot concurrently across `target_lamps`."""
        fade_s = CATCHUP_TRANSITION_SECONDS if transition is None else transition
        results = await asyncio.gather(
            *(
                self.async_catchup_lamp_locked(
                    zone,
                    slot_key,
                    lamp,
                    all_lamps,
                    brightness=(
                        self._scaled_slot_lamp_brightness(
                            zone, slot_key, lamp, all_lamps, brightness_scale=brightness_scale
                        )
                        if brightness is None and brightness_scale is not None
                        else brightness
                    ),
                    transition=fade_s,
                    context=context,
                )
                for lamp in target_lamps
            ),
            return_exceptions=True,
        )
        succeeded: list[Lamp] = []
        failed_entities: set[str] = set()
        failed_ieees: set[str] = set()
        first_error: Exception | None = None
        for lamp, result in zip(target_lamps, results, strict=True):
            if isinstance(result, BaseException):
                if not isinstance(result, Exception):
                    raise result
                _LOGGER.warning("Could not set %s for smart scene: %s", lamp.entity_id, result)
                failed_entities.add(lamp.entity_id)
                failed_ieees.add(lamp.ieee)
                if first_error is None:
                    first_error = result
            else:
                succeeded.append(lamp)
        self._record_dispatch_health(failed_ieees, (lamp.ieee for lamp in succeeded))
        if not succeeded and first_error is not None:
            raise first_error
        base = self._expected_scene_outcome(
            zone, all_lamps, key, SceneKind.SMART, smart_slot_scene=slot_key
        )
        return (
            ActivationOutcome(
                targets={k: v for k, v in base.targets.items() if k not in failed_ieees},
                static_contents={
                    k: v for k, v in base.static_contents.items() if k not in failed_ieees
                },
                animating=base.animating - failed_entities,
                failed=frozenset(failed_entities),
                unreached=frozenset(failed_entities),
            ),
            succeeded,
        )

    async def _async_send_lamps_scene(
        self,
        zone: ZoneConfig,
        target_lamps: list[Lamp],
        all_lamps: list[Lamp],
        key: str,
        kind: SceneKind,
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None,
        transition: float | None,
        dynamic: bool | None,
        color_preset: int | None,
        context: Context,
    ) -> tuple[ActivationOutcome, list[Lamp]]:
        """Send a scene by unicast only to `target_lamps`, returning `(outcome, succeeded)`."""
        if kind in (SceneKind.STANDARD, SceneKind.SAVED):
            recall = self._static_contents(zone, target_lamps, key)
            included = [lamp for lamp, _ in recall[1]] if recall is not None else []
            outcome = await self._async_recall_static(
                zone,
                all_lamps,
                key,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                context=context,
                only=target_lamps,
                groupcast=False,
            )
            return outcome, self._filter_reached(included, outcome)
        if kind is SceneKind.EFFECT:
            outcome = await self._async_start_effect(
                zone,
                all_lamps,
                self.zone_effect(zone, self.effects[key]),
                speed=speed,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                color_preset=color_preset,
                context=context,
                only=target_lamps,
                groupcast=False,
            )
            return outcome, self._filter_reached(target_lamps, outcome)
        if kind is SceneKind.PALETTE:
            palette = self.zone_palette(zone, self.palettes[key])
            play_dynamic = (
                len(palette.colors) >= _MIN_ANIMATED_COLORS if dynamic is None else dynamic
            )
            outcome = await self._async_start(
                zone,
                all_lamps,
                palette,
                speed=speed,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                dynamic=play_dynamic,
                context=context,
                only=target_lamps,
                groupcast=False,
            )
            return outcome, self._filter_reached(target_lamps, outcome)
        if (
            kind is SceneKind.SMART
            and (slot_key := self._live_smart_slot_key(zone, key)) is not None
        ):
            return await self._async_send_lamps_smart(
                zone,
                target_lamps,
                all_lamps,
                key,
                slot_key,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                context=context,
            )
        return ActivationOutcome(), []

    async def async_set_lamp_effect(
        self,
        zone_id: str,
        entity_id: str,
        base: str | None,
        *,
        xy: tuple[float, float] | None = None,
        mireds: int | None = None,
        brightness: float | None = None,
        speed: float | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Start or stop a native Hue effect on one lamp by unicast.

        When `base` is None, stops any running effect on the lamp and clears any active effect
        Own Scene or active effect room record holding it. When `base` is given, validates lamp
        support, sends the effect by unicast only, and clears overlapping room records and any
        prior Own Scene on the lamp.

        :param zone_id: `ZoneConfig.zone_id` of the room holding `entity_id`.
        :param entity_id: Light entity id to target.
        :param base: Hue effect base key (e.g. `"candle"`), or None to stop the running effect.
        :param xy: Optional CIE xy colour override.
        :param mireds: Optional colour temperature override in mired.
        :param brightness: Optional brightness percentage `1..100`.
        :param speed: Optional effect speed `0..1`.
        :param context: Home Assistant context for the call.
        :raises KeyError: `zone_id` or `base` is unknown.
        :raises HomeAssistantError: The light is not in the zone, does not support `base`, or
            sending failed.
        """
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            zone = self.zones[zone_id]
            all_lamps = self.zone_lamps(zone)
            lamp = self._resolve_zone_lamp(all_lamps, entity_id)
            activation_context = context or Context()
            if base is None:
                overlapping = [
                    other.zone_id
                    for other in self.zones.values()
                    if other is not zone and lamp.ieee in self._zone_ieees(other)
                ]
                await self._async_stop_lamp_effect_locked(
                    zone_id, lamp, overlapping, activation_context
                )
                return
            await self._async_start_lamp_effect_locked(
                zone,
                lamp,
                base,
                xy=xy,
                mireds=mireds,
                brightness=brightness,
                speed=speed,
                context=activation_context,
            )

    async def _async_stop_lamp_effect_locked(
        self,
        zone_id: str,
        lamp: Lamp,
        overlapping: Sequence[str],
        context: Context,
    ) -> None:
        """Stop a single lamp's native Hue effect under `zone_id`'s lock."""
        self._starting.add(zone_id)
        try:
            self._fade_poller.stop_lamps((lamp.ieee,))
            if lamp.hue_effects:
                await self._engine.async_stop_effect(zone_id, [lamp])
            if self._closed:
                return
            popped_lamp = self._active_effect_lamps.pop(lamp.ieee, None) is not None
            popped_base = self._active_effect_bases.pop(lamp.ieee, None) is not None
            changed = popped_lamp or popped_base
            affected_lamp_zones: set[str] = set()
            if (own := self._lamp_scenes.get(lamp.ieee)) is not None and self.resolve_scene_kind(
                self.zones.get(own.zone_id), own.key
            ) is SceneKind.EFFECT:
                self._lamp_scenes.pop(lamp.ieee, None)
                self._lamp_active_keys.pop(lamp.ieee, None)
                self._tracker.clear_lamp(lamp.ieee)
                affected_lamp_zones.add(own.zone_id)
                changed = True
            elif (
                active := self._lamp_active_keys.get(lamp.ieee)
            ) is not None and self.resolve_scene_kind(
                self.zones.get(active[0]), active[1]
            ) is SceneKind.EFFECT:
                self._lamp_active_keys.pop(lamp.ieee, None)
                self._tracker.clear_lamp(lamp.ieee)
                affected_lamp_zones.add(active[0])
                changed = True
            if lamp.hue_effects or changed:
                for cleared_id in (zone_id, *overlapping):
                    if self.zone_record(cleared_id).active_kind is SceneKind.EFFECT:
                        self.async_clear_zone(cleared_id, context)
                        changed = True
            if changed:
                self._schedule_save()
                self._notify_playback_updated()
                self._emit_zone_lamps_updated(affected_lamp_zones)
        finally:
            self._starting.discard(zone_id)

    async def _async_stop_prior_lamp_effect(self, zone_id: str, lamp: Lamp) -> bool:
        """Stop fade polling and any tracked Hue effect on `lamp`; return True if stopped."""
        self._fade_poller.stop_lamps((lamp.ieee,))
        if lamp.ieee not in self._active_effect_lamps:
            return False
        await self._engine.async_stop_effect(zone_id, [lamp])
        self._active_effect_lamps.pop(lamp.ieee, None)
        self._active_effect_bases.pop(lamp.ieee, None)
        return True

    @callback
    def _finish_aborted_lamp_stop(self, stopped_prior: bool) -> None:
        """Persist and notify subscribers if a prior effect stopped before a failed/closed send."""
        if not stopped_prior:
            return
        self._schedule_save()
        if not self._closed:
            self._notify_playback_updated()

    async def _async_start_lamp_effect_locked(
        self,
        zone: ZoneConfig,
        lamp: Lamp,
        base: str,
        *,
        xy: tuple[float, float] | None,
        mireds: int | None,
        brightness: float | None,
        speed: float | None,
        context: Context,
    ) -> None:
        """Start a native Hue effect on one lamp by unicast under `zone.zone_id`'s lock."""
        if base not in HUE_EFFECTS:
            raise KeyError(base)
        if not _runs_native_effect(lamp, base):
            raise HomeAssistantError(f"{lamp.entity_id} does not support {base}")
        effect = _build_lamp_effect(base, xy=xy, mireds=mireds, brightness=brightness, speed=speed)

        async def _send() -> None:
            await self._async_start_effect(
                zone,
                [lamp],
                effect,
                speed=effect.speed,
                brightness=level_from_percent(effect.brightness),
                transition=None,
                color_preset=None,
                context=context,
                groupcast=False,
            )

        def _commit(_succeeded: list[Lamp]) -> None:
            affected_zones: set[str] = set()
            self._smart_scenes.stop_lamp(lamp.ieee)
            self._tracker.clear_lamp(lamp.ieee)
            if (own := self._lamp_scenes.pop(lamp.ieee, None)) is not None:
                affected_zones.add(own.zone_id)
            if (active := self._lamp_active_keys.pop(lamp.ieee, None)) is not None:
                affected_zones.add(active[0])
            self._emit_zone_lamps_updated(affected_zones)

        await self._async_run_lamps_activation(
            zone, [lamp], context, send=_send, on_committed=_commit
        )

    @callback
    def _emit_zone_lamps_updated(self, zone_ids: Iterable[str]) -> None:
        """Emit `SIGNAL_ZONE_LAMPS_UPDATED` once per known zone while the manager is open."""
        if self.is_closed:
            return
        for zone_id in dict.fromkeys(zone_ids):
            if zone_id in self.zones:
                async_dispatcher_send(self.hass, SIGNAL_ZONE_LAMPS_UPDATED.format(zone_id))

    @callback
    def _handle_lamp_cleared(self, ieee: str, context: Context | None = None) -> None:
        """Stop fade polling and clear active scene records when a tracked lamp is invalidated."""
        self._fade_poller.stop_lamps((ieee,))
        self._clear_lamp_scenes((ieee,))

    @callback
    def _drop_stale_lamp_scenes(self) -> None:
        """Forget Own Scenes no longer offered and stale active lamp keys."""
        stale: set[str] = {
            ieee
            for ieee, own in self._lamp_scenes.items()
            if (zone := self.zones.get(own.zone_id)) is None
            or all(scene.key != own.key for scene in self.zone_ordered_scenes(zone))
        }
        stale.update(
            ieee
            for ieee, (zone_id, key) in self._lamp_active_keys.items()
            if (zone := self.zones.get(zone_id)) is None
            or self.resolve_scene_kind(zone, key) is None
        )
        self._clear_lamp_scenes(stale)

    @callback
    def _restart_lamp_timers(self) -> None:
        """Arm the slot timers of the stored 24hr Own Scenes, without catching the lamps up."""
        for ieee, own in self._lamp_scenes.items():
            zone = self.zones[own.zone_id]
            if self.resolve_scene_kind(zone, own.key) is SceneKind.SMART:
                self._smart_scenes.start_lamp(zone, own.key, ieee)

    @callback
    def _clear_lamp_scenes(self, ieees: Iterable[str]) -> None:
        """Forget the Own Scenes of the lamps and tell the subscribers."""
        changed = False
        affected_zones: set[str] = set()
        for ieee in ieees:
            self._tracker.clear_lamp(ieee)
            if (own := self._lamp_scenes.pop(ieee, None)) is not None:
                changed = True
                affected_zones.add(own.zone_id)
            if (active := self._lamp_active_keys.pop(ieee, None)) is not None:
                changed = True
                affected_zones.add(active[0])
            self._smart_scenes.stop_lamp(ieee)
        if changed:
            self._schedule_save()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)
            self._emit_zone_lamps_updated(affected_zones)

    @staticmethod
    def _resolve_zone_lamp(lamps: Sequence[Lamp], entity_id: str) -> Lamp:
        """Return the lamp with `entity_id`; raise `HomeAssistantError` when it is not there."""
        if (lamp := next((item for item in lamps if item.entity_id == entity_id), None)) is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="light_not_found",
                translation_placeholders={"light": entity_id},
            )
        return lamp

    @callback
    def is_paused(self, zone_id: str) -> bool:
        """Return whether the zone runs a palette of two or more colours that is paused."""
        record = self.zone_record(zone_id)
        zone = self.zones.get(zone_id)
        raw_palette = self.palettes.get(record.active_key) if record.active_key else None
        palette = self.zone_palette(zone, raw_palette) if raw_palette is not None else None
        return (
            record.active_kind is SceneKind.PALETTE
            and palette is not None
            and len(palette.colors) >= _MIN_ANIMATED_COLORS
            and record.dynamic is False
        )

    @callback
    def _toggle_brightness(
        self,
        record: ZoneStateRecord,
        targets: dict[str, LampTarget],
        on_dynamic: Sequence[tuple[Lamp, State]],
    ) -> int | None:
        """Return the brightness to keep when toggling dynamic playback on an active palette."""
        return _kept_uniform_level(
            [state for _, state in on_dynamic],
            record,
            [level_from_percent(targets[lamp.ieee].brightness) for lamp, _ in on_dynamic],
        )

    @callback
    def async_clear_zone(self, zone_id: str, context: Context | None = None) -> None:
        """
        Forget the scene a zone shows, keeping its key as the previous one.

        Stops any smart scene timer on the zone and sends `SIGNAL_ZONE_CLEARED` for the zone
        (plus `SIGNAL_SMART_SCENE_SLOT` with None when clearing an active smart scene). The
        rooms inside it that showed its smart scene keep it and run its timer themselves. Does
        nothing when the zone shows no known scene. Lamps running a native Hue effect stay
        tracked in `_active_effect_lamps` because clearing the record sends nothing to stop
        them.

        :param context: Context of what cleared the zone.
        """
        self._tracker.clear_zone(zone_id)
        self._fade_poller.stop_zone(zone_id)
        stopped_smart = self._smart_scenes.stop_zone(zone_id)
        if (record := self._zone_records.get(zone_id)) is None or record.active_key is None:
            if stopped_smart:
                self.bump_subscribe_cache()
                async_dispatcher_send(self.hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)
            return
        was_smart = record.active_kind is SceneKind.SMART
        record.previous_key = record.active_key
        record.active_key = None
        record.active_kind = None
        record.dynamic = None
        record.smart_slot_scene = None
        record.speed = None
        record.brightness = None
        record.updated_at = dt_util.utcnow().isoformat()
        self._schedule_save()
        async_dispatcher_send(self.hass, SIGNAL_ZONE_CLEARED.format(zone_id), context)
        if was_smart or stopped_smart:
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)
        if was_smart and not self.is_closed:
            self._sync_smart_timers()

    @callback
    def _sync_smart_timers(self) -> None:
        """
        Run each zone's 24hr scene timer on the outermost zone that shows the scene.

        A zone whose lamps all lie inside another zone showing the same 24hr scene follows that
        zone's slot changes and runs no timer; of zones with the same lamps, the first one
        drives. Arms a missing timer without sending anything synchronously.
        """
        showing: list[tuple[str, str, frozenset[str]]] = []
        for zone_id, zone in self.zones.items():
            record = self._zone_records.get(zone_id)
            if record is not None and record.active_kind is SceneKind.SMART and record.active_key:
                lamps = frozenset(lamp.entity_id for lamp in self._tracked_lamps(zone, []))
                showing.append((zone_id, record.active_key, lamps))
        for index, (zone_id, key, lamps) in enumerate(showing):
            if lamps and any(
                other_key == key
                and lamps <= other_lamps
                and (lamps != other_lamps or other_index < index)
                and self._zone_scene_matches(self.zones[zone_id], self.zones[other_zone_id], key)
                for other_index, (other_zone_id, other_key, other_lamps) in enumerate(showing)
                if other_index != index
            ):
                self._smart_scenes.stop_zone(zone_id)
            elif not self._smart_scenes.is_scheduled(zone_id):
                self._smart_scenes.restore_zone(self.zones[zone_id], self._zone_records[zone_id])

    async def async_restore(self) -> None:
        """
        Make the stored zone records fit the zones and the library, before the entities load.

        Clears zones whose scene no longer exists and fills missing scene kinds when the key
        still resolves. Then watches the zones that still show a scene, clears those whose lamps
        were all switched off meanwhile, and restores smart scene timers without sending
        anything synchronously to the lamps.
        """
        for zone_id, record in list(self._zone_records.items()):
            if record.active_key is None:
                continue
            zone = self.zones[zone_id]
            resolved = self.resolve_scene_kind(zone, record.active_key)
            # a room that lost its group light is dormant: nothing runs until it is back
            if (
                self.zone_light_entity_id(zone) is None
                or resolved is None
                or (resolved is SceneKind.SMART and record.active_key not in zone.smart_scenes)
            ):
                self.async_clear_zone(zone_id)
            elif record.active_kind is None:
                record.active_kind = resolved
                self._schedule_save()
        self._drop_stale_lamp_scenes()
        self._restart_lamp_timers()
        for ieee, own in list(self._lamp_scenes.items()):
            self._restore_lamp_tracking(ieee, own)
        for zone_id, record in list(self._zone_records.items()):
            if record.active_key is not None:
                self._restore_tracking(self.zones[zone_id], record)
        self._sync_smart_timers()
        self._dashboard.start_listeners()
        self._remove_dropped_zone_scenes()

    @callback
    def async_stop_tracking(self) -> None:
        """Stop watching the zones and cancel all smart scene timers."""
        self._tracker.async_stop()
        self._fade_poller.async_stop()
        self._smart_scenes.async_stop()
        self._dashboard.stop_listeners()
        self._health.stop()

    async def async_shutdown(self) -> None:
        """
        Let the starts in flight end, then close and stop watching the zones.

        Runs after the platforms unload and before saving, so the save holds what the last
        starts recorded. A closed manager starts, records, arms and saves nothing.
        """
        self._draining = True
        self._smart_scenes.async_stop()
        self._fade_poller.async_stop()
        # a start still running after the wait records nothing once closed
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(SHUTDOWN_DRAIN):
                for zone_id in list(self._starting):
                    async with self._locks[zone_id]:
                        pass
        self._closed = True
        self.async_stop_tracking()
        self._previews.clear()

    @callback
    def async_update_palettes(self, palettes: Iterable[Palette]) -> None:
        """Add custom palettes to the library or replace those with the same id."""
        for palette in palettes:
            self.palettes[palette.palette_id] = palette
        self._library_updated()

    @callback
    def async_remove_palettes(self, palette_ids: Iterable[str]) -> None:
        """Remove custom palettes from the library."""
        for palette_id in palette_ids:
            self.palettes.pop(palette_id, None)
        self._library_updated()

    async def async_remove_scenes_best_effort(
        self, zone: ZoneConfig, scene_ids: Iterable[int]
    ) -> None:
        """Remove standard or saved scenes from a zone's lamps, forgetting them on lookup errors."""
        ids = set(scene_ids)
        if not ids:
            return
        try:
            await self._engine.async_remove(zone, ids, self.zone_lamps(zone))
        except HomeAssistantError as err:
            _LOGGER.warning(
                "Could not remove scenes %s from lamps of zone %s: %s",
                sorted(ids),
                zone.zone_id,
                err,
            )
            self._cache.forget_scenes(zone.scene_group, list(ids), zone.ieee)

    @callback
    def async_rewrite_zone(self, zone_id: str) -> None:
        """Write the zone's scenes to the lamps again on the next activation of each."""
        zone = self.zones[zone_id]
        self._cache.forget_zone(zone_id)
        self._cache.forget_scenes(zone.scene_group, ZONE_SCENE_IDS, zone.ieee)

    @callback
    def forget_lamp(self, ieee: str) -> None:
        """Forget a lamp's stored scenes, Own Scene and tracked effect, so they start fresh."""
        self._cache.forget_lamp(ieee)
        self._fade_poller.stop_lamps((ieee,))
        self._clear_lamp_scenes([ieee])
        popped_base = self._active_effect_bases.pop(ieee, None)
        if (zone_id := self._active_effect_lamps.pop(ieee, None)) is not None:
            self._schedule_save()
            if (
                (rec := self._zone_records.get(zone_id)) is not None
                and rec.active_kind is SceneKind.EFFECT
                and zone_id not in self._active_effect_lamps.values()
            ):
                self.async_clear_zone(zone_id)
        if popped_base is not None:
            self._notify_playback_updated()

    @callback
    def forget_group(self, group_id: int) -> None:
        """Forget the scenes stored under a group, so they are written again when used."""
        self._cache.forget_scenes(group_id, ZONE_SCENE_IDS)

    @callback
    def suppress_lamp(self, zone_id: str, entity_id: str, duration: float) -> None:
        """Ignore colour-drift reports from `entity_id` on `zone_id` for `duration` seconds."""
        self._tracker.suppress_lamp(zone_id, entity_id, duration)

    @callback
    def clear_lamp_expectation(self, zone_id: str, entity_id: str) -> None:
        """Stop checking colour drift for `entity_id` on `zone_id`."""
        self._tracker.clear_lamp_expectation(zone_id, entity_id)

    @callback
    def mirrored_smart_zones(self, zone_id: str, smart_key: str, entity_id: str) -> list[str]:
        """Return child zone ids mirroring `smart_key` from `zone_id` that hold `entity_id`."""
        if (zone := self.zones.get(zone_id)) is None:
            return []
        parent_entities = {lamp.entity_id for lamp in self._tracked_lamps(zone, [])}
        if entity_id not in parent_entities:
            return []
        found: list[str] = []
        for other_id, other in self.zones.items():
            if other_id == zone_id:
                continue
            record = self._zone_records.get(other_id)
            if (
                record is None
                or record.active_kind is not SceneKind.SMART
                or record.active_key != smart_key
                or not self._zone_scene_matches(zone, other, smart_key)
            ):
                continue
            other_entities = {lamp.entity_id for lamp in self._tracked_lamps(other, [])}
            if entity_id in other_entities and other_entities <= parent_entities:
                found.append(other_id)
        return found

    async def async_catchup_lamp_locked(
        self,
        zone: ZoneConfig,
        key: str,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        brightness: int | None = None,
        transition: float = CATCHUP_TRANSITION_SECONDS,
        context: Context | None = None,
    ) -> None:
        """
        Catch up a single re-powered lamp to an active smart scene slot; caller holds the lock.

        Sends strictly unicast commands (or `light.turn_on` for non-dynamic / fallback lamps) and
        never calls `record_activation` so sibling lamps and zone records remain untouched. When
        `context` is supplied, the caller already owns the in-flight tracker flight for `zone`.

        :raises HomeAssistantError: The catch-up command could not be sent.
        """
        kind = self.resolve_scene_kind(zone, key)
        if kind not in ALLOWED_SMART_SLOT_KINDS:
            return
        own_flight = context is None
        activation_context = Context() if context is None else context
        mirrored: list[str] = []
        if own_flight:
            record = self.zone_record(zone.zone_id)
            if record.active_kind is SceneKind.SMART and record.active_key is not None:
                mirrored = self.mirrored_smart_zones(
                    zone.zone_id, record.active_key, lamp.entity_id
                )
            self._tracker.begin_activation(zone.zone_id, activation_context.id, nested=mirrored)
        try:
            await self._async_send_catchup_locked(
                zone,
                key,
                kind,
                lamp,
                all_lamps,
                brightness=brightness,
                transition=transition,
                context=activation_context,
            )
        finally:
            if own_flight:
                for zid in (zone.zone_id, *mirrored):
                    self._tracker.suppress_lamp(zid, lamp.entity_id, CATCHUP_SUPPRESS_SECONDS)
                unmarked = self._tracker.end_activation(zone.zone_id, activation_context.id)
                for zid in unmarked:
                    self._tracker.check_zone_off(zid)

    async def async_apply_lamp_smart_slot_locked(
        self,
        zone: ZoneConfig,
        smart_key: str,
        slot_key: str,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        transition: float = CATCHUP_TRANSITION_SECONDS,
    ) -> None:
        """Apply a 24hr Own Scene slot transition and refresh per-lamp tracking."""
        activation_context = Context()
        self._tracker.begin_lamp_activation((lamp.ieee,), activation_context.id)
        try:
            await self.async_catchup_lamp_locked(
                zone,
                slot_key,
                lamp,
                all_lamps,
                transition=transition,
                context=activation_context,
            )
            if self._closed:
                return
            current_own = self._lamp_scenes.get(lamp.ieee)
            if (
                current_own is None
                or current_own.zone_id != zone.zone_id
                or current_own.key != smart_key
                or zone.zone_id not in self.zones
                or self.resolve_scene_kind(zone, smart_key) is not SceneKind.SMART
                or self.resolve_scene_kind(zone, slot_key) is None
            ):
                return
            outcome = self._expected_scene_outcome(
                zone, all_lamps, smart_key, SceneKind.SMART, smart_slot_scene=slot_key
            )
            self._tracker.record_lamp_activation(
                zone.zone_id,
                [lamp],
                outcome,
                transition=transition,
                context=activation_context,
                clear_on_off=False,
            )
        finally:
            self._tracker.end_lamp_activation((lamp.ieee,), activation_context.id)

    async def _async_send_catchup_locked(
        self,
        zone: ZoneConfig,
        key: str,
        kind: SceneKind,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        brightness: int | None,
        transition: float,
        context: Context,
    ) -> None:
        """Send catch-up commands for one re-powered lamp under the caller's tracker flight."""
        level = None if brightness is None else min(MAX_LEVEL, brightness)
        fade = deciseconds(transition)
        try:
            if kind is SceneKind.PALETTE:
                palette = self.zone_palette(zone, self.palettes[key])
                targets = assign_targets(all_lamps, zone.clusters, palette)
                target = targets[lamp.ieee]
                if lamp.kind is LampKind.DYNAMIC:
                    gradient_lamps = await self._engine.async_gradient_lamps([lamp])
                    is_gradient = lamp.ieee in gradient_lamps
                    content = _scene_content(target, is_gradient)
                    ok = await self._engine.async_start_single_lamp(
                        zone,
                        palette,
                        lamp,
                        content,
                        brightness=level,
                        transition=fade,
                    )
                    if not ok:
                        if is_gradient:
                            target = replace(target, xy=target.gradient.points[0])
                        await self._async_turn_on(lamp, target, brightness, transition, context)
                else:
                    await self._async_turn_on(lamp, target, brightness, transition, context)
            else:
                recall = self._static_contents(zone, [lamp], key)
                if recall is None or not recall[1]:
                    return
                scene_id, contents = recall
                _, static_content = contents[0]
                await self._engine.async_recall_single_lamp(
                    zone,
                    scene_id,
                    lamp,
                    static_content,
                    partial(self._async_set_lamp, context=context),
                    brightness=level,
                    transition=fade,
                )
        except TransportError as err:
            raise send_failed(err) from err

    async def _async_turn_on(
        self,
        lamp: Lamp,
        target: LampTarget,
        brightness: int | None,
        transition: float | None,
        context: Context | None,
    ) -> None:
        """Set a lamp that does not animate to its start state."""
        if lamp.kind is LampKind.ON_OFF:
            async with self._turn_on_sem:
                await self.hass.services.async_call(
                    LIGHT_DOMAIN,
                    SERVICE_TURN_ON,
                    {ATTR_ENTITY_ID: lamp.entity_id},
                    blocking=True,
                    context=context,
                )
            return
        white = lamp.kind in (LampKind.COLOR_TEMP, LampKind.PLAIN)
        if brightness is not None:
            level = brightness
        elif white and target.ct_brightness is not None:
            # lamps without colour show the palette's white at its own brightness
            level = level_from_percent(target.ct_brightness)
        else:
            level = level_from_percent(target.brightness)
        fade_s = SCENE_TRANSITION / 10 if transition is None else transition
        data: dict[str, Any] = {
            ATTR_ENTITY_ID: lamp.entity_id,
            ATTR_BRIGHTNESS: _ha_brightness(level),
            ATTR_TRANSITION: fade_s,
        }
        data.update(_light_color_attrs(lamp, xy=target.xy, mireds=target.mirek or None))
        async with self._turn_on_sem:
            await self.hass.services.async_call(
                LIGHT_DOMAIN, SERVICE_TURN_ON, data, blocking=True, context=context
            )
            self._transport.settle_transition(lamp, transition=fade_s)

    async def async_save(self) -> None:
        """Save the custom library, scene cache, zone records, overrides and dashboard state now."""
        await self._store.async_save(self._data_to_save())

    @callback
    def _library_updated(self) -> None:
        """Persist the library and tell the zones."""
        self._drop_stale_lamp_scenes()
        self._schedule_save()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_LIBRARY_UPDATED)

    @callback
    def _schedule_save(self) -> None:
        """Save the manager state soon, unless closed."""
        if not self._closed:
            self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    @callback
    def _data_to_save(self) -> dict[str, Any]:
        """Return the custom library, scene cache, zone records, overrides and dashboard state."""
        data: dict[str, Any] = {
            "palettes": [
                palette.to_dict()
                for palette in self.palettes.values()
                if palette.source is PaletteSource.CUSTOM
            ],
            **self._cache.as_dict(),
        }
        if self.custom_smart_scenes:
            data[STORE_KEY_CUSTOM_SMART_SCENES] = [
                schedule.to_dict() for schedule in self.custom_smart_scenes.values()
            ]
        if custom_effects := [
            effect.to_dict()
            for effect in self.effects.values()
            if effect.source is PaletteSource.CUSTOM
        ]:
            data[STORE_KEY_CUSTOM_EFFECTS] = custom_effects
        # zones that show nothing known store nothing
        if saved_zones := {
            zone_id: record.to_dict()
            for zone_id, record in self._zone_records.items()
            if not record.is_default()
        }:
            data[STORE_KEY_ZONES] = saved_zones
        if self._active_effect_lamps:
            data[STORE_KEY_EFFECT_LAMPS] = dict(self._active_effect_lamps)
        if saved_bases := {
            ieee: base
            for ieee, base in self._active_effect_bases.items()
            if ieee in self._active_effect_lamps
        }:
            data[STORE_KEY_EFFECT_BASES] = saved_bases
        if self._lamp_scenes:
            data[STORE_KEY_LAMP_SCENES] = {
                ieee: own.to_dict() for ieee, own in self._lamp_scenes.items()
            }
        if (dashboard_data := self._dashboard.serialize()) is not None:
            data[STORE_KEY_DASHBOARD] = dashboard_data
        if not self._global_overrides.is_empty():
            data[STORE_KEY_BUILTIN_OVERRIDES] = self._global_overrides.to_dict()
        return data

    async def _async_activate_locked(
        self,
        zone_id: str,
        key: str,
        *,
        speed: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
        transition: float | None = None,
        dynamic: bool | None = None,
        color_preset: int | None = None,
        context: Context | None = None,
        owner_key: str | None = None,
        owner_kind: SceneKind | None = None,
        emit_activated: bool = True,
        lamps: list[Lamp] | None = None,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Start a scene on a zone; the caller must hold `self._locks[zone_id]`.

        :param dynamic: Whether a palette animates instead of recalling its start colours
            statically; None defaults to True when the palette has at least two colours. Ignored
            for other scene kinds.
        :param color_preset: 1-based colour preset index for a Hue effect.
        :param owner_key: Key of the scene that owns the start, like a smart scene starting
            one of its scenes; the zone shows the owner. Must be passed together with
            `owner_kind`, or both omitted for the started scene itself.
        :param owner_kind: Kind of the owning scene.
        :param emit_activated: Whether to send `SIGNAL_ZONE_ACTIVATED`.
        :param lamps: Pre-resolved available lamps of the zone; resolved from ZHA if omitted.
        :param only: When set, send only to these lamps; the outcome and the zone's tracking
            still cover all `lamps`.
        :param groupcast: Whether a palette or Hue effect groupcasts to the zone's group when
            eligible.
        :return: What the lamps were set to.
        :raises HomeAssistantError: The zone's group or light is unknown, `color_preset` is
            invalid, or the command could not be sent.
        :raises KeyError: `zone_id` or `key` is unknown.
        :raises ValueError: Only one of `owner_key` and `owner_kind` was passed.
        """
        if self.is_closed:
            return ActivationOutcome()
        if (owner_key is None) != (owner_kind is None):
            msg = "owner_key and owner_kind must both be passed or both None"
            raise ValueError(msg)
        zone = self.zones[zone_id]
        kind = self.resolve_scene_kind(zone, key)
        if kind is None:
            raise KeyError(key)
        self._previews.discard_zone(zone_id)
        effective_scale = (
            brightness_scale
            if brightness is None and brightness_scale is not None and brightness_scale < 1.0
            else None
        )
        if kind is SceneKind.SMART:
            if owner_key is not None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="invalid_smart_slot",
                    translation_placeholders={"scene": key},
                )
            return await self._smart_scenes.async_activate_locked(
                zone,
                key,
                brightness=brightness,
                brightness_scale=effective_scale,
                transition=transition,
                context=context,
                emit_activated=emit_activated,
                lamps=lamps,
            )
        zone_lamps = self.zone_lamps(zone) if lamps is None else lamps
        run_dynamic: bool | None = None
        if kind is SceneKind.PALETTE:
            can_animate = (
                len(self.zone_palette(zone, self.palettes[key]).colors) >= _MIN_ANIMATED_COLORS
            )
            run_dynamic = can_animate and (True if dynamic is None else dynamic)
        # one context for the lamps, the record and the entities that show the start
        activation_context = context if context is not None else Context()
        activation = Activation(
            zone=zone,
            lamps=zone_lamps,
            key=key,
            kind=kind,
            speed=speed,
            brightness=brightness,
            brightness_scale=effective_scale,
            transition=transition,
            context=activation_context,
            owner_key=key if owner_key is None else owner_key,
            owner_kind=kind if owner_kind is None else owner_kind,
            emit_activated=emit_activated,
            dynamic=run_dynamic,
            color_preset=color_preset,
            verify_owner=owner_key is None or self.resolve_scene_kind(zone, owner_key) is not None,
        )
        activation = self._validate_activation(activation)
        outcome: ActivationOutcome | None = None
        dispatch_only = self._filter_responsive_targets(zone, zone_lamps, lamps, only)
        self._starting.add(zone_id)
        try:
            try:
                await self._before_dispatch(activation, dispatch_only)
                outcome = await self._dispatch_activation(
                    activation, only=dispatch_only, groupcast=groupcast
                )
            except TransportError as err:
                if zone.group_id is None and len(zone_lamps) == 1:
                    self.mark_lamps_unresponsive((zone_lamps[0].ieee,))
                raise send_failed(err) from err
            self._after_dispatch(activation, outcome, only, sent_only=dispatch_only)
            if activation.emit_activated:
                await self._async_switch_on_plugs(zone, activation.context)
        finally:
            self._starting.discard(zone_id)
            self._finish_dispatch(activation, outcome)
        return outcome

    @callback
    def _filter_responsive_targets(
        self,
        zone: ZoneConfig,
        zone_lamps: Sequence[Lamp],
        lamps: list[Lamp] | None,
        only: Sequence[Lamp] | None,
    ) -> Sequence[Lamp] | None:
        """Skip known-unresponsive members in partial-offline groups without hiding all-offline."""
        if lamps is not None or zone.group_id is None or not self._health.unresponsive_ieees:
            return only
        base_targets = zone_lamps if only is None else list(only)
        responsive = [
            lamp for lamp in base_targets if lamp.ieee not in self._health.unresponsive_ieees
        ]
        if responsive and len(responsive) < len(base_targets):
            return responsive
        return only

    async def _async_switch_on_plugs(self, zone: ZoneConfig, context: Context) -> None:
        """Switch on the zone's plugs (and inner 1-light-group plugs) that are not on."""
        try:
            plug_ids = list(self.zone_plugs(zone))
            if zone.group_id is not None and (zone_ieees := self._zone_ieees(zone)):
                for other in self.zones.values():
                    if (
                        other is not zone
                        and other.group_id is None
                        and (other_ieees := self._zone_ieees(other))
                        and other_ieees <= zone_ieees
                    ):
                        with contextlib.suppress(HomeAssistantError):
                            plug_ids.extend(self.zone_plugs(other))
            plugs = [
                entity_id
                for entity_id in dict.fromkeys(plug_ids)
                if (state := self.hass.states.get(entity_id)) is None or state.state != STATE_ON
            ]
            if plugs:
                await self.hass.services.async_call(
                    SWITCH_DOMAIN,
                    SERVICE_TURN_ON,
                    {ATTR_ENTITY_ID: plugs},
                    blocking=False,
                    context=context,
                )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not switch on the plugs of zone %s: %s", zone.zone_id, err)

    @callback
    def _validate_activation(self, activation: Activation) -> Activation:
        """Validate an effect's colour preset and remap offered preset keys before dispatch."""
        if (preset := activation.color_preset) is None or activation.kind is not SceneKind.EFFECT:
            return activation
        effect = self.effects[activation.key]
        if effect.source is PaletteSource.CUSTOM or not 1 <= preset <= len(
            HUE_EFFECTS[effect.base].chips
        ):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_color_preset"
            )
        target_key = effect.base if preset == 1 else f"{effect.base}:{preset}"
        if target_key in activation.zone.effects:
            new_owner = (
                target_key if activation.owner_key == activation.key else activation.owner_key
            )
            return replace(activation, key=target_key, owner_key=new_owner, color_preset=None)
        return activation

    async def _dispatch_activation(
        self,
        activation: Activation,
        *,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """Send the scene start for `activation` according to its resolved kind."""
        if activation.kind in (SceneKind.STANDARD, SceneKind.SAVED):
            return await self._async_recall_static(
                activation.zone,
                activation.lamps,
                activation.key,
                brightness=activation.brightness,
                brightness_scale=activation.brightness_scale,
                transition=activation.transition,
                context=activation.context,
                only=only,
                groupcast=groupcast,
            )
        if activation.kind is SceneKind.EFFECT:
            return await self._async_start_effect(
                activation.zone,
                activation.lamps,
                self.zone_effect(activation.zone, self.effects[activation.key]),
                speed=activation.speed,
                brightness=activation.brightness,
                brightness_scale=activation.brightness_scale,
                transition=activation.transition,
                color_preset=activation.color_preset,
                context=activation.context,
                only=only,
                groupcast=groupcast,
            )
        assert activation.dynamic is not None
        return await self._async_start(
            activation.zone,
            activation.lamps,
            self.zone_palette(activation.zone, self.palettes[activation.key]),
            speed=activation.speed,
            brightness=activation.brightness,
            brightness_scale=activation.brightness_scale,
            transition=activation.transition,
            dynamic=activation.dynamic,
            context=activation.context,
            only=only,
            groupcast=groupcast,
        )

    async def _before_dispatch(self, activation: Activation, only: Sequence[Lamp] | None) -> None:
        """Ignore the start's own lamp changes and best-effort stop any running Hue effects."""
        zone_id = activation.zone.zone_id
        # rooms inside the zone that show the start too must not end on its own light calls
        nested = self._nested_zones(
            zone_id,
            self._tracked_lamps(activation.zone, activation.lamps),
            activation.owner_key,
            activation.key,
            partial=only is not None,
        )
        self._tracker.begin_activation(
            zone_id, activation.context.id, [nested_zone.zone_id for nested_zone, _ in nested]
        )
        to_stop = [
            lamp
            for lamp in activation.lamps
            if (only is None or lamp in only) and lamp.ieee in self._active_effect_lamps
        ]
        if not to_stop:
            return
        affected = {self._active_effect_lamps[lamp.ieee] for lamp in to_stop}
        await self._engine.async_stop_effect(zone_id, to_stop)
        self._stopped_effect_zones[zone_id] = affected
        for lamp in to_stop:
            self._active_effect_lamps.pop(lamp.ieee, None)
            self._active_effect_bases.pop(lamp.ieee, None)
        self._schedule_save()

    @callback
    def _after_dispatch(
        self,
        activation: Activation,
        outcome: ActivationOutcome,
        only: Sequence[Lamp] | None = None,
        *,
        sent_only: Sequence[Lamp] | None = None,
    ) -> None:
        """Record a successful start on the zone and, unless told not to, signal it."""
        if self._closed:
            return
        zone_id = activation.zone.zone_id
        zone = self.zones.get(zone_id)
        if (
            zone is None
            or self.resolve_scene_kind(zone, activation.key) is None
            or (
                activation.verify_owner
                and self.resolve_scene_kind(zone, activation.owner_key) is None
            )
        ):
            self.async_clear_zone(zone_id, activation.context)
            return
        was_smart = self._record_start(zone_id, activation, outcome)
        stopped_smart = False
        if activation.owner_kind is not SceneKind.SMART:
            stopped_smart = self._smart_scenes.stop_zone(zone_id)
        lamps = self._tracked_lamps(zone, activation.lamps)
        nested = self._nested_zones(
            zone_id, lamps, activation.owner_key, activation.key, partial=only is not None
        )
        keep = [zone_id, *(nested_zone.zone_id for nested_zone, _ in nested)]
        self._tracker.record_activation(
            zone_id,
            lamps,
            outcome,
            transition=activation.transition,
            context=activation.context,
            allow_animating_color_temp=activation.kind is SceneKind.EFFECT,
            keep=keep,
        )
        for nested_zone, nested_lamps in nested:
            self._mirror_start(nested_zone, nested_lamps, activation, outcome, keep)
        sent_filter = sent_only if sent_only is not None else only
        sent_lamps = (
            activation.lamps
            if sent_filter is None
            else [lamp for lamp in activation.lamps if lamp in sent_filter]
        )
        self._fade_poller.stop_zone(zone_id)
        self._fade_poller.stop_lamps(lamp.ieee for lamp in sent_lamps)
        if activation.transition is not None and activation.transition >= FADE_POLL_MIN_TRANSITION:
            self._fade_poller.start_fade(
                zone_id,
                _fade_poll_targets(
                    sent_lamps,
                    outcome,
                    activation.brightness,
                    None if activation.kind is SceneKind.EFFECT else activation.brightness_scale,
                ),
                activation.transition,
                context_id=activation.context.id,
            )
        # lamps the start skipped (switched off by hand or unresponsive) keep their Own Scene
        self._clear_lamp_scenes(
            lamp.ieee for lamp in lamps if sent_filter is None or lamp in sent_filter
        )
        self._notify_after_dispatch(
            zone_id, activation, was_smart=was_smart, stopped_smart=stopped_smart
        )

    @callback
    def _notify_after_dispatch(
        self,
        zone_id: str,
        activation: Activation,
        *,
        was_smart: bool,
        stopped_smart: bool,
    ) -> None:
        """Emit post-activation signals and invalidate the subscribe cache when needed."""
        if activation.emit_activated:
            async_dispatcher_send(
                self.hass,
                SIGNAL_ZONE_ACTIVATED.format(zone_id),
                activation.owner_key,
                activation.context,
            )
        if activation.owner_kind is SceneKind.SMART:
            self.bump_subscribe_cache()
        elif was_smart or stopped_smart:
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)
        if activation.kind is SceneKind.EFFECT or zone_id in self._stopped_effect_zones:
            self._notify_playback_updated()

    @callback
    def _tracked_lamps(self, zone: ZoneConfig, fallback: list[Lamp]) -> list[Lamp]:
        """Return a zone's lamps, unavailable ones included, or `fallback` when ZHA can't tell."""
        try:
            return self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return fallback

    @callback
    def _record_start(
        self, zone_id: str, activation: Activation, outcome: ActivationOutcome
    ) -> bool:
        """Store a start as the zone's record; return whether it showed a smart scene before."""
        record = self._ensure_record(zone_id)
        was_smart = record.active_kind is SceneKind.SMART
        if record.active_key is not None and record.active_key != activation.owner_key:
            record.previous_key = record.active_key
        record.active_key = activation.owner_key
        record.active_kind = activation.owner_kind
        animated = activation.kind in (SceneKind.PALETTE, SceneKind.EFFECT)
        if not animated:
            record.dynamic = None
        else:
            # a start that asked to play but found nothing to animate is not paused
            record.dynamic = True if outcome.animating else (None if activation.dynamic else False)
        record.smart_slot_scene = (
            activation.key if activation.owner_kind is SceneKind.SMART else None
        )
        record.speed = activation.speed if animated else None
        record.brightness = activation.brightness
        record.updated_at = dt_util.utcnow().isoformat()
        self._schedule_save()
        return was_smart

    @callback
    def _zone_scene_matches(self, zone: ZoneConfig, other: ZoneConfig, key: str) -> bool:
        """Return whether `zone` and `other` resolve identical lamp behavior for `key`."""
        if (std := STANDARD_SCENES.get(key)) is not None:
            return self.zone_standard_scene(zone, std) == self.zone_standard_scene(other, std)
        if (eff := self.effects.get(key)) is not None:
            e1, e2 = self.zone_effect(zone, eff), self.zone_effect(other, eff)
            return (e1.xy, e1.mireds, e1.brightness, e1.speed) == (
                e2.xy,
                e2.mireds,
                e2.brightness,
                e2.speed,
            )
        if (pal := self.palettes.get(key)) is not None:
            p1, p2 = self.zone_palette(zone, pal), self.zone_palette(other, pal)
            return (p1.colors, p1.speed, p1.color_temperature) == (
                p2.colors,
                p2.speed,
                p2.color_temperature,
            )
        if key in SMART_SCENES or key in self.custom_smart_scenes:
            s1 = self.resolve_smart_schedule(key, zone)
            s2 = self.resolve_smart_schedule(key, other)
            return (
                s1 is not None
                and s2 is not None
                and s1.slots == s2.slots
                and s1.transition == s2.transition
                and all(self._zone_scene_matches(zone, other, slot.scene_key) for slot in s1.slots)
            )
        return True

    @callback
    def _nested_zones(
        self, zone_id: str, lamps: Sequence[Lamp], owner_key: str, key: str, *, partial: bool
    ) -> list[tuple[ZoneConfig, list[Lamp]]]:
        """
        Return the other zones whose lamps are all among `lamps` and that offer the scene.

        :param owner_key: Key of the scene the zone shows.
        :param key: Key of the scene its lamps get, like the slot of a 24hr scene.
        :param partial: Whether the start only reaches some lamps; then only the zones that
            already show `owner_key` follow it.
        """
        zone = self.zones[zone_id]
        entity_ids = {lamp.entity_id for lamp in lamps}
        found = []
        for other in self.zones.values():
            if (
                other.zone_id == zone_id
                or other.zone_id in self._starting
                or self.zone_light_entity_id(other) is None
            ):
                continue
            if (
                (
                    owner_key not in other.offered_keys
                    and all(captured.key != owner_key for captured in other.captured_scenes)
                )
                or self.resolve_scene_kind(other, key) is None
                or (partial and self.zone_record(other.zone_id).active_key != owner_key)
                or not self._zone_scene_matches(zone, other, owner_key)
                or (key != owner_key and not self._zone_scene_matches(zone, other, key))
            ):
                continue
            try:
                other_lamps = self.zone_lamps(other, include_unavailable=True)
            except HomeAssistantError:
                continue
            if other_lamps and {lamp.entity_id for lamp in other_lamps} <= entity_ids:
                found.append((other, other_lamps))
        return found

    @callback
    def _mirror_start(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        activation: Activation,
        outcome: ActivationOutcome,
        keep: Collection[str],
    ) -> None:
        """Show a start of a bigger zone on `zone`, without sending anything to its lamps."""
        zone_id = zone.zone_id
        if zone_id in self._starting:
            return
        was_smart = self._record_start(zone_id, activation, outcome)
        # the bigger zone drives the lamps, so this zone runs no timer of its own
        stopped = self._smart_scenes.stop_zone(zone_id)
        self._tracker.record_activation(
            zone_id,
            lamps,
            outcome,
            transition=activation.transition,
            context=activation.context,
            allow_animating_color_temp=activation.kind is SceneKind.EFFECT,
            keep=keep,
        )
        if activation.emit_activated:
            async_dispatcher_send(
                self.hass,
                SIGNAL_ZONE_ACTIVATED.format(zone_id),
                activation.owner_key,
                activation.context,
            )
        if activation.owner_kind is SceneKind.SMART:
            self.bump_subscribe_cache()
            async_dispatcher_send(
                self.hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), activation.key
            )
        elif was_smart or stopped:
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)

    @callback
    def _finish_dispatch(self, activation: Activation, outcome: ActivationOutcome | None) -> None:
        """Clear stolen effect zones and restore external change tracking for the zone."""
        try:
            affected = self._stopped_effect_zones.pop(activation.zone.zone_id, set())
            zones_to_check = (
                affected | {activation.zone.zone_id} if outcome is None and affected else affected
            )
            for affected_zone_id in zones_to_check:
                if outcome is not None and affected_zone_id == activation.zone.zone_id:
                    continue
                if (
                    (rec := self._zone_records.get(affected_zone_id)) is not None
                    and rec.active_kind is SceneKind.EFFECT
                    and affected_zone_id not in self._active_effect_lamps.values()
                ):
                    self.async_clear_zone(affected_zone_id, activation.context)
            if outcome is None and affected:
                self._notify_playback_updated()
        finally:
            unmarked = self._tracker.end_activation(activation.zone.zone_id, activation.context.id)
            if outcome is None:
                for zid in unmarked:
                    self._tracker.check_zone_off(zid)

    @callback
    def _restore_tracking(self, zone: ZoneConfig, record: ZoneStateRecord) -> None:
        """
        Watch a zone that shows a scene since before the restart, or clear it when it is off.

        A zone whose lamps cannot be resolved now keeps its scene, unwatched.
        """
        assert record.active_key is not None
        try:
            lamps = self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError as err:
            _LOGGER.debug("Not watching zone %s: %s", zone.zone_id, err)
            return
        expected = expected_lamps(lamps, self._restored_outcome(zone, lamps, record))
        if zone_is_definitely_off(self.hass, expected.on_entities):
            self.async_clear_zone(zone.zone_id)
            return
        self._tracker.restore_zone(
            zone.zone_id,
            lamps,
            expected,
            allow_animating_color_temp=record.active_kind is SceneKind.EFFECT,
        )

    @callback
    def _restore_lamp_tracking(self, ieee: str, own: LampScene) -> None:
        """Restore per-lamp tracking for a persisted Own Scene, clearing off non-smart lamps."""
        zone = self.zones.get(own.zone_id)
        if zone is None:
            return
        kind = self.resolve_scene_kind(zone, own.key)
        if kind is None:
            return
        try:
            lamps = self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError as err:
            _LOGGER.debug("Not watching lamp %s in zone %s: %s", ieee, zone.zone_id, err)
            return
        lamp = next((item for item in lamps if item.ieee == ieee), None)
        if lamp is None:
            return
        slot_key = self._live_smart_slot_key(zone, own.key) if kind is SceneKind.SMART else None
        if kind is SceneKind.SMART and slot_key is None:
            return
        outcome = self._expected_scene_outcome(
            zone,
            lamps,
            own.key,
            kind,
            dynamic=(not own.paused) if kind is SceneKind.PALETTE else None,
            smart_slot_scene=slot_key,
        )
        expected = expected_lamps([lamp], outcome)
        if kind is not SceneKind.SMART and lamp.entity_id in expected.on_entities:
            state = self.hass.states.get(lamp.entity_id)
            if state is not None and state.state == STATE_OFF:
                self._clear_lamp_scenes((ieee,))
                return
        self._tracker.restore_lamp(
            zone.zone_id,
            lamp,
            expected,
            allow_animating_color_temp=kind is SceneKind.EFFECT,
            clear_on_off=kind is not SceneKind.SMART,
        )

    @callback
    def _expected_scene_outcome(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        key: str | None,
        kind: SceneKind | None,
        *,
        dynamic: bool | None = None,
        smart_slot_scene: str | None = None,
    ) -> ActivationOutcome:
        """Return what a scene or smart slot sets `lamps` to, from its definition."""
        is_smart = kind is SceneKind.SMART
        if is_smart and smart_slot_scene is not None:
            key = smart_slot_scene
            kind = self.resolve_scene_kind(zone, key)
        if key is None:
            return ActivationOutcome()
        lamp_list = list(lamps)
        if kind in (SceneKind.STANDARD, SceneKind.SAVED) and (
            recall := self._static_contents(zone, lamp_list, key)
        ):
            return ActivationOutcome(static_contents={lamp.ieee: c for lamp, c in recall[1]})
        if kind is SceneKind.EFFECT and (raw_effect := self.effects.get(key)) is not None:
            effect = self.zone_effect(zone, raw_effect)
            level = level_from_percent(effect.brightness)
            return ActivationOutcome(
                static_contents={
                    lamp.ieee: StaticSceneContent(
                        MAX_LEVEL if lamp.kind is LampKind.ON_OFF else level,
                        effect.mireds,
                        xy=effect.xy,
                    )
                    for lamp in lamp_list
                },
                animating=frozenset(
                    lamp.entity_id for lamp in lamp_list if _runs_native_effect(lamp, effect.base)
                ),
            )
        if kind is SceneKind.PALETTE and (raw_palette := self.palettes.get(key)) is not None:
            palette = self.zone_palette(zone, raw_palette)
            # dynamic lamps animate unless the start found none that could; smart scenes recall
            # palette slots statically unless a record explicitly states dynamic=True
            animate = len(palette.colors) >= _MIN_ANIMATED_COLORS and (
                dynamic is True if is_smart else dynamic is not False
            )
            return ActivationOutcome(
                targets=assign_targets(lamp_list, zone.clusters, palette),
                animating=frozenset(
                    lamp.entity_id
                    for lamp in lamp_list
                    if animate and lamp.kind is LampKind.DYNAMIC
                ),
            )
        return ActivationOutcome()

    @callback
    def _restored_outcome(
        self, zone: ZoneConfig, lamps: list[Lamp], record: ZoneStateRecord
    ) -> ActivationOutcome:
        """Return what the active scene of a zone set its lamps to, from its definition."""
        return self._expected_scene_outcome(
            zone,
            lamps,
            record.active_key,
            record.active_kind,
            dynamic=record.dynamic,
            smart_slot_scene=record.smart_slot_scene,
        )

    async def _async_recall_static(
        self,
        zone: ZoneConfig,
        lamps: list[Lamp],
        key: str,
        *,
        brightness: int | None,
        brightness_scale: float | None = None,
        transition: float | None,
        context: Context,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Recall a standard or saved scene on the lamps of a zone.

        :param only: When set, recall it on these lamps only; the outcome still covers all `lamps`.

        :raises TransportError: The recall could not be sent.
        """
        recall = self._static_contents(zone, lamps, key)
        assert recall is not None
        scene_id, contents = recall
        included = {lamp for lamp, _ in contents}
        target_contents = (
            contents if only is None else [(lamp, c) for lamp, c in contents if lamp in only]
        )
        set_lamp = partial(self._async_set_lamp, context=context)
        fade = None if transition is None else deciseconds(transition)
        absent = [lamp for lamp in lamps if lamp not in included]
        scaled: int | None = None
        lamp_brightness: dict[str, int] | None = None
        if brightness is None and brightness_scale is not None:
            dimmable_levels = {
                c.level for lamp, c in target_contents if lamp.kind is not LampKind.ON_OFF and c.on
            }
            if len(dimmable_levels) > 1:
                lamp_brightness = {
                    lamp.ieee: _scale_level(content.level, brightness_scale)
                    for lamp, content in target_contents
                    if lamp.kind is not LampKind.ON_OFF and content.on
                }
            else:
                scaled = (
                    _scale_level(next(iter(dimmable_levels)), brightness_scale)
                    if dimmable_levels
                    else None
                )
        else:
            scaled = None if brightness is None else min(MAX_LEVEL, brightness)
        failed = await self._engine.async_recall(
            zone,
            scene_id,
            target_contents,
            set_lamp,
            brightness=scaled,
            lamp_brightness=lamp_brightness,
            transition=fade,
            groupcast=groupcast,
            absent=absent,
        )
        failed_ieees = {lamp.ieee for lamp in failed}
        ok_ieees = (
            [lamp.ieee for lamp, _ in target_contents if lamp.ieee not in failed_ieees]
            if zone.group_id is None or not groupcast
            else ()
        )
        self._record_dispatch_health(failed_ieees, ok_ieees)
        failed_entities = frozenset(lamp.entity_id for lamp in failed)
        return ActivationOutcome(
            static_contents={
                lamp.ieee: content for lamp, content in contents if lamp.ieee not in failed_ieees
            },
            failed=failed_entities,
            unreached=failed_entities,
        )

    async def _async_start(
        self,
        zone: ZoneConfig,
        lamps: list[Lamp],
        palette: Palette,
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None = None,
        transition: float | None,
        dynamic: bool = True,
        context: Context,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Start a palette on the lamps of a zone.

        :param only: When set, send only to these lamps and skip the others (so off lamps stay
            off), still assigning start colours from all `lamps`.
        :param groupcast: Whether to groupcast to the zone's group when it has one.
        :raises TransportError: The start could not be sent.
        """
        targets = assign_targets(lamps, zone.clusters, palette)
        send = lamps if only is None else [lamp for lamp in lamps if lamp in only]
        dynamic_lamps = [lamp for lamp in send if lamp.kind is LampKind.DYNAMIC]
        non_dynamic = [lamp for lamp in send if lamp.kind is not LampKind.DYNAMIC]
        failed, gradient_lamps, dynamic_error = await self._async_start_dynamic_lamps(
            zone,
            palette,
            dynamic_lamps,
            targets,
            speed=speed,
            brightness=brightness,
            brightness_scale=brightness_scale,
            transition=transition,
            dynamic=dynamic,
            groupcast=groupcast,
            allow_failure=bool(non_dynamic),
        )
        dynamic_unreached = (
            frozenset(lamp.entity_id for lamp in dynamic_lamps)
            if dynamic_error is not None
            else frozenset()
        )
        dynamic_failed_ieees = (
            frozenset(lamp.ieee for lamp in dynamic_lamps)
            if dynamic_error is not None
            else frozenset()
        )
        # lamps that could not store the scene still get their start colour, gradient lamps
        # the first point of their gradient
        for lamp in failed:
            if lamp.ieee in gradient_lamps:
                target = targets[lamp.ieee]
                targets[lamp.ieee] = replace(target, xy=target.gradient.points[0])
        static = non_dynamic + failed
        results = await asyncio.gather(
            *(
                self._async_turn_on(
                    lamp,
                    targets[lamp.ieee],
                    _static_target_brightness(
                        lamp, targets[lamp.ieee], brightness, brightness_scale
                    ),
                    transition,
                    context,
                )
                for lamp in static
            ),
            return_exceptions=True,
        )
        turn_on_failed_set: set[str] = set()
        turn_on_failed_ieees: list[str] = []
        ok_ieees: list[str] = []
        for lamp, result in zip(static, results, strict=True):
            if isinstance(result, BaseException) and not isinstance(result, Exception):
                raise result
            if isinstance(result, Exception):
                _LOGGER.warning("Could not set %s to its start state: %s", lamp.entity_id, result)
                turn_on_failed_set.add(lamp.entity_id)
                turn_on_failed_ieees.append(lamp.ieee)
            else:
                ok_ieees.append(lamp.ieee)
        if dynamic_error is None and (zone.group_id is None or not groupcast):
            ok_ieees.extend(lamp.ieee for lamp in dynamic_lamps if lamp not in failed)
        self._record_dispatch_health((*dynamic_failed_ieees, *turn_on_failed_ieees), ok_ieees)
        turn_on_failed = frozenset(turn_on_failed_set)
        if dynamic_error is not None and len(turn_on_failed) == len(non_dynamic):
            raise dynamic_error
        return ActivationOutcome(
            targets=targets,
            animating=(
                frozenset(
                    lamp.entity_id
                    for lamp in dynamic_lamps
                    if lamp not in failed and lamp.entity_id not in dynamic_unreached
                )
                if dynamic
                else frozenset()
            ),
            failed=frozenset(lamp.entity_id for lamp in failed)
            | turn_on_failed
            | dynamic_unreached,
            unreached=turn_on_failed | dynamic_unreached,
        )

    async def _async_start_dynamic_lamps(
        self,
        zone: ZoneConfig,
        palette: Palette,
        dynamic_lamps: list[Lamp],
        targets: Mapping[str, LampTarget],
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None,
        transition: float | None,
        dynamic: bool,
        groupcast: bool,
        allow_failure: bool,
    ) -> tuple[list[Lamp], set[str], TransportError | None]:
        """Dispatch dynamic palette lamps, optionally deferring unicast errors to siblings."""
        if not dynamic_lamps:
            return [], set(), None
        gradient_lamps = await self._engine.async_gradient_lamps(dynamic_lamps)
        contents = [
            (lamp, _scene_content(targets[lamp.ieee], lamp.ieee in gradient_lamps))
            for lamp in dynamic_lamps
        ]
        dyn_brightness = _dynamic_start_brightness(
            dynamic_lamps, targets, brightness, brightness_scale
        )
        try:
            failed = await self._engine.async_start(
                zone,
                palette,
                contents,
                speed=palette.speed if speed is None else speed,
                brightness=dyn_brightness,
                transition=None if transition is None else deciseconds(transition),
                dynamic=dynamic,
                groupcast=groupcast,
            )
        except TransportError as err:
            if (groupcast and zone.group_id is not None) or not allow_failure:
                if zone.group_id is None or not groupcast:
                    self.mark_lamps_unresponsive(lamp.ieee for lamp in dynamic_lamps)
                raise
            return [], gradient_lamps, err
        return failed, gradient_lamps, None

    async def _async_start_effect(
        self,
        zone: ZoneConfig,
        lamps: list[Lamp],
        effect: EffectScene,
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None = None,
        transition: float | None,
        color_preset: int | None,
        context: Context,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Start a native Hue effect on the lamps of a zone.

        :param only: When set, send only to these lamps while keeping the outcome across `lamps`.
        :raises TransportError: The effect command could not be sent.
        """
        base_effect = HUE_EFFECTS[effect.base]
        effective_speed = (
            resolve_effect_speed(zone, effect, base_effect) if speed is None else speed
        )
        chip = (
            base_effect.chips[color_preset - 1]
            if color_preset is not None
            else EffectColorChip(xy=effect.xy, mireds=effect.mireds)
        )
        base_level = level_from_percent(effect.brightness)
        if brightness is not None:
            level = max(1, min(MAX_LEVEL, brightness))
        elif brightness_scale is not None:
            level = _scale_level(base_level, brightness_scale)
        else:
            level = base_level
        transition_tenths = None if transition is None else deciseconds(transition)
        send = lamps if only is None else [lamp for lamp in lamps if lamp in only]
        effect_lamps = [lamp for lamp in send if _runs_native_effect(lamp, effect.base)]
        fallback_lamps = [lamp for lamp in send if not _runs_native_effect(lamp, effect.base)]
        effect_groupcast = groupcast and not any(lamp.hue_effects for lamp in fallback_lamps)
        failed, effect_error = await self._async_start_native_effects(
            zone,
            effect_lamps,
            effect,
            chip,
            level=level,
            transition_tenths=transition_tenths,
            speed=effective_speed,
            groupcast=effect_groupcast,
            allow_failure=bool(fallback_lamps),
        )
        failed_ieees = {lamp.ieee for lamp in failed}
        results = await asyncio.gather(
            *(
                self._async_turn_on_effect_fallback(lamp, chip, level, transition, context)
                for lamp in fallback_lamps
            ),
            return_exceptions=True,
        )
        fallback_failed_entities: set[str] = set()
        fallback_failed_ieees: set[str] = set()
        fallback_ok_ieees: list[str] = []
        for lamp, result in zip(fallback_lamps, results, strict=True):
            if isinstance(result, BaseException) and not isinstance(result, Exception):
                raise result
            if isinstance(result, Exception):
                _LOGGER.warning("Could not set %s for effect: %s", lamp.entity_id, result)
                fallback_failed_entities.add(lamp.entity_id)
                fallback_failed_ieees.add(lamp.ieee)
            else:
                fallback_ok_ieees.append(lamp.ieee)
        if zone.group_id is None or not effect_groupcast:
            fallback_ok_ieees.extend(
                lamp.ieee for lamp in effect_lamps if lamp.ieee not in failed_ieees
            )
        self._record_dispatch_health((*failed_ieees, *fallback_failed_ieees), fallback_ok_ieees)
        if effect_error is not None and len(fallback_failed_entities) == len(fallback_lamps):
            raise effect_error
        all_failed_ieees = failed_ieees | fallback_failed_ieees
        all_failed_entities = frozenset(lamp.entity_id for lamp in failed) | frozenset(
            fallback_failed_entities
        )
        return ActivationOutcome(
            static_contents={
                lamp.ieee: StaticSceneContent(
                    MAX_LEVEL if lamp.kind is LampKind.ON_OFF else level,
                    chip.mireds,
                    xy=chip.xy,
                )
                for lamp in lamps
                if lamp.ieee not in all_failed_ieees
            },
            animating=frozenset(
                lamp.entity_id for lamp in effect_lamps if lamp.ieee not in failed_ieees
            ),
            failed=all_failed_entities,
            unreached=all_failed_entities,
        )

    async def _async_start_native_effects(
        self,
        zone: ZoneConfig,
        effect_lamps: list[Lamp],
        effect: EffectScene,
        chip: EffectColorChip,
        *,
        level: int,
        transition_tenths: int | None,
        speed: float,
        groupcast: bool,
        allow_failure: bool,
    ) -> tuple[list[Lamp], TransportError | None]:
        """Dispatch native Hue effects, optionally deferring transport errors to fallbacks."""
        if not effect_lamps:
            return [], None
        base_effect = HUE_EFFECTS[effect.base]
        payloads = [
            (
                lamp,
                _effect_payload_for_lamp(
                    lamp,
                    base_effect,
                    chip,
                    level=level,
                    transition=transition_tenths,
                    speed=speed,
                ),
            )
            for lamp in effect_lamps
        ]
        assume_levels = {lamp.ieee: level for lamp in effect_lamps}
        assume_colors = {lamp.ieee: _effect_color_for_lamp(lamp, chip) for lamp in effect_lamps}
        try:
            failed = await self._engine.async_start_effect(
                zone,
                payloads,
                assume_levels,
                assume_colors=assume_colors,
                transition=transition_tenths,
                # Caller disables groupcast when skipped Hue-effect lamps share the group.
                groupcast=groupcast,
            )
        except TransportError as err:
            if not allow_failure:
                if zone.group_id is None or not groupcast:
                    self.mark_lamps_unresponsive(lamp.ieee for lamp in effect_lamps)
                raise
            return list(effect_lamps), err
        failed_ieees = {lamp.ieee for lamp in failed}
        for lamp in effect_lamps:
            if lamp.ieee not in failed_ieees:
                self._active_effect_lamps[lamp.ieee] = zone.zone_id
                self._active_effect_bases[lamp.ieee] = effect.base
        self._schedule_save()
        return failed, None

    async def _async_turn_on_effect_fallback(
        self,
        lamp: Lamp,
        chip: EffectColorChip,
        level: int,
        transition: float | None,
        context: Context | None,
    ) -> None:
        """Set a lamp that does not run an effect natively to a static chip approximation."""
        data: dict[str, Any] = {ATTR_ENTITY_ID: lamp.entity_id}
        if lamp.kind is not LampKind.ON_OFF:
            data[ATTR_BRIGHTNESS] = _ha_brightness(level)
            data.update(
                _light_color_attrs(
                    lamp,
                    xy=chip.xy,
                    mireds=None if chip.xy is not None else chip.mireds,
                )
            )
            if transition is not None:
                data[ATTR_TRANSITION] = transition
        async with self._turn_on_sem:
            await self.hass.services.async_call(
                LIGHT_DOMAIN, SERVICE_TURN_ON, data, blocking=True, context=context
            )
            if lamp.kind is not LampKind.ON_OFF:
                self._transport.settle_transition(lamp, transition=transition)

    async def _async_set_lamp(
        self,
        lamp: Lamp,
        content: StaticSceneContent,
        transition: int,
        *,
        context: Context | None,
    ) -> bool:
        """
        Set a lamp to a scene state through Home Assistant; return whether it worked.

        A lamp that is off in the scene is switched off; an on/off light is switched on at the
        full level and off otherwise.
        """
        service = SERVICE_TURN_ON
        data: dict[str, Any] = {ATTR_ENTITY_ID: lamp.entity_id}
        fade_s: float | None = None
        if not content.on:
            service = SERVICE_TURN_OFF
        elif lamp.kind is LampKind.ON_OFF:
            if content.level < MAX_LEVEL:
                service = SERVICE_TURN_OFF
        else:
            fade_s = transition / 10
            data[ATTR_BRIGHTNESS] = _ha_brightness(content.level)
            data[ATTR_TRANSITION] = fade_s
            data.update(
                _light_color_attrs(
                    lamp,
                    xy=content.xy,
                    mireds=None if content.xy is not None else content.mireds,
                )
            )
        try:
            async with self._turn_on_sem:
                await self.hass.services.async_call(
                    LIGHT_DOMAIN, service, data, blocking=True, context=context
                )
                if fade_s is not None:
                    self._transport.settle_transition(lamp, transition=fade_s)
        except HomeAssistantError as err:
            _LOGGER.warning("Could not set %s to the scene: %s", lamp.entity_id, err)
            return False
        return True

    @callback
    def _static_contents(
        self, zone: ZoneConfig, lamps: list[Lamp], key: str
    ) -> tuple[int, list[tuple[Lamp, StaticSceneContent]]] | None:
        """
        Return the scene id and the lamps' contents of a standard or saved scene.

        :return: None for a palette or Hue effect.
        """
        if (scene := STANDARD_SCENES.get(key)) is not None:
            resolved, ct_overridden = self.zone_standard_scene(zone, scene)
            return resolved.scene_id, [
                (lamp, self._standard_content(lamp, resolved, ct_overridden=ct_overridden))
                for lamp in lamps
            ]
        for captured in zone.captured_scenes:
            if captured.key == key:
                # lamps without a saved state are left alone
                return captured.scene_id, [
                    (lamp, captured_content(captured.lamps[lamp.ieee]))
                    for lamp in lamps
                    if lamp.ieee in captured.lamps
                ]
        return None

    @callback
    def _standard_content(
        self, lamp: Lamp, scene: StandardScene, *, ct_overridden: bool = False
    ) -> StaticSceneContent:
        """Return what a lamp stores for a standard scene, as xy or corrected mired."""
        level = level_from_percent(scene.brightness)
        if lamp.kind in (LampKind.PLAIN, LampKind.ON_OFF):
            return StaticSceneContent(level, mireds=None)
        if scene.xy is not None and lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
            return StaticSceneContent(level, mireds=None, xy=scene.xy)
        if lamp.max_mireds is None and lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
            return StaticSceneContent(level, mireds=None, xy=planckian_xy(scene.mireds))
        mireds = None
        if lamp.max_mireds is not None:
            mireds = scene.mireds
            if (
                not ct_overridden
                and (kelvin := self._entry.options.get(CONF_CORRECTIONS, {}).get(lamp.ieee))
                is not None
            ):
                mireds = corrected_mireds(mireds, lamp.max_mireds, 1_000_000 / kelvin)
            mireds = lamp.clamp_mireds(mireds)
        return StaticSceneContent(level, mireds)


def _light_color_attrs(
    lamp: Lamp,
    *,
    xy: tuple[float, float] | None,
    mireds: int | None,
) -> dict[str, Any]:
    """Return Home Assistant `light.turn_on` colour or CT attributes suited to `lamp`."""
    if lamp.kind in (LampKind.ON_OFF, LampKind.PLAIN):
        return {}
    if lamp.kind is LampKind.COLOR_TEMP:
        resolved_mireds = (
            lamp.clamp_mireds(mireds)
            if mireds is not None
            else nearest_planckian_mireds(xy, lamp.min_mireds, lamp.max_mireds)
            if xy is not None
            else None
        )
        return (
            {ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(resolved_mireds)}
            if resolved_mireds is not None
            else {}
        )
    if xy is not None:
        return {ATTR_XY_COLOR: xy}
    if mireds is not None:
        if lamp.max_mireds is None:
            return {ATTR_XY_COLOR: planckian_xy(mireds)}
        return {
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(lamp.clamp_mireds(mireds))
        }
    return {}


def _scale_level(level: int, scale: float) -> int:
    """Scale a Zigbee brightness level `1..MAX_LEVEL` by `scale`, clamped to `1..MAX_LEVEL`."""
    return max(1, min(MAX_LEVEL, round(level * scale)))


def _dynamic_start_brightness(
    dynamic_lamps: Sequence[Lamp],
    targets: Mapping[str, LampTarget],
    brightness: int | None,
    brightness_scale: float | None,
) -> int | None:
    """Return the brightness override level for a dynamic palette start, if any."""
    if brightness is not None:
        return min(MAX_LEVEL, brightness)
    if brightness_scale is None:
        return None
    levels = [level_from_percent(targets[lamp.ieee].brightness) for lamp in dynamic_lamps]
    return _scale_level(round(sum(levels) / len(levels)), brightness_scale)


def _static_target_brightness(
    lamp: Lamp,
    target: LampTarget,
    brightness: int | None,
    brightness_scale: float | None,
) -> int | None:
    """Return the brightness override level for a static palette lamp, if any."""
    if brightness is not None:
        return brightness
    if brightness_scale is None:
        return None
    white = lamp.kind in (LampKind.COLOR_TEMP, LampKind.PLAIN)
    base_pct = (
        target.ct_brightness if white and target.ct_brightness is not None else target.brightness
    )
    return _scale_level(level_from_percent(base_pct), brightness_scale)


def _fade_poll_targets(
    lamps: Sequence[Lamp],
    outcome: ActivationOutcome,
    brightness: int | None,
    brightness_scale: float | None = None,
) -> list[tuple[Lamp, int]]:
    """Return dimmable ZLL lamps switched on by an activation with their target levels `1..254`."""
    override = None if brightness is None else min(MAX_LEVEL, brightness)
    targets: list[tuple[Lamp, int]] = []
    for lamp in lamps:
        if not lamp.zll or lamp.kind is LampKind.ON_OFF or lamp.entity_id in outcome.failed:
            continue
        if (static := outcome.static_contents.get(lamp.ieee)) is not None:
            if not static.on:
                continue
            level = static.level if override is None else override
            if override is None and brightness_scale is not None:
                level = _scale_level(level, brightness_scale)
            targets.append((lamp, level))
        elif (target := outcome.targets.get(lamp.ieee)) is not None:
            if override is not None:
                level = override
            elif (
                lamp.kind in (LampKind.COLOR_TEMP, LampKind.PLAIN)
                and target.ct_brightness is not None
            ):
                level = level_from_percent(target.ct_brightness)
            else:
                level = level_from_percent(target.brightness)
            if override is None and brightness_scale is not None:
                level = _scale_level(level, brightness_scale)
            targets.append((lamp, level))
    return targets


def _kept_uniform_level(
    states: Sequence[State],
    record: ZoneStateRecord,
    expected_levels: Sequence[int],
) -> int | None:
    """Return a uniform manually dimmed level across `states`, or `record.brightness`."""
    if not states:
        return record.brightness
    levels: list[int] = []
    for state in states:
        level = state.attributes.get(ATTR_BRIGHTNESS)
        if not isinstance(level, int) or isinstance(level, bool):
            return record.brightness
        levels.append(level)
    if max(levels) - min(levels) > 1:
        return record.brightness
    if record.brightness is not None or any(
        abs(level - expected) > 1 for level, expected in zip(levels, expected_levels, strict=True)
    ):
        return max(1, min(MAX_LEVEL, levels[0]))
    return record.brightness


def _lamp_state(lamp: Lamp, state: State) -> LampState:
    """Return the state a saved scene stores for a lamp, from its Home Assistant state."""
    if state.state == STATE_OFF:
        return LampState(on=False)
    if lamp.kind is LampKind.ON_OFF:
        return LampState(on=True)
    # a light can report no brightness or colour, like right after it rejoined
    brightness = state.attributes.get(ATTR_BRIGHTNESS)
    level = (
        max(1, min(MAX_LEVEL, int(brightness)))
        if isinstance(brightness, int | float)
        else MAX_LEVEL
    )
    color_mode = state.attributes.get(ATTR_COLOR_MODE)
    kelvin = state.attributes.get(ATTR_COLOR_TEMP_KELVIN)
    xy = state.attributes.get(ATTR_XY_COLOR)
    if color_mode == ColorMode.COLOR_TEMP and isinstance(kelvin, int | float) and kelvin > 0:
        return LampState(on=True, level=level, mireds=color_temperature_kelvin_to_mired(kelvin))
    if color_mode in COLOR_MODES_COLOR and isinstance(xy, list | tuple):
        return LampState(on=True, level=level, xy=tuple(xy))
    return LampState(on=True, level=level)


def _runs_native_effect(lamp: Lamp, base: str) -> bool:
    """Return whether `lamp` runs Hue effect `base` natively over cluster `0xFC03`."""
    return lamp.hue_effects and (lamp.kind is LampKind.DYNAMIC or base in CT_SUPPORTED_EFFECTS)


def _build_lamp_effect(
    base: str,
    *,
    xy: tuple[float, float] | None,
    mireds: int | None,
    brightness: float | None,
    speed: float | None,
) -> EffectScene:
    """Build a transient `EffectScene` for a single-lamp effect start."""
    base_effect = HUE_EFFECTS[base]
    chip = base_effect.chips[0]
    eff_xy, eff_mireds = (
        (xy, mireds) if xy is not None or mireds is not None else (chip.xy, chip.mireds)
    )
    return EffectScene(
        key=f"_lamp_effect:{base}",
        base=base,
        xy=eff_xy,
        mireds=eff_mireds,
        brightness=float(brightness) if brightness is not None else base_effect.default_brightness,
        speed=float(speed) if speed is not None else base_effect.default_speed,
        name=base,
        source=PaletteSource.CUSTOM,
    )


def _effect_color_for_lamp(
    lamp: Lamp, chip: EffectColorChip
) -> tuple[tuple[float, float] | None, int | None]:
    """Return the `(xy, mireds)` pair suited to one lamp for an effect chip."""
    if lamp.kind is LampKind.DYNAMIC:
        if chip.xy is None and chip.mireds is not None and lamp.max_mireds is None:
            return planckian_xy(chip.mireds), None
        xy = chip.xy
        mireds = lamp.clamp_mireds(chip.mireds) if chip.mireds is not None else None
        return xy, mireds
    if lamp.kind is LampKind.COLOR_TEMP:
        return (None, lamp.clamp_mireds(chip.mireds)) if chip.mireds is not None else (None, None)
    return None, None


def _effect_payload_for_lamp(
    lamp: Lamp,
    effect: HueEffect,
    chip: EffectColorChip,
    *,
    level: int,
    transition: int | None,
    speed: float | None,
) -> bytes:
    """Return the `0xFC03` effect payload suited to one lamp's colour capabilities."""
    xy, mireds = _effect_color_for_lamp(lamp, chip)
    return hue_effect_payload(
        effect.effect_id,
        brightness=level,
        xy=xy,
        mireds=mireds,
        transition=transition,
        speed=speed,
    )


def _scene_content(target: LampTarget, gradient: bool) -> PaletteContent:
    """Return what a dynamic lamp stores for its start state."""
    if gradient and len(target.gradient.points) >= _MIN_ANIMATED_COLORS:
        return GradientSceneContent.from_gradient(
            target.gradient.points, target.gradient.mode, target.brightness
        )
    return SceneContent.from_xy(target.xy, target.brightness)


def _room_entities(zones: Mapping[str, ZoneConfig]) -> dict[str, str]:
    """Return the light entity of each zone, by zone id."""
    return {zone_id: zone.entity_id for zone_id, zone in zones.items()}
