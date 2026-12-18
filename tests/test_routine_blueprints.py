"""End-to-end Home Assistant tests for all six ZHA Scenes routine blueprints."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation import (
    DOMAIN as AUTOMATION_DOMAIN,
    EVENT_AUTOMATION_TRIGGERED,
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
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.sun import get_astral_event_next
from homeassistant.setup import async_setup_component
from homeassistant.util import yaml as yaml_util
import pytest
from pytest_homeassistant.common import (
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.zha_scenes.const import (
    DOMAIN,
    SERVICE_ACTIVATE,
    SERVICE_FIRE_ROUTINE_EVENT,
)
from custom_components.zha_scenes.services import async_setup_services

from .common import AUTO_BP_DIR, setup_blueprint_automations

pytestmark = pytest.mark.usefixtures("cleanup_automations")

ROUTINE_EVENT = "zha_scenes_routine"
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
    """Capture all zha_scenes_routine events fired on the HA bus."""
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
    if not hass.services.has_service("system_log", "write"):
        assert await async_setup_component(hass, "system_log", {})
    await setup_blueprint_automations(
        hass,
        [(filename, f"{DOMAIN}/{filename}", automation_id, alias, inputs_data)],
    )


def _mock_stateful_activate(
    hass: HomeAssistant,
    scene_to_zone: dict[str, tuple[str, str, str, str]],
) -> list[ServiceCall]:
    """Mock zha_scenes.activate and mirror scene/light state updates onto HA states."""
    calls: list[ServiceCall] = []

    async def _handler(call: ServiceCall) -> None:
        calls.append(call)
        entity_ids = call.data.get(ATTR_ENTITY_ID, [])
        if isinstance(entity_ids, str):
            entity_ids = [entity_ids]
        for entity_id in entity_ids:
            if entity_id in scene_to_zone:
                select_id, light_id, prefix, key = scene_to_zone[entity_id]
                existing = hass.states.get(select_id)
                existing_scenes = (
                    dict(existing.attributes.get("scene_entities") or {}) if existing else {}
                )
                existing_by_name = (
                    dict(existing.attributes.get("scene_entities_by_name") or {})
                    if existing
                    else {}
                )
                keys = tuple(existing_scenes)
                _set_zone(
                    hass,
                    select_id,
                    light_id,
                    prefix,
                    light_state=STATE_ON,
                    scene_key=key,
                    keys=keys or ("nightlight", "rest", "relax", "energize", "natural_light"),
                    scene_entities=existing_scenes or None,
                    scenes_by_name=existing_by_name or None,
                )

    hass.services.async_register(DOMAIN, SERVICE_ACTIVATE, _handler)
    return calls


# ---------------------------------------------------------------------------
# 1. wake_up.yaml
# ---------------------------------------------------------------------------


async def test_wake_up_full_sunrise_skips_on_zones_and_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up uses a plain wake_time (no helper), skips on zones, completes fade, and auto-offs."""
    await hass.config.async_set_time_zone("UTC")
    # 2026-12-14 is Monday; wake_time 07:00 with 30m fade starts at 06:30.
    start_dt = datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    scene_map = {
        f"scene.bedroom_{k}": ("select.bedroom_scene", "light.bedroom", "bedroom", k)
        for k in ("nightlight", "rest", "relax", "energize", "natural_light")
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
    # Already-on zone must be skipped; zone missing required scenes must also be skipped.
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
        keys=("nightlight", "relax"),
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
            "after_wake": "natural_light",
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
        ATTR_ENTITY_ID: ["scene.bedroom_nightlight"],
        "brightness": 2,
        "transition": 0,
    }
    assert [
        (e.data["routine"], e.data["phase"], e.data["reason"], e.data["zones"]) for e in events
    ] == [
        ("wake_up", "started", "schedule", ["select.bedroom_scene"]),
    ]
    assert events[0].data["source"] == "automation.wake_up_test"

    # +2s -> Rest (40% of 1800s = 720s)
    await _advance(hass, freezer, timedelta(seconds=2))
    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["scene.bedroom_rest"],
        "transition": 720,
    }

    # +720s -> Relax (30% of 1800s = 540s)
    await _advance(hass, freezer, timedelta(seconds=720))
    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["scene.bedroom_relax"],
        "transition": 540,
    }

    # +540s -> Energize (remaining 540s)
    await _advance(hass, freezer, timedelta(seconds=540))
    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["scene.bedroom_energize"],
        "transition": 540,
    }

    # +540s -> Natural light + finished event
    await _advance(hass, freezer, timedelta(seconds=540))
    assert activate_calls[-1].data == {ATTR_ENTITY_ID: ["scene.bedroom_natural_light"]}
    assert events[-1].data == {
        "routine": "wake_up",
        "phase": "finished",
        "reason": "schedule",
        "source": "automation.wake_up_test",
        "zones": ["select.bedroom_scene"],
    }
    assert off_calls == []

    # +60m -> auto_off turns bedroom off with 60s transition.
    await _advance(hass, freezer, timedelta(minutes=60))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}


