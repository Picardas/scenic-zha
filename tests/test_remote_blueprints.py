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
from homeassistant.components.zha.helpers import get_zha_data
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import DOMAIN as HA_DOMAIN, HomeAssistant
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed_exact,
    async_mock_service,
)
from zhaquirks.philips import PhilipsRwlRemoteCluster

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
    setup_blueprint_automations,
    setup_dimmer_automation,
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


def _register_tap_dial(hass: HomeAssistant, ieee: str) -> str:
    """Register a mocked Tap Dial device with `ieee` and return its device id."""
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha", state=ConfigEntryState.LOADED)
    zha_entry.add_to_hass(hass)
    return (
        dr.async_get(hass)
        .async_get_or_create(
            config_entry_id=zha_entry.entry_id,
            identifiers={("zha", ieee)},
            model="RDM002",
        )
        .id
    )


async def _fire_dial(
    hass: HomeAssistant, ieee: str, button: str, press: str = "remote_button_short_press"
) -> None:
    hass.bus.async_fire("zha_event", {"device_ieee": ieee, **TAP_DIAL_TRIGGERS[(press, button)]})
    await hass.async_block_till_done()


async def test_tap_dial_default_and_blank_transition(hass: HomeAssistant) -> None:
    """Tap Dial config is valid and handles presses, empty/blank transition, and turn-off."""
    ieee_main, ieee_off = TAP_DIAL_IEEE, "00:17:88:01:20:00:00:02"
    dev_main = _register_tap_dial(hass, ieee_main)
    dev_off = _register_tap_dial(hass, ieee_off)
    activate = async_mock_service(hass, "scenic_zha", "activate")
    light_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off = async_mock_service(hass, "switch", SERVICE_TURN_OFF)

    def _trigger_data(dev_id: str) -> tuple[str, dict[Any, Any]]:
        return (ieee_main if dev_id == dev_main else ieee_off, TAP_DIAL_TRIGGERS)

    item = {
        "use_blueprint": {
            "path": TAP_DIAL_PATH,
            "input": {"tap_dial": dev_main, **TAP_DIAL_INPUTS},
        }
    }
    with patch(
        "homeassistant.components.zha.device_trigger._get_device_trigger_data",
        side_effect=lambda _h, dev_id: _trigger_data(dev_id),
    ):
        await setup_blueprint_automations(
            hass,
            [
                (
                    "tap_dial.yaml",
                    TAP_DIAL_PATH,
                    "dial_main",
                    "Dial Main",
                    {"tap_dial": dev_main, **TAP_DIAL_INPUTS, "transition": ""},
                ),
                (
                    "tap_dial.yaml",
                    TAP_DIAL_PATH,
                    "dial_off",
                    "Dial Off",
                    {
                        "tap_dial": dev_off,
                        "button_1_turn_off": ["light.bedroom_ceiling"],
                        "transition": "",
                    },
                ),
            ],
        )
        config = await async_validate_config_item(hass, "tap_dial", item)

    assert config is not None
    presses = (
        "remote_button_short_press",
        "remote_button_double_press",
        "remote_button_triple_press",
    )
    assert [(t["type"], t["subtype"]) for t in config["triggers"]] == [
        (press, f"button_{n}") for n in (1, 2, 3, 4) for press in presses
    ]

    for ieee, button, press, expected in (
        (
            ieee_main,
            "button_1",
            "remote_button_short_press",
            {"entity_id": [TAP_DIAL_SCENES["button_1"]], "brightness": 120},
        ),
        (
            ieee_main,
            "button_2",
            "remote_button_short_press",
            {"entity_id": [TAP_DIAL_SCENES["button_2"]]},
        ),
        (
            ieee_main,
            "button_4",
            "remote_button_double_press",
            {"entity_id": [TAP_DIAL_SCENES["button_4"]], "brightness": 64},
        ),
        (
            ieee_main,
            "button_2",
            "remote_button_triple_press",
            {"entity_id": [TAP_DIAL_SCENES["button_2"]]},
        ),
    ):
        activate.clear()
        await _fire_dial(hass, ieee, button, press)
        assert [c.data for c in activate] == [expected]

    activate.clear()
    await _fire_dial(hass, ieee_off, "button_2")
    assert (activate, light_off, switch_off) == ([], [], [])

    await _fire_dial(hass, ieee_off, "button_1")
    assert [c.data for c in light_off] == [{"entity_id": ["light.bedroom_ceiling"]}]


