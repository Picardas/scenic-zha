"""Tests for reading the Scenic-ZHA blueprint automations: which scenes a switch or routine uses."""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, label_registry as lr
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.routines import RoomTarget, collect_room_automations

from .common import (
    COLORS_TWO,
    SELECT,
    ZONE_ID,
    ZONE_TWO_ID,
    FakeTransport,
    setup_blueprint_automations,
    setup_dimmer_automation,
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


async def _setup_scene_user(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    user: str,
    command: str,
) -> None:
    """Create the routine or switch automation used by `test_scene_in_use_refusals`."""
    if user == "routine":
        await setup_blueprint_automations(
            hass,
            [
                (
                    "nightlight.yaml",
                    f"{DOMAIN}/nightlight.yaml",
                    "bedtime",
                    "Bedtime",
                    {
                        "start_trigger": {"trigger": "event", "event_type": "bedtime_started"},
                        "zones": [SELECT],
                        "scene": "custom:a",
                    },
                )
            ],
        )
    elif user.startswith("coming_home_"):
        await setup_blueprint_automations(
            hass,
            [
                (
                    "coming_home.yaml",
                    f"{DOMAIN}/coming_home.yaml",
                    "coming_home",
                    "Coming Home",
                    {
                        "zones": [SELECT],
                        "scene": "relax",
                        "late_night_mode": user.removeprefix("coming_home_"),
                        "late_scene": "custom:a",
                    },
                )
            ],
        )
    elif user == "dimmer":
        scene_target = "relax" if command == "rename_builtin" else "custom:a"
        await setup_dimmer_automation(hass, {"scene_1": scene_target}, scene_select=SELECT)
    elif user == "detached_switch":
        await setup_blueprint_automations(
            hass,
            [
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
                )
            ],
        )
    else:
        scene_id = er.async_get(hass).async_get_entity_id(
            "scene", DOMAIN, f"{loaded.runtime_data.zones[ZONE_ID].unique_id}_custom:a"
        )
        await setup_tap_dial_automation(
            hass, {f"button_{n}_scene": scene_id for n in (1, 2, 3, 4)}, alias="Dial"
        )


@pytest.mark.parametrize(
    ("user", "command", "refusal"),
    [
        ("routine", "delete", "Bedtime uses custom:a"),
        ("routine", "rename", "Bedtime uses custom:a"),
        ("dimmer", "rename_builtin", "Living Room Dimmer uses Relax"),
        ("dimmer", "delete", "Living Room Dimmer uses custom:a"),
        ("tap_dial", "remove", "Dial uses custom:a"),
        ("tap_dial", "rename", None),
        ("routine", "remove", None),
        ("coming_home_scene", "delete", "Coming Home uses custom:a"),
        ("coming_home_same", "delete", None),
        ("coming_home_skip", "delete", None),
        ("detached_switch", "delete", "Wall Switch uses custom:a"),
    ],
)
async def test_scene_in_use_refusals(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    user: str,
    command: str,
    refusal: str | None,
) -> None:
    """A scene used by a switch or routine can't be deleted, renamed or (switches only) removed."""
    await _setup_scene_user(hass, loaded, user, command)
    admin = ws_clients["admin"]
    if command == "delete":
        reply = await ws_send(
            admin, type=f"{DOMAIN}/delete_palette", zone_id=ZONE_ID, palette_id="custom:a"
        )
    elif command == "rename":
        reply = await ws_send(
            admin,
            type=f"{DOMAIN}/save_palette",
            zone_id=ZONE_ID,
            palette_id="custom:a",
            name="Renamed",
            colors=COLORS_TWO,
        )
    elif command == "rename_builtin":
        reply = await ws_send(
            admin,
            type=f"{DOMAIN}/save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="relax",
            name="Evening Relax",
        )
    else:
        reply = await ws_send(
            admin, type=f"{DOMAIN}/set_zone_scenes", zone_id=ZONE_ID, scenes=["custom:b"]
        )

    assert ws_error(reply) == (IN_USE if refusal else None)
    if refusal:
        assert reply["error"]["message"] == refusal