async def test_wake_up_aborts_with_cancelled_on_manual_off_or_scene_change(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up emits cancelled and stops if the zone is turned off or changed mid-fade."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    scene_map = {
        f"scene.bedroom_{k}": ("select.bedroom_scene", "light.bedroom", "bedroom", k)
        for k in ("nightlight", "rest", "relax", "energize", "natural_light")
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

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
    await hass.config.async_set_time_zone("UTC")
    # 2026-12-18 is Friday; 2026-12-19 is Saturday.
    start_dt = datetime(2026, 12, 18, 23, 44, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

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
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.bedroom_nightlight"]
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
    """Sunset offset trigger fires 1h before sunset and emits evening/started even with zones=[]."""
    await hass.config.async_set_time_zone("UTC")
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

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
        "routine": "evening",
        "phase": "started",
        "reason": "sunset",
        "source": "automation.evening_plug_event",
        "zones": [],
    }


async def test_evening_lights_activates_off_zones_only_and_skips_when_away(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Evening Lights turns on only currently-off zones/switches and respects only_when_home."""
    await hass.config.async_set_time_zone("UTC")
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    switch_on_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    hass.states.async_set("switch.holiday_lights", STATE_ON)
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    _set_zone(hass, "select.hall_scene", "light.hall", "hall", light_state=STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": ["select.living_scene", "select.hall_scene"],
            "switches": ["switch.accent_lamp", "switch.holiday_lights"],
            "scene": "relax",
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "only_when_home": True,
            "transition": 6,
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
        ATTR_ENTITY_ID: ["scene.living_relax"],
        "transition": 6.0,
    }
    assert len(switch_on_calls) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert events[-1].data == {
        "routine": "evening",
        "phase": "started",
        "reason": "manual",
        "source": "automation.evening_home_gate",
        "zones": ["select.living_scene", "select.hall_scene"],
    }


# ---------------------------------------------------------------------------
# 3. coming_home.yaml
# ---------------------------------------------------------------------------


async def test_coming_home_sunset_lead_and_night_arrival(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Arriving during sunset lead or while dark activates off zones to the chosen scene."""
    await hass.config.async_set_time_zone("UTC")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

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
        ATTR_ENTITY_ID: ["scene.living_relax"],
        "transition": 7.0,
    }
    assert events[-1].data == {
        "routine": "evening",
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
        ATTR_ENTITY_ID: ["scene.living_relax"],
        "transition": 7.0,
    }
    assert events[-1].data["phase"] == "started"
    assert events[-1].data["reason"] == "arrival"


async def test_coming_home_positive_sunset_offset_dusk_gate(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """With positive sunset_offset, arriving at dusk before offset skips and after offset fires."""
    await hass.config.async_set_time_zone("UTC")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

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
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.living_relax"]
    assert events[-1].data["phase"] == "started"
    assert events[-1].data["reason"] == "arrival"


async def test_coming_home_manual_trigger_and_empty_zones_event_only(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Manual trigger bypasses dark check and emits evening/started even when zones is empty."""
    await hass.config.async_set_time_zone("UTC")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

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
        "routine": "evening",
        "phase": "started",
        "reason": "manual",
        "source": "automation.coming_home_manual",
        "zones": [],
    }


# ---------------------------------------------------------------------------
# 4. bedtime.yaml (merged Bedtime / Goodnight automation)
# ---------------------------------------------------------------------------


async def test_bedtime_merged_schedule_fades_holds_nightlight_and_emits_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Go to sleep starts fade 15m early so lights finish off at 00:30, then holds nightlight."""
    await hass.config.async_set_time_zone("UTC")
    # 2026-12-19 is Saturday; 00:30 Saturday counts as Friday night ('fri'), fade starts 00:15.
    start_dt = datetime(2026, 12, 19, 0, 14, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    scene_map = {
        "scene.bedroom_nightlight": (
            "select.bedroom_scene",
            "light.bedroom",
            "bedroom",
            "nightlight",
        ),
        "scene.hall_nightlight": ("select.hall_scene", "light.hall", "hall", "nightlight"),
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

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
            "nightlight_minutes": 30,
            "only_when_home": True,
        },
        automation_id="bedtime_house",
        alias="Bedtime House",
    )

    # Advance to 00:15 (15m before Sleep time 00:30) -> fade starts and nightlights switch on.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(events) == 1
    assert events[0].data == {
        "routine": "goodnight",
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
        ATTR_ENTITY_ID: ["scene.bedroom_nightlight", "scene.hall_nightlight"],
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
    await hass.config.async_set_time_zone("UTC")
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
    await hass.config.async_set_time_zone("UTC")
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
    await hass.config.async_set_time_zone("UTC")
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

    # After 2 minutes total -> turns off on lights & switches and fires leaving/started.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 3.0}
    assert len(switch_off_calls) == 1
    assert switch_off_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert len(events) == 1
    assert events[0].data == {
        "routine": "leaving",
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
    await hass.config.async_set_time_zone("UTC")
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
        "scene.living_natural_light": (
            "select.living_scene",
            "light.living",
            "living",
            "natural_light",
        ),
        "scene.study_natural_light": (
            "select.study_scene",
            "light.study",
            "study",
            "natural_light",
        ),
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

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
            "mimic_zones": ["select.living_scene", "select.study_scene"],
            "mimic_scene": "natural_light",
            "mimic_min_minutes": 10,
            "mimic_max_minutes": 10,
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "bedtime": "23:00:00",
        },
        automation_id="away_test",
        alias="Away Test",
    )

    # Everyone leaves at 18:00 -> after 29m nothing yet; at 30m mimic starts!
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
    assert first_scene in {"scene.living_natural_light", "scene.study_natural_light"}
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
    scene_map = {
        f"scene.bedroom_{k}": ("select.bedroom_scene", "light.bedroom", "bedroom", k)
        for k in ("nightlight", "rest", "relax", "energize", "natural_light")
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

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
        },
        automation_id="wake_spring_forward",
        alias="Wake Spring Forward",
    )

    # 00:45 GMT (30 real minutes before 02:15 BST) starts sunrise.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.bedroom_nightlight"]
    assert events[0].data["phase"] == "started"

    # Progress the 4-stage 30m fade (2s + 720s + 540s + 540s -> 01:15:02 UTC = 02:15:02 BST).
    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(seconds=720))
    await _advance(hass, freezer, timedelta(seconds=540))
    await _advance(hass, freezer, timedelta(seconds=540))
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
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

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

    assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["scene.living_relax"]
    assert events[-1].data == {
        "routine": "evening",
        "phase": "started",
        "reason": "arrival",
        "source": "automation.coming_home_dst_eve",
        "zones": ["select.living_scene"],
    }


# ---------------------------------------------------------------------------
# 8. Edge cases & drift regression coverage
# ---------------------------------------------------------------------------


async def test_wake_up_defaults_to_keep_energize_for_early_alarm(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake Up honours wake_time_helper, defaults after_wake=keep, and skips missing-NL warning."""
    await hass.config.async_set_time_zone("UTC")
    # Default wake_time is 09:00, overridden by wake_time_helper=06:30 -> fade starts 06:00.
    start_dt = datetime(2026, 12, 14, 5, 59, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    log_calls = async_mock_service(hass, "system_log", "write")
    scene_map = {
        f"scene.bedroom_{k}": ("select.bedroom_scene", "light.bedroom", "bedroom", k)
        for k in ("nightlight", "rest", "relax", "energize")
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

    freezer.move_to(start_dt)
    hass.states.async_set("input_datetime.wake_override", "06:30:00")
    hass.states.async_set("zone.home", "1")
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_OFF,
        keys=("nightlight", "rest", "relax", "energize"),
    )

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "09:00:00",
            "wake_time_helper": "input_datetime.wake_override",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene"],
            "fade_minutes": 30,
        },
        automation_id="wake_early_keep",
        alias="Wake Early Keep",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(seconds=720))
    await _advance(hass, freezer, timedelta(seconds=540))
    await _advance(hass, freezer, timedelta(seconds=540))

    called_scenes = [c.data[ATTR_ENTITY_ID][0] for c in activate_calls]
    assert called_scenes == [
        "scene.bedroom_nightlight",
        "scene.bedroom_rest",
        "scene.bedroom_relax",
        "scene.bedroom_energize",
    ]
    assert [e.data["phase"] for e in events] == ["started", "finished"]
    assert log_calls == []


async def test_wake_up_manual_off_and_multi_zone_partial_cancel_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Turning one zone off mid-fade cancels only that zone and spares it from auto_off."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    scene_map = {
        f"scene.{prefix}_{k}": (f"select.{prefix}_scene", f"light.{prefix}", prefix, k)
        for prefix in ("bedroom", "hall")
        for k in ("nightlight", "rest", "relax", "energize", "natural_light")
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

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
            "after_wake": "natural_light",
            "auto_off": True,
            "off_after_minutes": 10,
        },
        automation_id="wake_partial_cancel",
        alias="Wake Partial Cancel",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=2))
    assert set(activate_calls[-1].data[ATTR_ENTITY_ID]) == {
        "scene.bedroom_rest",
        "scene.hall_rest",
    }

    # User manually turns bedroom light OFF during Rest step.
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    # Relax -> Energize -> Natural light proceed on hall only.
    await _advance(hass, freezer, timedelta(seconds=240))
    assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["scene.hall_relax"]
    await _advance(hass, freezer, timedelta(seconds=180))
    assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["scene.hall_energize"]
    await _advance(hass, freezer, timedelta(seconds=180))
    assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["scene.hall_natural_light"]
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
    await hass.config.async_set_time_zone("UTC")
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    activate_calls = _mock_stateful_activate(
        hass,
        {
            "scene.living_natural_light": (
                "select.living_scene",
                "light.living",
                "living",
                "natural_light",
            )
        },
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
            "mimic_zones": ["select.living_scene"],
            "mimic_scene": "natural_light",
            "mimic_min_minutes": 20,
            "mimic_max_minutes": 20,
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "bedtime": "23:00:00",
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
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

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
    """Away honours bedtime_helper over plain Stop time and turns off at 00:30."""
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 12, 16, 0, 20, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    scene_map = {
        "scene.living_natural_light": (
            "select.living_scene",
            "light.living",
            "living",
            "natural_light",
        ),
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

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
            "mimic_zones": ["select.living_scene"],
            "mimic_scene": "natural_light",
            "mimic_min_minutes": 20,
            "mimic_max_minutes": 20,
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "bedtime": "23:59:00",
            "bedtime_helper": "input_datetime.bedtime",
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
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 20, 6, 30, 0, tzinfo=UTC))
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

    hass.states.async_set("input_datetime.wake_time", "2026-12-20")
    hass.states.async_set("input_datetime.bedtime", "2026-12-20")
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)

    if not hass.services.has_service("system_log", "write"):
        assert await async_setup_component(hass, "system_log", {})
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


async def test_away_sunset_positive_offset_lengthening_days_starts_mimic(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Astral +30m sunset offset on lengthening days starts mimic cleanly despite +102s drift."""
    await hass.config.async_set_time_zone("UTC")
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    scene_map = {
        "scene.living_natural_light": (
            "select.living_scene",
            "light.living",
            "living",
            "natural_light",
        ),
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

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
            "mimic_zones": ["select.living_scene"],
            "mimic_scene": "natural_light",
            "mimic_min_minutes": 20,
            "mimic_max_minutes": 20,
            "sunset_offset": {"hours": 0, "minutes": 30, "seconds": 0},
            "bedtime": "23:00:00",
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
        ("wake_up.yaml", False, "after_wake", False),
        ("away.yaml", False, "mimic_scene", True),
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
        assert [k for k in top_inputs if k != "advanced"] == ["mimic_zones"]
        for key in ("mimic_scene", "sunset_offset", "bedtime", "away_delay_minutes"):
            assert key in adv_inputs
        assert adv_inputs["mimic_scene"]["default"] == "Natural light"
        assert adv_inputs["sunset_offset"]["default"] == {"hours": 1, "minutes": 0, "seconds": 0}
        assert adv_inputs["bedtime"]["default"] == "23:00:00"
        assert adv_inputs["away_delay_minutes"]["default"] == 10
    if filename == "bedtime.yaml":
        assert adv_inputs["nightlight_auto_off"]["default"] is True


async def test_coming_home_switches_respect_dark_window_and_empty_zones(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Coming home skips switches in daylight and turns on off switches in dark window."""
    await hass.config.async_set_time_zone("UTC")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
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
    assert events[0].data["routine"] == "evening"
    assert events[0].data["phase"] == "started"
    assert events[0].data["reason"] == "arrival"


async def test_bedtime_switches_turn_off_after_fade_before_lights_off_event(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Go to sleep keeps switches on during fade, re-checks, turns off before lights_off."""
    await hass.config.async_set_time_zone("UTC")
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


async def test_evening_lights_runtime_missing_scene_warning_and_clean_run(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """At sunset logs warning for missing scenes while activating eligible zones."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    log_calls = async_mock_service(hass, "system_log", "write")

    hass.states.async_set("zone.home", "1")
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("relax", "natural_light"),
        friendly_name="Living Room",
    )
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_OFF,
        keys=("read",),
        friendly_name="Office",
    )

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": ["select.living_scene", "select.office_scene"],
            "scene": "relax",
            "only_when_home": True,
        },
        automation_id="evening_warn",
        alias="Evening Warn",
    )

    # Away -> condition blocks, so no warning is logged.
    hass.states.async_set("zone.home", "0")
    await _trigger(hass, "automation.evening_warn")
    assert log_calls == []

    # Home -> warns about Office (relax) while still activating Living Room and firing event.
    hass.states.async_set("zone.home", "1")
    await _trigger(hass, "automation.evening_warn")

    assert len(log_calls) == 1
    assert log_calls[0].data["level"] == "warning"
    assert log_calls[0].data["logger"] == "custom_components.zha_scenes.blueprints"
    assert "Office (relax)" in log_calls[0].data["message"]
    assert "Living Room" not in log_calls[0].data["message"]
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.living_relax"]
    assert len(events) == 1

    # Add missing scene -> next run does NOT call system_log.write.
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_OFF,
        keys=("read", "relax"),
        friendly_name="Office",
    )
    await _trigger(hass, "automation.evening_warn")
    assert len(log_calls) == 1
    assert len(activate_calls) == 2


async def test_coming_home_runtime_missing_scene_warning_respects_dark_window(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Coming home warns only in dark window, activates eligible zones, silent when complete."""
    await hass.config.async_set_time_zone("UTC")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    log_calls = async_mock_service(hass, "system_log", "write")

    freezer.move_to(datetime(2026, 12, 15, 11, 0, 0, tzinfo=UTC))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": "2026-12-15T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "0")
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("relax",),
        friendly_name="Living Room",
    )
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_OFF,
        keys=("read",),
        friendly_name="Hallway",
    )

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene", "select.hall_scene"],
            "scene": "relax",
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
        },
        automation_id="coming_home_warn",
        alias="Coming Home Warn",
    )

    # Daytime arrival -> no warning, no activation.
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert log_calls == []
    assert activate_calls == []

    # Dark window arrival -> logs Hallway (relax) warning and still activates Living Room.
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(hours=5))
    hass.states.async_set("zone.home", "1")
    await _settle()

    assert len(log_calls) == 1
    assert log_calls[0].data["level"] == "warning"
    assert log_calls[0].data["logger"] == "custom_components.zha_scenes.blueprints"
    assert "Hallway (relax)" in log_calls[0].data["message"]
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.living_relax"]
    assert len(events) == 1

    # Add missing scene -> next dark arrival logs no warning.
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_OFF,
        keys=("read", "relax"),
        friendly_name="Hallway",
    )
    hass.states.async_set("zone.home", "0")
    await _settle()
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(log_calls) == 1


