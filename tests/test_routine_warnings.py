"""Tests for proactive routine missing-scene warnings and Home Assistant Repair issues."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import Mock

from homeassistant.components.automation import (
    DOMAIN as AUTOMATION_DOMAIN,
    EVENT_AUTOMATION_RELOADED,
)
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.automation.helpers import async_get_blueprints
from homeassistant.components.blueprint.models import Blueprint
from homeassistant.const import ATTR_ENTITY_ID, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
    issue_registry as ir,
)
from homeassistant.setup import async_setup_component
from homeassistant.util import yaml as yaml_util
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.zha_scenes import dashboard
from custom_components.zha_scenes.const import CONF_ZONES, DOMAIN
from custom_components.zha_scenes.routine_warnings import (
    ROUTINE_WARNING_ISSUE_PREFIX,
    clear_routine_repair_issues,
    collect_routine_warnings,
)

from .conftest import GROUP, ZONE_ID

ROOT = Path(__file__).resolve().parents[1]
AUTO_BP_DIR = ROOT / "blueprints" / "automation" / DOMAIN
SELECT_ENTITY_ID = "select.zone_group_scene"


@pytest.fixture(autouse=True)
async def _cleanup_automations(hass: HomeAssistant) -> AsyncIterator[None]:
    """Turn off any test automations before teardown."""
    yield
    if AUTOMATION_DOMAIN in hass.config.components:
        await hass.services.async_call(
            AUTOMATION_DOMAIN, "turn_off", {ATTR_ENTITY_ID: "all"}, blocking=True
        )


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


async def _setup_automations(
    hass: HomeAssistant,
    specs: list[tuple[str | dict[str, Any], str, str, str, dict[str, Any]]],
) -> None:
    """Set up one or more blueprint automations via HA's real automation component."""
    blueprints = async_get_blueprints(hass)
    configs: list[dict[str, Any]] = []
    for source, bp_ref, automation_id, alias, inputs_data in specs:
        if isinstance(source, str):
            raw = yaml_util.load_yaml(str(AUTO_BP_DIR / source))
            assert isinstance(raw, dict)
        else:
            raw = source
        blueprints._blueprints[bp_ref] = Blueprint(
            raw,
            path=bp_ref,
            expected_domain=AUTOMATION_DOMAIN,
            schema=AUTOMATION_BLUEPRINT_SCHEMA,
        )
        configs.append(
            {
                "id": automation_id,
                "alias": alias,
                "use_blueprint": {"path": bp_ref, "input": inputs_data},
            }
        )
    assert await async_setup_component(hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: configs})
    await hass.async_block_till_done()


def _routine_issues(hass: HomeAssistant) -> dict[str, ir.IssueEntry]:
    """Return all active ZHA Scenes routine missing-scene Repair issues keyed by issue_id."""
    issue_reg = ir.async_get(hass)
    return {
        issue_id: issue
        for (domain, issue_id), issue in issue_reg.issues.items()
        if domain == DOMAIN and issue_id.startswith(ROUTINE_WARNING_ISSUE_PREFIX)
    }


