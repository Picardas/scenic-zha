"""End-to-end Home Assistant tests for all six Scenic-ZHA routine blueprints."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN, SERVICE_TURN_OFF
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_HOMEASSISTANT_STARTED,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import Context, Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError, Unauthorized
from homeassistant.helpers.sun import get_astral_event_next
import pytest
from pytest_homeassistant.common import (
    MockUser,
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.scenic_zha.const import (
    ATTR_SCENE,
    DOMAIN,
    SERVICE_ACTIVATE_SCENE,
    SERVICE_FIRE_ROUTINE_EVENT,
)
from custom_components.scenic_zha.services import async_setup_services

from .common import setup_blueprint_automations

pytestmark = pytest.mark.usefixtures("cleanup_automations")

ROUTINE_EVENT = "scenic_zha_routine"


async def _settle() -> None:
    """Run queued event-loop turns without blocking on paused script delays."""
    for _ in range(20):
        await asyncio.sleep(0)


async def _advance(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    """Advance frozen time by delta, fire due HA/loop timers, and settle."""
    freezer.tick(delta)
    async_fire_time_changed(hass)
    await _settle()


async def _trigger(
    hass: HomeAssistant,
    automation_id: str,
    *,
    skip_condition: bool = False,
    blocking: bool = True,
) -> None:
    """Trigger an automation and wait for queued tasks (or settle when non-blocking)."""
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: automation_id, "skip_condition": skip_condition},
        blocking=blocking,
    )
    if blocking:
        await hass.async_block_till_done()
    else:
        await _settle()


async def _arrive(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, dt: datetime | None = None
) -> None:
    """Set presence away, optionally move frozen clock to `dt`, and arrive home."""
    hass.states.async_set("zone.home", "0")
    await _settle()
    if dt is not None:
        freezer.move_to(dt)
    hass.states.async_set("zone.home", "1")
    await _settle()


def _set_zone(
    hass: HomeAssistant,
    name: str,
    *,
    on: bool = False,
    scene_key: str | None = None,
) -> None:
    """Set matching light and zone select states for room `name`."""
    light_id = f"light.{name}"
    hass.states.async_set(light_id, STATE_ON if on else STATE_OFF)
    attrs: dict[str, Any] = {"light_entity_id": light_id}
    if scene_key is not None:
        attrs["scene_key"] = scene_key
    hass.states.async_set(f"select.{name}_scene", scene_key or "unknown", attrs)


def _capture_routine_events(hass: HomeAssistant) -> list[Event]:
    """Capture all scenic_zha_routine events fired on the HA bus."""
    return async_capture_events(hass, ROUTINE_EVENT)


async def _setup_blueprints(
    hass: HomeAssistant, specs: list[tuple[str, str, str, dict[str, Any]]]
) -> None:
    """Install and set up routine automation blueprints from `(file, id, alias, inputs)`."""
    await setup_blueprint_automations(
        hass, [(fn, f"{DOMAIN}/{fn}", aid, alias, inp) for fn, aid, alias, inp in specs]
    )


def _mock_stateful_activate_scene(hass: HomeAssistant) -> list[ServiceCall]:
    """Mock scenic_zha.activate_scene and mirror light on/scene_key/lamp_scenes onto HA states."""
    calls: list[ServiceCall] = []

    async def _handler(call: ServiceCall) -> None:
        calls.append(call)
        scene = str(call.data[ATTR_SCENE])
        raw_ids = call.data.get(ATTR_ENTITY_ID, [])
        entity_ids = [raw_ids] if isinstance(raw_ids, str) else raw_ids
        raw_lights = call.data.get("lights")
        targeted = (
            [raw_lights]
            if isinstance(raw_lights, str)
            else list(raw_lights)
            if isinstance(raw_lights, list)
            else []
        )
        for select_id in entity_ids:
            if (state := hass.states.get(select_id)) is None:
                continue
            if targeted:
                lamp_scenes = dict(state.attributes.get("lamp_scenes") or {})
                for light_id in targeted:
                    hass.states.async_set(light_id, STATE_ON)
                    lamp_scenes[light_id] = scene
                attrs = {**state.attributes, "lamp_scenes": lamp_scenes}
                attrs.pop("scene_key", None)
                hass.states.async_set(select_id, "unknown", attrs)
            elif isinstance(light_id := state.attributes.get("light_entity_id"), str):
                hass.states.async_set(light_id, STATE_ON)
                hass.states.async_set(select_id, scene, {**state.attributes, "scene_key": scene})

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE_SCENE, _handler)
    return calls


# ---------------------------------------------------------------------------
# 1. wake_up.yaml
# ---------------------------------------------------------------------------


async def test_wake_up_full_sunrise_skips_on_zones_and_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up uses wake_time, works without room scenes, skips on zones, and auto-offs."""
    freezer.move_to(datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "bedroom")
    _set_zone(hass, "kitchen", on=True, scene_key="relax")
    _set_zone(hass, "closet")

    await _setup_blueprints(
        hass,
        [
            (
                "wake_up.yaml",
                "wake_up_test",
                "Wake Up Test",
                {
                    "wake_time": "07:00:00",
                    "weekdays": ["mon"],
                    "zones": [
                        "select.bedroom_scene",
                        "select.kitchen_scene",
                        "select.closet_scene",
                    ],
                    "fade_minutes": 30,
                    "start_brightness": 2,
                    "auto_off": True,
                    "off_after_minutes": 60,
                },
            )
        ],
    )

    targets = ["select.bedroom_scene", "select.closet_scene"]
    await _advance(hass, freezer, timedelta(minutes=1))
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: targets,
        ATTR_SCENE: "nightlight",
        "brightness": 2,
        "transition": 0,
    }
    assert events[0].data == {
        "routine": "wake_up",
        "phase": "started",
        "reason": "schedule",
        "source": "automation.wake_up_test",
        "zones": targets,
    }

    for secs, scene, bri, trans in (
        (2, "rest", 36, 720),
        (720, "relax", 102, 450),
        (450, "bright", 204, 414),
        (414, "energize", 255, 216),
    ):
        await _advance(hass, freezer, timedelta(seconds=secs))
        assert activate_calls[-1].data == {
            ATTR_ENTITY_ID: targets,
            ATTR_SCENE: scene,
            "brightness": bri,
            "transition": trans,
        }

    await _advance(hass, freezer, timedelta(seconds=216))
    assert events[-1].data == {
        "routine": "wake_up",
        "phase": "finished",
        "reason": "schedule",
        "source": "automation.wake_up_test",
        "zones": targets,
    }
    assert off_calls == []

    await _advance(hass, freezer, timedelta(minutes=60))
    assert [c.data for c in off_calls] == [
        {ATTR_ENTITY_ID: ["light.bedroom", "light.closet"], "transition": 60}
    ]


