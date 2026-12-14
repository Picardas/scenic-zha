"""Static palette recall and the per-zone dynamic playback switch."""

from unittest.mock import AsyncMock

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
)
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

from custom_components.zha_scenes.const import (
    ATTR_DYNAMIC,
    DOMAIN,
)
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.protocol import (
    CLUSTER_SCENES,
    CMD_RECALL_SCENE,
    dynamic_palette_payload,
    hue_recall_payload,
    level_from_percent,
    recall_scene_payload,
)

from .common import BLUE, GREEN, RED, FakeTransport, lamp
from .conftest import GROUP, ZONE_ID

SCENE_A = "scene.zone_group_custom_a"
SCENE_RELAX = "scene.zone_group_relax"
SELECT = "select.zone_group_scene"
SWITCH = "switch.zone_group_dynamic_playback"
COLORS = [RED.xy, GREEN.xy, BLUE.xy]


def _no_frames(transport: FakeTransport) -> bool:
    """Return whether nothing was sent to the lamps."""
    return not (
        transport.requests
        or transport.signify_requests
        or transport.groupcasts
        or transport.unicasts
        or transport.commands
        or transport.group_commands
    )


def _clear_frames(transport: FakeTransport) -> None:
    """Clear recorded frames on the fake transport."""
    transport.requests.clear()
    transport.signify_requests.clear()
    transport.groupcasts.clear()
    transport.unicasts.clear()
    transport.commands.clear()
    transport.group_commands.clear()


async def test_one_shot_activate_dynamic_does_not_change_preference(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    # switch starts ON by default
    assert hass.states.get(SWITCH).state == STATE_ON
    assert manager.zone_record(ZONE_ID).dynamic_preference is True

    # one-shot static recall keeps dynamic_preference True while recording dynamic=False
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: False},
        blocking=True,
    )
    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    assert transport.groupcasts == []
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert manager.zone_record(ZONE_ID).dynamic_preference is True
    assert hass.states.get(SWITCH).state == STATE_ON

    # flip preference OFF with lamps off, then one-shot dynamic=True leaves preference OFF
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert hass.states.get(SWITCH).state == STATE_OFF
    _clear_frames(transport)

    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: True},
        blocking=True,
    )
    assert transport.groupcasts == [(GROUP, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5))]
    assert manager.zone_record(ZONE_ID).dynamic is True
    assert manager.zone_record(ZONE_ID).dynamic_preference is False
    assert hass.states.get(SWITCH).state == STATE_OFF


async def test_switch_off_recalls_palettes_statically(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert hass.states.get(SWITCH).state == STATE_OFF

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    assert transport.groupcasts == []
    assert manager.zone_record(ZONE_ID).dynamic is False

    # explicit brightness uses Signify recall without starting animation
    _clear_frames(transport)
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: SCENE_A, ATTR_BRIGHTNESS: 120},
        blocking=True,
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(0, 0x80, brightness=120))]
    assert transport.group_commands == []
    assert manager.zone_record(ZONE_ID).dynamic is False


async def test_toggle_keeps_per_stop_levels_and_adopts_a_uniform_dim(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    # palette() gives lamp 1 RED (80%) and lamp 2 GREEN (70%)
    hass.states.async_set(
        lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: level_from_percent(RED.brightness)}
    )
    hass.states.async_set(
        lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: level_from_percent(GREEN.brightness)}
    )
    _clear_frames(transport)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5))]
    assert manager.zone_record(ZONE_ID).brightness is None
    assert manager.zone_record(ZONE_ID).dynamic is True

    # the user dimmed both lamps alike: the toggle keeps that brightness
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    _clear_frames(transport)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(0, 0x80, brightness=80))]
    assert manager.zone_record(ZONE_ID).brightness == 80
    assert manager.zone_record(ZONE_ID).dynamic is False


async def test_toggle_does_not_wake_off_lamps(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    hass.states.async_set(lamp(1).entity_id, STATE_OFF)
    hass.states.async_set(lamp(2).entity_id, STATE_OFF)
    _clear_frames(transport)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert _no_frames(transport)
    assert manager.zone_record(ZONE_ID).dynamic_preference is False
    assert hass.states.get(SWITCH).state == STATE_OFF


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
    _clear_frames(transport)
    transport.assumed.clear()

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
    _clear_frames(transport)
    transport.assumed.clear()
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.commands == []
    assert transport.unicasts == [
        (lamp(2).ieee, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5, brightness=90))
    ]
    assert transport.assumed == {lamp(2).ieee: 90}
    assert calls == []
    assert manager.zone_record(ZONE_ID).dynamic is True
    assert manager.zone_record(ZONE_ID).brightness == 90


async def test_toggle_without_an_active_palette_stores_only_the_preference(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

    # cleared / no active scene
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert _no_frames(transport)
    assert hass.states.get(SWITCH).state == STATE_OFF

    # standard scene active
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_RELAX}, blocking=True)
    _clear_frames(transport)
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert _no_frames(transport)
    assert hass.states.get(SWITCH).state == STATE_ON


async def test_toggle_rolls_back_on_transport_error(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 178})

    transport.async_group_command = AsyncMock(side_effect=TransportError("busy"))  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
        )

    assert manager.zone_record(ZONE_ID).dynamic_preference is True
    assert hass.states.get(SWITCH).state == STATE_ON


async def test_switch_preference_persists_across_reload(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert hass.states.get(SWITCH).state == STATE_OFF

    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert loaded.state is ConfigEntryState.LOADED
    assert hass.states.get(SWITCH).state == STATE_OFF
    assert loaded.runtime_data.zone_record(ZONE_ID).dynamic_preference is False
