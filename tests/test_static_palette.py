"""Static palette recall and the per-zone dynamic playback switch."""

import asyncio
from unittest.mock import AsyncMock, patch

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_XY_COLOR,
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
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.zha_scenes.const import (
    ATTR_DYNAMIC,
    CONF_ZONES,
    DOMAIN,
    SIGNAL_ZONE_ACTIVATED,
)
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.manager import Activation
from custom_components.zha_scenes.models import CapturedScene, LampState, SceneKind
from custom_components.zha_scenes.protocol import (
    CLUSTER_SCENES,
    CMD_RECALL_SCENE,
    dynamic_palette_payload,
    hue_recall_payload,
    level_from_percent,
    recall_scene_payload,
)

from .common import BLUE, GREEN, RED, FakeTransport, lamp, palette
from .conftest import GROUP, INTEGRATION, ZONE_ID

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

    # dynamic flag on a standard scene is ignored cleanly
    _clear_frames(transport)
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: SCENE_RELAX, ATTR_DYNAMIC: False},
        blocking=True,
    )
    assert manager.zone_record(ZONE_ID).active_kind is SceneKind.STANDARD
    assert manager.zone_record(ZONE_ID).dynamic is None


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


async def test_toggle_preserves_per_stop_brightness_when_undimmed(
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


async def test_toggle_adopts_uniform_dimmed_brightness(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    # user dimmed both lamps uniformly via light.turn_on
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    _clear_frames(transport)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [
        (GROUP, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5, brightness=80))
    ]
    assert manager.zone_record(ZONE_ID).brightness == 80

    # dimming further after an explicit brightness also carries forward on toggle OFF
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 45})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 46})
    _clear_frames(transport)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(0, 0x80, brightness=45))]
    assert manager.zone_record(ZONE_ID).brightness == 45
    assert manager.zone_record(ZONE_ID).dynamic is False


async def test_toggle_uniform_dim_survives_reload_without_expected_levels(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    assert not hasattr(loaded.runtime_data, "_expected_levels")

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)

    # reload the config entry to simulate a restart with no in-memory expected levels cache
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    manager = loaded.runtime_data
    manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
    assert not hasattr(manager, "_expected_levels")

    # undimmed per-stop levels still preserve brightness=None after reload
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

    # uniform dim after reload is still detected against recomputed palette targets
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    manager = loaded.runtime_data
    manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 80})
    _clear_frames(transport)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(0, 0x80, brightness=80))]
    assert manager.zone_record(ZONE_ID).brightness == 80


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


async def test_toggle_stores_preference_only_for_non_palette_or_cleared_zones(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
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

    # saved scene active
    manager.zones[ZONE_ID].captured_scenes.append(
        CapturedScene("captured:1", "Evening", 0x20, {lamp(1).ieee: LampState(on=True, level=150)})
    )
    await manager.async_activate(ZONE_ID, "captured:1")
    _clear_frames(transport)
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert _no_frames(transport)
    assert hass.states.get(SWITCH).state == STATE_OFF

    # cleared after a palette was active sends nothing
    await manager.async_activate(ZONE_ID, "custom:a")
    manager.async_clear_zone(ZONE_ID)
    _clear_frames(transport)
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert _no_frames(transport)
    assert hass.states.get(SWITCH).state == STATE_ON


async def test_toggle_rolls_back_on_zone_lamps_error(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    assert hass.states.get(SWITCH).state == STATE_ON

    with (
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=HomeAssistantError("group missing"),
        ),
        pytest.raises(HomeAssistantError, match="group missing"),
    ):
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
        )

    assert manager.zone_record(ZONE_ID).dynamic_preference is True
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