async def test_tap_dial_with_transition_and_mixed_turn_off(hass: HomeAssistant) -> None:
    """Tap Dial forwards transition to scenes/lights and splits mixed light/switch turn-off."""
    ieee_scene, ieee_mix = TAP_DIAL_IEEE, "00:17:88:01:20:00:00:03"
    dev_scene = _register_tap_dial(hass, ieee_scene)
    dev_mix = _register_tap_dial(hass, ieee_mix)
    activate = async_mock_service(hass, "scenic_zha", "activate")
    light_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    switch_off = async_mock_service(hass, "switch", SERVICE_TURN_OFF)

    with patch(
        "homeassistant.components.zha.device_trigger._get_device_trigger_data",
        side_effect=lambda _h, dev_id: (
            ieee_scene if dev_id == dev_scene else ieee_mix,
            TAP_DIAL_TRIGGERS,
        ),
    ):
        await setup_blueprint_automations(
            hass,
            [
                (
                    "tap_dial.yaml",
                    TAP_DIAL_PATH,
                    "dial_transition",
                    "Dial Transition",
                    {"tap_dial": dev_scene, **TAP_DIAL_INPUTS, "transition": 1.5},
                ),
                (
                    "tap_dial.yaml",
                    TAP_DIAL_PATH,
                    "dial_mixed",
                    "Dial Mixed",
                    {
                        "tap_dial": dev_mix,
                        "button_2_turn_off": [
                            "light.kitchen",
                            "light.bedroom_ceiling",
                            "switch.hall_plug",
                        ],
                        "button_3_scene": TAP_DIAL_SCENES["button_3"],
                        "button_3_brightness": 100,
                        "button_3_turn_off": ["light.bedroom_ceiling", "switch.hall_plug"],
                        "transition": 2.0,
                    },
                ),
            ],
        )

    await _fire_dial(hass, ieee_scene, "button_3")
    await _fire_dial(hass, ieee_scene, "button_2")
    assert [c.data for c in activate] == [
        {"entity_id": [TAP_DIAL_SCENES["button_3"]], "brightness": 255, "transition": 1.5},
        {"entity_id": [TAP_DIAL_SCENES["button_2"]], "transition": 1.5},
    ]

    activate.clear()
    await _fire_dial(hass, ieee_mix, "button_2")
    assert [c.data for c in light_off] == [
        {"entity_id": ["light.kitchen", "light.bedroom_ceiling"], "transition": 2.0}
    ]
    assert [c.data for c in switch_off] == [{"entity_id": ["switch.hall_plug"]}]

    light_off.clear()
    switch_off.clear()
    await _fire_dial(hass, ieee_mix, "button_3")
    assert [c.data for c in activate] == [
        {"entity_id": [TAP_DIAL_SCENES["button_3"]], "brightness": 100, "transition": 2.0}
    ]
    assert [c.data for c in light_off] == [
        {"entity_id": ["light.bedroom_ceiling"], "transition": 2.0}
    ]
    assert [c.data for c in switch_off] == [{"entity_id": ["switch.hall_plug"]}]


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


def _register_dimmer(hass: HomeAssistant, ieee: str, name: str) -> str:
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", ieee)},
        manufacturer="Philips",
        model="RWL021",
        name=name,
    )
    get_zha_data(hass).device_trigger_cache[dev.id] = (
        ieee,
        PhilipsRwlRemoteCluster.generate_device_automation_triggers(),
    )
    return dev.id


async def test_hue_dimmer_blueprint_cycles_resets_and_ignores_dim_buttons(
    hass: HomeAssistant,
) -> None:
    """On cycles zone scenes, skips `off`, resets after off, and ignores Off/Up/Down presses."""
    calls = await setup_dimmer_automation(hass)

    _set_select(hass, STATE_OFF, light_state=STATE_OFF)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data == {
        ATTR_ENTITY_ID: [DIMMER_SELECT],
        ATTR_SCENE: "Natural light",
    }

    for state, cmd, expected in (
        ("Natural light", "on_short_release", "Nature's colours"),
        ("Nature's colours", "on_double_press", "Prism"),
        ("Prism", "on_short_release", "Natural light"),
        ("Cool bright", "on_long_release", "Natural light"),
    ):
        _set_select(hass, state)
        await fire_dimmer(hass, cmd)
        assert calls["activate_scene"][-1].data[ATTR_SCENE] == expected

    _set_select(hass, "Cool bright", light_state=STATE_OFF)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"

    _set_select(hass, STATE_UNKNOWN, light_state=None)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Natural light"
    _set_select(hass, "Natural light", light_state=None)
    await fire_dimmer(hass, "on_short_release")
    assert calls["activate_scene"][-1].data[ATTR_SCENE] == "Nature's colours"
    assert all(c.data[ATTR_SCENE] != STATE_OFF for c in calls["activate_scene"])

    # Off and Up/Down presses do not trigger HA light calls (left for ZHA hardware binding).
    calls["activate_scene"].clear()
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
    assert (calls["activate_scene"], calls["on"], calls["off"]) == ([], [], [])


