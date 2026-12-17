"""Tests for the ZHA Scenes dashboard editor websocket API."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import math
import struct
from typing import Any
from unittest.mock import patch

from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.components import websocket_api
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import probatio as vol
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser, async_mock_service
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.zha_scenes.builtin import (
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    STANDARD_SCENES,
)
from custom_components.zha_scenes.const import CONF_ZONES, DEFAULT_EFFECT_SPEED, DOMAIN
from custom_components.zha_scenes.dashboard import (
    ERR_INVALID,
    ERR_NAME_TAKEN,
    ERR_SCENE_IN_USE,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
    _validate_speed,
    _validate_xy,
    _xy_to_rgb,
)
from custom_components.zha_scenes.engine import CAPTURED_SCENE_IDS
from custom_components.zha_scenes.models import (
    EFFECT_KEYS,
    SMART_SCENE_KEYS,
    STANDARD_SCENE_KEYS,
    CapturedScene,
    ColorTemperature,
    EffectSettings,
    Lamp,
    LampKind,
    LampState,
    Palette,
    PaletteColor,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
    ZoneStateRecord,
)
from custom_components.zha_scenes.protocol import (
    CLUSTER_HUE_EFFECTS,
    CMD_HUE_EFFECT,
    CMD_REMOVE_SCENE,
    EFFECT_CANDLE,
    SceneContent,
    StaticSceneContent,
    hue_effect_payload,
    hue_stop_effect_payload,
    level_from_percent,
)

from .common import (
    FEATURES_GRADIENT,
    FakeTransport,
    lamp,
    palette,
    ws_error as _error,
    ws_send as _send,
    ws_token as _token,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID

COLORS_TWO = [
    {"rgb": [255, 100, 50], "brightness": 80},
    {"rgb": [50, 100, 255], "brightness": 60},
]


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


async def _drain_events(client: Any) -> list[dict[str, Any]]:
    """Read any already-queued websocket event frames without hanging."""
    events: list[dict[str, Any]] = []
    # Send a cheap ping so every earlier event is flushed ahead of the pong.
    await client.send_json_auto_id({"type": "ping"})
    while True:
        msg: dict[str, Any] = await client.receive_json()
        if msg["type"] == "pong":
            return events
        if msg["type"] == "event":
            events.append(msg["event"])


# ---- Subscribe live zone_scenes sync ----------------------------------------


async def test_subscribe_pushes_zone_scenes_on_palette_lifecycle(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Subscribe includes zone_scenes initially and pushes live palette create/edit/delete."""
    admin = clients["admin"]
    reader = clients["reader"]

    sub_reply = await _send(reader, type=f"{DOMAIN}/subscribe")
    assert _error(sub_reply) is None
    initial = (await reader.receive_json())["event"]
    assert ZONE_ID in initial["zone_scenes"]
    initial_keys = {scene["key"] for scene in initial["zone_scenes"][ZONE_ID]}
    assert {"relax", "custom:a", "custom:b"} <= initial_keys

    # Create a custom palette -> subscriber receives updated zone_scenes live.
    create = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Sunset Drift",
        colors=COLORS_TWO,
        speed=0.4,
    )
    assert _error(create) is None
    palette_id = create["result"]["palette_id"]
    events = await _drain_events(reader)
    by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert by_key[palette_id]["name"] == "Sunset Drift"
    assert by_key[palette_id]["source"] == "custom"
    assert by_key[palette_id]["speed"] == 0.4

    # Edit custom palette -> subscriber sees renamed scene.
    edit = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id=palette_id,
        name="Twilight Drift",
        colors=COLORS_TWO,
        speed=0.75,
    )
    assert _error(edit) is None
    events = await _drain_events(reader)
    by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert by_key[palette_id]["name"] == "Twilight Drift"
    assert by_key[palette_id]["speed"] == 0.75

    # Delete custom palette -> subscriber sees scene removed.
    delete = await _send(
        admin,
        type=f"{DOMAIN}/delete_palette",
        zone_id=ZONE_ID,
        palette_id=palette_id,
    )
    assert _error(delete) is None
    events = await _drain_events(reader)
    assert palette_id not in {scene["key"] for scene in events[-1]["zone_scenes"][ZONE_ID]}


