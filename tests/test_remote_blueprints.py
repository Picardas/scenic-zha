"""Tests for remote-control and switch automation blueprints."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.automation.config import async_validate_config_item
from homeassistant.components.homeassistant import SERVICE_UPDATE_ENTITY
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    DOMAIN as LIGHT_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import DOMAIN as HA_DOMAIN, HomeAssistant
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed_exact,
    async_mock_service,
)

from custom_components.scenic_zha.const import (
    ATTR_LIGHTS,
    ATTR_SCENE,
    ATTR_SCENE_KEY,
    DOMAIN,
    SERVICE_ACTIVATE_SCENE,
)
from custom_components.scenic_zha.select import ATTR_ACTIVE_SCENE

from .common import (
    DIMMER_SELECT,
    SELECT,
    TAP_DIAL_IEEE,
    TAP_DIAL_PATH,
    TAP_DIAL_TRIGGERS,
    fire_dimmer,
    fire_tap_dial,
    setup_blueprint_automations,
    setup_dimmer_automation,
    setup_tap_dial_automation,
)

pytestmark = pytest.mark.usefixtures("cleanup_automations")

# ---------------------------------------------------------------------------
# 1. Tap Dial blueprint (tap_dial.yaml)
# ---------------------------------------------------------------------------

TAP_DIAL_SCENES = {f"button_{n}": f"scene.zone_group_palette_{n}" for n in (1, 2, 3, 4)}
TAP_DIAL_INPUTS: dict[str, Any] = {
    "button_1_scene": TAP_DIAL_SCENES["button_1"],
    "button_1_brightness": 120,
    "button_2_scene": TAP_DIAL_SCENES["button_2"],
    "button_3_scene": TAP_DIAL_SCENES["button_3"],
    "button_3_brightness": 255,
    "button_4_scene": TAP_DIAL_SCENES["button_4"],
    "button_4_brightness": 64,
}


async def test_automation_config_is_valid(hass: HomeAssistant) -> None:
    device_id = await setup_tap_dial_automation(hass, TAP_DIAL_INPUTS)
    item = {
        "use_blueprint": {
            "path": TAP_DIAL_PATH,
            "input": {"tap_dial": device_id, **TAP_DIAL_INPUTS},
        }
    }
    with patch(
        "homeassistant.components.zha.device_trigger._get_device_trigger_data",
        return_value=(TAP_DIAL_IEEE, TAP_DIAL_TRIGGERS),
    ):
        config = await async_validate_config_item(hass, "tap_dial", item)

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
    ("press", "transition", "button", "expected"),
    [
        (
            "remote_button_short_press",
            None,
            "button_1",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_1"]], "brightness": 120}),
        ),
        (
            "remote_button_short_press",
            None,
            "button_2",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_2"]]}),
        ),
        (
            "remote_button_short_press",
            1.5,
            "button_3",
            (
                "activate",
                {"entity_id": [TAP_DIAL_SCENES["button_3"]], "brightness": 255, "transition": 1.5},
            ),
        ),
        (
            "remote_button_short_press",
            1.5,
            "button_2",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_2"]], "transition": 1.5}),
        ),
        (
            "remote_button_double_press",
            None,
            "button_4",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_4"]], "brightness": 64}),
        ),
        (
            "remote_button_triple_press",
            None,
            "button_2",
            ("activate", {"entity_id": [TAP_DIAL_SCENES["button_2"]]}),
        ),
    ],
)
async def test_tap_dial_button_press(
    hass: HomeAssistant,
    press: str,
    transition: float | None,
    button: str,
    expected: tuple[str, dict[str, Any]],
) -> None:
    """Short, double, and triple presses activate the button's scene once with optional extras."""
    activate = async_mock_service(hass, "scenic_zha", "activate")
    inputs = {**TAP_DIAL_INPUTS, **({"transition": transition} if transition is not None else {})}
    await setup_tap_dial_automation(hass, inputs)
    await fire_tap_dial(hass, button, press)
    assert [(c.service, c.data) for c in activate] == [expected]


