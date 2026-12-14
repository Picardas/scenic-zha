"""Native Hue 0xFC03 effects: dispatch, presets, fallbacks, stop lifecycle and persistence."""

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
    STORE_KEY_EFFECT_LAMPS,
    STORE_KEY_ZONES,
    ZhaScenesManager,
)
from custom_components.zha_scenes.models import (
    Lamp,
    LampKind,
    SceneKind,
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

from .common import FakeTransport, lamp, palette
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


def _make_entry(hass: HomeAssistant, zones: list[dict[str, object]]) -> MockConfigEntry:
    """Create and register a config entry with the given zone dicts."""
    entry = MockConfigEntry(domain=DOMAIN, options={CONF_ZONES: zones})
    entry.add_to_hass(hass)
    return entry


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
    expected_level = level_from_percent(candle.default_brightness)
    expected_payload = hue_effect_payload(
        EFFECT_CANDLE, brightness=expected_level, xy=candle.chips[0].xy
    )
    assert transport.signify_group_commands == [
        (GROUP, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, expected_payload)
    ]
    assert transport.signify_commands == []
    assert transport.assumed == {
        lamp(1).ieee: expected_level,
        lamp(2).ieee: expected_level,
    }
    assert outcome.animating == frozenset({lamp(1).entity_id, lamp(2).entity_id})
    assert outcome.expected_levels(zone_lamps, None) == {
        lamp(1).entity_id: expected_level,
        lamp(2).entity_id: expected_level,
    }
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
            hue_effect_payload(EFFECT_CANDLE, brightness=level, xy=candle.chips[0].xy),
        ),
        (
            ct_lamp.ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(EFFECT_CANDLE, brightness=level),
        ),
        (
            plain_lamp.ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(EFFECT_CANDLE, brightness=level),
        ),
    ]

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
            hue_effect_payload(EFFECT_CANDLE, brightness=level, mireds=500),
        )
    ]
    # stop unicasts ran for the two lamps before the new groupcast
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


@pytest.mark.usefixtures("zha", "group_device")
async def test_activate_service_with_color_preset(
    hass: HomeAssistant, transport: FakeTransport
) -> None:
    effect_entry = _make_entry(
        hass,
        [
            {
                "group_id": GROUP,
                "entity_id": "light.zone_group",
                "effects": ["sparkle", "enchant"],
            }
        ],
    )
    assert await hass.config_entries.async_setup(effect_entry.entry_id)
    await hass.async_block_till_done()
    async_mock_service(hass, "light", "turn_on")

    # preset 4 of sparkle is mireds=153
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {
            ATTR_ENTITY_ID: "scene.zone_group_sparkle",
            "color_preset": 4,
            "speed": 0.4,
            "brightness": 150,
            "transition": 2.0,
        },
        blocking=True,
    )
    assert transport.signify_group_commands == [
        (
            GROUP,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(
                EFFECT_SPARKLE,
                brightness=150,
                mireds=153,
                transition=20,
                speed=0.4,
            ),
        )
    ]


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
    hass_storage: dict,
) -> None:
    effect_entry = _make_entry(
        hass,
        [{"group_id": GROUP, "entity_id": "light.zone_group", "effects": ["candle"]}],
    )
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
