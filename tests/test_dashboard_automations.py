"""Tests for dashboard-linked automations and scripts backend."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import Mock

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import ATTR_RESTORED
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.zha_scenes import dashboard
from custom_components.zha_scenes.const import DOMAIN
from custom_components.zha_scenes.dashboard import (
    AUTOMATION_CONTROL_DOMAINS,
    MAX_AUTOMATION_CONTROLS,
    MAX_AUTOMATIONS,
    parse_dashboard_automations,
    sanitize_dashboard_automations,
)
from custom_components.zha_scenes.manager import SAVE_DELAY, STORE_KEY_DASHBOARD

from .common import stored_data
from .conftest import ZONE_ID


def _call_ws(
    hass: HomeAssistant,
    handler: Any,
    msg: dict[str, Any] | None = None,
    *,
    admin: bool = True,
    connection: Mock | None = None,
) -> Mock:
    """Invoke a websocket command handler with schema validation."""
    conn = connection or Mock(user=Mock(is_admin=admin), subscriptions={})
    payload = {"id": 1, "type": handler._ws_command, **(msg or {})}
    validated = handler._ws_schema(payload) if handler._ws_schema else payload
    handler(hass, conn, validated)
    return conn


def _events(conn: Mock) -> list[dict[str, Any]]:
    """Return all event payloads sent via `send_message`."""
    return [call.args[0]["event"] for call in conn.send_message.call_args_list]


def test_sanitize_and_parse_dashboard_automations() -> None:
    """Sanitizer drops bad entries/domains, deduplicates preserving order, and caps lengths."""
    assert sanitize_dashboard_automations(None) is None
    assert sanitize_dashboard_automations("bad") is None
    assert sanitize_dashboard_automations({}) is None
    assert sanitize_dashboard_automations([]) == []

    # All supported control domains are accepted; invalid/unsupported controls are skipped.
    all_controls = [f"{domain}.ctrl" for domain in sorted(AUTOMATION_CONTROL_DOMAINS)]
    assert len(all_controls) == MAX_AUTOMATION_CONTROLS
    cleaned = sanitize_dashboard_automations(
        [
            "not-a-dict",
            {"entity_id": 123},
            {"entity_id": "invalid_entity"},
            {"entity_id": "light.living_room"},
            {
                "entity_id": "automation.morning",
                "controls": [
                    "light.ignored",
                    "automation.ignored",
                    "bad_id",
                    123,
                    "input_datetime.wake",
                    "input_datetime.wake",
                    "switch.enable_morning",
                ],
            },
            # Duplicate row preserves first-seen entry and its controls.
            {"entity_id": "automation.morning", "controls": ["input_boolean.other"]},
            {"entity_id": "script.bedtime", "controls": "not-a-list"},
            {"entity_id": "script.all_controls", "controls": [*all_controls, "switch.overflow"]},
        ]
    )
    assert cleaned == [
        {
            "entity_id": "automation.morning",
            "controls": ["input_datetime.wake", "switch.enable_morning"],
        },
        {"entity_id": "script.bedtime", "controls": []},
        {"entity_id": "script.all_controls", "controls": all_controls},
    ]

    # Truncates rows at MAX_AUTOMATIONS after skipping invalid/duplicate rows.
    many_rows: list[Any] = [
        {"entity_id": "light.skip"},
        *[
            {"entity_id": f"automation.row_{idx}", "controls": []}
            for idx in range(MAX_AUTOMATIONS + 5)
        ],
    ]
    capped = sanitize_dashboard_automations(many_rows)
    assert capped is not None
    assert len(capped) == MAX_AUTOMATIONS
    assert capped[0]["entity_id"] == "automation.row_0"
    assert capped[-1]["entity_id"] == f"automation.row_{MAX_AUTOMATIONS - 1}"

    # parse_dashboard_automations never raises and falls back to [].
    assert parse_dashboard_automations(None) == []
    assert parse_dashboard_automations("bad") == []
    assert parse_dashboard_automations({}) == []
    assert parse_dashboard_automations({"automations": "bad"}) == []
    assert parse_dashboard_automations(
        {"automations": [{"entity_id": "automation.a", "controls": ["time.start"]}]}
    ) == [{"entity_id": "automation.a", "controls": ["time.start"]}]


async def test_set_automations_subscribe_push_and_config_id_resolution(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """set_automations deduplicates, pushes live subscribe events, and resolves config_id."""
    # 1. Registry entry with unique_id -> config_id comes from unique_id (beats state attr).
    reg_auto = entity_registry.async_get_or_create(
        "automation",
        "automation",
        "auto_uid_123",
        suggested_object_id="morning_lights",
    )
    hass.states.async_set(reg_auto.entity_id, "on", {"id": "state_id_ignored"})

    # 2. Script with registry unique_id -> config_id comes from unique_id.
    reg_script = entity_registry.async_get_or_create(
        "script",
        "script",
        "bedtime_script_uid",
        suggested_object_id="bedtime",
    )

    # 3. YAML/non-registry automation with state attribute `id` -> fallback to state id.
    hass.states.async_set("automation.yaml_editable", "on", {"id": "yaml_cfg_42"})

    # 4. Non-editable automations (no registry unique_id, empty or non-string state `id`).
    hass.states.async_set("automation.non_editable", "on", {"id": ""})
    hass.states.async_set("automation.int_id", "on", {"id": 42})
    hass.states.async_set("automation.bool_id", "on", {"id": True})

    # 5. Restored orphan registry entry -> config_id must be None.
    reg_orphan = entity_registry.async_get_or_create(
        "automation",
        "automation",
        "orphan_uid",
        suggested_object_id="orphan_auto",
    )
    hass.states.async_set(reg_orphan.entity_id, "unavailable", {ATTR_RESTORED: True})

    # 6. Script without registry entry -> None even if state has an `id` attribute.
    hass.states.async_set("script.yaml_script", "off", {"id": "should_not_be_used"})

    sub = _call_ws(hass, dashboard.websocket_subscribe)
    try:
        assert _events(sub)[0]["automations"] == []

        # Config payload stays unchanged (no automations key).
        cfg_conn = _call_ws(hass, dashboard.websocket_config)
        assert "automations" not in cfg_conn.send_result.call_args.args[1]

        _call_ws(
            hass,
            dashboard.websocket_set_automations,
            {
                "automations": [
                    {
                        "entity_id": reg_auto.entity_id,
                        "controls": ["input_datetime.wake", "input_datetime.wake"],
                    },
                    {"entity_id": reg_auto.entity_id, "controls": ["input_boolean.dup"]},
                    {"entity_id": reg_script.entity_id},
                    {"entity_id": "automation.yaml_editable"},
                    {"entity_id": "automation.non_editable"},
                    {"entity_id": "automation.int_id"},
                    {"entity_id": "automation.bool_id"},
                    {
                        "entity_id": reg_orphan.entity_id,
                    },
                    {"entity_id": "script.yaml_script"},
                    {"entity_id": "automation.pending_ui"},
                ]
            },
        )
        assert len(_events(sub)) == 2
        assert _events(sub)[-1]["automations"] == [
            {
                "entity_id": reg_auto.entity_id,
                "controls": ["input_datetime.wake"],
                "config_id": "auto_uid_123",
            },
            {
                "entity_id": reg_script.entity_id,
                "controls": [],
                "config_id": "bedtime_script_uid",
            },
            {
                "entity_id": "automation.yaml_editable",
                "controls": [],
                "config_id": "yaml_cfg_42",
            },
            {
                "entity_id": "automation.non_editable",
                "controls": [],
                "config_id": None,
            },
            {
                "entity_id": "automation.int_id",
                "controls": [],
                "config_id": None,
            },
            {
                "entity_id": "automation.bool_id",
                "controls": [],
                "config_id": None,
            },
            {
                "entity_id": reg_orphan.entity_id,
                "controls": [],
                "config_id": None,
            },
            {
                "entity_id": "script.yaml_script",
                "controls": [],
                "config_id": None,
            },
            {
                "entity_id": "automation.pending_ui",
                "controls": [],
                "config_id": None,
            },
        ]

        # Updating unique_id in the entity registry triggers a live push with refreshed config_id.
        entity_registry.async_update_entity(reg_auto.entity_id, new_unique_id="auto_uid_999")
        await hass.async_block_till_done()
        assert len(_events(sub)) == 3
        assert _events(sub)[-1]["automations"][0]["config_id"] == "auto_uid_999"

        # Unrelated entity registry attribute updates do NOT push.
        entity_registry.async_update_entity(reg_auto.entity_id, name="Renamed Friendly")
        await hass.async_block_till_done()
        assert len(_events(sub)) == 3

        # Creating a registry entry for an already-linked entity pushes refreshed config_id,
        # while creating an unrelated registry entry does not push.
        entity_registry.async_get_or_create(
            "automation", "automation", "uid_unrelated", suggested_object_id="unrelated_auto"
        )
        await hass.async_block_till_done()
        assert len(_events(sub)) == 3

        created = entity_registry.async_get_or_create(
            "automation", "automation", "uid_created_late", suggested_object_id="pending_ui"
        )
        assert created.entity_id == "automation.pending_ui"
        await hass.async_block_till_done()
        assert len(_events(sub)) == 4
        assert _events(sub)[-1]["automations"][8] == {
            "entity_id": "automation.pending_ui",
            "controls": [],
            "config_id": "uid_created_late",
        }

        # dashboard_automations property returns defensive copies.
        snapshot = loaded.runtime_data.dashboard_automations
        snapshot[0]["controls"].append("switch.mutated")
        assert loaded.runtime_data.dashboard_automations[0]["controls"] == ["input_datetime.wake"]
    finally:
        sub.subscriptions[1]()


async def test_dashboard_automations_storage_roundtrip_and_omission(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
    hass_storage: dict[str, Any],
) -> None:
    """Stored automations sanitize & round-trip across reload and omit cleanly when empty."""
    hass_storage[DOMAIN] = stored_data(
        {
            "palettes": [],
            "scenes": {},
            "palettes_cached": {},
            STORE_KEY_DASHBOARD: {
                "added": False,
                "layouts": {},
                "automations": [
                    {
                        "entity_id": "automation.evening",
                        "controls": ["input_datetime.sunset", "light.bad", "input_datetime.sunset"],
                    },
                    {"entity_id": "light.not_an_automation", "controls": []},
                    {"entity_id": "script.goodnight", "controls": "bad"},
                ],
            },
        }
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    expected = (
        {"entity_id": "automation.evening", "controls": ["input_datetime.sunset"]},
        {"entity_id": "script.goodnight", "controls": []},
    )
    assert entry.runtime_data.dashboard_automations == expected

    # Reload persists sanitized automations even when added=False and layouts={}.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.dashboard_automations == expected
    assert hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD] == {
        "added": False,
        "layouts": {},
        "automations": [
            {"entity_id": "automation.evening", "controls": ["input_datetime.sunset"]},
            {"entity_id": "script.goodnight", "controls": []},
        ],
    }

    # With a layout present and automations cleared, the "automations" key is omitted.
    manager = entry.runtime_data
    manager.set_dashboard_layout(ZONE_ID, {"order": ["relax"], "hidden": []})
    manager.set_dashboard_automations([])
    await manager.async_save()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD] == {
        "added": False,
        "layouts": {ZONE_ID: {"order": ["relax"], "hidden": []}},
    }
    assert "automations" not in hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]

    # Clearing the layout too omits STORE_KEY_DASHBOARD completely.
    manager.set_dashboard_layout(ZONE_ID, None)
    await manager.async_save()
    assert STORE_KEY_DASHBOARD not in hass_storage[DOMAIN]["data"]


async def test_entity_registry_rename_sync_and_dedup(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Entity registry renames update linked rows and controls in-place with deduplication."""
    auto_a = entity_registry.async_get_or_create(
        "automation", "automation", "uid_a", suggested_object_id="morning_a"
    )
    auto_b = entity_registry.async_get_or_create(
        "automation", "automation", "uid_b", suggested_object_id="morning_b"
    )
    ctrl_1 = entity_registry.async_get_or_create(
        "input_boolean", "input_boolean", "ctrl_1", suggested_object_id="enable_a"
    )
    ctrl_2 = entity_registry.async_get_or_create(
        "input_boolean", "input_boolean", "ctrl_2", suggested_object_id="enable_b"
    )

    manager = loaded.runtime_data
    manager.set_dashboard_automations(
        [
            {"entity_id": auto_a.entity_id, "controls": [ctrl_1.entity_id, ctrl_2.entity_id]},
            {"entity_id": auto_b.entity_id, "controls": [ctrl_1.entity_id]},
        ]
    )

    sub = _call_ws(hass, dashboard.websocket_subscribe)
    try:
        assert len(_events(sub)) == 1

        # 1. Rename a row entity -> updates in-place and pushes subscribe event.
        entity_registry.async_update_entity(
            auto_a.entity_id, new_entity_id="automation.morning_renamed"
        )
        await hass.async_block_till_done()
        assert len(_events(sub)) == 2
        assert _events(sub)[-1]["automations"][0] == {
            "entity_id": "automation.morning_renamed",
            "controls": [ctrl_1.entity_id, ctrl_2.entity_id],
            "config_id": "uid_a",
        }

        # 2. Rename a control entity -> updates across all rows and pushes subscribe event.
        entity_registry.async_update_entity(
            ctrl_1.entity_id, new_entity_id="input_boolean.enable_renamed"
        )
        await hass.async_block_till_done()
        assert len(_events(sub)) == 3
        assert manager.dashboard_automations == (
            {
                "entity_id": "automation.morning_renamed",
                "controls": ["input_boolean.enable_renamed", ctrl_2.entity_id],
            },
            {"entity_id": auto_b.entity_id, "controls": ["input_boolean.enable_renamed"]},
        )

        # 3. Rename collision deduplicates controls and rows preserving first-seen order.
        hass.bus.async_fire(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            {
                "action": "update",
                "entity_id": "input_boolean.enable_renamed",
                "old_entity_id": ctrl_2.entity_id,
                "changes": {"entity_id": ctrl_2.entity_id},
            },
        )
        await hass.async_block_till_done()
        assert len(_events(sub)) == 4
        assert manager.dashboard_automations[0]["controls"] == ["input_boolean.enable_renamed"]

        hass.bus.async_fire(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            {
                "action": "update",
                "entity_id": "automation.morning_renamed",
                "old_entity_id": auto_b.entity_id,
                "changes": {"entity_id": auto_b.entity_id},
            },
        )
        await hass.async_block_till_done()
        assert len(_events(sub)) == 5
        assert manager.dashboard_automations == (
            {
                "entity_id": "automation.morning_renamed",
                "controls": ["input_boolean.enable_renamed"],
            },
        )

        # 4. Unrelated renames and domain-changing renames are ignored without pushing.
        for old_id, new_id in (
            ("automation.unrelated", "automation.unrelated_renamed"),
            ("automation.morning_renamed", "light.living_room"),
            ("automation.morning_renamed", "script.morning_renamed"),
            ("input_boolean.enable_renamed", "switch.enable_renamed"),
        ):
            hass.bus.async_fire(
                er.EVENT_ENTITY_REGISTRY_UPDATED,
                {
                    "action": "update",
                    "entity_id": new_id,
                    "old_entity_id": old_id,
                    "changes": {"entity_id": old_id},
                },
            )
            await hass.async_block_till_done()
        assert len(_events(sub)) == 5
        assert manager.dashboard_automations == (
            {
                "entity_id": "automation.morning_renamed",
                "controls": ["input_boolean.enable_renamed"],
            },
        )
    finally:
        sub.subscriptions[1]()


