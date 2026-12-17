"""Tests for custom shared 24-hour smart scenes and apply-to-all-zones backend support."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components import websocket_api
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.const import SERVICE_TURN_ON, STATE_OFF, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    MockUser,
    async_fire_time_changed,
    async_mock_service,
)
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.zha_scenes.builtin import SMART_SCENES, STANDARD_SCENES
from custom_components.zha_scenes.config_flow import CONF_PALETTES
from custom_components.zha_scenes.const import (
    CONF_ZONES,
    DOMAIN,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from custom_components.zha_scenes.dashboard import (
    ERR_INVALID,
    ERR_NAME_TAKEN,
    ERR_SCENE_IN_USE,
    ERR_TOO_MANY,
    MAX_CUSTOM_SMART_SCENES,
)
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.manager import (
    SAVE_DELAY,
    STORE_KEY_CUSTOM_SMART_SCENES,
    ZhaScenesManager,
    _parse_custom_smart_scenes,
    zone_stored_scene_ids,
)
from custom_components.zha_scenes.models import (
    MAX_NAME_LENGTH,
    MAX_SMART_SCENE_SLOTS,
    MIN_SMART_SCENE_SLOTS,
    CapturedScene,
    Lamp,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
)
from custom_components.zha_scenes.protocol import CMD_REMOVE_SCENE, remove_scene_payload

from .common import (
    FakeTransport,
    fake_astral,
    lamp,
    palette,
    stored_data,
    ws_error as _error,
    ws_send as _send,
    ws_token as _token,
)
from .conftest import GROUP, INTEGRATION, ZONE_ID

GROUP_TWO = 0xDD93
ZONE_TWO_ID = str(GROUP_TWO)

BASIC_SLOTS = [
    {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
    {"kind": "time", "scene_key": "nightlight", "hour": 22, "minute": 0},
]

SOLAR_SLOTS = [
    {"kind": "time", "scene_key": "nightlight", "hour": 0, "minute": 0},
    {"kind": "sunrise", "scene_key": "energize", "offset_minutes": -30},
    {"kind": "sunrise", "scene_key": "read", "offset_minutes": 0},
    {"kind": "sunset", "scene_key": "custom:a", "offset_minutes": 45},
    {"kind": "time", "scene_key": "dimmed", "hour": 22, "minute": 30},
]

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
    await client.send_json_auto_id({"type": "ping"})
    while True:
        msg: dict[str, Any] = await client.receive_json()
        if msg["type"] == "pong":
            return events
        if msg["type"] == "event":
            events.append(msg["event"])


async def _setup_two_zones(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
) -> tuple[MockConfigEntry, list[Lamp], list[Lamp]]:
    """Set up an entry with two distinct ZHA group zones and separate member lamps."""
    hass.config.time_zone = "UTC"
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)

    zone1_lamps = [lamp(1), lamp(2)]
    zone2_lamps = [lamp(5), lamp(6)]
    by_group = {GROUP: zone1_lamps, GROUP_TWO: zone2_lamps}

    for gid, slug, title in (
        (GROUP, "zone_one", "Zone One"),
        (GROUP_TWO, "zone_two", "Zone Two"),
    ):
        dev = device_registry.async_get_or_create(
            config_entry_id=zha_entry.entry_id,
            identifiers={("zha", f"{gid:04x}")},
            name=title,
        )
        entity_registry.async_get_or_create(
            "light",
            "zha",
            f"light_zha_group_0x{gid:04x}",
            suggested_object_id=slug,
            config_entry=zha_entry,
            device_id=dev.id,
        )

    def zone_lamps(
        hass_arg: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
    ) -> list[Lamp]:
        members = by_group.get(zone.group_id or 0, [])
        if include_unavailable:
            return members
        return [
            member
            for member in members
            if (state := hass_arg.states.get(member.entity_id)) is None
            or state.state != STATE_UNAVAILABLE
        ]

    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_one",
                    "clusters": [],
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["relax", "bright"],
                    "palettes": ["custom:a"],
                },
                {
                    "group_id": GROUP_TWO,
                    "entity_id": "light.zone_two",
                    "clusters": [],
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["relax", "bright"],
                    "palettes": [],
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
        patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        entry.runtime_data.async_update_palettes([palette("custom:a", name="Warm Glow")])
        await hass.async_block_till_done()
    return entry, zone1_lamps, zone2_lamps


# ---- Model & storage tests --------------------------------------------------


def test_smart_scene_schedule_name_roundtrip_and_zone_from_dict() -> None:
    """SmartSceneSchedule omits empty name, persists non-empty name; ZoneConfig keeps smart:*."""
    unnamed = SmartSceneSchedule(
        "natural_light",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
        ),
    )
    assert "name" not in unnamed.to_dict()
    assert SmartSceneSchedule.from_dict(unnamed.to_dict()).name == ""
    assert SmartSceneSchedule.from_dict({**unnamed.to_dict(), "name": 123}).name == ""

    named = SmartSceneSchedule(
        "smart:workday",
        unnamed.slots,
        transition=120,
        name="Workday",
    )
    serialized = named.to_dict()
    assert serialized["name"] == "Workday"
    assert SmartSceneSchedule.from_dict(serialized) == named

    zone = ZoneConfig.from_dict(
        {
            "group_id": GROUP,
            "entity_id": "light.zone_group",
            "smart_scenes": ["natural_light", "smart:workday", "smart:", "bogus", 42],
        }
    )
    assert zone.smart_scenes == ["natural_light", "smart:workday"]


async def test_storage_load_save_and_malformed_custom_smart_scenes_filtered(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Custom smart scenes persist under fork_smart_scenes and malformed entries are skipped."""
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

    manager: ZhaScenesManager = entry.runtime_data
    assert list(manager.custom_smart_scenes) == ["smart:valid_a"]
    assert manager.custom_smart_scenes["smart:valid_a"].name == "Weekday Flow"
    assert manager.resolve_scene_kind(None, "smart:valid_a") is SceneKind.SMART
    assert manager.scene_label(None, "smart:valid_a") == "Weekday Flow"

    saved = manager._data_to_save()
    assert STORE_KEY_CUSTOM_SMART_SCENES in saved
    assert saved[STORE_KEY_CUSTOM_SMART_SCENES] == [valid_a]
    assert (STORAGE_VERSION, STORAGE_MINOR_VERSION) == (1, 2)

    # Removing all custom smart scenes omits fork_smart_scenes from saved store payload.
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