async def test_hue_dimmer_progressive_slots_and_cycle_turn_off(hass: HomeAssistant) -> None:
    """Library slots dedup case-insensitively, stop at blank, and cycle_button=turn_off works."""
    ieee_dedup, ieee_blank, ieee_off = (
        "00:17:88:01:30:00:00:01",
        "00:17:88:01:30:00:00:02",
        "00:17:88:01:30:00:00:03",
    )
    dev_dedup = _register_dimmer(hass, ieee_dedup, "Dimmer Dedup")
    dev_blank = _register_dimmer(hass, ieee_blank, "Dimmer Blank")
    dev_off = _register_dimmer(hass, ieee_off, "Dimmer Turn Off")
    activate = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    await setup_blueprint_automations(
        hass,
        [
            (
                "dimmer_switch.yaml",
                f"{DOMAIN}/dimmer_switch.yaml",
                "dimmer_dedup",
                "Dimmer Dedup",
                {
                    "dimmer": dev_dedup,
                    "scene_select": DIMMER_SELECT,
                    "scene_1": "Savanna sunset",
                    "scene_2": "Relax",
                    "scene_3": "blossom",
                    "scene_4": "RELAX",
                },
            ),
            (
                "dimmer_switch.yaml",
                f"{DOMAIN}/dimmer_switch.yaml",
                "dimmer_blank",
                "Dimmer Blank",
                {
                    "dimmer": dev_blank,
                    "scene_select": DIMMER_SELECT,
                    "scene_1": "Relax",
                    "scene_2": "",
                    "scene_3": "Energize",
                },
            ),
            (
                "dimmer_switch.yaml",
                f"{DOMAIN}/dimmer_switch.yaml",
                "dimmer_off",
                "Dimmer Turn Off",
                {
                    "dimmer": dev_off,
                    "scene_select": DIMMER_SELECT,
                    "cycle_button": "turn_off",
                },
            ),
        ],
    )

    for active, key, cmd, expected in (
        ("Savanna sunset", "savanna_sunset", "on_short_release", "Relax"),
        ("Relax", "relax", "on_short_release", "blossom"),
        ("Blossom", "blossom", "on_double_press", "Relax"),
        ("Blossom", "blossom", "on_long_release", "Savanna sunset"),
    ):
        _set_select(hass, STATE_UNKNOWN, **{ATTR_ACTIVE_SCENE: active, ATTR_SCENE_KEY: key})
        hass.bus.async_fire("zha_event", {"device_ieee": ieee_dedup, "command": cmd})
        await hass.async_block_till_done()
        assert activate[-1].data[ATTR_SCENE] == expected

    _set_select(hass, "Relax", **{ATTR_ACTIVE_SCENE: "Relax"})
    hass.bus.async_fire("zha_event", {"device_ieee": ieee_blank, "command": "on_short_release"})
    await hass.async_block_till_done()
    assert activate[-1].data[ATTR_SCENE] == "Relax"

    activate.clear()
    _set_select(hass, "Natural light")
    hass.bus.async_fire("zha_event", {"device_ieee": ieee_off, "command": "on_short_release"})
    await hass.async_block_till_done()
    assert activate == []
    hass.bus.async_fire("zha_event", {"device_ieee": ieee_off, "command": "off_short_release"})
    await hass.async_block_till_done()
    assert activate[-1].data == {ATTR_ENTITY_ID: [DIMMER_SELECT], ATTR_SCENE: "Nature's colours"}
    hass.bus.async_fire("zha_event", {"device_ieee": ieee_off, "command": "off_long_release"})
    await hass.async_block_till_done()
    assert activate[-1].data == {ATTR_ENTITY_ID: [DIMMER_SELECT], ATTR_SCENE: "Natural light"}


