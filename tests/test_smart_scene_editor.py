"""Smart scene schedule editor: model persistence, options flow, guards and live reload."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.const import SERVICE_TURN_ON, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
    get_schema_suggested_value,
)

from custom_components.zha_scenes.builtin import HUE_EFFECTS, SMART_SCENES, STANDARD_SCENES
from custom_components.zha_scenes.config_flow import AFTER_SLOT_START
from custom_components.zha_scenes.const import CONF_ZONES
from custom_components.zha_scenes.manager import ZhaScenesManager
from custom_components.zha_scenes.models import (
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
)
from custom_components.zha_scenes.protocol import CMD_REMOVE_SCENE, remove_scene_payload
from custom_components.zha_scenes.select import ATTR_SMART_SCENE_SLOT

from .common import (
    SELECT,
    FakeTransport,
    fake_astral,
    lamp,
    open_zone_flow,
    palette,
    schema_field,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID


async def _open_smart_scene(
    hass: HomeAssistant, entry: MockConfigEntry, smart_key: str = "natural_light"
) -> dict[str, Any]:
    result = await open_zone_flow(hass, entry)
    assert "edit_smart_scene" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_smart_scene"}
    )
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"scene": smart_key}
    )


async def _add_slot(hass: HomeAssistant, flow_id: str, data: dict[str, Any]) -> dict[str, Any]:
    result = await hass.config_entries.options.async_configure(
        flow_id, {"next_step_id": "add_slot"}
    )
    assert result["step_id"] == "add_slot"
    return await hass.config_entries.options.async_configure(flow_id, data)


async def _edit_slot(
    hass: HomeAssistant, flow_id: str, slot_index: int, data: dict[str, Any]
) -> dict[str, Any]:
    result = await hass.config_entries.options.async_configure(
        flow_id, {"next_step_id": "edit_slot"}
    )
    result = await hass.config_entries.options.async_configure(flow_id, {"slot": str(slot_index)})
    assert result["step_id"] == "slot"
    return await hass.config_entries.options.async_configure(flow_id, data)


async def _save_from_smart_scene(hass: HomeAssistant, flow_id: str) -> dict[str, Any]:
    result = await hass.config_entries.options.async_configure(flow_id, {"next_step_id": "zone"})
    assert result["step_id"] == "zone"
    result = await hass.config_entries.options.async_configure(flow_id, {"next_step_id": "save"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result


@pytest.fixture
def editor_entry(make_entry: Callable[..., MockConfigEntry]) -> MockConfigEntry:
    """Entry with smart scenes, a saved scene, standard scenes and custom palettes."""
    return make_entry(
        smart_scenes=["natural_light", "golden_hours"],
        standard_scenes=["dimmed", "relax", "bright"],
        effects=["candle"],
        palettes=["custom:a"],
        captured_scenes=[
            {
                "key": "captured:1",
                "name": "Cozy",
                "scene_id": 0x20,
                "lamps": {lamp(1).ieee: {"on": True, "level": 180, "mireds": 370}},
            }
        ],
    )


@pytest.fixture
async def editor_loaded(
    hass: HomeAssistant,
    editor_entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
) -> MockConfigEntry:
    """Set up editor_entry in UTC with deterministic astral times and two custom palettes."""
    await hass.config.async_set_time_zone("UTC")
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        assert await hass.config_entries.async_setup(editor_entry.entry_id)
        editor_entry.runtime_data.async_update_palettes(
            [palette("custom:a", name="Warm Glow"), palette("custom:b", name="Cool Mist")]
        )
        await hass.async_block_till_done()
    return editor_entry


def test_zone_config_smart_scene_schedules_roundtrip_and_defensive_from_dict() -> None:
    empty = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    assert "smart_scene_schedules" not in empty.to_dict()
    assert ZoneConfig.from_dict(empty.to_dict()).smart_scene_schedules == {}

    custom = SmartSceneSchedule(
        "natural_light",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 0, 0),
            SmartSceneSlot(TimeSlotKind.SUNRISE, "energize", offset_minutes=-15),
            SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
        ),
        transition=120,
    )
    zone = ZoneConfig(
        group_id=GROUP,
        entity_id="light.zone_group",
        smart_scenes=["natural_light"],
        smart_scene_schedules={"natural_light": custom},
    )
    serialized = zone.to_dict()
    assert serialized["smart_scene_schedules"] == {"natural_light": custom.to_dict()}
    assert ZoneConfig.from_dict(serialized).smart_scene_schedules == {"natural_light": custom}

    # corrupt, unknown, mismatched or <2-slot schedules are skipped without crashing
    corrupt = ZoneConfig.from_dict(
        {
            "group_id": GROUP,
            "entity_id": "light.zone_group",
            "smart_scenes": ["natural_light", "golden_hours"],
            "smart_scene_schedules": {
                "natural_light": custom.to_dict(),
                "unknown_key": custom.to_dict(),
                "golden_hours": {
                    "key": "natural_light",  # mismatched key
                    "slots": [slot.to_dict() for slot in custom.slots],
                    "transition": 60,
                },
                "natures_colours": {
                    "key": "natures_colours",
                    "slots": [{"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0}],
                    "transition": 60,
                },
            },
        }
    )
    assert corrupt.smart_scene_schedules == {"natural_light": custom}

    # non-dict schedule container and malformed slot payloads load safely as empty
    for bad_payload in (
        "not-a-dict",
        {"natural_light": "not-a-dict"},
        {
            "natural_light": {
                "key": "natural_light",
                "slots": [
                    {"kind": "time", "scene_key": "relax", "hour": 25, "minute": 0},
                    {"kind": "time", "scene_key": "read", "hour": 10, "minute": 0},
                ],
                "transition": 60,
            }
        },
        {
            "natural_light": {
                "key": "natural_light",
                "slots": [
                    {"kind": "time", "scene_key": "relax", "hour": "7", "minute": 0},
                    {"kind": "time", "scene_key": "read", "hour": 10, "minute": 0},
                ],
                "transition": 60,
            }
        },
        {
            "natural_light": {
                "key": "natural_light",
                "slots": [slot.to_dict() for slot in custom.slots],
                "transition": True,
            }
        },
        {
            "natural_light": {
                "key": "natural_light",
                "slots": [slot.to_dict() for slot in custom.slots],
                "transition": -5,
            }
        },
        {
            "natural_light": {
                "key": "natural_light",
                "slots": [slot.to_dict() for slot in custom.slots],
                "transition": 9999,
            }
        },
    ):
        loaded = ZoneConfig.from_dict(
            {
                "group_id": GROUP,
                "entity_id": "light.zone_group",
                "smart_scene_schedules": bad_payload,
            }
        )
        assert loaded.smart_scene_schedules == {}

    # legacy solar-only and >24-slot overrides are kept at load (stored=True)
    solar_only = SmartSceneSchedule(
        "natural_light",
        (
            SmartSceneSlot(TimeSlotKind.SUNRISE, "energize"),
            SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
        ),
    )
    many_slots = SmartSceneSchedule(
        "golden_hours",
        tuple(
            SmartSceneSlot(TimeSlotKind.TIME, "relax", index // 2, (index % 2) * 30)
            for index in range(25)
        ),
    )
    legacy = ZoneConfig.from_dict(
        {
            "group_id": GROUP,
            "entity_id": "light.zone_group",
            "smart_scene_schedules": {
                "natural_light": solar_only.to_dict(),
                "golden_hours": many_slots.to_dict(),
            },
        }
    )
    assert legacy.smart_scene_schedules["natural_light"] == solar_only
    assert legacy.smart_scene_schedules["golden_hours"] == many_slots


async def test_transition_validation_bounds_and_midnight_wraparound(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    assert result["step_id"] == "smart_scene"
    assert result["description_placeholders"]["scene"] == "Natural light"
    assert result["description_placeholders"]["transition"] == "60"
    assert "reset_smart_scene" not in result["menu_options"]

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "smart_scene_transition"}
    )
    assert result["step_id"] == "smart_scene_transition"
    assert get_schema_suggested_value(result["data_schema"].schema, "transition") == 60
    assert result["description_placeholders"] == {"max": "1800"}

    # reject negative, >1800, non-integer and non-finite values
    for bad in (-1, 1801, 45.5, float("nan")):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"transition": bad}
        )
        assert result["errors"] == {"transition": "invalid_transition"}

    # accept 1800
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"transition": 1800}
    )
    assert result["step_id"] == "smart_scene"
    assert result["description_placeholders"]["transition"] == "1800"
    assert "reset_smart_scene" in result["menu_options"]

    # revert to 60 -> redundant override is dropped automatically
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "smart_scene_transition"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"transition": 60}
    )
    assert result["step_id"] == "smart_scene"
    assert "reset_smart_scene" not in result["menu_options"]

    # add a slot at 23:55 (5 min = 300 s before midnight 00:00) so wraparound gap is 300 s
    result = await _add_slot(
        hass, result["flow_id"], {"kind": "time", "time": "23:55", "scene": "dimmed"}
    )
    assert result["step_id"] == "smart_scene"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "smart_scene_transition"}
    )
    assert result["description_placeholders"] == {"max": "299"}
    # transition == gap (300 s) is NOT strictly < 300
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"transition": 300}
    )
    assert result["errors"] == {"transition": "invalid_transition"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"transition": 299}
    )
    assert result["step_id"] == "smart_scene"
    saved = await _save_from_smart_scene(hass, result["flow_id"])
    saved_schedule = saved["data"][CONF_ZONES][0]["smart_scene_schedules"]["natural_light"]
    assert saved_schedule["transition"] == 299


async def test_add_edit_fixed_and_solar_slots_ordering_and_dedup_override(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")

    # adding a solar slot without after_slot defaults chronologically via nominal anchor
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_slot"}
    )
    assert get_schema_suggested_value(result["data_schema"].schema, "after_slot") is None
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"kind": "sunrise", "offset_minutes": 0, "scene": "cool_bright"},
    )
    assert result["step_id"] == "smart_scene"
    # sunrise -> nominal 06:00 sits between 00:00 and 07:00
    result = await _add_slot(
        hass,
        result["flow_id"],
        {"kind": "sunset", "offset_minutes": 30, "scene": "dimmed"},
    )
    assert result["step_id"] == "smart_scene"

    # adding a fixed 19:00 slot without after_slot lands after sunset/sunset+30 (18:00/18:30)
    result = await _add_slot(
        hass,
        result["flow_id"],
        {"kind": "time", "time": "19:00", "scene": "bright"},
    )
    assert result["step_id"] == "smart_scene"

    # edit 07:00 fixed slot (now index 2 after 00:00, sunrise) -> move to 11:00 (after 10:00!)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_slot"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"slot": "2"})
    assert get_schema_suggested_value(result["data_schema"].schema, "time") == "07:00:00"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"kind": "time", "time": "11:00", "scene": "energize"}
    )
    assert result["step_id"] == "smart_scene"

    # explicit after_slot on solar slot: edit sunrise (index 1) -> move to start of day with -10
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_slot"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"slot": "1"})
    assert get_schema_suggested_value(result["data_schema"].schema, "kind") == "sunrise"
    assert get_schema_suggested_value(result["data_schema"].schema, "offset_minutes") == 0
    assert get_schema_suggested_value(result["data_schema"].schema, "after_slot") == "0"
    assert get_schema_suggested_value(result["data_schema"].schema, "scene") == "cool_bright"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "kind": "sunrise",
            "offset_minutes": -10,
            "after_slot": AFTER_SLOT_START,
            "scene": "custom:a",
        },
    )
    assert result["step_id"] == "smart_scene"
    saved = await _save_from_smart_scene(hass, result["flow_id"])

    schedule = editor_loaded.runtime_data.zones[ZONE_ID].smart_scene_schedules["natural_light"]
    assert schedule.slots == (
        SmartSceneSlot(TimeSlotKind.SUNRISE, "custom:a", offset_minutes=-10),
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 0, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 11, 0),
        SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
        SmartSceneSlot(TimeSlotKind.SUNSET, "dimmed", offset_minutes=30),
        SmartSceneSlot(TimeSlotKind.TIME, "bright", 19, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "relax", 20, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "rest", 22, 0),
    )
    assert saved["data"][CONF_ZONES][0]["smart_scene_schedules"]["natural_light"]["slots"][0] == {
        "kind": "sunrise",
        "scene_key": "custom:a",
        "offset_minutes": -10,
    }

    # editing a single slot and reverting it back to default drops the override completely
    result = await _open_smart_scene(hass, editor_loaded, "golden_hours")
    assert "reset_smart_scene" not in result["menu_options"]
    result = await _edit_slot(
        hass, result["flow_id"], 4, {"kind": "time", "time": "20:00", "scene": "relax"}
    )
    assert "reset_smart_scene" in result["menu_options"]

    result = await _edit_slot(
        hass, result["flow_id"], 4, {"kind": "time", "time": "20:00", "scene": "unwind"}
    )
    # identical to SMART_SCENES["golden_hours"] -> override dropped
    assert "reset_smart_scene" not in result["menu_options"]


async def test_duplicate_slot_time_and_slot_gap_too_small_rejected(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")

    # missing time on a TIME slot
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_slot"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"kind": "time", "scene": "bright"}
    )
    assert result["errors"] == {"time": "invalid_time"}

    # duplicate fixed time (07:00 already exists)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"kind": "time", "time": "07:00", "scene": "bright"}
    )
    assert result["errors"] == {"time": "duplicate_slot_time"}

    # duplicate solar time (sunset +0 already exists)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"kind": "sunset", "offset_minutes": 0, "scene": "bright"}
    )
    assert result["errors"] == {"offset_minutes": "duplicate_slot_time"}

    # fixed slot at 10:01 has gap 60 s from 10:00 which is <= transition (60 s)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"kind": "time", "time": "10:01", "scene": "bright"}
    )
    assert result["errors"] == {"time": "slot_gap_too_small"}

    # fixed slot at 23:59 has midnight wraparound gap 60 s from 00:00 which is <= transition (60 s)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"kind": "time", "time": "23:59", "scene": "bright"}
    )
    assert result["errors"] == {"time": "slot_gap_too_small"}

    # 10:02 has gap 120 s > 60 s -> succeeds
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"kind": "time", "time": "10:02", "scene": "bright"}
    )
    assert result["step_id"] == "smart_scene"

    # editing an existing fixed slot (07:00 at index 1) to 09:59 (gap 60 s <= 60 s) is also rejected
    result = await _edit_slot(
        hass, result["flow_id"], 1, {"kind": "time", "time": "09:59", "scene": "energize"}
    )
    assert result["errors"] == {"time": "slot_gap_too_small"}


async def test_remove_slot_min_two_and_reset_smart_scene(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    assert "remove_slot" in result["menu_options"]
    assert "reset_smart_scene" not in result["menu_options"]

    # natural_light starts with 6 slots; remove 4 to reach the minimum of 2
    for _ in range(4):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "remove_slot"}
        )
        assert result["step_id"] == "remove_slot"
        result = await hass.config_entries.options.async_configure(result["flow_id"], {"slot": "0"})
        assert result["step_id"] == "smart_scene"

    assert "remove_slot" not in result["menu_options"]
    assert "reset_smart_scene" in result["menu_options"]

    # save with 2 slots, reopen, then reset back to built-in default
    await _save_from_smart_scene(hass, result["flow_id"])
    assert (
        len(editor_loaded.runtime_data.zones[ZONE_ID].smart_scene_schedules["natural_light"].slots)
        == 2
    )

    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    assert "remove_slot" not in result["menu_options"]
    assert "reset_smart_scene" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "reset_smart_scene"}
    )
    assert result["step_id"] == "smart_scene"
    assert "remove_slot" in result["menu_options"]
    assert "reset_smart_scene" not in result["menu_options"]

    saved = await _save_from_smart_scene(hass, result["flow_id"])
    assert "smart_scene_schedules" not in saved["data"][CONF_ZONES][0]
    assert editor_loaded.runtime_data.zones[ZONE_ID].smart_scene_schedules == {}


async def test_zone_menu_hides_edit_smart_scene_when_none_enabled(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    result = await open_zone_flow(hass, loaded)
    assert "edit_smart_scene" not in result["menu_options"]


async def test_slot_target_closed_union_excludes_effects_and_smart_scenes(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_slot"}
    )
    values = [opt["value"] for opt in schema_field(result, "scene").config["options"]]

    # STANDARD_SCENES, zone's captured_scenes, and all palettes (builtin + custom) are offered
    for key in STANDARD_SCENES:
        assert key in values
    assert "captured:1" in values
    assert "custom:a" in values
    assert "custom:b" in values
    assert "blossom" in values

    # HUE_EFFECTS and SMART_SCENES are strictly excluded
    for effect_key in HUE_EFFECTS:
        assert effect_key not in values
    for smart_key in SMART_SCENES:
        assert smart_key not in values

    # submitting a Hue effect or smart scene is rejected
    for disallowed in ("candle", "golden_hours"):
        with pytest.raises(InvalidData):
            await hass.config_entries.options.async_configure(
                result["flow_id"], {"kind": "time", "time": "14:00", "scene": disallowed}
            )


async def test_delete_guards_block_palette_and_saved_scene_in_use(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    # point natural_light slots to custom:a and captured:1 and save
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    result = await _edit_slot(
        hass, result["flow_id"], 1, {"kind": "time", "time": "07:00", "scene": "custom:a"}
    )
    result = await _edit_slot(
        hass, result["flow_id"], 2, {"kind": "time", "time": "10:00", "scene": "captured:1"}
    )
    await _save_from_smart_scene(hass, result["flow_id"])

    # 1. deleting custom:a via edit_palette -> palette (delete=True) is blocked
    result = await hass.config_entries.options.async_init(editor_loaded.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_palette"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": "custom:a"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scene_type": "dynamic",
            "name": "Warm Glow",
            "colors": [
                {"color": [255, 0, 0], "brightness": 80},
                {"color": [0, 0, 255], "brightness": 80},
            ],
            "speed": 0.5,
            "delete": True,
        },
    )
    assert result["errors"] == {"delete": "scene_in_use"}
    assert "custom:a" in editor_loaded.runtime_data.palettes

    # 2. deleting custom:a via remove_palettes is blocked (even alongside unused custom:b)
    result = await hass.config_entries.options.async_init(editor_loaded.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_palettes"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palettes": ["custom:a", "custom:b"]}
    )
    assert result["errors"] == {"palettes": "scene_in_use"}
    assert "custom:a" in editor_loaded.runtime_data.palettes
    assert "custom:b" in editor_loaded.runtime_data.palettes

    # unused custom:b can still be removed
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palettes": ["custom:b"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "custom:b" not in editor_loaded.runtime_data.palettes

    # 3. deleting captured:1 via edit_captured_scene -> captured_scene (delete=True) is blocked
    result = await open_zone_flow(hass, editor_loaded, "edit_captured_scene")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scene": "captured:1"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Cozy", "delete": True}
    )
    assert result["errors"] == {"delete": "scene_in_use"}

    # reset natural_light and save -> both captured:1 and custom:a can now be deleted
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "reset_smart_scene"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_captured_scene"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scene": "captured:1"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Cozy", "delete": True}
    )
    assert result["step_id"] == "zone"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert editor_loaded.runtime_data.zones[ZONE_ID].captured_scenes == []

    result = await hass.config_entries.options.async_init(editor_loaded.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_palettes"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palettes": ["custom:a"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "custom:a" not in editor_loaded.runtime_data.palettes


async def test_stored_scene_ids_keeps_standard_scenes_in_custom_schedules(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
    transport: FakeTransport,
) -> None:
    # end-to-end save: customize golden_hours slot to "bright", untick "bright" from
    # standard_scenes -> async_remove_scenes must NOT remove "bright" from lamps
    result = await _open_smart_scene(hass, editor_loaded, "golden_hours")
    result = await _edit_slot(
        hass, result["flow_id"], 1, {"kind": "time", "time": "07:00", "scene": "bright"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_scenes"}
    )
    # untick "bright" and "dimmed", keep "relax" and "golden_hours" (drop "natural_light")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": ["golden_hours", "relax"]}
    )
    transport.requests.clear()
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    removed_payloads = {
        payload for _, command, payload in transport.requests if command == CMD_REMOVE_SCENE
    }
    # dimmed (10) was removed, but bright (13) was kept because golden_hours references it
    assert remove_scene_payload(GROUP, STANDARD_SCENES["dimmed"].scene_id) in removed_payloads
    assert remove_scene_payload(GROUP, STANDARD_SCENES["bright"].scene_id) not in removed_payloads


async def test_live_reload_catches_up_active_smart_scene_after_slot_edit(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON)

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        manager: ZhaScenesManager = editor_loaded.runtime_data
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()

        assert manager.zone_record(ZONE_ID).active_key == "natural_light"
        assert manager.zone_record(ZONE_ID).active_kind is SceneKind.SMART
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "energize"
        assert hass.states.get(SELECT).attributes[ATTR_SMART_SCENE_SLOT] == "Energize"

        transport.clear()

        # edit the currently active 07:00 slot (index 1: energize -> bright) and save;
        # OptionsFlowWithReload reloads the entry and B7's deferred catch-up applies "bright"
        result = await _open_smart_scene(hass, editor_loaded, "natural_light")
        result = await _edit_slot(
            hass, result["flow_id"], 1, {"kind": "time", "time": "07:00", "scene": "bright"}
        )
        await _save_from_smart_scene(hass, result["flow_id"])

        # let deferred async_call_later(..., 0, ...) catch-up fire
        freezer.tick(timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    reloaded_manager: ZhaScenesManager = editor_loaded.runtime_data
    record = reloaded_manager.zone_record(ZONE_ID)
    assert record.active_key == "natural_light"
    assert record.active_kind is SceneKind.SMART
    assert record.smart_slot_scene == "bright"
    assert hass.states.get(SELECT).attributes[ATTR_SMART_SCENE_SLOT] == "Bright"
    # group recall command for bright (scene_id=13) was sent by the deferred catch-up
    assert any(
        payload[2] == STANDARD_SCENES["bright"].scene_id
        for _, _, _, payload in transport.group_commands
    )


async def test_unticked_smart_scene_prunes_override_and_allows_delete(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    # customize natural_light to use custom:a and captured:1, then untick natural_light
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    result = await _edit_slot(
        hass, result["flow_id"], 1, {"kind": "time", "time": "07:00", "scene": "custom:a"}
    )
    result = await _edit_slot(
        hass, result["flow_id"], 2, {"kind": "time", "time": "10:00", "scene": "captured:1"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_scenes"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": ["golden_hours", "relax"]}
    )
    # unticking pruned natural_light's override, so captured:1 can be deleted right away
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_captured_scene"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scene": "captured:1"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Cozy", "delete": True}
    )
    assert result["step_id"] == "zone"
    saved = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert saved["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert "smart_scene_schedules" not in saved["data"][CONF_ZONES][0]
    assert editor_loaded.runtime_data.zones[ZONE_ID].smart_scene_schedules == {}

    # re-ticking natural_light restores the clean built-in schedule (no dangling slot keys)
    result = await open_zone_flow(hass, editor_loaded, "zone_scenes")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": ["natural_light", "golden_hours", "relax"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    zone = editor_loaded.runtime_data.zones[ZONE_ID]
    assert zone.smart_scene_schedules == {}
    assert (
        editor_loaded.runtime_data._smart_scenes.resolve_schedule(zone, "natural_light")
        == SMART_SCENES["natural_light"]
    )
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    assert "reset_smart_scene" not in result["menu_options"]


async def test_polar_all_solar_schedule_raises_home_assistant_error(
    editor_loaded: MockConfigEntry,
) -> None:
    manager: ZhaScenesManager = editor_loaded.runtime_data
    manager.zones[ZONE_ID].smart_scene_schedules["natural_light"] = SmartSceneSchedule(
        "natural_light",
        (
            SmartSceneSlot(TimeSlotKind.SUNRISE, "energize"),
            SmartSceneSlot(TimeSlotKind.SUNSET, "relax"),
        ),
        transition=60,
    )
    with (
        patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", return_value=None),
        pytest.raises(HomeAssistantError),
    ):
        await manager.async_activate(ZONE_ID, "natural_light")


async def test_removing_only_fixed_slot_is_rejected(
    hass: HomeAssistant,
    editor_loaded: MockConfigEntry,
) -> None:
    schedule = SmartSceneSchedule(
        "natural_light",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
            SmartSceneSlot(TimeSlotKind.SUNRISE, "read"),
            SmartSceneSlot(TimeSlotKind.SUNSET, "relax"),
        ),
    )
    zone_dict = dict(editor_loaded.options[CONF_ZONES][0])
    zone_dict["smart_scene_schedules"] = {"natural_light": schedule.to_dict()}
    hass.config_entries.async_update_entry(editor_loaded, options={CONF_ZONES: [zone_dict]})

    # removing the only fixed slot leaves solar-only slots and is rejected
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_slot"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"slot": "0"})
    assert result["step_id"] == "remove_slot"
    assert result["errors"] == {"base": "no_fixed_slot"}

    # editing the only fixed slot into a solar slot is also rejected
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    result = await _edit_slot(
        hass, result["flow_id"], 0, {"kind": "sunrise", "offset_minutes": 15, "scene": "energize"}
    )
    assert result["step_id"] == "slot"
    assert result["errors"] == {"base": "no_fixed_slot"}

    # legacy >=26-slot override hides add_slot and can still shrink via remove_slot
    legacy_slots = tuple(
        SmartSceneSlot(TimeSlotKind.TIME, "relax", index // 2, (index % 2) * 30)
        for index in range(26)
    )
    zone_dict["smart_scene_schedules"] = {
        "natural_light": SmartSceneSchedule("natural_light", legacy_slots).to_dict()
    }
    hass.config_entries.async_update_entry(editor_loaded, options={CONF_ZONES: [zone_dict]})
    result = await _open_smart_scene(hass, editor_loaded, "natural_light")
    assert "add_slot" not in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_slot"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"slot": "0"})
    assert result["step_id"] == "smart_scene"
    assert "add_slot" not in result["menu_options"]