async def test_save_edit_delete_smart_scene_lifecycle(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Create/edit/delete custom 24hr scenes updates entities, layouts, and subscribe live."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    manager: ZhaScenesManager = loaded.runtime_data
    manager.set_dashboard_layout(
        ZONE_ID,
        {"order": ["relax", "bright"], "hidden": ["read"], "more": ["bright"]},
    )

    admin = clients["admin"]
    reader = clients["reader"]

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        sub_reply = await _send(reader, type=f"{DOMAIN}/subscribe")
        assert _error(sub_reply) is None
        await reader.receive_json()

        create = await _send(
            clients["user"],
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="  Morning to Dusk  ",
            slots=SOLAR_SLOTS,
            transition=120,
        )
        assert _error(create) is None
        scene_key = create["result"]["scene_key"]
        assert scene_key.startswith("smart:")
        await hass.async_block_till_done()

        assert loaded.runtime_data is manager
        assert scene_key in manager.zones[ZONE_ID].smart_scenes
        assert manager.dashboard_layouts[ZONE_ID] == {
            "order": ["relax", scene_key, "bright"],
            "hidden": ["read"],
            "more": ["bright"],
        }

        scene_entity_id = entity_registry.async_get_entity_id(
            "scene", DOMAIN, f"{GROUP:04x}_{scene_key}"
        )
        assert scene_entity_id is not None
        entity_state = hass.states.get(scene_entity_id)
        assert entity_state is not None
        assert entity_state.attributes["friendly_name"].endswith("Morning to Dusk")

        events = await _drain_events(reader)
        last_event = events[-1]
        assert last_event["smart_slots"][ZONE_ID][scene_key]["slot_key"] == "read"
        sub_scenes = {s["key"]: s for s in last_event["zone_scenes"][ZONE_ID]}
        assert sub_scenes[scene_key]["source"] == "custom"
        assert sub_scenes[scene_key]["transition"] == 120
        assert sub_scenes[scene_key]["slots"] == SOLAR_SLOTS

        # Edit without transition keeps existing transition and renames ZoneScene entity.
        edit = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            scene_key=scene_key,
            name="Daylight Custom",
            slots=BASIC_SLOTS,
        )
        assert _error(edit) is None
        assert edit["result"] == {"scene_key": scene_key}
        await hass.async_block_till_done()

        assert manager.custom_smart_scenes[scene_key].transition == 120
        assert manager.custom_smart_scenes[scene_key].name == "Daylight Custom"
        renamed_state = hass.states.get(scene_entity_id)
        assert renamed_state is not None
        assert renamed_state.attributes["friendly_name"].endswith("Daylight Custom")


async def test_delete_active_custom_smart_scene_stops_runner_and_clears_zone(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Deleting an active custom smart scene stops its runner, clears zone, layout and entity."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    manager: ZhaScenesManager = loaded.runtime_data
    manager.set_dashboard_layout(ZONE_ID, {"order": ["relax"], "hidden": []})
    admin = clients["admin"]
    reader = clients["reader"]

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        assert _error(await _send(reader, type=f"{DOMAIN}/subscribe")) is None
        await reader.receive_json()

        create = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Temp Rhythm",
            slots=BASIC_SLOTS,
        )
        assert _error(create) is None
        scene_key = create["result"]["scene_key"]
        await hass.async_block_till_done()
        await _drain_events(reader)

        scene_entity_id = entity_registry.async_get_entity_id(
            "scene", DOMAIN, f"{GROUP:04x}_{scene_key}"
        )
        assert scene_entity_id is not None

        await manager.async_activate(ZONE_ID, scene_key)
        assert manager.zone_record(ZONE_ID).active_key == scene_key
        assert ZONE_ID in manager._smart_scenes._unsub_timers

        delete = await _send(
            admin,
            type=f"{DOMAIN}/delete_smart_scene",
            zone_id=ZONE_ID,
            scene_key=scene_key,
        )
        assert _error(delete) is None
        assert delete["result"] is None
        await hass.async_block_till_done()

        assert scene_key not in manager.custom_smart_scenes
        assert scene_key not in manager.zones[ZONE_ID].smart_scenes
        assert manager.zone_record(ZONE_ID).active_key is None
        assert ZONE_ID not in manager._smart_scenes._unsub_timers
        assert scene_key not in manager.dashboard_layouts[ZONE_ID]["order"]
        assert entity_registry.async_get(scene_entity_id) is None

        events = await _drain_events(reader)
        assert scene_key not in {s["key"] for s in events[-1]["zone_scenes"][ZONE_ID]}


