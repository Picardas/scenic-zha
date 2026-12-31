"""Tests for reading the Scenic-ZHA blueprint automations: which scenes a switch or routine uses."""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock, patch

from homeassistant.components.zha.helpers import get_zha_data
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, label_registry as lr
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser
from zhaquirks.philips import PhilipsRwlRemoteCluster

from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.dashboard_payloads import current_room_automation_ids
from custom_components.scenic_zha.routines import (
    RoomTarget,
    collect_room_automations,
    scene_users,
)

from .common import (
    COLORS_TWO,
    DIMMER_IEEE,
    SELECT,
    TAP_DIAL_IEEE,
    TAP_DIAL_PATH,
    TAP_DIAL_TRIGGERS,
    ZONE_ID,
    ZONE_TWO_ID,
    DirectWSClient,
    FakeTransport,
    palette,
    set_palettes,
    setup_blueprint_automations,
    setup_tap_dial_automation,
    setup_two_zones,
    subscribed,
    ws_error,
    ws_events,
    ws_ok,
    ws_send,
)

pytestmark = pytest.mark.usefixtures("cleanup_automations")

IN_USE = "scene_in_use"


def _register_dimmer_device(hass: HomeAssistant, ieee: str, name: str) -> str:
    """Register a mocked Hue Dimmer device and populate its ZHA trigger cache."""
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", ieee)},
        manufacturer="Philips",
        model="RWL021",
        name=name,
    )
    get_zha_data(hass).device_trigger_cache[dev.id] = (
        ieee,
        PhilipsRwlRemoteCluster.generate_device_automation_triggers(),
    )
    return dev.id


def _register_tap_dial_device(hass: HomeAssistant) -> str:
    """Register a mocked Tap Dial device for combined blueprint setups."""
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha", state=ConfigEntryState.LOADED)
    zha_entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", TAP_DIAL_IEEE)},
        model="RDM002",
    )
    return dev.id