async def test_subscribe_pushes_zone_scenes_on_captured_scene_lifecycle(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Subscribe pushes live zone_scenes updates when saved scenes are created/renamed/deleted."""
    admin = clients["admin"]
    reader = clients["reader"]

    sub_reply = await _send(reader, type=f"{DOMAIN}/subscribe")
    assert _error(sub_reply) is None
    await reader.receive_json()

    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    cap = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        name="Movie Time",
    )
    assert _error(cap) is None
    scene_key = cap["result"]["key"]
    events = await _drain_events(reader)
    by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert by_key[scene_key]["name"] == "Movie Time"
    assert by_key[scene_key]["kind"] == "saved"

    rename = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Cinema Night",
    )
    assert _error(rename) is None
    events = await _drain_events(reader)
    by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert by_key[scene_key]["name"] == "Cinema Night"

    drop = await _send(
        admin,
        type=f"{DOMAIN}/delete_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
    )
    assert _error(drop) is None
    events = await _drain_events(reader)
    assert scene_key not in {scene["key"] for scene in events[-1]["zone_scenes"][ZONE_ID]}


# ---- save_palette -----------------------------------------------------------


async def test_save_palette_create_no_reload_updates_options_layout_and_entities(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    clients: dict[str, Any],
) -> None:
    """Creating a palette persists options, updates layout visibly, adds entity without reload."""
    manager = loaded.runtime_data
    manager.set_dashboard_layout(
        ZONE_ID,
        {"order": ["relax", "bright"], "hidden": ["read"], "more": ["bright"]},
    )

    reply = await _send(
        clients["user"],
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="  Aurora Glow  ",
        colors=COLORS_TWO,
        speed=0.55,
    )
    assert _error(reply) is None
    palette_id = reply["result"]["palette_id"]
    assert palette_id.startswith("custom:")

    await hass.async_block_till_done()

    # Same manager instance proves entry did NOT reload.
    assert loaded.runtime_data is manager
    saved = manager.palettes[palette_id]
    assert saved.name == "Aurora Glow"
    assert saved.source is PaletteSource.CUSTOM
    assert saved.speed == 0.55
    assert saved.color_temperature is None
    assert len(saved.colors) == 2

    # Added to zone and persisted in entry.options without reload.
    assert palette_id in manager.zones[ZONE_ID].palettes
    persisted_zone = loaded.options[CONF_ZONES][0]
    assert palette_id in persisted_zone["palettes"]

    # Added visibly to saved layout (before `more`, not in `hidden`).
    layout = manager.dashboard_layouts[ZONE_ID]
    assert layout == {
        "order": ["relax", palette_id, "bright"],
        "hidden": ["read"],
        "more": ["bright"],
    }

    # Scene entity created live without reload.
    scene_entity_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_{palette_id}"
    )
    assert scene_entity_id is not None
    state = hass.states.get(scene_entity_id)
    assert state is not None
    assert state.attributes["friendly_name"].endswith("Aurora Glow")


async def test_save_palette_edit_preserves_exact_xy_and_color_temp(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    clients: dict[str, Any],
) -> None:
    """Editing preserves exact xy for unchanged RGB stops, explicit xy, and color_temperature."""
    manager = loaded.runtime_data
    exact_xy = (0.6712, 0.3189)
    second_xy = (0.1623, 0.6911)
    ct = ColorTemperature(mirek=350, brightness=65.0)
    custom = Palette(
        palette_id="custom:exact",
        name="Exact Palette",
        source=PaletteSource.CUSTOM,
        colors=[
            PaletteColor(exact_xy[0], exact_xy[1], 75.0),
            PaletteColor(second_xy[0], second_xy[1], 55.0),
        ],
        speed=0.4,
        color_temperature=ct,
    )
    manager.async_save_custom_palette(ZONE_ID, custom, add_to_zone=True)
    await hass.async_block_till_done()

    unchanged_rgb = _xy_to_rgb(exact_xy)
    reply = await _send(
        clients["admin"],
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:exact",
        name="Exact Palette Renamed",
        colors=[
            {"rgb": unchanged_rgb, "brightness": 90},
            {"rgb": [10, 20, 250], "brightness": 40, "xy": [0.1511, 0.0622]},
            {"rgb": [255, 255, 0], "brightness": 100},
        ],
        speed=0.8,
    )
    assert _error(reply) is None
    assert reply["result"] == {"palette_id": "custom:exact"}

    updated = manager.palettes["custom:exact"]
    assert updated.name == "Exact Palette Renamed"
    assert updated.speed == 0.8
    assert updated.color_temperature == ct
    # First stop preserved exact xy despite only sending RGB; second used explicit xy.
    assert updated.colors[0] == PaletteColor(exact_xy[0], exact_xy[1], 90.0)
    assert updated.colors[1] == PaletteColor(0.1511, 0.0622, 40.0)
    assert updated.colors[2].brightness == 100.0
    assert 0.0 <= updated.colors[2].x <= 1.0
    assert 0.0 <= updated.colors[2].y <= 1.0

    # Scene entity name updated live.
    scene_entity_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_custom:exact"
    )
    assert scene_entity_id is not None
    state = hass.states.get(scene_entity_id)
    assert state is not None
    assert state.attributes["friendly_name"].endswith("Exact Palette Renamed")

    # Omitting speed on edit preserves the existing speed instead of resetting to default.
    preserve_speed = await _send(
        clients["admin"],
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:exact",
        name="Exact Palette Renamed",
        colors=[{"rgb": unchanged_rgb, "brightness": 90}, {"rgb": [10, 20, 250], "brightness": 40}],
    )
    assert _error(preserve_speed) is None
    assert manager.palettes["custom:exact"].speed == 0.8


async def test_save_palette_validation_limits_and_collisions(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """save_palette enforces name, schema, boolean rejection, and MAX_CUSTOM_PALETTES."""
    admin = clients["admin"]

    # Unknown zone / unknown palette / builtin palette -> not_found.
    for msg in (
        {"zone_id": "999999", "name": "Test", "colors": COLORS_TWO},
        {"zone_id": ZONE_ID, "palette_id": "custom:missing", "name": "Test", "colors": COLORS_TWO},
        {"zone_id": ZONE_ID, "palette_id": "savanna_sunset", "name": "Test", "colors": COLORS_TWO},
    ):
        reply = await _send(admin, type=f"{DOMAIN}/save_palette", **msg)
        assert _error(reply) == websocket_api.ERR_NOT_FOUND, msg

    # Whitespace-only name -> invalid.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/save_palette",
                zone_id=ZONE_ID,
                name="   ",
                colors=COLORS_TWO,
            )
        )
        == ERR_INVALID
    )

    # Duplicate names (casefold) against standard scene, smart scene, effect, palette -> name_taken.
    for taken in ("RELAX", "natural light", "Candle", "custom:a", "Savanna Sunset"):
        assert (
            _error(
                await _send(
                    admin,
                    type=f"{DOMAIN}/save_palette",
                    zone_id=ZONE_ID,
                    name=taken,
                    colors=COLORS_TWO,
                )
            )
            == ERR_NAME_TAKEN
        ), taken

    # Editing a palette with its own existing name is allowed.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/save_palette",
                zone_id=ZONE_ID,
                palette_id="custom:a",
                name="custom:a",
                colors=COLORS_TWO,
            )
        )
        is None
    )

    # Bool rejected in rgb, brightness, xy, speed; invalid counts / ranges rejected.
    bad_payloads: list[dict[str, Any]] = [
        {"colors": [{"rgb": [True, 0, 0], "brightness": 50}, COLORS_TWO[1]]},
        {"colors": [{"rgb": [255, 0, 0], "brightness": True}, COLORS_TWO[1]]},
        {"colors": [{"rgb": [255, 0, 0], "brightness": 50, "xy": [True, 0.5]}, COLORS_TWO[1]]},
        {"colors": COLORS_TWO, "speed": True},
        {"colors": COLORS_TWO, "speed": -0.1},
        {"colors": COLORS_TWO, "speed": 1.1},
        {"colors": []},  # < 1 stop
        {"colors": [COLORS_TWO[0]] * 10},  # > 9 stops
        {"colors": [{"rgb": [255, 0, 0], "brightness": 0}, COLORS_TWO[1]]},
        {"colors": [{"rgb": [255, 0, 0], "brightness": 50, "xy": [1.5, 0.5]}, COLORS_TWO[1]]},
    ]
    for bad in bad_payloads:
        reply = await _send(
            admin,
            type=f"{DOMAIN}/save_palette",
            zone_id=ZONE_ID,
            name="Bad Test",
            **bad,
        )
        assert _error(reply) == websocket_api.ERR_INVALID_FORMAT, bad

    # Directly verify NaN / Inf speed and xy rejected by validators.
    with pytest.raises(vol.Invalid):
        _validate_speed(math.nan)
    with pytest.raises(vol.Invalid):
        _validate_speed(math.inf)
    with pytest.raises(vol.Invalid):
        _validate_xy([math.nan, 0.5])

    # MAX_CUSTOM_PALETTES blocks creation but still allows editing.
    with patch("custom_components.zha_scenes.dashboard.MAX_CUSTOM_PALETTES", 2):
        assert (
            _error(
                await _send(
                    admin,
                    type=f"{DOMAIN}/save_palette",
                    zone_id=ZONE_ID,
                    name="One Too Many",
                    colors=COLORS_TWO,
                )
            )
            == ERR_TOO_MANY
        )
        assert (
            _error(
                await _send(
                    admin,
                    type=f"{DOMAIN}/save_palette",
                    zone_id=ZONE_ID,
                    palette_id="custom:a",
                    name="Still Editable",
                    colors=COLORS_TWO,
                )
            )
            is None
        )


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


# ---- delete_palette ---------------------------------------------------------


async def test_delete_palette_clears_active_and_respects_smart_schedule_guard(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """delete_palette clears active zone state and blocks when used in an offered smart schedule."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]

    # Built-in and unknown palettes -> not_found.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/delete_palette",
                zone_id=ZONE_ID,
                palette_id="savanna_sunset",
            )
        )
        == websocket_api.ERR_NOT_FOUND
    )
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/delete_palette",
                zone_id=ZONE_ID,
                palette_id="custom:nope",
            )
        )
        == websocket_api.ERR_NOT_FOUND
    )

    # Smart scene custom schedule referencing custom:a blocks deletion with scene_in_use.
    zone.smart_scenes = ["natural_light"]
    zone.smart_scene_schedules["natural_light"] = SmartSceneSchedule(
        key="natural_light",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "custom:a", 7, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 19, 0),
        ),
    )
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/delete_palette",
                zone_id=ZONE_ID,
                palette_id="custom:a",
            )
        )
        == ERR_SCENE_IN_USE
    )
    assert "custom:a" in manager.palettes

    # Removing the smart scene from zone.smart_scenes lifts the guard.
    zone.smart_scenes = []
    # Activate custom:a first so we verify delete clears the active record.
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    await manager.async_activate(ZONE_ID, "custom:a")
    assert turn_on
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    reply = await _send(
        admin,
        type=f"{DOMAIN}/delete_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
    )
    assert _error(reply) is None
    assert reply["result"] is None
    assert "custom:a" not in manager.palettes
    assert "custom:a" not in zone.palettes
    assert "custom:a" not in loaded.options[CONF_ZONES][0]["palettes"]
    assert manager.zone_record(ZONE_ID).active_key is None


# ---- preview_palette & end_preview ------------------------------------------


