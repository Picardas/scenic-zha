"""End-to-end Home Assistant tests for all six Scenic-ZHA routine blueprints."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation import (
    DOMAIN as AUTOMATION_DOMAIN,
)
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint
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
from homeassistant.util import yaml as yaml_util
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

from .common import AUTO_BP_DIR, setup_blueprint_automations

pytestmark = pytest.mark.usefixtures("cleanup_automations")

ROUTINE_EVENT = "scenic_zha_routine"
UTC = ZoneInfo("UTC")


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
    hass: HomeAssistant, automation_id: str, *, skip_condition: bool = False
) -> None:
    """Trigger an automation and wait for queued tasks to finish."""
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: automation_id, "skip_condition": skip_condition},
        blocking=True,
    )
    await hass.async_block_till_done()


_DEFAULT_SCENE_LABELS: dict[str, str] = {
    "nightlight": "Nightlight",
    "rest": "Rest",
    "relax": "Relax",
    "energize": "Energize",
    "natural_light": "Natural light",
    "read": "Read",
    "golden_hours": "Golden hours",
    "natures_colours": "Nature's colours",
}


_NAMED = {"My 24hr": "scene.my_24hr", "Movie night": "scene.movie_night"}


def _zone_attrs(
    light_entity_id: str,
    prefix: str,
    *,
    scene_key: str | None = None,
    keys: tuple[str, ...] = ("nightlight", "rest", "relax", "energize", "natural_light"),
    extra_scenes: dict[str, str] | None = None,
    scene_entities: dict[str, str] | None = None,
    scenes_by_name: dict[str, str] | None = None,
    friendly_name: str | None = None,
) -> dict[str, Any]:
    """Build ZoneSceneSelect-style state attributes for a test zone."""
    resolved_scenes = (
        dict(scene_entities)
        if scene_entities is not None
        else {**{key: f"scene.{prefix}_{key}" for key in keys}, **(extra_scenes or {})}
    )
    resolved_by_name = {
        _DEFAULT_SCENE_LABELS.get(key, key): entity_id for key, entity_id in resolved_scenes.items()
    }
    if scenes_by_name:
        resolved_by_name.update(scenes_by_name)
    attrs: dict[str, Any] = {
        "light_entity_id": light_entity_id,
        "scene_entities": resolved_scenes,
        "scene_entities_by_name": resolved_by_name,
    }
    if scene_key is not None:
        attrs["scene_key"] = scene_key
    if friendly_name is not None:
        attrs["friendly_name"] = friendly_name
    return attrs


def _set_zone(
    hass: HomeAssistant,
    select_entity: str,
    light_entity: str,
    prefix: str,
    *,
    light_state: str = STATE_OFF,
    scene_key: str | None = None,
    keys: tuple[str, ...] = ("nightlight", "rest", "relax", "energize", "natural_light"),
    extra_scenes: dict[str, str] | None = None,
    scene_entities: dict[str, str] | None = None,
    scenes_by_name: dict[str, str] | None = None,
    friendly_name: str | None = None,
) -> None:
    """Set matching light and zone select states."""
    hass.states.async_set(light_entity, light_state)
    hass.states.async_set(
        select_entity,
        scene_key or "unknown",
        _zone_attrs(
            light_entity,
            prefix,
            scene_key=scene_key,
            keys=keys,
            extra_scenes=extra_scenes,
            scene_entities=scene_entities,
            scenes_by_name=scenes_by_name,
            friendly_name=friendly_name,
        ),
    )


def _capture_routine_events(hass: HomeAssistant) -> list[Event]:
    """Capture all scenic_zha_routine events fired on the HA bus."""
    return async_capture_events(hass, ROUTINE_EVENT)


async def _setup_automation_blueprint(
    hass: HomeAssistant,
    filename: str,
    inputs_data: dict[str, Any],
    *,
    automation_id: str = "routine_test",
    alias: str = "Routine Test",
) -> None:
    """Install and set up one routine automation blueprint."""
    await setup_blueprint_automations(
        hass,
        [(filename, f"{DOMAIN}/{filename}", automation_id, alias, inputs_data)],
    )


def _mock_stateful_activate_scene(
    hass: HomeAssistant,
    select_to_zone: dict[str, tuple[str, str]],
) -> list[ServiceCall]:
    """Mock scenic_zha.activate_scene and mirror light_state/scene_key onto HA states."""
    calls: list[ServiceCall] = []

    async def _handler(call: ServiceCall) -> None:
        calls.append(call)
        scene = str(call.data[ATTR_SCENE])
        entity_ids = call.data.get(ATTR_ENTITY_ID, [])
        if isinstance(entity_ids, str):
            entity_ids = [entity_ids]
        for select_id in entity_ids:
            if select_id in select_to_zone:
                light_id, prefix = select_to_zone[select_id]
                existing = hass.states.get(select_id)
                existing_scenes = (
                    dict(existing.attributes.get("scene_entities") or {}) if existing else {}
                )
                existing_by_name = (
                    dict(existing.attributes.get("scene_entities_by_name") or {})
                    if existing
                    else {}
                )
                _set_zone(
                    hass,
                    select_id,
                    light_id,
                    prefix,
                    light_state=STATE_ON,
                    scene_key=scene,
                    keys=tuple(existing_scenes),
                    scene_entities=existing_scenes if existing else None,
                    scenes_by_name=existing_by_name if existing else None,
                )

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE_SCENE, _handler)
    return calls


# ---------------------------------------------------------------------------
# 1. wake_up.yaml
# ---------------------------------------------------------------------------


async def test_wake_up_full_sunrise_skips_on_zones_and_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up uses wake_time, works without room scenes, skips on zones, and auto-offs."""
    # 2026-12-14 is Monday; wake_time 07:00 with 30m fade starts at 06:30.
    start_dt = datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    activate_calls = _mock_stateful_activate_scene(
        hass,
        {
            "select.bedroom_scene": ("light.bedroom", "bedroom"),
            "select.closet_scene": ("light.closet", "closet"),
        },
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
    # Already-on zone must be skipped; off zone with no room scenes offered is still eligible.
    _set_zone(
        hass,
        "select.kitchen_scene",
        "light.kitchen",
        "kitchen",
        light_state=STATE_ON,
        scene_key="relax",
    )
    _set_zone(
        hass,
        "select.closet_scene",
        "light.closet",
        "closet",
        light_state=STATE_OFF,
        keys=(),
    )

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "07:00:00",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene", "select.kitchen_scene", "select.closet_scene"],
            "fade_minutes": 30,
            "start_brightness": 2,
            "auto_off": True,
            "off_after_minutes": 60,
        },
        automation_id="wake_up_test",
        alias="Wake Up Test",
    )

    # Advance to 06:30 -> triggers sunrise and starts Nightlight at brightness=2.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene", "select.closet_scene"],
        ATTR_SCENE: "nightlight",
        "brightness": 2,
        "transition": 0,
    }
    assert [
        (e.data["routine"], e.data["phase"], e.data["reason"], e.data["zones"]) for e in events
    ] == [
        ("wake_up", "started", "schedule", ["select.bedroom_scene", "select.closet_scene"]),
    ]
    assert events[0].data["source"] == "automation.wake_up_test"

    # +2s -> Rest @ 14% (40% of 1800s = 720s)
    await _advance(hass, freezer, timedelta(seconds=2))
    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene", "select.closet_scene"],
        ATTR_SCENE: "rest",
        "brightness": 36,
        "transition": 720,
    }

    # +720s -> Relax @ 40% (25% of 1800s = 450s)
    await _advance(hass, freezer, timedelta(seconds=720))
    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene", "select.closet_scene"],
        ATTR_SCENE: "relax",
        "brightness": 102,
        "transition": 450,
    }

    # +450s -> Bright @ 80% (23% of 1800s = 414s)
    await _advance(hass, freezer, timedelta(seconds=450))
    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene", "select.closet_scene"],
        ATTR_SCENE: "bright",
        "brightness": 204,
        "transition": 414,
    }

    # +414s -> Energize @ 100% (remaining 12% = 216s)
    await _advance(hass, freezer, timedelta(seconds=414))
    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene", "select.closet_scene"],
        ATTR_SCENE: "energize",
        "brightness": 255,
        "transition": 216,
    }

    # +216s -> finished event
    await _advance(hass, freezer, timedelta(seconds=216))
    assert events[-1].data == {
        "routine": "wake_up",
        "phase": "finished",
        "reason": "schedule",
        "source": "automation.wake_up_test",
        "zones": ["select.bedroom_scene", "select.closet_scene"],
    }
    assert off_calls == []

    # +60m -> auto_off turns untouched zones off with 60s transition.
    await _advance(hass, freezer, timedelta(minutes=60))
    assert len(off_calls) == 1
    assert off_calls[0].data == {
        ATTR_ENTITY_ID: ["light.bedroom", "light.closet"],
        "transition": 60,
    }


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
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.bedroom_scene": ("light.bedroom", "bedroom")}
    )

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("input_datetime.wake", "unavailable")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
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
        automation_id="wake_cancel",
        alias="Wake Up",
    )

    # Trigger at 06:50 via fallback to typed wake_time 07:00.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1  # nightlight
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(activate_calls) == 2  # rest (240s)

    if stage == "rest_scene_change":
        # User manually switches scene to Read mid-fade -> cancels before Relax.
        _set_zone(
            hass,
            "select.bedroom_scene",
            "light.bedroom",
            "bedroom",
            light_state=STATE_ON,
            scene_key="read",
        )
        await _advance(hass, freezer, timedelta(seconds=240))
        assert len(activate_calls) == 2
    else:
        for secs in (240, 150, 138):
            await _advance(hass, freezer, timedelta(seconds=secs))
        assert activate_calls[-1].data[ATTR_SCENE] == "daylight_bright"
        _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
        await _advance(hass, freezer, timedelta(seconds=72))

    assert [e.data["phase"] for e in events] == ["started", "cancelled"]
    assert len(ended) == 1
    assert ended[0].data["reason"] == "cancelled"
    await _advance(hass, freezer, timedelta(minutes=15))
    assert off_calls == []

    if stage == "rest_scene_change":
        # Run to completion into auto_off delay, then confirm re-trigger restarts cleanly.
        events.clear()
        _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
        await hass.services.async_call(
            AUTOMATION_DOMAIN,
            "trigger",
            {ATTR_ENTITY_ID: "automation.wake_up", "skip_condition": False},
            blocking=False,
        )
        await _settle()
        for secs in (2, 240, 150, 138, 72):
            await _advance(hass, freezer, timedelta(seconds=secs))
        assert [e.data["phase"] for e in events] == ["started", "finished"]
        _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
        await hass.services.async_call(
            AUTOMATION_DOMAIN,
            "trigger",
            {ATTR_ENTITY_ID: "automation.wake_up", "skip_condition": False},
            blocking=False,
        )
        await _settle()
        assert [e.data["phase"] for e in events] == ["started", "finished", "started"]


