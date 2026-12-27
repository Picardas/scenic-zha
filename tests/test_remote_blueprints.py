"""Tests for remote-control automation blueprints (Tap Dial & Hue Dimmer)."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
import shutil
from typing import Any
from unittest.mock import patch

from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.automation.config import (
    AUTOMATION_BLUEPRINT_SCHEMA,
    async_validate_config_item,
)
from homeassistant.components.blueprint.models import Blueprint
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    DOMAIN as LIGHT_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.components.zha.helpers import get_zha_data
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import yaml as yaml_util
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service
from zhaquirks.philips import PhilipsRwlRemoteCluster
from zhaquirks.philips.rdm002 import PhilipsRDM002

from custom_components.scenic_zha.const import (
    ATTR_SCENE,
    ATTR_SCENE_KEY,
    DOMAIN,
    SERVICE_ACTIVATE_SCENE,
)
from custom_components.scenic_zha.select import ATTR_ACTIVE_SCENE

from .common import AUTO_BP_DIR, SELECT, setup_blueprint_automations

pytestmark = pytest.mark.usefixtures("cleanup_automations")

# ---------------------------------------------------------------------------
# 1. Tap Dial blueprint (tap_dial.yaml)
# ---------------------------------------------------------------------------

TAP_DIAL_PATH = f"{DOMAIN}/tap_dial.yaml"
TAP_DIAL_IEEE = "00:17:88:01:0b:00:00:01"
# the triggers ZHA offers for the Tap Dial
TAP_DIAL_TRIGGERS = PhilipsRDM002.device_automation_triggers
TAP_DIAL_SCENES = {f"button_{n}": f"scene.zone_group_palette_{n}" for n in (1, 2, 3, 4)}


@pytest.fixture
def tap_dial(hass: HomeAssistant, device_registry: dr.DeviceRegistry) -> Generator[str]:
    """Copy tap_dial.yaml, register a Tap Dial paired to ZHA, and return its device id."""
    target = Path(hass.config.path("blueprints", "automation", TAP_DIAL_PATH))
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(AUTO_BP_DIR / "tap_dial.yaml", target)
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha", state=ConfigEntryState.LOADED)
    zha_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", TAP_DIAL_IEEE)},
        model="RDM002",
    )
    with patch(
        "homeassistant.components.zha.device_trigger._get_device_trigger_data",
        return_value=(TAP_DIAL_IEEE, TAP_DIAL_TRIGGERS),
    ):
        yield device.id


def _tap_dial_automation(device_id: str, transition: float | None = None) -> dict[str, Any]:
    """Return an automation from the blueprint; button 2 keeps the palette's brightness."""
    inputs: dict[str, Any] = {
        "tap_dial": device_id,
        "button_1_scene": TAP_DIAL_SCENES["button_1"],
        "button_1_brightness": 120,
        "button_2_scene": TAP_DIAL_SCENES["button_2"],
        "button_3_scene": TAP_DIAL_SCENES["button_3"],
        "button_3_brightness": 255,
        "button_4_scene": TAP_DIAL_SCENES["button_4"],
        "button_4_brightness": 64,
    }
    if transition is not None:
        inputs["transition"] = transition
    return {"use_blueprint": {"path": TAP_DIAL_PATH, "input": inputs}}


async def test_automation_config_is_valid(hass: HomeAssistant, tap_dial: str) -> None:
    config = await async_validate_config_item(hass, "tap_dial", _tap_dial_automation(tap_dial))

    assert config is not None
    short, double, triple = (
        "remote_button_short_press",
        "remote_button_double_press",
        "remote_button_triple_press",
    )
    assert [(trigger["type"], trigger["subtype"]) for trigger in config["triggers"]] == [
        (press, f"button_{n}") for n in (1, 2, 3, 4) for press in (short, double, triple)
    ]


