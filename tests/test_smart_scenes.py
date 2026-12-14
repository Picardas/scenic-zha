"""Smart scenes: activation, slot transitions, mutual stop, tracking, restore and teardown."""

from datetime import UTC, date, datetime, timedelta
import json
import logging
from typing import Any
from unittest.mock import AsyncMock, patch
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
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_connect
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
    get_schema_suggested_value,
)

from custom_components.zha_scenes.builtin import PALETTES_FILE, SMART_SCENES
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
    LampState,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.zha_scenes.select import ATTR_PREVIOUS_OPTION, ATTR_SMART_SCENE_SLOT

from .common import RED, FakeTransport, lamp, palette
from .conftest import GROUP, INTEGRATION, ZONE_ID

SELECT = "select.zone_group_scene"
TRANSLATIONS = PALETTES_FILE.parent / "translations"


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


def _leaf_keys(data: dict[str, Any], prefix: str = "") -> set[str]:
    leaves: set[str] = set()
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            leaves.update(_leaf_keys(value, path))
        else:
            leaves.add(path)
    return leaves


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


def test_translations_leaf_keys_match_en_and_nl() -> None:
    en = json.loads((TRANSLATIONS / "en.json").read_text(encoding="utf-8"))
    nl = json.loads((TRANSLATIONS / "nl.json").read_text(encoding="utf-8"))
    assert _leaf_keys(en) == _leaf_keys(nl)
    assert en["entity"]["select"]["dynamic_scene"]["state_attributes"]["smart_scene_slot"] == {
        "name": "Current schedule scene"
    }
    assert nl["entity"]["select"]["dynamic_scene"]["state_attributes"]["smart_scene_slot"] == {
        "name": "Huidige schemascène"
    }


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
    # scene_label resolves scenes even when not individually offered on the zone
    assert manager.scene_label(zone, "energize") == "Energize"
    assert manager.scene_label(zone, "arise") == "Arise"
    assert manager.scene_label(zone, "captured:1") == "Evening"
    assert manager.scene_label(zone, "candle") == "Candle"
    assert manager.scene_label(zone, "natural_light") == "Natural light"
    assert manager.scene_label(zone, "missing") is None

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


@pytest.mark.parametrize("replacement", ["relax", "captured:1", "custom:a", "candle"])
async def test_mutual_stop_and_failed_replacement_preserves_smart_scene(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
    replacement: str,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data
    manager.zones[ZONE_ID].captured_scenes.append(
        CapturedScene("captured:1", "Evening", 0x20, {lamp(1).ieee: LampState(on=True, level=200)})
    )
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


async def test_untracked_zone_off_clears_at_boundary_without_relighting(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data
    manager.zones[ZONE_ID].track_manual_changes = False

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()
        for n in range(1, 5):
            hass.states.async_set(lamp(n).entity_id, STATE_OFF)
        await hass.async_block_till_done()
        # untracked zone stayed active while off
        assert manager.zone_record(ZONE_ID).active_key == "natural_light"
        _clear_transport(transport)

        fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
        freezer.move_to(fire_10)
        async_fire_time_changed(hass, fire_10)
        await hass.async_block_till_done()

        # boundary tick cleared the zone without sending frames or rescheduling
        assert _no_frames(transport)
        assert manager.zone_record(ZONE_ID).active_key is None
        assert ZONE_ID not in manager._smart_scenes._unsub_timers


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


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_clears_smart_scene_when_all_lamps_off(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 30, tzinfo=UTC))
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_OFF)
    hass_storage[DOMAIN] = _stored(
        {
            "palettes": [],
            STORE_KEY_ZONES: {
                ZONE_ID: {
                    "active_key": "golden_hours",
                    "active_kind": "smart",
                    "smart_slot_scene": "arise",
                }
            },
        }
    )

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        assert await hass.config_entries.async_setup(smart_entry.entry_id)
        await hass.async_block_till_done()

    manager: ZhaScenesManager = smart_entry.runtime_data
    assert _no_frames(transport)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager._smart_scenes._unsub_timers == {}
    assert manager._smart_scenes._unsub_catchups == {}


