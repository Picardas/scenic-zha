"""Hub-level enum sensor listing all ZHA Scenes scene names for routine blueprints."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZhaScenesConfigEntry
from .const import DOMAIN, SIGNAL_LIBRARY_UPDATED
from .manager import ZhaScenesManager
from .models import DEFAULT_ZONE_SCENES, PaletteSource

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZhaScenesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ZHA Scenes hub catalog sensor."""
    async_add_entities([ZhaScenesCatalogSensor(entry.runtime_data)])


class ZhaScenesCatalogSensor(SensorEntity):
    """Enum sensor exposing every offered and custom ZHA Scenes display name."""

    _attr_has_entity_name = False
    _attr_name = "ZHA Scenes scenes"
    _attr_unique_id = f"{DOMAIN}_scenes"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:palette-outline"
    _attr_should_poll = False
    _attr_native_value = None

    def __init__(self, manager: ZhaScenesManager) -> None:
        """Initialize the catalog sensor."""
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
        """Collect deduplicated scene names across zones and custom scenes."""
        seen: dict[str, None] = {}
        for zone in self._manager.zones.values():
            for scene in self._manager.zone_ordered_scenes(zone):
                seen.setdefault(scene.label, None)
        for schedule in sorted(
            self._manager.custom_smart_scenes.values(),
            key=lambda item: item.name.casefold(),
        ):
            seen.setdefault(schedule.name, None)
        for palette in sorted(
            (
                item
                for item in self._manager.palettes.values()
                if item.source is PaletteSource.CUSTOM
            ),
            key=lambda item: item.name.casefold(),
        ):
            seen.setdefault(palette.name, None)
        if not seen:
            for key in DEFAULT_ZONE_SCENES:
                if (label := self._manager.scene_label(None, key)) is not None:
                    seen.setdefault(label, None)
        self._attr_options = list(seen)