async def test_all_five_blueprints_and_github_import_paths(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """All 5 scene-targeting blueprints detect missing scenes under local and GitHub paths."""
    manager = loaded.runtime_data
    # Restrict the zone to only `relax` so every blueprint misses scenes.
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])

    await _setup_automations(
        hass,
        [
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "ev_default",
                "At Sunset",
                {"zones": [SELECT_ENTITY_ID]},
            ),
            (
                "coming_home.yaml",
                "Picardas/coming_home.yaml",
                "coming_gh",
                "Coming Home",
                {"zones": [SELECT_ENTITY_ID], "scene": "read"},
            ),
            (
                "away.yaml",
                "Picardas/away.yaml",
                "away_gh",
                "Mimic Presence",
                {"mimic_zones": [SELECT_ENTITY_ID], "mimic_scene": "golden_hours"},
            ),
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bedtime_local",
                "Go to Sleep",
                {"nightlight_zones": [SELECT_ENTITY_ID]},
            ),
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_keep",
                "Wake Up Keep",
                {"zones": [SELECT_ENTITY_ID], "after_wake": "keep"},
            ),
            (
                "wake_up.yaml",
                "Picardas/wake_up.yaml",
                "wake_nl",
                "Wake Up Natural",
                {"zones": [SELECT_ENTITY_ID], "after_wake": "natural_light"},
            ),
        ],
    )

    warnings = collect_routine_warnings(hass, manager)
    assert set(warnings) == {
        "automation.at_sunset",
        "automation.coming_home",
        "automation.mimic_presence",
        "automation.go_to_sleep",
        "automation.wake_up_keep",
        "automation.wake_up_natural",
    }

    assert warnings["automation.at_sunset"] == [
        {
            "zone_id": ZONE_ID,
            "zone_name": "Zone group",
            "scene_key": "natural_light",
            "scene_name": "Natural light",
        }
    ]
    assert warnings["automation.coming_home"] == [
        {
            "zone_id": ZONE_ID,
            "zone_name": "Zone group",
            "scene_key": "read",
            "scene_name": "Read",
        }
    ]
    assert warnings["automation.mimic_presence"] == [
        {
            "zone_id": ZONE_ID,
            "zone_name": "Zone group",
            "scene_key": "golden_hours",
            "scene_name": "Golden hours",
        }
    ]
    assert warnings["automation.go_to_sleep"] == [
        {
            "zone_id": ZONE_ID,
            "zone_name": "Zone group",
            "scene_key": "nightlight",
            "scene_name": "Nightlight",
        }
    ]
    # wake_up with after_wake=keep checks nightlight, rest, relax, energize; relax is present.
    assert [w["scene_key"] for w in warnings["automation.wake_up_keep"]] == [
        "nightlight",
        "rest",
        "energize",
    ]
    # wake_up with after_wake=natural_light additionally requires natural_light.
    assert [w["scene_key"] for w in warnings["automation.wake_up_natural"]] == [
        "nightlight",
        "rest",
        "energize",
        "natural_light",
    ]


