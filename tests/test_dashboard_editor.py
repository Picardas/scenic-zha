"""Tests for the Scenic-ZHA dashboard editor websocket API."""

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

from custom_components.scenic_zha.builtin import (
    BUILTIN_EFFECT_KEYS,
    BUILTIN_EFFECT_SCENES,
    CT_SUPPORTED_EFFECTS,
    EFFECT_CATEGORIES,
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    SMART_SCENES,
    STANDARD_SCENES,
)
from custom_components.scenic_zha.const import CONF_DEFAULT_SCENES, CONF_ZONES, DOMAIN
from custom_components.scenic_zha.dashboard import (
    ERR_INVALID,
    ERR_NAME_TAKEN,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
    _validate_speed,
    _validate_xy,
    _xy_to_rgb,
    _zone_ct_bounds,
)
from custom_components.scenic_zha.engine import CAPTURED_SCENE_IDS, TransportError
from custom_components.scenic_zha.library import zone_stored_scene_ids
from custom_components.scenic_zha.manager import STORE_KEY_BUILTIN_OVERRIDES
from custom_components.scenic_zha.models import (
    DEFAULT_EFFECT_SPEED,
    DEFAULT_ZONE_SCENES,
    SMART_SCENE_KEYS,
    BuiltinSceneOverrides,
    CapturedScene,
    ColorTemperature,
    Lamp,
    LampKind,
    LampState,
    Palette,
    PaletteColor,
    PaletteSource,
    SceneKind,
    ZoneConfig,
    ZoneStateRecord,
)
from custom_components.scenic_zha.protocol import (
    CLUSTER_HUE_EFFECTS,
    CMD_HUE_EFFECT,
    CMD_REMOVE_SCENE,
    EFFECT_CANDLE,
    SceneContent,
    StaticSceneContent,
    hue_effect_payload,
    hue_stop_effect_payload,
    level_from_percent,
    nearest_planckian_mireds,
)

