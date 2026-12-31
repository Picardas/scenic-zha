"""Tests for label-driven room-scoped dashboard automations, scripts, and per-zone orders."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.const import ATTR_RESTORED, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha import dashboard
from custom_components.scenic_zha.const import CONF_AUTOMATIONS_LABEL, DOMAIN
from custom_components.scenic_zha.dashboard_state import _sync_entity_order_list
from custom_components.scenic_zha.dashboard_store import (
    MAX_AUTOMATION_ORDER,
    is_accessory_entity_id,
    merge_automation_order,
    parse_automation_order,
    parse_zone_accessory_orders,
    sanitize_accessory_order,
    sanitize_automation_order,
)
from custom_components.scenic_zha.manager import STORE_KEY_DASHBOARD
from custom_components.scenic_zha.routine_summaries import (
    _extract_schedule_day_filter,
    _parse_duration_sec,
    _parse_time_at_entry,
    _summary_nightlight,
)
from custom_components.scenic_zha.routines import Switch

from .common import (
    GROUP,
    GROUP_TWO,
    ZONE_ID,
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
    """Unset label yields empty room_automations; legacy zone orders migrate into shared order."""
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
                "zone_automation_orders": {ZONE_ID: ["script.legacy"]},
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
        assert event["automation_order"] == ["script.legacy"]

    manager = entry.runtime_data
    assert manager.automations_label is None
    assert manager.automation_order == ("script.legacy",)
    await manager.async_save()
    saved_dash = hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]
    assert saved_dash == {
        "added": False,
        "layouts": {ZONE_ID: {"order": ["relax"]}},
        "automation_order": ["script.legacy"],
    }
    assert "automations" not in saved_dash
    assert "zone_automation_orders" not in saved_dash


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


def _auto(
    aid: str,
    alias: str,
    actions: list[dict[str, Any]] | None = None,
    *,
    triggers: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "id": aid,
        "alias": alias,
        "triggers": triggers or {"trigger": "time", "at": "20:00:00"},
        "actions": actions or [{"delay": "00:00:05"}],
        **extra,
    }


def _act(action: str, **target: Any) -> list[dict[str, Any]]:
    return [{"action": action, "target": target}]


def _routing_automations(
    lamp_entries: dict[int, er.RegistryEntry],
    *,
    living_select_id: str,
    living_scene_id: str,
    living_dynamic_id: str,
    group_device_id: str,
) -> list[dict[str, Any]]:
    lamp1, lamp3, lamp4 = (lamp_entries[n].entity_id for n in (1, 3, 4))
    group_on = _act("light.turn_on", entity_id="light.zone_group")
    return [
        _auto("unlabelled_group", "Unlabelled Group", group_on),
        _auto("zone_group_auto", "Zone Group Auto", group_on),
        _auto(
            "group_select_auto",
            "Group Select Auto",
            [
                {
                    "action": "select.select_option",
                    "target": {"entity_id": living_select_id},
                    "data": {"option": "Relax"},
                }
            ],
        ),
        _auto(
            "group_scene_auto",
            "Group Scene Auto",
            _act("scene.turn_on", entity_id=living_scene_id),
        ),
        _auto(
            "group_dynamic_auto",
            "Group Dynamic Auto",
            _act("switch.turn_off", entity_id=living_dynamic_id),
        ),
        _auto(
            "group_device_auto",
            "Group Device Auto",
            triggers={
                "trigger": "device",
                "domain": "zha",
                "device_id": group_device_id,
                "type": "turned_on",
            },
        ),
        _auto("single_lamp_auto", "Single Lamp Auto", _act("light.turn_off", entity_id=lamp1)),
        _auto(
            "lamp3_template",
            "Lamp 3 Template",
            triggers={
                "trigger": "template",
                "value_template": f"{{{{ is_state('{lamp3}', 'on') }}}}",
            },
        ),
        _auto(
            "living_plug_auto",
            "Living Plug Auto",
            _act("switch.turn_on", entity_id="switch.living_plug"),
        ),
        _auto(
            "single_lamp_plug_auto",
            "Single Lamp Plug Auto",
            _act("switch.turn_on", entity_id="switch.desk_plug"),
        ),
        _auto(
            "target_area_auto",
            "Target Area Auto",
            _act("light.turn_off", area_id="living_room"),
        ),
        _auto(
            "target_two_areas_auto",
            "Target Two Areas Auto",
            _act("light.turn_off", area_id=["living_room", "office"]),
        ),
        _auto(
            "area_blinds",
            "Area Blinds",
            _act("cover.close_cover", entity_id="cover.blinds"),
            triggers={"trigger": "sun", "event": "sunset"},
        ),
        _auto("no_area_routine", "No Area Routine", triggers={"trigger": "sun", "event": "sunset"}),
        _auto(
            "umbrella_auto", "Umbrella Auto", _act("light.turn_off", entity_id="light.whole_house")
        ),
        _auto(
            "two_zones_auto",
            "Two Zones Auto",
            _act("light.turn_off", entity_id=["light.zone_group", lamp4]),
        ),
        _auto(
            "false_pos",
            "False Positive",
            _act("light.turn_on", entity_id="light.unrelated"),
            description=f"Not really about {lamp1}",
        ),
        _auto(
            "prose_false_pos",
            "Prose False Positive",
            [
                {
                    "action": "notify.send_message",
                    "data": {"message": f"Left {lamp3} on", "image": f"/local/{lamp3}.png"},
                }
            ],
        ),
        _auto(
            "lamp_3_attr_template",
            "Lamp 3 Attr Template",
            conditions=[
                {
                    "condition": "template",
                    "value_template": f"{{{{ states.{lamp3}.state == 'on' }}}}",
                }
            ],
        ),
        _auto("disabled_labelled", "Disabled Labelled", group_on),
        _auto("switch_labelled", "Switch Labelled", group_on),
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
        "automation.lamp_3_template": [lamp3_id],
        "automation.lamp_3_attr_template": [lamp3_id],
        "automation.living_plug_auto": [living_id],
        "automation.single_lamp_plug_auto": [lamp3_id],
        "automation.target_area_auto": [living_id],
        "automation.target_two_areas_auto": [umbrella_id, living_id, lamp4_id],
        "automation.area_blinds": [living_id],
        "automation.umbrella_auto": [umbrella_id, living_id, lamp3_id, lamp4_id],
        "automation.two_zones_auto": [umbrella_id, living_id, lamp4_id],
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
                "custom_components.scenic_zha.dashboard_payloads.collect_switches",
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
    """Sensor area updates skip token bump; light and group device area updates bump it."""
    sensor_dev = device_registry.async_get_or_create(
        config_entry_id=loaded.entry_id,
        identifiers={("other", "sensor_only_dev")},
        name="Sensor Only",
    )
    entity_registry.async_get_or_create(
        "sensor", "other", "sensor_only_uid", device_id=sensor_dev.id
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

    device_registry.async_update_device(group_device.id, area_id="kitchen")
    await hass.async_block_till_done()
    assert loaded.runtime_data.subscribe_cache_token > token_after_light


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


def test_order_sanitizers_parsers_and_sync_guards() -> None:
    """Order sanitizers, parsers, subset merge, and `_sync_entity_order_list` enforce guards."""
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
    capped = sanitize_automation_order(
        [f"automation.a_{idx}" for idx in range(MAX_AUTOMATION_ORDER + 5)]
    )
    assert (len(capped), capped[0], capped[-1]) == (
        MAX_AUTOMATION_ORDER,
        "automation.a_0",
        f"automation.a_{MAX_AUTOMATION_ORDER - 1}",
    )

    assert parse_automation_order({"automation_order": ["script.b", "light.bad", "script.b"]}) == [
        "script.b"
    ]
    assert parse_automation_order(
        {
            "zone_automation_orders": {
                ZONE_ID: ["script.beta", "light.bad", "automation.alpha"],
                "other": ["automation.alpha", "automation.gamma"],
                "bad": "nope",
            }
        }
    ) == ["script.beta", "automation.alpha", "automation.gamma"]
    assert parse_automation_order(None) == []
    assert parse_automation_order({"automation_order": "bad"}) == []

    assert merge_automation_order(
        [], ["automation.c", "automation.a"], ["automation.a", "automation.b", "automation.c"]
    ) == ["automation.c", "automation.b", "automation.a"]
    assert merge_automation_order(
        ["automation.c", "automation.b", "automation.a"],
        ["automation.a", "automation.b"],
        ["automation.a", "automation.b", "automation.c"],
    ) == ["automation.c", "automation.a", "automation.b"]
    assert merge_automation_order(["automation.a"], [], ["automation.a"]) == []

    assert is_accessory_entity_id("switch.plug_1") is True
    assert is_accessory_entity_id("automation.dimmer") is True
    assert is_accessory_entity_id("script.not_accessory") is False
    assert is_accessory_entity_id("switch.two__underscores") is False
    assert sanitize_accessory_order(
        ["script.skip", "switch.a", "automation.b", "switch.a", "light.c"]
    ) == ["switch.a", "automation.b"]
    assert parse_zone_accessory_orders(
        {
            "zone_accessory_orders": {
                ZONE_ID: ["switch.a", "script.bad", "switch.a"],
                "deleted": ["switch.z"],
                "empty": [],
            }
        },
        {ZONE_ID},
    ) == {ZONE_ID: ["switch.a"]}
    assert parse_zone_accessory_orders("bad", {ZONE_ID}) == {}
    assert parse_zone_accessory_orders({"zone_accessory_orders": []}, {ZONE_ID}) == {}

    # _sync_entity_order_list collision and domain guards.
    order = ["script.gamma", "automation.zeta", "automation.alpha"]
    assert (
        _sync_entity_order_list(
            order,
            {"action": "update", "entity_id": "script.gamma", "old_entity_id": "automation.zeta"},
            lambda _v: True,
        )
        is None
    )
    assert _sync_entity_order_list(
        order,
        {"action": "update", "entity_id": "automation.zeta", "old_entity_id": "automation.alpha"},
        lambda _v: True,
    ) == ["script.gamma", "automation.zeta"]
    assert (
        _sync_entity_order_list(
            order,
            {
                "action": "update",
                "entity_id": "automation.BAD",
                "old_entity_id": "automation.alpha",
            },
            lambda v: isinstance(v, str) and v.islower(),
        )
        is None
    )
    assert _sync_entity_order_list(
        order, {"action": "remove", "entity_id": "automation.zeta"}, lambda _v: True
    ) == ["script.gamma", "automation.alpha"]


@pytest.mark.parametrize("kind", ["automation", "accessory"])
async def test_order_subscribe_storage_and_registry_sync(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    hass_storage: dict[str, Any],
    kind: str,
) -> None:
    """Automation and accessory orders publish, persist, and follow renames/removals."""
    is_auto = kind == "automation"
    if is_auto:
        first = entity_registry.async_get_or_create(
            "script", "script", "ord_c", suggested_object_id="gamma"
        )
        second = entity_registry.async_get_or_create(
            "automation", "automation", "ord_b", suggested_object_id="beta"
        )
        renamed = "automation.zeta"
        handler = dashboard.websocket_set_automation_order
        msg_extra, store_key = {}, "automation_order"
    else:
        first = entity_registry.async_get_or_create(
            "switch", "zha", "zp_a", suggested_object_id="plug_a"
        )
        second = entity_registry.async_get_or_create(
            "switch", "zha", "zp_b", suggested_object_id="plug_b"
        )
        renamed = "switch.plug_z"
        handler = dashboard.websocket_set_zone_accessory_order
        msg_extra, store_key = {"zone_id": ZONE_ID}, "zone_accessory_orders"

    def _wrap(ids: list[str]) -> Any:
        return ids if is_auto else {ZONE_ID: ids}

    def _read(mgr: Any) -> tuple[str, ...]:
        return mgr.automation_order if is_auto else mgr.zone_accessory_orders.get(ZONE_ID, ())

    def _write(mgr: Any, ids: list[str]) -> None:
        if is_auto:
            mgr.set_automation_order(ids)
        else:
            mgr.set_zone_accessory_order(ZONE_ID, ids)

    await hass.async_block_till_done()
    with subscribed(hass) as sub:
        call_ws(hass, handler, {**msg_extra, "order": [first.entity_id, second.entity_id]})
        assert (await ws_pushed(hass, sub))[-1][store_key] == _wrap(
            [first.entity_id, second.entity_id]
        )

        entity_registry.async_update_entity(second.entity_id, new_entity_id=renamed)
        assert _read(loaded.runtime_data) == (first.entity_id, renamed)
        assert (await ws_pushed(hass, sub))[-1][store_key] == _wrap([first.entity_id, renamed])

        entity_registry.async_remove(renamed)
        await hass.async_block_till_done()
        assert _read(loaded.runtime_data) == (first.entity_id,)

    manager = loaded.runtime_data
    _write(manager, [first.entity_id])
    await manager.async_save()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD][store_key] == _wrap([first.entity_id])
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    manager = loaded.runtime_data
    assert _read(manager) == (first.entity_id,)
    _write(manager, [])
    await manager.async_save()
    assert STORE_KEY_DASHBOARD not in hass_storage[DOMAIN]["data"]


def _bp(eid: str, bp: str | None, **cfg: Any) -> tuple[str, str | None, dict[str, Any]]:
    base: dict[str, Any] = (
        {"actions": [{"event": "scenic_zha_routine", "event_data": {}}]} if bp else {}
    )
    return (eid, bp, {**base, **cfg})


@pytest.mark.usefixtures("cleanup_automations")
async def test_room_automation_summaries_and_default_order(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Room automations extract blueprint/generic summaries and sort by usefulness tier."""
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    select_id = entity_registry.async_get_entity_id("select", DOMAIN, zone.unique_id)
    assert select_id is not None
    _set_label_option(hass, loaded, LABEL)
    entity_registry.async_get_or_create(
        "binary_sensor", "workday", "workday_uid", suggested_object_id="workday_sensor"
    )
    zone_light = manager.zone_light_entity_id(zone)
    assert zone_light is not None
    hass.states.async_set(zone_light, "on", {"friendly_name": "Living Room"})
    for n in (1, 2, 3):
        hass.states.async_set(f"light.lamp_0{n}", "on", {"friendly_name": f"Lamp {n}"})

    raw_autos = [
        _bp(
            "automation.bp_wake",
            "scenic_zha/wake_up.yaml",
            trigger_variables={
                "wake_time": "07:00:00",
                "wake_time_helper": "input_datetime.wake_time",
                "weekdays": ["mon", "tue", "wed", "thu", "fri"],
            },
        ),
        _bp(
            "automation.bp_evening",
            "custom/evening_lights.yaml",
            triggers=[
                {"id": "sunset", "trigger": "sun.sunset", "options": {"offset": "-01:00:00"}}
            ],
            variables={
                "zones_input": [select_id],
                "sunset_minutes_helper": "input_number.sunset_min",
            },
        ),
        _bp(
            "automation.bp_bedtime",
            "scenic_zha/bedtime.yaml",
            trigger_variables={
                "bedtime": "23:00:00",
                "bedtime_helper": "input_datetime.bedtime",
                "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
            },
            variables={"lights_input": [zone_light]},
        ),
        _bp(
            "automation.bp_nightlight",
            "scenic_zha/nightlight.yaml",
            variables={
                "zones_input": [select_id],
                "scene_key": "Nightlight",
                "auto_off": True,
                "auto_off_minutes_typed": 30,
                "auto_off_helper": "input_boolean.nl_off",
                "auto_off_minutes_helper": "input_number.nl_min",
            },
        ),
        _bp(
            "automation.generic_sched",
            None,
            triggers=[
                {"trigger": "time", "at": "21:30:00"},
                {"trigger": "sun", "event": "sunrise", "offset": {"minutes": 15}},
            ],
            conditions=[
                {"condition": "state", "entity_id": "binary_sensor.workday_sensor", "state": "on"}
            ],
            actions=_act("light.turn_off", entity_id=zone_light),
        ),
        _bp(
            "automation.generic_mixed",
            None,
            triggers=[
                {"trigger": "time", "at": "22:00:00"},
                {"trigger": "state", "entity_id": "binary_sensor.motion"},
            ],
            actions=_act("light.turn_on", entity_id=zone_light),
        ),
        _bp(
            "automation.bp_coming",
            "scenic_zha/coming_home.yaml",
            variables={
                "zones_input": [select_id],
                "sunset_offset": {"hours": -1, "minutes": -30},
                "sunset_minutes_helper": "input_number.sunset_min",
            },
        ),
        _bp(
            "automation.bp_leaving_one",
            "scenic_zha/leaving_home.yaml",
            variables={"turn_off_lights_input": [zone_light], "switches_input": []},
        ),
        _bp(
            "automation.bp_leaving_three",
            "scenic_zha/leaving_home.yaml",
            variables={
                "turn_off_lights_input": ["light.lamp_01", "light.lamp_02", "light.lamp_03"]
            },
        ),
        _bp(
            "automation.bp_away",
            "scenic_zha/away.yaml",
            variables={
                "away_zones_input": [select_id],
                "sunset_offset": {"minutes": -30},
                "stop_time": "23:15:00",
                "stop_time_helper": "input_datetime.away_stop",
            },
        ),
    ]
    for eid, _bp_path, _cfg in raw_autos:
        entry = entity_registry.async_get_or_create(
            "automation", "automation", f"sum_{eid}", suggested_object_id=eid.partition(".")[2]
        )
        entity_registry.async_update_entity(entry.entity_id, labels={LABEL}, area_id=None)
    script_entry = entity_registry.async_get_or_create(
        "script", "script", "sum_script", suggested_object_id="plain_script"
    )
    entity_registry.async_update_entity(script_entry.entity_id, labels={LABEL})

    fake_configs = [
        (SimpleNamespace(entity_id=eid, unique_id=f"sum_{eid}"), bp, cfg)
        for eid, bp, cfg in raw_autos
    ]
    with (
        patch(
            "custom_components.scenic_zha.routines._automation_configs",
            side_effect=lambda _hass: iter(fake_configs),
        ),
        patch(
            "custom_components.scenic_zha.routines.entities_in_automation",
            return_value={zone_light},
        ),
        patch(
            "custom_components.scenic_zha.routines.entities_in_script",
            return_value={zone_light},
        ),
        subscribed(hass) as sub,
    ):
        rows = ws_events(sub)[0]["room_automations"]

    assert [r["entity_id"] for r in rows] == [
        "automation.bp_wake",
        "automation.bp_evening",
        "automation.bp_bedtime",
        "automation.bp_nightlight",
        "automation.generic_sched",
        "automation.bp_coming",
        "automation.bp_leaving_one",
        "automation.bp_leaving_three",
        "automation.bp_away",
        "automation.generic_mixed",
        "script.plain_script",
    ]
    by_id = {r["entity_id"]: r for r in rows}
    expected_summaries = {
        "automation.bp_wake": {
            "kind": "wake_up",
            "time": {"value": "07:00", "helper": "input_datetime.wake_time"},
            "weekdays": ["mon", "tue", "wed", "thu", "fri"],
        },
        "automation.bp_evening": {
            "kind": "evening_lights",
            "offset_sec": {"value": -3600, "helper": "input_number.sunset_min"},
        },
        "automation.bp_bedtime": {
            "kind": "bedtime",
            "time": {"value": "23:00", "helper": "input_datetime.bedtime"},
            "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        },
        "automation.bp_nightlight": {
            "kind": "nightlight",
            "scene": {"label": "Nightlight"},
            "auto_off": {"value": True, "helper": "input_boolean.nl_off"},
            "auto_off_minutes": {"value": 30, "helper": "input_number.nl_min"},
        },
        "automation.generic_sched": {
            "kind": "schedule",
            "triggers": [
                {"kind": "time", "value": "21:30"},
                {"kind": "sun", "event": "sunrise", "offset_sec": 900},
            ],
            "workday": "on",
        },
        "automation.bp_coming": {
            "kind": "coming_home",
            "offset_sec": {"value": -5400, "helper": "input_number.sunset_min"},
        },
        "automation.bp_leaving_one": {"kind": "leaving_home", "target_label": "Living Room"},
        "automation.bp_leaving_three": {"kind": "leaving_home", "target_label": "Lamp 1 +2 more"},
        "automation.bp_away": {
            "kind": "away",
            "offset_sec": -1800,
            "stop_time": {"value": "23:15", "helper": "input_datetime.away_stop"},
        },
    }
    for eid, summary in expected_summaries.items():
        assert by_id[eid]["summary"] == summary
    assert "summary" not in by_id["automation.generic_mixed"]
    assert "summary" not in by_id["script.plain_script"]


async def test_routine_summary_edge_cases_b15(
    loaded: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    """B15: reject bad offsets/durations, clear day filters on or/not, check nightlight summary."""
    for bad_offset in ("{{ bad }}", "00:05:00"):
        assert (
            _parse_time_at_entry({"entity_id": "input_datetime.wake", "offset": bad_offset}) is None
        )
    assert _parse_time_at_entry({"entity_id": "input_datetime.wake", "offset": "00:00:00"}) == {
        "kind": "time",
        "helper": "input_datetime.wake",
    }

    for bad_dur in (
        {},
        {"weeks": 1},
        {"minutes": 5, "bogus": 1},
        {"minutes": None},
        {"minutes": True},
    ):
        assert _parse_duration_sec(bad_dur) is None

    workday = entity_registry.async_get_or_create(
        "binary_sensor", "workday", "b15_wd", suggested_object_id="b15_workday"
    )
    for compound in ("or", "not"):
        raw = {
            "conditions": [
                {"condition": "time", "weekday": ["mon"]},
                {"condition": "time", "weekday": ["tue"]},
                {"condition": "state", "entity_id": workday.entity_id, "state": "on"},
                {"condition": compound, "conditions": []},
            ]
        }
        assert _extract_schedule_day_filter(raw, entity_registry) == (None, None)

    manager = loaded.runtime_data
    select_id = entity_registry.async_get_entity_id(
        "select", DOMAIN, manager.zones[ZONE_ID].unique_id
    )
    assert select_id is not None
    summary = _summary_nightlight(
        {
            "variables": {
                "zones_input": [f"  {select_id}  ", "  "],
                "scene_key": "  Nightlight  ",
                "auto_off": True,
                "auto_off_minutes_typed": 45,
            }
        },
        {},
        targets=(),
        entities=entity_registry,
        manager=manager,
    )
    assert summary == {
        "kind": "nightlight",
        "scene": {"label": "Nightlight"},
        "auto_off": {"value": True},
        "auto_off_minutes": {"value": 45},
    }


def _register_plug_fixtures(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
) -> tuple[dr.DeviceEntry, str, str]:
    """Register umbrella room and standalone/excluded switch fixtures for plug tests."""
    device_registry.async_update_device(group_device.id, area_id="living_room")
    whole_dev = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("zha", f"{GROUP_TWO:04x}")},
        name="Whole House",
    )
    entity_registry.async_get_or_create(
        "light",
        "zha",
        f"light_zha_group_0x{GROUP_TWO:04x}",
        suggested_object_id="whole_house",
        device_id=whole_dev.id,
    )
    xmas = entity_registry.async_get_or_create(
        "switch",
        "matter",
        "plug_xmas",
        suggested_object_id="xmas_tree",
        original_name="Z Xmas Tree",
    )
    entity_registry.async_update_entity(xmas.entity_id, area_id="living_room", labels={LABEL})
    plug_dev = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("matter", "plug_dev_1")},
        name="A Lamp Plug",
    )
    device_registry.async_update_device(plug_dev.id, area_id="living_room", labels={LABEL})
    lamp_plug = entity_registry.async_get_or_create(
        "switch",
        "matter",
        "plug_lamp",
        suggested_object_id="lamp_plug",
        device_id=plug_dev.id,
    )
    entity_registry.async_get_or_create(
        "switch",
        "matter",
        "plug_child_lock",
        suggested_object_id="lamp_plug_child_lock",
        device_id=plug_dev.id,
        entity_category=EntityCategory.CONFIG,
    )
    for uid, slug, platform, area, labels, disabled_by in (
        ("wall_relay", "wall_relay", "zha", "living_room", set(), None),
        (
            "dis_plug",
            "disabled_plug",
            "matter",
            "living_room",
            {LABEL},
            er.RegistryEntryDisabler.USER,
        ),
        ("rest_plug", "restored_plug", "matter", "living_room", {LABEL}, None),
        ("scenic_dyn", "scenic_dynamic", DOMAIN, "living_room", {LABEL}, None),
        ("kitchen_plug", "kitchen_plug", "matter", "kitchen", {LABEL}, None),
        ("group_plug", "group_plug", "zha", "living_room", {LABEL}, None),
    ):
        sw = entity_registry.async_get_or_create(
            "switch", platform, uid, suggested_object_id=slug, disabled_by=disabled_by
        )
        entity_registry.async_update_entity(sw.entity_id, area_id=area, labels=labels)
    hass.states.async_set("switch.restored_plug", "unavailable", {ATTR_RESTORED: True})
    return plug_dev, xmas.entity_id, lamp_plug.entity_id


