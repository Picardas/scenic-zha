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

from custom_components.scenic_zha.builtin import (
    BUILTIN_EFFECT_KEYS,
    BUILTIN_EFFECT_SCENES,
    CT_SUPPORTED_EFFECTS,
    EFFECT_CATEGORIES,
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    STANDARD_SCENES,
)
from custom_components.scenic_zha.const import CONF_DEFAULT_SCENES, CONF_ZONES, DOMAIN
from custom_components.scenic_zha.dashboard_payloads import zone_ct_bounds
from custom_components.scenic_zha.dashboard_ws import (
    ERR_INVALID,
    ERR_NAME_TAKEN,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
    validate_speed,
    validate_xy,
)
from custom_components.scenic_zha.engine import CAPTURED_SCENE_IDS, TransportError
from custom_components.scenic_zha.library import zone_stored_scene_ids
from custom_components.scenic_zha.manager import STORE_KEY_BUILTIN_OVERRIDES
from custom_components.scenic_zha.models import (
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
    GROUP,
    INTEGRATION,
    ZONE_ID,
    DirectWSClient,
    FakeTransport,
    lamp,
    ws_code as _code,
    ws_drain,
    ws_error as _error,
    ws_ok as _ok,
    ws_send as _send,
)


async def _pushed(reader: Any) -> dict[str, dict[str, Any]]:
    """Return the zone's scenes by key, from the last update pushed to `reader`."""
    return {s["key"]: s for s in (await ws_drain(reader))[-1]["zone_scenes"][ZONE_ID]}


# ---- save_palette -----------------------------------------------------------