@pytest.mark.parametrize("stage", ["rest_scene_change", "stage4_turn_off"])
async def test_wake_up_aborts_on_manual_change_and_restarts(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, stage: str
) -> None:
    """Wake Up falls back from unavailable helper, cancels cleanly with end_event, and restarts."""
    async_setup_services(hass)
    freezer.move_to(datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    ended = async_capture_events(hass, "wake_up_ended")
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("input_datetime.wake", "unavailable")
    _set_zone(hass, "bedroom")

    await _setup_blueprints(
        hass,
        [
            (
                "wake_up.yaml",
                "wake_cancel",
                "Wake Up",
                {
                    "wake_time": "07:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene"],
                    "finish_scene": "daylight_bright" if stage == "stage4_turn_off" else "energize",
                    "fade_minutes": 10,
                    "auto_off": True,
                    "off_after_minutes": 15,
                    "wake_time_helper": "input_datetime.wake",
                    "end_event": "auto",
                },
            )
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(activate_calls) == 2

    if stage == "rest_scene_change":
        _set_zone(hass, "bedroom", on=True, scene_key="read")
        await _advance(hass, freezer, timedelta(seconds=240))
        assert len(activate_calls) == 2
    else:
        for secs in (240, 150, 138):
            await _advance(hass, freezer, timedelta(seconds=secs))
        assert activate_calls[-1].data[ATTR_SCENE] == "daylight_bright"
        _set_zone(hass, "bedroom")
        await _advance(hass, freezer, timedelta(seconds=72))

    assert [e.data["phase"] for e in events] == ["started", "cancelled"]
    assert len(ended) == 1
    assert ended[0].data["reason"] == "cancelled"
    await _advance(hass, freezer, timedelta(minutes=15))
    assert off_calls == []

    if stage == "rest_scene_change":
        events.clear()
        _set_zone(hass, "bedroom")
        await _trigger(hass, "automation.wake_up", blocking=False)
        for secs in (2, 240, 150, 138, 72):
            await _advance(hass, freezer, timedelta(seconds=secs))
        assert [e.data["phase"] for e in events] == ["started", "finished"]
        _set_zone(hass, "bedroom")
        await _trigger(hass, "automation.wake_up", blocking=False)
        assert [e.data["phase"] for e in events] == ["started", "finished", "started"]


@pytest.mark.parametrize(
    ("tz", "start_dt", "wake_time", "weekday", "full_fade"),
    [
        ("UTC", datetime(2026, 12, 18, 23, 44, 0, tzinfo=UTC), "00:15:00", "sat", False),
        ("Europe/London", datetime(2026, 3, 29, 0, 44, 0, tzinfo=UTC), "02:15:00", "sun", True),
        ("Europe/London", datetime(2026, 3, 29, 0, 59, 0, tzinfo=UTC), "01:30:00", "sun", False),
    ],
    ids=["midnight_wrap", "dst_spring_forward", "dst_nonexistent_hour"],
)
async def test_wake_up_midnight_and_dst_transitions(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    tz: str,
    start_dt: datetime,
    wake_time: str,
    weekday: str,
    full_fade: bool,
) -> None:
    """Wake Up handles midnight wraparound, DST spring-forward, and nonexistent clock hours."""
    await hass.config.async_set_time_zone(tz)
    events = _capture_routine_events(hass)
    activate_calls = (
        _mock_stateful_activate_scene(hass)
        if full_fade
        else async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "bedroom")

    await _setup_blueprints(
        hass,
        [
            (
                "wake_up.yaml",
                "wake_tz",
                "Wake TZ",
                {
                    "wake_time": wake_time,
                    "weekdays": [weekday],
                    "zones": ["select.bedroom_scene"],
                    "fade_minutes": 30,
                    "auto_off": False,
                },
            )
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene"],
        ATTR_SCENE: "nightlight",
        "brightness": 2,
        "transition": 0,
    }
    assert events[0].data["phase"] == "started"

    if full_fade:
        for secs in (2, 720, 450, 414, 216):
            await _advance(hass, freezer, timedelta(seconds=secs))
        assert [c.data[ATTR_SCENE] for c in activate_calls] == [
            "nightlight",
            "rest",
            "relax",
            "bright",
            "energize",
        ]
        assert [e.data["phase"] for e in events] == ["started", "finished"]
    else:
        await _advance(hass, freezer, timedelta(seconds=2))
        assert [e.data["phase"] for e in events] == ["started", "cancelled"]


async def test_wake_up_manual_off_and_multi_zone_partial_cancel_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Turning one zone off mid-fade cancels only that zone; bright finish auto-offs hall only."""
    freezer.move_to(datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "bedroom")
    _set_zone(hass, "hall")

    await _setup_blueprints(
        hass,
        [
            (
                "wake_up.yaml",
                "wake_partial_cancel",
                "Wake Partial Cancel",
                {
                    "wake_time": "07:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene", "select.hall_scene"],
                    "finish_scene": "bright",
                    "fade_minutes": 10,
                    "auto_off": True,
                    "off_after_minutes": 10,
                },
            )
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=2))
    assert set(activate_calls[-1].data[ATTR_ENTITY_ID]) == {
        "select.bedroom_scene",
        "select.hall_scene",
    }
    _set_zone(hass, "bedroom")

    for secs, expected_scene, expected_bri in (
        (240, "relax", 102),
        (150, "bright", 204),
        (138, "bright", 255),
    ):
        await _advance(hass, freezer, timedelta(seconds=secs))
        assert activate_calls[-1].data == {
            ATTR_ENTITY_ID: ["select.hall_scene"],
            ATTR_SCENE: expected_scene,
            "brightness": expected_bri,
            "transition": {240: 150, 150: 138, 138: 72}[secs],
        }
    await _advance(hass, freezer, timedelta(seconds=72))
    assert events[-1].data["phase"] == "finished"
    assert events[-1].data["zones"] == ["select.hall_scene"]

    _set_zone(hass, "bedroom", on=True, scene_key="bright")
    await _advance(hass, freezer, timedelta(minutes=10))
    assert [c.data for c in off_calls] == [{ATTR_ENTITY_ID: ["light.hall"], "transition": 60}]


async def test_wake_up_auto_off_helpers_override_typed_inputs(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up helpers override typed wake_time, auto_off, and off_after_minutes."""
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    _mock_stateful_activate_scene(hass)
    freezer.move_to(datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("input_datetime.wake_override", "07:00:00")
    hass.states.async_set("input_boolean.auto_off", STATE_ON)
    hass.states.async_set("input_number.off_after", "20")
    _set_zone(hass, "bedroom")

    await _setup_blueprints(
        hass,
        [
            (
                "wake_up.yaml",
                "wake_helpers",
                "Wake Helpers",
                {
                    "wake_time": "09:00:00",
                    "wake_time_helper": "input_datetime.wake_override",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene"],
                    "finish_scene": "energize",
                    "fade_minutes": 30,
                    "auto_off": False,
                    "off_after_minutes": 60,
                    "auto_off_helper": "input_boolean.auto_off",
                    "off_after_helper": "input_number.off_after",
                },
            )
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    for secs in (2, 720, 450, 414, 216):
        await _advance(hass, freezer, timedelta(seconds=secs))
    assert [e.data["phase"] for e in events] == ["started", "finished"]
    assert off_calls == []
    await _advance(hass, freezer, timedelta(minutes=20))
    assert [c.data[ATTR_ENTITY_ID] for c in off_calls] == [["light.bedroom"]]


# ---------------------------------------------------------------------------
# 2. evening_lights.yaml
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("helper_lead", [None, "0", "30"], ids=["typed", "zero", "lead_30"])
async def test_evening_lights_sunset_offset_and_helper_lead(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, helper_lead: str | None
) -> None:
    """Evening Lights fires at typed offset, helper=0 (nonzero seconds), or helper lead once."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("zone.home", "1")
    inputs: dict[str, Any] = {
        "zones": [],
        "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
    }
    if helper_lead is not None:
        hass.states.async_set("input_number.lead", helper_lead)
        inputs["sunset_minutes_helper"] = "input_number.lead"

    await _setup_blueprints(
        hass, [("evening_lights.yaml", "evening_plug_event", "Evening Plug Event", inputs)]
    )

    if helper_lead is None:
        expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
        assert expected_fire is not None
        await _advance(hass, freezer, expected_fire - noon + timedelta(seconds=1))
        assert activate_calls == []
        assert [e.data for e in events] == [
            {
                "routine": "evening_lights",
                "phase": "started",
                "reason": "sunset",
                "source": "automation.evening_plug_event",
                "zones": [],
            }
        ]
    elif helper_lead == "0":
        assert next_sunset.second != 0
        await _advance(hass, freezer, next_sunset - noon + timedelta(seconds=1))
        assert [e.data["reason"] for e in events] == ["sunset"]
    else:
        await _advance(hass, freezer, next_sunset - timedelta(minutes=31) - noon)
        assert events == []
        for _ in range(5):
            await _advance(hass, freezer, timedelta(minutes=1))
        assert [e.data["reason"] for e in events] == ["sunset"]


async def test_evening_lights_activates_off_zones_only_and_skips_when_away(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Evening Lights turns on only currently-off zones/switches and respects only_when_home."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    hass.states.async_set("input_number.fade", "2")
    hass.states.async_set("switch.holiday_lights", STATE_ON)
    _set_zone(hass, "living")
    _set_zone(hass, "hall", on=True)
    _set_zone(hass, "office")

    await _setup_blueprints(
        hass,
        [
            (
                "evening_lights.yaml",
                "evening_home_gate",
                "Evening Home Gate",
                {
                    "zones": ["select.living_scene", "select.hall_scene", "select.office_scene"],
                    "switches": ["switch.accent_lamp", "switch.holiday_lights"],
                    "scene": "relax",
                    "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    "only_when_home": True,
                    "transition": 6,
                    "fade_in_helper": "input_number.fade",
                },
            )
        ],
    )

    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    await _advance(hass, freezer, expected_fire - noon + timedelta(seconds=1))
    assert activate_calls == []
    assert switch_on_calls == []
    assert events == []

    hass.states.async_set("zone.home", "1")
    await _settle()
    await _trigger(hass, "automation.evening_home_gate")
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene", "select.office_scene"],
        "scene": "relax",
        "transition": 120.0,
    }
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert events[-1].data == {
        "routine": "evening_lights",
        "phase": "started",
        "reason": "manual",
        "source": "automation.evening_home_gate",
        "zones": ["select.living_scene", "select.hall_scene", "select.office_scene"],
    }


async def test_evening_lights_manual_run_does_not_block_helper_trigger(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A manual afternoon test within 6h does not suppress the scheduled sunset_helper run."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)
    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    freezer.move_to(next_sunset - timedelta(hours=2))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("input_number.lead", "30")
    hass.states.async_set("zone.home", "1")

    await _setup_blueprints(
        hass,
        [
            (
                "evening_lights.yaml",
                "evening_manual_then_helper",
                "Evening Manual Then Helper",
                {"zones": [], "sunset_minutes_helper": "input_number.lead"},
            )
        ],
    )

    await _trigger(hass, "automation.evening_manual_then_helper")
    assert [e.data["reason"] for e in events] == ["manual"]
    await _advance(hass, freezer, timedelta(minutes=88))
    for _ in range(5):
        await _advance(hass, freezer, timedelta(minutes=1))
    assert [e.data["reason"] for e in events] == ["manual", "sunset"]


async def test_evening_lights_activate_scene_error_does_not_abort_routine(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A failing activate_scene still turns on plugs and emits started."""
    attempts: list[ServiceCall] = []

    async def _failing_activate(call: ServiceCall) -> None:
        attempts.append(call)
        raise HomeAssistantError("scene_not_found")

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE_SCENE, _failing_activate)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)
    events = _capture_routine_events(hass)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    _set_zone(hass, "office")

    await _setup_blueprints(
        hass,
        [
            (
                "evening_lights.yaml",
                "evening_activate_err",
                "Evening Activate Err",
                {
                    "zones": ["select.office_scene"],
                    "switches": ["switch.accent_lamp"],
                    "scene": "Movie night",
                },
            )
        ],
    )

    await _trigger(hass, "automation.evening_activate_err")
    assert len(attempts) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert [e.data["phase"] for e in events] == ["started"]


# ---------------------------------------------------------------------------
# 3. coming_home.yaml
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["rooms", "switches_only"])
async def test_coming_home_dark_window_arrival_and_switches(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str
) -> None:
    """Coming home activates off rooms/switches only in dark window; manual bypasses when away."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    if mode == "switches_only":
        freezer.move_to(datetime(2026, 12, 15, 11, 0, 0, tzinfo=UTC))
        hass.states.async_set(
            "sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"}
        )
        hass.states.async_set("zone.home", "0")
        hass.states.async_set("switch.accent_lamp", STATE_OFF)
        hass.states.async_set("switch.already_on", STATE_ON)
        await _setup_blueprints(
            hass,
            [
                (
                    "coming_home.yaml",
                    "coming_home_switches",
                    "Coming Home Switches",
                    {
                        "zones": [],
                        "switches": ["switch.accent_lamp", "switch.already_on"],
                        "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    },
                )
            ],
        )
        hass.states.async_set("zone.home", "1")
        await _settle()
        assert switch_on_calls == []
        hass.states.async_set("zone.home", "0")
        await _settle()
        await _trigger(hass, "automation.coming_home_switches")
        assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
        assert events[-1].data["reason"] == "manual"
        switch_on_calls.clear()
        hass.states.async_set("switch.accent_lamp", STATE_OFF)
        await _advance(hass, freezer, timedelta(hours=5))
        hass.states.async_set("zone.home", "1")
        await _settle()
        assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
        assert (events[-1].data["phase"], events[-1].data["reason"]) == ("started", "arrival")
        return

    freezer.move_to(datetime(2026, 12, 15, 15, 45, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")
    _set_zone(hass, "hall", on=True)
    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_arrival",
                "Coming Home Arrival",
                {
                    "zones": ["select.living_scene", "select.hall_scene"],
                    "scene": "relax",
                    "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    "transition": 7,
                },
            )
        ],
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 7.0,
    }
    assert events[-1].data == {
        "routine": "coming_home",
        "phase": "started",
        "reason": "arrival",
        "source": "automation.coming_home_arrival",
        "zones": ["select.living_scene", "select.hall_scene"],
    }
    _set_zone(hass, "living")
    await _advance(hass, freezer, timedelta(hours=9, minutes=15))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    await _arrive(hass, freezer)
    assert len(activate_calls) == 2


@pytest.mark.parametrize("helper_lead", [None, "0"], ids=["typed_offset", "helper_zero"])
async def test_coming_home_positive_offset_and_helper_override(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, helper_lead: str | None
) -> None:
    """Positive sunset_offset gates dusk arrivals; sunset_minutes_helper=0 overrides it."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    freezer.move_to(datetime(2026, 12, 15, 18, 10, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T18:00:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    inputs: dict[str, Any] = {
        "zones": ["select.living_scene"],
        "scene": "relax",
        "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
    }
    if helper_lead is not None:
        hass.states.async_set("input_number.lead", helper_lead)
        inputs["sunset_minutes_helper"] = "input_number.lead"

    await _setup_blueprints(
        hass, [("coming_home.yaml", "coming_home_dusk", "Coming Home Dusk", inputs)]
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    if helper_lead is None:
        assert activate_calls == []
        await _advance(hass, freezer, timedelta(minutes=25))
        await _arrive(hass, freezer)

    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["select.living_scene"]
    assert (events[-1].data["phase"], events[-1].data["reason"]) == ("started", "arrival")


async def test_coming_home_dst_eve_sunset_window_europe_london(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Clock-change-eve arrival with sun below_horizon respects the UTC sunset offset."""
    await hass.config.async_set_time_zone("Europe/London")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    freezer.move_to(datetime(2026, 3, 28, 18, 50, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-03-29T19:29:00+01:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_dst_eve",
                "Coming Home DST Eve",
                {
                    "zones": ["select.living_scene"],
                    "scene": "relax",
                    "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
                },
            )
        ],
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls == []
    await _arrive(hass, freezer, datetime(2026, 3, 28, 19, 5, 0, tzinfo=UTC))
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["select.living_scene"]
    assert events[-1].data["reason"] == "arrival"


async def test_coming_home_mid_fade_join_and_edge_cases(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Mid-fade arrival scales, fades untouched rooms, and skips 2nd call when changed/late."""
    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(hass)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    freezer.move_to(datetime(2026, 12, 15, 15, 45, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("input_number.lead", "60")
    hass.states.async_set("input_number.fade", "30")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    for room in ("living", "hall", "kitchen"):
        _set_zone(hass, room)

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_fade_join",
                "Coming Home Fade Join",
                {
                    "zones": ["select.living_scene", "select.hall_scene", "select.kitchen_scene"],
                    "switches": ["switch.accent_lamp"],
                    "scene": "relax",
                    "transition": 5,
                    "sunset_minutes_helper": "input_number.lead",
                    "fade_in_helper": "input_number.fade",
                },
            )
        ],
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene", "select.hall_scene", "select.kitchen_scene"],
        "scene": "relax",
        "brightness_scale": 0.5,
        "transition": 5.0,
    }
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert [e.data["phase"] for e in events] == ["started"]

    _set_zone(hass, "hall")
    _set_zone(hass, "kitchen", on=True, scene_key="bright")
    await _advance(hass, freezer, timedelta(seconds=5))
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 895,
    }

    activate_calls.clear()
    for room in ("living", "hall", "kitchen"):
        _set_zone(hass, room)
    await _arrive(hass, freezer)
    assert activate_calls[0].data["brightness_scale"] == 0.5
    for room in ("living", "hall", "kitchen"):
        _set_zone(hass, room)
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 1

    for arrival_dt in (
        datetime(2026, 12, 15, 15, 59, 50, tzinfo=UTC),
        datetime(2026, 12, 15, 16, 10, 0, tzinfo=UTC),
    ):
        activate_calls.clear()
        for room in ("living", "hall", "kitchen"):
            _set_zone(hass, room)
        await _arrive(hass, freezer, arrival_dt)
        await _advance(hass, freezer, timedelta(seconds=5))
        assert [c.data for c in activate_calls] == [
            {
                ATTR_ENTITY_ID: [
                    "select.living_scene",
                    "select.hall_scene",
                    "select.kitchen_scene",
                ],
                "scene": "relax",
                "transition": 5.0,
            }
        ]


@pytest.mark.parametrize(
    ("arrival_dt", "next_setting", "offset_minutes", "fade_minutes", "scale", "remaining"),
    [
        (
            datetime(2026, 12, 15, 17, 10, 0, tzinfo=UTC),
            "2026-12-16T16:30:00+00:00",
            30,
            20,
            0.5,
            595,
        ),
        (
            datetime(2026, 3, 28, 18, 1, 0, tzinfo=UTC),
            "2026-03-29T18:02:00+00:00",
            0,
            30,
            0.01,
            1795,
        ),
    ],
    ids=["positive_offset", "drift_clamp"],
)
async def test_coming_home_mid_fade_below_horizon(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    arrival_dt: datetime,
    next_setting: str,
    offset_minutes: int,
    fade_minutes: int,
    scale: float,
    remaining: int,
) -> None:
    """Mid-fade works below horizon with positive offset and lengthening-day drift clamping."""
    activate_calls = _mock_stateful_activate_scene(hass)
    freezer.move_to(arrival_dt)
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": next_setting})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_below_fade",
                "Coming Home Below Fade",
                {
                    "zones": ["select.living_scene"],
                    "scene": "relax",
                    "sunset_offset": {"hours": 0, "minutes": offset_minutes, "seconds": 0},
                    "fade_in_minutes": fade_minutes,
                    "transition": 5,
                },
            )
        ],
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "brightness_scale": scale,
        "transition": 5.0,
    }
    await _advance(hass, freezer, timedelta(seconds=5))
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": remaining,
    }