from .common import (
    COLORS_TWO,
    FEATURES_GRADIENT,
    FakeTransport,
    lamp,
    ws_code as _code,
    ws_drain,
    ws_error as _error,
    ws_ok as _ok,
    ws_send as _send,
    ws_token as _token,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID


async def _pushed(reader: Any) -> dict[str, dict[str, Any]]:
    """Return the zone's scenes by key, from the last update pushed to `reader`."""
    return {s["key"]: s for s in (await ws_drain(reader))[-1]["zone_scenes"][ZONE_ID]}


# ---- save_palette -----------------------------------------------------------


async def test_save_palette_create_no_reload_updates_options_layout_entities_and_subscribers(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    ws_clients: dict[str, Any],
) -> None:
    """Creating a palette persists options, updates layout visibly, adds entity without reload."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data
    assert ZONE_ID not in manager.dashboard_layouts
    # Subscribers get the zone's scenes first, then each create, edit and delete live.
    await _ok(reader, "subscribe")
    initial = (await reader.receive_json())["event"]["zone_scenes"][ZONE_ID]
    assert {"relax", "custom:a", "custom:b"} <= {scene["key"] for scene in initial}

    palette_id = (
        await _ok(
            admin,
            "save_palette",
            zone_id=ZONE_ID,
            name="  Aurora Glow  ",
            colors=COLORS_TWO,
            speed=0.55,
        )
    )["palette_id"]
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

    # The first add creates a layout from the room's order, with the new scene last.
    layout = manager.dashboard_layouts[ZONE_ID]
    assert layout["order"][-1] == palette_id
    assert set(layout["order"]) == {
        scene.key for scene in manager.zone_ordered_scenes(manager.zones[ZONE_ID])
    }

    # Scene entity created live without reload.
    scene_entity_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_{palette_id}"
    )
    assert scene_entity_id is not None
    state = hass.states.get(scene_entity_id)
    assert state is not None
    assert state.attributes["friendly_name"].endswith("Aurora Glow")
    pushed = (await _pushed(reader))[palette_id]
    assert (pushed["name"], pushed["source"], pushed["speed"]) == ("Aurora Glow", "custom", 0.55)
    assert pushed["scene_entity_id"] == scene_entity_id
    assert len(pushed["xy_colors"]) == 2

    await _ok(
        admin,
        "save_palette",
        zone_id=ZONE_ID,
        palette_id=palette_id,
        name="Twilight Drift",
        colors=COLORS_TWO,
        speed=0.75,
    )
    pushed = (await _pushed(reader))[palette_id]
    assert (pushed["name"], pushed["speed"]) == ("Twilight Drift", 0.75)
    await _ok(admin, "delete_palette", zone_id=ZONE_ID, palette_id=palette_id)
    assert palette_id not in await _pushed(reader)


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
    assert await _ok(
        ws_clients["admin"],
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:exact",
        name="Exact Palette Renamed",
        colors=[
            {"rgb": unchanged_rgb, "brightness": 90},
            {"rgb": [10, 20, 250], "brightness": 40, "xy": [0.1511, 0.0622]},
            {"rgb": [255, 255, 0], "brightness": 100},
        ],
        speed=0.8,
    ) == {"palette_id": "custom:exact"}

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
    await _ok(
        ws_clients["admin"],
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:exact",
        name="Exact Palette Renamed",
        colors=[{"rgb": unchanged_rgb, "brightness": 90}, {"rgb": [10, 20, 250], "brightness": 40}],
    )
    assert manager.palettes["custom:exact"].speed == 0.8

    # Active custom palette rename keeps select current_option without dropping to unknown.
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None
    await manager.async_activate(ZONE_ID, "custom:a")
    assert hass.states.get(select_entity_id).state == manager.palettes["custom:a"].name
    await _ok(
        ws_clients["admin"],
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="Custom A Renamed",
        colors=COLORS_TWO,
    )
    await hass.async_block_till_done()
    select_state = hass.states.get(select_entity_id)
    assert select_state is not None
    assert select_state.state == "Custom A Renamed"
    assert "Custom A Renamed" in select_state.attributes["options"]

    # Editing an existing custom palette with add_to_zone=True re-offers it on that zone.
    zone = manager.zones[ZONE_ID]
    await _ok(ws_clients["admin"], "set_zone_scenes", zone_id=ZONE_ID, scenes=["relax"])
    assert "custom:a" not in zone.palettes
    await _ok(
        ws_clients["admin"],
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="Custom A Renamed",
        colors=COLORS_TWO,
        add_to_zone=True,
    )
    assert "custom:a" in zone.palettes


async def _check_save_palette_errors(admin: Any) -> None:
    for msg in (
        {"zone_id": "999999", "name": "Test", "colors": COLORS_TWO},
        {
            "zone_id": ZONE_ID,
            "palette_id": "custom:missing",
            "name": "Test",
            "colors": COLORS_TWO,
        },
        {
            "zone_id": ZONE_ID,
            "palette_id": "savanna_sunset",
            "name": "Test",
            "colors": COLORS_TWO,
        },
    ):
        assert await _code(admin, "save_palette", **msg) == websocket_api.ERR_NOT_FOUND, msg
    assert (
        await _code(admin, "save_palette", zone_id=ZONE_ID, name="   ", colors=COLORS_TWO)
        == ERR_INVALID
    )
    for taken in ("RELAX", "natural light", "Candle", "custom:a", "Savanna Sunset"):
        assert (
            await _code(admin, "save_palette", zone_id=ZONE_ID, name=taken, colors=COLORS_TWO)
            == ERR_NAME_TAKEN
        ), taken
    await _ok(
        admin,
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="custom:a",
        colors=COLORS_TWO,
    )
    bad_payloads: list[dict[str, Any]] = [
        {"colors": [{"rgb": [True, 0, 0], "brightness": 50}, COLORS_TWO[1]]},
        {"colors": [{"rgb": [255, 0, 0], "brightness": True}, COLORS_TWO[1]]},
        {"colors": [{"rgb": [255, 0, 0], "brightness": 50, "xy": [True, 0.5]}, COLORS_TWO[1]]},
        {"colors": COLORS_TWO, "speed": True},
        {"colors": COLORS_TWO, "speed": -0.1},
        {"colors": COLORS_TWO, "speed": 1.1},
        {"colors": []},
        {"colors": [COLORS_TWO[0]] * 10},
        {"colors": [{"rgb": [255, 0, 0], "brightness": 0}, COLORS_TWO[1]]},
        {"colors": [{"rgb": [255, 0, 0], "brightness": 50, "xy": [1.5, 0.5]}, COLORS_TWO[1]]},
    ]
    for bad in bad_payloads:
        assert (
            await _code(admin, "save_palette", zone_id=ZONE_ID, name="Bad Test", **bad)
            == websocket_api.ERR_INVALID_FORMAT
        ), bad
    for bad_num in (math.nan, math.inf):
        with pytest.raises(vol.Invalid):
            _validate_speed(bad_num)
    with pytest.raises(vol.Invalid):
        _validate_xy([math.nan, 0.5])
    with patch("custom_components.scenic_zha.dashboard.MAX_CUSTOM_PALETTES", 2):
        assert (
            await _code(
                admin, "save_palette", zone_id=ZONE_ID, name="One Too Many", colors=COLORS_TWO
            )
            == ERR_TOO_MANY
        )
        await _ok(
            admin,
            "save_palette",
            zone_id=ZONE_ID,
            palette_id="custom:a",
            name="Still Editable",
            colors=COLORS_TWO,
        )


async def _check_captured_scene_errors(admin: Any, zone: Any) -> None:
    assert await _code(admin, "save_captured_scene", zone_id=ZONE_ID, name="   ") == ERR_INVALID
    assert (
        await _code(admin, "save_captured_scene", zone_id=ZONE_ID, name="Relax") == ERR_NAME_TAKEN
    )
    for cmd, msg in (
        ("save_captured_scene", {"zone_id": "999999", "name": "Test"}),
        (
            "save_captured_scene",
            {"zone_id": ZONE_ID, "scene_key": "captured:missing", "name": "Test"},
        ),
        ("delete_captured_scene", {"zone_id": ZONE_ID, "scene_key": "captured:missing"}),
    ):
        assert await _code(admin, cmd, **msg) == websocket_api.ERR_NOT_FOUND, (cmd, msg)
    zone.captured_scenes = [
        CapturedScene(key=f"captured:{sid}", name=f"Saved {sid}", scene_id=sid, lamps={})
        for sid in CAPTURED_SCENE_IDS
    ]
    assert (
        await _code(admin, "save_captured_scene", zone_id=ZONE_ID, name="Overflow") == ERR_TOO_MANY
    )


async def _check_set_zone_scenes_errors(admin: Any, manager: Any, zone: Any) -> None:
    zone.captured_scenes.append(
        CapturedScene(
            key="captured:keep", name="Keep Me", scene_id=CAPTURED_SCENE_IDS.start, lamps={}
        )
    )
    assert (
        await _code(admin, "set_zone_scenes", zone_id="999999", scenes=["relax"])
        == websocket_api.ERR_NOT_FOUND
    )
    for bad_key in ("does_not_exist", "captured:keep"):
        assert (
            await _code(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["relax", bad_key])
            == ERR_UNKNOWN_SCENE
        ), bad_key
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["relax", "custom:b"])
    assert (zone.smart_scenes, zone.standard_scenes, zone.palettes) == (
        [],
        ["relax"],
        ["custom:b"],
    )
    relax_id = STANDARD_SCENES["relax"].scene_id
    manager._cache.set_stored(lamp(1).ieee, GROUP, relax_id, StaticSceneContent(254, 447))
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=HomeAssistantError("group temporarily unavailable"),
    ):
        await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["custom:b"])
    assert manager._cache.stored(lamp(1).ieee, GROUP, relax_id) is None


async def _check_save_zone_scene_errors(admin: Any) -> None:
    for bad_msg in (
        {"zone_id": "999999", "scene_key": "candle:2", "speed": 0.4},
        {"zone_id": ZONE_ID, "scene_key": "custom:a", "speed": 0.4},
        {"zone_id": ZONE_ID, "scene_key": "unknown_scene", "speed": 0.4},
    ):
        assert await _code(admin, "save_zone_scene", **bad_msg) == websocket_api.ERR_NOT_FOUND
    for bad_err in (
        {"zone_id": ZONE_ID, "scene_key": "candle", "rgb": [255, 0, 0], "kelvin": 2700},
        {"zone_id": ZONE_ID, "scene_key": "relax", "name": "   "},
        {"zone_id": ZONE_ID, "scene_key": "relax", "colors": COLORS_TWO},
    ):
        assert await _code(admin, "save_zone_scene", **bad_err) == ERR_INVALID
    for bad_schema in (
        {"zone_id": ZONE_ID, "scene_key": "candle:2", "speed": True},
        {"zone_id": ZONE_ID, "scene_key": "candle:2", "speed": 1.2},
        {"zone_id": ZONE_ID, "scene_key": "candle:2", "color_preset": 2},
    ):
        assert (
            await _code(admin, "save_zone_scene", **bad_schema) == websocket_api.ERR_INVALID_FORMAT
        )


@pytest.mark.parametrize(
    "scope",
    ["save_palette", "captured_scene", "set_zone_scenes", "save_zone_scene"],
)
async def test_editor_validation_errors(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    scope: str,
) -> None:
    """Editor websocket commands enforce schema, name, collision, lookup, and capacity rules."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    if scope == "save_palette":
        await _check_save_palette_errors(admin)
    elif scope == "captured_scene":
        await _check_captured_scene_errors(admin, zone)
    elif scope == "set_zone_scenes":
        await _check_set_zone_scenes_errors(admin, manager, zone)
    else:
        await _check_save_zone_scene_errors(admin)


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


async def _verify_preview_lamp_state_restore(
    hass: HomeAssistant,
    manager: Any,
    lamps: list[Lamp],
    admin: Any,
    turn_on: list[Any],
    turn_off: list[Any],
) -> None:
    """Verify non-scene lamp_states restore (including ON_OFF), discard, and shutdown."""
    manager.async_clear_zone(ZONE_ID)
    lamps.append(lamp(5, LampKind.ON_OFF, signify=False, max_mireds=None))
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

    turn_on.clear()
    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    on_off_calls = [c for c in turn_on if c.data[ATTR_ENTITY_ID] == "light.lamp_05"]
    assert len(on_off_calls) == 1
    assert ATTR_BRIGHTNESS not in on_off_calls[0].data

    turn_on.clear()
    turn_off.clear()
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert [c.data[ATTR_ENTITY_ID] for c in turn_off] == ["light.lamp_02"]
    restored_by_entity = {c.data[ATTR_ENTITY_ID]: c.data for c in turn_on}
    assert restored_by_entity["light.lamp_01"][ATTR_XY_COLOR] == (0.4, 0.4)
    assert restored_by_entity["light.lamp_01"][ATTR_BRIGHTNESS] == 150
    assert ATTR_COLOR_TEMP_KELVIN in restored_by_entity["light.lamp_03"]
    assert "light.lamp_05" in restored_by_entity

    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    turn_on.clear()
    turn_off.clear()
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=False)
    assert ZONE_ID not in manager._preview_snapshots
    assert not turn_on
    assert not turn_off

    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    assert ZONE_ID in manager._preview_snapshots
    await manager.async_shutdown()
    assert not manager._preview_snapshots


