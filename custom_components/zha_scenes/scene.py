"""Scene entities: one per smart scene, standard scene, saved scene, effect and palette offered."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS
from homeassistant.components.scene import ATTR_TRANSITION, DOMAIN as SCENE_DOMAIN, BaseScene
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZhaScenesConfigEntry
from .const import (
    ATTR_COLOR_PRESET,
    ATTR_DYNAMIC,
    ATTR_SPEED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_ZONE_ACTIVATED,
)
from .manager import ZhaScenesManager
from .models import PaletteSource, ZoneConfig

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZhaScenesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the scenes of the zones and keep their palettes in line with the library."""
    manager = entry.runtime_data
    registry = er.async_get(hass)
    entities: dict[str, ZoneScene] = {}

    @callback
    def async_sync_entities() -> None:
        """Add newly offered scenes and remove those no longer offered."""
        # zone, key and the own name of a custom 24-hour smart scene, custom palette or saved scene
        offered: dict[str, tuple[ZoneConfig, str, str | None]] = {}
        for zone in manager.zones.values():
            for scene in manager.zone_ordered_scenes(zone):
                offered[_unique_id(zone, scene.key)] = (zone, scene.key, scene.custom_name)
        for entity_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity_entry.domain == SCENE_DOMAIN and entity_entry.unique_id not in offered:
                # also removes the entity from Home Assistant
                registry.async_remove(entity_entry.entity_id)
        for unique_id in entities.keys() - offered.keys():
            del entities[unique_id]
        new = {
            unique_id: ZoneScene(hass, manager, zone, key, name)
            for unique_id, (zone, key, name) in offered.items()
            if unique_id not in entities
        }
        entities.update(new)
        async_add_entities(new.values())

    async_sync_entities()
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_LIBRARY_UPDATED, async_sync_entities)
    )


class ZoneScene(BaseScene):
    """
    A smart scene, standard scene, saved scene, effect or palette of a zone; activating starts it.

    The state is the time it last started on the zone, also when the zone's select
    started it.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        hass: HomeAssistant,
        manager: ZhaScenesManager,
        zone: ZoneConfig,
        key: str,
        name: str | None,
    ) -> None:
        """
        Initialize the scene on the device of the zone's ZHA group or light.

        :param key: Key of a built-in or custom 24-hour smart scene, standard scene, saved scene or
            Hue effect, or id of a palette.
        :param name: Name of a custom 24-hour smart scene, custom palette or saved scene; other
            scenes show their translated name.
        """
        self._manager = manager
        self._zone_id = zone.zone_id
        self._key = key
        if name is None:
            self._attr_translation_key = key
        else:
            self._attr_name = name
        self._attr_unique_id = _unique_id(zone, key)
        self.device_entry = async_entity_id_to_device(hass, zone.entity_id)

    async def async_added_to_hass(self) -> None:
        """Follow renames of a custom palette and starts of the zone."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_LIBRARY_UPDATED, self._handle_library_updated
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_ZONE_ACTIVATED.format(self._zone_id), self._handle_activated
            )
        )

    async def _async_activate(self, **kwargs: Any) -> None:  # noqa: ANN401
        """
        Start the scene on the zone.

        :param kwargs: `transition` in seconds, and from the `activate` service `brightness`
            (1..255) instead of the scene's, `speed` (0..1) for a palette or Hue effect,
            `dynamic` for a palette, and `color_preset` (1..4) for a Hue effect.
        """
        await self._manager.async_activate(
            self._zone_id,
            self._key,
            speed=kwargs.get(ATTR_SPEED),
            brightness=kwargs.get(ATTR_BRIGHTNESS),
            transition=kwargs.get(ATTR_TRANSITION),
            dynamic=kwargs.get(ATTR_DYNAMIC),
            color_preset=kwargs.get(ATTR_COLOR_PRESET),
            context=self._context,
        )

    @callback
    def _handle_activated(self, key: str, context: Context | None) -> None:
        """Record a successful start of this scene, whichever entity started it."""
        if key == self._key:
            if context is not None:
                self.async_set_context(context)
            self._async_record_activation()
            self.async_write_ha_state()

    @callback
    def _handle_library_updated(self) -> None:
        """Show the current name of a custom smart scene, custom palette or saved scene."""
        # a removed scene's entity is being removed by the platform
        if (schedule := self._manager.custom_smart_scenes.get(self._key)) is not None:
            self._attr_name = schedule.name
            self.async_write_ha_state()
            return
        palette = self._manager.palettes.get(self._key)
        if palette is not None and palette.source is PaletteSource.CUSTOM:
            self._attr_name = palette.name
            self.async_write_ha_state()
            return
        if (zone := self._manager.zones.get(self._zone_id)) is not None:
            for captured in zone.captured_scenes:
                if captured.key == self._key:
                    self._attr_name = captured.name
                    self.async_write_ha_state()
                    return


def _unique_id(zone: ZoneConfig, key: str) -> str:
    """Return the unique id of a zone's scene."""
    return f"{zone.unique_id}_{key}"