@pytest.mark.parametrize(
    ("target_zone", "scene_ref", "command", "refusal"),
    [
        ("same", "Sleep Glow", "rename", "Bedtime uses Sleep Glow"),
        ("same", "Savanna sunset", "rename", "Bedtime uses Sleep Glow"),
        ("other", "Sleep Glow", "rename", None),
        ("same", "Sleep Glow", "remove", "Bedtime uses Sleep Glow"),
        ("same", "Savanna sunset", "remove", None),
    ],
)
async def test_builtin_room_custom_name_routine_refusals(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    hass_ws_client: WebSocketGenerator,
    target_zone: str,
    scene_ref: str,
    command: str,
    refusal: str | None,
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

        admin = await hass_ws_client(hass)
        await ws_ok(
            admin,
            "save_zone_scene",
            zone_id=ZONE_ID,
            scene_key="savanna_sunset",
            name="Sleep Glow",
        )

        await setup_blueprint_automations(
            hass,
            [
                (
                    "nightlight.yaml",
                    f"{DOMAIN}/nightlight.yaml",
                    "bedtime",
                    "Bedtime",
                    {
                        "start_trigger": {"trigger": "event", "event_type": "bedtime_started"},
                        "zones": [select_one if target_zone == "same" else select_two],
                        "scene": scene_ref,
                    },
                )
            ],
        )

        if command == "rename":
            reply = await ws_send(
                admin,
                type=f"{DOMAIN}/save_zone_scene",
                zone_id=ZONE_ID,
                scene_key="savanna_sunset",
                name="Sunset Renamed",
            )
        else:
            reply = await ws_send(
                admin,
                type=f"{DOMAIN}/set_zone_scenes",
                zone_id=ZONE_ID,
                scenes=["relax", "bright"],
            )

        assert ws_error(reply) == (IN_USE if refusal else None)
        if refusal:
            assert reply["error"]["message"] == refusal


@pytest.mark.parametrize("kind", ["dimmer_list", "dimmer_cycle", "tap_dial", "detached_switch"])
async def test_switches_in_subscribe(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    kind: str,
) -> None:
    """Subscribe lists each switch with its rooms, scenes, and admin config_id."""
    manager = loaded.runtime_data
    if kind == "tap_dial":
        scene_id = er.async_get(hass).async_get_entity_id(
            "scene", DOMAIN, f"{manager.zones[ZONE_ID].unique_id}_custom:a"
        )
        await setup_tap_dial_automation(
            hass,
            {f"button_{n}_scene": scene_id for n in (1, 2, 3, 4)},
            automation_id="dial",
            alias="Dial",
        )
    elif kind == "detached_switch":
        await setup_blueprint_automations(
            hass,
            [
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
                )
            ],
        )
    else:
        extra = (
            {"scene_1": "custom:a", "scene_2": "Custom:A", "scene_3": "custom:b"}
            if kind == "dimmer_list"
            else {}
        )
        await setup_dimmer_automation(hass, extra, scene_select=SELECT)

    with subscribed(hass) as admin_sub:
        payload = ws_events(admin_sub)[0]
    (admin_switch,) = payload["switches"]
    assert payload["room_automations"] == []

    assert admin_switch.pop("config_id") is not None
    expected_kind = kind if kind in ("tap_dial", "detached_switch") else "hue_dimmer"
    assert admin_switch["kind"] == expected_kind
    assert admin_switch["zone_ids"] == [ZONE_ID]
    scenes = admin_switch["scenes"]
    assert all(scene["zone_id"] == ZONE_ID for scene in scenes)
    if kind == "dimmer_list":
        assert [scene["key"] for scene in scenes] == ["custom:a", "custom:b"]
    elif kind == "tap_dial":
        assert [scene["key"] for scene in scenes] == ["custom:a"] * 4
    elif kind == "detached_switch":
        assert [scene["key"] for scene in scenes] == ["custom:a"]
    else:
        assert [scene["key"] for scene in scenes] == [
            scene.key for scene in manager.zone_ordered_scenes(manager.zones[ZONE_ID])
        ]
    assert all(
        scene["name"] == manager.scene_label(manager.zones[ZONE_ID], scene["key"])
        for scene in scenes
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


@pytest.mark.parametrize(
    ("filename", "automation_id", "alias", "inputs", "expected"),
    [
        (
            "wake_up.yaml",
            "wake",
            "Wake",
            {
                "zones": [SELECT],
                "off_after_helper": "input_number.off_after",
                "auto_off_helper": "input_boolean.auto_off",
                "wake_time_helper": "time.wake",
            },
            ("time.wake", "input_boolean.auto_off", "input_number.off_after"),
        ),
        (
            "bedtime.yaml",
            "bedtime",
            "Bedtime",
            {
                "lights": ["light.living_room"],
                "bedtime_helper": "input_datetime.bedtime",
            },
            ("input_datetime.bedtime",),
        ),
        (
            "nightlight.yaml",
            "nightlight",
            "Nightlight",
            {
                "start_trigger": {"trigger": "event", "event_type": "bedtime_started"},
                "zones": [SELECT],
                "auto_off_minutes_helper": "input_number.nightlight_minutes",
                "auto_off_helper": "input_boolean.nightlight_auto_off",
            },
            (
                "input_boolean.nightlight_auto_off",
                "input_number.nightlight_minutes",
            ),
        ),
    ],
    ids=["wake_time", "bedtime", "nightlight"],
)
async def test_room_automation_helpers_order(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    filename: str,
    automation_id: str,
    alias: str,
    inputs: dict[str, Any],
    expected: tuple[str, ...],
) -> None:
    """collect_room_automations preserves blueprint helper order including time.* helpers."""
    await setup_blueprint_automations(
        hass, [(filename, f"{DOMAIN}/{filename}", automation_id, alias, inputs)]
    )
    label = lr.async_get(hass).async_create("Routines")
    entity_registry.async_update_entity(f"automation.{automation_id}", labels={label.label_id})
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
    (routine,) = collect_room_automations(
        hass, label_id=label.label_id, targets=[target], manager=manager_stub
    )
    assert routine.helpers == expected