async def test_labelled_standalone_plugs(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    group_device: dr.DeviceEntry,
    make_entry: Any,
    zha: None,
) -> None:
    """Labelled standalone switches appear in room & umbrella subscribe payloads only."""
    del zha
    entry = make_entry(
        zones=[
            {"group_id": GROUP_TWO, "entity_id": "light.whole_house"},
            {"group_id": GROUP, "entity_id": "light.zone_group"},
        ]
    )
    plug_dev, xmas_id, lamp_plug_id = _register_plug_fixtures(
        hass, entry, device_registry, entity_registry, group_device
    )
    lamps_by_zone = {ZONE_TWO_ID: [lamp(1), lamp(2), lamp(3)], ZONE_ID: [lamp(1), lamp(2)]}
    with (
        patch(
            "custom_components.scenic_zha.manager.async_zone_lamps",
            side_effect=lambda _h, z, **_kw: lamps_by_zone[z.zone_id],
        ),
        patch(
            "custom_components.scenic_zha.manager.async_zone_plugs",
            side_effect=lambda _h, z: ["switch.group_plug"] if z.zone_id == ZONE_ID else [],
        ),
        patch("custom_components.scenic_zha.manager.async_find_rooms", return_value=None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        _set_label_option(hass, entry, LABEL)
        cfg = call_ws(hass, dashboard.websocket_config, {"type": f"{DOMAIN}/config"})
        for z in cfg.send_result.call_args.args[1]["zones"]:
            assert {p["entity_id"] for p in z["plugs"]} == {"switch.group_plug"}
        with subscribed(hass) as sub:
            want = [lamp_plug_id, xmas_id]
            for zid in (ZONE_ID, ZONE_TWO_ID):
                assert [p["entity_id"] for p in ws_events(sub)[0]["labelled_plugs"][zid]] == want
            entity_registry.async_update_entity(xmas_id, labels=set())
            assert [
                p["entity_id"] for p in (await ws_pushed(hass, sub))[-1]["labelled_plugs"][ZONE_ID]
            ] == [lamp_plug_id]
            entity_registry.async_update_entity(xmas_id, labels={LABEL}, area_id="kitchen")
            await hass.async_block_till_done()
            entity_registry.async_update_entity(xmas_id, area_id="living_room")
            assert [
                p["entity_id"] for p in (await ws_pushed(hass, sub))[-1]["labelled_plugs"][ZONE_ID]
            ] == want
            device_registry.async_update_device(plug_dev.id, name_by_user="Desk Plug")
            assert (
                "Desk Plug"
                in (await ws_pushed(hass, sub))[-1]["labelled_plugs"][ZONE_ID][0]["name"]
            )
            device_registry.async_update_device(plug_dev.id, labels=set())
            assert [
                p["entity_id"] for p in (await ws_pushed(hass, sub))[-1]["labelled_plugs"][ZONE_ID]
            ] == [xmas_id]
            call_ws(
                hass,
                dashboard.websocket_set_zone_accessory_order,
                {
                    "type": f"{DOMAIN}/set_zone_accessory_order",
                    "zone_id": ZONE_ID,
                    "order": [xmas_id],
                },
            )
            assert (await ws_pushed(hass, sub))[-1]["zone_accessory_orders"][ZONE_ID] == [xmas_id]