@pytest.mark.parametrize(
    ("tz", "start_dt", "wake_time", "weekday", "full_fade"),
    [
        # 00:15 Saturday with 30m fade triggers Friday 23:45.
        ("UTC", datetime(2026, 12, 18, 23, 44, 0, tzinfo=UTC), "00:15:00", "sat", False),
        # Spring-forward 02:15 BST = 01:15 UTC; fade starts 00:45 GMT.
        ("Europe/London", datetime(2026, 3, 29, 0, 44, 0, tzinfo=UTC), "02:15:00", "sun", True),
        # Nonexistent spring-forward 01:30 evaluates safely and triggers on time.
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
        _mock_stateful_activate_scene(hass, {"select.bedroom_scene": ("light.bedroom", "bedroom")})
        if full_fade
        else async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": wake_time,
            "weekdays": [weekday],
            "zones": ["select.bedroom_scene"],
            "fade_minutes": 30,
            "auto_off": False,
        },
        automation_id="wake_tz",
        alias="Wake TZ",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1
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


# ---------------------------------------------------------------------------
# 2. evening_lights.yaml
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "helper_lead",
    [None, "0", "30"],
    ids=["typed_offset", "helper_zero", "helper_30"],
)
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

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        inputs,
        automation_id="evening_plug_event",
        alias="Evening Plug Event",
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
        # The typed hour-before offset passes without starting anything.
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
    hass.states.async_set("input_number.fade", "2")  # minutes, overrides the typed 6 s
    hass.states.async_set("switch.holiday_lights", STATE_ON)
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    _set_zone(hass, "select.hall_scene", "light.hall", "hall", light_state=STATE_ON)
    # a room that does not list the scene in its own options is still activated
    _set_zone(hass, "select.office_scene", "light.office", "office", keys=("rest",))

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": ["select.living_scene", "select.hall_scene", "select.office_scene"],
            "switches": ["switch.accent_lamp", "switch.holiday_lights"],
            "scene": "relax",
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "only_when_home": True,
            "transition": 6,
            "fade_in_helper": "input_number.fade",
        },
        automation_id="evening_home_gate",
        alias="Evening Home Gate",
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
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene", "select.office_scene"],
        "scene": "relax",
        "transition": 120.0,
    }
    assert len(switch_on_calls) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert events[-1].data == {
        "routine": "evening_lights",
        "phase": "started",
        "reason": "manual",
        "source": "automation.evening_home_gate",
        "zones": ["select.living_scene", "select.hall_scene", "select.office_scene"],
    }


# ---------------------------------------------------------------------------
# 3. coming_home.yaml
# ---------------------------------------------------------------------------