async def test_config_and_library_wire_payloads_for_smart_and_standard_scenes(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """config and library expose smart source/slots/transition, solar zero offset, standard xy."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    admin = clients["admin"]

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        create = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Solar Rhythm",
            slots=SOLAR_SLOTS,
            transition=120,
        )
        assert _error(create) is None
        scene_key = create["result"]["scene_key"]

        cfg_reply = await _send(admin, type=f"{DOMAIN}/config")
        assert _error(cfg_reply) is None
        cfg_scenes = {s["key"]: s for s in cfg_reply["result"]["zones"][0]["scenes"]}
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

        lib_reply = await _send(admin, type=f"{DOMAIN}/library", zone_id=ZONE_ID)
        assert _error(lib_reply) is None
        lib_scenes = {s["key"]: s for s in lib_reply["result"]["scenes"]}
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
    clients: dict[str, Any],
) -> None:
    """save_smart_scene and delete_smart_scene enforce all schema, slot, name, and cap rules."""
    admin = clients["admin"]
    manager: ZhaScenesManager = loaded.runtime_data
    manager.zones[ZONE_ID].captured_scenes.append(
        CapturedScene("captured:local", "Local", 0x20, {})
    )

    # Unknown zone -> not_found.
    reply = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id="999999",
        name="Valid",
        slots=BASIC_SLOTS,
    )
    assert _error(reply) == websocket_api.ERR_NOT_FOUND

    # Unknown or built-in scene_key on edit & delete -> not_found.
    for bad_key in ("smart:missing", "natural_light"):
        reply = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            scene_key=bad_key,
            name="Valid",
            slots=BASIC_SLOTS,
        )
        assert _error(reply) == websocket_api.ERR_NOT_FOUND
        del_reply = await _send(
            admin,
            type=f"{DOMAIN}/delete_smart_scene",
            zone_id=ZONE_ID,
            scene_key=bad_key,
        )
        assert _error(del_reply) == websocket_api.ERR_NOT_FOUND

    # Empty trimmed name -> invalid.
    reply = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="   ",
        slots=BASIC_SLOTS,
    )
    assert _error(reply) == ERR_INVALID

    # Name collisions -> name_taken.
    for taken_name in ("Natural light", "Relax", "Candle", "custom:a", "Local"):
        reply = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name=taken_name,
            slots=BASIC_SLOTS,
        )
        assert _error(reply) == ERR_NAME_TAKEN, taken_name

    # Slot rule violations -> invalid.
    bad_slot_cases: list[tuple[list[dict[str, Any]], int]] = [
        # Missing fixed TIME slot (solar only).
        (
            [
                {"kind": "sunrise", "scene_key": "energize"},
                {"kind": "sunset", "scene_key": "relax"},
            ],
            60,
        ),
        # Disallowed slot scene kinds: saved, effect, smart, unknown.
        (
            [
                {"kind": "time", "scene_key": "captured:local", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "relax", "hour": 20, "minute": 0},
            ],
            60,
        ),
        (
            [
                {"kind": "time", "scene_key": "candle", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "relax", "hour": 20, "minute": 0},
            ],
            60,
        ),
        (
            [
                {"kind": "time", "scene_key": "natural_light", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "relax", "hour": 20, "minute": 0},
            ],
            60,
        ),
        (
            [
                {"kind": "time", "scene_key": "no_such_scene", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "relax", "hour": 20, "minute": 0},
            ],
            60,
        ),
        # Missing hour/minute on fixed time slot.
        (
            [
                {"kind": "time", "scene_key": "relax", "hour": 8},
                {"kind": "time", "scene_key": "read", "hour": 20, "minute": 0},
            ],
            60,
        ),
        # Duplicate fixed time.
        (
            [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 8, "minute": 0},
            ],
            60,
        ),
        # Duplicate solar time key.
        (
            [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "sunrise", "scene_key": "energize"},
                {"kind": "sunrise", "scene_key": "read", "offset_minutes": 0},
            ],
            60,
        ),
        # Non-ascending fixed slots.
        (
            [
                {"kind": "time", "scene_key": "relax", "hour": 20, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 8, "minute": 0},
            ],
            60,
        ),
        # Transition >= smallest fixed gap (10 min = 600s).
        (
            [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 8, "minute": 10},
            ],
            600,
        ),
        # Transition >= wraparound midnight gap (15 min = 900s).
        (
            [
                {"kind": "time", "scene_key": "relax", "hour": 0, "minute": 5},
                {"kind": "time", "scene_key": "read", "hour": 23, "minute": 50},
            ],
            900,
        ),
    ]
    for slots, transition in bad_slot_cases:
        reply = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Bad Case",
            slots=slots,
            transition=transition,
        )
        assert _error(reply) == ERR_INVALID, (slots, transition)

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
        {
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 24, "minute": 0},
                {"kind": "time", "scene_key": "read", "hour": 20, "minute": 0},
            ]
        },
        {
            "slots": [
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "sunrise", "scene_key": "read", "offset_minutes": -721},
            ]
        },
    ]
    for extra in schema_bad:
        reply = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Schema Bad",
            **extra,
        )
        assert _error(reply) == websocket_api.ERR_INVALID_FORMAT, extra

    # MAX_CUSTOM_SMART_SCENES blocks creation while still allowing edits.
    created = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="First Custom",
        slots=BASIC_SLOTS,
    )
    assert _error(created) is None
    first_key = created["result"]["scene_key"]

    with patch("custom_components.zha_scenes.dashboard.MAX_CUSTOM_SMART_SCENES", 1):
        second = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Second Custom",
            slots=BASIC_SLOTS,
        )
        assert _error(second) == ERR_TOO_MANY

        # Editing the existing one keeping its own name still succeeds.
        edit = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            scene_key=first_key,
            name="First Custom",
            slots=BASIC_SLOTS,
            transition=30,
        )
        assert _error(edit) is None


# ---- Palette-in-use deletion guard ------------------------------------------


async def test_palette_used_in_custom_smart_scene_cannot_be_deleted(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Deleting a custom palette referenced by any custom smart scene returns scene_in_use."""
    admin = clients["admin"]
    manager: ZhaScenesManager = loaded.runtime_data

    created = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Palette Flow",
        slots=[
            {"kind": "time", "scene_key": "custom:a", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "nightlight", "hour": 22, "minute": 0},
        ],
    )
    assert _error(created) is None
    smart_key = created["result"]["scene_key"]

    # Even if unassigned from all zones, custom smart scene still protects the palette.
    manager.zones[ZONE_ID].smart_scenes = []
    del_pal = await _send(
        admin,
        type=f"{DOMAIN}/delete_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
    )
    assert _error(del_pal) == ERR_SCENE_IN_USE
    assert "custom:a" in manager.palettes

    # Deleting the custom smart scene lifts the guard.
    del_smart = await _send(
        admin,
        type=f"{DOMAIN}/delete_smart_scene",
        zone_id=ZONE_ID,
        scene_key=smart_key,
    )
    assert _error(del_smart) is None

    del_pal_after = await _send(
        admin,
        type=f"{DOMAIN}/delete_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
    )
    assert _error(del_pal_after) is None
    assert "custom:a" not in manager.palettes


