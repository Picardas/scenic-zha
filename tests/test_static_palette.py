"""Static palette recall and the per-zone dynamic playback switch."""

from unittest.mock import AsyncMock

from homeassistant.components.light import ATTR_BRIGHTNESS
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.scenic_zha.const import ATTR_DYNAMIC, DOMAIN
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.protocol import (
    CLUSTER_SCENES,
    CMD_RECALL_SCENE,
    dynamic_palette_payload,
    hue_recall_payload,
    level_from_percent,
    recall_scene_payload,
)

from .common import GREEN, GROUP, PALETTE_COLORS, SELECT, ZONE_ID, FakeTransport, lamp

SCENE_A = "scene.zone_group_custom_a"
SCENE_RELAX = "scene.zone_group_relax"
SWITCH = "switch.zone_group_dynamic_playback"


async def test_dynamic_playback_switch_lifecycle(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = loaded.runtime_data
    assert hass.states.get(SWITCH).state == STATE_ON

    # Pausing without an active moving scene (cleared or standard scene) does nothing.
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert not transport.sent
    assert hass.states.get(SWITCH).state == STATE_ON

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_RELAX}, blocking=True)
    transport.clear()
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert not transport.sent
    assert hass.states.get(SWITCH).state == STATE_ON

    # A one-shot static recall records dynamic=False, which turns the switch off.
    transport.clear()
    await hass.services.async_call(
        DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: False}, blocking=True
    )
    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    assert transport.groupcasts == []
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert hass.states.get(SWITCH).state == STATE_OFF

    # Starting the palette again plays it and turns the switch back on.
    transport.clear()
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    assert transport.groupcasts == [
        (GROUP, dynamic_palette_payload(0, 0x80, PALETTE_COLORS, speed=0.5))
    ]
    assert manager.zone_record(ZONE_ID).dynamic is True
    assert hass.states.get(SWITCH).state == STATE_ON

    # Transport error rolls back toggle state.
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 178})
    orig_group_command = transport.async_group_command
    transport.async_group_command = AsyncMock(side_effect=TransportError("busy"))  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
        )
    assert manager.zone_record(ZONE_ID).dynamic is True
    assert hass.states.get(SWITCH).state == STATE_ON
    transport.async_group_command = orig_group_command  # type: ignore[method-assign]

    # When both lamps were dimmed uniformly, toggling off adopts that brightness.
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    transport.clear()
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(0, 0x80, brightness=80))]
    assert manager.zone_record(ZONE_ID).brightness == 80
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert hass.states.get(SWITCH).state == STATE_OFF

    # Paused state survives reload.
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert loaded.state is ConfigEntryState.LOADED
    assert hass.states.get(SELECT).state == "custom:a"
    assert hass.states.get(SWITCH).state == STATE_OFF
    assert loaded.runtime_data.zone_record(ZONE_ID).dynamic is False


async def test_partial_on_toggle_unicasts_only_to_on_dynamic_lamp(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    # lamp 1 (dynamic) OFF, lamp 2 (dynamic) ON at its GREEN per-stop level,
    # non-dynamic lamps 3 and 4 OFF
    hass.states.async_set(
        lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: level_from_percent(GREEN.brightness)}
    )
    hass.states.async_set(lamp(1).entity_id, STATE_OFF)
    hass.states.async_set(lamp(3).entity_id, STATE_OFF)
    hass.states.async_set(lamp(4).entity_id, STATE_OFF)
    calls.clear()
    transport.clear()

    # toggle OFF: unicast static recall only to lamp 2; no rewrites, no groupcast, no turn_on
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.requests == []
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.unicasts == []
    assert transport.commands == [
        (lamp(2).ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    assert transport.assumed == {lamp(2).ieee: level_from_percent(GREEN.brightness)}
    assert calls == []
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert manager.zone_record(ZONE_ID).brightness is None

    # toggle ON while lamp 2 is dimmed: unicast dynamic start only to lamp 2, never wake lamp 1/3/4
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 90})
    transport.clear()
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.commands == []
    assert transport.unicasts == [
        (lamp(2).ieee, dynamic_palette_payload(0, 0x80, PALETTE_COLORS, speed=0.5, brightness=90))
    ]
    assert transport.assumed == {lamp(2).ieee: 90}
    assert calls == []
    assert manager.zone_record(ZONE_ID).dynamic is True
    assert manager.zone_record(ZONE_ID).brightness == 90