async def test_preview_palette_and_end_preview_restore_active_scene(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """Preview applies colours, keeps first snapshot across previews, and restores prior scene."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    # Make lamp 1 a gradient lamp to test gradient fallback to points[0].
    transport.features[lamp(1).ieee] = FEATURES_GRADIENT
    await manager.async_activate(ZONE_ID, "custom:a", brightness=180, speed=0.35, dynamic=True)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"
    turn_on.clear()
    transport.clear()

    # Read-only user cannot preview or end_preview.
    assert (
        _error(
            await _send(
                clients["reader"],
                type=f"{DOMAIN}/preview_palette",
                zone_id=ZONE_ID,
                colors=COLORS_TWO,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(
                clients["reader"],
                type=f"{DOMAIN}/end_preview",
                zone_id=ZONE_ID,
                restore=True,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    # First preview captures snapshot, clears active scene, and sends light.turn_on to all lamps.
    reply = await _send(
        admin,
        type=f"{DOMAIN}/preview_palette",
        zone_id=ZONE_ID,
        colors=COLORS_TWO,
    )
    assert _error(reply) is None
    assert manager.zone_record(ZONE_ID).active_key is None
    assert ZONE_ID in manager._preview_snapshots
    first_snapshot = manager._preview_snapshots[ZONE_ID]
    assert first_snapshot.active_key == "custom:a"
    assert first_snapshot.brightness == 180
    assert first_snapshot.speed == 0.35
    assert first_snapshot.dynamic is True
    assert {call.data[ATTR_ENTITY_ID] for call in turn_on} == {
        "light.lamp_01",
        "light.lamp_02",
        "light.lamp_03",
        "light.lamp_04",
    }

    # Second preview preserves the FIRST snapshot (does not overwrite with cleared state).
    turn_on.clear()
    reply2 = await _send(
        admin,
        type=f"{DOMAIN}/preview_palette",
        zone_id=ZONE_ID,
        colors=[
            {"rgb": [0, 255, 0], "brightness": 100},
            {"rgb": [0, 0, 255], "brightness": 50},
        ],
    )
    assert _error(reply2) is None
    assert manager._preview_snapshots[ZONE_ID] is first_snapshot
    assert len(turn_on) == 4

    # end_preview(restore=True) restores custom:a with its original brightness/speed/dynamic.
    turn_on.clear()
    transport.clear()
    end = await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=True)
    assert _error(end) is None
    assert ZONE_ID not in manager._preview_snapshots
    restored = manager.zone_record(ZONE_ID)
    assert restored.active_key == "custom:a"
    assert restored.brightness == 180
    assert restored.speed == 0.35
    assert restored.dynamic is True


async def test_preview_palette_restore_lamp_states_and_discard_and_on_off(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    lamps: list[Lamp],
    clients: dict[str, Any],
) -> None:
    """When no scene was active, restore=True restores lamp_states; restore=False discards."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    lamps.append(lamp(5, LampKind.ON_OFF, signify=False, max_mireds=None))

    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    # Set initial lamp states with NO active scene.
    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 150, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.4, 0.4)},
    )
    hass.states.async_set("light.lamp_02", "off")
    hass.states.async_set(
        "light.lamp_03",
        "on",
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.COLOR_TEMP, ATTR_COLOR_TEMP_KELVIN: 2700},
    )
    hass.states.async_set("light.lamp_05", "on")

    # Preview turns on all lamps (ON_OFF lamp gets only entity_id, no brightness).
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/preview_palette",
                zone_id=ZONE_ID,
                colors=COLORS_TWO,
            )
        )
        is None
    )
    on_off_calls = [c for c in turn_on if c.data[ATTR_ENTITY_ID] == "light.lamp_05"]
    assert len(on_off_calls) == 1
    assert ATTR_BRIGHTNESS not in on_off_calls[0].data

    # restore=True restores captured states (lamp_02 off, lamp_01 xy, lamp_03 ct, lamp_05 on).
    turn_on.clear()
    turn_off.clear()
    assert (
        _error(await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=True))
        is None
    )
    assert [c.data[ATTR_ENTITY_ID] for c in turn_off] == ["light.lamp_02"]
    restored_by_entity = {c.data[ATTR_ENTITY_ID]: c.data for c in turn_on}
    assert restored_by_entity["light.lamp_01"][ATTR_XY_COLOR] == (0.4, 0.4)
    assert restored_by_entity["light.lamp_01"][ATTR_BRIGHTNESS] == 150
    assert ATTR_COLOR_TEMP_KELVIN in restored_by_entity["light.lamp_03"]
    assert "light.lamp_05" in restored_by_entity

    # restore=False discards snapshot without calling turn_on/turn_off.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/preview_palette",
                zone_id=ZONE_ID,
                colors=COLORS_TWO,
            )
        )
        is None
    )
    turn_on.clear()
    turn_off.clear()
    assert (
        _error(await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=False))
        is None
    )
    assert ZONE_ID not in manager._preview_snapshots
    assert not turn_on
    assert not turn_off

    # Shutdown clears any remaining preview snapshots.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/preview_palette",
                zone_id=ZONE_ID,
                colors=COLORS_TWO,
            )
        )
        is None
    )
    assert ZONE_ID in manager._preview_snapshots
    await manager.async_shutdown()
    assert not manager._preview_snapshots


async def test_preview_missing_zha_group_returns_not_found(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Preview surfaces missing ZHA group cleanly as not_found without storing a snapshot."""
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=HomeAssistantError("group gone"),
    ):
        reply = await _send(
            clients["admin"],
            type=f"{DOMAIN}/preview_palette",
            zone_id=ZONE_ID,
            colors=COLORS_TWO,
        )
    assert _error(reply) == websocket_api.ERR_NOT_FOUND
    assert ZONE_ID not in loaded.runtime_data._preview_snapshots


# ---- save_captured_scene & delete_captured_scene ----------------------------


async def test_save_captured_scene_create_rename_and_replace(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    clients: dict[str, Any],
) -> None:
    """Captured scene supports create, live entity rename, and replace with cache invalidation."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    manager.set_dashboard_layout(ZONE_ID, {"order": ["relax"], "hidden": []})

    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 220, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    hass.states.async_set("light.lamp_02", "off")

    # 1. Create captured scene.
    reply = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        name="Cozy Reading",
    )
    assert _error(reply) is None
    scene_key = reply["result"]["key"]
    assert scene_key.startswith("captured:")
    await hass.async_block_till_done()

    assert loaded.runtime_data is manager
    saved = next(s for s in zone.captured_scenes if s.key == scene_key)
    assert saved.name == "Cozy Reading"
    assert saved.scene_id == CAPTURED_SCENE_IDS.start
    assert saved.lamps[lamp(1).ieee] == LampState(on=True, level=220, xy=(0.68, 0.31))
    assert saved.lamps[lamp(2).ieee] == LampState(on=False)
    assert manager.dashboard_layouts[ZONE_ID]["order"] == ["relax", scene_key]
    assert any(s["key"] == scene_key for s in loaded.options[CONF_ZONES][0]["captured_scenes"])

    scene_entity_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_{scene_key}"
    )
    assert scene_entity_id is not None
    state = hass.states.get(scene_entity_id)
    assert state is not None
    assert state.attributes["friendly_name"].endswith("Cozy Reading")

    # Seed stored scene cache to test rename (keeps cache) vs replace (clears cache).
    cached_content = StaticSceneContent(level=220, mireds=None, xy=(0.68, 0.31))
    manager._cache.set_stored(lamp(1).ieee, GROUP, saved.scene_id, cached_content)

    # 2. Rename (replace=False) updates scene.* entity name live and preserves cache & lamps.
    rename = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Evening Book",
    )
    assert _error(rename) is None
    assert rename["result"] == {"key": scene_key}
    renamed_state = hass.states.get(scene_entity_id)
    assert renamed_state is not None
    assert renamed_state.attributes["friendly_name"].endswith("Evening Book")
    assert manager._cache.stored(lamp(1).ieee, GROUP, saved.scene_id) == cached_content

    # 3. Replace (replace=True) recaptures lamp states, keeps scene_id, and clears scene cache.
    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 100, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.15, 0.06)},
    )
    replace_reply = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Late Night Book",
        replace=True,
    )
    assert _error(replace_reply) is None
    replaced = next(s for s in zone.captured_scenes if s.key == scene_key)
    assert replaced.scene_id == saved.scene_id
    assert replaced.name == "Late Night Book"
    assert replaced.lamps[lamp(1).ieee] == LampState(on=True, level=100, xy=(0.15, 0.06))
    assert manager._cache.stored(lamp(1).ieee, GROUP, saved.scene_id) is None


