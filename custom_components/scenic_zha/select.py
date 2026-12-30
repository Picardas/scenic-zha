"""Per zone select entity to start a smart scene, standard scene, saved scene, effect or palette."""

from __future__ import annotations

from typing import Any, Final

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_TRANSITION, DOMAIN as LIGHT_DOMAIN
from homeassistant.components.scene import DOMAIN as SCENE_DOMAIN
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN, SelectEntity
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, STATE_OFF
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from . import ScenicZhaConfigEntry
from .const import (
    ATTR_BRIGHTNESS_SCALE,
    ATTR_COLOR_PRESET,
    ATTR_DYNAMIC,
    ATTR_LIGHTS,
    ATTR_SCENE_KEY,
    ATTR_SPEED,
    DOMAIN,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
    SIGNAL_ZONE_ACTIVATED,
    SIGNAL_ZONE_CLEARED,
)
from .manager import ScenicZhaManager
from .models import SceneKind, ZoneConfig

PARALLEL_UPDATES = 0

ATTR_PREVIOUS_OPTION: Final = "previous_option"
# set even when the active scene is not offered in the select's options
ATTR_ACTIVE_SCENE: Final = "active_scene"
ATTR_SMART_SCENE_SLOT: Final = "smart_scene_slot"
ATTR_LIGHT_ENTITY_ID: Final = "light_entity_id"
ATTR_LAMP_ENTITY_IDS: Final = "lamp_entity_ids"
ATTR_LAMP_SCENES: Final = "lamp_scenes"
ATTR_SCENE_ENTITIES: Final = "scene_entities"
ATTR_SCENE_ENTITIES_BY_NAME: Final = "scene_entities_by_name"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ScenicZhaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a select entity per zone and remove those of deleted zones."""
    manager = entry.runtime_data
    registry = er.async_get(hass)
    zones = {zone.unique_id for zone in manager.zones.values()}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == SELECT_DOMAIN and entity.unique_id not in zones:
            registry.async_remove(entity.entity_id)
    async_add_entities(ZoneSceneSelect(manager, zone) for zone in manager.zones.values())


class ZoneSceneSelect(SelectEntity):
    """
    The smart scenes, standard scenes, saved scenes, effects and palettes of a zone.

    The state is the last started scene, from the zone's record: lamps do not report what
    they run. It shows `off` once the zone's light is off, and unknown when changed from outside,
    with the scene it showed before as an attribute.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "dynamic_scene"
    _attr_should_poll = False
    _unrecorded_attributes = frozenset(
        {
            ATTR_LAMP_ENTITY_IDS,
            ATTR_LAMP_SCENES,
            ATTR_SCENE_ENTITIES,
            ATTR_SCENE_ENTITIES_BY_NAME,
        }
    )

    def __init__(self, manager: ScenicZhaManager, zone: ZoneConfig) -> None:
        """Initialize the entity on the device of the zone's ZHA group or light."""
        self._manager = manager
        self._zone = zone
        self._keys: dict[str, str] = {}
        self._labels: dict[str, str] = {}
        self._scene_entity_ids: set[str] = set()
        self._cached_scene_maps: tuple[dict[str, str], dict[str, str]] | None = None
        self._light_entity_id: str | None = None
        self._off_option: str | None = None
        self._unsub_light: CALLBACK_TYPE | None = None
        self._attr_options = []
        self._attr_unique_id = zone.unique_id
        self.device_entry = manager.zone_device_entry(zone)

    async def async_added_to_hass(self) -> None:
        """Load the zone's scenes and the last started one."""
        await super().async_added_to_hass()
        self._refresh_options()
        self._zone_scene_entity_maps()
        self._light_entity_id = self._manager.zone_light_entity_id(self._zone)
        self._attr_current_option = self._resolve_current_option()
        self._sync_light_listener()
        self.async_on_remove(self._unsub_light_listener)
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_LIBRARY_UPDATED, self._handle_library_updated
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_PLAYBACK_UPDATED, self.async_write_ha_state)
        )
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_DASHBOARD_UPDATED, self.async_write_ha_state)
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
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_SMART_SCENE_SLOT.format(self._zone.zone_id),
                self._handle_smart_scene_slot,
            )
        )
        self.async_on_remove(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._handle_entity_registry_updated
            )
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return scene metadata, light entity, previous scene and active smart-scene slot."""
        record = self._manager.zone_record(self._zone.zone_id)
        attributes: dict[str, Any] = {}
        if (
            record.previous_key is not None
            and (previous := self._labels.get(record.previous_key)) is not None
        ):
            attributes[ATTR_PREVIOUS_OPTION] = previous
        if (
            record.active_kind is SceneKind.SMART
            and record.smart_slot_scene is not None
            and (slot_label := self._manager.scene_label(self._zone, record.smart_slot_scene))
            is not None
        ):
            attributes[ATTR_SMART_SCENE_SLOT] = slot_label
        if (light_entity_id := self._manager.zone_light_entity_id(self._zone)) is not None:
            attributes[ATTR_LIGHT_ENTITY_ID] = light_entity_id
        if lamp_entity_ids := self._manager.zone_lamp_entity_ids(self._zone):
            attributes[ATTR_LAMP_ENTITY_IDS] = lamp_entity_ids
        if lamp_scenes := self._manager.lamp_active_scene_keys(self._zone):
            attributes[ATTR_LAMP_SCENES] = lamp_scenes
        if record.active_key is not None:
            attributes[ATTR_SCENE_KEY] = record.active_key
            if (
                active_scene := self._labels.get(record.active_key)
                or self._manager.scene_label(self._zone, record.active_key)
            ) is not None:
                attributes[ATTR_ACTIVE_SCENE] = active_scene
        scene_entities, scene_entities_by_name = self._zone_scene_entity_maps()
        if scene_entities:
            attributes[ATTR_SCENE_ENTITIES] = scene_entities
        if scene_entities_by_name:
            attributes[ATTR_SCENE_ENTITIES_BY_NAME] = scene_entities_by_name
        return attributes or None

    async def async_select_option(self, option: str) -> None:
        """Start the selected scene, or switch the zone off when `off` is chosen."""
        if self._off_option is not None and option == self._off_option:
            if (light_id := self._manager.zone_light_entity_id(self._zone)) is not None:
                await self.hass.services.async_call(
                    LIGHT_DOMAIN,
                    SERVICE_TURN_OFF,
                    {ATTR_ENTITY_ID: light_id},
                    blocking=True,
                    context=self._context,
                )
            self._manager.async_clear_zone(self._zone.zone_id, self._context)
            self._attr_current_option = self._resolve_current_option()
            self.async_write_ha_state()
            return
        await self._manager.async_activate(
            self._zone.zone_id, self._keys[option], context=self._context
        )

    async def async_activate_scene(self, scene: str, **kwargs: Any) -> None:  # noqa: ANN401
        """Start any library or zone scene by name or key on this zone or chosen lights in it."""
        key = self._keys.get(scene) or self._manager.resolve_scene_key(self._zone, scene)
        if key is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="scene_not_found",
                translation_placeholders={"scene": scene},
            )
        lights: list[str] | None = kwargs.get(ATTR_LIGHTS)
        if lights:
            await self._manager.async_activate_lamps(
                self._zone.zone_id,
                lights,
                key,
                speed=kwargs.get(ATTR_SPEED),
                brightness=kwargs.get(ATTR_BRIGHTNESS),
                brightness_scale=kwargs.get(ATTR_BRIGHTNESS_SCALE),
                transition=kwargs.get(ATTR_TRANSITION),
                dynamic=kwargs.get(ATTR_DYNAMIC),
                color_preset=kwargs.get(ATTR_COLOR_PRESET),
                context=self._context,
            )
            return
        await self._manager.async_activate(
            self._zone.zone_id,
            key,
            speed=kwargs.get(ATTR_SPEED),
            brightness=kwargs.get(ATTR_BRIGHTNESS),
            brightness_scale=kwargs.get(ATTR_BRIGHTNESS_SCALE),
            transition=kwargs.get(ATTR_TRANSITION),
            dynamic=kwargs.get(ATTR_DYNAMIC),
            color_preset=kwargs.get(ATTR_COLOR_PRESET),
            context=self._context,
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
        """Show `off` when the zone's light is off, otherwise unknown."""
        if context is not None:
            self.async_set_context(context)
        self._attr_current_option = self._resolve_current_option()
        self.async_write_ha_state()

    @callback
    def _handle_smart_scene_slot(self, _slot_scene: str | None) -> None:
        """Refresh the smart scene's current schedule scene attribute."""
        self.async_write_ha_state()

    @callback
    def _handle_library_updated(self) -> None:
        """Refresh offered scenes and keep the active option label in sync."""
        self._refresh_options()
        self._attr_current_option = self._resolve_current_option()
        self.async_write_ha_state()

    def _zone_scene_entity_maps(self) -> tuple[dict[str, str], dict[str, str]]:
        """Return enabled HA scene entities keyed by scene key and by display name."""
        if self._cached_scene_maps is not None:
            cached_entities, cached_by_name = self._cached_scene_maps
            return dict(cached_entities), dict(cached_by_name)
        registry = er.async_get(self.hass)
        scene_entities: dict[str, str] = {}
        scene_entities_by_name: dict[str, str] = {}
        for key, label in self._labels.items():
            entity_id = registry.async_get_entity_id(
                SCENE_DOMAIN, DOMAIN, f"{self._zone.unique_id}_{key}"
            )
            if entity_id is None:
                continue
            entry = registry.async_get(entity_id)
            if entry is None or entry.disabled_by is not None:
                continue
            scene_entities[key] = entity_id
            scene_entities_by_name[label] = entity_id
        for key, alias in (
            ("natural_light", "Natural light"),
            ("nightlight", "Nightlight"),
            ("dimmed", "Dimmed"),
        ):
            if key in scene_entities:
                scene_entities_by_name.setdefault(alias, scene_entities[key])
        self._scene_entity_ids = set(scene_entities.values())
        self._cached_scene_maps = (scene_entities, scene_entities_by_name)
        return dict(scene_entities), dict(scene_entities_by_name)

    @callback
    def _handle_entity_registry_updated(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        """Refresh state when this zone's scene or light entities change in the registry."""
        data = event.data
        if data["action"] == "update" and not (
            {"entity_id", "disabled_by"}.intersection(data["changes"])
        ):
            return
        entity_id = data["entity_id"]
        old_entity_id = data.get("old_entity_id")
        current_light = self._manager.zone_light_entity_id(self._zone)
        light_changed = current_light != self._light_entity_id
        if light_changed:
            self._light_entity_id = current_light
            self._sync_light_listener()
            self._attr_current_option = self._resolve_current_option()
        scene_prefix = f"{SCENE_DOMAIN}."
        registry = er.async_get(self.hass)
        is_zone_scene = (
            entity_id in self._scene_entity_ids
            or (isinstance(old_entity_id, str) and old_entity_id in self._scene_entity_ids)
            or (
                entity_id.startswith(scene_prefix)
                and (entry := registry.async_get(entity_id)) is not None
                and entry.platform == DOMAIN
                and entry.unique_id.startswith(f"{self._zone.unique_id}_")
            )
        )
        if (
            light_changed
            or is_zone_scene
            or entity_id in {current_light, self._zone.entity_id}
            or (
                isinstance(old_entity_id, str)
                and old_entity_id in {current_light, self._zone.entity_id}
            )
        ):
            if is_zone_scene:
                self._cached_scene_maps = None
            self.async_write_ha_state()

    @callback
    def _resolve_current_option(self) -> str | None:
        """Return the active scene label, `off` when the light is off, or None."""
        active_key = self._manager.zone_record(self._zone.zone_id).active_key
        if active_key is not None:
            return self._labels.get(active_key)
        if (
            self._off_option is not None
            and self._light_entity_id is not None
            and (light_state := self.hass.states.get(self._light_entity_id)) is not None
            and light_state.state == STATE_OFF
        ):
            return self._off_option
        return None

    @callback
    def _unsub_light_listener(self) -> None:
        """Stop listening for the zone light's state changes."""
        if self._unsub_light is not None:
            self._unsub_light()
            self._unsub_light = None

    @callback
    def _sync_light_listener(self) -> None:
        """Listen for state changes on the zone's current light entity."""
        self._unsub_light_listener()
        if self._light_entity_id is not None:
            self._unsub_light = async_track_state_change_event(
                self.hass, [self._light_entity_id], self._handle_light_state_changed
            )

    @callback
    def _handle_light_state_changed(self, _event: Event[EventStateChangedData]) -> None:
        """Update the select between `off` and unknown when the room's light turns on or off."""
        current = self._resolve_current_option()
        if current != self._attr_current_option:
            self._attr_current_option = current
            self.async_write_ha_state()

    @callback
    def _refresh_options(self) -> None:
        """Read the scenes the zone offers, in the order of `zone_ordered_scenes`, plus `off`."""
        scenes = self._manager.zone_ordered_scenes(self._zone)
        self._keys = {scene.label: scene.key for scene in scenes}
        self._labels = {scene.key: scene.label for scene in scenes}
        self._off_option = (
            STATE_OFF if STATE_OFF not in {label.casefold() for label in self._keys} else None
        )
        self._attr_options = [
            *self._keys,
            *([self._off_option] if self._off_option is not None else ()),
        ]
        self._cached_scene_maps = None
