"""Native Hue 0xFC03 effects: dispatch, presets, fallbacks, stop lifecycle and persistence."""

from collections.abc import Callable
from datetime import timedelta
import logging
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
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

from custom_components.zha_scenes.builtin import HUE_EFFECTS
from custom_components.zha_scenes.const import CONF_ZONES, DOMAIN
from custom_components.zha_scenes.manager import (
    STORE_KEY_CUSTOM_EFFECTS,
    STORE_KEY_EFFECT_LAMPS,
    STORE_KEY_ZONES,
    ZhaScenesManager,
)
from custom_components.zha_scenes.models import (
    DEFAULT_EFFECT_SPEED,
    EffectScene,
    EffectSettings,
    Lamp,
    LampKind,
    PaletteSource,
    SceneKind,
    ZoneConfig,
)
from custom_components.zha_scenes.protocol import (
    CLUSTER_HUE_EFFECTS,
    CMD_HUE_EFFECT,
    EFFECT_CANDLE,
    EFFECT_SPARKLE,
    hue_effect_payload,
    hue_stop_effect_payload,
    level_from_percent,
)

from .common import FakeTransport, lamp, open_zone_flow, palette
from .conftest import GROUP, INTEGRATION, ZONE_ID


@pytest.fixture
def lamps() -> list[Lamp]:
    """Realistic zone mix: Hue DYNAMIC + COLOR_TEMP (hue_effects=True) and non-Hue COLOR."""
    return [
        lamp(1),
        lamp(2),
        lamp(3, LampKind.COLOR_TEMP),
        lamp(4, LampKind.COLOR, signify=False, hue_effects=False),
    ]


async def test_groupcast_when_homogeneous_hue_effects_lamps(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    zone_lamps = [lamp(1), lamp(2)]
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=zone_lamps),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        async with manager._locks[ZONE_ID]:
            outcome = await manager._async_activate_locked(ZONE_ID, "candle")

    candle = HUE_EFFECTS["candle"]
    assert candle.default_speed == DEFAULT_EFFECT_SPEED == 0.5
    expected_level = level_from_percent(candle.default_brightness)
    expected_payload = hue_effect_payload(
        EFFECT_CANDLE,
        brightness=expected_level,
        xy=candle.chips[0].xy,
        speed=candle.default_speed,
    )
    # _STATE_EFFECT_SPEED (0x0080) is included by default with byte 0x80 (~0.5)
    assert int.from_bytes(expected_payload[:2], "little") & 0x0080
    assert expected_payload[-1] == 0x80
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


async def test_unicast_when_mixed_hue_effects_lamp_kinds(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    color_lamp = lamp(1, LampKind.DYNAMIC, hue_effects=True)
    ct_lamp = lamp(2, LampKind.COLOR_TEMP, hue_effects=True)
    plain_lamp = lamp(3, LampKind.PLAIN, hue_effects=True, max_mireds=None)
    mixed = [color_lamp, ct_lamp, plain_lamp]
    candle = HUE_EFFECTS["candle"]
    level = level_from_percent(candle.default_brightness)

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=mixed),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        # preset 1 is xy-only: DYNAMIC gets xy, COLOR_TEMP and PLAIN omit colour -> unicast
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

    # preset 3 is mireds=500: with DYNAMIC + COLOR_TEMP only, both take mireds -> one groupcast
    transport.signify_commands.clear()
    transport.signify_group_commands.clear()
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[color_lamp, ct_lamp]),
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
    # stop unicasts ran for the two lamps before the new groupcast
    assert transport.assumed_colors == {
        color_lamp.ieee: (None, 500),
        ct_lamp.ieee: (None, 500),
    }
    assert transport.signify_commands == [
        (color_lamp.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload()),
        (ct_lamp.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload()),
    ]


async def test_non_hue_effects_fallback_to_static_turn_on(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    color = lamp(1, LampKind.COLOR, signify=False, hue_effects=False)
    ct = lamp(2, LampKind.COLOR_TEMP, signify=False, hue_effects=False)
    plain = lamp(3, LampKind.PLAIN, signify=False, hue_effects=False, max_mireds=None)
    relay = lamp(4, LampKind.ON_OFF, signify=False, hue_effects=False, max_mireds=None)
    fallback_lamps = [color, ct, plain, relay]
    calls = async_mock_service(hass, "light", "turn_on")

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=fallback_lamps),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        # candle preset 1 (xy) with brightness=0 clamps ZCL to 1, and light.turn_on raises 1 to 2
        await manager.async_activate(ZONE_ID, "candle", brightness=0, transition=1.5)

    assert transport.signify_commands == []
    assert transport.signify_group_commands == []
    assert sorted((call.data for call in calls), key=lambda d: d["entity_id"]) == [
        {
            "entity_id": "light.lamp_01",
            "brightness": 2,
            "xy_color": HUE_EFFECTS["candle"].chips[0].xy,
            "transition": 1.5,
        },
        {"entity_id": "light.lamp_02", "brightness": 2, "transition": 1.5},
        {"entity_id": "light.lamp_03", "brightness": 2, "transition": 1.5},
        {"entity_id": "light.lamp_04"},
    ]
    assert manager.zone_record(ZONE_ID).dynamic is False


