"""Tests for reading the Scenic-ZHA blueprint automations: which scenes a switch or routine uses."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.routines import routine_helpers

from .common import (
    COLORS_TWO,
    INTEGRATION,
    SELECT,
    ZONE_TWO_ID,
    FakeTransport,
    setup_blueprint_automations,
    setup_two_zones,
    subscribed,
    ws_error,
    ws_events,
    ws_send,
)
from .conftest import ZONE_ID
from .test_remote_blueprints import (  # noqa: F401
    TAP_DIAL_PATH,
    _setup_dimmer_automation,
    tap_dial,
)

pytestmark = pytest.mark.usefixtures("cleanup_automations")

IN_USE = "scene_in_use"


@pytest.mark.parametrize(
    ("user", "command", "refusal"),
    [
        ("routine", "delete", "Bedtime uses custom:a"),
        ("routine", "rename", "Bedtime uses custom:a"),
        ("dimmer", "rename_builtin", "Living Room Dimmer uses Relax"),
        ("dimmer", "delete", "Living Room Dimmer uses custom:a"),
        ("tap_dial", "remove", "Dial uses custom:a"),
        ("tap_dial", "rename", None),
        ("routine", "remove", None),
    ],
)
async def test_scene_in_use_refusals(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    tap_dial: str,  # noqa: F811
    user: str,
    command: str,
    refusal: str | None,
) -> None:
    """A scene used by a switch or routine can't be deleted, renamed or (switches only) removed."""
    if user == "routine":
        await setup_blueprint_automations(
            hass,
            [
                (
                    "bedtime.yaml",
                    f"{DOMAIN}/bedtime.yaml",
                    "bedtime",
                    "Bedtime",
                    {"nightlight_zones": [SELECT], "nightlight_scene": "custom:a"},
                )
            ],
        )
    elif user == "dimmer":
        scene_target = "relax" if command == "rename_builtin" else "custom:a"
        await _setup_dimmer_automation(hass, {"scene_1": scene_target}, scene_select=SELECT)
    else:
        scene_id = er.async_get(hass).async_get_entity_id(
            "scene", DOMAIN, f"{loaded.runtime_data.zones[ZONE_ID].unique_id}_custom:a"
        )
        inputs = {f"button_{n}_scene": scene_id for n in (1, 2, 3, 4)}
        assert await async_setup_component(
            hass,
            AUTOMATION_DOMAIN,
            {
                AUTOMATION_DOMAIN: [
                    {
                        "alias": "Dial",
                        "use_blueprint": {
                            "path": TAP_DIAL_PATH,
                            "input": {"tap_dial": tap_dial, **inputs},
                        },
                    }
                ]
            },
        )
        await hass.async_block_till_done()

    admin = ws_clients["admin"]
    if command == "delete":
        reply = await ws_send(
            admin, type=f"{DOMAIN}/delete_palette", zone_id=ZONE_ID, palette_id="custom:a"
        )
    elif command == "rename":
        reply = await ws_send(
            admin,
            type=f"{DOMAIN}/save_palette",
            zone_id=ZONE_ID,
            palette_id="custom:a",
            name="Renamed",
            colors=COLORS_TWO,
        )
    elif command == "rename_builtin":
        reply = await ws_send(
            admin,
            type=f"{DOMAIN}/save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="relax",
            name="Evening Relax",
        )
    else:
        reply = await ws_send(
            admin, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["custom:b"]
        )

    assert ws_error(reply) == (IN_USE if refusal else None)
    if refusal:
        assert reply["error"]["message"] == refusal