async def test_away_runtime_missing_scene_warning_logs_once_per_window(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Mimic presence warns once on entering evening window, still rotates eligible rooms."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 15, 18, 0, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    log_calls = async_mock_service(hass, "system_log", "write")
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    scene_map = {
        "scene.living_natural_light": (
            "select.living_scene",
            "light.living",
            "living",
            "natural_light",
        ),
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "0")
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("natural_light",),
        friendly_name="Living Room",
    )
    _set_zone(
        hass,
        "select.study_scene",
        "light.study",
        "study",
        light_state=STATE_OFF,
        keys=("relax",),
        friendly_name="Study",
    )

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_delay_minutes": 30,
            "mimic_zones": ["select.living_scene", "select.study_scene"],
            "mimic_scene": "natural_light",
            "mimic_min_minutes": 10,
            "mimic_max_minutes": 10,
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "bedtime": "23:00:00",
        },
        automation_id="away_warn",
        alias="Away Warn",
    )

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle()

    assert len(log_calls) == 1
    assert log_calls[0].data["level"] == "warning"
    assert log_calls[0].data["logger"] == "custom_components.zha_scenes.blueprints"
    assert "Study (natural_light)" in log_calls[0].data["message"]
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.living_natural_light"]
    assert events[0].data["phase"] == "started"

    # Advance through a repeat iteration -> warning is NOT emitted again.
    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(log_calls) == 1

    # Return home to exit loop cleanly.
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert events[-1].data["phase"] == "finished"


