"""Tests for reading the Scenic-ZHA blueprint automations: which scenes a switch or routine uses."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.const import ATTR_RESTORED, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.scenic_zha import dashboard
from custom_components.scenic_zha.const import CONF_AUTOMATIONS_LABEL, DOMAIN
from custom_components.scenic_zha.routines import routine_helpers

from .common import (
    GROUP,
    GROUP_TWO,
    SELECT,
    ZONE_TWO_ID,
    FakeTransport,
    lamp,
    setup_blueprint_automations,
    setup_two_zones,
    subscribed,
    ws_error,
    ws_events,
    ws_pushed,
    ws_send,
)
from .conftest import ZONE_ID
from .test_remote_blueprints import (  # noqa: F401
    TAP_DIAL_PATH,
    _setup_dimmer_automation,
    tap_dial,
)

pytestmark = pytest.mark.usefixtures("cleanup_automations")

IN_USE = "scene_in_use"


@pytest.mark.parametrize(
    ("user", "command", "refusal"),
    [
        ("routine", "delete", "Bedtime uses custom:a"),
        ("routine", "rename", "Bedtime uses custom:a"),
        ("dimmer", "rename_builtin", "Living Room Dimmer uses Relax"),
        ("dimmer", "delete", "Living Room Dimmer uses custom:a"),
        ("tap_dial", "remove", "Dial uses custom:a"),
        ("routine", "remove", None),
    ],
)
async def test_scene_in_use_refusals(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    tap_dial: str,  # noqa: F811
    user: str,
    command: str,
    refusal: str | None,
) -> None:
    """A scene used by a switch or routine can't be deleted, renamed or (switches only) removed."""
    if user == "routine":
        await setup_blueprint_automations(
            hass,
            [
                (
                    "bedtime.yaml",
                    f"{DOMAIN}/bedtime.yaml",
                    "bedtime",
                    "Bedtime",
                    {"nightlight_zones": [SELECT], "nightlight_scene": "custom:a"},
                )
            ],
        )
    elif user == "dimmer":
        scene_target = "relax" if command == "rename_builtin" else "custom:a"
        await _setup_dimmer_automation(hass, {"scene_1": scene_target}, scene_select=SELECT)
    else:
        scene_id = er.async_get(hass).async_get_entity_id(
            "scene", DOMAIN, f"{loaded.runtime_data.zones[ZONE_ID].unique_id}_custom:a"
        )
        inputs = {f"button_{n}_scene": scene_id for n in (1, 2, 3, 4)}
        assert await async_setup_component(
            hass,
            AUTOMATION_DOMAIN,
            {
                AUTOMATION_DOMAIN: [
                    {
                        "alias": "Dial",
                        "use_blueprint": {
                            "path": TAP_DIAL_PATH,
                            "input": {"tap_dial": tap_dial, **inputs},
                        },
                    }
                ]
            },
        )
        await hass.async_block_till_done()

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
            colors=[
                {"rgb": [255, 100, 50], "brightness": 80},
                {"rgb": [50, 100, 255], "brightness": 60},
            ],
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
    entry, _zone1_lamps, _zone2_lamps = await setup_two_zones(
        hass, device_registry, entity_registry, FakeTransport()
    )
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
    add_reply = await ws_send(
        admin,
        type=f"{DOMAIN}/save_zone_scene",
        zone_id=ZONE_ID,
        scene_key="savanna_sunset",
        name="Sleep Glow",
    )
    assert add_reply["success"] is True

    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime",
                "Bedtime",
                {
                    "nightlight_zones": [select_one if target_zone == "same" else select_two],
                    "nightlight_scene": scene_ref,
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


@pytest.mark.parametrize("kind", ["dimmer_list", "dimmer_cycle", "tap_dial"])
async def test_switches_in_subscribe(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    tap_dial: str,  # noqa: F811
    kind: str,
) -> None:
    """Subscribe lists each switch with its rooms and scenes; only admins get the config id."""
    manager = loaded.runtime_data
    if kind == "tap_dial":
        scene_id = er.async_get(hass).async_get_entity_id(
            "scene", DOMAIN, f"{manager.zones[ZONE_ID].unique_id}_custom:a"
        )
        inputs = {f"button_{n}_scene": scene_id for n in (1, 2, 3, 4)}
        assert await async_setup_component(
            hass,
            AUTOMATION_DOMAIN,
            {
                AUTOMATION_DOMAIN: [
                    {
                        "id": "dial",
                        "alias": "Dial",
                        "use_blueprint": {
                            "path": TAP_DIAL_PATH,
                            "input": {"tap_dial": tap_dial, **inputs},
                        },
                    }
                ]
            },
        )
        await hass.async_block_till_done()
    else:
        extra = (
            {"scene_1": "custom:a", "scene_2": "Custom:A", "scene_3": "custom:b"}
            if kind == "dimmer_list"
            else {}
        )
        await _setup_dimmer_automation(hass, extra, scene_select=SELECT)

    with subscribed(hass) as admin_sub, subscribed(hass, admin=False) as user_sub:
        (admin_switch,) = ws_events(admin_sub)[0]["switches"]
        (user_switch,) = ws_events(user_sub)[0]["switches"]

    assert admin_switch.pop("config_id") is not None
    assert "config_id" not in user_switch
    assert admin_switch == user_switch
    assert admin_switch["kind"] == ("tap_dial" if kind == "tap_dial" else "hue_dimmer")
    assert admin_switch["zone_ids"] == [ZONE_ID]
    scenes = admin_switch["scenes"]
    assert all(scene["zone_id"] == ZONE_ID for scene in scenes)
    if kind == "dimmer_list":
        assert [scene["key"] for scene in scenes] == ["custom:a", "custom:b"]
    elif kind == "tap_dial":
        assert [scene["key"] for scene in scenes] == ["custom:a"] * 4
    else:
        assert [scene["key"] for scene in scenes] == [
            scene.key for scene in manager.zone_ordered_scenes(manager.zones[ZONE_ID])
        ]
    assert all(
        scene["name"] == manager.scene_label(manager.zones[ZONE_ID], scene["key"])
        for scene in scenes
    )


@pytest.mark.parametrize("wake_time", ["input_datetime.wake", "time.wake"])
async def test_routine_helpers_follow_the_automation_order(
    hass: HomeAssistant, wake_time: str
) -> None:
    """Helpers come in blueprint input order, then order of appearance, then by reference."""
    await setup_blueprint_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake",
                "Wake",
                {
                    "zones": [SELECT],
                    "off_after_helper": "input_number.off_after",
                    "auto_off_helper": "input_boolean.auto_off",
                    "wake_time_helper": wake_time,
                },
            )
        ],
    )
    assert routine_helpers(hass, "automation.wake") == [
        wake_time,
        "input_boolean.auto_off",
        "input_number.off_after",
    ]


