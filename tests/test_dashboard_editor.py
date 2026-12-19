"""Tests for the ZHA Scenes dashboard editor websocket API."""

from __future__ import annotations

import asyncio
import math
import struct
from typing import Any
from unittest.mock import patch

from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.components import websocket_api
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
from homeassistant.helpers import entity_registry as er
from homeassistant.util.color import (
    color_temperature_kelvin_to_mired,
    color_temperature_mired_to_kelvin,
)
import probatio as vol
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser, async_mock_service
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.zha_scenes.builtin import (
    BUILTIN_EFFECT_KEYS,
    EFFECT_CATEGORIES,
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    STANDARD_SCENES,
)
from custom_components.zha_scenes.const import CONF_ZONES, DOMAIN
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
    DEFAULT_EFFECT_SPEED,
    DEFAULT_ZONE_SCENES,
    DEFAULT_ZONE_STANDARD_SCENES,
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
    ws_drain,
    ws_error as _error,
    ws_send as _send,
    ws_token as _token,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID

COLORS_TWO = [
    {"rgb": [255, 100, 50], "brightness": 80},
    {"rgb": [50, 100, 255], "brightness": 60},
]


# ---- Subscribe live zone_scenes sync ----------------------------------------


async def test_subscribe_pushes_zone_scenes_on_palette_lifecycle(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Subscribe includes zone_scenes initially and pushes live palette create/edit/delete."""
    admin = ws_clients["admin"]
    reader = ws_clients["reader"]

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
    await hass.async_block_till_done()
    events = await ws_drain(reader)
    by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert by_key[palette_id]["name"] == "Sunset Drift"
    assert by_key[palette_id]["source"] == "custom"
    assert by_key[palette_id]["speed"] == 0.4
    assert isinstance(by_key[palette_id]["scene_entity_id"], str)
    assert by_key[palette_id]["scene_entity_id"].startswith("scene.")
    assert len(by_key[palette_id]["xy_colors"]) == 2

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
    events = await ws_drain(reader)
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
    events = await ws_drain(reader)
    assert palette_id not in {scene["key"] for scene in events[-1]["zone_scenes"][ZONE_ID]}


async def test_subscribe_pushes_zone_scenes_on_captured_scene_lifecycle(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Subscribe pushes live zone_scenes updates when saved scenes are created/renamed/deleted."""
    admin = ws_clients["admin"]
    reader = ws_clients["reader"]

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
    await hass.async_block_till_done()
    events = await ws_drain(reader)
    by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert by_key[scene_key]["name"] == "Movie Time"
    assert by_key[scene_key]["kind"] == "saved"
    assert isinstance(by_key[scene_key]["scene_entity_id"], str)
    assert by_key[scene_key]["scene_entity_id"].startswith("scene.")

    rename = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Cinema Night",
    )
    assert _error(rename) is None
    events = await ws_drain(reader)
    by_key = {scene["key"]: scene for scene in events[-1]["zone_scenes"][ZONE_ID]}
    assert by_key[scene_key]["name"] == "Cinema Night"

    drop = await _send(
        admin,
        type=f"{DOMAIN}/delete_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
    )
    assert _error(drop) is None
    events = await ws_drain(reader)
    assert scene_key not in {scene["key"] for scene in events[-1]["zone_scenes"][ZONE_ID]}


# ---- save_palette -----------------------------------------------------------


