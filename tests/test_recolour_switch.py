"""Tests for the house-wide switch that recolours Home Assistant's light cards."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import mock_restore_cache

from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.switch import RECOLOUR_UNIQUE_ID

if TYPE_CHECKING:
    from pytest_homeassistant.common import MockConfigEntry


def _entity_id(entity_registry: er.EntityRegistry) -> str:
    entity_id = entity_registry.async_get_entity_id("switch", DOMAIN, RECOLOUR_UNIQUE_ID)
    assert entity_id is not None
    return entity_id


async def test_switch_is_an_off_config_setting_with_a_translation_key(
    hass: HomeAssistant, loaded: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    """The switch starts off, in the config category, with the key the script looks for."""
    entity_id = _entity_id(entity_registry)
    entry = entity_registry.async_get(entity_id)
    assert entry is not None
    assert entry.entity_category is EntityCategory.CONFIG
    assert entry.translation_key == "recolour_light_cards"
    assert entry.config_entry_id == loaded.entry_id
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.name == "Recolour Home Assistant light cards"


async def test_switch_turns_on_and_off_and_survives_a_reload(
    hass: HomeAssistant, loaded: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    """The switch keeps its setting across a reload and is not removed as a stale zone switch."""
    entity_id = _entity_id(entity_registry)
    await hass.services.async_call("switch", "turn_on", {"entity_id": entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == STATE_ON
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert _entity_id(entity_registry) == entity_id
    assert hass.states.get(entity_id).state == STATE_ON
    await hass.services.async_call("switch", "turn_off", {"entity_id": entity_id}, blocking=True)
    assert hass.states.get(entity_id).state == STATE_OFF


async def test_switch_restores_its_last_state_after_a_restart(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """After a restart the switch comes back as it was left."""
    entity_registry.async_get_or_create(
        "switch", DOMAIN, RECOLOUR_UNIQUE_ID, config_entry=entry, suggested_object_id="recolour"
    )
    mock_restore_cache(hass, [State("switch.recolour", STATE_ON)])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("switch.recolour").state == STATE_ON