@pytest.mark.parametrize(
    ("inputs", "button", "exp_activate", "exp_light_off", "exp_switch_off"),
    [
        (
            {"button_1_scene": TAP_DIAL_SCENES["button_1"], "transition": ""},
            "button_2",
            [],
            [],
            [],
        ),
        (
            {"button_1_scene": TAP_DIAL_SCENES["button_1"], "transition": ""},
            "button_1",
            [{"entity_id": [TAP_DIAL_SCENES["button_1"]]}],
            [],
            [],
        ),
        (
            {"button_1_turn_off": ["light.bedroom_ceiling"]},
            "button_1",
            [],
            [{"entity_id": ["light.bedroom_ceiling"]}],
            [],
        ),
        (
            {
                "button_2_turn_off": ["light.kitchen", "light.bedroom_ceiling", "switch.hall_plug"],
                "transition": 2.0,
            },
            "button_2",
            [],
            [{"entity_id": ["light.kitchen", "light.bedroom_ceiling"], "transition": 2.0}],
            [{"entity_id": ["switch.hall_plug"]}],
        ),
        (
            {
                "button_3_scene": TAP_DIAL_SCENES["button_3"],
                "button_3_brightness": 100,
                "button_3_turn_off": ["light.bedroom_ceiling", "switch.hall_plug"],
            },
            "button_3",
            [{"entity_id": [TAP_DIAL_SCENES["button_3"]], "brightness": 100}],
            [{"entity_id": ["light.bedroom_ceiling"]}],
            [{"entity_id": ["switch.hall_plug"]}],
        ),
    ],
    ids=["empty_button", "blank_transition", "turn_off_only", "mixed_turn_off", "scene_and_off"],
)
async def test_tap_dial_turn_off_and_empty_inputs(
    hass: HomeAssistant,
    inputs: dict[str, Any],
    button: str,
    exp_activate: list[dict[str, Any]],
    exp_light_off: list[dict[str, Any]],
    exp_switch_off: list[dict[str, Any]],
) -> None:
    """Tap Dial handles empty buttons, blank transitions, turn-off splits, and combined buttons."""
    activate = async_mock_service(hass, "scenic_zha", "activate")
    light_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off = async_mock_service(hass, "switch", SERVICE_TURN_OFF)
    await setup_tap_dial_automation(hass, inputs)
    await fire_tap_dial(hass, button)
    assert [c.data for c in activate] == exp_activate
    assert [c.data for c in light_off] == exp_light_off
    assert [c.data for c in switch_off] == exp_switch_off


# ---------------------------------------------------------------------------
# 2. Dimmer Switch blueprint (dimmer_switch.yaml)
# ---------------------------------------------------------------------------

DIMMER_LIGHT = "light.living_room"
DIMMER_OPTIONS = ["Natural light", "Nature's colours", "Cool bright", "Prism", STATE_OFF]


def _set_select(
    hass: HomeAssistant,
    state: str,
    *,
    light_state: str | None = STATE_ON,
    **extra: Any,
) -> None:
    """Set the dimmer select state and optionally its backing light entity state."""
    attrs: dict[str, Any] = {"options": DIMMER_OPTIONS, **extra}
    if light_state is not None:
        attrs["light_entity_id"] = DIMMER_LIGHT
        hass.states.async_set(
            DIMMER_LIGHT,
            light_state,
            {ATTR_BRIGHTNESS: 200} if light_state == STATE_ON else {},
        )
    hass.states.async_set(DIMMER_SELECT, state, attrs)


async def test_hue_dimmer_blueprint_cycles_and_resets_after_off(hass: HomeAssistant) -> None:
    """On cycles zone scenes, skips `off`, resets after off, and hold jumps back to scene 1."""
    calls = await setup_dimmer_automation(hass)

    # Off + On -> starts at option 0 rather than advancing from old/off state.
    _set_select(hass, STATE_OFF, light_state=STATE_OFF)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data == {
        ATTR_ENTITY_ID: [DIMMER_SELECT],
        ATTR_SCENE: "Natural light",
    }

    # Steps through scenes and wraps from Prism past `off` straight to Natural light.
    for state, cmd, expected in (
        ("Natural light", "on_short_release", "Nature's colours"),
        ("Nature's colours", "on_double_press", "Prism"),
        ("Prism", "on_short_release", "Natural light"),
        ("Cool bright", "on_long_release", "Natural light"),
    ):
        _set_select(hass, state)
        await fire_dimmer(hass, cmd)
        assert calls["activate_scene"][-1].data[ATTR_SCENE] == expected

    # Light switched off externally -> next On restarts from index 0.
    _set_select(hass, "Cool bright", light_state=STATE_OFF)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"

    # Missing light_entity_id and unknown select state still start at index 0 and cycle.
    _set_select(hass, STATE_UNKNOWN, light_state=None)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"
    _set_select(hass, "Natural light", light_state=None)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Nature's colours"
    assert all(c.data[ATTR_SCENE] != STATE_OFF for c in calls["activate_scene"])