async def test_save_palette_create_no_reload_updates_options_layout_entities_and_subscribers(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Creating a palette persists options, updates layout visibly, adds entity without reload."""
    admin, reader = direct_ws_clients["admin"], direct_ws_clients["reader"]
    manager = loaded.runtime_data
    assert ZONE_ID not in manager.dashboard_state.layouts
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
    layout = manager.dashboard_state.layouts[ZONE_ID]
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
    await manager.async_activate(ZONE_ID, palette_id)
    assert manager.zone_record(ZONE_ID).active_key == palette_id
    await _ok(admin, "delete_palette", zone_id=ZONE_ID, palette_id=palette_id)
    assert palette_id not in await _pushed(reader)
    assert palette_id not in manager.palettes
    assert palette_id not in manager.zones[ZONE_ID].palettes
    assert palette_id not in loaded.options[CONF_ZONES][0]["palettes"]
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_save_palette_edit_preserves_exact_xy_and_color_temp(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Editing preserves explicit xy and color_temperature."""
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
    manager.editor.async_save_custom_palette(ZONE_ID, custom, add_to_zone=True)
    await hass.async_block_till_done()

    assert await _ok(
        direct_ws_clients["admin"],
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:exact",
        name="Exact Palette Renamed",
        colors=[
            {"rgb": [255, 0, 0], "xy": list(exact_xy), "brightness": 90},
            {"rgb": [10, 20, 250], "brightness": 40, "xy": [0.1511, 0.0622]},
            {"rgb": [255, 255, 0], "brightness": 100},
        ],
        speed=0.8,
    ) == {"palette_id": "custom:exact"}

    updated = manager.palettes["custom:exact"]
    assert updated.name == "Exact Palette Renamed"
    assert updated.speed == 0.8
    assert updated.color_temperature == ct
    # First and second stops used explicit xy; third converted from RGB.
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
        direct_ws_clients["admin"],
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:exact",
        name="Exact Palette Renamed",
        colors=[{"rgb": [255, 0, 0], "brightness": 90}, {"rgb": [10, 20, 250], "brightness": 40}],
    )
    assert manager.palettes["custom:exact"].speed == 0.8

    # Active custom palette rename keeps select current_option without dropping to unknown.
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None
    await manager.async_activate(ZONE_ID, "custom:a")
    assert hass.states.get(select_entity_id).state == manager.palettes["custom:a"].name
    await _ok(
        direct_ws_clients["admin"],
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
    await _ok(direct_ws_clients["admin"], "set_zone_scenes", zone_id=ZONE_ID, scenes=["relax"])
    assert "custom:a" not in zone.palettes
    await _ok(
        direct_ws_clients["admin"],
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="Custom A Renamed",
        colors=COLORS_TWO,
        add_to_zone=True,
    )
    assert "custom:a" in zone.palettes


_BAD_CT_PAYLOADS: tuple[dict[str, Any], ...] = (
    {"kelvin": True, "brightness": 50},
    {"kelvin": 999, "brightness": 50},
    {"kelvin": 2700},
)
_NF = websocket_api.ERR_NOT_FOUND
_IF = websocket_api.ERR_INVALID_FORMAT
_VALIDATION_ERRORS: tuple[tuple[str, dict[str, Any], str], ...] = (
    ("library", {"zone_id": "999999"}, _NF),
    (
        "save_palette",
        {"zone_id": ZONE_ID, "palette_id": "custom:missing", "name": "Test", "colors": COLORS_TWO},
        _NF,
    ),
    (
        "save_palette",
        {"zone_id": ZONE_ID, "palette_id": "savanna_sunset", "name": "Test", "colors": COLORS_TWO},
        _NF,
    ),
    ("save_palette", {"zone_id": ZONE_ID, "name": "   ", "colors": COLORS_TWO}, ERR_INVALID),
    *(
        ("save_palette", {"zone_id": ZONE_ID, "name": taken, "colors": COLORS_TWO}, ERR_NAME_TAKEN)
        for taken in ("RELAX", "natural light", "custom:a")
    ),
    *(
        ("save_palette", {"zone_id": ZONE_ID, "name": "Bad Test", **bad}, _IF)
        for bad in (
            {"colors": [{"rgb": [True, 0, 0], "brightness": 50}, COLORS_TWO[1]]},
            {"colors": COLORS_TWO, "speed": True},
            {"colors": []},
            {"colors": [COLORS_TWO[0]] * 10},
            {"colors": [{"rgb": [255, 0, 0], "brightness": 50, "xy": [1.5, 0.5]}, COLORS_TWO[1]]},
        )
    ),
    *(
        (
            "save_palette",
            {"zone_id": ZONE_ID, "name": "Bad CT", "colors": COLORS_TWO, "color_temperature": ct},
            _IF,
        )
        for ct in _BAD_CT_PAYLOADS
    ),
    (
        "preview_palette",
        {"zone_id": ZONE_ID, "colors": COLORS_TWO, "color_temperature": _BAD_CT_PAYLOADS[0]},
        _IF,
    ),
    ("delete_palette", {"zone_id": ZONE_ID, "palette_id": "savanna_sunset"}, _NF),
    ("save_captured_scene", {"zone_id": ZONE_ID, "name": "   "}, ERR_INVALID),
    ("save_captured_scene", {"zone_id": ZONE_ID, "name": "Relax"}, ERR_NAME_TAKEN),
    (
        "save_captured_scene",
        {"zone_id": ZONE_ID, "scene_key": "captured:missing", "name": "Test"},
        _NF,
    ),
    ("delete_captured_scene", {"zone_id": ZONE_ID, "scene_key": "captured:missing"}, _NF),
    ("set_zone_scenes", {"zone_id": ZONE_ID, "scenes": ["relax", "nope"]}, ERR_UNKNOWN_SCENE),
    (
        "set_zone_scenes",
        {"zone_id": ZONE_ID, "scenes": ["relax", "captured:keep"]},
        ERR_UNKNOWN_SCENE,
    ),
    ("save_zone_scene", {"zone_id": ZONE_ID, "scene_key": "custom:a", "speed": 0.4}, _NF),
    (
        "save_zone_scene",
        {"zone_id": ZONE_ID, "scene_key": "candle", "rgb": [255, 0, 0], "kelvin": 2700},
        ERR_INVALID,
    ),
    ("save_zone_scene", {"zone_id": ZONE_ID, "scene_key": "relax", "name": "   "}, ERR_INVALID),
    (
        "save_zone_scene",
        {"zone_id": ZONE_ID, "scene_key": "relax", "colors": COLORS_TWO},
        ERR_INVALID,
    ),
    ("save_zone_scene", {"zone_id": ZONE_ID, "scene_key": "candle:2", "color_preset": 2}, _IF),
    (
        "save_custom_effect",
        {"zone_id": ZONE_ID, "base": "candle", "name": "Bad", "brightness": 60, "speed": 0.4},
        ERR_INVALID,
    ),
    (
        "save_custom_effect",
        {
            "zone_id": ZONE_ID,
            "base": "candle",
            "name": "Bad",
            "brightness": 60,
            "speed": 0.4,
            "xy": [0.2, 0.3],
            "kelvin": 2700,
        },
        ERR_INVALID,
    ),
    (
        "save_custom_effect",
        {
            "zone_id": ZONE_ID,
            "base": "candle",
            "name": "custom:a",
            "brightness": 50,
            "speed": 0.5,
            "rgb": [255, 100, 50],
        },
        ERR_NAME_TAKEN,
    ),
)


async def test_editor_validation_errors(
    loaded: MockConfigEntry, direct_ws_clients: dict[str, Any]
) -> None:
    """Editor websocket commands enforce schema, name, collision, and lookup rules."""
    admin = direct_ws_clients["admin"]
    loaded.runtime_data.zones[ZONE_ID].captured_scenes.append(
        CapturedScene(
            key="captured:keep", name="Keep Me", scene_id=CAPTURED_SCENE_IDS.start, lamps={}
        )
    )
    for command, kwargs, expected in _VALIDATION_ERRORS:
        assert await _code(admin, command, **kwargs) == expected, (command, kwargs)
    await _ok(
        admin,
        "save_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
        name="custom:a",
        colors=COLORS_TWO,
    )
    for bad_num in (math.nan, math.inf):
        with pytest.raises(vol.Invalid):
            validate_speed(bad_num)
    with pytest.raises(vol.Invalid):
        validate_xy([math.nan, 0.5])


async def test_editor_capacity_limits(
    loaded: MockConfigEntry, direct_ws_clients: dict[str, Any]
) -> None:
    """Editor commands enforce palette, effect, and captured scene capacity limits."""
    admin = direct_ws_clients["admin"]
    with patch("custom_components.scenic_zha.dashboard_editor.MAX_CUSTOM_PALETTES", 2):
        assert (
            await _code(admin, "save_palette", zone_id=ZONE_ID, name="Too Many", colors=COLORS_TWO)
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

    await _ok(
        admin,
        "save_custom_effect",
        zone_id=ZONE_ID,
        base="fire",
        name="One Effect",
        speed=0.5,
        xy=[0.2, 0.65],
    )
    with patch("custom_components.scenic_zha.dashboard_editor.MAX_CUSTOM_EFFECTS", 1):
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

    loaded.runtime_data.zones[ZONE_ID].captured_scenes = [
        CapturedScene(key=f"captured:{sid}", name=f"Saved {sid}", scene_id=sid, lamps={})
        for sid in CAPTURED_SCENE_IDS
    ]
    assert (
        await _code(admin, "save_captured_scene", zone_id=ZONE_ID, name="Overflow") == ERR_TOO_MANY
    )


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
    assert ZONE_ID not in manager._previews.snapshots
    assert not turn_on
    assert not turn_off

    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    assert ZONE_ID in manager._previews.snapshots
    await manager.async_shutdown()
    assert not manager._previews.snapshots


async def test_preview_palette_restore_modes_and_on_off(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    lamps: list[Lamp],
    transport: FakeTransport,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Preview handles missing groups, active/smart/lamp_states restore, ON_OFF, and discard."""
    admin = direct_ws_clients["admin"]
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
    assert ZONE_ID not in manager._previews.snapshots

    transport.features[lamp(1).ieee] = FEATURES_GRADIENT
    await manager.async_activate(ZONE_ID, "custom:a", brightness=180, speed=0.35, dynamic=True)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"
    turn_on.clear()
    transport.clear()

    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert ZONE_ID in manager._previews.snapshots
    first_snapshot = manager._previews.snapshots[ZONE_ID]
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
    assert manager._previews.snapshots[ZONE_ID] is first_snapshot
    assert len(turn_on) == 4

    turn_on.clear()
    transport.clear()
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert ZONE_ID not in manager._previews.snapshots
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

    await manager.async_activate(ZONE_ID, "relax")
    with patch.object(
        manager._engine, "async_start_effect", side_effect=[TransportError("not sent"), None]
    ):
        reply = await _send(
            admin,
            type=f"{DOMAIN}/preview_effect",
            zone_id=ZONE_ID,
            base="candle",
            speed=0.5,
            rgb=[255, 0, 0],
        )
    assert _error(reply) is not None
    assert manager.zone_record(ZONE_ID).active_key == "relax"
    assert not manager.previews.has_preview(ZONE_ID)

    await _verify_preview_lamp_state_restore(hass, manager, lamps, admin, turn_on, turn_off)


# ---- save_captured_scene & delete_captured_scene ----------------------------


async def test_save_captured_scene_crud_and_delete(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Saved scene WS contract: create, rename, replace, and delete sync entities and pushes."""
    admin, reader = direct_ws_clients["admin"], direct_ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    select_entity_id = entity_registry.async_get_entity_id("select", DOMAIN, f"{GROUP:04x}")
    assert select_entity_id is not None
    manager.dashboard_state.set_layout(ZONE_ID, {"order": ["relax"]})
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
    assert manager.dashboard_state.layouts[ZONE_ID]["order"] == ["relax", scene_key]
    assert any(s["key"] == scene_key for s in loaded.options[CONF_ZONES][0]["captured_scenes"])
    scene_entity_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_{scene_key}"
    )
    assert scene_entity_id is not None
    pushed = (await _pushed(reader))[scene_key]
    assert (pushed["name"], pushed["kind"], pushed["scene_entity_id"]) == (
        "Cozy Reading",
        "saved",
        scene_entity_id,
    )

    await manager.async_activate(ZONE_ID, scene_key)
    assert await _ok(
        admin, "save_captured_scene", zone_id=ZONE_ID, scene_key=scene_key, name="Evening Book"
    ) == {"key": scene_key}
    await hass.async_block_till_done()
    renamed_select = hass.states.get(select_entity_id)
    assert renamed_select is not None
    assert renamed_select.state == "Evening Book"
    assert (await _pushed(reader))[scene_key]["name"] == "Evening Book"

    hass.states.async_set(
        "light.lamp_01",
        "on",
        {ATTR_BRIGHTNESS: 100, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.15, 0.06)},
    )
    assert await _ok(
        admin,
        "save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Late Night Book",
        replace=True,
    ) == {"key": scene_key}
    replaced = next(s for s in zone.captured_scenes if s.key == scene_key)
    assert replaced.lamps[lamp(1).ieee] == LampState(on=True, level=100, xy=(0.15, 0.06))

    await _ok(admin, "delete_captured_scene", zone_id=ZONE_ID, scene_key=scene_key)
    assert not any(s.key == scene_key for s in zone.captured_scenes)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert entity_registry.async_get(scene_entity_id) is None
    assert scene_key not in await _pushed(reader)


async def _verify_mid_preview_disconnect(hass: HomeAssistant, admin: Any, manager: Any) -> None:
    await manager.async_activate(ZONE_ID, "custom:a")
    orig_preview = manager.previews.async_preview_palette
    orig_end = manager.previews.async_end_preview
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
        patch.object(manager.previews, "async_preview_palette", side_effect=slow_preview),
        patch.object(manager.previews, "async_end_preview", side_effect=tracked_end),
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
    assert not manager.previews.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"


async def test_preview_snapshot_lifecycle_and_disconnect(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Preview snapshots handle activation, pause, ownership handoff, S5, and disconnect."""
    admin = direct_ws_clients["admin"]
    manager = loaded.runtime_data

    await manager.async_activate(ZONE_ID, "custom:a")
    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    assert manager.previews.has_preview(ZONE_ID)
    await manager.async_activate(ZONE_ID, "custom:b")
    assert not manager.previews.has_preview(ZONE_ID)
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert manager.zone_record(ZONE_ID).active_key == "custom:b"

    await manager.async_activate(ZONE_ID, "custom:a")
    await _ok(admin, "preview_palette", zone_id=ZONE_ID, colors=COLORS_TWO)
    await manager.async_set_playing(ZONE_ID, playing=False)
    assert manager.previews.has_preview(ZONE_ID)
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert not manager.previews.has_preview(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    admin_group = await hass.auth.async_get_group(GROUP_ID_ADMIN)
    admin1 = DirectWSClient(hass, MockUser(groups=[admin_group]).add_to_hass(hass))
    admin2 = DirectWSClient(hass, MockUser(groups=[admin_group]).add_to_hass(hass))
    try:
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
        # S5: end_preview from a non-owner admin must not end or restore admin2's preview.
        await _ok(admin1, "end_preview", zone_id=ZONE_ID, restore=True)
        assert manager.previews.has_preview(ZONE_ID)
        assert manager.zone_record(ZONE_ID).active_key is None
        await admin1.close()
        await hass.async_block_till_done()
        assert manager.previews.has_preview(ZONE_ID)
        # Closing the owning client triggers _cleanup_preview and restores the previous scene.
        await admin2.close()
        await hass.async_block_till_done()
        assert not manager.previews.has_preview(ZONE_ID)
        assert manager.zone_record(ZONE_ID).active_key == "custom:a"
    finally:
        await admin1.close()
        await admin2.close()

    await _verify_mid_preview_disconnect(hass, admin, manager)


async def test_reload_order_push_includes_created_scene_entity_id(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Reload-surviving subscriptions still receive registered scene_entity_id on creates."""
    admin = direct_ws_clients["admin"]
    reader = direct_ws_clients["reader"]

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
    direct_ws_clients: dict[str, Any],
) -> None:
    """library returns full catalog in order with kind metadata and zone-aware smart slots."""
    reader = direct_ws_clients["reader"]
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
    reply_default = await _ok(reader, "library")
    assert (
        reply_default["palette_categories"],
        reply_default["effect_categories"],
    ) == (
        list(PALETTE_CATEGORIES),
        [
            {"key": key, "name": name, "effects": list(effects)}
            for key, name, effects in EFFECT_CATEGORIES
        ],
    )
    scenes = reply_default["scenes"]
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
        by_key["relax"]["brightness"],
        by_key["relax"]["source"],
        by_key["relax"]["categories"],
        by_key["relax"]["color_temperature"],
        by_key["golden_hours"]["categories"],
        "icon" in by_key["relax"],
        "rgb_colors" in by_key["relax"],
    ) == (
        [round(STANDARD_SCENES["relax"].brightness)],
        "builtin",
        ["Waking Up", "All-Day Scenes"],
        {
            "kelvin": color_temperature_mired_to_kelvin(STANDARD_SCENES["relax"].mireds),
            "brightness": round(STANDARD_SCENES["relax"].brightness),
        },
        ["All-Day Scenes", "Harvest Hues"],
        False,
        False,
    )
    assert (
        by_key["fire:2"]["base"],
        by_key["fire:2"]["preset"],
        by_key["fire:2"]["chip_name"],
    ) == (
        "fire",
        2,
        "Purple",
    )
    # Palette metadata: unrounded xy_colors when colors non-empty, omitted on CT-only palette.
    assert (
        by_key["custom:hd"]["source"],
        by_key["custom:hd"]["speed"],
        by_key["custom:hd"]["xy_colors"],
        by_key["custom:hd"]["brightness"],
    ) == ("custom", 0.6, [[0.6712345, 0.3189123], [0.1512345, 0.0612345]], [80, 50])
    assert (
        by_key["custom:ct"]["source"],
        by_key["custom:ct"]["speed"],
        by_key["custom:ct"]["brightness"],
        by_key["custom:ct"]["color_temperature"],
        "xy_colors" in by_key["custom:ct"],
        "rgb_colors" in by_key["custom:ct"],
    ) == (
        "custom",
        0.45,
        [70],
        {"kelvin": color_temperature_mired_to_kelvin(350), "brightness": 70},
        False,
        False,
    )

    default_smart = by_key["natural_light"]
    assert (
        default_smart["slot_key"] in STANDARD_SCENES,
        default_smart["slot_label"],
        bool(default_smart["slot_swatch"]["brightness"]),
        "color_temperature" in default_smart["slot_swatch"],
        "rgb_colors" in default_smart,
        "brightness" in default_smart,
        "icon" in default_smart,
    ) == (
        True,
        manager.scene_label(None, default_smart["slot_key"]),
        True,
        True,
        False,
        False,
        False,
    )

    reply_zone = await _ok(reader, "library", zone_id=ZONE_ID)
    zone_smart = next(s for s in reply_zone["scenes"] if s["key"] == "natural_light")
    assert (reply_zone["palette_categories"], zone_smart["slot_key"]) == (
        list(PALETTE_CATEGORIES),
        default_smart["slot_key"],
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
    bright_id = STANDARD_SCENES["bright"].scene_id
    manager._cache.set_stored(lamp(1).ieee, GROUP, bright_id, StaticSceneContent(254, 447))
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=HomeAssistantError("group temporarily unavailable"),
    ):
        await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=["custom:b"])
    assert record.active_key is None
    assert ZONE_ID not in manager._smart_scenes._unsub_timers
    assert manager._cache.stored(lamp(1).ieee, GROUP, bright_id) is None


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
    direct_ws_clients: dict[str, Any],
) -> None:
    """set_zone_scenes syncs HA entities, select, layout, options, subscriber and lamp scenes."""
    admin, reader = direct_ws_clients["admin"], direct_ws_clients["reader"]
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
    manager.dashboard_state.set_layout(
        ZONE_ID,
        {"order": ["relax", "dimmed", "bright"]},
    )
    await ws_drain(reader)
    transport.clear()

    shared = ZoneConfig(
        group_id=None, entity_id="light.lamp_01", ieee=lamp(1).ieee, standard_scenes=[]
    )
    manager.zones[shared.zone_id] = shared

    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="bright",
        colors=[{"rgb": [255, 220, 180], "brightness": 80}],
    )
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="dimmed",
        colors=[{"rgb": [255, 200, 150], "brightness": 20}],
    )
    assert {"bright", "dimmed"} <= zone.standard_settings.keys()

    chosen = ["natural_light", "natural_light", "bright", "candle", "savanna_sunset", "custom:b"]
    assert await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=chosen) is None
    await hass.async_block_till_done()

    assert ("bright" in zone.standard_settings, "dimmed" in zone.standard_settings) == (True, False)
    assert loaded.runtime_data is manager
    persisted = loaded.options[CONF_ZONES][0]
    assert (
        persisted["smart_scenes"],
        persisted["standard_scenes"],
        persisted["effects"],
        persisted["palettes"],
        zone.smart_scenes,
        zone.standard_scenes,
        zone.effects,
        zone.palettes,
    ) == (
        ["natural_light"],
        ["bright"],
        ["candle"],
        ["savanna_sunset", "custom:b"],
        ["natural_light"],
        ["bright"],
        ["candle"],
        ["savanna_sunset", "custom:b"],
    )
    assert (
        any(s.key == saved_key for s in zone.captured_scenes),
        any(s["key"] == saved_key for s in persisted["captured_scenes"]),
        manager.zone_record(ZONE_ID).active_key,
        manager.dashboard_state.layouts[ZONE_ID],
    ) == (True, True, None, {"order": ["bright", "natural_light", "candle", "savanna_sunset"]})
    assert (
        shared.effects,
        "savanna_sunset" in shared.palettes,
        manager.dashboard_state.layouts[shared.zone_id]["order"][-1],
    ) == (["candle"], True, "savanna_sunset")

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
    direct_ws_clients: dict[str, Any],
) -> None:
    """Untouched rounding-safe saves store zero overrides; customized saves isolate sibling."""
    admin, reader = direct_ws_clients["admin"], direct_ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    other = ZoneConfig(group_id=None, entity_id="light.lamp_02", ieee=lamp(2).ieee)
    other.standard_scenes = []
    manager.zones[other.zone_id] = other
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=[])

    # Relax (56.25 -> 56), Candle (26.09 -> 26), Nightlight (dual-mode xy + 2000 K).
    relax, candle, nightlight = (
        STANDARD_SCENES["relax"],
        HUE_EFFECTS["candle"],
        STANDARD_SCENES["nightlight"],
    )
    assert candle.chips[0].xy is not None
    assert nightlight.xy is not None
    for scene_key, name, attr, payload in (
        (
            "relax",
            "Relax",
            "standard_settings",
            {
                "colors": [{"rgb": [255, 198, 130], "brightness": round(relax.brightness)}],
                "color_temperature": {
                    "kelvin": color_temperature_mired_to_kelvin(relax.mireds),
                    "brightness": round(relax.brightness),
                },
            },
        ),
        (
            "candle",
            "Candle",
            "effect_settings",
            {
                "brightness": round(candle.default_brightness),
                "speed": candle.default_speed,
                "xy": list(candle.chips[0].xy),
            },
        ),
        (
            "nightlight",
            "Nightlight",
            "standard_settings",
            {
                "colors": [
                    {
                        "rgb": [255, 119, 0],
                        "xy": list(nightlight.xy),
                        "brightness": round(nightlight.brightness),
                    }
                ],
                "color_temperature": {
                    "kelvin": color_temperature_mired_to_kelvin(nightlight.mireds),
                    "brightness": round(nightlight.brightness),
                },
            },
        ),
    ):
        await _ok(
            admin, "save_zone_scene", zone_id=ZONE_ID, scene_key=scene_key, name=name, **payload
        )
        assert getattr(zone, attr) == {}
    assert {"relax", "nightlight"} <= set(zone.standard_scenes)
    assert {"relax", "nightlight"} <= set(other.standard_scenes)
    assert "candle" in zone.effects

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
            {"rgb": [255, 120, 40], "xy": [c.x, c.y], "brightness": round(c.brightness)}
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

    lib = await _ok(reader, "library", zone_id=ZONE_ID)
    lib_savanna = next(s for s in lib["scenes"] if s["key"] == "savanna_sunset")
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
    direct_ws_clients: dict[str, Any],
) -> None:
    """Standard modes toggle cleanly, forget ZCL cache, and enforce name rules."""
    admin = direct_ws_clients["admin"]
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
                "rgb": [255, 119, 0],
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
        colors=[{"rgb": [255, 119, 0], "brightness": 15}],
        color_temperature={"kelvin": 1000, "brightness": 15},
    )
    saved = zone.standard_settings["nightlight"]
    assert (saved.brightness, saved.mireds, saved.xy, saved.clear_xy) == (15.0, 1000, None, True)
    overridden, ct_overridden = manager.zone_standard_scene(zone, nightlight)
    assert ct_overridden is True
    wide_lamp = lamp(1, LampKind.COLOR_TEMP, signify=False, max_mireds=1000)
    classic_lamp = lamp(2, LampKind.COLOR_TEMP, signify=False, max_mireds=500)
    assert (
        manager._dispatcher.standard_content(wide_lamp, overridden, ct_overridden=True).mireds
        == 1000
    )
    assert (
        manager._dispatcher.standard_content(classic_lamp, overridden, ct_overridden=True).mireds
        == 500
    )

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
    direct_ws_clients: dict[str, Any],
) -> None:
    """Customizing an active smart scene refreshes it; reset clears all four setting maps."""
    admin, reader = direct_ws_clients["admin"], direct_ws_clients["reader"]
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
            manager._lamp_controller,
            "restart_timers",
            wraps=manager._lamp_controller.restart_timers,
        ) as restart_timers,
        patch.object(
            manager._smart_scenes,
            "async_refresh_zone_locked",
            wraps=manager._smart_scenes.async_refresh_zone_locked,
        ) as refresh_zone,
    ):
        await manager.editor.async_reset_zone_scenes(ZONE_ID)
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
    direct_ws_clients: dict[str, Any],
) -> None:
    """save_zone_scene persists effect speed, pushes updates, preserves dim, and skips off lamps."""
    admin, reader = direct_ws_clients["admin"], direct_ws_clients["reader"]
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
    direct_ws_clients: dict[str, Any],
    hass_admin_user: MockUser,
) -> None:
    """Custom effects support xy/kelvin CRUD, preview disconnect smoke check, and reset."""
    admin = direct_ws_clients["admin"]
    manager = loaded.runtime_data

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
    assert manager.effects[eff_key].brightness == HUE_EFFECTS["fire"].default_brightness
    assert eff_key.startswith("effect:")
    assert eff_key in manager.zones[ZONE_ID].effects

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
    assert manager.effects[eff_key].base == "candle"
    assert manager.effects[eff_key].mireds == color_temperature_kelvin_to_mired(2700)
    assert transport.signify_commands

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

    await manager.editor.async_reset_zone_scenes(ZONE_ID)
    assert eff_key not in manager.zones[ZONE_ID].effects
    assert eff_key in manager.effects

    # WS disconnect smoke check for preview_effect (effect-stop frames covered in test_effects.py).
    preview_ws = DirectWSClient(hass, hass_admin_user)
    try:
        await _ok(
            preview_ws,
            "preview_effect",
            zone_id=ZONE_ID,
            base="candle",
            brightness=50,
            speed=0.4,
            rgb=[255, 160, 40],
        )
        assert manager.previews.has_preview(ZONE_ID)
    finally:
        await preview_ws.close()
    await hass.async_block_till_done()
    assert not manager.previews.has_preview(ZONE_ID)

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
    direct_ws_clients: dict[str, Any],
) -> None:
    """Single-colour and shrunk palettes stay static on recall, toggle and restore."""
    admin = direct_ws_clients["admin"]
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

    outcome = manager.expected_scene_outcome(
        zone,
        [lamp(1)],
        shrunk_id,
        SceneKind.PALETTE,
        dynamic=True,
    )
    assert outcome.animating == frozenset()


