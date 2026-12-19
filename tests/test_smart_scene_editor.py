"""Smart scene schedule editor: model persistence, options flow, guards and live reload."""

from collections.abc import Callable
from unittest.mock import patch

from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.const import SERVICE_TURN_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.zha_scenes.manager import ZhaScenesManager
from custom_components.zha_scenes.models import (
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
)

from .common import (
    fake_astral,
    lamp,
    palette,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID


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