@pytest.mark.parametrize(
    ("cutoff", "arrival_dt", "expect_late"),
    [
        ("23:00:00", datetime(2026, 12, 15, 22, 59, 0, tzinfo=UTC), False),
        ("23:00:00", datetime(2026, 12, 15, 23, 0, 0, tzinfo=UTC), True),
        ("00:00:00", datetime(2026, 12, 15, 23, 30, 0, tzinfo=UTC), False),
        ("00:00:00", datetime(2026, 12, 16, 0, 0, 0, tzinfo=UTC), True),
        ("01:00:00", datetime(2026, 12, 16, 1, 0, 0, tzinfo=UTC), True),
    ],
)
async def test_coming_home_late_night_scene_cutoffs(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    cutoff: str,
    arrival_dt: datetime,
    expect_late: bool,
) -> None:
    """Late-night scene activates from late_start (before or after midnight) until sunrise."""
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    freezer.move_to(arrival_dt)
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_late_scene",
                "Coming Home Late Scene",
                {
                    "zones": ["select.living_scene"],
                    "scene": "relax",
                    "late_night_mode": "scene",
                    "late_scene": "rest",
                    "late_start": cutoff,
                },
            )
        ],
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert [c.data for c in activate_calls] == [
        {
            ATTR_ENTITY_ID: ["select.living_scene"],
            "scene": "rest" if expect_late else "relax",
            "transition": 5.0,
        }
    ]


async def test_coming_home_late_start_helper_fallback_and_beats_fade(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """late_start_helper overrides cutoff, falls back when unavailable, and beats fade-join."""
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    freezer.move_to(datetime(2026, 12, 15, 22, 15, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T21:45:00+00:00"})
    hass.states.async_set("input_datetime.late", "22:00:00")
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_late_beats_fade",
                "Coming Home Late Beats Fade",
                {
                    "zones": ["select.living_scene"],
                    "scene": "relax",
                    "sunset_offset": {"hours": 0, "minutes": 0, "seconds": 0},
                    "fade_in_minutes": 60,
                    "late_night_mode": "scene",
                    "late_scene": "dimmed",
                    "late_start": "23:30:00",
                    "late_start_helper": "input_datetime.late",
                },
            )
        ],
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=5))
    assert [c.data for c in activate_calls] == [
        {"entity_id": ["select.living_scene"], "scene": "dimmed", "transition": 5.0}
    ]

    hass.states.async_set("input_datetime.late", "unavailable")
    await _arrive(hass, freezer)
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "brightness_scale": 0.5,
        "transition": 5.0,
    }
    await _advance(hass, freezer, timedelta(seconds=5))