@pytest.mark.parametrize(
    ("transition", "button", "call"),
    [
        (
            None,
            "button_1",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_1"]], "brightness": 120}),
        ),
        (None, "button_2", ("activate", {"entity_id": [TAP_DIAL_SCENES["button_2"]]})),
        (
            1.5,
            "button_3",
            (
                "activate",
                {"entity_id": [TAP_DIAL_SCENES["button_3"]], "brightness": 255, "transition": 1.5},
            ),
        ),
        (
            1.5,
            "button_2",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_2"]], "transition": 1.5}),
        ),
        (
            None,
            "button_4",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_4"]], "brightness": 64}),
        ),
    ],
)
async def test_button_press(
    hass: HomeAssistant,
    tap_dial: str,
    transition: float | None,
    button: str,
    call: tuple[str, dict[str, Any]],
) -> None:
    activate = async_mock_service(hass, "scenic_zha", "activate")
    assert await async_setup_component(
        hass, "automation", {"automation": _tap_dial_automation(tap_dial, transition)}
    )

    hass.bus.async_fire(
        "zha_event",
        {"device_ieee": TAP_DIAL_IEEE, **TAP_DIAL_TRIGGERS[("remote_button_short_press", button)]},
    )
    await hass.async_block_till_done()

    assert [(c.service, c.data) for c in activate] == [call]


@pytest.mark.parametrize(
    ("press", "button", "calls"),
    [
        (
            "remote_button_double_press",
            "button_1",
            [("activate", {"entity_id": [TAP_DIAL_SCENES["button_1"]], "brightness": 120})],
        ),
        (
            "remote_button_double_press",
            "button_4",
            [("activate", {"entity_id": [TAP_DIAL_SCENES["button_4"]], "brightness": 64})],
        ),
        (
            "remote_button_triple_press",
            "button_2",
            [("activate", {"entity_id": [TAP_DIAL_SCENES["button_2"]]})],
        ),
    ],
)
async def test_quick_taps(
    hass: HomeAssistant,
    tap_dial: str,
    press: str,
    button: str,
    calls: list[tuple[str, dict[str, Any]]],
) -> None:
    """Quick taps arrive as one multi-press event that starts the button's palette once."""
    activate = async_mock_service(hass, "scenic_zha", "activate")
    assert await async_setup_component(
        hass, "automation", {"automation": _tap_dial_automation(tap_dial)}
    )

    hass.bus.async_fire(
        "zha_event", {"device_ieee": TAP_DIAL_IEEE, **TAP_DIAL_TRIGGERS[(press, button)]}
    )
    await hass.async_block_till_done()

    assert [(c.service, c.data) for c in activate] == calls


async def test_tap_dial_empty_button_and_blank_transition(
    hass: HomeAssistant, tap_dial: str
) -> None:
    """Tap Dial allows omitted button scenes and ignores blank transition strings."""
    activate = async_mock_service(hass, "scenic_zha", "activate")
    config = {
        "use_blueprint": {
            "path": TAP_DIAL_PATH,
            "input": {
                "tap_dial": tap_dial,
                "button_1_scene": TAP_DIAL_SCENES["button_1"],
                "transition": "",
            },
        }
    }
    assert await async_setup_component(hass, "automation", {"automation": config})

    hass.bus.async_fire(
        "zha_event",
        {
            "device_ieee": TAP_DIAL_IEEE,
            **TAP_DIAL_TRIGGERS[("remote_button_short_press", "button_2")],
        },
    )
    await hass.async_block_till_done()
    assert activate == []

    hass.bus.async_fire(
        "zha_event",
        {
            "device_ieee": TAP_DIAL_IEEE,
            **TAP_DIAL_TRIGGERS[("remote_button_short_press", "button_1")],
        },
    )
    await hass.async_block_till_done()
    assert [(c.service, c.data) for c in activate] == [
        ("activate", {"entity_id": [TAP_DIAL_SCENES["button_1"]]})
    ]