async def test_deleting_zone_removes_dynamic_switch(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    registry = er.async_get(hass)
    assert registry.async_get(SWITCH) is not None

    hass.config_entries.async_update_entry(loaded, options={CONF_ZONES: []})
    assert await hass.config_entries.async_reload(loaded.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(SWITCH) is None


async def test_unknown_palette_key_fails_before_before_dispatch(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    manager = loaded.runtime_data
    called: list[Activation] = []

    async def spy_before(activation: Activation) -> None:
        called.append(activation)

    manager._before_dispatch = spy_before  # type: ignore[method-assign]
    with pytest.raises(KeyError):
        await manager.async_activate(ZONE_ID, "custom:nonexistent")
    assert called == []


async def test_partial_on_toggle_unicasts_only_to_on_dynamic_lamp(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    # lamp 1 (dynamic) OFF, lamp 2 (dynamic) ON at its GREEN per-stop level,
    # non-dynamic lamps 3 and 4 OFF
    hass.states.async_set(lamp(1).entity_id, STATE_OFF)
    hass.states.async_set(
        lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: level_from_percent(GREEN.brightness)}
    )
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

    # toggle OFF while dimmed: unicast hue_recall only to lamp 2
    _clear_frames(transport)
    transport.assumed.clear()
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert transport.commands == []
    assert transport.unicasts == [(lamp(2).ieee, hue_recall_payload(0, 0x80, brightness=90))]
    assert transport.assumed == {lamp(2).ieee: 90}
    assert calls == []

    # if the on dynamic lamp fails to store on toggle, fall back via light.turn_on ONLY for it
    manager.async_rewrite_zone(ZONE_ID)
    transport.answers[lamp(2).ieee] = [None]
    _clear_frames(transport)
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert [call.data[ATTR_ENTITY_ID] for call in calls] == [lamp(2).entity_id]
    assert calls[0].data[ATTR_XY_COLOR] == GREEN.xy
    assert calls[0].data[ATTR_BRIGHTNESS] == 90


async def test_redundant_toggle_is_idempotent(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
    signals: list[tuple[str, Context | None]] = []
    loaded.async_on_unload(
        async_dispatcher_connect(
            hass,
            SIGNAL_ZONE_ACTIVATED.format(ZONE_ID),
            lambda key, ctx: signals.append((key, ctx)),
        )
    )

    # default preference is True with no active scene: turn_on is a no-op
    with patch.object(manager, "_schedule_save") as schedule_save:
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
        )
        assert _no_frames(transport)
        assert signals == []
        schedule_save.assert_not_called()

    # activate palette dynamically and mark lamps ON
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 203})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 178})
    _clear_frames(transport)
    signals.clear()

    # redundant turn_on sends 0 frames, emits 0 signals and does not save
    with patch.object(manager, "_schedule_save") as schedule_save:
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
        )
        assert _no_frames(transport)
        assert signals == []
        schedule_save.assert_not_called()

    # toggle OFF once, then redundant turn_off sends 0 frames and emits 0 signals
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert signals == []
    _clear_frames(transport)
    with patch.object(manager, "_schedule_save") as schedule_save:
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
        )
        assert _no_frames(transport)
        assert signals == []
        schedule_save.assert_not_called()


async def test_toggle_undoes_one_shot_override_without_emitting_activated(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data
    signals: list[tuple[str, Context | None]] = []
    loaded.async_on_unload(
        async_dispatcher_connect(
            hass,
            SIGNAL_ZONE_ACTIVATED.format(ZONE_ID),
            lambda key, ctx: signals.append((key, ctx)),
        )
    )

    # switch is ON, start one-shot static override
    await hass.services.async_call(
        DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: False}, blocking=True
    )
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert manager.zone_record(ZONE_ID).dynamic_preference is True
    assert len(signals) == 1
    activated_before = hass.states.get(SCENE_A).state

    hass.states.async_set(
        lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: level_from_percent(RED.brightness)}
    )
    hass.states.async_set(
        lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: level_from_percent(GREEN.brightness)}
    )
    _clear_frames(transport)
    signals.clear()

    # switch.turn_on still re-applies dynamically even though dynamic_preference is already True,
    # and does not emit SIGNAL_ZONE_ACTIVATED or bump scene.* timestamp
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5))]
    assert manager.zone_record(ZONE_ID).dynamic is True
    assert signals == []
    assert hass.states.get(SCENE_A).state == activated_before


async def test_toggle_clamps_zero_brightness_to_one(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 0})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 0})
    _clear_frames(transport)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(0, 0x80, brightness=1))]
    assert manager.zone_record(ZONE_ID).brightness == 1

    _clear_frames(transport)
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: SWITCH}, blocking=True
    )
    assert transport.groupcasts == [
        (GROUP, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5, brightness=1))
    ]
    assert manager.zone_record(ZONE_ID).brightness == 1