async def test_palette_color_temperature_and_wide_kelvin_bounds(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """save_palette/preview_palette handle CT roundtrip, wide Kelvin bounds, and CT filtering."""
    admin, reader = direct_ws_clients["admin"], direct_ws_clients["reader"]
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

    assert zone_ct_bounds([lamp(1, LampKind.COLOR_TEMP, min_mireds=50, max_mireds=1000)]) == (
        1000,
        20000,
    )
    assert zone_ct_bounds([lamp(2, LampKind.COLOR_TEMP, min_mireds=153, max_mireds=500)]) == (
        2000,
        6500,
    )
    assert zone_ct_bounds([lamp(3, LampKind.PLAIN, max_mireds=None)]) == (None, None)

    ct_only_lamp = lamp(1, LampKind.COLOR_TEMP, hue_effects=True, min_mireds=50, max_mireds=1000)
    with patch(f"{INTEGRATION}.dashboard_payloads.safe_zone_lamps", return_value=[ct_only_lamp]):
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
    direct_ws_clients: dict[str, Any],
) -> None:
    """First add and reset rebuild dashboard layout from default_zone_scenes() order."""
    admin = direct_ws_clients["admin"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]

    # Seed the room with default scenes and no layout, then append resplendent.
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=list(DEFAULT_ZONE_SCENES))
    manager.dashboard_state.set_layout(ZONE_ID, None)
    await _ok(
        admin,
        "set_zone_scenes",
        zone_id=ZONE_ID,
        scenes=[*DEFAULT_ZONE_SCENES, "resplendent"],
    )
    order = manager.dashboard_state.layouts[ZONE_ID]["order"]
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
    await manager.editor.async_reset_zone_scenes(ZONE_ID)
    assert manager.dashboard_state.layouts[ZONE_ID] == {
        "order": [*custom_defaults, "captured:keep"],
    }

    # Empty defaults with no saved scenes clears the stored layout.
    zone.captured_scenes.clear()
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_DEFAULT_SCENES: []}
    )
    await manager.editor.async_reset_zone_scenes(ZONE_ID)
    assert ZONE_ID not in manager.dashboard_state.layouts