@pytest.mark.parametrize(
    ("transition", "expected_off"),
    [
        (None, {"entity_id": ["light.bedroom_ceiling"]}),
        (1.5, {"entity_id": ["light.bedroom_ceiling"], "transition": 1.5}),
    ],
)
async def test_tap_dial_turn_off_only(
    hass: HomeAssistant,
    tap_dial: str,
    transition: float | None,
    expected_off: dict[str, Any],
) -> None:
    """A turn-off-only button calls light.turn_off (with optional transition) and no scene."""
    activate = async_mock_service(hass, "scenic_zha", "activate")
    light_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    inputs: dict[str, Any] = {
        "tap_dial": tap_dial,
        "button_1_turn_off": ["light.bedroom_ceiling"],
    }
    if transition is not None:
        inputs["transition"] = transition
    assert await async_setup_component(
        hass,
        "automation",
        {"automation": {"use_blueprint": {"path": TAP_DIAL_PATH, "input": inputs}}},
    )

    hass.bus.async_fire(
        "zha_event",
        {
            "device_ieee": TAP_DIAL_IEEE,
            **TAP_DIAL_TRIGGERS[("remote_button_short_press", "button_1")],
        },
    )
    await hass.async_block_till_done()

    assert activate == []
    assert [c.data for c in light_off] == [expected_off]


async def test_tap_dial_turn_off_mixed_lights_and_switches(
    hass: HomeAssistant, tap_dial: str
) -> None:
    """Mixed turn-off targets split cleanly into light.turn_off and switch.turn_off."""
    activate = async_mock_service(hass, "scenic_zha", "activate")
    light_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off = async_mock_service(hass, "switch", SERVICE_TURN_OFF)
    config = {
        "use_blueprint": {
            "path": TAP_DIAL_PATH,
            "input": {
                "tap_dial": tap_dial,
                "button_2_turn_off": [
                    "light.kitchen",
                    "light.bedroom_ceiling",
                    "switch.hall_plug",
                ],
                "transition": 2.0,
            },
        }
    }
    assert await async_setup_component(hass, "automation", {"automation": config})

    hass.bus.async_fire(
        "zha_event",
        {
            "device_ieee": TAP_DIAL_IEEE,
            **TAP_DIAL_TRIGGERS[("remote_button_short_press", "button_2")],
        },
    )
    await hass.async_block_till_done()

    assert activate == []
    assert [c.data for c in light_off] == [
        {"entity_id": ["light.kitchen", "light.bedroom_ceiling"], "transition": 2.0}
    ]
    assert [c.data for c in switch_off] == [{"entity_id": ["switch.hall_plug"]}]


async def test_tap_dial_scene_and_turn_off_same_button(hass: HomeAssistant, tap_dial: str) -> None:
    """A button with both a scene and turn-off targets runs both actions."""
    activate = async_mock_service(hass, "scenic_zha", "activate")
    light_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off = async_mock_service(hass, "switch", SERVICE_TURN_OFF)
    config = {
        "use_blueprint": {
            "path": TAP_DIAL_PATH,
            "input": {
                "tap_dial": tap_dial,
                "button_3_scene": TAP_DIAL_SCENES["button_3"],
                "button_3_brightness": 100,
                "button_3_turn_off": ["light.bedroom_ceiling", "switch.hall_plug"],
            },
        }
    }
    assert await async_setup_component(hass, "automation", {"automation": config})

    hass.bus.async_fire(
        "zha_event",
        {
            "device_ieee": TAP_DIAL_IEEE,
            **TAP_DIAL_TRIGGERS[("remote_button_short_press", "button_3")],
        },
    )
    await hass.async_block_till_done()

    assert [(c.service, c.data) for c in activate] == [
        ("activate", {"entity_id": [TAP_DIAL_SCENES["button_3"]], "brightness": 100})
    ]
    assert [c.data for c in light_off] == [{"entity_id": ["light.bedroom_ceiling"]}]
    assert [c.data for c in switch_off] == [{"entity_id": ["switch.hall_plug"]}]


