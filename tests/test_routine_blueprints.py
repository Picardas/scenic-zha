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


async def test_wake_up_aborts_with_cancelled_on_manual_off_or_scene_change(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up emits cancelled and stops if the zone is turned off or changed mid-fade."""
    start_dt = datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {"select.bedroom_scene": ("light.bedroom", "bedroom")},
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "07:00:00",
            "zones": ["select.bedroom_scene"],
            "fade_minutes": 10,
        },
        automation_id="wake_cancel",
        alias="Wake Cancel",
    )

    # Trigger at 06:50 (10m before 07:00)
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1  # nightlight
    await _advance(hass, freezer, timedelta(seconds=2))
    assert len(activate_calls) == 2  # rest (240s)

    # User manually switches scene to Read mid-fade -> must cancel before Relax.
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
    assert [e.data["phase"] for e in events] == ["started", "cancelled"]


async def test_wake_up_midnight_wrap_and_weekday_filter(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """00:15 Saturday wake with 30m fade triggers Friday 23:45 and respects weekdays."""
    # 2026-12-18 is Friday; 2026-12-19 is Saturday.
    start_dt = datetime(2026, 12, 18, 23, 44, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "00:15:00",
            "weekdays": ["sat"],
            "zones": ["select.bedroom_scene"],
            "fade_minutes": 30,
        },
        automation_id="wake_midnight",
        alias="Wake Midnight",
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

    # Cleanly finish the remaining 2s step so no dangling task warns on teardown.
    await _advance(hass, freezer, timedelta(seconds=2))
    assert [e.data["phase"] for e in events] == ["started", "cancelled"]


# ---------------------------------------------------------------------------
# 2. evening_lights.yaml
# ---------------------------------------------------------------------------


async def test_evening_lights_sunset_lead_and_empty_zones_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Sunset trigger fires 1h before sunset and emits evening_lights/started with zones=[]."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("zone.home", "1")

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": [],
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
        },
        automation_id="evening_plug_event",
        alias="Evening Plug Event",
    )

    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    await _advance(hass, freezer, expected_fire - noon + timedelta(seconds=1))

    assert activate_calls == []
    assert len(events) == 1
    assert events[0].data == {
        "routine": "evening_lights",
        "phase": "started",
        "reason": "sunset",
        "source": "automation.evening_plug_event",
        "zones": [],
    }


async def test_evening_lights_minutes_before_sunset_helper_starts_once(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The helper sets how long before sunset Evening starts: once, and not at the typed offset."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("input_number.lead", "30")
    hass.states.async_set("zone.home", "1")

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": [],
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "sunset_minutes_helper": "input_number.lead",
        },
        automation_id="evening_helper",
        alias="Evening Helper",
    )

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


async def test_coming_home_sunset_lead_and_night_arrival(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Arriving during sunset lead or while dark activates off zones to the chosen scene."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    # 15:45 UTC: above horizon, inside 1h lead before 16:30 sunset.
    freezer.move_to(datetime(2026, 12, 15, 15, 45, 0, tzinfo=UTC))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": "2026-12-15T16:30:00+00:00"},
    )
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

    # Arrival in sunset lead -> activates off living room, skips already-on hall.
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

    # Turn living back off, advance to 01:00 (below_horizon after midnight) and arrive -> fires!
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(hours=9, minutes=15))  # 2026-12-16 01:00
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "1")
    await _settle()

    assert len(activate_calls) == 2
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 7.0,
    }
    assert events[-1].data["phase"] == "started"
    assert events[-1].data["reason"] == "arrival"


async def test_coming_home_positive_sunset_offset_dusk_gate(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """With positive sunset_offset, arriving at dusk before offset skips and after offset fires."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    # Sunset passed at 18:00; +30m offset opens at ~18:30.
    freezer.move_to(datetime(2026, 12, 15, 18, 10, 0, tzinfo=UTC))
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T18:00:00+00:00"},
    )
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
        },
        automation_id="coming_home_dusk",
        alias="Coming Home Dusk",
    )

    # 18:10 (before 18:30 offset) -> skipped.
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls == []
    assert events == []

    # Advance to 18:35 (past sunset + 30m) and arrive again -> fires relax!
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=25))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["select.living_scene"]
    assert events[-1].data["phase"] == "started"
    assert events[-1].data["reason"] == "arrival"


