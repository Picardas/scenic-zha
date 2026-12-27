"""Scene entities: one per smart scene, standard scene, saved scene, effect and palette offered."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, DOMAIN as LIGHT_DOMAIN
from homeassistant.components.scene import ATTR_TRANSITION, DOMAIN as SCENE_DOMAIN, BaseScene
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ScenicZhaConfigEntry
from .const import (
    ATTR_BRIGHTNESS_SCALE,
    ATTR_COLOR_PRESET,
    ATTR_DYNAMIC,
    ATTR_SCENE_KEY,
    ATTR_SPEED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_ZONE_ACTIVATED,
)
from .manager import ScenicZhaManager
from .models import PaletteSource, ZoneConfig, effect_translation_key

PARALLEL_UPDATES = 0


@callback
def _sync_scene_area(
    registry: er.EntityRegistry,
    synced_areas: dict[str, str | None],
    entity_id: str,
    target: str | None,
) -> None:
    """Keep a scene entity's area at its zone's area `target` unless manually overridden."""
    entity_entry = registry.async_get(entity_id)
    if entity_entry is None:
        return
    uid = entity_entry.unique_id
    if entity_entry.area_id is None:
        if target is not None:
            registry.async_update_entity(entity_id, area_id=target)
            synced_areas[uid] = target
    elif entity_entry.area_id == target:
        synced_areas[uid] = target
    elif uid in synced_areas and entity_entry.area_id == synced_areas[uid]:
        registry.async_update_entity(entity_id, area_id=target)
        synced_areas[uid] = target


@callback
def _is_light_area_update(data: er.EventEntityRegistryUpdatedData) -> bool:
    """Return whether an entity registry event updates the area of a light entity."""
    if data["action"] != "update" or "area_id" not in data["changes"]:
        return False
    entity_id = data["entity_id"]
    if entity_id.startswith(f"{SCENE_DOMAIN}."):
        return False
    light_prefix = f"{LIGHT_DOMAIN}."
    old_entity_id = data.get("old_entity_id")
    return entity_id.startswith(light_prefix) or (
        isinstance(old_entity_id, str) and old_entity_id.startswith(light_prefix)
    )


@callback
def _register_area_sync(
    hass: HomeAssistant,
    entry: ScenicZhaConfigEntry,
    *,
    registry: er.EntityRegistry,
    manager: ScenicZhaManager,
    entities: dict[str, ZoneScene],
    synced_areas: dict[str, str | None],
) -> None:
    """Subscribe to entity/device area updates to keep synced scene areas current."""

    @callback
    def _sync_live_scene_areas() -> None:
        areas = {zone_id: manager.zone_area_id(zone) for zone_id, zone in manager.zones.items()}
        for scene in entities.values():
            if scene.entity_id and scene.zone_id in areas:
                _sync_scene_area(registry, synced_areas, scene.entity_id, areas[scene.zone_id])

    @callback
    def _handle_entity_registry_updated(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        if _is_light_area_update(event.data):
            _sync_live_scene_areas()

    @callback
    def _handle_device_registry_updated(event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        data = event.data
        if data["action"] != "update" or "area_id" not in data["changes"]:
            return
        if any(
            entry.domain == LIGHT_DOMAIN
            for entry in er.async_entries_for_device(
                registry, data["device_id"], include_disabled_entities=True
            )
        ):
            _sync_live_scene_areas()

    entry.async_on_unload(
        hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, _handle_entity_registry_updated)
    )
    entry.async_on_unload(
        hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, _handle_device_registry_updated)
    )


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ScenicZhaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the scenes of the zones and keep their palettes in line with the library."""
    manager = entry.runtime_data
    registry = er.async_get(hass)
    entities: dict[str, ZoneScene] = {}
    synced_areas: dict[str, str | None] = {}

    @callback
    def _sync_added_scene_area(zone_id: str, entity_id: str) -> None:
        if (current_zone := manager.zones.get(zone_id)) is not None:
            _sync_scene_area(registry, synced_areas, entity_id, manager.zone_area_id(current_zone))

    @callback
    def async_sync_entities() -> None:
        """Add newly offered scenes and remove those no longer offered."""
        # zone, key, and custom name of a custom smart scene, custom Hue effect, custom palette,
        # saved scene, or room-renamed built-in scene
        offered: dict[str, tuple[ZoneConfig, str, str | None]] = {}
        for zone in manager.zones.values():
            for scene in manager.zone_ordered_scenes(zone):
                offered[_unique_id(zone, scene.key)] = (zone, scene.key, scene.custom_name)
        for entity_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity_entry.domain == SCENE_DOMAIN and entity_entry.unique_id not in offered:
                synced_areas.pop(entity_entry.unique_id, None)
                # also removes the entity from Home Assistant
                registry.async_remove(entity_entry.entity_id)
        for unique_id in entities.keys() - offered.keys():
            del entities[unique_id]
        new = {
            unique_id: ZoneScene(manager, zone, key, name, sync_area=_sync_added_scene_area)
            for unique_id, (zone, key, name) in offered.items()
            if unique_id not in entities
        }
        entities.update(new)
        async_add_entities(new.values())

    async_sync_entities()
    entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_LIBRARY_UPDATED, async_sync_entities)
    )
    _register_area_sync(
        hass,
        entry,
        registry=registry,
        manager=manager,
        entities=entities,
        synced_areas=synced_areas,
    )


