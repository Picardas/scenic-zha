"""Websocket permission and error code tests through Home Assistant's real http server."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import websocket_api
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.zha_scenes.const import DOMAIN
from custom_components.zha_scenes.dashboard import (
    ERR_NOT_LOADED,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
    MAX_AUTOMATION_CONTROLS,
    MAX_AUTOMATIONS,
)

from .common import ws_error as _error, ws_send as _send, ws_token as _token
from .conftest import ZONE_ID


@pytest.fixture(autouse=True)
async def no_frontend(hass: HomeAssistant) -> None:
    """Run Home Assistant's real http server while keeping frontend mocked."""
    assert await async_setup_component(hass, "http", {})
    hass.config.components.add("frontend")
    hass.data[DATA_EXTRA_MODULE_URL] = UrlManager(lambda *_: None, [])


@pytest.fixture
async def ordinary_user(hass: HomeAssistant, local_auth: Any) -> MockUser:
    """Return a non-admin user who can control all lights."""
    return MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)


@pytest.fixture
async def clients(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    ordinary_user: MockUser,
    hass_read_only_user: MockUser,
) -> dict[str, Any]:
    """Return authenticated websocket clients for admin, ordinary, and read-only users."""
    users = {
        "admin": hass_admin_user,
        "user": ordinary_user,
        "reader": hass_read_only_user,
    }
    return {
        role: await hass_ws_client(hass, await _token(hass, user)) for role, user in users.items()
    }


