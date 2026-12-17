"""End-to-end Home Assistant tests for all six ZHA Scenes routine blueprints."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation import (
    DOMAIN as AUTOMATION_DOMAIN,
    EVENT_AUTOMATION_TRIGGERED,
)
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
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
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.sun import get_astral_event_next
from homeassistant.setup import async_setup_component
from homeassistant.util import yaml as yaml_util
import pytest
from pytest_homeassistant.common import (
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.zha_scenes.const import DOMAIN, SERVICE_ACTIVATE

ROOT = Path(__file__).resolve().parents[1]
AUTO_BP_DIR = ROOT / "blueprints" / "automation" / DOMAIN
ROUTINE_EVENT = "zha_scenes_routine"
UTC = ZoneInfo("UTC")


@pytest.fixture(autouse=True)
async def _cleanup_automations(hass: HomeAssistant) -> AsyncIterator[None]:
    """Turn off test automations and unload sun entries so timers detach cleanly."""
    yield
    if AUTOMATION_DOMAIN in hass.config.components:
        await hass.services.async_call(
            AUTOMATION_DOMAIN, "turn_off", {ATTR_ENTITY_ID: "all"}, blocking=True
        )
    for config_entry in list(hass.config_entries.async_entries("sun")):
        await hass.config_entries.async_unload(config_entry.entry_id)


async def _settle() -> None:
    """Run queued event-loop turns without blocking on paused script delays."""
    for _ in range(20):
        await asyncio.sleep(0)


async def _advance(hass: HomeAssistant, freezer: FrozenDateTimeFactory, delta: timedelta) -> None:
    """Advance frozen time by delta, fire due HA/loop timers, and settle."""
    freezer.tick(delta)
    async_fire_time_changed(hass)
    await _settle()


def _zone_attrs(
    light_entity_id: str,
    prefix: str,
    *,
    scene_key: str | None = None,
    keys: tuple[str, ...] = ("nightlight", "rest", "relax", "energize", "natural_light"),
    friendly_name: str | None = None,
) -> dict[str, Any]:
    """Build ZoneSceneSelect-style state attributes for a test zone."""
    attrs: dict[str, Any] = {
        "light_entity_id": light_entity_id,
        "scene_entities": {key: f"scene.{prefix}_{key}" for key in keys},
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
    """Validate and set up an automation blueprint."""
    bp_path = AUTO_BP_DIR / filename
    raw = yaml_util.load_yaml(str(bp_path))
    assert isinstance(raw, dict)
    blueprint = Blueprint(
        raw,
        path=f"{DOMAIN}/{filename}",
        expected_domain=AUTOMATION_DOMAIN,
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )
    bp_inputs = BlueprintInputs(
        blueprint,
        {
            "id": automation_id,
            "alias": alias,
            "use_blueprint": {
                "path": f"{DOMAIN}/{filename}",
                "input": inputs_data,
            },
        },
    )
    bp_inputs.validate()
    resolved = bp_inputs.async_substitute()
    if not hass.services.has_service("system_log", "write"):
        assert await async_setup_component(hass, "system_log", {})
    assert await async_setup_component(hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: [resolved]})
    await hass.async_block_till_done()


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
                keys = (
                    tuple((existing.attributes.get("scene_entities") or {}).keys())
                    if existing
                    else ()
                )
                _set_zone(
                    hass,
                    select_id,
                    light_id,
                    prefix,
                    light_state=STATE_ON,
                    scene_key=key,
                    keys=keys or ("nightlight", "rest", "relax", "energize", "natural_light"),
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


async def test_wake_up_multi_zone_simultaneous_and_helper_override(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Multiple zones wake simultaneously in one automation, and wake_time_helper overrides time."""
    await hass.config.async_set_time_zone("UTC")
    # Default wake_time is 09:00, overridden by wake_time_helper=07:30 -> fade starts 07:20.
    start_dt = datetime(2026, 12, 14, 7, 19, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)

    scene_map = {
        f"scene.{prefix}_{k}": (f"select.{prefix}_scene", f"light.{prefix}", prefix, k)
        for prefix in ("bedroom", "office")
        for k in ("nightlight", "rest", "relax", "energize", "natural_light")
    }
    activate_calls = _mock_stateful_activate(hass, scene_map)

    freezer.move_to(start_dt)
    hass.states.async_set("input_datetime.wake_override", "07:30:00")
    hass.states.async_set("zone.home", "1")
    _set_zone(hass, "select.bedroom_scene", "light.bedroom", "bedroom", light_state=STATE_OFF)
    _set_zone(hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "09:00:00",
            "wake_time_helper": "input_datetime.wake_override",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene", "select.office_scene"],
            "fade_minutes": 10,
        },
        automation_id="wake_multi_zone",
        alias="Wake Multi Zone",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert set(activate_calls[0].data[ATTR_ENTITY_ID]) == {
        "scene.bedroom_nightlight",
        "scene.office_nightlight",
    }
    assert events[0].data["zones"] == ["select.bedroom_scene", "select.office_scene"]

    await _advance(hass, freezer, timedelta(seconds=2))
    assert set(activate_calls[-1].data[ATTR_ENTITY_ID]) == {
        "scene.bedroom_rest",
        "scene.office_rest",
    }
    await _advance(hass, freezer, timedelta(seconds=240))
    assert set(activate_calls[-1].data[ATTR_ENTITY_ID]) == {
        "scene.bedroom_relax",
        "scene.office_relax",
    }
    await _advance(hass, freezer, timedelta(seconds=180))
    assert set(activate_calls[-1].data[ATTR_ENTITY_ID]) == {
        "scene.bedroom_energize",
        "scene.office_energize",
    }
    await _advance(hass, freezer, timedelta(seconds=180))
    assert events[-1].data["phase"] == "finished"
    assert events[-1].data["zones"] == ["select.bedroom_scene", "select.office_scene"]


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
    """Evening Lights turns on only currently-off zones and respects only_when_home."""
    await hass.config.async_set_time_zone("UTC")
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)
    _set_zone(hass, "select.hall_scene", "light.hall", "hall", light_state=STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": ["select.living_scene", "select.hall_scene"],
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
    assert events == []

    hass.states.async_set("zone.home", "1")
    await _settle()
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.evening_home_gate", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: ["scene.living_relax"],
        "transition": 6.0,
    }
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