async def test_zero_false_positives_and_renamed_select_entity(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Unrelated blueprints, empty zones, and leaving_home never warn; renamed selects match."""
    manager = loaded.runtime_data
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])

    # Rename the zone's select entity to a custom entity ID.
    renamed = entity_registry.async_update_entity(
        SELECT_ENTITY_ID, new_entity_id="select.custom_living_scenes"
    )
    assert renamed.entity_id == "select.custom_living_scenes"
    await hass.async_block_till_done()

    # Unrelated user blueprint sharing the `evening_lights.yaml` filename.
    unrelated_yaml = yaml_util.parse_yaml(
        """
blueprint:
  name: Third-party evening lights
  domain: automation
  input:
    zones:
      default: []
    scene:
      default: natural_light
triggers:
  - trigger: state
    entity_id: input_boolean.test
variables:
  zones_input: !input zones
  scene_key: !input scene
actions:
  - action: light.turn_on
    target:
      entity_id: light.zone_group
"""
    )
    assert isinstance(unrelated_yaml, dict)

    await _setup_automations(
        hass,
        [
            # Unrelated blueprint with same filename -> must NOT warn.
            (
                unrelated_yaml,
                "other_author/evening_lights.yaml",
                "unrelated_ev",
                "Unrelated Evening",
                {"zones": ["select.custom_living_scenes"], "scene": "natural_light"},
            ),
            # Empty zones -> must NOT warn.
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "empty_zones",
                "Empty Sunset",
                {"zones": []},
            ),
            # leaving_home.yaml does not target scenes -> must NOT warn.
            (
                "leaving_home.yaml",
                f"{DOMAIN}/leaving_home.yaml",
                "leaving_test",
                "Leaving Home",
                {"turn_off_lights": ["light.zone_group"]},
            ),
            # Satisfied scene (`relax` is offered on the zone) -> must NOT warn.
            (
                "coming_home.yaml",
                f"{DOMAIN}/coming_home.yaml",
                "satisfied_coming",
                "Satisfied Coming",
                {"zones": ["select.custom_living_scenes"], "scene": "relax"},
            ),
            # Missing scene on the custom-renamed select entity -> MUST warn!
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "renamed_sunset",
                "Renamed Sunset",
                {"zones": ["select.custom_living_scenes"], "scene": "natural_light"},
            ),
        ],
    )

    warnings = collect_routine_warnings(hass, manager)
    assert list(warnings) == ["automation.renamed_sunset"]
    assert warnings["automation.renamed_sunset"][0]["zone_id"] == ZONE_ID
    assert warnings["automation.renamed_sunset"][0]["scene_key"] == "natural_light"


async def test_repair_issues_lifecycle_and_unload_cleanup(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Repair issues auto-create, update, clear on scene edits, and clean up on unload."""
    manager = loaded.runtime_data
    # Remove nightlight and rest so wake_up is missing them, while relax and energize exist.
    await manager.async_set_zone_scenes(ZONE_ID, ["relax", "energize"])

    await _setup_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_uid",
                "Morning Sunrise",
                {"zones": [SELECT_ENTITY_ID], "after_wake": "keep"},
            ),
        ],
    )

    # Trigger reload -> inspects automations & creates Repair issue without dashboard links.
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()

    issues = _routine_issues(hass)
    expected_issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.morning_sunrise"
    assert list(issues) == [expected_issue_id]
    issue = issues[expected_issue_id]
    assert issue.is_fixable is False
    assert issue.is_persistent is False
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.translation_key == "routine_missing_scenes"
    assert issue.translation_placeholders == {
        "automation": "Morning Sunrise",
        "details": "Zone group (Nightlight, Rest)",
    }

    # Adding `nightlight` updates the Repair issue placeholders.
    await manager.async_set_zone_scenes(ZONE_ID, ["nightlight", "relax", "energize"])
    await hass.async_block_till_done()
    assert _routine_issues(hass)[expected_issue_id].translation_placeholders == {
        "automation": "Morning Sunrise",
        "details": "Zone group (Rest)",
    }

    # Adding `rest` auto-clears the Repair issue completely.
    await manager.async_set_zone_scenes(ZONE_ID, ["nightlight", "rest", "relax", "energize"])
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}

    # Removing `nightlight` recreates the Repair issue; unload clears only routine issues.
    await manager.async_set_zone_scenes(ZONE_ID, ["rest", "relax", "energize"])
    await hass.async_block_till_done()
    assert expected_issue_id in _routine_issues(hass)

    ir.async_create_issue(
        hass,
        DOMAIN,
        "unrelated_issue",
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="routine_missing_scenes",
        translation_placeholders={"automation": "Other", "details": "Other"},
    )
    assert await hass.config_entries.async_unload(loaded.entry_id)
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}
    assert ir.async_get(hass).async_get_issue(DOMAIN, "unrelated_issue") is not None