async def test_scene_in_use_refusals(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    direct_ws_clients: dict[str, Any],
) -> None:
    """A scene used by a switch or routine can't be deleted, renamed or (switches only) removed."""
    manager = loaded.runtime_data
    extra_ids = [f"custom:{c}" for c in "cdefg"]
    set_palettes(manager, [palette(pid) for pid in extra_ids])
    zone = manager.zones[ZONE_ID]
    zone.palettes = [*zone.palettes, *extra_ids]
    await manager.editor.async_set_zone_scenes(ZONE_ID, [*zone.offered_keys])
    await hass.async_block_till_done()

    dimmer_id = _register_dimmer_device(hass, DIMMER_IEEE, "Living Room Dimmer")
    dial_id = _register_tap_dial_device(hass)
    dial_scene = er.async_get(hass).async_get_entity_id(
        "scene", DOMAIN, f"{zone.unique_id}_custom:c"
    )
    assert dial_scene is not None

    with patch(
        "homeassistant.components.zha.device_trigger._get_device_trigger_data",
        return_value=(TAP_DIAL_IEEE, TAP_DIAL_TRIGGERS),
    ):
        await setup_blueprint_automations(
            hass,
            [
                (
                    "nightlight.yaml",
                    f"{DOMAIN}/nightlight.yaml",
                    "bedtime",
                    "Bedtime",
                    {
                        "start_trigger": {
                            "trigger": "event",
                            "event_type": "scenic_zha_routine",
                            "event_data": {"routine": "bedtime", "phase": "started"},
                        },
                        "zones": [SELECT],
                        "scene": "custom:a",
                    },
                ),
                (
                    "dimmer_switch.yaml",
                    f"{DOMAIN}/dimmer_switch.yaml",
                    "hue_dimmer_test",
                    "Living Room Dimmer",
                    {
                        "dimmer": dimmer_id,
                        "scene_select": SELECT,
                        "scene_1": "custom:b",
                        "scene_2": "relax",
                    },
                ),
                (
                    "tap_dial.yaml",
                    TAP_DIAL_PATH,
                    "dial",
                    "Dial",
                    {
                        "tap_dial": dial_id,
                        **{f"button_{n}_scene": dial_scene for n in (1, 2, 3, 4)},
                    },
                ),
                (
                    "coming_home.yaml",
                    f"{DOMAIN}/coming_home.yaml",
                    "ch_scene",
                    "Coming Home",
                    {
                        "zones": [SELECT],
                        "scene": "relax",
                        "late_night_mode": "scene",
                        "late_scene": "custom:d",
                    },
                ),
                (
                    "coming_home.yaml",
                    f"{DOMAIN}/coming_home.yaml",
                    "ch_same",
                    "Coming Home Same",
                    {
                        "zones": [SELECT],
                        "scene": "relax",
                        "late_night_mode": "same",
                        "late_scene": "custom:e",
                    },
                ),
                (
                    "coming_home.yaml",
                    f"{DOMAIN}/coming_home.yaml",
                    "ch_skip",
                    "Coming Home Skip",
                    {
                        "zones": [SELECT],
                        "scene": "relax",
                        "late_night_mode": "skip",
                        "late_scene": "custom:f",
                    },
                ),
                (
                    "detached_switch.yaml",
                    f"{DOMAIN}/detached_switch.yaml",
                    "detached_switch",
                    "Wall Switch",
                    {
                        "switch_trigger": {"trigger": "event", "event_type": "zha_event"},
                        "scene_select": SELECT,
                        "scene": "custom:g",
                    },
                ),
            ],
        )

    admin = direct_ws_clients["admin"]
    all_keys = list(zone.offered_keys)
    cases: list[tuple[dict[str, Any], str | None]] = [
        ({"type": f"{DOMAIN}/delete_palette", "palette_id": "custom:a"}, "Bedtime uses custom:a"),
        (
            {
                "type": f"{DOMAIN}/save_palette",
                "palette_id": "custom:a",
                "name": "Renamed",
                "colors": COLORS_TWO,
            },
            "Bedtime uses custom:a",
        ),
        (
            {"type": f"{DOMAIN}/save_zone_scene", "scene_key": "relax", "name": "Evening Relax"},
            "Living Room Dimmer uses Relax",
        ),
        (
            {"type": f"{DOMAIN}/delete_palette", "palette_id": "custom:b"},
            "Living Room Dimmer uses custom:b",
        ),
        (
            {
                "type": f"{DOMAIN}/set_zone_scenes",
                "scenes": [k for k in all_keys if k != "custom:c"],
            },
            "Dial uses custom:c",
        ),
        (
            {
                "type": f"{DOMAIN}/save_palette",
                "palette_id": "custom:c",
                "name": "Dial Renamed",
                "colors": COLORS_TWO,
            },
            None,
        ),
        (
            {
                "type": f"{DOMAIN}/set_zone_scenes",
                "scenes": [k for k in all_keys if k != "custom:a"],
            },
            None,
        ),
        (
            {"type": f"{DOMAIN}/delete_palette", "palette_id": "custom:d"},
            "Coming Home uses custom:d",
        ),
        ({"type": f"{DOMAIN}/delete_palette", "palette_id": "custom:e"}, None),
        ({"type": f"{DOMAIN}/delete_palette", "palette_id": "custom:f"}, None),
        (
            {"type": f"{DOMAIN}/delete_palette", "palette_id": "custom:g"},
            "Wall Switch uses custom:g",
        ),
    ]
    for msg, refusal in cases:
        reply = await ws_send(admin, zone_id=ZONE_ID, **msg)
        assert ws_error(reply) == (IN_USE if refusal else None), msg
        if refusal:
            assert reply["error"]["message"] == refusal


