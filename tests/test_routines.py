"""Tests for reading the Scenic-ZHA blueprint automations: which scenes a switch or routine uses."""

from __future__ import annotations

from typing import Any

from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.routines import routine_helpers

from .common import SELECT, setup_blueprint_automations, subscribed, ws_error, ws_events, ws_send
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
        ("dimmer", "replaces", "Living Room Dimmer uses custom:a"),
        ("dimmer", "delete", "Living Room Dimmer uses custom:a"),
        ("tap_dial", "remove", "Dial uses custom:a"),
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
        await _setup_dimmer_automation(hass, {"scene_1": "custom:a"}, scene_select=SELECT)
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
    elif command in ("rename", "replaces"):
        reply = await ws_send(
            admin,
            type=f"{DOMAIN}/save_palette",
            zone_id=ZONE_ID,
            **({"palette_id": "custom:a"} if command == "rename" else {"replaces": "custom:a"}),
            name="Renamed",
            colors=[
                {"rgb": [255, 100, 50], "brightness": 80},
                {"rgb": [50, 100, 255], "brightness": 60},
            ],
        )
    else:
        reply = await ws_send(
            admin, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["custom:b"]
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
    """Subscribe lists each switch with its rooms and scenes; only admins get the config id."""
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
        extra = {"scene_1": "custom:a", "scene_2": "custom:b"} if kind == "dimmer_list" else {}
        await _setup_dimmer_automation(hass, extra, scene_select=SELECT)

    with subscribed(hass) as admin_sub, subscribed(hass, admin=False) as user_sub:
        (admin_switch,) = ws_events(admin_sub)[0]["switches"]
        (user_switch,) = ws_events(user_sub)[0]["switches"]

    assert admin_switch.pop("config_id") is not None
    assert "config_id" not in user_switch
    assert admin_switch == user_switch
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


@pytest.mark.parametrize("wake_time", ["input_datetime.wake", "time.wake"])
async def test_routine_helpers_follow_the_automation_order(
    hass: HomeAssistant, wake_time: str
) -> None:
    """Helpers come in blueprint input order, then order of appearance, then by reference."""
    await setup_blueprint_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake",
                "Wake",
                {
                    "zones": [SELECT],
                    "off_after_helper": "input_number.off_after",
                    "auto_off_helper": "input_boolean.auto_off",
                    "wake_time_helper": wake_time,
                },
            )
        ],
    )
    assert routine_helpers(hass, "automation.wake") == [
        wake_time,
        "input_boolean.auto_off",
        "input_number.off_after",
    ]


async def test_bedtime_routine_helpers_follow_blueprint_order(hass: HomeAssistant) -> None:
    """Bedtime helpers follow _BLUEPRINT_HELPER_INPUTS order."""
    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime",
                "Bedtime",
                {
                    "nightlight_minutes_helper": "input_number.nightlight_minutes",
                    "nightlight_auto_off_helper": "input_boolean.nightlight_auto_off",
                    "use_nightlights_helper": "input_boolean.use_nightlights",
                    "bedtime_helper": "input_datetime.bedtime",
                },
            )
        ],
    )
    assert routine_helpers(hass, "automation.bedtime") == [
        "input_datetime.bedtime",
        "input_boolean.use_nightlights",
        "input_boolean.nightlight_auto_off",
        "input_number.nightlight_minutes",
    ]


async def test_routine_helpers_keep_order_of_appearance(hass: HomeAssistant) -> None:
    """A hand-written automation lists its helpers as written, toggles included."""
    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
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
                }
            ]
        },
    )
    await hass.async_block_till_done()
    # Order of appearance in the config, not type then A-Z (input_select would come first).
    assert routine_helpers(hass, "automation.plain") == [
        "input_select.mode",
        "input_boolean.b",
        "input_number.a",
    ]


async def test_routine_helpers_found_in_old_style_action_list(hass: HomeAssistant) -> None:
    """An automation written with the old `action:` list key still shows its helpers."""
    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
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
                }
            ]
        },
    )
    await hass.async_block_till_done()
    assert routine_helpers(hass, "automation.old") == [
        "input_datetime.when",
        "input_boolean.guest",
        "input_number.wait",
    ]