@pytest.mark.parametrize(
    ("target_zone", "scene_ref", "command", "refusal"),
    [
        ("same", "Sleep Glow", "rename", "Bedtime uses Sleep Glow"),
        ("same", "Savanna sunset", "rename", "Bedtime uses Sleep Glow"),
        ("other", "Sleep Glow", "rename", None),
        ("same", "Sleep Glow", "remove", "Bedtime uses Sleep Glow"),
        ("same", "Savanna sunset", "remove", None),
    ],
)
async def test_builtin_room_custom_name_routine_refusals(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_ws_client: WebSocketGenerator,
    target_zone: str,
    scene_ref: str,
    command: str,
    refusal: str | None,
) -> None:
    """Room-local built-in rename and custom-name-only removal respect targeted routines."""
    entry, _zone1_lamps, _zone2_lamps = await setup_two_zones(
        hass, device_registry, entity_registry, FakeTransport()
    )
    manager = entry.runtime_data
    select_one = entity_registry.async_get_entity_id(
        "select", DOMAIN, manager.zones[ZONE_ID].unique_id
    )
    select_two = entity_registry.async_get_entity_id(
        "select", DOMAIN, manager.zones[ZONE_TWO_ID].unique_id
    )
    assert select_one is not None
    assert select_two is not None

    admin = await hass_ws_client(hass)
    add_reply = await ws_send(
        admin,
        type=f"{DOMAIN}/save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="savanna_sunset",
        name="Sleep Glow",
    )
    assert add_reply["success"] is True

    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime",
                "Bedtime",
                {
                    "nightlight_zones": [select_one if target_zone == "same" else select_two],
                    "nightlight_scene": scene_ref,
                },
            )
        ],
    )

    if command == "rename":
        reply = await ws_send(
            admin,
            type=f"{DOMAIN}/save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="savanna_sunset",
            name="Sunset Renamed",
        )
    else:
        reply = await ws_send(
            admin,
            type=f"{DOMAIN}/set_zone_scenes",
            zone_id=ZONE_ID,
            scenes=["relax", "bright"],
        )

    assert ws_error(reply) == (IN_USE if refusal else None)
    if refusal:
        assert reply["error"]["message"] == refusal


@pytest.mark.parametrize("kind", ["dimmer_list", "dimmer_cycle", "tap_dial"])
async def test_switches_in_subscribe(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    tap_dial: str,  # noqa: F811
    kind: str,
) -> None:
    """Subscribe lists each switch with its rooms, scenes, and admin config_id."""
    manager = loaded.runtime_data
    if kind == "tap_dial":
        scene_id = er.async_get(hass).async_get_entity_id(
            "scene", DOMAIN, f"{manager.zones[ZONE_ID].unique_id}_custom:a"
        )
        inputs = {f"button_{n}_scene": scene_id for n in (1, 2, 3, 4)}
        assert await async_setup_component(
            hass,
            AUTOMATION_DOMAIN,
            {
                AUTOMATION_DOMAIN: [
                    {
                        "id": "dial",
                        "alias": "Dial",
                        "use_blueprint": {
                            "path": TAP_DIAL_PATH,
                            "input": {"tap_dial": tap_dial, **inputs},
                        },
                    }
                ]
            },
        )
        await hass.async_block_till_done()
    else:
        extra = (
            {"scene_1": "custom:a", "scene_2": "Custom:A", "scene_3": "custom:b"}
            if kind == "dimmer_list"
            else {}
        )
        await _setup_dimmer_automation(hass, extra, scene_select=SELECT)

    with subscribed(hass) as admin_sub:
        (admin_switch,) = ws_events(admin_sub)[0]["switches"]

    assert admin_switch.pop("config_id") is not None
    assert admin_switch["kind"] == ("tap_dial" if kind == "tap_dial" else "hue_dimmer")
    assert admin_switch["zone_ids"] == [ZONE_ID]
    scenes = admin_switch["scenes"]
    assert all(scene["zone_id"] == ZONE_ID for scene in scenes)
    if kind == "dimmer_list":
        assert [scene["key"] for scene in scenes] == ["custom:a", "custom:b"]
    elif kind == "tap_dial":
        assert [scene["key"] for scene in scenes] == ["custom:a"] * 4
    else:
        assert [scene["key"] for scene in scenes] == [
            scene.key for scene in manager.zone_ordered_scenes(manager.zones[ZONE_ID])
        ]
    assert all(
        scene["name"] == manager.scene_label(manager.zones[ZONE_ID], scene["key"])
        for scene in scenes
    )


