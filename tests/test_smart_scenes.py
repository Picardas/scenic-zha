"""Smart scenes: activation, slot transitions, mutual stop, tracking, restore and teardown."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import ATTR_XY_COLOR, DOMAIN as LIGHT_DOMAIN
from homeassistant.components.select import ATTR_OPTION, SERVICE_SELECT_OPTION
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.scenic_zha.const import (
    DOMAIN,
    SIGNAL_SMART_SCENE_SLOT,
    SIGNAL_ZONE_ACTIVATED,
)
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.library import OfferedScene
from custom_components.scenic_zha.manager import STORE_KEY_ZONES, ScenicZhaManager
from custom_components.scenic_zha.models import CapturedScene, SceneKind
from custom_components.scenic_zha.select import ATTR_PREVIOUS_OPTION, ATTR_SMART_SCENE_SLOT
from custom_components.scenic_zha.smart_scenes import SmartSceneRunner

from .common import (
    RED,
    SELECT,
    ZONE_ID,
    FakeTransport,
    capture_signal,
    lamp,
    open_manager,
    palette,
    stored_data,
)


async def test_smart_scene_activation_order_palette_slot_and_select_attribute(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager: ScenicZhaManager = smart_loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    zone.captured_scenes.append(CapturedScene("captured:1", "Evening", 0x20, {}))

    # Smart -> Standard -> Saved -> Effects -> Palettes
    assert manager.zone_ordered_scenes(zone) == [
        OfferedScene(SceneKind.SMART, "natural_light", "Natural light"),
        OfferedScene(SceneKind.SMART, "golden_hours", "Golden hours"),
        OfferedScene(SceneKind.STANDARD, "relax", "Relax"),
        OfferedScene(SceneKind.SAVED, "captured:1", "Evening", "Evening"),
        OfferedScene(SceneKind.EFFECT, "candle", "Candle"),
        OfferedScene(SceneKind.PALETTE, "custom:a", "custom:a", "custom:a"),
    ]
    slot_signals = capture_signal(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID))

    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: SELECT, ATTR_OPTION: "Natural light"},
        blocking=True,
    )
    await hass.async_block_till_done()

    record = manager.zone_record(ZONE_ID)
    assert record.active_key == "natural_light"
    assert record.active_kind is SceneKind.SMART
    assert record.smart_slot_scene == "energize"
    assert slot_signals == ["energize"]

    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "Natural light"
    # "energize" is not in zone.standard_scenes yet still resolves its translated label
    assert state.attributes[ATTR_SMART_SCENE_SLOT] == "Energize"

    # Palette slot in golden_hours recalls statically.
    transport.clear()
    await manager.async_activate(ZONE_ID, "golden_hours")
    await hass.async_block_till_done()
    record = manager.zone_record(ZONE_ID)
    assert record.active_key == "golden_hours"
    assert record.active_kind is SceneKind.SMART
    assert record.smart_slot_scene == "arise"
    assert record.dynamic is False
    assert transport.groupcasts == []
    assert len(transport.group_commands) == 1
    assert hass.states.get(SELECT).attributes[ATTR_SMART_SCENE_SLOT] == "Arise"


async def test_boundary_tick_transitions_resets_brightness_and_skips_activated_signal(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ScenicZhaManager = smart_loaded.runtime_data
    activated = capture_signal(hass, SIGNAL_ZONE_ACTIVATED.format(ZONE_ID))
    slot_signals = capture_signal(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID))

    await manager.async_activate(ZONE_ID, "natural_light", brightness=120)
    await hass.async_block_till_done()
    assert [key for key, _ in activated] == ["natural_light"]
    assert manager.zone_record(ZONE_ID).brightness == 120
    scene_entity = hass.states.get("scene.zone_group_natural_light")
    assert scene_entity is not None
    initial_scene_state = scene_entity.state
    transport.clear()

    # fire lead-in boundary for 10:00 concentrate at 09:59:00 UTC (60s = 600 tenths)
    fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
    freezer.move_to(fire_10)
    async_fire_time_changed(hass, fire_10)
    await hass.async_block_till_done()

    record = manager.zone_record(ZONE_ID)
    assert record.active_key == "natural_light"
    assert record.active_kind is SceneKind.SMART
    assert record.smart_slot_scene == "concentrate"
    assert record.brightness is None
    assert [key for key, _ in activated] == ["natural_light"]
    assert hass.states.get("scene.zone_group_natural_light").state == initial_scene_state
    assert slot_signals == ["energize", "concentrate"]
    assert hass.states.get(SELECT).attributes[ATTR_SMART_SCENE_SLOT] == "Concentrate"
    assert len(transport.group_commands) == 1
    _, _, _, payload = transport.group_commands[0]
    assert payload[2] == 15
    assert int.from_bytes(payload[3:5], "little") == 600

    # next boundary (18:00 sunset -> read at 17:59:00) was automatically armed
    transport.clear()
    fire_sunset = datetime(2026, 4, 15, 17, 59, 0, tzinfo=UTC)
    freezer.move_to(fire_sunset)
    async_fire_time_changed(hass, fire_sunset)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).smart_slot_scene == "read"
    assert slot_signals == ["energize", "concentrate", "read"]
    assert len(transport.group_commands) == 1
    assert hass.states.get(SELECT).attributes[ATTR_SMART_SCENE_SLOT] == "Read"


@pytest.mark.usefixtures("zha")
async def test_slot_change_skips_only_lamps_switched_off_by_hand(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    async with open_manager(hass, smart_entry, palettes=[palette("custom:a")]) as manager:
        for left_off_by_slot in (False, True):
            freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
            await manager.async_activate(ZONE_ID, "natural_light")
            await hass.async_block_till_done()
            for n in range(1, 5):
                hass.states.async_set(lamp(n).entity_id, STATE_ON)
            hass.states.async_set(lamp(1).entity_id, STATE_OFF)
            transport.clear()
            expected_on = manager.tracker.expected_on(ZONE_ID)
            if left_off_by_slot:
                expected_on = expected_on - {lamp(1).entity_id}
            with patch.object(manager.tracker, "expected_on", return_value=expected_on):
                fire = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
                freezer.move_to(fire)
                async_fire_time_changed(hass, fire)
                await hass.async_block_till_done()
            assert manager.zone_record(ZONE_ID).smart_slot_scene == "concentrate"
            # the lamp the last slot left off gets the new slot with the group; one switched off
            # by hand is left alone
            assert len(transport.group_commands) == int(left_off_by_slot)
            assert {ieee for ieee, *_ in transport.commands} == (
                set() if left_off_by_slot else {lamp(n).ieee for n in range(2, 5)}
            )


@pytest.mark.usefixtures("zha")
async def test_failed_slot_change_is_retried_once(
    hass: HomeAssistant, smart_entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    async with open_manager(hass, smart_entry, palettes=[palette("custom:a")]) as manager:
        runner = manager._smart_scenes
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()

        fail = AsyncMock(side_effect=HomeAssistantError("lamp unreachable"))
        with patch.object(runner, "async_apply_slot", fail):
            fire = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
            freezer.move_to(fire)
            async_fire_time_changed(hass, fire)
            await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "energize"

        retry = datetime(2026, 4, 15, 9, 59, 31, tzinfo=UTC)
        freezer.move_to(retry)
        async_fire_time_changed(hass, retry)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "concentrate"


async def test_mutual_stop_and_failed_replacement_preserves_smart_scene(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    replacement = "relax"
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ScenicZhaManager = smart_loaded.runtime_data
    slot_signals = capture_signal(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID))

    await manager.async_activate(ZONE_ID, "natural_light")
    await hass.async_block_till_done()
    slot_signals.clear()

    # a failing replacement must NOT stop the smart scene or its timer
    with (
        patch.object(
            manager.activation,
            "_dispatch_activation",
            AsyncMock(side_effect=TransportError("down")),
        ),
        pytest.raises(HomeAssistantError),
    ):
        await manager.async_activate(ZONE_ID, replacement)
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"
    assert manager.zone_record(ZONE_ID).active_kind is SceneKind.SMART
    assert slot_signals == []
    assert ZONE_ID in manager._smart_scenes._unsub_timers

    # a successful replacement stops the smart scene and clears smart_scene_slot
    await manager.async_activate(ZONE_ID, replacement)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == replacement
    assert manager.zone_record(ZONE_ID).smart_slot_scene is None
    assert slot_signals == [None]
    assert ZONE_ID not in manager._smart_scenes._unsub_timers

    select_state = hass.states.get(SELECT)
    assert ATTR_SMART_SCENE_SLOT not in select_state.attributes
    assert select_state.attributes[ATTR_PREVIOUS_OPTION] == "Natural light"

    # advancing past the old 09:59 boundary sends nothing
    transport.clear()
    fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
    freezer.move_to(fire_10)
    async_fire_time_changed(hass, fire_10)
    await hass.async_block_till_done()
    assert not transport.sent


async def test_stop_or_unload_cancels_smart_scene_timer(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager: ScenicZhaManager = smart_loaded.runtime_data
    slot_signals = capture_signal(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID))

    for how in ("manual_change", "unload"):
        freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()
        slot_signals.clear()
        assert ZONE_ID in manager._smart_scenes._unsub_timers

        if how == "manual_change":
            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: lamp(1).entity_id, ATTR_XY_COLOR: RED.xy},
                blocking=True,
            )
            await hass.async_block_till_done()
            assert manager.zone_record(ZONE_ID).active_key is None
            assert slot_signals == [None]
            select_state = hass.states.get(SELECT)
            assert select_state.state == STATE_UNKNOWN
            assert ATTR_SMART_SCENE_SLOT not in select_state.attributes
            assert select_state.attributes[ATTR_PREVIOUS_OPTION] == "Natural light"
        else:
            assert await hass.config_entries.async_unload(smart_loaded.entry_id)
            await hass.async_block_till_done()

        assert ZONE_ID not in manager._smart_scenes._unsub_timers
        transport.clear()
        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()
        assert not transport.sent


@pytest.mark.usefixtures("zha", "group_device")
@pytest.mark.parametrize("same_slot", [True, False], ids=["same_slot", "changed_slot"])
async def test_restore_sends_zero_sync_frames_then_arms_or_catches_up(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
    same_slot: bool,
) -> None:
    freezer.move_to(
        datetime(2026, 4, 15, 9 if same_slot else 10, 50 if same_slot else 30, tzinfo=UTC)
    )
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON)
    hass_storage[DOMAIN] = stored_data(
        {
            "palettes": [],
            STORE_KEY_ZONES: {
                ZONE_ID: {
                    "active_key": "natural_light",
                    "active_kind": "smart",
                    "smart_slot_scene": "energize",
                }
            },
        }
    )

    if same_slot:
        assert await hass.config_entries.async_setup(smart_entry.entry_id)
        await hass.async_block_till_done()
        assert not transport.sent
        select_state = hass.states.get(SELECT)
        assert select_state.state == "Natural light"
        assert select_state.attributes[ATTR_SMART_SCENE_SLOT] == "Energize"
        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()
        manager = smart_entry.runtime_data
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "concentrate"
        assert len(transport.group_commands) == 1
        assert ZONE_ID in manager._smart_scenes._unsub_timers
    else:
        async with open_manager(hass, smart_entry, restore=True) as manager:
            assert not transport.sent
            assert ZONE_ID in manager._smart_scenes._unsub_catchups
            freezer.tick(timedelta(seconds=1))
            async_fire_time_changed(hass)
            await hass.async_block_till_done()
            assert manager.zone_record(ZONE_ID).smart_slot_scene == "concentrate"
            assert len(transport.group_commands) == 1
            assert ZONE_ID in manager._smart_scenes._unsub_timers


def test_solar_for_day_resolves_by_local_calendar_date() -> None:
    day = date(2026, 6, 21)
    config = SimpleNamespace(latitude=0.0, longitude=0.0, elevation=0.0, time_zone="UTC")
    runner = SmartSceneRunner(SimpleNamespace(config=config), Mock())  # type: ignore[arg-type]

    for lat, lon, zone_name in (
        (34.05, -118.24, "America/Los_Angeles"),
        (1.87, -157.43, "Pacific/Kiritimati"),
    ):
        config.latitude = lat
        config.longitude = lon
        config.time_zone = zone_name
        tz = ZoneInfo(zone_name)
        sunrise_utc, sunset_utc = runner._solar_for_day(day)
        assert sunrise_utc is not None
        assert sunset_utc is not None
        assert sunrise_utc.astimezone(tz).date() == day
        assert sunset_utc.astimezone(tz).date() == day


@pytest.mark.usefixtures("zha")
async def test_lamp_tick_early_fire_and_stale_generation_guard(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Early lamp ticks arm the next boundary; stale queued ticks preserve restarted timers."""
    ieee = lamp(1).ieee
    boundary = datetime(2026, 4, 15, 9, 59, tzinfo=UTC)
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    async with open_manager(hass, smart_entry, palettes=[palette("custom:a")]) as manager:
        runner = manager._smart_scenes
        await manager.lamp_controller.async_start_lamp_scene(
            ZONE_ID, lamp(1).entity_id, "natural_light"
        )
        # Early fire moves the lamp on and re-arms past the boundary.
        freezer.move_to(boundary - timedelta(milliseconds=5))
        await runner._async_handle_lamp_tick(ZONE_ID, "natural_light", ieee, boundary)
        assert transport.sent
        transport.clear()
        freezer.move_to(boundary)
        async_fire_time_changed(hass, boundary)
        await hass.async_block_till_done()
        assert not transport.sent

        # A stale queued lamp tick exits without overwriting a freshly restarted timer.
        freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
        await manager.lamp_controller.async_start_lamp_scene(
            ZONE_ID, lamp(1).entity_id, "natural_light"
        )
        stale_gen = runner._lamp_generations[ieee]
        transport.clear()

        async with manager._locks[ZONE_ID]:
            stale = hass.async_create_task(
                runner._async_handle_lamp_tick(
                    ZONE_ID, "natural_light", ieee, boundary, generation=stale_gen
                )
            )
            await asyncio.sleep(0)
            runner.start_lamp(manager.zones[ZONE_ID], "natural_light", ieee)
            restarted_timer = runner._unsub_lamp_timers[ieee]
            restarted_gen = runner._lamp_generations[ieee]
        await stale

        assert restarted_gen > stale_gen
        assert runner._unsub_lamp_timers[ieee] is restarted_timer
        assert not transport.sent
