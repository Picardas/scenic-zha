"""Per zone select entity to start a standard scene, saved scene, Hue effect or palette."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import DOMAIN as SELECT_DOMAIN, SelectEntity
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZhaScenesConfigEntry
from .const import SIGNAL_LIBRARY_UPDATED, SIGNAL_ZONE_ACTIVATED, SIGNAL_ZONE_CLEARED
from .manager import ZhaScenesManager
from .models import ZoneConfig

PARALLEL_UPDATES = 0

# the option the zone showed before it was cleared or another scene started
ATTR_PREVIOUS_OPTION = "previous_option"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZhaScenesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a select entity per zone and remove those of deleted zones."""
    manager = entry.runtime_data
    registry = er.async_get(hass)
    zones = {zone.unique_id for zone in manager.zones.values()}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == SELECT_DOMAIN and entity.unique_id not in zones:
            registry.async_remove(entity.entity_id)
    async_add_entities(ZoneSceneSelect(hass, manager, zone) for zone in manager.zones.values())


class ZoneSceneSelect(SelectEntity):
    """
    The standard scenes, saved scenes, Hue effects and palettes of a zone; selecting starts one.

    The state is the last started scene, from the zone's record: lamps do not report what
    they run. It is unknown once the zone's lamps are switched off or changed from outside,
    with the scene it showed before as an attribute.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "dynamic_scene"
    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, manager: ZhaScenesManager, zone: ZoneConfig) -> None:
        """Initialize the entity on the device of the zone's ZHA group or light."""
        self._manager = manager
        self._zone = zone
        self._keys: dict[str, str] = {}
        self._labels: dict[str, str] = {}
        self._attr_options = []
        self._attr_unique_id = zone.unique_id
        self.device_entry = async_entity_id_to_device(hass, zone.entity_id)

    async def async_added_to_hass(self) -> None:
        """Load the zone's scenes and the last started one."""
        await super().async_added_to_hass()
        self._refresh_options()
        active_key = self._manager.zone_record(self._zone.zone_id).active_key
        self._attr_current_option = None if active_key is None else self._labels.get(active_key)
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_LIBRARY_UPDATED, self._handle_library_updated
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_ZONE_ACTIVATED.format(self._zone.zone_id),
                self._handle_activated,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_ZONE_CLEARED.format(self._zone.zone_id),
                self._handle_cleared,
            )
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the option the zone showed before, while the zone still offers it."""
        previous_key = self._manager.zone_record(self._zone.zone_id).previous_key
        if previous_key is None or (label := self._labels.get(previous_key)) is None:
            return None
        return {ATTR_PREVIOUS_OPTION: label}

    async def async_select_option(self, option: str) -> None:
        """Start the selected scene with its default brightness, colour preset and speed."""
        await self._manager.async_activate(
            self._zone.zone_id, self._keys[option], context=self._context
        )

    async def async_rewrite_scenes(self) -> None:
        """Write the zone's scenes to the lamps again on their next use."""
        self._manager.async_rewrite_zone(self._zone.zone_id)

    @callback
    def _handle_activated(self, key: str, context: Context | None) -> None:
        """Show the scene that was started last."""
        if context is not None:
            self.async_set_context(context)
        self._attr_current_option = self._labels.get(key)
        self.async_write_ha_state()

    @callback
    def _handle_cleared(self, context: Context | None) -> None:
        """Show that the zone no longer shows a known scene."""
        if context is not None:
            self.async_set_context(context)
        self._attr_current_option = None
        self.async_write_ha_state()

    @callback
    def _handle_library_updated(self) -> None:
        """Show the updated palettes."""
        self._refresh_options()
        self.async_write_ha_state()

    @callback
    def _refresh_options(self) -> None:
        """Read the scenes the zone offers, in the order of `zone_ordered_scenes`."""
        scenes = self._manager.zone_ordered_scenes(self._zone)
        self._keys = {scene.label: scene.key for scene in scenes}
        self._labels = {scene.key: scene.label for scene in scenes}
        self._attr_options = list(self._keys)
