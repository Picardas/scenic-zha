"""Tests for Home Assistant automation blueprints shipped with ZHA Scenes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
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
    """On cycles zone scenes (using light_entity_id attribute), hold jumps back to scene 1."""
    calls = await _setup_dimmer_automation(hass)
    hass.states.async_set(LIGHT_ENTITY, STATE_OFF)
    hass.states.async_set(
        SELECT_ENTITY,
        "Prism",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )

    # Off + On -> starts at option 0 using light_entity_id rather than advancing from old state.
    await _fire(hass, "on_short_release")
    assert len(calls["select"]) == 1
    assert calls["select"][-1].data == {
        ATTR_ENTITY_ID: [SELECT_ENTITY],
        ATTR_OPTION: "Natural light",
    }

    # Light is now on Natural light; pressing On steps through scenes and wraps to 0.
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(
        SELECT_ENTITY,
        "Natural light",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Nature's colours"

    hass.states.async_set(
        SELECT_ENTITY,
        "Nature's colours",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )
    await _fire(hass, "on_double_press")
    assert calls["select"][-1].data[ATTR_OPTION] == "Prism"

    hass.states.async_set(
        SELECT_ENTITY,
        "Prism",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"

    # Long release jumps straight back to first scene even when already mid-cycle.
    hass.states.async_set(
        SELECT_ENTITY,
        "Cool bright",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )
    await _fire(hass, "on_long_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"

    # Light switched off externally -> next On restarts from index 0.
    hass.states.async_set(LIGHT_ENTITY, STATE_OFF)
    hass.states.async_set(
        SELECT_ENTITY,
        "Cool bright",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"


async def test_hue_dimmer_blueprint_ignores_off_and_dim_buttons(hass: HomeAssistant) -> None:
    """Off and Up/Down presses do not trigger HA light calls (left for ZHA hardware binding)."""
    calls = await _setup_dimmer_automation(hass)
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 120})
    hass.states.async_set(
        SELECT_ENTITY,
        "Natural light",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )

    for cmd in (
        "off_short_release",
        "off_double_press",
        "off_long_release",
        "up_short_release",
        "up_double_press",
        "down_short_release",
        "down_hold",
    ):
        await _fire(hass, cmd)

    assert calls["select"] == []
    assert calls["on"] == []
    assert calls["off"] == []


async def test_hue_dimmer_blueprint_subset_filtering(hass: HomeAssistant) -> None:
    """Advanced scene_subset filters and orders the cycle."""
    calls = await _setup_dimmer_automation(
        hass,
        {"scene_subset": "Prism\nNonexistent Scene, Natural light"},
    )
    hass.states.async_set(LIGHT_ENTITY, STATE_ON, {ATTR_BRIGHTNESS: 120})
    hass.states.async_set(
        SELECT_ENTITY,
        "Natural light",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )

    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Prism"

    hass.states.async_set(
        SELECT_ENTITY,
        "Prism",
        {"options": OPTIONS, "light_entity_id": LIGHT_ENTITY},
    )
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"


async def test_hue_dimmer_blueprint_subset_fallback_and_missing_light_attr(
    hass: HomeAssistant,
) -> None:
    """Unmatched scene_subset falls back to all options, and missing light_entity_id cycles."""
    calls = await _setup_dimmer_automation(hass, {"scene_subset": "Missing Scene"})
    hass.states.async_set(SELECT_ENTITY, "unknown", {"options": OPTIONS})

    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Natural light"

    hass.states.async_set(SELECT_ENTITY, "Natural light", {"options": OPTIONS})
    await _fire(hass, "on_short_release")
    assert calls["select"][-1].data[ATTR_OPTION] == "Nature's colours"