@pytest.mark.usefixtures("zha")
async def test_invalid_color_preset_does_not_stop_running_effect(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "candle")
    transport.signify_commands.clear()
    transport.signify_group_commands.clear()

    # enchant has only 1 chip: color_preset=2 must raise before _before_dispatch stops candle
    with pytest.raises(HomeAssistantError) as err_info:
        await manager.async_activate(ZONE_ID, "enchant", color_preset=2)
    assert err_info.value.translation_key == "invalid_color_preset"
    assert transport.signify_commands == []
    assert transport.signify_group_commands == []
    assert manager.zone_record(ZONE_ID).active_key == "candle"
    assert lamp(1).ieee in manager._active_effect_lamps


@pytest.mark.usefixtures("zha")
async def test_switching_from_effect_stops_effect_lamps_before_new_scene(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
    async_mock_service(hass, "light", "turn_on")

    # lamps 1 to 3 run the effect; lamp 4 has no Hue effects and was set statically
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
    manager = await ZhaScenesManager.async_load(hass, entry)
    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "candle")

    # clearing the zone record leaves the effect lamps tracked because nothing stopped them
    manager.async_clear_zone(ZONE_ID)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert set(manager._active_effect_lamps) == {lamp(n).ieee for n in range(1, 4)}

    await manager.async_save()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_EFFECT_LAMPS] == {
        lamp(n).ieee: ZONE_ID for n in range(1, 4)
    }

    reloaded = await ZhaScenesManager.async_load(hass, entry)
    assert reloaded._active_effect_lamps == manager._active_effect_lamps
    transport.signify_commands.clear()

    await reloaded.async_activate(ZONE_ID, "relax")
    assert transport.signify_commands == [
        (lamp(n).ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
        for n in range(1, 4)
    ]
    assert reloaded._active_effect_lamps == {}
    await reloaded.async_save()
    assert STORE_KEY_EFFECT_LAMPS not in hass_storage[DOMAIN]["data"]


async def test_unreachable_lamp_during_stop_logs_warning_untracks_and_continues(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    caplog: pytest.LogCaptureFixture,
) -> None:
    zone_lamps = [lamp(1), lamp(2)]
    async_mock_service(hass, "light", "turn_on")
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=zone_lamps),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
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
async def test_animating_effect_lamp_color_temp_does_not_clear_zone(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    async_mock_service(hass, "light", "turn_on")
    for n in range(1, 5):
        hass.states.async_set(
            lamp(n).entity_id,
            STATE_ON,
            {ATTR_BRIGHTNESS: 254, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
        )

    # animating Hue effect permits XY -> COLOR_TEMP transitions on animating lamps
    await manager.async_activate(ZONE_ID, "sparkle", color_preset=1)
    freezer.tick(timedelta(seconds=5))
    hass.states.async_set(
        lamp(1).entity_id,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 254,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(370),
        },
    )
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "sparkle"


@pytest.mark.usefixtures("zha", "group_device")
async def test_effect_zone_restore_and_off_clear(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    hass_storage: dict,
) -> None:
    effect_entry = make_entry(palettes=[], effects=["candle"])
    hass_storage[DOMAIN] = {
        "version": 1,
        "minor_version": 2,
        "key": DOMAIN,
        "data": {
            "palettes": [],
            STORE_KEY_ZONES: {ZONE_ID: {"active_key": "candle", "active_kind": "effect"}},
            STORE_KEY_EFFECT_LAMPS: {lamp(n).ieee: ZONE_ID for n in range(1, 4)},
        },
    }
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 120})
    assert await hass.config_entries.async_setup(effect_entry.entry_id)
    await hass.async_block_till_done()

    manager = effect_entry.runtime_data
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.allow_animating_color_temp is True
    assert state.expected_on_entities == {lamp(n).entity_id for n in range(1, 5)}

    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_OFF)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


@pytest.mark.usefixtures("zha", "group_device")
async def test_zone_effect_settings_used_by_default_activations_and_overridable(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
) -> None:
    """Saved per-zone speed & preset variants apply by default and yield to explicit overrides."""
    zone_lamps = [lamp(1), lamp(2)]
    custom_entry = make_entry(
        palettes=[],
        effects=["sparkle", "sparkle:4"],
        effect_settings={"sparkle:4": {"speed": 0.25}},
    )
    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=zone_lamps):
        assert await hass.config_entries.async_setup(custom_entry.entry_id)
        await hass.async_block_till_done()
        async_mock_service(hass, "light", "turn_on")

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
            {
                ATTR_ENTITY_ID: "scene.zone_group_sparkle",
                "color_preset": 4,
            },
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


def test_zone_config_effect_settings_roundtrip_and_defensive_parsing() -> None:
    """ZoneConfig serializes non-default speed-only effect settings and ignores malformed data."""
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


