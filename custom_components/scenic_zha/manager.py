"""Runtime of the integration: palette library, zones and activation of their scenes."""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence, Set as AbstractSet
import contextlib
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
import logging
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Literal

from homeassistant.components.automation import EVENT_AUTOMATION_RELOADED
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
    ATTR_RESTORED,
    EVENT_HOMEASSISTANT_STARTED,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    CoreState,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import TrackStates, async_track_state_change_filtered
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
    DEFAULT_SPEED,
    DOMAIN,
    MAX_CUSTOM_EFFECTS,
    MAX_CUSTOM_SMART_SCENES,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
    SIGNAL_ZONE_ACTIVATED,
    SIGNAL_ZONE_CLEARED,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from .dashboard_store import (
    append_to_layout,
    drop_from_layout,
    is_accessory_entity_id,
    is_routine_entity_id,
    normalize_scene_images_path,
    parse_automation_order,
    parse_dashboard_store,
    parse_zone_accessory_orders,
    parse_zone_automation_orders,
    sanitize_accessory_order,
    sanitize_automation_order,
    scan_scene_images,
)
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
from .models import (
    DEFAULT_SMART_TRANSITION,
    DEFAULT_ZONE_SCENES,
    MAX_NAME_LENGTH,
    SMART_SCENE_KEYS,
    ActivationSource,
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
    smart_schedule_error,
    valid_raw_slot_ints,
)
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
    async_zone_lamps,
    async_zone_plugs,
    entity_area_id,
    send_failed,
)

_LOGGER = logging.getLogger(__name__)

