"""Websocket permission and error code tests through Home Assistant's real http server."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import patch

from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components import websocket_api
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, floor_registry as fr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.scenic_zha import dashboard
from custom_components.scenic_zha.builtin import STANDARD_SCENES
from custom_components.scenic_zha.const import (
    CONF_AUTOMATIONS_LABEL,
    CONF_SCENE_IMAGES_PATH,
    DOMAIN,
    SIGNAL_PLAYBACK_UPDATED,
)
from custom_components.scenic_zha.dashboard import (
    ERR_INVALID,
    ERR_NOT_LOADED,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
)
from custom_components.scenic_zha.dashboard_store import MAX_AUTOMATION_ORDER, MAX_LAYOUTS
from custom_components.scenic_zha.models import LampScene

from .common import (
    BASIC_SLOTS,
    COLORS_TWO,
    FEATURES_GRADIENT,
    INTEGRATION,
    SELECT,
    ZONE_TWO_ID,
    FakeTransport,
    lamp,
    setup_two_zones,
    ws_code as _code,
    ws_error as _error,
    ws_ok as _ok,
    ws_send as _send,
    ws_token,
)
from .conftest import ZONE_ID
from .test_remote_blueprints import _setup_dimmer_automation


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
            "config_revision": 0,
            "layouts": {},
            "room_order": [ZONE_ID],
            "smart_slots": {},
            "zone_scenes": {ZONE_ID: config_reply["zones"][0]["scenes"]},
            "lamp_scenes": {},
            "lamp_effects": {},
            "room_automations": [],
            "switches": [],
            "automation_order": [],
            "zone_accessory_orders": {},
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
async def test_automations_config_id_admin_only(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    entity_registry: er.EntityRegistry,
) -> None:
    """Admins get config_id on subscribe automations; ordinary and read-only users do not."""
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_AUTOMATIONS_LABEL: "scenic_zha"}
    )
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
                },
                {
                    "id": "overview_routine_uid",
                    "alias": "Overview Routine",
                    "triggers": {"trigger": "sun", "event": "sunset"},
                    "actions": [{"delay": "00:00:05"}],
                },
            ]
        },
    )
    assert await async_setup_component(
        hass,
        "script",
        {
            "script": {
                "living_room_script": {
                    "sequence": {
                        "action": "light.turn_on",
                        "target": {"entity_id": "light.zone_group"},
                    }
                }
            }
        },
    )
    await hass.async_block_till_done()
    for entity_id in (
        "automation.living_room_motion",
        "automation.overview_routine",
        "script.living_room_script",
    ):
        entity_registry.async_update_entity(entity_id, labels={"scenic_zha"})

    for role, client in ws_clients.items():
        await _ok(client, "subscribe")
        event = await client.receive_json()
        assert event["type"] == "event"
        assert "automations" not in event["event"]
        rows = {row["entity_id"]: row for row in event["event"]["room_automations"]}
        assert set(rows) == {
            "automation.living_room_motion",
            "script.living_room_script",
        }
        assert rows["automation.living_room_motion"]["zone_ids"] == [ZONE_ID]
        assert rows["script.living_room_script"]["zone_ids"] == [ZONE_ID]
        if role == "admin":
            assert rows["automation.living_room_motion"]["config_id"] == "living_room_motion_uid"
            assert rows["script.living_room_script"]["config_id"] == "living_room_script"
        else:
            for row in rows.values():
                assert "config_id" not in row


@pytest.mark.usefixtures("cleanup_automations")
async def test_room_automation_summaries_exposed_to_non_admins(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    entity_registry: er.EntityRegistry,
) -> None:
    """Non-admin users receive automation summaries without leaking admin config_id."""
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_AUTOMATIONS_LABEL: "scenic_zha"}
    )
    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
                {
                    "id": "bedtime_summary_uid",
                    "alias": "Evening Shutdown",
                    "triggers": {"trigger": "time", "at": "22:30:00"},
                    "conditions": [
                        {"condition": "time", "weekday": ["mon", "tue", "wed", "thu", "fri"]}
                    ],
                    "actions": [
                        {
                            "action": "light.turn_off",
                            "target": {"entity_id": "light.zone_group"},
                        }
                    ],
                }
            ]
        },
    )
    await hass.async_block_till_done()
    entity_registry.async_update_entity("automation.evening_shutdown", labels={"scenic_zha"})

    for role, client in ws_clients.items():
        await _ok(client, "subscribe")
        event = await client.receive_json()
        row = event["event"]["room_automations"][0]
        assert row["summary"] == {
            "kind": "schedule",
            "triggers": [{"kind": "time", "value": "22:30"}],
            "weekdays": ["mon", "tue", "wed", "thu", "fri"],
        }
        if role == "admin":
            assert row["config_id"] == "bedtime_summary_uid"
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
        {"type": f"{DOMAIN}/set_automation_order", "order": []},
        {"type": f"{DOMAIN}/set_zone_accessory_order", "zone_id": ZONE_ID, "order": []},
        {"type": f"{DOMAIN}/set_scenes", "zone_id": ZONE_ID, "scenes": {"order": []}},
        {"type": f"{DOMAIN}/set_zone_scenes", "zone_id": ZONE_ID, "scenes": ["relax"]},
        {
            "type": f"{DOMAIN}/save_zone_scene",
            "zone_id": ZONE_ID,
            "scene_key": "candle",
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
            "slots": BASIC_SLOTS,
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
        {"type": f"{DOMAIN}/set_lamp_effect", "base": "candle"},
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


async def test_set_automation_order_validation(
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    entity_registry: er.EntityRegistry,
) -> None:
    """set_automation_order enforces schema, registry existence, merge, and empty clear."""
    admin = ws_clients["admin"]
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "ord_auto_uid", suggested_object_id="ordered_auto"
    )
    script = entity_registry.async_get_or_create(
        "script", "script", "ord_script_uid", suggested_object_id="ordered_script"
    )
    bad_orders: list[Any] = [
        "not-a-list",
        ["light.lamp_01"],
        ["not_an_entity"],
        ["automation.BAD_CASE"],
        ["automation._leading"],
        ["automation.trailing_"],
        ["script.double__underscore"],
        [123],
        [f"automation.a_{idx}" for idx in range(MAX_AUTOMATION_ORDER + 1)],
    ]
    for bad in bad_orders:
        assert (
            await _code(admin, "set_automation_order", order=bad)
            == websocket_api.ERR_INVALID_FORMAT
        ), bad
    assert (
        await _code(admin, "set_automation_order", order=["automation.missing"])
        == websocket_api.ERR_NOT_FOUND
    )
    assert loaded.runtime_data.automation_order == ()

    assert (
        await _ok(
            admin,
            "set_automation_order",
            order=[script.entity_id, auto.entity_id],
        )
        is None
    )
    assert loaded.runtime_data.automation_order == (script.entity_id, auto.entity_id)

    assert await _ok(admin, "set_automation_order", order=[]) is None
    assert loaded.runtime_data.automation_order == ()


async def test_set_zone_accessory_order_validation(
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    entity_registry: er.EntityRegistry,
) -> None:
    """set_zone_accessory_order enforces schema, zone, registry existence, and MAX_LAYOUTS."""
    admin = ws_clients["admin"]
    plug = entity_registry.async_get_or_create(
        "switch", "zha", "ord_plug_uid", suggested_object_id="lamp_plug"
    )
    sw = entity_registry.async_get_or_create(
        "automation", "automation", "ord_sw_uid", suggested_object_id="dimmer_sw"
    )
    script = entity_registry.async_get_or_create(
        "script", "script", "ord_sc_uid", suggested_object_id="room_sc"
    )
    assert (
        await _code(admin, "set_zone_accessory_order", zone_id="999999", order=[])
        == websocket_api.ERR_NOT_FOUND
    )
    assert (
        await _code(admin, "set_zone_accessory_order", zone_id=ZONE_ID, order=[script.entity_id])
        == websocket_api.ERR_INVALID_FORMAT
    )
    assert (
        await _code(admin, "set_zone_accessory_order", zone_id=ZONE_ID, order=["switch.missing"])
        == websocket_api.ERR_NOT_FOUND
    )
    assert (
        await _ok(
            admin,
            "set_zone_accessory_order",
            zone_id=ZONE_ID,
            order=[plug.entity_id, sw.entity_id],
        )
        is None
    )
    assert loaded.runtime_data.zone_accessory_orders[ZONE_ID] == (plug.entity_id, sw.entity_id)

    # set_room_order rejects lists longer than MAX_LAYOUTS.
    assert (
        await _code(admin, "set_room_order", order=[f"z{idx}" for idx in range(MAX_LAYOUTS + 1)])
        == websocket_api.ERR_INVALID_FORMAT
    )

    # set_zone_accessory_order enforces MAX_LAYOUTS when inserting a new non-empty zone key.
    manager = loaded.runtime_data
    manager.set_zone_accessory_order(ZONE_ID, [])
    manager.set_zone_accessory_order("other_zone", [plug.entity_id])
    with patch("custom_components.scenic_zha.dashboard.MAX_LAYOUTS", 1):
        assert (
            await _code(
                admin,
                "set_zone_accessory_order",
                zone_id=ZONE_ID,
                order=[plug.entity_id],
            )
            == ERR_TOO_MANY
        )


async def test_commands_return_not_loaded_when_entry_unloaded(
    hass: HomeAssistant, loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """All dashboard and editor commands return not_loaded after the entry unloads."""
    assert await hass.config_entries.async_unload(loaded.entry_id)
    admin = ws_clients["admin"]

    for msg in (
        {"type": f"{DOMAIN}/config"},
        {"type": f"{DOMAIN}/library"},
        {"type": f"{DOMAIN}/subscribe"},
        {"type": f"{DOMAIN}/ui_options"},
        {"type": f"{DOMAIN}/claim_dashboard"},
        {"type": f"{DOMAIN}/set_scenes", "zone_id": ZONE_ID, "scenes": {"order": []}},
        {"type": f"{DOMAIN}/set_room_order", "order": []},
        {"type": f"{DOMAIN}/set_automation_order", "order": []},
        {"type": f"{DOMAIN}/set_zone_accessory_order", "zone_id": ZONE_ID, "order": []},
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
        {
            "type": f"{DOMAIN}/set_lamp_effect",
            "zone_id": ZONE_ID,
            "entity_id": "light.lamp_01",
            "base": "candle",
        },
        {
            "type": f"{DOMAIN}/save_palette",
            "zone_id": ZONE_ID,
            "name": "Test",
            "colors": COLORS_TWO,
        },
        {"type": f"{DOMAIN}/delete_palette", "zone_id": ZONE_ID, "palette_id": "custom:a"},
        {
            "type": f"{DOMAIN}/save_smart_scene",
            "zone_id": ZONE_ID,
            "name": "Test Smart",
            "slots": BASIC_SLOTS,
        },
        {"type": f"{DOMAIN}/delete_smart_scene", "zone_id": ZONE_ID, "scene_key": "smart:a"},
        {"type": f"{DOMAIN}/preview_palette", "zone_id": ZONE_ID, "colors": COLORS_TWO},
        {"type": f"{DOMAIN}/end_preview", "zone_id": ZONE_ID, "restore": False},
        {"type": f"{DOMAIN}/save_captured_scene", "zone_id": ZONE_ID, "name": "Test"},
        {"type": f"{DOMAIN}/delete_captured_scene", "zone_id": ZONE_ID, "scene_key": "captured:1"},
        {
            "type": f"{DOMAIN}/save_zone_scene",
            "zone_id": ZONE_ID,
            "scene_key": "candle",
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


async def test_non_admin_receives_configured_scene_images(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    tmp_path: Path,
) -> None:
    """Ordinary authenticated users receive `/local/...` image URLs when configured."""
    www = tmp_path / "www"
    folder = www / "scenic_zha" / "scenes"
    folder.mkdir(parents=True)
    (folder / "relax.webp").write_bytes(b"webp")
    with patch.object(hass.config, "path", return_value=str(www)):
        hass.config_entries.async_update_entry(
            loaded, options={**loaded.options, CONF_SCENE_IMAGES_PATH: "scenic_zha/scenes"}
        )
        await loaded.runtime_data.async_refresh_scene_images(notify=True)
        await hass.async_block_till_done()

        cfg = await _ok(ws_clients["user"], "config")
        scenes = {s["key"]: s for s in cfg["zones"][0]["scenes"]}
        assert scenes["relax"]["image"].startswith("/local/scenic_zha/scenes/relax.webp?v=")
        lib = await _ok(ws_clients["user"], "library")
        lib_scenes = {s["key"]: s for s in lib["scenes"]}
        assert lib_scenes["relax"]["image"].startswith("/local/scenic_zha/scenes/relax.webp?v=")


@pytest.mark.usefixtures("cleanup_automations")
async def test_switches_config_id_admin_only(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Only admins receive config_id on switch entries in real websocket subscriptions."""
    del loaded
    await _setup_dimmer_automation(hass, {"scene_1": "custom:a"}, scene_select=SELECT)

    for role, client in ws_clients.items():
        await _ok(client, "subscribe")
        event = await client.receive_json()
        assert event["type"] == "event"
        (switch_row,) = event["event"]["switches"]
        assert switch_row["zone_ids"] == [ZONE_ID]
        if role == "admin":
            assert switch_row["config_id"] is not None
        else:
            assert "config_id" not in switch_row


