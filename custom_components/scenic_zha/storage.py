"""Persistent `.storage/scenic_zha` ownership and zone record state."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORAGE_MINOR_VERSION, STORAGE_VERSION
from .dashboard_state import DashboardState
from .engine import SceneCache
from .models import (
    BuiltinSceneOverrides,
    EffectScene,
    LampScene,
    Palette,
    PaletteSource,
    SmartSceneSchedule,
    ZoneStateRecord,
)

SAVE_DELAY: Final = 5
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


class ScenicStore:
    """Owns Home Assistant storage persistence, serialization, and zone state records."""

    def __init__(
        self,
        store: Store[dict[str, Any]],
        zone_records: dict[str, ZoneStateRecord],
        *,
        is_closed: Callable[[], bool],
    ) -> None:
        """
        Initialize the store wrapper.

        :param store: Home Assistant storage handle for `.storage/scenic_zha`.
        :param zone_records: Mutable map of persisted zone state records by zone id.
        :param is_closed: Predicate returning True once shutdown finished and saves must stop.
        """
        self._store = store
        self.zone_records = zone_records
        self._is_closed = is_closed
        self._palettes: Mapping[str, Palette] | None = None
        self._custom_smart_scenes: Mapping[str, SmartSceneSchedule] | None = None
        self._effects: Mapping[str, EffectScene] | None = None
        self._cache: SceneCache | None = None
        self._active_effect_lamps: Mapping[str, str] | None = None
        self._active_effect_bases: Mapping[str, str] | None = None
        self._lamp_scenes: Mapping[str, LampScene] | None = None
        self._dashboard: DashboardState | None = None
        self._global_overrides: BuiltinSceneOverrides | None = None

    @classmethod
    def create_store(cls, hass: HomeAssistant) -> Store[dict[str, Any]]:
        """Create the Home Assistant `Store` handle for `.storage/scenic_zha`."""
        return Store[dict[str, Any]](
            hass, STORAGE_VERSION, DOMAIN, minor_version=STORAGE_MINOR_VERSION
        )

    def attach(
        self,
        *,
        palettes: Mapping[str, Palette],
        custom_smart_scenes: Mapping[str, SmartSceneSchedule],
        effects: Mapping[str, EffectScene],
        cache: SceneCache,
        active_effect_lamps: Mapping[str, str],
        active_effect_bases: Mapping[str, str],
        lamp_scenes: Mapping[str, LampScene],
        dashboard: DashboardState,
        global_overrides: BuiltinSceneOverrides,
    ) -> None:
        """Bind live runtime state sources serialized into `.storage/scenic_zha`."""
        self._palettes = palettes
        self._custom_smart_scenes = custom_smart_scenes
        self._effects = effects
        self._cache = cache
        self._active_effect_lamps = active_effect_lamps
        self._active_effect_bases = active_effect_bases
        self._lamp_scenes = lamp_scenes
        self._dashboard = dashboard
        self._global_overrides = global_overrides

    @callback
    def record(self, zone_id: str) -> ZoneStateRecord:
        """
        Return what a zone shows without keeping a default.

        Callers must not mutate the returned record.
        """
        if (record := self.zone_records.get(zone_id)) is not None:
            return record
        return ZoneStateRecord()

    @callback
    def ensure_record(self, zone_id: str) -> ZoneStateRecord:
        """Return the live record of a zone, creating one if missing."""
        return self.zone_records.setdefault(zone_id, ZoneStateRecord())

    async def async_save(self) -> None:
        """Save the custom library, scene cache, zone records, overrides and dashboard state now."""
        await self._store.async_save(self.data_to_save())

    @callback
    def schedule_save(self) -> None:
        """Save state after `SAVE_DELAY`, unless closed."""
        if not self._is_closed():
            self._store.async_delay_save(self.data_to_save, SAVE_DELAY)

    @callback
    def data_to_save(self) -> dict[str, Any]:
        """Return the custom library, scene cache, zone records, overrides and dashboard state."""
        if (
            self._palettes is None
            or self._custom_smart_scenes is None
            or self._effects is None
            or self._cache is None
            or self._active_effect_lamps is None
            or self._active_effect_bases is None
            or self._lamp_scenes is None
            or self._dashboard is None
            or self._global_overrides is None
        ):
            raise RuntimeError("ScenicStore.attach() must be called before saving")
        data: dict[str, Any] = {
            "palettes": [
                palette.to_dict()
                for palette in self._palettes.values()
                if palette.source is PaletteSource.CUSTOM
            ],
            **self._cache.as_dict(),
        }
        if self._custom_smart_scenes:
            data[STORE_KEY_CUSTOM_SMART_SCENES] = [
                schedule.to_dict() for schedule in self._custom_smart_scenes.values()
            ]
        if custom_effects := [
            effect.to_dict()
            for effect in self._effects.values()
            if effect.source is PaletteSource.CUSTOM
        ]:
            data[STORE_KEY_CUSTOM_EFFECTS] = custom_effects
        # zones that show nothing known store nothing
        if saved_zones := {
            zone_id: record.to_dict()
            for zone_id, record in self.zone_records.items()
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
