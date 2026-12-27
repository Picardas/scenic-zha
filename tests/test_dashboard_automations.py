"""Tests for label-driven room-scoped dashboard automations, scripts, and per-zone orders."""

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

from custom_components.scenic_zha import dashboard
from custom_components.scenic_zha.const import CONF_AUTOMATIONS_LABEL, DOMAIN
from custom_components.scenic_zha.dashboard_store import (
    MAX_AUTOMATION_ORDER,
    MAX_LAYOUTS,
    is_accessory_entity_id,
    parse_zone_accessory_orders,
    parse_zone_automation_orders,
    sanitize_accessory_order,
    sanitize_automation_order,
)
from custom_components.scenic_zha.manager import STORE_KEY_DASHBOARD
from custom_components.scenic_zha.routines import Switch

from .common import (
    GROUP,
    GROUP_TWO,
    ZONE_TWO_ID,
    call_ws,
    lamp,
    register_zha_lamps,
    setup_blueprint_automations,
    stored_data,
    subscribed,
    ws_events,
    ws_pushed,
)
from .conftest import ZONE_ID

LABEL = "scenic_zha"


def _set_label_option(hass: HomeAssistant, entry: MockConfigEntry, label: str | None) -> None:
    options = dict(entry.options)
    if label is None:
        options.pop(CONF_AUTOMATIONS_LABEL, None)
    else:
        options[CONF_AUTOMATIONS_LABEL] = label
    hass.config_entries.async_update_entry(entry, options=options)


async def test_unset_label_hides_all_and_ignores_legacy_storage(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
    entity_registry: er.EntityRegistry,
    hass_storage: dict[str, Any],
) -> None:
    """Unset label yields empty room_automations; legacy keys are ignored and dropped on save."""
    del zha, group_device
    hass_storage[DOMAIN] = stored_data(
        {
            "palettes": [],
            "scenes": {},
            "palettes_cached": {},
            STORE_KEY_DASHBOARD: {
                "added": False,
                "layouts": {ZONE_ID: {"order": ["relax"]}},
                "automations": [
                    {"entity_id": "automation.legacy", "controls": ["input_boolean.x"]}
                ],
                "automation_order": ["script.legacy"],
            },
        }
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    auto = entity_registry.async_get_or_create(
        "automation", "automation", "uid_1", suggested_object_id="labelled_auto"
    )
    script = entity_registry.async_get_or_create(
        "script", "script", "uid_2", suggested_object_id="labelled_script"
    )
    entity_registry.async_update_entity(auto.entity_id, labels={LABEL})
    entity_registry.async_update_entity(script.entity_id, labels={LABEL})

    with subscribed(hass) as sub:
        event = ws_events(sub)[0]
        assert "automations" not in event
        assert event["room_automations"] == []
        assert event["zone_automation_orders"] == {}

    manager = entry.runtime_data
    assert manager.automations_label is None
    assert dict(manager.zone_automation_orders) == {}
    await manager.async_save()
    saved_dash = hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]
    assert saved_dash == {"added": False, "layouts": {ZONE_ID: {"order": ["relax"]}}}
    assert "automations" not in saved_dash
    assert "automation_order" not in saved_dash


