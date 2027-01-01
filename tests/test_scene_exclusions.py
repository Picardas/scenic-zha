"""Tests for per-room, per-scene lamp exclusions across all five scene kinds."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.scenic_zha.dashboard_payloads import _saved_scene_lamps
from custom_components.scenic_zha.engine import ActivationOutcome, TransportError, assign_targets
from custom_components.scenic_zha.library import drop_zone_attr_key, partition_zone_scenes
from custom_components.scenic_zha.models import (
    CapturedScene,
    EffectScene,
    EffectSettings,
    Lamp,
    LampKind,
    LampState,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSettings,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
    ZoneStateRecord,
)
from custom_components.scenic_zha.protocol import CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT

from .common import (
    GROUP,
    INTEGRATION,
    ZONE_ID,
    FakeTransport,
    lamp,
    open_manager,
    palette,
    ws_ok,
)

EXCLUDED_LAMP = lamp(2)
INCLUDED_LAMPS = (lamp(1), lamp(3, LampKind.COLOR_TEMP), lamp(4, LampKind.COLOR))


def _sent_ieees(transport: FakeTransport) -> set[str]:
    """Return every lamp IEEE that received a unicast ZCL or Signify command."""
    return (
        {ieee for ieee, _ in transport.unicasts}
        | {ieee for ieee, _, _, _ in transport.commands}
        | {ieee for ieee, _, _, _ in transport.signify_commands}
    )


def test_zone_config_scene_excluded_lamps_serialization_and_pruning() -> None:
    """Serialize exclusions sparsely, dedupe/sanitize malformed input, and prune dead keys."""
    empty = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    assert "scene_excluded_lamps" not in empty.to_dict()
    assert empty.excluded_lamps_for("relax") == frozenset()

    zone = ZoneConfig.from_dict(
        {
            "group_id": GROUP,
            "entity_id": "light.zone_group",
            "standard_scenes": ["relax"],
            "palettes": ["custom:a"],
            "captured_scenes": [
                CapturedScene("captured:1", "Evening", 0x20, {}).to_dict(),
            ],
            "scene_excluded_lamps": {
                "relax": [lamp(1).ieee, lamp(1).ieee, "", 123],
                "custom:a": [],
                "bad": "not-a-list",
                "": [lamp(2).ieee],
                "captured:1": [lamp(2).ieee],
                "stale": [lamp(3).ieee],
            },
        }
    )
    assert zone.to_dict()["scene_excluded_lamps"] == {
        "relax": [lamp(1).ieee],
        "captured:1": [lamp(2).ieee],
        "stale": [lamp(3).ieee],
    }
    assert zone.excluded_lamps_for("relax") == frozenset({lamp(1).ieee})

    # drop_zone_attr_key pops exclusions even when attr is None (captured scene removal).
    assert drop_zone_attr_key(zone, "captured:1", None) is True
    assert "captured:1" not in zone.scene_excluded_lamps
    assert drop_zone_attr_key(zone, "missing", None) is False

    # partition_zone_scenes drops keys no longer offered or captured.
    zone.captured_scenes.append(CapturedScene("captured:keep", "Keep", 0x21, {}))
    zone.scene_excluded_lamps["captured:keep"] = [lamp(2).ieee]
    partition_zone_scenes(zone, ["relax"], {}, {}, {"custom:a": palette("custom:a")})
    assert zone.scene_excluded_lamps == {
        "relax": [lamp(1).ieee],
        "captured:keep": [lamp(2).ieee],
    }


@pytest.mark.usefixtures("zha")
async def test_standard_scene_exclusion_turns_off_excluded_and_isolates_tracking(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    lamps: list[Lamp],
) -> None:
    """Standard scene turns off excluded lamps, forwards transitions, and isolates tracking."""
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

    async with open_manager(hass, entry) as manager:
        zone = manager.zones[ZONE_ID]
        zone.scene_excluded_lamps["relax"] = [EXCLUDED_LAMP.ieee]
        await manager.async_activate(ZONE_ID, "relax", transition=2.5)

        assert not transport.groupcasts
        assert not transport.group_commands
        assert not transport.signify_group_commands
        sent_ieees = _sent_ieees(transport)
        assert EXCLUDED_LAMP.ieee not in sent_ieees
        assert {lamp(1).ieee, lamp(3).ieee, lamp(4).ieee} <= sent_ieees
        # ON dimmable excluded lamp receives light.turn_off with transition.
        assert [call.data for call in turn_off] == [
            {ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id, ATTR_TRANSITION: 2.5}
        ]

        # Excluded lamp already off: light.turn_off is still sent, without transition.
        turn_off.clear()
        hass.states.async_set(EXCLUDED_LAMP.entity_id, STATE_OFF)
        await manager.async_activate(ZONE_ID, "relax", transition=2.5)
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

        # Excluded lamp turning on/changing does not clear the active scene.
        hass.states.async_set(
            EXCLUDED_LAMP.entity_id,
            STATE_ON,
            {ATTR_BRIGHTNESS: 50, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.2, 0.7)},
        )
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key == "relax"

        # Turning off only the included lamps clears the zone even while excluded stays ON.
        for item in INCLUDED_LAMPS:
            hass.states.async_set(item.entity_id, STATE_OFF)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key is None

        # TransportError on included lamps never turns off excluded lamps.
        turn_off.clear()
        for item in lamps:
            hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})
        with (
            patch.object(
                manager.dispatcher,
                "async_recall_static",
                side_effect=TransportError("boom"),
            ),
            pytest.raises(HomeAssistantError),
        ):
            await manager.async_activate(ZONE_ID, "relax")
        assert not turn_off

        # light.turn_off failure marks excluded lamp unresponsive without failing activation,
        # and the unresponsive excluded lamp is skipped on the next activation.
        async def _fail_turn_off(_call: ServiceCall) -> None:
            raise HomeAssistantError("offline")

        hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_OFF, _fail_turn_off)
        await manager.async_activate(ZONE_ID, "relax")
        assert manager.zone_record(ZONE_ID).active_key == "relax"
        assert EXCLUDED_LAMP.ieee in manager._health.unresponsive_ieees

        turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
        await manager.async_activate(ZONE_ID, "relax")
        assert not turn_off


@pytest.mark.usefixtures("zha")
async def test_turn_off_omits_transition_for_on_off_relay(
    hass: HomeAssistant,
    entry: MockConfigEntry,
) -> None:
    """On/off relays receive light.turn_off without transition even when one is specified."""
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    relay = lamp(2, LampKind.ON_OFF, signify=False, max_mireds=None)
    hass.states.async_set(relay.entity_id, STATE_ON)

    async with open_manager(hass, entry) as manager:
        ok, failed = await manager.dispatcher.async_turn_off_lamps([relay], transition=3.0)
        assert ok == [relay]
        assert failed == []
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: relay.entity_id}]


@pytest.mark.usefixtures("zha")
async def test_dynamic_palette_and_effect_exclusions(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    lamps: list[Lamp],
) -> None:
    """Dynamic palettes and effects turn off excluded lamps and clear their Own Scenes/effects."""
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

    async with open_manager(hass, entry, palettes=[palette("custom:a")]) as manager:
        zone = manager.zones[ZONE_ID]
        pal = palette("custom:a")
        expected_targets = assign_targets(list(INCLUDED_LAMPS), zone.clusters, pal)

        # Put an Own Scene on the excluded lamp; zone activation turns it off and clears it.
        await manager.lamp_controller.async_start_lamp_scene(
            ZONE_ID, EXCLUDED_LAMP.entity_id, "relax"
        )
        transport.clear()
        turn_off.clear()

        # Dynamic palette: unicast only, targets match included lamps, excluded turns off.
        zone.scene_excluded_lamps["custom:a"] = [EXCLUDED_LAMP.ieee]
        async with manager.zone_lock(ZONE_ID):
            outcome = await manager.async_activate_locked(ZONE_ID, "custom:a", dynamic=True)
        assert not transport.groupcasts
        assert not transport.signify_group_commands
        assert EXCLUDED_LAMP.ieee not in outcome.targets
        assert outcome.targets == expected_targets
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]
        assert EXCLUDED_LAMP.ieee not in manager._lamp_scenes

        # Pausing playback skips excluded lamps and does not re-send light.turn_off.
        transport.clear()
        turn_off.clear()
        await manager.async_set_playing(ZONE_ID, playing=False)
        paused_ieees = _sent_ieees(transport)
        assert EXCLUDED_LAMP.ieee not in paused_ieees
        assert lamp(1).ieee in paused_ieees
        assert not turn_off

        # Put an Own Scene on excluded lamp again, then activate Hue effect.
        await manager.lamp_controller.async_start_lamp_scene(
            ZONE_ID, EXCLUDED_LAMP.entity_id, "relax"
        )
        transport.clear()
        turn_off.clear()
        zone.effects.append("candle")
        zone.scene_excluded_lamps["candle"] = [EXCLUDED_LAMP.ieee]
        await manager.async_activate(ZONE_ID, "candle")
        assert not transport.signify_group_commands
        effect_ieees = {
            ieee
            for ieee, cluster, cmd, _ in transport.signify_commands
            if (cluster, cmd) == (CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT)
        }
        assert EXCLUDED_LAMP.ieee not in effect_ieees
        assert lamp(1).ieee in effect_ieees
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]
        assert EXCLUDED_LAMP.ieee not in manager._lamp_scenes

        # Turning off an excluded lamp that was the last lamp of another effect zone clears it.
        other_zone_id = "other_effect_zone"
        manager._zone_records[other_zone_id] = ZoneStateRecord(
            active_key="candle", active_kind=SceneKind.EFFECT
        )
        manager._active_effect_lamps[EXCLUDED_LAMP.ieee] = other_zone_id
        manager._active_effect_bases[EXCLUDED_LAMP.ieee] = "candle"
        turn_off.clear()
        await manager.async_activate(ZONE_ID, "relax")
        assert EXCLUDED_LAMP.ieee not in manager._active_effect_lamps
        assert EXCLUDED_LAMP.ieee not in manager._active_effect_bases
        assert manager.zone_record(other_zone_id).active_key is None


@pytest.mark.usefixtures("zha")
async def test_captured_scene_exclusion_and_empty_target_guards(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    lamps: list[Lamp],
) -> None:
    """Captured scenes turn off excluded lamps and empty-target guards do not turn them off."""
    turn_on = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

    async with open_manager(hass, entry) as manager:
        zone = manager.zones[ZONE_ID]
        captured = CapturedScene(
            key="captured:1",
            name="Evening",
            scene_id=0x20,
            lamps={
                lamp(1).ieee: LampState(on=True, level=200, xy=(0.5, 0.4)),
                EXCLUDED_LAMP.ieee: LampState(on=True, level=200, xy=(0.15, 0.06)),
            },
        )
        zone.captured_scenes.append(captured)
        zone.scene_excluded_lamps["captured:1"] = [EXCLUDED_LAMP.ieee]
        lamps_summary = _saved_scene_lamps(zone, "captured:1")
        assert len(lamps_summary) == 1

        transport.clear()
        turn_on.clear()
        turn_off.clear()
        await manager.async_activate(ZONE_ID, "captured:1")
        assert not transport.groupcasts
        assert not transport.signify_group_commands
        recalled_ieees = _sent_ieees(transport)
        assert EXCLUDED_LAMP.ieee not in recalled_ieees
        assert lamp(1).ieee in recalled_ieees
        assert all(call.data[ATTR_ENTITY_ID] != EXCLUDED_LAMP.entity_id for call in turn_on)
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

        turn_off.clear()
        zone.scene_excluded_lamps["relax"] = [item.ieee for item in lamps]
        with pytest.raises(HomeAssistantError):
            await manager.async_activate(ZONE_ID, "relax")
        assert not turn_off

        zone.scene_excluded_lamps["relax"] = [lamp(1).ieee, lamp(3).ieee, lamp(4).ieee]
        hass.states.async_set(EXCLUDED_LAMP.entity_id, STATE_UNAVAILABLE)
        async with manager.zone_lock(ZONE_ID):
            assert await manager.async_activate_locked(ZONE_ID, "relax") == ActivationOutcome()
        assert not turn_off


@pytest.mark.usefixtures("zha")
async def test_smart_scene_exclusion_slot_and_recovery(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
    lamps: list[Lamp],
) -> None:
    """Smart scenes turn off excluded lamps on start, skip them on ticks and recovery."""
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    subscriptions: list[tuple[frozenset[str], Callable[[str], None]]] = []

    def _listen(
        _hass: HomeAssistant,
        ieees: Any,
        on_announce: Callable[[str], None],
    ) -> CALLBACK_TYPE:
        sub = (frozenset(ieees), on_announce)
        subscriptions.append(sub)
        return lambda: subscriptions.remove(sub) if sub in subscriptions else None

    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

    with patch(f"{INTEGRATION}.smart_scenes.async_listen_device_announces", side_effect=_listen):
        async with open_manager(hass, smart_entry, palettes=[palette("custom:a")]) as manager:
            zone = manager.zones[ZONE_ID]
            zone.scene_excluded_lamps["natural_light"] = [EXCLUDED_LAMP.ieee]
            await manager.async_activate(ZONE_ID, "natural_light")
            assert not transport.groupcasts
            assert all(EXCLUDED_LAMP.ieee not in sub[0] for sub in subscriptions)
            assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

            # Activating a 24hr schedule whose active slot is a palette also turns off excluded.
            pal_smart = SmartSceneSchedule(
                key="smart:pal",
                name="Palette Day",
                slots=(
                    SmartSceneSlot(TimeSlotKind.TIME, "custom:a", 8, 0),
                    SmartSceneSlot(TimeSlotKind.TIME, "relax", 20, 0),
                ),
            )
            manager.custom_smart_scenes[pal_smart.key] = pal_smart
            zone.smart_scenes.append(pal_smart.key)
            zone.scene_excluded_lamps[pal_smart.key] = [EXCLUDED_LAMP.ieee]
            turn_off.clear()
            await manager.async_activate(ZONE_ID, pal_smart.key)
            assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

            # Return to natural_light and verify slot boundary ticks do not turn off excluded.
            await manager.async_activate(ZONE_ID, "natural_light")
            transport.clear()
            turn_off.clear()
            boundary = datetime(2026, 4, 15, 9, 59, tzinfo=UTC)
            freezer.move_to(boundary)
            async_fire_time_changed(hass, boundary)
            await hass.async_block_till_done()
            tick_ieees = _sent_ieees(transport)
            assert EXCLUDED_LAMP.ieee not in tick_ieees
            assert lamp(1).ieee in tick_ieees
            assert not turn_off

            # Catch-up skips an excluded lamp directly and recovers an included lamp.
            runner = manager._smart_scenes
            epoch = runner._stop_epoch
            gen = runner._recovery_generations[ZONE_ID]
            transport.clear()
            assert (
                await runner._async_attempt_catchup(
                    ZONE_ID, "natural_light", EXCLUDED_LAMP.ieee, epoch=epoch, recovery_gen=gen
                )
                is True
            )
            assert not _sent_ieees(transport)
            assert (
                await runner._async_attempt_catchup(
                    ZONE_ID, "natural_light", lamp(1).ieee, epoch=epoch, recovery_gen=gen
                )
                is True
            )
            assert lamp(1).ieee in _sent_ieees(transport)

            # _slot_targets skips all lamps when all included lamps are expected on but now off.
            for item in INCLUDED_LAMPS:
                hass.states.async_set(item.entity_id, STATE_OFF)
            with patch.object(
                manager._tracker,
                "expected_on",
                return_value={item.entity_id for item in INCLUDED_LAMPS},
            ):
                slot_all, slot_only = runner._slot_targets(zone, "natural_light")
            assert slot_all is not None
            assert slot_only == []
            await hass.async_block_till_done()
            assert manager.zone_record(ZONE_ID).active_key is None


@pytest.mark.usefixtures("zha")
async def test_editing_active_scenes_turns_off_only_newly_excluded(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    lamps: list[Lamp],
) -> None:
    """Editing an active scene turns off only newly excluded lamps across scene kinds."""
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

    async with open_manager(hass, smart_entry, palettes=[palette("custom:a")]) as manager:
        # Active built-in smart scene: newly excluded turns off; unrelated edit does not.
        await manager.async_activate(ZONE_ID, "natural_light")
        turn_off.clear()
        await manager.editor.async_save_zone_scene(
            ZONE_ID,
            "natural_light",
            SmartSceneSettings(),
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

        turn_off.clear()
        await manager.editor.async_save_zone_scene(
            ZONE_ID,
            "natural_light",
            SmartSceneSettings(transition=120),
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert not turn_off

        # Active built-in effect with apply=True.
        await manager.async_activate(ZONE_ID, "candle")
        turn_off.clear()
        await manager.editor.async_save_zone_scene(
            ZONE_ID,
            "candle",
            EffectSettings(brightness=80.0),
            apply=True,
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

        turn_off.clear()
        await manager.editor.async_save_zone_scene(
            ZONE_ID,
            "candle",
            EffectSettings(brightness=70.0),
            apply=True,
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert not turn_off

        # Active custom smart scene.
        custom_smart = SmartSceneSchedule(
            key="smart:edit",
            name="Edit Day",
            slots=(
                SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "read", 20, 0),
            ),
        )
        await manager.editor.async_save_custom_smart_scene(ZONE_ID, custom_smart, add_to_zone=True)
        await manager.async_activate(ZONE_ID, custom_smart.key)
        turn_off.clear()
        await manager.editor.async_save_custom_smart_scene(
            ZONE_ID,
            custom_smart,
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

        turn_off.clear()
        await manager.editor.async_save_custom_smart_scene(
            ZONE_ID,
            SmartSceneSchedule(
                key=custom_smart.key,
                name="Edit Day Renamed",
                slots=custom_smart.slots,
            ),
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert not turn_off

        # Active custom effect.
        custom_effect = EffectScene(
            key="effect:edit",
            base="candle",
            mireds=400,
            brightness=80.0,
            speed=0.5,
            name="Edit Candle",
            source=PaletteSource.CUSTOM,
        )
        await manager.editor.async_save_custom_effect(ZONE_ID, custom_effect, add_to_zone=True)
        await manager.async_activate(ZONE_ID, custom_effect.key)
        turn_off.clear()
        await manager.editor.async_save_custom_effect(
            ZONE_ID,
            custom_effect,
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

        turn_off.clear()
        await manager.editor.async_save_custom_effect(
            ZONE_ID,
            EffectScene(
                key=custom_effect.key,
                base="candle",
                mireds=400,
                brightness=65.0,
                speed=0.5,
                name="Edit Candle",
                source=PaletteSource.CUSTOM,
            ),
            excluded_ieees=[EXCLUDED_LAMP.ieee],
        )
        assert not turn_off


async def test_editing_active_captured_scene_ws_turns_off_newly_excluded(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    lamps: list[Lamp],
    direct_ws_clients: dict[str, Any],
) -> None:
    """Editing an active saved scene via websocket turns off only newly excluded lamps."""
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    admin = direct_ws_clients["admin"]
    turn_off = async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF)
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

    captured = CapturedScene(
        key="captured:edit",
        name="Edit Saved",
        scene_id=0x25,
        lamps={item.ieee: LampState(on=True, level=180) for item in lamps},
    )
    zone.captured_scenes.append(captured)
    await manager.async_activate(ZONE_ID, captured.key)

    turn_off.clear()
    await ws_ok(
        admin,
        "save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=captured.key,
        name="Edit Saved",
        excluded_lights=[EXCLUDED_LAMP.entity_id],
    )
    assert [call.data for call in turn_off] == [{ATTR_ENTITY_ID: EXCLUDED_LAMP.entity_id}]

    turn_off.clear()
    await ws_ok(
        admin,
        "save_captured_scene",
        zone_id=ZONE_ID,
        scene_key=captured.key,
        name="Edit Saved Renamed",
        excluded_lights=[EXCLUDED_LAMP.entity_id],
    )
    assert not turn_off


@pytest.mark.usefixtures("zha")
async def test_restore_tracking_delete_and_reset_exclusions(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    lamps: list[Lamp],
) -> None:
    """Restore tracking, captured deletion, live retrack, and room reset respect exclusions."""
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_OFF)
    hass.states.async_set(EXCLUDED_LAMP.entity_id, STATE_ON)

    async with open_manager(hass, smart_entry, palettes=[palette("custom:a")]) as manager:
        zone = manager.zones[ZONE_ID]
        zone.scene_excluded_lamps["natural_light"] = [EXCLUDED_LAMP.ieee]
        smart_record = ZoneStateRecord(
            active_key="natural_light",
            active_kind=SceneKind.SMART,
            smart_slot_scene="concentrate",
        )
        manager._zone_records[ZONE_ID] = smart_record
        manager._restore_tracking(zone, smart_record)
        assert manager.zone_record(ZONE_ID).active_key is None

        hass.states.async_set(lamp(1).entity_id, STATE_ON)
        smart_record_on = ZoneStateRecord(
            active_key="natural_light",
            active_kind=SceneKind.SMART,
            smart_slot_scene="concentrate",
        )
        manager._zone_records[ZONE_ID] = smart_record_on
        manager._restore_tracking(zone, smart_record_on)
        assert manager.zone_record(ZONE_ID).active_key == "natural_light"
        assert EXCLUDED_LAMP.entity_id not in manager._tracker.expected_on(ZONE_ID)

        zone.captured_scenes.append(CapturedScene("captured:del", "Del", 0x22, {}))
        zone.scene_excluded_lamps["captured:del"] = [EXCLUDED_LAMP.ieee]
        await manager.editor.async_delete_captured_scene(ZONE_ID, "captured:del")
        assert "captured:del" not in zone.scene_excluded_lamps

        hass.states.async_set(EXCLUDED_LAMP.entity_id, STATE_OFF)
        for item in INCLUDED_LAMPS:
            hass.states.async_set(item.entity_id, STATE_ON)
        await manager.async_activate(ZONE_ID, "relax")
        hass.states.async_set(lamp(3).entity_id, STATE_OFF)
        hass.states.async_set(lamp(4).entity_id, STATE_OFF)
        zone.scene_excluded_lamps["relax"] = [lamp(1).ieee]
        manager.retrack_active_zone(zone)
        assert manager.zone_record(ZONE_ID).active_key is None

        for item in INCLUDED_LAMPS:
            hass.states.async_set(item.entity_id, STATE_ON)
        await manager.async_activate(ZONE_ID, "relax")
        zone.scene_excluded_lamps["relax"] = [EXCLUDED_LAMP.ieee]
        await manager.editor.async_reset_zone_scenes(ZONE_ID)
        assert zone.scene_excluded_lamps == {}
        assert manager.zone_record(ZONE_ID).active_key == "relax"
        assert EXCLUDED_LAMP.entity_id in manager._tracker.expected_on(ZONE_ID)
