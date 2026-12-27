"""Tests for custom shared 24-hour smart scenes and apply-to-all-zones backend support."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import websocket_api
from homeassistant.const import STATE_OFF
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.scenic_zha.builtin import SMART_SCENES, STANDARD_SCENES
from custom_components.scenic_zha.const import (
    CONF_ZONES,
    DOMAIN,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from custom_components.scenic_zha.dashboard import (
    ERR_INVALID,
    ERR_NAME_TAKEN,
    ERR_SCENE_IN_USE,
    ERR_TOO_MANY,
    MAX_CUSTOM_SMART_SCENES,
)
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.manager import (
    SAVE_DELAY,
    STORE_KEY_CUSTOM_SMART_SCENES,
    ScenicZhaManager,
    _parse_custom_smart_scenes,
)
from custom_components.scenic_zha.models import (
    MAX_NAME_LENGTH,
    MAX_SMART_SCENE_SLOTS,
    MIN_SMART_SCENE_SLOTS,
    CapturedScene,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.scenic_zha.protocol import CMD_REMOVE_SCENE, remove_scene_payload

from .common import (
    BASIC_SLOTS,
    FakeTransport,
    TimedEvent,
    capture_signal,
    gated_group_command,
    stored_data,
    ws_code as _code,
    ws_drain,
    ws_error as _error,
    ws_ok as _ok,
    ws_send as _send,
)
from .conftest import GROUP, ZONE_ID

SOLAR_SLOTS = [
    {"kind": "time", "scene_key": "nightlight", "hour": 0, "minute": 0},
    {"kind": "sunrise", "scene_key": "energize", "offset_minutes": -30},
    {"kind": "sunrise", "scene_key": "read", "offset_minutes": 0},
    {"kind": "sunset", "scene_key": "custom:a", "offset_minutes": 45},
    {"kind": "time", "scene_key": "dimmed", "hour": 22, "minute": 30},
]


# ---- Storage tests ----------------------------------------------------------


async def test_storage_load_save_and_malformed_custom_smart_scenes_filtered(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Custom smart scenes persist under smart_scenes and malformed entries are skipped."""
    valid_a = {
        "key": "smart:valid_a",
        "name": "Weekday Flow",
        "transition": 90,
        "slots": [
            {"kind": "time", "scene_key": "relax", "hour": 7, "minute": 30},
            {"kind": "sunset", "scene_key": "dimmed", "offset_minutes": -15},
            {"kind": "time", "scene_key": "nightlight", "hour": 22, "minute": 0},
        ],
    }
    too_many_slots = [
        {"kind": "time", "scene_key": "relax", "hour": idx // 2, "minute": 30 * (idx % 2)}
        for idx in range(MAX_SMART_SCENE_SLOTS + 1)
    ]
    bad_items: list[Any] = [
        "not-a-dict",
        {**valid_a, "key": "not_smart"},
        {**valid_a, "key": "smart:"},
        {**valid_a, "key": "natural_light"},
        {**valid_a, "key": "relax"},
        {**valid_a, "key": "candle"},
        {**valid_a, "key": "smart:empty_name", "name": "   "},
        {**valid_a, "key": "smart:over_long_name", "name": "x" * (MAX_NAME_LENGTH + 1)},
        {**valid_a, "name": "Duplicate Key"},
        {**valid_a, "key": "smart:dup_name", "name": "weekday flow"},
        {**valid_a, "key": "smart:non_str_name", "name": 99},
        {
            **valid_a,
            "key": "smart:one_slot",
            "slots": [{"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0}],
        },
        {**valid_a, "key": "smart:too_many", "slots": too_many_slots},
        {
            **valid_a,
            "key": "smart:no_fixed",
            "slots": [
                {"kind": "sunrise", "scene_key": "energize"},
                {"kind": "sunset", "scene_key": "relax"},
            ],
        },
        {
            **valid_a,
            "key": "smart:dup_time",
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 8, "minute": 0},
            ],
        },
        {
            **valid_a,
            "key": "smart:dup_solar",
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "sunrise", "scene_key": "energize", "offset_minutes": 10},
                {"kind": "sunrise", "scene_key": "read", "offset_minutes": 10},
            ],
        },
        {
            **valid_a,
            "key": "smart:non_ascending",
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 20, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 8, "minute": 0},
            ],
        },
        {**valid_a, "key": "smart:neg_transition", "transition": -1},
        {**valid_a, "key": "smart:huge_transition", "transition": 1801},
        {**valid_a, "key": "smart:bool_transition", "transition": True},
        {
            **valid_a,
            "key": "smart:gap_too_small",
            "transition": 600,
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 8, "minute": 10},
            ],
        },
        {
            **valid_a,
            "key": "smart:bool_hour",
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": True, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 20, "minute": 0},
            ],
        },
        {
            **valid_a,
            "key": "smart:missing_hour",
            "slots": [
                {"kind": "time", "scene_key": "relax", "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 20, "minute": 0},
            ],
        },
        {
            **valid_a,
            "key": "smart:bad_offset",
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "sunrise", "scene_key": "read", "offset_minutes": 721},
            ],
        },
    ]

    hass_storage[DOMAIN] = stored_data({STORE_KEY_CUSTOM_SMART_SCENES: [valid_a, *bad_items]})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    manager: ScenicZhaManager = entry.runtime_data
    assert list(manager.custom_smart_scenes) == ["smart:valid_a"]
    assert manager.custom_smart_scenes["smart:valid_a"].name == "Weekday Flow"
    assert manager.resolve_scene_kind(None, "smart:valid_a") is SceneKind.SMART
    assert manager.scene_label(None, "smart:valid_a") == "Weekday Flow"

    saved = manager._data_to_save()
    assert STORE_KEY_CUSTOM_SMART_SCENES in saved
    assert saved[STORE_KEY_CUSTOM_SMART_SCENES] == [valid_a]
    assert (STORAGE_VERSION, STORAGE_MINOR_VERSION) == (1, 2)

    # Removing all custom smart scenes omits smart_scenes from saved store payload.
    await manager.async_delete_custom_smart_scene("smart:valid_a")
    assert STORE_KEY_CUSTOM_SMART_SCENES not in manager._data_to_save()

    # Load-time parser enforces MAX_CUSTOM_SMART_SCENES cap and deduplicates keys & names.
    capped = _parse_custom_smart_scenes(
        [
            {
                "key": f"smart:cap_{idx}",
                "name": f"Cap {idx}",
                "transition": 0,
                "slots": BASIC_SLOTS,
            }
            for idx in range(MAX_CUSTOM_SMART_SCENES + 5)
        ]
    )
    assert len(capped) == MAX_CUSTOM_SMART_SCENES
    deduped = _parse_custom_smart_scenes(
        [
            valid_a,
            {**valid_a, "name": "Should Not Replace"},
            {**valid_a, "key": "smart:other", "name": "WEEKDAY FLOW"},
        ]
    )
    assert list(deduped) == ["smart:valid_a"]
    assert deduped["smart:valid_a"].name == "Weekday Flow"