async def test_coming_home_late_night_skip_and_manual_override(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """late_night_mode=skip blocks late arrivals silently without blocking evening or manual."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    freezer.move_to(datetime(2026, 12, 15, 23, 30, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_skip",
                "Coming Home Skip",
                {
                    "zones": ["select.living_scene"],
                    "switches": ["switch.accent_lamp"],
                    "scene": "relax",
                    "late_night_mode": "skip",
                    "late_start": "23:00:00",
                },
            )
        ],
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    state = hass.states.get("automation.coming_home_skip")
    assert state is not None
    assert state.attributes.get("last_triggered") is None
    assert activate_calls == []
    assert switch_on_calls == []
    assert events == []

    await _trigger(hass, "automation.coming_home_skip")
    assert len(activate_calls) == 1
    assert len(switch_on_calls) == 1
    assert [e.data["reason"] for e in events] == ["manual"]

    await _arrive(hass, freezer, datetime(2026, 12, 15, 22, 0, 0, tzinfo=UTC))
    assert len(activate_calls) == 2
    assert events[-1].data["reason"] == "arrival"


async def test_coming_home_default_late_scene_under_non_english_locale(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """B3: Default late_scene ('Dimmed') is passed cleanly even under a non-English locale."""
    hass.config.language = "nl"
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    freezer.move_to(datetime(2026, 12, 15, 23, 30, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_nl",
                "Thuiskomen",
                {
                    "zones": ["select.living_scene"],
                    "scene": "relax",
                    "late_night_mode": "scene",
                    "late_start": "23:00:00",
                },
            )
        ],
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert [c.data[ATTR_SCENE] for c in activate_calls] == ["Dimmed"]


# ---------------------------------------------------------------------------
# 4. bedtime.yaml
# ---------------------------------------------------------------------------


async def test_bedtime_merged_schedule_fades_and_emits_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime starts fade 15m early so lights finish off at 00:30 and emits started/finished."""
    freezer.move_to(datetime(2026, 12, 19, 0, 14, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.whole_house", STATE_ON)
    hass.states.async_set("light.garage", STATE_OFF)

    await _setup_blueprints(
        hass,
        [
            (
                "bedtime.yaml",
                "bedtime_house",
                "Bedtime House",
                {
                    "bedtime": "00:30:00",
                    "weekdays": ["fri"],
                    "lights": ["light.whole_house", "light.garage"],
                    "fade_minutes": 15,
                    "only_when_home": True,
                },
            )
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert events[0].data == {
        "routine": "bedtime",
        "phase": "started",
        "reason": "schedule",
        "source": "automation.bedtime_house",
        "zones": [],
    }
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.whole_house"], "transition": 900}

    await _advance(hass, freezer, timedelta(minutes=15))
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [
        ("started", "schedule"),
        ("finished", "schedule"),
    ]


@pytest.mark.parametrize(
    ("tz", "start_dt", "bedtime", "bedtime_helper", "weekday", "check_dst_repeat"),
    [
        ("UTC", datetime(2026, 12, 18, 23, 54, 0, tzinfo=UTC), "00:10:00", None, "fri", False),
        (
            "Europe/London",
            datetime(2026, 10, 25, 0, 14, 0, tzinfo=UTC),
            "23:00:00",
            "01:30:00",
            "sat",
            True,
        ),
    ],
    ids=["midnight_wrap_utc", "dst_fall_back_london"],
)
async def test_bedtime_midnight_and_dst_fall_back(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    tz: str,
    start_dt: datetime,
    bedtime: str,
    bedtime_helper: str | None,
    weekday: str,
    check_dst_repeat: bool,
) -> None:
    """Bedtime wraps past midnight and fires once on Europe/London fall-back."""
    await hass.config.async_set_time_zone(tz)
    freezer.move_to(start_dt)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    inputs: dict[str, Any] = {
        "bedtime": bedtime,
        "weekdays": [weekday],
        "lights": ["light.living"],
        "fade_minutes": 15,
        "only_when_home": True,
    }
    if bedtime_helper is not None:
        hass.states.async_set("input_datetime.bedtime", bedtime_helper)
        inputs["bedtime_helper"] = "input_datetime.bedtime"

    await _setup_blueprints(
        hass, [("bedtime.yaml", "bedtime_midnight_dst", "Bedtime Midnight DST", inputs)]
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 900}
    await _advance(hass, freezer, timedelta(minutes=15))
    assert [e.data["phase"] for e in events] == ["started", "finished"]
    if check_dst_repeat:
        await _advance(hass, freezer, timedelta(minutes=45))
        assert len(off_calls) == 1


async def test_bedtime_skips_when_away_and_manual_trigger_runs_with_reason_manual(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Scheduled bedtime skips when away; dashboard Run now runs with reason=manual."""
    freezer.move_to(datetime(2026, 12, 19, 0, 29, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("light.living", STATE_ON)

    await _setup_blueprints(
        hass,
        [
            (
                "bedtime.yaml",
                "bedtime_away_and_manual",
                "Bedtime Away And Manual",
                {
                    "bedtime": "00:30:00",
                    "weekdays": ["fri"],
                    "lights": ["light.living"],
                    "fade_minutes": 0,
                    "only_when_home": True,
                },
            )
        ],
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls == []
    assert events == []

    await _trigger(hass, "automation.bedtime_away_and_manual", skip_condition=True)
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 0}
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [
        ("started", "manual"),
        ("finished", "manual"),
    ]


async def test_bedtime_switches_turn_off_after_fade_before_finished_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime keeps switches on during fade, re-checks, and turns off before finished."""
    freezer.move_to(datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC))
    timeline: list[str] = []
    light_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    @callback
    def _on_routine_event(event: Event) -> None:
        timeline.append(f"event:{event.data['phase']}")

    hass.bus.async_listen(ROUTINE_EVENT, _on_routine_event)
    switch_off_calls: list[ServiceCall] = []

    async def _handle_switch_off(call: ServiceCall) -> None:
        switch_off_calls.append(call)
        timeline.append("switch.turn_off")

    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_OFF, _handle_switch_off)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("switch.accent_lamp", STATE_ON)
    hass.states.async_set("switch.turned_on_mid_fade", STATE_OFF)
    hass.states.async_set("switch.stays_off", STATE_OFF)

    await _setup_blueprints(
        hass,
        [
            (
                "bedtime.yaml",
                "bedtime_switches",
                "Bedtime Switches",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": ["light.living"],
                    "switches": [
                        "switch.accent_lamp",
                        "switch.turned_on_mid_fade",
                        "switch.stays_off",
                    ],
                    "fade_minutes": 10,
                },
            )
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(light_off_calls) == 1
    assert switch_off_calls == []
    await _advance(hass, freezer, timedelta(minutes=5))
    hass.states.async_set("switch.turned_on_mid_fade", STATE_ON)
    await _advance(hass, freezer, timedelta(minutes=5))
    assert switch_off_calls[0].data == {
        ATTR_ENTITY_ID: ["switch.accent_lamp", "switch.turned_on_mid_fade"]
    }
    assert timeline == ["event:started", "switch.turn_off", "event:finished"]


async def test_bedtime_switch_error_does_not_abort_routine(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A failing switch.turn_off call in bedtime never aborts finished or end_event."""
    async_setup_services(hass)
    switch_attempts: list[ServiceCall] = []

    async def _failing_switch(call: ServiceCall) -> None:
        switch_attempts.append(call)
        raise HomeAssistantError("offline smart plug")

    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_OFF, _failing_switch)
    events = _capture_routine_events(hass)
    end_events = async_capture_events(hass, "err_sw_bedtime_ended")
    light_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    freezer.move_to(datetime(2026, 12, 18, 22, 54, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.kitchen", STATE_ON)
    hass.states.async_set("switch.xmas", STATE_ON)

    await _setup_blueprints(
        hass,
        [
            (
                "bedtime.yaml",
                "err_sw_bedtime",
                "Err Sw Bedtime",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": ["light.kitchen"],
                    "switches": ["switch.xmas"],
                    "fade_minutes": 5,
                    "end_event": "auto",
                },
            )
        ],
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(light_off_calls) == 1
    await _advance(hass, freezer, timedelta(minutes=5))
    assert len(switch_attempts) == 1
    assert [e.data["phase"] for e in events] == ["started", "finished"]
    assert len(end_events) == 1


async def test_bedtime_helper_fallback_and_zero_fade(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime falls back from an unavailable helper and supports 0-minute fade."""
    freezer.move_to(datetime(2026, 12, 18, 22, 54, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("input_datetime.bed", "unavailable")
    hass.states.async_set("light.living", STATE_ON)

    await _setup_blueprints(
        hass,
        [
            (
                "bedtime.yaml",
                "bedtime_fallback",
                "Bedtime Fallback",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": ["light.living"],
                    "fade_minutes": 5,
                    "bedtime_helper": "input_datetime.bed",
                },
            ),
            (
                "bedtime.yaml",
                "bedtime_zero_fade",
                "Bedtime Zero Fade",
                {
                    "bedtime": "23:30:00",
                    "weekdays": ["sat"],
                    "lights": ["light.living"],
                    "fade_minutes": 0,
                },
            ),
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 300}
    await _advance(hass, freezer, timedelta(minutes=5))
    assert [e.data["phase"] for e in events] == ["started", "finished"]

    off_calls.clear()
    await _trigger(hass, "automation.bedtime_zero_fade")
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 0}


# ---------------------------------------------------------------------------
# 4b. nightlight.yaml
# ---------------------------------------------------------------------------


async def test_bedtime_chains_two_nightlight_automations_with_different_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime start_event triggers upstairs auto-off Nightlight and bedside stay-on Nightlight."""
    async_setup_services(hass)
    freezer.move_to(datetime(2026, 12, 18, 22, 44, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    _set_zone(hass, "upstairs", on=False)
    hass.states.async_set("light.bedroom", STATE_OFF)
    hass.states.async_set("light.bedroom_ceiling", STATE_OFF)
    hass.states.async_set("light.bedroom_bedside", STATE_OFF)
    hass.states.async_set(
        "select.bedroom_scene",
        "unknown",
        {
            "light_entity_id": "light.bedroom",
            "lamp_entity_ids": ["light.bedroom_ceiling", "light.bedroom_bedside"],
        },
    )

    await _setup_blueprints(
        hass,
        [
            (
                "bedtime.yaml",
                "bedtime_house",
                "Bedtime",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": ["light.living"],
                    "fade_minutes": 15,
                    "start_event": "auto",
                },
            ),
            (
                "nightlight.yaml",
                "nightlight_upstairs",
                "Upstairs Nightlight",
                {
                    "start_trigger": [{"trigger": "event", "event_type": "bedtime_started"}],
                    "zones": ["select.upstairs_scene"],
                    "scene": "Nightlight",
                    "auto_off": True,
                    "auto_off_minutes": 30,
                },
            ),
            (
                "nightlight.yaml",
                "nightlight_bedside",
                "Bedside Nightlight",
                {
                    "start_trigger": [{"trigger": "event", "event_type": "bedtime_started"}],
                    "zones": ["select.bedroom_scene"],
                    "lights": ["light.bedroom_bedside"],
                    "scene": "Nightlight",
                    "auto_off": False,
                },
            ),
        ],
    )

    # At 22:45, Bedtime starts fading living room off and fires bedtime_started -> Nightlights run.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 900}
    assert len(activate_calls) == 2
    by_zone = {tuple(c.data[ATTR_ENTITY_ID]): dict(c.data) for c in activate_calls}
    assert by_zone[("select.upstairs_scene",)] == {
        ATTR_ENTITY_ID: ["select.upstairs_scene"],
        ATTR_SCENE: "Nightlight",
        "transition": 5,
    }
    assert by_zone[("select.bedroom_scene",)] == {
        ATTR_ENTITY_ID: ["select.bedroom_scene"],
        ATTR_SCENE: "Nightlight",
        "lights": ["light.bedroom_bedside"],
        "transition": 5,
    }
    assert hass.states.get("light.bedroom_ceiling").state == STATE_OFF

    # Bedside Nightlight finishes immediately (auto_off=False) while Upstairs waits 30 min.
    bedside_phases = [
        e.data["phase"] for e in events if e.data["source"] == "automation.bedside_nightlight"
    ]
    assert bedside_phases == ["started", "finished"]

    # After 29 min, Upstairs is still on; at 30 min, only Upstairs fades off, bedside stays on.
    await _advance(hass, freezer, timedelta(minutes=29))
    assert len(off_calls) == 1
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 2
    assert off_calls[1].data == {ATTR_ENTITY_ID: ["light.upstairs"], "transition": 60}
    assert hass.states.get("light.bedroom_bedside").state == STATE_ON
    upstairs_phases = [
        e.data["phase"] for e in events if e.data["source"] == "automation.upstairs_nightlight"
    ]
    assert upstairs_phases == ["started", "finished"]


async def test_nightlight_only_if_on_and_untouched_cancellation(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Nightlight honours only_if_on and skips auto-off for rooms/lamps touched by the user."""
    freezer.move_to(datetime(2026, 12, 18, 23, 0, 0, tzinfo=UTC))
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "hall", on=True, scene_key="relax")
    _set_zone(hass, "guest", on=False)
    hass.states.async_set("light.bedroom", STATE_ON)
    hass.states.async_set("light.bedroom_left", STATE_ON)
    hass.states.async_set("light.bedroom_right", STATE_ON)
    hass.states.async_set("light.bedroom_ceiling", STATE_OFF)
    hass.states.async_set(
        "select.bedroom_scene",
        "unknown",
        {
            "light_entity_id": "light.bedroom",
            "lamp_entity_ids": [
                "light.bedroom_left",
                "light.bedroom_right",
                "light.bedroom_ceiling",
            ],
        },
    )

    await _setup_blueprints(
        hass,
        [
            (
                "nightlight.yaml",
                "nl_only_on",
                "Nightlight Only On",
                {
                    "start_trigger": [{"trigger": "event", "event_type": "go_nl"}],
                    "zones": [
                        "select.hall_scene",
                        "select.guest_scene",
                        "select.bedroom_scene",
                    ],
                    "lights": [
                        "light.bedroom_left",
                        "light.bedroom_right",
                        "light.bedroom_ceiling",
                    ],
                    "scene": "Nightlight",
                    "only_if_on": True,
                    "auto_off": True,
                    "auto_off_minutes": 20,
                },
            )
        ],
    )

    hass.bus.async_fire("go_nl")
    await _settle()
    # Guest (off) and bedroom_ceiling (off) are skipped; hall and bedroom left+right activate.
    assert len(activate_calls) == 2
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.hall_scene"],
        ATTR_SCENE: "Nightlight",
        "transition": 5,
    }
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene"],
        ATTR_SCENE: "Nightlight",
        "lights": ["light.bedroom_left", "light.bedroom_right"],
        "transition": 5,
    }

    # User switches hall to Read and changes bedroom_right to Relax -> only bedroom_left turns off.
    _set_zone(hass, "hall", on=True, scene_key="read")
    state = hass.states.get("select.bedroom_scene")
    assert state is not None
    lamp_scenes = dict(state.attributes["lamp_scenes"])
    lamp_scenes["light.bedroom_right"] = "relax"
    hass.states.async_set(
        "select.bedroom_scene", "unknown", {**state.attributes, "lamp_scenes": lamp_scenes}
    )

    await _advance(hass, freezer, timedelta(minutes=20))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom_left"], "transition": 60}


async def test_nightlight_helpers_away_state_guard_and_custom_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Nightlight honours helpers, away check, unavailable state guard, and custom events."""
    async_setup_services(hass)
    freezer.move_to(datetime(2026, 12, 18, 23, 0, 0, tzinfo=UTC))
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)
    nl_started = async_capture_events(hass, "nl_helpers_started")
    nl_ended = async_capture_events(hass, "nl_helpers_ended")

    hass.states.async_set("zone.home", "0")
    hass.states.async_set("input_boolean.trigger_flag", "unavailable")
    hass.states.async_set("input_boolean.nl_auto_off", STATE_ON)
    hass.states.async_set("input_number.nl_mins", "10")
    _set_zone(hass, "hall", on=False)

    await _setup_blueprints(
        hass,
        [
            (
                "nightlight.yaml",
                "nl_helpers",
                "NL Helpers",
                {
                    "start_trigger": [
                        {"trigger": "state", "entity_id": "input_boolean.trigger_flag", "to": "on"}
                    ],
                    "zones": ["select.hall_scene"],
                    "scene": "Nightlight",
                    "auto_off": False,
                    "auto_off_minutes": 60,
                    "auto_off_helper": "input_boolean.nl_auto_off",
                    "auto_off_minutes_helper": "input_number.nl_mins",
                    "only_when_home": True,
                    "start_event": "auto",
                    "end_event": "auto",
                },
            )
        ],
    )

    # unavailable -> on is blocked by state guard even when home.
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("input_boolean.trigger_flag", STATE_ON)
    await _settle()
    assert activate_calls == []

    # Valid off -> on while away is blocked by only_when_home.
    hass.states.async_set("input_boolean.trigger_flag", STATE_OFF)
    await _settle()
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("input_boolean.trigger_flag", STATE_ON)
    await _settle()
    assert activate_calls == []

    # Valid off -> on while home uses helper auto_off=on and live 10m duration.
    hass.states.async_set("input_boolean.trigger_flag", STATE_OFF)
    await _settle()
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("input_boolean.trigger_flag", STATE_ON)
    await _settle()
    assert len(activate_calls) == 1
    assert len(nl_started) == 1
    assert nl_ended == []

    await _advance(hass, freezer, timedelta(minutes=10))
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.hall"], "transition": 60}
    assert len(nl_ended) == 1

    # Flipping auto_off_helper to off leaves the light on indefinitely.
    off_calls.clear()
    hass.states.async_set("input_boolean.nl_auto_off", STATE_OFF)
    hass.states.async_set("input_boolean.trigger_flag", STATE_OFF)
    await _settle()
    hass.states.async_set("input_boolean.trigger_flag", STATE_ON)
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=60))
    assert off_calls == []


async def test_nightlight_skips_auto_off_when_activation_fails(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """B9: Nightlight must not turn off a room or lamp whose activate_scene failed."""

    async def _failing_activate(call: ServiceCall) -> None:
        raise HomeAssistantError("unreachable")

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE_SCENE, _failing_activate)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    events = _capture_routine_events(hass)
    freezer.move_to(datetime(2026, 12, 18, 23, 0, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "hall", on=True, scene_key="relax")
    hass.states.async_set("light.bedroom", STATE_ON)
    hass.states.async_set("light.bedroom_bedside", STATE_ON)
    hass.states.async_set(
        "select.bedroom_scene",
        "unknown",
        {
            "light_entity_id": "light.bedroom",
            "lamp_entity_ids": ["light.bedroom_bedside"],
            "lamp_scenes": {"light.bedroom_bedside": "relax"},
        },
    )

    await _setup_blueprints(
        hass,
        [
            (
                "nightlight.yaml",
                "nl_fail",
                "NL Fail",
                {
                    "start_trigger": [{"trigger": "event", "event_type": "go_fail"}],
                    "zones": ["select.hall_scene", "select.bedroom_scene"],
                    "lights": ["light.bedroom_bedside"],
                    "scene": "Nightlight",
                    "auto_off": True,
                    "auto_off_minutes": 2,
                },
            )
        ],
    )

    hass.bus.async_fire("go_fail")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=2))
    assert off_calls == []
    assert hass.states.get("select.hall_scene").attributes["scene_key"] == "relax"
    assert [e.data["phase"] for e in events] == ["started", "finished"]


# ---------------------------------------------------------------------------
# 5. leaving_home.yaml
# ---------------------------------------------------------------------------


async def test_leaving_home_delay_turns_off_lights_and_emits_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Leaving Home waits leaving_delay_minutes, turns off on lights/switches, emits event."""
    freezer.move_to(datetime(2026, 12, 15, 9, 0, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("zone.home", "2")
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("light.kitchen", STATE_OFF)
    hass.states.async_set("switch.accent_lamp", STATE_ON)
    hass.states.async_set("switch.off_plug", STATE_OFF)

    await _setup_blueprints(
        hass,
        [
            (
                "leaving_home.yaml",
                "leaving_test",
                "Leaving Test",
                {
                    "leaving_delay_minutes": 2,
                    "turn_off_lights": ["light.living", "light.kitchen"],
                    "switches": ["switch.accent_lamp", "switch.off_plug"],
                    "transition": 3,
                },
            )
        ],
    )

    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls == []
    assert switch_off_calls == []
    assert events == []

    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 3.0}
    assert switch_off_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert events[0].data == {
        "routine": "leaving_home",
        "phase": "started",
        "reason": "everyone_left",
        "source": "automation.leaving_test",
        "zones": [],
    }


# ---------------------------------------------------------------------------
# 6. away.yaml
# ---------------------------------------------------------------------------


async def test_away_rotates_single_zone_and_stops_on_return_leaving_light_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Away waits 30m, rotates 1 zone at a time, and on return leaves the lit zone on."""
    freezer.move_to(datetime(2026, 12, 15, 18, 0, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls: list[ServiceCall] = []

    async def _turn_off(call: ServiceCall) -> None:
        off_calls.append(call)
        raw = call.data.get(ATTR_ENTITY_ID, [])
        for eid in [raw] if isinstance(raw, str) else raw:
            hass.states.async_set(eid, STATE_OFF)

    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_OFF, _turn_off)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "living")
    _set_zone(hass, "study")

    await _setup_blueprints(
        hass,
        [
            (
                "away.yaml",
                "away_test",
                "Away Test",
                {
                    "away_delay_minutes": 30,
                    "away_zones": ["select.living_scene", "select.study_scene"],
                    "away_scene": "natural_light",
                    "away_min_minutes": 10,
                    "away_max_minutes": 10,
                    "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    "stop_time": "23:00:00",
                },
            )
        ],
    )

    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=29))
    assert activate_calls == []
    await _advance(hass, freezer, timedelta(minutes=1))
    assert events[0].data == {
        "routine": "away",
        "phase": "started",
        "reason": "everyone_left",
        "source": "automation.away_test",
        "zones": ["select.living_scene", "select.study_scene"],
    }
    first_scene = activate_calls[0].data[ATTR_ENTITY_ID][0]
    assert first_scene in {"select.living_scene", "select.study_scene"}
    assert activate_calls[0].data["transition"] == 2

    await _advance(hass, freezer, timedelta(seconds=2))
    assert off_calls == []
    await _advance(hass, freezer, timedelta(minutes=10))
    assert activate_calls[1].data[ATTR_ENTITY_ID][0] != first_scene
    await _advance(hass, freezer, timedelta(seconds=2))
    first_light = "light.living" if "living" in first_scene else "light.study"
    assert off_calls[0].data == {ATTR_ENTITY_ID: [first_light], "transition": 2}

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(off_calls) == 1
    assert events[-1].data == {
        "routine": "away",
        "phase": "finished",
        "reason": "someone_home",
        "source": "automation.away_test",
        "zones": ["select.living_scene", "select.study_scene"],
    }


@pytest.mark.parametrize(
    ("before_fire", "home_at_setup", "return_early", "wait_min", "expected_reason"),
    [
        pytest.param(None, False, False, 0, "sunset", id="empty_past_delay"),
        pytest.param(10, True, False, 20, None, id="left_before_sunset"),
        pytest.param(10, False, False, 20, "sunset", id="already_empty_waits"),
        pytest.param(10, False, True, None, None, id="returns_during_wait"),
    ],
)
async def test_away_sunset_delay_gate(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    before_fire: int | None,
    home_at_setup: bool,
    return_early: bool,
    wait_min: int | None,
    expected_reason: str | None,
) -> None:
    """Away sunset trigger enforces away_delay_minutes, waits if needed, and cancels on return."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(hass)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    start_dt = noon if before_fire is None else expected_fire - timedelta(minutes=before_fire)
    freezer.move_to(start_dt)
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": (expected_fire + timedelta(hours=1)).isoformat()},
    )
    hass.states.async_set("zone.home", "1" if home_at_setup else "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "away.yaml",
                "away_sunset_gate",
                "Away Sunset Gate",
                {
                    "away_delay_minutes": 30,
                    "away_zones": ["select.living_scene"],
                    "away_scene": "natural_light",
                    "away_min_minutes": 20,
                    "away_max_minutes": 20,
                    "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    "stop_time": "23:00:00",
                },
            )
        ],
    )
    if home_at_setup:
        hass.states.async_set("zone.home", "0")
        await _settle()

    await _advance(hass, freezer, expected_fire - start_dt + timedelta(seconds=1))
    if return_early:
        await _advance(hass, freezer, timedelta(minutes=5))
        hass.states.async_set("zone.home", "1")
        await _settle()
        await _advance(hass, freezer, timedelta(minutes=20))
        assert not activate_calls
        assert not events
        return

    if wait_min:
        assert not activate_calls
        await _advance(hass, freezer, timedelta(minutes=wait_min))
    assert len(activate_calls) == 1
    assert (events[0].data["routine"], events[0].data["phase"]) == ("away", "started")
    if expected_reason is not None:
        assert events[0].data["reason"] == expected_reason
    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert events[-1].data["phase"] == "finished"


@pytest.mark.parametrize(
    ("start_dt", "stop_time", "helper_state"),
    [
        (datetime(2026, 12, 16, 0, 20, 0, tzinfo=UTC), "23:59:00", "00:30:00"),
        (datetime(2026, 12, 15, 22, 50, 0, tzinfo=UTC), "23:00:00", "unavailable"),
    ],
    ids=["override", "unavailable_fallback"],
)
async def test_away_after_midnight_bedtime_and_helper_override_europe_london(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    start_dt: datetime,
    stop_time: str,
    helper_state: str,
) -> None:
    """Away honours stop_time_helper override and falls back when unavailable."""
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(start_dt)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T15:52:00+00:00"})
    hass.states.async_set("input_datetime.bedtime", helper_state)
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "away.yaml",
                "away_midnight_bed",
                "Away Midnight Bed",
                {
                    "away_delay_minutes": 30,
                    "away_zones": ["select.living_scene"],
                    "away_scene": "natural_light",
                    "away_min_minutes": 20,
                    "away_max_minutes": 20,
                    "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    "stop_time": stop_time,
                    "stop_time_helper": "input_datetime.bedtime",
                },
            )
        ],
    )

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle()
    assert len(activate_calls) == 1
    assert events[0].data["reason"] == "restart"
    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(minutes=10))
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 60}
    assert events[-1].data == {
        "routine": "away",
        "phase": "lights_off",
        "reason": "schedule",
        "source": "automation.away_midnight_bed",
        "zones": ["select.living_scene"],
    }


