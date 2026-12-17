"""Tests for the `event.zha_scenes_routine` entity."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.automation.helpers import async_get_blueprints
from homeassistant.components.blueprint.models import Blueprint
from homeassistant.components.event import ATTR_EVENT_TYPE, ATTR_EVENT_TYPES
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util, yaml as yaml_util
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.zha_scenes.const import DOMAIN, EVENT_ROUTINE
from custom_components.zha_scenes.event import ROUTINE_EVENT_TYPES, resolve_routine_event_type

ENTITY_ID = "event.zha_scenes_routine"
ROOT = Path(__file__).resolve().parents[1]
AUTO_BP_DIR = ROOT / "blueprints" / "automation" / DOMAIN


@pytest.fixture(autouse=True)
async def _cleanup_automations(hass: HomeAssistant) -> AsyncIterator[None]:
    """Turn off any test automations before teardown."""
    yield
    if AUTOMATION_DOMAIN in hass.config.components:
        await hass.services.async_call(
            AUTOMATION_DOMAIN, "turn_off", {ATTR_ENTITY_ID: "all"}, blocking=True
        )


async def _setup_blueprint_automations(
    hass: HomeAssistant, specs: list[tuple[str, str, str, str, dict[str, Any]]]
) -> None:
    """Load one or more real blueprint-based automations into HA."""
    blueprints = async_get_blueprints(hass)
    configs: list[dict[str, Any]] = []
    for filename, bp_ref, automation_id, alias, inputs_data in specs:
        raw = yaml_util.load_yaml(str(AUTO_BP_DIR / filename))
        assert isinstance(raw, dict)
        blueprints._blueprints[bp_ref] = Blueprint(
            raw,
            path=bp_ref,
            expected_domain=AUTOMATION_DOMAIN,
            schema=AUTOMATION_BLUEPRINT_SCHEMA,
        )
        configs.append(
            {
                "id": automation_id,
                "alias": alias,
                "use_blueprint": {"path": bp_ref, "input": inputs_data},
            }
        )
    assert await async_setup_component(hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: configs})
    await hass.async_block_till_done()


async def test_routine_event_entity_and_service_device(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Entity registers as `event.zha_scenes_routine` under the ZHA Scenes service device."""
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "unknown"
    assert state.attributes[ATTR_EVENT_TYPES] == list(ROUTINE_EVENT_TYPES)
    assert state.attributes[ATTR_EVENT_TYPE] is None

    ent_entry = entity_registry.async_get(ENTITY_ID)
    assert ent_entry is not None
    assert ent_entry.unique_id == f"{DOMAIN}_routine"
    assert ent_entry.device_id is not None

    device = device_registry.async_get(ent_entry.device_id)
    assert device is not None
    assert device.entry_type is DeviceEntryType.SERVICE
    assert device.identifiers == {(DOMAIN, "service")}
    assert device.name == "ZHA Scenes"


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"routine": "evening", "phase": "started", "reason": "sunset"}, "at_sunset"),
        ({"routine": "evening", "phase": "started", "reason": "manual"}, "at_sunset"),
        ({"routine": "evening", "phase": "started", "reason": "arrival"}, "coming_home"),
        ({"routine": "leaving", "phase": "started", "reason": "everyone_left"}, "leaving_home"),
        ({"routine": "goodnight", "phase": "started"}, "goodnight_started"),
        ({"routine": "goodnight", "phase": "lights_off"}, "goodnight_lights_off"),
        ({"routine": "goodnight", "phase": "finished"}, "goodnight_finished"),
        ({"routine": "wake_up", "phase": "started"}, "wake_up_started"),
        ({"routine": "wake_up", "phase": "finished"}, "wake_up_finished"),
        ({"routine": "wake_up", "phase": "cancelled"}, "wake_up_cancelled"),
        ({"routine": "away", "phase": "started"}, "away_started"),
        ({"routine": "away", "phase": "lights_off"}, "away_lights_off"),
        ({"routine": "away", "phase": "finished"}, "away_finished"),
    ],
)
async def test_all_twelve_routine_event_types(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    payload: dict[str, Any],
    expected: str,
) -> None:
    """Every valid `(routine, phase)` bus event maps to the expected event_type."""
    hass.bus.async_fire(EVENT_ROUTINE, payload)
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state not in ("unknown", "unavailable")
    assert state.attributes[ATTR_EVENT_TYPE] == expected
    assert state.attributes["routine"] == payload["routine"]
    assert state.attributes["phase"] == payload["phase"]