async def test_preview_palette_restore_modes_and_on_off(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    lamps: list[Lamp],
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """Preview handles missing groups, active/smart/lamp_states restore, ON_OFF, and discard."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)

    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=HomeAssistantError("group gone"),
    ):
        assert (
            await _code(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
            == websocket_api.ERR_HOME_ASSISTANT_ERROR
        )
    assert ZONE_ID not in manager._preview_snapshots

    transport.features[lamp(1).ieee] = FEATURES_GRADIENT
    await manager.async_activate(ZONE_ID, "custom:a", brightness=180, speed=0.35, dynamic=True)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"
    turn_on.clear()
    transport.clear()

    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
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

    turn_on.clear()
    await _ok(
        admin,
        "preview_palette",
        zone_id=ZONE_ID,
        colors=[
            {"rgb": [0, 255, 0], "brightness": 100},
            {"rgb": [0, 0, 255], "brightness": 50},
        ],
    )
    assert manager._preview_snapshots[ZONE_ID] is first_snapshot
    assert len(turn_on) == 4

    turn_on.clear()
    transport.clear()
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert ZONE_ID not in manager._preview_snapshots
    restored = manager.zone_record(ZONE_ID)
    assert (restored.active_key, restored.brightness, restored.speed, restored.dynamic) == (
        "custom:a",
        180,
        0.35,
        True,
    )

    manager.zones[ZONE_ID].smart_scenes = ["natural_light"]
    await manager.async_activate(ZONE_ID, "natural_light")
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"
    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    assert manager.zone_record(ZONE_ID).active_key is None
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert manager.zone_record(ZONE_ID).active_key == "natural_light"

    await _verify_preview_lamp_state_restore(hass, manager, lamps, admin, turn_on, turn_off)


@pytest.mark.parametrize(
    ("msg", "active", "failing"),
    [
        (
            {
                "type": f"{DOMAIN}/preview_effect",
                "base": "candle",
                "speed": 0.5,
                "rgb": [255, 0, 0],
            },
            "relax",
            "async_start_effect",
        ),
        (
            {"type": f"{DOMAIN}/preview_palette", "colors": COLORS_TWO},
            "candle",
            "async_stop_effect",
        ),
    ],
    ids=["effect", "palette"],
)
async def test_failed_first_preview_restores_room(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    msg: dict[str, Any],
    active: str,
    failing: str,
) -> None:
    manager = loaded.runtime_data
    await manager.async_activate(ZONE_ID, active)

    # one frame is lost; the restore goes through
    with patch.object(manager._engine, failing, side_effect=[TransportError("not sent"), None]):
        reply = await _send(ws_clients["admin"], zone_id=ZONE_ID, **msg)

    assert _error(reply) is not None
    assert manager.zone_record(ZONE_ID).active_key == active
    assert not manager.has_preview(ZONE_ID)


# ---- save_captured_scene & delete_captured_scene ----------------------------


async def _verify_captured_replace_and_delete(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    admin: Any,
    reader: Any,
    manager: Any,
    zone: Any,
    scene_key: str,
    scene_id: int,
    scene_entity_id: str,
) -> None:
    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 100, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.15, 0.06)},
    )
    await _ok(
        admin,
        "save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Late Night Book",
        replace=True,
    )
    replaced = next(s for s in zone.captured_scenes if s.key == scene_key)
    assert replaced.scene_id == scene_id
    assert replaced.name == "Late Night Book"
    assert replaced.lamps[lamp(1).ieee] == LampState(on=True, level=100, xy=(0.15, 0.06))
    assert manager._cache.stored(lamp(1).ieee, GROUP, scene_id) is None

    transport.clear()
    await _ok(admin, "delete_captured_scene", zone_id=ZONE_ID, scene_key=scene_key)
    assert not any(s.key == scene_key for s in zone.captured_scenes)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert any(cmd == CMD_REMOVE_SCENE for _, cmd, _ in transport.requests)
    assert entity_registry.async_get(scene_entity_id) is None
    assert scene_key not in await _pushed(reader)


async def test_save_captured_scene_crud_and_delete(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """Saved scene create, active rename, replace (cache clear) and active delete sync live."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None
    manager.set_dashboard_layout(ZONE_ID, {"order": ["relax"]})
    await _ok(reader, "subscribe")
    await reader.receive_json()

    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 220, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    hass.states.async_set("light.lamp_02", "off")

    scene_key = (await _ok(admin, "save_captured_scene", zone_id=ZONE_ID, name="Cozy Reading"))[
        "key"
    ]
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
    pushed = (await _pushed(reader))[scene_key]
    assert (pushed["name"], pushed["kind"]) == ("Cozy Reading", "saved")
    assert pushed["scene_entity_id"] == scene_entity_id

    cached_content = StaticSceneContent(level=220, mireds=None, xy=(0.68, 0.31))
    manager._cache.set_stored(lamp(1).ieee, GROUP, saved.scene_id, cached_content)
    await manager.async_activate(ZONE_ID, scene_key)
    assert hass.states.get(select_entity_id).state == "Cozy Reading"

    assert await _ok(
        admin, "save_captured_scene", zone_id=ZONE_ID, scene_key=scene_key, name="Evening Book"
    ) == {"key": scene_key}
    await hass.async_block_till_done()
    renamed_state = hass.states.get(scene_entity_id)
    assert renamed_state is not None
    assert renamed_state.attributes["friendly_name"].endswith("Evening Book")
    renamed_select = hass.states.get(select_entity_id)
    assert renamed_select is not None
    assert renamed_select.state == "Evening Book"
    assert "Evening Book" in renamed_select.attributes["options"]
    assert manager._cache.stored(lamp(1).ieee, GROUP, saved.scene_id) == cached_content
    assert (await _pushed(reader))[scene_key]["name"] == "Evening Book"

    await _verify_captured_replace_and_delete(
        hass,
        entity_registry,
        transport,
        admin,
        reader,
        manager,
        zone,
        scene_key,
        saved.scene_id,
        scene_entity_id,
    )


async def _verify_mid_preview_disconnect(hass: HomeAssistant, admin: Any, manager: Any) -> None:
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


async def test_preview_snapshot_lifecycle_and_disconnect(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    ws_clients: dict[str, Any],
) -> None:
    """Preview snapshots handle activation, pause, ownership handoff, and mid-preview disconnect."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data

    await manager.async_activate(ZONE_ID, "custom:a")
    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    assert manager.has_preview(ZONE_ID)
    await manager.async_activate(ZONE_ID, "custom:b")
    assert not manager.has_preview(ZONE_ID)
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert manager.zone_record(ZONE_ID).active_key == "custom:b"

    await manager.async_activate(ZONE_ID, "custom:a")
    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    await manager.async_set_playing(ZONE_ID, playing=False)
    assert manager.has_preview(ZONE_ID)
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert not manager.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    admin_group = await hass.auth.async_get_group(GROUP_ID_ADMIN)
    admin1 = await hass_ws_client(
        hass, await _token(hass, MockUser(groups=[admin_group]).add_to_hass(hass))
    )
    admin2 = await hass_ws_client(
        hass, await _token(hass, MockUser(groups=[admin_group]).add_to_hass(hass))
    )
    await _ok(admin1, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    await _ok(
        admin2,
        "preview_palette",
        zone_id=ZONE_ID,
        colors=[
            {"rgb": [10, 200, 10], "brightness": 70},
            {"rgb": [10, 10, 200], "brightness": 70},
        ],
    )
    await admin1.close()
    await hass.async_block_till_done()
    assert manager.has_preview(ZONE_ID)
    # Closing the owning client triggers _cleanup_preview and restores the previous scene.
    await admin2.close()
    await hass.async_block_till_done()
    assert not manager.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    await _verify_mid_preview_disconnect(hass, admin, manager)


async def test_reload_order_push_includes_created_scene_entity_id(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Reload-surviving subscriptions still receive registered scene_entity_id on creates."""
    admin = ws_clients["admin"]
    reader = ws_clients["reader"]

    await _ok(reader, "subscribe")
    await reader.receive_json()

    # Reload reconnects scene.py's SIGNAL_LIBRARY_UPDATED listener after this subscription.
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    await ws_drain(reader)

    pal_id = (
        await _ok(
            admin, "save_palette", zone_id=ZONE_ID, name="Post-Reload Palette", colors=COLORS_TWO
        )
    )["palette_id"]
    await hass.async_block_till_done()
    pushed_pal = (await _pushed(reader))[pal_id]
    assert isinstance(pushed_pal["scene_entity_id"], str)
    assert pushed_pal["scene_entity_id"].startswith("scene.")

    hass.states.async_set("light.lamp_01", "on", {ATTR_BRIGHTNESS: 200})
    cap_key = (await _ok(admin, "save_captured_scene", zone_id=ZONE_ID, name="Post-Reload Shot"))[
        "key"
    ]
    await hass.async_block_till_done()
    pushed_cap = (await _pushed(reader))[cap_key]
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

    # Read-only user can fetch catalog without zone_id (uses built-in smart schedule defaults).
    reply_default = await _send(reader, type=f"{DOMAIN}/library")
    assert (
        _error(reply_default),
        reply_default["result"]["palette_categories"],
        reply_default["result"]["effect_categories"],
    ) == (
        None,
        list(PALETTE_CATEGORIES),
        [
            {"key": key, "name": name, "effects": list(effects)}
            for key, name, effects in EFFECT_CATEGORIES
        ],
    )
    scenes = reply_default["result"]["scenes"]
    assert [(item["kind"], item["key"]) for item in scenes] == [
        (kind.value, key) for kind, key, _ in manager.available_scene_options()
    ]

    # Verify strict section order: SMART -> STANDARD -> EFFECT -> sorted PALETTE; never SAVED.
    smart_end = len(SMART_SCENE_KEYS)
    std_end = smart_end + len(STANDARD_SCENES)
    eff_end = std_end + len(BUILTIN_EFFECT_KEYS)
    assert (
        [item["key"] for item in scenes[:smart_end]],
        [item["key"] for item in scenes[smart_end:std_end]],
        [item["key"] for item in scenes[std_end:eff_end]],
    ) == (list(SMART_SCENE_KEYS), list(STANDARD_SCENES), list(BUILTIN_EFFECT_KEYS))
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
    assert (
        by_key["relax"]["icon"],
        len(by_key["relax"]["rgb_colors"]),
        len(by_key["relax"]["brightness"]),
        by_key["relax"]["source"],
        by_key["relax"]["categories"],
        by_key["relax"]["color_temperature"],
        by_key["golden_hours"]["categories"],
    ) == (
        "mdi:sofa",
        1,
        1,
        "builtin",
        ["Waking Up", "All-Day Scenes"],
        {
            "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["relax"].mireds),
            "mirek": STANDARD_SCENES["relax"].mireds,
            "brightness": round(STANDARD_SCENES["relax"].brightness),
        },
        ["All-Day Scenes", "Harvest Hues"],
    )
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
    assert (
        by_key["savanna_sunset"]["source"],
        by_key["savanna_sunset"]["categories"],
        bool(by_key["savanna_sunset"]["xy_colors"]),
    ) == ("builtin", ["Cosy", "Summer Glow"], True)
    assert (
        by_key["custom:ct"]["source"],
        by_key["custom:ct"]["speed"],
        len(by_key["custom:ct"]["rgb_colors"]),
        by_key["custom:ct"]["color_temperature"],
        "xy_colors" in by_key["custom:ct"],
    ) == (
        "custom",
        0.45,
        1,
        {"kelvin": color_temperature_mired_to_kelvin(350), "mirek": 350, "brightness": 70},
        False,
    )
    assert all(
        "category" not in by_key[key]
        for key in ("savanna_sunset", "custom:hd", "custom:ct", "relax", "candle", "natural_light")
    )
    assert all("categories" not in by_key[key] for key in ("custom:hd", "custom:ct", "candle"))

    # Without zone_id, natural_light reflects the built-in schedule.
    default_smart = by_key["natural_light"]
    assert (
        default_smart["slot_key"] in STANDARD_SCENES,
        default_smart["slot_label"],
        bool(default_smart["rgb_colors"]),
        bool(default_smart["brightness"]),
    ) == (True, manager.scene_label(None, default_smart["slot_key"]), True, True)

    # With zone_id, natural_light shows the same slot.
    reply_zone = await _send(reader, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
    zone_smart = next(s for s in reply_zone["result"]["scenes"] if s["key"] == "natural_light")
    assert (
        _error(reply_zone),
        reply_zone["result"]["palette_categories"],
        zone_smart["slot_key"],
    ) == (None, list(PALETTE_CATEGORIES), default_smart["slot_key"])

    # Unknown zone_id returns not_found.
    assert (
        _error(await _send(reader, type=f"{DOMAIN}/library", zone_id="999999"))
        == websocket_api.ERR_NOT_FOUND
    )


async def _verify_smart_slot_and_removed_timer(manager: Any, admin: Any) -> None:
    await manager.async_activate(ZONE_ID, "natural_light")
    record = manager.zone_record(ZONE_ID)
    assert ZONE_ID in manager._smart_scenes._unsub_timers
    smart_entry = next(
        s
        for s in (await _ok(admin, "library", zone_id=ZONE_ID))["scenes"]
        if s["key"] == "natural_light"
    )
    assert smart_entry["slot_key"] == record.smart_slot_scene
    assert smart_entry["slot_label"]
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["bright"])
    assert record.active_key is None
    assert ZONE_ID not in manager._smart_scenes._unsub_timers


def _assert_zone_scene_entities(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    expected_keys: tuple[str, ...],
    removed_keys: tuple[str, ...],
) -> None:
    """Assert expected scene entities exist with states and removed ones are gone."""
    for key in expected_keys:
        eid = entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{key}")
        assert eid is not None, key
        assert hass.states.get(eid) is not None, key
    for removed in removed_keys:
        assert (
            entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{removed}") is None
        ), removed


async def test_set_zone_scenes_updates_ha_entities_select_layout_and_lamps(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """set_zone_scenes syncs HA entities, select, layout, options, subscriber and lamp scenes."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None

    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    saved_key = (await _ok(admin, "save_captured_scene", zone_id=ZONE_ID, name="Keep Me"))["key"]
    await hass.async_block_till_done()

    await _ok(reader, "subscribe")
    await reader.receive_json()

    await manager.async_activate(ZONE_ID, "dimmed")
    assert manager.zone_record(ZONE_ID).active_key == "dimmed"
    manager.set_dashboard_layout(
        ZONE_ID,
        {"order": ["relax", "dimmed", "bright"]},
    )
    await ws_drain(reader)
    transport.clear()

    shared = ZoneConfig(
        group_id=None, entity_id="light.lamp_01", ieee=lamp(1).ieee, standard_scenes=[]
    )
    manager.zones[shared.zone_id] = shared

    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="bright", brightness=80)
    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="dimmed", brightness=20)
    assert {"bright", "dimmed"} <= zone.standard_settings.keys()

    chosen = ["natural_light", "natural_light", "bright", "candle", "savanna_sunset", "custom:b"]
    assert await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=chosen) is None
    await hass.async_block_till_done()

    assert "bright" in zone.standard_settings
    assert "dimmed" not in zone.standard_settings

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
    }

    assert shared.effects == ["candle"]
    assert "savanna_sunset" in shared.palettes
    assert manager.dashboard_layouts[shared.zone_id]["order"][-1] == "savanna_sunset"

    expected_keys = ("natural_light", "bright", "candle", "savanna_sunset", "custom:b", saved_key)
    _assert_zone_scene_entities(
        hass, entity_registry, expected_keys, ("dimmed", "relax", "read", "custom:a")
    )

    select_state = hass.states.get(select_entity_id)
    assert select_state is not None
    assert select_state.attributes["options"] == [
        "Natural light",
        "Bright",
        "Keep Me",
        "Candle",
        "custom:b",
        "Savanna sunset",
        "off",
    ]

    pushed_by_key = await _pushed(reader)
    assert set(pushed_by_key) == set(expected_keys)
    for added in ("natural_light", "candle", "savanna_sunset"):
        assert str(pushed_by_key[added]["scene_entity_id"]).startswith("scene.")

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

    await _verify_smart_slot_and_removed_timer(manager, admin)


# ---- save_zone_scene --------------------------------------------------------


async def test_save_zone_scene_rounding_safe_pre_add_and_propagation(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Untouched rounding-safe saves store zero overrides; customized saves isolate sibling."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    other = ZoneConfig(group_id=None, entity_id="light.lamp_02", ieee=lamp(2).ieee)
    other.standard_scenes = []
    manager.zones[other.zone_id] = other
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=[])

    # Relax (56.25 -> 56), Candle (26.09 -> 26), Nightlight (dual-mode xy + 2000 K).
    relax = STANDARD_SCENES["relax"]
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        name="Relax",
        colors=[{"rgb": _xy_to_rgb((0.4, 0.4)), "brightness": round(relax.brightness)}],
        color_temperature={
            "kelvin": color_temperature_mired_to_kelvin(relax.mireds),
            "brightness": round(relax.brightness),
        },
    )
    assert "relax" in zone.standard_scenes
    assert "relax" in other.standard_scenes
    assert zone.standard_settings == {}

    candle = HUE_EFFECTS["candle"]
    assert candle.chips[0].xy is not None
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="candle",
        name="Candle",
        brightness=round(candle.default_brightness),
        speed=candle.default_speed,
        xy=list(candle.chips[0].xy),
    )
    assert "candle" in zone.effects
    assert zone.effect_settings == {}

    nightlight = STANDARD_SCENES["nightlight"]
    assert nightlight.xy is not None
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="nightlight",
        name="Nightlight",
        colors=[
            {
                "rgb": _xy_to_rgb(nightlight.xy),
                "xy": list(nightlight.xy),
                "brightness": round(nightlight.brightness),
            }
        ],
        color_temperature={
            "kelvin": color_temperature_mired_to_kelvin(nightlight.mireds),
            "brightness": round(nightlight.brightness),
        },
    )
    assert "nightlight" in zone.standard_scenes
    assert zone.standard_settings == {}

    # Customized pre-add of savanna_sunset isolates overrides to ZONE_ID; library stays pristine.
    savanna = manager.palettes["savanna_sunset"]
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="savanna_sunset",
        name="Sunset Cozy",
        speed=0.8,
        colors=[
            {"rgb": _xy_to_rgb(c.xy), "xy": [c.x, c.y], "brightness": round(c.brightness)}
            for c in savanna.colors
        ],
        color_temperature=(
            {
                "kelvin": color_temperature_mired_to_kelvin(savanna.color_temperature.mirek),
                "brightness": round(savanna.color_temperature.brightness),
            }
            if savanna.color_temperature
            else None
        ),
    )
    assert "savanna_sunset" in zone.palettes
    assert "savanna_sunset" in other.palettes
    assert "savanna_sunset" in zone.palette_settings
    assert "savanna_sunset" not in other.palette_settings
    assert zone.palette_settings["savanna_sunset"].colors is None
    assert zone.palette_settings["savanna_sunset"].has_ct is False

    # Library returns pristine default speed & name; subscribe returns customized room view.
    lib = await _send(reader, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
    lib_savanna = next(s for s in lib["result"]["scenes"] if s["key"] == "savanna_sunset")
    assert lib_savanna["speed"] == savanna.speed
    assert "customized" not in lib_savanna

    await _ok(reader, "subscribe")
    sub_scenes = {
        s["key"]: s for s in (await reader.receive_json())["event"]["zone_scenes"][ZONE_ID]
    }
    assert sub_scenes["savanna_sunset"]["speed"] == 0.8
    assert sub_scenes["savanna_sunset"]["name"] == "Sunset Cozy"
    assert sub_scenes["savanna_sunset"]["customized"] is True
    assert sub_scenes["savanna_sunset"]["categories"] == list(savanna.categories)


async def test_save_zone_scene_standard_modes_cache_forget_and_names(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Standard modes toggle cleanly, forget ZCL cache, and enforce name rules."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    nightlight = STANDARD_SCENES["nightlight"]
    assert nightlight.xy is not None

    # Dual-mode brightness edit keeps xy and mireds untouched.
    manager._cache.set_stored(
        lamp(1).ieee, zone.scene_group, nightlight.scene_id, StaticSceneContent(3, 500)
    )
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="nightlight",
        colors=[
            {
                "rgb": _xy_to_rgb(nightlight.xy),
                "xy": list(nightlight.xy),
                "brightness": 20,
            }
        ],
        color_temperature={
            "kelvin": color_temperature_mired_to_kelvin(nightlight.mireds),
            "brightness": 20,
        },
    )
    saved = zone.standard_settings["nightlight"]
    assert (saved.brightness, saved.mireds, saved.xy, saved.clear_xy) == (20.0, None, None, False)
    assert manager._cache.stored(lamp(1).ieee, zone.scene_group, nightlight.scene_id) is None

    # White CT switch (1000 K) sets clear_xy=True, mireds=1000.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="nightlight",
        brightness=15,
        kelvin=1000,
    )
    saved = zone.standard_settings["nightlight"]
    assert (saved.brightness, saved.mireds, saved.xy, saved.clear_xy) == (15.0, 1000, None, True)
    overridden, ct_overridden = manager.zone_standard_scene(zone, nightlight)
    assert ct_overridden is True
    wide_lamp = Lamp(
        lamp(1).ieee,
        11,
        "light.wide",
        LampKind.COLOR_TEMP,
        signify=False,
        hue_effects=False,
        max_mireds=1000,
    )
    classic_lamp = Lamp(
        lamp(2).ieee,
        11,
        "light.classic",
        LampKind.COLOR_TEMP,
        signify=False,
        hue_effects=False,
        max_mireds=500,
    )
    assert manager._standard_content(wide_lamp, overridden, ct_overridden=True).mireds == 1000
    assert manager._standard_content(classic_lamp, overridden, ct_overridden=True).mireds == 500

    # Explicit RGB sets xy and nearest Planckian mireds.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="nightlight",
        colors=[{"rgb": [0, 0, 255], "brightness": 20}],
        color_temperature=None,
    )
    saved = zone.standard_settings["nightlight"]
    assert saved.clear_xy is False
    assert saved.xy is not None
    assert saved.mireds == nearest_planckian_mireds(saved.xy)

    # Name collisions refused; reverting to default label clears override.
    assert (
        await _code(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="relax", name="Read")
        == ERR_NAME_TAKEN
    )
    assert (
        await _code(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="relax", name="custom:a")
        == ERR_NAME_TAKEN
    )
    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="relax", name="Sofa Time")
    assert zone.standard_settings["relax"].name == "Sofa Time"
    relax_state = hass.states.get("scene.zone_group_relax")
    assert relax_state is not None
    assert relax_state.name == "Zone group Sofa Time"
    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="relax", name="Relax")
    assert "relax" not in zone.standard_settings
    relax_state = hass.states.get("scene.zone_group_relax")
    assert relax_state is not None
    assert relax_state.name == "Zone group Relax"


async def test_save_zone_scene_smart_refresh_and_reset_clears_all(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Customizing an active smart scene refreshes it; reset clears all four setting maps."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["natural_light", "relax", "read"])
    await manager.async_activate(ZONE_ID, "natural_light")
    await _ok(reader, "subscribe")
    await reader.receive_json()

    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="natural_light",
        name="My Day",
        transition=120,
        slots=[
            {"kind": "time", "scene_key": "relax", "hour": 0, "minute": 0},
            {"kind": "time", "scene_key": "read", "hour": 23, "minute": 30},
        ],
    )
    assert zone.smart_scene_settings["natural_light"].transition == 120
    assert zone.smart_scene_settings["natural_light"].name == "My Day"
    assert (await _pushed(reader))["natural_light"]["customized"] is True

    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="candle", speed=0.3)
    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="relax", name="Warm Sofa")
    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="savanna_sunset", speed=0.7)

    with (
        patch.object(
            manager, "_restart_lamp_timers", wraps=manager._restart_lamp_timers
        ) as restart_timers,
        patch.object(
            manager._smart_scenes,
            "async_refresh_zone_locked",
            wraps=manager._smart_scenes.async_refresh_zone_locked,
        ) as refresh_zone,
    ):
        await manager.async_reset_zone_scenes(ZONE_ID)
    assert zone.effect_settings == {}
    assert zone.palette_settings == {}
    assert zone.standard_settings == {}
    assert zone.smart_scene_settings == {}
    restart_timers.assert_called_once()
    refresh_zone.assert_awaited_once_with(zone, "natural_light")


async def test_save_zone_scene_effect_partial_update_and_live_reapply(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """save_zone_scene persists effect speed, pushes updates, preserves dim, and skips off lamps."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data

    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["candle:2", "candle:3", "relax"])
    await _ok(reader, "subscribe")
    await reader.receive_json()
    transport.clear()

    # Save speed on candle:2 without applying -> no Zigbee traffic, persisted cleanly.
    assert await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="candle:2",
        speed=0.25,
        apply=False,
    ) == {"scene_key": "candle:2"}
    assert loaded.runtime_data is manager
    assert transport.signify_group_commands == []
    assert loaded.options[CONF_ZONES][0]["effect_settings"] == {"candle:2": {"speed": 0.25}}

    # apply=True starts candle:2 (xy-only preset 2 -> COLOR_TEMP drops xy -> unicast).
    assert await _ok(
        admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="candle:2", speed=0.25, apply=True
    ) == {"scene_key": "candle:2"}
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
    assert await _ok(
        admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="candle:2", speed=0.35, apply=True
    ) == {"scene_key": "candle:2"}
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
    assert (await _pushed(reader))["candle:2"]["speed"] == 0.35
    assert await _ok(
        admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="candle:2", speed=None
    ) == {"scene_key": "candle:2"}
    assert "effect_settings" not in loaded.options[CONF_ZONES][0]

    # Live reapply sends only to on-lamps and persists even if send fails.
    three_dynamic = [lamp(1), lamp(2), lamp(3, LampKind.DYNAMIC)]
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["candle:2"])
    for item in three_dynamic:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: default_level})

    transport.clear()
    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=three_dynamic):
        await _ok(
            admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="candle:2", speed=0.5, apply=True
        )
        assert len(transport.signify_group_commands) == 1

        transport.clear()
        hass.states.async_set(lamp(2).entity_id, STATE_OFF)
        for item in (lamp(1), lamp(3)):
            hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 60})
        await _ok(
            admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="candle:2", speed=0.25, apply=True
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
        assert (
            await _code(
                admin,
                "save_zone_scene",
                zone_id=ZONE_ID,
                scene_key="candle:2",
                speed=0.4,
                apply=True,
            )
            == websocket_api.ERR_HOME_ASSISTANT_ERROR
        )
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
    admin = ws_clients["admin"]
    manager = loaded.runtime_data

    # Reject invalid colour count (0 or >1 of xy/rgb/kelvin).
    for bad_color in ({}, {"xy": [0.2, 0.3], "kelvin": 2700}):
        assert (
            await _code(
                admin,
                "save_custom_effect",
                zone_id=ZONE_ID,
                base="candle",
                name="Bad colour",
                brightness=60,
                speed=0.4,
                **bad_color,
            )
            == ERR_INVALID
        )

    # Create with xy, duplicate name check, edit with kelvin & active zone refresh.
    eff_key = (
        await _ok(
            admin,
            "save_custom_effect",
            zone_id=ZONE_ID,
            base="fire",
            name="My Fire",
            speed=0.7,
            xy=[0.2, 0.65],
        )
    )["effect_key"]
    # Brightness defaults to the base effect's default.
    assert manager.effects[eff_key].brightness == HUE_EFFECTS["fire"].default_brightness
    assert eff_key.startswith("effect:")
    assert eff_key in manager.zones[ZONE_ID].effects

    assert (
        await _code(
            admin,
            "save_custom_effect",
            zone_id=ZONE_ID,
            base="candle",
            name="my fire",
            brightness=50,
            speed=0.5,
            rgb=[255, 100, 50],
        )
        == ERR_NAME_TAKEN
    )

    # Edit active custom effect to kelvin and another base -> re-applies live using kelvin->mireds.
    await manager.async_activate(ZONE_ID, eff_key)
    transport.clear()
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 120})
    await _ok(
        admin,
        "save_custom_effect",
        zone_id=ZONE_ID,
        effect_key=eff_key,
        base="candle",
        name="Warm Fire",
        brightness=80,
        speed=0.3,
        kelvin=2700,
    )
    # the edit honours the base the client picked
    assert manager.effects[eff_key].base == "candle"
    assert manager.effects[eff_key].mireds == color_temperature_kelvin_to_mired(2700)
    assert transport.signify_commands

    # Library includes custom effect with single-colour payload and color_temperature.
    lib = await _ok(admin, "library", zone_id=ZONE_ID)
    entry = next(s for s in lib["scenes"] if s["key"] == eff_key)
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

    # Resetting removes custom effects from the room while keeping them in the library.
    await manager.async_reset_zone_scenes(ZONE_ID)
    assert eff_key not in manager.zones[ZONE_ID].effects
    assert eff_key in manager.effects

    # preview_effect starts effect and restores/stops on WS disconnect.
    manager.async_clear_zone(ZONE_ID)
    preview_ws = await hass_ws_client(hass, await _token(hass, hass_admin_user))
    transport.clear()
    await _ok(
        preview_ws,
        "preview_effect",
        zone_id=ZONE_ID,
        base="candle",
        brightness=50,
        speed=0.4,
        rgb=[255, 160, 40],
    )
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
    with patch("custom_components.scenic_zha.dashboard.MAX_CUSTOM_EFFECTS", 1):
        assert (
            await _code(
                admin,
                "save_custom_effect",
                zone_id=ZONE_ID,
                base="candle",
                name="Overflow",
                brightness=50,
                speed=0.5,
                rgb=[255, 0, 0],
            )
            == ERR_TOO_MANY
        )

    # Delete removes effect from library, zones, and active record.
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=[eff_key])
    await manager.async_activate(ZONE_ID, eff_key)
    await _ok(admin, "delete_custom_effect", zone_id=ZONE_ID, effect_key=eff_key)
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
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]

    transport.features[lamp(1).ieee] = FEATURES_GRADIENT
    one_color = [{"rgb": [255, 110, 40], "brightness": 75}]
    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=one_color)
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=False)

    palette_id = (
        await _ok(
            admin, "save_palette", zone_id=ZONE_ID, name="Single Glow", colors=one_color, speed=0.5
        )
    )["palette_id"]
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

    await manager.async_set_playing(ZONE_ID, playing=False)
    assert manager.zone_record(ZONE_ID).dynamic is False
    await manager.async_set_playing(ZONE_ID, playing=True)
    assert manager.zone_record(ZONE_ID).dynamic is False

    # Shrinking an animating multi-colour palette to one colour stops dynamic and stays static.
    shrunk_id = (
        await _ok(
            admin, "save_palette", zone_id=ZONE_ID, name="Shrink Test", colors=COLORS_TWO, speed=0.5
        )
    )["palette_id"]

    await manager.async_activate(ZONE_ID, shrunk_id)
    assert manager.zone_record(ZONE_ID).dynamic is True

    await _ok(
        admin,
        "save_palette",
        zone_id=ZONE_ID,
        palette_id=shrunk_id,
        name="Shrink Test",
        colors=one_color,
        speed=0.5,
    )
    assert len(manager.palettes[shrunk_id].colors) == 1

    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    transport.clear()
    await manager.async_set_playing(ZONE_ID, playing=False)
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert transport.requests
    assert transport.signify_requests == []

    outcome = manager._restored_outcome(
        zone,
        [lamp(1)],
        ZoneStateRecord(active_key=shrunk_id, active_kind=SceneKind.PALETTE, dynamic=True),
    )
    assert outcome.animating == frozenset()