async def test_bedtime_routine_helpers_follow_blueprint_order(hass: HomeAssistant) -> None:
    """Bedtime helpers follow _BLUEPRINT_HELPER_INPUTS order."""
    await setup_blueprint_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime",
                "Bedtime",
                {
                    "nightlight_minutes_helper": "input_number.nightlight_minutes",
                    "nightlight_auto_off_helper": "input_boolean.nightlight_auto_off",
                    "use_nightlights_helper": "input_boolean.use_nightlights",
                    "bedtime_helper": "input_datetime.bedtime",
                },
            )
        ],
    )
    assert routine_helpers(hass, "automation.bedtime") == [
        "input_datetime.bedtime",
        "input_boolean.use_nightlights",
        "input_boolean.nightlight_auto_off",
        "input_number.nightlight_minutes",
    ]


async def test_routine_helpers_keep_order_of_appearance(hass: HomeAssistant) -> None:
    """A hand-written automation lists its helpers as written, toggles included."""
    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
                {
                    "id": "plain",
                    "alias": "Plain",
                    "triggers": {"trigger": "state", "entity_id": "input_select.mode"},
                    "actions": [
                        {
                            "action": "input_boolean.turn_on",
                            "target": {"entity_id": "input_boolean.b"},
                        },
                        {
                            "action": "input_number.set_value",
                            "target": {"entity_id": "input_number.a"},
                        },
                    ],
                }
            ]
        },
    )
    await hass.async_block_till_done()
    # Order of appearance in the config, not type then A-Z (input_select would come first).
    assert routine_helpers(hass, "automation.plain") == [
        "input_select.mode",
        "input_boolean.b",
        "input_number.a",
    ]