async def test_bedtime_runtime_missing_scene_warning_and_clean_run(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Go to sleep warns when a nightlight zone lacks nightlight, still runs eligible rooms."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 18, 22, 59, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    log_calls = async_mock_service(hass, "system_log", "write")
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate(
        hass,
        {
            "scene.bedroom_nightlight": (
                "select.bedroom_scene",
                "light.bedroom",
                "bedroom",
                "nightlight",
            )
        },
    )

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("switch.tree_lights", STATE_ON)
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        keys=("nightlight", "relax"),
        friendly_name="Bedroom",
    )
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_ON,
        keys=("relax",),
        friendly_name="Hallway",
    )

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "weekdays": ["fri"],
            "lights": [],
            "nightlight_zones": ["select.bedroom_scene", "select.hall_scene"],
            "switches": "switch.tree_lights",
            "fade_minutes": 0,
            "nightlight_minutes": 0,
        },
        automation_id="bedtime_warn",
        alias="Bedtime Warn",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(log_calls) == 1
    assert log_calls[0].data["level"] == "warning"
    assert log_calls[0].data["logger"] == "custom_components.zha_scenes.blueprints"
    assert "Hallway (Nightlight)" in log_calls[0].data["message"]
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.bedroom_nightlight"]
    assert len(switch_off_calls) == 1
    assert switch_off_calls[0].data == {ATTR_ENTITY_ID: ["switch.tree_lights"]}
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]

    # Add nightlight to Hallway -> manual re-run emits no new warning.
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_OFF,
        keys=("nightlight", "relax"),
        friendly_name="Hallway",
    )
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_OFF,
        keys=("nightlight", "relax"),
        friendly_name="Bedroom",
    )
    await _trigger(hass, "automation.bedtime_warn")
    assert len(log_calls) == 1


