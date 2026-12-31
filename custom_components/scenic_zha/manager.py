"""Runtime of the integration: palette library, zones and activation of their scenes."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
import contextlib
from dataclasses import dataclass, replace
from datetime import datetime
import logging
from types import MappingProxyType
from typing import Any, Final

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_OFF, STATE_ON
from homeassistant.core import Context, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.ulid import ulid_now

from .builtin import (
    BUILTIN_EFFECT_KEYS,
    BUILTIN_EFFECT_SCENES,
    HUE_EFFECTS,
    SMART_SCENES,
    STANDARD_SCENES,
    async_builtin_palettes,
    async_scene_names,
)
from .const import (
    CONF_AUTOMATIONS_LABEL,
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
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from .dashboard_state import DashboardState
from .dashboard_store import normalize_scene_images_path, scan_scene_images
from .dispatcher import (
    MIN_ANIMATED_COLORS,
    MIN_LIGHT_TURN_ON_BRIGHTNESS as MIN_LIGHT_TURN_ON_BRIGHTNESS,  # noqa: PLC0414
    SceneDispatcher,
    fade_poll_targets,
    kept_uniform_level,
    lamp_state,
    runs_native_effect,
)
from .engine import (
    CAPTURED_SCENE_IDS,
    ActivationOutcome,
    LampTarget,
    SceneCache,
    SceneEngine,
    TransportError,
    assign_targets,
)
from .health import LampHealthTracker
from .lamp_scenes import LampSceneController
from .library import (
    BuiltinSceneSettings,
    OfferedScene as OfferedScene,  # noqa: PLC0414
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
    merge_rooms,
    ordered_library_keys,
    ordered_zone_scenes,
    parse_custom_effects,
    parse_custom_palettes,
    parse_custom_smart_scenes,
    parse_lamp_scenes,
    parse_zone_records,
    partition_zone_scenes,
    zone_stored_scene_ids,
)
from .models import (
    DEFAULT_ZONE_SCENES,
    SMART_SCENE_KEYS,
    BuiltinSceneOverrides,
    CapturedScene,
    ColorTemperature,
    EffectScene,
    EffectSettings,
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
)
from .preview import PreviewRunner
from .protocol import MAX_LEVEL, StaticSceneContent, level_from_percent
from .scene_editor import SceneEditor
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
# empty zone used to evaluate built-in smart scene schedules without zone overrides
_DEFAULT_ZONE: Final = ZoneConfig(group_id=None, entity_id="")
# canonical English fallbacks for routine/dimmer display names when HA runs in another locale
_ENGLISH_SCENE_ALIASES: Final[dict[str, str]] = {
    "natural light": "natural_light",
    "nightlight": "nightlight",
    "dimmed": "dimmed",
}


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
        self._cache = SceneCache(data, self.schedule_save)
        self._transport = ZhaSceneTransport(hass)
        self._engine = SceneEngine(self._transport, self._cache)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        # records of deleted zones are dropped; malformed entries load as defaults
        self._zone_records: dict[str, ZoneStateRecord] = parse_zone_records(
            data.get(STORE_KEY_ZONES), set(self.zones)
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
        self._dispatcher = SceneDispatcher(
            hass,
            entry,
            self._engine,
            self._transport,
            active_effect_lamps=self._active_effect_lamps,
            active_effect_bases=self._active_effect_bases,
            palettes=self.palettes,
            resolve_palette=self.zone_palette,
            resolve_standard=self.zone_standard_scene,
            record_health=self.record_dispatch_health,
            mark_unresponsive=self.mark_lamps_unresponsive,
            schedule_save=self.schedule_save,
            notify_playback=self.notify_playback_updated,
        )
        self._lamp_controller = LampSceneController(
            hass, self, self._lamp_scenes, self._lamp_active_keys
        )
        self._editor = SceneEditor(hass, self)
        self._tracker = ZoneStateTracker(
            hass, self.zones, self.async_clear_zone, self._lamp_controller.handle_lamp_cleared
        )
        self._fade_poller = FadePoller(hass, self.zones, self._transport.async_read_level)
        self._smart_scenes = SmartSceneRunner(hass, self)
        self._health = LampHealthTracker(
            hass,
            self.zones,
            lambda zone: self.zone_lamps(zone, include_unavailable=True),
            self.notify_playback_updated,
        )
        self._dashboard = DashboardState(
            hass,
            data.get(STORE_KEY_DASHBOARD),
            self.zones,
            schedule_save=self.schedule_save,
            on_change=self.bump_subscribe_cache,
            is_closed=lambda: self.is_closed,
            get_scene_images_path=lambda: self.scene_images_path,
            get_automations_label=lambda: self.automations_label,
            on_entry_images_changed=lambda: self.schedule_scene_images_refresh(force=True),
        )
        self._seed_default_layouts(added_zone_ids)
        self._previews = PreviewRunner(hass, self)
        self._membership_signature = self._zone_membership_signature()

    @property
    def closed(self) -> bool:
        """Return whether the manager has finished shutting down and refuses commits."""
        return self._closed

    @property
    def dispatcher(self) -> SceneDispatcher:
        """Return the low-level scene dispatcher."""
        return self._dispatcher

    @property
    def engine(self) -> SceneEngine:
        """Return the ZCL scene engine."""
        return self._engine

    @property
    def cache(self) -> SceneCache:
        """Return the persistent scene slot cache."""
        return self._cache

    @property
    def tracker(self) -> ZoneStateTracker:
        """Return the active-scene tracker."""
        return self._tracker

    @property
    def fade_poller(self) -> FadePoller:
        """Return the ZLL long-fade poller."""
        return self._fade_poller

    @property
    def smart_runner(self) -> SmartSceneRunner:
        """Return the 24hr smart-scene scheduler."""
        return self._smart_scenes

    @property
    def dashboard_state(self) -> DashboardState:
        """Return the dashboard persistence and listener helper."""
        return self._dashboard

    @property
    def global_overrides(self) -> BuiltinSceneOverrides:
        """Return the mutable global built-in overrides container."""
        return self._global_overrides

    @property
    def starting_zones(self) -> set[str]:
        """Return zone ids with an activation currently in flight."""
        return self._starting

    @property
    def lamp_controller(self) -> LampSceneController:
        """Return the per-lamp Own Scene and effect controller."""
        return self._lamp_controller

    @callback
    def zone_lock(self, zone_id: str) -> asyncio.Lock:
        """Return the per-zone activation lock."""
        return self._locks[zone_id]

    @callback
    def schedule_release_palettes(self, palette_id: str) -> None:
        """Schedule background freeing of a deleted custom palette across all zones."""
        self._entry.async_create_background_task(
            self.hass,
            self._async_release_palettes(list(self.zones.values()), [palette_id]),
            f"{DOMAIN} free {palette_id}",
        )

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
                    zone_id, {"order": self._editor.default_layout_order(zone)}, notify=False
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
            self.persist_zones()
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
            self._lamp_controller.emit_zone_lamps_updated(membership)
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
            self._lamp_controller.emit_zone_lamps_updated(changed_zones)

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
                    and ieee in self.zone_ieees(other)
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
    def notify_playback_updated(self) -> None:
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
        if not (own := self.zone_ieees(zone)):
            return []
        return [
            other
            for other in self.zones.values()
            if other.zone_id != zone.zone_id and own & self.zone_ieees(other)
        ]

    @callback
    def zone_ieees(self, zone: ZoneConfig) -> set[str]:
        """Return the IEEE addresses of a zone's lamps; empty when ZHA can't resolve them."""
        try:
            return {lamp.ieee for lamp in self.zone_lamps(zone, include_unavailable=True)}
        except HomeAssistantError:
            return set()

    @callback
    def async_save_custom_palette(
        self, zone_id: str, palette: Palette, *, add_to_zone: bool = False
    ) -> None:
        """Save a custom palette, optionally adding it to its zone without reloading."""
        self._editor.async_save_custom_palette(zone_id, palette, add_to_zone=add_to_zone)

    async def async_save_custom_smart_scene(
        self, zone_id: str, schedule: SmartSceneSchedule, *, add_to_zone: bool = False
    ) -> None:
        """Save a custom shared smart scene, optionally adding it to its zone."""
        await self._editor.async_save_custom_smart_scene(zone_id, schedule, add_to_zone=add_to_zone)

    async def async_delete_custom_smart_scene(
        self, scene_key: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom smart scene from all zones, active records, layouts and the library."""
        await self._editor.async_delete_custom_smart_scene(scene_key, context=context)

    @callback
    def async_delete_custom_palette(
        self, palette_id: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom palette from all zones, active records, layouts and the library."""
        self._editor.async_delete_custom_palette(palette_id, context=context)

    @callback
    def async_save_captured_scene(
        self, zone_id: str, scene: CapturedScene, *, is_new: bool, replaced: bool = False
    ) -> None:
        """Save or update a captured scene on `zone_id` without reloading the entry."""
        self._editor.async_save_captured_scene(zone_id, scene, is_new=is_new, replaced=replaced)

    async def async_delete_captured_scene(
        self, zone_id: str, scene_key: str, *, context: Context | None = None
    ) -> None:
        """Delete a captured scene from `zone_id` and best-effort remove it from lamps."""
        await self._editor.async_delete_captured_scene(zone_id, scene_key, context=context)

    async def async_set_zone_scenes(
        self, zone_id: str, chosen: Sequence[str], *, context: Context | None = None
    ) -> None:
        """Replace the library scenes offered by `zone_id` without reloading the entry."""
        await self._editor.async_set_zone_scenes(zone_id, chosen, context=context)

    async def async_reset_zone_scenes(
        self, zone_id: str, *, context: Context | None = None
    ) -> None:
        """Reset a zone's scenes, per-room overrides and dashboard layout back to defaults."""
        await self._editor.async_reset_zone_scenes(zone_id, context=context)

    async def async_save_zone_scene(
        self,
        zone_id: str,
        scene_key: str,
        settings: BuiltinSceneSettings,
        *,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """Save per-zone overrides for a built-in scene, offering it first when absent."""
        await self._editor.async_save_zone_scene(
            zone_id, scene_key, settings, apply=apply, context=context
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
        await self._editor.async_reset_zone_scene(zone_id, scene_key, apply=apply, context=context)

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
        await self._editor.async_save_builtin_scene(
            scene_key, settings, zone_id=zone_id, apply=apply, context=context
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
        await self._editor.async_reset_builtin_scene(
            scene_key, zone_id=zone_id, apply=apply, context=context
        )

    async def async_reset_builtin_scenes(
        self, scene_keys: Sequence[str], *, context: Context | None = None
    ) -> None:
        """Reset each specified built-in scene that currently has a global override."""
        await self._editor.async_reset_builtin_scenes(scene_keys, context=context)

    async def async_save_custom_effect(
        self,
        zone_id: str,
        effect: EffectScene,
        *,
        add_to_zone: bool = False,
        context: Context | None = None,
    ) -> None:
        """Save a custom Hue effect, optionally offering it and refreshing the rooms running it."""
        await self._editor.async_save_custom_effect(
            zone_id, effect, add_to_zone=add_to_zone, context=context
        )

    @callback
    def async_delete_custom_effect(
        self, effect_key: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom effect from all zones, active records, layouts and the library."""
        self._editor.async_delete_custom_effect(effect_key, context=context)

    @callback
    def lamp_can_pause(self, lamp: Lamp, own: LampScene) -> bool:
        """Return whether the lamp is a dynamic one running a palette of two or more colours."""
        return self._lamp_controller.lamp_can_pause(lamp, own)

    @callback
    def lamp_scene_zone_id(self, zone_id: str, entity_id: str) -> str | None:
        """Return the room a light's Own Scene was started from, or None when it has none."""
        return self._lamp_controller.lamp_scene_zone_id(zone_id, entity_id)

    @callback
    def lamp_active_scene_keys(self, zone: ZoneConfig) -> dict[str, str]:
        """Return `{light_entity_id: scene_key}` for lamps in `zone` with an active lamp scene."""
        return self._lamp_controller.lamp_active_scene_keys(zone)

    async def async_start_lamp_scene(
        self, zone_id: str, entity_id: str, key: str, *, context: Context | None = None
    ) -> None:
        """Start a scene on one light of a zone as its Own Scene."""
        await self._lamp_controller.async_start_lamp_scene(zone_id, entity_id, key, context=context)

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
        """Start a library or room scene on specific light(s) of a zone by unicast."""
        await self._lamp_controller.async_activate_lamps(
            zone_id,
            entity_ids,
            key,
            speed=speed,
            brightness=brightness,
            brightness_scale=brightness_scale,
            transition=transition,
            dynamic=dynamic,
            color_preset=color_preset,
            context=context,
        )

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
        """Start or stop a native Hue effect on one lamp by unicast."""
        await self._lamp_controller.async_set_lamp_effect(
            zone_id,
            entity_id,
            base,
            xy=xy,
            mireds=mireds,
            brightness=brightness,
            speed=speed,
            context=context,
        )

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
        await self._lamp_controller.async_apply_smart_slot_locked(
            zone, smart_key, slot_key, lamp, all_lamps, transition=transition
        )

    @callback
    def clear_lamp_scenes(self, ieees: Iterable[str]) -> None:
        """Forget the Own Scenes of the lamps and tell the subscribers."""
        self._lamp_controller.clear(ieees)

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
        self.persist_zones()

    @callback
    def persist_zones(self) -> None:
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
            lamp.ieee: lamp_state(lamp, state)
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
            await self.async_activate_locked(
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
            await self._lamp_controller.async_set_lamp_playing(
                zone_id, entity_id, playing, context=context
            )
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
                    len(palette.colors) < MIN_ANIMATED_COLORS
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
                await self.async_activate_locked(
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
                    self.tracked_lamps(zone, all_lamps),
                    palette.palette_id,
                    palette.palette_id,
                    partial=True,
                )
                for shown in (zone, *(nested_zone for nested_zone, _ in nested)):
                    self._ensure_record(shown.zone_id).dynamic = playing
            self.schedule_save()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)

    @callback
    def zone_lamp_entity_ids(self, zone: ZoneConfig) -> list[str]:
        """Return all lamp entity ids currently belonging to `zone`, or `[]` if unavailable."""
        try:
            lamps = self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return []
        return [lamp.entity_id for lamp in lamps]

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
    def record_dispatch_health(
        self, failed_ieees: Iterable[str], ok_ieees: Iterable[str] = ()
    ) -> None:
        """Update unresponsive tracking from per-lamp dispatch outcomes."""
        if self.is_closed:
            return
        self._health.record_dispatch(failed_ieees, ok_ieees)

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
            and len(palette.colors) >= MIN_ANIMATED_COLORS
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
        return kept_uniform_level(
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
        self.schedule_save()
        async_dispatcher_send(self.hass, SIGNAL_ZONE_CLEARED.format(zone_id), context)
        if was_smart or stopped_smart:
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)
        if was_smart and not self.is_closed:
            self.sync_smart_timers()

    @callback
    def sync_smart_timers(self) -> None:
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
                lamps = frozenset(lamp.entity_id for lamp in self.tracked_lamps(zone, []))
                showing.append((zone_id, record.active_key, lamps))
        for index, (zone_id, key, lamps) in enumerate(showing):
            if lamps and any(
                other_key == key
                and lamps <= other_lamps
                and (lamps != other_lamps or other_index < index)
                and self.zone_scene_matches(self.zones[zone_id], self.zones[other_zone_id], key)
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
                self.schedule_save()
        self._lamp_controller.drop_stale()
        self._lamp_controller.restart_timers()
        for ieee, own in list(self._lamp_scenes.items()):
            self._lamp_controller.restore_tracking(ieee, own)
        for zone_id, record in list(self._zone_records.items()):
            if record.active_key is not None:
                self._restore_tracking(self.zones[zone_id], record)
        self.sync_smart_timers()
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
        self.library_updated()

    @callback
    def async_remove_palettes(self, palette_ids: Iterable[str]) -> None:
        """Remove custom palettes from the library."""
        for palette_id in palette_ids:
            self.palettes.pop(palette_id, None)
        self.library_updated()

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
        self._lamp_controller.clear([ieee])
        popped_base = self._active_effect_bases.pop(ieee, None)
        if (zone_id := self._active_effect_lamps.pop(ieee, None)) is not None:
            self.schedule_save()
            if (
                (rec := self._zone_records.get(zone_id)) is not None
                and rec.active_kind is SceneKind.EFFECT
                and zone_id not in self._active_effect_lamps.values()
            ):
                self.async_clear_zone(zone_id)
        if popped_base is not None:
            self.notify_playback_updated()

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
        parent_entities = {lamp.entity_id for lamp in self.tracked_lamps(zone, [])}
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
                or not self.zone_scene_matches(zone, other, smart_key)
            ):
                continue
            other_entities = {lamp.entity_id for lamp in self.tracked_lamps(other, [])}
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
            await self._dispatcher.async_send_catchup(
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

    async def async_save(self) -> None:
        """Save the custom library, scene cache, zone records, overrides and dashboard state now."""
        await self._store.async_save(self._data_to_save())

    @callback
    def library_updated(self) -> None:
        """Persist the library and tell the zones."""
        self._lamp_controller.drop_stale()
        self.schedule_save()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_LIBRARY_UPDATED)

    @callback
    def schedule_save(self) -> None:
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

    async def async_activate_locked(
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
                len(self.zone_palette(zone, self.palettes[key]).colors) >= MIN_ANIMATED_COLORS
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
            if zone.group_id is not None and (zone_ieees := self.zone_ieees(zone)):
                for other in self.zones.values():
                    if (
                        other is not zone
                        and other.group_id is None
                        and (other_ieees := self.zone_ieees(other))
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
            return await self._dispatcher.async_recall_static(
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
            return await self._dispatcher.async_start_effect(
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
        return await self._dispatcher.async_start_palette(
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
            self.tracked_lamps(activation.zone, activation.lamps),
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
        self.schedule_save()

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
        lamps = self.tracked_lamps(zone, activation.lamps)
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
                fade_poll_targets(
                    sent_lamps,
                    outcome,
                    activation.brightness,
                    None if activation.kind is SceneKind.EFFECT else activation.brightness_scale,
                ),
                activation.transition,
                context_id=activation.context.id,
            )
        # lamps the start skipped (switched off by hand or unresponsive) keep their Own Scene
        self._lamp_controller.clear(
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
            self.notify_playback_updated()

    @callback
    def tracked_lamps(self, zone: ZoneConfig, fallback: list[Lamp]) -> list[Lamp]:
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
        self.schedule_save()
        return was_smart

    @callback
    def zone_scene_matches(self, zone: ZoneConfig, other: ZoneConfig, key: str) -> bool:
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
                and all(self.zone_scene_matches(zone, other, slot.scene_key) for slot in s1.slots)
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
                or not self.zone_scene_matches(zone, other, owner_key)
                or (key != owner_key and not self.zone_scene_matches(zone, other, key))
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
                self.notify_playback_updated()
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
    def expected_scene_outcome(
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
            recall := self._dispatcher.static_contents(zone, lamp_list, key)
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
                    lamp.entity_id for lamp in lamp_list if runs_native_effect(lamp, effect.base)
                ),
            )
        if kind is SceneKind.PALETTE and (raw_palette := self.palettes.get(key)) is not None:
            palette = self.zone_palette(zone, raw_palette)
            # dynamic lamps animate unless the start found none that could; smart scenes recall
            # palette slots statically unless a record explicitly states dynamic=True
            animate = len(palette.colors) >= MIN_ANIMATED_COLORS and (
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
        return self.expected_scene_outcome(
            zone,
            lamps,
            record.active_key,
            record.active_kind,
            dynamic=record.dynamic,
            smart_slot_scene=record.smart_slot_scene,
        )


def _room_entities(zones: Mapping[str, ZoneConfig]) -> dict[str, str]:
    """Return the light entity of each zone, by zone id."""
    return {zone_id: zone.entity_id for zone_id, zone in zones.items()}