# ---------------------------------------------------------------------------
# 2. Dimmer Switch blueprint (dimmer_switch.yaml)
# ---------------------------------------------------------------------------

DIMMER_IEEE = "00:17:88:01:00:aa:bb:cc"
DIMMER_SELECT = "select.living_room_light_scene"
DIMMER_LIGHT = "light.living_room"
DIMMER_OPTIONS = ["Natural light", "Nature's colours", "Cool bright", "Prism"]


async def _setup_dimmer_automation(
    hass: HomeAssistant,
    extra_inputs: dict[str, Any] | None = None,
    *,
    scene_select: str = DIMMER_SELECT,
    mock_activate: bool = True,
) -> dict[str, list[ServiceCall]]:
    """Validate and set up the Hue Dimmer blueprint automation with mocked ZHA triggers."""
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

    await setup_blueprint_automations(
        hass,
        [
            (
                "dimmer_switch.yaml",
                f"{DOMAIN}/dimmer_switch.yaml",
                "hue_dimmer_test",
                "Living Room Dimmer",
                {
                    "dimmer": dimmer_device.id,
                    "scene_select": scene_select,
                    **(extra_inputs or {}),
                },
            )
        ],
    )

    calls: dict[str, list[ServiceCall]] = {
        "on": async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON),
        "off": async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF),
    }
    if mock_activate:
        calls["activate_scene"] = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    return calls


async def _fire_dimmer(hass: HomeAssistant, command: str) -> None:
    """Fire a synthetic ZHA dimmer event and wait for queued automation actions."""
    hass.bus.async_fire("zha_event", {"device_ieee": DIMMER_IEEE, "command": command})
    await hass.async_block_till_done()