async def _run_coming_home_switches(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    events: list[Any],
    activate_calls: list[Any],
    switch_on_calls: list[Any],
) -> None:
    freezer.move_to(datetime(2026, 12, 15, 11, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    hass.states.async_set("switch.already_on", STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": [],
            "switches": ["switch.accent_lamp", "switch.already_on"],
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
        },
        automation_id="coming_home_switches",
        alias="Coming Home Switches",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    state = hass.states.get("automation.coming_home_switches")
    assert state is not None
    assert state.attributes.get("last_triggered") is None
    assert switch_on_calls == []
    assert events == []

    hass.states.async_set("zone.home", "0")
    await _settle()
    await _trigger(hass, "automation.coming_home_switches", skip_condition=False)
    assert activate_calls == []
    assert len(switch_on_calls) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert events[-1].data == {
        "routine": "coming_home",
        "phase": "started",
        "reason": "manual",
        "source": "automation.coming_home_switches",
        "zones": [],
    }

    switch_on_calls.clear()
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    await _advance(hass, freezer, timedelta(hours=5))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(switch_on_calls) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert (events[-1].data["phase"], events[-1].data["reason"]) == ("started", "arrival")


@pytest.mark.parametrize("mode", ["rooms", "switches_only"])
async def test_coming_home_dark_window_arrival_and_switches(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str
) -> None:
    """Coming home activates off rooms/switches only in dark window; manual bypasses when away."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)
    if mode == "switches_only":
        await _run_coming_home_switches(hass, freezer, events, activate_calls, switch_on_calls)
        return

    freezer.move_to(datetime(2026, 12, 15, 15, 45, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    _set_zone(hass, "select.hall_scene", "light.hall", "hall", light_state=STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene", "select.hall_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "transition": 7,
        },
        automation_id="coming_home_arrival",
        alias="Coming Home Arrival",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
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

    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(hours=9, minutes=15))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 2
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 7.0,
    }
    assert (events[-1].data["phase"], events[-1].data["reason"]) == ("started", "arrival")


@pytest.mark.parametrize("helper_lead", [None, "0"], ids=["typed_offset", "helper_zero"])
async def test_coming_home_positive_offset_and_helper_override(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, helper_lead: str | None
) -> None:
    """Positive sunset_offset gates dusk arrivals; sunset_minutes_helper=0 overrides it."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    # Sunset passed at 18:00; +30m offset opens at ~18:30.
    freezer.move_to(datetime(2026, 12, 15, 18, 10, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T18:00:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    inputs: dict[str, Any] = {
        "zones": ["select.living_scene"],
        "scene": "relax",
        "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
    }
    if helper_lead is not None:
        hass.states.async_set("input_number.lead", helper_lead)
        inputs["sunset_minutes_helper"] = "input_number.lead"

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        inputs,
        automation_id="coming_home_dusk",
        alias="Coming Home Dusk",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    if helper_lead is None:
        # 18:10 (before 18:30 offset) -> skipped; 18:35 (past offset) -> fires.
        assert activate_calls == []
        assert events == []
        hass.states.async_set("zone.home", "0")
        await _settle()
        await _advance(hass, freezer, timedelta(minutes=25))
        hass.states.async_set("zone.home", "1")
        await _settle()

    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["select.living_scene"]
    assert (events[-1].data["phase"], events[-1].data["reason"]) == ("started", "arrival")


# ---------------------------------------------------------------------------
# 4. bedtime.yaml
# ---------------------------------------------------------------------------


async def test_bedtime_merged_schedule_fades_holds_nightlight_and_emits_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime starts fade 15m early so lights finish off at 00:30, then holds nightlight."""
    # 2026-12-19 is Saturday; 00:30 Saturday counts as Friday night ('fri'), fade starts 00:15.
    start_dt = datetime(2026, 12, 19, 0, 14, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    scene_map = {
        "select.bedroom_scene": ("light.bedroom", "bedroom"),
        "select.hall_scene": ("light.hall", "hall"),
    }
    activate_calls = _mock_stateful_activate_scene(hass, scene_map)

    # The helper (30) overrides the typed 60 minutes.
    hass.states.async_set("input_number.nightlight", "30.0")
    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.whole_house", STATE_ON)
    hass.states.async_set("light.garage", STATE_OFF)
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        scene_key="relax",
    )
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_ON,
        scene_key="relax",
    )
    _set_zone(
        hass,
        "select.guest_scene",
        "light.guest",
        "guest",
        light_state=STATE_OFF,
    )

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "00:30:00",
            "weekdays": ["fri"],
            "lights": ["light.whole_house", "light.garage"],
            "nightlight_zones": [
                "select.bedroom_scene",
                "select.hall_scene",
                "select.guest_scene",
            ],
            "fade_minutes": 15,
            "nightlight_minutes": 60,
            "nightlight_minutes_helper": "input_number.nightlight",
            "only_when_home": True,
        },
        automation_id="bedtime_house",
        alias="Bedtime House",
    )

    # Advance to 00:15 (15m before Sleep time 00:30) -> fade starts and nightlights switch on.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(events) == 1
    assert events[0].data == {
        "routine": "bedtime",
        "phase": "started",
        "reason": "schedule",
        "source": "automation.bedtime_house",
        "zones": ["select.bedroom_scene", "select.hall_scene", "select.guest_scene"],
    }
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.whole_house"], "transition": 900}
    assert activate_calls == []

    # +1s: active nightlight zones switch to nightlight (off guest zone skipped).
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene", "select.hall_scene"],
        "scene": "Nightlight",
        "transition": 5,
    }

    # +15m: normal lights finish fading off -> lights_off event fires (nightlights still on).
    await _advance(hass, freezer, timedelta(minutes=15))
    assert [e.data["phase"] for e in events] == ["started", "lights_off"]
    assert events[-1].data["reason"] == "schedule"
    assert len(off_calls) == 1

    # User changes hall from nightlight to read before 30m hold ends -> hall stays on.
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_ON,
        scene_key="read",
    )

    # +29m: nightlight still holding (30m AFTER fade_minutes).
    await _advance(hass, freezer, timedelta(minutes=29))
    assert len(off_calls) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off"]

    # +1m (30m after lights_off): turns off bedroom only (transition=60) and emits finished.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 2
    assert off_calls[1].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [
        ("started", "schedule"),
        ("lights_off", "schedule"),
        ("finished", "schedule"),
    ]
    assert events[-1].data["source"] == "automation.bedtime_house"


@pytest.mark.parametrize(
    ("tz", "start_dt", "bedtime", "bedtime_helper", "weekday", "check_dst_repeat"),
    [
        # 2026-12-18 Fri; 00:10 Sat counts as 'fri', fade starts Fri 23:55.
        ("UTC", datetime(2026, 12, 18, 23, 54, 0, tzinfo=UTC), "00:10:00", None, "fri", False),
        # 2026-10-25 00:14 UTC = 01:14 BST (fall-back); 01:30 helper fires once at 01:15 BST.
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
        "nightlight_zones": [],
        "fade_minutes": 15,
        "nightlight_minutes": 0,
        "only_when_home": True,
    }
    if bedtime_helper is not None:
        hass.states.async_set("input_datetime.bedtime", bedtime_helper)
        inputs["bedtime_helper"] = "input_datetime.bedtime"

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        inputs,
        automation_id="bedtime_midnight_dst",
        alias="Bedtime Midnight DST",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 900}
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [("started", "schedule")]

    await _advance(hass, freezer, timedelta(minutes=15))
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [
        ("started", "schedule"),
        ("lights_off", "schedule"),
        ("finished", "schedule"),
    ]
    if check_dst_repeat:
        # Repeated 01:15 GMT (01:15 UTC) must not re-fire.
        await _advance(hass, freezer, timedelta(minutes=44))
        assert len(off_calls) == 1
        await _advance(hass, freezer, timedelta(minutes=1))
        assert len(off_calls) == 1


async def test_bedtime_skips_when_away_and_manual_trigger_runs_with_reason_manual(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Scheduled bedtime skips when away; dashboard Run now runs with reason=manual."""
    start_dt = datetime(2026, 12, 19, 0, 29, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("light.living", STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "00:30:00",
            "weekdays": ["fri"],
            "lights": ["light.living"],
            "nightlight_zones": [],
            "fade_minutes": 0,
            "nightlight_minutes": 0,
            "only_when_home": True,
        },
        automation_id="bedtime_away_and_manual",
        alias="Bedtime Away And Manual",
    )

    # Scheduled time passes while home is empty -> skipped!
    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls == []
    assert events == []

    # Manual Run now via automation.trigger (as dashboard card sends skip_condition=true) -> runs!
    await _trigger(hass, "automation.bedtime_away_and_manual", skip_condition=True)

    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 0}
    assert [(e.data["phase"], e.data["reason"], e.data["source"]) for e in events] == [
        ("started", "manual", "automation.bedtime_away_and_manual"),
        ("lights_off", "manual", "automation.bedtime_away_and_manual"),
        ("finished", "manual", "automation.bedtime_away_and_manual"),
    ]


# ---------------------------------------------------------------------------
# 5. leaving_home.yaml
# ---------------------------------------------------------------------------


async def test_leaving_home_delay_turns_off_lights_and_emits_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Leaving Home waits leaving_delay_minutes, turns off on lights/switches, emits event."""
    start_dt = datetime(2026, 12, 15, 9, 0, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "2")
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("light.kitchen", STATE_OFF)
    hass.states.async_set("switch.accent_lamp", STATE_ON)
    hass.states.async_set("switch.off_plug", STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "leaving_home.yaml",
        {
            "leaving_delay_minutes": 2,
            "turn_off_lights": ["light.living", "light.kitchen"],
            "switches": ["switch.accent_lamp", "switch.off_plug"],
            "transition": 3,
        },
        automation_id="leaving_test",
        alias="Leaving Test",
    )

    # Everyone leaves -> nothing happens yet after 1 minute.
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=1))
    assert off_calls == []
    assert switch_off_calls == []
    assert events == []

    # After 2 minutes total -> turns off on lights & switches and fires leaving_home/started.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 3.0}
    assert len(switch_off_calls) == 1
    assert switch_off_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert len(events) == 1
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
    start_dt = datetime(2026, 12, 15, 18, 0, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls: list[ServiceCall] = []

    async def _turn_off(call: ServiceCall) -> None:
        off_calls.append(call)
        entity_ids = call.data.get(ATTR_ENTITY_ID, [])
        if isinstance(entity_ids, str):
            entity_ids = [entity_ids]
        for eid in entity_ids:
            hass.states.async_set(eid, STATE_OFF)

    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_OFF, _turn_off)

    scene_map = {
        "select.living_scene": ("light.living", "living"),
        "select.study_scene": ("light.study", "study"),
    }
    activate_calls = _mock_stateful_activate_scene(hass, scene_map)

    freezer.move_to(start_dt)
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    _set_zone(hass, "select.study_scene", "light.study", "study", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_delay_minutes": 30,
            "away_zones": ["select.living_scene", "select.study_scene"],
            "away_scene": "natural_light",
            "away_min_minutes": 10,
            "away_max_minutes": 10,
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "stop_time": "23:00:00",
        },
        automation_id="away_test",
        alias="Away Test",
    )

    # Everyone leaves at 18:00 -> after 29m nothing yet; at 30m away starts!
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=29))
    assert activate_calls == []
    assert events == []

    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(events) == 1
    assert events[0].data == {
        "routine": "away",
        "phase": "started",
        "reason": "everyone_left",
        "source": "automation.away_test",
        "zones": ["select.living_scene", "select.study_scene"],
    }
    assert len(activate_calls) == 1
    first_scene = activate_calls[0].data[ATTR_ENTITY_ID][0]
    assert first_scene in {"select.living_scene", "select.study_scene"}
    assert activate_calls[0].data["transition"] == 2

    # +2s (post-activate delay) + 10m timeout -> rotates to the OTHER zone and turns first off!
    await _advance(hass, freezer, timedelta(seconds=2))
    assert off_calls == []
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(activate_calls) == 2
    second_scene = activate_calls[1].data[ATTR_ENTITY_ID][0]
    assert second_scene != first_scene
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(off_calls) == 1
    first_light = "light.living" if "living" in first_scene else "light.study"
    assert off_calls[0].data == {ATTR_ENTITY_ID: [first_light], "transition": 2}

    # Someone returns home -> emits away/finished and leaves the currently-lit zone ON!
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


# ---------------------------------------------------------------------------
# 7. Europe/London DST transition (Coming Home)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sunset_offset_minutes", "arrivals"),
    [
        (0, [(datetime(2026, 3, 28, 19, 0, 0, tzinfo=UTC), True)]),
        (
            30,
            [
                (datetime(2026, 3, 28, 18, 50, 0, tzinfo=UTC), False),
                (datetime(2026, 3, 28, 19, 5, 0, tzinfo=UTC), True),
            ],
        ),
    ],
)
async def test_coming_home_dst_eve_sunset_window_europe_london(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    sunset_offset_minutes: int,
    arrivals: list[tuple[datetime, bool]],
) -> None:
    """Clock-change-eve arrival with sun below_horizon respects the UTC sunset offset."""
    await hass.config.async_set_time_zone("Europe/London")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    # 2026-03-28 (spring-forward eve): today's sunset (~18:27Z) passed; tomorrow's next_setting
    # is 19:29+01:00 (18:29Z), so -86400 s + 30 min puts the dark window start at 18:59Z.
    freezer.move_to(arrivals[0][0])
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-03-29T19:29:00+01:00"},
    )
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": 0, "minutes": sunset_offset_minutes, "seconds": 0},
        },
        automation_id="coming_home_dst_eve",
        alias="Coming Home DST Eve",
    )

    expected_fires = 0
    for arrival_dt, should_fire in arrivals:
        hass.states.async_set("zone.home", "0")
        await _settle()
        freezer.move_to(arrival_dt)
        hass.states.async_set("zone.home", "1")
        await _settle()
        if should_fire:
            expected_fires += 1
        assert len(activate_calls) == expected_fires
        assert len(events) == expected_fires

    assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["select.living_scene"]
    assert events[-1].data == {
        "routine": "coming_home",
        "phase": "started",
        "reason": "arrival",
        "source": "automation.coming_home_dst_eve",
        "zones": ["select.living_scene"],
    }


# ---------------------------------------------------------------------------
# 8. Edge cases & drift regression coverage
# ---------------------------------------------------------------------------


async def test_wake_up_manual_off_and_multi_zone_partial_cancel_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Turning one zone off mid-fade cancels only that zone; bright finish auto-offs hall only."""
    start_dt = datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    activate_calls = _mock_stateful_activate_scene(
        hass,
        {
            "select.bedroom_scene": ("light.bedroom", "bedroom"),
            "select.hall_scene": ("light.hall", "hall"),
        },
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
    _set_zone(hass, "select.hall_scene", "light.hall", "hall", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "07:00:00",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene", "select.hall_scene"],
            "finish_scene": "bright",
            "fade_minutes": 10,
            "auto_off": True,
            "off_after_minutes": 10,
        },
        automation_id="wake_partial_cancel",
        alias="Wake Partial Cancel",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=2))
    assert set(activate_calls[-1].data[ATTR_ENTITY_ID]) == {
        "select.bedroom_scene",
        "select.hall_scene",
    }
    assert activate_calls[-1].data[ATTR_SCENE] == "rest"

    # User manually turns bedroom light OFF during Rest step.
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    # Relax -> Bright@204 -> Bright@255 proceed on hall only.
    for secs, expected_scene, expected_bri in (
        (240, "relax", 102),
        (150, "bright", 204),
        (138, "bright", 255),
    ):
        await _advance(hass, freezer, timedelta(seconds=secs))
        assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["select.hall_scene"]
        assert activate_calls[-1].data[ATTR_SCENE] == expected_scene
        assert activate_calls[-1].data["brightness"] == expected_bri
    await _advance(hass, freezer, timedelta(seconds=72))
    assert events[-1].data["phase"] == "finished"
    assert events[-1].data["zones"] == ["select.hall_scene"]

    # Even if user later turns bedroom back on to Bright, auto_off spares bedroom.
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        scene_key="bright",
    )
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.hall"], "transition": 60}


@pytest.mark.parametrize(
    (
        "start_before_fire_minutes",
        "home_at_setup",
        "return_during_wait",
        "expected_delay_minutes",
        "expected_reason",
    ),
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
    start_before_fire_minutes: int | None,
    home_at_setup: bool,
    return_during_wait: bool,
    expected_delay_minutes: int | None,
    expected_reason: str | None,
) -> None:
    """Away sunset trigger enforces away_delay_minutes, waits if needed, and cancels on return."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {"select.living_scene": ("light.living", "living")},
    )

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    start_dt = (
        noon
        if start_before_fire_minutes is None
        else expected_fire - timedelta(minutes=start_before_fire_minutes)
    )
    next_sunset = expected_fire + timedelta(hours=1)

    freezer.move_to(start_dt)
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("zone.home", "1" if home_at_setup else "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_delay_minutes": 30,
            "away_zones": ["select.living_scene"],
            "away_scene": "natural_light",
            "away_min_minutes": 20,
            "away_max_minutes": 20,
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "stop_time": "23:00:00",
        },
        automation_id="away_sunset_gate",
        alias="Away Sunset Gate",
    )

    if home_at_setup:
        hass.states.async_set("zone.home", "0")
        await _settle()

    await _advance(hass, freezer, expected_fire - start_dt + timedelta(seconds=1))
    if return_during_wait:
        assert not activate_calls
        await _advance(hass, freezer, timedelta(minutes=5))
        hass.states.async_set("zone.home", "1")
        await _settle()
        await _advance(hass, freezer, timedelta(minutes=20))
        assert not activate_calls
        assert not events
        return

    if expected_delay_minutes:
        assert not activate_calls
        assert not events
        if home_at_setup:
            await _advance(hass, freezer, timedelta(minutes=expected_delay_minutes - 1))
            assert not activate_calls
            assert not events
            await _advance(hass, freezer, timedelta(minutes=1))
        else:
            await _advance(hass, freezer, timedelta(minutes=expected_delay_minutes))

    assert len(activate_calls) == 1
    assert len(events) == 1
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

    scene_map = {
        "select.living_scene": ("light.living", "living"),
    }
    activate_calls = _mock_stateful_activate_scene(hass, scene_map)

    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T15:52:00+00:00"},
    )
    hass.states.async_set("input_datetime.bedtime", helper_state)
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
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
        automation_id="away_midnight_bed",
        alias="Away Midnight Bed",
    )

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle()
    assert len(activate_calls) == 1
    assert events[0].data["reason"] == "restart"
    assert events[0].data["phase"] == "started"

    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 60}
    assert events[-1].data == {
        "routine": "away",
        "phase": "lights_off",
        "reason": "schedule",
        "source": "automation.away_midnight_bed",
        "zones": ["select.living_scene"],
    }


async def test_date_only_helper_does_not_error_in_wake_up_or_bedtime(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Date-only optional time helpers safely evaluate triggers to false without errors."""
    freezer.move_to(datetime(2026, 12, 20, 6, 30, 0, tzinfo=UTC))
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    hass.states.async_set("input_datetime.wake_time", "2026-12-20")
    hass.states.async_set("input_datetime.bedtime", "2026-12-20")
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await setup_blueprint_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_date_only",
                "Wake Date Only",
                {
                    "wake_time": "07:00:00",
                    "wake_time_helper": "input_datetime.wake_time",
                    "zones": ["select.bedroom_scene"],
                },
            ),
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_date_only",
                "Bedtime Date Only",
                {
                    "bedtime": "23:00:00",
                    "bedtime_helper": "input_datetime.bedtime",
                    "lights": ["light.living"],
                },
            ),
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert activate_calls == []
    assert off_calls == []