async def test_palette_color_temperature_and_wide_kelvin_bounds(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """save_palette/preview_palette handle CT roundtrip, wide Kelvin bounds, and CT filtering."""
    admin, reader = ws_clients["admin"], ws_clients["reader"]
    manager = loaded.runtime_data
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)

    await _ok(
        admin,
        "preview_palette",
        zone_id=ZONE_ID,
        colors=COLORS_TWO,
        color_temperature={"kelvin": 2700, "brightness": 45},
    )
    expected_mirek = color_temperature_kelvin_to_mired(2700)
    ct_preview = {call.data["entity_id"]: call.data for call in turn_on}["light.lamp_03"]
    assert ct_preview[ATTR_COLOR_TEMP_KELVIN] == color_temperature_mired_to_kelvin(expected_mirek)
    assert ct_preview["brightness"] == 115
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=False)

    pid = (
        await _ok(
            admin,
            "save_palette",
            zone_id=ZONE_ID,
            name="Mixed Cozy",
            colors=COLORS_TWO,
            speed=0.5,
            color_temperature={"kelvin": 2700, "brightness": 45},
        )
    )["palette_id"]
    assert manager.palettes[pid].color_temperature == ColorTemperature(
        mirek=expected_mirek, brightness=45.0
    )

    by_key = {s["key"]: s for s in (await _ok(reader, "config"))["zones"][0]["scenes"]}
    assert by_key[pid]["color_temperature"] == {
        "kelvin": color_temperature_mired_to_kelvin(expected_mirek),
        "mirek": expected_mirek,
        "brightness": 45,
    }

    # Editing with the returned kelvin preserves exact mirek.
    await _ok(
        admin,
        "save_palette",
        zone_id=ZONE_ID,
        palette_id=pid,
        name="Mixed Cozy",
        colors=COLORS_TWO,
        color_temperature={
            "kelvin": color_temperature_mired_to_kelvin(expected_mirek),
            "brightness": 60,
        },
    )
    assert manager.palettes[pid].color_temperature == ColorTemperature(
        mirek=expected_mirek, brightness=60.0
    )

    # Omitting color_temperature on edit preserves existing CT instead of clearing it.
    await _ok(
        admin, "save_palette", zone_id=ZONE_ID, palette_id=pid, name="Mixed Cozy", colors=COLORS_TWO
    )
    assert manager.palettes[pid].color_temperature == ColorTemperature(
        mirek=expected_mirek, brightness=60.0
    )

    # Passing null clears color_temperature back to Auto (Planckian).
    await _ok(
        admin,
        "save_palette",
        zone_id=ZONE_ID,
        palette_id=pid,
        name="Mixed Cozy",
        colors=COLORS_TWO,
        color_temperature=None,
    )
    assert manager.palettes[pid].color_temperature is None
    by_key2 = {s["key"]: s for s in (await _ok(reader, "config"))["zones"][0]["scenes"]}
    assert "color_temperature" not in by_key2[pid]

    # Invalid color_temperature payloads are rejected on both commands.
    for bad_ct in (
        {"kelvin": True, "brightness": 50},
        {"kelvin": 2700, "brightness": False},
        {"kelvin": 2700.5, "brightness": 50},
        {"kelvin": "2700", "brightness": 50},
        {"kelvin": 999, "brightness": 50},
        {"kelvin": 20001, "brightness": 50},
        {"kelvin": 2700, "brightness": 0},
        {"kelvin": 2700, "brightness": 101},
        {"kelvin": 2700},
    ):
        assert (
            await _code(
                admin,
                "save_palette",
                zone_id=ZONE_ID,
                name="Bad CT",
                colors=COLORS_TWO,
                color_temperature=bad_ct,
            )
            == websocket_api.ERR_INVALID_FORMAT
        ), bad_ct
        assert (
            await _code(
                admin,
                "preview_palette",
                zone_id=ZONE_ID,
                colors=COLORS_TWO,
                color_temperature=bad_ct,
            )
            == websocket_api.ERR_INVALID_FORMAT
        ), bad_ct

    # Wide Kelvin bounds (1000..20000) and CT-only library filtering.
    for kelvin in (1000, 20000):
        saved = await _ok(
            admin,
            "save_palette",
            zone_id=ZONE_ID,
            name=f"White {kelvin}",
            colors=COLORS_TWO,
            color_temperature={"kelvin": kelvin, "brightness": 50},
        )
        assert saved["palette_id"].startswith("custom:")
        await _ok(
            admin,
            "preview_palette",
            zone_id=ZONE_ID,
            colors=COLORS_TWO,
            color_temperature={"kelvin": kelvin, "brightness": 50},
        )
        await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=False)

    assert _zone_ct_bounds([lamp(1, LampKind.COLOR_TEMP, min_mireds=50, max_mireds=1000)]) == (
        1000,
        20000,
    )
    assert _zone_ct_bounds([lamp(2, LampKind.COLOR_TEMP, min_mireds=153, max_mireds=500)]) == (
        2000,
        6500,
    )
    assert _zone_ct_bounds([lamp(3, LampKind.PLAIN, max_mireds=None)]) == (None, None)

    ct_only_lamp = lamp(1, LampKind.COLOR_TEMP, hue_effects=True, min_mireds=50, max_mireds=1000)
    with patch(f"{INTEGRATION}.dashboard._safe_zone_lamps", return_value=[ct_only_lamp]):
        filtered = await _ok(admin, "library", zone_id=ZONE_ID)
    assert [cat["key"] for cat in filtered["effect_categories"]] == ["flames", "sparkly"]
    assert {eff for cat in filtered["effect_categories"] for eff in cat["effects"]} == set(
        CT_SUPPORTED_EFFECTS
    )
    effect_scenes = [sc for sc in filtered["scenes"] if sc["kind"] == "effect"]
    assert effect_scenes
    assert all(sc["base"] in CT_SUPPORTED_EFFECTS for sc in effect_scenes)