async def test_coming_home_minutes_before_sunset_helper_overrides_offset(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A helper of 0 minutes opens the dark window at sunset, whatever sunset_offset says."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    freezer.move_to(datetime(2026, 12, 15, 18, 10, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T18:00:00+00:00"})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("input_number.lead", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
            "sunset_minutes_helper": "input_number.lead",
        },
        automation_id="coming_home_helper",
        alias="Coming Home Helper",
    )

    # 18:10 is before the typed +30 minutes, so only the helper lets this arrival through.
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert events[-1].data["reason"] == "arrival"


async def test_coming_home_manual_trigger_and_empty_zones_event_only(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Manual trigger bypasses dark check and emits coming_home/started even when zones is empty."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    freezer.move_to(datetime(2026, 12, 15, 13, 0, 0, tzinfo=UTC))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": "2026-12-15T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "1")

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": [],
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
        },
        automation_id="coming_home_manual",
        alias="Coming Home Manual",
    )

    await _trigger(hass, "automation.coming_home_manual")

    assert activate_calls == []
    assert len(events) == 1
    assert events[0].data == {
        "routine": "coming_home",
        "phase": "started",
        "reason": "manual",
        "source": "automation.coming_home_manual",
        "zones": [],
    }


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


async def test_bedtime_midnight_wraparound_fade_starts_previous_day(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """00:10 Saturday (Fri night) with 15m fade starts Friday at 23:55 and finishes at 00:10."""
    # 2026-12-18 is Friday; 00:10 Saturday counts as 'fri', fade begins 23:55 Friday.
    freezer.move_to(datetime(2026, 12, 18, 23, 54, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "00:10:00",
            "weekdays": ["fri"],
            "lights": ["light.living"],
            "nightlight_zones": [],
            "fade_minutes": 15,
            "nightlight_minutes": 0,
            "only_when_home": True,
        },
        automation_id="bedtime_midnight_wrap",
        alias="Bedtime Midnight Wrap",
    )

    await _advance(hass, freezer, timedelta(minutes=1))  # 23:55 Fri
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 900}
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [("started", "schedule")]

    await _advance(hass, freezer, timedelta(minutes=15))  # 00:10 Sat
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [
        ("started", "schedule"),
        ("lights_off", "schedule"),
        ("finished", "schedule"),
    ]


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
# 7. Europe/London BST/GMT DST transitions
# ---------------------------------------------------------------------------