# ---- Multi-zone permissions, orphan guard, and apply_to_all_zones -----------


async def test_apply_to_all_zones_on_smart_scene_and_palette(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    local_auth: Any,
    transport: FakeTransport,
) -> None:
    """apply_to_all_zones enforces all-zone control & names, and updates all zones/layouts."""
    entry, _, _ = await _setup_two_zones(hass, device_registry, entity_registry, transport)
    manager: ZhaScenesManager = entry.runtime_data

    zone1_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    zone1_user.mock_policy({"entities": {"entity_ids": {"light.zone_one": True}}})
    both_user = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    both_user.mock_policy(
        {"entities": {"entity_ids": {"light.zone_one": True, "light.zone_two": True}}}
    )

    admin_ws = await hass_ws_client(hass, await _token(hass, hass_admin_user))
    zone1_ws = await hass_ws_client(hass, await _token(hass, zone1_user))
    both_ws = await hass_ws_client(hass, await _token(hass, both_user))

    manager.set_dashboard_layout(ZONE_ID, {"order": ["relax"], "hidden": []})
    manager.set_dashboard_layout(ZONE_TWO_ID, {"order": ["bright"], "hidden": []})
    manager.zones[ZONE_TWO_ID].captured_scenes.append(
        CapturedScene("captured:z2", "Zone Two Taken", 0x20, {})
    )

    # apply_to_all_zones requires controlling ALL zones for both save_smart_scene and save_palette.
    for payload in (
        {
            "type": f"{DOMAIN}/save_smart_scene",
            "zone_id": ZONE_ID,
            "name": "All Rooms Schedule",
            "slots": BASIC_SLOTS,
            "apply_to_all_zones": True,
        },
        {
            "type": f"{DOMAIN}/save_palette",
            "zone_id": ZONE_ID,
            "name": "All Rooms Palette",
            "colors": COLORS_TWO,
            "apply_to_all_zones": True,
        },
    ):
        assert _error(await _send(zone1_ws, **payload)) == websocket_api.ERR_UNAUTHORIZED

    # apply_to_all_zones checks is_name_taken across ALL zones (Zone 2's saved scene name).
    for payload in (
        {
            "type": f"{DOMAIN}/save_smart_scene",
            "zone_id": ZONE_ID,
            "name": "Zone Two Taken",
            "slots": BASIC_SLOTS,
            "apply_to_all_zones": True,
        },
        {
            "type": f"{DOMAIN}/save_palette",
            "zone_id": ZONE_ID,
            "name": "Zone Two Taken",
            "colors": COLORS_TWO,
            "apply_to_all_zones": True,
        },
    ):
        assert _error(await _send(both_ws, **payload)) == ERR_NAME_TAKEN

    smart_all = await _send(
        both_ws,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Whole Home Rhythm",
        slots=BASIC_SLOTS,
        apply_to_all_zones=True,
    )
    assert _error(smart_all) is None
    smart_key = smart_all["result"]["scene_key"]
    assert smart_key in manager.zones[ZONE_ID].smart_scenes
    assert smart_key in manager.zones[ZONE_TWO_ID].smart_scenes
    assert smart_key in manager.dashboard_layouts[ZONE_ID]["order"]
    assert smart_key in manager.dashboard_layouts[ZONE_TWO_ID]["order"]

    pal_all = await _send(
        both_ws,
        type=f"{DOMAIN}/save_palette",
        zone_id=ZONE_ID,
        name="Whole Home Glow",
        colors=COLORS_TWO,
        apply_to_all_zones=True,
    )
    assert _error(pal_all) is None
    pal_id = pal_all["result"]["palette_id"]
    assert pal_id in manager.zones[ZONE_ID].palettes
    assert pal_id in manager.zones[ZONE_TWO_ID].palettes
    assert pal_id in manager.dashboard_layouts[ZONE_ID]["order"]
    assert pal_id in manager.dashboard_layouts[ZONE_TWO_ID]["order"]

    # Editing existing scenes with apply_to_all_zones=True pushes to missing zones without
    # scrambling layouts of zones that already offer them.
    manager.zones[ZONE_TWO_ID].smart_scenes = ["natural_light"]
    manager.set_dashboard_layout(ZONE_ID, {"order": [smart_key, "custom:a", "relax"], "hidden": []})
    manager.set_dashboard_layout(ZONE_TWO_ID, {"order": ["bright"], "hidden": []})
    assert (
        _error(
            await _send(
                admin_ws,
                type=f"{DOMAIN}/save_smart_scene",
                zone_id=ZONE_ID,
                scene_key=smart_key,
                name="Whole Home Rhythm",
                slots=BASIC_SLOTS,
                apply_to_all_zones=True,
            )
        )
        is None
    )
    assert (
        _error(
            await _send(
                admin_ws,
                type=f"{DOMAIN}/save_palette",
                zone_id=ZONE_ID,
                palette_id="custom:a",
                name="Warm Glow",
                colors=COLORS_TWO,
                apply_to_all_zones=True,
            )
        )
        is None
    )
    assert smart_key in manager.zones[ZONE_TWO_ID].smart_scenes
    assert "custom:a" in manager.zones[ZONE_TWO_ID].palettes
    assert manager.dashboard_layouts[ZONE_ID]["order"] == [smart_key, "custom:a", "relax"]
    assert manager.dashboard_layouts[ZONE_TWO_ID]["order"] == ["bright", smart_key, "custom:a"]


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