async def test_subscribe_cache_separates_admin_and_cleans_up(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
    hass_ws_client: WebSocketGenerator,
    ws_clients: dict[str, Any],
) -> None:
    """Shared subscribe cache reuses matching role payloads, separates admin, and cleans up."""
    device_registry.async_update_device(group_device.id, area_id="living_room")
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "cache_uid", suggested_object_id="cache_auto"
    )
    entity_registry.async_update_entity(
        auto.entity_id, labels={"scenic_cache"}, area_id="living_room"
    )
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_AUTOMATIONS_LABEL: "scenic_cache"}
    )
    await hass.async_block_till_done()

    admin_a = ws_clients["admin"]
    admin_group = await hass.auth.async_get_group(GROUP_ID_ADMIN)
    admin_b = await hass_ws_client(
        hass, await ws_token(hass, MockUser(groups=[admin_group]).add_to_hass(hass))
    )
    reader = ws_clients["reader"]

    real_build = dashboard._subscribe_payload
    with patch.object(dashboard, "_subscribe_payload", wraps=real_build) as spy:
        sub_a = await _send(admin_a, type=f"{DOMAIN}/subscribe")
        assert sub_a["success"]
        event_a = await admin_a.receive_json()

        sub_b = await _send(admin_b, type=f"{DOMAIN}/subscribe")
        assert sub_b["success"]
        event_b = await admin_b.receive_json()

        sub_r = await _send(reader, type=f"{DOMAIN}/subscribe")
        assert sub_r["success"]
        event_r = await reader.receive_json()

        assert spy.call_count == 2
        assert "config_id" in event_a["event"]["room_automations"][0]
        assert "config_id" in event_b["event"]["room_automations"][0]
        assert "config_id" not in event_r["event"]["room_automations"][0]
        assert dashboard.DATA_SUBSCRIBE_CACHE in hass.data

        # No-op playback signal is deduplicated by _last and sends no duplicate frame.
        async_dispatcher_send(hass, SIGNAL_PLAYBACK_UPDATED)
        await hass.async_block_till_done()
        for client in (admin_a, reader):
            await client.send_json_auto_id({"type": "ping"})
            assert (await client.receive_json())["type"] == "pong"

        # Floor registry updates invalidate the shared subscribe cache without other signals.
        calls_before = spy.call_count
        fr.async_get(hass).async_create("Ground Floor", level=0)
        await hass.async_block_till_done()
        user_c = ws_clients["user"]
        sub_u = await _send(user_c, type=f"{DOMAIN}/subscribe")
        assert sub_u["success"]
        await user_c.receive_json()
        assert spy.call_count == calls_before + 1

        for client, sub in (
            (admin_a, sub_a),
            (admin_b, sub_b),
            (reader, sub_r),
            (user_c, sub_u),
        ):
            await _send(client, type="unsubscribe_events", subscription=sub["id"])

    assert dashboard.DATA_SUBSCRIBE_CACHE not in hass.data
    await admin_b.close()