async def test_hue_dimmer_blueprint_cycles_and_resets_after_off(hass: HomeAssistant) -> None:
    """On cycles zone scenes (using light_entity_id attribute), hold jumps back to scene 1."""
    calls = await _setup_dimmer_automation(hass)
    hass.states.async_set(DIMMER_LIGHT, STATE_OFF)
    hass.states.async_set(
        DIMMER_SELECT,
        "Prism",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
    )

    # Off + On -> starts at option 0 using light_entity_id rather than advancing from old state.
    await _fire_dimmer(hass, "on_short_release")
    assert len(calls["activate_scene"]) == 1
    assert calls["activate_scene"][-1].data == {
        ATTR_ENTITY_ID: [DIMMER_SELECT],
        ATTR_SCENE: "Natural light",
    }

    # Light is now on Natural light; pressing On steps through scenes and wraps to 0.
    hass.states.async_set(DIMMER_LIGHT, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(
        DIMMER_SELECT,
        "Natural light",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
    )
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Nature's colours"

    hass.states.async_set(
        DIMMER_SELECT,
        "Nature's colours",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
    )
    await _fire_dimmer(hass, "on_double_press")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Prism"

    hass.states.async_set(
        DIMMER_SELECT,
        "Prism",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
    )
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"

    # Long release jumps straight back to first scene even when already mid-cycle.
    hass.states.async_set(
        DIMMER_SELECT,
        "Cool bright",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
    )
    await _fire_dimmer(hass, "on_long_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"

    # Light switched off externally -> next On restarts from index 0.
    hass.states.async_set(DIMMER_LIGHT, STATE_OFF)
    hass.states.async_set(
        DIMMER_SELECT,
        "Cool bright",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
    )
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"

    # Missing light_entity_id and unknown select state still start at index 0 and cycle.
    hass.states.async_set(DIMMER_SELECT, STATE_UNKNOWN, {"options": DIMMER_OPTIONS})
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"
    hass.states.async_set(DIMMER_SELECT, "Natural light", {"options": DIMMER_OPTIONS})
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Nature's colours"


async def test_hue_dimmer_blueprint_ignores_off_and_dim_buttons(hass: HomeAssistant) -> None:
    """Off and Up/Down presses do not trigger HA light calls (left for ZHA hardware binding)."""
    calls = await _setup_dimmer_automation(hass)
    hass.states.async_set(DIMMER_LIGHT, STATE_ON, {ATTR_BRIGHTNESS: 120})
    hass.states.async_set(
        DIMMER_SELECT,
        "Natural light",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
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
        await _fire_dimmer(hass, cmd)

    assert calls["activate_scene"] == []
    assert calls["on"] == []
    assert calls["off"] == []


async def test_hue_dimmer_blueprint_progressive_library_slots_schema_and_cycling(
    hass: HomeAssistant,
) -> None:
    """Blueprint exposes progressive library slots scene_1..scene_10 and cycles unoffered scenes."""
    raw = yaml_util.load_yaml(str(AUTO_BP_DIR / "dimmer_switch.yaml"))
    assert isinstance(raw, dict)
    Blueprint(
        raw,
        path=f"{DOMAIN}/dimmer_switch.yaml",
        expected_domain=AUTOMATION_DOMAIN,
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )
    bp_inputs = raw["blueprint"]["input"]
    assert "advanced" not in bp_inputs
    expected_selector = {
        "state": {
            "entity_id": "sensor.scenic_zha_scenes",
            "hide_states": ["unavailable", "unknown"],
        }
    }
    for n in range(1, 11):
        slot = bp_inputs[f"scene_{n}"]
        assert slot["default"] == ""
        assert slot["selector"] == expected_selector
        if n == 1:
            assert "visible" not in slot
        else:
            assert slot["visible"] == {"field": f"scene_{n - 1}", "operator": "exists"}

    calls = await _setup_dimmer_automation(
        hass,
        {
            "scene_1": "Savanna sunset",
            "scene_2": "Relax",
            "scene_3": "blossom",
            "scene_4": "RELAX",
        },
    )
    hass.states.async_set(DIMMER_LIGHT, STATE_ON, {ATTR_BRIGHTNESS: 120})

    # Unknown select state with active_scene + scene_key from an unoffered scene advances cleanly.
    hass.states.async_set(
        DIMMER_SELECT,
        STATE_UNKNOWN,
        {
            "options": DIMMER_OPTIONS,
            "light_entity_id": DIMMER_LIGHT,
            ATTR_ACTIVE_SCENE: "Savanna sunset",
            ATTR_SCENE_KEY: "savanna_sunset",
        },
    )
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Relax"

    hass.states.async_set(
        DIMMER_SELECT,
        STATE_UNKNOWN,
        {
            "options": DIMMER_OPTIONS,
            "light_entity_id": DIMMER_LIGHT,
            ATTR_ACTIVE_SCENE: "Relax",
            ATTR_SCENE_KEY: "relax",
        },
    )
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "blossom"

    # Case-insensitive duplicate scene_4="RELAX" is dropped so double press from Blossom -> Relax.
    hass.states.async_set(
        DIMMER_SELECT,
        STATE_UNKNOWN,
        {
            "options": DIMMER_OPTIONS,
            "light_entity_id": DIMMER_LIGHT,
            ATTR_ACTIVE_SCENE: "Blossom",
            ATTR_SCENE_KEY: "blossom",
        },
    )
    await _fire_dimmer(hass, "on_double_press")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Relax"

    # Long press jumps back to 1st slot.
    await _fire_dimmer(hass, "on_long_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Savanna sunset"


async def test_hue_dimmer_blueprint_stops_at_first_blank_slot(hass: HomeAssistant) -> None:
    """Clearing an intermediate slot hides trailing slots in the UI and stops the cycle there."""
    calls = await _setup_dimmer_automation(
        hass,
        {"scene_1": "Relax", "scene_2": "", "scene_3": "Energize"},
    )
    hass.states.async_set(DIMMER_LIGHT, STATE_ON, {ATTR_BRIGHTNESS: 120})
    hass.states.async_set(
        DIMMER_SELECT,
        "Relax",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT, ATTR_ACTIVE_SCENE: "Relax"},
    )

    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Relax"


async def test_hue_dimmer_blueprint_end_to_end_with_unoffered_library_scenes(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Real loaded zone cycles between offered and unoffered library scenes end-to-end."""
    calls = await _setup_dimmer_automation(
        hass,
        {"scene_1": "Relax", "scene_2": "Blossom"},
        scene_select=SELECT,
        mock_activate=False,
    )
    assert calls["on"] == []
    hass.states.async_set("light.zone_group", STATE_ON, {ATTR_BRIGHTNESS: 200})

    # First press starts Relax (offered on the room).
    await _fire_dimmer(hass, "on_short_release")
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "Relax"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Relax"
    assert state.attributes[ATTR_SCENE_KEY] == "relax"

    # Second press starts Blossom (unoffered on the room -> select state unknown, active_scene set).
    await _fire_dimmer(hass, "on_short_release")
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Blossom"
    assert state.attributes[ATTR_SCENE_KEY] == "blossom"

    # Third press reads active_scene="Blossom" and wraps cleanly back to Relax.
    await _fire_dimmer(hass, "on_short_release")
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "Relax"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Relax"
    assert state.attributes[ATTR_SCENE_KEY] == "relax"

    # Hold On from Blossom jumps back to Relax.
    await _fire_dimmer(hass, "on_short_release")
    assert hass.states.get(SELECT).attributes[ATTR_ACTIVE_SCENE] == "Blossom"
    await _fire_dimmer(hass, "on_long_release")
    state = hass.states.get(SELECT)
    assert state is not None
    assert state.state == "Relax"
    assert state.attributes[ATTR_ACTIVE_SCENE] == "Relax"


async def test_hue_dimmer_blueprint_skips_off_option_when_cycling(hass: HomeAssistant) -> None:
    """Cycling all room scenes skips the select entity's `off` option."""
    calls = await _setup_dimmer_automation(hass)
    options_with_off = [*DIMMER_OPTIONS, STATE_OFF]
    hass.states.async_set(DIMMER_LIGHT, STATE_OFF)
    hass.states.async_set(
        DIMMER_SELECT,
        STATE_OFF,
        {"options": options_with_off, "light_entity_id": DIMMER_LIGHT},
    )

    # Pressing On from `off` starts at index 0.
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == DIMMER_OPTIONS[0]

    # Wrapping from the last real scene jumps back to index 0, never selecting `off`.
    hass.states.async_set(DIMMER_LIGHT, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(
        DIMMER_SELECT,
        DIMMER_OPTIONS[-1],
        {"options": options_with_off, "light_entity_id": DIMMER_LIGHT},
    )
    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == DIMMER_OPTIONS[0]
    assert all(c.data[ATTR_SCENE] != STATE_OFF for c in calls["activate_scene"])


async def test_hue_dimmer_blueprint_cycle_button_turn_off(hass: HomeAssistant) -> None:
    """cycle_button=turn_off cycles on Off / Hue presses and ignores On presses."""
    calls = await _setup_dimmer_automation(hass, {"cycle_button": "turn_off"})
    hass.states.async_set(DIMMER_LIGHT, STATE_ON, {ATTR_BRIGHTNESS: 120})
    hass.states.async_set(
        DIMMER_SELECT,
        "Natural light",
        {"options": DIMMER_OPTIONS, "light_entity_id": DIMMER_LIGHT},
    )

    await _fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"] == []

    await _fire_dimmer(hass, "off_short_release")
    assert calls["activate_scene"][-1].data == {
        ATTR_ENTITY_ID: [DIMMER_SELECT],
        ATTR_SCENE: "Nature's colours",
    }

    await _fire_dimmer(hass, "off_long_release")
    assert calls["activate_scene"][-1].data == {
        ATTR_ENTITY_ID: [DIMMER_SELECT],
        ATTR_SCENE: "Natural light",
    }