async def test_hue_dimmer_blueprint_ignores_off_and_dim_buttons(hass: HomeAssistant) -> None:
    """Off and Up/Down presses do not trigger HA light calls (left for ZHA hardware binding)."""
    calls = await setup_dimmer_automation(hass)
    _set_select(hass, "Natural light")

    for cmd in (
        "off_short_release",
        "off_double_press",
        "off_long_release",
        "up_short_release",
        "up_double_press",
        "down_short_release",
        "down_hold",
    ):
        await fire_dimmer(hass, cmd)

    assert calls["activate_scene"] == []
    assert calls["on"] == []
    assert calls["off"] == []


@pytest.mark.parametrize("with_blank", [False, True], ids=["dedup", "stops_at_blank"])
async def test_hue_dimmer_blueprint_progressive_library_slots(
    hass: HomeAssistant, with_blank: bool
) -> None:
    """Library slots cycle unoffered scenes, deduplicate case-insensitively, and stop at blank."""
    inputs = (
        {"scene_1": "Relax", "scene_2": "", "scene_3": "Energize"}
        if with_blank
        else {
            "scene_1": "Savanna sunset",
            "scene_2": "Relax",
            "scene_3": "blossom",
            "scene_4": "RELAX",
        }
    )
    calls = await setup_dimmer_automation(hass, inputs)
    if with_blank:
        _set_select(hass, "Relax", **{ATTR_ACTIVE_SCENE: "Relax"})
        await fire_dimmer(hass, "on_short_release")
        assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Relax"
        return

    for active, key, cmd, expected in (
        ("Savanna sunset", "savanna_sunset", "on_short_release", "Relax"),
        ("Relax", "relax", "on_short_release", "blossom"),
        ("Blossom", "blossom", "on_double_press", "Relax"),
        ("Blossom", "blossom", "on_long_release", "Savanna sunset"),
    ):
        _set_select(hass, STATE_UNKNOWN, **{ATTR_ACTIVE_SCENE: active, ATTR_SCENE_KEY: key})
        await fire_dimmer(hass, cmd)
        assert calls["activate_scene"][-1].data[ATTR_SCENE] == expected