@pytest.mark.usefixtures("zha", "group_device")
async def test_legacy_color_preset_migrates_once_on_load(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
) -> None:
    """Legacy effect_settings[base].color_preset >= 2 converts into base:N on setup."""
    legacy_entry = make_entry(
        palettes=[],
        effects=["fire"],
        effect_settings={"fire": {"color_preset": 2, "speed": 0.35}},
    )
    assert await hass.config_entries.async_setup(legacy_entry.entry_id)
    await hass.async_block_till_done()
    manager: ZhaScenesManager = legacy_entry.runtime_data
    zone = manager.zones[ZONE_ID]
    assert zone.effects == ["fire", "fire:2"]
    assert zone.effect_settings == {
        "fire": EffectSettings(speed=0.35),
        "fire:2": EffectSettings(speed=0.35),
    }
    persisted = legacy_entry.options[CONF_ZONES][0]
    assert persisted["effects"] == ["fire", "fire:2"]
    assert persisted["effect_settings"] == {
        "fire": {"speed": 0.35},
        "fire:2": {"speed": 0.35},
    }


@pytest.mark.usefixtures("zha", "group_device")
async def test_effect_settings_pruned_when_effect_removed_in_set_zone_scenes_and_options_flow(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
) -> None:
    """Removing an effect preset prunes saved effect_settings in both WS and options flow paths."""
    test_entry = make_entry(
        palettes=[],
        effects=["candle", "fire:2"],
        effect_settings={
            "candle": {"speed": 0.4},
            "fire:2": {"speed": 0.7},
        },
    )
    assert await hass.config_entries.async_setup(test_entry.entry_id)
    await hass.async_block_till_done()
    manager: ZhaScenesManager = test_entry.runtime_data

    await manager.async_set_zone_scenes(ZONE_ID, ["fire:2", "relax"])
    assert set(manager.zones[ZONE_ID].effect_settings) == {"fire:2"}

    # Remove remaining effect via config flow zone_scenes step and save options flow.
    flow = await open_zone_flow(hass, test_entry, "zone_scenes")
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"scenes": ["relax"]})
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"next_step_id": "save"}
    )
    await hass.async_block_till_done()
    assert test_entry.runtime_data.zones[ZONE_ID].effect_settings == {}
    assert "effect_settings" not in test_entry.options[CONF_ZONES][0]


@pytest.mark.usefixtures("zha", "group_device")
async def test_save_effect_settings_validation_tolerance_and_brightness_helpers(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
) -> None:
    """Direct calls validate speed ranges and abs_tol=1e-4 default speed."""
    test_entry = make_entry(palettes=[], effects=["candle", "underwater"])
    assert await hass.config_entries.async_setup(test_entry.entry_id)
    await hass.async_block_till_done()
    manager: ZhaScenesManager = test_entry.runtime_data

    for bad_speed in (True, 1.5, -0.1):
        with pytest.raises(ValueError, match="Invalid speed"):
            await manager.async_save_effect_settings(ZONE_ID, "candle", speed=bad_speed)

    saved = await manager.async_save_effect_settings(ZONE_ID, "candle", speed=0.50005)
    assert saved == EffectSettings(speed=None)
    assert "effect_settings" not in test_entry.options[CONF_ZONES][0]

    # Underwater default 0.5 equals max_speed 0.5 -> stays default (no override saved).
    uw_saved = await manager.async_save_effect_settings(ZONE_ID, "underwater", speed=0.5)
    assert uw_saved == EffectSettings(speed=None)


@pytest.mark.usefixtures("zha", "group_device")
async def test_custom_effect_persistence_brightness_preset_reject_and_preview_stop(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
    hass_storage: dict,
) -> None:
    """Custom effects persist, keep custom brightness, reject presets, and stop on end_preview."""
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
    hass_storage[DOMAIN] = {
        "version": 1,
        "minor_version": 2,
        "key": DOMAIN,
        "data": {
            "palettes": [],
            STORE_KEY_CUSTOM_EFFECTS: [custom.to_dict()],
        },
    }
    test_entry = make_entry(palettes=[], effects=["effect:custom1", "candle"])
    zone_lamps = [lamp(1), lamp(2)]
    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=zone_lamps):
        assert await hass.config_entries.async_setup(test_entry.entry_id)
        await hass.async_block_till_done()
        async_mock_service(hass, "light", "turn_on")
        manager: ZhaScenesManager = test_entry.runtime_data
        assert manager.effects["effect:custom1"] == custom

        for item in zone_lamps:
            hass.states.async_set(item.entity_id, STATE_ON, {ATTR_BRIGHTNESS: 200})

        # Custom effect rejects explicit color_preset.
        with pytest.raises(HomeAssistantError):
            await manager.async_activate(ZONE_ID, "effect:custom1", color_preset=2)

        # Activation uses custom brightness (40%) and speed (0.65).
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

        # Previewing another effect stops tracked 0xFC03 lamps on end_preview(restore=True).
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
        await manager.async_preview_effect(ZONE_ID, preview)
        assert all(item.ieee in manager._active_effect_lamps for item in zone_lamps)
        transport.clear()
        await manager.async_end_preview(ZONE_ID, restore=True)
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
        assert not any(item.ieee in manager._active_effect_lamps for item in zone_lamps)
