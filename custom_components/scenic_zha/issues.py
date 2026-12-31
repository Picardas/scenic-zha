"""Home Assistant Repairs issue tracking for Scenic-ZHA compatibility seams."""

from __future__ import annotations

from typing import Final

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    ALL_COMPAT_ISSUES,
    DOMAIN,
    ISSUE_AUTOMATIONS_COMPAT,
    ISSUE_LOVELACE_COMPAT,
    ISSUE_ZHA_CLASS,
    ISSUE_ZHA_COLOR,
    ISSUE_ZHA_TRANSITION,
    SIGNAL_HEALTH_UPDATED,
)
from .dashboard import add_lovelace_compat_listener, lovelace_compat_degraded
from .routines import add_automations_compat_listener, automations_compat_degraded
from .zha_compat import (
    add_compat_listener,
    color_cache_degraded,
    probe_zha_class_compat,
    transition_guard_degraded,
)

LEARN_MORE_URL: Final = "https://github.com/Picardas/scenic-zha/issues"


def degraded_compat_seams() -> list[str]:
    """Return sorted Repairs issue IDs for any currently degraded compatibility seams."""
    degraded: list[str] = []
    if transition_guard_degraded():
        degraded.append(ISSUE_ZHA_TRANSITION)
    if color_cache_degraded():
        degraded.append(ISSUE_ZHA_COLOR)
    if any(not ok for ok in probe_zha_class_compat().values()):
        degraded.append(ISSUE_ZHA_CLASS)
    if lovelace_compat_degraded():
        degraded.append(ISSUE_LOVELACE_COMPAT)
    if automations_compat_degraded():
        degraded.append(ISSUE_AUTOMATIONS_COMPAT)
    return sorted(degraded)


@callback
def sync_compat_issues(hass: HomeAssistant, entry_id: str | None = None) -> list[str]:
    """Create or clear Repairs issues for compatibility seams and broadcast health updates."""
    degraded = set(degraded_compat_seams())
    for issue_id in ALL_COMPAT_ISSUES:
        if issue_id in degraded:
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue_id,
                config_entry_id=entry_id,
                is_fixable=False,
                is_persistent=False,
                learn_more_url=LEARN_MORE_URL,
                severity=ir.IssueSeverity.WARNING,
                translation_key=issue_id,
            )
        else:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
    async_dispatcher_send(hass, SIGNAL_HEALTH_UPDATED)
    return sorted(degraded)


@callback
def async_listen_compat_issues(hass: HomeAssistant, entry_id: str) -> CALLBACK_TYPE:
    """Subscribe to compatibility degradation events and return an idempotent unsubscriber."""

    @callback
    def _on_degraded() -> None:
        sync_compat_issues(hass, entry_id)

    unsubs = [
        add_compat_listener(_on_degraded),
        add_lovelace_compat_listener(_on_degraded),
        add_automations_compat_listener(_on_degraded),
    ]

    @callback
    def _unsub() -> None:
        while unsubs:
            unsubs.pop()()

    return _unsub


@callback
def clear_all_issues(hass: HomeAssistant) -> None:
    """Delete all Scenic-ZHA compatibility Repairs issues."""
    for issue_id in ALL_COMPAT_ISSUES:
        ir.async_delete_issue(hass, DOMAIN, issue_id)