# ---- Live reschedule on active zone edit (including lamp failure tolerance) -


async def test_edit_active_custom_smart_scene_reschedules_and_tolerates_lamp_errors(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Editing an active custom smart scene live-updates slot, re-arms timer, tolerates errors."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    manager: ZhaScenesManager = loaded.runtime_data
    admin = clients["admin"]

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        created = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Live Schedule",
            slots=[
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "nightlight", "hour": 20, "minute": 0},
            ],
            transition=60,
        )
        assert _error(created) is None
        smart_key = created["result"]["scene_key"]

        await manager.async_activate(ZONE_ID, smart_key)
        assert manager.zone_record(ZONE_ID).active_key == smart_key
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "relax"
        assert manager.next_smart_slot_boundary() == datetime(2026, 4, 15, 19, 59, tzinfo=UTC)

        slot_signals: list[str | None] = []
        async_dispatcher_connect(hass, SIGNAL_SMART_SCENE_SLOT.format(ZONE_ID), slot_signals.append)

        # Edit current slot relax -> energize and move next boundary to 18:00 (transition 120s).
        edit = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            scene_key=smart_key,
            name="Live Schedule",
            slots=[
                {"kind": "time", "scene_key": "energize", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "dimmed", "hour": 18, "minute": 0},
            ],
            transition=120,
        )
        assert _error(edit) is None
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
        with patch.object(
            transport, "async_group_command", side_effect=TransportError("mesh offline")
        ):
            failing_edit = await _send(
                admin,
                type=f"{DOMAIN}/save_smart_scene",
                zone_id=ZONE_ID,
                scene_key=smart_key,
                name="Live Schedule Resilient",
                slots=[
                    {"kind": "time", "scene_key": "energize", "hour": 8, "minute": 0},
                    {"kind": "time", "scene_key": "bright", "hour": 17, "minute": 0},
                ],
                transition=60,
            )
            assert _error(failing_edit) is None
            assert failing_edit["result"] == {"scene_key": smart_key}

        # Schedule was saved and boundary timer remains armed for next morning's 07:59 boundary.
        assert manager.custom_smart_scenes[smart_key].name == "Live Schedule Resilient"
        assert ZONE_ID in manager._smart_scenes._unsub_timers
        assert manager.next_smart_slot_boundary() == datetime(
            2026, 4, 15, 17, 58, tzinfo=UTC
        ) + timedelta(hours=14, minutes=1)


# ---- Zone operations, reset preservation & config_flow compatibility --------


async def test_set_reset_zone_scenes_and_config_flow_with_custom_smart_scenes(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    clients: dict[str, Any],
) -> None:
    """Custom smart scenes partition cleanly, keep stored scene IDs, survive reset & options."""
    manager: ZhaScenesManager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    admin = clients["admin"]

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
    reply = await _send(
        admin,
        type=f"{DOMAIN}/set_zone_scenes",
        zone_id=ZONE_ID,
        scenes=[z_key, a_key, "custom:a"],
    )
    assert _error(reply) is None
    assert zone.smart_scenes == [a_key, z_key]
    assert zone.standard_scenes == []
    assert zone.palettes == ["custom:a"]

    # zone_stored_scene_ids keeps standard scenes referenced by offered custom smart scenes.
    stored_ids = zone_stored_scene_ids(zone, manager.custom_smart_scenes)
    assert {
        STANDARD_SCENES["concentrate"].scene_id,
        STANDARD_SCENES["rest"].scene_id,
        STANDARD_SCENES["relax"].scene_id,
        STANDARD_SCENES["nightlight"].scene_id,
    } <= stored_ids

    # Config flow: zone with ONLY custom smart scenes hides edit_smart_scene (no KeyError).
    flow = await hass.config_entries.options.async_init(loaded.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "edit_zone"}
    )
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"zone": ZONE_ID})
    assert flow["type"] is FlowResultType.MENU
    assert "edit_smart_scene" not in flow["menu_options"]

    # reset_zone_scenes preserves custom smart scenes alongside custom palettes.
    reset = await _send(admin, type=f"{DOMAIN}/reset_zone_scenes", zone_id=ZONE_ID)
    assert _error(reset) is None
    assert zone.smart_scenes == ["natural_light", a_key, z_key]
    assert zone.palettes == ["custom:a"]

    # Config flow: zone with built-in + custom smart scenes only offers built-in in edit_smart_scene
    # and keeps custom smart scenes selected in zone_scenes.
    flow2 = await hass.config_entries.options.async_init(loaded.entry_id)
    flow2 = await hass.config_entries.options.async_configure(
        flow2["flow_id"], {"next_step_id": "edit_zone"}
    )
    flow2 = await hass.config_entries.options.async_configure(flow2["flow_id"], {"zone": ZONE_ID})
    assert "edit_smart_scene" in flow2["menu_options"]

    edit_smart = await hass.config_entries.options.async_configure(
        flow2["flow_id"], {"next_step_id": "edit_smart_scene"}
    )
    assert edit_smart["type"] is FlowResultType.FORM
    selector_cfg = edit_smart["data_schema"].schema["scene"].config
    assert [opt["value"] for opt in selector_cfg["options"]] == ["natural_light"]

    # Options flow zone_scenes keeps custom smart scenes pre-selected.
    flow3 = await hass.config_entries.options.async_init(loaded.entry_id)
    flow3 = await hass.config_entries.options.async_configure(
        flow3["flow_id"], {"next_step_id": "edit_zone"}
    )
    flow3 = await hass.config_entries.options.async_configure(flow3["flow_id"], {"zone": ZONE_ID})
    zone_scenes_step = await hass.config_entries.options.async_configure(
        flow3["flow_id"], {"next_step_id": "zone_scenes"}
    )
    assert zone_scenes_step["type"] is FlowResultType.FORM
    scenes_key = next(
        key
        for key in zone_scenes_step["data_schema"].schema
        if getattr(key, "schema", None) == "scenes"
    )
    suggested = scenes_key.description["suggested_value"]
    assert ["natural_light", a_key, z_key] == suggested[:3]