async def test_global_builtin_overrides_standard_three_tier_inheritance(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Global standard overrides apply across rooms, support 3-tier diffing, and reset cleanly."""
    admin = direct_ws_clients["admin"]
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
            colors=[{"rgb": [255, 200, 150], "brightness": 40}],
        )
        == ERR_INVALID
    )

    # Global save for standard scene invalidates cache across rooms and marks library + rooms.
    manager._cache.set_stored(
        lamp(1).ieee, zone1.scene_group, STANDARD_SCENES["relax"].scene_id, None
    )
    raw_relax = STANDARD_SCENES["relax"]
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        scope="global",
        colors=[{"rgb": [255, 152, 51], "brightness": 40}],
        color_temperature={"kelvin": 2400, "brightness": 40},
    )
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
        colors=[{"rgb": [255, 152, 51], "brightness": round(raw_relax.brightness)}],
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
        colors=[{"rgb": [255, 152, 51], "brightness": 80}],
    )

    # Saving global from zone1 strips its non-name override (keeping name) while keeping zone2's.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        scope="global",
        colors=[{"rgb": [255, 152, 51], "brightness": 33}],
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
    transport: FakeTransport,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Global smart, effect, and palette overrides protect palettes, keep ids, and persist."""
    admin = direct_ws_clients["admin"]
    manager = loaded.runtime_data
    zone1 = manager.zones[ZONE_ID]
    zone1.standard_scenes = []
    zone1.smart_scenes = ["natural_light"]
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
        slots=[
            {"kind": "time", "scene_key": "custom:a", "hour": 8, "minute": 0},
            {"kind": "sunset", "scene_key": "cool_bright", "offset_minutes": 0},
        ],
    )
    assert manager.resolve_smart_schedule("natural_light", None).transition == 180
    assert manager.resolve_smart_schedule("natural_light", zone2).transition == 180
    assert manager.is_scene_in_smart_schedules("custom:a") is True
    assert STANDARD_SCENES["cool_bright"].scene_id in zone_stored_scene_ids(
        zone1, manager.custom_smart_scenes, manager.global_overrides.smart_scenes
    )
    assert (
        await _code(admin, "delete_palette", zone_id=ZONE_ID, palette_id="custom:a")
        == "scene_in_use"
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
    with patch.object(manager._editor, "_async_apply_updated_effect_locked") as reapply:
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

    saved = manager._data_to_save()
    assert set(saved[STORE_KEY_BUILTIN_OVERRIDES]) == {"smart_scenes", "effects", "palettes"}
    parsed = BuiltinSceneOverrides.from_dict(
        {
            **saved[STORE_KEY_BUILTIN_OVERRIDES],
            "standard_scenes": {
                "relax": {"name": "Forbidden Global Name"},
                "bogus": {"brightness": 10},
            },
        }
    )
    assert ("relax" not in parsed.standard_scenes, "bogus" not in parsed.standard_scenes) == (
        True,
        True,
    )
    assert (
        parsed.smart_scenes["natural_light"].transition,
        parsed.effects["candle"].speed,
        parsed.palettes["savanna_sunset"].speed,
    ) == (180, 0.25, 0.75)

    await manager.editor.async_reset_builtin_scenes(["natural_light", "savanna_sunset", "candle"])
    assert STORE_KEY_BUILTIN_OVERRIDES not in manager._data_to_save()
    assert manager.global_builtin_override_keys() == []

    # B5: global reset with apply=True forwards zone_id and apply and refreshes the room.
    await _ok(
        admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="candle", scope="global", speed=0.25
    )
    manager.async_clear_zone(ZONE_ID)
    transport.clear()
    with patch.object(
        manager.editor, "async_reset_builtin_scene", wraps=manager.editor.async_reset_builtin_scene
    ) as spy:
        await _ok(
            admin,
            "save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="candle",
            scope="global",
            reset=True,
            apply=True,
        )
    spy.assert_awaited_once()
    assert spy.await_args is not None
    assert (spy.await_args.kwargs["zone_id"], spy.await_args.kwargs["apply"]) == (ZONE_ID, True)
    assert not manager.has_global_scene_override("candle")
    assert transport.signify_commands or transport.signify_group_commands


async def test_smart_zone_override_keeps_explicit_transition_b4(
    hass: HomeAssistant, loaded: MockConfigEntry, direct_ws_clients: dict[str, Any]
) -> None:
    """B4: 1-min gap with global <60s transition persists transition explicitly across reload."""
    admin = direct_ws_clients["admin"]
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="natural_light",
        scope="global",
        transition=30,
    )
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="natural_light",
        scope="zone",
        slots=[
            {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "read", "hour": 8, "minute": 1},
        ],
    )
    zone_smart = loaded.runtime_data.zones[ZONE_ID].smart_scene_settings["natural_light"]
    assert zone_smart.transition == 30
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="natural_light",
        scope="global",
        reset=True,
    )
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    reloaded = loaded.runtime_data
    zone = reloaded.zones[ZONE_ID]
    assert zone.smart_scene_settings["natural_light"].transition == 30
    schedule = reloaded.resolve_smart_schedule("natural_light", zone)
    assert schedule is not None
    assert (schedule.transition, len(schedule.slots)) == (30, 2)