async def test_wake_up_runtime_missing_scene_warning_before_stop_and_natural_light(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake up warns before empty-eligible stop, checks natural_light when selected."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    log_calls = async_mock_service(hass, "system_log", "write")

    hass.states.async_set("zone.home", "1")
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_OFF,
        keys=("relax", "energize"),
        friendly_name="Bedroom",
    )
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_ON,
        keys=("nightlight", "rest", "relax", "energize"),
        friendly_name="Office",
    )

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "07:00:00",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene", "select.office_scene"],
            "fade_minutes": 30,
            "after_wake": "natural_light",
        },
        automation_id="wake_warn",
        alias="Wake Warn",
    )

    # Even though eligible is empty (bedroom missing scenes, office on), warning STILL fires!
    await _advance(hass, freezer, timedelta(minutes=1))
    assert activate_calls == []
    assert events == []
    assert len(log_calls) == 1
    assert log_calls[0].data["level"] == "warning"
    assert log_calls[0].data["logger"] == "custom_components.zha_scenes.blueprints"
    assert "Bedroom (nightlight, rest, natural_light)" in log_calls[0].data["message"]
    assert "Office (natural_light)" in log_calls[0].data["message"]

    # Provide all required scenes -> manual run logs no warning.
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        keys=("nightlight", "rest", "relax", "energize", "natural_light"),
        friendly_name="Bedroom",
    )
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_ON,
        keys=("nightlight", "rest", "relax", "energize", "natural_light"),
        friendly_name="Office",
    )
    await _trigger(hass, "automation.wake_warn")
    assert len(log_calls) == 1


_GUARDED_ACTIONS = frozenset({"system_log.write", "switch.turn_on", "switch.turn_off"})
_EXPECTED_GUARDED_COUNTS = {
    "away.yaml": 1,
    "bedtime.yaml": 2,
    "coming_home.yaml": 2,
    "evening_lights.yaml": 2,
    "leaving_home.yaml": 1,
    "wake_up.yaml": 1,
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
    """Every system_log.write and switch.turn_* step in all 6 blueprints sets continue_on_error."""
    counts: dict[str, int] = {}
    for filename in _EXPECTED_GUARDED_COUNTS:
        raw = yaml_util.load_yaml(str(AUTO_BP_DIR / filename))
        assert isinstance(raw, dict)
        hits = _walk_guarded_actions(raw)
        for action, guarded in hits:
            assert guarded, f"{filename} has unguarded {action} without continue_on_error: true"
        counts[filename] = len(hits)
    assert counts == _EXPECTED_GUARDED_COUNTS
    assert sum(counts.values()) == 9


async def test_evening_lights_continues_on_system_log_error(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failing system_log.write call never aborts evening lights, switches or routine events."""
    await hass.config.async_set_time_zone("UTC")
    log_attempts: list[ServiceCall] = []

    async def _failing_log(call: ServiceCall) -> None:
        log_attempts.append(call)
        raise HomeAssistantError("simulated system_log failure")

    hass.services.async_register("system_log", "write", _failing_log)
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    switch_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)

    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("switch.accent_lamp", STATE_OFF)
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("relax",),
    )
    _set_zone(
        hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF, keys=("read",)
    )
    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": ["select.living_scene", "select.office_scene"],
            "scene": "relax",
            "switches": ["switch.accent_lamp"],
        },
        automation_id="syslog_evening",
        alias="Syslog Evening",
    )
    await _trigger(hass, "automation.syslog_evening")
    assert len(log_attempts) == 1
    assert [c.data[ATTR_ENTITY_ID] for c in activate_calls] == [["scene.living_relax"]]
    assert len(switch_calls) == 1
    assert [e.data["phase"] for e in events] == ["started"]
    assert "Error while executing automation" not in caplog.text


async def test_bedtime_switch_error_does_not_abort_routine(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """A failing switch.turn_off call in bedtime never aborts lights_off, finished or nightlight."""
    await hass.config.async_set_time_zone("UTC")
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
    stateful = _mock_stateful_activate(
        hass,
        {
            "scene.bedroom_nightlight": (
                "select.bedroom_scene",
                "light.bedroom",
                "bedroom",
                "nightlight",
            )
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


async def test_missing_scene_warning_real_system_log_caplog(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, caplog: pytest.LogCaptureFixture
) -> None:
    """Real system_log.write emits a warning under custom_components.zha_scenes.blueprints."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    _set_zone(
        hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF, keys=("read",)
    )

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {"zones": ["select.office_scene"], "scene": "relax"},
        automation_id="real_syslog_warn",
        alias="Real Syslog Warn",
    )

    with caplog.at_level("WARNING", logger="custom_components.zha_scenes.blueprints"):
        await _trigger(hass, "automation.real_syslog_warn")

    assert any(
        record.levelname == "WARNING"
        and "custom_components.zha_scenes.blueprints" in record.name
        and "Real Syslog Warn" in record.message
        and "(relax)" in record.message
        for record in caplog.records
    )