# ---- Regression & mutant-pinning tests (Round 2) ----------------------------


async def test_edit_serializes_with_inflight_activation_lock(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Editing an active custom smart scene serializes behind the zone lock and updates timer."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    manager: ZhaScenesManager = loaded.runtime_data
    admin = clients["admin"]
    real_group_cmd = transport.async_group_command

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        # Edit during in-flight activation updates slot and boundary after activation completes.
        edit_scene = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Race Edit",
            slots=[
                {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
                {"kind": "time", "scene_key": "nightlight", "hour": 20, "minute": 0},
            ],
            transition=0,
        )
        assert _error(edit_scene) is None
        edit_key = edit_scene["result"]["scene_key"]

        entered = asyncio.Event()
        gate = asyncio.Event()
        edit_entered = asyncio.Event()
        real_save = manager.async_save_custom_smart_scene

        async def slow_activate(*args: Any, **kwargs: Any) -> None:
            entered.set()
            await gate.wait()
            await real_group_cmd(*args, **kwargs)

        async def tracked_save(*args: Any, **kwargs: Any) -> None:
            edit_entered.set()
            await real_save(*args, **kwargs)

        with (
            patch.object(transport, "async_group_command", side_effect=slow_activate),
            patch.object(manager, "async_save_custom_smart_scene", side_effect=tracked_save),
        ):
            async with asyncio.timeout(5):
                act_task = hass.async_create_task(manager.async_activate(ZONE_ID, edit_key))
                try:
                    await entered.wait()
                    ws_edit_task = hass.async_create_task(
                        _send(
                            admin,
                            type=f"{DOMAIN}/save_smart_scene",
                            zone_id=ZONE_ID,
                            scene_key=edit_key,
                            name="Race Edit",
                            slots=[
                                {"kind": "time", "scene_key": "energize", "hour": 8, "minute": 0},
                                {"kind": "time", "scene_key": "dimmed", "hour": 12, "minute": 0},
                            ],
                            transition=0,
                        )
                    )
                    await edit_entered.wait()
                    await asyncio.sleep(0)
                    assert not ws_edit_task.done()
                finally:
                    gate.set()
                await act_task
                edit_reply = await ws_edit_task

        assert _error(edit_reply) is None
        await hass.async_block_till_done()
        record = manager.zone_record(ZONE_ID)
        assert record.active_key == edit_key
        assert record.smart_slot_scene == "energize"
        assert manager.next_smart_slot_boundary() == datetime(2026, 4, 15, 12, 0, tzinfo=UTC)

        freezer.move_to(datetime(2026, 4, 15, 12, 0, 1, tzinfo=UTC))
        async_fire_time_changed(hass, datetime(2026, 4, 15, 12, 0, 1, tzinfo=UTC))
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).smart_slot_scene == "dimmed"


async def test_delete_serializes_with_inflight_activation_lock(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Deleting a custom smart scene during in-flight activation leaves no zombie record."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    manager: ZhaScenesManager = loaded.runtime_data
    admin = clients["admin"]
    real_group_cmd = transport.async_group_command

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        del_scene = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Race Delete",
            slots=BASIC_SLOTS,
            transition=0,
        )
        assert _error(del_scene) is None
        del_key = del_scene["result"]["scene_key"]

        entered = asyncio.Event()
        gate = asyncio.Event()
        del_entered = asyncio.Event()
        real_delete = manager.async_delete_custom_smart_scene

        async def slow_activate_del(*args: Any, **kwargs: Any) -> None:
            entered.set()
            await gate.wait()
            await real_group_cmd(*args, **kwargs)

        async def tracked_delete(*args: Any, **kwargs: Any) -> None:
            del_entered.set()
            await real_delete(*args, **kwargs)

        with (
            patch.object(transport, "async_group_command", side_effect=slow_activate_del),
            patch.object(manager, "async_delete_custom_smart_scene", side_effect=tracked_delete),
        ):
            async with asyncio.timeout(5):
                act_task = hass.async_create_task(manager.async_activate(ZONE_ID, del_key))
                try:
                    await entered.wait()
                    ws_del_task = hass.async_create_task(
                        _send(
                            admin,
                            type=f"{DOMAIN}/delete_smart_scene",
                            zone_id=ZONE_ID,
                            scene_key=del_key,
                        )
                    )
                    await del_entered.wait()
                    await asyncio.sleep(0)
                    assert del_key not in manager.custom_smart_scenes
                    assert not ws_del_task.done()
                finally:
                    gate.set()
                await act_task
                del_reply = await ws_del_task

        assert _error(del_reply) is None
        await hass.async_block_till_done()
        assert del_key not in manager.custom_smart_scenes
        assert del_key not in manager.zones[ZONE_ID].smart_scenes
        assert manager.zone_record(ZONE_ID).active_key is None
        assert ZONE_ID not in manager._smart_scenes._unsub_timers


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


