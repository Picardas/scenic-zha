"""Tests for Home Assistant automation blueprints shipped with ZHA Scenes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_TRANSITION,
    DOMAIN as LIGHT_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.components.select import (
    ATTR_OPTION,
    DOMAIN as SELECT_DOMAIN,
    SERVICE_SELECT_OPTION,
)
from homeassistant.components.zha.helpers import get_zha_data
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import yaml as yaml_util
from pytest_homeassistant.common import MockConfigEntry, async_mock_service
from zhaquirks.philips import PhilipsRwlRemoteCluster

from custom_components.zha_scenes.const import DOMAIN

BLUEPRINTS_DIR = Path(__file__).resolve().parents[1] / "blueprints" / "automation" / DOMAIN
DIMMER_BLUEPRINT = BLUEPRINTS_DIR / "hue_dimmer.yaml"
DIMMER_IEEE = "00:17:88:01:00:aa:bb:cc"
SELECT_ENTITY = "select.living_room_light_scene"
LIGHT_ENTITY = "light.living_room"
OPTIONS = ["Natural light", "Nature's colours", "Cool bright", "Prism"]


async def _setup_dimmer_automation(
    hass: HomeAssistant,
    extra_inputs: dict[str, Any] | None = None,
) -> dict[str, list[ServiceCall]]:
    """Validate and set up the Hue Dimmer blueprint automation with mocked ZHA triggers."""
    raw = yaml_util.load_yaml(str(DIMMER_BLUEPRINT))
    assert isinstance(raw, dict)
    blueprint = Blueprint(
        raw,
        path=f"{DOMAIN}/hue_dimmer.yaml",
        expected_domain=AUTOMATION_DOMAIN,
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )

    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    dimmer_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", DIMMER_IEEE)},
        manufacturer="Philips",
        model="RWL021",
        name="Living Room Dimmer",
    )
    get_zha_data(hass).device_trigger_cache[dimmer_device.id] = (
        DIMMER_IEEE,
        PhilipsRwlRemoteCluster.generate_device_automation_triggers(),
    )

    inputs = BlueprintInputs(
        blueprint,
        {
            "id": "hue_dimmer_test",
            "alias": "Living Room Dimmer",
            "use_blueprint": {
                "path": f"{DOMAIN}/hue_dimmer.yaml",
                "input": {
                    "dimmer": dimmer_device.id,
                    "scene_select": SELECT_ENTITY,
                    "target_light": LIGHT_ENTITY,
                    **(extra_inputs or {}),
                },
            },
        },
    )
    inputs.validate()
    resolved = inputs.async_substitute()
    assert await async_setup_component(hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: [resolved]})
    await hass.async_block_till_done()

    return {
        "select": async_mock_service(hass, SELECT_DOMAIN, SERVICE_SELECT_OPTION),
        "on": async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON),
        "off": async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF),
    }


async def _fire(hass: HomeAssistant, command: str) -> None:
    """Fire a synthetic ZHA dimmer event and wait for queued automation actions."""
    hass.bus.async_fire("zha_event", {"device_ieee": DIMMER_IEEE, "command": command})
    await hass.async_block_till_done()


async def test_hue_dimmer_blueprint_cycles_and_resets_after_off(hass: HomeAssistant) -> None:
    """On cycles zone scenes (including apostrophes), double-press skips ahead, hold resets."""
    calls = await _setup_dimmer_automation(hass)
    hass.states.async_set(LIGHT_ENTITY, STATE_OFF)
    hass.states.async_set(SELECT_ENTITY, "Prism", {"options": OPTIONS})

    # Off + On -> starts at option 0 rather than advancing from old Prism state.
    await _fire(hass, "on_short_release")
    assert len(calls["select"]) == 1
    assert calls["select"][-1].data == {
        ATTR_ENTITY_ID: [SELECT_ENTITY],
        ATTR_OPTION: "Natural light",
    }

    # Light is now on Natural light; pressing On steps through scenes and wraps to 0.
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(SELECT_ENTITY, "Natural light", {"options": OPTIONS})
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Nature's colours"

    hass.states.async_set(SELECT_ENTITY, "Nature's colours", {"options": OPTIONS})
    await _fire(hass, "on_double_press")
    assert calls["select"][-1].data[ATTR_OPTION] == "Prism"

    hass.states.async_set(SELECT_ENTITY, "Prism", {"options": OPTIONS})
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"

    # Long release jumps straight back to first scene even when already mid-cycle.
    hass.states.async_set(SELECT_ENTITY, "Cool bright", {"options": OPTIONS})
    await _fire(hass, "on_long_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"

    # Off calls light.turn_off and next On restarts from index 0.
    await _fire(hass, "off_short_release")
    assert len(calls["off"]) == 1
    assert calls["off"][-1].data == {ATTR_ENTITY_ID: [LIGHT_ENTITY]}
    hass.states.async_set(LIGHT_ENTITY, STATE_OFF)
    hass.states.async_set(SELECT_ENTITY, "Cool bright", {"options": OPTIONS})
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"


async def test_hue_dimmer_blueprint_dimming_and_disabled_off_dim(hass: HomeAssistant) -> None:
    """Up/Down adjust brightness down to min_brightness while on, and honour handle_off_and_dim."""
    calls = await _setup_dimmer_automation(
        hass,
        {"dim_step_pct": 10, "min_brightness": 2, "transition": 0.25},
    )
    hass.states.async_set(SELECT_ENTITY, "Natural light", {"options": OPTIONS})

    # Off light is not dimmed on Up or Down.
    hass.states.async_set(LIGHT_ENTITY, STATE_OFF)
    await _fire(hass, "up_short_release")
    await _fire(hass, "down_short_release")
    assert calls["on"] == []

    # Dim down from 100 steps by round(0.1 * 255) = 26 -> 74.
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 100})
    await _fire(hass, "down_short_release")
    assert calls["on"][-1].data == {
        ATTR_ENTITY_ID: [LIGHT_ENTITY],
        ATTR_BRIGHTNESS: 74,
        ATTR_TRANSITION: 0.25,
    }

    # Dim down near floor clamps cleanly to min_brightness=2.
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 15})
    await _fire(hass, "down_short_release")
    assert calls["on"][-1].data[ATTR_BRIGHTNESS] == 2

    # Double-press Up from 220 clamps at 255.
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 220})
    await _fire(hass, "up_double_press")
    assert calls["on"][-1].data[ATTR_BRIGHTNESS] == 255


async def test_hue_dimmer_blueprint_subset_and_skip_off_dim(hass: HomeAssistant) -> None:
    """scene_subset filters/orders the cycle and handle_off_and_dim=false ignores Off/Up/Down."""
    calls = await _setup_dimmer_automation(
        hass,
        {
            "scene_subset": "Prism\nNonexistent Scene, Natural light",
            "handle_off_and_dim": False,
        },
    )
    hass.states.async_set(SELECT_ENTITY, "Natural light", {"options": OPTIONS})
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 120})

    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Prism"

    hass.states.async_set(SELECT_ENTITY, "Prism", {"options": OPTIONS})
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"

    await _fire(hass, "off_short_release")
    await _fire(hass, "up_short_release")
    await _fire(hass, "down_hold")
    assert calls["off"] == []
    assert calls["on"] == []


async def test_hue_dimmer_blueprint_subset_fallback_when_unmatched(hass: HomeAssistant) -> None:
    """When scene_subset has no matching options, cycling falls back to all zone options."""
    calls = await _setup_dimmer_automation(hass, {"scene_subset": "Missing Scene"})
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 120})
    hass.states.async_set(SELECT_ENTITY, "Natural light", {"options": OPTIONS})

    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Nature's colours"