async def test_away_unloaded_select_in_evening_does_not_warn(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Unloaded select in evening window runs away without emitting false missing-scene warnings."""
    await hass.config.async_set_time_zone("UTC")
    log_calls = async_mock_service(hass, "system_log", "write")
    async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    events = _capture_routine_events(hass)

    freezer.move_to(datetime(2026, 12, 15, 18, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("select.unloaded_scene", "unknown", {})
    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {"mimic_zones": ["select.unloaded_scene"], "mimic_scene": "relax", "bedtime": "23:00:00"},
        automation_id="away_evening_unloaded",
    )
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle()

    assert [e.data["phase"] for e in events] == ["started"]
    assert log_calls == []


async def test_away_daytime_restart_missing_scene_does_not_warn(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Daytime away restart stops before missing-scene check even when a scene is missing."""
    await hass.config.async_set_time_zone("UTC")
    log_calls = async_mock_service(hass, "system_log", "write")
    triggered = async_capture_events(hass, EVENT_AUTOMATION_TRIGGERED)

    freezer.move_to(datetime(2026, 12, 15, 11, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": "2026-12-15T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("read",),
    )
    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {"mimic_zones": ["select.living_scene"], "mimic_scene": "relax", "bedtime": "23:00:00"},
        automation_id="away_daytime_missing",
    )
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle()

    assert len(triggered) == 1
    assert log_calls == []


async def test_bedtime_missing_scene_warning_emits_before_fade_finishes(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Go to sleep emits its missing-scene warning immediately at fade start before lights_off."""
    await hass.config.async_set_time_zone("UTC")
    log_calls = async_mock_service(hass, "system_log", "write")
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    events = _capture_routine_events(hass)

    freezer.move_to(datetime(2026, 12, 18, 22, 54, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.kitchen", STATE_ON)
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        keys=("relax",),
    )
    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "weekdays": ["fri"],
            "lights": ["light.kitchen"],
            "nightlight_zones": ["select.bedroom_scene"],
            "fade_minutes": 5,
        },
        automation_id="bedtime_warn_early",
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))

    assert [e.data["phase"] for e in events] == ["started"]
    assert len(log_calls) == 1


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
        "zha_scenes_routine",
    ):
        with pytest.raises(ServiceValidationError) as exc_info:
            await hass.services.async_call(
                DOMAIN,
                SERVICE_FIRE_ROUTINE_EVENT,
                {"event_type": bad_name},
                blocking=True,
            )
        assert exc_info.value.translation_key == "invalid_event_type"


async def test_single_phase_blueprints_custom_start_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Single-phase blueprints respect off, auto, and custom Start event settings."""
    async_setup_services(hass)
    await hass.config.async_set_time_zone("UTC")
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
    _mock_stateful_activate(
        hass,
        {
            "scene.living_natural_light": (
                "select.living_scene",
                "light.living",
                "living",
                "natural_light",
            )
        },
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
    assert custom_leaving[0].data["reason"] == "everyone_left"
    assert len(routine_events) == 4


async def test_multi_phase_blueprints_start_and_end_events(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Multi-phase blueprints fire start/end events and never abort on invalid event names."""
    async_setup_services(hass)
    await hass.config.async_set_time_zone("UTC")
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
    _mock_stateful_activate(
        hass,
        {
            **{
                f"scene.bedroom_{k}": ("select.bedroom_scene", "light.bedroom", "bedroom", k)
                for k in ("nightlight", "rest", "relax", "energize", "natural_light")
            },
            "scene.living_relax": ("select.living_scene", "light.living", "living", "relax"),
        },
    )
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    wake_started = async_capture_events(hass, "wake_up_started")
    wake_ended = async_capture_events(hass, "wake_up_ended")
    sleep_ended = async_capture_events(hass, "christmas_tree_off")
    away_started = async_capture_events(hass, "mimic_presence_started")
    away_ended = async_capture_events(hass, "mimic_presence_ended")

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
                    "start_event": "auto",
                    "end_event": "auto",
                },
            ),
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bed_events",
                "Go To Sleep",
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
                "Mimic Presence",
                {
                    "mimic_zones": ["select.living_scene"],
                    "mimic_scene": "relax",
                    "bedtime": "23:00:00",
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
    for secs in (120, 90, 90):
        await _advance(hass, freezer, timedelta(seconds=secs))
    assert len(wake_started) == 1
    assert len(wake_ended) == 1
    assert wake_ended[0].data["phase"] == "ended"

    await _trigger(hass, "automation.go_to_sleep")
    assert len(off_calls) == 1
    assert len(sleep_ended) == 1
    assert sleep_ended[0].data["phase"] == "ended"

    hass.states.async_set("zone.home", "0")
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.mimic_presence", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(away_started) == 1
    assert len(away_ended) == 1
    assert away_ended[0].data == {
        "source": "automation.mimic_presence",
        "automation": "Mimic Presence",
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
            "mimic_zones",
            "mimic_scene",
            {"away_delay_minutes": 30, "bedtime": "23:00:00"},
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
    """Routines resolve scene names, saved scenes across rooms, legacy keys, and warnings."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 15, 19, 0, 0, tzinfo=UTC))
    assert await async_setup_component(hass, "system_log", {})
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    log_calls = async_mock_service(hass, "system_log", "write")

    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "0" if filename == "away.yaml" else "1")

    custom_key = "smart:01JTEST"
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("relax",),
        extra_scenes={
            custom_key: "scene.living_my_24hr",
            "captured:01JCAP": "scene.living_movie",
        },
        scenes_by_name={
            "My 24hr": "scene.living_my_24hr",
            "Movie night": "scene.living_movie",
        },
        friendly_name="Living Room",
    )
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_OFF,
        keys=("relax",),
        extra_scenes={"captured:02JCAP": "scene.office_movie"},
        scenes_by_name={"Movie night": "scene.office_movie"},
        friendly_name="Office",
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

    # 1. Custom 24hr picked by name activates Living Room and warns for Office.
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.custom_ok", "skip_condition": False},
        blocking=filename != "away.yaml",
    )
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.living_my_24hr"]
    assert len(log_calls) == 1
    assert "Office (My 24hr)" in log_calls[0].data["message"]
    await _end_away_loop()

    # 2. Saved scene name matches across rooms with distinct `captured:*` keys and zero warnings.
    if filename == "away.yaml":
        # Put Living Room ON so away rotation deterministically selects Office's captured:02JCAP.
        hass.states.async_set("light.living", STATE_ON)
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.saved_by_name", "skip_condition": False},
        blocking=filename != "away.yaml",
    )
    await _settle()
    assert len(activate_calls) == 2
    if filename == "away.yaml":
        assert activate_calls[1].data[ATTR_ENTITY_ID] == ["scene.office_movie"]
    else:
        assert activate_calls[1].data[ATTR_ENTITY_ID] == [
            "scene.living_movie",
            "scene.office_movie",
        ]
    assert len(log_calls) == 1
    await _end_away_loop()

    # 3. Legacy canonical scene key (`relax`) keeps working cleanly.
    hass.states.async_set("light.living", STATE_OFF)
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.legacy_key", "skip_condition": False},
        blocking=filename != "away.yaml",
    )
    await _settle()
    assert len(activate_calls) == 3
    assert activate_calls[2].data[ATTR_ENTITY_ID] == ["scene.living_relax"]
    assert len(log_calls) == 1
    if filename == "away.yaml":
        hass.states.async_set("zone.home", "1")
        await _settle()