# ---- Websocket create / edit / delete + wire payload tests ------------------


async def _verify_smart_scene_reload_and_delete(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    admin: Any,
    reader: Any,
    freezer: FrozenDateTimeFactory,
    scene_key: str,
    scene_entity_id: str,
) -> None:
    """Persist across reload, verify rename-only noop, and delete active custom smart scene."""
    freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert scene_key in loaded.options[CONF_ZONES][0]["smart_scenes"]
    assert [
        item["key"] for item in hass_storage[DOMAIN]["data"][STORE_KEY_CUSTOM_SMART_SCENES]
    ] == [scene_key]

    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    reloaded: ScenicZhaManager = loaded.runtime_data
    assert scene_key in reloaded.custom_smart_scenes
    assert reloaded.custom_smart_scenes[scene_key].name == "Daylight Custom"
    assert scene_key in reloaded.zones[ZONE_ID].smart_scenes
    assert (
        entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{scene_key}") is not None
    )

    await reloaded.async_activate(ZONE_ID, scene_key)
    assert reloaded.zone_record(ZONE_ID).active_key == scene_key
    assert ZONE_ID in reloaded._smart_scenes._unsub_timers
    transport.clear()
    await _ok(
        admin,
        "save_smart_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Daylight Renamed",
        slots=BASIC_SLOTS,
    )
    assert not transport.sent
    await ws_drain(reader)

    assert await _ok(admin, "delete_smart_scene", zone_id=ZONE_ID, scene_key=scene_key) is None
    await hass.async_block_till_done()
    assert scene_key not in reloaded.custom_smart_scenes
    assert scene_key not in reloaded.zones[ZONE_ID].smart_scenes
    assert reloaded.zone_record(ZONE_ID).active_key is None
    assert ZONE_ID not in reloaded._smart_scenes._unsub_timers
    assert scene_key not in reloaded.dashboard_layouts[ZONE_ID]["order"]
    assert entity_registry.async_get(scene_entity_id) is None
    assert scene_key not in {s["key"] for s in (await ws_drain(reader))[-1]["zone_scenes"][ZONE_ID]}

    freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert STORE_KEY_CUSTOM_SMART_SCENES not in hass_storage[DOMAIN]["data"]
    assert scene_key not in loaded.options[CONF_ZONES][0].get("smart_scenes", [])
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert scene_key not in loaded.runtime_data.custom_smart_scenes