SAVE_DELAY = 5
# longest wait for the starts in flight when the entry unloads, in seconds
SHUTDOWN_DRAIN = 10
# lowest brightness sent through `light.turn_on` (see `_ha_brightness`)
MIN_LIGHT_TURN_ON_BRIGHTNESS = 2
# ids of the standard and saved scenes, stored under the zone's group
ZONE_SCENE_IDS = [*(scene.scene_id for scene in STANDARD_SCENES.values()), *CAPTURED_SCENE_IDS]
# additive store keys; optional so a store without them loads with empty defaults
STORE_KEY_ZONES = "zones"
# lamp IEEE -> zone id for lamps currently running a native Hue effect (0xFC03)
STORE_KEY_EFFECT_LAMPS = "effect_lamps"
# dashboard creation flag and per-zone scene layouts; optional and additive
STORE_KEY_DASHBOARD = "dashboard"
# custom shared 24-hour smart scene schedules; optional and additive
STORE_KEY_CUSTOM_SMART_SCENES = "smart_scenes"
# user-defined custom Hue effects; optional and additive
STORE_KEY_CUSTOM_EFFECTS = "custom_effects"
# lamp IEEE -> the Own Scene started on that lamp alone; optional and additive
STORE_KEY_LAMP_SCENES = "lamp_scenes"
# palettes with fewer than two colours recall statically instead of animating
_MIN_ANIMATED_COLORS = 2
# empty zone used to evaluate built-in smart scene schedules without zone overrides
_DEFAULT_ZONE = ZoneConfig(group_id=None, entity_id="")
# canonical English fallbacks for routine/dimmer display names when HA runs in another locale
_ENGLISH_SCENE_ALIASES: Final[dict[str, str]] = {
    "natural light": "natural_light",
    "nightlight": "nightlight",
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
    source: ActivationSource
    owner_key: str
    owner_kind: SceneKind | None
    emit_activated: bool
    brightness_scale: float | None = None
    dynamic: bool | None = None
    color_preset: int | None = None
    verify_owner: bool = True


@dataclass(frozen=True, slots=True)
class _PreviewSnapshot:
    """Zone state captured before palette previewing began, for restore on cancel."""

    active_key: str | None
    brightness: int | None
    speed: float | None
    dynamic: bool | None
    lamp_states: dict[str, LampState]
    owner: object | None = None


_SceneAttr = Literal["palettes", "smart_scenes", "effects", "standard_scenes"]
_SETTINGS_ATTR_BY_SCENE_ATTR: dict[_SceneAttr, str] = {
    "effects": "effect_settings",
    "palettes": "palette_settings",
    "standard_scenes": "standard_settings",
    "smart_scenes": "smart_scene_settings",
}
type BuiltinSceneSettings = (
    EffectSettings | PaletteSettings | StandardSceneSettings | SmartSceneSettings
)


def _drop_zone_attr_key(zone: ZoneConfig, key: str, attr: _SceneAttr | None) -> bool:
    """Remove `key` from `zone.<attr>` and any matching per-zone settings; return if changed."""
    if attr is None:
        return False
    changed = False
    current: list[str] = getattr(zone, attr)
    if key in current:
        setattr(zone, attr, [item for item in current if item != key])
        changed = True
    settings_map: dict[str, Any] = getattr(zone, _SETTINGS_ATTR_BY_SCENE_ATTR[attr])
    if settings_map.pop(key, None) is not None:
        changed = True
    return changed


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
        :param store: Store holding the custom palettes, the scene cache and the zone records.
        :param data: Loaded store data, or an empty dict.
        :param builtin: The built-in palettes by id.
        :param names: Names of the built-in palettes, standard scenes and Hue effects by id, in
            Home Assistant's language.
        """
        self.hass = hass
        self._closed = False
        self._draining = False
        self._subscribe_cache_token = 0
        # zones with a start in flight, which a shutdown waits for
        self._starting: set[str] = set()
        self._entry = entry
        self.palettes: dict[str, Palette] = {
            **builtin,
            **_parse_stored_palettes(data.get("palettes")),
        }
        self.custom_smart_scenes: dict[str, SmartSceneSchedule] = _parse_custom_smart_scenes(
            data.get(STORE_KEY_CUSTOM_SMART_SCENES)
        )
        self.effects: dict[str, EffectScene] = {
            **BUILTIN_EFFECT_SCENES,
            **_parse_custom_effects(data.get(STORE_KEY_CUSTOM_EFFECTS)),
        }
        raw_zones = entry.options.get(CONF_ZONES, [])
        self.zones: dict[str, ZoneConfig] = {
            zone.zone_id: zone for zone in map(ZoneConfig.from_dict, raw_zones)
        }
        # zones dropped by the room sync, whose lamps still hold their scenes
        self._dropped_zones: list[ZoneConfig] = []
        self._sync_rooms(async_find_rooms(hass, self.zones.keys()))
        self._names = names
        self._store = store
        self._cache = SceneCache(data, self._schedule_save)
        self._transport = ZhaSceneTransport(hass)
        self._engine = SceneEngine(self._transport, self._cache)
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        raw_zones = data.get(STORE_KEY_ZONES)
        zones_data = raw_zones if isinstance(raw_zones, dict) else {}
        # records of deleted zones are dropped; malformed entries load as defaults
        self._zone_records: dict[str, ZoneStateRecord] = {
            zone_id: ZoneStateRecord.from_dict(record)
            for zone_id, record in zones_data.items()
            if isinstance(zone_id, str) and zone_id in self.zones
        }
        self._tracker = ZoneStateTracker(hass, self.zones, self.async_clear_zone)
        self._fade_poller = FadePoller(hass, self.zones, self._transport.async_read_level)
        self._smart_scenes = SmartSceneRunner(hass, self)
        raw_effect_lamps = data.get(STORE_KEY_EFFECT_LAMPS)
        effect_lamps_data = raw_effect_lamps if isinstance(raw_effect_lamps, dict) else {}
        # keep lamps even from deleted zones so a surviving overlapping zone still stops them
        self._active_effect_lamps: dict[str, str] = {
            ieee: zone_id
            for ieee, zone_id in effect_lamps_data.items()
            if isinstance(ieee, str) and isinstance(zone_id, str)
        }
        # zones whose running effect lamps were stopped by an activation in progress
        self._stopped_effect_zones: dict[str, set[str]] = {}
        raw_lamp_scenes = data.get(STORE_KEY_LAMP_SCENES)
        self._lamp_scenes: dict[str, LampScene] = {
            ieee: scene
            for ieee, raw in (raw_lamp_scenes if isinstance(raw_lamp_scenes, dict) else {}).items()
            if isinstance(ieee, str)
            and (scene := LampScene.from_dict(raw)) is not None
            and scene.zone_id in self.zones
        }
        self._dashboard_added, self._dashboard_layouts, self._room_order = parse_dashboard_store(
            data.get(STORE_KEY_DASHBOARD), self.zones
        )
        self._automation_order: list[str] = parse_automation_order(data.get(STORE_KEY_DASHBOARD))
        self._zone_accessory_orders: dict[str, list[str]] = parse_zone_accessory_orders(
            data.get(STORE_KEY_DASHBOARD), self.zones
        )
        self._zone_automation_orders: dict[str, list[str]] = parse_zone_automation_orders(
            data.get(STORE_KEY_DASHBOARD), self.zones
        )
        self._unsub_entity_registry: CALLBACK_TYPE | None = None
        self._unsub_device_registry: CALLBACK_TYPE | None = None
        self._unsub_automation_reloaded: CALLBACK_TYPE | None = None
        self._unsub_script_states: CALLBACK_TYPE | None = None
        self._unsub_ha_started: CALLBACK_TYPE | None = None
        self._preview_snapshots: dict[str, _PreviewSnapshot] = {}
        self._scene_images: dict[str, str] = {}
        self._scene_images_rescan = False
        self._scene_images_task: asyncio.Task[None] | None = None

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
    def _sync_rooms(self, scan: tuple[dict[str, ZoneConfig], frozenset[str]] | None) -> None:
        """
        Make the zones the rooms ZHA has, keeping the data of the rooms that stay.

        :param scan: The result of `async_find_rooms`; None leaves the zones alone.
        """
        if scan is None:
            return
        merged = merge_rooms(self.zones, *scan)
        for zone_id, zone in merged.items():
            if zone_id not in self.zones:
                self.partition_zone_scenes(zone, self.default_zone_scenes())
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
            self._persist_zones()

    @callback
    def _remove_dropped_zone_scenes(self) -> None:
        """Remove the palettes of dropped rooms, and the scenes of dropped single lights."""
        for zone in self._dropped_zones:
            if zone.ieee:
                # a single light stores its scenes under the shared group
                self._entry.async_create_background_task(
                    self.hass,
                    self.async_remove_scenes_best_effort(
                        zone, zone_stored_scene_ids(zone, self.custom_smart_scenes)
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

    @callback
    def async_check_rooms(self) -> None:
        """Reload the entry when the rooms ZHA has no longer fit the zones."""
        if (scan := async_find_rooms(self.hass, self.zones.keys())) is None:
            return
        if _room_entities(merge_rooms(self.zones, *scan)) != _room_entities(self.zones):
            self.hass.config_entries.async_schedule_reload(self._entry.entry_id)

    @callback
    def zone_palette(self, zone: ZoneConfig | None, palette: Palette) -> Palette:
        """Apply per-zone overrides to a built-in palette, leaving custom palettes intact."""
        if zone is None or palette.source is not PaletteSource.BUILTIN:
            return palette
        if (settings := zone.palette_settings.get(palette.palette_id)) is None:
            return palette
        return replace(
            palette,
            colors=list(settings.colors) if settings.colors is not None else list(palette.colors),
            speed=settings.speed if settings.speed is not None else palette.speed,
            color_temperature=(
                settings.color_temperature if settings.has_ct else palette.color_temperature
            ),
            name=settings.name if settings.name is not None else palette.name,
        )

    @callback
    def zone_effect(self, zone: ZoneConfig | None, effect: EffectScene) -> EffectScene:
        """Apply per-zone overrides to a built-in Hue effect, enforcing `xy` XOR `mireds`."""
        if zone is None or effect.source is not PaletteSource.BUILTIN:
            return effect
        if (settings := zone.effect_settings.get(effect.key)) is None:
            return effect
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
            brightness=(
                settings.brightness if settings.brightness is not None else effect.brightness
            ),
            speed=settings.speed if settings.speed is not None else effect.speed,
            name=settings.name if settings.name is not None else effect.name,
        )

    @callback
    def zone_standard_scene(
        self, zone: ZoneConfig | None, scene: StandardScene
    ) -> tuple[StandardScene, bool]:
        """Apply per-zone overrides to a built-in standard scene and return if CT changed."""
        if zone is None or (settings := zone.standard_settings.get(scene.key)) is None:
            return scene, False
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

    @callback
    def resolve_smart_schedule(
        self, key: str, zone: ZoneConfig | None = None
    ) -> SmartSceneSchedule | None:
        """Return the custom or (optionally zone-resolved) built-in smart scene schedule."""
        if (custom := self.custom_smart_scenes.get(key)) is not None:
            return custom
        if (builtin := SMART_SCENES.get(key)) is None:
            return None
        if zone is None or (settings := zone.smart_scene_settings.get(key)) is None:
            return builtin
        return replace(
            builtin,
            slots=settings.slots if settings.slots is not None else builtin.slots,
            transition=(
                settings.transition if settings.transition is not None else builtin.transition
            ),
            name=settings.name if settings.name is not None else builtin.name,
        )

    @callback
    def zone_custom_name(self, zone: ZoneConfig | None, key: str) -> str | None:
        """Return the room-local custom name override for a built-in scene on `zone`, or None."""
        if zone is None:
            return None
        if (
            key in SMART_SCENES
            and (smart_s := zone.smart_scene_settings.get(key)) is not None
            and smart_s.name is not None
        ):
            return smart_s.name
        if (
            key in STANDARD_SCENES
            and (std_s := zone.standard_settings.get(key)) is not None
            and std_s.name is not None
        ):
            return std_s.name
        if (
            key in BUILTIN_EFFECT_SCENES
            and (eff_s := zone.effect_settings.get(key)) is not None
            and eff_s.name is not None
        ):
            return eff_s.name
        if (
            (palette := self.palettes.get(key)) is not None
            and palette.source is PaletteSource.BUILTIN
            and (pal_s := zone.palette_settings.get(key)) is not None
            and pal_s.name is not None
        ):
            return pal_s.name
        return None

    @callback
    def zone_has_scene_override(self, zone: ZoneConfig | None, key: str) -> bool:
        """Return whether a built-in scene has any active per-zone override on `zone`."""
        if zone is None:
            return False
        if key in SMART_SCENES:
            return key in zone.smart_scene_settings
        if key in STANDARD_SCENES:
            return key in zone.standard_settings
        if key in BUILTIN_EFFECT_SCENES:
            return key in zone.effect_settings
        if (
            palette := self.palettes.get(key)
        ) is not None and palette.source is PaletteSource.BUILTIN:
            return key in zone.palette_settings
        return False

    @callback
    def smart_scene_names(self) -> dict[str, str]:
        """Return the names of the built-in and custom smart scenes by key."""
        custom = _by_name(self.custom_smart_scenes.values())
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
        custom = _by_name(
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

    @property
    def lamp_scenes(self) -> Mapping[str, LampScene]:
        """Return the Own Scenes by lamp IEEE address."""
        return MappingProxyType(self._lamp_scenes)

    @property
    def dashboard_added(self) -> bool:
        """Return whether the Lights dashboard has already been claimed."""
        return self._dashboard_added

    @property
    def dashboard_layouts(self) -> Mapping[str, dict[str, list[str]]]:
        """Return a read-only view of stored dashboard scene layouts by zone id."""
        return MappingProxyType(self._dashboard_layouts)

    @property
    def room_order(self) -> tuple[str, ...]:
        """Return the shared stored room order (zone ids); empty means the default order."""
        return tuple(self._room_order)

    @property
    def automation_order(self) -> tuple[str, ...]:
        """Return the shared stored Overview automation order; empty means alphabetical."""
        return tuple(self._automation_order)

    @property
    def zone_accessory_orders(self) -> Mapping[str, tuple[str, ...]]:
        """Return a read-only view of stored per-zone accessory orders."""
        return MappingProxyType({z: tuple(ids) for z, ids in self._zone_accessory_orders.items()})

    @property
    def zone_automation_orders(self) -> Mapping[str, tuple[str, ...]]:
        """Return a read-only view of stored per-zone automation orders."""
        return MappingProxyType({z: tuple(ids) for z, ids in self._zone_automation_orders.items()})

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
        return MappingProxyType(self._scene_images)

    async def async_refresh_scene_images(self, *, notify: bool = False) -> None:
        """Rescan the configured `www` scene images folder in the executor when changed."""
        rel = self.scene_images_path
        if rel is None:
            changed = bool(self._scene_images)
            self._scene_images = {}
            if changed:
                self._subscribe_cache_token += 1
            if changed and notify and not self._closed:
                async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
            return

        www_root = Path(self.hass.config.path("www"))
        _, images = await self.hass.async_add_executor_job(scan_scene_images, www_root, rel)
        if self._closed or self.scene_images_path != rel:
            return
        changed = images != self._scene_images
        self._scene_images = images
        if changed:
            self._subscribe_cache_token += 1
        if changed and notify and not self._closed:
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def schedule_scene_images_refresh(self) -> None:
        """Coalesce a background refresh of the scene images folder when enabled or clearing."""
        if self.is_closed:
            return
        if self._scene_images_task is not None and not self._scene_images_task.done():
            self._scene_images_rescan = True
            return
        if self.scene_images_path is None and not self._scene_images:
            return
        self._scene_images_rescan = False
        task = self.hass.async_create_task(self.async_refresh_scene_images(notify=True))
        self._scene_images_task = task

        def _clear(done_task: asyncio.Task[None]) -> None:
            if self._scene_images_task is done_task:
                self._scene_images_task = None
                if self._scene_images_rescan and not self.is_closed:
                    self._scene_images_rescan = False
                    self.schedule_scene_images_refresh()

        task.add_done_callback(_clear)

    @callback
    def claim_dashboard(self, *, release: bool = False) -> bool:
        """Claim (or release) the one-time auto-dashboard creation lock."""
        if release:
            if self._dashboard_added:
                self._dashboard_added = False
                self._schedule_save()
            return False
        claimed = not self._dashboard_added
        if claimed:
            self._dashboard_added = True
            self._schedule_save()
        return claimed

    @callback
    def reset_dashboard_added(self) -> None:
        """Clear the dashboard-added flag so the dashboard can be added again."""
        if self._dashboard_added:
            self._dashboard_added = False
            self._schedule_save()

    @callback
    def set_dashboard_layout(self, zone_id: str, layout: dict[str, list[str]] | None) -> None:
        """Store a zone's dashboard scene layout, or reset it to defaults with None."""
        if layout is None:
            self._dashboard_layouts.pop(zone_id, None)
        else:
            self._dashboard_layouts[zone_id] = layout
        self._schedule_save()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def set_room_order(self, order: Sequence[str]) -> None:
        """Store the shared room order and notify subscribers."""
        self._room_order = list(dict.fromkeys(order))
        self._schedule_save()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def set_automation_order(self, order: Sequence[str]) -> None:
        """Store the shared Overview automation order and notify subscribers."""
        self._automation_order = sanitize_automation_order(list(order))
        self._schedule_save()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def set_zone_accessory_order(self, zone_id: str, order: Sequence[str]) -> None:
        """Store a room's accessory order, or clear it when empty."""
        cleaned = sanitize_accessory_order(list(order))
        if cleaned:
            self._zone_accessory_orders[zone_id] = cleaned
        else:
            self._zone_accessory_orders.pop(zone_id, None)
        self._schedule_save()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def set_zone_automation_order(self, zone_id: str, order: Sequence[str]) -> None:
        """Store a room's automation order, or clear it when empty."""
        cleaned = sanitize_automation_order(list(order))
        if cleaned:
            self._zone_automation_orders[zone_id] = cleaned
        else:
            self._zone_automation_orders.pop(zone_id, None)
        self._schedule_save()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def has_preview(self, zone_id: str, *, owner: object | None = None) -> bool:
        """Return whether `zone_id` holds an active preview snapshot (optionally for `owner`)."""
        snapshot = self._preview_snapshots.get(zone_id)
        if snapshot is None:
            return False
        return owner is None or snapshot.owner is owner

    @callback
    def is_name_taken(
        self, name: str, exclude_key: str | None, zones: Iterable[ZoneConfig]
    ) -> bool:
        """Return whether a smart, standard, effect, palette or saved scene already uses `name`."""
        room_custom_names = (
            settings.name
            for zone in self.zones.values()
            for mapping in (
                zone.smart_scene_settings,
                zone.standard_settings,
                zone.effect_settings,
                zone.palette_settings,
            )
            for key, settings in mapping.items()
            if key != exclude_key and settings.name is not None
        )
        taken = [
            *(label for key, label in self.smart_scene_names().items() if key != exclude_key),
            *self.standard_scene_names().values(),
            *(label for key, label in self.effect_names().items() if key != exclude_key),
            *(
                self.palette_name(palette)
                for palette in self.palettes.values()
                if palette.palette_id != exclude_key
            ),
            *(
                scene.name
                for zone in zones
                for scene in zone.captured_scenes
                if scene.key != exclude_key
            ),
            *room_custom_names,
        ]
        return name.casefold() in {other.casefold() for other in taken}

    @callback
    def is_zone_name_taken(self, zone: ZoneConfig, name: str, exclude_key: str) -> bool:
        """Return whether `name` clashes in `zone`, with a custom scene, or another built-in."""
        target = name.casefold()
        for key in zone.offered_keys:
            if (
                key != exclude_key
                and (label := self.scene_label(zone, key)) is not None
                and label.casefold() == target
            ):
                return True
        if any(
            scene.key != exclude_key and scene.name.casefold() == target
            for scene in zone.captured_scenes
        ):
            return True
        custom_names = (
            *(s.name for s in self.custom_smart_scenes.values() if s.key != exclude_key),
            *(
                e.name
                for e in self.effects.values()
                if e.source is PaletteSource.CUSTOM and e.key != exclude_key
            ),
            *(
                p.name
                for p in self.palettes.values()
                if p.source is PaletteSource.CUSTOM and p.palette_id != exclude_key
            ),
        )
        if any(other.casefold() == target for other in custom_names):
            return True
        builtin_names = (
            *(
                label
                for key, label in self.smart_scene_names().items()
                if key != exclude_key and key in SMART_SCENES
            ),
            *(label for key, label in self.standard_scene_names().items() if key != exclude_key),
            *(
                label
                for key, label in self.effect_names().items()
                if key != exclude_key and key in BUILTIN_EFFECT_SCENES
            ),
            *(
                self.palette_name(palette)
                for palette in self.palettes.values()
                if palette.source is PaletteSource.BUILTIN and palette.palette_id != exclude_key
            ),
        )
        return any(other.casefold() == target for other in builtin_names)

    @callback
    def is_scene_in_smart_schedules(self, scene_key: str) -> bool:
        """Return whether `scene_key` is a slot of a custom or room-customized smart scene."""
        return any(
            slot.scene_key == scene_key
            for schedule in self.custom_smart_scenes.values()
            for slot in schedule.slots
        ) or any(
            slot.scene_key == scene_key
            for zone in self.zones.values()
            for settings in zone.smart_scene_settings.values()
            if settings.slots is not None
            for slot in settings.slots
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
    def _append_to_layout(self, zone: ZoneConfig, key: str) -> None:
        """Append `key` to a zone's layout, first creating one from the zone's order."""
        layout = self._dashboard_layouts.get(zone.zone_id) or {
            "order": [item.key for item in self.zone_ordered_scenes(zone)],
        }
        self._dashboard_layouts[zone.zone_id] = append_to_layout(layout, key)
        self._schedule_save()

    @callback
    def _offer_on_zones(
        self,
        zone_id: str,
        key: str,
        attr: Literal["palettes", "smart_scenes", "effects"],
        *,
        add_to_zone: bool,
    ) -> bool:
        """Append `key` to the zone and the zones sharing its lamps; return if changed."""
        zone = self.zones.get(zone_id)
        targets = (
            [zone, *self.zones_sharing_lamps(zone)] if add_to_zone and zone is not None else []
        )
        zones_changed = False
        for target in targets:
            offered = getattr(target, attr)
            if key in offered:
                continue
            offered.append(key)
            if attr == "effects":
                target.effects = self._ordered_effect_keys(set(target.effects))
            zones_changed = True
            self._append_to_layout(target, key)
        return zones_changed

    @callback
    def _withdraw_from_zones(
        self,
        zones: Iterable[ZoneConfig],
        key: str,
        *,
        attr: _SceneAttr | None = None,
        context: Context | None = None,
        schedule_layout_save: bool = False,
    ) -> bool:
        """Remove `key` from zones' scene list, active records and layouts; return if changed."""
        zones_changed = False
        for zone in zones:
            if _drop_zone_attr_key(zone, key, attr):
                zones_changed = True
            if self.zone_record(zone.zone_id).active_key == key:
                self.async_clear_zone(zone.zone_id, context)
            if (layout := self._dashboard_layouts.get(zone.zone_id)) is not None:
                self._dashboard_layouts[zone.zone_id] = drop_from_layout(layout, key)
                if schedule_layout_save:
                    self._schedule_save()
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
        if self._offer_on_zones(
            zone_id,
            palette.palette_id,
            "palettes",
            add_to_zone=add_to_zone,
        ):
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
        zones_changed = self._offer_on_zones(
            zone_id,
            schedule.key,
            "smart_scenes",
            add_to_zone=add_to_zone,
        )
        if zones_changed:
            self._persist_zones()
        self._library_updated()
        self._restart_lamp_timers()
        await self._async_refresh_custom_smart_scene(schedule.key)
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

    async def _async_refresh_custom_smart_scene(self, schedule_key: str) -> None:
        """Refresh zones offering or running a custom smart scene outermost-first."""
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
            old_stored_ids = zone_stored_scene_ids(zone, self.custom_smart_scenes)
            old_keys = zone.offered_keys
            self.partition_zone_scenes(zone, deduped)
            new_keys = zone.offered_keys
            removed_keys = old_keys - new_keys
            if self.zone_record(zone_id).active_key in removed_keys:
                self.async_clear_zone(zone_id, context)
            if (layout := self._dashboard_layouts.get(zone_id)) is not None:
                for key in removed_keys:
                    layout = drop_from_layout(layout, key)
                self._dashboard_layouts[zone_id] = layout
                self._schedule_save()
            added = [key for key in deduped if key not in old_keys]
            for key in added:
                self._append_to_layout(zone, key)
            for other in self.zones_sharing_lamps(zone):
                if not (new_for_other := [key for key in added if key not in other.offered_keys]):
                    continue
                self.partition_zone_scenes(
                    other,
                    [
                        *other.smart_scenes,
                        *other.standard_scenes,
                        *other.effects,
                        *other.palettes,
                        *new_for_other,
                    ],
                )
                for key in new_for_other:
                    self._append_to_layout(other, key)
            self._persist_zones()
            self._drop_stale_lamp_scenes()
            self._sync_smart_timers()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_LIBRARY_UPDATED)
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
            removed_ids = old_stored_ids - zone_stored_scene_ids(zone, self.custom_smart_scenes)
        if not self.is_closed:
            await self.async_remove_scenes_best_effort(zone, removed_ids)

    async def async_reset_zone_scenes(
        self,
        zone_id: str,
        *,
        context: Context | None = None,
    ) -> None:
        """Reset a zone's built-in scenes, effects and dashboard layout back to defaults."""
        async with self._locks[zone_id]:
            if self.is_closed or (zone := self.zones.get(zone_id)) is None:
                return
            old_stored_ids = zone_stored_scene_ids(zone, self.custom_smart_scenes)
            old_keys = zone.offered_keys
            custom_smart_scenes = [
                key for key in zone.smart_scenes if key in self.custom_smart_scenes
            ]
            custom_effects = [
                key
                for key in zone.effects
                if (effect := self.effects.get(key)) is not None
                and effect.source is PaletteSource.CUSTOM
            ]
            custom_palettes = [
                key
                for key in zone.palettes
                if (palette := self.palettes.get(key)) is not None
                and palette.source is PaletteSource.CUSTOM
            ]
            chosen = [
                *self.default_zone_scenes(),
                *custom_smart_scenes,
                *custom_effects,
                *custom_palettes,
            ]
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
            if self._dashboard_layouts.pop(zone_id, None) is not None:
                self._schedule_save()
            self._persist_zones()
            self._drop_stale_lamp_scenes()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_LIBRARY_UPDATED)
            await self._async_refresh_reset_smart_scenes_locked(zone, reset_smart_keys)
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
            removed_ids = old_stored_ids - zone_stored_scene_ids(zone, self.custom_smart_scenes)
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
        context: Context | None,
    ) -> None:
        """Apply updated settings or custom definition to `zone` under its lock."""
        record = self.zone_record(zone.zone_id)
        is_active = record.active_key == effect.key and record.active_kind is SceneKind.EFFECT
        if only_if_active and not is_active:
            return
        zone_lamps = async_zone_lamps(self.hass, zone)
        if is_active:
            on_lamps = [
                lamp
                for lamp in zone_lamps
                if (state := self.hass.states.get(lamp.entity_id)) is not None
                and state.state == STATE_ON
            ]
            if not on_lamps:
                return
            target_lamps = on_lamps
            apply_brightness = self._effect_apply_brightness(
                on_lamps, effect.brightness, record, effect.base
            )
            use_groupcast = len(on_lamps) == len(zone_lamps)
        else:
            target_lamps = zone_lamps
            apply_brightness = None
            use_groupcast = True
        await self._async_activate_locked(
            zone.zone_id,
            effect.key,
            brightness=apply_brightness,
            context=context,
            lamps=target_lamps,
            groupcast=use_groupcast,
        )

    @callback
    def _ensure_builtin_offered(self, zone: ZoneConfig, key: str, attr: _SceneAttr) -> bool:
        """Ensure built-in `key` is offered on `zone` and propagate uncustomized to siblings."""
        if key in getattr(zone, attr):
            return False
        for target in (zone, *self.zones_sharing_lamps(zone)):
            if key in target.offered_keys:
                continue
            self.partition_zone_scenes(
                target,
                [
                    *target.smart_scenes,
                    *target.standard_scenes,
                    *target.effects,
                    *target.palettes,
                    key,
                ],
            )
            self._append_to_layout(target, key)
        return True

    @callback
    def _builtin_settings_target(
        self,
        zone: ZoneConfig,
        scene_key: str,
        settings: BuiltinSceneSettings,
    ) -> tuple[_SceneAttr, dict[str, Any]]:
        """Validate `(scene_key, settings)` pair and return `(zone_attr, settings_map)`."""
        if isinstance(settings, EffectSettings) and scene_key in BUILTIN_EFFECT_SCENES:
            return "effects", zone.effect_settings
        if (
            isinstance(settings, PaletteSettings)
            and (palette := self.palettes.get(scene_key)) is not None
            and palette.source is PaletteSource.BUILTIN
        ):
            return "palettes", zone.palette_settings
        if isinstance(settings, StandardSceneSettings) and scene_key in STANDARD_SCENES:
            return "standard_scenes", zone.standard_settings
        if isinstance(settings, SmartSceneSettings) and scene_key in SMART_SCENES:
            return "smart_scenes", zone.smart_scene_settings
        raise KeyError(scene_key)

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
            self._ensure_builtin_offered(zone, scene_key, attr)
            _, settings_map = self._builtin_settings_target(zone, scene_key, settings)
            if settings.is_default():
                settings_map.pop(scene_key, None)
            else:
                settings_map[scene_key] = settings
            if before_standard is not None:
                after_standard, _ = self.zone_standard_scene(zone, STANDARD_SCENES[scene_key])
                if (
                    before_standard.brightness,
                    before_standard.mireds,
                    before_standard.xy,
                ) != (
                    after_standard.brightness,
                    after_standard.mireds,
                    after_standard.xy,
                ):
                    self._cache.forget_scenes(
                        zone.scene_group, [before_standard.scene_id], zone.ieee
                    )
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
                resolved = self.zone_effect(zone, BUILTIN_EFFECT_SCENES[scene_key])
                await self._async_apply_updated_effect_locked(
                    zone, resolved, only_if_active=False, context=context
                )

    async def async_save_custom_effect(
        self,
        zone_id: str,
        effect: EffectScene,
        *,
        add_to_zone: bool = False,
        context: Context | None = None,
    ) -> None:
        """Save a custom Hue effect, optionally offering it and refreshing the rooms running it."""
        is_new = effect.key not in self.effects
        self.effects[effect.key] = effect
        zones_changed = self._offer_on_zones(
            zone_id,
            effect.key,
            "effects",
            add_to_zone=add_to_zone,
        )
        if zones_changed:
            self._persist_zones()
        self._library_updated()
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)
        if is_new:
            return
        # the effect is shared, so every room running it shows the edit; biggest first, as the
        # rooms inside a refreshed room show its refresh
        running = {
            zone.zone_id: self._zone_ieees(zone)
            for zone in self.zones.values()
            if self.zone_record(zone.zone_id).active_key == effect.key
        }
        refreshed: list[set[str]] = []
        for target_zone_id in sorted(
            running, key=lambda target: len(running[target]), reverse=True
        ):
            if any(running[target_zone_id] <= ieees for ieees in refreshed):
                continue
            async with self._locks[target_zone_id]:
                if not self.is_closed and (zone := self.zones.get(target_zone_id)) is not None:
                    await self._async_apply_updated_effect_locked(
                        zone, effect, only_if_active=True, context=context
                    )
            refreshed.append(running[target_zone_id])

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

    @callback
    def _capture_preview_snapshot(self, zone: ZoneConfig, owner: object | None) -> bool:
        """Capture the zone's active scene and lamp states once; return if newly created."""
        zone_id = zone.zone_id
        if (existing := self._preview_snapshots.get(zone_id)) is None:
            record = self.zone_record(zone_id)
            self._preview_snapshots[zone_id] = _PreviewSnapshot(
                active_key=record.active_key,
                brightness=record.brightness,
                speed=record.speed,
                dynamic=record.dynamic,
                lamp_states=self.capture_lamp_states(zone),
                owner=owner,
            )
            return True
        if owner is not None and existing.owner is not owner:
            self._preview_snapshots[zone_id] = replace(existing, owner=owner)
        return False

    async def _async_stop_tracked_effect_lamps(self, zone_id: str, lamps: Sequence[Lamp]) -> None:
        """Stop any `0xFC03` Hue effects currently tracked for `lamps`."""
        to_stop = [lamp for lamp in lamps if lamp.ieee in self._active_effect_lamps]
        if not to_stop:
            return
        await self._engine.async_stop_effect(zone_id, to_stop)
        for lamp in to_stop:
            self._active_effect_lamps.pop(lamp.ieee, None)
        self._schedule_save()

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
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            if (zone := self.zones.get(zone_id)) is None:
                raise HomeAssistantError(f"Unknown zone {zone_id}")
            lamps = async_zone_lamps(self.hass, zone)
            first_preview = self._capture_preview_snapshot(zone, owner)
            self.async_clear_zone(zone_id, context)
            self._fade_poller.stop_zone(zone_id)
            self._fade_poller.stop_lamps(lamp.ieee for lamp in lamps)
            self._clear_lamp_scenes(lamp.ieee for lamp in lamps)
            if first_preview:
                try:
                    await self._async_stop_tracked_effect_lamps(zone_id, lamps)
                except TransportError as err:
                    raise send_failed(err) from err
            preview_palette = Palette(
                palette_id="_preview",
                name="Preview",
                source=PaletteSource.CUSTOM,
                colors=colors,
                speed=DEFAULT_SPEED,
                color_temperature=color_temperature,
            )
            targets = assign_targets(lamps, zone.clusters, preview_palette)
            dynamic_lamps = [lamp for lamp in lamps if lamp.kind is LampKind.DYNAMIC]
            gradient_lamps = (
                await self._engine.async_gradient_lamps(dynamic_lamps) if dynamic_lamps else set()
            )
            for lamp in dynamic_lamps:
                if lamp.ieee in gradient_lamps:
                    target = targets[lamp.ieee]
                    targets[lamp.ieee] = replace(target, xy=target.gradient.points[0])
            results = await asyncio.gather(
                *(self._async_preview_lamp(lamp, targets[lamp.ieee], context) for lamp in lamps),
                return_exceptions=True,
            )
            for lamp, result in zip(lamps, results, strict=True):
                if isinstance(result, Exception):
                    _LOGGER.warning("Could not preview palette on %s: %s", lamp.entity_id, result)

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
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            if (zone := self.zones.get(zone_id)) is None:
                raise HomeAssistantError(f"Unknown zone {zone_id}")
            lamps = async_zone_lamps(self.hass, zone)
            first_preview = self._capture_preview_snapshot(zone, owner)
            self.async_clear_zone(zone_id, context)
            self._fade_poller.stop_zone(zone_id)
            self._fade_poller.stop_lamps(lamp.ieee for lamp in lamps)
            self._clear_lamp_scenes(lamp.ieee for lamp in lamps)
            preview_context = Context() if context is None else context
            self._tracker.begin_activation(zone_id, preview_context.id)
            try:
                if first_preview:
                    await self._async_stop_tracked_effect_lamps(zone_id, lamps)
                await self._async_start_effect(
                    zone,
                    lamps,
                    effect,
                    speed=effect.speed,
                    brightness=None,
                    transition=None,
                    color_preset=None,
                    context=preview_context,
                )
            except TransportError as err:
                raise send_failed(err) from err
            finally:
                self._tracker.end_activation(zone_id, preview_context.id)

    async def async_end_preview(
        self,
        zone_id: str,
        *,
        restore: bool,
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """Finish a palette or effect preview on `zone_id`, restoring prior state when requested."""
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            if owner is not None and (
                (current := self._preview_snapshots.get(zone_id)) is None
                or current.owner is not owner
            ):
                return
            snapshot = self._preview_snapshots.pop(zone_id, None)
            if not restore or snapshot is None:
                return
            if (zone := self.zones.get(zone_id)) is None:
                return
            if snapshot.active_key is not None and await self._async_restore_preview_scene(
                zone, snapshot, context
            ):
                return
            try:
                lamps = async_zone_lamps(self.hass, zone)
            except HomeAssistantError:
                lamps = []
            try:
                await self._async_stop_tracked_effect_lamps(zone_id, lamps)
            except TransportError as err:
                # the lamps stay tracked, so the next start stops the effect again
                _LOGGER.warning(
                    "Could not stop the effect on zone %s after preview: %s", zone_id, err
                )
            await self._async_restore_lamp_states(zone, snapshot.lamp_states, context)

    async def _async_restore_preview_scene(
        self,
        zone: ZoneConfig,
        snapshot: _PreviewSnapshot,
        context: Context | None,
    ) -> bool:
        """Restore the previously active scene after a preview; return True when restored."""
        if snapshot.active_key is None:
            return False
        resolved = self.resolve_scene_kind(zone, snapshot.active_key)
        if resolved is None or (
            resolved is SceneKind.SMART and snapshot.active_key not in zone.smart_scenes
        ):
            return False
        try:
            await self._async_activate_locked(
                zone.zone_id,
                snapshot.active_key,
                brightness=snapshot.brightness,
                speed=snapshot.speed,
                dynamic=snapshot.dynamic,
                context=context,
            )
        except (HomeAssistantError, KeyError) as err:
            _LOGGER.warning(
                "Could not restore scene %s on zone %s after preview: %s",
                snapshot.active_key,
                zone.zone_id,
                err,
            )
            return False
        return True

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

    async def _async_preview_lamp(
        self,
        lamp: Lamp,
        target: LampTarget,
        context: Context | None,
    ) -> None:
        """Apply one preview colour target to a lamp."""
        if lamp.kind is LampKind.ON_OFF:
            await self.hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: lamp.entity_id},
                blocking=True,
                context=context,
            )
            return
        await self._async_turn_on(lamp, target, None, None, context)

    async def _async_restore_lamp_states(
        self,
        zone: ZoneConfig,
        lamp_states: Mapping[str, LampState],
        context: Context | None,
    ) -> None:
        """Best-effort restore captured per-lamp states on `zone`."""
        try:
            lamps = async_zone_lamps(self.hass, zone)
        except HomeAssistantError as err:
            _LOGGER.warning(
                "Could not resolve lamps for zone %s after preview: %s", zone.zone_id, err
            )
            return
        await asyncio.gather(
            *(
                self._async_set_lamp(
                    lamp,
                    _captured_content(lamp_states[lamp.ieee]),
                    SCENE_TRANSITION,
                    context=context,
                )
                for lamp in lamps
                if lamp.ieee in lamp_states
            )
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
            if (match := _match_scene_label(pairs, raw, raw_folded)) is not None:
                return match
        if (alias := _ENGLISH_SCENE_ALIASES.get(raw_folded)) is not None and (
            self.resolve_scene_kind(zone, alias) is not None
        ):
            return alias
        return None

    @callback
    def _ordered_effect_keys(self, allowed: set[str] | None = None) -> list[str]:
        """Return effect keys in canonical built-in order followed by custom effects by name."""
        builtin = [key for key in BUILTIN_EFFECT_KEYS if allowed is None or key in allowed]
        custom = _by_name(
            effect
            for effect in self.effects.values()
            if effect.source is PaletteSource.CUSTOM and (allowed is None or effect.key in allowed)
        )
        return [*builtin, *(effect.key for effect in custom)]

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
        smart_names = self.smart_scene_names()
        standard_names = self.standard_scene_names()
        effect_names = self.effect_names()
        offered_custom_smart = _by_name(
            schedule
            for key in dict.fromkeys(zone.smart_scenes)
            if (schedule := self.custom_smart_scenes.get(key)) is not None
        )
        scenes = [
            *(
                OfferedScene(
                    SceneKind.SMART,
                    key,
                    custom or smart_names[key],
                    custom,
                )
                for key in SMART_SCENE_KEYS
                if key in zone.smart_scenes
                for custom in (self.zone_custom_name(zone, key),)
            ),
            *(
                OfferedScene(SceneKind.SMART, schedule.key, schedule.name, schedule.name)
                for schedule in offered_custom_smart
            ),
            *(
                OfferedScene(
                    SceneKind.STANDARD,
                    key,
                    custom or standard_names[key],
                    custom,
                )
                for key in STANDARD_SCENES
                if key in zone.standard_scenes
                for custom in (self.zone_custom_name(zone, key),)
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
                for key in self._ordered_effect_keys(set(zone.effects))
                for effect in (self.effects[key],)
                for custom in (self.zone_custom_name(zone, key),)
            ),
            *(
                OfferedScene(
                    SceneKind.PALETTE,
                    palette.palette_id,
                    self._resolved_palette_label(zone, palette),
                    palette.name if palette.source is PaletteSource.CUSTOM else custom,
                )
                for palette in self.zone_palettes(zone)
                for custom in (self.zone_custom_name(zone, palette.palette_id),)
            ),
        ]
        return _unique_labels(scenes)

    @callback
    def available_scene_options(self) -> list[tuple[SceneKind, str, str]]:
        """
        Return the scenes of the library a zone can offer, as kind, key and label.

        Smart scenes in the order of `SMART_SCENE_KEYS`, then standard scenes in the order of the
        Hue app, then built-in Hue effects in `BUILTIN_EFFECT_KEYS` order and custom effects by
        name, then palettes by name; saved scenes belong to a zone and are left out.
        """
        smart_names = self.smart_scene_names()
        standard_names = self.standard_scene_names()
        effect_names = self.effect_names()
        palettes = sorted(
            self.palettes.values(), key=lambda palette: self.palette_name(palette).casefold()
        )
        return [
            *((SceneKind.SMART, key, name) for key, name in smart_names.items()),
            *((SceneKind.STANDARD, key, name) for key, name in standard_names.items()),
            *((SceneKind.EFFECT, key, effect_names[key]) for key in self._ordered_effect_keys()),
            *(
                (SceneKind.PALETTE, palette.palette_id, self.palette_name(palette))
                for palette in palettes
            ),
        ]

    @callback
    def is_library_key(self, key: str) -> bool:
        """Return whether `key` identifies a scene in the shared library."""
        return (
            key in SMART_SCENES
            or key in self.custom_smart_scenes
            or key in STANDARD_SCENES
            or key in self.effects
            or key in self.palettes
        )

    @callback
    def ordered_library_keys(self, chosen: Sequence[str]) -> list[str]:
        """Return valid library keys from `chosen`, deduplicated in the given order."""
        return [key for key in dict.fromkeys(chosen) if self.is_library_key(key)]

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
        chosen_set = set(chosen)
        custom_smart = _by_name(
            schedule for key, schedule in self.custom_smart_scenes.items() if key in chosen_set
        )
        zone.smart_scenes = [
            *(key for key in SMART_SCENE_KEYS if key in chosen_set),
            *(schedule.key for schedule in custom_smart),
        ]
        zone.standard_scenes = [key for key in STANDARD_SCENES if key in chosen_set]
        zone.effects = self._ordered_effect_keys(chosen_set)
        non_palette = {*zone.smart_scenes, *zone.standard_scenes, *zone.effects}
        zone.palettes = [
            key
            for key in dict.fromkeys(chosen)
            if self.is_library_key(key) and key not in non_palette
        ]
        zone.effect_settings = {
            effect_key: settings
            for effect_key, settings in zone.effect_settings.items()
            if effect_key in BUILTIN_EFFECT_SCENES and effect_key in zone.effects
        }
        zone.palette_settings = {
            palette_key: settings
            for palette_key, settings in zone.palette_settings.items()
            if (palette := self.palettes.get(palette_key)) is not None
            and palette.source is PaletteSource.BUILTIN
            and palette_key in zone.palettes
        }
        zone.standard_settings = {
            std_key: settings
            for std_key, settings in zone.standard_settings.items()
            if std_key in STANDARD_SCENES and std_key in zone.standard_scenes
        }
        zone.smart_scene_settings = {
            smart_key: settings
            for smart_key, settings in zone.smart_scene_settings.items()
            if smart_key in SMART_SCENES and smart_key in zone.smart_scenes
        }

    @callback
    def capture_lamp_states(self, zone: ZoneConfig) -> dict[str, LampState]:
        """
        Return the current state of a zone's lamps by IEEE, to save as a scene.

        Unavailable lamps are left out.

        :raises HomeAssistantError: The zone's group or light is unknown.
        """
        return {
            lamp.ieee: _lamp_state(lamp, state)
            for lamp in async_zone_lamps(self.hass, zone)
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
            statically; None follows the zone's preference. Ignored for other scene kinds.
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
            zone_id = self.lamp_scene_zone_id(zone_id, entity_id) or zone_id
        async with self._locks[zone_id]:
            if self.is_closed:
                return
            zone = self.zones[zone_id]
            if entity_id is not None:
                all_lamps = self.zone_lamps(zone)
                lamp = self._resolve_zone_lamp(all_lamps, entity_id)
                own = self._lamp_scenes.get(lamp.ieee)
                if own is None or not self.lamp_can_pause(lamp, own):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_own_scene"
                    )
                try:
                    await self._async_start(
                        zone,
                        all_lamps,
                        self.zone_palette(zone, self.palettes[own.key]),
                        speed=None,
                        brightness=None,
                        transition=None,
                        dynamic=playing,
                        context=context or Context(),
                        only=[lamp],
                        groupcast=False,
                    )
                except TransportError as err:
                    raise send_failed(err) from err
                own.paused = not playing
                self._schedule_save()
                self.bump_subscribe_cache()
                async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)
                return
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
            all_lamps = async_zone_lamps(self.hass, zone)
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
            kind = self.resolve_scene_kind(zone, key)
            # a saved scene without the lamp, or a 24hr scene without a current slot, sends nothing
            if (
                kind is SceneKind.SAVED
                and not any(
                    scene.key == key and lamp.ieee in scene.lamps for scene in zone.captured_scenes
                )
            ) or (kind is SceneKind.SMART and self.smart_scene_current_slot(zone, key)[0] is None):
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="nothing_for_light",
                    translation_placeholders={"scene": self.scene_label(zone, key) or key},
                )
            context = context or Context()
            overlapping = [
                other.zone_id
                for other in self.zones.values()
                if other is not zone and lamp.ieee in self._zone_ieees(other)
            ]
            self._starting.add(zone_id)
            self._tracker.begin_activation(zone_id, context.id, nested=overlapping)
            try:
                self._fade_poller.stop_lamps((lamp.ieee,))
                if lamp.ieee in self._active_effect_lamps:
                    await self._engine.async_stop_effect(zone_id, [lamp])
                    self._active_effect_lamps.pop(lamp.ieee, None)
                try:
                    await self._async_send_lamp_scene(zone, lamp, all_lamps, key, context)
                except TransportError as err:
                    raise send_failed(err) from err
                if self._closed:
                    return
                for cleared_id in (zone_id, *overlapping):
                    self.async_clear_zone(cleared_id, context)
                self._lamp_scenes[lamp.ieee] = LampScene(zone_id, key)
                self._smart_scenes.stop_lamp(lamp.ieee)
                if kind is SceneKind.SMART:
                    self._smart_scenes.start_lamp(zone, key, lamp.ieee)
                self._schedule_save()
                self.bump_subscribe_cache()
                async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)
            finally:
                self._starting.discard(zone_id)
                unmarked = self._tracker.end_activation(zone_id, context.id)
                for zid in unmarked:
                    self._tracker.check_zone_off(zid)

    async def _async_send_lamp_scene(
        self,
        zone: ZoneConfig,
        lamp: Lamp,
        all_lamps: list[Lamp],
        key: str,
        context: Context,
    ) -> None:
        """
        Send a scene to one lamp by unicast, leaving its siblings alone.

        :raises TransportError: The command could not be sent.
        """
        kind = self.resolve_scene_kind(zone, key)
        if kind in (SceneKind.STANDARD, SceneKind.SAVED):
            recall = self._static_contents(zone, [lamp], key)
            if recall is not None and recall[1]:
                scene_id, ((_, content),) = recall
                await self._engine.async_recall_single_lamp(
                    zone,
                    scene_id,
                    lamp,
                    content,
                    partial(self._async_set_lamp, context=context),
                )
        elif kind is SceneKind.EFFECT:
            await self._async_start_effect(
                zone,
                [lamp],
                self.zone_effect(zone, self.effects[key]),
                speed=None,
                brightness=None,
                transition=None,
                color_preset=None,
                context=context,
                groupcast=False,
            )
        elif kind is SceneKind.PALETTE:
            palette = self.zone_palette(zone, self.palettes[key])
            if lamp.kind is LampKind.DYNAMIC:
                await self._async_start(
                    zone,
                    all_lamps,
                    palette,
                    speed=None,
                    brightness=None,
                    transition=None,
                    dynamic=len(palette.colors) >= _MIN_ANIMATED_COLORS,
                    context=context,
                    only=[lamp],
                    groupcast=False,
                )
            else:
                target = assign_targets(all_lamps, zone.clusters, palette)[lamp.ieee]
                await self._async_turn_on(lamp, target, None, None, context)
        elif kind is SceneKind.SMART:
            # the lamp shows the smart scene's current slot
            slot_key, _ = self.smart_scene_current_slot(zone, key)
            if slot_key is not None:
                await self.async_catchup_lamp_locked(
                    zone, slot_key, lamp, all_lamps, context=context
                )

    @callback
    def _drop_stale_lamp_scenes(self) -> None:
        """Forget the Own Scenes whose scene their room no longer offers."""
        self._clear_lamp_scenes(
            [
                ieee
                for ieee, own in self._lamp_scenes.items()
                if all(
                    scene.key != own.key
                    for scene in self.zone_ordered_scenes(self.zones[own.zone_id])
                )
            ]
        )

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
        popped = []
        for ieee in ieees:
            popped.append(self._lamp_scenes.pop(ieee, None))
            self._smart_scenes.stop_lamp(ieee)
        if any(popped):
            self._schedule_save()
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_PLAYBACK_UPDATED)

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
        for zone_id, record in list(self._zone_records.items()):
            if record.active_key is not None:
                self._restore_tracking(self.zones[zone_id], record)
        self._sync_smart_timers()
        if self._unsub_entity_registry is None:
            self._unsub_entity_registry = self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._handle_entity_registry_updated
            )
        if self._unsub_device_registry is None:
            self._unsub_device_registry = self.hass.bus.async_listen(
                dr.EVENT_DEVICE_REGISTRY_UPDATED, self._handle_device_registry_updated
            )
        self._start_routine_listeners()
        self._remove_dropped_zone_scenes()

    @callback
    def _start_routine_listeners(self) -> None:
        """Refresh the dashboard when automations/scripts reload or Home Assistant starts."""
        if self._unsub_automation_reloaded is None:
            self._unsub_automation_reloaded = self.hass.bus.async_listen(
                EVENT_AUTOMATION_RELOADED, self._handle_automations_changed
            )
        if self._unsub_script_states is None:
            self._unsub_script_states = async_track_state_change_filtered(
                self.hass,
                TrackStates(all_states=False, entities=set(), domains={"script"}),
                self._handle_script_state_changed,
            ).async_remove
        if self.hass.state is not CoreState.running and self._unsub_ha_started is None:
            self._unsub_ha_started = self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._handle_ha_started
            )

    @callback
    def async_stop_tracking(self) -> None:
        """Stop watching the zones and cancel all smart scene timers."""
        self._tracker.async_stop()
        self._fade_poller.async_stop()
        self._smart_scenes.async_stop()
        if self._unsub_entity_registry is not None:
            self._unsub_entity_registry()
            self._unsub_entity_registry = None
        if self._unsub_device_registry is not None:
            self._unsub_device_registry()
            self._unsub_device_registry = None
        if self._unsub_automation_reloaded is not None:
            self._unsub_automation_reloaded()
            self._unsub_automation_reloaded = None
        if self._unsub_script_states is not None:
            self._unsub_script_states()
            self._unsub_script_states = None
        if self._unsub_ha_started is not None:
            self._unsub_ha_started()
            self._unsub_ha_started = None
        self._scene_images_rescan = False
        if self._scene_images_task is not None and not self._scene_images_task.done():
            self._scene_images_task.cancel()
        self._scene_images_task = None

    @callback
    def _handle_automations_changed(self, _event: Event) -> None:
        """Tell the dashboard that the automations changed."""
        self.bump_subscribe_cache()
        async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def _handle_script_state_changed(self, event: Event[EventStateChangedData]) -> None:
        """Refresh the dashboard on script reload/add/remove or restored transitions."""
        if self.hass.state is not CoreState.running or self.automations_label is None:
            return
        old_state = event.data["old_state"]
        new_state = event.data["new_state"]
        if (
            old_state is None
            or new_state is None
            or bool(old_state.attributes.get(ATTR_RESTORED))
            != bool(new_state.attributes.get(ATTR_RESTORED))
        ):
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def _handle_ha_started(self, event: Event) -> None:
        """Tell the dashboard once Home Assistant finishes starting."""
        self._unsub_ha_started = None
        self._handle_automations_changed(event)

    @callback
    def _handle_device_registry_updated(
        self, event: Event[dr.EventDeviceRegistryUpdatedData]
    ) -> None:
        """Refresh the dashboard when a light, automation, or script device changes area."""
        if self.hass.state is not CoreState.running:
            return
        data = event.data
        if data["action"] != "update" or "area_id" not in data["changes"]:
            return
        entities = er.async_get(self.hass)
        if any(
            entry.domain in ("light", "automation", "script")
            for entry in er.async_entries_for_device(
                entities, data["device_id"], include_disabled_entities=True
            )
        ):
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def _handle_entity_registry_updated(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        """Refresh the dashboard when registry updates affect routines or stored orders."""
        data = event.data
        synced = self._sync_entity_orders_from_registry(data)
        changed = (
            self.hass.state is CoreState.running and _affects_routines(self.hass, data)
        ) or synced
        if changed:
            self.bump_subscribe_cache()
            async_dispatcher_send(self.hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def _sync_entity_orders_from_registry(self, data: er.EventEntityRegistryUpdatedData) -> bool:
        """Keep stored entity orders aligned with entity registry renames and removals."""
        if not (
            self._automation_order or self._zone_accessory_orders or self._zone_automation_orders
        ):
            return False
        changed = False
        if (
            updated := _sync_entity_order_list(self._automation_order, data, is_routine_entity_id)
        ) is not None:
            self._automation_order = updated
            changed = True
        for orders, validator in (
            (self._zone_accessory_orders, is_accessory_entity_id),
            (self._zone_automation_orders, is_routine_entity_id),
        ):
            for zone_id, order in list(orders.items()):
                if (updated := _sync_entity_order_list(order, data, validator)) is None:
                    continue
                if updated:
                    orders[zone_id] = updated
                else:
                    orders.pop(zone_id, None)
                changed = True
        if changed:
            self._schedule_save()
        return changed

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
        self._preview_snapshots.clear()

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

    async def async_remove_scenes(self, zone: ZoneConfig, scene_ids: Iterable[int]) -> None:
        """
        Remove standard or saved scenes of a zone from its lamps.

        A lamp that does not answer is logged and may keep a scene.

        :raises HomeAssistantError: The zone's group or light is unknown.
        """
        await self._engine.async_remove(zone, scene_ids, async_zone_lamps(self.hass, zone))

    async def async_remove_scenes_best_effort(
        self, zone: ZoneConfig, scene_ids: Iterable[int]
    ) -> None:
        """Remove standard or saved scenes from a zone's lamps, forgetting them on lookup errors."""
        ids = set(scene_ids)
        if not ids:
            return
        try:
            await self.async_remove_scenes(zone, ids)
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
        if (zone_id := self._active_effect_lamps.pop(ieee, None)) is not None:
            self._schedule_save()
            if (
                (rec := self._zone_records.get(zone_id)) is not None
                and _is_effect_record(rec, self.effects)
                and zone_id not in self._active_effect_lamps.values()
            ):
                self.async_clear_zone(zone_id)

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
        data: dict[str, Any] = {
            ATTR_ENTITY_ID: lamp.entity_id,
            ATTR_BRIGHTNESS: _ha_brightness(level),
            ATTR_TRANSITION: SCENE_TRANSITION / 10 if transition is None else transition,
        }
        if lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
            data[ATTR_XY_COLOR] = target.xy
        elif lamp.kind is LampKind.COLOR_TEMP:
            mireds = (
                _clamp_lamp_mireds(lamp, target.mirek)
                if target.mirek
                else nearest_planckian_mireds(target.xy, lamp.min_mireds, lamp.max_mireds)
            )
            data[ATTR_COLOR_TEMP_KELVIN] = color_temperature_mired_to_kelvin(mireds)
        await self.hass.services.async_call(
            LIGHT_DOMAIN, SERVICE_TURN_ON, data, blocking=True, context=context
        )

    async def async_save(self) -> None:
        """Save the library, the scene cache and the zone records now."""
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
        """Save the library, the scene cache and the zone records soon, unless closed."""
        if not self._closed:
            self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    @callback
    def _data_to_save(self) -> dict[str, Any]:
        """Return the custom palettes, the scene cache and the zone records to store."""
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
        if self._lamp_scenes:
            data[STORE_KEY_LAMP_SCENES] = {
                ieee: own.to_dict() for ieee, own in self._lamp_scenes.items()
            }
        if (dashboard_data := self._serialize_dashboard_data()) is not None:
            data[STORE_KEY_DASHBOARD] = dashboard_data
        return data

    @callback
    def _serialize_dashboard_data(self) -> dict[str, Any] | None:
        """Return dashboard persistence payload, or None when everything is default."""
        if not (
            self._dashboard_added
            or self._dashboard_layouts
            or self._room_order
            or self._automation_order
            or self._zone_accessory_orders
            or self._zone_automation_orders
        ):
            return None
        dashboard_data: dict[str, Any] = {
            "added": self._dashboard_added,
            "layouts": {
                zone_id: {key: list(values) for key, values in layout.items()}
                for zone_id, layout in self._dashboard_layouts.items()
            },
        }
        if self._room_order:
            dashboard_data["room_order"] = list(self._room_order)
        if self._automation_order:
            dashboard_data["automation_order"] = list(self._automation_order)
        if self._zone_accessory_orders:
            dashboard_data["zone_accessory_orders"] = {
                z: list(ids) for z, ids in self._zone_accessory_orders.items()
            }
        if self._zone_automation_orders:
            dashboard_data["zone_automation_orders"] = {
                z: list(ids) for z, ids in self._zone_automation_orders.items()
            }
        return dashboard_data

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
        source: ActivationSource = ActivationSource.USER,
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
            statically; None follows the zone's preference. Ignored for other scene kinds.
        :param color_preset: 1-based colour preset index for a Hue effect.
        :param source: What started the scene.
        :param owner_key: Key of the scene that owns the start, like a smart scene starting
            one of its scenes; the zone shows the owner. Must be passed together with
            `owner_kind`, or both omitted for the started scene itself.
        :param owner_kind: Kind of the owning scene.
        :param emit_activated: Whether to send `SIGNAL_ZONE_ACTIVATED`.
        :param lamps: Pre-resolved available lamps of the zone; resolved from ZHA if omitted.
        :param only: When set for a standard, saved or palette scene, send only to these lamps;
            the outcome and the zone's tracking still cover all `lamps`.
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
            # fail before the zone is touched, like an unknown palette did
            raise KeyError(key)
        self._preview_snapshots.pop(zone_id, None)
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
        zone_lamps = async_zone_lamps(self.hass, zone) if lamps is None else lamps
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
            source=source,
            owner_key=key if owner_key is None else owner_key,
            owner_kind=kind if owner_kind is None else owner_kind,
            emit_activated=emit_activated,
            dynamic=run_dynamic,
            color_preset=color_preset,
            verify_owner=owner_key is None or self.resolve_scene_kind(zone, owner_key) is not None,
        )
        # validate and remap the effect preset before stopping any running effects
        activation = self._validate_activation(activation)
        outcome: ActivationOutcome | None = None
        self._starting.add(zone_id)
        try:
            try:
                await self._before_dispatch(activation, only)
                outcome = await self._dispatch_activation(
                    activation, only=only, groupcast=groupcast
                )
            except TransportError as err:
                raise send_failed(err) from err
            self._after_dispatch(activation, outcome, only)
            if activation.emit_activated:
                await self._async_switch_on_plugs(zone, activation.context)
        finally:
            self._starting.discard(zone_id)
            self._finish_dispatch(activation, outcome)
        return outcome

    async def _async_switch_on_plugs(self, zone: ZoneConfig, context: Context) -> None:
        """Switch on the zone's plugs that are not on."""
        try:
            plugs = [
                entity_id
                for entity_id in self.zone_plugs(zone)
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
        self._schedule_save()

    @callback
    def _after_dispatch(
        self,
        activation: Activation,
        outcome: ActivationOutcome,
        only: Sequence[Lamp] | None = None,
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
        # rooms inside the zone show the scene too: Z's command already changed their lamps
        nested = self._nested_zones(
            zone_id, lamps, activation.owner_key, activation.key, partial=only is not None
        )
        keep = [zone_id, *(nested_zone.zone_id for nested_zone, _ in nested)]
        self._tracker.record_activation(
            zone_id,
            activation.owner_key,
            lamps,
            outcome,
            transition=activation.transition,
            context=activation.context,
            allow_animating_color_temp=activation.kind is SceneKind.EFFECT,
            keep=keep,
        )
        for nested_zone, nested_lamps in nested:
            self._mirror_start(nested_zone, nested_lamps, activation, outcome, keep)
        sent_lamps = (
            activation.lamps
            if only is None
            else [lamp for lamp in activation.lamps if lamp in only]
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
        # lamps the start skipped (switched off by hand) keep their Own Scene
        self._clear_lamp_scenes(lamp.ieee for lamp in lamps if only is None or lamp in only)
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

    @callback
    def _tracked_lamps(self, zone: ZoneConfig, fallback: list[Lamp]) -> list[Lamp]:
        """Return a zone's lamps, unavailable ones included, or `fallback` when ZHA can't tell."""
        try:
            return async_zone_lamps(self.hass, zone, include_unavailable=True)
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
                other_lamps = async_zone_lamps(self.hass, other, include_unavailable=True)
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
            activation.owner_key,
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
            for affected_zone_id in affected:
                if outcome is not None and affected_zone_id == activation.zone.zone_id:
                    continue
                if (
                    (rec := self._zone_records.get(affected_zone_id)) is not None
                    and _is_effect_record(rec, self.effects)
                    and affected_zone_id not in self._active_effect_lamps.values()
                ):
                    self.async_clear_zone(affected_zone_id, activation.context)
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
            lamps = async_zone_lamps(self.hass, zone, include_unavailable=True)
        except HomeAssistantError as err:
            _LOGGER.debug("Not watching zone %s: %s", zone.zone_id, err)
            return
        expected = expected_lamps(lamps, self._restored_outcome(zone, lamps, record))
        if zone_is_definitely_off(self.hass, expected.on_entities):
            self.async_clear_zone(zone.zone_id)
            return
        self._tracker.restore_zone(
            zone.zone_id,
            record.active_key,
            lamps,
            expected,
            allow_animating_color_temp=_is_effect_record(record, self.effects),
        )

    @callback
    def _restored_outcome(
        self, zone: ZoneConfig, lamps: list[Lamp], record: ZoneStateRecord
    ) -> ActivationOutcome:
        """Return what the active scene of a zone set its lamps to, from its definition."""
        key, kind = record.active_key, record.active_kind
        is_smart = kind is SceneKind.SMART
        if is_smart and record.smart_slot_scene is not None:
            key = record.smart_slot_scene
            kind = self.resolve_scene_kind(zone, key)
        if key is None:
            return ActivationOutcome()
        if kind in (SceneKind.STANDARD, SceneKind.SAVED) and (
            recall := self._static_contents(zone, lamps, key)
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
                    for lamp in lamps
                },
                animating=frozenset(
                    lamp.entity_id for lamp in lamps if _runs_native_effect(lamp, effect.base)
                ),
            )
        if kind is SceneKind.PALETTE and (raw_palette := self.palettes.get(key)) is not None:
            palette = self.zone_palette(zone, raw_palette)
            # dynamic lamps animate unless the start found none that could; smart scenes recall
            # palette slots statically unless a record explicitly states dynamic=True
            animate = len(palette.colors) >= _MIN_ANIMATED_COLORS and (
                record.dynamic is True if is_smart else record.dynamic is not False
            )
            return ActivationOutcome(
                targets=assign_targets(lamps, zone.clusters, palette),
                animating=frozenset(
                    lamp.entity_id for lamp in lamps if animate and lamp.kind is LampKind.DYNAMIC
                ),
            )
        return ActivationOutcome()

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
        return ActivationOutcome(
            static_contents={
                lamp.ieee: content for lamp, content in contents if lamp.ieee not in failed_ieees
            },
            failed=frozenset(lamp.entity_id for lamp in failed),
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
        gradient_lamps: set[str] = set()
        failed: list[Lamp] = []
        if dynamic_lamps:
            gradient_lamps = await self._engine.async_gradient_lamps(dynamic_lamps)
            contents = [
                (lamp, _scene_content(targets[lamp.ieee], lamp.ieee in gradient_lamps))
                for lamp in dynamic_lamps
            ]
            dyn_brightness = _dynamic_start_brightness(
                dynamic_lamps, targets, brightness, brightness_scale
            )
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
        # lamps that could not store the scene still get their start colour, gradient lamps
        # the first point of their gradient
        for lamp in failed:
            if lamp.ieee in gradient_lamps:
                target = targets[lamp.ieee]
                targets[lamp.ieee] = replace(target, xy=target.gradient.points[0])
        static = [lamp for lamp in send if lamp.kind is not LampKind.DYNAMIC] + failed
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
        for lamp, result in zip(static, results, strict=True):
            if isinstance(result, Exception):
                _LOGGER.warning("Could not set %s to its start state: %s", lamp.entity_id, result)
        return ActivationOutcome(
            targets=targets,
            animating=(
                frozenset(lamp.entity_id for lamp in dynamic_lamps if lamp not in failed)
                if dynamic
                else frozenset()
            ),
            failed=frozenset(lamp.entity_id for lamp in failed),
        )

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
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Start a native Hue effect on the lamps of a zone.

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
        effect_lamps = [lamp for lamp in lamps if _runs_native_effect(lamp, effect.base)]
        fallback_lamps = [lamp for lamp in lamps if not _runs_native_effect(lamp, effect.base)]
        failed: list[Lamp] = []
        failed_ieees: set[str] = set()
        if effect_lamps:
            payloads = [
                (
                    lamp,
                    _effect_payload_for_lamp(
                        lamp,
                        base_effect,
                        chip,
                        level=level,
                        transition=transition_tenths,
                        speed=effective_speed,
                    ),
                )
                for lamp in effect_lamps
            ]
            assume_levels = {lamp.ieee: level for lamp in effect_lamps}
            assume_colors = {lamp.ieee: _effect_color_for_lamp(lamp, chip) for lamp in effect_lamps}
            failed = await self._engine.async_start_effect(
                zone,
                payloads,
                assume_levels,
                assume_colors=assume_colors,
                # Do not groupcast if a skipped Hue effects lamp (e.g. CT-only) shares the group.
                groupcast=groupcast and not any(lamp.hue_effects for lamp in fallback_lamps),
            )
            failed_ieees = {lamp.ieee for lamp in failed}
            for lamp in effect_lamps:
                if lamp.ieee not in failed_ieees:
                    self._active_effect_lamps[lamp.ieee] = zone.zone_id
            self._schedule_save()
        results = await asyncio.gather(
            *(
                self._async_turn_on_effect_fallback(lamp, chip, level, transition, context)
                for lamp in fallback_lamps
            ),
            return_exceptions=True,
        )
        for lamp, result in zip(fallback_lamps, results, strict=True):
            if isinstance(result, Exception):
                _LOGGER.warning("Could not set %s for effect: %s", lamp.entity_id, result)
        return ActivationOutcome(
            static_contents={
                lamp.ieee: StaticSceneContent(
                    MAX_LEVEL if lamp.kind is LampKind.ON_OFF else level,
                    chip.mireds,
                    xy=chip.xy,
                )
                for lamp in (*effect_lamps, *fallback_lamps)
                if lamp.ieee not in failed_ieees
            },
            animating=frozenset(
                lamp.entity_id for lamp in effect_lamps if lamp.ieee not in failed_ieees
            ),
            failed=frozenset(lamp.entity_id for lamp in failed),
        )

    async def _async_turn_on_effect_fallback(
        self,
        lamp: Lamp,
        chip: EffectColorChip,
        level: int,
        transition: float | None,
        context: Context | None,
    ) -> None:
        """Set a lamp without the Hue effects cluster to a static approximation of the chip."""
        data: dict[str, Any] = {ATTR_ENTITY_ID: lamp.entity_id}
        if lamp.kind is not LampKind.ON_OFF:
            data[ATTR_BRIGHTNESS] = _ha_brightness(level)
            if lamp.kind is LampKind.COLOR:
                if chip.xy is not None:
                    data[ATTR_XY_COLOR] = chip.xy
                elif chip.mireds is not None:
                    if lamp.max_mireds is None:
                        data[ATTR_XY_COLOR] = planckian_xy(chip.mireds)
                    else:
                        data[ATTR_COLOR_TEMP_KELVIN] = color_temperature_mired_to_kelvin(
                            _clamp_lamp_mireds(lamp, chip.mireds)
                        )
            elif lamp.kind is LampKind.COLOR_TEMP:
                # the nearest white to a colour, as for a standard scene and as the tracker expects
                mireds = (
                    _clamp_lamp_mireds(lamp, chip.mireds)
                    if chip.xy is None and chip.mireds is not None
                    else nearest_planckian_mireds(chip.xy, lamp.min_mireds, lamp.max_mireds)
                    if chip.xy is not None
                    else None
                )
                if mireds is not None:
                    data[ATTR_COLOR_TEMP_KELVIN] = color_temperature_mired_to_kelvin(mireds)
            if transition is not None:
                data[ATTR_TRANSITION] = transition
        await self.hass.services.async_call(
            LIGHT_DOMAIN, SERVICE_TURN_ON, data, blocking=True, context=context
        )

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
        if not content.on:
            service = SERVICE_TURN_OFF
        elif lamp.kind is LampKind.ON_OFF:
            if content.level < MAX_LEVEL:
                service = SERVICE_TURN_OFF
        else:
            data[ATTR_BRIGHTNESS] = _ha_brightness(content.level)
            data[ATTR_TRANSITION] = transition / 10
            if content.xy is not None:
                if lamp.kind is LampKind.COLOR_TEMP:
                    mireds = nearest_planckian_mireds(content.xy, lamp.min_mireds, lamp.max_mireds)
                    data[ATTR_COLOR_TEMP_KELVIN] = color_temperature_mired_to_kelvin(mireds)
                else:
                    data[ATTR_XY_COLOR] = content.xy
            elif content.mireds is not None:
                if lamp.max_mireds is None and lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
                    data[ATTR_XY_COLOR] = planckian_xy(content.mireds)
                else:
                    data[ATTR_COLOR_TEMP_KELVIN] = color_temperature_mired_to_kelvin(
                        _clamp_lamp_mireds(lamp, content.mireds)
                    )
        try:
            await self.hass.services.async_call(
                LIGHT_DOMAIN, service, data, blocking=True, context=context
            )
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
                    (lamp, _captured_content(captured.lamps[lamp.ieee]))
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
            mireds = _clamp_lamp_mireds(lamp, mireds)
        return StaticSceneContent(level, mireds)


def _by_name[T: (EffectScene, SmartSceneSchedule)](items: Iterable[T]) -> list[T]:
    """Return `items` sorted by name, ignoring case."""
    return sorted(items, key=lambda item: item.name.casefold())


def _match_scene_label(pairs: Iterable[tuple[str, str]], raw: str, raw_folded: str) -> str | None:
    """Return the key matching `raw` exactly, or the first case-insensitive match."""
    folded_match: str | None = None
    for key, label in pairs:
        if label == raw:
            return key
        if folded_match is None and label.casefold() == raw_folded:
            folded_match = key
    return folded_match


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


def _captured_content(state: LampState) -> StaticSceneContent:
    """Return what a lamp stores for its state in a saved scene."""
    # an on/off light has no level, the full level switches it on
    level = MAX_LEVEL if state.level is None else state.level
    return StaticSceneContent(level, state.mireds, xy=state.xy, on=state.on)


def _is_effect_record(record: ZoneStateRecord, effects: Mapping[str, EffectScene]) -> bool:
    """Return whether a zone record currently tracks a native Hue effect."""
    return record.active_kind is SceneKind.EFFECT or (
        record.active_kind is SceneKind.SMART
        and record.smart_slot_scene is not None
        and record.smart_slot_scene in effects
    )


def _clamp_lamp_mireds(lamp: Lamp, mireds: int) -> int:
    """Return `mireds` clamped to `lamp`'s reported colour temperature bounds."""
    if lamp.max_mireds is not None:
        mireds = min(mireds, lamp.max_mireds)
    if lamp.min_mireds is not None:
        mireds = max(mireds, lamp.min_mireds)
    return mireds


def _runs_native_effect(lamp: Lamp, base: str) -> bool:
    """Return whether `lamp` runs Hue effect `base` natively over cluster `0xFC03`."""
    return lamp.hue_effects and (lamp.kind is LampKind.DYNAMIC or base in CT_SUPPORTED_EFFECTS)


def _effect_color_for_lamp(
    lamp: Lamp, chip: EffectColorChip
) -> tuple[tuple[float, float] | None, int | None]:
    """Return the `(xy, mireds)` pair suited to one lamp for an effect chip."""
    if lamp.kind is LampKind.DYNAMIC:
        if chip.xy is None and chip.mireds is not None and lamp.max_mireds is None:
            return planckian_xy(chip.mireds), None
        xy = chip.xy
        mireds = _clamp_lamp_mireds(lamp, chip.mireds) if chip.mireds is not None else None
        return xy, mireds
    if lamp.kind is LampKind.COLOR_TEMP:
        return (
            (None, _clamp_lamp_mireds(lamp, chip.mireds))
            if chip.mireds is not None
            else (None, None)
        )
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


def _parse_stored_palettes(raw: object) -> dict[str, Palette]:
    """Defensively parse stored palettes, skipping and logging malformed entries."""
    if not isinstance(raw, list):
        return {}
    palettes: dict[str, Palette] = {}
    for item in raw:
        if not isinstance(item, dict):
            _LOGGER.warning("Skipping malformed stored palette entry: %r", item)
            continue
        try:
            palette = Palette.from_dict(item)
        except (KeyError, TypeError, ValueError) as err:
            _LOGGER.warning("Skipping malformed stored palette entry: %s", err)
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


def _parse_custom_effects(raw: object) -> dict[str, EffectScene]:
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


def _parse_custom_smart_scenes(raw: object) -> dict[str, SmartSceneSchedule]:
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


def _room_entities(zones: Mapping[str, ZoneConfig]) -> dict[str, str]:
    """Return the light entity of each zone, by zone id."""
    return {zone_id: zone.entity_id for zone_id, zone in zones.items()}


def zone_stored_scene_ids(
    zone: ZoneConfig,
    custom_smart_scenes: Mapping[str, SmartSceneSchedule] | None = None,
) -> set[int]:
    """Return the ZCL scene ids of the standard and saved scenes a zone stores in its lamps."""
    custom = custom_smart_scenes or {}
    smart_standard_ids: set[int] = set()
    for smart_key in zone.smart_scenes:
        override = zone.smart_scene_settings.get(smart_key)
        schedule = custom.get(smart_key, SMART_SCENES.get(smart_key))
        slots = (
            override.slots
            if override is not None and override.slots is not None
            else (schedule.slots if schedule is not None else ())
        )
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


def _sync_entity_order_list(
    order: list[str],
    data: er.EventEntityRegistryUpdatedData,
    is_valid: Callable[[object], bool],
) -> list[str] | None:
    """Return an updated entity id order for a remove or same-domain rename, else None."""
    action = data["action"]
    entity_id = data["entity_id"]
    if action == "remove":
        return [eid for eid in order if eid != entity_id] if entity_id in order else None
    old_entity_id = data.get("old_entity_id")
    if (
        action != "update"
        or not isinstance(old_entity_id, str)
        or old_entity_id == entity_id
        or old_entity_id not in order
        or old_entity_id.partition(".")[0] != entity_id.partition(".")[0]
        or not is_valid(entity_id)
    ):
        return None
    return list(dict.fromkeys(entity_id if eid == old_entity_id else eid for eid in order))


def _affects_routines(hass: HomeAssistant, data: er.EventEntityRegistryUpdatedData) -> bool:
    """Return whether an entity registry event can affect the routines shown in the dashboard."""
    action = data["action"]
    if action not in ("create", "remove", "update"):
        return False
    if data["action"] == "update" and set(data["changes"]) <= {"capabilities"}:
        return False  # the select's option list follows the library, which pushes on its own
    entity_id = data["entity_id"]
    old_entity_id = data.get("old_entity_id")
    is_routine = entity_id.startswith(("automation.", "script.")) or (
        isinstance(old_entity_id, str) and old_entity_id.startswith(("automation.", "script."))
    )
    is_light_area = (
        data["action"] == "update"
        and entity_id.startswith("light.")
        and bool(set(data["changes"]) & {"area_id", "device_id", "entity_id"})
    )
    if is_routine or is_light_area:
        return True
    if entity_id.startswith("select.") or (
        isinstance(old_entity_id, str) and old_entity_id.startswith("select.")
    ):
        if action == "remove":
            return True
        entry = er.async_get(hass).async_get(entity_id)
        return entry is not None and entry.platform == DOMAIN
    return False


def _unique_labels(scenes: list[OfferedScene]) -> list[OfferedScene]:
    """
    Return the scenes with labels that are unique ignoring case, keeping their order.

    A label shared by several scenes gets the kind of each appended, and a number when that
    still clashes; other labels stay as they are.
    """
    counts = Counter(scene.label.casefold() for scene in scenes)
    # labels that stay as they are, so an appended kind cannot take one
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