async def test_builtin_room_custom_name_routine_refusals(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_admin_user: MockUser,
) -> None:
    """Room-local built-in rename and custom-name-only removal respect targeted routines."""
    async with setup_two_zones(hass, device_registry, entity_registry, FakeTransport()) as (
        entry,
        _zone1_lamps,
        _zone2_lamps,
    ):
        manager = entry.runtime_data
        select_one = entity_registry.async_get_entity_id(
            "select", DOMAIN, manager.zones[ZONE_ID].unique_id
        )
        select_two = entity_registry.async_get_entity_id(
            "select", DOMAIN, manager.zones[ZONE_TWO_ID].unique_id
        )
        assert select_one is not None
        assert select_two is not None

        admin = DirectWSClient(hass, hass_admin_user)
        try:
            await ws_ok(
                admin,
                "set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["relax", "bright", "savanna_sunset", "blossom", "arctic_aurora"],
            )
            for key, custom_name in (
                ("savanna_sunset", "Sleep Glow"),
                ("blossom", "Bloom Room"),
                ("arctic_aurora", "North Glow"),
            ):
                await ws_ok(
                    admin,
                    "save_zone_scene",
                    zone_id=ZONE_ID,
                    scene_key=key,
                    name=custom_name,
                )

            await setup_blueprint_automations(
                hass,
                [
                    (
                        "nightlight.yaml",
                        f"{DOMAIN}/nightlight.yaml",
                        "bedtime_custom",
                        "Bedtime Custom",
                        {
                            "start_trigger": {
                                "trigger": "event",
                                "event_type": "scenic_zha_routine",
                                "event_data": {"routine": "bedtime", "phase": "started"},
                            },
                            "zones": [select_one],
                            "scene": "Sleep Glow",
                        },
                    ),
                    (
                        "nightlight.yaml",
                        f"{DOMAIN}/nightlight.yaml",
                        "bedtime_default",
                        "Bedtime Default",
                        {
                            "start_trigger": {
                                "trigger": "event",
                                "event_type": "scenic_zha_routine",
                                "event_data": {"routine": "bedtime", "phase": "started"},
                            },
                            "zones": [select_one],
                            "scene": "Blossom",
                        },
                    ),
                    (
                        "nightlight.yaml",
                        f"{DOMAIN}/nightlight.yaml",
                        "bedtime_other",
                        "Bedtime Other",
                        {
                            "start_trigger": {
                                "trigger": "event",
                                "event_type": "scenic_zha_routine",
                                "event_data": {"routine": "bedtime", "phase": "started"},
                            },
                            "zones": [select_two],
                            "scene": "North Glow",
                        },
                    ),
                ],
            )

            # Same zone custom name blocks rename & remove.
            r1 = await ws_send(
                admin,
                type=f"{DOMAIN}/save_zone_scene",
                zone_id=ZONE_ID,
                scene_key="savanna_sunset",
                name="Sunset Renamed",
            )
            assert (ws_error(r1), r1["error"]["message"]) == (
                IN_USE,
                "Bedtime Custom uses Sleep Glow",
            )
            r2 = await ws_send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["relax", "bright", "blossom", "arctic_aurora"],
            )
            assert (ws_error(r2), r2["error"]["message"]) == (
                IN_USE,
                "Bedtime Custom uses Sleep Glow",
            )

            # Same zone default name blocks rename, allows remove.
            r3 = await ws_send(
                admin,
                type=f"{DOMAIN}/save_zone_scene",
                zone_id=ZONE_ID,
                scene_key="blossom",
                name="Blossom Renamed",
            )
            assert (ws_error(r3), r3["error"]["message"]) == (
                IN_USE,
                "Bedtime Default uses Bloom Room",
            )
            r4 = await ws_send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["relax", "bright", "savanna_sunset", "arctic_aurora"],
            )
            assert ws_error(r4) is None

            # Other zone custom name allows rename in ZONE_ID.
            r5 = await ws_send(
                admin,
                type=f"{DOMAIN}/save_zone_scene",
                zone_id=ZONE_ID,
                scene_key="arctic_aurora",
                name="North Renamed",
            )
            assert ws_error(r5) is None
        finally:
            await admin.close()