async def test_save_edit_delete_and_persist_smart_scene_lifecycle(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Create/edit/persist/reload/delete custom 24hr scenes updates entities, runners, and WS."""
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager: ScenicZhaManager = loaded.runtime_data
    manager.set_dashboard_layout(ZONE_ID, {"order": ["relax", "bright"]})

    admin = ws_clients["admin"]
    reader = ws_clients["reader"]
    await _ok(reader, "subscribe")
    await reader.receive_json()

    scene_key = (
        await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            name="  Morning to Dusk  ",
            slots=SOLAR_SLOTS,
            transition=120,
        )
    )["scene_key"]
    assert scene_key.startswith("smart:")
    await hass.async_block_till_done()

    assert loaded.runtime_data is manager
    assert scene_key in manager.zones[ZONE_ID].smart_scenes
    assert manager.dashboard_layouts[ZONE_ID] == {"order": ["relax", "bright", scene_key]}
    assert (
        await _code(
            admin, "save_smart_scene", zone_id=ZONE_ID, name="morning to dusk", slots=BASIC_SLOTS
        )
        == ERR_NAME_TAKEN
    )

    scene_entity_id = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_{scene_key}"
    )
    assert scene_entity_id is not None
    entity_state = hass.states.get(scene_entity_id)
    assert entity_state is not None
    assert entity_state.attributes["friendly_name"].endswith("Morning to Dusk")

    last_event = (await ws_drain(reader))[-1]
    assert last_event["smart_slots"][ZONE_ID][scene_key]["slot_key"] == "read"
    sub_scenes = {s["key"]: s for s in last_event["zone_scenes"][ZONE_ID]}
    assert sub_scenes[scene_key]["source"] == "custom"
    assert sub_scenes[scene_key]["transition"] == 120
    assert sub_scenes[scene_key]["slots"] == SOLAR_SLOTS

    assert await _ok(
        admin,
        "save_smart_scene",
        zone_id=ZONE_ID,
        scene_key=scene_key,
        name="Daylight Custom",
        slots=BASIC_SLOTS,
    ) == {"scene_key": scene_key}
    await hass.async_block_till_done()
    assert manager.custom_smart_scenes[scene_key].transition == 120
    assert manager.custom_smart_scenes[scene_key].name == "Daylight Custom"
    renamed_state = hass.states.get(scene_entity_id)
    assert renamed_state is not None
    assert renamed_state.attributes["friendly_name"].endswith("Daylight Custom")

    await _verify_smart_scene_reload_and_delete(
        hass,
        hass_storage,
        loaded,
        entity_registry,
        transport,
        admin,
        reader,
        freezer,
        scene_key,
        scene_entity_id,
    )


async def test_config_and_library_wire_payloads_for_smart_and_standard_scenes(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """config and library expose smart source/slots/transition, solar zero offset, standard xy."""
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    admin = ws_clients["admin"]

    scene_key = (
        await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            name="Solar Rhythm",
            slots=SOLAR_SLOTS,
            transition=120,
        )
    )["scene_key"]

    cfg_reply = await _ok(admin, "config")
    cfg_scenes = {s["key"]: s for s in cfg_reply["zones"][0]["scenes"]}
    assert cfg_scenes[scene_key]["source"] == "custom"
    assert cfg_scenes[scene_key]["transition"] == 120
    assert cfg_scenes[scene_key]["slots"] == SOLAR_SLOTS
    assert cfg_scenes[scene_key]["slots"][2] == {
        "kind": "sunrise",
        "scene_key": "read",
        "offset_minutes": 0,
    }
    assert cfg_scenes["nightlight"]["xy_colors"] == [
        [STANDARD_SCENES["nightlight"].xy[0], STANDARD_SCENES["nightlight"].xy[1]]
    ]
    assert cfg_scenes["rest"]["xy_colors"] == [
        [STANDARD_SCENES["rest"].xy[0], STANDARD_SCENES["rest"].xy[1]]
    ]
    assert "xy_colors" not in cfg_scenes["relax"]

    lib_reply = await _ok(admin, "library", zone_id=ZONE_ID)
    lib_scenes = {s["key"]: s for s in lib_reply["scenes"]}
    assert lib_scenes["natural_light"]["source"] == "builtin"
    assert lib_scenes["natural_light"]["transition"] == SMART_SCENES["natural_light"].transition
    assert all(
        "offset_minutes" in slot
        for slot in lib_scenes["natural_light"]["slots"]
        if slot["kind"] in ("sunrise", "sunset")
    )
    assert lib_scenes[scene_key]["source"] == "custom"
    assert lib_scenes[scene_key]["slots"] == SOLAR_SLOTS
    assert lib_scenes["nightlight"]["xy_colors"] == [
        [STANDARD_SCENES["nightlight"].xy[0], STANDARD_SCENES["nightlight"].xy[1]]
    ]


# ---- Validation & error paths -----------------------------------------------


async def test_save_and_delete_smart_scene_validation_errors(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """save_smart_scene and delete_smart_scene enforce all schema, slot, name, and cap rules."""
    admin = ws_clients["admin"]
    manager: ScenicZhaManager = loaded.runtime_data
    manager.zones[ZONE_ID].captured_scenes.append(
        CapturedScene("captured:local", "Local", 0x20, {})
    )

    # Unknown zone -> not_found.
    assert (
        await _code(admin, "save_smart_scene", zone_id="999999", name="Valid", slots=BASIC_SLOTS)
        == websocket_api.ERR_NOT_FOUND
    )

    # Unknown or built-in scene_key on edit & delete -> not_found.
    for bad_key in ("smart:missing", "natural_light"):
        assert (
            await _code(
                admin,
                "save_smart_scene",
                zone_id=ZONE_ID,
                scene_key=bad_key,
                name="Valid",
                slots=BASIC_SLOTS,
            )
            == websocket_api.ERR_NOT_FOUND
        )
        assert (
            await _code(admin, "delete_smart_scene", zone_id=ZONE_ID, scene_key=bad_key)
            == websocket_api.ERR_NOT_FOUND
        )

    # Empty trimmed name -> invalid.
    assert (
        await _code(admin, "save_smart_scene", zone_id=ZONE_ID, name="   ", slots=BASIC_SLOTS)
        == ERR_INVALID
    )

    # Name collisions -> name_taken.
    for taken_name in ("Natural light", "Relax", "Candle", "custom:a", "Local"):
        assert (
            await _code(
                admin, "save_smart_scene", zone_id=ZONE_ID, name=taken_name, slots=BASIC_SLOTS
            )
            == ERR_NAME_TAKEN
        ), taken_name

    # Slot rule violations -> invalid.
    def _pair(first: dict[str, Any], second: dict[str, Any]) -> list[dict[str, Any]]:
        return [first, second]

    def _slot(key: str, hour: int, minute: int) -> dict[str, Any]:
        return {"kind": "time", "scene_key": key, "hour": hour, "minute": minute}

    t8 = _slot("relax", 8, 0)
    t20 = _slot("read", 20, 0)
    sunrise = {"kind": "sunrise", "scene_key": "energize"}
    sunset = {"kind": "sunset", "scene_key": "relax"}
    bad_slot_cases: list[tuple[list[dict[str, Any]], int]] = [
        (_pair(sunrise, sunset), 60),
        (_pair(_slot("captured:local", 8, 0), t20), 60),
        (_pair(_slot("candle", 8, 0), t20), 60),
        (_pair(_slot("natural_light", 8, 0), t20), 60),
        (_pair(_slot("no_such_scene", 8, 0), t20), 60),
        (_pair({"kind": "time", "scene_key": "relax", "hour": 8}, t20), 60),
        (_pair(t8, _slot("read", 8, 0)), 60),
        ([t8, sunrise, {"kind": "sunrise", "scene_key": "read", "offset_minutes": 0}], 60),
        (_pair(_slot("relax", 20, 0), _slot("read", 8, 0)), 60),
        (_pair(t8, _slot("read", 8, 10)), 600),
        (_pair(_slot("relax", 0, 5), _slot("read", 23, 50)), 900),
    ]
    for slots, transition in bad_slot_cases:
        assert (
            await _code(
                admin,
                "save_smart_scene",
                zone_id=ZONE_ID,
                name="Bad Case",
                slots=slots,
                transition=transition,
            )
            == ERR_INVALID
        ), (slots, transition)

    # Schema violations -> invalid_format.
    schema_bad: list[dict[str, Any]] = [
        {"slots": BASIC_SLOTS[: MIN_SMART_SCENE_SLOTS - 1]},
        {
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": i % 24, "minute": i // 24}
                for i in range(MAX_SMART_SCENE_SLOTS + 1)
            ]
        },
        {"slots": BASIC_SLOTS, "transition": -1},
        {"slots": BASIC_SLOTS, "transition": 1801},
        {"slots": BASIC_SLOTS, "transition": True},
        {"slots": _pair({"kind": "time", "scene_key": "relax", "hour": 24, "minute": 0}, t20)},
        {"slots": _pair(t8, {"kind": "sunrise", "scene_key": "read", "offset_minutes": -721})},
    ]
    for extra in schema_bad:
        assert (
            await _code(admin, "save_smart_scene", zone_id=ZONE_ID, name="Schema Bad", **extra)
            == websocket_api.ERR_INVALID_FORMAT
        ), extra

    # MAX_CUSTOM_SMART_SCENES blocks creation while still allowing edits.
    first_key = (
        await _ok(
            admin, "save_smart_scene", zone_id=ZONE_ID, name="First Custom", slots=BASIC_SLOTS
        )
    )["scene_key"]

    with patch("custom_components.scenic_zha.dashboard.MAX_CUSTOM_SMART_SCENES", 1):
        assert (
            await _code(
                admin, "save_smart_scene", zone_id=ZONE_ID, name="Second Custom", slots=BASIC_SLOTS
            )
            == ERR_TOO_MANY
        )

        # Editing the existing one keeping its own name still succeeds.
        await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            scene_key=first_key,
            name="First Custom",
            slots=BASIC_SLOTS,
            transition=30,
        )


# ---- Palette-in-use deletion guard ------------------------------------------


async def test_palette_used_in_custom_smart_scene_cannot_be_deleted(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Deleting a custom palette referenced by any custom smart scene returns scene_in_use."""
    admin = ws_clients["admin"]
    manager: ScenicZhaManager = loaded.runtime_data

    smart_key = (
        await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            name="Palette Flow",
            slots=[
                {"kind": "time", "scene_key": "custom:a", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "nightlight", "hour": 22, "minute": 0},
            ],
        )
    )["scene_key"]

    # Even if unassigned from all zones, custom smart scene still protects the palette.
    manager.zones[ZONE_ID].smart_scenes = []
    assert (
        await _code(admin, "delete_palette", zone_id=ZONE_ID, palette_id="custom:a")
        == ERR_SCENE_IN_USE
    )
    assert "custom:a" in manager.palettes

    # Deleting the custom smart scene lifts the guard.
    await _ok(admin, "delete_smart_scene", zone_id=ZONE_ID, scene_key=smart_key)

    await _ok(admin, "delete_palette", zone_id=ZONE_ID, palette_id="custom:a")
    assert "custom:a" not in manager.palettes