async def test_delete_captured_scene_removes_clears_and_guards(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """delete_captured_scene respects smart schedule guard, clears active zone, sends Remove."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]

    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    reply = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        name="Dinner Mood",
    )
    assert _error(reply) is None
    scene_key = reply["result"]["key"]
    await hass.async_block_till_done()
    scene_entity_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_{scene_key}"
    )
    assert scene_entity_id is not None

    # Smart scene guard blocks delete_captured_scene with scene_in_use.
    zone.smart_scenes = ["natural_light"]
    zone.smart_scene_schedules["natural_light"] = SmartSceneSchedule(
        key="natural_light",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, scene_key, 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 20, 0),
        ),
    )
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/delete_captured_scene",
                zone_id=ZONE_ID,
                scene_key=scene_key,
            )
        )
        == ERR_SCENE_IN_USE
    )
    zone.smart_scenes = []

    # Activate the saved scene, then delete it -> clears active record and sends Remove Scene.
    await manager.async_activate(ZONE_ID, scene_key)
    assert manager.zone_record(ZONE_ID).active_key == scene_key
    transport.clear()

    delete_reply = await _send(
        admin,
        type=f"{DOMAIN}/delete_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
    )
    assert _error(delete_reply) is None
    assert delete_reply["result"] is None
    assert not any(s.key == scene_key for s in zone.captured_scenes)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert any(cmd == CMD_REMOVE_SCENE for _, cmd, _ in transport.requests)
    assert entity_registry.async_get(scene_entity_id) is None


async def test_captured_scene_errors_limits_and_permissions(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """save_captured_scene and delete_captured_scene enforce errors, limits, and permissions."""
    admin = clients["admin"]
    reader = clients["reader"]
    zone = loaded.runtime_data.zones[ZONE_ID]

    # Unauthorized for read-only user.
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

    # Empty name -> invalid; duplicate name -> name_taken.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/save_captured_scene",
                zone_id=ZONE_ID,
                name="   ",
            )
        )
        == ERR_INVALID
    )
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/save_captured_scene",
                zone_id=ZONE_ID,
                name="Relax",
            )
        )
        == ERR_NAME_TAKEN
    )

    # Unknown zone / unknown scene_key -> not_found.
    for msg in (
        {"type": f"{DOMAIN}/save_captured_scene", "zone_id": "999999", "name": "Test"},
        {
            "type": f"{DOMAIN}/save_captured_scene",
            "zone_id": ZONE_ID,
            "scene_key": "captured:missing",
            "name": "Test",
        },
        {
            "type": f"{DOMAIN}/delete_captured_scene",
            "zone_id": ZONE_ID,
            "scene_key": "captured:missing",
        },
    ):
        assert _error(await _send(admin, **msg)) == websocket_api.ERR_NOT_FOUND, msg

    # Exhaust CAPTURED_SCENE_IDS -> too_many.
    zone.captured_scenes = [
        CapturedScene(key=f"captured:{sid}", name=f"Saved {sid}", scene_id=sid, lamps={})
        for sid in CAPTURED_SCENE_IDS
    ]
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/save_captured_scene",
                zone_id=ZONE_ID,
                name="Overflow",
            )
        )
        == ERR_TOO_MANY
    )

    # Read-only user cannot delete existing captured scene.
    assert (
        _error(
            await _send(
                reader,
                type=f"{DOMAIN}/delete_captured_scene",
                zone_id=ZONE_ID,
                scene_key=zone.captured_scenes[0].key,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )


async def test_active_rename_keeps_select_current_option(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    clients: dict[str, Any],
) -> None:
    """Renaming an active custom palette or saved scene updates the select state."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None

    # Active custom palette rename updates select state without dropping to unknown.
    await manager.async_activate(ZONE_ID, "custom:a")
    assert hass.states.get(select_entity_id).state == manager.palettes["custom:a"].name

    rename_palette = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="Custom A Renamed",
        colors=COLORS_TWO,
    )
    assert _error(rename_palette) is None
    await hass.async_block_till_done()
    select_state = hass.states.get(select_entity_id)
    assert select_state is not None
    assert select_state.state == "Custom A Renamed"
    assert "Custom A Renamed" in select_state.attributes["options"]

    # Active captured scene rename updates select state cleanly too.
    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.5, 0.4)},
    )
    cap = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        name="Initial Shot",
    )
    assert _error(cap) is None
    scene_key = cap["result"]["key"]
    await hass.async_block_till_done()

    await manager.async_activate(ZONE_ID, scene_key)
    assert hass.states.get(select_entity_id).state == "Initial Shot"

    rename_scene = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Evening Shot",
    )
    assert _error(rename_scene) is None
    await hass.async_block_till_done()
    renamed_select = hass.states.get(select_entity_id)
    assert renamed_select is not None
    assert renamed_select.state == "Evening Shot"
    assert "Evening Shot" in renamed_select.attributes["options"]


async def test_preview_snapshot_discarded_on_activation_and_ws_close(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    clients: dict[str, Any],
) -> None:
    """Preview snapshots clear on non-preview activation and WS disconnect (respecting owner)."""
    admin = clients["admin"]
    user = clients["user"]
    manager = loaded.runtime_data
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    # 1. Activating another scene during preview drops the stale snapshot.
    await manager.async_activate(ZONE_ID, "custom:a")
    assert (
        _error(
            await _send(admin, type=f"{DOMAIN}/preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
        )
        is None
    )
    assert manager.has_preview(ZONE_ID)
    await manager.async_activate(ZONE_ID, "custom:b")
    assert not manager.has_preview(ZONE_ID)
    assert (
        _error(await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=True))
        is None
    )
    assert manager.zone_record(ZONE_ID).active_key == "custom:b"

    # 2. Disconnecting preview client restores prior scene automatically.
    await manager.async_activate(ZONE_ID, "custom:a")
    assert (
        _error(
            await _send(admin, type=f"{DOMAIN}/preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
        )
        is None
    )
    assert manager.has_preview(ZONE_ID)
    await admin.close()
    await hass.async_block_till_done()
    assert not manager.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    # 3. Handing preview ownership to client 2 keeps preview alive if client 1 disconnects.
    admin2_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_ADMIN)]).add_to_hass(
        hass
    )
    admin2 = await hass_ws_client(hass, await _token(hass, admin2_user))
    assert (
        _error(
            await _send(user, type=f"{DOMAIN}/preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
        )
        is None
    )
    assert (
        _error(
            await _send(
                admin2,
                type=f"{DOMAIN}/preview_palette",
                zone_id=ZONE_ID,
                colors=[
                    {"rgb": [10, 200, 10], "brightness": 70},
                    {"rgb": [10, 10, 200], "brightness": 70},
                ],
            )
        )
        is None
    )
    await user.close()
    await hass.async_block_till_done()
    assert manager.has_preview(ZONE_ID)
    assert (
        _error(await _send(admin2, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=False))
        is None
    )
    assert not manager.has_preview(ZONE_ID)


async def test_preview_toggle_dynamic_and_close_mid_preview(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Toggling dynamic preserves preview snapshot, and closing mid-preview still restores."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    # Toggling dynamic preference while previewing preserves the snapshot.
    await manager.async_activate(ZONE_ID, "custom:a")
    assert (
        _error(
            await _send(admin, type=f"{DOMAIN}/preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
        )
        is None
    )
    await manager.async_toggle_dynamic(ZONE_ID, enabled=False)
    assert manager.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).dynamic_preference is False
    assert (
        _error(await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=True))
        is None
    )
    assert not manager.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    # Closing socket mid-preview (before snapshot creation finishes) still restores on exit.
    await manager.async_activate(ZONE_ID, "custom:a")
    orig_preview = manager.async_preview_palette
    orig_end = manager.async_end_preview
    entered = asyncio.Event()
    proceed = asyncio.Event()
    restored = asyncio.Event()
    ran = False

    async def slow_preview(*args: Any, **kwargs: Any) -> None:
        nonlocal ran
        entered.set()
        await proceed.wait()
        await orig_preview(*args, **kwargs)
        ran = True

    async def tracked_end(*args: Any, **kwargs: Any) -> None:
        await orig_end(*args, **kwargs)
        restored.set()

    with (
        patch.object(manager, "async_preview_palette", side_effect=slow_preview),
        patch.object(manager, "async_end_preview", side_effect=tracked_end),
    ):
        await admin.send_json_auto_id(
            {"type": f"{DOMAIN}/preview_palette", "zone_id": ZONE_ID, "colors": COLORS_TWO}
        )
        await entered.wait()
        await admin.close()
        await hass.async_block_till_done()
        proceed.set()
        await asyncio.wait_for(restored.wait(), timeout=2.0)
    assert ran
    assert not manager.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"


async def test_preview_restore_smart_scene(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Cancelling a preview with restore=True restores an active smart scene."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    manager.zones[ZONE_ID].smart_scenes = ["natural_light"]
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    await manager.async_activate(ZONE_ID, "natural_light")
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"

    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/preview_palette",
                zone_id=ZONE_ID,
                colors=COLORS_TWO,
            )
        )
        is None
    )
    assert manager.zone_record(ZONE_ID).active_key is None
    assert (
        _error(await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=True))
        is None
    )
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"


