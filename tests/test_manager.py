"""Activation of palettes on zones and the palette library."""

import asyncio
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

from homeassistant.components.light import ATTR_COLOR_TEMP_KELVIN
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.color import color_temperature_mired_to_kelvin
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.scenic_zha.const import CONF_DEFAULT_SCENES, DOMAIN, SIGNAL_ZONE_ACTIVATED
from custom_components.scenic_zha.manager import ScenicZhaManager
from custom_components.scenic_zha.models import (
    GradientMode,
    Lamp,
    LampKind,
    LampScene,
    Palette,
    PaletteColor,
    PaletteSource,
    ZoneConfig,
)
from custom_components.scenic_zha.protocol import (
    CLUSTER_SCENES,
    CMD_ADD_HUE_SCENE,
    CMD_ENHANCED_ADD_SCENE,
    CMD_RECALL_SCENE,
    CMD_REMOVE_SCENE,
    GradientSceneContent,
    SceneContent,
    StaticSceneContent,
    add_scene_payload,
    dynamic_palette_payload,
    gradient_scene_payload,
    recall_scene_payload,
    remove_scene_payload,
)

from .common import (
    BLUE,
    FEATURES_GRADIENT,
    GREEN,
    GROUP,
    GROUP_TWO,
    INTEGRATION,
    PALETTE_COLORS,
    RED,
    ZONE_ID,
    ZONE_TWO_ID,
    FakeTransport,
    capture_signal,
    lamp,
    palette,
)


@pytest.fixture
async def manager(hass: HomeAssistant, entry: MockConfigEntry, zha: None) -> ScenicZhaManager:
    loaded = await ScenicZhaManager.async_load(hass, entry)
    loaded.async_update_palettes([palette()])
    return loaded


