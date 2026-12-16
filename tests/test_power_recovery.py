"""Smart scene power recovery: ZDO announce, unavailable->on fallback, suppression and retry."""

import asyncio
from collections.abc import Callable, Collection, Coroutine, Generator
from datetime import UTC, date, datetime, timedelta
import logging
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_RESTORED,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, ServiceCall, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util.color import color_temperature_mired_to_kelvin
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed, async_mock_service

from custom_components.zha_scenes import engine as engine_module
from custom_components.zha_scenes.const import (
    CONF_ZONES,
    DOMAIN,
    SIGNAL_SMART_SCENE_SLOT,
    SIGNAL_ZONE_CLEARED,
)
from custom_components.zha_scenes.engine import SceneCache, SceneEngine, TransportError
from custom_components.zha_scenes.manager import STORE_KEY_ZONES, ZhaScenesManager
from custom_components.zha_scenes.models import (
    CapturedScene,
    Lamp,
    LampKind,
    LampState,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
)
from custom_components.zha_scenes.protocol import (
    CLUSTER_LEVEL,
    CLUSTER_SCENES,
    CMD_ENHANCED_ADD_SCENE,
    CMD_MOVE_TO_LEVEL,
    CMD_RECALL_SCENE,
    CMD_STORE_SCENE,
    STATUS_INSUFFICIENT_SPACE,
    StaticSceneContent,
    hue_recall_payload,
    level_from_percent,
    move_to_level_payload,
    recall_scene_payload,
)
from custom_components.zha_scenes.smart_scenes import (
    CATCHUP_DEBOUNCE_SECONDS,
    CATCHUP_RETRY_DELAY,
    CATCHUP_SUPPRESS_SECONDS,
    CATCHUP_TRANSITION_SECONDS,
)
from custom_components.zha_scenes.tracker import ExpectedColor

from .common import (
    BLUE,
    FEATURES_GRADIENT,
    GREEN,
    PALETTE_GRADIENT,
    RED,
    FakeTransport,
    lamp,
    palette,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID

SETTLED = timedelta(seconds=5)


class AnnounceBus:
    """Fake ZDO device_announce subscription bus for testing recovery triggers."""

    def __init__(self) -> None:
        self.subscriptions: list[tuple[frozenset[str], Callable[[str], None]]] = []
        self.unsub_calls = 0

    def listen(
        self,
        hass: HomeAssistant,
        ieees: Collection[str],
        on_announce: Callable[[str], None],
    ) -> CALLBACK_TYPE:
        entry = (frozenset(ieees), on_announce)
        self.subscriptions.append(entry)
        active = True

        def _unsub() -> None:
            nonlocal active
            if not active:
                return
            active = False
            self.unsub_calls += 1
            if entry in self.subscriptions:
                self.subscriptions.remove(entry)

        return _unsub

    def announce(self, ieee: str) -> None:
        """Fire a ZDO device_announce synchronously for `ieee`."""
        for ieees, handler in list(self.subscriptions):
            if ieee in ieees:
                handler(ieee)


def _fake_astral(
    hass: HomeAssistant, event: str, day: date | datetime | None = None
) -> datetime | None:
    target = day.date() if isinstance(day, datetime) else (day or date(2026, 4, 15))
    hour = 6 if event == "sunrise" else 18
    return datetime(target.year, target.month, target.day, hour, 0, tzinfo=UTC)


def _stored(data: dict[str, Any]) -> dict[str, Any]:
    return {"version": 1, "minor_version": 2, "key": DOMAIN, "data": data}


def _retry_sleep(
    started: asyncio.Event,
    release: asyncio.Event | None = None,
) -> Callable[[float], Coroutine[Any, Any, None]]:
    """Pause only on CATCHUP_RETRY_DELAY so real asyncio.sleep(0) yields stay live."""
    real_sleep = asyncio.sleep

    async def _sleep(delay: float) -> None:
        if delay != CATCHUP_RETRY_DELAY:
            await real_sleep(delay)
            return
        started.set()
        if release is None:
            await asyncio.Future()
        else:
            await release.wait()

    return _sleep


@pytest.fixture(autouse=True)
def _patch_astral() -> Generator[None]:
    """Use deterministic sunrise (06:00) and sunset (18:00) across recovery tests."""
    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=_fake_astral):
        yield