async def test_coming_home_daytime_and_post_sunrise_skipped(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Arrivals after sunrise or before sunset lead trigger nothing."""
    await hass.config.async_set_time_zone("UTC")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

    # 08:30 UTC right after sunrise (next sunset is 16:30 today) -> skipped.
    freezer.move_to(datetime(2026, 12, 15, 8, 30, 0, tzinfo=UTC))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": "2026-12-15T16:30:00+00:00"},
    )
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {
            "zones": ["select.living_scene"],
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
        },
        automation_id="coming_home_daytime",
        alias="Coming Home Daytime",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls == []
    assert events == []

    # Leave and arrive again at 13:00 (still before 15:30 sunset - 1h lead) -> skipped.
    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(hours=4, minutes=30))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert activate_calls == []
    assert events == []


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

    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.coming_home_manual", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()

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
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.bedtime_away_and_manual", "skip_condition": True},
        blocking=True,
    )
    await hass.async_block_till_done()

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
    """Leaving Home waits leaving_delay_minutes, turns off on lights, and emits leaving/started."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 15, 9, 0, 0, tzinfo=UTC)
    events = _capture_routine_events(hass)
    off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    freezer.move_to(start_dt)
    hass.states.async_set("zone.home", "2")
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("light.kitchen", STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "leaving_home.yaml",
        {
            "leaving_delay_minutes": 2,
            "turn_off_lights": ["light.living", "light.kitchen"],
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
    assert events == []

    # After 2 minutes total -> turns off on lights and fires leaving/started.
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 3.0}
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


async def test_away_restart_and_bedtime_turns_lights_off(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Away resumes on HA restart while empty in evening window and turns off at Stop time."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 15, 22, 55, 0, tzinfo=UTC)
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

    freezer.move_to(start_dt)
    hass.states.async_set(
        "sun.sun",
        "below_horizon",
        {"next_setting": "2026-12-16T16:30:00+00:00"},
    )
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
            "bedtime": "23:00:00",
        },
        automation_id="away_restart",
        alias="Away Restart",
    )

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle()
    assert len(activate_calls) == 1
    assert events[0].data["reason"] == "restart"
    assert events[0].data["phase"] == "started"

    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(minutes=5))
    assert len(off_calls) == 1
    assert off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"], "transition": 60}
    assert events[-1].data == {
        "routine": "away",
        "phase": "lights_off",
        "reason": "schedule",
        "source": "automation.away_restart",
        "zones": ["select.living_scene"],
    }