async def test_wake_up_dst_spring_forward_europe_london(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Spring-forward 02:15 BST wake with 30m fade triggers at 00:45 GMT and completes."""
    await hass.config.async_set_time_zone("Europe/London")
    # 2026-03-29 01:00 GMT -> 02:00 BST; 02:15 BST = 01:15 UTC; fade start = 00:45 UTC (GMT).
    start_dt = datetime(2026, 3, 29, 0, 44, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {"select.bedroom_scene": ("light.bedroom", "bedroom")},
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "02:15:00",
            "weekdays": ["sun"],
            "zones": ["select.bedroom_scene"],
            "fade_minutes": 30,
            "auto_off": False,
        },
        automation_id="wake_spring_forward",
        alias="Wake Spring Forward",
    )

    # 00:45 GMT (30 real minutes before 02:15 BST) starts sunrise.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_SCENE] == "nightlight"
    assert events[0].data["phase"] == "started"

    # Progress the 5-call 30m fade (2s + 720s + 450s + 414s + 216s -> 01:15:02 UTC = 02:15:02 BST).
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


async def test_bedtime_dst_fall_back_fires_once_europe_london(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Fall-back 01:30 sleep time (15m fade) fires once at 01:15 BST, never twice at 01:15 GMT."""
    await hass.config.async_set_time_zone("Europe/London")
    # 2026-10-25 00:14 UTC = 01:14 BST (Sat night -> Sun fall-back; 15m before 01:30 BST).
    freezer.move_to(datetime(2026, 10, 25, 0, 14, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("input_datetime.bedtime", "01:30:00")
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "bedtime_helper": "input_datetime.bedtime",
            "weekdays": ["sat"],
            "lights": ["light.living"],
            "nightlight_zones": [],
            "fade_minutes": 15,
            "nightlight_minutes": 0,
            "only_when_home": True,
        },
        automation_id="bedtime_fallback",
        alias="Bedtime Fall Back",
    )

    # First 01:15 (00:15 UTC, BST): starts 15m fade so lights finish at 01:30 BST.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 900}
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [("started", "schedule")]

    # Finish 15m fade at 01:30 BST, then reach repeated 01:15 GMT (01:15 UTC) -> no re-fire!
    await _advance(hass, freezer, timedelta(minutes=15))
    assert [(e.data["phase"], e.data["reason"]) for e in events] == [
        ("started", "schedule"),
        ("lights_off", "schedule"),
        ("finished", "schedule"),
    ]
    await _advance(hass, freezer, timedelta(minutes=44))
    assert len(off_calls) == 1
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1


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


async def test_wake_up_helper_override_and_custom_finish_scene(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up honours wake_time_helper, runs chosen finish_scene."""
    # Default wake_time is 09:00, overridden by wake_time_helper=06:30 -> fade starts 06:00.
    start_dt = datetime(2026, 12, 14, 5, 59, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {"select.bedroom_scene": ("light.bedroom", "bedroom")},
    )

    freezer.move_to(start_dt)
    hass.states.async_set("input_datetime.wake_override", "06:30:00")
    hass.states.async_set("zone.home", "1")
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_OFF,
        keys=(),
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
        },
        automation_id="wake_early_finish",
        alias="Wake Early Finish",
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


async def test_wake_up_manual_off_and_multi_zone_partial_cancel_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Turning one zone off mid-fade cancels only that zone and spares it from auto_off."""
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

    # Relax -> Bright -> Energize proceed on hall only.
    for secs, expected_scene in ((240, "relax"), (150, "bright"), (138, "energize")):
        await _advance(hass, freezer, timedelta(seconds=secs))
        assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["select.hall_scene"]
        assert activate_calls[-1].data[ATTR_SCENE] == expected_scene
    await _advance(hass, freezer, timedelta(seconds=72))
    assert events[-1].data["phase"] == "finished"
    assert events[-1].data["zones"] == ["select.hall_scene"]

    # Even if user later turns bedroom back on to Energize, auto_off spares bedroom.
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        scene_key="energize",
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


async def test_wake_up_dst_nonexistent_hour_europe_london(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up on spring-forward nonexistent 01:30 evaluates safely and triggers on time."""
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 3, 29, 0, 59, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "01:30:00",
            "weekdays": ["sun"],
            "zones": ["select.bedroom_scene"],
            "fade_minutes": 30,
        },
        automation_id="wake_spring_gap",
        alias="Wake Spring Gap",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1
    assert events[0].data["phase"] == "started"

    await _advance(hass, freezer, timedelta(seconds=2))
    assert [e.data["phase"] for e in events] == ["started", "cancelled"]


async def test_away_after_midnight_bedtime_and_helper_override_europe_london(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Away honours stop_time_helper over plain Stop time and turns off at 00:30."""
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 12, 16, 0, 20, 0, tzinfo=UTC))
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
    hass.states.async_set("input_datetime.bedtime", "00:30:00")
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
            "stop_time": "23:59:00",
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
    activate_scene_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)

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
    assert activate_scene_calls == []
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
    if scene_input is not None:
        assert scene_input in blueprint.inputs
        assert (scene_input in adv_inputs) is scene_in_advanced
        assert (scene_input in top_inputs) is (not scene_in_advanced)
    if filename == "away.yaml":
        assert [k for k in top_inputs if k != "advanced"] == ["away_zones"]
        for key in ("away_scene", "sunset_offset", "stop_time", "away_delay_minutes"):
            assert key in adv_inputs
        assert adv_inputs["away_scene"]["default"] == "Natural light"
        assert adv_inputs["sunset_offset"]["default"] == {"hours": 0, "minutes": 0, "seconds": 0}
        assert adv_inputs["stop_time"]["default"] == "23:00:00"
        assert adv_inputs["away_delay_minutes"]["default"] == 10
        assert adv_inputs["away_min_minutes"]["default"] == 20
        assert adv_inputs["away_max_minutes"]["default"] == 60
    if filename == "bedtime.yaml":
        assert adv_inputs["nightlight_auto_off"]["default"] is True
        keys = list(adv_inputs)
        start = keys.index("bedtime_helper")
        assert keys[start : start + 4] == [
            "bedtime_helper",
            "use_nightlights_helper",
            "nightlight_auto_off_helper",
            "nightlight_minutes_helper",
        ]
        for key in ("use_nightlights_helper", "nightlight_auto_off_helper"):
            assert adv_inputs[key]["default"] == ""
            assert adv_inputs[key]["selector"]["entity"]["filter"] == [{"domain": "input_boolean"}]
    if filename == "wake_up.yaml":
        assert "after_wake" not in blueprint.inputs
        assert top_inputs["weekdays"]["default"] == ["mon", "tue", "wed", "thu", "fri"]
        assert top_inputs["finish_scene"]["default"] == "energize"
        assert top_inputs["auto_off"]["default"] is True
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
            assert adv_inputs[key]["default"] == ""
            assert adv_inputs[key]["selector"]["entity"]["filter"] == [{"domain": domain}]
    if filename == "evening_lights.yaml":
        keys = list(adv_inputs)
        assert keys.index("sunset_minutes_helper") + 1 == keys.index("fade_in_helper")
    if filename == "coming_home.yaml":
        _assert_coming_home_schema(top_inputs, adv_inputs)