async def test_persistence_roundtrip_and_rename_noop(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Custom smart scenes persist across reload and rename-only sends no frames."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    admin = clients["admin"]

    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        created = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="Persist Flow",
            slots=BASIC_SLOTS,
        )
        assert _error(created) is None
        key = created["result"]["scene_key"]

        # Case-insensitive custom-vs-custom name collision rejected.
        dup = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            name="persist flow",
            slots=BASIC_SLOTS,
        )
        assert _error(dup) == ERR_NAME_TAKEN

        # Delayed storage save persists fork_smart_scenes & options; survives full entry reload.
        freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert key in loaded.options[CONF_ZONES][0]["smart_scenes"]
        assert [
            item["key"] for item in hass_storage[DOMAIN]["data"][STORE_KEY_CUSTOM_SMART_SCENES]
        ] == [key]

        assert await hass.config_entries.async_reload(loaded.entry_id)
        await hass.async_block_till_done()
        reloaded: ZhaScenesManager = loaded.runtime_data
        assert key in reloaded.custom_smart_scenes
        assert reloaded.custom_smart_scenes[key].name == "Persist Flow"
        assert key in reloaded.zones[ZONE_ID].smart_scenes
        assert (
            entity_registry.async_get_entity_id("scene", DOMAIN, f"{GROUP:04x}_{key}") is not None
        )

        # Rename-only edit on active schedule dispatches no Zigbee frames.
        await reloaded.async_activate(ZONE_ID, key)
        transport.clear()
        rename = await _send(
            admin,
            type=f"{DOMAIN}/save_smart_scene",
            zone_id=ZONE_ID,
            scene_key=key,
            name="Persist Renamed",
            slots=BASIC_SLOTS,
        )
        assert _error(rename) is None
        assert not transport.sent

        # Make the scene inactive & flush storage first so delete's own save scheduling is tested.
        reloaded.async_clear_zone(ZONE_ID)
        freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

        # Delete removes from store + options and stays deleted after reload.
        deleted = await _send(
            admin, type=f"{DOMAIN}/delete_smart_scene", zone_id=ZONE_ID, scene_key=key
        )
        assert _error(deleted) is None
        freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        assert STORE_KEY_CUSTOM_SMART_SCENES not in hass_storage[DOMAIN]["data"]
        assert key not in loaded.options[CONF_ZONES][0].get("smart_scenes", [])
        assert await hass.config_entries.async_reload(loaded.entry_id)
        await hass.async_block_till_done()
        assert key not in loaded.runtime_data.custom_smart_scenes


async def test_refresh_force_check_when_slot_missing(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Refresh checks lamp states when smart_slot_scene is None even with manual tracking."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    manager: ZhaScenesManager = loaded.runtime_data
    admin = clients["admin"]

    created = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Force Check Flow",
        slots=BASIC_SLOTS,
    )
    assert _error(created) is None
    key = created["result"]["scene_key"]
    zone = manager.zones[ZONE_ID]
    zone.track_manual_changes = True
    await manager.async_activate(ZONE_ID, key)
    record = manager.zone_record(ZONE_ID)
    record.smart_slot_scene = None
    manager._tracker.clear_zone(ZONE_ID)
    for member in manager.zone_lamps(zone, include_unavailable=True):
        hass.states.async_set(member.entity_id, STATE_OFF)
    assert record.active_key == key

    transport.clear()
    async with manager._locks[ZONE_ID]:
        await manager._smart_scenes.async_refresh_zone_locked(zone, key)
    assert record.active_key is None
    assert not transport.sent


async def _create_and_activate_closed_fixture(
    hass: HomeAssistant,
    manager: ZhaScenesManager,
    admin: Any,
    freezer: FrozenDateTimeFactory,
) -> tuple[str, SmartSceneSchedule]:
    """Create and activate a custom smart scene at 10:00 UTC and return `(key, updated_sched)`."""
    hass.config.time_zone = "UTC"
    freezer.move_to(datetime(2026, 4, 15, 10, 0, tzinfo=UTC))
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    created = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Closed Flow",
        slots=BASIC_SLOTS,
    )
    assert _error(created) is None
    key = created["result"]["scene_key"]
    await manager.async_activate(ZONE_ID, key)
    record = manager.zone_record(ZONE_ID)
    assert record.active_key == key
    assert record.smart_slot_scene == "relax"
    sched = SmartSceneSchedule(
        key=key,
        name="Closed Update",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "energize", 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
        ),
        transition=60,
    )
    return key, sched


