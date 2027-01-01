"""Runtime of the integration: palette library, zones and activation of their scenes."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
import contextlib
from datetime import datetime
import logging
from types import MappingProxyType
from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util.ulid import ulid_now

from .activation import (
    Activation as Activation,  # noqa: PLC0414
    ActivationCoordinator,
)
from .builtin import (
    BUILTIN_EFFECT_SCENES,
    HUE_EFFECTS,
    SMART_SCENES,
    STANDARD_SCENES,
    async_builtin_palettes,
    async_scene_names,
)
from .catalog import SceneCatalog
from .const import (
    CONF_AUTOMATIONS_LABEL,
    CONF_DEFAULT_SCENES,
    CONF_SCENE_IMAGES_PATH,
    CONF_ZONES,
    DOMAIN,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_PLAYBACK_UPDATED,
)
from .dashboard_state import DashboardState
from .dashboard_store import normalize_scene_images_path
from .dispatcher import MIN_ANIMATED_COLORS, SceneDispatcher, lamp_state
from .engine import CAPTURED_SCENE_IDS, ActivationOutcome, SceneCache, SceneEngine, TransportError
from .health import LampHealthTracker
from .lamp_scenes import LampSceneController
from .library import (
    OfferedScene,
    merge_rooms,
    parse_custom_effects,
    parse_custom_palettes,
    parse_custom_smart_scenes,
    parse_lamp_scenes,
    parse_zone_records,
    zone_stored_scene_ids,
)
from .models import (
    BuiltinSceneOverrides,
    CapturedScene,
    EffectScene,
    Lamp,
    LampScene,
    LampState,
    Palette,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    StandardScene,
    ZoneConfig,
    ZoneStateRecord,
)
from .preview import PreviewRunner
from .scene_editor import SceneEditor
from .smart_scenes import CATCHUP_TRANSITION_SECONDS, SmartSceneRunner
from .storage import (
    SAVE_DELAY as SAVE_DELAY,  # noqa: PLC0414
    STORE_KEY_BUILTIN_OVERRIDES as STORE_KEY_BUILTIN_OVERRIDES,  # noqa: PLC0414
    STORE_KEY_CUSTOM_EFFECTS as STORE_KEY_CUSTOM_EFFECTS,  # noqa: PLC0414
    STORE_KEY_CUSTOM_SMART_SCENES as STORE_KEY_CUSTOM_SMART_SCENES,  # noqa: PLC0414
    STORE_KEY_DASHBOARD as STORE_KEY_DASHBOARD,  # noqa: PLC0414
    STORE_KEY_EFFECT_BASES as STORE_KEY_EFFECT_BASES,  # noqa: PLC0414
    STORE_KEY_EFFECT_LAMPS as STORE_KEY_EFFECT_LAMPS,  # noqa: PLC0414
    STORE_KEY_LAMP_SCENES as STORE_KEY_LAMP_SCENES,  # noqa: PLC0414
    STORE_KEY_ZONES as STORE_KEY_ZONES,  # noqa: PLC0414
    ScenicStore,
)
from .tracker import FadePoller, ZoneStateTracker
from .zigbee import (
    ZhaSceneTransport,
    async_find_rooms,
    async_zha_ready,
    async_zone_lamps,
    async_zone_plugs,
    entity_area_id,
)

_LOGGER = logging.getLogger(__name__)

type _ZoneSignature = tuple[
    str | None,
    str | None,
    tuple[tuple[str, str | None], ...],
    tuple[str, ...],
]

# longest wait for the starts in flight when the entry unloads, in seconds
SHUTDOWN_DRAIN: Final = 10
# ids of the standard and saved scenes, stored under the zone's group
ZONE_SCENE_IDS: Final[list[int]] = [
    *(scene.scene_id for scene in STANDARD_SCENES.values()),
    *CAPTURED_SCENE_IDS,
]
# empty zone used to evaluate built-in smart scene schedules without zone overrides
_DEFAULT_ZONE: Final = ZoneConfig(group_id=None, entity_id="")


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
        self._names = names
        self._catalog = SceneCatalog(
            entry=entry,
            zones=self.zones,
            palettes=self.palettes,
            custom_smart_scenes=self.custom_smart_scenes,
            effects=self.effects,
            global_overrides=self._global_overrides,
            names=names,
        )
        added_zone_ids = self._sync_rooms(async_find_rooms(hass, self.zones.keys()))
        self._storage = ScenicStore(
            store,
            # records of deleted zones are dropped; malformed entries load as defaults
            parse_zone_records(data.get(STORE_KEY_ZONES), set(self.zones)),
            is_closed=lambda: self._closed,
        )
        self._zone_records: dict[str, ZoneStateRecord] = self._storage.zone_records
        self._cache = SceneCache(data, self.schedule_save)
        self._transport = ZhaSceneTransport(hass)
        self._engine = SceneEngine(self._transport, self._cache)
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
        self._lamp_scenes: dict[str, LampScene] = parse_lamp_scenes(
            data.get(STORE_KEY_LAMP_SCENES), set(self.zones)
        )
        # in-memory last scene key per lamp IEEE (includes unoffered scenes for routine tracking)
        self._lamp_active_keys: dict[str, tuple[str, str]] = {
            ieee: (own.zone_id, own.key) for ieee, own in self._lamp_scenes.items()
        }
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
            get_scene_images_path=self._scene_images_path,
            get_automations_label=lambda: self.automations_label,
        )
        self._storage.attach(
            palettes=self.palettes,
            custom_smart_scenes=self.custom_smart_scenes,
            effects=self.effects,
            cache=self._cache,
            active_effect_lamps=self._active_effect_lamps,
            active_effect_bases=self._active_effect_bases,
            lamp_scenes=self._lamp_scenes,
            dashboard=self._dashboard,
            global_overrides=self._global_overrides,
        )
        self._seed_default_layouts(added_zone_ids)
        self._previews = PreviewRunner(self)
        self._activation = ActivationCoordinator(
            hass,
            self,
            active_effect_lamps=self._active_effect_lamps,
            active_effect_bases=self._active_effect_bases,
            health=self._health,
        )
        self._locks: defaultdict[str, asyncio.Lock] = self._activation.locks
        self._starting: set[str] = self._activation.starting_zones
        self._membership_signature = self._zone_membership_signature()

    @property
    def activation(self) -> ActivationCoordinator:
        """Return the activation and zone-locking coordinator."""
        return self._activation

    @property
    def storage(self) -> ScenicStore:
        """Return the persistent storage and zone record owner."""
        return self._storage

    @property
    def catalog(self) -> SceneCatalog:
        """Return the scene catalog and override resolver."""
        return self._catalog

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
        return self._activation.starting_zones

    @property
    def lamp_controller(self) -> LampSceneController:
        """Return the per-lamp Own Scene and effect controller."""
        return self._lamp_controller

    @property
    def editor(self) -> SceneEditor:
        """Return the scene library and override editor."""
        return self._editor

    @property
    def previews(self) -> PreviewRunner:
        """Return the live scene preview runner."""
        return self._previews

    @callback
    def zone_lock(self, zone_id: str) -> asyncio.Lock:
        """Return the per-zone activation lock."""
        return self._activation.zone_lock(zone_id)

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
        store = ScenicStore.create_store(hass)
        manager = cls(
            hass,
            entry,
            store,
            await store.async_load() or {},
            builtin=await async_builtin_palettes(hass),
            names=await async_scene_names(hass, hass.config.language),
        )
        await manager.dashboard_state.async_refresh_scene_images(notify=False)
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
        return self._catalog.zone_palette(zone, palette)

    @callback
    def zone_effect(self, zone: ZoneConfig | None, effect: EffectScene) -> EffectScene:
        """Apply global and per-zone overrides to a built-in Hue effect (`xy` XOR `mireds`)."""
        return self._catalog.zone_effect(zone, effect)

    @callback
    def zone_standard_scene(
        self, zone: ZoneConfig | None, scene: StandardScene
    ) -> tuple[StandardScene, bool]:
        """Apply global and per-zone overrides to a standard scene and return if CT changed."""
        return self._catalog.zone_standard_scene(zone, scene)

    @callback
    def resolve_smart_schedule(
        self, key: str, zone: ZoneConfig | None = None
    ) -> SmartSceneSchedule | None:
        """Return the custom or globally/zone-resolved built-in smart scene schedule."""
        return self._catalog.resolve_smart_schedule(key, zone)

    @callback
    def has_global_scene_override(self, key: str) -> bool:
        """Return whether a built-in scene has an active global override."""
        return self._catalog.has_global_scene_override(key)

    @callback
    def global_builtin_override_keys(self) -> list[str]:
        """Return keys of globally overridden built-in scenes in library order."""
        return self._catalog.global_builtin_override_keys()

    @callback
    def zone_custom_name(self, zone: ZoneConfig | None, key: str) -> str | None:
        """Return the room-local custom name override for a built-in scene on `zone`, or None."""
        return self._catalog.zone_custom_name(zone, key)

    @callback
    def zone_has_scene_override(self, zone: ZoneConfig | None, key: str) -> bool:
        """Return whether a built-in scene has any active per-zone override on `zone`."""
        return self._catalog.zone_has_scene_override(zone, key)

    @callback
    def scene_included_lamps(
        self, zone: ZoneConfig, lamps: Sequence[Lamp], scene_key: str | None
    ) -> list[Lamp]:
        """Return `lamps` minus any IEEEs excluded from `scene_key` in `zone`."""
        return self._catalog.scene_included_lamps(zone, lamps, scene_key)

    @callback
    def smart_scene_names(self) -> dict[str, str]:
        """Return the names of the built-in and custom smart scenes by key."""
        return self._catalog.smart_scene_names()

    @callback
    def standard_scene_names(self) -> dict[str, str]:
        """Return the names of the standard scenes by key, in Home Assistant's language."""
        return self._catalog.standard_scene_names()

    @callback
    def effect_names(self) -> dict[str, str]:
        """Return the names of the built-in and custom Hue effects by key."""
        return self._catalog.effect_names()

    @callback
    def palette_name(self, palette: Palette) -> str:
        """Return the name to show for a palette, translated for a built-in one."""
        return self._catalog.palette_name(palette)

    @callback
    def scene_label(self, zone: ZoneConfig | None, key: str) -> str | None:
        """Return the display name of any scene key on `zone` (or the shared library)."""
        return self._catalog.scene_label(zone, key)

    @callback
    def zone_lamps(self, zone: ZoneConfig, *, include_unavailable: bool = False) -> list[Lamp]:
        """Return the lamps of a zone through ZHA."""
        return async_zone_lamps(self.hass, zone, include_unavailable=include_unavailable)

    @callback
    def zone_plugs(self, zone: ZoneConfig) -> list[str]:
        """Return the entity ids of the plugs in a zone's group through ZHA."""
        return async_zone_plugs(self.hass, zone)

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
    def is_closed(self) -> bool:
        """Return whether the manager is draining for shutdown or already closed."""
        return self._closed or self._draining

    @property
    def automations_label(self) -> str | None:
        """Return the configured Home Assistant label id for dashboard automations, if set."""
        value = self._entry.options.get(CONF_AUTOMATIONS_LABEL)
        return value.strip() if isinstance(value, str) and value.strip() else None

    @callback
    def _scene_images_path(self) -> str | None:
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

    @callback
    def is_name_taken(
        self, name: str, exclude_key: str | None, zones: Iterable[ZoneConfig]
    ) -> bool:
        """Return whether a smart, standard, effect, palette or saved scene already uses `name`."""
        return self._catalog.is_name_taken(name, exclude_key, zones)

    @callback
    def is_scene_in_smart_schedules(self, scene_key: str) -> bool:
        """Return whether `scene_key` is a slot of a custom, global, or room smart scene."""
        return self._catalog.is_scene_in_smart_schedules(scene_key)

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
    def resolve_effect_preset(
        self, zone: ZoneConfig, key: str, color_preset: int | None
    ) -> tuple[str, int | None]:
        """Validate an effect's colour preset and remap offered preset keys."""
        return self._catalog.resolve_effect_preset(zone, key, color_preset)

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
        except KeyError:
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
                except KeyError:
                    continue
                if earliest is None or next_utc < earliest:
                    earliest = next_utc
        return earliest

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
        return self._catalog.zone_palettes(zone)

    @callback
    def zone_record(self, zone_id: str) -> ZoneStateRecord:
        """
        Return what a zone shows without keeping a default.

        Callers must not mutate the returned record.
        """
        return self._storage.record(zone_id)

    @callback
    def _ensure_record(self, zone_id: str) -> ZoneStateRecord:
        """Return the live record of a zone, creating one if missing."""
        return self._storage.ensure_record(zone_id)

    @callback
    def resolve_scene_kind(self, zone: ZoneConfig | None, key: str) -> SceneKind | None:
        """Return what kind of scene a key names in a zone (or the shared library when None)."""
        return self._catalog.resolve_scene_kind(zone, key)

    @callback
    def resolve_scene_key(self, zone: ZoneConfig | None, scene: str) -> str | None:
        """Resolve a scene key or display name into a canonical key for `zone`."""
        return self._catalog.resolve_scene_key(zone, scene)

    @callback
    def zone_ordered_scenes(self, zone: ZoneConfig) -> list[OfferedScene]:
        """Return the scenes a zone offers, in the order every view lists them."""
        return self._catalog.zone_ordered_scenes(zone)

    @callback
    def available_scene_options(self) -> list[tuple[SceneKind, str, str]]:
        """Return the scenes of the library a zone can offer, as kind, key and label."""
        return self._catalog.available_scene_options()

    @callback
    def is_library_key(self, key: str) -> bool:
        """Return whether `key` identifies a scene in the shared library."""
        return self._catalog.is_library_key(key)

    @callback
    def ordered_library_keys(self, chosen: Sequence[str]) -> list[str]:
        """Return valid library keys from `chosen`, deduplicated in the given order."""
        return self._catalog.ordered_library_keys(chosen)

    @callback
    def default_zone_scenes(self) -> list[str]:
        """Return the configured default scenes (in order) for newly added or reset zones."""
        return self._catalog.default_zone_scenes()

    @callback
    def partition_zone_scenes(self, zone: ZoneConfig, chosen: Sequence[str]) -> None:
        """Set the smart scenes, standard scenes, effects and palettes a zone offers."""
        self._catalog.partition_zone_scenes(zone, chosen)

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
        """Start a smart, standard, saved, effect, or palette scene on a zone."""
        await self._activation.async_activate(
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
        """Play or pause the palette a zone runs, or the one a single lamp runs as its Own Scene."""
        await self._activation.async_set_playing(
            zone_id, playing, entity_id=entity_id, context=context
        )

    @callback
    def zone_lamp_entity_ids(self, zone: ZoneConfig) -> list[str]:
        """Return all lamp entity ids currently belonging to `zone`, or `[]` if unavailable."""
        try:
            lamps = self.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return []
        return [lamp.entity_id for lamp in lamps]

    @callback
    def unresponsive_lamp_entity_ids(self) -> list[str]:
        """Return sorted entity ids marked unresponsive while still available in HA."""
        return self._health.unresponsive_entity_ids()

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
            self.record_dispatch_health((lamp.ieee,))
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
    def async_clear_zone(self, zone_id: str, context: Context | None = None) -> None:
        """Forget the scene a zone shows, keeping its key as the previous one."""
        self._activation.async_clear_zone(zone_id, context)

    @callback
    def sync_smart_timers(self) -> None:
        """Run each zone's 24hr scene timer on the outermost zone that shows the scene."""
        self._activation.sync_smart_timers()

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
        with contextlib.suppress(HomeAssistantError):
            self._cache.forget_capabilities(
                [lamp.ieee for lamp in self.zone_lamps(zone, include_unavailable=True)]
            )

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
    def mirrored_smart_zones(self, zone_id: str, smart_key: str, entity_id: str) -> list[str]:
        """Return child zone ids mirroring `smart_key` from `zone_id` that hold `entity_id`."""
        return self._activation.mirrored_smart_zones(zone_id, smart_key, entity_id)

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
        """Catch up a single re-powered lamp to an active smart scene slot; caller holds lock."""
        await self._activation.async_catchup_lamp_locked(
            zone,
            key,
            lamp,
            all_lamps,
            brightness=brightness,
            transition=transition,
            context=context,
        )

    async def async_save(self) -> None:
        """Save the custom library, scene cache, zone records, overrides and dashboard state now."""
        await self._storage.async_save()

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
        self._storage.schedule_save()

    @callback
    def _data_to_save(self) -> dict[str, Any]:
        """Return the custom library, scene cache, zone records, overrides and dashboard state."""
        return self._storage.data_to_save()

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
        turn_off_excluded: bool = True,
    ) -> ActivationOutcome:
        """Start a scene on a zone; the caller must hold `self._locks[zone_id]`."""
        return await self._activation.async_activate_locked(
            zone_id,
            key,
            speed=speed,
            brightness=brightness,
            brightness_scale=brightness_scale,
            transition=transition,
            dynamic=dynamic,
            color_preset=color_preset,
            context=context,
            owner_key=owner_key,
            owner_kind=owner_kind,
            emit_activated=emit_activated,
            lamps=lamps,
            only=only,
            groupcast=groupcast,
            turn_off_excluded=turn_off_excluded,
        )

    async def async_turn_off_lamps_locked(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        *,
        transition: float | None = None,
        context: Context | None = None,
        skip_unresponsive: bool = True,
        record_stopped_effects: bool = False,
        skip_own_effect_clear: bool = False,
    ) -> list[Lamp]:
        """Switch off `lamps` in `zone` under the zone lock and clear their per-lamp state."""
        return await self._activation.async_turn_off_lamps_locked(
            zone,
            lamps,
            transition=transition,
            context=context,
            skip_unresponsive=skip_unresponsive,
            record_stopped_effects=record_stopped_effects,
            skip_own_effect_clear=skip_own_effect_clear,
        )

    async def async_turn_off_ieees_locked(
        self,
        zone: ZoneConfig,
        ieees: Collection[str],
        *,
        context: Context | None = None,
        skip_own_effect_clear: bool = False,
    ) -> list[Lamp]:
        """Resolve available `ieees` in `zone` and switch them off under the zone lock."""
        return await self._activation.async_turn_off_ieees_locked(
            zone, ieees, context=context, skip_own_effect_clear=skip_own_effect_clear
        )

    @callback
    def tracked_lamps(self, zone: ZoneConfig, fallback: list[Lamp]) -> list[Lamp]:
        """Return a zone's lamps, unavailable ones included, or `fallback` when ZHA can't tell."""
        return self._activation.tracked_lamps(zone, fallback)

    @callback
    def zone_scene_matches(self, zone: ZoneConfig, other: ZoneConfig, key: str) -> bool:
        """Return whether `zone` and `other` resolve identical lamp behavior for `key`."""
        return self._activation.zone_scene_matches(zone, other, key)

    @callback
    def retrack_active_zone(self, zone: ZoneConfig) -> None:
        """Re-apply tracker expectations for `zone`'s active scene after exclusions change."""
        self._activation.retrack_active_zone(zone)

    @callback
    def _restore_tracking(self, zone: ZoneConfig, record: ZoneStateRecord) -> None:
        """Watch a zone that shows a scene since before the restart, or clear it when off."""
        self._activation.restore_tracking(zone, record)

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
        return self._activation.expected_scene_outcome(
            zone,
            lamps,
            key,
            kind,
            dynamic=dynamic,
            smart_slot_scene=smart_slot_scene,
        )


def _room_entities(zones: Mapping[str, ZoneConfig]) -> dict[str, str]:
    """Return the light entity of each zone, by zone id."""
    return {zone_id: zone.entity_id for zone_id, zone in zones.items()}