async def test_activate_mixed_zone(
    hass: HomeAssistant, manager: ScenicZhaManager, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    plug_calls = async_mock_service(hass, "switch", "turn_on")
    hass.states.async_set("switch.plug_off", "off")
    hass.states.async_set("switch.plug_on", "on")

    with patch.object(manager, "zone_plugs", return_value=["switch.plug_off", "switch.plug_on"]):
        await manager.async_activate(ZONE_ID, "custom:a")

    # the room's plugs that are off are switched on
    assert [call.data for call in plug_calls] == [{"entity_id": ["switch.plug_off"]}]
    # start colours by entity id: lamp 1 red, 2 green, 4 blue; the colour temperature lamp 3
    # takes no colour and shows the palette's white at its brightness
    assert sorted(transport.requests) == sorted(
        [
            (
                lamp(1).ieee,
                CMD_ENHANCED_ADD_SCENE,
                add_scene_payload(0, 0x80, SceneContent.from_xy(RED.xy, 80.0), 4),
            ),
            (
                lamp(2).ieee,
                CMD_ENHANCED_ADD_SCENE,
                add_scene_payload(0, 0x80, SceneContent.from_xy(GREEN.xy, 70.0), 4),
            ),
        ]
    )
    assert transport.groupcasts == [
        (GROUP, dynamic_palette_payload(0, 0x80, PALETTE_COLORS, speed=0.5))
    ]
    assert sorted((call.data for call in calls), key=lambda d: d["entity_id"]) == [
        {
            "entity_id": "light.lamp_03",
            "brightness": 128,
            "color_temp_kelvin": 2500,
            "transition": 0.4,
        },
        {"entity_id": "light.lamp_04", "brightness": 153, "xy_color": BLUE.xy, "transition": 0.4},
    ]
    assert transport.signify_requests == []


async def test_activate_gradient_lamp(
    hass: HomeAssistant, manager: ScenicZhaManager, transport: FakeTransport, hass_storage: dict
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    transport.features[lamp(1).ieee] = FEATURES_GRADIENT

    await manager.async_activate(ZONE_ID, "custom:a")

    # the gradient lamp stores the palette colours as its gradient, along the shortest path
    gradient = GradientSceneContent.from_gradient(
        [RED.xy, BLUE.xy, GREEN.xy], GradientMode.INTERPOLATED_PALETTE, 80.0
    )
    assert transport.signify_requests == [
        (lamp(1).ieee, CMD_ADD_HUE_SCENE, gradient_scene_payload(0, 0x80, gradient, 4))
    ]
    assert transport.requests == [
        (
            lamp(2).ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_scene_payload(0, 0x80, SceneContent.from_xy(GREEN.xy, 70.0), 4),
        )
    ]
    assert transport.groupcasts == [
        (GROUP, dynamic_palette_payload(0, 0x80, PALETTE_COLORS, speed=0.5))
    ]
    assert sorted(call.data["entity_id"] for call in calls) == ["light.lamp_03", "light.lamp_04"]

    await manager.async_save()
    assert hass_storage[DOMAIN]["data"]["gradient"] == {lamp(1).ieee: True, lamp(2).ieee: False}


async def test_failed_gradient_lamp_gets_its_first_gradient_point(
    hass: HomeAssistant, manager: ScenicZhaManager, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    transport.features[lamp(2).ieee] = FEATURES_GRADIENT
    transport.answers[lamp(2).ieee] = [None]

    await manager.async_activate(ZONE_ID, "custom:a")

    # its start colour is green; its gradient is the palette, which starts red
    assert {call.data["entity_id"]: call.data for call in calls}["light.lamp_02"] == {
        "entity_id": "light.lamp_02",
        "brightness": 178,
        "xy_color": RED.xy,
        "transition": 0.4,
    }


async def test_activate_overrides_and_failed_lamp_fallback(
    hass: HomeAssistant, manager: ScenicZhaManager, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    transport.answers[lamp(2).ieee] = [None]

    await manager.async_activate(ZONE_ID, "custom:a", speed=1, brightness=255, transition=1.5)

    assert transport.groupcasts == [
        (
            GROUP,
            dynamic_palette_payload(
                0,
                0x80,
                PALETTE_COLORS,
                speed=1,
                brightness=254,
                transition=15,
            ),
        )
    ]
    # the dynamic lamp that could not store the scene gets its start colour statically
    assert {call.data["entity_id"]: call.data for call in calls}["light.lamp_02"] == {
        "entity_id": "light.lamp_02",
        "brightness": 255,
        "xy_color": GREEN.xy,
        "transition": 1.5,
    }
    assert len(calls) == 3

    calls.clear()
    await manager.async_activate(ZONE_ID, "custom:a", transition=0)
    assert all(call.data["transition"] == 0 for call in calls)


async def test_failing_light_does_not_stop_the_activation(
    hass: HomeAssistant,
    manager: ScenicZhaManager,
    transport: FakeTransport,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def turn_on(call: ServiceCall) -> None:
        if call.data["entity_id"] == "light.lamp_03":
            raise HomeAssistantError("unreachable")

    hass.services.async_register("light", "turn_on", turn_on)
    await manager.async_activate(ZONE_ID, "custom:a")
    assert len(transport.groupcasts) == 1
    assert "Could not set light.lamp_03 to its start state: unreachable" in caplog.text


async def test_activations_of_a_zone_run_one_after_another(
    hass: HomeAssistant, manager: ScenicZhaManager
) -> None:
    manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
    started = capture_signal(hass, SIGNAL_ZONE_ACTIVATED.format(GROUP))
    release = asyncio.Event()
    first_waits = asyncio.Event()
    blocked: list[str] = []
    hold = True

    async def turn_on(call: ServiceCall) -> None:
        if hold:
            blocked.append(call.data["entity_id"])
            if len(blocked) == 2:  # the first start waits on its two static lights
                first_waits.set()
            await release.wait()

    hass.services.async_register("light", "turn_on", turn_on)
    first = hass.async_create_task(manager.async_activate(ZONE_ID, "custom:a"))
    await first_waits.wait()
    hold = False
    second = hass.async_create_task(manager.async_activate(ZONE_ID, "custom:b"))
    for _ in range(20):
        await asyncio.sleep(0)
    release.set()
    await first
    await second
    # the later start finishes last, so the zone shows it
    assert [palette_id for palette_id, _ in started] == ["custom:a", "custom:b"]


async def test_deleting_palette_mid_activation_does_not_leave_dangling_active_scene(
    hass: HomeAssistant, manager: ScenicZhaManager
) -> None:
    activated = capture_signal(hass, SIGNAL_ZONE_ACTIVATED.format(ZONE_ID))
    reached = asyncio.Event()
    release = asyncio.Event()
    real_start = manager._engine.async_start

    async def _gated_start(*args: Any, **kwargs: Any) -> list[Any]:
        reached.set()
        await release.wait()
        return await real_start(*args, **kwargs)

    with patch.object(manager._engine, "async_start", side_effect=_gated_start):
        task = hass.async_create_task(manager.async_activate(ZONE_ID, "custom:a"))
        await reached.wait()
        manager.async_delete_custom_palette("custom:a")
        release.set()
        await task

    assert manager.zone_record(ZONE_ID).active_key is None
    assert activated == []


async def test_deleting_palette_frees_its_slot_and_removes_its_scene(
    hass: HomeAssistant, manager: ScenicZhaManager, transport: FakeTransport
) -> None:
    await manager.async_activate(ZONE_ID, "custom:a")
    transport.requests.clear()

    manager.async_delete_custom_palette("custom:a")
    await hass.async_block_till_done(wait_background_tasks=True)

    assert manager._cache.slot(ZONE_ID, "custom:a") is None
    assert sorted(transport.requests) == sorted(
        (lamp(n).ieee, CMD_REMOVE_SCENE, remove_scene_payload(0, 0x80)) for n in (1, 2)
    )


async def test_library_and_cache_are_stored(
    hass: HomeAssistant, entry: MockConfigEntry, manager: ScenicZhaManager, hass_storage: dict
) -> None:
    await manager.async_activate(ZONE_ID, "custom:a")
    await manager.async_save()

    data = hass_storage[DOMAIN]["data"]
    # the built-in palettes are not stored
    assert manager.palettes["rolling_hills"].source is PaletteSource.BUILTIN
    assert [p["palette_id"] for p in data["palettes"]] == ["custom:a"]
    assert data["slots"][str(GROUP)]["custom:a"]["scene_id"] == 0x80
    assert set(data["scenes"]) == {lamp(1).ieee, lamp(2).ieee}

    reloaded = await ScenicZhaManager.async_load(hass, entry)
    assert reloaded.palettes == manager.palettes


@pytest.mark.parametrize(
    "lamps", [[lamp(1, LampKind.COLOR), lamp(3, LampKind.COLOR_TEMP, max_mireds=454)]]
)
async def test_color_temp_lamp_without_palette_ct_uses_planckian_kelvin(
    hass: HomeAssistant, manager: ScenicZhaManager, lamps: list[Lamp]
) -> None:
    color_lamp, ct_lamp = lamps
    deep_red = (0.69, 0.30)
    custom = Palette(
        palette_id="custom:red",
        name="Deep Red",
        source=PaletteSource.CUSTOM,
        colors=[PaletteColor(*deep_red, 80.0)],
        speed=0.5,
        color_temperature=None,
    )
    calls = async_mock_service(hass, "light", "turn_on")
    manager.async_update_palettes([custom])
    await manager.async_activate(ZONE_ID, "custom:red")

    by_entity = {call.data["entity_id"]: call.data for call in calls}
    assert by_entity[color_lamp.entity_id]["xy_color"] == deep_red
    assert by_entity[ct_lamp.entity_id] == {
        "entity_id": ct_lamp.entity_id,
        "brightness": by_entity[color_lamp.entity_id]["brightness"],
        ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(454),
        "transition": 0.4,
    }

    calls.clear()
    with patch.object(manager._transport, "settle_transition") as settle:
        await manager.async_preview_palette(ZONE_ID, [PaletteColor(*deep_red, 80.0)])
    auto_ct = {call.data["entity_id"]: call.data for call in calls}[ct_lamp.entity_id]
    assert auto_ct[ATTR_COLOR_TEMP_KELVIN] == color_temperature_mired_to_kelvin(454)
    assert {
        (call.args[0].entity_id, call.kwargs["transition"]) for call in settle.call_args_list
    } == {(color_lamp.entity_id, 0.4), (ct_lamp.entity_id, 0.4)}
    await manager.async_end_preview(ZONE_ID, restore=False)

    calls.clear()
    with patch.object(manager._transport, "settle_transition") as settle:
        await manager._dispatcher.async_set_lamp(
            ct_lamp,
            StaticSceneContent(level=180, mireds=None, xy=deep_red),
            4,
            context=None,
        )
    assert calls[0].data == {
        "entity_id": ct_lamp.entity_id,
        "brightness": 180,
        "transition": 0.4,
        ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(454),
    }
    settle.assert_called_once_with(ct_lamp, transition=0.4)


@pytest.mark.usefixtures("zha")
async def test_new_room_inherits_default_scenes_layout_order(
    hass: HomeAssistant, make_entry: Callable[..., MockConfigEntry]
) -> None:
    custom_default = ["nightlight", "relax", "read"]
    cfg = make_entry(zones=[], options={CONF_DEFAULT_SCENES: custom_default})
    found = ({ZONE_ID: ZoneConfig(group_id=GROUP, entity_id="light.zone_group")}, frozenset())
    with patch(f"{INTEGRATION}.manager.async_find_rooms", return_value=found):
        loaded = await ScenicZhaManager.async_load(hass, cfg)
    assert loaded.dashboard_layouts[ZONE_ID] == {"order": custom_default}


@pytest.mark.usefixtures("zha")
async def test_set_lamp_playing_rechecks_owning_zone(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
) -> None:
    cfg = make_entry(
        zones=[
            {"group_id": gid, "entity_id": slug, "clusters": [], "palettes": ["custom:a"]}
            for gid, slug in ((GROUP, "light.zone_one"), (GROUP_TWO, "light.zone_two"))
        ]
    )
    mgr = await ScenicZhaManager.async_load(hass, cfg)
    mgr.async_update_palettes([palette()])
    l1 = lamp(1)

    await mgr.async_start_lamp_scene(ZONE_ID, l1.entity_id, "custom:a")
    transport.clear()

    # Moved to ZONE_TWO_ID while waiting for ZONE_ID's lock -> retries on owning zone.
    async with mgr._locks[ZONE_ID]:
        task = hass.async_create_task(
            mgr.async_set_playing(ZONE_ID, playing=False, entity_id=l1.entity_id)
        )
        await asyncio.sleep(0)
        mgr._lamp_scenes[l1.ieee] = LampScene(ZONE_TWO_ID, "custom:a")
    await task
    assert mgr.lamp_scenes[l1.ieee] == LampScene(ZONE_TWO_ID, "custom:a", paused=True)
    zone_two_slot = mgr._cache.slot(ZONE_TWO_ID, "custom:a")
    assert zone_two_slot is not None
    assert transport.commands == [
        (l1.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, zone_two_slot))
    ]

    # Cleared while waiting for the owning zone's lock -> raises no_own_scene.
    async with mgr._locks[ZONE_TWO_ID]:
        task = hass.async_create_task(
            mgr.async_set_playing(ZONE_TWO_ID, playing=True, entity_id=l1.entity_id)
        )
        await asyncio.sleep(0)
        mgr._lamp_scenes.pop(l1.ieee)
    with pytest.raises(HomeAssistantError) as err:
        await task
    assert err.value.translation_key == "no_own_scene"