async def test_closed_guard_pre_closed(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Pre-closed guard skips zone refresh, lamp sends, and dashboard dispatches."""
    manager: ZhaScenesManager = loaded.runtime_data
    key, sched = await _create_and_activate_closed_fixture(hass, manager, clients["admin"], freezer)
    record = manager.zone_record(ZONE_ID)
    post_del_signals: list[bool] = []

    @callback
    def _on_dashboard_updated() -> None:
        post_del_signals.append(True)

    unsub = async_dispatcher_connect(hass, SIGNAL_DASHBOARD_UPDATED, _on_dashboard_updated)
    try:
        transport.clear()
        manager._closed = True
        await manager.async_save_custom_smart_scene(ZONE_ID, sched, add_to_zone=False)
        await manager.async_delete_custom_smart_scene("smart:missing_closed")
        await hass.async_block_till_done()
        assert record.active_key == key
        assert record.smart_slot_scene == "relax"
        assert not transport.sent
        assert post_del_signals == []
    finally:
        manager._closed = False
        unsub()


async def test_closed_guard_in_lock(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """In-loop _closed guards stop save and delete cleanly after waiting on zone locks."""
    manager: ZhaScenesManager = loaded.runtime_data
    key, sched = await _create_and_activate_closed_fixture(hass, manager, clients["admin"], freezer)
    record = manager.zone_record(ZONE_ID)
    post_del_signals: list[bool] = []

    @callback
    def _on_dashboard_updated() -> None:
        post_del_signals.append(True)

    unsub = async_dispatcher_connect(hass, SIGNAL_DASHBOARD_UPDATED, _on_dashboard_updated)
    try:
        # In-loop _closed check when entry closes while save waits on a held lock.
        transport.clear()
        async with manager._locks[ZONE_ID]:
            save_task = hass.async_create_task(
                manager.async_save_custom_smart_scene(ZONE_ID, sched, add_to_zone=False)
            )
            await asyncio.sleep(0)
            manager._closed = True
        await save_task
        await hass.async_block_till_done()
        assert record.active_key == key
        assert record.smart_slot_scene == "relax"
        assert not transport.sent
        assert post_del_signals == []

        # In-loop _closed check when entry closes while delete waits on a held lock.
        manager._closed = False
        transport.clear()
        async with manager._locks[ZONE_ID]:
            del_task = hass.async_create_task(manager.async_delete_custom_smart_scene(key))
            await asyncio.sleep(0)
            manager._closed = True
        await del_task
        await hass.async_block_till_done()
        assert record.active_key == key
        assert record.smart_slot_scene == "relax"
        assert not transport.sent
        assert key in manager.zones[ZONE_ID].smart_scenes
        assert post_del_signals == []
    finally:
        manager._closed = False
        unsub()


async def test_transport_scene_id_protection_and_options_flow_guards(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    clients: dict[str, Any],
) -> None:
    """WS/options scene cleanup and palette deletion guard respect custom smart scenes."""
    admin = clients["admin"]
    # Create custom smart scene using standard scenes `concentrate` and `rest` + palette `custom:b`.
    created = await _send(
        admin,
        type=f"{DOMAIN}/save_smart_scene",
        zone_id=ZONE_ID,
        name="Scene ID Guard",
        slots=[
            {"kind": "time", "scene_key": "concentrate", "hour": 8, "minute": 0},
            {"kind": "time", "scene_key": "rest", "hour": 16, "minute": 0},
            {"kind": "time", "scene_key": "custom:b", "hour": 22, "minute": 0},
        ],
    )
    assert _error(created) is None
    key = created["result"]["scene_key"]

    # Attach both standard scenes + bright + custom smart scene first.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=[key, "concentrate", "rest", "bright"],
            )
        )
        is None
    )

    # Dropping concentrate/rest/bright while keeping `key` must remove ONLY bright.
    transport.clear()
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=[key],
            )
        )
        is None
    )
    remove_payloads = {payload for _, cmd, payload in transport.requests if cmd == CMD_REMOVE_SCENE}
    assert remove_scene_payload(GROUP, STANDARD_SCENES["bright"].scene_id) in remove_payloads
    assert (
        remove_scene_payload(GROUP, STANDARD_SCENES["concentrate"].scene_id) not in remove_payloads
    )
    assert remove_scene_payload(GROUP, STANDARD_SCENES["rest"].scene_id) not in remove_payloads

    # Re-add bright & rest, then drop ONLY `bright` vs dropping `key` through options-flow save.
    assert (
        _error(
            await _send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=[key, "bright"],
            )
        )
        is None
    )
    transport.clear()
    flow = await hass.config_entries.options.async_init(loaded.entry_id)
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "edit_zone"}
    )
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"zone": ZONE_ID})
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "zone_scenes"}
    )
    # Keep `key`, drop `bright` via options flow -> concentrate/rest must NOT be removed from lamps.
    await hass.config_entries.options.async_configure(flow["flow_id"], {"scenes": [key]})
    saved1 = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "save"}
    )
    assert saved1["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    remove_payloads_cf = {
        payload for _, cmd, payload in transport.requests if cmd == CMD_REMOVE_SCENE
    }
    assert remove_scene_payload(GROUP, STANDARD_SCENES["bright"].scene_id) in remove_payloads_cf
    assert (
        remove_scene_payload(GROUP, STANDARD_SCENES["concentrate"].scene_id)
        not in remove_payloads_cf
    )
    assert remove_scene_payload(GROUP, STANDARD_SCENES["rest"].scene_id) not in remove_payloads_cf

    # Now drop `key` via options flow -> concentrate and rest MUST be removed from lamps.
    transport.clear()
    flow2 = await hass.config_entries.options.async_init(loaded.entry_id)
    flow2 = await hass.config_entries.options.async_configure(
        flow2["flow_id"], {"next_step_id": "edit_zone"}
    )
    flow2 = await hass.config_entries.options.async_configure(flow2["flow_id"], {"zone": ZONE_ID})
    flow2 = await hass.config_entries.options.async_configure(
        flow2["flow_id"], {"next_step_id": "zone_scenes"}
    )
    await hass.config_entries.options.async_configure(flow2["flow_id"], {"scenes": ["relax"]})
    saved2 = await hass.config_entries.options.async_configure(
        flow2["flow_id"], {"next_step_id": "save"}
    )
    assert saved2["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    remove_payloads_cf2 = {
        payload for _, cmd, payload in transport.requests if cmd == CMD_REMOVE_SCENE
    }
    assert (
        remove_scene_payload(GROUP, STANDARD_SCENES["concentrate"].scene_id) in remove_payloads_cf2
    )
    assert remove_scene_payload(GROUP, STANDARD_SCENES["rest"].scene_id) in remove_payloads_cf2

    # Options-flow remove_palettes blocks deleting `custom:b` while smart scene uses it.
    flow3 = await hass.config_entries.options.async_init(loaded.entry_id)
    rem_form = await hass.config_entries.options.async_configure(
        flow3["flow_id"], {"next_step_id": "remove_palettes"}
    )
    assert rem_form["type"] is FlowResultType.FORM
    blocked = await hass.config_entries.options.async_configure(
        flow3["flow_id"], {CONF_PALETTES: ["custom:b"]}
    )
    assert blocked["type"] is FlowResultType.FORM
    assert blocked["errors"] == {CONF_PALETTES: ERR_SCENE_IN_USE}
