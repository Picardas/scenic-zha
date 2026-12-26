"""Tests for the hub-level Scenic-ZHA catalog sensor."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import ATTR_DEVICE_CLASS, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.models import (
    DEFAULT_ZONE_SCENES,
    CapturedScene,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)

from .common import GROUP, ZONE_TWO_ID, FakeTransport, palette, setup_two_zones

CATALOG_ENTITY = "sensor.scenic_zha_scenes"
LIBRARY_ENTITY = "sensor.scenic_zha_library"


async def test_catalog_and_library_sensors_update_live(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Catalog and library enum sensors register as diagnostics and update live."""
    entry, _z1, _z2 = await setup_two_zones(hass, device_registry, entity_registry, FakeTransport())
    manager = entry.runtime_data
    zone_one_id = str(GROUP)

    for entity_id, unique_id in (
        (CATALOG_ENTITY, f"{DOMAIN}_scenes"),
        (LIBRARY_ENTITY, f"{DOMAIN}_library"),
    ):
        reg_entry = entity_registry.async_get(entity_id)
        assert reg_entry is not None
        assert reg_entry.unique_id == unique_id
        assert reg_entry.entity_category is EntityCategory.DIAGNOSTIC
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNKNOWN
        assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.ENUM

    await manager.async_set_zone_scenes(zone_one_id, ["relax", "read"])
    await manager.async_set_zone_scenes(ZONE_TWO_ID, ["relax", "energize"])
    await hass.async_block_till_done()

    cat_options = hass.states.get(CATALOG_ENTITY).attributes["options"]
    assert cat_options == ["Relax", "Read", "Energize", "Warm Glow"]
    assert len(cat_options) == len(set(cat_options))

    lib_options = hass.states.get(LIBRARY_ENTITY).attributes["options"]
    assert len(lib_options) == len(set(lib_options))
    for name in ("Natural light", "Relax", "Nightlight", "Candle", "Savanna sunset", "Blossom"):
        assert name in lib_options

    # Custom 24hr smart scenes and palettes appear before zone assignment; captured scenes per zone
    schedule = SmartSceneSchedule(
        key="smart:01JCAT",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
        ),
        transition=60,
        name="My 24hr",
    )
    await manager.async_save_custom_smart_scene(None, schedule)
    manager.async_update_palettes([palette("custom:solo", name="Unassigned Glow")])
    manager.async_save_captured_scene(
        zone_one_id,
        CapturedScene(key="captured:01JCAP", name="Movie night", scene_id=32, lamps={}),
        is_new=True,
    )
    await hass.async_block_till_done()

    for entity_id in (CATALOG_ENTITY, LIBRARY_ENTITY):
        options = hass.states.get(entity_id).attributes["options"]
        assert "My 24hr" in options
        assert "Unassigned Glow" in options
        assert "Movie night" in options
        assert all("Zone" not in option for option in options)

    # Renaming and deleting update both sensors immediately without reload.
    await manager.async_save_custom_smart_scene(
        None,
        SmartSceneSchedule(
            key="smart:01JCAT",
            slots=schedule.slots,
            transition=60,
            name="Renamed 24hr",
        ),
    )
    await manager.async_delete_captured_scene(zone_one_id, "captured:01JCAP")
    await hass.async_block_till_done()

    for entity_id in (CATALOG_ENTITY, LIBRARY_ENTITY):
        options = hass.states.get(entity_id).attributes["options"]
        assert "My 24hr" not in options
        assert "Renamed 24hr" in options
        assert "Movie night" not in options


async def test_sensors_when_empty(hass: HomeAssistant, empty_entry: MockConfigEntry) -> None:
    """With no zones, catalog lists default scenes and library lists the full built-in library."""
    manager = empty_entry.runtime_data
    cat_state = hass.states.get(CATALOG_ENTITY)
    lib_state = hass.states.get(LIBRARY_ENTITY)
    assert cat_state is not None
    assert cat_state.state == STATE_UNKNOWN
    assert lib_state is not None
    assert lib_state.state == STATE_UNKNOWN
    assert cat_state.attributes["options"] == [
        manager.scene_label(None, key)
        for key in DEFAULT_ZONE_SCENES
        if manager.scene_label(None, key) is not None
    ]
    assert lib_state.attributes["options"] == [
        label for _kind, _key, label in manager.available_scene_options()
    ]
