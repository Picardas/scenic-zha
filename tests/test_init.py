"""Setup, the zone select entity and the services."""

from collections.abc import Callable
from typing import Any
from unittest.mock import patch

from homeassistant.components.select import ATTR_OPTION, SERVICE_SELECT_OPTION
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha.const import CONF_ZONES, DOMAIN, LEGACY_DOMAIN
from custom_components.scenic_zha.manager import STORE_KEY_ZONES
from custom_components.scenic_zha.zigbee import async_listen_scene_losses

from .common import SELECT, FakeTransport, lamp, stored_data
from .conftest import GROUP, INTEGRATION, ZONE_ID

ENTITY_ID = SELECT
STANDARD_NAMES = [
    "Dimmed",
    "Relax",
    "Read",
    "Bright",
    "Nightlight",
    "Concentrate",
    "Energize",
    "Rest",
    "Cool bright",
    "Daylight bright",
]


async def test_select_lists_and_starts_palettes(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    # the standard scenes, then the palettes, then `off`
    assert state.attributes["options"] == [*STANDARD_NAMES, "custom:a", "custom:b", "off"]

    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_OPTION: "custom:b"},
        blocking=True,
    )
    assert hass.states.get(ENTITY_ID).state == "custom:b"
    assert len(transport.groupcasts) == 1


async def test_rewrite_scenes_service(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    select = {ATTR_ENTITY_ID: ENTITY_ID, ATTR_OPTION: "custom:a"}
    await hass.services.async_call("select", SERVICE_SELECT_OPTION, select, blocking=True)
    await hass.services.async_call("select", SERVICE_SELECT_OPTION, select, blocking=True)
    assert len(transport.requests) == 2

    await hass.services.async_call(
        DOMAIN, "rewrite_scenes", {ATTR_ENTITY_ID: ENTITY_ID}, blocking=True
    )
    await hass.services.async_call("select", SERVICE_SELECT_OPTION, select, blocking=True)
    assert len(transport.requests) == 4


async def test_last_palette_is_restored(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    await hass.services.async_call(
        "select",
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: ENTITY_ID, ATTR_OPTION: "custom:b"},
        blocking=True,
    )
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert loaded.state is ConfigEntryState.LOADED
    assert hass.states.get(ENTITY_ID).state == "custom:b"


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


async def test_setup_ignores_unknown_stored_zone_fields(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    group_device: dr.DeviceEntry,
    hass_storage: dict[str, Any],
) -> None:
    hass_storage[DOMAIN] = stored_data({STORE_KEY_ZONES: {ZONE_ID: {"dynamic_preference": False}}})
    entry = make_entry(smart_scenes=["natural_light"])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # unknown stored fields are ignored: the zone plays
    assert not entry.runtime_data.is_paused(ZONE_ID)


async def test_deleted_zone_removes_its_entity(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    registry = er.async_get(hass)
    assert registry.async_get(ENTITY_ID) is not None
    hass.config_entries.async_update_entry(loaded, options={CONF_ZONES: []})
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(ENTITY_ID) is None