async def test_tap_dial_turn_off_subscribe_and_scoping(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    tap_dial: str,  # noqa: F811
) -> None:
    """Turn-off buttons format labels, keep scene-dial scoping, and discover off-only dials."""
    entry, zone1_lamps, zone2_lamps = await setup_two_zones(
        hass, device_registry, entity_registry, FakeTransport()
    )
    manager = entry.runtime_data
    scene_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{manager.zones[ZONE_ID].unique_id}_relax"
    )
    assert scene_id is not None
    lamp2 = zone2_lamps[0].entity_id
    hass.states.async_set(lamp2, "on", {"friendly_name": "Kitchen Ceiling"})
    hass.states.async_set("light.hall", "on", {"friendly_name": "Hall"})
    hass.states.async_set("switch.hall_plug", "on", {"friendly_name": "Hall Plug"})

    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
                {
                    "id": "dial_mixed",
                    "alias": "Bedroom Dial",
                    "use_blueprint": {
                        "path": TAP_DIAL_PATH,
                        "input": {
                            "tap_dial": tap_dial,
                            "button_1_scene": scene_id,
                            "button_1_turn_off": [lamp2],
                            "button_2_turn_off": [lamp2, "switch.hall_plug"],
                            "button_3_turn_off": [lamp2, "light.hall", "switch.hall_plug"],
                        },
                    },
                },
                {
                    "id": "dial_off_only",
                    "alias": "Off Dial",
                    "use_blueprint": {
                        "path": TAP_DIAL_PATH,
                        "input": {
                            "tap_dial": tap_dial,
                            "button_1_turn_off": [lamp2],
                        },
                    },
                },
            ]
        },
    )
    await hass.async_block_till_done()

    lamps_by_zone = {ZONE_ID: zone1_lamps, ZONE_TWO_ID: zone2_lamps}
    with (
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=lambda _hass, zone, **_kw: lamps_by_zone.get(zone.zone_id, []),
        ),
        subscribed(hass) as sub,
    ):
        by_name = {sw["name"]: sw for sw in ws_events(sub)[0]["switches"]}

    mixed = by_name["Bedroom Dial"]
    assert mixed["zone_ids"] == [ZONE_ID]
    assert mixed["scenes"] == [
        {
            "zone_id": ZONE_ID,
            "key": "relax",
            "name": manager.scene_label(manager.zones[ZONE_ID], "relax"),
            "off": "Kitchen Ceiling",
        },
        {
            "zone_id": None,
            "key": None,
            "kind": "off",
            "name": "Off · Kitchen Ceiling, Hall Plug",
        },
        {
            "zone_id": None,
            "key": None,
            "kind": "off",
            "name": "Off · Kitchen Ceiling +2 more",
        },
        None,
    ]

    off_only = by_name["Off Dial"]
    assert off_only["zone_ids"] == [ZONE_TWO_ID]
    assert off_only["scenes"] == [
        {
            "zone_id": None,
            "key": None,
            "kind": "off",
            "name": "Off · Kitchen Ceiling",
        },
        None,
        None,
        None,
    ]


