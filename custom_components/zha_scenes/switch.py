"""Per zone switch entity to control whether palettes animate."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZhaScenesConfigEntry
from .manager import ZhaScenesManager
from .models import ZoneConfig

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZhaScenesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a dynamic playback switch per zone and remove those of deleted zones."""
    manager = entry.runtime_data
    registry = er.async_get(hass)
    expected = {_unique_id(zone) for zone in manager.zones.values()}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == SWITCH_DOMAIN and entity.unique_id not in expected:
            registry.async_remove(entity.entity_id)
    async_add_entities(ZoneDynamicSwitch(hass, manager, zone) for zone in manager.zones.values())


class ZoneDynamicSwitch(SwitchEntity):
    """
    Controls whether a zone animates palettes or recalls their start colours statically.

    The state is a view of the zone's stored preference (`ZoneStateRecord.dynamic_preference`).
    """

    _attr_has_entity_name = True
    _attr_translation_key = "dynamic_playback"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, manager: ZhaScenesManager, zone: ZoneConfig) -> None:
        """Initialize the switch on the device of the zone's ZHA group or light."""
        self._manager = manager
        self._zone = zone
        self._attr_unique_id = _unique_id(zone)
        self.device_entry = async_entity_id_to_device(hass, zone.entity_id)

    @property
    def is_on(self) -> bool:
        """Return whether the zone animates palettes."""
        return self._manager.zone_record(self._zone.zone_id).dynamic_preference

    async def async_turn_on(self, **kwargs: Any) -> None:  # noqa: ANN401
        """Enable dynamic palette animation on the zone."""
        await self._manager.async_toggle_dynamic(
            self._zone.zone_id, enabled=True, context=self._context
        )
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ANN401
        """Recall palettes statically on the zone."""
        await self._manager.async_toggle_dynamic(
            self._zone.zone_id, enabled=False, context=self._context
        )
        self.async_write_ha_state()


def _unique_id(zone: ZoneConfig) -> str:
    """Return the unique id of a zone's dynamic playback switch."""
    return f"{zone.unique_id}_dynamic"