async def test_reset_and_first_add_follow_default_scenes_order(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """First add and reset rebuild dashboard layout from default_zone_scenes() order."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]

    # Seed the room with default scenes and no layout, then append resplendent.
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=list(DEFAULT_ZONE_SCENES))
    manager.set_dashboard_layout(ZONE_ID, None)
    await _ok(
        admin,
        "set_zone_scenes",
        zone_id=ZONE_ID,
        scenes=[*DEFAULT_ZONE_SCENES, "resplendent"],
    )
    order = manager.dashboard_layouts[ZONE_ID]["order"]
    assert order == [*DEFAULT_ZONE_SCENES, "resplendent"]
    assert order.index("cool_bright") == 1

    # Custom default order with a kept saved scene appended after defaults.
    custom_defaults = ["energize", "cool_bright", "natural_light", "relax"]
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_DEFAULT_SCENES: custom_defaults}
    )
    zone.captured_scenes.append(
        CapturedScene(key="captured:keep", name="Keep Me", scene_id=1, lamps={})
    )
    await manager.async_reset_zone_scenes(ZONE_ID)
    assert manager.dashboard_layouts[ZONE_ID] == {
        "order": [*custom_defaults, "captured:keep"],
    }

    # Empty defaults with no saved scenes clears the stored layout.
    zone.captured_scenes.clear()
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_DEFAULT_SCENES: []}
    )
    await manager.async_reset_zone_scenes(ZONE_ID)
    assert ZONE_ID not in manager.dashboard_layouts


async def test_global_builtin_overrides_standard_three_tier_inheritance(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Global standard overrides apply across rooms, support 3-tier diffing, and reset cleanly."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    zone1 = manager.zones[ZONE_ID]
    zone2 = ZoneConfig(
        group_id=GROUP + 1,
        entity_id="light.second_group",
        standard_scenes=["relax"],
    )
    manager.zones[zone2.zone_id] = zone2

    # Global rename is rejected.
    assert (
        await _code(
            admin,
            "save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="relax",
            scope="global",
            name="My Relax",
            brightness=40,
        )
        == ERR_INVALID
    )

    # Global save for standard scene invalidates cache across rooms and marks library + rooms.
    manager._cache.set_stored(
        lamp(1).ieee, zone1.scene_group, STANDARD_SCENES["relax"].scene_id, None
    )
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        scope="global",
        brightness=40,
        kelvin=2400,
    )
    raw_relax = STANDARD_SCENES["relax"]
    assert manager.zone_standard_scene(zone1, raw_relax)[0].brightness == 40.0
    assert manager.zone_standard_scene(zone2, raw_relax)[0].brightness == 40.0
    assert manager.has_global_scene_override("relax")
    lib = {s["key"]: s for s in (await _ok(admin, "library"))["scenes"]}
    assert lib["relax"]["global_customized"] is True
    assert "customized" not in lib["relax"]

    # Room override wins; reverting to raw built-in brightness stores an explicit room override.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        scope="zone",
        brightness=round(raw_relax.brightness),
        name="Sofa Relax",
    )
    assert zone1.standard_settings["relax"].brightness == float(round(raw_relax.brightness))
    assert manager.zone_standard_scene(zone1, raw_relax)[0].brightness == float(
        round(raw_relax.brightness)
    )
    assert manager.zone_standard_scene(zone2, raw_relax)[0].brightness == 40.0

    # Room 2 gets its own exception too.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=zone2.zone_id,
        scene_key="relax",
        scope="zone",
        brightness=80,
    )

    # Saving global from zone1 strips its non-name override (keeping name) while keeping zone2's.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        scope="global",
        brightness=33,
    )
    assert zone1.standard_settings["relax"].name == "Sofa Relax"
    assert zone1.standard_settings["relax"].brightness is None
    assert manager.zone_standard_scene(zone1, raw_relax)[0].brightness == 33.0
    assert manager.zone_standard_scene(zone2, raw_relax)[0].brightness == 80.0

    # Resetting zone2 falls back to global (33), not raw built-in.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=zone2.zone_id,
        scene_key="relax",
        scope="zone",
        reset=True,
    )
    assert "relax" not in zone2.standard_settings
    assert manager.zone_standard_scene(zone2, raw_relax)[0].brightness == 33.0

    # Resetting global restores raw built-in (keeping zone1's name-only override).
    await _ok(
        admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="relax", scope="global", reset=True
    )
    assert not manager.has_global_scene_override("relax")
    assert manager.zone_standard_scene(zone2, raw_relax)[0].brightness == raw_relax.brightness
    assert zone1.standard_settings["relax"].name == "Sofa Relax"


async def test_global_builtin_overrides_smart_effect_palette_and_storage(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Global smart, effect, and palette overrides refresh live, persist, and strip names."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    zone2 = ZoneConfig(
        group_id=GROUP + 1,
        entity_id="light.second_group",
        smart_scenes=["natural_light"],
        effects=["candle"],
        palettes=["savanna_sunset"],
    )
    manager.zones[zone2.zone_id] = zone2

    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="natural_light",
        scope="global",
        transition=180,
    )
    assert manager.resolve_smart_schedule("natural_light", None).transition == 180
    assert manager.resolve_smart_schedule("natural_light", zone2).transition == 180
    assert (
        manager.resolve_smart_schedule("natural_light", None).slots
        == SMART_SCENES["natural_light"].slots
    )

    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="savanna_sunset",
        scope="global",
        speed=0.75,
    )
    assert manager.zone_palette(zone2, manager.palettes["savanna_sunset"]).speed == 0.75

    manager._ensure_record(zone2.zone_id).active_key = "candle"
    manager._ensure_record(zone2.zone_id).active_kind = SceneKind.EFFECT
    with patch.object(manager, "_async_apply_updated_effect_locked") as reapply:
        await _ok(
            admin,
            "save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="candle",
            scope="global",
            speed=0.25,
            apply=False,
        )
    reapply.assert_awaited()
    assert manager.zone_effect(zone2, BUILTIN_EFFECT_SCENES["candle"]).speed == 0.25

    # Round-trip serialization strips any name and skips malformed entries.
    saved = manager._data_to_save()
    assert set(saved[STORE_KEY_BUILTIN_OVERRIDES]) == {"smart_scenes", "effects", "palettes"}
    raw_store = {
        **saved[STORE_KEY_BUILTIN_OVERRIDES],
        "standard_scenes": {
            "relax": {"name": "Forbidden Global Name"},
            "bogus": {"brightness": 10},
        },
    }
    parsed = BuiltinSceneOverrides.from_dict(raw_store)
    assert "relax" not in parsed.standard_scenes
    assert "bogus" not in parsed.standard_scenes
    assert parsed.smart_scenes["natural_light"].transition == 180
    assert parsed.effects["candle"].speed == 0.25
    assert parsed.palettes["savanna_sunset"].speed == 0.75

    # Reset all three remaining global overrides.
    await manager.async_reset_builtin_scenes(["natural_light", "savanna_sunset", "candle"])
    assert STORE_KEY_BUILTIN_OVERRIDES not in manager._data_to_save()
    assert manager.global_builtin_override_keys() == []


async def test_global_smart_override_protects_palette_and_stored_ids(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Global smart scene overrides protect referenced custom palettes and keep ZCL scene ids."""
    admin = ws_clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    zone.standard_scenes = []
    zone.smart_scenes = ["natural_light"]
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="natural_light",
        scope="global",
        slots=[
            {"kind": "time", "scene_key": "custom:a", "hour": 8, "minute": 0},
            {"kind": "sunset", "scene_key": "cool_bright", "offset_minutes": 0},
        ],
    )
    assert manager.is_scene_in_smart_schedules("custom:a") is True
    assert STANDARD_SCENES["cool_bright"].scene_id in zone_stored_scene_ids(
        zone, manager.custom_smart_scenes, manager.global_smart_settings
    )
    assert (
        await _code(admin, "delete_palette", zone_id=ZONE_ID, palette_id="custom:a")
        == "scene_in_use"
    )