async def test_save_copy_replaces_original(
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """A copy saved with `replaces` takes the built-in's place in this room only."""
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    manager.set_dashboard_layout(
        ZONE_ID, {"order": ["relax", "bright", "read"], "hidden": ["bright"]}
    )
    other = ZoneConfig(group_id=None, entity_id="light.lamp_02", ieee=lamp(2).ieee)
    other.standard_scenes = ["bright"]
    manager.zones[other.zone_id] = other

    reply = await _send(
        ws_clients["user"],
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="My Bright",
        colors=COLORS_TWO,
        replaces="bright",
    )
    assert _error(reply) is None
    copy_id = reply["result"]["palette_id"]
    assert manager.dashboard_layouts[ZONE_ID] == {
        "order": ["relax", copy_id, "read"],
        "hidden": [copy_id],
    }
    assert "bright" not in zone.standard_scenes
    assert copy_id in zone.palettes
    # The sharing room keeps the original and just gets the copy.
    assert other.standard_scenes == ["bright"]
    assert copy_id in other.palettes
    assert manager.dashboard_layouts[other.zone_id]["order"][-1] == copy_id


async def test_save_palette_create_no_reload_updates_options_layout_and_entities(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    ws_clients: dict[str, Any],
) -> None:
    """Creating a palette persists options, updates layout visibly, adds entity without reload."""
    manager = loaded.runtime_data
    assert ZONE_ID not in manager.dashboard_layouts

    reply = await _send(
        ws_clients["user"],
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

    # The first add creates a layout from the room's order, with the new scene last and visible.
    layout = manager.dashboard_layouts[ZONE_ID]
    assert layout["order"][-1] == palette_id
    assert set(layout["order"]) == {
        scene.key for scene in manager.zone_ordered_scenes(manager.zones[ZONE_ID])
    }
    assert layout["hidden"] == []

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
    ws_clients: dict[str, Any],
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
        ws_clients["admin"],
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
        ws_clients["admin"],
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
    ws_clients: dict[str, Any],
) -> None:
    """save_palette enforces name, schema, boolean rejection, and MAX_CUSTOM_PALETTES."""
    admin = ws_clients["admin"]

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


# ---- delete_palette ---------------------------------------------------------


async def test_delete_palette_clears_active_and_respects_smart_schedule_guard(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """delete_palette clears active zone state and blocks when used in an offered smart schedule."""
    admin = ws_clients["admin"]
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
    ws_clients: dict[str, Any],
) -> None:
    """Preview handles missing groups, keeps first snapshot, and restores active or smart scene."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    # Missing ZHA group surfaces cleanly as not_found without storing a snapshot.
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=HomeAssistantError("group gone"),
    ):
        missing = await _send(
            admin,
            type=f"{DOMAIN}/preview_palette",
            zone_id=ZONE_ID,
            colors=COLORS_TWO,
        )
    assert _error(missing) == websocket_api.ERR_NOT_FOUND
    assert ZONE_ID not in manager._preview_snapshots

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
                ws_clients["reader"],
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
                ws_clients["reader"],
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
    assert (
        first_snapshot.active_key,
        first_snapshot.brightness,
        first_snapshot.speed,
        first_snapshot.dynamic,
    ) == ("custom:a", 180, 0.35, True)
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
    assert (restored.active_key, restored.brightness, restored.speed, restored.dynamic) == (
        "custom:a",
        180,
        0.35,
        True,
    )

    # Cancelling a preview with restore=True also restores an active smart scene.
    manager.zones[ZONE_ID].smart_scenes = ["natural_light"]
    await manager.async_activate(ZONE_ID, "natural_light")
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"
    assert (
        _error(
            await _send(admin, type=f"{DOMAIN}/preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
        )
        is None
    )
    assert manager.zone_record(ZONE_ID).active_key is None
    assert (
        _error(await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=True))
        is None
    )
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"


async def test_preview_palette_restore_lamp_states_and_discard_and_on_off(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    lamps: list[Lamp],
    ws_clients: dict[str, Any],
) -> None:
    """When no scene was active, restore=True restores lamp_states; restore=False discards."""
    admin = ws_clients["admin"]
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


# ---- save_captured_scene & delete_captured_scene ----------------------------


async def test_save_captured_scene_create_rename_and_replace(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    ws_clients: dict[str, Any],
) -> None:
    """Captured scene supports create, live entity rename, and replace with cache invalidation."""
    admin = ws_clients["admin"]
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
    ws_clients: dict[str, Any],
) -> None:
    """delete_captured_scene respects smart schedule guard, clears active zone, sends Remove."""
    admin = ws_clients["admin"]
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


async def test_captured_scene_errors_and_limits(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """save_captured_scene and delete_captured_scene enforce validation errors and limits."""
    admin = ws_clients["admin"]
    zone = loaded.runtime_data.zones[ZONE_ID]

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


async def test_active_rename_keeps_select_current_option(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    ws_clients: dict[str, Any],
) -> None:
    """Renaming an active custom palette or saved scene updates the select state."""
    admin = ws_clients["admin"]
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
    ws_clients: dict[str, Any],
) -> None:
    """Preview snapshots clear on non-preview activation and WS disconnect (respecting owner)."""
    admin = ws_clients["admin"]
    user = ws_clients["user"]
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
    ws_clients: dict[str, Any],
) -> None:
    """Toggling dynamic preserves preview snapshot, and closing mid-preview still restores."""
    admin = ws_clients["admin"]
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


async def test_reload_order_push_includes_created_scene_entity_id(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Reload-surviving subscriptions still receive registered scene_entity_id on creates."""
    admin = ws_clients["admin"]
    reader = ws_clients["reader"]

    assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
    await reader.receive_json()

    # Reload reconnects scene.py's SIGNAL_LIBRARY_UPDATED listener after this subscription.
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    await ws_drain(reader)

    created_pal = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Post-Reload Palette",
        colors=COLORS_TWO,
    )
    assert _error(created_pal) is None
    pal_id = created_pal["result"]["palette_id"]
    await hass.async_block_till_done()
    events = await ws_drain(reader)
    pushed_pal = next(s for s in events[-1]["zone_scenes"][ZONE_ID] if s["key"] == pal_id)
    assert isinstance(pushed_pal["scene_entity_id"], str)
    assert pushed_pal["scene_entity_id"].startswith("scene.")

    hass.states.async_set("light.lamp_01", "on", {ATTR_BRIGHTNESS: 200})
    created_cap = await _send(
        admin,
        type=f"{DOMAIN}/save_captured_scene",
        zone_id=ZONE_ID,
        name="Post-Reload Shot",
    )
    assert _error(created_cap) is None
    cap_key = created_cap["result"]["key"]
    await hass.async_block_till_done()
    events = await ws_drain(reader)
    pushed_cap = next(s for s in events[-1]["zone_scenes"][ZONE_ID] if s["key"] == cap_key)
    assert isinstance(pushed_cap["scene_entity_id"], str)
    assert pushed_cap["scene_entity_id"].startswith("scene.")