async def test_away_sunset_positive_offset_lengthening_days_starts_away(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Astral +30m sunset offset on lengthening days starts away cleanly despite +102s drift."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    scene_map = {
        "select.living_scene": ("light.living", "living"),
    }
    activate_calls = _mock_stateful_activate_scene(hass, scene_map)

    noon = datetime(2026, 3, 20, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    today_sunset = get_astral_event_next(hass, "sunset", noon)
    assert today_sunset is not None
    tomorrow_sunset = get_astral_event_next(hass, "sunset", today_sunset + timedelta(seconds=1))
    assert tomorrow_sunset is not None
    assert (tomorrow_sunset - today_sunset - timedelta(days=1)).total_seconds() > 60

    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": today_sunset.isoformat()})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_delay_minutes": 30,
            "away_zones": ["select.living_scene"],
            "away_scene": "natural_light",
            "away_min_minutes": 20,
            "away_max_minutes": 20,
            "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
            "stop_time": "23:00:00",
        },
        automation_id="away_real_sun_drift",
        alias="Away Real Sun Drift",
    )

    await _advance(hass, freezer, today_sunset - noon + timedelta(seconds=1))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": tomorrow_sunset.isoformat()})
    await _settle()
    assert activate_calls == []
    assert events == []

    await _advance(hass, freezer, timedelta(minutes=30))
    assert len(activate_calls) == 1
    assert len(events) == 1
    assert events[0].data["phase"] == "started"
    assert events[0].data["reason"] == "sunset"

    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert events[-1].data["phase"] == "finished"


# ---------------------------------------------------------------------------
# 9. Blueprint schema validation, optional switches picker, and runtime warnings
# ---------------------------------------------------------------------------


_ROOM_SCENE_SELECTOR: dict[str, Any] = {
    "state": {
        "entity_id": "sensor.scenic_zha_scenes",
        "hide_states": ["unavailable", "unknown"],
    }
}


def _assert_routine_scene_input(
    filename: str,
    blueprint: Blueprint,
    top_inputs: dict[str, Any],
    adv_inputs: dict[str, Any],
    scene_input: str | None,
    scene_in_advanced: bool,
) -> None:
    """Assert placement and room-scene selector for a routine blueprint's scene input."""
    if scene_input is None:
        return
    assert scene_input in blueprint.inputs
    assert (scene_input in adv_inputs) is scene_in_advanced
    assert (scene_input in top_inputs) is (not scene_in_advanced)
    if filename == "wake_up.yaml":
        return
    container = adv_inputs if scene_in_advanced else top_inputs
    assert container[scene_input]["selector"] == _ROOM_SCENE_SELECTOR


