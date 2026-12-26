"""Tests for label-driven dashboard automations and scripts backend."""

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

from custom_components.scenic_zha.const import CONF_AUTOMATIONS_LABEL, DOMAIN
from custom_components.scenic_zha.manager import STORE_KEY_DASHBOARD

from .common import (
    GROUP,
    GROUP_TWO,
    ZONE_TWO_ID,
    lamp,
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
    """Unset label yields empty lists; legacy stored automations are ignored and dropped on save."""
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
        assert event["automations"] == []
        assert event["room_automations"] == []

    manager = entry.runtime_data
    assert manager.automations_label is None
    await manager.async_save()
    saved_dash = hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]
    assert saved_dash == {"added": False, "layouts": {ZONE_ID: {"order": ["relax"]}}}
    assert "automations" not in saved_dash


def _setup_routing_devices(
    hass: HomeAssistant,
    group_device: dr.DeviceEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> tuple[list[Any], dict[int, er.RegistryEntry]]:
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
        lamp_devices[idx] = dev
        lamp_entries[idx] = entity_registry.async_get_or_create(
            "light",
            "zha",
            f"{item.ieee}-11",
            suggested_object_id=f"lamp_{idx:02d}",
            config_entry=zha_entry,
            device_id=dev.id,
        )
    for dev_id, area in (
        (group_device.id, "living_room"),
        (lamp_devices[1].id, "living_room"),
        (lamp_devices[2].id, "living_room"),
        (lamp_devices[3].id, "living_room"),
        (lamp_devices[4].id, "office"),
    ):
        device_registry.async_update_device(dev_id, area_id=area)
    entity_registry.async_get_or_create(
        "light", "zha", "whole_house_uid", suggested_object_id="whole_house"
    )
    entity_registry.async_get_or_create(
        "light", "other", "unrelated_light_uid", suggested_object_id="unrelated"
    )
    entity_registry.async_get_or_create(
        "scene", "other", "unrelated_scene_uid", suggested_object_id="unrelated_scene"
    )
    return lamp_objs, lamp_entries


def _routing_automations(lamp_entries: dict[int, er.RegistryEntry]) -> list[dict[str, Any]]:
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
            "id": "umbrella_area_auto",
            "alias": "Umbrella Area Auto",
            "triggers": {"trigger": "time", "at": "22:00:00"},
            "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.whole_house"}}],
        },
        {
            "id": "two_zones_area_auto",
            "alias": "Two Zones Area Auto",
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
            "id": "zone_plus_outside_light",
            "alias": "Zone Plus Outside Light",
            "triggers": {"trigger": "time", "at": "22:30:00"},
            "actions": [
                {
                    "action": "light.turn_off",
                    "target": {"entity_id": ["light.zone_group", "light.unrelated"]},
                }
            ],
        },
        {
            "id": "zone_plus_outside_scene",
            "alias": "Zone Plus Outside Scene",
            "triggers": {"trigger": "time", "at": "22:40:00"},
            "actions": [
                {"action": "light.turn_on", "target": {"entity_id": "light.zone_group"}},
                {"action": "scene.turn_on", "target": {"entity_id": "scene.unrelated_scene"}},
            ],
        },
        {
            "id": "outside_light_only_area",
            "alias": "Outside Light Only Area",
            "triggers": {"trigger": "time", "at": "22:42:00"},
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.unrelated"}}],
        },
        {
            "id": "outside_scene_only_area",
            "alias": "Outside Scene Only Area",
            "triggers": {"trigger": "time", "at": "22:44:00"},
            "actions": [
                {"action": "scene.turn_on", "target": {"entity_id": "scene.unrelated_scene"}}
            ],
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
async def test_label_routing_matrix_automations_and_scripts(
    hass: HomeAssistant,
    make_entry: Any,
    zha: None,
    group_device: dr.DeviceEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Labelled automations and scripts route to Room, Light, or Overview with zero overlap."""
    del zha
    lamp_objs, lamp_entries = _setup_routing_devices(
        hass, group_device, device_registry, entity_registry
    )
    umbrella_id, living_id = ZONE_TWO_ID, str(GROUP)
    lamp3_id, lamp4_id = lamp_objs[2].ieee, lamp_objs[3].ieee

    def fake_lamps(_hass: HomeAssistant, zone: Any, *, include_unavailable: bool = False) -> list:
        if zone.zone_id == umbrella_id:
            return lamp_objs
        if zone.zone_id == living_id:
            return lamp_objs[:2]
        return [lamp_objs[2]] if zone.zone_id == lamp3_id else [lamp_objs[3]]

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
        _set_label_option(hass, entry, LABEL)
        assert await async_setup_component(
            hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: _routing_automations(lamp_entries)}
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
            "automation.zone_group_auto",
            "automation.single_lamp_auto",
            "automation.both_lamps_auto",
            "automation.area_blinds",
            "automation.no_area_routine",
            "automation.umbrella_area_auto",
            "automation.two_zones_area_auto",
            "automation.cross_zone_bulbs",
            "automation.zone_plus_outside_light",
            "automation.zone_plus_outside_scene",
            "automation.outside_light_only_area",
            "automation.outside_scene_only_area",
            "automation.disabled_labelled",
            "automation.switch_labelled",
            "script.living_group_script",
            "script.office_area_script",
        ):
            entity_registry.async_update_entity(eid, labels={LABEL})
        for eid in (
            "automation.area_blinds",
            "automation.umbrella_area_auto",
            "automation.two_zones_area_auto",
            "automation.zone_plus_outside_light",
            "automation.outside_light_only_area",
            "automation.outside_scene_only_area",
        ):
            entity_registry.async_update_entity(eid, area_id="living_room")
        entity_registry.async_update_entity("script.office_area_script", area_id="office")
        entity_registry.async_update_entity(
            "automation.disabled_labelled", disabled_by=er.RegistryEntryDisabler.USER
        )
        orphan = entity_registry.async_get_or_create(
            "automation", "automation", "orphan_uid", suggested_object_id="orphan_labelled"
        )
        entity_registry.async_update_entity(orphan.entity_id, labels={LABEL})
        hass.states.async_set(orphan.entity_id, "unavailable", {ATTR_RESTORED: True})
        hass.states.async_set(lamp_entries[1].entity_id, STATE_ON)

        sw = type("Sw", (), {"entity_id": "automation.switch_labelled", "zone_ids": (living_id,)})
        with (
            patch(
                "custom_components.scenic_zha.dashboard.collect_switches",
                return_value=[
                    type(
                        "Switch",
                        (),
                        {
                            "entity_id": sw.entity_id,
                            "name": "Switch",
                            "kind": "hue_dimmer",
                            "zone_ids": sw.zone_ids,
                            "scenes": (),
                        },
                    )()
                ],
            ),
            subscribed(hass) as sub,
        ):
            event = ws_events(sub)[0]

    overview = {row["entity_id"]: row for row in event["automations"]}
    rooms = {row["entity_id"]: row for row in event["room_automations"]}
    assert set(overview).isdisjoint(rooms)
    assert set(overview) == {
        "automation.no_area_routine",
        "automation.umbrella_area_auto",
        "automation.two_zones_area_auto",
        "automation.cross_zone_bulbs",
        "automation.zone_plus_outside_light",
        "automation.zone_plus_outside_scene",
        "automation.outside_light_only_area",
        "automation.outside_scene_only_area",
    }
    assert {eid: (r["zone_ids"], r["light_entity_ids"]) for eid, r in rooms.items()} == {
        "automation.zone_group_auto": ([living_id], []),
        "script.living_group_script": ([living_id], []),
        "automation.single_lamp_auto": ([], [lamp_entries[1].entity_id]),
        "automation.both_lamps_auto": ([living_id], []),
        "automation.area_blinds": ([living_id], []),
        "script.office_area_script": ([lamp4_id], []),
    }
    for eid in (
        "automation.unlabelled_group",
        "automation.disabled_labelled",
        "automation.switch_labelled",
        "automation.orphan_labelled",
    ):
        assert eid not in overview
        assert eid not in rooms


async def test_label_live_updates_and_unload(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
) -> None:
    """Changing option, entity labels, device area, or unique_id pushes live updates."""
    device_registry.async_update_device(group_device.id, area_id="living_room")
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "auto_uid_1", suggested_object_id="morning_auto"
    )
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
        device_id=script_dev.id,
    )

    with subscribed(hass) as sub:
        assert ws_events(sub)[0]["automations"] == []
        _set_label_option(hass, loaded, LABEL)
        assert len(await ws_pushed(hass, sub)) == 2

        entity_registry.async_update_entity(auto.entity_id, labels={LABEL})
        assert len(await ws_pushed(hass, sub)) == 3
        assert ws_events(sub)[-1]["automations"] == [
            {"entity_id": auto.entity_id, "helpers": [], "config_id": "auto_uid_1"}
        ]

        entity_registry.async_update_entity(auto.entity_id, new_unique_id="auto_uid_9")
        assert len(await ws_pushed(hass, sub)) == 4
        assert ws_events(sub)[-1]["automations"][0]["config_id"] == "auto_uid_9"

        entity_registry.async_update_entity(script.entity_id, labels={LABEL})
        assert len(await ws_pushed(hass, sub)) == 5
        assert {r["entity_id"] for r in ws_events(sub)[-1]["automations"]} == {
            auto.entity_id,
            script.entity_id,
        }

        device_registry.async_update_device(script_dev.id, area_id="living_room")
        assert len(await ws_pushed(hass, sub)) == 6
        assert [r["entity_id"] for r in ws_events(sub)[-1]["room_automations"]] == [
            script.entity_id
        ]
        assert [r["entity_id"] for r in ws_events(sub)[-1]["automations"]] == [auto.entity_id]

        entity_registry.async_update_entity(auto.entity_id, labels=set())
        assert len(await ws_pushed(hass, sub)) == 7
        assert ws_events(sub)[-1]["automations"] == []

        # Normal script off <-> on runs do not push.
        hass.states.async_set(script.entity_id, "off")
        assert len(await ws_pushed(hass, sub)) == 8
        hass.states.async_set(script.entity_id, "on")
        hass.states.async_set(script.entity_id, "off")
        assert len(await ws_pushed(hass, sub)) == 8

        # Restored transitions and state removal (as in script.reload) do push.
        hass.states.async_set(script.entity_id, "unavailable", {ATTR_RESTORED: True})
        assert len(await ws_pushed(hass, sub)) == 9
        hass.states.async_set(script.entity_id, "off")
        assert len(await ws_pushed(hass, sub)) == 10
        hass.states.async_remove(script.entity_id)
        assert len(await ws_pushed(hass, sub)) == 11

        # Light entity_id rename pushes so light_entity_ids stay current.
        lamp_ent = entity_registry.async_get_or_create(
            "light", "zha", "rename_uid", suggested_object_id="rename_lamp"
        )
        entity_registry.async_update_entity(lamp_ent.entity_id, new_entity_id="light.renamed_lamp")
        assert len(await ws_pushed(hass, sub)) == 12

        assert await hass.config_entries.async_unload(loaded.entry_id)
        count = len(ws_events(sub))
        device_registry.async_update_device(script_dev.id, area_id="bedroom")
        hass.states.async_set(script.entity_id, "off")
        assert len(await ws_pushed(hass, sub)) == count


@pytest.mark.usefixtures("cleanup_automations")
async def test_subscribe_finds_helpers_for_blueprints_and_scripts(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Helpers (including template-read ones) keep config order for blueprints and scripts."""
    _set_label_option(hass, loaded, LABEL)
    inputs = {"zones": [], "wake_time_helper": "input_datetime.wake_time"}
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

    with subscribed(hass) as sub:
        event = ws_events(sub)[0]
    rows = {row["entity_id"]: row for row in event["automations"]}
    room_rows = {row["entity_id"]: row for row in event["room_automations"]}
    assert rows["automation.wake"]["helpers"] == ["input_datetime.wake_time"]
    assert rows["automation.wake_2"]["helpers"] == ["input_datetime.wake_time"]
    assert rows["script.motion"]["helpers"] == ["input_number.timeout", "input_datetime.wake_time"]
    assert room_rows["script.template_script"]["zone_ids"] == [ZONE_ID]
    assert room_rows["script.template_script"]["helpers"] == [
        "input_number.nightlight_minutes",
        "input_boolean.active",
    ]