async def test_hue_dimmer_blueprint_end_to_end_with_unoffered_library_scenes(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Real loaded zone cycles between offered and unoffered library scenes end-to-end."""
    calls = await setup_dimmer_automation(
        hass,
        {"scene_1": "Relax", "scene_2": "Blossom"},
        scene_select=SELECT,
        mock_activate=False,
    )
    assert calls["on"] == []
    hass.states.async_set("light.zone_group", STATE_ON, {ATTR_BRIGHTNESS: 200})

    for cmd, exp_select, exp_active, exp_key in (
        ("on_short_release", "Relax", "Relax", "relax"),
        ("on_short_release", STATE_UNKNOWN, "Blossom", "blossom"),
        ("on_short_release", "Relax", "Relax", "relax"),
        ("on_short_release", STATE_UNKNOWN, "Blossom", "blossom"),
        ("on_long_release", "Relax", "Relax", "relax"),
    ):
        await fire_dimmer(hass, cmd)
        state = hass.states.get(SELECT)
        assert state is not None
        assert state.state == exp_select
        assert state.attributes[ATTR_ACTIVE_SCENE] == exp_active
        assert state.attributes[ATTR_SCENE_KEY] == exp_key


async def test_hue_dimmer_blueprint_cycle_button_turn_off(hass: HomeAssistant) -> None:
    """cycle_button=turn_off cycles on Off / Hue presses and ignores On presses."""
    calls = await setup_dimmer_automation(hass, {"cycle_button": "turn_off"})
    _set_select(hass, "Natural light")

    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"] == []

    await fire_dimmer(hass, "off_short_release")
    assert calls["activate_scene"][-1].data == {
        ATTR_ENTITY_ID: [DIMMER_SELECT],
        ATTR_SCENE: "Nature's colours",
    }

    await fire_dimmer(hass, "off_long_release")
    assert calls["activate_scene"][-1].data == {
        ATTR_ENTITY_ID: [DIMMER_SELECT],
        ATTR_SCENE: "Natural light",
    }


async def test_detached_switch_toggles_scene_and_off(hass: HomeAssistant) -> None:
    """Detached switch starts the chosen scene when off, turns off when on, or restores last."""
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    turn_on_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    hass.states.async_set("light.living", STATE_OFF)
    hass.states.async_set(SELECT, STATE_OFF, {"light_entity_id": "light.living"})
    await setup_blueprint_automations(
        hass,
        [
            (
                "detached_switch.yaml",
                f"{DOMAIN}/detached_switch.yaml",
                "detached_scene",
                "Wall Switch",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"command": "toggle", "device_ieee": "aa:bb"},
                    },
                    "scene_select": SELECT,
                },
            ),
            (
                "detached_switch.yaml",
                f"{DOMAIN}/detached_switch.yaml",
                "detached_plain",
                "Plain Wall Switch",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"command": "plain", "device_ieee": "aa:bb"},
                    },
                    "scene_select": SELECT,
                    "scene": "",
                },
            ),
        ],
    )

    hass.bus.async_fire("zha_event", {"command": "toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {ATTR_ENTITY_ID: [SELECT], ATTR_SCENE: "Natural light"}

    hass.states.async_set("light.living", STATE_ON)
    hass.bus.async_fire("zha_event", {"command": "toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert len(turn_off_calls) == 1
    assert turn_off_calls[0].data == {ATTR_ENTITY_ID: ["light.living"]}

    hass.states.async_set("light.living", STATE_OFF)
    hass.bus.async_fire("zha_event", {"command": "plain", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert len(turn_on_calls) == 1
    assert turn_on_calls[0].data == {ATTR_ENTITY_ID: ["light.living"]}


async def test_detached_switch_ignores_startup_state_transitions(hass: HomeAssistant) -> None:
    """State triggers skip unknown/unavailable transitions and fire on real state changes."""
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    hass.states.async_set("light.living", STATE_OFF)
    hass.states.async_set(SELECT, STATE_OFF, {"light_entity_id": "light.living"})
    hass.states.async_set("event.wall_switch", "unavailable")
    await setup_blueprint_automations(
        hass,
        [
            (
                "detached_switch.yaml",
                f"{DOMAIN}/detached_switch.yaml",
                "detached_event",
                "Wall Switch Event",
                {
                    "switch_trigger": {"trigger": "state", "entity_id": "event.wall_switch"},
                    "scene_select": SELECT,
                    "scene": "Relax",
                },
            )
        ],
    )

    for state in ("2026-12-27T19:00:00+00:00", "unavailable", "2026-12-27T19:01:00+00:00"):
        hass.states.async_set("event.wall_switch", state)
        await hass.async_block_till_done()
    assert activate_calls == []

    hass.states.async_set("event.wall_switch", "2026-12-27T19:02:00+00:00")
    await hass.async_block_till_done()
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {ATTR_ENTITY_ID: [SELECT], ATTR_SCENE: "Relax"}


async def test_detached_switch_with_specific_lights(hass: HomeAssistant) -> None:
    """When lights is set, Detached Switch checks and toggles only those light(s)."""
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    turn_on_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    # Room group is on (e.g. a bedside lamp is lit), while the main ceiling light is off.
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("light.living_ceiling", STATE_OFF)
    hass.states.async_set(SELECT, STATE_ON, {"light_entity_id": "light.living"})
    await setup_blueprint_automations(
        hass,
        [
            (
                "detached_switch.yaml",
                f"{DOMAIN}/detached_switch.yaml",
                "detached_main_scene",
                "Main Ceiling Switch",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"command": "toggle", "device_ieee": "aa:bb"},
                    },
                    "scene_select": SELECT,
                    "lights": ["light.living_ceiling"],
                },
            ),
            (
                "detached_switch.yaml",
                f"{DOMAIN}/detached_switch.yaml",
                "detached_main_plain",
                "Main Ceiling Plain Switch",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"command": "plain", "device_ieee": "aa:bb"},
                    },
                    "scene_select": SELECT,
                    "lights": ["light.living_ceiling"],
                    "scene": "",
                },
            ),
        ],
    )

    # Ceiling light is off -> starts the scene only on light.living_ceiling (ignores room on state).
    hass.bus.async_fire("zha_event", {"command": "toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert turn_off_calls == []
    assert len(activate_calls) == 1
    assert activate_calls[0].data == {
        ATTR_ENTITY_ID: [SELECT],
        ATTR_SCENE: "Natural light",
        ATTR_LIGHTS: ["light.living_ceiling"],
    }

    # Ceiling light is on -> turns off only light.living_ceiling, leaving other lamps alone.
    hass.states.async_set("light.living_ceiling", STATE_ON)
    hass.bus.async_fire("zha_event", {"command": "toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert len(turn_off_calls) == 1
    assert turn_off_calls[0].data == {ATTR_ENTITY_ID: ["light.living_ceiling"]}

    # Empty scene with specific lights turns on only light.living_ceiling.
    hass.states.async_set("light.living_ceiling", STATE_OFF)
    hass.bus.async_fire("zha_event", {"command": "plain", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert len(turn_on_calls) == 1
    assert turn_on_calls[0].data == {ATTR_ENTITY_ID: ["light.living_ceiling"]}


# ---------------------------------------------------------------------------
# 4. Bound Switch Sync blueprint (bound_switch_sync.yaml)
# ---------------------------------------------------------------------------


async def _settle() -> None:
    """Run queued event-loop turns without blocking on paused script delays."""
    for _ in range(20):
        await asyncio.sleep(0)


async def test_bound_switch_sync_polls_lights_after_delay(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bound Switch Sync waits the configured delay, restarts on rapid flips, and polls lights."""
    update_calls = async_mock_service(hass, HA_DOMAIN, SERVICE_UPDATE_ENTITY)
    await setup_blueprint_automations(
        hass,
        [
            (
                "bound_switch_sync.yaml",
                f"{DOMAIN}/bound_switch_sync.yaml",
                "bound_sync_delayed",
                "Bedroom Bound Switch Sync",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"cluster_id": 6, "device_ieee": "aa:bb"},
                    },
                    "lights": ["light.bedroom_light", "light.office_light"],
                },
            ),
            (
                "bound_switch_sync.yaml",
                f"{DOMAIN}/bound_switch_sync.yaml",
                "bound_sync_immediate",
                "Hall Bound Switch Sync",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"cluster_id": 6, "device_ieee": "cc:dd"},
                    },
                    "lights": "light.hall_light",
                    "delay": 0,
                },
            ),
            (
                "bound_switch_sync.yaml",
                f"{DOMAIN}/bound_switch_sync.yaml",
                "bound_sync_empty",
                "Empty Bound Switch Sync",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"cluster_id": 6, "device_ieee": "ee:ff"},
                    },
                    "lights": [],
                    "delay": 0,
                },
            ),
        ],
    )

    # First flip starts the 1 s timer; a second flip at +0.5 s restarts it so only one poll fires.
    hass.bus.async_fire("zha_event", {"cluster_id": 6, "device_ieee": "aa:bb"})
    await _settle()
    freezer.tick(timedelta(milliseconds=500))
    async_fire_time_changed_exact(hass)
    await _settle()
    assert update_calls == []

    hass.bus.async_fire("zha_event", {"cluster_id": 6, "device_ieee": "aa:bb"})
    await _settle()
    freezer.tick(timedelta(milliseconds=600))
    async_fire_time_changed_exact(hass)
    await _settle()
    assert update_calls == []

    freezer.tick(timedelta(milliseconds=500))
    async_fire_time_changed_exact(hass)
    await hass.async_block_till_done()
    assert len(update_calls) == 1
    assert update_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom_light", "light.office_light"]}

    # delay=0 polls a single string light immediately without waiting.
    hass.bus.async_fire("zha_event", {"cluster_id": 6, "device_ieee": "cc:dd"})
    await hass.async_block_till_done()
    assert len(update_calls) == 2
    assert update_calls[1].data == {ATTR_ENTITY_ID: ["light.hall_light"]}

    # Empty light list is a safe no-op.
    hass.bus.async_fire("zha_event", {"cluster_id": 6, "device_ieee": "ee:ff"})
    await hass.async_block_till_done()
    assert len(update_calls) == 2