async def test_set_playing_cross_zone_own_scene_auth_and_roundtrip(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    local_auth: Any,
    transport: FakeTransport,
) -> None:
    """set_playing denies cross-zone Own Scene control and handles real success/not_found."""
    entry, zone1_lamps, zone2_lamps = await setup_two_zones(
        hass, device_registry, entity_registry, transport
    )
    manager = entry.runtime_data
    lamp1 = zone1_lamps[0]
    transport.features[lamp1.ieee] = FEATURES_GRADIENT

    admin = await hass_ws_client(hass, await ws_token(hass, hass_admin_user))
    zone1_light = manager.zone_light_entity_id(manager.zones[ZONE_ID])
    assert zone1_light is not None
    user_z1 = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    user_z1.mock_policy(
        {
            "entities": {
                "entity_ids": {
                    lamp1.entity_id: True,
                    zone1_light: True,
                }
            }
        }
    )
    client_z1 = await hass_ws_client(hass, await ws_token(hass, user_z1))

    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=lambda _hass, zone, **_kwargs: (
            zone1_lamps if zone.zone_id == ZONE_ID else zone2_lamps
        ),
    ):
        # Unknown zone -> not_found.
        assert (
            await _code(
                admin,
                "set_playing",
                zone_id="999999",
                entity_id=lamp1.entity_id,
                playing=False,
            )
            == websocket_api.ERR_NOT_FOUND
        )

        # Own Scene belonging to zone 2 is denied for a user who only controls zone 1's lamp.
        manager._lamp_scenes[lamp1.ieee] = LampScene(ZONE_TWO_ID, "custom:a")
        assert (
            await _code(
                client_z1,
                "set_playing",
                zone_id=ZONE_ID,
                entity_id=lamp1.entity_id,
                playing=False,
            )
            == websocket_api.ERR_UNAUTHORIZED
        )

        # Real start_lamp_scene + set_playing roundtrip succeeds for authorized user.
        manager._lamp_scenes.pop(lamp1.ieee, None)
        assert (
            await _ok(
                client_z1,
                "start_lamp_scene",
                zone_id=ZONE_ID,
                entity_id=lamp1.entity_id,
                scene_key="custom:a",
            )
            is None
        )
        assert (
            await _ok(
                client_z1,
                "set_playing",
                zone_id=ZONE_ID,
                entity_id=lamp1.entity_id,
                playing=False,
            )
            is None
        )
        assert manager._lamp_scenes[lamp1.ieee].paused is True
    await admin.close()
    await client_z1.close()