async def test_dashboard_ws_subscribe_warnings_and_registry_push(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """WS subscribe includes `warnings` only when present and pushes live updates."""
    manager = loaded.runtime_data
    await manager.async_set_zone_scenes(ZONE_ID, ["relax", "energize"])

    await _setup_automations(
        hass,
        [
            (
                "wake_up.yaml",
                f"{DOMAIN}/wake_up.yaml",
                "wake_uid",
                "Morning Sunrise",
                {"zones": [SELECT_ENTITY_ID], "after_wake": "keep"},
            ),
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "sunset_uid",
                "Evening Sunset",
                {"zones": [SELECT_ENTITY_ID], "scene": "relax"},
            ),
        ],
    )
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()

    expected_issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.morning_sunrise"
    sub = _call_ws(hass, dashboard.websocket_subscribe)
    try:
        assert len(_events(sub)) == 1
        manager.set_dashboard_automations(
            [
                {"entity_id": "automation.morning_sunrise", "controls": []},
                {"entity_id": "automation.evening_sunset", "controls": []},
            ]
        )
        assert len(_events(sub)) == 2
        auto_rows = _events(sub)[-1]["automations"]
        assert auto_rows[0]["entity_id"] == "automation.morning_sunrise"
        assert [w["scene_key"] for w in auto_rows[0]["warnings"]] == ["nightlight", "rest"]
        assert auto_rows[1]["entity_id"] == "automation.evening_sunset"
        assert "warnings" not in auto_rows[1]

        # Fixing missing scenes clears `warnings` in the very first live WS push.
        events_before = len(_events(sub))
        await manager.async_set_zone_scenes(ZONE_ID, ["nightlight", "rest", "relax", "energize"])
        await hass.async_block_till_done()
        assert len(_events(sub)) > events_before
        assert "warnings" not in _events(sub)[events_before]["automations"][0]
        assert "warnings" not in _events(sub)[-1]["automations"][0]

        # Dropping `nightlight` restores `warnings` in the very first live WS push.
        events_before = len(_events(sub))
        await manager.async_set_zone_scenes(ZONE_ID, ["rest", "relax", "energize"])
        await hass.async_block_till_done()
        assert len(_events(sub)) > events_before
        assert [
            w["scene_key"] for w in _events(sub)[events_before]["automations"][0]["warnings"]
        ] == ["nightlight"]
        assert [w["scene_key"] for w in _events(sub)[-1]["automations"][0]["warnings"]] == [
            "nightlight"
        ]

        # Renaming the select entity clears warnings with a single WS push; renaming back restores.
        events_before = len(_events(sub))
        entity_registry.async_update_entity(SELECT_ENTITY_ID, new_entity_id="select.renamed_zone")
        await hass.async_block_till_done()
        assert _routine_issues(hass) == {}
        assert len(_events(sub)) == events_before + 1
        assert "warnings" not in _events(sub)[-1]["automations"][0]

        events_before = len(_events(sub))
        entity_registry.async_update_entity("select.renamed_zone", new_entity_id=SELECT_ENTITY_ID)
        await hass.async_block_till_done()
        assert expected_issue_id in _routine_issues(hass)
        assert len(_events(sub)) == events_before + 1
        assert [w["scene_key"] for w in _events(sub)[-1]["automations"][0]["warnings"]] == [
            "nightlight"
        ]
    finally:
        sub.subscriptions[1]()