@pytest.mark.parametrize(
    ("filename", "has_switches", "scene_input", "scene_in_advanced"),
    [
        ("evening_lights.yaml", True, "scene", False),
        ("coming_home.yaml", True, "scene", False),
        ("leaving_home.yaml", True, None, False),
        ("bedtime.yaml", True, "nightlight_scene", False),
        ("wake_up.yaml", False, "finish_scene", False),
        ("away.yaml", False, "away_scene", True),
    ],
)
def test_all_routine_blueprints_validate_against_schema(
    filename: str, has_switches: bool, scene_input: str | None, scene_in_advanced: bool
) -> None:
    """Every routine blueprint validates against AUTOMATION_BLUEPRINT_SCHEMA."""
    raw = yaml_util.load_yaml(str(AUTO_BP_DIR / filename))
    assert isinstance(raw, dict)
    blueprint = Blueprint(
        raw,
        path=f"{DOMAIN}/{filename}",
        expected_domain=AUTOMATION_DOMAIN,
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )
    assert ("switches" in blueprint.inputs) is has_switches
    top_inputs = raw["blueprint"]["input"]
    adv_inputs = top_inputs["advanced"]["input"]
    assert "switches" not in top_inputs
    assert ("switches" in adv_inputs) is has_switches
    _assert_routine_scene_input(
        filename, blueprint, top_inputs, adv_inputs, scene_input, scene_in_advanced
    )
    if filename == "away.yaml":
        assert [k for k in top_inputs if k != "advanced"] == ["away_zones"]
        for key in ("away_scene", "sunset_offset", "stop_time", "away_delay_minutes"):
            assert key in adv_inputs
    if filename == "bedtime.yaml":
        keys = list(adv_inputs)
        start = keys.index("bedtime_helper")
        assert keys[start : start + 4] == [
            "bedtime_helper",
            "use_nightlights_helper",
            "nightlight_auto_off_helper",
            "nightlight_minutes_helper",
        ]
        for key in ("use_nightlights_helper", "nightlight_auto_off_helper"):
            assert adv_inputs[key]["selector"]["entity"]["filter"] == [{"domain": "input_boolean"}]
    if filename == "wake_up.yaml":
        assert "after_wake" not in blueprint.inputs
        assert [
            opt["value"] for opt in top_inputs["finish_scene"]["selector"]["select"]["options"]
        ] == ["bright", "read", "cool_bright", "concentrate", "energize", "daylight_bright"]
        keys = list(adv_inputs)
        assert keys[keys.index("wake_time_helper") + 1 : keys.index("wake_time_helper") + 3] == [
            "auto_off_helper",
            "off_after_helper",
        ]
        for key, domain in (
            ("auto_off_helper", "input_boolean"),
            ("off_after_helper", "input_number"),
        ):
            assert adv_inputs[key]["selector"]["entity"]["filter"] == [{"domain": domain}]
    if filename == "evening_lights.yaml":
        keys = list(adv_inputs)
        assert keys.index("sunset_minutes_helper") + 1 == keys.index("fade_in_helper")
    if filename == "coming_home.yaml":
        assert top_inputs["late_scene"]["selector"] == _ROOM_SCENE_SELECTOR
        _assert_coming_home_schema(adv_inputs)


async def test_bedtime_switches_turn_off_after_fade_before_lights_off_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime keeps switches on during fade, re-checks, turns off before lights_off."""
    # 2026-12-18 is Friday; bedtime 23:00 with 10m fade starts at 22:50.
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

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "weekdays": ["fri"],
            "lights": ["light.living"],
            "nightlight_zones": [],
            "switches": [
                "switch.accent_lamp",
                "switch.turned_on_mid_fade",
                "switch.stays_off",
            ],
            "fade_minutes": 10,
            "nightlight_minutes": 0,
        },
        automation_id="bedtime_switches",
        alias="Bedtime Switches",
    )

    # 22:50 -> fade starts; switches must remain untouched during fade.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(light_off_calls) == 1
    assert switch_off_calls == []
    assert timeline == ["event:started"]

    # Halfway through fade, user turns on switch.turned_on_mid_fade.
    await _advance(hass, freezer, timedelta(minutes=5))
    hass.states.async_set("switch.turned_on_mid_fade", STATE_ON)
    assert switch_off_calls == []

    # Remaining 5m elapse (23:00 Sleep time) -> both on switches turn off BEFORE lights_off event!
    await _advance(hass, freezer, timedelta(minutes=5))
    assert len(switch_off_calls) == 1
    assert switch_off_calls[0].data == {
        ATTR_ENTITY_ID: ["switch.accent_lamp", "switch.turned_on_mid_fade"]
    }
    assert timeline == [
        "event:started",
        "switch.turn_off",
        "event:lights_off",
        "event:finished",
    ]


async def test_bedtime_switch_error_does_not_abort_routine(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A failing switch.turn_off call in bedtime never aborts lights_off, finished or nightlight."""
    switch_attempts: list[ServiceCall] = []

    async def _failing_switch(call: ServiceCall) -> None:
        switch_attempts.append(call)
        raise HomeAssistantError("offline smart plug")

    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_ON, _failing_switch)
    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_OFF, _failing_switch)
    events = _capture_routine_events(hass)
    light_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    freezer.move_to(datetime(2026, 12, 18, 22, 54, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.kitchen", STATE_ON)
    hass.states.async_set("switch.xmas", STATE_ON)
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        keys=("nightlight",),
    )
    stateful = _mock_stateful_activate_scene(
        hass,
        {
            "select.bedroom_scene": ("light.bedroom", "bedroom"),
        },
    )
    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "weekdays": ["fri"],
            "lights": ["light.kitchen"],
            "nightlight_zones": ["select.bedroom_scene"],
            "switches": ["switch.xmas"],
            "fade_minutes": 5,
            "nightlight_minutes": 2,
        },
        automation_id="err_sw_bedtime",
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(stateful) == 1
    await _advance(hass, freezer, timedelta(minutes=5))
    assert len(switch_attempts) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off"]
    await _advance(hass, freezer, timedelta(minutes=2))
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]
    assert any(call.data[ATTR_ENTITY_ID] == ["light.bedroom"] for call in light_off_calls)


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
    assert len(captured) == 1
    assert captured[0].data == {"phase": "started"}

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
                DOMAIN,
                SERVICE_FIRE_ROUTINE_EVENT,
                {"event_type": bad_name},
                blocking=True,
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
    user_id = {"admin": hass_admin_user, "reader": hass_read_only_user}.get(user)
    context = Context(user_id=user_id.id if user_id else None)

    call = hass.services.async_call(
        DOMAIN,
        SERVICE_FIRE_ROUTINE_EVENT,
        {"event_type": "tag_scanned"},
        blocking=True,
        context=context,
    )
    if allowed:
        await call
    else:
        with pytest.raises(Unauthorized):
            await call
    assert len(captured) == int(allowed)


async def _run_single_phase_custom_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.hall", STATE_ON)
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("natural_light",),
    )
    _mock_stateful_activate_scene(hass, {"select.living_scene": ("light.living", "living")})
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    auto_evening = async_capture_events(hass, "evening_lights_started")
    auto_coming = async_capture_events(hass, "coming_home_started")
    custom_leaving = async_capture_events(hass, "christmas_tree_on")
    routine_events = _capture_routine_events(hass)

    await setup_blueprint_automations(
        hass,
        [
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "ev_off",
                "Evening Off",
                {"zones": ["select.living_scene"], "start_event": "off"},
            ),
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "ev_auto",
                "Evening Lights",
                {"zones": ["select.living_scene"], "start_event": "auto"},
            ),
            (
                "coming_home.yaml",
                f"{DOMAIN}/coming_home.yaml",
                "ch_auto",
                "Coming Home",
                {"zones": ["select.living_scene"], "start_event": "auto"},
            ),
            (
                "leaving_home.yaml",
                f"{DOMAIN}/leaving_home.yaml",
                "lh_custom",
                "Leaving Home",
                {"turn_off_lights": ["light.hall"], "start_event": "christmas_tree_on"},
            ),
        ],
    )

    await _trigger(hass, "automation.evening_off")
    assert auto_evening == []
    await _trigger(hass, "automation.evening_lights")
    await _trigger(hass, "automation.coming_home")
    await _trigger(hass, "automation.leaving_home")

    assert len(auto_evening) == 1
    assert auto_evening[0].data == {
        "source": "automation.evening_lights",
        "automation": "Evening Lights",
        "phase": "started",
        "reason": "manual",
    }
    assert len(auto_coming) == 1
    assert auto_coming[0].data["phase"] == "started"
    assert len(custom_leaving) == 1
    assert custom_leaving[0].data["reason"] == "manual"
    assert len(routine_events) == 4