# ---- Multi-zone permissions, orphan guard, and apply_to_all_zones -----------


# ---- Live reschedule on active zone edit (including lamp failure tolerance) -


async def test_edit_active_custom_smart_scene_reschedules_and_tolerates_lamp_errors(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Editing an active custom smart scene live-updates slot, re-arms timer, tolerates errors."""
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    manager: ScenicZhaManager = loaded.runtime_data
    admin = ws_clients["admin"]

    smart_key = (
        await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            name="Live Schedule",
            slots=[
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "nightlight", "hour": 20, "minute": 0},
            ],
            transition=60,
        )
    )["scene_key"]

    await manager.async_activate(ZONE_ID, smart_key)
    assert manager.zone_record(ZONE_ID).active_key == smart_key
    assert manager.zone_record(ZONE_ID).smart_slot_scene == "relax"
    assert manager.next_smart_slot_boundary() == datetime(2026, 4, 15, 19, 59, tzinfo=UTC)

    slot_signals = capture_signal(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID))

    # Edit current slot relax -> energize and move next boundary to 18:00 (transition 120s).
    await _ok(
        admin,
        "save_smart_scene",
        zone_id=ZONE_ID,
        scene_key=smart_key,
        name="Live Schedule",
        slots=[
            {"kind": "time", "scene_key": "energize", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "dimmed", "hour": 18, "minute": 0},
        ],
        transition=120,
    )
    await hass.async_block_till_done()

    assert manager.zone_record(ZONE_ID).smart_slot_scene == "energize"
    assert slot_signals == ["energize"]
    assert manager.next_smart_slot_boundary() == datetime(2026, 4, 15, 17, 58, tzinfo=UTC)

    # Advance to the new 17:58 boundary -> timer fires and transitions to dimmed.
    freezer.move_to(datetime(2026, 4, 15, 17, 58, tzinfo=UTC))
    async_fire_time_changed(hass, datetime(2026, 4, 15, 17, 58, tzinfo=UTC))
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).smart_slot_scene == "dimmed"

    # Now simulate a Zigbee lamp send failure while editing the active slot -> save succeeds!
    with patch.object(transport, "async_group_command", side_effect=TransportError("mesh offline")):
        assert await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            scene_key=smart_key,
            name="Live Schedule Resilient",
            slots=[
                {"kind": "time", "scene_key": "energize", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "bright", "hour": 17, "minute": 0},
            ],
            transition=60,
        ) == {"scene_key": smart_key}

    # Schedule was saved and boundary timer remains armed for next morning's 07:59 boundary.
    assert manager.custom_smart_scenes[smart_key].name == "Live Schedule Resilient"
    assert ZONE_ID in manager._smart_scenes._unsub_timers
    assert manager.next_smart_slot_boundary() == datetime(
        2026, 4, 15, 17, 58, tzinfo=UTC
    ) + timedelta(hours=14, minutes=1)


# ---- Zone operations & room reset --------


async def test_set_and_reset_zone_scenes_with_custom_smart_scenes(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
) -> None:
    """Custom smart scenes partition cleanly and stay in the shared library on room reset."""
    manager: ScenicZhaManager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    admin = ws_clients["admin"]

    first = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Zebra Day",
        slots=[
            {"kind": "time", "scene_key": "concentrate", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "rest", "hour": 21, "minute": 0},
        ],
    )
    second = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Alpha Day",
        slots=BASIC_SLOTS,
    )
    assert _error(first) is None
    assert _error(second) is None
    z_key = first["result"]["scene_key"]
    a_key = second["result"]["scene_key"]

    # set_zone_scenes partitions custom smart scenes sorted by name into zone.smart_scenes only.
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=[z_key, a_key, "custom:a"])
    assert zone.smart_scenes == [a_key, z_key]
    assert zone.standard_scenes == []
    assert zone.palettes == ["custom:a"]

    # Resetting restores room scenes to defaults while keeping custom scenes in the library.
    await manager.async_reset_zone_scenes(ZONE_ID)
    assert zone.smart_scenes == ["natural_light"]
    assert zone.palettes == []
    assert a_key in manager.custom_smart_scenes
    assert z_key in manager.custom_smart_scenes
    assert "custom:a" in manager.palettes


# ---- Regression & mutant-pinning tests (Round 2) ----------------------------


@pytest.mark.parametrize(
    ("method", "msg"),
    [
        (
            "async_save_custom_smart_scene",
            lambda key: {
                "type": f"{DOMAIN}/save_smart_scene",
                "scene_key": key,
                "name": "Race",
                "slots": [
                    {"kind": "time", "scene_key": "energize", "hour": 8, "minute": 0},
                    {"kind": "time", "scene_key": "dimmed", "hour": 12, "minute": 0},
                ],
                "transition": 0,
            },
        ),
        (
            "async_delete_custom_smart_scene",
            lambda key: {"type": f"{DOMAIN}/delete_smart_scene", "scene_key": key},
        ),
        (
            "async_set_zone_scenes",
            lambda _key: {"type": f"{DOMAIN}/set_zone_scenes", "scenes": ["bright"]},
        ),
    ],
    ids=["edit", "delete", "set_zone_scenes"],
)
async def test_change_waits_for_inflight_activation(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
    method: str,
    msg: Callable[[str], dict[str, Any]],
) -> None:
    """Editing, deleting or unoffering a custom smart scene waits for its start to end."""
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    manager: ScenicZhaManager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    admin = ws_clients["admin"]

    key = (await _ok(admin, "save_smart_scene", zone_id=ZONE_ID, name="Race", slots=BASIC_SLOTS))[
        "scene_key"
    ]
    changing = TimedEvent()
    real_change = getattr(manager, method)

    async def tracked_change(*args: Any, **kwargs: Any) -> None:
        changing.set()
        await real_change(*args, **kwargs)

    with patch.object(manager, method, side_effect=tracked_change):
        async with gated_group_command(transport) as (entered, gate):
            act_task = hass.async_create_task(manager.async_activate(ZONE_ID, key))
            await entered.wait()
            change = hass.async_create_task(_send(admin, zone_id=ZONE_ID, **msg(key)))
            await changing.wait()
            await asyncio.sleep(0)
            assert manager._locks[ZONE_ID].locked()
            assert not change.done()
            record = manager.zone_record(ZONE_ID)
            assert (record.active_key, record.smart_slot_scene) == (None, None)
            assert key in zone.smart_scenes
            # the library entry goes at once; the room's waits for the lock
            deleting = method == "async_delete_custom_smart_scene"
            assert (key in manager.custom_smart_scenes) is not deleting
            gate.set()
            await act_task
            assert _error(await change) is None

    await hass.async_block_till_done()
    record = manager.zone_record(ZONE_ID)
    if method == "async_save_custom_smart_scene":
        # the edit updates the slot and the boundary of the start that ended
        assert (record.active_key, record.smart_slot_scene) == (key, "energize")
        assert manager.next_smart_slot_boundary() == datetime(2026, 4, 15, 12, 0, tzinfo=UTC)
        freezer.move_to(datetime(2026, 4, 15, 12, 0, 1, tzinfo=UTC))
        async_fire_time_changed(hass, datetime(2026, 4, 15, 12, 0, 1, tzinfo=UTC))
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "dimmed"
    else:
        # no zombie record or timer is left
        assert key not in zone.smart_scenes
        assert (key in manager.custom_smart_scenes) is not deleting
        assert record.active_key is None
        assert ZONE_ID not in manager._smart_scenes._unsub_timers


async def test_transport_scene_id_protection(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
) -> None:
    """Scene cleanup on lamps respects scene ids used by custom smart scenes."""
    admin = ws_clients["admin"]
    manager: ScenicZhaManager = loaded.runtime_data
    # Create custom smart scene using standard scenes `concentrate` and `rest` + palette `custom:b`.
    key = (
        await _ok(
            admin,
            "save_smart_scene",
            zone_id=ZONE_ID,
            name="Scene ID Guard",
            slots=[
                {"kind": "time", "scene_key": "concentrate", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "rest", "hour": 16, "minute": 0},
                {"kind": "time", "scene_key": "custom:b", "hour": 22, "minute": 0},
            ],
        )
    )["scene_key"]

    # Attach both standard scenes + bright + custom smart scene first.
    await _ok(
        admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=[key, "concentrate", "rest", "bright"]
    )

    # Dropping concentrate/rest/bright while keeping `key` must remove ONLY bright.
    transport.clear()
    await _ok(admin, "set_zone_scenes", zone_id=ZONE_ID, scenes=[key])
    remove_payloads = {payload for _, cmd, payload in transport.requests if cmd == CMD_REMOVE_SCENE}
    assert remove_scene_payload(GROUP, STANDARD_SCENES["bright"].scene_id) in remove_payloads
    assert (
        remove_scene_payload(GROUP, STANDARD_SCENES["concentrate"].scene_id) not in remove_payloads
    )
    assert remove_scene_payload(GROUP, STANDARD_SCENES["rest"].scene_id) not in remove_payloads

    # Now drop `key` -> concentrate and rest MUST be removed from lamps.
    transport.clear()
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])
    await hass.async_block_till_done()
    remove_payloads_cf2 = {
        payload for _, cmd, payload in transport.requests if cmd == CMD_REMOVE_SCENE
    }
    assert (
        remove_scene_payload(GROUP, STANDARD_SCENES["concentrate"].scene_id) in remove_payloads_cf2
    )
    assert remove_scene_payload(GROUP, STANDARD_SCENES["rest"].scene_id) in remove_payloads_cf2


async def test_refresh_off_zone_clears_and_unload_under_lock_skips_dispatch(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    ws_clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Off zone clears missing smart slot; unload under lock skips post-lock dispatches."""
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    manager: ScenicZhaManager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    admin = ws_clients["admin"]

    key = (await _ok(admin, "save_smart_scene", zone_id=ZONE_ID, name="Guard", slots=BASIC_SLOTS))[
        "scene_key"
    ]
    await manager.async_activate(ZONE_ID, key)
    record = manager.zone_record(ZONE_ID)
    for entity_id in ("light.lamp_01", "light.lamp_02"):
        hass.states.async_set(entity_id, STATE_OFF)
    record.active_key = key
    record.active_kind = SceneKind.SMART
    record.smart_slot_scene = None
    transport.clear()
    assert record.active_key == key
    async with manager._locks[ZONE_ID]:
        await manager._smart_scenes.async_refresh_zone_locked(zone, key)
    assert record.active_key is None
    assert transport.requests == []

    # Unloading while save/delete await the zone lock skips post-lock refresh and dispatches.
    record.active_key = key
    record.active_kind = SceneKind.SMART
    record.smart_slot_scene = "energize"
    updated = SmartSceneSchedule(
        key=key,
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "read", 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
        ),
        transition=60,
        name="Guard Edited",
    )
    dash_events = capture_signal(hass, SIGNAL_DASHBOARD_UPDATED)
    lib_events = capture_signal(hass, SIGNAL_LIBRARY_UPDATED)
    with patch.object(
        manager._smart_scenes,
        "async_refresh_zone_locked",
        wraps=manager._smart_scenes.async_refresh_zone_locked,
    ) as refresh_spy:
        async with manager._locks[ZONE_ID]:
            save_task = hass.async_create_task(
                manager.async_save_custom_smart_scene(ZONE_ID, updated)
            )
            delete_task = hass.async_create_task(manager.async_delete_custom_smart_scene(key))
            await asyncio.sleep(0)
            dash_count, lib_count = len(dash_events), len(lib_events)
            assert await hass.config_entries.async_unload(loaded.entry_id)
        await asyncio.gather(save_task, delete_task)

    assert refresh_spy.call_count == 0
    assert len(dash_events) == dash_count
    assert len(lib_events) == lib_count
    assert key in zone.smart_scenes
