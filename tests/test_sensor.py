"""Tests for the hub-level Scenic-ZHA catalog sensor."""

from __future__ import annotations

from collections.abc import Generator

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import ATTR_DEVICE_CLASS, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha import dashboard, issues, routines, zha_compat
from custom_components.scenic_zha.const import DOMAIN, ISSUE_ZHA_TRANSITION
from custom_components.scenic_zha.models import (
    DEFAULT_ZONE_SCENES,
    CapturedScene,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.scenic_zha.sensor import ScenicZhaHealthSensor

from .common import (
    GROUP,
    ZONE_ID,
    ZONE_TWO_ID,
    FakeTransport,
    lamp,
    palette,
    set_palettes,
    setup_two_zones,
)

CATALOG_ENTITY = "sensor.scenic_zha_scenes"
LIBRARY_ENTITY = "sensor.scenic_zha_library"
HEALTH_ENTITY = "sensor.scenic_zha_health"


@pytest.fixture(autouse=True)
def _reset_compat() -> Generator[None]:
    """Ensure compatibility flags start and end clean."""
    zha_compat.reset_compat_state()
    zha_compat.probe_zha_class_compat.cache_clear()
    dashboard.reset_lovelace_compat()
    routines.reset_automations_compat()
    yield
    zha_compat.reset_compat_state()
    zha_compat.probe_zha_class_compat.cache_clear()
    dashboard.reset_lovelace_compat()
    routines.reset_automations_compat()


def _assert_diagnostic_enum_sensor(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    entity_id: str,
    unique_id: str,
) -> None:
    reg_entry = entity_registry.async_get(entity_id)
    assert reg_entry is not None
    assert reg_entry.unique_id == unique_id
    assert reg_entry.entity_category is EntityCategory.DIAGNOSTIC
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.ENUM


async def test_catalog_and_library_sensors_update_live(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    async with setup_two_zones(hass, device_registry, entity_registry, FakeTransport()) as (
        entry,
        _z1,
        _z2,
    ):
        manager = entry.runtime_data
        zone_one_id = str(GROUP)

        for entity_id, unique_id in (
            (CATALOG_ENTITY, f"{DOMAIN}_scenes"),
            (LIBRARY_ENTITY, f"{DOMAIN}_library"),
        ):
            _assert_diagnostic_enum_sensor(hass, entity_registry, entity_id, unique_id)

        await manager.editor.async_set_zone_scenes(zone_one_id, ["relax", "read"])
        await manager.editor.async_set_zone_scenes(ZONE_TWO_ID, ["relax", "energize"])
        await hass.async_block_till_done()

        cat_options = hass.states.get(CATALOG_ENTITY).attributes["options"]
        assert cat_options == ["Relax", "Read", "Energize"]
        assert len(cat_options) == len(set(cat_options))

        lib_options = hass.states.get(LIBRARY_ENTITY).attributes["options"]
        assert len(lib_options) == len(set(lib_options))
        for name in (
            "Natural light",
            "Relax",
            "Nightlight",
            "Candle",
            "Savanna sunset",
            "Blossom",
            "Warm Glow",
        ):
            assert name in lib_options

        # Unassigned custom scenes appear in library only; captured scenes appear in both.
        schedule = SmartSceneSchedule(
            key="smart:01JCAT",
            slots=(
                SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
            ),
            transition=60,
            name="My 24hr",
        )
        await manager.editor.async_save_custom_smart_scene(None, schedule)
        set_palettes(manager, [palette("custom:solo", name="Unassigned Glow")])
        manager.editor.async_save_captured_scene(
            zone_one_id,
            CapturedScene(key="captured:01JCAP", name="Movie night", scene_id=32, lamps={}),
            is_new=True,
        )
        await hass.async_block_till_done()

        cat_options = hass.states.get(CATALOG_ENTITY).attributes["options"]
        lib_options = hass.states.get(LIBRARY_ENTITY).attributes["options"]
        for name in ("My 24hr", "Unassigned Glow"):
            assert name not in cat_options
            assert name in lib_options
        assert "Movie night" in cat_options
        assert "Movie night" in lib_options
        assert all("Zone" not in option for option in (*cat_options, *lib_options))

        # Assigning custom scenes to a zone adds them to catalog; renaming updates both live.
        await manager.editor.async_set_zone_scenes(
            zone_one_id, ["relax", "read", "smart:01JCAT", "custom:solo"]
        )
        await hass.async_block_till_done()
        cat_options = hass.states.get(CATALOG_ENTITY).attributes["options"]
        assert "My 24hr" in cat_options
        assert "Unassigned Glow" in cat_options

        await manager.editor.async_save_custom_smart_scene(
            None,
            SmartSceneSchedule(
                key="smart:01JCAT",
                slots=schedule.slots,
                transition=60,
                name="Renamed 24hr",
            ),
        )
        await hass.async_block_till_done()
        for entity_id in (CATALOG_ENTITY, LIBRARY_ENTITY):
            options = hass.states.get(entity_id).attributes["options"]
            assert "My 24hr" not in options
            assert "Renamed 24hr" in options

        # Removing from all zones drops custom scenes from catalog; deleting saved drops both.
        await manager.editor.async_set_zone_scenes(zone_one_id, ["relax", "read"])
        await manager.editor.async_delete_captured_scene(zone_one_id, "captured:01JCAP")
        await hass.async_block_till_done()

        cat_options = hass.states.get(CATALOG_ENTITY).attributes["options"]
        lib_options = hass.states.get(LIBRARY_ENTITY).attributes["options"]
        for name in ("Renamed 24hr", "Unassigned Glow"):
            assert name not in cat_options
            assert name in lib_options
        assert "Movie night" not in cat_options
        assert "Movie night" not in lib_options


async def test_sensors_when_empty(hass: HomeAssistant, empty_entry: MockConfigEntry) -> None:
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


async def test_health_sensor_lifecycle(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Health sensor transitions healthy -> lamps_unresponsive -> compat_degraded -> healthy."""
    manager = loaded.runtime_data
    reg_entry = entity_registry.async_get(HEALTH_ENTITY)
    assert reg_entry is not None
    assert reg_entry.unique_id == f"{DOMAIN}_health"
    assert reg_entry.entity_category is EntityCategory.DIAGNOSTIC
    assert ScenicZhaHealthSensor._unrecorded_attributes == frozenset(
        {"degraded_seams", "unresponsive_lamps"}
    )

    state = hass.states.get(HEALTH_ENTITY)
    assert state is not None
    assert state.state == "healthy"
    assert state.attributes[ATTR_DEVICE_CLASS] == SensorDeviceClass.ENUM
    assert state.attributes["options"] == ["healthy", "lamps_unresponsive", "compat_degraded"]
    assert state.attributes["unresponsive_count"] == 0
    assert state.attributes["unresponsive_lamps"] == []
    assert state.attributes["degraded_seams"] == []

    manager.record_dispatch_health((lamp(1).ieee, lamp(2).ieee))
    await hass.async_block_till_done()
    state = hass.states.get(HEALTH_ENTITY)
    assert state is not None
    assert state.state == "lamps_unresponsive"
    assert state.attributes["unresponsive_count"] == 2
    assert state.attributes["unresponsive_lamps"] == [lamp(1).entity_id, lamp(2).entity_id]

    zha_compat._mark_transition_degraded()
    await hass.async_block_till_done()
    state = hass.states.get(HEALTH_ENTITY)
    assert state is not None
    assert state.state == "compat_degraded"
    assert state.attributes["degraded_seams"] == [ISSUE_ZHA_TRANSITION]
    assert state.attributes["unresponsive_count"] == 2

    zha_compat.reset_compat_state()
    issues.sync_compat_issues(hass, loaded.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(HEALTH_ENTITY)
    assert state is not None
    assert state.state == "lamps_unresponsive"
    assert state.attributes["degraded_seams"] == []

    manager.clear_lamps_unresponsive((lamp(1).ieee, lamp(2).ieee))
    await hass.async_block_till_done()
    state = hass.states.get(HEALTH_ENTITY)
    assert state is not None
    assert state.state == "healthy"
    assert state.attributes["unresponsive_count"] == 0
    assert state.attributes["unresponsive_lamps"] == []


async def test_health_sensor_cache_stats_and_rewrite_zone(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Health sensor exposes cache capability counts and clears them on zone rewrite."""
    manager = loaded.runtime_data
    manager.cache.set_scene_mode(lamp(3).ieee, "standard")
    manager.cache.set_scene_mode(lamp(4).ieee, "direct")
    manager.cache.record_scene_limit(lamp(1).ieee, 5)
    manager.notify_playback_updated()
    await hass.async_block_till_done()

    state = hass.states.get(HEALTH_ENTITY)
    assert state is not None
    assert state.attributes["standard_add_lamps"] == 1
    assert state.attributes["direct_fallback_lamps"] == 1
    assert state.attributes["limited_table_lamps"] == 1

    manager.async_rewrite_zone(ZONE_ID)
    manager.notify_playback_updated()
    await hass.async_block_till_done()

    state = hass.states.get(HEALTH_ENTITY)
    assert state is not None
    assert state.attributes["standard_add_lamps"] == 0
    assert state.attributes["direct_fallback_lamps"] == 0
    assert state.attributes["limited_table_lamps"] == 0