async def test_away_sunset_positive_offset_lengthening_days_starts_away(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Astral +30m sunset offset on lengthening days starts away cleanly despite +102s drift."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(hass)

    noon = datetime(2026, 3, 20, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    today_sunset = get_astral_event_next(hass, "sunset", noon)
    assert today_sunset is not None
    tomorrow_sunset = get_astral_event_next(hass, "sunset", today_sunset + timedelta(seconds=1))
    assert tomorrow_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": today_sunset.isoformat()})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "away.yaml",
                "away_real_sun_drift",
                "Away Real Sun Drift",
                {
                    "away_delay_minutes": 30,
                    "away_zones": ["select.living_scene"],
                    "away_scene": "natural_light",
                    "away_min_minutes": 20,
                    "away_max_minutes": 20,
                    "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
                    "stop_time": "23:00:00",
                },
            )
        ],
    )

    await _advance(hass, freezer, today_sunset - noon + timedelta(seconds=1))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": tomorrow_sunset.isoformat()})
    await _settle()
    assert activate_calls == []
    await _advance(hass, freezer, timedelta(minutes=30))
    assert len(activate_calls) == 1
    assert (events[0].data["phase"], events[0].data["reason"]) == ("started", "sunset")
    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert events[-1].data["phase"] == "finished"