async def test_excluded_lights_ws_round_trip_and_validation(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    lamps: list[Lamp],
    direct_ws_clients: dict[str, Any],
) -> None:
    """Validate excluded_lights across built-in, custom, captured saves and reset."""
    admin = direct_ws_clients["admin"]
    reader = direct_ws_clients["reader"]
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    zone.smart_scenes.append("natural_light")
    zone.effects.append("candle")

    # Global scope rejects excluded_lights (even empty list).
    assert (
        await _code(
            admin,
            "save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="relax",
            scope="global",
            excluded_lights=[],
        )
        == ERR_INVALID
    )
    # Unknown lamp entity or excluding all lamps is rejected.
    assert (
        await _code(
            admin,
            "save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="relax",
            excluded_lights=["light.nope"],
        )
        == ERR_INVALID
    )
    assert (
        await _code(
            admin,
            "save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="relax",
            excluded_lights=[item.entity_id for item in lamps],
        )
        == ERR_INVALID
    )

    # Built-in standard, smart, and effect saves store exclusions and flag customized=True.
    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="relax",
        excluded_lights=["light.lamp_02"],
    )
    assert zone.excluded_lamps_for("relax") == frozenset({lamp(2).ieee})
    cfg_scenes = {s["key"]: s for s in (await _ok(reader, "config"))["zones"][0]["scenes"]}
    assert cfg_scenes["relax"]["excluded_lights"] == ["light.lamp_02"]
    assert cfg_scenes["relax"]["customized"] is True

    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="natural_light",
        excluded_lights=["light.lamp_03"],
    )
    assert zone.excluded_lamps_for("natural_light") == frozenset({lamp(3).ieee})

    await _ok(
        admin,
        "save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="candle",
        excluded_lights=["light.lamp_04"],
    )
    assert zone.excluded_lamps_for("candle") == frozenset({lamp(4).ieee})

    # Reset clears exclusions.
    await _ok(admin, "save_zone_scene", zone_id=ZONE_ID, scene_key="relax", reset=True)
    assert "relax" not in zone.scene_excluded_lamps

    # Custom palette, smart scene, captured scene, and custom effect persist per-room exclusions.
    pal_id = (
        await _ok(
            admin,
            "save_palette",
            zone_id=ZONE_ID,
            name="Excluded Pal",
            colors=COLORS_TWO,
            excluded_lights=["light.lamp_02"],
        )
    )["palette_id"]
    assert zone.excluded_lamps_for(pal_id) == frozenset({lamp(2).ieee})

    smart_id = (
        await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            name="Excluded Day",
            slots=[
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 20, "minute": 0},
            ],
            transition=60,
            excluded_lights=["light.lamp_03"],
        )
    )["scene_key"]
    assert zone.excluded_lamps_for(smart_id) == frozenset({lamp(3).ieee})

    eff_id = (
        await _ok(
            admin,
            "save_custom_effect",
            zone_id=ZONE_ID,
            name="Excluded Candle",
            base="candle",
            brightness=60,
            speed=0.5,
            kelvin=2200,
            excluded_lights=["light.lamp_04"],
        )
    )["effect_key"]
    assert zone.excluded_lamps_for(eff_id) == frozenset({lamp(4).ieee})

    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 180})
    cap_key = (
        await _ok(
            admin,
            "save_captured_scene",
            zone_id=ZONE_ID,
            name="Excluded Saved",
            excluded_lights=["light.lamp_02"],
        )
    )["key"]
    assert zone.excluded_lamps_for(cap_key) == frozenset({lamp(2).ieee})
    updated_scenes = {s["key"]: s for s in (await _ok(reader, "config"))["zones"][0]["scenes"]}
    assert updated_scenes[pal_id]["excluded_lights"] == ["light.lamp_02"]
    assert updated_scenes[smart_id]["excluded_lights"] == ["light.lamp_03"]
    assert updated_scenes[eff_id]["excluded_lights"] == ["light.lamp_04"]
    assert updated_scenes[cap_key]["excluded_lights"] == ["light.lamp_02"]


