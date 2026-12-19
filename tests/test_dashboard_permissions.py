"""Websocket permission and error code tests through Home Assistant's real http server."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.zha_scenes.const import CONF_DEFAULT_SCENES, CONF_ZONES, DOMAIN
from custom_components.zha_scenes.dashboard import (
    ERR_NOT_LOADED,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
)
from custom_components.zha_scenes.dashboard_store import MAX_AUTOMATION_CONTROLS, MAX_AUTOMATIONS
from custom_components.zha_scenes.engine import CAPTURED_SCENE_IDS
from custom_components.zha_scenes.manager import ZhaScenesManager
from custom_components.zha_scenes.models import (
    DEFAULT_ZONE_SCENES,
    CapturedScene,
    EffectScene,
    Lamp,
    Palette,
    PaletteColor,
    PaletteSource,
    ZoneConfig,
)

from .common import (
    BASIC_SLOTS,
    COLORS_TWO,
    ZONE_TWO_ID,
    FakeTransport,
    lamp,
    palette,
    setup_two_zones as _setup_two_zones,
    ws_error as _error,
    ws_send as _send,
    ws_token as _token,
)
from .conftest import INTEGRATION, ZONE_ID


async def test_config_and_subscribe_allowed_for_all_authenticated_users(
    hass: HomeAssistant, loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """Admin, ordinary, and read-only users can read config, library and subscribe."""
    for role, client in ws_clients.items():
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
            "room_order": [ZONE_ID],
            "smart_slots": {},
            "zone_scenes": {ZONE_ID: config_reply["result"]["zones"][0]["scenes"]},
            "automations": [],
            "switches": [],
            "default_scenes": list(DEFAULT_ZONE_SCENES),
        }

    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_DEFAULT_SCENES: ["relax", "candle"]}
    )
    assert _error(await _send(ws_clients["admin"], type=f"{DOMAIN}/subscribe")) is None
    assert (await ws_clients["admin"].receive_json())["event"]["default_scenes"] == [
        "relax",
        "candle",
    ]


async def test_claim_dashboard_requires_admin(
    loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """Only admins may claim or release the dashboard creation lock."""
    for role in ("user", "reader"):
        reply = await _send(ws_clients[role], type=f"{DOMAIN}/claim_dashboard")
        assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert loaded.runtime_data.dashboard_added is False

    claim = await _send(ws_clients["admin"], type=f"{DOMAIN}/claim_dashboard")
    assert _error(claim) is None
    assert claim["result"] == {"claimed": True}
    assert loaded.runtime_data.dashboard_added is True

    release = await _send(ws_clients["admin"], type=f"{DOMAIN}/claim_dashboard", release=True)
    assert _error(release) is None
    assert release["result"] == {"claimed": False}
    assert loaded.runtime_data.dashboard_added is False


@pytest.mark.parametrize(
    "msg",
    [{"type": f"{DOMAIN}/set_room_order", "order": []}],
    ids=lambda msg: msg["type"].split("/")[1],
)
async def test_manage_commands_require_admin(
    loaded: MockConfigEntry, ws_clients: dict[str, Any], msg: dict[str, Any]
) -> None:
    """Admin-only Manage commands are refused for non-admin users."""
    for role in ("user", "reader"):
        assert _error(await _send(ws_clients[role], **msg)) == websocket_api.ERR_UNAUTHORIZED
    assert _error(await _send(ws_clients["admin"], **msg)) is None


async def test_set_scenes_permissions(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    ws_clients: dict[str, Any],
) -> None:
    """set_scenes allows admins and users who control the zone light or any member lamp."""
    layout = {"order": ["relax"], "hidden": ["read"]}

    # Read-only user cannot edit layouts.
    reply = await _send(
        ws_clients["reader"], type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=layout
    )
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert loaded.runtime_data.dashboard_layouts == {}

    # Ordinary user can control lights -> allowed.
    reply = await _send(
        ws_clients["user"], type=f"{DOMAIN}/set_scenes", zone_id=ZONE_ID, scenes=layout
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


async def test_set_scenes_error_codes(loaded: MockConfigEntry, ws_clients: dict[str, Any]) -> None:
    """set_scenes returns not_found, unknown_scene, too_many, and invalid_format cleanly."""
    admin = ws_clients["admin"]

    # Unknown zone -> not_found.
    reply = await _send(
        admin,
        type=f"{DOMAIN}/set_scenes",
        zone_id="999999",
        scenes={"order": ["relax"], "hidden": []},
    )
    assert _error(reply) == websocket_api.ERR_NOT_FOUND

    # Unknown scene in order or hidden -> unknown_scene.
    for bad_layout in (
        {"order": ["does_not_exist"], "hidden": []},
        {"order": ["relax"], "hidden": ["does_not_exist"]},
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
    ws_clients: dict[str, Any],
) -> None:
    """reset_zone_scenes allows admins, ordinary users, and lamp controllers."""
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    zone.effects = ["candle"]

    reply = await _send(ws_clients["reader"], type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert zone.effects == ["candle"]

    unrelated = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    unrelated.mock_policy({"entities": {"entity_ids": {"light.other_room": True}}})
    unrelated_ws = await hass_ws_client(hass, await _token(hass, unrelated))
    reply = await _send(unrelated_ws, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert zone.effects == ["candle"]

    reply = await _send(ws_clients["user"], type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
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
    reply = await _send(ws_clients["admin"], type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) is None
    assert zone.effects == []


async def test_set_automations_requires_admin_and_validates_schema(
    loaded: MockConfigEntry, ws_clients: dict[str, Any]
) -> None:
    """set_automations requires admin and enforces strict entity_id, domain and size schemas."""
    valid_payload = [
        {"entity_id": "automation.morning", "controls": ["input_datetime.wake_time"]},
        {"entity_id": "script.bedtime"},
    ]
    for role in ("user", "reader"):
        reply = await _send(
            ws_clients[role], type=f"{DOMAIN}/set_automations", automations=valid_payload
        )
        assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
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
        {"type": f"{DOMAIN}/claim_dashboard"},
        {"type": f"{DOMAIN}/set_scenes", "zone_id": ZONE_ID, "scenes": None},
        {"type": f"{DOMAIN}/set_automations", "automations": []},
        {"type": f"{DOMAIN}/set_room_order", "order": []},
        {"type": f"{DOMAIN}/set_zone_scenes", "zone_id": ZONE_ID, "scenes": ["relax"]},
        {"type": f"{DOMAIN}/reset_zone_scenes", "zone_id": ZONE_ID},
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


async def test_captured_scene_and_effect_settings_permissions(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    ws_clients: dict[str, Any],
) -> None:
    """Captured scene and effect settings commands enforce zone control before existence."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    zone = loaded.runtime_data.zones[ZONE_ID]

    assert (
        _error(
            await _send(
                reader,
                type=f"{DOMAIN}/save_captured_scene",
                zone_id=ZONE_ID,
                name="Denied",
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    zone.captured_scenes = [
        CapturedScene(
            key=f"captured:{CAPTURED_SCENE_IDS.start}",
            name="Saved",
            scene_id=CAPTURED_SCENE_IDS.start,
            lamps={},
        )
    ]
    # Read-only user cannot delete captured scenes (permission checked before scene existence).
    for target_key in (zone.captured_scenes[0].key, "captured:missing"):
        assert (
            _error(
                await _send(
                    reader,
                    type=f"{DOMAIN}/delete_captured_scene",
                    zone_id=ZONE_ID,
                    scene_key=target_key,
                )
            )
            == websocket_api.ERR_UNAUTHORIZED
        )

    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["candle", "enchant", "relax"],
            )
        )
        is None
    )
    assert (
        _error(
            await _send(
                reader,
                type=f"{DOMAIN}/save_effect_settings",
                zone_id=ZONE_ID,
                effect_key="candle",
                speed=0.4,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    other = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    other.mock_policy({"entities": {"entity_ids": {"light.unrelated": True}}})
    other_ws = await hass_ws_client(hass, await _token(hass, other))
    assert (
        _error(
            await _send(
                other_ws,
                type=f"{DOMAIN}/save_effect_settings",
                zone_id=ZONE_ID,
                effect_key="candle",
                speed=0.4,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(
                reader,
                type=f"{DOMAIN}/preview_effect",
                zone_id=ZONE_ID,
                base="candle",
                brightness=50,
                speed=0.5,
                rgb=[255, 160, 40],
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(
                other_ws,
                type=f"{DOMAIN}/preview_effect",
                zone_id=ZONE_ID,
                base="candle",
                brightness=50,
                speed=0.5,
                rgb=[255, 160, 40],
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(
                reader,
                type=f"{DOMAIN}/save_custom_effect",
                zone_id=ZONE_ID,
                base="candle",
                name="Denied",
                brightness=50,
                speed=0.5,
                rgb=[255, 160, 40],
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )


async def test_custom_effect_multi_zone_all_zones_and_unassigned_permissions(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
) -> None:
    """Custom effect edits, deletes, apply_to_all_zones and unassigned attaches enforce auth."""
    entry, _l1, _l2 = await _setup_two_zones(hass, device_registry, entity_registry, transport)
    manager: ZhaScenesManager = entry.runtime_data
    zone1_id = str(next(iter(manager.zones)))
    zone2_id = ZONE_TWO_ID
    shared_effect = EffectScene(
        key="effect:shared1",
        base="fire",
        xy=(0.58, 0.38),
        brightness=80.0,
        speed=0.5,
        name="Shared fire",
        preset=1,
        source=PaletteSource.CUSTOM,
    )
    unassigned_effect = EffectScene(
        key="effect:orphan1",
        base="candle",
        mireds=500,
        brightness=50.0,
        speed=0.5,
        name="Orphan candle",
        preset=1,
        source=PaletteSource.CUSTOM,
    )
    manager.effects[shared_effect.key] = shared_effect
    manager.effects[unassigned_effect.key] = unassigned_effect
    manager.zones[zone1_id].effects = [shared_effect.key]
    manager.zones[zone2_id].effects = [shared_effect.key]

    partial = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    partial.mock_policy({"entities": {"entity_ids": {"light.zone_one": True}}})
    partial_ws = await hass_ws_client(hass, await _token(hass, partial))

    for bad_msg in (
        {
            "type": f"{DOMAIN}/save_custom_effect",
            "zone_id": zone1_id,
            "effect_key": shared_effect.key,
            "base": "fire",
            "name": "Hijack",
            "brightness": 80,
            "speed": 0.5,
            "xy": [0.58, 0.38],
        },
        {
            "type": f"{DOMAIN}/save_custom_effect",
            "zone_id": zone1_id,
            "base": "candle",
            "name": "Everywhere",
            "brightness": 50,
            "speed": 0.5,
            "rgb": [255, 160, 40],
            "apply_to_all_zones": True,
        },
        {
            "type": f"{DOMAIN}/delete_custom_effect",
            "zone_id": zone1_id,
            "effect_key": shared_effect.key,
        },
        {
            "type": f"{DOMAIN}/set_zone_scenes",
            "zone_id": zone1_id,
            "scenes": [unassigned_effect.key],
        },
    ):
        assert _error(await _send(partial_ws, **bad_msg)) == websocket_api.ERR_UNAUTHORIZED, bad_msg

    # Verify partial user CAN create a single-zone custom effect on zone_one.
    single_ok = await _send(
        partial_ws,
        type=f"{DOMAIN}/save_custom_effect",
        zone_id=zone1_id,
        base="candle",
        name="Mine only",
        brightness=50,
        speed=0.5,
        rgb=[255, 160, 40],
    )
    assert _error(single_ok) is None

    both = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    both.mock_policy({"entities": {"entity_ids": {"light.zone_one": True, "light.zone_two": True}}})
    both_ws = await hass_ws_client(hass, await _token(hass, both))
    assert (
        _error(
            await _send(
                both_ws,
                type=f"{DOMAIN}/save_custom_effect",
                zone_id=zone1_id,
                effect_key=shared_effect.key,
                base="fire",
                name="Updated fire",
                brightness=70,
                speed=0.4,
                xy=[0.58, 0.38],
            )
        )
        is None
    )
    assert (
        _error(
            await _send(
                both_ws,
                type=f"{DOMAIN}/delete_custom_effect",
                zone_id=zone1_id,
                effect_key=shared_effect.key,
            )
        )
        is None
    )
    assert shared_effect.key not in manager.effects


async def test_palette_multi_zone_edit_and_delete_permissions(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    hass_read_only_user: MockUser,
) -> None:
    """Editing or deleting a palette offered on multiple zones requires control of every zone."""
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    zone1_group = 0x1001
    zone2_group = 0x1002
    l1, l2 = lamp(1), lamp(2)
    for gid, obj_id in ((zone1_group, "room_one"), (zone2_group, "room_two")):
        entity_registry.async_get_or_create(
            "light", "zha", f"grp_{gid}", suggested_object_id=obj_id, config_entry=zha_entry
        )

    def zone_lamps(
        _hass: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
    ) -> list[Lamp]:
        return [l1] if zone.group_id == zone1_group else [l2]

    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": zone1_group,
                    "entity_id": "light.room_one",
                    "palettes": ["custom:shared"],
                },
                {
                    "group_id": zone2_group,
                    "entity_id": "light.room_two",
                    "palettes": ["custom:shared"],
                },
            ]
        },
    )
    entry.add_to_hass(hass)

    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=zone_lamps),
        patch(f"{INTEGRATION}.async_listen_scene_losses", return_value=lambda: None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        entry.runtime_data.async_update_palettes([palette("custom:shared", name="Shared")])
        await hass.async_block_till_done()

        # Read-only user cannot create, edit, or delete.
        reader_ws = await hass_ws_client(hass, await _token(hass, hass_read_only_user))
        assert (
            _error(
                await _send(
                    reader_ws,
                    type=f"{DOMAIN}/save_palette",
                    zone_id=str(zone1_group),
                    name="Nope",
                    colors=COLORS_TWO,
                )
            )
            == websocket_api.ERR_UNAUTHORIZED
        )

        # User controlling ONLY room_one cannot edit or delete custom:shared (also on room_two).
        partial = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(
            hass
        )
        partial.mock_policy(
            {"entities": {"entity_ids": {"light.room_one": True, l1.entity_id: True}}}
        )
        partial_ws = await hass_ws_client(hass, await _token(hass, partial))

        assert (
            _error(
                await _send(
                    partial_ws,
                    type=f"{DOMAIN}/save_palette",
                    zone_id=str(zone1_group),
                    palette_id="custom:shared",
                    name="Hijack",
                    colors=COLORS_TWO,
                )
            )
            == websocket_api.ERR_UNAUTHORIZED
        )
        assert (
            _error(
                await _send(
                    partial_ws,
                    type=f"{DOMAIN}/delete_palette",
                    zone_id=str(zone1_group),
                    palette_id="custom:shared",
                )
            )
            == websocket_api.ERR_UNAUTHORIZED
        )
        assert "custom:shared" in entry.runtime_data.palettes

        # User controlling BOTH rooms can edit and delete it.
        both = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
        both.mock_policy(
            {"entities": {"entity_ids": {"light.room_one": True, "light.room_two": True}}}
        )
        both_ws = await hass_ws_client(hass, await _token(hass, both))

        assert (
            _error(
                await _send(
                    both_ws,
                    type=f"{DOMAIN}/save_palette",
                    zone_id=str(zone1_group),
                    palette_id="custom:shared",
                    name="Shared Updated",
                    colors=COLORS_TWO,
                )
            )
            is None
        )
        assert entry.runtime_data.palettes["custom:shared"].name == "Shared Updated"

        assert (
            _error(
                await _send(
                    both_ws,
                    type=f"{DOMAIN}/delete_palette",
                    zone_id=str(zone1_group),
                    palette_id="custom:shared",
                )
            )
            is None
        )
        assert "custom:shared" not in entry.runtime_data.palettes
        assert all("custom:shared" not in z.palettes for z in entry.runtime_data.zones.values())


async def test_unassigned_palette_requires_admin(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Editing or deleting a palette offered in no zone requires admin."""
    admin = ws_clients["admin"]
    user = ws_clients["user"]
    manager = loaded.runtime_data

    manager.palettes["custom:orphan"] = Palette(
        palette_id="custom:orphan",
        name="Orphan Palette",
        source=PaletteSource.CUSTOM,
        colors=[PaletteColor(0.5, 0.4, 70.0), PaletteColor(0.2, 0.3, 70.0)],
        speed=0.5,
    )

    assert (
        _error(
            await _send(
                user,
                type=f"{DOMAIN}/save_palette",
                zone_id=ZONE_ID,
                palette_id="custom:orphan",
                name="Hijacked",
                colors=COLORS_TWO,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(
                user,
                type=f"{DOMAIN}/delete_palette",
                zone_id=ZONE_ID,
                palette_id="custom:orphan",
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert "custom:orphan" in manager.palettes

    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/save_palette",
                zone_id=ZONE_ID,
                palette_id="custom:orphan",
                name="Orphan Renamed",
                colors=COLORS_TWO,
            )
        )
        is None
    )
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/delete_palette",
                zone_id=ZONE_ID,
                palette_id="custom:orphan",
            )
        )
        is None
    )
    assert "custom:orphan" not in manager.palettes


async def test_set_zone_scenes_unassigned_custom_palette_requires_admin(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Non-admins cannot use set_zone_scenes to attach unassigned custom palettes."""
    admin, user = ws_clients["admin"], ws_clients["user"]
    manager = loaded.runtime_data
    manager.palettes["custom:orphan"] = Palette(
        palette_id="custom:orphan",
        name="Orphan Palette",
        source=PaletteSource.CUSTOM,
        colors=[PaletteColor(0.5, 0.4, 70.0), PaletteColor(0.2, 0.3, 70.0)],
        speed=0.5,
    )

    assert (
        _error(
            await _send(
                user,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["relax", "custom:orphan"],
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert "custom:orphan" not in manager.zones[ZONE_ID].palettes

    assert (
        _error(
            await _send(
                user,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["relax", "custom:a"],
            )
        )
        is None
    )
    assert manager.zones[ZONE_ID].palettes == ["custom:a"]

    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["relax", "custom:orphan"],
            )
        )
        is None
    )
    assert manager.zones[ZONE_ID].palettes == ["custom:orphan"]


async def test_multizone_smart_scene_permissions_and_orphan_guard(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    hass_read_only_user: MockUser,
    local_auth: Any,
    transport: FakeTransport,
) -> None:
    """Editing, deleting, and attaching custom smart scenes enforce zone and orphan auth."""
    entry, _, _ = await _setup_two_zones(hass, device_registry, entity_registry, transport)
    manager: ZhaScenesManager = entry.runtime_data

    zone1_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    zone1_user.mock_policy({"entities": {"entity_ids": {"light.zone_one": True}}})
    both_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    both_user.mock_policy(
        {"entities": {"entity_ids": {"light.zone_one": True, "light.zone_two": True}}}
    )

    admin_ws = await hass_ws_client(hass, await _token(hass, hass_admin_user))
    reader_ws = await hass_ws_client(hass, await _token(hass, hass_read_only_user))
    zone1_ws = await hass_ws_client(hass, await _token(hass, zone1_user))
    both_ws = await hass_ws_client(hass, await _token(hass, both_user))

    assert (
        _error(
            await _send(
                reader_ws,
                type=f"{DOMAIN}/save_smart_scene",
                zone_id=ZONE_ID,
                name="Blocked",
                slots=BASIC_SLOTS,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    created = await _send(
        admin_ws,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Shared Rhythm",
        slots=BASIC_SLOTS,
        apply_to_all_zones=True,
    )
    assert _error(created) is None
    smart_key = created["result"]["scene_key"]

    # Zone 1-only user cannot edit or delete a custom smart scene shared with Zone 2.
    assert (
        _error(
            await _send(
                zone1_ws,
                type=f"{DOMAIN}/save_smart_scene",
                zone_id=ZONE_ID,
                scene_key=smart_key,
                name="Hijack",
                slots=BASIC_SLOTS,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(
                zone1_ws,
                type=f"{DOMAIN}/delete_smart_scene",
                zone_id=ZONE_ID,
                scene_key=smart_key,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    # Orphan custom smart scene: non-admin cannot attach, edit, or delete; admin can.
    manager.zones[ZONE_ID].smart_scenes = ["natural_light"]
    manager.zones[ZONE_TWO_ID].smart_scenes = ["natural_light"]

    for payload in (
        {
            "type": f"{DOMAIN}/set_zone_scenes",
            "zone_id": ZONE_ID,
            "scenes": ["natural_light", smart_key, "relax"],
        },
        {
            "type": f"{DOMAIN}/save_smart_scene",
            "zone_id": ZONE_ID,
            "scene_key": smart_key,
            "name": "Orphan Edit",
            "slots": BASIC_SLOTS,
        },
        {
            "type": f"{DOMAIN}/delete_smart_scene",
            "zone_id": ZONE_ID,
            "scene_key": smart_key,
        },
    ):
        assert _error(await _send(both_ws, **payload)) == websocket_api.ERR_UNAUTHORIZED

    assert (
        _error(
            await _send(
                admin_ws,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["natural_light", smart_key, "relax"],
            )
        )
        is None
    )
    assert smart_key in manager.zones[ZONE_ID].smart_scenes
    assert (
        _error(
            await _send(
                admin_ws,
                type=f"{DOMAIN}/delete_smart_scene",
                zone_id=ZONE_ID,
                scene_key=smart_key,
            )
        )
        is None
    )


async def test_palette_edit_blocked_when_used_in_other_zones_smart_scene(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    local_auth: Any,
    transport: FakeTransport,
) -> None:
    """Editing a palette requires control of zones using it indirectly via smart scene slots."""
    entry, _, _ = await _setup_two_zones(hass, device_registry, entity_registry, transport)
    manager: ZhaScenesManager = entry.runtime_data

    zone1_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    zone1_user.mock_policy({"entities": {"entity_ids": {"light.zone_one": True}}})

    admin_ws = await hass_ws_client(hass, await _token(hass, hass_admin_user))
    zone1_ws = await hass_ws_client(hass, await _token(hass, zone1_user))

    # Palette `custom:a` is offered on Zone 1 only; use it in a smart scene offered on Zone 2.
    created = await _send(
        admin_ws,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_TWO_ID,
        name="Zone Two Rhythm",
        slots=[
            {"kind": "time", "scene_key": "custom:a", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "relax", "hour": 20, "minute": 0},
        ],
    )
    assert _error(created) is None
    assert "custom:a" in manager.zones[ZONE_ID].palettes
    assert "custom:a" not in manager.zones[ZONE_TWO_ID].palettes

    before = manager.palettes["custom:a"]
    reply = await _send(
        zone1_ws,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="Hijacked Glow",
        colors=COLORS_TWO,
    )
    assert _error(reply) == websocket_api.ERR_UNAUTHORIZED
    assert manager.palettes["custom:a"] == before


async def test_apply_to_all_edit_auth_and_multizone_assigned_guards(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    local_auth: Any,
    transport: FakeTransport,
) -> None:
    """Edit-path apply_to_all_zones, non-admin guards, error order & slot palettes."""
    entry, _, _ = await _setup_two_zones(hass, device_registry, entity_registry, transport)
    manager: ZhaScenesManager = entry.runtime_data

    zone1_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    zone1_user.mock_policy({"entities": {"entity_ids": {"light.zone_one": True}}})
    zone2_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    zone2_user.mock_policy({"entities": {"entity_ids": {"light.zone_two": True}}})

    admin_ws = await hass_ws_client(hass, await _token(hass, hass_admin_user))
    zone1_ws = await hass_ws_client(hass, await _token(hass, zone1_user))
    zone2_ws = await hass_ws_client(hass, await _token(hass, zone2_user))

    created = await _send(
        zone1_ws,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Zone1 Schedule",
        slots=BASIC_SLOTS,
    )
    assert _error(created) is None
    smart_key = created["result"]["scene_key"]
    options_before = list(entry.options[CONF_ZONES])

    # Edit-path apply_to_all_zones=True without permission on Zone 2 fails cleanly for both APIs.
    smart_edit = await _send(
        zone1_ws,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        scene_key=smart_key,
        name="Zone1 Changed",
        slots=BASIC_SLOTS,
        apply_to_all_zones=True,
    )
    assert _error(smart_edit) == websocket_api.ERR_UNAUTHORIZED
    pal_edit = await _send(
        zone1_ws,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="Warm Glow Changed",
        colors=COLORS_TWO,
        apply_to_all_zones=True,
    )
    assert _error(pal_edit) == websocket_api.ERR_UNAUTHORIZED
    assert manager.custom_smart_scenes[smart_key].name == "Zone1 Schedule"
    assert manager.palette_name(manager.palettes["custom:a"]) == "Warm Glow"
    assert smart_key not in manager.zones[ZONE_TWO_ID].smart_scenes
    assert "custom:a" not in manager.zones[ZONE_TWO_ID].palettes
    assert entry.options[CONF_ZONES] == options_before

    # Non-admin CAN attach an assigned custom smart scene via set_zone_scenes...
    attach_ok = await _send(
        zone2_ws,
        type=f"{DOMAIN}/set_zone_scenes",
        zone_id=ZONE_TWO_ID,
        scenes=["natural_light", smart_key, "relax"],
    )
    assert _error(attach_ok) is None
    assert smart_key in manager.zones[ZONE_TWO_ID].smart_scenes

    # ...and CANNOT attach or mutate when they lack control over the request zone or it is orphan.
    manager.zones[ZONE_ID].smart_scenes = ["natural_light"]
    assert (
        _error(
            await _send(
                zone1_ws,
                type=f"{DOMAIN}/delete_smart_scene",
                zone_id=ZONE_ID,
                scene_key=smart_key,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(
                zone2_ws,
                type=f"{DOMAIN}/save_smart_scene",
                zone_id=ZONE_ID,
                scene_key=smart_key,
                name="Wrong Request Zone",
                slots=BASIC_SLOTS,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    # Non-admin cannot reference an unassigned custom palette in smart scene slots.
    manager.async_update_palettes([palette("custom:unassigned", name="Hidden Gem")])
    unassigned_slot = await _send(
        zone1_ws,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Sneaky Slot",
        slots=[
            {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "custom:unassigned", "hour": 22, "minute": 0},
        ],
    )
    assert _error(unassigned_slot) == websocket_api.ERR_UNAUTHORIZED

    # Error ordering: unauthorized takes precedence over too_many when at cap.
    with patch("custom_components.zha_scenes.dashboard.MAX_CUSTOM_SMART_SCENES", 1):
        at_cap_unauth = await _send(
            zone2_ws,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Blocked First",
            slots=BASIC_SLOTS,
        )
        assert _error(at_cap_unauth) == websocket_api.ERR_UNAUTHORIZED
        # Delete with unknown zone returns not_found, not unauthorized.
        del_unknown = await _send(
            admin_ws, type=f"{DOMAIN}/delete_smart_scene", zone_id="missing", scene_key=smart_key
        )
        assert _error(del_unknown) == websocket_api.ERR_NOT_FOUND

    # Admin CAN reference an unassigned custom palette in smart scene slots.
    admin_unassigned = await _send(
        admin_ws,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Admin Unassigned OK",
        slots=[
            {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "custom:unassigned", "hour": 22, "minute": 0},
        ],
    )
    assert _error(admin_unassigned) is None
    admin_key = admin_unassigned["result"]["scene_key"]
    assert [slot.scene_key for slot in manager.custom_smart_scenes[admin_key].slots] == [
        "relax",
        "custom:unassigned",
    ]