async def test_entity_registry_remove_and_unload_cleanup(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Entity registry removals prune linked rows/controls and listener unsubscribes on unload."""
    auto_a = entity_registry.async_get_or_create(
        "automation", "automation", "uid_a", suggested_object_id="morning_a"
    )
    ctrl_1 = entity_registry.async_get_or_create(
        "input_boolean", "input_boolean", "ctrl_1", suggested_object_id="enable_a"
    )
    unrelated = entity_registry.async_get_or_create(
        "input_boolean", "input_boolean", "ctrl_other", suggested_object_id="unrelated"
    )

    manager = loaded.runtime_data
    manager.set_dashboard_automations(
        [{"entity_id": auto_a.entity_id, "controls": [ctrl_1.entity_id]}]
    )

    sub = _call_ws(hass, dashboard.websocket_subscribe)
    try:
        assert len(_events(sub)) == 1

        # Unrelated entity removal does not emit a push.
        entity_registry.async_remove(unrelated.entity_id)
        await hass.async_block_till_done()
        assert len(_events(sub)) == 1

        # Removing a linked control drops it from controls and pushes update.
        entity_registry.async_remove(ctrl_1.entity_id)
        await hass.async_block_till_done()
        assert len(_events(sub)) == 2
        assert manager.dashboard_automations == ({"entity_id": auto_a.entity_id, "controls": []},)

        # Removing a linked automation drops the row and pushes update.
        entity_registry.async_remove(auto_a.entity_id)
        await hass.async_block_till_done()
        assert len(_events(sub)) == 3
        assert manager.dashboard_automations == ()
        assert _events(sub)[-1]["automations"] == []
    finally:
        sub.subscriptions[1]()

    # Unload unsubscribes the entity registry listener cleanly.
    auto_c = entity_registry.async_get_or_create(
        "automation", "automation", "uid_c", suggested_object_id="evening_c"
    )
    manager.set_dashboard_automations([{"entity_id": auto_c.entity_id, "controls": []}])
    assert manager._unsub_entity_registry is not None

    assert await hass.config_entries.async_unload(loaded.entry_id)
    await hass.async_block_till_done()
    assert manager._unsub_entity_registry is None

    # Removing after unload does not invoke the unloaded manager's listener.
    entity_registry.async_remove(auto_c.entity_id)
    await hass.async_block_till_done()
    assert manager.dashboard_automations == ({"entity_id": auto_c.entity_id, "controls": []},)


async def test_set_dashboard_automations_sanitizes_and_schedules_save(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    hass_storage: dict[str, Any],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Direct setter sanitizes inputs and delayed saves persist across set, rename and remove."""
    auto = entity_registry.async_get_or_create(
        "automation", "automation", "uid_save", suggested_object_id="save_auto"
    )
    ctrl = entity_registry.async_get_or_create(
        "switch", "switch", "ctrl_save", suggested_object_id="save_ctrl"
    )
    manager = loaded.runtime_data

    # Direct caller gets bad domains skipped, duplicates removed, and max limits enforced.
    excess_rows = [
        {"entity_id": "light.bad", "controls": []},
        {
            "entity_id": auto.entity_id,
            "controls": (
                "light.bad_ctrl",
                ctrl.entity_id,
                ctrl.entity_id,
                *(f"switch.extra_{idx}" for idx in range(MAX_AUTOMATION_CONTROLS + 2)),
            ),
        },
        {"entity_id": auto.entity_id, "controls": []},
        *(
            {"entity_id": f"automation.cap_{idx}", "controls": ()}
            for idx in range(MAX_AUTOMATIONS + 5)
        ),
    ]
    manager.set_dashboard_automations(excess_rows)
    assert len(manager.dashboard_automations) == MAX_AUTOMATIONS
    assert manager.dashboard_automations[0] == {
        "entity_id": auto.entity_id,
        "controls": [
            ctrl.entity_id,
            *(f"switch.extra_{idx}" for idx in range(MAX_AUTOMATION_CONTROLS - 1)),
        ],
    }

    # Delayed save writes STORE_KEY_DASHBOARD after set_dashboard_automations without unload.
    freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
    async_fire_time_changed(hass, fire_all=True)
    await hass.async_block_till_done()
    assert (
        hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]["automations"][0]
        == manager.dashboard_automations[0]
    )

    # Rename triggers scheduled save without unload.
    entity_registry.async_update_entity(ctrl.entity_id, new_entity_id="switch.save_ctrl_renamed")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
    async_fire_time_changed(hass, fire_all=True)
    await hass.async_block_till_done()
    assert (
        hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]["automations"][0]["controls"][0]
        == "switch.save_ctrl_renamed"
    )

    # Remove triggers scheduled save without unload.
    entity_registry.async_remove("switch.save_ctrl_renamed")
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
    async_fire_time_changed(hass, fire_all=True)
    await hass.async_block_till_done()
    assert (
        "switch.save_ctrl_renamed"
        not in hass_storage[DOMAIN]["data"][STORE_KEY_DASHBOARD]["automations"][0]["controls"]
    )
