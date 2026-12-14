"""Smart scenes: activation, slot transitions, mutual stop, tracking, restore and teardown."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import ATTR_XY_COLOR, DOMAIN as LIGHT_DOMAIN
from homeassistant.components.select import ATTR_OPTION, SERVICE_SELECT_OPTION
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_connect
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.zha_scenes.const import (
    CONF_ZONES,
    DOMAIN,
    SIGNAL_SMART_SCENE_SLOT,
    SIGNAL_ZONE_ACTIVATED,
)
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.manager import STORE_KEY_ZONES, OfferedScene, ZhaScenesManager
from custom_components.zha_scenes.models import (
    CapturedScene,
    SceneKind,
)
from custom_components.zha_scenes.select import ATTR_PREVIOUS_OPTION, ATTR_SMART_SCENE_SLOT

from .common import RED, FakeTransport, lamp, palette
from .conftest import GROUP, INTEGRATION, ZONE_ID

SELECT = "select.zone_group_scene"


def _stored(data: dict[str, Any]) -> dict[str, Any]:
    return {"version": 1, "minor_version": 2, "key": DOMAIN, "data": data}


def _no_frames(transport: FakeTransport) -> bool:
    return not (
        transport.requests
        or transport.signify_requests
        or transport.groupcasts
        or transport.unicasts
        or transport.commands
        or transport.group_commands
        or transport.signify_commands
        or transport.signify_group_commands
    )


def _clear_transport(transport: FakeTransport) -> None:
    transport.requests.clear()
    transport.signify_requests.clear()
    transport.groupcasts.clear()
    transport.unicasts.clear()
    transport.commands.clear()
    transport.group_commands.clear()
    transport.signify_commands.clear()
    transport.signify_group_commands.clear()


def _fake_astral(
    hass: HomeAssistant, event: str, day: date | datetime | None = None
) -> datetime | None:
    target = day.date() if isinstance(day, datetime) else (day or date(2026, 4, 15))
    hour = 6 if event == "sunrise" else 18
    return datetime(target.year, target.month, target.day, hour, 0, tzinfo=UTC)


@pytest.fixture
def smart_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Entry with smart scenes enabled and no standard scenes individually offered."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "clusters": [],
                    "smart_scenes": ["natural_light", "golden_hours"],
                    "standard_scenes": ["relax"],
                    "effects": ["candle"],
                    "palettes": ["custom:a"],
                }
            ]
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def smart_loaded(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
) -> MockConfigEntry:
    """Set up smart_entry in UTC with deterministic astral times and mocked light services."""
    hass.config.time_zone = "UTC"
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        assert await hass.config_entries.async_setup(smart_entry.entry_id)
        smart_entry.runtime_data.async_update_palettes([palette("custom:a")])
        await hass.async_block_till_done()
    return smart_entry


async def test_smart_scene_activation_order_signal_and_select_attribute(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data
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
    slot_signals: list[str | None] = []
    async_dispatcher_connect(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), slot_signals.append)

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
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


async def test_smart_scene_palette_slot_recalls_statically(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data
    assert manager.zone_record(ZONE_ID).dynamic_preference is True

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        await manager.async_activate(ZONE_ID, "golden_hours")
        await hass.async_block_till_done()

    record = manager.zone_record(ZONE_ID)
    assert record.active_key == "golden_hours"
    assert record.active_kind is SceneKind.SMART
    assert record.smart_slot_scene == "arise"
    # palette slot is recalled statically without changing dynamic_preference
    assert record.dynamic is False
    assert record.dynamic_preference is True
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
    manager: ZhaScenesManager = smart_loaded.runtime_data
    activated: list[str] = []
    slot_signals: list[str | None] = []
    async_dispatcher_connect(
        hass, SIGNAL_ZONE_ACTIVATED.format(ZONE_ID), lambda key, _ctx: activated.append(key)
    )
    async_dispatcher_connect(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), slot_signals.append)

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        await manager.async_activate(ZONE_ID, "natural_light", brightness=120)
        await hass.async_block_till_done()
        assert activated == ["natural_light"]
        assert manager.zone_record(ZONE_ID).brightness == 120
        scene_entity = hass.states.get("scene.zone_group_natural_light")
        assert scene_entity is not None
        initial_scene_state = scene_entity.state
        _clear_transport(transport)

        # fire lead-in boundary for 10:00 concentrate at 09:59:00 UTC (60s = 600 tenths)
        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()

        record = manager.zone_record(ZONE_ID)
        assert record.active_key == "natural_light"
        assert record.active_kind is SceneKind.SMART
        assert record.smart_slot_scene == "concentrate"
        # brightness resets to native slot level on boundary tick
        assert record.brightness is None
        # emit_activated=False leaves scene timestamp and SIGNAL_ZONE_ACTIVATED untouched
        assert activated == ["natural_light"]
        assert hass.states.get("scene.zone_group_natural_light").state == initial_scene_state
        assert slot_signals == ["energize", "concentrate"]
        assert hass.states.get(SELECT).attributes[ATTR_SMART_SCENE_SLOT] == "Concentrate"
        # standard recall group command carries group(2B) + scene_id(15, 1B) + transition(600, 2B)
        assert len(transport.group_commands) == 1
        _, _, _, payload = transport.group_commands[0]
        assert payload[2] == 15
        assert int.from_bytes(payload[3:5], "little") == 600

        # next boundary (18:00 sunset -> read at 17:59:00) was automatically armed
        _clear_transport(transport)
        fire_sunset = datetime(2026, 4, 15, 17, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_sunset)
        async_fire_time_changed(hass, fire_sunset)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "read"
        assert slot_signals == ["energize", "concentrate", "read"]
        assert hass.states.get(SELECT).attributes[ATTR_SMART_SCENE_SLOT] == "Read"


@pytest.mark.parametrize("replacement", ["relax", "candle"])
async def test_mutual_stop_and_failed_replacement_preserves_smart_scene(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
    replacement: str,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data
    slot_signals: list[str | None] = []
    async_dispatcher_connect(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), slot_signals.append)

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()
        slot_signals.clear()

        # a failing replacement must NOT stop the smart scene or its timer
        with (
            patch.object(
                manager, "_dispatch_activation", AsyncMock(side_effect=TransportError("down"))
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
        _clear_transport(transport)
        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()
        assert _no_frames(transport)


async def test_manual_change_clearing_stops_smart_scene_timer(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data
    slot_signals: list[str | None] = []
    async_dispatcher_connect(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), slot_signals.append)

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()
        slot_signals.clear()

        # external colour service call clears the zone and stops the boundary timer
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: lamp(1).entity_id, ATTR_XY_COLOR: RED.xy},
            blocking=True,
        )
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key is None
        assert slot_signals == [None]
        assert ZONE_ID not in manager._smart_scenes._unsub_timers
        select_state = hass.states.get(SELECT)
        assert select_state.state == STATE_UNKNOWN
        assert ATTR_SMART_SCENE_SLOT not in select_state.attributes
        assert select_state.attributes[ATTR_PREVIOUS_OPTION] == "Natural light"

        _clear_transport(transport)
        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()
        assert _no_frames(transport)


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_same_slot_sends_zero_frames_and_arms_next_boundary(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON)
    hass_storage[DOMAIN] = _stored(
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

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        assert await hass.config_entries.async_setup(smart_entry.entry_id)
        await hass.async_block_till_done()
        assert _no_frames(transport)
        select_state = hass.states.get(SELECT)
        assert select_state.state == "Natural light"
        assert select_state.attributes[ATTR_SMART_SCENE_SLOT] == "Energize"

        # next boundary fires cleanly
        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()
        assert smart_entry.runtime_data.zone_record(ZONE_ID).smart_slot_scene == "concentrate"
        assert len(transport.group_commands) == 1


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_changed_slot_zero_sync_frames_then_deferred_catchup(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 30, tzinfo=UTC))
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON)
    hass_storage[DOMAIN] = _stored(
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

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        manager = await ZhaScenesManager.async_load(hass, smart_entry)
        await manager.async_restore()
        # strictly zero frames during async_restore(); catch-up is deferred
        assert _no_frames(transport)
        assert ZONE_ID in manager._smart_scenes._unsub_catchups

        # let deferred async_call_later(0) fire
        freezer.tick(timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

        assert manager.zone_record(ZONE_ID).smart_slot_scene == "concentrate"
        assert len(transport.group_commands) == 1
        assert ZONE_ID in manager._smart_scenes._unsub_timers
        manager.async_stop_tracking()


async def test_unload_cancels_the_timers(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()
        assert ZONE_ID in manager._smart_scenes._unsub_timers

        # unloading cancels all boundary timers
        assert await hass.config_entries.async_unload(smart_loaded.entry_id)
        await hass.async_block_till_done()
        assert manager._smart_scenes._unsub_timers == {}

        _clear_transport(transport)
        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()
        assert _no_frames(transport)


async def test_solar_for_day_resolves_by_local_calendar_date(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
) -> None:
    runner = smart_loaded.runtime_data._smart_scenes
    day = date(2026, 6, 21)

    for lat, lon, zone_name in (
        (34.05, -118.24, "America/Los_Angeles"),
        (1.87, -157.43, "Pacific/Kiritimati"),
    ):
        hass.config.latitude = lat
        hass.config.longitude = lon
        hass.config.time_zone = zone_name
        tz = ZoneInfo(zone_name)
        sunrise_utc, sunset_utc = runner._solar_for_day(day)
        assert sunrise_utc is not None
        assert sunset_utc is not None
        assert sunrise_utc.astimezone(tz).date() == day
        assert sunset_utc.astimezone(tz).date() == day