async def test_away_early_stop_time_does_not_match_daylight(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Late-summer stop_time skips daylight/post-stop; empty away_scene stops silently."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")
    _set_zone(hass, "office")

    await _setup_blueprints(
        hass,
        [
            (
                "away.yaml",
                "away_summer_stop",
                "Away Summer Stop",
                {
                    "away_zones": ["select.living_scene"],
                    "away_scene": "natural_light",
                    "stop_time": "22:00:00",
                },
            ),
            (
                "away.yaml",
                "away_no_eligible",
                "Away No Eligible",
                {"away_zones": ["select.office_scene"], "away_scene": "", "stop_time": "23:00:00"},
            ),
        ],
    )

    for dt, next_set, auto in (
        (
            datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC),
            "2026-06-21T22:15:00+00:00",
            "away_summer_stop",
        ),
        (
            datetime(2026, 6, 21, 22, 30, 0, tzinfo=UTC),
            "2026-06-22T22:15:00+00:00",
            "away_summer_stop",
        ),
        (
            datetime(2026, 12, 15, 19, 0, 0, tzinfo=UTC),
            "2026-12-16T16:30:00+00:00",
            "away_no_eligible",
        ),
    ):
        freezer.move_to(dt)
        state = "above_horizon" if dt.hour == 12 else "below_horizon"
        hass.states.async_set("sun.sun", state, {"next_setting": next_set})
        await _trigger(hass, f"automation.{auto}")
    assert activate_calls == []
    assert events == []