async def test_wake_up_after_wake_custom_24hr_handoff_and_auto_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake up hands off by scene name, auto-offs untouched rooms, and warns on missing scenes."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 14, 6, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    assert await async_setup_component(hass, "system_log", {})
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    log_calls = async_mock_service(hass, "system_log", "write")

    custom_key = "smart:01JWAKE"
    base_keys = ("nightlight", "rest", "relax", "energize")
    scene_map = {
        **{
            f"scene.bedroom_{k}": ("select.bedroom_scene", "light.bedroom", "bedroom", k)
            for k in base_keys
        },
        **{f"scene.hall_{k}": ("select.hall_scene", "light.hall", "hall", k) for k in base_keys},
        "scene.bedroom_my_24hr": ("select.bedroom_scene", "light.bedroom", "bedroom", custom_key),
        "scene.hall_my_24hr": ("select.hall_scene", "light.hall", "hall", custom_key),
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_OFF,
        keys=base_keys,
        extra_scenes={custom_key: "scene.bedroom_my_24hr"},
        scenes_by_name={"My 24hr": "scene.bedroom_my_24hr"},
        friendly_name="Bedroom",
    )
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_OFF,
        keys=base_keys,
        extra_scenes={custom_key: "scene.hall_my_24hr"},
        scenes_by_name={"My 24hr": "scene.hall_my_24hr"},
        friendly_name="Hallway",
    )

    await setup_blueprint_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_custom_24",
                "Wake Custom 24",
                {
                    "wake_time": "07:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene", "select.hall_scene"],
                    "fade_minutes": 10,
                    "after_wake": "My 24hr",
                    "auto_off": True,
                    "off_after_minutes": 30,
                },
            ),
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_missing_after",
                "Wake Missing After",
                {
                    "wake_time": "08:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene"],
                    "fade_minutes": 10,
                    "after_wake": "Missing 24hr",
                },
            ),
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_blank_after",
                "Wake Blank After",
                {
                    "wake_time": "09:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene"],
                    "fade_minutes": 10,
                    "after_wake": "",
                },
            ),
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_keep_after",
                "Wake Keep After",
                {
                    "wake_time": "10:00:00",
                    "weekdays": ["mon"],
                    "zones": ["select.bedroom_scene"],
                    "fade_minutes": 10,
                    "after_wake": "keep",
                },
            ),
        ],
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=2))
    for secs in (240, 180, 180):
        await _advance(hass, freezer, timedelta(seconds=secs))

    assert activate_calls[-1].data == {
        ATTR_ENTITY_ID: ["scene.bedroom_my_24hr", "scene.hall_my_24hr"]
    }
    assert events[-1].data["phase"] == "finished"
    assert log_calls == []

    # Simulate user switching Hallway manually to Relax before auto_off expires.
    _set_zone(
        hass,
        "select.hall_scene",
        "light.hall",
        "hall",
        light_state=STATE_ON,
        scene_key="relax",
        keys=base_keys,
        extra_scenes={custom_key: "scene.hall_my_24hr"},
        scenes_by_name={"My 24hr": "scene.hall_my_24hr"},
        friendly_name="Hallway",
    )
    await _advance(hass, freezer, timedelta(minutes=30))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}

    # Missing scene after sunrise logs `(Missing 24hr)` while blank `""` and legacy `keep` do not.
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        keys=base_keys,
        friendly_name="Bedroom",
    )
    await _trigger(hass, "automation.wake_missing_after")
    assert len(log_calls) == 1
    assert "Bedroom (Missing 24hr)" in log_calls[0].data["message"]

    await _trigger(hass, "automation.wake_blank_after")
    await _trigger(hass, "automation.wake_keep_after")
    assert len(log_calls) == 1