@pytest.mark.parametrize(
    ("filename", "automation_id", "alias", "inputs", "expected"),
    [
        (
            "wake_up.yaml",
            "wake",
            "Wake",
            {
                "zones": [SELECT],
                "off_after_helper": "input_number.off_after",
                "auto_off_helper": "input_boolean.auto_off",
                "wake_time_helper": "input_datetime.wake",
            },
            ["input_datetime.wake", "input_boolean.auto_off", "input_number.off_after"],
        ),
        (
            "wake_up.yaml",
            "wake",
            "Wake",
            {
                "zones": [SELECT],
                "off_after_helper": "input_number.off_after",
                "auto_off_helper": "input_boolean.auto_off",
                "wake_time_helper": "time.wake",
            },
            ["time.wake", "input_boolean.auto_off", "input_number.off_after"],
        ),
        (
            "bedtime.yaml",
            "bedtime",
            "Bedtime",
            {
                "nightlight_minutes_helper": "input_number.nightlight_minutes",
                "nightlight_auto_off_helper": "input_boolean.nightlight_auto_off",
                "use_nightlights_helper": "input_boolean.use_nightlights",
                "bedtime_helper": "input_datetime.bedtime",
            },
            [
                "input_datetime.bedtime",
                "input_boolean.use_nightlights",
                "input_boolean.nightlight_auto_off",
                "input_number.nightlight_minutes",
            ],
        ),
        (
            "coming_home.yaml",
            "coming_home",
            "Coming Home",
            {
                "late_start_helper": "input_datetime.late_start",
                "fade_in_helper": "input_number.fade_in",
                "sunset_minutes_helper": "input_number.sunset_lead",
            },
            [
                "input_number.sunset_lead",
                "input_number.fade_in",
                "input_datetime.late_start",
            ],
        ),
    ],
    ids=["wake_input_datetime", "wake_time", "bedtime", "coming_home"],
)
async def test_blueprint_routine_helpers_order(
    hass: HomeAssistant,
    filename: str,
    automation_id: str,
    alias: str,
    inputs: dict[str, Any],
    expected: list[str],
) -> None:
    """Blueprint helpers follow _BLUEPRINT_HELPER_INPUTS order."""
    await setup_blueprint_automations(
        hass, [(filename, f"{DOMAIN}/{filename}", automation_id, alias, inputs)]
    )
    assert routine_helpers(hass, f"automation.{automation_id}") == expected


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        (
            {
                "id": "plain",
                "alias": "Plain",
                "triggers": {"trigger": "state", "entity_id": "input_select.mode"},
                "actions": [
                    {
                        "action": "input_boolean.turn_on",
                        "target": {"entity_id": "input_boolean.b"},
                    },
                    {
                        "action": "input_number.set_value",
                        "target": {"entity_id": "input_number.a"},
                    },
                ],
            },
            ["input_select.mode", "input_boolean.b", "input_number.a"],
        ),
        (
            {
                "id": "old",
                "alias": "Old",
                "trigger": {"platform": "time", "at": "input_datetime.when"},
                "action": [
                    {
                        "service": "input_boolean.turn_off",
                        "target": {"entity_id": "input_boolean.guest"},
                    },
                    {
                        "service": "input_number.set_value",
                        "target": {"entity_id": "input_number.wait"},
                        "data": {"value": 5},
                    },
                ],
            },
            ["input_datetime.when", "input_boolean.guest", "input_number.wait"],
        ),
    ],
    ids=["triggers_actions", "legacy_trigger_action"],
)
async def test_handwritten_routine_helpers_order(
    hass: HomeAssistant, config: dict[str, Any], expected: list[str]
) -> None:
    """Hand-written automations (new or legacy keys) list helpers in order of appearance."""
    assert await async_setup_component(hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: [config]})
    await hass.async_block_till_done()
    assert routine_helpers(hass, f"automation.{config['id']}") == expected


@pytest.mark.parametrize(
    ("late_night_mode", "expect_refusal"),
    [
        ("scene", True),
        ("same", False),
        ("skip", False),
    ],
)
async def test_coming_home_late_scene_in_use_refusal(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    late_night_mode: str,
    expect_refusal: bool,
) -> None:
    """late_scene blocks deletion only when late_night_mode is scene."""
    await setup_blueprint_automations(
        hass,
        [
            (
                "coming_home.yaml",
                f"{DOMAIN}/coming_home.yaml",
                "coming_home",
                "Coming Home",
                {
                    "zones": [SELECT],
                    "scene": "relax",
                    "late_night_mode": late_night_mode,
                    "late_scene": "custom:a",
                },
            )
        ],
    )
    reply = await ws_send(
        ws_clients["admin"],
        type=f"{DOMAIN}/delete_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
    )
    assert ws_error(reply) == (IN_USE if expect_refusal else None)
    if expect_refusal:
        assert reply["error"]["message"] == "Coming Home uses custom:a"
