"""Hub-level enum sensors listing Scenic-ZHA names for routine and remote blueprints."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ScenicZhaConfigEntry
from .const import DOMAIN, SIGNAL_HEALTH_UPDATED, SIGNAL_LIBRARY_UPDATED, SIGNAL_PLAYBACK_UPDATED
from .issues import degraded_compat_seams
from .manager import ScenicZhaManager
from .models import DEFAULT_ZONE_SCENES

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ScenicZhaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Scenic-ZHA hub catalog, full library, and health sensors."""
    manager = entry.runtime_data
    async_add_entities(
        [
            ScenicZhaCatalogSensor(manager),
            ScenicZhaLibrarySensor(manager),
            ScenicZhaHealthSensor(manager),
        ]
    )


class _ScenicZhaOptionSensor(SensorEntity):
    """Shared base for hub-level enum sensors refreshed on library updates."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = False
    _attr_native_value = None

    def __init__(self, manager: ScenicZhaManager) -> None:
        """Initialize the enum sensor."""
        self._manager = manager
        self._attr_options = []

    async def async_added_to_hass(self) -> None:
        """Populate scene options and listen for library updates."""
        await super().async_added_to_hass()
        self._refresh_options()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_LIBRARY_UPDATED, self._handle_library_updated
            )
        )

    @callback
    def _handle_library_updated(self) -> None:
        """Refresh the scene options when zones or custom scenes change."""
        self._refresh_options()
        self.async_write_ha_state()

    @callback
    def _refresh_options(self) -> None:
        """Populate `self._attr_options` from the manager."""
        raise NotImplementedError


class ScenicZhaCatalogSensor(_ScenicZhaOptionSensor):
    """Enum sensor exposing every Scenic-ZHA scene name offered across rooms."""

    _attr_translation_key = "scenes"
    _attr_unique_id = f"{DOMAIN}_scenes"

    def __init__(self, manager: ScenicZhaManager) -> None:
        """Initialize the catalog sensor."""
        super().__init__(manager)
        self.entity_id = f"sensor.{DOMAIN}_scenes"

    @callback
    def _refresh_options(self) -> None:
        """Collect deduplicated scene names across zones."""
        seen: dict[str, None] = {}
        for zone in self._manager.zones.values():
            for scene in self._manager.zone_ordered_scenes(zone):
                seen.setdefault(scene.label, None)
        if not seen:
            for key in DEFAULT_ZONE_SCENES:
                if (label := self._manager.scene_label(None, key)) is not None:
                    seen.setdefault(label, None)
        self._attr_options = list(seen)


class ScenicZhaLibrarySensor(_ScenicZhaOptionSensor):
    """Enum sensor exposing every scene name in the full Scenic-ZHA library and saved scenes."""

    _attr_translation_key = "library"
    _attr_unique_id = f"{DOMAIN}_library"

    def __init__(self, manager: ScenicZhaManager) -> None:
        """Initialize the library sensor."""
        super().__init__(manager)
        self.entity_id = f"sensor.{DOMAIN}_library"

    @callback
    def _refresh_options(self) -> None:
        """Collect deduplicated scene names across the entire library and zone saved scenes."""
        seen: dict[str, None] = {}
        for _kind, _key, label in self._manager.available_scene_options():
            seen.setdefault(label, None)
        for zone in self._manager.zones.values():
            for captured in zone.captured_scenes:
                seen.setdefault(captured.name, None)
        self._attr_options = list(seen)


class ScenicZhaHealthSensor(SensorEntity):
    """Diagnostic sensor summarizing lamp reachability, compat seams, and cache capability stats."""

    _attr_has_entity_name = True
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = False
    _attr_translation_key = "health"
    _attr_unique_id = f"{DOMAIN}_health"
    _unrecorded_attributes = frozenset({"degraded_seams", "unresponsive_lamps"})

    def __init__(self, manager: ScenicZhaManager) -> None:
        """Initialize the health sensor."""
        self._manager = manager
        self._attr_options = ["healthy", "lamps_unresponsive", "compat_degraded"]
        self.entity_id = f"sensor.{DOMAIN}_health"

    async def async_added_to_hass(self) -> None:
        """Populate initial health state and listen for playback and compatibility updates."""
        await super().async_added_to_hass()
        self._refresh_health()
        for signal in (SIGNAL_PLAYBACK_UPDATED, SIGNAL_HEALTH_UPDATED):
            self.async_on_remove(
                async_dispatcher_connect(self.hass, signal, self._handle_health_updated)
            )

    @callback
    def _handle_health_updated(self) -> None:
        """Refresh the sensor state and attributes when reachability or compat changes."""
        self._refresh_health()
        self.async_write_ha_state()

    @callback
    def _refresh_health(self) -> None:
        """Update native state and diagnostic attributes from manager and compat state."""
        seams = degraded_compat_seams()
        unresponsive = self._manager.unresponsive_lamp_entity_ids()
        stats = self._manager.cache.stats()
        self._attr_native_value = (
            "compat_degraded" if seams else "lamps_unresponsive" if unresponsive else "healthy"
        )
        self._attr_extra_state_attributes = {
            "unresponsive_count": len(unresponsive),
            "unresponsive_lamps": unresponsive,
            "degraded_seams": seams,
            "standard_add_lamps": stats["standard_add_lamps"],
            "direct_fallback_lamps": stats["direct_fallback_lamps"],
            "limited_table_lamps": stats["limited_table_lamps"],
        }
