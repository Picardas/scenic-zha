"""Websocket permission and error code tests through Home Assistant's real http server."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import websocket_api
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.dashboard import (
    ERR_NOT_LOADED,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
)
from custom_components.scenic_zha.dashboard_store import MAX_AUTOMATION_CONTROLS, MAX_AUTOMATIONS

from .common import (
    ws_code as _code,
    ws_error as _error,
    ws_ok as _ok,
    ws_send as _send,
    ws_token,
)
from .conftest import ZONE_ID


async def test_config_and_subscribe_allowed_for_all_authenticated_users(
    hass: HomeAssistant, loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """Admin, ordinary, and read-only users can read config, library and subscribe."""
    for client in ws_clients.values():
        config_reply = await _ok(client, "config")
        assert len(config_reply["zones"]) == 1

        assert (await _ok(client, "library"))["scenes"]

        assert (await _ok(client, "library", zone_id=ZONE_ID))["scenes"]

        await _ok(client, "subscribe")
        event = await client.receive_json()
        assert event["type"] == "event"
        assert event["event"] == {
            "layouts": {},
            "room_order": [ZONE_ID],
            "smart_slots": {},
            "zone_scenes": {ZONE_ID: config_reply["zones"][0]["scenes"]},
            "lamp_scenes": {},
            "automations": [],
            "switches": [],
            "room_automations": [],
        }

        await _ok(client, "ui_options")
        ui_event = await client.receive_json()
        assert ui_event["type"] == "event"
        assert ui_event["event"] == {
            "recolour_light_cards": False,
            "redirect_overview_lights": False,
            "dashboard_path": None,
        }


@pytest.mark.usefixtures("cleanup_automations")
async def test_room_automations_config_id_admin_only(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
) -> None:
    """Admins get room_automations config_id; non-admin and read-only users do not."""
    del device_registry, entity_registry, group_device
    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
                {
                    "id": "living_room_motion_uid",
                    "alias": "Living Room Motion",
                    "triggers": {"trigger": "state", "entity_id": "binary_sensor.motion"},
                    "actions": [
                        {
                            "action": "light.turn_on",
                            "target": {"entity_id": "light.zone_group"},
                        }
                    ],
                }
            ]
        },
    )
    await hass.async_block_till_done()

    for role, client in ws_clients.items():
        await _ok(client, "subscribe")
        event = await client.receive_json()
        assert event["type"] == "event"
        (row,) = event["event"]["room_automations"]
        assert row["entity_id"] == "automation.living_room_motion"
        assert row["zone_ids"] == [ZONE_ID]
        assert row["light_entity_ids"] == []
        if role == "admin":
            assert row["config_id"] == "living_room_motion_uid"
        else:
            assert "config_id" not in row


async def test_claim_dashboard_requires_admin(
    loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """Only admins may claim or release the dashboard creation lock."""
    for role in ("user", "reader"):
        assert await _code(ws_clients[role], "claim_dashboard") == websocket_api.ERR_UNAUTHORIZED
    assert loaded.runtime_data.dashboard_added is False

    assert await _ok(ws_clients["admin"], "claim_dashboard") == {"claimed": True}
    assert loaded.runtime_data.dashboard_added is True

    assert await _ok(ws_clients["admin"], "claim_dashboard", release=True) == {"claimed": False}
    assert loaded.runtime_data.dashboard_added is False


@pytest.mark.parametrize(
    "msg",
    [
        {"type": f"{DOMAIN}/set_room_order", "order": []},
        {"type": f"{DOMAIN}/set_scenes", "zone_id": ZONE_ID, "scenes": {"order": []}},
        {"type": f"{DOMAIN}/set_zone_scenes", "zone_id": ZONE_ID, "scenes": ["relax"]},
        {
            "type": f"{DOMAIN}/save_effect_settings",
            "zone_id": ZONE_ID,
            "effect_key": "candle",
            "speed": 0.4,
        },
        {
            "type": f"{DOMAIN}/save_custom_effect",
            "zone_id": ZONE_ID,
            "base": "candle",
            "name": "Test effect",
            "speed": 0.5,
            "rgb": [255, 160, 40],
        },
        {"type": f"{DOMAIN}/delete_custom_effect", "zone_id": ZONE_ID, "effect_key": "effect:a"},
        {
            "type": f"{DOMAIN}/save_palette",
            "zone_id": ZONE_ID,
            "name": "Test",
            "colors": [{"rgb": [255, 100, 50], "brightness": 80}],
        },
        {"type": f"{DOMAIN}/delete_palette", "zone_id": ZONE_ID, "palette_id": "custom:a"},
        {
            "type": f"{DOMAIN}/save_smart_scene",
            "zone_id": ZONE_ID,
            "name": "Test Smart",
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 20, "minute": 0},
            ],
        },
        {"type": f"{DOMAIN}/delete_smart_scene", "zone_id": ZONE_ID, "scene_key": "smart:a"},
        {
            "type": f"{DOMAIN}/preview_palette",
            "zone_id": ZONE_ID,
            "colors": [{"rgb": [255, 100, 50], "brightness": 80}],
        },
        {
            "type": f"{DOMAIN}/preview_effect",
            "zone_id": ZONE_ID,
            "base": "candle",
            "speed": 0.5,
            "rgb": [255, 160, 40],
        },
        {"type": f"{DOMAIN}/end_preview", "zone_id": ZONE_ID, "restore": False},
        {"type": f"{DOMAIN}/save_captured_scene", "zone_id": ZONE_ID, "name": "Test"},
        {"type": f"{DOMAIN}/delete_captured_scene", "zone_id": ZONE_ID, "scene_key": "captured:1"},
    ],
    ids=lambda msg: msg["type"].split("/")[1],
)
async def test_manage_commands_require_admin(
    loaded: MockConfigEntry, ws_clients: dict[str, Any], msg: dict[str, Any]
) -> None:
    """Admin-only Manage commands are refused for non-admin users."""
    for role in ("user", "reader"):
        assert _error(await _send(ws_clients[role], **msg)) == websocket_api.ERR_UNAUTHORIZED
    # Admins pass the permission check; some payloads then fail on missing state.
    assert _error(await _send(ws_clients["admin"], **msg)) != websocket_api.ERR_UNAUTHORIZED


@pytest.mark.parametrize(
    "msg",
    [
        {"type": f"{DOMAIN}/start_lamp_scene", "scene_key": "relax"},
        {"type": f"{DOMAIN}/set_playing", "playing": False},
    ],
    ids=lambda msg: msg["type"].split("/")[1],
)
async def test_lamp_commands_require_room_control(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    ws_clients: dict[str, Any],
    msg: dict[str, Any],
) -> None:
    """Own Scene commands need control of the room and of the light."""
    msg = {**msg, "zone_id": ZONE_ID, "entity_id": "light.lamp_01"}
    assert _error(await _send(ws_clients["reader"], **msg)) == websocket_api.ERR_UNAUTHORIZED

    # control of an unrelated light only: refused for the room
    unrelated = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    unrelated.mock_policy({"entities": {"entity_ids": {"light.other_room": True}}})
    client = await hass_ws_client(hass, await ws_token(hass, unrelated))
    assert _error(await _send(client, **msg)) == websocket_api.ERR_UNAUTHORIZED

    # control of another light of the room, but not of this one: refused for the light
    other_lamp = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    other_lamp.mock_policy({"entities": {"entity_ids": {"light.lamp_02": True}}})
    client = await hass_ws_client(hass, await ws_token(hass, other_lamp))
    assert _error(await _send(client, **msg)) == websocket_api.ERR_UNAUTHORIZED

    # a user who controls the light passes the check
    assert _error(await _send(ws_clients["user"], **msg)) != websocket_api.ERR_UNAUTHORIZED


async def test_set_scenes_error_codes(loaded: MockConfigEntry, ws_clients: dict[str, Any]) -> None:
    """set_scenes returns not_found, unknown_scene, too_many, and invalid_format cleanly."""
    admin = ws_clients["admin"]

    # Unknown zone -> not_found.
    assert (
        await _code(admin, "set_scenes", zone_id="999999", scenes={"order": ["relax"]})
        == websocket_api.ERR_NOT_FOUND
    )

    # Unknown scene in order -> unknown_scene.
    assert (
        await _code(admin, "set_scenes", zone_id=ZONE_ID, scenes={"order": ["does_not_exist"]})
        == ERR_UNKNOWN_SCENE
    )

    # Invalid format caught by schema (empty zone_id, non-list order, removed hidden key).
    assert (
        await _code(admin, "set_scenes", zone_id="", scenes={"order": []})
        == websocket_api.ERR_INVALID_FORMAT
    )
    assert (
        await _code(admin, "set_scenes", zone_id=ZONE_ID, scenes={"order": "relax"})
        == websocket_api.ERR_INVALID_FORMAT
    )
    assert (
        await _code(admin, "set_scenes", zone_id=ZONE_ID, scenes={"order": ["relax"], "hidden": []})
        == websocket_api.ERR_INVALID_FORMAT
    )

    # Too many layouts blocks adding a new zone layout, while updating one still works.
    manager = loaded.runtime_data
    # Deliberate filler entry so MAX_LAYOUTS=1 hits capacity before ZONE_ID is added.
    manager.set_dashboard_layout("other_zone", {"order": []})
    with patch("custom_components.scenic_zha.dashboard.MAX_LAYOUTS", 1):
        assert (
            await _code(admin, "set_scenes", zone_id=ZONE_ID, scenes={"order": ["relax"]})
            == ERR_TOO_MANY
        )

        manager.set_dashboard_layout("other_zone", None)
        manager.set_dashboard_layout(ZONE_ID, {"order": ["bright"]})
        await _ok(admin, "set_scenes", zone_id=ZONE_ID, scenes={"order": ["relax"]})


async def test_set_automations_requires_admin_and_validates_schema(
    loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """set_automations requires admin and enforces strict entity_id, domain and size schemas."""
    valid_payload = [
        {"entity_id": "automation.morning", "controls": ["input_datetime.wake_time"]},
        {"entity_id": "script.bedtime"},
    ]
    for role in ("user", "reader"):
        assert (
            await _code(ws_clients[role], "set_automations", automations=valid_payload)
            == websocket_api.ERR_UNAUTHORIZED
        )
    assert loaded.runtime_data.dashboard_automations == ()

    admin = ws_clients["admin"]
    bad_payloads: list[Any] = [
        "not-a-list",
        [{"entity_id": "light.foo"}],
        [{"entity_id": "not_an_entity"}],
        [{"entity_id": "automation.BAD_CASE"}],
        [{"entity_id": 123}],
        [{"entity_id": True}],
        [{"controls": []}],
        [{"entity_id": "automation.ok", "config_id": "x"}],
        [{"entity_id": "automation.ok", "controls": ["automation.foo"]}],
        [{"entity_id": "automation.ok", "controls": ["light.foo"]}],
        [{"entity_id": "automation.ok", "controls": ["script.foo"]}],
        [{"entity_id": "automation.ok", "controls": ["not_an_entity"]}],
        [{"entity_id": "automation.ok", "controls": [True]}],
        [{"entity_id": "automation.ok", "controls": "input_boolean.x"}],
        [{"entity_id": f"automation.a_{idx}"} for idx in range(MAX_AUTOMATIONS + 1)],
        [
            {
                "entity_id": "automation.too_many_controls",
                "controls": [
                    f"input_boolean.ctrl_{idx}" for idx in range(MAX_AUTOMATION_CONTROLS + 1)
                ],
            }
        ],
    ]
    for bad in bad_payloads:
        assert (
            await _code(admin, "set_automations", automations=bad)
            == websocket_api.ERR_INVALID_FORMAT
        ), bad
    assert loaded.runtime_data.dashboard_automations == ()

    assert await _ok(admin, "set_automations", automations=valid_payload) is None
    assert loaded.runtime_data.dashboard_automations == (
        {"entity_id": "automation.morning", "controls": ["input_datetime.wake_time"]},
        {"entity_id": "script.bedtime", "controls": []},
    )


async def test_commands_return_not_loaded_when_entry_unloaded(
    hass: HomeAssistant, loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """All dashboard and editor commands return not_loaded after the entry unloads."""
    assert await hass.config_entries.async_unload(loaded.entry_id)
    admin = ws_clients["admin"]
    colors = [{"rgb": [255, 100, 50], "brightness": 80}, {"rgb": [50, 100, 255], "brightness": 60}]

    for msg in (
        {"type": f"{DOMAIN}/config"},
        {"type": f"{DOMAIN}/library"},
        {"type": f"{DOMAIN}/subscribe"},
        {"type": f"{DOMAIN}/ui_options"},
        {"type": f"{DOMAIN}/claim_dashboard"},
        {"type": f"{DOMAIN}/set_scenes", "zone_id": ZONE_ID, "scenes": {"order": []}},
        {"type": f"{DOMAIN}/set_automations", "automations": []},
        {"type": f"{DOMAIN}/set_room_order", "order": []},
        {"type": f"{DOMAIN}/set_zone_scenes", "zone_id": ZONE_ID, "scenes": ["relax"]},
        {
            "type": f"{DOMAIN}/start_lamp_scene",
            "zone_id": ZONE_ID,
            "entity_id": "light.lamp_01",
            "scene_key": "relax",
        },
        {
            "type": f"{DOMAIN}/set_playing",
            "zone_id": ZONE_ID,
            "entity_id": "light.lamp_01",
            "playing": False,
        },
        {"type": f"{DOMAIN}/save_palette", "zone_id": ZONE_ID, "name": "Test", "colors": colors},
        {"type": f"{DOMAIN}/delete_palette", "zone_id": ZONE_ID, "palette_id": "custom:a"},
        {
            "type": f"{DOMAIN}/save_smart_scene",
            "zone_id": ZONE_ID,
            "name": "Test Smart",
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 20, "minute": 0},
            ],
        },
        {"type": f"{DOMAIN}/delete_smart_scene", "zone_id": ZONE_ID, "scene_key": "smart:a"},
        {"type": f"{DOMAIN}/preview_palette", "zone_id": ZONE_ID, "colors": colors},
        {"type": f"{DOMAIN}/end_preview", "zone_id": ZONE_ID, "restore": False},
        {"type": f"{DOMAIN}/save_captured_scene", "zone_id": ZONE_ID, "name": "Test"},
        {"type": f"{DOMAIN}/delete_captured_scene", "zone_id": ZONE_ID, "scene_key": "captured:1"},
        {
            "type": f"{DOMAIN}/save_effect_settings",
            "zone_id": ZONE_ID,
            "effect_key": "candle",
            "speed": 0.4,
        },
        {
            "type": f"{DOMAIN}/save_custom_effect",
            "zone_id": ZONE_ID,
            "base": "candle",
            "name": "Test effect",
            "brightness": 50,
            "speed": 0.5,
            "rgb": [255, 160, 40],
        },
        {"type": f"{DOMAIN}/delete_custom_effect", "zone_id": ZONE_ID, "effect_key": "effect:a"},
        {
            "type": f"{DOMAIN}/preview_effect",
            "zone_id": ZONE_ID,
            "base": "candle",
            "brightness": 50,
            "speed": 0.5,
            "rgb": [255, 160, 40],
        },
    ):
        reply = await _send(admin, **msg)
        assert _error(reply) == ERR_NOT_LOADED, msg["type"]