async def test_startup_deferral_and_remove_entry_clears_issues(
    hass: HomeAssistant,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """Running reload inspects immediately; starting HA defers until EVENT_HOMEASSISTANT_STARTED."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "clusters": [],
                    "standard_scenes": ["relax"],
                    "smart_scenes": [],
                }
            ]
        },
    )
    entry.add_to_hass(hass)

    await _setup_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bed_startup",
                "Bedtime Startup",
                {"nightlight_zones": [SELECT_ENTITY_ID]},
            )
        ],
    )

    # First setup creates the select entity in entity_registry; unload to keep it pre-registered.
    expected_issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.bedtime_startup"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert expected_issue_id in _routine_issues(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}

    # Reload while CoreState.running refreshes warnings & Repair issues immediately without events.
    assert hass.state is CoreState.running
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data._unsub_ha_started is None
    assert expected_issue_id in _routine_issues(hass)
    assert [
        w["scene_key"] for w in entry.runtime_data.automation_warnings("automation.bedtime_startup")
    ] == ["nightlight"]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}

    # Simulate HA still starting up with pre-registered entities (no create event fires).
    original_state = hass.state
    hass.set_state(CoreState.not_running)
    try:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.runtime_data._unsub_ha_started is not None
        assert _routine_issues(hass) == {}
        assert entry.runtime_data.automation_warnings("automation.bedtime_startup") == []

        hass.set_state(CoreState.running)
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()
        assert entry.runtime_data._unsub_ha_started is None
        assert expected_issue_id in _routine_issues(hass)
        assert [
            w["scene_key"]
            for w in entry.runtime_data.automation_warnings("automation.bedtime_startup")
        ] == ["nightlight"]
    finally:
        hass.set_state(original_state)

    # Remove entry clears issues cleanly.
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}


async def test_entity_registry_refresh_updates_repairs_without_dashboard_links(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Entity registry changes update Repair issues even with no dashboard automations linked."""
    manager = loaded.runtime_data
    assert manager.dashboard_automations == ()
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])

    await _setup_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bed_unlinked",
                "Unlinked Bedtime",
                {"nightlight_zones": [SELECT_ENTITY_ID]},
            )
        ],
    )
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()
    issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.unlinked_bedtime"
    assert issue_id in _routine_issues(hass)

    # Renaming the select entity away clears the Repair issue even with 0 dashboard links.
    entity_registry.async_update_entity(SELECT_ENTITY_ID, new_entity_id="select.moved_away")
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}

    # Renaming it back restores the Repair issue.
    entity_registry.async_update_entity("select.moved_away", new_entity_id=SELECT_ENTITY_ID)
    await hass.async_block_till_done()
    assert issue_id in _routine_issues(hass)


async def test_single_string_zone_unknown_scene_fallback_and_library_mutations(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Single-string zones, unknown scene name fallback, and library edits refresh warnings."""
    manager = loaded.runtime_data
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])

    await _setup_automations(
        hass,
        [
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "ev_custom_key",
                "Custom Key Sunset",
                {"zones": SELECT_ENTITY_ID, "scene": "my_missing_scene"},
            ),
            (
                "coming_home.yaml",
                f"{DOMAIN}/coming_home.yaml",
                "coming_reset",
                "Coming Reset",
                {"zones": [SELECT_ENTITY_ID], "scene": "nightlight"},
            ),
        ],
    )
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()

    assert manager.automation_warnings("automation.custom_key_sunset") == [
        {
            "zone_id": ZONE_ID,
            "zone_name": "Zone group",
            "scene_key": "my_missing_scene",
            "scene_name": "My missing scene",
        }
    ]
    assert [w["scene_key"] for w in manager.automation_warnings("automation.coming_reset")] == [
        "nightlight"
    ]

    # Resetting zone scenes restores built-in standard scenes (`nightlight`), clearing coming_reset.
    await manager.async_reset_zone_scenes(ZONE_ID)
    await hass.async_block_till_done()
    assert manager.automation_warnings("automation.coming_reset") == []
    assert f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.coming_reset" not in _routine_issues(hass)
    assert f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.custom_key_sunset" in _routine_issues(hass)


async def test_stop_tracking_cancels_reload_listener_and_closed_guard(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """async_stop_tracking unsubscribes reload listener and _closed skips refreshes."""
    manager = loaded.runtime_data
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])

    await _setup_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bed_stop_reload",
                "Bedtime Stop Reload",
                {"nightlight_zones": [SELECT_ENTITY_ID]},
            )
        ],
    )
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()
    assert f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.bedtime_stop_reload" in _routine_issues(hass)

    manager.async_stop_tracking()
    clear_routine_repair_issues(hass)
    assert manager._unsub_automation_reloaded is None

    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}

    await manager.async_shutdown()
    assert manager.refresh_routine_warnings() is False
    assert _routine_issues(hass) == {}


async def test_stop_tracking_cancels_ha_started_listener(
    hass: HomeAssistant,
    zha: None,
    group_device: dr.DeviceEntry,
) -> None:
    """async_stop_tracking cancels a pending EVENT_HOMEASSISTANT_STARTED listener."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "clusters": [],
                    "standard_scenes": ["relax"],
                    "smart_scenes": [],
                }
            ]
        },
    )
    entry.add_to_hass(hass)

    await _setup_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bed_stop_started",
                "Bedtime Stop Started",
                {"nightlight_zones": [SELECT_ENTITY_ID]},
            )
        ],
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert _routine_issues(hass) == {}

    original_state = hass.state
    hass.set_state(CoreState.not_running)
    try:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.runtime_data._unsub_ha_started is not None
        assert _routine_issues(hass) == {}

        entry.runtime_data.async_stop_tracking()
        assert entry.runtime_data._unsub_ha_started is None

        hass.set_state(CoreState.running)
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()
        assert _routine_issues(hass) == {}
    finally:
        hass.set_state(original_state)


