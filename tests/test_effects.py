"""Native Hue 0xFC03 effects: dispatch, presets, fallbacks, stop lifecycle and persistence."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
import logging
from unittest.mock import patch

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_XY_COLOR,
    ColorMode,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.color import color_temperature_mired_to_kelvin
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.scenic_zha.builtin import HUE_EFFECTS
from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.manager import (
    STORE_KEY_CUSTOM_EFFECTS,
    STORE_KEY_EFFECT_LAMPS,
    STORE_KEY_ZONES,
    ScenicZhaManager,
)
from custom_components.scenic_zha.models import (
    DEFAULT_EFFECT_SPEED,
    ColorTemperature,
    EffectScene,
    EffectSettings,
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSource,
    SceneKind,
    ZoneConfig,
)
from custom_components.scenic_zha.protocol import (
    CLUSTER_HUE_EFFECTS,
    CMD_HUE_EFFECT,
    EFFECT_CANDLE,
    EFFECT_SPARKLE,
    hue_effect_payload,
    hue_stop_effect_payload,
    level_from_percent,
    nearest_planckian_mireds,
)

from .common import (
    GROUP,
    GROUP_TWO,
    INTEGRATION,
    ZONE_ID,
    ZONE_TWO_ID,
    FakeTransport,
    lamp,
    open_manager,
    palette,
    set_palettes,
    stored_data,
)


@pytest.fixture
def lamps() -> list[Lamp]:
    """Realistic zone mix: Hue DYNAMIC + COLOR_TEMP (hue_effects=True) and non-Hue COLOR."""
    return [
        lamp(1),
        lamp(2),
        lamp(3, LampKind.COLOR_TEMP),
        lamp(4, LampKind.COLOR, signify=False, hue_effects=False),
    ]


@pytest.mark.usefixtures("zha")
@pytest.mark.parametrize("lamps", [[lamp(1), lamp(2)]])
async def test_groupcast_and_live_brightness_edit_for_homogeneous_effects(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, lamps: list[Lamp]
) -> None:
    candle = HUE_EFFECTS["candle"]
    expected_level = level_from_percent(candle.default_brightness)
    expected_payload = hue_effect_payload(
        EFFECT_CANDLE,
        brightness=expected_level,
        xy=candle.chips[0].xy,
        speed=candle.default_speed,
    )
    async with open_manager(hass, entry) as manager:
        async with manager._locks[ZONE_ID]:
            outcome = await manager.async_activate_locked(ZONE_ID, "candle")
        assert transport.signify_group_commands == [
            (GROUP, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, expected_payload)
        ]
        assert transport.signify_commands == []
        assert transport.assumed == {
            lamp(1).ieee: expected_level,
            lamp(2).ieee: expected_level,
        }
        assert transport.assumed_colors == {
            lamp(1).ieee: (candle.chips[0].xy, None),
            lamp(2).ieee: (candle.chips[0].xy, None),
        }
        assert outcome.animating == frozenset({lamp(1).entity_id, lamp(2).entity_id})
        record = manager.zone_record(ZONE_ID)
        assert record.active_key == "candle"
        assert record.active_kind is SceneKind.EFFECT
        assert record.dynamic is True
        assert record.speed is None

        for item in lamps:
            hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 180})
        await manager.async_activate(ZONE_ID, "candle", brightness=180)
        assert manager.zone_record(ZONE_ID).brightness == 180
        transport.clear()
        await manager.editor.async_save_zone_scene(
            ZONE_ID, "candle", EffectSettings(brightness=80.0), apply=True
        )
        assert transport.signify_group_commands == [
            (
                GROUP,
                CLUSTER_HUE_EFFECTS,
                CMD_HUE_EFFECT,
                hue_effect_payload(
                    EFFECT_CANDLE,
                    brightness=level_from_percent(80.0),
                    xy=candle.chips[0].xy,
                    speed=candle.default_speed,
                ),
            )
        ]
        assert manager.zone_record(ZONE_ID).brightness is None


async def test_unicast_when_mixed_hue_effects_lamp_kinds(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    color_lamp = lamp(1, LampKind.DYNAMIC, hue_effects=True)
    ct_lamp = lamp(2, LampKind.COLOR_TEMP, hue_effects=True)
    plain_lamp = lamp(3, LampKind.PLAIN, hue_effects=True, max_mireds=None)
    mixed = [color_lamp, ct_lamp, plain_lamp]
    candle = HUE_EFFECTS["candle"]
    level = level_from_percent(candle.default_brightness)

    calls = async_mock_service(hass, "light", "turn_on")
    with patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport):
        async with open_manager(hass, entry) as manager:
            with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=mixed):
                await manager.async_activate(ZONE_ID, "candle")
            assert transport.signify_group_commands == []
            assert transport.signify_commands == [
                (
                    color_lamp.ieee,
                    CLUSTER_HUE_EFFECTS,
                    CMD_HUE_EFFECT,
                    hue_effect_payload(
                        EFFECT_CANDLE,
                        brightness=level,
                        xy=candle.chips[0].xy,
                        speed=candle.default_speed,
                    ),
                ),
                (
                    ct_lamp.ieee,
                    CLUSTER_HUE_EFFECTS,
                    CMD_HUE_EFFECT,
                    hue_effect_payload(EFFECT_CANDLE, brightness=level, speed=candle.default_speed),
                ),
                (
                    plain_lamp.ieee,
                    CLUSTER_HUE_EFFECTS,
                    CMD_HUE_EFFECT,
                    hue_effect_payload(EFFECT_CANDLE, brightness=level, speed=candle.default_speed),
                ),
            ]
            assert transport.assumed_colors == {color_lamp.ieee: (candle.chips[0].xy, None)}

            transport.signify_commands.clear()
            transport.signify_group_commands.clear()
            with patch(
                f"{INTEGRATION}.manager.async_zone_lamps", return_value=[color_lamp, ct_lamp]
            ):
                await manager.async_activate(ZONE_ID, "candle", color_preset=3)
            assert transport.signify_group_commands == [
                (
                    GROUP,
                    CLUSTER_HUE_EFFECTS,
                    CMD_HUE_EFFECT,
                    hue_effect_payload(
                        EFFECT_CANDLE, brightness=level, mireds=500, speed=candle.default_speed
                    ),
                )
            ]
            assert transport.assumed_colors == {
                color_lamp.ieee: (None, 500),
                ct_lamp.ieee: (None, 500),
            }
            assert transport.signify_commands == [
                (color_lamp.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload()),
                (ct_lamp.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload()),
            ]

            transport.clear()
            calls.clear()
            with patch(
                f"{INTEGRATION}.manager.async_zone_lamps", return_value=[color_lamp, ct_lamp]
            ):
                await manager.async_activate(ZONE_ID, "fire")
            assert transport.signify_group_commands == []
            stop = hue_stop_effect_payload()
            assert [cmd[0] for cmd in transport.signify_commands if cmd[3] != stop] == [
                color_lamp.ieee
            ]
            assert [call.data[ATTR_ENTITY_ID] for call in calls] == [ct_lamp.entity_id]


@pytest.mark.usefixtures("zha")
@pytest.mark.parametrize(
    "lamps",
    [
        [
            lamp(1, LampKind.COLOR, signify=False, hue_effects=False),
            lamp(2, LampKind.COLOR_TEMP, signify=False, hue_effects=False),
            lamp(3, LampKind.PLAIN, signify=False, hue_effects=False, max_mireds=None),
            lamp(4, LampKind.ON_OFF, signify=False, hue_effects=False, max_mireds=None),
        ]
    ],
)
async def test_non_hue_effects_fallback_to_static_turn_on(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    lamps: list[Lamp],
) -> None:
    ct = lamps[1]
    calls = async_mock_service(hass, "light", "turn_on")

    async with open_manager(hass, entry) as manager:
        # candle preset 1 (xy) with brightness=0 clamps ZCL to 1, and light.turn_on raises 1 to 2
        await manager.async_activate(ZONE_ID, "candle", brightness=0, transition=1.5)

    assert transport.signify_commands == []
    assert transport.signify_group_commands == []
    # the CT lamp gets the nearest white to the candle colour, as the tracker expects
    candle = HUE_EFFECTS["candle"].chips[0].xy
    mireds = nearest_planckian_mireds(candle, ct.min_mireds, ct.max_mireds)
    kelvin = color_temperature_mired_to_kelvin(mireds)
    assert sorted((call.data for call in calls), key=lambda d: d["entity_id"]) == [
        {
            "entity_id": "light.lamp_01",
            "brightness": 2,
            "xy_color": HUE_EFFECTS["candle"].chips[0].xy,
            "transition": 1.5,
        },
        {
            "entity_id": "light.lamp_02",
            "brightness": 2,
            "color_temp_kelvin": kelvin,
            "transition": 1.5,
        },
        {"entity_id": "light.lamp_03", "brightness": 2, "transition": 1.5},
        {"entity_id": "light.lamp_04"},
    ]
    assert manager.zone_record(ZONE_ID).dynamic is False


@pytest.mark.usefixtures("zha")
async def test_switching_from_effect_stops_effect_lamps_and_rejects_bad_preset(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    async with open_manager(hass, entry, palettes=[palette()]) as manager:
        await manager.async_activate(ZONE_ID, "candle")
        transport.signify_commands.clear()
        transport.signify_group_commands.clear()

        with pytest.raises(HomeAssistantError) as err_info:
            await manager.async_activate(ZONE_ID, "enchant", color_preset=2)
        assert err_info.value.translation_key == "invalid_color_preset"
        assert transport.signify_commands == []
        assert transport.signify_group_commands == []
        assert manager.zone_record(ZONE_ID).active_key == "candle"
        assert lamp(1).ieee in manager._active_effect_lamps

        for next_key in ("custom:a", "relax"):
            await manager.async_activate(ZONE_ID, "candle")
            transport.signify_commands.clear()
            transport.signify_group_commands.clear()

            await manager.async_activate(ZONE_ID, next_key)

            assert transport.signify_commands == [
                (lamp(n).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
                for n in range(1, 4)
            ]
            assert manager._active_effect_lamps == {}


@pytest.mark.usefixtures("zha")
async def test_effect_lamps_persist_across_clear_and_reload(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict,
) -> None:
    async with open_manager(hass, entry) as manager:
        await manager.async_activate(ZONE_ID, "candle")
        manager.async_clear_zone(ZONE_ID)
        assert manager.zone_record(ZONE_ID).active_key is None
        assert set(manager._active_effect_lamps) == {lamp(n).ieee for n in range(1, 4)}
        await manager.async_save()
        saved_lamps = dict(manager._active_effect_lamps)

    assert hass_storage[DOMAIN]["data"][STORE_KEY_EFFECT_LAMPS] == {
        lamp(n).ieee: ZONE_ID for n in range(1, 4)
    }
    async with open_manager(hass, entry) as reloaded:
        assert reloaded._active_effect_lamps == saved_lamps
        transport.signify_commands.clear()
        await reloaded.async_activate(ZONE_ID, "relax")
        assert transport.signify_commands == [
            (lamp(n).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
            for n in range(1, 4)
        ]
        assert reloaded._active_effect_lamps == {}
        await reloaded.async_save()
        assert STORE_KEY_EFFECT_LAMPS not in hass_storage[DOMAIN]["data"]


@pytest.mark.usefixtures("zha")
@pytest.mark.parametrize("lamps", [[lamp(1), lamp(2)]])
async def test_unreachable_lamp_during_stop_logs_warning_untracks_and_continues(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with open_manager(hass, entry) as manager:
        await manager.async_activate(ZONE_ID, "candle")
        transport.signify_commands.clear()
        transport.group_commands.clear()
        transport.unreachable.add(lamp(1).ieee)

        with caplog.at_level(logging.WARNING):
            await manager.async_activate(ZONE_ID, "relax")

    assert any(
        "Could not stop Hue effect" in rec.message and lamp(1).entity_id in rec.message
        for rec in caplog.records
    )
    assert {ieee for ieee, _, _, _ in transport.signify_commands} == {
        lamp(1).ieee,
        lamp(2).ieee,
    }
    assert manager._active_effect_lamps == {}
    assert manager.zone_record(ZONE_ID).active_key == "relax"
    assert manager.zone_record(ZONE_ID).active_kind is SceneKind.STANDARD
    assert transport.group_commands


@pytest.mark.usefixtures("zha")
async def test_effect_zone_restore_ct_report_and_off_clear(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    hass_storage: dict,
) -> None:
    effect_entry = make_entry(palettes=[], effects=["candle", "sparkle"])
    hass_storage[DOMAIN] = stored_data(
        {
            "palettes": [],
            STORE_KEY_ZONES: {ZONE_ID: {"active_key": "candle", "active_kind": "effect"}},
            STORE_KEY_EFFECT_LAMPS: {lamp(n).ieee: ZONE_ID for n in range(1, 4)},
        }
    )
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 120})
    async with open_manager(hass, effect_entry, restore=True) as manager:
        assert manager.tracker.expected_on(ZONE_ID) == {lamp(n).entity_id for n in range(1, 5)}
        for attributes in (
            {ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.5, 0.4)},
            {ATTR_COLOR_MODE: ColorMode.COLOR_TEMP, ATTR_COLOR_TEMP_KELVIN: 2700},
        ):
            hass.states.async_set(lamp(1).entity_id, STATE_ON, attributes)
            await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key == "candle"

        for n in range(1, 5):
            hass.states.async_set(lamp(n).entity_id, STATE_OFF)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key is None


@pytest.mark.usefixtures("zha", "group_device")
@pytest.mark.parametrize("lamps", [[lamp(1), lamp(2)]])
async def test_zone_effect_settings_and_color_preset_overrides(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
) -> None:
    custom_xy = (0.3127, 0.329)
    custom_entry = make_entry(
        palettes=[],
        effects=["candle", "candle:2", "sparkle", "sparkle:4"],
        effect_settings={
            "candle:2": {"xy": list(custom_xy), "speed": 0.35, "brightness": 40},
            "sparkle:4": {"speed": 0.25},
        },
    )
    assert await hass.config_entries.async_setup(custom_entry.entry_id)
    await hass.async_block_till_done()

    # scene.turn_on on sparkle:4 uses mireds=153 and saved speed 0.25.
    await hass.services.async_call(
        "scene",
        "turn_on",
        {ATTR_ENTITY_ID: "scene.zone_group_sparkle_cool_white"},
        blocking=True,
    )
    sparkle = HUE_EFFECTS["sparkle"]
    level = level_from_percent(sparkle.default_brightness)
    assert transport.signify_group_commands == [
        (
            GROUP,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(EFFECT_SPARKLE, brightness=level, mireds=153, speed=0.25),
        )
    ]

    # Explicit color_preset=4 on bare sparkle remaps active_key to offered sparkle:4.
    transport.signify_group_commands.clear()
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: "scene.zone_group_sparkle", "color_preset": 4},
        blocking=True,
    )
    assert custom_entry.runtime_data.zone_record(ZONE_ID).active_key == "sparkle:4"

    # Unoffered color_preset=2 on sparkle keeps active_key="sparkle" and sends chip 2.
    transport.signify_group_commands.clear()
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {
            ATTR_ENTITY_ID: "scene.zone_group_sparkle",
            "color_preset": 2,
            "speed": 0.8,
            "brightness": 150,
            "transition": 2.0,
        },
        blocking=True,
    )
    assert custom_entry.runtime_data.zone_record(ZONE_ID).active_key == "sparkle"
    assert transport.signify_group_commands == [
        (
            GROUP,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(
                EFFECT_SPARKLE,
                brightness=150,
                xy=sparkle.chips[1].xy,
                transition=20,
                speed=0.8,
            ),
        )
    ]

    # Offered candle:2 honors the room colour/brightness/speed override.
    transport.clear()
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: "scene.zone_group_candle", "color_preset": 2},
        blocking=True,
    )
    assert custom_entry.runtime_data.zone_record(ZONE_ID).active_key == "candle:2"
    assert transport.signify_group_commands == [
        (
            GROUP,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(
                EFFECT_CANDLE,
                brightness=level_from_percent(40),
                xy=custom_xy,
                speed=0.35,
            ),
        )
    ]


def test_zone_config_effect_settings_roundtrip_and_defensive_parsing() -> None:
    plain = ZoneConfig(group_id=GROUP, entity_id="light.zone_group", effects=["candle"])
    assert "effect_settings" not in plain.to_dict()

    configured = ZoneConfig(
        group_id=GROUP,
        entity_id="light.zone_group",
        effects=["candle:3"],
        effect_settings={"candle:3": EffectSettings(speed=0.3)},
    )
    assert configured.to_dict()["effect_settings"] == {"candle:3": {"speed": 0.3}}

    parsed = ZoneConfig.from_dict(
        {
            "group_id": GROUP,
            "entity_id": "light.zone_group",
            "effects": ["candle", "fire", "fire:2"],
            "effect_settings": {
                "candle": {"speed": 0.75},
                "fire": {"speed": None},
                "fire:2": {"color_preset": 2, "speed": 0.4},
                "unknown_effect": {"speed": 0.2},
                "cosmos": {"speed": 1.5},
                "opal": {"speed": float("nan")},
                "prism": "not-a-dict",
            },
        }
    )
    assert parsed.effect_settings == {
        "candle": EffectSettings(speed=0.75),
        "fire:2": EffectSettings(speed=0.4),
    }


@pytest.mark.usefixtures("zha")
@pytest.mark.parametrize("lamps", [[lamp(1), lamp(2)]])
async def test_custom_effect_persistence_brightness_preset_reject_and_preview_stop(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
    hass_storage: dict,
    lamps: list[Lamp],
) -> None:
    custom = EffectScene(
        key="effect:custom1",
        base="fire",
        xy=(0.2, 0.7),
        brightness=40.0,
        speed=0.65,
        name="Emerald fire",
        preset=1,
        source=PaletteSource.CUSTOM,
    )
    hass_storage[DOMAIN] = stored_data(
        {"palettes": [], STORE_KEY_CUSTOM_EFFECTS: [custom.to_dict()]}
    )
    test_entry = make_entry(palettes=[], effects=["effect:custom1", "candle"])
    async with open_manager(hass, test_entry) as manager:
        assert manager.effects["effect:custom1"] == custom
        for item in lamps:
            hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

        with pytest.raises(HomeAssistantError):
            await manager.async_activate(ZONE_ID, "effect:custom1", color_preset=2)

        transport.clear()
        await manager.async_activate(ZONE_ID, "effect:custom1")
        expected_level = level_from_percent(40.0)
        assert transport.signify_group_commands == [
            (
                GROUP,
                CLUSTER_HUE_EFFECTS,
                CMD_HUE_EFFECT,
                hue_effect_payload(
                    HUE_EFFECTS["fire"].effect_id,
                    brightness=expected_level,
                    xy=(0.2, 0.7),
                    speed=0.65,
                ),
            )
        ]

        manager.async_clear_zone(ZONE_ID)
        transport.clear()
        preview = EffectScene(
            key="_preview_effect",
            base="candle",
            mireds=500,
            brightness=50.0,
            speed=0.3,
            name="Preview",
            source=PaletteSource.CUSTOM,
        )
        await manager.previews.async_preview_effect(ZONE_ID, preview)
        assert all(item.ieee in manager._active_effect_lamps for item in lamps)
        transport.clear()
        await manager.previews.async_end_preview(ZONE_ID, restore=True)
        stop = hue_stop_effect_payload()
        assert (
            lamp(1).ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            stop,
        ) in transport.signify_commands
        assert (
            lamp(2).ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            stop,
        ) in transport.signify_commands
        assert not any(item.ieee in manager._active_effect_lamps for item in lamps)


@pytest.mark.usefixtures("zha")
@pytest.mark.parametrize(
    "lamps",
    [
        [
            lamp(1, LampKind.COLOR_TEMP, min_mireds=50, max_mireds=1000),
            lamp(2, LampKind.COLOR_TEMP, min_mireds=153, max_mireds=500),
        ]
    ],
)
async def test_wide_temp_palette_clamps_on_classic_ct_lamp(
    hass: HomeAssistant, entry: MockConfigEntry, lamps: list[Lamp]
) -> None:
    wide, classic = lamps
    calls = async_mock_service(hass, "light", "turn_on")
    async with open_manager(hass, entry) as manager:
        for mirek, expected_wide, expected_classic in (
            (1000, 1000, 2000),
            (50, 20000, 6535),
        ):
            calls.clear()
            custom = Palette(
                palette_id="custom:wide_ct",
                name="Wide White",
                source=PaletteSource.CUSTOM,
                colors=[PaletteColor(x=0.3127, y=0.3290, brightness=50.0)],
                speed=DEFAULT_EFFECT_SPEED,
                color_temperature=ColorTemperature(mirek=mirek, brightness=50.0),
            )
            set_palettes(manager, [custom])
            await manager.async_activate(ZONE_ID, custom.palette_id)
            by_entity = {call.data[ATTR_ENTITY_ID]: call.data for call in calls}
            assert by_entity[wide.entity_id][ATTR_COLOR_TEMP_KELVIN] == expected_wide
            assert by_entity[classic.entity_id][ATTR_COLOR_TEMP_KELVIN] == expected_classic


@asynccontextmanager
async def _nested_manager(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
) -> AsyncIterator[tuple[ScenicZhaManager, Lamp, Lamp]]:
    l1, l2 = lamp(1), lamp(2)
    cfg = make_entry(
        zones=[
            {
                "group_id": gid,
                "entity_id": f"light.{slug}",
                "clusters": [],
                "standard_scenes": ["relax"],
                "effects": ["candle"],
                "palettes": [],
            }
            for gid, slug in ((GROUP, "zone_group"), (GROUP_TWO, "zone_two"))
        ]
    )
    by_group = {GROUP: [l1, l2], GROUP_TWO: [l2]}
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps",
        side_effect=lambda _hass, zone, **_kw: by_group[zone.group_id or 0],
    ):
        async with open_manager(hass, cfg) as manager:
            yield manager, l1, l2


@pytest.mark.usefixtures("zha")
async def test_nested_effect_reapply_failure_and_preview_overlap(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
) -> None:
    async with _nested_manager(hass, make_entry) as (manager, l1, l2):
        hass.states.async_set(l1.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 66})
        hass.states.async_set(l2.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 66})
        await manager.async_activate(ZONE_ID, "candle")
        assert manager.zone_record(ZONE_TWO_ID).active_key == "candle"
        with (
            patch.object(transport, "async_group_command", side_effect=TransportError("down")),
            pytest.raises(HomeAssistantError),
        ):
            await manager.async_activate(ZONE_TWO_ID, "relax")
        assert manager.zone_record(ZONE_TWO_ID).active_key is None
        assert manager.zone_record(ZONE_ID).active_key == "candle"
        assert l1.ieee in manager._active_effect_lamps
        assert l2.ieee not in manager._active_effect_lamps

        await manager.async_activate(ZONE_ID, "candle")
        assert manager.zone_record(ZONE_TWO_ID).active_key == "candle"
        hass.states.async_set(l2.entity_id, STATE_OFF)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_TWO_ID).active_key is None
        transport.clear()
        await manager.editor.async_save_zone_scene(
            ZONE_ID, "candle", EffectSettings(speed=0.3), apply=True
        )
        assert manager.zone_record(ZONE_TWO_ID).active_key is None
        assert {ieee for ieee, _, _, _ in transport.signify_commands} == {l1.ieee}

        hass.states.async_set(l2.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 66})
        await manager.async_activate(ZONE_ID, "relax")
        assert manager.zone_record(ZONE_TWO_ID).active_key == "relax"
        preview = EffectScene(
            key="_preview_effect",
            base="candle",
            mireds=500,
            brightness=50.0,
            speed=0.3,
            name="Preview",
            source=PaletteSource.CUSTOM,
        )
        await manager.previews.async_preview_effect(ZONE_ID, preview)
        assert manager.zone_record(ZONE_TWO_ID).active_key is None
        assert {l1.ieee, l2.ieee} <= manager._active_effect_lamps.keys()

        transport.clear()
        await manager.previews.async_preview_palette(ZONE_ID, [PaletteColor(0.5, 0.4, 80.0)])
        stop = hue_stop_effect_payload()
        assert transport.signify_commands == [
            (l1.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, stop),
            (l2.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, stop),
        ]
        assert not ({l1.ieee, l2.ieee} & manager._active_effect_lamps.keys())
