"""Setup, scene-loss signals, storage cleanup and entity removal."""

from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha.const import CONF_ZONES, DOMAIN, LEGACY_DOMAIN
from custom_components.scenic_zha.zigbee import async_listen_scene_losses

from .common import GROUP, INTEGRATION, SELECT, lamp


async def test_setup_retries_without_zha(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    hass.config.components.add("zha")
    with patch(f"{INTEGRATION}.async_zha_ready", return_value=False):
        await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_fails_when_zha_scenes_present(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    MockConfigEntry(domain=LEGACY_DOMAIN).add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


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


async def test_removing_the_entry_removes_its_storage(
    hass: HomeAssistant, loaded: MockConfigEntry, hass_storage: dict
) -> None:
    await loaded.runtime_data.async_save()
    assert DOMAIN in hass_storage
    assert await hass.config_entries.async_remove(loaded.entry_id)
    await hass.async_block_till_done()
    assert DOMAIN not in hass_storage


async def test_deleted_zone_removes_its_entity(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    registry = er.async_get(hass)
    assert registry.async_get(SELECT) is not None
    hass.config_entries.async_update_entry(loaded, options={CONF_ZONES: []})
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(SELECT) is None
