"""Tests for the hub-level ZHA Scenes catalog sensor."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import ATTR_DEVICE_CLASS, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.zha_scenes.const import DOMAIN
from custom_components.zha_scenes.models import (
    DEFAULT_ZONE_SCENES,
    CapturedScene,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)

from .common import GROUP, ZONE_TWO_ID, FakeTransport, palette, setup_two_zones

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytest_homeassistant.common import MockConfigEntry

CATALOG_ENTITY = "sensor.zha_scenes_scenes"
LIBRARY_ENTITY = "sensor.zha_scenes_library"


async def test_catalog_sensor_lists_deduped_scene_names_and_updates_live(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Catalog sensor exposes deduplicated scene names across zones and updates live."""
    entry, _z1, _z2 = await setup_two_zones(hass, device_registry, entity_registry, FakeTransport())
    manager = entry.runtime_data
    zone_one_id = str(GROUP)

    reg_entry = entity_registry.async_get(CATALOG_ENTITY)
    assert reg_entry is not None
    assert reg_entry.unique_id == f"{DOMAIN}_scenes"
    assert reg_entry.entity_category is EntityCategory.DIAGNOSTIC

    state = hass.states.get(CATALOG_ENTITY)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.ENUM

    await manager.async_set_zone_scenes(zone_one_id, ["relax", "read"])
    await manager.async_set_zone_scenes(ZONE_TWO_ID, ["relax", "energize"])
    await hass.async_block_till_done()

    state = hass.states.get(CATALOG_ENTITY)
    assert state is not None
    options = state.attributes["options"]
    assert options == ["Relax", "Read", "Energize", "Warm Glow"]
    assert len(options) == len(set(options))

    # Custom 24hr smart scenes and custom palettes appear even before assignment to any zone,
    # while captured scenes appear when saved on a zone.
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

    state = hass.states.get(CATALOG_ENTITY)
    assert state is not None
    options = state.attributes["options"]
    assert "My 24hr" in options
    assert "Unassigned Glow" in options
    assert "Movie night" in options
    assert all("Zone" not in option for option in options)

    # Renaming and deleting update options immediately without reload.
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

    options = hass.states.get(CATALOG_ENTITY).attributes["options"]
    assert "My 24hr" not in options
    assert "Renamed 24hr" in options
    assert "Movie night" not in options


async def test_catalog_sensor_falls_back_to_default_scenes_when_empty(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
) -> None:
    """When no zones or custom scenes exist, catalog sensor lists default scene names."""
    empty_entry = make_entry(zones=[])
    assert await hass.config_entries.async_setup(empty_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(CATALOG_ENTITY)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    expected = [
        empty_entry.runtime_data.scene_label(None, key)
        for key in DEFAULT_ZONE_SCENES
        if empty_entry.runtime_data.scene_label(None, key) is not None
    ]
    assert state.attributes["options"] == expected


async def test_library_sensor_lists_full_library_and_saved_scenes(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Library sensor exposes the full ZHA Scenes library plus saved scenes and updates live."""
    entry, _z1, _z2 = await setup_two_zones(hass, device_registry, entity_registry, FakeTransport())
    manager = entry.runtime_data
    zone_one_id = str(GROUP)

    reg_entry = entity_registry.async_get(LIBRARY_ENTITY)
    assert reg_entry is not None
    assert reg_entry.unique_id == f"{DOMAIN}_library"
    assert reg_entry.entity_category is EntityCategory.DIAGNOSTIC

    await manager.async_set_zone_scenes(zone_one_id, ["relax"])
    await manager.async_set_zone_scenes(ZONE_TWO_ID, ["energize"])
    await hass.async_block_till_done()

    state = hass.states.get(LIBRARY_ENTITY)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.ENUM
    options = state.attributes["options"]
    assert len(options) == len(set(options))
    for name in ("Natural light", "Relax", "Nightlight", "Candle", "Savanna sunset", "Blossom"):
        assert name in options

    schedule = SmartSceneSchedule(
        key="smart:01JLIB",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
        ),
        transition=60,
        name="Library 24hr",
    )
    await manager.async_save_custom_smart_scene(None, schedule)
    manager.async_update_palettes([palette("custom:solo", name="Library Glow")])
    manager.async_save_captured_scene(
        zone_one_id,
        CapturedScene(key="captured:01JLIB", name="Captured Look", scene_id=32, lamps={}),
        is_new=True,
    )
    await hass.async_block_till_done()

    options = hass.states.get(LIBRARY_ENTITY).attributes["options"]
    assert "Library 24hr" in options
    assert "Library Glow" in options
    assert "Captured Look" in options

    await manager.async_save_custom_smart_scene(
        None,
        SmartSceneSchedule(
            key="smart:01JLIB",
            slots=schedule.slots,
            transition=60,
            name="Renamed Library 24hr",
        ),
    )
    await manager.async_delete_captured_scene(zone_one_id, "captured:01JLIB")
    await hass.async_block_till_done()

    options = hass.states.get(LIBRARY_ENTITY).attributes["options"]
    assert "Library 24hr" not in options
    assert "Renamed Library 24hr" in options
    assert "Captured Look" not in options


async def test_library_sensor_populates_full_builtin_library_when_empty(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
) -> None:
    """Even with no zones, the library sensor exposes the entire built-in library."""
    empty_entry = make_entry(zones=[])
    assert await hass.config_entries.async_setup(empty_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(LIBRARY_ENTITY)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    options = state.attributes["options"]
    assert options == [
        label for _kind, _key, label in empty_entry.runtime_data.available_scene_options()
    ]