async def test_xy_colors_and_created_scene_entity_id(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Palettes expose exact unrounded xy_colors and creates emit a non-null scene_entity_id."""
    admin = clients["admin"]
    reader = clients["reader"]
    manager = loaded.runtime_data

    hd_palette = Palette(
        palette_id="custom:hd",
        name="High Precision",
        source=PaletteSource.CUSTOM,
        colors=[
            PaletteColor(0.6712345, 0.3189123, 80.0),
            PaletteColor(0.1512345, 0.0612345, 50.0),
        ],
        speed=0.6,
    )
    ct_only = Palette(
        palette_id="custom:ct",
        name="CT Only",
        source=PaletteSource.CUSTOM,
        colors=[],
        speed=0.5,
        color_temperature=ColorTemperature(mirek=350, brightness=70.0),
    )
    manager.palettes[hd_palette.palette_id] = hd_palette
    manager.palettes[ct_only.palette_id] = ct_only
    manager.zones[ZONE_ID].palettes.extend([hd_palette.palette_id, ct_only.palette_id])

    config_reply = await _send(admin, type=f"{DOMAIN}/config")
    assert _error(config_reply) is None
    cfg_scenes = {scene["key"]: scene for scene in config_reply["result"]["zones"][0]["scenes"]}
    assert cfg_scenes["custom:hd"]["xy_colors"] == [[0.6712345, 0.3189123], [0.1512345, 0.0612345]]
    assert "xy_colors" not in cfg_scenes["custom:ct"]

    assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
    await reader.receive_json()

    created_pal = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Fresh Palette",
        colors=COLORS_TWO,
    )
    assert _error(created_pal) is None
    pal_id = created_pal["result"]["palette_id"]
    await hass.async_block_till_done()
    events = await _drain_events(reader)
    pushed_pal = next(s for s in events[-1]["zone_scenes"][ZONE_ID] if s["key"] == pal_id)
    assert isinstance(pushed_pal["scene_entity_id"], str)
    assert pushed_pal["scene_entity_id"].startswith("scene.")
    assert len(pushed_pal["xy_colors"]) == 2

    hass.states.async_set("light.lamp_01", "on", {ATTR_BRIGHTNESS: 200})
    created_cap = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        name="Fresh Shot",
    )
    assert _error(created_cap) is None
    cap_key = created_cap["result"]["key"]
    await hass.async_block_till_done()
    events = await _drain_events(reader)
    pushed_cap = next(s for s in events[-1]["zone_scenes"][ZONE_ID] if s["key"] == cap_key)
    assert isinstance(pushed_cap["scene_entity_id"], str)
    assert pushed_cap["scene_entity_id"].startswith("scene.")


async def test_unassigned_palette_requires_admin(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Editing or deleting a palette offered in no zone requires admin."""
    admin = clients["admin"]
    user = clients["user"]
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


# ---- library & set_zone_scenes ----------------------------------------------


async def test_library_catalog_order_fields_and_smart_slots(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """library returns full catalog in order with kind metadata and zone-aware smart slots."""
    reader = clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]

    manager.palettes["custom:hd"] = Palette(
        palette_id="custom:hd",
        name="High Precision",
        source=PaletteSource.CUSTOM,
        colors=[
            PaletteColor(0.6712345, 0.3189123, 80.0),
            PaletteColor(0.1512345, 0.0612345, 50.0),
        ],
        speed=0.6,
    )
    manager.palettes["custom:ct"] = Palette(
        palette_id="custom:ct",
        name="CT Only",
        source=PaletteSource.CUSTOM,
        colors=[],
        speed=0.45,
        color_temperature=ColorTemperature(mirek=350, brightness=70.0),
    )
    zone.captured_scenes.append(
        CapturedScene(
            key="captured:saved1",
            name="Saved Only",
            scene_id=CAPTURED_SCENE_IDS.start,
            lamps={},
        )
    )
    zone.smart_scene_schedules["natural_light"] = SmartSceneSchedule(
        key="natural_light",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "custom:hd", 0, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "custom:hd", 12, 0),
        ),
    )

    # Read-only user can fetch catalog without zone_id (uses built-in smart schedule defaults).
    reply_default = await _send(reader, type=f"{DOMAIN}/library")
    assert _error(reply_default) is None
    scenes = reply_default["result"]["scenes"]
    assert [(item["kind"], item["key"]) for item in scenes] == [
        (kind.value, key) for kind, key, _ in manager.available_scene_options()
    ]

    # Verify strict section order: SMART -> STANDARD -> EFFECT -> sorted PALETTE; never SAVED.
    smart_end = len(SMART_SCENE_KEYS)
    std_end = smart_end + len(STANDARD_SCENES)
    eff_end = std_end + len(EFFECT_KEYS)
    assert [item["key"] for item in scenes[:smart_end]] == list(SMART_SCENE_KEYS)
    assert [item["key"] for item in scenes[smart_end:std_end]] == list(STANDARD_SCENES)
    assert [item["key"] for item in scenes[std_end:eff_end]] == list(EFFECT_KEYS)
    palette_items = scenes[eff_end:]
    assert all(item["kind"] == "palette" for item in palette_items)
    assert [item["name"].casefold() for item in palette_items] == sorted(
        item["name"].casefold() for item in palette_items
    )
    assert all(
        item["kind"] != "saved"
        and item["key"] != "captured:saved1"
        and "scene_entity_id" not in item
        for item in scenes
    )

    by_key = {item["key"]: item for item in scenes}
    assert by_key["relax"]["icon"] == "mdi:sofa"
    assert len(by_key["relax"]["rgb_colors"]) == 1
    assert len(by_key["relax"]["brightness"]) == 1
    assert (
        by_key["candle"]["chips"],
        by_key["candle"]["color_preset"],
        by_key["candle"]["speed"],
        by_key["candle"]["default_speed"],
        len(by_key["candle"]["rgb_colors"]),
    ) == (
        len(HUE_EFFECTS["candle"].chips),
        1,
        DEFAULT_EFFECT_SPEED,
        DEFAULT_EFFECT_SPEED,
        len(HUE_EFFECTS["candle"].chips),
    )
    assert {
        k: (by_key[k]["min_speed"], by_key[k]["max_speed"])
        for k in ("candle", "underwater", "cosmos", "opal")
    } == {
        "candle": (0.0, 1.0),
        "underwater": (0.1984, 0.5),
        "cosmos": (0.25, 0.6151),
        "opal": (0.3889, 0.5794),
    }

    # Palette metadata: unrounded xy_colors when colors non-empty, omitted on CT-only palette.
    assert by_key["custom:hd"]["source"] == "custom"
    assert by_key["custom:hd"]["speed"] == 0.6
    assert by_key["custom:hd"]["xy_colors"] == [[0.6712345, 0.3189123], [0.1512345, 0.0612345]]
    assert by_key["savanna_sunset"]["source"] == "builtin"
    assert by_key["savanna_sunset"]["xy_colors"]
    assert by_key["custom:ct"]["source"] == "custom"
    assert by_key["custom:ct"]["speed"] == 0.45
    assert "xy_colors" not in by_key["custom:ct"]
    assert len(by_key["custom:ct"]["rgb_colors"]) == 1

    # Without zone_id, natural_light reflects the default built-in schedule (not zone custom slot).
    default_smart = by_key["natural_light"]
    assert default_smart["slot_key"] in STANDARD_SCENES
    assert default_smart["slot_label"] == manager.scene_label(None, default_smart["slot_key"])
    assert default_smart["rgb_colors"]
    assert default_smart["brightness"]

    # With zone_id, natural_light reflects the zone's custom schedule slot and swatch.
    reply_zone = await _send(reader, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
    assert _error(reply_zone) is None
    zone_smart = next(s for s in reply_zone["result"]["scenes"] if s["key"] == "natural_light")
    assert zone_smart["slot_key"] == "custom:hd"
    assert zone_smart["slot_label"] == "High Precision"
    assert zone_smart["rgb_colors"] == by_key["custom:hd"]["rgb_colors"]
    assert zone_smart["brightness"] == by_key["custom:hd"]["brightness"]

    # Unknown zone_id returns not_found.
    assert (
        _error(await _send(reader, type=f"{DOMAIN}/library", zone_id="999999"))
        == websocket_api.ERR_NOT_FOUND
    )


async def test_library_palette_categories(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """library exposes palette_categories and category on every built-in palette only."""
    reader = clients["reader"]
    for msg in ({"type": f"{DOMAIN}/library"}, {"type": f"{DOMAIN}/library", "zone_id": ZONE_ID}):
        reply = await _send(reader, **msg)
        assert _error(reply) is None
        result = reply["result"]
        assert result["palette_categories"] == list(PALETTE_CATEGORIES)

        scenes = result["scenes"]
        by_key = {item["key"]: item for item in scenes}
        builtins = [
            item for item in scenes if item["kind"] == "palette" and item["source"] == "builtin"
        ]
        assert len(builtins) == 133
        assert {item["category"] for item in builtins} == set(PALETTE_CATEGORIES)
        assert by_key["miami"]["category"] == "Race Day"
        assert by_key["malibu_pink"]["category"] == "Party vibes"
        assert by_key["savanna_sunset"]["category"] == "Cozy"
        assert by_key["stadium"]["category"] == "Sports live"

        for non_builtin in ("custom:a", "custom:b", "relax", "candle", "natural_light"):
            assert "category" not in by_key[non_builtin]


async def test_set_zone_scenes_errors_and_smart_schedule_guard(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """set_zone_scenes enforces permissions, unknown zone/scene, and smart schedule guard."""
    admin = clients["admin"]
    reader = clients["reader"]
    zone = loaded.runtime_data.zones[ZONE_ID]

    zone.captured_scenes.append(
        CapturedScene(
            key="captured:keep",
            name="Keep Me",
            scene_id=CAPTURED_SCENE_IDS.start,
            lamps={},
        )
    )

    assert (
        _error(
            await _send(
                reader, type=f"{DOMAIN}/set_zone_scenes", zone_id="999999", scenes=["relax"]
            )
        )
        == websocket_api.ERR_NOT_FOUND
    )
    assert (
        _error(
            await _send(
                reader,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["does_not_exist"],
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(reader, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["relax"])
        )
        == websocket_api.ERR_UNAUTHORIZED
    )
    assert (
        _error(
            await _send(admin, type=f"{DOMAIN}/set_zone_scenes", zone_id="999999", scenes=["relax"])
        )
        == websocket_api.ERR_NOT_FOUND
    )
    for bad_key in ("does_not_exist", "captured:keep"):
        assert (
            _error(
                await _send(
                    admin,
                    type=f"{DOMAIN}/set_zone_scenes",
                    zone_id=ZONE_ID,
                    scenes=["relax", bad_key],
                )
            )
            == ERR_UNKNOWN_SCENE
        ), bad_key

    # Custom smart schedule guard blocks removing a referenced scene while smart scene stays on.
    zone.smart_scenes = ["natural_light"]
    zone.smart_scene_schedules["natural_light"] = SmartSceneSchedule(
        key="natural_light",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "custom:a", 7, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 19, 0),
        ),
    )
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["natural_light", "relax"],
            )
        )
        == ERR_SCENE_IN_USE
    )

    # Unchecking BOTH the smart scene and its target scene together succeeds and prunes schedule.
    both_off = await _send(
        admin,
        type=f"{DOMAIN}/set_zone_scenes",
        zone_id=ZONE_ID,
        scenes=["relax", "custom:b"],
    )
    assert _error(both_off) is None
    assert zone.smart_scenes == []
    assert zone.smart_scene_schedules == {}
    assert zone.standard_scenes == ["relax"]
    assert zone.palettes == ["custom:b"]

    # Best-effort lamp removal failure forgets cached scene ids and still succeeds.
    manager = loaded.runtime_data
    relax_id = STANDARD_SCENES["relax"].scene_id
    manager._cache.set_stored(lamp(1).ieee, GROUP, relax_id, StaticSceneContent(254, 447))
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=HomeAssistantError("group temporarily unavailable"),
    ):
        drop_relax = await _send(
            admin, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["custom:b"]
        )
    assert _error(drop_relax) is None
    assert manager._cache.stored(lamp(1).ieee, GROUP, relax_id) is None