async def test_away_sunset_trigger_requires_away_delay_elapsed(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Away sunset trigger starts mimic only when home has been empty >= away_delay_minutes."""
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

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    freezer.move_to(noon)
    next_sunset = get_astral_event_next(hass, "sunset", noon)
    assert next_sunset is not None
    hass.states.async_set("sun.sun", "above_horizon", {"next_setting": next_sunset.isoformat()})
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
            "bedtime": "23:00:00",
        },
        automation_id="away_sunset",
        alias="Away Sunset",
    )

    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    await _advance(hass, freezer, expected_fire - noon + timedelta(seconds=1))
    assert len(activate_calls) == 1
    assert events[0].data["routine"] == "away"
    assert events[0].data["phase"] == "started"
    assert events[0].data["reason"] == "sunset"

    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert events[-1].data["phase"] == "finished"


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


async def test_coming_home_dst_eve_sunset_window_europe_london(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Clock-change-eve arrival with sun below_horizon fires evening/started cleanly."""
    await hass.config.async_set_time_zone("Europe/London")
    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

    # 2026-03-28 19:00 GMT; today's sunset (~18:27) passed, tomorrow next_setting is 19:29+01:00.
    freezer.move_to(datetime(2026, 3, 28, 19, 0, 0, tzinfo=UTC))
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
            "sunset_offset": {"hours": 0, "minutes": 0, "seconds": 0},
        },
        automation_id="coming_home_dst_eve",
        alias="Coming Home DST Eve",
    )

    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.living_relax"]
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
    """Wake Up defaults after_wake to keep so alarms before 07:00 stay on Energize."""
    await hass.config.async_set_time_zone("UTC")
    start_dt = datetime(2026, 12, 14, 5, 59, 0, tzinfo=UTC)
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
            "wake_time": "06:30:00",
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