async def test_away_rotation_crossing_stop_time_turns_off_immediately(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """If the 2s activation delay crosses stop_time, Away exits instead of sleeping 20-60m."""
    freezer.move_to(datetime(2026, 12, 15, 22, 59, 59, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")

    await _setup_blueprints(
        hass,
        [
            (
                "away.yaml",
                "away_cross_stop",
                "Away Cross Stop",
                {
                    "away_zones": ["select.living_scene"],
                    "away_scene": "natural_light",
                    "away_min_minutes": 30,
                    "away_max_minutes": 30,
                    "stop_time": "23:00:00",
                },
            )
        ],
    )

    await _trigger(hass, "automation.away_cross_stop", blocking=False)
    assert len(activate_calls) == 1
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(off_calls) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off"]


# ---------------------------------------------------------------------------
# 7. Routine event service & custom start/end events
# ---------------------------------------------------------------------------


async def test_fire_routine_event_service_validation(hass: HomeAssistant) -> None:
    """fire_routine_event fires valid custom slugs and rejects invalid or reserved names."""
    async_setup_services(hass)
    captured = async_capture_events(hass, "christmas_tree_on")

    await hass.services.async_call(
        DOMAIN,
        SERVICE_FIRE_ROUTINE_EVENT,
        {"event_type": "  christmas_tree_on  ", "event_data": {"phase": "started"}},
        blocking=True,
    )
    assert [e.data for e in captured] == [{"phase": "started"}]

    for bad_name in (
        "",
        "Bad_Event",
        "my.event",
        "a" * 65,
        "state_changed",
        "homeassistant_started",
        "automation_reloaded",
        "scenic_zha_routine",
    ):
        with pytest.raises(ServiceValidationError) as exc_info:
            await hass.services.async_call(
                DOMAIN, SERVICE_FIRE_ROUTINE_EVENT, {"event_type": bad_name}, blocking=True
            )
        assert exc_info.value.translation_key == "invalid_event_type"


@pytest.mark.parametrize(("user", "allowed"), [(None, True), ("admin", True), ("reader", False)])
async def test_fire_routine_event_service_admin_only(
    hass: HomeAssistant,
    hass_admin_user: MockUser,
    hass_read_only_user: MockUser,
    user: str | None,
    allowed: bool,
) -> None:
    """Only admins (or user-less automation calls) may fire routine events."""
    async_setup_services(hass)
    captured = async_capture_events(hass, "tag_scanned")
    user_obj = {"admin": hass_admin_user, "reader": hass_read_only_user}.get(user)
    call = hass.services.async_call(
        DOMAIN,
        SERVICE_FIRE_ROUTINE_EVENT,
        {"event_type": "tag_scanned"},
        blocking=True,
        context=Context(user_id=user_obj.id if user_obj else None),
    )
    if allowed:
        await call
    else:
        with pytest.raises(Unauthorized):
            await call
    assert len(captured) == int(allowed)


@pytest.mark.parametrize("mode", ["single_phase", "multi_phase"])
async def test_routine_blueprints_custom_start_and_end_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str
) -> None:
    """Blueprints fire off/auto/custom start & end events and ignore invalid names."""
    async_setup_services(hass)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "living")
    _mock_stateful_activate_scene(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    if mode == "single_phase":
        freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
        hass.states.async_set("light.hall", STATE_ON)
        auto_evening = async_capture_events(hass, "evening_lights_started")
        auto_coming = async_capture_events(hass, "coming_home_started")
        custom_leaving = async_capture_events(hass, "christmas_tree_on")
        routine_events = _capture_routine_events(hass)
        await _setup_blueprints(
            hass,
            [
                (
                    "evening_lights.yaml",
                    "ev_off",
                    "Evening Off",
                    {"zones": ["select.living_scene"], "start_event": "off"},
                ),
                (
                    "evening_lights.yaml",
                    "ev_auto",
                    "Evening Lights",
                    {"zones": ["select.living_scene"], "start_event": "auto"},
                ),
                (
                    "coming_home.yaml",
                    "ch_auto",
                    "Coming Home",
                    {"zones": ["select.living_scene"], "start_event": "auto"},
                ),
                (
                    "leaving_home.yaml",
                    "lh_custom",
                    "Leaving Home",
                    {"turn_off_lights": ["light.hall"], "start_event": "christmas_tree_on"},
                ),
            ],
        )
        for aid in ("evening_off", "evening_lights", "coming_home", "leaving_home"):
            await _trigger(hass, f"automation.{aid}")
        assert auto_evening[0].data == {
            "source": "automation.evening_lights",
            "automation": "Evening Lights",
            "phase": "started",
            "reason": "manual",
        }
        assert auto_coming[0].data["phase"] == "started"
        assert custom_leaving[0].data["reason"] == "manual"
        assert len(routine_events) == 4
        return

    freezer.move_to(datetime(2026, 12, 14, 18, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("light.kitchen", STATE_ON)
    _set_zone(hass, "bedroom")
    wake_started = async_capture_events(hass, "wake_up_started")
    wake_ended = async_capture_events(hass, "wake_up_ended")
    sleep_ended = async_capture_events(hass, "christmas_tree_off")
    away_started = async_capture_events(hass, "away_started")
    away_ended = async_capture_events(hass, "away_ended")

    await _setup_blueprints(
        hass,
        [
            (
                "wake_up.yaml",
                "wu_events",
                "Wake Up",
                {
                    "zones": ["select.bedroom_scene"],
                    "fade_minutes": 5,
                    "auto_off": False,
                    "start_event": "auto",
                    "end_event": "auto",
                },
            ),
            (
                "bedtime.yaml",
                "bed_events",
                "Bedtime",
                {
                    "lights": ["light.kitchen"],
                    "fade_minutes": 0,
                    "start_event": "state_changed",
                    "end_event": "christmas_tree_off",
                },
            ),
            (
                "away.yaml",
                "away_events",
                "Away",
                {
                    "away_zones": ["select.living_scene"],
                    "away_scene": "relax",
                    "stop_time": "23:00:00",
                    "start_event": "auto",
                    "end_event": "auto",
                },
            ),
        ],
    )
    await _trigger(hass, "automation.wake_up", blocking=False)
    for secs in (2, 120, 75, 69, 36):
        await _advance(hass, freezer, timedelta(seconds=secs))
    assert (len(wake_started), wake_ended[0].data["phase"]) == (1, "ended")
    await _trigger(hass, "automation.bedtime")
    assert (len(off_calls), sleep_ended[0].data["phase"]) == (1, "ended")
    hass.states.async_set("zone.home", "0")
    await _trigger(hass, "automation.away", blocking=False)
    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert (len(away_started), away_ended[0].data) == (
        1,
        {
            "source": "automation.away",
            "automation": "Away",
            "phase": "ended",
            "reason": "someone_home",
        },
    )


async def test_long_event_slug_truncated_and_away_zero_minutes_clamped(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """B20: Long auto event slugs stay <=64 chars without double _; away 0m clamps to >=1m."""
    async_setup_services(hass)
    long_alias = f"{'x' * 55} extra words"
    expected_event = f"{'x' * 55}_started"
    assert len(expected_event) <= 64
    long_events = async_capture_events(hass, expected_event)
    activate_calls = _mock_stateful_activate_scene(hass)

    freezer.move_to(datetime(2026, 12, 15, 19, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "living")
    _set_zone(hass, "study")

    await _setup_blueprints(
        hass,
        [
            (
                "evening_lights.yaml",
                "long_slug",
                long_alias,
                {"zones": [], "only_when_home": False, "start_event": "auto"},
            ),
            (
                "away.yaml",
                "away_zero",
                "Away Zero",
                {
                    "away_zones": ["select.living_scene", "select.study_scene"],
                    "away_scene": "relax",
                    "away_min_minutes": 0,
                    "away_max_minutes": 0,
                    "stop_time": "23:00:00",
                },
            ),
        ],
    )

    await _trigger(hass, f"automation.{'x' * 55}_extra_words")
    assert len(long_events) == 1

    await _trigger(hass, "automation.away_zero", blocking=False)
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(activate_calls) == 1
    await _advance(hass, freezer, timedelta(seconds=30))
    assert len(activate_calls) == 1
    await _advance(hass, freezer, timedelta(seconds=30))
    assert len(activate_calls) == 2


async def test_evening_lights_with_specific_lights(hass: HomeAssistant) -> None:
    """Evening Lights targets listed bulbs per room while keeping unlisted rooms whole-room."""
    activate_calls = _mock_stateful_activate_scene(hass)
    hass.states.async_set("zone.home", "1")
    # Living room group is on (ceiling already lit), but its floor lamp is off; hall is off.
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("light.living_ceiling", STATE_ON)
    hass.states.async_set("light.living_lamp", STATE_OFF)
    hass.states.async_set(
        "select.living_scene",
        "unknown",
        {
            "light_entity_id": "light.living",
            "lamp_entity_ids": ["light.living_ceiling", "light.living_lamp"],
        },
    )
    hass.states.async_set("light.hall", STATE_OFF)
    hass.states.async_set(
        "select.hall_scene",
        STATE_OFF,
        {"light_entity_id": "light.hall", "lamp_entity_ids": ["light.hall"]},
    )

    await _setup_blueprints(
        hass,
        [
            (
                "evening_lights.yaml",
                "evening_specific",
                "Evening Specific Lights",
                {
                    "zones": ["select.living_scene", "select.hall_scene"],
                    "lights": ["light.living_lamp"],
                    "scene": "Natural light",
                    "transition": 600,
                },
            )
        ],
    )

    await _trigger(hass, "automation.evening_specific_lights")
    assert [dict(c.data) for c in activate_calls] == [
        {ATTR_ENTITY_ID: ["select.hall_scene"], ATTR_SCENE: "Natural light", "transition": 600},
        {
            ATTR_ENTITY_ID: ["select.living_scene"],
            ATTR_SCENE: "Natural light",
            "lights": ["light.living_lamp"],
            "transition": 600,
        },
    ]

    # Triggering again skips both since hall and living_lamp are now on.
    activate_calls.clear()
    await _trigger(hass, "automation.evening_specific_lights")
    assert activate_calls == []


async def test_coming_home_with_specific_lights_and_join_fade(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Coming Home joins mid-fade on targeted lamps and skips any lamp turned off mid-fade."""
    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("light.living", STATE_OFF)
    hass.states.async_set("light.living_ceiling", STATE_OFF)
    hass.states.async_set("light.living_lamp_1", STATE_OFF)
    hass.states.async_set("light.living_lamp_2", STATE_OFF)
    hass.states.async_set(
        "select.living_scene",
        STATE_OFF,
        {
            "light_entity_id": "light.living",
            "lamp_entity_ids": [
                "light.living_ceiling",
                "light.living_lamp_1",
                "light.living_lamp_2",
            ],
        },
    )

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_specific",
                "Coming Home Specific",
                {
                    "zones": ["select.living_scene"],
                    "lights": ["light.living_lamp_1", "light.living_lamp_2"],
                    "scene": "Natural light",
                    "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    "fade_in_minutes": 60,
                    "transition": 5,
                },
            )
        ],
    )

    # Arrive 30 minutes into a 60-minute fade -> initial scale 0.50 on both lamps only.
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert dict(activate_calls[0].data) == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        ATTR_SCENE: "Natural light",
        "lights": ["light.living_lamp_1", "light.living_lamp_2"],
        "brightness_scale": 0.5,
        "transition": 5,
    }

    # User switches off lamp_2 during the 5 s jump -> only lamp_1 finishes the remaining fade.
    hass.states.async_set("light.living_lamp_2", STATE_OFF)
    await _advance(hass, freezer, timedelta(seconds=6))
    assert len(activate_calls) == 2
    assert dict(activate_calls[1].data) == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        ATTR_SCENE: "Natural light",
        "lights": ["light.living_lamp_1"],
        "transition": 1795,
    }


async def test_wake_up_with_specific_lights_sunrise_cancel_and_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up runs full sunrise and auto-off on a bedside lamp only, and cancels if turned off."""
    freezer.move_to(datetime(2026, 12, 14, 6, 30, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(hass)

    hass.states.async_set("zone.home", "1")
    # Ceiling is already on (e.g. partner's light), bedside lamp is off -> bedside lamp still runs.
    hass.states.async_set("light.bedroom", STATE_ON)
    hass.states.async_set("light.bedroom_ceiling", STATE_ON)
    hass.states.async_set("light.bedroom_bedside", STATE_OFF)
    hass.states.async_set(
        "select.bedroom_scene",
        "unknown",
        {
            "light_entity_id": "light.bedroom",
            "lamp_entity_ids": ["light.bedroom_ceiling", "light.bedroom_bedside"],
        },
    )

    await _setup_blueprints(
        hass,
        [
            (
                "wake_up.yaml",
                "wake_up_bedside",
                "Wake Up Bedside",
                {
                    "zones": ["select.bedroom_scene"],
                    "lights": ["light.bedroom_bedside"],
                    "fade_minutes": 10,
                    "finish_scene": "energize",
                    "auto_off": True,
                    "off_after_minutes": 15,
                },
            )
        ],
    )

    await _trigger(hass, "automation.wake_up_bedside", blocking=False)
    await _advance(hass, freezer, timedelta(seconds=2))
    for secs in (240, 150, 138, 72):
        await _advance(hass, freezer, timedelta(seconds=secs))

    assert [(c.data[ATTR_SCENE], c.data.get("lights")) for c in activate_calls] == [
        ("nightlight", ["light.bedroom_bedside"]),
        ("rest", ["light.bedroom_bedside"]),
        ("relax", ["light.bedroom_bedside"]),
        ("bright", ["light.bedroom_bedside"]),
        ("energize", ["light.bedroom_bedside"]),
    ]
    assert [e.data["phase"] for e in events] == ["started", "finished"]

    # Auto-off turns off only the bedside lamp, never the ceiling light or whole room.
    await _advance(hass, freezer, timedelta(minutes=15))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom_bedside"], "transition": 60}

    # Turning the bedside lamp off mid-fade cancels the sunrise cleanly.
    events.clear()
    activate_calls.clear()
    hass.states.async_set("light.bedroom_bedside", STATE_OFF)
    await _trigger(hass, "automation.wake_up_bedside", blocking=False)
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(activate_calls) == 2
    hass.states.async_set("light.bedroom_bedside", STATE_OFF)
    await _advance(hass, freezer, timedelta(seconds=240))
    assert len(activate_calls) == 2
    assert [e.data["phase"] for e in events] == ["started", "cancelled"]


async def test_nightlight_matches_localized_scene_via_scene_entities_map(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Nightlight detects success and auto-off via scene_entities_by_name / scene_entities."""
    freezer.move_to(datetime(2026, 12, 18, 23, 0, 0, tzinfo=UTC))
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    async def _activate_localized(call: ServiceCall) -> None:
        if call.data.get("lights"):
            state = hass.states.get("select.bedroom_scene")
            assert state is not None
            hass.states.async_set(
                "select.bedroom_scene",
                "unknown",
                {
                    **state.attributes,
                    "lamp_scenes": {"light.bedroom_lamp": "nachtlicht"},
                },
            )
            return
        state = hass.states.get("select.hall_scene")
        assert state is not None
        hass.states.async_set(
            "select.hall_scene",
            "nachtlicht",
            {**state.attributes, "scene_key": "nachtlicht"},
        )

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE_SCENE, _activate_localized)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.hall", STATE_ON)
    hass.states.async_set(
        "select.hall_scene",
        "read",
        {
            "light_entity_id": "light.hall",
            "scene_key": "read",
            "scene_entities": {"read": "scene.hall_read", "nachtlicht": "scene.hall_nl"},
            "scene_entities_by_name": {"Sanftes Licht": "scene.hall_nl"},
        },
    )
    hass.states.async_set("light.bedroom", STATE_ON)
    hass.states.async_set("light.bedroom_lamp", STATE_ON)
    hass.states.async_set(
        "select.bedroom_scene",
        "unknown",
        {
            "light_entity_id": "light.bedroom",
            "lamp_entity_ids": ["light.bedroom_lamp"],
            "lamp_scenes": {"light.bedroom_lamp": "read"},
            "scene_entities": {"read": "scene.bed_read", "nachtlicht": "scene.bed_nl"},
            "scene_entities_by_name": {"Sanftes Licht": "scene.bed_nl"},
        },
    )

    await _setup_blueprints(
        hass,
        [
            (
                "nightlight.yaml",
                "nl_localized",
                "Nightlight Localized",
                {
                    "start_trigger": [{"trigger": "event", "event_type": "go_nl_loc"}],
                    "zones": ["select.hall_scene", "select.bedroom_scene"],
                    "lights": ["light.bedroom_lamp"],
                    "scene": "Sanftes Licht",
                    "auto_off": True,
                    "auto_off_minutes": 10,
                },
            )
        ],
    )
    hass.bus.async_fire("go_nl_loc")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(off_calls) == 1
    assert set(off_calls[0].data[ATTR_ENTITY_ID]) == {"light.hall", "light.bedroom_lamp"}


async def test_coming_home_skips_lamp_with_cleared_scene_key_when_sk_empty(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Coming Home does not continue fading a lamp whose lamp_scenes entry was never recorded."""
    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    calls: list[ServiceCall] = []

    async def _no_lamp_key(call: ServiceCall) -> None:
        calls.append(call)
        hass.states.async_set("light.living_lamp_1", STATE_ON)

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE_SCENE, _no_lamp_key)
    hass.states.async_set("light.living", STATE_OFF)
    hass.states.async_set("light.living_lamp_1", STATE_OFF)
    hass.states.async_set(
        "select.living_scene",
        STATE_OFF,
        {"light_entity_id": "light.living", "lamp_entity_ids": ["light.living_lamp_1"]},
    )

    await _setup_blueprints(
        hass,
        [
            (
                "coming_home.yaml",
                "coming_home_empty_sk",
                "Coming Home Empty Key",
                {
                    "zones": ["select.living_scene"],
                    "lights": ["light.living_lamp_1"],
                    "scene": "Natural light",
                    "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
                    "fade_in_minutes": 60,
                    "transition": 5,
                },
            )
        ],
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(calls) == 1
    await _advance(hass, freezer, timedelta(seconds=6))
    assert len(calls) == 1


async def test_bedtime_accepts_iso_t_datetime_helper(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime schedule trigger parses ISO timestamps with a T separator."""
    freezer.move_to(datetime(2026, 12, 14, 22, 24, 0, tzinfo=UTC))
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "bedroom", on=True, scene_key="relax")
    hass.states.async_set("input_datetime.bed", "2026-12-14T22:30:00")

    await _setup_blueprints(
        hass,
        [
            (
                "bedtime.yaml",
                "bedtime_iso_t",
                "Bedtime ISO T",
                {
                    "lights": ["light.bedroom"],
                    "bedtime_helper": "input_datetime.bed",
                    "fade_minutes": 5,
                },
            )
        ],
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 300}