async def test_preview_excluded_lights_turns_off_and_restores_on_exit(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    lamps: list[Lamp],
    transport: FakeTransport,
    direct_ws_clients: dict[str, Any],
) -> None:
    """Preview turns off lit excluded lamps, skips already-off ones, and restores on exit."""
    admin = direct_ws_clients["admin"]
    manager = loaded.runtime_data
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 120})
    hass.states.async_set("light.lamp_02", STATE_OFF)

    # Initial palette preview excludes already-off lamp 2 (left untouched).
    await _ok(
        admin,
        "preview_palette",
        zone_id=ZONE_ID,
        colors=COLORS_TWO,
        excluded_lights=["light.lamp_02"],
    )
    assert "light.lamp_02" not in {call.data[ATTR_ENTITY_ID] for call in (*turn_on, *turn_off)}
    assert manager._previews.snapshots[ZONE_ID].previewed_ieees == {
        lamp(1).ieee,
        lamp(3).ieee,
        lamp(4).ieee,
    }
    assert manager._previews.snapshots[ZONE_ID].off_previewed_ieees == frozenset()

    # Toggle lit lamp 3 from included to excluded mid-preview: lamp 3 turns off immediately.
    turn_on.clear()
    turn_off.clear()
    await _ok(
        admin,
        "preview_palette",
        zone_id=ZONE_ID,
        colors=COLORS_TWO,
        excluded_lights=["light.lamp_02", "light.lamp_03"],
    )
    assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: "light.lamp_03"}]
    assert manager._previews.snapshots[ZONE_ID].previewed_ieees == {
        lamp(1).ieee,
        lamp(3).ieee,
        lamp(4).ieee,
    }
    assert manager._previews.snapshots[ZONE_ID].off_previewed_ieees == {lamp(3).ieee}

    # Effect preview with the same exclusions does not re-send turn_off and unicasts effects.
    transport.clear()
    turn_off.clear()
    await _ok(
        admin,
        "preview_effect",
        zone_id=ZONE_ID,
        base="candle",
        brightness=60,
        speed=0.5,
        kelvin=2200,
        excluded_lights=["light.lamp_02", "light.lamp_03"],
    )
    assert not turn_off
    assert not transport.signify_group_commands
    effect_ieees = {ieee for ieee, _, _, _ in transport.signify_commands}
    assert lamp(2).ieee not in effect_ieees
    assert lamp(3).ieee not in effect_ieees

    # Ending preview restores lamp 1, lamp 3 (back on), and lamp 4, never untouched lamp 2.
    turn_on.clear()
    turn_off.clear()
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    restored = {call.data[ATTR_ENTITY_ID] for call in (*turn_on, *turn_off)}
    assert restored == {"light.lamp_01", "light.lamp_03", "light.lamp_04"}

    # Initial preview when an excluded lamp starts ON turns it OFF immediately and restores ON.
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 120})
    turn_on.clear()
    turn_off.clear()
    await _ok(
        admin,
        "preview_palette",
        zone_id=ZONE_ID,
        colors=COLORS_TWO,
        excluded_lights=["light.lamp_02"],
    )
    assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: "light.lamp_02"}]
    assert manager._previews.snapshots[ZONE_ID].off_previewed_ieees == {lamp(2).ieee}
    turn_on.clear()
    turn_off.clear()
    await _ok(admin, "end_preview", zone_id=ZONE_ID, restore=True)
    assert "light.lamp_02" in {call.data[ATTR_ENTITY_ID] for call in turn_on}