async def test_away_sunset_delay_gate_blocks_early_sunset_and_starts_once(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Sunset while empty < away_delay_minutes waits for remaining delay and starts once."""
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

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    freezer.move_to(expected_fire - timedelta(minutes=10))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": (expected_fire + timedelta(hours=1)).isoformat()},
    )
    hass.states.async_set("zone.home", "1")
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
        automation_id="away_delay_gate",
        alias="Away Delay Gate",
    )

    hass.states.async_set("zone.home", "0")
    await _settle()

    await _advance(hass, freezer, timedelta(minutes=10, seconds=1))
    assert activate_calls == []
    assert events == []

    await _advance(hass, freezer, timedelta(minutes=19))
    assert activate_calls == []
    assert events == []

    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(activate_calls) == 1
    assert len(events) == 1
    assert events[0].data["routine"] == "away"
    assert events[0].data["phase"] == "started"

    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert events[-1].data["phase"] == "finished"


async def test_away_sunset_waits_when_already_empty_and_cancels_on_return(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """When already empty before window without for: arming, sunset waits for remaining delay."""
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

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    freezer.move_to(expected_fire - timedelta(minutes=10))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": (expected_fire + timedelta(hours=1)).isoformat()},
    )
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
            "bedtime": "23:00:00",
        },
        automation_id="away_restart_pre_window",
        alias="Away Restart Pre Window",
    )

    await _advance(hass, freezer, timedelta(minutes=10, seconds=1))
    assert activate_calls == []
    assert events == []

    await _advance(hass, freezer, timedelta(minutes=20))
    assert len(activate_calls) == 1
    assert len(events) == 1
    assert events[0].data["phase"] == "started"
    assert events[0].data["reason"] == "sunset"

    await _advance(hass, freezer, timedelta(seconds=2))
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert events[-1].data["phase"] == "finished"


async def test_away_sunset_wait_cancels_when_someone_returns_home(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """If someone comes home during sunset remaining-delay wait, away mimic never starts."""
    await hass.config.async_set_time_zone("UTC")
    await hass.config.async_update(latitude=51.5074, longitude=-0.1278)

    events = _capture_routine_events(hass)
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)

    noon = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    freezer.move_to(expected_fire - timedelta(minutes=10))
    hass.states.async_set(
        "sun.sun",
        "above_horizon",
        {"next_setting": (expected_fire + timedelta(hours=1)).isoformat()},
    )
    hass.states.async_set("zone.home", "0")
    _set_zone(hass, "select.living_scene", "light.living", "living", light_state=STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "away_delay_minutes": 30,
            "mimic_zones": ["select.living_scene"],
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "bedtime": "23:00:00",
        },
        automation_id="away_wait_cancel",
        alias="Away Wait Cancel",
    )

    await _advance(hass, freezer, timedelta(minutes=10, seconds=1))
    assert activate_calls == []

    await _advance(hass, freezer, timedelta(minutes=5))
    hass.states.async_set("zone.home", "1")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=20))
    assert activate_calls == []
    assert events == []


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
    assert events[0].data["phase"] == "started"

    await _advance(hass, freezer, timedelta(seconds=2))
    await _advance(hass, freezer, timedelta(minutes=10))
    assert len(off_calls) == 1
    assert events[-1].data["phase"] == "lights_off"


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

    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "07:00:00",
            "wake_time_helper": "input_datetime.wake_time",
            "zones": ["select.bedroom_scene"],
        },
        automation_id="wake_date_only",
        alias="Wake Date Only",
    )
    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "bedtime_helper": "input_datetime.bedtime",
            "lights": ["light.living"],
        },
        automation_id="bedtime_date_only",
        alias="Bedtime Date Only",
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
    ("filename", "has_switches"),
    [
        ("evening_lights.yaml", True),
        ("coming_home.yaml", True),
        ("leaving_home.yaml", True),
        ("bedtime.yaml", True),
        ("wake_up.yaml", False),
        ("away.yaml", False),
    ],
)
def test_all_routine_blueprints_validate_against_schema(filename: str, has_switches: bool) -> None:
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


async def test_evening_lights_switches_picker_and_empty_zones(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """At sunset turns on only off switches, respects only_when_home, works with zones=[]."""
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

    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {
            "zones": [],
            "switches": ["switch.accent_lamp", "switch.holiday_lights"],
            "sunset_offset": {"hours": -1, "minutes": 0, "seconds": 0},
            "only_when_home": True,
        },
        automation_id="evening_switches",
        alias="Evening Switches",
    )

    # Away at sunset -> skipped (respects only_when_home for switches too).
    expected_fire = get_astral_event_next(hass, "sunset", noon, timedelta(hours=-1))
    assert expected_fire is not None
    await _advance(hass, freezer, expected_fire - noon + timedelta(seconds=1))
    assert switch_on_calls == []
    assert events == []

    # Come home and trigger -> turns on only the off switch even with zones=[].
    hass.states.async_set("zone.home", "1")
    await _settle()
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.evening_switches", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert activate_calls == []
    assert len(switch_on_calls) == 1
    assert switch_on_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert len(events) == 1
    assert events[0].data["routine"] == "evening"
    assert events[0].data["phase"] == "started"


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


async def test_leaving_home_switches_turn_off_only_on_and_empty_lights(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Leaving home turns off only currently-on switches and works when turn_off_lights is empty."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 15, 9, 0, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    light_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("switch.accent_lamp", STATE_ON)
    hass.states.async_set("switch.off_plug", STATE_OFF)

    await _setup_automation_blueprint(
        hass,
        "leaving_home.yaml",
        {
            "turn_off_lights": [],
            "switches": ["switch.accent_lamp", "switch.off_plug"],
            "leaving_delay_minutes": 1,
        },
        automation_id="leaving_switches",
        alias="Leaving Switches",
    )

    hass.states.async_set("zone.home", "0")
    await _settle()
    await _advance(hass, freezer, timedelta(minutes=1))

    assert light_off_calls == []
    assert len(switch_off_calls) == 1
    assert switch_off_calls[0].data == {ATTR_ENTITY_ID: ["switch.accent_lamp"]}
    assert len(events) == 1
    assert events[0].data["routine"] == "leaving"
    assert events[0].data["phase"] == "started"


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


async def test_bedtime_switches_work_with_empty_lights_and_zero_fade_single_string(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Go to sleep turns off a string switch immediately when fade_minutes=0 and lights=[]."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 12, 18, 22, 59, 0, tzinfo=UTC))
    events = _capture_routine_events(hass)
    switch_off_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_OFF)

    hass.states.async_set("zone.home", "1")
    hass.states.async_set("switch.tree_lights", STATE_ON)

    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "weekdays": ["fri"],
            "lights": [],
            "nightlight_zones": [],
            "switches": "switch.tree_lights",
            "fade_minutes": 0,
            "nightlight_minutes": 0,
        },
        automation_id="bedtime_switches_only",
        alias="Bedtime Switches Only",
    )

    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(switch_off_calls) == 1
    assert switch_off_calls[0].data == {ATTR_ENTITY_ID: ["switch.tree_lights"]}
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]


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
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.evening_warn", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert log_calls == []

    # Home -> warns about Office (relax) while still activating Living Room and firing event.
    hass.states.async_set("zone.home", "1")
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.evening_warn", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()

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
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.evening_warn", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()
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
    assert "Hallway (nightlight)" in log_calls[0].data["message"]
    assert len(activate_calls) == 1
    assert activate_calls[0].data[ATTR_ENTITY_ID] == ["scene.bedroom_nightlight"]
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
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.bedtime_warn", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()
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
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.wake_warn", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert len(log_calls) == 1


async def _syslog_err_evening(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    log_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    switch_calls = async_mock_service(hass, SWITCH_DOMAIN, SERVICE_TURN_ON)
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
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.syslog_evening", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert len(log_attempts) == 1
    assert [c.data[ATTR_ENTITY_ID] for c in activate_calls] == [["scene.living_relax"]]
    assert len(switch_calls) == 1
    assert [e.data["phase"] for e in events] == ["started"]


async def _syslog_err_coming_home(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    log_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    freezer.move_to(datetime(2026, 12, 15, 18, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    hass.states.async_set("zone.home", "0")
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
        "coming_home.yaml",
        {"zones": ["select.living_scene", "select.office_scene"], "scene": "relax"},
        automation_id="syslog_coming_home",
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(log_attempts) == 1
    assert [c.data[ATTR_ENTITY_ID] for c in activate_calls] == [["scene.living_relax"]]
    assert [e.data["phase"] for e in events] == ["started"]


async def _syslog_err_away(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    log_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    freezer.move_to(datetime(2026, 12, 15, 18, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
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
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("natural_light",),
    )
    _set_zone(
        hass, "select.office_scene", "light.office", "office", light_state=STATE_OFF, keys=("read",)
    )
    await _setup_automation_blueprint(
        hass,
        "away.yaml",
        {
            "mimic_zones": ["select.living_scene", "select.office_scene"],
            "mimic_scene": "natural_light",
            "bedtime": "23:00:00",
        },
        automation_id="syslog_away",
    )
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await _settle()
    assert len(log_attempts) == 1
    assert len(activate_calls) == 1
    assert [e.data["phase"] for e in events] == ["started"]
    hass.states.async_set("zone.home", "1")
    await _settle()


async def _syslog_err_bedtime(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    log_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    freezer.move_to(datetime(2026, 12, 18, 22, 59, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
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
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_ON,
        keys=("nightlight",),
    )
    _set_zone(
        hass, "select.office_scene", "light.office", "office", light_state=STATE_ON, keys=("read",)
    )
    await _setup_automation_blueprint(
        hass,
        "bedtime.yaml",
        {
            "bedtime": "23:00:00",
            "weekdays": ["fri"],
            "lights": [],
            "nightlight_zones": ["select.bedroom_scene", "select.office_scene"],
            "fade_minutes": 0,
            "nightlight_minutes": 0,
        },
        automation_id="syslog_bedtime",
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    await _advance(hass, freezer, timedelta(seconds=1))
    assert len(log_attempts) == 1
    assert len(activate_calls) == 1
    assert [e.data["phase"] for e in events] == ["started", "lights_off", "finished"]


async def _syslog_err_wake_up(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    log_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    freezer.move_to(datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    activate_calls = _mock_stateful_activate(
        hass,
        {
            "scene.bedroom_nightlight": (
                "select.bedroom_scene",
                "light.bedroom",
                "bedroom",
                "nightlight",
            ),
            "scene.bedroom_rest": ("select.bedroom_scene", "light.bedroom", "bedroom", "rest"),
            "scene.bedroom_relax": ("select.bedroom_scene", "light.bedroom", "bedroom", "relax"),
            "scene.bedroom_energize": (
                "select.bedroom_scene",
                "light.bedroom",
                "bedroom",
                "energize",
            ),
        },
    )
    _set_zone(
        hass,
        "select.bedroom_scene",
        "light.bedroom",
        "bedroom",
        light_state=STATE_OFF,
        keys=("nightlight", "rest", "relax", "energize"),
    )
    _set_zone(
        hass,
        "select.office_scene",
        "light.office",
        "office",
        light_state=STATE_OFF,
        keys=("relax",),
    )
    await _setup_automation_blueprint(
        hass,
        "wake_up.yaml",
        {
            "wake_time": "07:00:00",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene", "select.office_scene"],
            "fade_minutes": 30,
        },
        automation_id="syslog_wake_up",
    )
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(log_attempts) == 1
    assert len(activate_calls) == 1
    assert [e.data["phase"] for e in events] == ["started"]


_SYSLOG_ERR_CASES = {
    "evening_lights": _syslog_err_evening,
    "coming_home": _syslog_err_coming_home,
    "away": _syslog_err_away,
    "bedtime": _syslog_err_bedtime,
    "wake_up": _syslog_err_wake_up,
}


async def _run_syslog_error_check(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, routine: str
) -> None:
    """Assert system_log.write raising HomeAssistantError does not abort `routine`."""
    await hass.config.async_set_time_zone("UTC")
    log_attempts: list[ServiceCall] = []

    async def _failing_log(call: ServiceCall) -> None:
        log_attempts.append(call)
        raise HomeAssistantError("simulated system_log failure")

    hass.services.async_register("system_log", "write", _failing_log)
    events = _capture_routine_events(hass)
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    await _SYSLOG_ERR_CASES[routine](hass, freezer, log_attempts, events)


@pytest.mark.parametrize(
    "routine",
    ["evening_lights", "coming_home", "away", "bedtime", "wake_up"],
)
async def test_all_blueprints_continue_on_system_log_error(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    routine: str,
) -> None:
    """Each of the 5 scene-targeting blueprints sets continue_on_error: true on system_log.write."""
    await _run_syslog_error_check(hass, freezer, routine)
    assert "Error while executing automation" not in caplog.text


async def _switch_err_evening(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    switch_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    freezer.move_to(datetime(2026, 12, 15, 16, 0, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("switch.xmas", STATE_OFF)
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("natural_light",),
    )
    await _setup_automation_blueprint(
        hass,
        "evening_lights.yaml",
        {"zones": ["select.living_scene"], "scene": "natural_light", "switches": "switch.xmas"},
        automation_id="err_sw_evening",
        alias="Err Sw Evening",
    )
    await hass.services.async_call(
        AUTOMATION_DOMAIN,
        "trigger",
        {ATTR_ENTITY_ID: "automation.err_sw_evening", "skip_condition": False},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert len(switch_attempts) == 1
    assert len(activate_calls) == 1
    assert [e.data["phase"] for e in events] == ["started"]


async def _switch_err_coming_home(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    switch_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    freezer.move_to(datetime(2026, 12, 15, 18, 0, 0, tzinfo=UTC))
    hass.states.async_set("sun.sun", "below_horizon", {"next_setting": "2026-12-16T16:30:00+00:00"})
    hass.states.async_set("zone.home", "0")
    hass.states.async_set("switch.xmas", STATE_OFF)
    _set_zone(
        hass,
        "select.living_scene",
        "light.living",
        "living",
        light_state=STATE_OFF,
        keys=("natural_light",),
    )
    await _setup_automation_blueprint(
        hass,
        "coming_home.yaml",
        {"zones": ["select.living_scene"], "scene": "natural_light", "switches": "switch.xmas"},
        automation_id="err_sw_coming",
    )
    hass.states.async_set("zone.home", "1")
    await _settle()
    assert len(switch_attempts) == 1
    assert len(activate_calls) == 1
    assert [e.data["phase"] for e in events] == ["started"]


async def _switch_err_leaving_home(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    switch_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
    light_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    freezer.move_to(datetime(2026, 12, 15, 10, 0, 0, tzinfo=UTC))
    hass.states.async_set("zone.home", "1")
    hass.states.async_set("light.hall", STATE_ON)
    hass.states.async_set("switch.xmas", STATE_ON)
    await _setup_automation_blueprint(
        hass,
        "leaving_home.yaml",
        {
            "turn_off_lights": ["light.hall"],
            "switches": "switch.xmas",
            "leaving_delay_minutes": 1,
        },
        automation_id="err_sw_leaving",
    )
    hass.states.async_set("zone.home", "0")
    await _advance(hass, freezer, timedelta(minutes=1))
    assert len(light_off_calls) == 1
    assert len(switch_attempts) == 1
    assert [e.data["phase"] for e in events] == ["started"]


async def _switch_err_bedtime(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    switch_attempts: list[ServiceCall],
    events: list[Event],
) -> None:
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


_SWITCH_ERR_CASES = {
    "evening_lights": _switch_err_evening,
    "coming_home": _switch_err_coming_home,
    "leaving_home": _switch_err_leaving_home,
    "bedtime": _switch_err_bedtime,
}


@pytest.mark.parametrize(
    "routine",
    ["evening_lights", "coming_home", "leaving_home", "bedtime"],
)
async def test_switch_error_does_not_abort_routine(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, routine: str
) -> None:
    """A failing switch.turn_on / switch.turn_off call never aborts lights or routine events."""
    await hass.config.async_set_time_zone("UTC")
    switch_attempts: list[ServiceCall] = []

    async def _failing_switch(call: ServiceCall) -> None:
        switch_attempts.append(call)
        raise HomeAssistantError("offline smart plug")

    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_ON, _failing_switch)
    hass.services.async_register(SWITCH_DOMAIN, SERVICE_TURN_OFF, _failing_switch)
    events = _capture_routine_events(hass)
    await _SWITCH_ERR_CASES[routine](hass, freezer, switch_attempts, events)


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
        await hass.services.async_call(
            AUTOMATION_DOMAIN,
            "trigger",
            {ATTR_ENTITY_ID: "automation.real_syslog_warn", "skip_condition": False},
            blocking=True,
        )
        await hass.async_block_till_done()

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


async def test_wake_up_after_wake_keep_without_natural_light_does_not_warn(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Wake up with after_wake='keep' does not warn when natural_light is absent."""
    await hass.config.async_set_time_zone("UTC")
    log_calls = async_mock_service(hass, "system_log", "write")
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE)
    triggered = async_capture_events(hass, EVENT_AUTOMATION_TRIGGERED)

    freezer.move_to(datetime(2026, 12, 14, 6, 29, 0, tzinfo=UTC))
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
            "wake_time": "07:00:00",
            "weekdays": ["mon"],
            "zones": ["select.bedroom_scene"],
            "after_wake": "keep",
            "fade_minutes": 30,
        },
        automation_id="wake_keep_no_nl",
    )
    await _advance(hass, freezer, timedelta(minutes=1))

    assert len(triggered) == 1
    assert len(activate_calls) == 1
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
