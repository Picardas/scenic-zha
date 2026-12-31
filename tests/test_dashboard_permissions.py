"""Websocket permission and error code tests through Home Assistant's real http server."""

from __future__ import annotations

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
from custom_components.scenic_zha.const import (
    CONF_AUTOMATIONS_LABEL,
    DOMAIN,
    SIGNAL_PLAYBACK_UPDATED,
)
from custom_components.scenic_zha.dashboard_store import MAX_AUTOMATION_ORDER, MAX_LAYOUTS
from custom_components.scenic_zha.dashboard_ws import (
    ERR_INVALID,
    ERR_NOT_LOADED,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
)

from .common import (
    BASIC_SLOTS,
    COLORS_TWO,
    FEATURES_GRADIENT,
    SELECT,
    ZONE_ID,
    ZONE_TWO_ID,
    FakeTransport,
    lamp,
    setup_dimmer_automation,
    setup_two_zones,
    ws_code as _code,
    ws_error as _error,
    ws_ok as _ok,
    ws_send as _send,
    ws_token,
)

_READ_COMMANDS: tuple[dict[str, Any], ...] = (
    {"type": f"{DOMAIN}/config"},
    {"type": f"{DOMAIN}/library"},
    {"type": f"{DOMAIN}/subscribe"},
    {"type": f"{DOMAIN}/ui_options"},
)
_LAMP_COMMANDS: tuple[dict[str, Any], ...] = (
    {"type": f"{DOMAIN}/start_lamp_scene", "scene_key": "relax"},
    {"type": f"{DOMAIN}/set_playing", "playing": False},
    {"type": f"{DOMAIN}/set_lamp_effect", "base": "candle"},
)
_ADMIN_COMMANDS: tuple[dict[str, Any], ...] = (
    {"type": f"{DOMAIN}/claim_dashboard"},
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
        "brightness": 50,
        "speed": 0.5,
        "rgb": [255, 160, 40],
    },
    {"type": f"{DOMAIN}/delete_custom_effect", "zone_id": ZONE_ID, "effect_key": "effect:a"},
    {"type": f"{DOMAIN}/save_palette", "zone_id": ZONE_ID, "name": "Test", "colors": COLORS_TWO},
    {"type": f"{DOMAIN}/delete_palette", "zone_id": ZONE_ID, "palette_id": "custom:a"},
    {
        "type": f"{DOMAIN}/save_smart_scene",
        "zone_id": ZONE_ID,
        "name": "Test Smart",
        "slots": BASIC_SLOTS,
    },
    {"type": f"{DOMAIN}/delete_smart_scene", "zone_id": ZONE_ID, "scene_key": "smart:a"},
    {"type": f"{DOMAIN}/preview_palette", "zone_id": ZONE_ID, "colors": COLORS_TWO},
    {
        "type": f"{DOMAIN}/preview_effect",
        "zone_id": ZONE_ID,
        "base": "candle",
        "brightness": 50,
        "speed": 0.5,
        "rgb": [255, 160, 40],
    },
    {"type": f"{DOMAIN}/end_preview", "zone_id": ZONE_ID, "restore": False},
    {"type": f"{DOMAIN}/save_captured_scene", "zone_id": ZONE_ID, "name": "Test"},
    {"type": f"{DOMAIN}/delete_captured_scene", "zone_id": ZONE_ID, "scene_key": "captured:1"},
)
_LAMP_HEALTH_COMMANDS: tuple[dict[str, Any], ...] = (
    {"type": f"{DOMAIN}/report_lamp_unresponsive"},
    {"type": f"{DOMAIN}/ping_lamp"},
)
_ALL_COMMANDS: tuple[dict[str, Any], ...] = (
    *_READ_COMMANDS,
    *({**msg, "zone_id": ZONE_ID, "entity_id": "light.lamp_01"} for msg in _LAMP_COMMANDS),
    *({**msg, "entity_id": "light.lamp_01"} for msg in _LAMP_HEALTH_COMMANDS),
    *_ADMIN_COMMANDS,
)


