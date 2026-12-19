"""Own Scenes: a scene started on one lamp, until the next room scene press."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.zha_scenes.const import SIGNAL_PLAYBACK_UPDATED
from custom_components.zha_scenes.manager import STORE_KEY_LAMP_SCENES
from custom_components.zha_scenes.models import (
    LampScene,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.zha_scenes.protocol import (
    CLUSTER_SCENES,
    CMD_RECALL_SCENE,
    dynamic_palette_payload,
    recall_scene_payload,
)

from .common import BLUE, GREEN, RED, FakeTransport, capture_signal, fake_astral, lamp
from .conftest import GROUP, INTEGRATION, ZONE_ID

LAMP = lamp(1)
OTHER_ZONE_ID = str(GROUP + 1)
COLORS = [RED.xy, GREEN.xy, BLUE.xy]
SAVED = {
    "key": "captured:a",
    "name": "Evening",
    "scene_id": 0x20,
    "lamps": {LAMP.ieee: {"on": True, "level": 200, "xy": [0.5, 0.4]}},
}
ENTITY_ID = LAMP.entity_id


@pytest.fixture
def entry(make_entry: Any) -> MockConfigEntry:
    """Return the entry with the room and a second room that holds the same lamps."""
    room = {
        "group_id": GROUP,
        "entity_id": "light.zone_group",
        "clusters": [],
        "palettes": ["custom:a", "custom:b"],
        "effects": ["candle"],
        "smart_scenes": ["natural_light"],
        "captured_scenes": [SAVED],
    }
    return make_entry(zones=[room, {**room, "group_id": GROUP + 1, "captured_scenes": []}])


def _frame_targets(transport: FakeTransport) -> set[str]:
    """Return the lamps that got a unicast frame."""
    return {
        ieee
        for frames in (
            transport.requests,
            transport.signify_requests,
            transport.unicasts,
            transport.commands,
            transport.signify_commands,
        )
        for ieee, *_ in frames
    }


@pytest.mark.parametrize(
    "key",
    ["relax", "captured:a", "custom:a", "candle"],
    ids=["standard", "saved", "palette", "effect"],
)
async def test_start_lamp_scene(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport, key: str
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
    signals = capture_signal(hass, SIGNAL_PLAYBACK_UPDATED)
    await manager.async_activate(ZONE_ID, "relax")
    await manager.async_activate(OTHER_ZONE_ID, "read")
    transport.clear()

    await manager.async_start_lamp_scene(ZONE_ID, ENTITY_ID, key)

    # one lamp by unicast, nothing to its siblings
    assert _frame_targets(transport) == {LAMP.ieee}
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.signify_group_commands == []
    if key == "custom:a":
        assert transport.unicasts == [
            (LAMP.ieee, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5))
        ]
    # the room and the room that shares the lamp show nothing
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager.zone_record(OTHER_ZONE_ID).active_key is None
    assert manager.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, key)}
    assert len(signals) == 1


@pytest.mark.parametrize(("lamp_state", "sent"), [("on", {LAMP.ieee}), ("off", set())])
async def test_lamp_24hr_scene_follows_schedule(
    lamp_state: str,
    sent: set[str],
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    await hass.config.async_set_time_zone("UTC")
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        await manager.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "natural_light")
        assert manager.zone_record(ZONE_ID).active_key is None
        hass.states.async_set(ENTITY_ID, lamp_state)
        transport.clear()

        # the lead-in of the 10:00 slot fires at 09:59
        fire = datetime(2026, 4, 15, 9, 59, tzinfo=UTC)
        freezer.move_to(fire)
        async_fire_time_changed(hass, fire)
        await hass.async_block_till_done()

    assert _frame_targets(transport) == sent
    assert transport.groupcasts == []
    assert transport.group_commands == []
    # a lamp that is off is left alone, and the next boundary is still armed
    assert LAMP.ieee in manager._smart_scenes._unsub_lamp_timers

    manager.async_clear_zone(ZONE_ID)
    await manager.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
    assert manager._smart_scenes._unsub_lamp_timers == {}


@pytest.mark.parametrize("kind", ["24hr", "saved"])
async def test_deleting_scene_drops_lamp_scene(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport, kind: str
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
    await hass.config.async_set_time_zone("UTC")
    schedule = SmartSceneSchedule(
        key="custom:day",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "candle", 0, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 12, 0),
        ),
    )
    await manager.async_save_custom_smart_scene(ZONE_ID, schedule, add_to_zone=True)
    key = schedule.key if kind == "24hr" else "captured:a"
    await manager.async_start_lamp_scene(ZONE_ID, ENTITY_ID, key)
    assert manager.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, key)}

    if kind == "24hr":
        await manager.async_delete_custom_smart_scene(key)
    else:
        await manager.async_delete_captured_scene(ZONE_ID, key)

    assert manager.lamp_scenes == {}
    assert manager._smart_scenes._unsub_lamp_timers == {}


async def test_room_scene_clears_lamp_scenes(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
    await manager.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
    assert manager.lamp_scenes

    await manager.async_activate(ZONE_ID, "read")

    assert manager.lamp_scenes == {}


async def test_lamp_pause_play_and_reload(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict[str, Any],
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
    await manager.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "custom:a")
    signals = capture_signal(hass, SIGNAL_PLAYBACK_UPDATED)
    transport.clear()

    await manager.async_set_playing(ZONE_ID, playing=False, entity_id=ENTITY_ID)

    assert transport.commands == [
        (LAMP.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert manager.lamp_scenes[LAMP.ieee].paused is True
    assert len(signals) == 1

    await manager.async_save()
    assert hass_storage["zha_scenes"]["data"][STORE_KEY_LAMP_SCENES] == {
        LAMP.ieee: {"zone_id": ZONE_ID, "key": "custom:a", "paused": True}
    }
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    manager = loaded.runtime_data
    assert manager.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, "custom:a", paused=True)}

    transport.clear()
    await manager.async_set_playing(ZONE_ID, playing=True, entity_id=ENTITY_ID)

    assert transport.unicasts == [(LAMP.ieee, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5))]
    assert transport.groupcasts == []
    assert manager.lamp_scenes[LAMP.ieee].paused is False

    # a lamp without a moving scene has nothing to pause
    await manager.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
    with pytest.raises(HomeAssistantError):
        await manager.async_set_playing(ZONE_ID, playing=False, entity_id=ENTITY_ID)