async def test_routine_helpers_found_in_old_style_action_list(hass: HomeAssistant) -> None:
    """An automation written with the old `action:` list key still shows its helpers."""
    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
                {
                    "id": "old",
                    "alias": "Old",
                    "trigger": {"platform": "time", "at": "input_datetime.when"},
                    "action": [
                        {
                            "service": "input_boolean.turn_off",
                            "target": {"entity_id": "input_boolean.guest"},
                        },
                        {
                            "service": "input_number.set_value",
                            "target": {"entity_id": "input_number.wait"},
                            "data": {"value": 5},
                        },
                    ],
                }
            ]
        },
    )
    await hass.async_block_till_done()
    assert routine_helpers(hass, "automation.old") == [
        "input_datetime.when",
        "input_boolean.guest",
        "input_number.wait",
    ]


async def test_room_automations_light_group_exclusions_and_admin_gating(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Labelled room automations and scripts match zone/area and skip switches/disabled."""
    hass.config_entries.async_update_entry(
        loaded, options={**loaded.options, CONF_AUTOMATIONS_LABEL: "scenic_zha"}
    )
    for lamp_id in ("light.lamp_01", "light.lamp_02"):
        entry = entity_registry.async_get_or_create(
            "light", "zha", f"{lamp_id}_uid", suggested_object_id=lamp_id.split(".")[1]
        )
        entity_registry.async_update_entity(entry.entity_id, area_id="living_room")

    assert await async_setup_component(
        hass,
        AUTOMATION_DOMAIN,
        {
            AUTOMATION_DOMAIN: [
                {
                    "id": "motion_uid",
                    "alias": "Living Motion",
                    "triggers": {
                        "trigger": "state",
                        "entity_id": "binary_sensor.living_motion",
                        "to": "on",
                    },
                    "conditions": [
                        {
                            "condition": "state",
                            "entity_id": "input_boolean.motion_enabled",
                            "state": "on",
                        }
                    ],
                    "actions": [
                        {
                            "action": "light.turn_on",
                            "target": {"entity_id": "light.zone_group"},
                        }
                    ],
                },
                {
                    "id": "blinds_uid",
                    "alias": "Close Blinds",
                    "triggers": {"trigger": "sun", "event": "sunset"},
                    "actions": [
                        {
                            "action": "cover.close_cover",
                            "target": {"entity_id": "cover.living_room_blinds"},
                        },
                        {
                            "action": "input_boolean.turn_on",
                            "target": {"entity_id": "input_boolean.blinds_closed"},
                        },
                    ],
                },
                {
                    "id": "unlabelled_uid",
                    "alias": "Unlabelled Auto",
                    "triggers": {"trigger": "sun", "event": "sunset"},
                    "actions": [
                        {
                            "action": "light.turn_on",
                            "target": {"entity_id": "light.zone_group"},
                        }
                    ],
                },
                {
                    "id": "disabled_uid",
                    "alias": "Disabled Auto",
                    "triggers": {"trigger": "sun", "event": "sunset"},
                    "actions": [
                        {
                            "action": "light.turn_off",
                            "target": {"entity_id": "light.zone_group"},
                        }
                    ],
                },
                {
                    "id": "dimmer_uid",
                    "alias": "Living Room Dimmer",
                    "triggers": {"trigger": "sun", "event": "sunset"},
                    "actions": [
                        {
                            "action": "light.turn_on",
                            "target": {"entity_id": "light.zone_group"},
                        }
                    ],
                },
            ]
        },
    )
    await hass.async_block_till_done()
    for eid in (
        "automation.living_motion",
        "automation.close_blinds",
        "automation.disabled_auto",
        "automation.living_room_dimmer",
    ):
        entity_registry.async_update_entity(eid, labels={"scenic_zha"})
    entity_registry.async_update_entity("automation.close_blinds", area_id="living_room")
    entity_registry.async_update_entity(
        "automation.disabled_auto",
        area_id="living_room",
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    orphan = entity_registry.async_get_or_create(
        "automation", "automation", "orphan_uid", suggested_object_id="orphan_auto"
    )
    entity_registry.async_update_entity(
        orphan.entity_id, area_id="living_room", labels={"scenic_zha"}
    )
    hass.states.async_set(orphan.entity_id, "unavailable", {ATTR_RESTORED: True})
    script = entity_registry.async_get_or_create(
        "script", "script", "living_script_uid", suggested_object_id="living_script"
    )
    entity_registry.async_update_entity(
        script.entity_id, area_id="living_room", labels={"scenic_zha"}
    )

    # Mark dimmer as a collected switch to verify exclusion even when targeting the group light.
    with (
        patch(
            "custom_components.scenic_zha.dashboard.collect_switches",
            return_value=[
                type(
                    "Sw",
                    (),
                    {
                        "entity_id": "automation.living_room_dimmer",
                        "name": "Living Room Dimmer",
                        "kind": "hue_dimmer",
                        "zone_ids": (ZONE_ID,),
                        "scenes": (),
                    },
                )()
            ],
        ),
        subscribed(hass) as admin_sub,
    ):
        admin_rows = ws_events(admin_sub)[0]["room_automations"]

    assert [r["entity_id"] for r in admin_rows] == [
        "automation.close_blinds",
        "automation.living_motion",
        "script.living_script",
    ]
    assert admin_rows[1] == {
        "entity_id": "automation.living_motion",
        "zone_ids": [ZONE_ID],
        "light_entity_ids": [],
        "helpers": ["input_boolean.motion_enabled"],
        "config_id": "motion_uid",
    }


async def test_room_automations_individual_lights_precedence_and_bulb_refs(
    hass: HomeAssistant,
    make_entry: Any,
    zha: None,
    group_device: dr.DeviceEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test single-zone light-group matching, multi-lamp promotion, and exclusions."""
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    lamp_objs = [lamp(1), lamp(2), lamp(3), lamp(4)]
    lamp_entries: dict[int, er.RegistryEntry] = {}
    lamp_devices: dict[int, dr.DeviceEntry] = {}
    for idx, item in enumerate(lamp_objs, start=1):
        dev = device_registry.async_get_or_create(
            config_entry_id=zha_entry.entry_id,
            identifiers={("zha", item.ieee)},
            name=f"Lamp {idx:02d}",
        )
        ent = entity_registry.async_get_or_create(
            "light",
            "zha",
            f"{item.ieee}-11",
            suggested_object_id=f"lamp_{idx:02d}",
            config_entry=zha_entry,
            device_id=dev.id,
        )
        lamp_devices[idx] = dev
        lamp_entries[idx] = ent

    # Whole House umbrella covers lamps 1-4; Living group covers 1-2;
    # Single lamp 3 shares Living's area; single lamp 4 is alone in Office.
    for dev_id, area in (
        (group_device.id, "living_room"),
        (lamp_devices[1].id, "living_room"),
        (lamp_devices[2].id, "living_room"),
        (lamp_devices[3].id, "living_room"),
        (lamp_devices[4].id, "office"),
    ):
        device_registry.async_update_device(dev_id, area_id=area)

    umbrella_id, living_id = ZONE_TWO_ID, str(GROUP)
    lamp3_id, lamp4_id = lamp_objs[2].ieee, lamp_objs[3].ieee

    def fake_lamps(_hass: HomeAssistant, zone: Any, *, include_unavailable: bool = False) -> list:
        if zone.zone_id == umbrella_id:
            return lamp_objs
        if zone.zone_id == living_id:
            return lamp_objs[:2]
        if zone.zone_id == lamp3_id:
            return [lamp_objs[2]]
        return [lamp_objs[3]]

    entity_registry.async_get_or_create(
        "light", "zha", "whole_house_uid", suggested_object_id="whole_house"
    )
    entity_registry.async_get_or_create(
        "light", "other", "unrelated_light_uid", suggested_object_id="unrelated"
    )
    entity_registry.async_get_or_create(
        "scene", "other", "unrelated_scene_uid", suggested_object_id="unrelated_scene"
    )
    entry = make_entry(
        zones=[
            {"group_id": GROUP_TWO, "entity_id": "light.whole_house"},
            {"group_id": GROUP, "entity_id": "light.zone_group"},
            {"group_id": None, "entity_id": lamp_entries[3].id, "ieee": lamp3_id},
            {"group_id": None, "entity_id": lamp_entries[4].id, "ieee": lamp4_id},
        ]
    )

    with (
        patch("custom_components.scenic_zha.manager.async_zone_lamps", side_effect=fake_lamps),
        patch("custom_components.scenic_zha.manager.async_find_rooms", return_value=None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        living_zone = entry.runtime_data.zones[living_id]
        living_select_id = entity_registry.async_get_entity_id(
            "select", DOMAIN, living_zone.unique_id
        )
        living_switch_id = entity_registry.async_get_entity_id(
            "switch", DOMAIN, f"{living_zone.unique_id}_dynamic"
        )
        first_scene = entry.runtime_data.zone_ordered_scenes(living_zone)[0]
        living_scene_id = entity_registry.async_get_entity_id(
            "scene", DOMAIN, f"{living_zone.unique_id}_{first_scene.key}"
        )
        assert living_select_id is not None
        assert living_switch_id is not None
        assert living_scene_id is not None

        assert await async_setup_component(
            hass,
            AUTOMATION_DOMAIN,
            {
                AUTOMATION_DOMAIN: [
                    # Area-only non-light automations must be excluded.
                    {
                        "id": "living_blinds",
                        "alias": "Living Blinds",
                        "triggers": {"trigger": "sun", "event": "sunset"},
                        "actions": [
                            {
                                "action": "cover.close_cover",
                                "target": {"entity_id": "cover.blinds"},
                            }
                        ],
                    },
                    {
                        "id": "office_fan",
                        "alias": "Office Fan",
                        "triggers": {"trigger": "sun", "event": "sunset"},
                        "actions": [
                            {"action": "fan.turn_on", "target": {"entity_id": "fan.office"}}
                        ],
                    },
                    # Zone entity / device references match living group only.
                    {
                        "id": "group_light_auto",
                        "alias": "Group Light Auto",
                        "triggers": {"trigger": "time", "at": "20:00:00"},
                        "actions": [
                            {
                                "action": "light.turn_on",
                                "target": {"entity_id": "light.zone_group"},
                            }
                        ],
                    },
                    {
                        "id": "group_select_auto",
                        "alias": "Group Select Auto",
                        "triggers": {"trigger": "time", "at": "20:05:00"},
                        "actions": [
                            {
                                "action": "select.select_option",
                                "target": {"entity_id": living_select_id},
                                "data": {"option": "Relax"},
                            }
                        ],
                    },
                    {
                        "id": "group_scene_auto",
                        "alias": "Group Scene Auto",
                        "triggers": {"trigger": "time", "at": "20:10:00"},
                        "actions": [
                            {
                                "action": "scene.turn_on",
                                "target": {"entity_id": living_scene_id},
                            }
                        ],
                    },
                    {
                        "id": "group_switch_auto",
                        "alias": "Group Switch Auto",
                        "triggers": {"trigger": "time", "at": "20:15:00"},
                        "actions": [
                            {
                                "action": "switch.turn_off",
                                "target": {"entity_id": living_switch_id},
                            }
                        ],
                    },
                    {
                        "id": "group_device_auto",
                        "alias": "Group Device Auto",
                        "triggers": {
                            "trigger": "device",
                            "domain": "zha",
                            "device_id": group_device.id,
                            "type": "turned_on",
                        },
                        "actions": [{"delay": "00:00:05"}],
                    },
                    # Single member lamp references stay on that lamp page only.
                    {
                        "id": "lamp1_entity",
                        "alias": "Lamp 1 Entity",
                        "triggers": {"trigger": "time", "at": "23:00:00"},
                        "actions": [
                            {
                                "action": "light.turn_off",
                                "target": {"entity_id": lamp_entries[1].entity_id},
                            }
                        ],
                    },
                    {
                        "id": "lamp2_device",
                        "alias": "Lamp 2 Device",
                        "triggers": {
                            "trigger": "device",
                            "domain": "zha",
                            "device_id": lamp_devices[2].id,
                            "type": "turned_on",
                        },
                        "actions": [{"delay": "00:00:05"}],
                    },
                    # Multiple member lamps in one zone show on the zone only.
                    {
                        "id": "both_living_lamps",
                        "alias": "Both Living Lamps",
                        "triggers": {"trigger": "time", "at": "23:10:00"},
                        "actions": [
                            {
                                "action": "light.turn_off",
                                "target": {
                                    "entity_id": [
                                        lamp_entries[1].entity_id,
                                        lamp_entries[2].entity_id,
                                    ]
                                },
                            }
                        ],
                    },
                    # Group light plus a member lamp shows on the zone only.
                    {
                        "id": "group_plus_lamp1",
                        "alias": "Group Plus Lamp 1",
                        "triggers": {"trigger": "time", "at": "23:15:00"},
                        "actions": [
                            {
                                "action": "light.turn_on",
                                "target": {
                                    "entity_id": [
                                        "light.zone_group",
                                        lamp_entries[1].entity_id,
                                    ]
                                },
                            }
                        ],
                    },
                    # Template reference to single-light zone lamp 3.
                    {
                        "id": "lamp3_template",
                        "alias": "Lamp 3 Template",
                        "triggers": {
                            "trigger": "template",
                            "value_template": (
                                f"{{{{ is_state('{lamp_entries[3].entity_id}', 'on') }}}}"
                            ),
                        },
                        "actions": [{"delay": "00:00:05"}],
                    },
                    # Exclusions: multi-zone, cross-zone bulbs, outside light/scene, umbrella.
                    {
                        "id": "two_zones",
                        "alias": "Two Zones",
                        "triggers": {"trigger": "time", "at": "23:20:00"},
                        "actions": [
                            {
                                "action": "light.turn_off",
                                "target": {
                                    "entity_id": [
                                        "light.zone_group",
                                        lamp_entries[4].entity_id,
                                    ]
                                },
                            }
                        ],
                    },
                    {
                        "id": "cross_zone_bulbs",
                        "alias": "Cross Zone Bulbs",
                        "triggers": {"trigger": "time", "at": "23:25:00"},
                        "actions": [
                            {
                                "action": "light.turn_off",
                                "target": {
                                    "entity_id": [
                                        lamp_entries[1].entity_id,
                                        lamp_entries[4].entity_id,
                                    ]
                                },
                            }
                        ],
                    },
                    {
                        "id": "group_plus_outside_light",
                        "alias": "Group Plus Outside Light",
                        "triggers": {"trigger": "time", "at": "23:30:00"},
                        "actions": [
                            {
                                "action": "light.turn_off",
                                "target": {"entity_id": ["light.zone_group", "light.unrelated"]},
                            }
                        ],
                    },
                    {
                        "id": "group_plus_outside_scene",
                        "alias": "Group Plus Outside Scene",
                        "triggers": {"trigger": "time", "at": "23:35:00"},
                        "actions": [
                            {
                                "action": "light.turn_on",
                                "target": {"entity_id": "light.zone_group"},
                            },
                            {
                                "action": "scene.turn_on",
                                "target": {"entity_id": "scene.unrelated_scene"},
                            },
                        ],
                    },
                    {
                        "id": "umbrella_only",
                        "alias": "Umbrella Only",
                        "triggers": {"trigger": "time", "at": "23:40:00"},
                        "actions": [
                            {
                                "action": "light.turn_off",
                                "target": {"entity_id": "light.whole_house"},
                            }
                        ],
                    },
                    {
                        "id": "group_plus_umbrella",
                        "alias": "Group Plus Umbrella",
                        "triggers": {"trigger": "time", "at": "23:45:00"},
                        "actions": [
                            {
                                "action": "light.turn_off",
                                "target": {"entity_id": ["light.zone_group", "light.whole_house"]},
                            }
                        ],
                    },
                    # False-positive guard: lamp 1 only in description, action is light.turn_on.
                    {
                        "id": "false_pos",
                        "alias": "False Positive",
                        "description": f"Not really about {lamp_entries[1].entity_id}",
                        "triggers": {"trigger": "time", "at": "12:00:00"},
                        "actions": [
                            {
                                "action": "light.turn_on",
                                "target": {"entity_id": "light.unrelated"},
                            }
                        ],
                    },
                ]
            },
        )
        await hass.async_block_till_done()
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, CONF_AUTOMATIONS_LABEL: "scenic_zha"}
        )
        for auto_id in (
            "automation.living_blinds",
            "automation.office_fan",
            "automation.group_light_auto",
            "automation.group_select_auto",
            "automation.group_scene_auto",
            "automation.group_switch_auto",
            "automation.group_device_auto",
            "automation.lamp_1_entity",
            "automation.lamp_2_device",
            "automation.both_living_lamps",
            "automation.group_plus_lamp_1",
            "automation.lamp_3_template",
            "automation.two_zones",
            "automation.cross_zone_bulbs",
            "automation.group_plus_outside_light",
            "automation.group_plus_outside_scene",
            "automation.umbrella_only",
            "automation.group_plus_umbrella",
            "automation.false_positive",
        ):
            entity_registry.async_update_entity(auto_id, labels={"scenic_zha"})
        entity_registry.async_update_entity("automation.living_blinds", area_id="living_room")
        entity_registry.async_update_entity("automation.office_fan", area_id="office")
        hass.states.async_set(lamp_entries[1].entity_id, STATE_ON)

        with subscribed(hass) as sub:
            event = ws_events(sub)[0]
        rows = {row["entity_id"]: row for row in event["room_automations"]}
        overview = {row["entity_id"] for row in event["automations"]}

    assert all(
        rows[a]["zone_ids"] == [living_id] and rows[a]["light_entity_ids"] == []
        for a in (
            "automation.group_light_auto",
            "automation.group_select_auto",
            "automation.group_scene_auto",
            "automation.group_switch_auto",
            "automation.group_device_auto",
            "automation.both_living_lamps",
            "automation.group_plus_lamp_1",
            "automation.living_blinds",
        )
    )
    assert {
        auto_id: (rows[auto_id]["zone_ids"], rows[auto_id]["light_entity_ids"])
        for auto_id in (
            "automation.office_fan",
            "automation.lamp_1_entity",
            "automation.lamp_2_device",
            "automation.lamp_3_template",
        )
    } == {
        "automation.office_fan": ([lamp4_id], []),
        "automation.lamp_1_entity": ([], [lamp_entries[1].entity_id]),
        "automation.lamp_2_device": ([], [lamp_entries[2].entity_id]),
        "automation.lamp_3_template": ([lamp3_id], [lamp_entries[3].entity_id]),
    }
    overview_ids = {
        "automation.two_zones",
        "automation.cross_zone_bulbs",
        "automation.group_plus_outside_light",
        "automation.group_plus_outside_scene",
        "automation.umbrella_only",
        "automation.group_plus_umbrella",
        "automation.false_positive",
    }
    assert overview_ids.isdisjoint(rows)
    assert overview_ids <= overview


async def test_room_automations_registry_area_updates_and_unload(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
) -> None:
    """Automation, light, and device area changes push live updates and unsubscribe on unload."""
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "area_auto_uid", suggested_object_id="area_auto"
    )
    light = entity_registry.async_get_or_create(
        "light", "zha", "area_light_uid", suggested_object_id="area_light"
    )
    unrelated_dev = device_registry.async_get_or_create(
        config_entry_id=loaded.entry_id,
        identifiers={("other", "sensor_dev")},
        name="Sensor Dev",
    )
    entity_registry.async_get_or_create(
        "sensor", "other", "sensor_uid", suggested_object_id="temp", device_id=unrelated_dev.id
    )

    with (
        patch.object(dashboard, "_subscribe_payload", wraps=dashboard._subscribe_payload) as spy,
        subscribed(hass) as sub,
    ):
        assert len(ws_events(sub)) == 1
        assert spy.call_count == 1

        # 1. Automation area update invalidates cache and recomputes (dedup skips identical push).
        entity_registry.async_update_entity(auto.entity_id, area_id="living_room")
        await ws_pushed(hass, sub)
        assert spy.call_count == 2

        # 2. Light entity area update invalidates cache and recomputes.
        entity_registry.async_update_entity(light.entity_id, area_id="living_room")
        await ws_pushed(hass, sub)
        assert spy.call_count == 3

        # 3. Unrelated device area update does not recompute.
        device_registry.async_update_device(unrelated_dev.id, area_id="kitchen")
        await ws_pushed(hass, sub)
        assert spy.call_count == 3

        # 4. Light device area update invalidates cache and recomputes.
        device_registry.async_update_device(group_device.id, area_id="living_room")
        await ws_pushed(hass, sub)
        assert spy.call_count == 4
        assert ws_events(sub)[-1]["room_automations"] == []
        # Identical empty payloads are deduplicated so no redundant WS frames were sent.
        assert len(ws_events(sub)) == 1

        # 5. Unload unsubscribes device registry listener cleanly.
        assert await hass.config_entries.async_unload(loaded.entry_id)
        count_after_unload = spy.call_count
        device_registry.async_update_device(group_device.id, area_id="bedroom")
        await ws_pushed(hass, sub)
        assert spy.call_count == count_after_unload