async def test_hue_dimmer_blueprint_end_to_end_with_unoffered_library_scenes(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Real loaded zone cycles between offered and unoffered library scenes end-to-end."""
    del loaded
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


# ---------------------------------------------------------------------------
# 3. Detached Switch blueprint (detached_switch.yaml)
# ---------------------------------------------------------------------------


async def test_detached_switch_toggles_startup_guard_and_specific_lights(
    hass: HomeAssistant,
) -> None:
    """Detached switch toggles scenes/lights, skips startup transitions, and targets lights."""
    activate_calls = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    turn_on_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off_calls = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    hass.states.async_set("light.living", STATE_OFF)
    hass.states.async_set("light.living_ceiling", STATE_OFF)
    hass.states.async_set(SELECT, STATE_OFF, {"light_entity_id": "light.living"})
    hass.states.async_set("event.wall_switch", "unavailable")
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
            ),
            (
                "detached_switch.yaml",
                f"{DOMAIN}/detached_switch.yaml",
                "detached_main_scene",
                "Main Ceiling Switch",
                {
                    "switch_trigger": {
                        "trigger": "event",
                        "event_type": "zha_event",
                        "event_data": {"command": "main_toggle", "device_ieee": "aa:bb"},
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
                        "event_data": {"command": "main_plain", "device_ieee": "aa:bb"},
                    },
                    "scene_select": SELECT,
                    "lights": ["light.living_ceiling"],
                    "scene": "",
                },
            ),
        ],
    )

    hass.bus.async_fire("zha_event", {"command": "toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert [c.data for c in activate_calls] == [
        {ATTR_ENTITY_ID: [SELECT], ATTR_SCENE: "Natural light"}
    ]

    hass.states.async_set("light.living", STATE_ON)
    hass.bus.async_fire("zha_event", {"command": "toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert [c.data for c in turn_off_calls] == [{ATTR_ENTITY_ID: ["light.living"]}]

    hass.states.async_set("light.living", STATE_OFF)
    hass.bus.async_fire("zha_event", {"command": "plain", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert [c.data for c in turn_on_calls] == [{ATTR_ENTITY_ID: ["light.living"]}]

    # State triggers skip unknown/unavailable transitions and fire on real state changes.
    activate_calls.clear()
    for state in ("2026-12-27T19:00:00+00:00", "unavailable", "2026-12-27T19:01:00+00:00"):
        hass.states.async_set("event.wall_switch", state)
        await hass.async_block_till_done()
    assert activate_calls == []
    hass.states.async_set("event.wall_switch", "2026-12-27T19:02:00+00:00")
    await hass.async_block_till_done()
    assert [c.data for c in activate_calls] == [{ATTR_ENTITY_ID: [SELECT], ATTR_SCENE: "Relax"}]

    # Specific lights check and toggle only light.living_ceiling while room group is on.
    activate_calls.clear()
    turn_on_calls.clear()
    turn_off_calls.clear()
    hass.states.async_set("light.living", STATE_ON)
    hass.states.async_set("light.living_ceiling", STATE_OFF)
    hass.bus.async_fire("zha_event", {"command": "main_toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert [c.data for c in activate_calls] == [
        {
            ATTR_ENTITY_ID: [SELECT],
            ATTR_SCENE: "Natural light",
            ATTR_LIGHTS: ["light.living_ceiling"],
        }
    ]
    hass.states.async_set("light.living_ceiling", STATE_ON)
    hass.bus.async_fire("zha_event", {"command": "main_toggle", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert [c.data for c in turn_off_calls] == [{ATTR_ENTITY_ID: ["light.living_ceiling"]}]
    hass.states.async_set("light.living_ceiling", STATE_OFF)
    hass.bus.async_fire("zha_event", {"command": "main_plain", "device_ieee": "aa:bb"})
    await hass.async_block_till_done()
    assert [c.data for c in turn_on_calls] == [{ATTR_ENTITY_ID: ["light.living_ceiling"]}]


# ---------------------------------------------------------------------------
# 4. Bound Switch Sync blueprint (bound_switch_sync.yaml)
# ---------------------------------------------------------------------------


async def _settle() -> None:
    """Run queued event-loop turns without blocking on paused script delays."""
    for _ in range(20):
        await asyncio.sleep(0)


async def test_bound_switch_sync_delay_and_startup_guard(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Bound Switch Sync debounces delays, handles delay=0/empty, and skips startup transitions."""
    update_calls = async_mock_service(hass, HA_DOMAIN, SERVICE_UPDATE_ENTITY)
    hass.states.async_set("binary_sensor.wall_switch_opening", "unavailable")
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
    assert [c.data for c in update_calls] == [
        {ATTR_ENTITY_ID: ["light.bedroom_light", "light.office_light"]}
    ]

    # delay=0 polls a single string light immediately; empty light list is a safe no-op.
    hass.bus.async_fire("zha_event", {"cluster_id": 6, "device_ieee": "cc:dd"})
    await hass.async_block_till_done()
    hass.bus.async_fire("zha_event", {"cluster_id": 6, "device_ieee": "ee:ff"})
    await hass.async_block_till_done()
    assert [c.data for c in update_calls] == [
        {ATTR_ENTITY_ID: ["light.bedroom_light", "light.office_light"]},
        {ATTR_ENTITY_ID: ["light.hall_light"]},
    ]

    # State triggers skip unknown/unavailable transitions and poll on real state changes.
    update_calls.clear()
    for state in (STATE_OFF, "unavailable", STATE_ON):
        hass.states.async_set("binary_sensor.wall_switch_opening", state)
        await hass.async_block_till_done()
    assert update_calls == []
    hass.states.async_set("binary_sensor.wall_switch_opening", STATE_OFF)
    await hass.async_block_till_done()
    assert [c.data for c in update_calls] == [{ATTR_ENTITY_ID: ["light.bedroom_light"]}]