async def test_coming_home_switches_respect_dark_window_and_empty_zones(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Coming home skips switches in daylight and turns on off switches in dark window."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    freezer.move_to(datetime(2026, 12, 15, 11, 0, 0, tzinfo=UTC))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": "2026-12-15T16:30:00+00:00"},
    )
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

    # Daytime arrival -> switches stay untouched.
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert switch_on_calls == []
    assert events == []

    # Leave, advance into dark window (16:00), arrive -> only off switch turns on.
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(hours=5))
    hass.states.async_set("zone.home", "1")
    await _settle()

    assert activate_calls == []
    assert len(switch_on_calls) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert len(events) == 1
    assert events[0].data["routine"] == "coming_home"
    assert events[0].data["phase"] == "started"
    assert events[0].data["reason"] == "arrival"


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


async def test_wake_up_bright_finish_and_stage4_cancellation(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up handles finish_scene=bright cleanly and emits cancelled if changed in stage 4."""
    freezer.move_to(datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {
            "select.bedroom_scene": ("light.bedroom", "bedroom"),
            "select.office_scene": ("light.office", "office"),
        },
    )

    hass.states.async_set("zone.home", "1")
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_OFF,
        keys=(),
    )
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_OFF,
        keys=(),
    )

    await setup_blueprint_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_bright_finish",
                "Wake Bright Finish",
                {
                    "wake_time": "07:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene"],
                    "finish_scene": "bright",
                    "fade_minutes": 10,
                    "auto_off": True,
                    "off_after_minutes": 15,
                },
            ),
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_cancel_final",
                "Wake Cancel Final",
                {
                    "wake_time": "08:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.office_scene"],
                    "finish_scene": "daylight_bright",
                    "fade_minutes": 10,
                    "auto_off": True,
                    "off_after_minutes": 15,
                },
            ),
        ],
    )

    # Scheduled run for finish_scene=bright (stage 3 bright@204 -> stage 4 bright@255 -> auto_off).
    await _advance(hass, freezer, timedelta(minutes=1))
    for secs in (2, 240, 150, 138, 72):
        await _advance(hass, freezer, timedelta(seconds=secs))
    assert [
        (c.data[ATTR_SCENE], c.data["brightness"], c.data["transition"]) for c in activate_calls
    ] == [
        ("nightlight", 2, 0),
        ("rest", 36, 240),
        ("relax", 102, 150),
        ("bright", 204, 138),
        ("bright", 255, 72),
    ]
    assert [e.data["phase"] for e in events] == ["started", "finished"]

    await _advance(hass, freezer, timedelta(minutes=15))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}

    # Turning off during stage 4 emits cancelled and skips finished/auto_off.
    events.clear()
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.wake_cancel_final", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    for secs in (2, 240, 150, 138):
        await _advance(hass, freezer, timedelta(seconds=secs))
    assert activate_calls[-1].data[ATTR_SCENE] == "daylight_bright"
    _set_zone(hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF)
    await _advance(hass, freezer, timedelta(seconds=72))
    assert [e.data["phase"] for e in events] == ["started", "cancelled"]
    await _advance(hass, freezer, timedelta(minutes=15))
    assert len(off_calls) == 1


_GUARDED_ACTIONS = frozenset({"switch.turn_on", "switch.turn_off"})
_EXPECTED_GUARDED_COUNTS = {
    "away.yaml": 0,
    "bedtime.yaml": 1,
    "coming_home.yaml": 1,
    "evening_lights.yaml": 1,
    "leaving_home.yaml": 1,
    "wake_up.yaml": 0,
}


def _walk_guarded_actions(node: Any) -> list[tuple[str, bool]]:
    """Recursively find every dict/list step calling a non-critical action and its guard flag."""
    found: list[tuple[str, bool]] = []
    if isinstance(node, dict):
        target = node.get("action") or node.get("service")
        if isinstance(target, str) and target in _GUARDED_ACTIONS:
            found.append((target, node.get("continue_on_error") is True))
        for value in node.values():
            found.extend(_walk_guarded_actions(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_walk_guarded_actions(item))
    return found


def test_all_routine_blueprints_guard_non_critical_actions() -> None:
    """Every switch.turn_* step in all 6 blueprints sets continue_on_error."""
    counts: dict[str, int] = {}
    for filename in _EXPECTED_GUARDED_COUNTS:
        raw = yaml_util.load_yaml(str(AUTO_BP_DIR / filename))
        assert isinstance(raw, dict)
        hits = _walk_guarded_actions(raw)
        for action, guarded in hits:
            assert guarded, f"{filename} has unguarded {action} without continue_on_error: true"
        counts[filename] = len(hits)
    assert counts == _EXPECTED_GUARDED_COUNTS
    assert sum(counts.values()) == 4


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


async def test_single_phase_blueprints_custom_start_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Single-phase blueprints respect off, auto, and custom Start event settings."""
    async_setup_services(hass)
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
    _mock_stateful_activate_scene(
        hass,
        {"select.living_scene": ("light.living", "living")},
    )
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


async def test_multi_phase_blueprints_start_and_end_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Multi-phase blueprints fire start/end events and never abort on invalid event names."""
    async_setup_services(hass)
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
        },
    )
    _mock_stateful_activate_scene(
        hass,
        {"select.bedroom_scene": ("light.bedroom", "bedroom")},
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

    async def _end_away_loop() -> None:
        if filename == "away.yaml":
            await _advance(hass, freezer, timedelta(seconds=2))
            hass.states.async_set("zone.home", "1")
            await _settle()
            hass.states.async_set("zone.home", "0")
            await _settle()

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


@pytest.mark.parametrize(
    "auto_off",
    [
        {"nightlight_auto_off": False},
        # a toggle helper that is off wins over the typed input
        {"nightlight_auto_off": True, "nightlight_auto_off_helper": "input_boolean.nightlight_off"},
    ],
    ids=["input", "helper"],
)
async def test_bedtime_nightlight_auto_off_disabled_leaves_nightlight_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, auto_off: dict[str, Any]
) -> None:
    """With nightlight_auto_off off by input or helper, nightlight rooms stay lit."""
    start_dt = datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {
            "select.bedroom_scene": ("light.bedroom", "bedroom"),
        },
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("switch.accent_lamp", STATE_ON)
    hass.states.async_set("input_boolean.nightlight_off", STATE_OFF)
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

    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_stay_lit",
                "Bedtime Stay Lit",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": ["light.living"],
                    "nightlight_zones": ["select.bedroom_scene"],
                    "nightlight_scene": "Nightlight",
                    "switches": ["switch.accent_lamp"],
                    "fade_minutes": 10,
                    "nightlight_minutes": 20,
                    **auto_off,
                },
            ),
        ],
    )

    # 22:50: fade starts -> light.living fades off; +1s activates nightlight on the bedroom.
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 600}
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene"],
        "scene": "Nightlight",
        "transition": 5,
    }

    # +10m: Bedtime reached -> switches turn off, lights_off & finished fire immediately.
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(switch_off_calls) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]
    assert hass.states.get("light.bedroom").state == STATE_ON

    # +30m (well past nightlight_minutes: 20): light.bedroom is still not turned off.
    await _advance(hass, freezer, timedelta(minutes=30))
    assert len(off_calls) == 1
    assert hass.states.get("light.bedroom").state == STATE_ON


async def test_wake_up_auto_off_helpers_override_typed_inputs(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """The toggle and number helpers decide Turn off afterwards and Turn off after."""
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.bedroom_scene": ("light.bedroom", "bedroom")}
    )
    freezer.move_to(datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    # The typed inputs say off after 60 minutes, but the helpers say yes and 20 minutes.
    hass.states.async_set("input_boolean.auto_off", STATE_ON)
    hass.states.async_set("input_number.off_after", "20")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "07:00:00",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene"],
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
    assert activate_calls
    assert off_calls == []
    await _advance(hass, freezer, timedelta(minutes=20))
    assert [c.data[ATTR_ENTITY_ID] for c in off_calls] == [["light.bedroom"]]

    # +30m (well past nightlight_minutes: 20): light.bedroom is still not turned off.
    await _advance(hass, freezer, timedelta(minutes=30))
    assert len(off_calls) == 1
    assert hass.states.get("light.bedroom").state == STATE_ON


@pytest.mark.parametrize(
    ("lights", "expected_off"),
    [
        (["light.living"], ["light.living", "light.bedroom"]),
        # When an on light group already contains the nightlight room's light, don't duplicate it.
        (["light.whole_house"], ["light.whole_house"]),
    ],
    ids=["disjoint", "group_member"],
)
async def test_bedtime_use_nightlights_helper_off_fades_nightlight_rooms_off(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    lights: list[str],
    expected_off: list[str],
) -> None:
    """With use_nightlights_helper off, nightlight rooms fade off and skip the hold."""
    start_dt = datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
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
    hass.states.async_set("input_boolean.use_nightlights", STATE_OFF)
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

    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_no_nl",
                "Bedtime No NL",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": lights,
                    "nightlight_zones": ["select.bedroom_scene", "select.guest_scene"],
                    "nightlight_scene": "Nightlight",
                    "use_nightlights_helper": "input_boolean.use_nightlights",
                    "fade_minutes": 10,
                    "nightlight_minutes": 20,
                },
            ),
        ],
    )

    # 22:50: fade starts -> on nightlight rooms fade off with lights; guest (off) skipped.
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: expected_off, "transition": 600}
    assert activate_calls == []

    # +10m: bedtime reached -> lights_off and finished emit immediately without holding.
    await _advance(hass, freezer, timedelta(minutes=10))
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]

    # +30m: no follow-up turn_off fires.
    await _advance(hass, freezer, timedelta(minutes=30))
    assert len(off_calls) == 1


@pytest.mark.parametrize("helper_state", [STATE_ON, "unavailable"])
async def test_bedtime_use_nightlights_helper_on_or_unavailable_runs_nightlights(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, helper_state: str
) -> None:
    """When use_nightlights_helper is on or unavailable, normal nightlight behavior runs."""
    start_dt = datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass,
        {"select.bedroom_scene": ("light.bedroom", "bedroom")},
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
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

    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_nl_on",
                "Bedtime NL On",
                {
                    "bedtime": "23:00:00",
                    "weekdays": ["fri"],
                    "lights": ["light.living"],
                    "nightlight_zones": ["select.bedroom_scene"],
                    "nightlight_scene": "Nightlight",
                    "use_nightlights_helper": "input_boolean.use_nightlights",
                    "fade_minutes": 10,
                    "nightlight_minutes": 20,
                },
            ),
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 600}
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.bedroom_scene"],
        "scene": "Nightlight",
        "transition": 5,
    }

    await _advance(hass, freezer, timedelta(minutes=10))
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
    """When stop_time is before a late summer sunset, daytime and post-stop runs do not start."""
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_zones": ["select.living_scene"],
            "away_scene": "natural_light",
            "stop_time": "22:00:00",
        },
        automation_id="away_summer_stop",
        alias="Away Summer Stop",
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


async def test_away_stop_time_helper_unavailable_falls_back(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Unavailable stop_time_helper falls back to the typed stop_time."""
    freezer.move_to(datetime(2026, 12, 15, 22, 50, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.living_scene": ("light.living", "living")}
    )

    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("input_datetime.stop", "unavailable")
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
            "stop_time_helper": "input_datetime.stop",
        },
        automation_id="away_stop_fallback",
        alias="Away Stop Fallback",
    )

    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.away_stop_fallback", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    assert len(activate_calls) == 1
    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(off_calls) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off"]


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