async def test_bedtime_custom_nightlight_scene_and_hold_check(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Activate chosen nightlight scene by name, skip hold-off on change, and test key/blank."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    assert await async_setup_component(hass, "system_log", {})
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    log_calls = async_mock_service(hass, "system_log", "write")

    custom_key = "smart:01JBED"
    base_keys = ("nightlight", "rest", "relax")
    scene_map = {
        "scene.bedroom_my_bedtime": (
            "select.bedroom_scene",
            "light.bedroom",
            "bedroom",
            custom_key,
        ),
        "scene.office_my_bedtime": ("select.office_scene", "light.office", "office", custom_key),
        "scene.bedroom_rest": ("select.bedroom_scene", "light.bedroom", "bedroom", "rest"),
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    for select_id, light_id, prefix, friendly, extra, by_name in (
        (
            "select.bedroom_scene",
            "light.bedroom",
            "bedroom",
            "Bedroom",
            {custom_key: "scene.bedroom_my_bedtime"},
            {"My Bedtime": "scene.bedroom_my_bedtime"},
        ),
        (
            "select.office_scene",
            "light.office",
            "office",
            "Office",
            {custom_key: "scene.office_my_bedtime"},
            {"My Bedtime": "scene.office_my_bedtime"},
        ),
        ("select.hall_scene", "light.hall", "hall", "Hallway", None, None),
    ):
        _set_zone(
            hass,
            select_id,
            light_id,
            prefix,
            light_state=STATE_ON,
            scene_key="relax",
            keys=base_keys,
            extra_scenes=extra,
            scenes_by_name=by_name,
            friendly_name=friendly,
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
                    "nightlight_zones": [
                        "select.bedroom_scene",
                        "select.office_scene",
                        "select.hall_scene",
                    ],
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

    # 22:50: fade starts -> warns Hallway (My Bedtime); +1s activates My Bedtime on bedroom/office.
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(log_calls) == 1
    assert "Hallway (My Bedtime)" in log_calls[0].data["message"]
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["scene.bedroom_my_bedtime", "scene.office_my_bedtime"],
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
        keys=base_keys,
        extra_scenes={custom_key: "scene.office_my_bedtime"},
        scenes_by_name={"My Bedtime": "scene.office_my_bedtime"},
        friendly_name="Office",
    )
    await _advance(hass, freezer, timedelta(minutes=20))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}
    assert events[-1].data["phase"] == "finished"

    # Legacy canonical key (`rest`) activates scene.bedroom_rest and turns light.bedroom off.
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        scene_key="relax",
        keys=base_keys,
        friendly_name="Bedroom",
    )
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.bedtime_legacy_key", "skip_condition": False},
        blocking=False,
    )
    await _settle()
    await _advance(hass, freezer, timedelta(seconds=1))
    assert activate_calls[-1].data[ATTR_ENTITY_ID] == ["scene.bedroom_rest"]
    assert off_calls[-1].data == {ATTR_ENTITY_ID: ["light.bedroom"], "transition": 60}

    # Blank nightlight_scene (`""`) skips nightlight activation without logging a warning.
    hass.states.async_set("light.bedroom", STATE_ON)
    await _trigger(hass, "automation.bedtime_blank")
    assert len(activate_calls) == 2
    assert len(log_calls) == 1


async def test_bedtime_nightlight_auto_off_disabled_leaves_nightlight_on(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """With nightlight_auto_off off, nightlight rooms stay lit past Nightlight time."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 18, 22, 49, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)
    activate_calls = _mock_stateful_activate(
        hass,
        {
            "scene.bedroom_nightlight": (
                "select.bedroom_scene",
                "light.bedroom",
                "bedroom",
                "nightlight",
            )
        },
    )

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("switch.accent_lamp", STATE_ON)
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
                    "nightlight_auto_off": False,
                    "nightlight_minutes": 20,
                },
            ),
        ],
    )

    # 22:50: fade starts -> light.living fades off; +1s activates scene.bedroom_nightlight.
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 600}
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {ATTR_ENTITY_ID: ["scene.bedroom_nightlight"], "transition": 5}

    # +10m: Bedtime reached -> switches turn off, lights_off & finished fire immediately.
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(switch_off_calls) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]
    assert hass.states.get("light.bedroom").state == STATE_ON

    # +30m (well past nightlight_minutes: 20): light.bedroom is still not turned off.
    await _advance(hass, freezer, timedelta(minutes=30))
    assert len(off_calls) == 1
    assert hass.states.get("light.bedroom").state == STATE_ON