async def test_unload_and_failed_setup_cancel_timers_and_catchups(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict,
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

    # failed setup after async_restore() cancels deferred catch-up via entry.async_on_unload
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
    with (
        patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral),
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            AsyncMock(side_effect=RuntimeError("platform boom")),
        ),
    ):
        assert not await hass.config_entries.async_setup(smart_loaded.entry_id)
        freezer.tick(timedelta(seconds=1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert _no_frames(transport)


async def test_slot_target_safety_and_tick_failure_resilience(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    manager: ZhaScenesManager = smart_loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    runner = manager._smart_scenes

    # closed slot union rejects effects, smart scenes and missing keys before touching lamps
    for bad_key in ("candle", "golden_hours", "captured:gone"):
        with pytest.raises(HomeAssistantError):
            async with manager._locks[ZONE_ID]:
                await runner.async_apply_slot(
                    zone,
                    "natural_light",
                    SmartSceneSlot(TimeSlotKind.TIME, bad_key, 10, 0),
                )
    assert _no_frames(transport)
    assert manager.zone_record(ZONE_ID).is_default()

    # boundary tick with missing/disallowed slot skips dispatch with a warning and reschedules
    custom_schedule = SmartSceneSchedule(
        "natural_light",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "captured:gone", 10, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 11, 0),
        ),
        transition=60,
    )
    with (
        patch.object(runner, "resolve_schedule", return_value=custom_schedule),
        patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral),
    ):
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()
        _clear_transport(transport)

        with caplog.at_level(logging.WARNING):
            fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
            freezer.move_to(fire_10)
            async_fire_time_changed(hass, fire_10)
            await hass.async_block_till_done()

        assert _no_frames(transport)
        assert manager.zone_record(ZONE_ID).active_key == "natural_light"
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "energize"
        assert "captured:gone" in caplog.text
        assert ZONE_ID in runner._unsub_timers

        # boundary tick TransportError logs warning, keeps smart schedule alive, and reschedules
        with (
            patch.object(
                manager, "_dispatch_activation", AsyncMock(side_effect=TransportError("busy"))
            ),
            caplog.at_level(logging.WARNING),
        ):
            fire_11 = datetime(2026, 4, 15, 10, 59, 0, tzinfo=UTC)
            freezer.move_to(fire_11)
            async_fire_time_changed(hass, fire_11)
            await hass.async_block_till_done()

        assert manager.zone_record(ZONE_ID).active_key == "natural_light"
        assert ZONE_ID in runner._unsub_timers
        assert "failed to apply slot relax" in caplog.text


async def test_options_flow_smart_scenes_selection_and_persistence(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
) -> None:
    result = await hass.config_entries.options.async_init(smart_loaded.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_zone"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"zone": ZONE_ID})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_scenes"}
    )
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == [
        "natural_light",
        "golden_hours",
        "relax",
        "candle",
        "custom:a",
    ]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scenes": ["natures_colours", "natural_light", "relax"]},
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # canonical SMART_SCENE_KEYS order
    assert result["data"][CONF_ZONES][0]["smart_scenes"] == ["natural_light", "natures_colours"]
    await hass.async_block_till_done()
    assert set(SMART_SCENES) == {"natural_light", "golden_hours", "natures_colours"}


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


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_clears_unticked_smart_scene(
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
    # natures_colours is omitted from smart_entry's smart_scenes list
    hass_storage[DOMAIN] = _stored(
        {
            "palettes": [],
            STORE_KEY_ZONES: {
                ZONE_ID: {
                    "active_key": "natures_colours",
                    "active_kind": "smart",
                    "smart_slot_scene": "blossom",
                }
            },
        }
    )

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        assert await hass.config_entries.async_setup(smart_entry.entry_id)
        await hass.async_block_till_done()

    manager: ZhaScenesManager = smart_entry.runtime_data
    assert _no_frames(transport)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager.zone_record(ZONE_ID).previous_key == "natures_colours"
    assert manager._smart_scenes._unsub_timers == {}
    assert manager._smart_scenes._unsub_catchups == {}


async def test_smart_to_smart_replacement_updates_slot_and_timer(
    hass: HomeAssistant,
    smart_loaded: MockConfigEntry,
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

        await manager.async_activate(ZONE_ID, "golden_hours")
        await hass.async_block_till_done()

    record = manager.zone_record(ZONE_ID)
    assert record.active_key == "golden_hours"
    assert record.active_kind is SceneKind.SMART
    assert record.smart_slot_scene == "arise"
    assert slot_signals == ["arise"]
    assert ZONE_ID in manager._smart_scenes._unsub_timers
    select_state = hass.states.get(SELECT)
    assert select_state.state == "Golden hours"
    assert select_state.attributes[ATTR_PREVIOUS_OPTION] == "Natural light"
    assert select_state.attributes[ATTR_SMART_SCENE_SLOT] == "Arise"


async def test_stale_boundary_tick_after_clock_jump_catches_up(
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
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "energize"
        _clear_transport(transport)

        # suspend / jump clock past sunset (18:00) into relax (20:00..22:00) before firing timer
        freezer.move_to(datetime(2026, 4, 15, 20, 30, tzinfo=UTC))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    assert manager.zone_record(ZONE_ID).smart_slot_scene == "relax"
    assert len(transport.group_commands) == 1
    assert ZONE_ID in manager._smart_scenes._unsub_timers
