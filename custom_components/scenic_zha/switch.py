"""Switches: per zone dynamic playback."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ScenicZhaConfigEntry
from .const import SIGNAL_PLAYBACK_UPDATED, SIGNAL_ZONE_ACTIVATED, SIGNAL_ZONE_CLEARED
from .manager import ScenicZhaManager
from .models import ZoneConfig

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ScenicZhaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one playback switch per zone and remove stale switches."""
    manager = entry.runtime_data
    registry = er.async_get(hass)
    expected = {_unique_id(zone) for zone in manager.zones.values()}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == SWITCH_DOMAIN and entity.unique_id not in expected:
            registry.async_remove(entity.entity_id)
    async_add_entities(ZoneDynamicSwitch(hass, manager, zone) for zone in manager.zones.values())


class ZoneDynamicSwitch(SwitchEntity):
    """
    Plays or pauses the dynamic scene a zone runs.

    On means the running dynamic scene plays, off means it is paused on its start colours. Turning
    it off does nothing while no moving scene runs; starting a dynamic scene plays it.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "dynamic_playback"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, manager: ScenicZhaManager, zone: ZoneConfig) -> None:
        """Initialize the switch on the device of the zone's ZHA group or light."""
        self._manager = manager
        self._zone = zone
        self._attr_unique_id = _unique_id(zone)
        self.device_entry = manager.zone_device_entry(zone)

    @property
    def is_on(self) -> bool:
        """Return whether the zone is not paused."""
        return not self._manager.is_paused(self._zone.zone_id)

    async def async_added_to_hass(self) -> None:
        """Write the state when the zone starts or stops a scene or is paused or resumed."""
        await super().async_added_to_hass()
        zone_id = self._zone.zone_id
        for signal in (
            SIGNAL_ZONE_ACTIVATED.format(zone_id),
            SIGNAL_ZONE_CLEARED.format(zone_id),
            SIGNAL_PLAYBACK_UPDATED,
        ):
            self.async_on_remove(async_dispatcher_connect(self.hass, signal, self._handle_signal))

    @callback
    def _handle_signal(self, *args: object) -> None:
        """Refresh entity state when playback or zone state changes."""
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs: Any) -> None:  # noqa: ANN401
        """Play the dynamic scene on the zone."""
        await self._manager.async_set_playing(
            self._zone.zone_id, playing=True, context=self._context
        )
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:  # noqa: ANN401
        """Pause the dynamic scene on the zone."""
        await self._manager.async_set_playing(
            self._zone.zone_id, playing=False, context=self._context
        )
        self.async_write_ha_state()


def _unique_id(zone: ZoneConfig) -> str:
    """Return the unique id of a zone's dynamic playback switch."""
    return f"{zone.unique_id}_dynamic"
