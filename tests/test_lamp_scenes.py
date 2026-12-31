"""Own Scenes: a scene started on one lamp, until the next room scene press."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.color import color_temperature_mired_to_kelvin
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.scenic_zha.builtin import HUE_EFFECTS
from custom_components.scenic_zha.const import SIGNAL_PLAYBACK_UPDATED
from custom_components.scenic_zha.manager import (
    STORE_KEY_EFFECT_BASES,
    STORE_KEY_LAMP_SCENES,
    ScenicZhaManager,
)
from custom_components.scenic_zha.models import (
    CapturedScene,
    LampKind,
    LampScene,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.scenic_zha.protocol import (
    CLUSTER_HUE_EFFECTS,
    CLUSTER_SCENES,
    CMD_HUE_EFFECT,
    CMD_RECALL_SCENE,
    dynamic_palette_payload,
    hue_effect_payload,
    hue_stop_effect_payload,
    level_from_percent,
    recall_scene_payload,
)

from .common import (
    GROUP,
    INTEGRATION,
    PALETTE_COLORS,
    ZONE_ID,
    FakeTransport,
    capture_signal,
    lamp,
    open_manager,
    palette,
)

LAMP = lamp(1)
OTHER_ZONE_ID = str(GROUP + 1)
SAVED = {
    "key": "captured:a",
    "name": "Evening",
    "scene_id": 0x20,
    "lamps": {LAMP.ieee: {"on": True, "level": 200, "xy": [0.5, 0.4]}},
}
ENTITY_ID = LAMP.entity_id


@pytest.fixture
def entry(make_entry: Any) -> MockConfigEntry:
    """Return the entry with the room and a second room that holds the same lamps."""
    room = {
        "group_id": GROUP,
        "entity_id": "light.zone_group",
        "clusters": [],
        "palettes": ["custom:a", "custom:b"],
        "effects": ["candle"],
        "smart_scenes": ["natural_light"],
        "captured_scenes": [SAVED],
    }
    return make_entry(zones=[room, {**room, "group_id": GROUP + 1, "captured_scenes": []}])


@pytest.fixture
async def lamp_manager(
    hass: HomeAssistant, entry: MockConfigEntry, zha: None
) -> AsyncIterator[ScenicZhaManager]:
    """Open the manager directly without setting up HA entity platforms."""
    async with open_manager(
        hass, entry, palettes=[palette("custom:a"), palette("custom:b")]
    ) as manager:
        yield manager


def _frame_targets(transport: FakeTransport) -> set[str]:
    """Return the lamps that got a unicast frame."""
    return {
        ieee
        for frames in (
            transport.requests,
            transport.signify_requests,
            transport.unicasts,
            transport.commands,
            transport.signify_commands,
        )
        for ieee, *_ in frames
    }


async def test_start_lamp_scene_and_missing_lamp_refusal(
    hass: HomeAssistant, lamp_manager: ScenicZhaManager, transport: FakeTransport
) -> None:
    manager = lamp_manager
    signals = capture_signal(hass, SIGNAL_PLAYBACK_UPDATED)
    for key in ("relax", "captured:a", "custom:a", "candle"):
        await manager.async_activate(ZONE_ID, "relax")
        await manager.async_activate(OTHER_ZONE_ID, "read")
        signals.clear()
        transport.clear()

        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, key)

        assert _frame_targets(transport) == {LAMP.ieee}
        assert transport.groupcasts == []
        assert transport.group_commands == []
        assert transport.signify_group_commands == []
        if key == "custom:a":
            assert transport.unicasts == [
                (LAMP.ieee, dynamic_palette_payload(0, 0x80, PALETTE_COLORS, speed=0.5))
            ]
        assert manager.zone_record(ZONE_ID).active_key is None
        assert manager.zone_record(OTHER_ZONE_ID).active_key is None
        assert manager.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, key)}
        assert len(signals) == 1

    # Saved scene without lamp 2 is refused without disturbing the active room scene.
    await manager.async_activate(ZONE_ID, "relax")
    transport.clear()
    with pytest.raises(HomeAssistantError) as err:
        await manager.lamp_controller.async_start_lamp_scene(
            ZONE_ID, lamp(2).entity_id, "captured:a"
        )
    assert err.value.translation_key == "nothing_for_light"
    assert manager.zone_record(ZONE_ID).active_key == "relax"
    assert manager.lamp_scenes == {}
    assert _frame_targets(transport) == set()


async def test_lamp_24hr_scene_follows_schedule(
    hass: HomeAssistant,
    lamp_manager: ScenicZhaManager,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = lamp_manager
    for lamp_state, sent in (("on", {LAMP.ieee}), ("off", set())):
        transport.clear()
        freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
        # B19: a stale room slot must not override current_window(zone, key) for an Own Scene.
        record = manager._ensure_record(ZONE_ID)
        record.active_key = "natural_light"
        record.active_kind = SceneKind.SMART
        record.smart_slot_scene = "nightlight"

        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "natural_light")
        assert transport.commands == [
            (LAMP.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 16, 10))
        ]
        assert manager.zone_record(ZONE_ID).active_key is None
        hass.states.async_set(ENTITY_ID, lamp_state)
        transport.clear()

        fire = datetime(2026, 4, 15, 9, 59, tzinfo=UTC)
        freezer.move_to(fire)
        async_fire_time_changed(hass, fire)
        await hass.async_block_till_done()

        assert _frame_targets(transport) == sent
        assert transport.groupcasts == []
        assert transport.group_commands == []
        assert LAMP.ieee in manager._smart_scenes._unsub_lamp_timers

        manager.async_clear_zone(ZONE_ID)
        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
        assert manager._smart_scenes._unsub_lamp_timers == {}


async def test_lamp_scene_is_dropped_and_stale_keys_pruned(
    hass: HomeAssistant, lamp_manager: ScenicZhaManager
) -> None:
    manager = lamp_manager
    schedule = SmartSceneSchedule(
        key="custom:day",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "candle", 0, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 12, 0),
        ),
    )
    for how in (
        "delete 24hr",
        "delete saved",
        "reset room",
        "forget lamp",
        "preview",
        "room scene",
    ):
        if schedule.key not in manager.custom_smart_scenes:
            await manager.editor.async_save_custom_smart_scene(ZONE_ID, schedule, add_to_zone=True)
        await manager.editor.async_set_zone_scenes(
            ZONE_ID, [schedule.key, "golden_hours", "custom:a"]
        )
        if how == "delete saved" and not manager.zones[ZONE_ID].captured_scenes:
            manager.zones[ZONE_ID].captured_scenes.append(CapturedScene.from_dict(SAVED))
        key = {"delete saved": "captured:a", "reset room": "golden_hours"}.get(how, schedule.key)
        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, key)
        assert manager.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, key)}

        if how == "delete 24hr":
            await manager.editor.async_delete_custom_smart_scene(key)
        elif how == "delete saved":
            await manager.editor.async_delete_captured_scene(ZONE_ID, key)
        elif how == "reset room":
            await manager.editor.async_reset_zone_scenes(ZONE_ID)
        elif how == "forget lamp":
            manager.forget_lamp(LAMP.ieee)
        elif how == "room scene":
            await manager.async_activate(ZONE_ID, "read")
        else:
            await manager.previews.async_preview_palette(
                ZONE_ID, manager.palettes["custom:a"].colors
            )
        assert manager.lamp_scenes == {}
        assert manager._smart_scenes._unsub_lamp_timers == {}

    manager._lamp_active_keys[lamp(2).ieee] = ("missing-zone", "relax")
    manager._lamp_active_keys[lamp(3).ieee] = (ZONE_ID, "nonexistent_scene")
    manager._lamp_active_keys[LAMP.ieee] = (ZONE_ID, "relax")
    manager._lamp_controller.drop_stale()
    assert manager._lamp_active_keys == {LAMP.ieee: (ZONE_ID, "relax")}


@pytest.mark.usefixtures("zha")
async def test_lamp_pause_play_and_reload(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict[str, Any],
) -> None:
    async with open_manager(
        hass, entry, palettes=[palette("custom:a"), palette("custom:b")]
    ) as manager:
        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "custom:a")
        signals = capture_signal(hass, SIGNAL_PLAYBACK_UPDATED)
        transport.clear()

        await manager.async_set_playing(ZONE_ID, playing=False, entity_id=ENTITY_ID)
        assert transport.commands == [
            (LAMP.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 0x80))
        ]
        assert transport.groupcasts == []
        assert transport.group_commands == []
        assert manager.lamp_scenes[LAMP.ieee].paused is True
        assert len(signals) == 1
        await manager.async_save()

    assert hass_storage["scenic_zha"]["data"][STORE_KEY_LAMP_SCENES] == {
        LAMP.ieee: {"zone_id": ZONE_ID, "key": "custom:a", "paused": True}
    }
    async with open_manager(
        hass, entry, palettes=[palette("custom:a"), palette("custom:b")], restore=True
    ) as reloaded:
        assert reloaded.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, "custom:a", paused=True)}
        transport.clear()
        await reloaded.async_set_playing(ZONE_ID, playing=True, entity_id=ENTITY_ID)
        assert transport.unicasts == [
            (LAMP.ieee, dynamic_palette_payload(0, 0x80, PALETTE_COLORS, speed=0.5))
        ]
        assert transport.groupcasts == []
        assert reloaded.lamp_scenes[LAMP.ieee].paused is False

        await reloaded.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
        with pytest.raises(HomeAssistantError):
            await reloaded.async_set_playing(ZONE_ID, playing=False, entity_id=ENTITY_ID)


async def test_set_lamp_effect_start_options_clears_and_capabilities(
    hass: HomeAssistant, lamp_manager: ScenicZhaManager, transport: FakeTransport
) -> None:
    manager = lamp_manager
    await manager.async_activate(ZONE_ID, "relax")
    await manager.async_activate(OTHER_ZONE_ID, "read")
    await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
    signals = capture_signal(hass, SIGNAL_PLAYBACK_UPDATED)
    transport.clear()

    # Default chip on candle.
    await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, ENTITY_ID, "candle")
    candle = HUE_EFFECTS["candle"]
    assert _frame_targets(transport) == {LAMP.ieee}
    assert transport.signify_group_commands == []
    assert transport.signify_commands == [
        (
            LAMP.ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(
                candle.effect_id,
                brightness=level_from_percent(candle.default_brightness),
                xy=candle.chips[0].xy,
                mireds=candle.chips[0].mireds,
                speed=candle.default_speed,
            ),
        )
    ]
    assert manager.lamp_effects == {LAMP.ieee: "candle"}
    assert manager.lamp_scenes == {}
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager.zone_record(OTHER_ZONE_ID).active_key is None
    assert len(signals) == 1

    # Explicit xy, brightness, and speed on fire stops prior effect first.
    transport.clear()
    await manager.lamp_controller.async_set_lamp_effect(
        ZONE_ID, ENTITY_ID, "fire", xy=(0.2, 0.3), brightness=50, speed=0.75
    )
    fire = HUE_EFFECTS["fire"]
    assert transport.signify_commands == [
        (LAMP.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload()),
        (
            LAMP.ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(
                fire.effect_id,
                brightness=level_from_percent(50),
                xy=(0.2, 0.3),
                mireds=None,
                speed=0.75,
            ),
        ),
    ]
    assert transport.signify_group_commands == []
    assert manager.lamp_effects == {LAMP.ieee: "fire"}

    # Explicit kelvin override on candle.
    transport.clear()
    await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, ENTITY_ID, "candle", mireds=400)
    assert transport.signify_commands[-1] == (
        LAMP.ieee,
        CLUSTER_HUE_EFFECTS,
        CMD_HUE_EFFECT,
        hue_effect_payload(
            candle.effect_id,
            brightness=level_from_percent(candle.default_brightness),
            xy=None,
            mireds=400,
            speed=candle.default_speed,
        ),
    )
    assert manager.lamp_effects == {LAMP.ieee: "candle"}

    ct_lamp = lamp(1, LampKind.COLOR_TEMP, signify=True, hue_effects=True)
    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[ct_lamp]):
        await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, ct_lamp.entity_id, "candle")
        assert _frame_targets(transport) == {ct_lamp.ieee}
        assert transport.signify_group_commands == []
        assert manager.lamp_effects[ct_lamp.ieee] == "candle"

        transport.clear()
        with pytest.raises(HomeAssistantError):
            await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, ct_lamp.entity_id, "fire")
        assert not transport.sent
        assert manager.lamp_effects[ct_lamp.ieee] == "candle"

    plain = lamp(2, LampKind.COLOR, signify=False, hue_effects=False)
    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[plain]):
        with pytest.raises(HomeAssistantError):
            await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, plain.entity_id, "candle")
        assert not transport.sent

        await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, plain.entity_id, None)
        assert not transport.sent
        assert plain.ieee not in manager.lamp_effects


@pytest.mark.usefixtures("zha")
async def test_set_lamp_effect_stop_clears_own_scene_and_room_record(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict[str, Any],
) -> None:
    async with open_manager(
        hass, entry, palettes=[palette("custom:a"), palette("custom:b")]
    ) as manager:
        # 1. Clears an active effect Own Scene.
        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "candle")
        assert manager.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, "candle")}
        assert manager.lamp_effects == {LAMP.ieee: "candle"}

        transport.clear()
        await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, ENTITY_ID, None)
        assert transport.signify_commands == [
            (LAMP.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
        ]
        assert transport.signify_group_commands == []
        assert LAMP.ieee not in manager._active_effect_lamps
        assert manager.lamp_effects == {}
        assert manager.lamp_scenes == {}

        # 2. Clears an active effect room record (and overlapping mirrored room record).
        await manager.async_activate(ZONE_ID, "candle")
        assert manager.zone_record(ZONE_ID).active_key == "candle"
        assert manager.zone_record(OTHER_ZONE_ID).active_key == "candle"
        transport.clear()

        await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, ENTITY_ID, None)
        assert transport.signify_commands == [
            (LAMP.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
        ]
        assert transport.signify_group_commands == []
        assert LAMP.ieee not in manager._active_effect_lamps
        assert LAMP.ieee not in manager.lamp_effects
        assert manager.zone_record(ZONE_ID).active_key is None
        assert manager.zone_record(OTHER_ZONE_ID).active_key is None

        # 3. Direct async_set_lamp_effect persists effect_bases across reload with cleared records.
        for other_lamp in manager.zone_lamps(manager.zones[ZONE_ID]):
            if other_lamp.ieee != LAMP.ieee:
                await manager.lamp_controller.async_set_lamp_effect(
                    ZONE_ID, other_lamp.entity_id, None
                )
        await manager.lamp_controller.async_set_lamp_effect(ZONE_ID, ENTITY_ID, "candle")
        assert manager.lamp_scenes == {}
        assert manager.zone_record(ZONE_ID).active_key is None
        assert manager.lamp_effects == {LAMP.ieee: "candle"}
        await manager.async_save()

    assert hass_storage["scenic_zha"]["data"][STORE_KEY_EFFECT_BASES] == {LAMP.ieee: "candle"}
    async with open_manager(
        hass, entry, palettes=[palette("custom:a"), palette("custom:b")], restore=True
    ) as reloaded:
        assert reloaded.lamp_effects == {LAMP.ieee: "candle"}

        # 4. No-op stop on non-hue_effects lamp does not clear an active effect room record.
        plain = lamp(2, LampKind.COLOR, signify=False, hue_effects=False)
        with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[LAMP, plain]):
            await reloaded.async_activate(ZONE_ID, "candle")
            signals = capture_signal(hass, SIGNAL_PLAYBACK_UPDATED)
            await reloaded.lamp_controller.async_set_lamp_effect(ZONE_ID, plain.entity_id, None)
        assert reloaded.zone_record(ZONE_ID).active_key == "candle"
        assert signals == []


async def test_lamp_scene_clears_on_off_but_not_unavailable(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    manager = loaded.runtime_data
    for key in ("relax", "captured:a", "custom:a", "candle"):
        hass.states.async_set(ENTITY_ID, STATE_ON)
        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, key)
        assert manager.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, key)}
        assert manager._lamp_active_keys == {LAMP.ieee: (ZONE_ID, key)}

        for transient in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            hass.states.async_set(ENTITY_ID, transient)
            await hass.async_block_till_done()
            assert LAMP.ieee in manager.lamp_scenes
            assert LAMP.ieee in manager._lamp_active_keys

        hass.states.async_set(ENTITY_ID, STATE_OFF)
        await hass.async_block_till_done()
        assert manager.lamp_scenes == {}
        assert manager._lamp_active_keys == {}
        assert "lamp_scenes" not in hass.states.get("select.zone_group_scene").attributes


async def test_lamp_scene_clears_on_manual_color_call(
    hass: HomeAssistant, lamp_manager: ScenicZhaManager
) -> None:
    manager = lamp_manager
    async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON)
    for target in (ENTITY_ID, "light.zone_group"):
        for key in ("relax", "natural_light"):
            hass.states.async_set(ENTITY_ID, STATE_ON)
            await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, key)
            assert LAMP.ieee in manager.lamp_scenes
            if key == "natural_light":
                assert LAMP.ieee in manager._smart_scenes._unsub_lamp_timers
                # Turning off a 24hr Own Scene lamp keeps it tracked and its timer armed.
                hass.states.async_set(ENTITY_ID, STATE_OFF)
                await hass.async_block_till_done()
                assert LAMP.ieee in manager.lamp_scenes
                assert LAMP.ieee in manager._smart_scenes._unsub_lamp_timers
                hass.states.async_set(ENTITY_ID, STATE_ON)
                await hass.async_block_till_done()

            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: target, ATTR_XY_COLOR: (0.2, 0.3)},
                blocking=True,
            )
            await hass.async_block_till_done()
            assert manager.lamp_scenes == {}
            assert manager._lamp_active_keys == {}
            assert manager._smart_scenes._unsub_lamp_timers == {}


async def test_lamp_scene_colour_drift_and_baseline_adoption(
    hass: HomeAssistant, lamp_manager: ScenicZhaManager, freezer: FrozenDateTimeFactory
) -> None:
    manager = lamp_manager
    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(447),
        },
    )
    await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")

    # Drift during grace period is ignored.
    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(200),
        },
    )
    await hass.async_block_till_done()
    assert LAMP.ieee in manager.lamp_scenes

    # After grace: matching CT stays active, drifted CT clears.
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(447),
        },
    )
    await hass.async_block_till_done()
    assert LAMP.ieee in manager.lamp_scenes

    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(200),
        },
    )
    await hass.async_block_till_done()
    assert manager.lamp_scenes == {}
    assert manager._lamp_active_keys == {}

    # XY baseline adoption: first xy report is adopted, subsequent far report clears.
    await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "captured:a")
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.48, 0.39)},
    )
    await hass.async_block_till_done()
    assert LAMP.ieee in manager.lamp_scenes

    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.2, 0.7)},
    )
    await hass.async_block_till_done()
    assert manager.lamp_scenes == {}


@pytest.mark.usefixtures("zha")
async def test_lamp_scene_restore_and_pause_play_tracking(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    pals = [palette("custom:a"), palette("custom:b")]
    async with open_manager(hass, entry, palettes=pals) as manager:
        hass.states.async_set(ENTITY_ID, STATE_ON)
        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "custom:a")

        await manager.async_set_playing(ZONE_ID, playing=False, entity_id=ENTITY_ID)
        await manager.async_set_playing(ZONE_ID, playing=True, entity_id=ENTITY_ID)
        freezer.tick(timedelta(seconds=5))
        hass.states.async_set(
            ENTITY_ID,
            STATE_ON,
            {ATTR_BRIGHTNESS: 200, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.3, 0.4)},
        )
        await hass.async_block_till_done()
        assert LAMP.ieee in manager.lamp_scenes

        await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
        await manager.async_save()

    # Restore while lamp is ON restores tracking, then turning off clears it.
    hass.states.async_set(ENTITY_ID, STATE_ON)
    async with open_manager(hass, entry, palettes=pals, restore=True) as reloaded:
        assert reloaded.lamp_scenes == {LAMP.ieee: LampScene(ZONE_ID, "relax")}
        hass.states.async_set(ENTITY_ID, STATE_OFF)
        await hass.async_block_till_done()
        assert reloaded.lamp_scenes == {}

        await reloaded.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "relax")
        await reloaded.async_save()

    # Restore while lamp is OFF clears the stale non-smart Own Scene.
    hass.states.async_set(ENTITY_ID, STATE_OFF)
    async with open_manager(hass, entry, palettes=pals, restore=True) as reloaded_off:
        assert reloaded_off.lamp_scenes == {}


async def test_lamp_24hr_slot_tick_updates_tracking_without_false_clear(
    hass: HomeAssistant,
    lamp_manager: ScenicZhaManager,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = lamp_manager
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 255,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(156),
        },
    )
    await manager.lamp_controller.async_start_lamp_scene(ZONE_ID, ENTITY_ID, "natural_light")

    # 09:59 tick transitions to concentrate (233 mireds) with 60 s transition.
    fire = datetime(2026, 4, 15, 9, 59, tzinfo=UTC)
    freezer.move_to(fire)
    async_fire_time_changed(hass, fire)
    await hass.async_block_till_done()
    assert LAMP.ieee in manager.lamp_scenes

    # Past transition + grace: reporting concentrate colour keeps the scene active.
    freezer.tick(timedelta(seconds=70))
    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 255,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(233),
        },
    )
    await hass.async_block_till_done()
    assert LAMP.ieee in manager.lamp_scenes

    # Reporting a far colour clears the 24hr Own Scene and stops its timer.
    hass.states.async_set(
        ENTITY_ID,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 255,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(450),
        },
    )
    await hass.async_block_till_done()
    assert manager.lamp_scenes == {}
    assert manager._smart_scenes._unsub_lamp_timers == {}


async def test_lamp_activation_long_fade_polls_independently(
    hass: HomeAssistant,
    lamp_manager: ScenicZhaManager,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = lamp_manager
    zll_one = lamp(1, zll=True)
    zll_two = lamp(2, zll=True)
    hass.states.async_set(zll_one.entity_id, STATE_ON)
    hass.states.async_set(zll_two.entity_id, STATE_ON)
    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[zll_one, zll_two]):
        await manager.lamp_controller.async_activate_lamps(
            ZONE_ID, [zll_one.entity_id], "relax", transition=60.0
        )
        await manager.lamp_controller.async_activate_lamps(
            ZONE_ID, [zll_two.entity_id], "relax", transition=60.0
        )

    assert f"lamp:{zll_one.ieee}" in manager._fade_poller._sessions
    assert f"lamp:{zll_two.ieee}" in manager._fade_poller._sessions
    transport.level_reads.clear()
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert set(transport.level_reads) == {zll_one.ieee, zll_two.ieee}

    # Turning off zll_one stops only zll_one's fade session while zll_two keeps polling.
    hass.states.async_set(zll_one.entity_id, STATE_OFF)
    await hass.async_block_till_done()
    assert f"lamp:{zll_one.ieee}" not in manager._fade_poller._sessions
    assert f"lamp:{zll_two.ieee}" in manager._fade_poller._sessions