async def test_coming_home_routine_helpers_follow_blueprint_order(hass: HomeAssistant) -> None:
    """Coming Home helpers follow _BLUEPRINT_HELPER_INPUTS order."""
    await setup_blueprint_automations(
        hass,
        [
            (
                "coming_home.yaml",
                f"{DOMAIN}/coming_home.yaml",
                "coming_home",
                "Coming Home",
                {
                    "late_start_helper": "input_datetime.late_start",
                    "fade_in_helper": "input_number.fade_in",
                    "sunset_minutes_helper": "input_number.sunset_lead",
                },
            )
        ],
    )
    assert routine_helpers(hass, "automation.coming_home") == [
        "input_number.sunset_lead",
        "input_number.fade_in",
        "input_datetime.late_start",
    ]


@pytest.mark.parametrize(
    ("late_night_mode", "expect_refusal"),
    [
        ("scene", True),
        ("same", False),
        ("skip", False),
    ],
)
async def test_coming_home_late_scene_in_use_refusal(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    ws_clients: dict[str, Any],
    late_night_mode: str,
    expect_refusal: bool,
) -> None:
    """late_scene blocks deletion only when late_night_mode is scene."""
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
                    "late_night_mode": late_night_mode,
                    "late_scene": "custom:a",
                },
            )
        ],
    )
    reply = await ws_send(
        ws_clients["admin"],
        type=f"{DOMAIN}/delete_palette",
        zone_id=ZONE_ID,
        palette_id="custom:a",
    )
    assert ws_error(reply) == (IN_USE if expect_refusal else None)
    if expect_refusal:
        assert reply["error"]["message"] == "Coming Home uses custom:a"