async def test_set_zone_scenes_updates_ha_entities_select_layout_and_lamps(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """set_zone_scenes syncs HA entities, select, layout, options, subscriber and lamp scenes."""
    admin, user, reader = clients["admin"], clients["user"], clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None

    # Create a saved scene to confirm set_zone_scenes preserves saved scenes untouched.
    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    cap = await _send(admin, type=f"{DOMAIN}/save_captured_scene", zone_id=ZONE_ID, name="Keep Me")
    assert _error(cap) is None
    saved_key = cap["result"]["key"]
    await hass.async_block_till_done()

    assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
    await reader.receive_json()

    # Activate dimmed (will be removed) and set a custom dashboard layout.
    await manager.async_activate(ZONE_ID, "dimmed")
    assert manager.zone_record(ZONE_ID).active_key == "dimmed"
    manager.set_dashboard_layout(
        ZONE_ID,
        {"order": ["relax", "dimmed", "bright"], "hidden": ["read"], "more": ["bright"]},
    )
    await _drain_events(reader)
    transport.clear()

    # Update scenes as ordinary user: natural_light keeps relax/read/nightlight/concentrate/
    # energize/rest stored on lamps, while dimmed/cool_bright/daylight_bright are removed.
    chosen = ["natural_light", "natural_light", "bright", "candle", "savanna_sunset", "custom:b"]
    reply = await _send(user, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=chosen)
    assert _error(reply) is None
    assert reply["result"] is None
    await hass.async_block_till_done()

    # Same manager instance proves no config entry reload; persisted options & saved scenes intact.
    assert loaded.runtime_data is manager
    persisted = loaded.options[CONF_ZONES][0]
    assert persisted["smart_scenes"] == zone.smart_scenes == ["natural_light"]
    assert persisted["standard_scenes"] == zone.standard_scenes == ["bright"]
    assert persisted["effects"] == zone.effects == ["candle"]
    assert persisted["palettes"] == zone.palettes == ["savanna_sunset", "custom:b"]
    assert any(s.key == saved_key for s in zone.captured_scenes)
    assert any(s["key"] == saved_key for s in persisted["captured_scenes"])
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager.dashboard_layouts[ZONE_ID] == {
        "order": ["natural_light", "candle", "savanna_sunset", "bright"],
        "hidden": [],
        "more": ["bright"],
    }

    # HA scene.* entities created for additions, kept for kept+saved, removed for removals.
    expected_keys = ("natural_light", "bright", "candle", "savanna_sunset", "custom:b", saved_key)
    for key in expected_keys:
        eid = entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{key}")
        assert eid is not None, key
        assert hass.states.get(eid) is not None, key
    for removed in ("dimmed", "relax", "read", "custom:a"):
        assert (
            entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{removed}") is None
        ), removed

    # Select entity options updated live.
    select_state = hass.states.get(select_entity_id)
    assert select_state is not None
    assert select_state.attributes["options"] == [
        "Natural light",
        "Bright",
        "Keep Me",
        "Candle",
        "custom:b",
        "Savanna sunset",
    ]

    # Subscriber received live zone_scenes with non-null scene_entity_id for newly added scenes.
    events = await _drain_events(reader)
    pushed_by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert set(pushed_by_key) == set(expected_keys)
    for added in ("natural_light", "candle", "savanna_sunset"):
        assert str(pushed_by_key[added]["scene_entity_id"]).startswith("scene.")

    # CMD_REMOVE_SCENE sent ONLY for dropped standard scenes NOT referenced by natural_light.
    removed_scene_ids = {
        struct.unpack("<HB", payload)[1]
        for _, cmd, payload in transport.requests
        if cmd == CMD_REMOVE_SCENE
    }
    assert removed_scene_ids == {
        STANDARD_SCENES["dimmed"].scene_id,
        STANDARD_SCENES["cool_bright"].scene_id,
        STANDARD_SCENES["daylight_bright"].scene_id,
    }


async def test_set_zone_scenes_unassigned_custom_palette_requires_admin(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Non-admins cannot use set_zone_scenes to attach unassigned custom palettes."""
    admin, user = clients["admin"], clients["user"]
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


async def test_set_zone_scenes_serializes_with_activation_and_stops_smart_timer(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """set_zone_scenes waits for in-flight activation, reports smart slots, and stops timers."""
    admin = clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    orig_dispatch = manager._dispatch_activation
    entered = asyncio.Event()
    proceed = asyncio.Event()

    async def slow_dispatch(activation: Any, **kwargs: Any) -> Any:
        entered.set()
        await proceed.wait()
        return await orig_dispatch(activation, **kwargs)

    with patch.object(manager, "_dispatch_activation", side_effect=slow_dispatch):
        activate_task = asyncio.create_task(manager.async_activate(ZONE_ID, "relax"))
        await entered.wait()
        set_task = asyncio.create_task(manager.async_set_zone_scenes(ZONE_ID, ["bright"]))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        assert manager._locks[ZONE_ID].locked()
        assert not set_task.done()
        assert "relax" in zone.standard_scenes
        proceed.set()
        await activate_task
        await set_task

    assert "relax" not in zone.standard_scenes
    assert manager.zone_record(ZONE_ID).active_key is None

    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["natural_light", "bright"],
            )
        )
        is None
    )
    await manager.async_activate(ZONE_ID, "natural_light")
    record = manager.zone_record(ZONE_ID)
    assert record.active_key == "natural_light"
    assert ZONE_ID in manager._smart_scenes._unsub_timers

    lib_reply = await _send(admin, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
    assert _error(lib_reply) is None
    smart_entry = next(s for s in lib_reply["result"]["scenes"] if s["key"] == "natural_light")
    assert smart_entry["slot_key"] == record.smart_slot_scene
    assert smart_entry["slot_label"]

    drop_smart = await _send(
        admin, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["bright"]
    )
    assert _error(drop_smart) is None
    assert record.active_key is None
    assert ZONE_ID not in manager._smart_scenes._unsub_timers


# ---- save_effect_settings ---------------------------------------------------


async def test_save_effect_settings_permissions_and_errors(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    local_auth: Any,
    clients: dict[str, Any],
) -> None:
    """save_effect_settings checks zone control, membership and valid ranges."""
    admin, user, reader = clients["admin"], clients["user"], clients["reader"]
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
                color_preset=2,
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
                color_preset=2,
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    for bad_msg in (
        {"zone_id": "999999", "effect_key": "candle", "color_preset": 2},
        {"zone_id": ZONE_ID, "effect_key": "fire", "color_preset": 2},
        {"zone_id": ZONE_ID, "effect_key": "unknown_effect", "color_preset": 2},
    ):
        assert (
            _error(await _send(user, type=f"{DOMAIN}/save_effect_settings", **bad_msg))
            == websocket_api.ERR_NOT_FOUND
        )

    assert (
        _error(
            await _send(
                user,
                type=f"{DOMAIN}/save_effect_settings",
                zone_id=ZONE_ID,
                effect_key="enchant",
                color_preset=2,
            )
        )
        == ERR_INVALID
    )

    for bad_schema in (
        {"zone_id": ZONE_ID, "effect_key": "candle", "color_preset": True},
        {"zone_id": ZONE_ID, "effect_key": "candle", "color_preset": 5},
        {"zone_id": ZONE_ID, "effect_key": "candle", "speed": True},
        {"zone_id": ZONE_ID, "effect_key": "candle", "speed": 1.2},
    ):
        assert (
            _error(await _send(user, type=f"{DOMAIN}/save_effect_settings", **bad_schema))
            == websocket_api.ERR_INVALID_FORMAT
        )


async def test_save_effect_settings_partial_update_reset_subscribe_and_apply(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """save_effect_settings persists without reload, pushes updates and preserves active dim."""
    user, reader = clients["user"], clients["reader"]
    manager = loaded.runtime_data
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    assert (
        _error(
            await _send(
                user,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["candle", "relax"],
            )
        )
        is None
    )
    assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
    await reader.receive_json()
    transport.clear()

    # Partial update: set colour preset 2 without applying -> no Zigbee traffic, persisted cleanly.
    res1 = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle",
        color_preset=2,
        apply=False,
    )
    assert _error(res1) is None
    assert res1["result"] == {"color_preset": 2, "speed": DEFAULT_EFFECT_SPEED}
    assert loaded.runtime_data is manager
    assert transport.signify_group_commands == []
    assert loaded.options[CONF_ZONES][0]["effect_settings"] == {"candle": {"color_preset": 2}}

    # Second partial update: change speed while preserving preset 2, then apply=True starts effect.
    res2 = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle",
        speed=0.25,
        apply=True,
    )
    assert _error(res2) is None
    assert res2["result"] == {"color_preset": 2, "speed": 0.25}
    candle = HUE_EFFECTS["candle"]
    default_level = level_from_percent(candle.default_brightness)
    # preset 2 is xy-only: DYNAMIC lamps 1 & 2 get xy while COLOR_TEMP lamp 3 drops xy -> unicast
    assert (
        lamp(1).ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(
            EFFECT_CANDLE, brightness=default_level, xy=candle.chips[1].xy, speed=0.25
        ),
    ) in transport.signify_commands
    assert (
        lamp(3).ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(EFFECT_CANDLE, brightness=default_level, speed=0.25),
    ) in transport.signify_commands

    # While candle is active and manually dimmed uniformly, applying preset 3 preserves dim level.
    transport.clear()
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, "on", {ATTR_BRIGHTNESS: 42})
    res3 = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle",
        color_preset=3,
        apply=True,
    )
    assert _error(res3) is None
    assert res3["result"] == {"color_preset": 3, "speed": 0.25}
    assert (
        lamp(1).ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(EFFECT_CANDLE, brightness=42, mireds=500, speed=0.25),
    ) in transport.signify_commands
    assert (
        lamp(4).ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(EFFECT_CANDLE, brightness=42, speed=0.25),
    ) in transport.signify_commands

    # Subscriber received live preset/speed updates; reset with None clears saved override.
    events = await _drain_events(reader)
    candle_push = next(s for s in events[-1]["zone_scenes"][ZONE_ID] if s["key"] == "candle")
    assert candle_push["color_preset"] == 3
    assert candle_push["speed"] == 0.25

    res_reset = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle",
        color_preset=None,
        speed=None,
    )
    assert _error(res_reset) is None
    assert res_reset["result"] == {"color_preset": 1, "speed": DEFAULT_EFFECT_SPEED}
    assert "effect_settings" not in loaded.options[CONF_ZONES][0]


async def test_save_effect_settings_live_reapply_skips_off_lamps(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """Re-applying an active effect sends only to on-lamps and persists even if send fails."""
    admin, user = clients["admin"], clients["user"]
    manager = loaded.runtime_data
    candle = HUE_EFFECTS["candle"]
    default_level = level_from_percent(candle.default_brightness)
    three_dynamic = [lamp(1), lamp(2), lamp(3, LampKind.DYNAMIC)]
    assert (
        _error(
            await _send(admin, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["candle"])
        )
        is None
    )
    for item in three_dynamic:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: default_level})

    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=three_dynamic):
        assert (
            _error(
                await _send(
                    user,
                    type=f"{DOMAIN}/save_effect_settings",
                    zone_id=ZONE_ID,
                    effect_key="candle",
                    color_preset=1,
                    apply=True,
                )
            )
            is None
        )
        assert len(transport.signify_group_commands) == 1

        transport.clear()
        hass.states.async_set(lamp(2).entity_id, STATE_OFF)
        for item in (lamp(1), lamp(3)):
            hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 60})
        assert (
            _error(
                await _send(
                    user,
                    type=f"{DOMAIN}/save_effect_settings",
                    zone_id=ZONE_ID,
                    effect_key="candle",
                    color_preset=2,
                    apply=True,
                )
            )
            is None
        )
        assert transport.signify_group_commands == []
        expected = hue_effect_payload(
            EFFECT_CANDLE, brightness=60, xy=candle.chips[1].xy, speed=DEFAULT_EFFECT_SPEED
        )
        stop = hue_stop_effect_payload()
        assert transport.signify_commands == [
            (lamp(1).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, stop),
            (lamp(3).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, stop),
            (lamp(1).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, expected),
            (lamp(3).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, expected),
        ]

        transport.clear()
        manager.zones[ZONE_ID] = replace(manager.zones[ZONE_ID], track_manual_changes=False)
        for item in (lamp(1), lamp(3)):
            hass.states.async_set(item.entity_id, STATE_OFF)
        assert (
            _error(
                await _send(
                    user,
                    type=f"{DOMAIN}/save_effect_settings",
                    zone_id=ZONE_ID,
                    effect_key="candle",
                    speed=0.3,
                    apply=True,
                )
            )
            is None
        )
        assert transport.signify_group_commands == []
        assert transport.signify_commands == []
        assert loaded.options[CONF_ZONES][0]["effect_settings"]["candle"] == {
            "color_preset": 2,
            "speed": 0.3,
        }

        hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 60})
        transport.unreachable.add(lamp(1).ieee)
        fail_res = await _send(
            user,
            type=f"{DOMAIN}/save_effect_settings",
            zone_id=ZONE_ID,
            effect_key="candle",
            speed=0.4,
            apply=True,
        )
        assert _error(fail_res) == websocket_api.ERR_HOME_ASSISTANT_ERROR
        assert loaded.options[CONF_ZONES][0]["effect_settings"]["candle"]["speed"] == 0.4


async def test_single_color_custom_palette_saves_previews_and_recalls_statically(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """Single-colour custom palettes save, preview, recall statically and stay static on toggle."""
    user = clients["user"]
    manager = loaded.runtime_data
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    transport.features[lamp(1).ieee] = FEATURES_GRADIENT
    one_color = [{"rgb": [255, 110, 40], "brightness": 75}]
    assert (
        _error(
            await _send(user, type=f"{DOMAIN}/preview_palette", zone_id=ZONE_ID, colors=one_color)
        )
        is None
    )
    assert (
        _error(await _send(user, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=False))
        is None
    )

    save_reply = await _send(
        user,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Single Glow",
        colors=one_color,
        speed=0.5,
    )
    assert _error(save_reply) is None
    palette_id = save_reply["result"]["palette_id"]
    assert len(manager.palettes[palette_id].colors) == 1

    transport.clear()
    await manager.async_activate(ZONE_ID, palette_id)
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert transport.unicasts == []
    slot_id = manager._cache.slot(ZONE_ID, palette_id)
    assert slot_id is not None
    assert transport.requests
    assert transport.signify_requests == []
    assert isinstance(manager._cache.stored(lamp(1).ieee, 0, slot_id), SceneContent)

    await manager.async_toggle_dynamic(ZONE_ID, enabled=True)
    assert manager.zone_record(ZONE_ID).dynamic is False
    await manager.async_toggle_dynamic(ZONE_ID, enabled=False)
    assert manager.zone_record(ZONE_ID).dynamic is False


async def test_shrunk_active_palette_stops_dynamic_and_restored_outcome_stays_static(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """Shrinking an animating palette to one colour still stops cleanly and stays static."""
    user = clients["user"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    created = await _send(
        user,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Shrink Test",
        colors=COLORS_TWO,
        speed=0.5,
    )
    assert _error(created) is None
    palette_id = created["result"]["palette_id"]

    await manager.async_activate(ZONE_ID, palette_id)
    assert manager.zone_record(ZONE_ID).dynamic is True

    shrunk = await _send(
        user,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id=palette_id,
        name="Shrink Test",
        colors=[{"rgb": [255, 110, 40], "brightness": 75}],
        speed=0.5,
    )
    assert _error(shrunk) is None
    assert len(manager.palettes[palette_id].colors) == 1

    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    transport.clear()
    await manager.async_toggle_dynamic(ZONE_ID, enabled=False)
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert transport.requests
    assert transport.signify_requests == []

    outcome = manager._restored_outcome(
        zone,
        [lamp(1)],
        ZoneStateRecord(active_key=palette_id, active_kind=SceneKind.PALETTE, dynamic=True),
    )
    assert outcome.animating == frozenset()


async def test_reset_zone_scenes_restores_defaults_and_preserves_custom_and_saved(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """reset_zone_scenes restores defaults, drops incompatible schedules, and keeps custom work."""
    admin, user = clients["admin"], clients["user"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]

    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    cap = await _send(admin, type=f"{DOMAIN}/save_captured_scene", zone_id=ZONE_ID, name="Keep Me")
    assert _error(cap) is None
    saved_key = cap["result"]["key"]
    await hass.async_block_till_done()

    await _send(
        admin,
        type=f"{DOMAIN}/set_zone_scenes",
        zone_id=ZONE_ID,
        scenes=["natural_light", "natures_colours", "relax", "prism", "savanna_sunset", "custom:a"],
    )
    zone.effect_settings["prism"] = EffectSettings(color_preset=2, speed=0.8)
    zone.smart_scene_schedules["natural_light"] = SmartSceneSchedule(
        "natural_light",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "savanna_sunset", 7, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 20, 0),
        ),
    )
    await hass.async_block_till_done()
    await manager.async_activate(ZONE_ID, "prism")
    assert manager.zone_record(ZONE_ID).active_key == "prism"

    reply = await _send(user, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) is None
    assert reply["result"] is None
    await hass.async_block_till_done()

    assert loaded.runtime_data is manager
    assert zone.smart_scenes == ["natural_light"]
    assert zone.standard_scenes == list(STANDARD_SCENE_KEYS)
    assert "cool_bright" in zone.standard_scenes
    assert zone.effects == []
    assert zone.effect_settings == {}
    assert zone.smart_scene_schedules == {}
    assert zone.palettes == ["custom:a"]
    assert any(s.key == saved_key for s in zone.captured_scenes)
    assert manager.zone_record(ZONE_ID).active_key is None

    persisted = loaded.options[CONF_ZONES][0]
    assert persisted["smart_scenes"] == ["natural_light"]
    assert persisted["standard_scenes"] == list(STANDARD_SCENE_KEYS)
    assert persisted["palettes"] == ["custom:a"]
    assert "effects" not in persisted
    assert "effect_settings" not in persisted
    assert "smart_scene_schedules" not in persisted


async def test_reset_zone_scenes_updates_ha_entities_select_layout_and_lamps(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    clients: dict[str, Any],
) -> None:
    """reset_zone_scenes clears layout and syncs HA entities, select and subscribers."""
    admin, user, reader = clients["admin"], clients["user"], clients["reader"]
    manager = loaded.runtime_data
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None

    await _send(
        admin,
        type=f"{DOMAIN}/set_zone_scenes",
        zone_id=ZONE_ID,
        scenes=["natural_light", "natures_colours", "relax", "prism", "savanna_sunset", "custom:a"],
    )
    await hass.async_block_till_done()
    await manager.async_activate(ZONE_ID, "prism")
    manager.set_dashboard_layout(
        ZONE_ID,
        {"order": ["custom:a", "prism"], "hidden": ["relax"], "more": ["prism"]},
    )

    assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
    await reader.receive_json()
    await _drain_events(reader)

    reply = await _send(user, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) is None
    await hass.async_block_till_done()

    assert manager.dashboard_layouts == {}
    expected_keys = ("natural_light", *STANDARD_SCENE_KEYS, "custom:a")
    for key in expected_keys:
        eid = entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{key}")
        assert eid is not None, key
    for removed in ("natures_colours", "prism", "savanna_sunset"):
        assert (
            entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{removed}") is None
        ), removed

    select_state = hass.states.get(select_entity_id)
    assert select_state is not None
    assert "Natural light" in select_state.attributes["options"]
    assert "Cool bright" in select_state.attributes["options"]
    assert "Prism" not in select_state.attributes["options"]

    events = await _drain_events(reader)
    latest = events[-1]
    assert latest["layouts"] == {}
    assert "natural_light" in latest["smart_slots"][ZONE_ID]
    assert {s["key"] for s in latest["zone_scenes"][ZONE_ID]} == set(expected_keys)


async def test_reset_zone_scenes_unknown_zone_returns_not_found(
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """reset_zone_scenes rejects an unknown zone with not_found."""
    reply = await _send(clients["admin"], type=f"{DOMAIN}/reset_zone_scenes", zone_id="999999")
    assert _error(reply) == websocket_api.ERR_NOT_FOUND