async def test_switches_in_subscribe(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Subscribe lists each switch with its rooms, scenes, and admin config_id."""
    manager = loaded.runtime_data
    dimmer_list_id = _register_dimmer_device(hass, "00:17:88:01:10:00:00:01", "Dimmer List")
    dimmer_cycle_id = _register_dimmer_device(hass, "00:17:88:01:10:00:00:02", "Dimmer Cycle")
    dial_id = _register_tap_dial_device(hass)
    scene_id = er.async_get(hass).async_get_entity_id(
        "scene", DOMAIN, f"{manager.zones[ZONE_ID].unique_id}_custom:a"
    )
    assert scene_id is not None

    with patch(
        "homeassistant.components.zha.device_trigger._get_device_trigger_data",
        return_value=(TAP_DIAL_IEEE, TAP_DIAL_TRIGGERS),
    ):
        await setup_blueprint_automations(
            hass,
            [
                (
                    "dimmer_switch.yaml",
                    f"{DOMAIN}/dimmer_switch.yaml",
                    "dimmer_list",
                    "Dimmer List",
                    {
                        "dimmer": dimmer_list_id,
                        "scene_select": SELECT,
                        "scene_1": "custom:a",
                        "scene_2": "Custom:A",
                        "scene_3": "custom:b",
                    },
                ),
                (
                    "dimmer_switch.yaml",
                    f"{DOMAIN}/dimmer_switch.yaml",
                    "dimmer_cycle",
                    "Dimmer Cycle",
                    {"dimmer": dimmer_cycle_id, "scene_select": SELECT},
                ),
                (
                    "tap_dial.yaml",
                    TAP_DIAL_PATH,
                    "dial",
                    "Dial",
                    {"tap_dial": dial_id, **{f"button_{n}_scene": scene_id for n in (1, 2, 3, 4)}},
                ),
                (
                    "detached_switch.yaml",
                    f"{DOMAIN}/detached_switch.yaml",
                    "detached_switch",
                    "Wall Switch",
                    {
                        "switch_trigger": {"trigger": "event", "event_type": "zha_event"},
                        "scene_select": SELECT,
                        "scene": "custom:a",
                    },
                ),
            ],
        )

    with subscribed(hass) as admin_sub:
        payload = ws_events(admin_sub)[0]
    assert payload["room_automations"] == []
    by_name = {sw["name"]: sw for sw in payload["switches"]}
    expected_by_name = {
        "Dimmer List": ("hue_dimmer", ["custom:a", "custom:b"]),
        "Dimmer Cycle": (
            "hue_dimmer",
            [scene.key for scene in manager.zone_ordered_scenes(manager.zones[ZONE_ID])],
        ),
        "Dial": ("tap_dial", ["custom:a"] * 4),
        "Wall Switch": ("detached_switch", ["custom:a"]),
    }
    assert set(by_name) == set(expected_by_name)
    for name, (exp_kind, exp_keys) in expected_by_name.items():
        sw = by_name[name]
        assert sw["config_id"] is not None
        assert sw["kind"] == exp_kind
        assert sw["zone_ids"] == [ZONE_ID]
        assert [s["key"] for s in sw["scenes"]] == exp_keys
        assert all(s["zone_id"] == ZONE_ID for s in sw["scenes"])
        assert all(
            s["name"] == manager.scene_label(manager.zones[ZONE_ID], s["key"]) for s in sw["scenes"]
        )


async def test_tap_dial_turn_off_subscribe_and_scoping(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Turn-off buttons format labels, keep scene-dial scoping, and discover off-only dials."""
    async with setup_two_zones(hass, device_registry, entity_registry, FakeTransport()) as (
        entry,
        _zone1_lamps,
        zone2_lamps,
    ):
        manager = entry.runtime_data
        scene_id = entity_registry.async_get_entity_id(
            "scene", DOMAIN, f"{manager.zones[ZONE_ID].unique_id}_relax"
        )
        assert scene_id is not None
        lamp2 = zone2_lamps[0].entity_id
        hass.states.async_set(lamp2, "on", {"friendly_name": "Kitchen Ceiling"})
        hass.states.async_set("light.hall", "on", {"friendly_name": "Hall"})
        hass.states.async_set("switch.hall_plug", "on", {"friendly_name": "Hall Plug"})

        await setup_tap_dial_automation(
            hass,
            {
                "button_1_scene": scene_id,
                "button_1_turn_off": [lamp2],
                "button_2_turn_off": [lamp2, "switch.hall_plug"],
                "button_3_turn_off": [lamp2, "light.hall", "switch.hall_plug"],
            },
            automation_id="dial_mixed",
            alias="Bedroom Dial",
            extra=[("dial_off_only", "Off Dial", {"button_1_turn_off": [lamp2]})],
        )

        with subscribed(hass) as sub:
            by_name = {sw["name"]: sw for sw in ws_events(sub)[0]["switches"]}

        mixed = by_name["Bedroom Dial"]
        assert mixed["zone_ids"] == [ZONE_ID]
        assert mixed["scenes"] == [
            {
                "zone_id": ZONE_ID,
                "key": "relax",
                "name": manager.scene_label(manager.zones[ZONE_ID], "relax"),
                "off": "Kitchen Ceiling",
            },
            {
                "zone_id": None,
                "key": None,
                "kind": "off",
                "name": "Off · Kitchen Ceiling, Hall Plug",
            },
            {
                "zone_id": None,
                "key": None,
                "kind": "off",
                "name": "Off · Kitchen Ceiling +2 more",
            },
            None,
        ]

        off_only = by_name["Off Dial"]
        assert off_only["zone_ids"] == [ZONE_TWO_ID]
        assert off_only["scenes"] == [
            {
                "zone_id": None,
                "key": None,
                "kind": "off",
                "name": "Off · Kitchen Ceiling",
            },
            None,
            None,
            None,
        ]


async def test_room_automation_helpers_order(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """collect_room_automations preserves blueprint helper order including time.* helpers."""
    specs = [
        (
            "wake_up.yaml",
            f"{DOMAIN}/wake_up.yaml",
            "wake",
            "Wake",
            {
                "zones": [SELECT],
                "off_after_helper": "input_number.off_after",
                "auto_off_helper": "input_boolean.auto_off",
                "wake_time_helper": "time.wake",
            },
        ),
        (
            "bedtime.yaml",
            f"{DOMAIN}/bedtime.yaml",
            "bedtime",
            "Bedtime",
            {
                "lights": ["light.living_room"],
                "bedtime_helper": "input_datetime.bedtime",
            },
        ),
        (
            "nightlight.yaml",
            f"{DOMAIN}/nightlight.yaml",
            "nightlight",
            "Nightlight",
            {
                "start_trigger": {
                    "trigger": "event",
                    "event_type": "scenic_zha_routine",
                    "event_data": {"routine": "bedtime", "phase": "started"},
                },
                "zones": [SELECT],
                "auto_off_minutes_helper": "input_number.nightlight_minutes",
                "auto_off_helper": "input_boolean.nightlight_auto_off",
            },
        ),
    ]
    await setup_blueprint_automations(hass, specs)
    label = lr.async_get(hass).async_create("Routines")
    for aid in ("wake", "bedtime", "nightlight"):
        entity_registry.async_update_entity(f"automation.{aid}", labels={label.label_id})
    target = RoomTarget(
        ZONE_ID,
        is_group=True,
        umbrella=False,
        area_id=None,
        entity_ids=(SELECT, "light.living_room"),
        lamp_entity_ids=(),
        plug_entity_ids=(),
        inner_zone_ids=(),
    )
    manager_stub = Mock(
        zones={},
        resolve_scene_key=lambda *_args: None,
        scene_label=lambda *_args: None,
    )
    routines = collect_room_automations(
        hass, label_id=label.label_id, targets=[target], manager=manager_stub
    )
    assert {r.entity_id: r.helpers for r in routines} == {
        "automation.wake": ("time.wake", "input_boolean.auto_off", "input_number.off_after"),
        "automation.bedtime": ("input_datetime.bedtime",),
        "automation.nightlight": (
            "input_boolean.nightlight_auto_off",
            "input_number.nightlight_minutes",
        ),
    }


async def test_bound_switch_sync_standalone_and_badge_import(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Standalone and badge-imported sync automations scope, hide, and gate config_id."""
    async with setup_two_zones(hass, device_registry, entity_registry, FakeTransport()) as (
        entry,
        zone1_lamps,
        zone2_lamps,
    ):
        manager = entry.runtime_data
        lamp1 = zone1_lamps[0].entity_id
        lamp2 = zone2_lamps[0].entity_id
        hass.states.async_set(lamp1, "on", {"friendly_name": "Ceiling Lamp"})
        hass.states.async_set(lamp2, "on", {"friendly_name": "Kitchen Ceiling"})

        await setup_blueprint_automations(
            hass,
            [
                (
                    "bound_switch_sync.yaml",
                    f"{DOMAIN}/bound_switch_sync.yaml",
                    "sync_standard",
                    "Kitchen Sync",
                    {
                        "switch_trigger": {"trigger": "event", "event_type": "zha_event"},
                        "lights": [lamp2],
                        "delay": 1.5,
                    },
                ),
                (
                    "bound_switch_sync.yaml",
                    "Picardas/bound_switch_sync.yaml",
                    "sync_badge",
                    "Hall Badge Sync",
                    {
                        "switch_trigger": {"trigger": "event", "event_type": "zha_event"},
                        "lights": [lamp1],
                        "delay": 0,
                    },
                ),
            ],
        )
        for aid in ("kitchen_sync", "hall_badge_sync"):
            entity_registry.async_update_entity(
                f"automation.{aid}", labels={manager.automations_label}
            )

        assert current_room_automation_ids(manager) == []
        assert scene_users(hass, manager, "relax", zone_id=ZONE_ID, check_routines=True) == []

        with subscribed(hass, admin=True) as admin_sub:
            admin_payload = ws_events(admin_sub)[0]
        assert admin_payload["room_automations"] == []
        by_name = {sw["name"]: sw for sw in admin_payload["switches"]}
        assert set(by_name) == {"Kitchen Sync", "Hall Badge Sync"}

        kitchen = by_name["Kitchen Sync"]
        assert kitchen["kind"] == "bound_switch_sync"
        assert kitchen["zone_ids"] == [ZONE_TWO_ID]
        assert kitchen["scenes"] == []
        assert kitchen["config_id"] == "sync_standard"
        assert kitchen["sync"] == [
            {
                "entity_id": "automation.kitchen_sync",
                "name": "Kitchen Sync",
                "lights": ["Kitchen Ceiling"],
                "delay": 1.5,
                "config_id": "sync_standard",
            }
        ]

        hall = by_name["Hall Badge Sync"]
        assert hall["kind"] == "bound_switch_sync"
        assert hall["zone_ids"] == [ZONE_ID]
        assert hall["scenes"] == []
        assert hall["config_id"] == "sync_badge"
        assert hall["sync"] == [
            {
                "entity_id": "automation.hall_badge_sync",
                "name": "Hall Badge Sync",
                "lights": ["Ceiling Lamp"],
                "delay": 0.0,
                "config_id": "sync_badge",
            }
        ]

        with subscribed(hass, admin=False) as user_sub:
            user_switches = ws_events(user_sub)[0]["switches"]
        for sw in user_switches:
            assert "config_id" not in sw
            for item in sw["sync"]:
                assert "config_id" not in item


async def test_bound_switch_sync_merges_and_disambiguates(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Syncs merge onto matching trigger devices, disambiguate gangs, and stay admin-gated."""
    async with setup_two_zones(hass, device_registry, entity_registry, FakeTransport()) as (
        entry,
        zone1_lamps,
        zone2_lamps,
    ):
        manager = entry.runtime_data
        lamp1 = zone1_lamps[0].entity_id
        lamp2 = zone2_lamps[0].entity_id
        hass.states.async_set(lamp1, "on", {"friendly_name": "Ceiling Lamp"})
        hass.states.async_set(lamp2, "on", {"friendly_name": "Kitchen Ceiling"})

        select1 = entity_registry.async_get_entity_id(
            "select", DOMAIN, manager.zones[ZONE_ID].unique_id
        )
        select2 = entity_registry.async_get_entity_id(
            "select", DOMAIN, manager.zones[ZONE_TWO_ID].unique_id
        )
        assert select1 is not None
        assert select2 is not None

        dimmer_id = _register_dimmer_device(hass, DIMMER_IEEE, "Hall Dimmer")
        detached_dev_id = _register_dimmer_device(hass, "00:17:88:01:20:00:00:01", "Wall Switch")
        zha_entry = MockConfigEntry(domain="zha")
        zha_entry.add_to_hass(hass)
        sensor_entry = entity_registry.async_get_or_create(
            "binary_sensor",
            "zha",
            "wall_switch_state",
            suggested_object_id="wall_switch",
            device_id=detached_dev_id,
        )
        zone_dev = device_registry.async_get_or_create(
            config_entry_id=zha_entry.entry_id,
            identifiers={("zha", "00:17:88:01:20:00:00:02")},
            name="Two Gang Whole Room",
        )
        detached_trigger = {
            "trigger": "device",
            "domain": "zha",
            "device_id": detached_dev_id,
            "type": "remote_button_short_release",
            "subtype": "turn_on",
        }
        zone_dev_trigger = {
            "trigger": "event",
            "event_type": "zha_event",
            "event_data": {"device_id": zone_dev.id},
        }

        await setup_blueprint_automations(
            hass,
            [
                (
                    "dimmer_switch.yaml",
                    f"{DOMAIN}/dimmer_switch.yaml",
                    "hall_dimmer",
                    "Hall Dimmer",
                    {"dimmer": dimmer_id, "scene_select": select1, "scene_1": "relax"},
                ),
                (
                    "detached_switch.yaml",
                    f"{DOMAIN}/detached_switch.yaml",
                    "gang_a",
                    "Gang A",
                    {
                        "switch_trigger": detached_trigger,
                        "scene_select": select1,
                        "lights": [lamp1],
                        "scene": "relax",
                    },
                ),
                (
                    "detached_switch.yaml",
                    f"{DOMAIN}/detached_switch.yaml",
                    "gang_b",
                    "Gang B",
                    {
                        "switch_trigger": detached_trigger,
                        "scene_select": select2,
                        "lights": [lamp2],
                        "scene": "read",
                    },
                ),
                (
                    "detached_switch.yaml",
                    f"{DOMAIN}/detached_switch.yaml",
                    "room_gang_a",
                    "Room Gang A",
                    {
                        "switch_trigger": zone_dev_trigger,
                        "scene_select": select1,
                        "scene": "relax",
                    },
                ),
                (
                    "detached_switch.yaml",
                    f"{DOMAIN}/detached_switch.yaml",
                    "room_gang_b",
                    "Room Gang B",
                    {
                        "switch_trigger": zone_dev_trigger,
                        "scene_select": select2,
                        "scene": "read",
                    },
                ),
                (
                    "bound_switch_sync.yaml",
                    f"{DOMAIN}/bound_switch_sync.yaml",
                    "sync_dimmer",
                    "Dimmer Sync",
                    {
                        "switch_trigger": {
                            "trigger": "event",
                            "event_type": "zha_event",
                            "event_data": {"device_ieee": DIMMER_IEEE.upper()},
                        },
                        "lights": [lamp1],
                        "delay": 1,
                    },
                ),
                (
                    "bound_switch_sync.yaml",
                    f"{DOMAIN}/bound_switch_sync.yaml",
                    "sync_gang_a",
                    "Gang A Sync",
                    {
                        "switch_trigger": {"trigger": "state", "entity_id": sensor_entry.entity_id},
                        "lights": [lamp1],
                        "delay": 0.5,
                    },
                ),
                (
                    "bound_switch_sync.yaml",
                    f"{DOMAIN}/bound_switch_sync.yaml",
                    "sync_room_b",
                    "Room Gang B Sync",
                    {
                        "switch_trigger": zone_dev_trigger,
                        "lights": [lamp2],
                        "delay": 1,
                    },
                ),
                (
                    "bound_switch_sync.yaml",
                    f"{DOMAIN}/bound_switch_sync.yaml",
                    "sync_ambiguous",
                    "Ambiguous Sync",
                    {
                        "switch_trigger": detached_trigger,
                        "lights": [lamp1, lamp2],
                        "delay": 2,
                    },
                ),
            ],
        )
        for aid in ("dimmer_sync", "gang_a_sync", "room_gang_b_sync", "ambiguous_sync"):
            entity_registry.async_update_entity(
                f"automation.{aid}", labels={manager.automations_label}
            )

        assert current_room_automation_ids(manager) == []

        with subscribed(hass, admin=True) as admin_sub:
            admin_payload = ws_events(admin_sub)[0]
        assert admin_payload["room_automations"] == []
        by_name = {sw["name"]: sw for sw in admin_payload["switches"]}
        assert set(by_name) == {
            "Hall Dimmer",
            "Gang A",
            "Gang B",
            "Room Gang A",
            "Room Gang B",
            "Ambiguous Sync",
        }
        assert [s["entity_id"] for s in by_name["Hall Dimmer"]["sync"]] == [
            "automation.dimmer_sync"
        ]
        assert by_name["Gang A"]["lights"] == ["Ceiling Lamp"]
        assert by_name["Gang A"]["sync"] == [
            {
                "entity_id": "automation.gang_a_sync",
                "name": "Gang A Sync",
                "lights": ["Ceiling Lamp"],
                "delay": 0.5,
                "config_id": "sync_gang_a",
            }
        ]
        assert by_name["Gang B"]["lights"] == ["Kitchen Ceiling"]
        assert "sync" not in by_name["Gang B"]
        assert "lights" not in by_name["Room Gang A"]
        assert "sync" not in by_name["Room Gang A"]
        assert [s["entity_id"] for s in by_name["Room Gang B"]["sync"]] == [
            "automation.room_gang_b_sync"
        ]
        assert by_name["Ambiguous Sync"]["kind"] == "bound_switch_sync"
        assert set(by_name["Ambiguous Sync"]["zone_ids"]) == {ZONE_ID, ZONE_TWO_ID}

        with subscribed(hass, admin=False) as user_sub:
            user_switches = ws_events(user_sub)[0]["switches"]
        for sw in user_switches:
            assert "config_id" not in sw
            for item in sw.get("sync", ()):
                assert "config_id" not in item