async def test_config_and_subscribe_allowed_for_all_authenticated_users(
    clients: dict[str, Any],
) -> None:
    """Admin, ordinary, and read-only users can read config, library and subscribe."""
    for role, client in clients.items():
        config_reply = await _send(client, type=f"{DOMAIN}/config")
        assert _error(config_reply) is None, role
        assert len(config_reply["result"]["zones"]) == 1

        library_reply = await _send(client, type=f"{DOMAIN}/library")
        assert _error(library_reply) is None, role
        assert library_reply["result"]["scenes"]

        zone_library_reply = await _send(client, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
        assert _error(zone_library_reply) is None, role
        assert zone_library_reply["result"]["scenes"]

        sub_reply = await _send(client, type=f"{DOMAIN}/subscribe")
        assert _error(sub_reply) is None, role
        event = await client.receive_json()
        assert event["type"] == "event"
        assert event["event"] == {
            "layouts": {},
            "smart_slots": {},
            "zone_scenes": {ZONE_ID: config_reply["result"]["zones"][0]["scenes"]},
            "automations": [],
        }


async def test_claim_dashboard_requires_admin(
    loaded: MockConfigEntry, clients: dict[str, Any]
) -> None:
    """Only admins may claim or release the dashboard creation lock."""
    for role in ("user", "reader"):
        reply = await _send(clients[role], type=f"{DOMAIN}/claim_dashboard")
        assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert loaded.runtime_data.dashboard_added is False

    claim = await _send(clients["admin"], type=f"{DOMAIN}/claim_dashboard")
    assert _error(claim) is None
    assert claim["result"] == {"claimed": True}
    assert loaded.runtime_data.dashboard_added is True

    release = await _send(clients["admin"], type=f"{DOMAIN}/claim_dashboard", release=True)
    assert _error(release) is None
    assert release["result"] == {"claimed": False}
    assert loaded.runtime_data.dashboard_added is False


async def test_set_scenes_permissions(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    clients: dict[str, Any],
) -> None:
    """set_scenes allows admins and users who control the zone light or any member lamp."""
    layout = {"order": ["relax"], "hidden": ["read"]}

    # Read-only user cannot edit layouts.
    reply = await _send(
        clients["reader"], type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=layout
    )
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert loaded.runtime_data.dashboard_layouts == {}

    # Ordinary user can control lights -> allowed.
    reply = await _send(
        clients["user"], type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=layout
    )
    assert _error(reply) is None
    assert reply["result"] is None
    assert loaded.runtime_data.dashboard_layouts[ZONE_ID] == layout

    # User allowed to control ONLY an unrelated light -> unauthorized.
    unrelated = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    unrelated.mock_policy({"entities": {"entity_ids": {"light.other_room": True}}})
    unrelated_ws = await hass_ws_client(hass, await _token(hass, unrelated))
    reply = await _send(unrelated_ws, type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=None)
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED

    # User allowed to control ONLY one member lamp -> allowed.
    lamp_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    lamp_user.mock_policy({"entities": {"entity_ids": {"light.lamp_02": True}}})
    lamp_ws = await hass_ws_client(hass, await _token(hass, lamp_user))
    reply = await _send(lamp_ws, type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=None)
    assert _error(reply) is None
    assert loaded.runtime_data.dashboard_layouts == {}

    # User allowed to control ONLY the zone light entity -> allowed.
    zone_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    zone_user.mock_policy({"entities": {"entity_ids": {"light.zone_group": True}}})
    zone_ws = await hass_ws_client(hass, await _token(hass, zone_user))
    reply = await _send(zone_ws, type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=layout)
    assert _error(reply) is None
    assert loaded.runtime_data.dashboard_layouts[ZONE_ID] == layout


async def test_set_scenes_error_codes(loaded: MockConfigEntry, clients: dict[str, Any]) -> None:
    """set_scenes returns not_found, unknown_scene, too_many, and invalid_format cleanly."""
    admin = clients["admin"]

    # Unknown zone -> not_found.
    reply = await _send(
        admin,
        type=f"{DOMAIN}/set_scenes",
        zone_id="999999",
        scenes={"order": ["relax"], "hidden": []},
    )
    assert _error(reply) == websocket_api.ERR_NOT_FOUND

    # Unknown scene in order, hidden, or more -> unknown_scene.
    for bad_layout in (
        {"order": ["does_not_exist"], "hidden": []},
        {"order": ["relax"], "hidden": ["does_not_exist"]},
        {"order": ["relax"], "hidden": [], "more": ["does_not_exist"]},
    ):
        reply = await _send(admin, type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=bad_layout)
        assert _error(reply) == ERR_UNKNOWN_SCENE

    # Invalid format caught by schema (empty zone_id and non-list order).
    reply = await _send(
        admin, type=f"{DOMAIN}/set_scenes", zone_id="", scenes={"order": [], "hidden": []}
    )
    assert _error(reply) == websocket_api.ERR_INVALID_FORMAT
    reply = await _send(
        admin,
        type=f"{DOMAIN}/set_scenes",
        zone_id=ZONE_ID,
        scenes={"order": "relax", "hidden": []},
    )
    assert _error(reply) == websocket_api.ERR_INVALID_FORMAT

    # Too many layouts blocks adding a new zone layout, while updating/clearing still works.
    manager = loaded.runtime_data
    # Deliberate filler entry so MAX_LAYOUTS=1 hits capacity before ZONE_ID is added.
    manager.set_dashboard_layout("other_zone", {"order": [], "hidden": []})
    with patch("custom_components.zha_scenes.dashboard.MAX_LAYOUTS", 1):
        reply = await _send(
            admin,
            type=f"{DOMAIN}/set_scenes",
            zone_id=ZONE_ID,
            scenes={"order": ["relax"], "hidden": []},
        )
        assert _error(reply) == ERR_TOO_MANY

        manager.set_dashboard_layout("other_zone", None)
        manager.set_dashboard_layout(ZONE_ID, {"order": ["bright"], "hidden": []})
        reply = await _send(
            admin,
            type=f"{DOMAIN}/set_scenes",
            zone_id=ZONE_ID,
            scenes={"order": ["relax"], "hidden": []},
        )
        assert _error(reply) is None
        reply = await _send(admin, type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=None)
        assert _error(reply) is None


async def test_reset_zone_scenes_permissions(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    clients: dict[str, Any],
) -> None:
    """reset_zone_scenes allows admins, ordinary users, and lamp controllers."""
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    zone.effects = ["candle"]

    reply = await _send(clients["reader"], type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert zone.effects == ["candle"]

    unrelated = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    unrelated.mock_policy({"entities": {"entity_ids": {"light.other_room": True}}})
    unrelated_ws = await hass_ws_client(hass, await _token(hass, unrelated))
    reply = await _send(unrelated_ws, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert zone.effects == ["candle"]

    reply = await _send(clients["user"], type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) is None
    assert zone.effects == []
    assert zone.smart_scenes == ["natural_light"]

    zone.effects = ["prism"]
    lamp_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    lamp_user.mock_policy({"entities": {"entity_ids": {"light.lamp_02": True}}})
    lamp_ws = await hass_ws_client(hass, await _token(hass, lamp_user))
    reply = await _send(lamp_ws, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) is None
    assert zone.effects == []

    zone.effects = ["opal"]
    reply = await _send(clients["admin"], type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) is None
    assert zone.effects == []


async def test_set_automations_requires_admin_and_validates_schema(
    loaded: MockConfigEntry, clients: dict[str, Any]
) -> None:
    """set_automations requires admin and enforces strict entity_id, domain and size schemas."""
    valid_payload = [
        {"entity_id": "automation.morning", "controls": ["input_datetime.wake_time"]},
        {"entity_id": "script.bedtime"},
    ]
    for role in ("user", "reader"):
        reply = await _send(
            clients[role], type=f"{DOMAIN}/set_automations", automations=valid_payload
        )
        assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert loaded.runtime_data.dashboard_automations == ()

    admin = clients["admin"]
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
        reply = await _send(admin, type=f"{DOMAIN}/set_automations", automations=bad)
        assert _error(reply) == websocket_api.ERR_INVALID_FORMAT, bad
    assert loaded.runtime_data.dashboard_automations == ()

    ok = await _send(admin, type=f"{DOMAIN}/set_automations", automations=valid_payload)
    assert _error(ok) is None
    assert ok["result"] is None
    assert loaded.runtime_data.dashboard_automations == (
        {"entity_id": "automation.morning", "controls": ["input_datetime.wake_time"]},
        {"entity_id": "script.bedtime", "controls": []},
    )


async def test_commands_return_not_loaded_when_entry_unloaded(
    hass: HomeAssistant, loaded: MockConfigEntry, clients: dict[str, Any]
) -> None:
    """All dashboard and editor commands return not_loaded after the entry unloads."""
    assert await hass.config_entries.async_unload(loaded.entry_id)
    admin = clients["admin"]
    colors = [{"rgb": [255, 100, 50], "brightness": 80}, {"rgb": [50, 100, 255], "brightness": 60}]

    for msg in (
        {"type": f"{DOMAIN}/config"},
        {"type": f"{DOMAIN}/library"},
        {"type": f"{DOMAIN}/subscribe"},
        {"type": f"{DOMAIN}/claim_dashboard"},
        {"type": f"{DOMAIN}/set_scenes", "zone_id": ZONE_ID, "scenes": None},
        {"type": f"{DOMAIN}/set_automations", "automations": []},
        {"type": f"{DOMAIN}/set_zone_scenes", "zone_id": ZONE_ID, "scenes": ["relax"]},
        {"type": f"{DOMAIN}/reset_zone_scenes", "zone_id": ZONE_ID},
        {"type": f"{DOMAIN}/save_palette", "zone_id": ZONE_ID, "name": "Test", "colors": colors},
        {"type": f"{DOMAIN}/delete_palette", "zone_id": ZONE_ID, "palette_id": "custom:a"},
        {"type": f"{DOMAIN}/preview_palette", "zone_id": ZONE_ID, "colors": colors},
        {"type": f"{DOMAIN}/end_preview", "zone_id": ZONE_ID, "restore": False},
        {"type": f"{DOMAIN}/save_captured_scene", "zone_id": ZONE_ID, "name": "Test"},
        {"type": f"{DOMAIN}/delete_captured_scene", "zone_id": ZONE_ID, "scene_key": "captured:1"},
        {
            "type": f"{DOMAIN}/save_effect_settings",
            "zone_id": ZONE_ID,
            "effect_key": "candle",
            "color_preset": 2,
        },
    ):
        reply = await _send(admin, **msg)
        assert _error(reply) == ERR_NOT_LOADED, msg["type"]