# ---- library & set_zone_scenes ----------------------------------------------


async def test_library_catalog_order_fields_and_smart_slots(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """library returns full catalog in order with kind metadata and zone-aware smart slots."""
    reader = ws_clients["reader"]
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
    assert reply_default["result"]["palette_categories"] == list(PALETTE_CATEGORIES)
    assert reply_default["result"]["effect_categories"] == [
        {"key": key, "name": name, "effects": list(effects)}
        for key, name, effects in EFFECT_CATEGORIES
    ]
    scenes = reply_default["result"]["scenes"]
    assert [(item["kind"], item["key"]) for item in scenes] == [
        (kind.value, key) for kind, key, _ in manager.available_scene_options()
    ]

    # Verify strict section order: SMART -> STANDARD -> EFFECT -> sorted PALETTE; never SAVED.
    smart_end = len(SMART_SCENE_KEYS)
    std_end = smart_end + len(STANDARD_SCENES)
    eff_end = std_end + len(BUILTIN_EFFECT_KEYS)
    assert [item["key"] for item in scenes[:smart_end]] == list(SMART_SCENE_KEYS)
    assert [item["key"] for item in scenes[smart_end:std_end]] == list(STANDARD_SCENES)
    assert [item["key"] for item in scenes[std_end:eff_end]] == list(BUILTIN_EFFECT_KEYS)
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
        by_key["candle"]["source"],
        by_key["candle"]["base"],
        by_key["candle"]["preset"],
        by_key["candle"]["chip_name"],
        by_key["candle"]["speed"],
        by_key["candle"]["default_speed"],
        len(by_key["candle"]["rgb_colors"]),
        "chips" in by_key["candle"],
        "color_preset" in by_key["candle"],
        by_key["fire:2"]["base"],
        by_key["fire:2"]["preset"],
        by_key["fire:2"]["chip_name"],
    ) == (
        "builtin",
        "candle",
        1,
        "Default",
        DEFAULT_EFFECT_SPEED,
        DEFAULT_EFFECT_SPEED,
        1,
        False,
        False,
        "fire",
        2,
        "Purple",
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
    assert (
        by_key["custom:hd"]["source"],
        by_key["custom:hd"]["speed"],
        by_key["custom:hd"]["xy_colors"],
    ) == ("custom", 0.6, [[0.6712345, 0.3189123], [0.1512345, 0.0612345]])
    assert (by_key["savanna_sunset"]["source"], by_key["savanna_sunset"]["category"]) == (
        "builtin",
        "Cozy",
    )
    assert by_key["savanna_sunset"]["xy_colors"]
    assert (
        by_key["custom:ct"]["source"],
        by_key["custom:ct"]["speed"],
        len(by_key["custom:ct"]["rgb_colors"]),
        by_key["custom:ct"]["color_temperature"],
    ) == (
        "custom",
        0.45,
        1,
        {"kelvin": color_temperature_mired_to_kelvin(350), "mirek": 350, "brightness": 70},
    )
    relax_ct = by_key["relax"]["color_temperature"]
    assert relax_ct == {
        "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["relax"].mireds),
        "mirek": STANDARD_SCENES["relax"].mireds,
        "brightness": round(STANDARD_SCENES["relax"].brightness),
    }
    assert "xy_colors" not in by_key["custom:ct"]
    assert all(
        "category" not in by_key[key]
        for key in ("custom:hd", "custom:ct", "relax", "candle", "natural_light")
    )

    # Without zone_id, natural_light reflects the default built-in schedule (not zone custom slot).
    default_smart = by_key["natural_light"]
    assert default_smart["slot_key"] in STANDARD_SCENES
    assert default_smart["slot_label"] == manager.scene_label(None, default_smart["slot_key"])
    assert default_smart["rgb_colors"]
    assert default_smart["brightness"]

    # With zone_id, natural_light reflects the zone's custom schedule slot and swatch.
    reply_zone = await _send(reader, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
    assert _error(reply_zone) is None
    assert reply_zone["result"]["palette_categories"] == list(PALETTE_CATEGORIES)
    zone_smart = next(s for s in reply_zone["result"]["scenes"] if s["key"] == "natural_light")
    assert (
        zone_smart["slot_key"],
        zone_smart["slot_label"],
        zone_smart["rgb_colors"],
        zone_smart["brightness"],
    ) == (
        "custom:hd",
        "High Precision",
        by_key["custom:hd"]["rgb_colors"],
        by_key["custom:hd"]["brightness"],
    )

    # Unknown zone_id returns not_found.
    assert (
        _error(await _send(reader, type=f"{DOMAIN}/library", zone_id="999999"))
        == websocket_api.ERR_NOT_FOUND
    )


async def test_set_zone_scenes_errors_and_smart_schedule_guard(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """set_zone_scenes enforces permissions, unknown zone/scene, and smart schedule guard."""
    admin = ws_clients["admin"]
    reader = ws_clients["reader"]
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


async def test_set_zone_scenes_updates_ha_entities_select_layout_and_lamps(  # noqa: PLR0915
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """set_zone_scenes syncs HA entities, select, layout, options, subscriber and lamp scenes."""
    admin, user, reader = ws_clients["admin"], ws_clients["user"], ws_clients["reader"]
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
        {"order": ["relax", "dimmed", "bright"], "hidden": ["read"]},
    )
    await ws_drain(reader)
    transport.clear()

    # A single-light room shares lamp 1 with the group, so scenes added to the group reach it.
    shared = ZoneConfig(
        group_id=None, entity_id="light.lamp_01", ieee=lamp(1).ieee, standard_scenes=[]
    )
    manager.zones[shared.zone_id] = shared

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
        "order": ["bright", "natural_light", "candle", "savanna_sunset"],
        "hidden": [],
    }

    assert shared.effects == ["candle"]
    assert "savanna_sunset" in shared.palettes
    assert manager.dashboard_layouts[shared.zone_id]["order"][-1] == "savanna_sunset"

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
    events = await ws_drain(reader)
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


async def test_set_zone_scenes_serializes_with_activation_and_stops_smart_timer(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """set_zone_scenes waits for in-flight activation, reports smart slots, and stops timers."""
    admin = ws_clients["admin"]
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


async def test_save_effect_settings_errors(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """save_effect_settings checks built-in effect membership and valid speed ranges."""
    admin, user = ws_clients["admin"], ws_clients["user"]
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["candle:2", "enchant", "relax"],
            )
        )
        is None
    )

    for bad_msg in (
        {"zone_id": "999999", "effect_key": "candle:2", "speed": 0.4},
        {"zone_id": ZONE_ID, "effect_key": "fire", "speed": 0.4},
        {"zone_id": ZONE_ID, "effect_key": "unknown_effect", "speed": 0.4},
    ):
        assert (
            _error(await _send(user, type=f"{DOMAIN}/save_effect_settings", **bad_msg))
            == websocket_api.ERR_NOT_FOUND
        )

    for bad_schema in (
        {"zone_id": ZONE_ID, "effect_key": "candle:2", "speed": True},
        {"zone_id": ZONE_ID, "effect_key": "candle:2", "speed": 1.2},
        {"zone_id": ZONE_ID, "effect_key": "candle:2", "color_preset": 2},
    ):
        assert (
            _error(await _send(user, type=f"{DOMAIN}/save_effect_settings", **bad_schema))
            == websocket_api.ERR_INVALID_FORMAT
        )


async def test_save_effect_settings_partial_update_reset_subscribe_and_apply(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """save_effect_settings persists speed, pushes updates, and preserves dim levels."""
    user, reader = ws_clients["user"], ws_clients["reader"]
    manager = loaded.runtime_data
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    assert (
        _error(
            await _send(
                user,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["candle:2", "candle:3", "relax"],
            )
        )
        is None
    )
    assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
    await reader.receive_json()
    transport.clear()

    # Save speed on candle:2 without applying -> no Zigbee traffic, persisted cleanly.
    res1 = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle:2",
        speed=0.25,
        apply=False,
    )
    assert _error(res1) is None
    assert res1["result"] == {"speed": 0.25}
    assert loaded.runtime_data is manager
    assert transport.signify_group_commands == []
    assert loaded.options[CONF_ZONES][0]["effect_settings"] == {"candle:2": {"speed": 0.25}}

    # apply=True starts candle:2 (xy-only preset 2 -> COLOR_TEMP drops xy -> unicast).
    res2 = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle:2",
        speed=0.25,
        apply=True,
    )
    assert _error(res2) is None
    assert res2["result"] == {"speed": 0.25}
    candle = HUE_EFFECTS["candle"]
    default_level = level_from_percent(candle.default_brightness)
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

    # While candle:2 is active and manually dimmed uniformly, updating speed preserves dim level.
    transport.clear()
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, "on", {ATTR_BRIGHTNESS: 42})
    res3 = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle:2",
        speed=0.35,
        apply=True,
    )
    assert _error(res3) is None
    assert res3["result"] == {"speed": 0.35}
    assert (
        lamp(1).ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(EFFECT_CANDLE, brightness=42, xy=candle.chips[1].xy, speed=0.35),
    ) in transport.signify_commands
    assert (
        lamp(4).ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(EFFECT_CANDLE, brightness=42, speed=0.35),
    ) in transport.signify_commands

    # Subscriber received live speed updates; reset with None clears saved override.
    events = await ws_drain(reader)
    candle_push = next(s for s in events[-1]["zone_scenes"][ZONE_ID] if s["key"] == "candle:2")
    assert candle_push["speed"] == 0.35

    res_reset = await _send(
        user,
        type=f"{DOMAIN}/save_effect_settings",
        zone_id=ZONE_ID,
        effect_key="candle:2",
        speed=None,
    )
    assert _error(res_reset) is None
    assert res_reset["result"] == {"speed": DEFAULT_EFFECT_SPEED}
    assert "effect_settings" not in loaded.options[CONF_ZONES][0]