async def test_evening_manual_disambiguation_via_blueprint_in_automation(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Manual `coming_home.yaml` runs resolve to `coming_home`; sunset/others stay `at_sunset`."""
    await _setup_blueprint_automations(
        hass,
        [
            ("coming_home.yaml", f"{DOMAIN}/coming_home.yaml", "coming_local", "Coming Local", {}),
            (
                "coming_home.yaml",
                "Picardas/coming_home.yaml",
                "coming_github",
                "Coming GitHub",
                {},
            ),
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "sunset_local",
                "Sunset Local",
                {},
            ),
        ],
    )

    assert (
        resolve_routine_event_type(
            hass,
            {
                "routine": "evening",
                "phase": "started",
                "reason": "manual",
                "source": "automation.coming_local",
            },
        )
        == "coming_home"
    )
    assert (
        resolve_routine_event_type(
            hass,
            {
                "routine": "evening",
                "phase": "started",
                "reason": "manual",
                "source": "automation.coming_github",
            },
        )
        == "coming_home"
    )
    # Explicit sunset reason stays at_sunset even if source is coming_home.yaml.
    assert (
        resolve_routine_event_type(
            hass,
            {
                "routine": "evening",
                "phase": "started",
                "reason": "sunset",
                "source": "automation.coming_local",
            },
        )
        == "at_sunset"
    )
    assert (
        resolve_routine_event_type(
            hass,
            {
                "routine": "evening",
                "phase": "started",
                "reason": "manual",
                "source": "automation.sunset_local",
            },
        )
        == "at_sunset"
    )

    # Also verify live through the event entity.
    hass.bus.async_fire(
        EVENT_ROUTINE,
        {
            "routine": "evening",
            "phase": "started",
            "reason": "manual",
            "source": "automation.coming_github",
            "zones": ["select.zone_group_scene"],
        },
    )
    await hass.async_block_till_done()
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.attributes[ATTR_EVENT_TYPE] == "coming_home"
    assert state.attributes["source"] == "automation.coming_github"


async def test_attribute_sanitization_and_malformed_events_ignored(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Attributes are sanitized and unknown or malformed bus events are safely ignored."""
    # Malformed / unknown events before any valid event leave entity unknown.
    for bad_payload in (
        {},
        {"routine": 123, "phase": "started"},
        {"routine": "evening", "phase": None},
        {"routine": "unknown_routine", "phase": "started"},
        {"routine": "evening", "phase": "finished"},
        {"routine": "leaving", "phase": "finished"},
        {"routine": "goodnight", "phase": "cancelled"},
        {"routine": "wake_up", "phase": "lights_off"},
        {"routine": "away", "phase": "cancelled"},
    ):
        hass.bus.async_fire(EVENT_ROUTINE, bad_payload)
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "unknown"
    assert state.attributes[ATTR_EVENT_TYPE] is None

    # Valid event with dirty optional fields: empty/non-str dropped, zones filtered, extras dropped.
    hass.bus.async_fire(
        EVENT_ROUTINE,
        {
            "routine": "wake_up",
            "phase": "started",
            "reason": "",
            "source": 42,
            "zones": ["select.bedroom_scene", 99, None, "select.office_scene"],
            "extra_secret": "should_not_appear",
        },
    )
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.attributes[ATTR_EVENT_TYPE] == "wake_up_started"
    assert state.attributes["routine"] == "wake_up"
    assert state.attributes["phase"] == "started"
    assert "reason" not in state.attributes
    assert "source" not in state.attributes
    assert state.attributes["zones"] == ["select.bedroom_scene", "select.office_scene"]
    assert "extra_secret" not in state.attributes

    # Non-list zones omitted; empty list preserved; valid reason/source kept.
    hass.bus.async_fire(
        EVENT_ROUTINE,
        {
            "routine": "leaving",
            "phase": "started",
            "reason": "everyone_left",
            "source": "automation.leaving_home",
            "zones": "not_a_list",
        },
    )
    await hass.async_block_till_done()

    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.attributes[ATTR_EVENT_TYPE] == "leaving_home"
    assert state.attributes["reason"] == "everyone_left"
    assert state.attributes["source"] == "automation.leaving_home"
    assert "zones" not in state.attributes

    # Subsequent unknown event must not overwrite last valid state.
    previous_state = state.state
    hass.bus.async_fire(EVENT_ROUTINE, {"routine": "bogus", "phase": "started"})
    await hass.async_block_till_done()
    after = hass.states.get(ENTITY_ID)
    assert after is not None
    assert after.state == previous_state
    assert after.attributes[ATTR_EVENT_TYPE] == "leaving_home"


async def test_back_to_back_events_monotonic_timestamps(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Two events fired at the exact same instant produce strictly increasing timestamps."""
    freezer.move_to(datetime(2026, 12, 17, 22, 0, 0, tzinfo=UTC))

    hass.bus.async_fire(EVENT_ROUTINE, {"routine": "goodnight", "phase": "started"})
    await hass.async_block_till_done()
    first = hass.states.get(ENTITY_ID)
    assert first is not None

    hass.bus.async_fire(EVENT_ROUTINE, {"routine": "goodnight", "phase": "lights_off"})
    await hass.async_block_till_done()
    second = hass.states.get(ENTITY_ID)
    assert second is not None

    ts1 = dt_util.parse_datetime(first.state)
    ts2 = dt_util.parse_datetime(second.state)
    assert ts1 is not None
    assert ts2 is not None
    assert ts2 > ts1
    assert second.attributes[ATTR_EVENT_TYPE] == "goodnight_lights_off"


async def test_restore_across_reload_and_clean_unload(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Last routine event restores across config entry reload and unsubscribes on unload."""
    hass.bus.async_fire(
        EVENT_ROUTINE,
        {
            "routine": "away",
            "phase": "started",
            "reason": "away_delay",
            "source": "automation.mimic_presence",
            "zones": ["select.zone_group_scene"],
        },
    )
    await hass.async_block_till_done()

    before = hass.states.get(ENTITY_ID)
    assert before is not None
    assert before.attributes[ATTR_EVENT_TYPE] == "away_started"

    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()

    restored = hass.states.get(ENTITY_ID)
    assert restored is not None
    assert restored.state == before.state
    assert restored.attributes[ATTR_EVENT_TYPE] == "away_started"
    assert restored.attributes["routine"] == "away"
    assert restored.attributes["phase"] == "started"
    assert restored.attributes["reason"] == "away_delay"
    assert restored.attributes["source"] == "automation.mimic_presence"
    assert restored.attributes["zones"] == ["select.zone_group_scene"]

    # Unload detaches the bus listener cleanly.
    assert hass.bus.async_listeners().get(EVENT_ROUTINE, 0) == 1
    assert await hass.config_entries.async_unload(loaded.entry_id)
    await hass.async_block_till_done()
    assert hass.bus.async_listeners().get(EVENT_ROUTINE, 0) == 0
    hass.bus.async_fire(EVENT_ROUTINE, {"routine": "leaving", "phase": "started"})
    await hass.async_block_till_done()

    unloaded_state = hass.states.get(ENTITY_ID)
    assert unloaded_state is None or unloaded_state.state == "unavailable"
