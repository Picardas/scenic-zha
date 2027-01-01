"""Setup, scene-loss signals, storage cleanup and entity removal."""

from collections.abc import Generator
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha import dashboard, routines, zha_compat
from custom_components.scenic_zha.const import CONF_ZONES, DOMAIN, ISSUE_ZHA_TRANSITION
from custom_components.scenic_zha.zigbee import async_listen_scene_losses

from .common import GROUP, INTEGRATION, SELECT, lamp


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


async def test_setup_retries_without_zha(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    hass.config.components.add("zha")
    with patch(f"{INTEGRATION}.async_zha_ready", return_value=False):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_scene_loss_signals(hass: HomeAssistant) -> None:
    lamps: list[str] = []
    groups: list[int] = []
    unsub = async_listen_scene_losses(hass, lamps.append, groups.append)
    for message_type in ("device_joined", "device_removed", "device_fully_initialized"):
        async_dispatcher_send(
            hass,
            "zha_gateway_message",
            {"type": message_type, "device_info": {"ieee": lamp(1).ieee}},
        )
    for message_type in ("group_member_removed", "group_member_added"):
        async_dispatcher_send(
            hass,
            "zha_gateway_message",
            {"type": message_type, "group_info": {"group_id": GROUP, "members": []}},
        )
    unsub()
    assert lamps == [lamp(1).ieee, lamp(1).ieee]
    # a lamp leaving a group drops the scenes stored under it
    assert groups == [GROUP]


async def test_deleted_zone_and_entry_removal_clean_up(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_storage: dict,
    issue_registry: ir.IssueRegistry,
) -> None:
    registry = er.async_get(hass)
    assert registry.async_get(SELECT) is not None
    zha_compat._mark_transition_degraded()
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ZHA_TRANSITION) is not None

    hass.config_entries.async_update_entry(loaded, options={CONF_ZONES: []})
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(SELECT) is None
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ZHA_TRANSITION) is not None

    await loaded.runtime_data.async_save()
    assert DOMAIN in hass_storage
    assert await hass.config_entries.async_remove(loaded.entry_id)
    await hass.async_block_till_done()
    assert DOMAIN not in hass_storage
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ZHA_TRANSITION) is None