async def test_save_effect_settings_live_reapply_skips_off_lamps(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """Re-applying an active effect sends only to on-lamps and persists even if send fails."""
    admin, user = ws_clients["admin"], ws_clients["user"]
    candle = HUE_EFFECTS["candle"]
    default_level = level_from_percent(candle.default_brightness)
    three_dynamic = [lamp(1), lamp(2), lamp(3, LampKind.DYNAMIC)]
    assert (
        _error(
            await _send(
                admin, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["candle:2"]
            )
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
                    effect_key="candle:2",
                    speed=0.5,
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
                    effect_key="candle:2",
                    speed=0.25,
                    apply=True,
                )
            )
            is None
        )
        assert transport.signify_group_commands == []
        expected = hue_effect_payload(
            EFFECT_CANDLE, brightness=60, xy=candle.chips[1].xy, speed=0.25
        )
        stop = hue_stop_effect_payload()
        assert transport.signify_commands == [
            (lamp(1).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, stop),
            (lamp(3).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, stop),
            (lamp(1).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, expected),
            (lamp(3).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, expected),
        ]

        hass.states.async_set(lamp(3).entity_id, STATE_OFF)
        transport.unreachable.add(lamp(1).ieee)
        fail_res = await _send(
            user,
            type=f"{DOMAIN}/save_effect_settings",
            zone_id=ZONE_ID,
            effect_key="candle:2",
            speed=0.4,
            apply=True,
        )
        assert _error(fail_res) == websocket_api.ERR_HOME_ASSISTANT_ERROR
        assert loaded.options[CONF_ZONES][0]["effect_settings"]["candle:2"]["speed"] == 0.4