@pytest.mark.parametrize(
    "error", [RuntimeError("boom"), ValueError("bad"), asyncio.CancelledError()]
)
async def test_toggle_leaves_state_unchanged_on_non_ha_exception(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    error: BaseException,
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 203})
    hass.states.async_set(lamp(2).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 178})

    manager._before_dispatch = AsyncMock(side_effect=error)  # type: ignore[method-assign]
    with pytest.raises(type(error)):
        await manager.async_toggle_dynamic(ZONE_ID, enabled=False)

    record = manager.zone_record(ZONE_ID)
    assert record.dynamic_preference is True
    assert record.dynamic is True
    assert record.active_key == "custom:a"
    assert hass.states.get(SWITCH).state == STATE_ON


async def test_single_light_zone_toggle_through_manager(
    hass: HomeAssistant,
    zha: None,
    transport: FakeTransport,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    async_mock_service(hass, "light", "turn_on")
    ieee = lamp(1).ieee
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=zha_entry.entry_id, identifiers={("zha", ieee)}, name="Lamp 01"
    )
    lamp_light = entity_registry.async_get_or_create(
        "light",
        "zha",
        f"{ieee}-11",
        suggested_object_id="lamp_01",
        config_entry=zha_entry,
        device_id=device.id,
    )
    single_entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": None,
                    "entity_id": lamp_light.id,
                    "ieee": ieee,
                    "clusters": [],
                    "palettes": ["custom:a"],
                }
            ]
        },
    )
    single_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(single_entry.entry_id)
    manager = single_entry.runtime_data
    manager.async_update_palettes([palette("custom:a")])
    await hass.async_block_till_done()

    single_scene = "scene.lamp_01_custom_a"
    single_switch = "switch.lamp_01_dynamic_playback"
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: single_scene}, blocking=True
    )
    activated_before = hass.states.get(single_scene).state
    hass.states.async_set(
        lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: level_from_percent(RED.brightness)}
    )
    _clear_frames(transport)

    # toggle OFF undimmed -> unicast Recall Scene, no groupcast, no timestamp bump
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: single_switch}, blocking=True
    )
    assert transport.commands == [
        (ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    assert transport.groupcasts == []
    assert transport.group_commands == []
    assert manager.zone_record(ieee).dynamic is False
    assert hass.states.get(single_scene).state == activated_before

    # dim single lamp and toggle ON -> unicast dynamic start at dimmed brightness
    hass.states.async_set(lamp(1).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 90})
    _clear_frames(transport)
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: single_switch}, blocking=True
    )
    assert transport.unicasts == [
        (ieee, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5, brightness=90))
    ]
    assert transport.groupcasts == []
    assert manager.zone_record(ieee).dynamic is True
    assert manager.zone_record(ieee).brightness == 90


async def test_static_mode_sets_non_dynamic_and_failed_lamps_via_light_turn_on(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    transport.answers[lamp(2).ieee] = [None]

    await hass.services.async_call(
        DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: False}, blocking=True
    )

    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]
    by_entity = {call.data[ATTR_ENTITY_ID]: call.data for call in calls}
    assert set(by_entity) == {lamp(2).entity_id, lamp(3).entity_id, lamp(4).entity_id}
    assert by_entity[lamp(2).entity_id][ATTR_XY_COLOR] == GREEN.xy
    assert by_entity[lamp(2).entity_id][ATTR_BRIGHTNESS] == level_from_percent(GREEN.brightness)
    assert by_entity[lamp(3).entity_id][ATTR_COLOR_TEMP_KELVIN] == 2500
    assert by_entity[lamp(3).entity_id][ATTR_BRIGHTNESS] == level_from_percent(50)
    assert by_entity[lamp(4).entity_id][ATTR_XY_COLOR] == BLUE.xy
    assert by_entity[lamp(4).entity_id][ATTR_BRIGHTNESS] == level_from_percent(BLUE.brightness)


async def test_activate_service_dynamic_schema_validation(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    manager = loaded.runtime_data

    # valid string coercion ("false" -> False, "true" -> True) and native bools
    await hass.services.async_call(
        DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: "false"}, blocking=True
    )
    assert manager.zone_record(ZONE_ID).dynamic is False
    assert transport.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
    ]

    _clear_frames(transport)
    await hass.services.async_call(
        DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: "true"}, blocking=True
    )
    assert manager.zone_record(ZONE_ID).dynamic is True
    assert transport.groupcasts == [(GROUP, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5))]

    # invalid values rejected by probatio schema
    for invalid in ("not_a_bool", "maybe", None):
        with pytest.raises(probatio.Invalid):
            await hass.services.async_call(
                DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, ATTR_DYNAMIC: invalid}, blocking=True
            )