@pytest.mark.parametrize("mode", ["single_phase", "multi_phase"])
async def test_routine_blueprints_custom_start_and_end_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, mode: str
) -> None:
    """Blueprints fire off/auto/custom start & end events and ignore invalid names."""
    async_setup_services(hass)
    if mode == "single_phase":
        await _run_single_phase_custom_events(hass, freezer)
        return

    freezer.move_to(datetime(2026, 12, 14, 18, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.kitchen", STATE_ON)
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("relax",),
    )
    _mock_stateful_activate_scene(
        hass,
        {
            "select.living_scene": ("light.living", "living"),
            "select.bedroom_scene": ("light.bedroom", "bedroom"),
        },
    )
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    wake_started = async_capture_events(hass, "wake_up_started")
    wake_ended = async_capture_events(hass, "wake_up_ended")
    sleep_ended = async_capture_events(hass, "christmas_tree_off")
    away_started = async_capture_events(hass, "away_started")
    away_ended = async_capture_events(hass, "away_ended")

    await setup_blueprint_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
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
                f"{DOMAIN}/bedtime.yaml",
                "bed_events",
                "Bedtime",
                {
                    "lights": ["light.kitchen"],
                    "fade_minutes": 0,
                    "nightlight_minutes": 0,
                    "start_event": "state_changed",
                    "end_event": "christmas_tree_off",
                },
            ),
            (
                "away.yaml",
                f"{DOMAIN}/away.yaml",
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

    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.wake_up", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=2))
    for secs in (120, 75, 69, 36):
        await _advance(hass, freezer, timedelta(seconds=secs))
    assert len(wake_started) == 1
    assert len(wake_ended) == 1
    assert wake_ended[0].data["phase"] == "ended"

    await _trigger(hass, "automation.bedtime")
    assert len(off_calls) == 1
    assert len(sleep_ended) == 1
    assert sleep_ended[0].data["phase"] == "ended"

    hass.states.async_set("zone.home", "0")
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.away", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(away_started) == 1
    assert len(away_ended) == 1
    assert away_ended[0].data == {
        "source": "automation.away",
        "automation": "Away",
        "phase": "ended",
        "reason": "someone_home",
    }


@pytest.mark.parametrize(
    ("filename", "zone_var", "scene_var", "extra_inputs"),
    [
        ("evening_lights.yaml", "zones", "scene", {"only_when_home": False}),
        ("coming_home.yaml", "zones", "scene", {}),
        (
            "away.yaml",
            "away_zones",
            "away_scene",
            {"away_delay_minutes": 30, "stop_time": "23:00:00"},
        ),
    ],
)
async def test_single_dropdown_custom_24hr_and_saved_scene_across_routines(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    filename: str,
    zone_var: str,
    scene_var: str,
    extra_inputs: dict[str, Any],
) -> None:
    """Routines start the chosen scene on off rooms even when not added to a room."""
    freezer.move_to(datetime(2026, 12, 15, 19, 0, 0, tzinfo=UTC))
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "0" if filename == "away.yaml" else "1")
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        keys=("relax",),
        scenes_by_name=_NAMED,
    )
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        keys=("relax",),
        scenes_by_name=_NAMED,
    )

    await setup_blueprint_automations(
        hass,
        [
            (
                filename,
                f"{DOMAIN}/{filename}",
                "custom_ok",
                "Custom OK",
                {
                    zone_var: ["select.living_scene", "select.office_scene"],
                    scene_var: "My 24hr",
                    **extra_inputs,
                },
            ),
            (
                filename,
                f"{DOMAIN}/{filename}",
                "saved_by_name",
                "Saved By Name",
                {
                    zone_var: ["select.living_scene", "select.office_scene"],
                    scene_var: "Movie night",
                    **extra_inputs,
                },
            ),
            (
                filename,
                f"{DOMAIN}/{filename}",
                "legacy_key",
                "Legacy Key",
                {
                    zone_var: ["select.living_scene"],
                    scene_var: "relax",
                    **extra_inputs,
                },
            ),
        ],
    )

    both = ["select.living_scene", "select.office_scene"]

    async def _run(automation: str, scene: str, rooms: list[str]) -> None:
        await hass.services.async_call(
            AUTOMATION_DOMAIN,
            "trigger",
            {ATTR_ENTITY_ID: f"automation.{automation}", "skip_condition": False},
            blocking=filename != "away.yaml",
        )
        await _settle()
        data = activate_calls[-1].data
        assert data[ATTR_SCENE] == scene
        if filename == "away.yaml" and len(rooms) > 1:
            # away rotates through the rooms one at a time
            assert len(data[ATTR_ENTITY_ID]) == 1
            assert data[ATTR_ENTITY_ID][0] in rooms
        else:
            assert data[ATTR_ENTITY_ID] == rooms
        if filename == "away.yaml":
            await _advance(hass, freezer, timedelta(seconds=2))
            hass.states.async_set("zone.home", "1")
            await _settle()
            hass.states.async_set("zone.home", "0")
            await _settle()

    await _run("custom_ok", "My 24hr", both)
    await _run("saved_by_name", "Movie night", both)
    await _run("legacy_key", "relax", ["select.living_scene"])
    assert len(activate_calls) == 3


async def test_bedtime_custom_nightlight_scene_and_hold_check(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Activate chosen nightlight scene by name, skip hold-off on change, and test key/blank."""
    start_dt = datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    scene_map = {
        "select.bedroom_scene": ("light.bedroom", "bedroom"),
        "select.office_scene": ("light.office", "office"),
    }
    activate_calls = _mock_stateful_activate_scene(hass, scene_map)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    for select_id, light_id, prefix in (
        ("select.bedroom_scene", "light.bedroom", "bedroom"),
        ("select.office_scene", "light.office", "office"),
    ):
        _set_zone(
            hass,
            select_id,
            light_id,
            prefix,
            light_state=STATE_ON,
            scene_key="relax",
            keys=("relax",),
            scenes_by_name={"My Bedtime": "scene.my_bedtime"},
        )

    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_custom",
                "Bedtime Custom",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": [],
                    "nightlight_zones": ["select.bedroom_scene", "select.office_scene"],
                    "nightlight_scene": "My Bedtime",
                    "fade_minutes": 10,
                    "nightlight_minutes": 20,
                },
            ),
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_legacy",
                "Bedtime Legacy Key",
                {
                    "bedtime": "23:30:00",
                    "weekdays": ["fri"],
                    "lights": [],
                    "nightlight_zones": ["select.bedroom_scene"],
                    "nightlight_scene": "rest",
                    "fade_minutes": 0,
                    "nightlight_minutes": 0,
                },
            ),
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_blank",
                "Bedtime Blank",
                {
                    "bedtime": "23:45:00",
                    "weekdays": ["fri"],
                    "lights": [],
                    "nightlight_zones": ["select.bedroom_scene"],
                    "nightlight_scene": "",
                    "fade_minutes": 0,
                    "nightlight_minutes": 0,
                },
            ),
        ],
    )

    # 22:50: fade starts; +1s activates My Bedtime on bedroom/office.
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene", "select.office_scene"],
        "scene": "My Bedtime",
        "transition": 5,
    }

    # +10m: fade finishes (lights_off), bedroom/office remain on My Bedtime.
    await _advance(hass, freezer, timedelta(minutes=10))
    assert events[-1].data["phase"] == "lights_off"
    assert off_calls == []

    # User switches Office manually to Relax during hold -> only Bedroom turns off after 20m.
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_ON,
        scene_key="relax",
        keys=("relax",),
    )
    await _advance(hass, freezer, timedelta(minutes=20))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}
    assert events[-1].data["phase"] == "finished"

    # Legacy canonical key (`rest`) activates rest on the bedroom and turns light.bedroom off.
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        scene_key="relax",
        keys=("relax", "rest"),
    )
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.bedtime_legacy_key", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=1))
    assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["select.bedroom_scene"]
    assert activate_calls[-1].data[ATTR_SCENE] == "rest"
    assert off_calls[-1].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}

    # Blank nightlight_scene (`""`) skips nightlight activation.
    hass.states.async_set("light.bedroom", STATE_ON)
    await _trigger(hass, "automation.bedtime_blank")
    assert len(activate_calls) == 2


async def test_wake_up_auto_off_helpers_override_typed_inputs(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up helpers override typed wake_time, auto_off, and off_after_minutes."""
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.bedroom_scene": ("light.bedroom", "bedroom")}
    )
    freezer.move_to(datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    # Typed inputs say 09:00, auto_off=False, 60m; helpers say 07:00, on, and 20m.
    hass.states.async_set("input_datetime.wake_override", "07:00:00")
    hass.states.async_set("input_boolean.auto_off", STATE_ON)
    hass.states.async_set("input_number.off_after", "20")
    _set_zone(
        hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF, keys=()
    )

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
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
        automation_id="wake_helpers",
        alias="Wake Helpers",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    for secs in (2, 720, 450, 414, 216):
        await _advance(hass, freezer, timedelta(seconds=secs))
    assert [
        (c.data[ATTR_SCENE], c.data["brightness"], c.data["transition"]) for c in activate_calls
    ] == [
        ("nightlight", 2, 0),
        ("rest", 36, 720),
        ("relax", 102, 450),
        ("bright", 204, 414),
        ("energize", 255, 216),
    ]
    assert [e.data["phase"] for e in events] == ["started", "finished"]
    assert off_calls == []
    await _advance(hass, freezer, timedelta(minutes=20))
    assert [c.data[ATTR_ENTITY_ID] for c in off_calls] == [["light.bedroom"]]


@pytest.mark.parametrize(
    ("lights", "helper_state", "auto_off", "expected_initial_off", "outcome"),
    [
        (["light.living"], STATE_OFF, {}, ["light.living", "light.bedroom"], "no_hold"),
        # When an on light group already contains the nightlight room's light, don't duplicate it.
        (["light.whole_house"], STATE_OFF, {}, ["light.whole_house"], "no_hold"),
        (["light.living"], STATE_ON, {}, ["light.living"], "hold_and_off"),
        (["light.living"], "unavailable", {}, ["light.living"], "hold_and_off"),
        (["light.living"], None, {"nightlight_auto_off": False}, ["light.living"], "stay_lit"),
        (
            ["light.living"],
            None,
            {
                "nightlight_auto_off": True,
                "nightlight_auto_off_helper": "input_boolean.nightlight_off",
            },
            ["light.living"],
            "stay_lit",
        ),
    ],
    ids=[
        "use_nl_off_disjoint",
        "use_nl_off_group_member",
        "use_nl_on",
        "use_nl_unavailable",
        "auto_off_input",
        "auto_off_helper",
    ],
)
async def test_bedtime_nightlight_helper_modes(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    lights: list[str],
    helper_state: str | None,
    auto_off: dict[str, Any],
    expected_initial_off: list[str],
    outcome: str,
) -> None:
    """Bedtime honours use_nightlights_helper and nightlight_auto_off input/helper."""
    start_dt = datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {
            "select.bedroom_scene": ("light.bedroom", "bedroom"),
            "select.guest_scene": ("light.guest", "guest"),
        },
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("light.whole_house", STATE_ON, {"entity_id": ["light.bedroom"]})
    hass.states.async_set("switch.accent_lamp", STATE_ON)
    hass.states.async_set("input_boolean.nightlight_off", STATE_OFF)
    if helper_state is not None:
        hass.states.async_set("input_boolean.use_nightlights", helper_state)
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        scene_key="relax",
        keys=("nightlight", "relax"),
        friendly_name="Bedroom",
    )
    _set_zone(
        hass,
        "select.guest_scene",
        "light.guest",
        "guest",
        light_state=STATE_OFF,
        keys=("nightlight", "relax"),
        friendly_name="Guest",
    )

    inputs: dict[str, Any] = {
        "bedtime": "23:00:00",
        "weekdays": ["fri"],
        "lights": lights,
        "nightlight_zones": ["select.bedroom_scene", "select.guest_scene"],
        "nightlight_scene": "Nightlight",
        "switches": ["switch.accent_lamp"],
        "fade_minutes": 10,
        "nightlight_minutes": 20,
        **auto_off,
    }
    if helper_state is not None:
        inputs["use_nightlights_helper"] = "input_boolean.use_nightlights"

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        inputs,
        automation_id="bedtime_nl_modes",
        alias="Bedtime NL Modes",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: expected_initial_off, "transition": 600}

    if outcome == "no_hold":
        assert activate_calls == []
        await _advance(hass, freezer, timedelta(minutes=10))
        assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]
        await _advance(hass, freezer, timedelta(minutes=30))
        assert len(off_calls) == 1
        return

    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene"],
        "scene": "Nightlight",
        "transition": 5,
    }
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(switch_off_calls) == 1
    if outcome == "stay_lit":
        assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]
        await _advance(hass, freezer, timedelta(minutes=30))
        assert len(off_calls) == 1
        assert hass.states.get("light.bedroom").state == STATE_ON
    else:
        assert [e.data["phase"] for e in events] == ["started", "lights_off"]
        await _advance(hass, freezer, timedelta(minutes=20))
        assert len(off_calls) == 2
        assert off_calls[1].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}
        assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]