def _setup_routing_devices(
    hass: HomeAssistant,
    group_device: dr.DeviceEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> tuple[list[Any], dict[int, er.RegistryEntry]]:
    lamp_objs = [lamp(1), lamp(2), lamp(3), lamp(4)]
    registered = register_zha_lamps(
        hass,
        device_registry,
        entity_registry,
        lamp_objs,
        areas={
            lamp_objs[0].ieee: "living_room",
            lamp_objs[1].ieee: "living_room",
            lamp_objs[2].ieee: "living_room",
            lamp_objs[3].ieee: "office",
        },
    )
    lamp_entries = dict(enumerate(registered, start=1))
    device_registry.async_update_device(group_device.id, area_id="living_room")
    entity_registry.async_get_or_create(
        "light", "zha", "whole_house_uid", suggested_object_id="whole_house"
    )
    entity_registry.async_get_or_create(
        "light", "other", "unrelated_light_uid", suggested_object_id="unrelated"
    )
    entity_registry.async_get_or_create(
        "scene", "other", "unrelated_scene_uid", suggested_object_id="unrelated_scene"
    )
    entity_registry.async_get_or_create(
        "switch", "zha", "living_plug_uid", suggested_object_id="living_plug"
    )
    entity_registry.async_get_or_create(
        "switch", "zha", "desk_plug_uid", suggested_object_id="desk_plug"
    )
    return lamp_objs, lamp_entries


def _routing_automations(
    lamp_entries: dict[int, er.RegistryEntry],
    *,
    living_select_id: str,
    living_scene_id: str,
    living_dynamic_id: str,
    group_device_id: str,
) -> list[dict[str, Any]]:
    return [
        {
            "id": "unlabelled_group",
            "alias": "Unlabelled Group",
            "triggers": {"trigger": "time", "at": "19:00:00"},
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.zone_group"}}],
        },
        {
            "id": "zone_group_auto",
            "alias": "Zone Group Auto",
            "triggers": {"trigger": "time", "at": "20:00:00"},
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.zone_group"}}],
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
            "actions": [{"action": "scene.turn_on", "target": {"entity_id": living_scene_id}}],
        },
        {
            "id": "group_dynamic_auto",
            "alias": "Group Dynamic Auto",
            "triggers": {"trigger": "time", "at": "20:15:00"},
            "actions": [{"action": "switch.turn_off", "target": {"entity_id": living_dynamic_id}}],
        },
        {
            "id": "group_device_auto",
            "alias": "Group Device Auto",
            "triggers": {
                "trigger": "device",
                "domain": "zha",
                "device_id": group_device_id,
                "type": "turned_on",
            },
            "actions": [{"delay": "00:00:05"}],
        },
        {
            "id": "single_lamp_auto",
            "alias": "Single Lamp Auto",
            "triggers": {"trigger": "time", "at": "21:00:00"},
            "actions": [
                {"action": "light.turn_off", "target": {"entity_id": lamp_entries[1].entity_id}}
            ],
        },
        {
            "id": "both_lamps_auto",
            "alias": "Both Lamps Auto",
            "triggers": {"trigger": "time", "at": "21:30:00"},
            "actions": [
                {
                    "action": "light.turn_off",
                    "target": {"entity_id": [lamp_entries[1].entity_id, lamp_entries[2].entity_id]},
                }
            ],
        },
        {
            "id": "lamp3_template",
            "alias": "Lamp 3 Template",
            "triggers": {
                "trigger": "template",
                "value_template": f"{{{{ is_state('{lamp_entries[3].entity_id}', 'on') }}}}",
            },
            "actions": [{"delay": "00:00:05"}],
        },
        {
            "id": "living_plug_auto",
            "alias": "Living Plug Auto",
            "triggers": {"trigger": "time", "at": "21:40:00"},
            "actions": [
                {"action": "switch.turn_on", "target": {"entity_id": "switch.living_plug"}}
            ],
        },
        {
            "id": "single_lamp_plug_auto",
            "alias": "Single Lamp Plug Auto",
            "triggers": {"trigger": "time", "at": "21:45:00"},
            "actions": [{"action": "switch.turn_on", "target": {"entity_id": "switch.desk_plug"}}],
        },
        {
            "id": "target_area_auto",
            "alias": "Target Area Auto",
            "triggers": {"trigger": "time", "at": "21:50:00"},
            "actions": [{"action": "light.turn_off", "target": {"area_id": "living_room"}}],
        },
        {
            "id": "target_two_areas_auto",
            "alias": "Target Two Areas Auto",
            "triggers": {"trigger": "time", "at": "21:55:00"},
            "actions": [
                {"action": "light.turn_off", "target": {"area_id": ["living_room", "office"]}}
            ],
        },
        {
            "id": "area_blinds",
            "alias": "Area Blinds",
            "triggers": {"trigger": "sun", "event": "sunset"},
            "actions": [{"action": "cover.close_cover", "target": {"entity_id": "cover.blinds"}}],
        },
        {
            "id": "no_area_routine",
            "alias": "No Area Routine",
            "triggers": {"trigger": "sun", "event": "sunset"},
            "actions": [{"delay": "00:00:05"}],
        },
        {
            "id": "umbrella_auto",
            "alias": "Umbrella Auto",
            "triggers": {"trigger": "time", "at": "22:00:00"},
            "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.whole_house"}}],
        },
        {
            "id": "two_zones_auto",
            "alias": "Two Zones Auto",
            "triggers": {"trigger": "time", "at": "22:10:00"},
            "actions": [
                {
                    "action": "light.turn_off",
                    "target": {"entity_id": ["light.zone_group", lamp_entries[4].entity_id]},
                }
            ],
        },
        {
            "id": "cross_zone_bulbs",
            "alias": "Cross Zone Bulbs",
            "triggers": {"trigger": "time", "at": "22:20:00"},
            "actions": [
                {
                    "action": "light.turn_off",
                    "target": {"entity_id": [lamp_entries[1].entity_id, lamp_entries[4].entity_id]},
                }
            ],
        },
        {
            "id": "false_pos",
            "alias": "False Positive",
            "description": f"Not really about {lamp_entries[1].entity_id}",
            "triggers": {"trigger": "time", "at": "12:00:00"},
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.unrelated"}}],
        },
        {
            "id": "prose_false_pos",
            "alias": "Prose False Positive",
            "triggers": {"trigger": "time", "at": "12:05:00"},
            "actions": [
                {
                    "action": "notify.send_message",
                    "data": {
                        "message": f"Left {lamp_entries[3].entity_id} on",
                        "image": f"/local/{lamp_entries[3].entity_id}.png",
                    },
                }
            ],
        },
        {
            "id": "lamp_3_attr_template",
            "alias": "Lamp 3 Attr Template",
            "triggers": {"trigger": "time", "at": "12:10:00"},
            "conditions": [
                {
                    "condition": "template",
                    "value_template": f"{{{{ states.{lamp_entries[3].entity_id}.state == 'on' }}}}",
                }
            ],
            "actions": [{"delay": "00:00:05"}],
        },
        {
            "id": "disabled_labelled",
            "alias": "Disabled Labelled",
            "triggers": {"trigger": "time", "at": "22:50:00"},
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.zone_group"}}],
        },
        {
            "id": "switch_labelled",
            "alias": "Switch Labelled",
            "triggers": {"trigger": "time", "at": "22:55:00"},
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.zone_group"}}],
        },
    ]