async def test_set_lamp_effect_authorized_roundtrip(
    loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """Authorized user can start/stop a lamp effect and gets invalid on conflicting colours."""
    user = ws_clients["user"]
    manager = loaded.runtime_data
    lamp_ieee = lamp(1).ieee

    reply = await _ok(
        user, "set_lamp_effect", zone_id=ZONE_ID, entity_id="light.lamp_01", base="candle"
    )
    assert reply is None
    assert manager.lamp_effects == {lamp_ieee: "candle"}
    assert lamp_ieee in manager._active_effect_lamps

    err_code = await _code(
        user,
        "set_lamp_effect",
        zone_id=ZONE_ID,
        entity_id="light.lamp_01",
        base="candle",
        xy=[0.5, 0.4],
        kelvin=2700,
    )
    assert err_code == ERR_INVALID

    reply = await _ok(
        user, "set_lamp_effect", zone_id=ZONE_ID, entity_id="light.lamp_01", base=None
    )
    assert reply is None
    assert manager.lamp_effects == {}
    assert lamp_ieee not in manager._active_effect_lamps


async def test_save_zone_scene_global_and_reset_permissions_and_roundtrip(
    loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """Only admins may save or reset global built-in scene overrides."""
    for role in ("user", "reader"):
        client = ws_clients[role]
        assert (
            await _code(
                client,
                "save_zone_scene",
                zone_id=ZONE_ID,
                scene_key="relax",
                scope="global",
                brightness=45,
            )
            == websocket_api.ERR_UNAUTHORIZED
        )
        assert (
            await _code(
                client,
                "save_zone_scene",
                zone_id=ZONE_ID,
                scene_key="relax",
                scope="global",
                reset=True,
            )
            == websocket_api.ERR_UNAUTHORIZED
        )

    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    assert await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        scope="global",
        brightness=45,
    ) == {"scene_key": "relax"}
    assert manager.has_global_scene_override("relax")
    assert manager.zone_standard_scene(None, STANDARD_SCENES["relax"])[0].brightness == 45.0
    assert await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        scope="global",
        reset=True,
    ) == {"scene_key": "relax"}
    assert not manager.has_global_scene_override("relax")