async def test_automation_registry_rename_disable_and_remove(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Registry rename, disable, and remove update Repair issues and WS warnings synchronously."""
    manager = loaded.runtime_data
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])

    await _setup_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bed_reg",
                "Go to Sleep",
                {"nightlight_zones": [SELECT_ENTITY_ID]},
            ),
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "ev_del",
                "Sunset Delete",
                {"zones": [SELECT_ENTITY_ID]},
            ),
        ],
    )
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()

    sub = _call_ws(hass, dashboard.websocket_subscribe)
    try:
        manager.set_dashboard_automations(
            [
                {"entity_id": "automation.go_to_sleep", "controls": []},
                {"entity_id": "automation.sunset_delete", "controls": []},
            ]
        )
        assert [w["scene_key"] for w in _events(sub)[-1]["automations"][0]["warnings"]] == [
            "nightlight"
        ]

        # Rename moves the Repair issue and updates the WS row in a single push.
        events_before = len(_events(sub))
        entity_registry.async_update_entity(
            "automation.go_to_sleep", new_entity_id="automation.bedtime_renamed"
        )
        await hass.async_block_till_done()

        issues = _routine_issues(hass)
        assert f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.go_to_sleep" not in issues
        renamed_issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.bedtime_renamed"
        assert renamed_issue_id in issues
        assert issues[renamed_issue_id].translation_placeholders["automation"] == "Go to Sleep"
        assert len(_events(sub)) == events_before + 1
        renamed_row = _events(sub)[-1]["automations"][0]
        assert renamed_row["entity_id"] == "automation.bedtime_renamed"
        assert [w["scene_key"] for w in renamed_row["warnings"]] == ["nightlight"]

        # Disable clears the Repair issue and drops `warnings` from the live WS push.
        events_before = len(_events(sub))
        entity_registry.async_update_entity(
            "automation.bedtime_renamed", disabled_by=er.RegistryEntryDisabler.USER
        )
        await hass.async_block_till_done()
        assert renamed_issue_id not in _routine_issues(hass)
        assert len(_events(sub)) == events_before + 1
        assert "warnings" not in _events(sub)[-1]["automations"][0]

        # Remove deletes the Repair issue and drops the row from linked WS automations.
        events_before = len(_events(sub))
        entity_registry.async_remove("automation.sunset_delete")
        await hass.async_block_till_done()
        assert _routine_issues(hass) == {}
        assert len(_events(sub)) == events_before + 1
        assert [row["entity_id"] for row in _events(sub)[-1]["automations"]] == [
            "automation.bedtime_renamed"
        ]
    finally:
        sub.subscriptions[1]()


async def test_disabled_scene_entity_warns_and_reenable_clears(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Disabling a required zone scene entity triggers warnings and re-enabling clears them."""
    manager = loaded.runtime_data
    await manager.async_set_zone_scenes(ZONE_ID, ["nightlight", "relax"])

    await _setup_automations(
        hass,
        [
            (
                "bedtime.yaml",
                f"{DOMAIN}/bedtime.yaml",
                "bed_dis_scene",
                "Bedtime Scene Check",
                {"nightlight_zones": [SELECT_ENTITY_ID]},
            )
        ],
    )
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()

    issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.bedtime_scene_check"
    sub = _call_ws(hass, dashboard.websocket_subscribe)
    try:
        manager.set_dashboard_automations(
            [{"entity_id": "automation.bedtime_scene_check", "controls": []}]
        )
        assert _routine_issues(hass) == {}
        assert "warnings" not in _events(sub)[-1]["automations"][0]

        events_before = len(_events(sub))
        entity_registry.async_update_entity(
            "scene.zone_group_nightlight", disabled_by=er.RegistryEntryDisabler.USER
        )
        await hass.async_block_till_done()
        assert issue_id in _routine_issues(hass)
        assert len(_events(sub)) == events_before + 1
        assert [w["scene_key"] for w in _events(sub)[-1]["automations"][0]["warnings"]] == [
            "nightlight"
        ]

        events_before = len(_events(sub))
        entity_registry.async_update_entity("scene.zone_group_nightlight", disabled_by=None)
        await hass.async_block_till_done()
        assert _routine_issues(hass) == {}
        assert len(_events(sub)) == events_before + 1
        assert "warnings" not in _events(sub)[-1]["automations"][0]
    finally:
        sub.subscriptions[1]()


async def test_translated_scene_label_unlinked_filter_and_reload_push(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
) -> None:
    """Warnings use scene_label and only push WS updates when a linked automation changes."""
    manager = loaded.runtime_data
    await manager.async_set_zone_scenes(ZONE_ID, ["relax"])

    await _setup_automations(
        hass,
        [
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "ev_linked_ok",
                "Linked OK",
                {"zones": [SELECT_ENTITY_ID], "scene": "relax"},
            ),
            (
                "evening_lights.yaml",
                f"{DOMAIN}/evening_lights.yaml",
                "ev_unlinked_nc",
                "Unlinked Natures",
                {"zones": [SELECT_ENTITY_ID], "scene": "natures_colours"},
            ),
        ],
    )
    hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
    await hass.async_block_till_done()

    assert manager.automation_warnings("automation.unlinked_natures") == [
        {
            "zone_id": ZONE_ID,
            "zone_name": "Zone group",
            "scene_key": "natures_colours",
            "scene_name": "Nature's colours",
        }
    ]

    issue_id = f"{ROUTINE_WARNING_ISSUE_PREFIX}automation.unlinked_natures"
    sub = _call_ws(hass, dashboard.websocket_subscribe)
    try:
        # Link only the healthy automation: unlinked reload warning change must NOT push WS.
        manager.set_dashboard_automations([{"entity_id": "automation.linked_ok", "controls": []}])
        clear_routine_repair_issues(hass)
        manager._automation_warnings.clear()
        events_before = len(_events(sub))

        hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
        await hass.async_block_till_done()
        assert issue_id in _routine_issues(hass)
        assert len(_events(sub)) == events_before

        # Link the warned automation too: reload warning change MUST emit 1 live WS push.
        manager.set_dashboard_automations(
            [
                {"entity_id": "automation.linked_ok", "controls": []},
                {"entity_id": "automation.unlinked_natures", "controls": []},
            ]
        )
        manager._automation_warnings.clear()
        events_before = len(_events(sub))

        hass.bus.async_fire(EVENT_AUTOMATION_RELOADED)
        await hass.async_block_till_done()
        assert len(_events(sub)) == events_before + 1
        assert _events(sub)[-1]["automations"][1]["warnings"] == [
            {
                "zone_id": ZONE_ID,
                "zone_name": "Zone group",
                "scene_key": "natures_colours",
                "scene_name": "Nature's colours",
            }
        ]
    finally:
        sub.subscriptions[1]()