def _report_ct(hass: HomeAssistant, n: int, mireds: int, brightness: int = 200) -> None:
    hass.states.async_set(
        lamp(n).entity_id,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: brightness,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(mireds),
        },
    )


@pytest.fixture
def announce_bus() -> Generator[AnnounceBus]:
    """Patch smart_scenes.async_listen_device_announces with a controllable AnnounceBus."""
    bus = AnnounceBus()
    with patch(
        f"{INTEGRATION}.smart_scenes.async_listen_device_announces",
        side_effect=bus.listen,
    ):
        yield bus


@pytest.fixture
def smart_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Entry with smart scenes enabled on the test group zone."""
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
                    "palettes": ["custom:a"],
                }
            ]
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def smart_setup(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
    announce_bus: AnnounceBus,
) -> tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]]:
    """Set up smart_entry in UTC with mocked light.turn_on and light.turn_off services."""
    hass.config.time_zone = "UTC"
    turn_on_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    assert await hass.config_entries.async_setup(smart_entry.entry_id)
    manager: ZhaScenesManager = smart_entry.runtime_data
    manager.async_update_palettes([palette("custom:a")])
    await hass.async_block_till_done()
    return manager, turn_on_calls, turn_off_calls


async def test_power_recovery_triggers_reload_rebind_and_brightness_override(
    hass: HomeAssistant,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager, turn_on_calls, _ = smart_setup
    for n in range(1, 5):
        _report_ct(hass, n, 156)
    await hass.async_block_till_done()

    await manager.async_activate(ZONE_ID, "natural_light", brightness=120)
    await hass.async_block_till_done()

    # preserve tracker state to verify catch-up never calls record_activation
    tracker_state = manager._tracker.zone_state(ZONE_ID)
    assert tracker_state is not None
    original_grace = tracker_state.grace_until
    tracker_state.expected_colors[lamp(2).entity_id] = ExpectedColor(
        xy=RED.xy, baseline_adopted=True
    )

    transport.clear()
    turn_on_calls.clear()

    # ZDO announce catches up lamp 1 via unicast with brightness override, leaving tracker intact
    announce_bus.announce(lamp(1).ieee)
    await hass.async_block_till_done()
    assert not transport.group_commands
    assert not transport.groupcasts
    assert not transport.commands
    assert transport.unicasts == [
        (lamp(1).ieee, hue_recall_payload(GROUP, 16, brightness=120, transition=10))
    ]
    assert transport.assumed == {lamp(1).ieee: 120}
    assert turn_on_calls == []
    assert manager._tracker.zone_state(ZONE_ID) is tracker_state
    assert tracker_state.grace_until == original_grace
    assert tracker_state.expected_colors[lamp(2).entity_id].baseline_adopted is True

    # off -> on ignored; unavailable -> on catches up lamp 2 only
    transport.clear()
    hass.states.async_set(lamp(2).entity_id, STATE_OFF)
    await hass.async_block_till_done()
    hass.states.async_set(lamp(2).entity_id, STATE_ON)
    await hass.async_block_till_done()
    assert not transport.sent

    hass.states.async_set(lamp(2).entity_id, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    hass.states.async_set(lamp(2).entity_id, STATE_ON)
    await hass.async_block_till_done()
    assert [ieee for ieee, _ in transport.unicasts] == [lamp(2).ieee]

    # ZHA reload (unavailable with restored=True) skips catch-up and re-binds announce listeners
    transport.clear()
    prev_unsubs = announce_bus.unsub_calls
    hass.states.async_set(lamp(3).entity_id, STATE_UNAVAILABLE, {ATTR_RESTORED: True})
    await hass.async_block_till_done()
    hass.states.async_set(lamp(3).entity_id, STATE_ON)
    await hass.async_block_till_done()
    assert not transport.sent
    assert announce_bus.unsub_calls == prev_unsubs + 1
    assert len(announce_bus.subscriptions) == 1
    announce_bus.announce(lamp(3).ieee)
    await hass.async_block_till_done()
    assert [ieee for ieee, _ in transport.unicasts] == [lamp(3).ieee]


async def test_debounce_coalesces_announce_and_state_change_while_refreshing_suppression(
    hass: HomeAssistant,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager, _, _ = smart_setup
    hass.states.async_set(lamp(1).entity_id, STATE_UNAVAILABLE)
    await hass.async_block_till_done()

    await manager.async_activate(ZONE_ID, "natural_light")
    await hass.async_block_till_done()

    freezer.tick(SETTLED)
    transport.clear()

    # ZDO announce fires first -> schedules 1 catch-up and suppresses for 5 s
    announce_bus.announce(lamp(1).ieee)
    await hass.async_block_till_done()
    assert len(transport.commands) == 1
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    first_deadline = state.suppressed_until[lamp(1).entity_id]

    # 3 s later (within 10 s debounce), unavailable -> on arrives
    freezer.tick(timedelta(seconds=3))
    hass.states.async_set(lamp(1).entity_id, STATE_ON)
    await hass.async_block_till_done()

    # coalesced: still only 1 catch-up command, but suppression deadline refreshed by 3 s
    assert len(transport.commands) == 1
    assert state.suppressed_until[lamp(1).entity_id] == first_deadline + timedelta(seconds=3)

    # once past 10 s debounce window, a new announce triggers another catch-up
    freezer.tick(timedelta(seconds=CATCHUP_DEBOUNCE_SECONDS))
    announce_bus.announce(lamp(1).ieee)
    await hass.async_block_till_done()
    assert len(transport.commands) == 2


async def test_synchronous_suppression_blocks_safety_power_on_drift_while_off_still_clears(
    hass: HomeAssistant,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager, _, _ = smart_setup
    for n in range(1, 5):
        _report_ct(hass, n, 156)
    await hass.async_block_till_done()

    cleared: list[Context | None] = []
    async_dispatcher_connect(hass, SIGNAL_ZONE_CLEARED.format(ZONE_ID), cleared.append)

    await manager.async_activate(ZONE_ID, "natural_light")
    await hass.async_block_till_done()
    freezer.tick(SETTLED)

    # Hold the zone lock so catch-up cannot run manager.py's finally block; trigger-level
    # synchronous suppress_lamp alone must ignore the immediate safety CT report.
    async with manager._locks[ZONE_ID]:
        announce_bus.announce(lamp(1).ieee)
        _report_ct(hass, 1, 370)
        assert cleared == []
        assert manager.zone_record(ZONE_ID).active_key == "natural_light"
    await hass.async_block_till_done()

    # after 5 s suppression expires, a real manual colour-temperature drift clears the zone
    freezer.tick(timedelta(seconds=CATCHUP_SUPPRESS_SECONDS))
    _report_ct(hass, 1, 450)
    await hass.async_block_till_done()
    assert len(cleared) == 1
    assert manager.zone_record(ZONE_ID).active_key is None

    # re-activate and verify STATE_OFF still clears immediately even while lamp 1 is suppressed
    cleared.clear()
    for n in range(1, 5):
        _report_ct(hass, n, 156)
    await manager.async_activate(ZONE_ID, "natural_light")
    await hass.async_block_till_done()
    freezer.tick(SETTLED)

    announce_bus.announce(lamp(1).ieee)
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_OFF)
    await hass.async_block_till_done()
    assert len(cleared) == 1
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_palette_slot_recovery_uses_full_zone_targets_and_static_unicast(
    hass: HomeAssistant,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager, turn_on_calls, _ = smart_setup
    runner = manager._smart_scenes
    # custom schedule using palette("custom:a") = [RED, GREEN, BLUE], ct=(400 mired, 50%)
    schedule = SmartSceneSchedule(
        "golden_hours",
        (SmartSceneSlot(TimeSlotKind.TIME, "custom:a", 7, 0),),
        transition=60,
    )

    with patch.object(runner, "resolve_schedule", return_value=schedule):
        await manager.async_activate(ZONE_ID, "golden_hours")
        await hass.async_block_till_done()

        # seed a sibling cache slot to verify single-lamp INSUFFICIENT_SPACE skips eviction
        sibling_slot = manager._cache.allocate(ZONE_ID, "custom:b")

        # mark lamp 1 unavailable while lamp 2, 3, 4 recover one by one
        hass.states.async_set(lamp(1).entity_id, STATE_UNAVAILABLE)
        await hass.async_block_till_done()
        transport.clear()
        turn_on_calls.clear()

        # lamp 2 (DYNAMIC): full-zone assign_targets keeps stop #2 (GREEN), static unicast recall
        announce_bus.announce(lamp(2).ieee)
        await hass.async_block_till_done()
        assert transport.groupcasts == []
        assert transport.group_commands == []
        assert transport.unicasts == []
        assert len(transport.commands) == 1
        assert transport.commands[0][0] == lamp(2).ieee
        assert transport.commands[0][1] == CLUSTER_SCENES
        assert transport.commands[0][2] == CMD_RECALL_SCENE
        # GREEN brightness is 70%, NOT RED's 80% (proves full-zone include_unavailable=True)
        assert transport.assumed[lamp(2).ieee] == level_from_percent(GREEN.brightness)
        assert turn_on_calls == []

        # lamp 3 (COLOR_TEMP): light.turn_on with ct_brightness (50%) & mirek (400 -> 2500 K)
        announce_bus.announce(lamp(3).ieee)
        await hass.async_block_till_done()
        assert len(turn_on_calls) == 1
        assert turn_on_calls[0].data == {
            ATTR_ENTITY_ID: lamp(3).entity_id,
            ATTR_BRIGHTNESS: level_from_percent(50.0),
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(400),
            ATTR_TRANSITION: CATCHUP_TRANSITION_SECONDS,
        }

        # lamp 4 (COLOR): light.turn_on with stop #3 (BLUE) from full-zone assignment
        turn_on_calls.clear()
        announce_bus.announce(lamp(4).ieee)
        await hass.async_block_till_done()
        assert len(turn_on_calls) == 1
        assert turn_on_calls[0].data == {
            ATTR_ENTITY_ID: lamp(4).entity_id,
            ATTR_BRIGHTNESS: level_from_percent(BLUE.brightness),
            ATTR_XY_COLOR: BLUE.xy,
            ATTR_TRANSITION: CATCHUP_TRANSITION_SECONDS,
        }

        # DYNAMIC gradient lamp whose store fails falls back to light.turn_on (gradient.points[0])
        turn_on_calls.clear()
        transport.clear()
        manager._cache.forget_lamp(lamp(1).ieee)
        transport.features[lamp(1).ieee] = FEATURES_GRADIENT
        transport.answers[lamp(1).ieee] = [STATUS_INSUFFICIENT_SPACE]
        announce_bus.announce(lamp(1).ieee)
        await hass.async_block_till_done()
        assert manager._cache.slot(ZONE_ID, "custom:b") == sibling_slot
        assert len(turn_on_calls) == 1
        assert turn_on_calls[0].data == {
            ATTR_ENTITY_ID: lamp(1).entity_id,
            ATTR_BRIGHTNESS: level_from_percent(RED.brightness),
            ATTR_XY_COLOR: PALETTE_GRADIENT.points[0],
            ATTR_TRANSITION: CATCHUP_TRANSITION_SECONDS,
        }


async def test_saved_scene_slot_recovery_recalls_on_lamps_and_skips_off_or_absent_lamps(
    hass: HomeAssistant,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager, turn_on_calls, turn_off_calls = smart_setup
    zone = manager.zones[ZONE_ID]
    zone.captured_scenes.append(
        CapturedScene(
            "captured:1",
            "Evening",
            0x20,
            {
                lamp(1).ieee: LampState(on=True, level=200, mireds=300),
                lamp(2).ieee: LampState(on=False),
                # lamp(3) intentionally absent
            },
        )
    )
    schedule = SmartSceneSchedule(
        "natural_light",
        (SmartSceneSlot(TimeSlotKind.TIME, "captured:1", 7, 0),),
        transition=60,
    )

    with patch.object(manager._smart_scenes, "resolve_schedule", return_value=schedule):
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()

        transport.clear()
        turn_on_calls.clear()
        turn_off_calls.clear()

        # lamp 2 (on=False) and lamp 3 (absent) must be skipped completely
        announce_bus.announce(lamp(2).ieee)
        announce_bus.announce(lamp(3).ieee)
        await hass.async_block_till_done()
        assert not transport.sent
        assert turn_on_calls == []
        assert turn_off_calls == []

        # lamp 1 (on=True) gets unicast recall for scene 0x20
        announce_bus.announce(lamp(1).ieee)
        await hass.async_block_till_done()
        assert transport.group_commands == []
        assert transport.commands == [
            (
                lamp(1).ieee,
                CLUSTER_SCENES,
                CMD_RECALL_SCENE,
                recall_scene_payload(GROUP, 0x20, round(CATCHUP_TRANSITION_SECONDS * 10)),
            )
        ]


async def test_retry_after_failure_releases_lock_and_picks_up_boundary_slot_change(
    hass: HomeAssistant,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 58, 58, tzinfo=UTC))
    manager, _, _ = smart_setup

    await manager.async_activate(ZONE_ID, "natural_light")
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).smart_slot_scene == "energize"
    transport.clear()

    # first attempt fails because lamp 1 is still booting
    transport.unreachable.add(lamp(1).ieee)

    sleep_started = asyncio.Event()
    release_sleep = asyncio.Event()

    with patch(
        f"{INTEGRATION}.smart_scenes.asyncio.sleep",
        side_effect=_retry_sleep(sleep_started, release_sleep),
    ):
        announce_bus.announce(lamp(1).ieee)
        await asyncio.wait_for(sleep_started.wait(), timeout=2.0)

        # lock and tracker _in_flight MUST be free during the 3 s retry wait
        assert not manager._locks[ZONE_ID].locked()
        assert ZONE_ID not in manager._tracker._in_flight

        # boundary tick at 09:59:00 (energize -> concentrate, scene 15) runs unblocked!
        transport.clear()
        slot_updated = asyncio.Event()

        @callback
        def _on_slot(_slot_key: str | None) -> None:
            slot_updated.set()

        unsub_slot = async_dispatcher_connect(
            hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), _on_slot
        )
        try:
            fire_10 = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
            freezer.move_to(fire_10)
            async_fire_time_changed(hass, fire_10)
            await asyncio.wait_for(slot_updated.wait(), timeout=2.0)
        finally:
            unsub_slot()
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "concentrate"

        # lamp 1 finishes booting; release retry sleep
        transport.clear()
        transport.unreachable.discard(lamp(1).ieee)
        release_sleep.set()
        await hass.async_block_till_done()

    # second attempt read the latest slot (concentrate = scene 15) and unicast it to lamp 1
    assert transport.group_commands == []
    assert transport.commands == [
        (
            lamp(1).ieee,
            CLUSTER_SCENES,
            CMD_RECALL_SCENE,
            recall_scene_payload(GROUP, 15, round(CATCHUP_TRANSITION_SECONDS * 10)),
        )
    ]


async def test_double_failure_clears_lamp_expectation_without_affecting_siblings(
    hass: HomeAssistant,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager, _, _ = smart_setup
    for n in range(1, 5):
        _report_ct(hass, n, 156)
    await hass.async_block_till_done()

    await manager.async_activate(ZONE_ID, "natural_light")
    await hass.async_block_till_done()
    freezer.tick(SETTLED)

    transport.unreachable.add(lamp(1).ieee)
    with (
        patch(f"{INTEGRATION}.smart_scenes.asyncio.sleep", return_value=None),
        caplog.at_level(logging.WARNING),
    ):
        announce_bus.announce(lamp(1).ieee)
        await hass.async_block_till_done()

    assert "could not recover lamp light.lamp_01" in caplog.text
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert lamp(1).entity_id not in state.expected_colors
    assert lamp(2).entity_id in state.expected_colors
    assert lamp(3).entity_id in state.expected_colors

    # lamp 1's unrecovered safety CT report cannot clear the zone even after suppression window
    freezer.tick(timedelta(seconds=CATCHUP_SUPPRESS_SECONDS + 1))
    _report_ct(hass, 1, 370)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"

    # sibling lamp 2 is still tracked and clears the zone on manual drift
    _report_ct(hass, 2, 370)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_teardown_on_stop_clear_and_unload_cancels_tasks_and_listeners(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    smart_setup: tuple[ZhaScenesManager, list[ServiceCall], list[ServiceCall]],
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    freezer: FrozenDateTimeFactory,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager, _, _ = smart_setup
    runner = manager._smart_scenes
    sleep_started = asyncio.Event()
    hang_sleep = _retry_sleep(sleep_started)

    async def _stop(action: str) -> None:
        if action == "switch":
            await manager.async_activate(ZONE_ID, "relax")
        elif action == "clear":
            manager.async_clear_zone(ZONE_ID)
        else:
            assert await hass.config_entries.async_unload(smart_entry.entry_id)

    for action in ("switch", "clear", "unload"):
        transport.unreachable.discard(lamp(1).ieee)
        await manager.async_activate(ZONE_ID, "natural_light")
        await hass.async_block_till_done()
        assert len(announce_bus.subscriptions) == 1

        transport.unreachable.add(lamp(1).ieee)
        sleep_started.clear()
        with patch(f"{INTEGRATION}.smart_scenes.asyncio.sleep", side_effect=hang_sleep):
            announce_bus.announce(lamp(1).ieee)
            await asyncio.wait_for(sleep_started.wait(), timeout=2.0)
            assert (ZONE_ID, lamp(1).ieee) in runner._recovery_tasks
            transport.unreachable.discard(lamp(1).ieee)
            await _stop(action)
            await hass.async_block_till_done()

        assert announce_bus.subscriptions == []
        assert runner._recovery_tasks == {}


@pytest.mark.usefixtures("zha", "group_device")
async def test_power_recovery_works_after_async_restore_on_restart(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    announce_bus: AnnounceBus,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    for n in range(1, 5):
        _report_ct(hass, n, 156)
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

    assert await hass.config_entries.async_setup(smart_entry.entry_id)
    await hass.async_block_till_done()

    # zero sync frames on restore, yet recovery listeners are attached
    assert not transport.sent
    assert len(announce_bus.subscriptions) == 1

    # lamp 1 announces -> writes missing scene 16 to lamp 1 only & unicast recalls it
    announce_bus.announce(lamp(1).ieee)
    await hass.async_block_till_done()
    assert transport.group_commands == []
    assert [ieee for ieee, _, _ in transport.requests] == [lamp(1).ieee]
    assert transport.commands == [
        (
            lamp(1).ieee,
            CLUSTER_SCENES,
            CMD_RECALL_SCENE,
            recall_scene_payload(GROUP, 16, round(CATCHUP_TRANSITION_SECONDS * 10)),
        )
    ]


async def test_single_lamp_engine_recall_on_off_non_signify_fallback_and_brightness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(engine_module, "SETTLE_TIME", 0)
    transport = FakeTransport()
    cache = SceneCache({}, lambda: None)
    engine = SceneEngine(transport, cache)
    zone = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    content = StaticSceneContent(level=180, mireds=350)

    setter_calls: list[tuple[str, StaticSceneContent, int]] = []
    failing_setter: set[str] = set()

    async def setter(target: Lamp, item: StaticSceneContent, fade: int) -> bool:
        setter_calls.append((target.ieee, item, fade))
        return target.ieee not in failing_setter

    # 1. ON_OFF lamp delegates directly to set_lamp with no Zigbee frames
    relay = lamp(6, LampKind.ON_OFF, signify=False, max_mireds=None)
    await engine.async_recall_single_lamp(zone, 11, relay, content, setter, transition=10)
    assert setter_calls == [(relay.ieee, content, 10)]
    assert not transport.sent

    # 2. Non-Signify lamp stores via empty Enhanced Add Scene + set_lamp + Store Scene, then recalls
    setter_calls.clear()
    other = lamp(5, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
    await engine.async_recall_single_lamp(
        zone, 11, other, content, setter, brightness=90, transition=10
    )
    assert transport.group_commands == []
    assert [cmd for _, cmd, _ in transport.requests] == [CMD_ENHANCED_ADD_SCENE, CMD_STORE_SCENE]
    assert transport.commands == [
        (other.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 11, 10)),
        (other.ieee, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(90, 10)),
    ]
    assert transport.assumed[other.ieee] == 90

    # 3. Hue lamp with brightness override uses unicast hue_recall_payload (never groupcast)
    transport.clear()
    hue_lamp = lamp(1)
    await engine.async_recall_single_lamp(
        zone, 11, hue_lamp, content, setter, brightness=120, transition=10
    )
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.unicasts == [
        (hue_lamp.ieee, hue_recall_payload(GROUP, 11, brightness=120, transition=10))
    ]
    assert transport.assumed[hue_lamp.ieee] == 120

    # 4. Failed store falls back to set_lamp; if set_lamp also fails, TransportError propagates
    transport.clear()
    setter_calls.clear()
    hue_2 = lamp(2)
    transport.answers[hue_2.ieee] = [STATUS_INSUFFICIENT_SPACE]
    await engine.async_recall_single_lamp(zone, 11, hue_2, content, setter, transition=10)
    assert setter_calls == [(hue_2.ieee, content, 10)]
    assert transport.commands == []

    failing_setter.add(hue_2.ieee)
    transport.answers[hue_2.ieee] = [STATUS_INSUFFICIENT_SPACE]
    with pytest.raises(TransportError):
        await engine.async_recall_single_lamp(zone, 11, hue_2, content, setter, transition=10)