async def test_config_and_subscribe_allowed_for_all_authenticated_users(
    hass: HomeAssistant, loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """All authenticated users read config/library/subscribe/ui_options without dropped fields."""
    for client in ws_clients.values():
        config_reply = await _ok(client, "config")
        assert len(config_reply["zones"]) == 1
        zone = config_reply["zones"][0]
        assert "unique_id" not in zone
        assert "has_dynamic" not in zone
        assert zone["lamps"]
        for lamp_row in zone["lamps"]:
            assert "ieee" not in lamp_row
            assert "area_id" not in lamp_row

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
            "zone_scenes": {ZONE_ID: zone["scenes"]},
            "lamp_scenes": {},
            "lamp_effects": {},
            "unresponsive_lamps": [],
            "room_automations": [],
            "switches": [],
            "labelled_plugs": {},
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
    """Admins get config_id; all users get room automation summaries without leaking config_id."""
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
                    "triggers": {"trigger": "time", "at": "22:30:00"},
                    "conditions": [
                        {"condition": "time", "weekday": ["mon", "tue", "wed", "thu", "fri"]}
                    ],
                    "actions": [
                        {"action": "light.turn_on", "target": {"entity_id": "light.zone_group"}}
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
        assert set(rows) == {"automation.living_room_motion", "script.living_room_script"}
        assert rows["automation.living_room_motion"]["summary"] == {
            "kind": "schedule",
            "triggers": [{"kind": "time", "value": "22:30"}],
            "weekdays": ["mon", "tue", "wed", "thu", "fri"],
        }
        if role == "admin":
            assert rows["automation.living_room_motion"]["config_id"] == "living_room_motion_uid"
            assert rows["script.living_room_script"]["config_id"] == "living_room_script"
        else:
            for row in rows.values():
                assert "config_id" not in row


@pytest.mark.parametrize(
    "msg",
    [
        *_ADMIN_COMMANDS,
        {
            "type": f"{DOMAIN}/save_zone_scene",
            "zone_id": ZONE_ID,
            "scene_key": "relax",
            "scope": "global",
            "reset": True,
        },
    ],
    ids=lambda msg: f"{msg['type'].split('/')[1]}{'_global_reset' if msg.get('reset') else ''}",
)
async def test_manage_commands_require_admin(
    loaded: MockConfigEntry, ws_clients: dict[str, Any], msg: dict[str, Any]
) -> None:
    """Admin-only Manage commands (including global reset) are refused for non-admin users."""
    for role in ("user", "reader"):
        assert _error(await _send(ws_clients[role], **msg)) == websocket_api.ERR_UNAUTHORIZED
    assert _error(await _send(ws_clients["admin"], **msg)) != websocket_api.ERR_UNAUTHORIZED


@pytest.mark.parametrize("msg", _LAMP_COMMANDS, ids=lambda msg: msg["type"].split("/")[1])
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

    for entity_id in ("light.other_room", "light.lamp_02"):
        limited = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(
            hass
        )
        limited.mock_policy({"entities": {"entity_ids": {entity_id: True}}})
        client = await hass_ws_client(hass, await ws_token(hass, limited))
        assert _error(await _send(client, **msg)) == websocket_api.ERR_UNAUTHORIZED

    for role in ("user", "admin"):
        assert _error(await _send(ws_clients[role], **msg)) != websocket_api.ERR_UNAUTHORIZED


@pytest.mark.parametrize("msg", _LAMP_HEALTH_COMMANDS, ids=lambda msg: msg["type"].split("/")[1])
async def test_lamp_health_commands_require_light_control(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    ws_clients: dict[str, Any],
    msg: dict[str, Any],
) -> None:
    """Lamp health commands need target light control and return not_found for unknown lights."""
    del loaded, local_auth
    target_msg = {**msg, "entity_id": "light.lamp_01"}
    assert _error(await _send(ws_clients["reader"], **target_msg)) == websocket_api.ERR_UNAUTHORIZED

    limited = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    limited.mock_policy({"entities": {"entity_ids": {"light.lamp_02": True}}})
    client = await hass_ws_client(hass, await ws_token(hass, limited))
    try:
        assert _error(await _send(client, **target_msg)) == websocket_api.ERR_UNAUTHORIZED
    finally:
        await client.close()

    for role in ("user", "admin"):
        assert _error(await _send(ws_clients[role], **target_msg)) is None

    assert (
        _error(await _send(ws_clients["admin"], **{**msg, "entity_id": "light.unknown_lamp"}))
        == websocket_api.ERR_NOT_FOUND
    )


async def test_layout_and_order_validation_errors(
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    entity_registry: er.EntityRegistry,
) -> None:
    """Layout, room order, automation order, and accessory order validate schema and limits."""
    admin = ws_clients["admin"]
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "ord_auto_uid", suggested_object_id="ordered_auto"
    )
    script = entity_registry.async_get_or_create(
        "script", "script", "ord_script_uid", suggested_object_id="ordered_script"
    )
    plug = entity_registry.async_get_or_create(
        "switch", "zha", "ord_plug_uid", suggested_object_id="lamp_plug"
    )

    nf, bad = websocket_api.ERR_NOT_FOUND, websocket_api.ERR_INVALID_FORMAT
    cases: tuple[tuple[str, dict[str, Any], str], ...] = (
        ("set_scenes", {"zone_id": "999999", "scenes": {"order": ["relax"]}}, nf),
        ("set_scenes", {"zone_id": ZONE_ID, "scenes": {"order": ["nope"]}}, ERR_UNKNOWN_SCENE),
        ("set_scenes", {"zone_id": "", "scenes": {"order": []}}, bad),
        ("set_scenes", {"zone_id": ZONE_ID, "scenes": {"order": "relax"}}, bad),
        ("set_scenes", {"zone_id": ZONE_ID, "scenes": {"order": ["relax"], "hidden": []}}, bad),
        ("set_automation_order", {"order": "not-a-list"}, bad),
        ("set_automation_order", {"order": ["light.lamp_01"]}, bad),
        ("set_automation_order", {"order": ["automation.BAD_CASE"]}, bad),
        ("set_automation_order", {"order": ["automation._leading"]}, bad),
        ("set_automation_order", {"order": ["automation.trailing_"]}, bad),
        ("set_automation_order", {"order": ["script.double__underscore"]}, bad),
        ("set_automation_order", {"order": [123]}, bad),
        (
            "set_automation_order",
            {"order": [f"automation.a_{i}" for i in range(MAX_AUTOMATION_ORDER + 1)]},
            bad,
        ),
        ("set_automation_order", {"order": ["automation.missing"]}, nf),
        ("set_zone_accessory_order", {"zone_id": "999999", "order": []}, nf),
        ("set_zone_accessory_order", {"zone_id": ZONE_ID, "order": [script.entity_id]}, bad),
        ("set_zone_accessory_order", {"zone_id": ZONE_ID, "order": ["switch.missing"]}, nf),
        ("set_room_order", {"order": [f"z{i}" for i in range(MAX_LAYOUTS + 1)]}, bad),
    )
    for command, kwargs, expected in cases:
        assert await _code(admin, command, **kwargs) == expected, (command, kwargs)

    assert (
        await _ok(admin, "set_automation_order", order=[script.entity_id, auto.entity_id]) is None
    )
    assert loaded.runtime_data.dashboard_state.automation_order == [
        script.entity_id,
        auto.entity_id,
    ]
    assert await _ok(admin, "set_automation_order", order=[]) is None
    assert loaded.runtime_data.dashboard_state.automation_order == []

    manager = loaded.runtime_data
    manager.dashboard_state.set_layout("other_zone", {"order": []})
    manager.dashboard_state.set_zone_accessory_order("other_zone", [plug.entity_id])
    with patch("custom_components.scenic_zha.dashboard.MAX_LAYOUTS", 1):
        assert (
            await _code(admin, "set_scenes", zone_id=ZONE_ID, scenes={"order": ["relax"]})
            == ERR_TOO_MANY
        )
        assert (
            await _code(admin, "set_zone_accessory_order", zone_id=ZONE_ID, order=[plug.entity_id])
            == ERR_TOO_MANY
        )
        manager.dashboard_state.set_layout("other_zone", None)
        manager.dashboard_state.set_layout(ZONE_ID, {"order": ["bright"]})
        await _ok(admin, "set_scenes", zone_id=ZONE_ID, scenes={"order": ["relax"]})


@pytest.mark.parametrize("msg", _ALL_COMMANDS, ids=lambda msg: msg["type"].split("/")[1])
async def test_commands_return_not_loaded_when_entry_unloaded(
    hass: HomeAssistant, loaded: MockConfigEntry, ws_clients: dict[str, Any], msg: dict[str, Any]
) -> None:
    """All 27 dashboard and editor commands return not_loaded after the entry unloads."""
    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert _error(await _send(ws_clients["admin"], **msg)) == ERR_NOT_LOADED, msg["type"]


@pytest.mark.usefixtures("cleanup_automations")
async def test_switches_config_id_admin_only(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Only admins receive config_id on switch entries in real websocket subscriptions."""
    del loaded
    await setup_dimmer_automation(hass, {"scene_1": "custom:a"}, scene_select=SELECT)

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

    real_build = dashboard.subscribe_payload
    with patch.object(dashboard, "subscribe_payload", wraps=real_build) as spy:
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

        # Floor registry updates invalidate the cache and push to active admin + non-admin clients;
        # user_c then reuses the cached non-admin payload.
        calls_before = spy.call_count
        fr.async_get(hass).async_create("Ground Floor", level=0)
        await hass.async_block_till_done()
        assert spy.call_count == calls_before + 2
        user_c = ws_clients["user"]
        sub_u = await _send(user_c, type=f"{DOMAIN}/subscribe")
        assert sub_u["success"]
        await user_c.receive_json()
        assert spy.call_count == calls_before + 2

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
    async with setup_two_zones(hass, device_registry, entity_registry, transport) as (
        entry,
        zone1_lamps,
        _zone2_lamps,
    ):
        manager = entry.runtime_data
        lamp1 = zone1_lamps[0]
        transport.features[lamp1.ieee] = FEATURES_GRADIENT

        admin = await hass_ws_client(hass, await ws_token(hass, hass_admin_user))
        zone1_light = manager.zone_light_entity_id(manager.zones[ZONE_ID])
        assert zone1_light is not None
        user_z1 = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(
            hass
        )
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
        real_zone_lamps = manager.zone_lamps
        zone_two = manager.zones[ZONE_TWO_ID]
        orig_zone_two_palettes = list(zone_two.palettes)
        zone_two.palettes.append("custom:a")
        try:
            with patch.object(
                manager,
                "zone_lamps",
                side_effect=lambda zone, include_unavailable=False: (
                    [lamp1, *_zone2_lamps]
                    if zone.zone_id == ZONE_TWO_ID
                    else real_zone_lamps(zone, include_unavailable=include_unavailable)
                ),
            ):
                await manager.lamp_controller.async_start_lamp_scene(
                    ZONE_TWO_ID, lamp1.entity_id, "custom:a"
                )
        finally:
            zone_two.palettes = orig_zone_two_palettes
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
        manager.lamp_controller.clear((lamp1.ieee,))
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
