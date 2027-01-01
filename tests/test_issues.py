"""Tests for Scenic-ZHA compatibility Repair issues."""

from __future__ import annotations

from collections.abc import Generator
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha import dashboard, issues, routines, zha_compat
from custom_components.scenic_zha.const import (
    ALL_COMPAT_ISSUES,
    DOMAIN,
    ISSUE_AUTOMATIONS_COMPAT,
    ISSUE_LOVELACE_COMPAT,
    ISSUE_ZHA_CLASS,
    ISSUE_ZHA_COLOR,
    ISSUE_ZHA_TRANSITION,
    SIGNAL_HEALTH_UPDATED,
)

from .common import INTEGRATION, capture_signal, lamp


@pytest.fixture(autouse=True)
def _reset_compat() -> Generator[None]:
    """Reset runtime compatibility state and caches around every test."""
    zha_compat.reset_compat_state()
    zha_compat.probe_zha_class_compat.cache_clear()
    dashboard.reset_lovelace_compat()
    routines.reset_automations_compat()
    yield
    zha_compat.reset_compat_state()
    zha_compat.probe_zha_class_compat.cache_clear()
    dashboard.reset_lovelace_compat()
    routines.reset_automations_compat()


def _assert_compat_issue(
    issue_registry: ir.IssueRegistry, issue_id: str, entry_id: str | None
) -> None:
    issue = issue_registry.async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.is_fixable is False
    assert issue.is_persistent is False
    assert issue.translation_key == issue_id
    assert issue.learn_more_url == issues.LEARN_MORE_URL
    assert issue.config_entry_id == entry_id


async def test_each_compat_seam_creates_and_clears_repair_issue(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Each compatibility seam creates a warning Repair issue and clears once healthy."""
    entry_id = entry.entry_id

    zha_compat._mark_transition_degraded()
    assert issues.sync_compat_issues(hass, entry_id) == [ISSUE_ZHA_TRANSITION]
    _assert_compat_issue(issue_registry, ISSUE_ZHA_TRANSITION, entry_id)
    zha_compat.reset_compat_state()
    assert issues.sync_compat_issues(hass, entry_id) == []
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ZHA_TRANSITION) is None

    zha_compat._mark_color_degraded()
    assert issues.sync_compat_issues(hass, entry_id) == [ISSUE_ZHA_COLOR]
    _assert_compat_issue(issue_registry, ISSUE_ZHA_COLOR, entry_id)
    zha_compat.reset_compat_state()
    assert issues.sync_compat_issues(hass, entry_id) == []
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ZHA_COLOR) is None

    with patch(
        f"{INTEGRATION}.issues.probe_zha_class_compat",
        return_value={"light_has_is_transitioning": False},
    ):
        assert issues.sync_compat_issues(hass, entry_id) == [ISSUE_ZHA_CLASS]
        _assert_compat_issue(issue_registry, ISSUE_ZHA_CLASS, entry_id)
    assert issues.sync_compat_issues(hass, entry_id) == []
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ZHA_CLASS) is None

    dashboard._warn_lovelace_changed("missing dashboards mapping")
    assert issues.sync_compat_issues(hass, entry_id) == [ISSUE_LOVELACE_COMPAT]
    _assert_compat_issue(issue_registry, ISSUE_LOVELACE_COMPAT, entry_id)
    dashboard.reset_lovelace_compat()
    assert issues.sync_compat_issues(hass, entry_id) == []
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_LOVELACE_COMPAT) is None

    routines._warn_automations_changed("missing raw_config")
    assert issues.sync_compat_issues(hass, entry_id) == [ISSUE_AUTOMATIONS_COMPAT]
    _assert_compat_issue(issue_registry, ISSUE_AUTOMATIONS_COMPAT, entry_id)
    routines.reset_automations_compat()
    assert issues.sync_compat_issues(hass, entry_id) == []
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_AUTOMATIONS_COMPAT) is None


async def test_runtime_degradation_triggers_repair_issue_without_reload(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Degrading a seam at runtime raises its Repair issue immediately without reload."""
    for issue_id in ALL_COMPAT_ISSUES:
        assert issue_registry.async_get_issue(DOMAIN, issue_id) is None

    health_signals = capture_signal(hass, SIGNAL_HEALTH_UPDATED)

    zha_compat._mark_transition_degraded()
    _assert_compat_issue(issue_registry, ISSUE_ZHA_TRANSITION, loaded.entry_id)

    zha_compat._mark_color_degraded()
    _assert_compat_issue(issue_registry, ISSUE_ZHA_COLOR, loaded.entry_id)

    dashboard._warn_lovelace_changed("missing dashboards mapping")
    _assert_compat_issue(issue_registry, ISSUE_LOVELACE_COMPAT, loaded.entry_id)

    routines._warn_automations_changed("missing raw_config")
    _assert_compat_issue(issue_registry, ISSUE_AUTOMATIONS_COMPAT, loaded.entry_id)

    assert len(health_signals) == 4


async def test_entry_remove_clears_issues_and_unload_preserves_active_issues(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Unloading detaches listeners without clearing issues; removal clears all."""
    zha_compat._mark_transition_degraded()
    _assert_compat_issue(issue_registry, ISSUE_ZHA_TRANSITION, loaded.entry_id)

    assert await hass.config_entries.async_unload(loaded.entry_id)
    await hass.async_block_till_done()

    _assert_compat_issue(issue_registry, ISSUE_ZHA_TRANSITION, loaded.entry_id)

    zha_compat._mark_color_degraded()
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ZHA_COLOR) is None

    assert await hass.config_entries.async_remove(loaded.entry_id)
    await hass.async_block_till_done()
    for issue_id in ALL_COMPAT_ISSUES:
        assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_unresponsive_lamps_create_no_repair_issues(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Unresponsive lamps do not create compatibility Repair issues."""
    loaded.runtime_data.record_dispatch_health((lamp(1).ieee,))
    await hass.async_block_till_done()
    for issue_id in ALL_COMPAT_ISSUES:
        assert issue_registry.async_get_issue(DOMAIN, issue_id) is None


async def test_startup_zha_not_ready_creates_no_repair_issues(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    issue_registry: ir.IssueRegistry,
) -> None:
    """ZHA not ready on startup does not create Repair issues."""
    hass.config.components.add("zha")
    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=False),
        patch(
            f"{INTEGRATION}.issues.probe_zha_class_compat",
            return_value={"light_has_is_transitioning": False},
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    for issue_id in ALL_COMPAT_ISSUES:
        assert issue_registry.async_get_issue(DOMAIN, issue_id) is None