class ZoneScene(BaseScene):
    """
    A smart scene, standard scene, saved scene, effect or palette of a zone; activating starts it.

    The state is the time it last started on the zone, also when the zone's select
    started it.
    """

    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({ATTR_SCENE_KEY})

    def __init__(
        self,
        manager: ScenicZhaManager,
        zone: ZoneConfig,
        key: str,
        name: str | None,
        *,
        sync_area: Callable[[str, str], None],
    ) -> None:
        """
        Initialize the scene on the device of the zone's ZHA group or light.

        :param key: Key of a built-in or custom 24-hour smart scene, standard scene, saved scene or
            built-in or custom Hue effect, or id of a palette.
        :param name: Name of a custom 24-hour smart scene, custom Hue effect, custom palette, saved
            scene or room-renamed built-in scene; other scenes show their translated name.
        """
        self._manager = manager
        self._zone_id = zone.zone_id
        self._key = key
        self._sync_area = sync_area
        if name is None or manager.zone_custom_name(zone, key) is not None:
            self._attr_translation_key = effect_translation_key(key)
        if name is not None:
            self._attr_name = name
        self._attr_unique_id = _unique_id(zone, key)
        self._attr_extra_state_attributes = {ATTR_SCENE_KEY: key}
        self.device_entry = manager.zone_device_entry(zone)

    @property
    def zone_id(self) -> str:
        """Return the id of the zone this scene belongs to."""
        return self._zone_id

    async def async_added_to_hass(self) -> None:
        """Follow scene renames (custom, saved or room-renamed built-in) and starts of the zone."""
        await super().async_added_to_hass()
        self._sync_area(self._zone_id, self.entity_id)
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
            brightness_scale=kwargs.get(ATTR_BRIGHTNESS_SCALE),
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
        """
        Show the current name of a custom or room-renamed scene.

        Covers custom smart scenes, custom Hue effects, custom palettes, saved scenes, and
        room-renamed built-in scenes.
        """
        # a removed scene's entity is being removed by the platform
        if (schedule := self._manager.custom_smart_scenes.get(self._key)) is not None:
            self._attr_name = schedule.name
            self.async_write_ha_state()
            return
        effect = self._manager.effects.get(self._key)
        if effect is not None and effect.source is PaletteSource.CUSTOM:
            self._attr_name = effect.name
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
            self._sync_builtin_name(zone)

    @callback
    def _sync_builtin_name(self, zone: ZoneConfig) -> None:
        """Apply or clear a built-in scene's room-local custom name."""
        if not hasattr(self, "_attr_translation_key"):
            return
        custom_name = self._manager.zone_custom_name(zone, self._key)
        if custom_name is not None:
            if not hasattr(self, "_attr_name") or self._attr_name != custom_name:
                self._attr_name = custom_name
                self.async_write_ha_state()
        elif hasattr(self, "_attr_name"):
            del self._attr_name
            self.async_write_ha_state()


def _unique_id(zone: ZoneConfig, key: str) -> str:
    """Return the unique id of a zone's scene."""
    return f"{zone.unique_id}_{key}"