async def test_custom_effect_crud_preview_disconnect_and_reset_preserves(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
) -> None:
    """Custom effects support xy/rgb/kelvin CRUD, live preview cleanup, limit and reset."""
    admin, user = ws_clients["admin"], ws_clients["user"]
    manager = loaded.runtime_data
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    # Reject invalid colour count (0 or >1 of xy/rgb/kelvin).
    for bad_color in ({}, {"xy": [0.2, 0.3], "kelvin": 2700}):
        res = await _send(
            user,
            type=f"{DOMAIN}/save_custom_effect",
            zone_id=ZONE_ID,
            base="candle",
            name="Bad colour",
            brightness=60,
            speed=0.4,
            **bad_color,
        )
        assert _error(res) == ERR_INVALID

    # Create with xy, duplicate name check, edit with kelvin & active zone refresh.
    created = await _send(
        user,
        type=f"{DOMAIN}/save_custom_effect",
        zone_id=ZONE_ID,
        base="fire",
        name="My Fire",
        speed=0.7,
        xy=[0.2, 0.65],
        apply_to_all_zones=True,
    )
    assert _error(created) is None
    eff_key = created["result"]["effect_key"]
    # Brightness defaults to the base effect's default.
    assert manager.effects[eff_key].brightness == HUE_EFFECTS["fire"].default_brightness
    assert eff_key.startswith("effect:")
    assert eff_key in manager.zones[ZONE_ID].effects

    dup = await _send(
        user,
        type=f"{DOMAIN}/save_custom_effect",
        zone_id=ZONE_ID,
        base="candle",
        name="my fire",
        brightness=50,
        speed=0.5,
        rgb=[255, 100, 50],
    )
    assert _error(dup) == ERR_NAME_TAKEN

    # Edit active custom effect to kelvin and another base -> re-applies live using kelvin->mireds.
    await manager.async_activate(ZONE_ID, eff_key)
    transport.clear()
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 120})
    edited = await _send(
        user,
        type=f"{DOMAIN}/save_custom_effect",
        zone_id=ZONE_ID,
        effect_key=eff_key,
        base="candle",
        name="Warm Fire",
        brightness=80,
        speed=0.3,
        kelvin=2700,
    )
    assert _error(edited) is None
    # the edit honours the base the client picked
    assert manager.effects[eff_key].base == "candle"
    assert manager.effects[eff_key].mireds == color_temperature_kelvin_to_mired(2700)
    assert transport.signify_commands

    # Library includes custom effect with single-colour payload and color_temperature.
    lib = await _send(user, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
    entry = next(s for s in lib["result"]["scenes"] if s["key"] == eff_key)
    assert (entry["source"], entry["base"], entry["name"], entry["brightness"], entry["speed"]) == (
        "custom",
        "candle",
        "Warm Fire",
        [80],
        0.3,
    )
    assert entry["color_temperature"]["kelvin"] == color_temperature_mired_to_kelvin(
        color_temperature_kelvin_to_mired(2700)
    )

    # reset_zone_scenes preserves custom effects.
    assert _error(await _send(user, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)) is None
    assert eff_key in manager.zones[ZONE_ID].effects

    # preview_effect starts effect and restores/stops on WS disconnect.
    manager.async_clear_zone(ZONE_ID)
    preview_ws = await hass_ws_client(hass, await _token(hass, hass_admin_user))
    transport.clear()
    prev = await _send(
        preview_ws,
        type=f"{DOMAIN}/preview_effect",
        zone_id=ZONE_ID,
        base="candle",
        brightness=50,
        speed=0.4,
        rgb=[255, 160, 40],
    )
    assert _error(prev) is None
    assert manager.has_preview(ZONE_ID)
    transport.clear()
    await preview_ws.close()
    await hass.async_block_till_done()
    assert not manager.has_preview(ZONE_ID)
    assert (
        lamp(1).ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_stop_effect_payload(),
    ) in transport.signify_commands

    # Capacity limit enforced.
    with patch("custom_components.zha_scenes.dashboard.MAX_CUSTOM_EFFECTS", 1):
        over = await _send(
            admin,
            type=f"{DOMAIN}/save_custom_effect",
            zone_id=ZONE_ID,
            base="candle",
            name="Overflow",
            brightness=50,
            speed=0.5,
            rgb=[255, 0, 0],
        )
        assert _error(over) == ERR_TOO_MANY

    # Delete removes effect from library, zones, and active record.
    await manager.async_activate(ZONE_ID, eff_key)
    assert (
        _error(
            await _send(
                admin, type=f"{DOMAIN}/delete_custom_effect", zone_id=ZONE_ID, effect_key=eff_key
            )
        )
        is None
    )
    assert eff_key not in manager.effects
    assert eff_key not in manager.zones[ZONE_ID].effects
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_single_color_custom_palette_saves_previews_and_shrunk_stays_static(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """Single-colour and shrunk palettes stay static on recall, toggle and restore."""
    user = ws_clients["user"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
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

    await manager.async_toggle_dynamic(ZONE_ID, enabled=False)
    assert manager.zone_record(ZONE_ID).dynamic is False
    await manager.async_toggle_dynamic(ZONE_ID, enabled=True)
    assert manager.zone_record(ZONE_ID).dynamic is False

    # Shrinking an animating multi-colour palette to one colour stops dynamic and stays static.
    created = await _send(
        user,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Shrink Test",
        colors=COLORS_TWO,
        speed=0.5,
    )
    assert _error(created) is None
    shrunk_id = created["result"]["palette_id"]

    await manager.async_activate(ZONE_ID, shrunk_id)
    assert manager.zone_record(ZONE_ID).dynamic is True

    shrunk = await _send(
        user,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id=shrunk_id,
        name="Shrink Test",
        colors=one_color,
        speed=0.5,
    )
    assert _error(shrunk) is None
    assert len(manager.palettes[shrunk_id].colors) == 1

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
        ZoneStateRecord(active_key=shrunk_id, active_kind=SceneKind.PALETTE, dynamic=True),
    )
    assert outcome.animating == frozenset()


async def test_reset_zone_scenes_restores_defaults_syncs_entities_and_validates(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    ws_clients: dict[str, Any],
) -> None:
    """reset_zone_scenes rejects unknown zones, restores defaults, and syncs HA/subscribers."""
    admin, user, reader = ws_clients["admin"], ws_clients["user"], ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None

    # Unknown zone returns not_found.
    unknown = await _send(admin, type=f"{DOMAIN}/reset_zone_scenes", zone_id="999999")
    assert _error(unknown) == websocket_api.ERR_NOT_FOUND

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
    zone.effect_settings["prism"] = EffectSettings(speed=0.8)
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
    manager.set_dashboard_layout(
        ZONE_ID,
        {"order": ["custom:a", "prism"], "hidden": ["relax"]},
    )

    assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
    await reader.receive_json()
    await ws_drain(reader)

    reply = await _send(user, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reply) is None
    assert reply["result"] is None
    await hass.async_block_till_done()

    expected_standard = [k for k in STANDARD_SCENE_KEYS if k in DEFAULT_ZONE_STANDARD_SCENES]
    assert loaded.runtime_data is manager
    assert (zone.smart_scenes, zone.standard_scenes, zone.effects, zone.palettes) == (
        ["natural_light"],
        expected_standard,
        [],
        ["custom:a"],
    )
    assert (zone.effect_settings, zone.smart_scene_schedules) == ({}, {})
    assert any(s.key == saved_key for s in zone.captured_scenes)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager.dashboard_layouts == {}

    persisted = loaded.options[CONF_ZONES][0]
    assert (persisted["smart_scenes"], persisted["standard_scenes"], persisted["palettes"]) == (
        ["natural_light"],
        expected_standard,
        ["custom:a"],
    )
    assert all(k not in persisted for k in ("effects", "effect_settings", "smart_scene_schedules"))

    expected_keys = ("natural_light", *expected_standard, "custom:a", saved_key)
    for key in expected_keys:
        assert entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{key}"), key
    for removed in (
        "natures_colours",
        "prism",
        "savanna_sunset",
        "dimmed",
        "bright",
        "daylight_bright",
    ):
        assert (
            entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{removed}") is None
        ), removed

    select_state = hass.states.get(select_entity_id)
    assert select_state is not None
    assert {"Natural light", "Cool bright"} <= set(select_state.attributes["options"])
    assert "Prism" not in select_state.attributes["options"]

    latest = (await ws_drain(reader))[-1]
    assert latest["layouts"] == {}
    assert "natural_light" in latest["smart_slots"][ZONE_ID]
    assert {s["key"] for s in latest["zone_scenes"][ZONE_ID]} == set(expected_keys)
    assert latest["default_scenes"] == list(DEFAULT_ZONE_SCENES)


async def test_save_and_preview_palette_color_temperature(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """save_palette and preview_palette accept, serialize, preserve, clear, and validate CT."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/preview_palette",
                zone_id=ZONE_ID,
                colors=COLORS_TWO,
                color_temperature={"kelvin": 2700, "brightness": 45},
            )
        )
        is None
    )
    expected_mirek = color_temperature_kelvin_to_mired(2700)
    ct_preview = {call.data["entity_id"]: call.data for call in turn_on}["light.lamp_03"]
    assert ct_preview[ATTR_COLOR_TEMP_KELVIN] == color_temperature_mired_to_kelvin(expected_mirek)
    assert ct_preview["brightness"] == 115
    assert (
        _error(await _send(admin, type=f"{DOMAIN}/end_preview", zone_id=ZONE_ID, restore=False))
        is None
    )

    created = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Mixed Cozy",
        colors=COLORS_TWO,
        speed=0.5,
        color_temperature={"kelvin": 2700, "brightness": 45},
    )
    assert _error(created) is None
    pid = created["result"]["palette_id"]
    assert manager.palettes[pid].color_temperature == ColorTemperature(
        mirek=expected_mirek, brightness=45.0
    )

    cfg = await _send(reader, type=f"{DOMAIN}/config")
    by_key = {s["key"]: s for s in cfg["result"]["zones"][0]["scenes"]}
    assert by_key[pid]["color_temperature"] == {
        "kelvin": color_temperature_mired_to_kelvin(expected_mirek),
        "mirek": expected_mirek,
        "brightness": 45,
    }

    # Editing with the returned kelvin preserves exact mirek.
    edited = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id=pid,
        name="Mixed Cozy",
        colors=COLORS_TWO,
        color_temperature={
            "kelvin": color_temperature_mired_to_kelvin(expected_mirek),
            "brightness": 60,
        },
    )
    assert _error(edited) is None
    assert manager.palettes[pid].color_temperature == ColorTemperature(
        mirek=expected_mirek, brightness=60.0
    )

    # Omitting color_temperature on edit preserves existing CT instead of clearing it.
    omitted = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id=pid,
        name="Mixed Cozy",
        colors=COLORS_TWO,
    )
    assert _error(omitted) is None
    assert manager.palettes[pid].color_temperature == ColorTemperature(
        mirek=expected_mirek, brightness=60.0
    )

    # Passing null clears color_temperature back to Auto (Planckian).
    cleared = await _send(
        admin,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        palette_id=pid,
        name="Mixed Cozy",
        colors=COLORS_TWO,
        color_temperature=None,
    )
    assert _error(cleared) is None
    assert manager.palettes[pid].color_temperature is None
    cfg2 = await _send(reader, type=f"{DOMAIN}/config")
    by_key2 = {s["key"]: s for s in cfg2["result"]["zones"][0]["scenes"]}
    assert "color_temperature" not in by_key2[pid]

    # Read-only user cannot save a palette with color_temperature.
    assert (
        _error(
            await _send(
                reader,
                type=f"{DOMAIN}/save_palette",
                zone_id=ZONE_ID,
                name="Denied CT",
                colors=COLORS_TWO,
                color_temperature={"kelvin": 2700, "brightness": 50},
            )
        )
        == websocket_api.ERR_UNAUTHORIZED
    )

    # Invalid color_temperature payloads are rejected on both commands.
    for bad_ct in (
        {"kelvin": True, "brightness": 50},
        {"kelvin": 2700, "brightness": False},
        {"kelvin": 2700.5, "brightness": 50},
        {"kelvin": "2700", "brightness": 50},
        {"kelvin": 1499, "brightness": 50},
        {"kelvin": 9001, "brightness": 50},
        {"kelvin": 2700, "brightness": 0},
        {"kelvin": 2700, "brightness": 101},
        {"kelvin": 2700},
    ):
        assert (
            _error(
                await _send(
                    admin,
                    type=f"{DOMAIN}/save_palette",
                    zone_id=ZONE_ID,
                    name="Bad CT",
                    colors=COLORS_TWO,
                    color_temperature=bad_ct,
                )
            )
            == websocket_api.ERR_INVALID_FORMAT
        ), bad_ct
        assert (
            _error(
                await _send(
                    admin,
                    type=f"{DOMAIN}/preview_palette",
                    zone_id=ZONE_ID,
                    colors=COLORS_TWO,
                    color_temperature=bad_ct,
                )
            )
            == websocket_api.ERR_INVALID_FORMAT
        ), bad_ct