async def test_away_no_eligible_zones_stops_without_started_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Away stops silently when no configured room can run the chosen scene."""
    freezer.move_to(datetime(2026, 12, 15, 19, 0, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(
        hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF, keys=("rest",)
    )

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_zones": ["select.office_scene"],
            "away_scene": "",
            "stop_time": "23:00:00",
        },
        automation_id="away_no_eligible",
        alias="Away No Eligible",
    )

    await _trigger(hass, "automation.away_no_eligible", skip_condition=False)
    assert activate_calls == []
    assert events == []


async def test_evening_lights_helper_zero_fires_with_nonzero_sunset_seconds(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """sunset_minutes_helper=0 fires via sunset_zero even when astral sunset has seconds."""
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)
    events = _capture_routine_events(hass)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    assert next_sunset.second != 0
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("input_number.lead", "0")
    hass.states.async_set("zone.home", "1")

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": [],
            "sunset_minutes_helper": "input_number.lead",
        },
        automation_id="evening_helper_zero",
        alias="Evening Helper Zero",
    )

    await _advance(hass, freezer, next_sunset - noon + timedelta(seconds=1))
    assert [e.data["reason"] for e in events] == ["sunset"]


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


async def test_coming_home_daytime_skips_last_triggered_and_manual_runs_when_away(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Daytime arrivals fail conditions (no last_triggered update); manual runs even when away."""
    events = _capture_routine_events(hass)
    freezer.move_to(datetime(2026, 12, 15, 11, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {"zones": []},
        automation_id="coming_home_cond",
        alias="Coming Home Cond",
    )

    # Daytime arrival must not update last_triggered.
    hass.states.async_set("zone.home", "1")
    await _settle()
    state = hass.states.get("automation.coming_home_cond")
    assert state is not None
    assert state.attributes.get("last_triggered") is None
    assert events == []

    # Manual trigger with skip_condition=False still runs even when zone.home is 0.
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _trigger(hass, "automation.coming_home_cond", skip_condition=False)
    assert [e.data["reason"] for e in events] == ["manual"]


async def test_wake_up_helper_fallback_cancel_end_event_and_restart(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up falls back from unavailable helper, fires end_event on cancel, and restarts."""
    async_setup_services(hass)
    freezer.move_to(datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    ended = async_capture_events(hass, "wake_up_ended")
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
            "fade_minutes": 10,
            "auto_off": True,
            "off_after_minutes": 60,
            "wake_time_helper": "input_datetime.wake",
            "end_event": "auto",
        },
        automation_id="wake_bug_fixes",
        alias="Wake Up",
    )

    # Scheduled run fires at 06:50 via fallback to typed wake_time 07:00.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1
    assert [e.data["phase"] for e in events] == ["started"]

    # Turn off mid-sunrise -> cancelled emits end_event with reason=cancelled.
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
    await _advance(hass, freezer, timedelta(seconds=2))
    assert [e.data["phase"] for e in events] == ["started", "cancelled"]
    assert len(ended) == 1
    assert ended[0].data["reason"] == "cancelled"

    # Run to completion into auto_off delay, then confirm manual re-trigger restarts cleanly.
    events.clear()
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


def _assert_coming_home_schema(top_inputs: dict[str, Any], adv_inputs: dict[str, Any]) -> None:
    """Check Coming Home's late-night and fade-join input defaults and helper order."""
    assert top_inputs["late_night_mode"]["default"] == "same"
    assert top_inputs["late_scene"]["default"] == "Dimmed"
    assert top_inputs["late_start"]["default"] == "00:00:00"
    assert adv_inputs["fade_in_minutes"]["default"] == 0
    keys = list(adv_inputs)
    start = keys.index("sunset_minutes_helper")
    assert keys[start : start + 3] == [
        "sunset_minutes_helper",
        "fade_in_helper",
        "late_start_helper",
    ]
    assert adv_inputs["fade_in_helper"]["default"] == ""
    assert adv_inputs["fade_in_helper"]["selector"]["entity"]["filter"] == [
        {"domain": "input_number"}
    ]
    assert adv_inputs["late_start_helper"]["default"] == ""
    assert adv_inputs["late_start_helper"]["selector"]["entity"]["filter"] == [
        {"domain": ["input_datetime", "time"]}
    ]


async def test_coming_home_mid_fade_join_and_helpers(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Mid-fade arrival scales immediately, fires switches/event, then fades untouched rooms."""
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


async def test_coming_home_mid_fade_all_changed_near_end_and_post_fade(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """All rooms changed skips 2nd call; near-end and post-fade send a single unscaled call."""
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.living_scene": ("light.living", "living")}
    )

    # Start 15:30, fade 30m (end 16:00). Arrive 15:45, turn off within 5 s -> no 2nd call.
    freezer.move_to(datetime(2026, 12, 15, 15, 45, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "fade_in_minutes": 30,
            "transition": 5,
        },
        automation_id="coming_home_fade_edge",
        alias="Coming Home Fade Edge",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data["brightness_scale"] == 0.5
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 1

    # Near end of fade (15:59:50 -> 10s left <= transition 5s + 10s) -> single unscaled call.
    hass.states.async_set("zone.home", "0")
    await _settle()
    freezer.move_to(datetime(2026, 12, 15, 15, 59, 50, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 2
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 5.0,
    }

    # Post-fade (16:10) -> single unscaled call.
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    hass.states.async_set("zone.home", "0")
    await _settle()
    freezer.move_to(datetime(2026, 12, 15, 16, 10, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 3
    assert activate_calls[2].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 5.0,
    }


async def test_coming_home_mid_fade_below_horizon_positive_offset(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Mid-fade works below horizon with a positive sunset offset."""
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.living_scene": ("light.living", "living")}
    )

    # Today's sunset passed at 16:30; tomorrow's next_setting is 16:30.
    # Offset +30m -> 17:00, fade 20m.
    freezer.move_to(datetime(2026, 12, 15, 17, 10, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
            "fade_in_minutes": 20,
            "transition": 5,
        },
        automation_id="coming_home_below_pos",
        alias="Coming Home Below Pos",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "brightness_scale": 0.5,
        "transition": 5.0,
    }
    await _advance(hass, freezer, timedelta(seconds=5))
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 595,
    }


async def test_coming_home_mid_fade_below_horizon_drift_clamps_scale(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Lengthening-day sunset drift below horizon clamps elapsed to 0 and scale to 0.01."""
    activate_calls = _mock_stateful_activate_scene(
        hass, {"select.living_scene": ("light.living", "living")}
    )

    # Today's sunset was 18:00; tomorrow's is 18:02 (estimated today = 18:02).
    # Arriving at 18:01 clamps elapsed to 0 -> brightness_scale 0.01.
    freezer.move_to(datetime(2026, 3, 28, 18, 1, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-03-29T18:02:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": 0, "minutes": 0, "seconds": 0},
            "fade_in_minutes": 30,
            "transition": 5,
        },
        automation_id="coming_home_below_drift",
        alias="Coming Home Below Drift",
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "brightness_scale": 0.01,
        "transition": 5.0,
    }
    await _advance(hass, freezer, timedelta(seconds=5))
    assert len(activate_calls) == 2
    assert activate_calls[1].data == {
        ATTR_ENTITY_ID: ["select.living_scene"],
        "scene": "relax",
        "transition": 1795,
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
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T22:45:00+00:00"})
    hass.states.async_set("input_datetime.late", "22:00:00")
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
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