# ---------------------------------------------------------------------------
# 10. Blueprint bug-sweep regressions
# ---------------------------------------------------------------------------


async def test_away_early_stop_time_does_not_match_daylight(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Late-summer stop_time skips daylight/post-stop; empty away_scene stops silently."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    _set_zone(
        hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF, keys=("rest",)
    )

    await setup_blueprint_automations(
        hass,
        [
            (
                "away.yaml",
                f"{DOMAIN}/away.yaml",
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
                f"{DOMAIN}/away.yaml",
                "away_no_eligible",
                "Away No Eligible",
                {
                    "away_zones": ["select.office_scene"],
                    "away_scene": "",
                    "stop_time": "23:00:00",
                },
            ),
        ],
    )

    freezer.move_to(datetime(2026, 6, 21, 12, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-06-21T22:15:00+00:00"})
    await _trigger(hass, "automation.away_summer_stop", skip_condition=False)
    assert activate_calls == []
    assert events == []

    freezer.move_to(datetime(2026, 6, 21, 22, 30, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-06-22T22:15:00+00:00"})
    await _trigger(hass, "automation.away_summer_stop", skip_condition=False)
    assert activate_calls == []
    assert events == []

    freezer.move_to(datetime(2026, 12, 15, 19, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    await _trigger(hass, "automation.away_no_eligible", skip_condition=False)
    assert activate_calls == []
    assert events == []


async def test_away_rotation_crossing_stop_time_turns_off_immediately(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """If the 2s activation delay crosses stop_time, Away exits instead of sleeping 20-60m."""
    freezer.move_to(datetime(2026, 12, 15, 22, 59, 59, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.living_scene": ("light.living", "living")}
    )

    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_zones": ["select.living_scene"],
            "away_scene": "natural_light",
            "away_min_minutes": 30,
            "away_max_minutes": 30,
            "stop_time": "23:00:00",
        },
        automation_id="away_cross_stop",
        alias="Away Cross Stop",
    )

    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.away_cross_stop", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    assert len(activate_calls) == 1
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(off_calls) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off"]


async def test_evening_lights_manual_run_does_not_block_helper_trigger(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A manual afternoon test within 6h does not suppress the scheduled sunset_helper run."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    # Start 2 hours before sunset (well inside the old 6h block window).
    start = next_sunset - timedelta(hours=2)
    freezer.move_to(start)
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("input_number.lead", "30")
    hass.states.async_set("zone.home", "1")

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": [],
            "sunset_minutes_helper": "input_number.lead",
        },
        automation_id="evening_manual_then_helper",
        alias="Evening Manual Then Helper",
    )

    await _trigger(hass, "automation.evening_manual_then_helper")
    assert [e.data["reason"] for e in events] == ["manual"]

    # Advance through the helper target minute (30m before sunset).
    await _advance(hass, freezer, timedelta(minutes=88))
    for _ in range(5):
        await _advance(hass, freezer, timedelta(minutes=1))
    assert [e.data["reason"] for e in events] == ["manual", "sunset"]


async def test_bedtime_helper_fallback_live_nl_minutes_and_zero_fade_skip(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bedtime falls back from unavailable helper, reads nl minutes live, skips nl in fade=0."""
    freezer.move_to(datetime(2026, 12, 18, 22, 54, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.bedroom_scene": ("light.bedroom", "bedroom")}
    )

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("input_datetime.bed", "unavailable")
    hass.states.async_set("input_number.nl_mins", "30")
    hass.states.async_set("light.living", STATE_ON)
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_ON)

    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_live_nl",
                "Bedtime Live NL",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": ["light.living", "light.bedroom"],
                    "nightlight_zones": ["select.bedroom_scene"],
                    "fade_minutes": 5,
                    "nightlight_minutes": 60,
                    "bedtime_helper": "input_datetime.bed",
                    "nightlight_minutes_helper": "input_number.nl_mins",
                },
            ),
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_zero_fade",
                "Bedtime Zero Fade",
                {
                    "bedtime": "23:30:00",
                    "weekdays": ["sat"],
                    "lights": ["light.living", "light.bedroom"],
                    "nightlight_zones": ["select.bedroom_scene"],
                    "fade_minutes": 0,
                    "nightlight_minutes": 0,
                },
            ),
        ],
    )

    # Scheduled run starts at 22:55 via fallback to typed bedtime 23:00; light.bedroom skipped.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 300}
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(activate_calls) == 1

    # Change nightlight_minutes_helper mid-fade to 10m; it should take effect after fade ends.
    hass.states.async_set("input_number.nl_mins", "10")
    await _advance(hass, freezer, timedelta(minutes=5))
    assert [e.data["phase"] for e in events] == ["started", "lights_off"]
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(off_calls) == 2
    assert off_calls[1].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]

    # Manual fade=0 run also excludes active nightlight room light.bedroom from turn_off.
    off_calls.clear()
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_ON)
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.bedtime_zero_fade", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 0}
    await _advance(hass, freezer, timedelta(seconds=1))


async def test_evening_lights_activate_scene_error_does_not_abort_routine(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A failing activate_scene (e.g. room-only Saved scene) still turns on plugs and emits."""
    attempts: list[ServiceCall] = []

    async def _failing_activate(call: ServiceCall) -> None:
        attempts.append(call)
        raise HomeAssistantError("scene_not_found")

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE_SCENE, _failing_activate)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)
    events = _capture_routine_events(hass)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    _set_zone(hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": ["select.office_scene"],
            "switches": ["switch.accent_lamp"],
            "scene": "Movie night",
        },
        automation_id="evening_activate_err",
        alias="Evening Activate Err",
    )

    await _trigger(hass, "automation.evening_activate_err")
    assert len(attempts) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert [e.data["phase"] for e in events] == ["started"]


def _assert_coming_home_schema(adv_inputs: dict[str, Any]) -> None:
    """Check Coming Home's helper order and selector filters."""
    keys = list(adv_inputs)
    start = keys.index("sunset_minutes_helper")
    assert keys[start : start + 3] == [
        "sunset_minutes_helper",
        "fade_in_helper",
        "late_start_helper",
    ]
    assert adv_inputs["fade_in_helper"]["selector"]["entity"]["filter"] == [
        {"domain": "input_number"}
    ]
    assert adv_inputs["late_start_helper"]["selector"]["entity"]["filter"] == [
        {"domain": ["input_datetime", "time"]}
    ]


async def test_coming_home_mid_fade_join_and_edge_cases(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Mid-fade arrival scales, fades untouched rooms, and skips 2nd call when changed/late."""
    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {
            "select.living_scene": ("light.living", "living"),
            "select.hall_scene": ("light.hall", "hall"),
            "select.kitchen_scene": ("light.kitchen", "kitchen"),
        },
    )
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    # Sunset 16:30, lead helper 60m (start 15:30), fade helper 30m (end 16:00).
    # Arrive at 15:45 (halfway): scale=0.5, transition=5s, remaining=895s.
    freezer.move_to(datetime(2026, 12, 15, 15, 45, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("input_number.lead", "60")
    hass.states.async_set("input_number.fade", "30")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    _set_zone(hass, "select.hall_scene", "light.hall", "hall", light_state=STATE_OFF)
    _set_zone(hass, "select.kitchen_scene", "light.kitchen", "kitchen", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene", "select.hall_scene", "select.kitchen_scene"],
            "switches": ["switch.accent_lamp"],
            "scene": "relax",
            "transition": 5,
            "sunset_minutes_helper": "input_number.lead",
            "fade_in_helper": "input_number.fade",
        },
        automation_id="coming_home_fade_join",
        alias="Coming Home Fade Join",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()

    # Initial scaled call, switch turn-on, and started event fire immediately.
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene", "select.hall_scene", "select.kitchen_scene"],
        "scene": "relax",
        "brightness_scale": 0.5,
        "transition": 5.0,
    }
    assert len(switch_on_calls) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert [e.data["phase"] for e in events] == ["started"]

    # During the 5 s jump, user turns hall off and switches kitchen to another scene.
    _set_zone(hass, "select.hall_scene", "light.hall", "hall", light_state=STATE_OFF)
    _set_zone(
        hass,
        "select.kitchen_scene",
        "light.kitchen",
        "kitchen",
        light_state=STATE_ON,
        scene_key="bright",
    )
    await _advance(hass, freezer, timedelta(seconds=5))

    assert len(activate_calls) == 2
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 895,
    }

    # All rooms changed during the 5 s jump -> no 2nd call.
    activate_calls.clear()
    for select_id, light_id, prefix in (
        ("select.living_scene", "light.living", "living"),
        ("select.hall_scene", "light.hall", "hall"),
        ("select.kitchen_scene", "light.kitchen", "kitchen"),
    ):
        _set_zone(hass, select_id, light_id, prefix, light_state=STATE_OFF)
    hass.states.async_set("zone.home", "0")
    await _settle()
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data["brightness_scale"] == 0.5
    for select_id, light_id, prefix in (
        ("select.living_scene", "light.living", "living"),
        ("select.hall_scene", "light.hall", "hall"),
        ("select.kitchen_scene", "light.kitchen", "kitchen"),
    ):
        _set_zone(hass, select_id, light_id, prefix, light_state=STATE_OFF)
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 1

    # Near end of fade (15:59:50) and post-fade (16:10) -> single unscaled call each.
    for arrival_dt in (
        datetime(2026, 12, 15, 15, 59, 50, tzinfo=UTC),
        datetime(2026, 12, 15, 16, 10, 0, tzinfo=UTC),
    ):
        activate_calls.clear()
        for select_id, light_id, prefix in (
            ("select.living_scene", "light.living", "living"),
            ("select.hall_scene", "light.hall", "hall"),
            ("select.kitchen_scene", "light.kitchen", "kitchen"),
        ):
            _set_zone(hass, select_id, light_id, prefix, light_state=STATE_OFF)
        hass.states.async_set("zone.home", "0")
        await _settle()
        freezer.move_to(arrival_dt)
        hass.states.async_set("zone.home", "1")
        await _settle()
        await _advance(hass, freezer, timedelta(seconds=5))
        assert len(activate_calls) == 1
        assert activate_calls[0].data == {
            ATTR_ENTITY_ID: ["select.living_scene", "select.hall_scene", "select.kitchen_scene"],
            "scene": "relax",
            "transition": 5.0,
        }


@pytest.mark.parametrize(
    (
        "arrival_dt",
        "next_setting",
        "offset_minutes",
        "fade_minutes",
        "expected_scale",
        "expected_remaining",
    ),
    [
        # Today's sunset passed at 16:30; +30m offset -> 17:00, fade 20m, arrive 17:10.
        (
            datetime(2026, 12, 15, 17, 10, 0, tzinfo=UTC),
            "2026-12-16T16:30:00+00:00",
            30,
            20,
            0.5,
            595,
        ),
        # Lengthening-day drift (tomorrow 18:02): arriving at 18:01 clamps elapsed to 0 -> 0.01.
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
    expected_scale: float,
    expected_remaining: int,
) -> None:
    """Mid-fade works below horizon with positive offset and lengthening-day drift clamping."""
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.living_scene": ("light.living", "living")}
    )

    freezer.move_to(arrival_dt)
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": next_setting})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": 0, "minutes": offset_minutes, "seconds": 0},
            "fade_in_minutes": fade_minutes,
            "transition": 5,
        },
        automation_id="coming_home_below_fade",
        alias="Coming Home Below Fade",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "brightness_scale": expected_scale,
        "transition": 5.0,
    }
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 2
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": expected_remaining,
    }


@pytest.mark.parametrize(
    ("cutoff", "arrival_dt", "expect_late"),
    [
        ("23:00:00", datetime(2026, 12, 15, 22, 59, 0, tzinfo=UTC), False),
        ("23:00:00", datetime(2026, 12, 15, 23, 0, 0, tzinfo=UTC), True),
        ("23:00:00", datetime(2026, 12, 16, 1, 30, 0, tzinfo=UTC), True),
        ("00:00:00", datetime(2026, 12, 15, 23, 30, 0, tzinfo=UTC), False),
        ("00:00:00", datetime(2026, 12, 16, 0, 0, 0, tzinfo=UTC), True),
        ("00:00:00", datetime(2026, 12, 16, 6, 30, 0, tzinfo=UTC), True),
        ("01:00:00", datetime(2026, 12, 16, 0, 30, 0, tzinfo=UTC), False),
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
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "late_night_mode": "scene",
            "late_scene": "rest",
            "late_start": cutoff,
        },
        automation_id="coming_home_late_scene",
        alias="Coming Home Late Scene",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "rest" if expect_late else "relax",
        "transition": 5.0,
    }


async def test_coming_home_late_start_helper_fallback_and_beats_fade(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """late_start_helper overrides cutoff, falls back when unavailable, and beats fade-join."""
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    freezer.move_to(datetime(2026, 12, 15, 22, 15, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T21:45:00+00:00"})
    hass.states.async_set("input_datetime.late", "22:00:00")
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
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
        automation_id="coming_home_late_beats_fade",
        alias="Coming Home Late Beats Fade",
    )

    # 22:15 is mid-fade (21:45..22:45), but helper cutoff 22:00 wins -> single unscaled late scene.
    hass.states.async_set("zone.home", "1")
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "dimmed",
        "transition": 5.0,
    }

    # Helper unavailable falls back to typed 23:30 -> now mid-fade with relax (0.5).
    hass.states.async_set("input_datetime.late", "unavailable")
    hass.states.async_set("zone.home", "0")
    await _settle()
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 2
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
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "switches": ["switch.accent_lamp"],
            "scene": "relax",
            "late_night_mode": "skip",
            "late_start": "23:00:00",
        },
        automation_id="coming_home_skip",
        alias="Coming Home Skip",
    )

    # Late arrival fails conditions silently (no last_triggered update).
    hass.states.async_set("zone.home", "1")
    await _settle()
    state = hass.states.get("automation.coming_home_skip")
    assert state is not None
    assert state.attributes.get("last_triggered") is None
    assert activate_calls == []
    assert switch_on_calls == []
    assert events == []

    # Manual trigger still runs even with skip_condition=False during late night.
    await _trigger(hass, "automation.coming_home_skip", skip_condition=False)
    assert len(activate_calls) == 1
    assert len(switch_on_calls) == 1
    assert [e.data["reason"] for e in events] == ["manual"]

    # Earlier evening arrival (22:00) runs normally.
    hass.states.async_set("zone.home", "0")
    await _settle()
    freezer.move_to(datetime(2026, 12, 15, 22, 0, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 2
    assert events[-1].data["reason"] == "arrival"