async def test_bound_switch_sync_ignores_startup_state_transitions(hass: HomeAssistant) -> None:
    """State triggers skip unknown/unavailable transitions and poll on real state changes."""
    update_calls = async_mock_service(hass, HA_DOMAIN, SERVICE_UPDATE_ENTITY)
    hass.states.async_set("binary_sensor.wall_switch_opening", "unavailable")
    await setup_blueprint_automations(
        hass,
        [
            (
                "bound_switch_sync.yaml",
                f"{DOMAIN}/bound_switch_sync.yaml",
                "bound_sync_state",
                "Wall Switch State Sync",
                {
                    "switch_trigger": {
                        "trigger": "state",
                        "entity_id": "binary_sensor.wall_switch_opening",
                    },
                    "lights": ["light.bedroom_light"],
                    "delay": 0,
                },
            )
        ],
    )

    for state in (STATE_OFF, "unavailable", STATE_ON):
        hass.states.async_set("binary_sensor.wall_switch_opening", state)
        await hass.async_block_till_done()
    assert update_calls == []

    hass.states.async_set("binary_sensor.wall_switch_opening", STATE_OFF)
    await hass.async_block_till_done()
    assert len(update_calls) == 1
    assert update_calls[0].data == {ATTR_ENTITY_ID: ["light.bedroom_light"]}