@pytest.mark.usefixtures("cleanup_automations")
async def test_room_automations_matching_and_umbrella_propagation(
    hass: HomeAssistant,
    make_entry: Any,
    zha: None,
    group_device: dr.DeviceEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Room-only matching links room/lamp/plug/area targets and applies Hue-style propagation."""
    del zha
    lamp_objs, lamp_entries = _setup_routing_devices(
        hass, group_device, device_registry, entity_registry
    )
    umbrella_id, living_id = ZONE_TWO_ID, str(GROUP)
    lamp3_id, lamp4_id = lamp_objs[2].ieee, lamp_objs[3].ieee

    lamps_by_zone = {
        umbrella_id: lamp_objs,
        living_id: lamp_objs[:2],
        lamp3_id: [lamp_objs[2]],
        lamp4_id: [lamp_objs[3]],
    }
    plugs_by_zone = {
        living_id: ["switch.living_plug"],
        lamp3_id: ["switch.desk_plug"],
    }

    entry = make_entry(
        zones=[
            {"group_id": GROUP_TWO, "entity_id": "light.whole_house"},
            {"group_id": GROUP, "entity_id": "light.zone_group"},
            {"group_id": None, "entity_id": lamp_entries[3].id, "ieee": lamp3_id},
            {"group_id": None, "entity_id": lamp_entries[4].id, "ieee": lamp4_id},
        ]
    )
    expected_zones: dict[str, list[str]] = {
        "automation.zone_group_auto": [living_id],
        "automation.group_select_auto": [living_id],
        "automation.group_scene_auto": [living_id],
        "automation.group_dynamic_auto": [living_id],
        "automation.group_device_auto": [living_id],
        "automation.single_lamp_auto": [living_id],
        "automation.both_lamps_auto": [living_id],
        "automation.lamp_3_template": [lamp3_id],
        "automation.lamp_3_attr_template": [lamp3_id],
        "automation.living_plug_auto": [living_id],
        "automation.single_lamp_plug_auto": [lamp3_id],
        "automation.target_area_auto": [living_id],
        "automation.target_two_areas_auto": [umbrella_id, living_id, lamp4_id],
        "automation.area_blinds": [living_id],
        "automation.umbrella_auto": [umbrella_id, living_id, lamp3_id, lamp4_id],
        "automation.two_zones_auto": [umbrella_id, living_id, lamp4_id],
        "automation.cross_zone_bulbs": [umbrella_id, living_id, lamp4_id],
        "script.living_group_script": [living_id],
        "script.office_area_script": [lamp4_id],
    }
    omitted = (
        "automation.unlabelled_group",
        "automation.no_area_routine",
        "automation.false_positive",
        "automation.prose_false_positive",
        "automation.disabled_labelled",
        "automation.switch_labelled",
        "automation.orphan_labelled",
    )
    with (
        patch(
            "custom_components.scenic_zha.manager.async_zone_lamps",
            side_effect=lambda _h, zone, **_kw: lamps_by_zone[zone.zone_id],
        ),
        patch(
            "custom_components.scenic_zha.manager.async_zone_plugs",
            side_effect=lambda _h, zone: plugs_by_zone.get(zone.zone_id, []),
        ),
        patch("custom_components.scenic_zha.manager.async_find_rooms", return_value=None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        living_zone = entry.runtime_data.zones[living_id]
        living_select_id = entity_registry.async_get_entity_id(
            "select", DOMAIN, living_zone.unique_id
        )
        living_dynamic_id = entity_registry.async_get_entity_id(
            "switch", DOMAIN, f"{living_zone.unique_id}_dynamic"
        )
        first_scene = entry.runtime_data.zone_ordered_scenes(living_zone)[0]
        living_scene_id = entity_registry.async_get_entity_id(
            "scene", DOMAIN, f"{living_zone.unique_id}_{first_scene.key}"
        )
        assert living_select_id is not None
        assert living_dynamic_id is not None
        assert living_scene_id is not None
        _set_label_option(hass, entry, LABEL)
        assert await async_setup_component(
            hass,
            AUTOMATION_DOMAIN,
            {
                AUTOMATION_DOMAIN: _routing_automations(
                    lamp_entries,
                    living_select_id=living_select_id,
                    living_scene_id=living_scene_id,
                    living_dynamic_id=living_dynamic_id,
                    group_device_id=group_device.id,
                )
            },
        )
        assert await async_setup_component(
            hass,
            "script",
            {
                "script": {
                    "living_group_script": {
                        "sequence": {
                            "action": "light.turn_on",
                            "target": {"entity_id": "light.zone_group"},
                        }
                    },
                    "office_area_script": {
                        "sequence": {
                            "action": "fan.turn_on",
                            "target": {"entity_id": "fan.office"},
                        }
                    },
                }
            },
        )
        await hass.async_block_till_done()
        for eid in (
            *expected_zones,
            "automation.no_area_routine",
            "automation.false_positive",
            "automation.prose_false_positive",
            "automation.disabled_labelled",
            "automation.switch_labelled",
        ):
            entity_registry.async_update_entity(eid, labels={LABEL})
        entity_registry.async_update_entity("automation.area_blinds", area_id="living_room")
        entity_registry.async_update_entity("script.office_area_script", area_id="office")
        entity_registry.async_update_entity(
            "automation.disabled_labelled", disabled_by=er.RegistryEntryDisabler.USER
        )
        orphan = entity_registry.async_get_or_create(
            "automation", "automation", "orphan_uid", suggested_object_id="orphan_labelled"
        )
        entity_registry.async_update_entity(orphan.entity_id, labels={LABEL}, area_id="living_room")
        hass.states.async_set(orphan.entity_id, "unavailable", {ATTR_RESTORED: True})
        hass.states.async_set(lamp_entries[1].entity_id, STATE_ON)

        remote = Switch("automation.switch_labelled", "Switch", "hue_dimmer", (living_id,), ())
        with (
            patch(
                "custom_components.scenic_zha.dashboard.collect_switches",
                return_value=[remote],
            ),
            subscribed(hass) as sub,
        ):
            event = ws_events(sub)[0]

    assert "automations" not in event
    rooms = {row["entity_id"]: row["zone_ids"] for row in event["room_automations"]}
    assert rooms == expected_zones
    for eid in omitted:
        assert eid not in rooms


async def _assert_registry_area_token_filtering(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
) -> None:
    """Sensor area updates skip token bump; light and switch area updates bump it."""
    sensor_dev = device_registry.async_get_or_create(
        config_entry_id=loaded.entry_id,
        identifiers={("other", "sensor_only_dev")},
        name="Sensor Only",
    )
    entity_registry.async_get_or_create(
        "sensor", "other", "sensor_only_uid", device_id=sensor_dev.id
    )
    plug_dev = device_registry.async_get_or_create(
        config_entry_id=loaded.entry_id,
        identifiers={("zha", "plug_dev")},
        name="Smart Plug",
    )
    plug_ent = entity_registry.async_get_or_create(
        "switch",
        "zha",
        "plug_uid",
        suggested_object_id="room_plug",
        original_name="Room Plug",
        device_id=plug_dev.id,
    )
    await hass.async_block_till_done()
    token_before = loaded.runtime_data.subscribe_cache_token
    device_registry.async_update_device(sensor_dev.id, area_id="kitchen")
    await hass.async_block_till_done()
    assert loaded.runtime_data.subscribe_cache_token == token_before

    entity_registry.async_update_entity("light.renamed_lamp", area_id="living_room")
    await hass.async_block_till_done()
    token_after_light = loaded.runtime_data.subscribe_cache_token
    assert token_after_light > token_before

    entity_registry.async_update_entity(plug_ent.entity_id, area_id="living_room")
    await hass.async_block_till_done()
    token_after_switch_ent = loaded.runtime_data.subscribe_cache_token
    assert token_after_switch_ent > token_after_light

    device_registry.async_update_device(plug_dev.id, area_id="office")
    await hass.async_block_till_done()
    token_after_switch_dev = loaded.runtime_data.subscribe_cache_token
    assert token_after_switch_dev > token_after_switch_ent

    device_registry.async_update_device(group_device.id, area_id="kitchen")
    await hass.async_block_till_done()
    assert loaded.runtime_data.subscribe_cache_token > token_after_switch_dev


async def test_label_live_updates_and_unload(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
) -> None:
    """Changing option, entity labels, unique_id, or restored state pushes live updates."""
    device_registry.async_update_device(group_device.id, area_id="living_room")
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "auto_uid_1", suggested_object_id="morning_auto"
    )
    entity_registry.async_update_entity(auto.entity_id, area_id="living_room")
    script_dev = device_registry.async_get_or_create(
        config_entry_id=loaded.entry_id,
        identifiers={("other", "script_dev")},
        name="Script Dev",
    )
    script = entity_registry.async_get_or_create(
        "script",
        "script",
        "script_uid_1",
        suggested_object_id="room_script",
        original_name="Room Script",
        device_id=script_dev.id,
    )
    entity_registry.async_update_entity(script.entity_id, area_id="living_room")

    with subscribed(hass) as sub:
        assert ws_events(sub)[0]["room_automations"] == []
        _set_label_option(hass, loaded, LABEL)
        assert len(await ws_pushed(hass, sub)) == 1

        entity_registry.async_update_entity(auto.entity_id, labels={LABEL})
        assert len(await ws_pushed(hass, sub)) == 2
        assert ws_events(sub)[-1]["room_automations"] == [
            {
                "entity_id": auto.entity_id,
                "zone_ids": [ZONE_ID],
                "helpers": [],
                "config_id": "auto_uid_1",
            }
        ]

        entity_registry.async_update_entity(auto.entity_id, new_unique_id="auto_uid_9")
        assert len(await ws_pushed(hass, sub)) == 3
        assert ws_events(sub)[-1]["room_automations"][0]["config_id"] == "auto_uid_9"

        entity_registry.async_update_entity(script.entity_id, labels={LABEL})
        assert len(await ws_pushed(hass, sub)) == 4
        assert {r["entity_id"] for r in ws_events(sub)[-1]["room_automations"]} == {
            auto.entity_id,
            script.entity_id,
        }

        # Updating a script-only device's area does not bump token or push a spurious event.
        token_before = loaded.runtime_data.subscribe_cache_token
        device_registry.async_update_device(script_dev.id, area_id="living_room")
        assert len(await ws_pushed(hass, sub)) == 4
        assert loaded.runtime_data.subscribe_cache_token == token_before

        entity_registry.async_update_entity(auto.entity_id, labels=set())
        assert len(await ws_pushed(hass, sub)) == 5
        assert [r["entity_id"] for r in ws_events(sub)[-1]["room_automations"]] == [
            script.entity_id
        ]

        # Normal script off <-> on runs do not push.
        hass.states.async_set(script.entity_id, "off")
        assert len(await ws_pushed(hass, sub)) == 5
        hass.states.async_set(script.entity_id, "on")
        hass.states.async_set(script.entity_id, "off")
        assert len(await ws_pushed(hass, sub)) == 5

        # Restored transitions hide/restore room routines and push; removing off state does not.
        hass.states.async_set(script.entity_id, "unavailable", {ATTR_RESTORED: True})
        assert len(await ws_pushed(hass, sub)) == 6
        assert ws_events(sub)[-1]["room_automations"] == []
        hass.states.async_set(script.entity_id, "off")
        assert len(await ws_pushed(hass, sub)) == 7
        hass.states.async_remove(script.entity_id)
        assert len(await ws_pushed(hass, sub)) == 7

        # Unrelated light entity_id rename is deduplicated when the payload is unchanged.
        lamp_ent = entity_registry.async_get_or_create(
            "light", "zha", "rename_uid", suggested_object_id="rename_lamp"
        )
        entity_registry.async_update_entity(lamp_ent.entity_id, new_entity_id="light.renamed_lamp")
        assert len(await ws_pushed(hass, sub)) == 7

        await _assert_registry_area_token_filtering(
            hass, loaded, device_registry, entity_registry, group_device
        )

        assert await hass.config_entries.async_unload(loaded.entry_id)
        count = len(ws_events(sub))
        device_registry.async_update_device(group_device.id, area_id="bedroom")
        hass.states.async_set(script.entity_id, "unavailable", {ATTR_RESTORED: True})
        assert len(await ws_pushed(hass, sub)) == count


@pytest.mark.usefixtures("cleanup_automations")
async def test_subscribe_finds_helpers_for_blueprints_and_scripts(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
) -> None:
    """Helpers (including template-read ones) keep config order for blueprints and scripts."""
    device_registry.async_update_device(group_device.id, area_id="living_room")
    _set_label_option(hass, loaded, LABEL)
    zone = loaded.runtime_data.zones[ZONE_ID]
    select_id = entity_registry.async_get_entity_id("select", DOMAIN, zone.unique_id)
    assert select_id is not None
    inputs = {"zones": [select_id], "wake_time_helper": "input_datetime.wake_time"}
    await setup_blueprint_automations(
        hass,
        [
            ("wake_up.yaml", "scenic_zha/wake_up.yaml", "wake", "Wake", inputs),
            ("wake_up.yaml", "scenic_zha/wake_up.yaml", "wake_2", "Wake 2", inputs),
        ],
    )
    targets = ["input_number.timeout", "input_datetime.wake_time", "input_text.not_shown"]
    assert await async_setup_component(
        hass,
        "script",
        {
            "script": {
                "motion": {
                    "sequence": {
                        "action": "input_number.set_value",
                        "target": {"entity_id": targets},
                        "data": {"value": 1},
                    }
                },
                "template_script": {
                    "variables": {
                        "room_on": "{{ is_state('light.zone_group', 'on') }}",
                        "hour": "{{ time.hour }}",
                    },
                    "sequence": [
                        {
                            "delay": {
                                "minutes": "{{ states('input_number.nightlight_minutes') | int }}"
                            }
                        },
                        {
                            "condition": "template",
                            "value_template": "{{ states.input_boolean.active.state == 'on' }}",
                        },
                    ],
                },
            }
        },
    )
    await hass.async_block_till_done()
    for eid in (
        "automation.wake",
        "automation.wake_2",
        "script.motion",
        "script.template_script",
    ):
        entity_registry.async_update_entity(eid, labels={LABEL})
    entity_registry.async_update_entity("script.motion", area_id="living_room")

    with subscribed(hass) as sub:
        event = ws_events(sub)[0]
    assert "automations" not in event
    rows = {row["entity_id"]: row for row in event["room_automations"]}
    assert rows["automation.wake"]["helpers"] == ["input_datetime.wake_time"]
    assert rows["automation.wake_2"]["helpers"] == ["input_datetime.wake_time"]
    assert rows["script.motion"]["helpers"] == ["input_number.timeout", "input_datetime.wake_time"]
    assert rows["script.template_script"]["helpers"] == [
        "input_number.nightlight_minutes",
        "input_boolean.active",
    ]


def test_sanitize_and_parse_zone_automation_orders() -> None:
    """Per-zone automation order helpers validate, prune, deduplicate, and cap length."""
    assert sanitize_automation_order(None) == []
    assert sanitize_automation_order("bad") == []
    assert sanitize_automation_order(
        [
            "light.lamp_01",
            "automation._bad",
            "automation.bad_",
            "script.two__underscores",
            "automation.BAD",
            123,
            "automation.alpha",
            "script.beta",
            "automation.alpha",
        ]
    ) == ["automation.alpha", "script.beta"]
    many = [f"automation.a_{idx}" for idx in range(MAX_AUTOMATION_ORDER + 5)]
    capped = sanitize_automation_order(many)
    assert len(capped) == MAX_AUTOMATION_ORDER
    assert capped[0] == "automation.a_0"
    assert capped[-1] == f"automation.a_{MAX_AUTOMATION_ORDER - 1}"

    raw = {
        "automation_order": ["automation.legacy_ignored"],
        "zone_automation_orders": {
            ZONE_ID: ["script.beta", "light.bad", "automation.alpha", "script.beta"],
            "deleted": ["automation.gone"],
            "empty": [],
        },
    }
    assert parse_zone_automation_orders(raw, {ZONE_ID}) == {
        ZONE_ID: ["script.beta", "automation.alpha"]
    }
    assert parse_zone_automation_orders(None, {ZONE_ID}) == {}
    assert parse_zone_automation_orders({"zone_automation_orders": "bad"}, {ZONE_ID}) == {}
    assert parse_zone_automation_orders({"automation_order": ["automation.a"]}, {ZONE_ID}) == {}

    many_zones = {f"z{idx}": ["automation.a"] for idx in range(MAX_LAYOUTS + 5)}
    parsed_many = parse_zone_automation_orders(
        {"zone_automation_orders": many_zones}, set(many_zones)
    )
    assert len(parsed_many) == MAX_LAYOUTS


async def test_zone_automation_orders_subscribe_storage_and_registry_sync(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    hass_storage: dict[str, Any],
) -> None:
    """Per-zone automation orders publish, persist, and follow renames/removals."""
    auto_a = entity_registry.async_get_or_create(
        "automation", "automation", "ord_a", suggested_object_id="alpha"
    )
    auto_b = entity_registry.async_get_or_create(
        "automation", "automation", "ord_b", suggested_object_id="beta"
    )
    script_c = entity_registry.async_get_or_create(
        "script", "script", "ord_c", suggested_object_id="gamma"
    )
    await hass.async_block_till_done()

    with subscribed(hass) as sub:
        assert ws_events(sub)[0]["zone_automation_orders"] == {}
        call_ws(
            hass,
            dashboard.websocket_set_zone_automation_order,
            {"zone_id": ZONE_ID, "order": [script_c.entity_id, auto_b.entity_id]},
        )
        assert (await ws_pushed(hass, sub))[-1]["zone_automation_orders"] == {
            ZONE_ID: [script_c.entity_id, auto_b.entity_id]
        }

        # Rename updates stored order in-place without losing slot.
        entity_registry.async_update_entity(auto_b.entity_id, new_entity_id="automation.zeta")
        assert loaded.runtime_data.zone_automation_orders == {
            ZONE_ID: (script_c.entity_id, "automation.zeta")
        }
        assert (await ws_pushed(hass, sub))[-1]["zone_automation_orders"] == {
            ZONE_ID: [script_c.entity_id, "automation.zeta"]
        }

        # Cross-domain collision must be ignored; same-domain collision deduplicates.
        hass.bus.async_fire(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            {
                "action": "update",
                "entity_id": script_c.entity_id,
                "old_entity_id": "automation.zeta",
                "changes": {"entity_id": "automation.zeta"},
            },
        )
        await hass.async_block_till_done()
        assert loaded.runtime_data.zone_automation_orders == {
            ZONE_ID: (script_c.entity_id, "automation.zeta")
        }
        loaded.runtime_data.set_zone_automation_order(
            ZONE_ID, ["automation.zeta", auto_a.entity_id]
        )
        hass.bus.async_fire(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            {
                "action": "update",
                "entity_id": "automation.zeta",
                "old_entity_id": auto_a.entity_id,
                "changes": {"entity_id": auto_a.entity_id},
            },
        )
        await hass.async_block_till_done()
        assert loaded.runtime_data.zone_automation_orders == {ZONE_ID: ("automation.zeta",)}

        # Removal prunes stored order and drops empty zone key.
        entity_registry.async_remove("automation.zeta")
        await hass.async_block_till_done()
        assert dict(loaded.runtime_data.zone_automation_orders) == {}

    # Save & reload round-trip, then omit STORE_KEY_DASHBOARD when cleared.
    manager = loaded.runtime_data
    manager.set_zone_automation_order(ZONE_ID, [script_c.entity_id, auto_a.entity_id])
    await manager.async_save()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]["zone_automation_orders"] == {
        ZONE_ID: [script_c.entity_id, auto_a.entity_id]
    }
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    manager = loaded.runtime_data
    assert manager.zone_automation_orders == {ZONE_ID: (script_c.entity_id, auto_a.entity_id)}
    manager.set_zone_automation_order(ZONE_ID, [])
    await manager.async_save()
    assert STORE_KEY_DASHBOARD not in hass_storage[DOMAIN]["data"]


def test_zone_accessory_order_sanitizer_and_parser() -> None:
    """Per-zone accessory order helpers validate, prune, and deduplicate."""
    assert is_accessory_entity_id("switch.plug_1") is True
    assert is_accessory_entity_id("automation.dimmer") is True
    assert is_accessory_entity_id("script.not_accessory") is False
    assert is_accessory_entity_id("switch.two__underscores") is False
    assert sanitize_accessory_order(
        ["script.skip", "switch.a", "automation.b", "switch.a", "light.c"]
    ) == ["switch.a", "automation.b"]
    raw = {
        "zone_accessory_orders": {
            ZONE_ID: ["switch.a", "script.bad", "switch.a"],
            "deleted": ["switch.z"],
            "empty": [],
        },
    }
    assert parse_zone_accessory_orders(raw, {ZONE_ID}) == {ZONE_ID: ["switch.a"]}
    assert parse_zone_accessory_orders("bad", {ZONE_ID}) == {}
    assert parse_zone_accessory_orders({"zone_accessory_orders": []}, {ZONE_ID}) == {}


async def test_zone_accessory_orders_subscribe_storage_and_registry_sync(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    hass_storage: dict[str, Any],
) -> None:
    """Per-zone accessory orders publish, persist, and sync on registry events."""
    plug_a = entity_registry.async_get_or_create(
        "switch", "zha", "zp_a", suggested_object_id="plug_a"
    )
    plug_b = entity_registry.async_get_or_create(
        "switch", "zha", "zp_b", suggested_object_id="plug_b"
    )
    auto_a = entity_registry.async_get_or_create(
        "automation", "automation", "za_a", suggested_object_id="auto_a"
    )
    with subscribed(hass) as sub:
        call_ws(
            hass,
            dashboard.websocket_set_zone_accessory_order,
            {"zone_id": ZONE_ID, "order": [plug_b.entity_id, plug_a.entity_id]},
        )
        assert (await ws_pushed(hass, sub))[-1]["zone_accessory_orders"] == {
            ZONE_ID: [plug_b.entity_id, plug_a.entity_id]
        }
        # Rename updates in-place and collision deduplicates.
        entity_registry.async_update_entity(plug_b.entity_id, new_entity_id="switch.plug_z")
        assert loaded.runtime_data.zone_accessory_orders == {
            ZONE_ID: ("switch.plug_z", plug_a.entity_id)
        }
        hass.bus.async_fire(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            {
                "action": "update",
                "entity_id": "switch.plug_z",
                "old_entity_id": plug_a.entity_id,
                "changes": {"entity_id": plug_a.entity_id},
            },
        )
        await hass.async_block_till_done()
        assert loaded.runtime_data.zone_accessory_orders == {ZONE_ID: ("switch.plug_z",)}
        # Removal prunes and drops empty zone key.
        entity_registry.async_remove("switch.plug_z")
        await hass.async_block_till_done()
        assert dict(loaded.runtime_data.zone_accessory_orders) == {}

    manager = loaded.runtime_data
    manager.set_zone_accessory_order(ZONE_ID, [auto_a.entity_id, plug_a.entity_id])
    await manager.async_save()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]["zone_accessory_orders"] == {
        ZONE_ID: [auto_a.entity_id, plug_a.entity_id]
    }
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    manager = loaded.runtime_data
    assert manager.zone_accessory_orders == {ZONE_ID: (auto_a.entity_id, plug_a.entity_id)}
    manager.set_zone_accessory_order(ZONE_ID, [])
    await manager.async_save()
    assert STORE_KEY_DASHBOARD not in hass_storage[DOMAIN]["data"]
