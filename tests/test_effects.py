"""Native Hue 0xFC03 effects: dispatch, presets, fallbacks, stop lifecycle and persistence."""

from datetime import timedelta
import logging
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_XY_COLOR,
    ColorMode,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util.color import color_temperature_mired_to_kelvin
import probatio
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_mock_service,
    get_schema_suggested_value,
)

from custom_components.zha_scenes.builtin import HUE_EFFECTS
from custom_components.zha_scenes.const import CONF_ZONES, DOMAIN, SIGNAL_ZONE_CLEARED
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.manager import (
    STORE_KEY_EFFECT_LAMPS,
    STORE_KEY_ZONES,
    OfferedScene,
    ZhaScenesManager,
)
from custom_components.zha_scenes.models import (
    ActivationSource,
    CapturedScene,
    Lamp,
    LampKind,
    LampState,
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


async def test_single_light_zone_unicasts_effect(
    hass: HomeAssistant, transport: FakeTransport
) -> None:
    single = lamp(1)
    single_entry = _make_entry(
        hass,
        [
            {
                "group_id": None,
                "entity_id": "light.lamp_01",
                "ieee": single.ieee,
                "effects": ["candle"],
            }
        ],
    )
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[single]),
    ):
        manager = await ZhaScenesManager.async_load(hass, single_entry)
        await manager.async_activate(single.ieee, "candle")

    candle = HUE_EFFECTS["candle"]
    level = level_from_percent(candle.default_brightness)
    assert transport.signify_group_commands == []
    assert transport.signify_commands == [
        (
            single.ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(EFFECT_CANDLE, brightness=level, xy=candle.chips[0].xy),
        )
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

    # sparkle preset 1 (mireds=370) sends colour temperature to COLOR and COLOR_TEMP fallbacks
    calls.clear()
    kelvin = color_temperature_mired_to_kelvin(370)
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=fallback_lamps),
    ):
        await manager.async_activate(ZONE_ID, "sparkle", color_preset=1)

    assert sorted((call.data for call in calls), key=lambda d: d["entity_id"]) == [
        {"entity_id": "light.lamp_01", "brightness": 254, "color_temp_kelvin": kelvin},
        {"entity_id": "light.lamp_02", "brightness": 254, "color_temp_kelvin": kelvin},
        {"entity_id": "light.lamp_03", "brightness": 254},
        {"entity_id": "light.lamp_04"},
    ]


@pytest.mark.usefixtures("zha", "group_device")
async def test_color_preset_service_and_validation(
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

    # integral float (such as an input_number template value) is accepted as preset 1
    transport.signify_group_commands.clear()
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: "scene.zone_group_sparkle", "color_preset": 1.0},
        blocking=True,
    )
    assert transport.signify_group_commands == [
        (
            GROUP,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_effect_payload(EFFECT_SPARKLE, brightness=254, mireds=370),
        )
    ]

    # out-of-range, non-integer float and bool values fail probatio validation
    for bad_preset in (0, 5, 1.9, True):
        with pytest.raises(probatio.Invalid):
            await hass.services.async_call(
                DOMAIN,
                "activate",
                {ATTR_ENTITY_ID: "scene.zone_group_sparkle", "color_preset": bad_preset},
                blocking=True,
            )


@pytest.mark.usefixtures("zha")
async def test_invalid_color_preset_and_unknown_key_do_not_stop_running_effect(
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

    # unknown key must also raise before stopping running effects
    with pytest.raises(KeyError, match="no_such_scene"):
        await manager.async_activate(ZONE_ID, "no_such_scene")
    assert transport.signify_commands == []
    assert manager.zone_record(ZONE_ID).active_key == "candle"
    assert lamp(1).ieee in manager._active_effect_lamps


async def test_speed_omitted_by_default_vs_explicit(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    zone_lamps = [lamp(1)]
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=zone_lamps),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        await manager.async_activate(ZONE_ID, "candle")
        default_payload = transport.signify_group_commands[-1][3]
        assert manager.zone_record(ZONE_ID).speed is None

        await manager.async_activate(ZONE_ID, "candle", speed=0.5)
        explicit_payload = transport.signify_group_commands[-1][3]
        assert manager.zone_record(ZONE_ID).speed == 0.5

    # explicit speed adds exactly 1 byte and sets the 0x0080 speed flag
    assert len(explicit_payload) == len(default_payload) + 1
    assert int.from_bytes(default_payload[:2], "little") & 0x0080 == 0
    assert int.from_bytes(explicit_payload[:2], "little") & 0x0080 == 0x0080


@pytest.mark.usefixtures("zha")
async def test_switching_from_effect_stops_effect_lamps_before_new_scene(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
    manager.zones[ZONE_ID].captured_scenes.append(
        CapturedScene("captured:1", "Saved", 0x20, {lamp(1).ieee: LampState(on=True, level=120)})
    )
    async_mock_service(hass, "light", "turn_on")

    # realistic fixture mix: lamp(1) & lamp(2) DYNAMIC, lamp(3) COLOR_TEMP (all hue_effects=True),
    # lamp(4) non-Hue COLOR (hue_effects=False, static fallback only)
    for next_key in ("custom:a", "relax", "captured:1"):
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


@pytest.mark.usefixtures("zha")
async def test_transport_error_after_stop_clears_effect_zone_record(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "candle")
    transport.signify_commands.clear()

    # palette dispatch fails after _before_dispatch already stopped candle
    transport.async_start_dynamic = AsyncMock(side_effect=TransportError("down"))  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await manager.async_activate(ZONE_ID, "custom:a")

    assert len(transport.signify_commands) == 3
    assert manager._active_effect_lamps == {}
    record = manager.zone_record(ZONE_ID)
    assert record.active_key is None
    assert record.active_kind is None
    assert record.previous_key == "candle"


async def test_overlapping_zone_stealing_all_effect_lamps_clears_other_zone(
    hass: HomeAssistant, transport: FakeTransport
) -> None:
    lamp1, lamp2 = lamp(1), lamp(2)
    group_a, group_b, group_c = 0x1001, 0x1002, 0x1003
    zone_map = {
        str(group_a): [lamp1, lamp2],
        str(group_b): [lamp1],
        str(group_c): [lamp2],
    }
    multi_entry = _make_entry(
        hass,
        [
            {"group_id": group_a, "entity_id": "light.zone_a", "effects": ["candle"]},
            {"group_id": group_b, "entity_id": "light.zone_b"},
            {"group_id": group_c, "entity_id": "light.zone_c"},
        ],
    )
    async_mock_service(hass, "light", "turn_on")

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=lambda _hass, zone, **_kw: zone_map[zone.zone_id],
        ),
    ):
        manager = await ZhaScenesManager.async_load(hass, multi_entry)
        await manager.async_activate(str(group_a), "candle")
        assert manager.zone_record(str(group_a)).active_key == "candle"

        # B5's overlap tracker clears zone A at once because lamp1 changed, while zone A's
        # remaining lamp2 stays tracked until another zone stops it
        await manager.async_activate(str(group_b), "relax")
        assert manager.zone_record(str(group_a)).active_key is None
        assert manager.zone_record(str(group_a)).previous_key == "candle"
        assert manager._active_effect_lamps == {lamp2.ieee: str(group_a)}

        # stealing lamp2 stops its running effect and untracks zone A completely
        transport.signify_commands.clear()
        await manager.async_activate(str(group_c), "relax")
        assert (
            lamp2.ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_stop_effect_payload(),
        ) in transport.signify_commands
        assert manager.zone_record(str(group_a)).active_key is None
        assert manager.zone_record(str(group_a)).previous_key == "candle"
        assert manager._active_effect_lamps == {}


async def test_failed_overlapping_dispatch_clears_effect_zone_only_when_empty(
    hass: HomeAssistant, transport: FakeTransport
) -> None:
    lamp1, lamp2 = lamp(1), lamp(2)
    group_a, group_b, group_c = 0x1001, 0x1002, 0x1003
    zone_map = {
        str(group_a): [lamp1, lamp2],
        str(group_b): [lamp1],
        str(group_c): [lamp2],
    }
    multi_entry = _make_entry(
        hass,
        [
            {"group_id": group_a, "entity_id": "light.zone_a", "effects": ["candle"]},
            {"group_id": group_b, "entity_id": "light.zone_b"},
            {"group_id": group_c, "entity_id": "light.zone_c"},
        ],
    )

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=lambda _hass, zone, **_kw: zone_map[zone.zone_id],
        ),
    ):
        manager = await ZhaScenesManager.async_load(hass, multi_entry)
        cleared: list[Context | None] = []
        multi_entry.async_on_unload(
            async_dispatcher_connect(hass, SIGNAL_ZONE_CLEARED.format(group_a), cleared.append)
        )
        await manager.async_activate(str(group_a), "candle")
        transport.signify_commands.clear()

        # failing after stopping lamp1 leaves lamp2 running, so _finish_dispatch keeps zone A
        with (
            patch.object(manager._engine, "async_recall", side_effect=TransportError("boom")),
            pytest.raises(HomeAssistantError),
        ):
            await manager.async_activate(str(group_b), "relax")
        assert transport.signify_commands == [
            (lamp1.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
        ]
        assert manager._active_effect_lamps == {lamp2.ieee: str(group_a)}
        assert manager.zone_record(str(group_a)).active_key == "candle"
        assert cleared == []

        # failing after stopping the last lamp leaves zone A empty -> _finish_dispatch clears it
        transport.signify_commands.clear()
        with (
            patch.object(manager._engine, "async_recall", side_effect=TransportError("boom")),
            pytest.raises(HomeAssistantError),
        ):
            await manager.async_activate(str(group_c), "relax")
        assert transport.signify_commands == [
            (lamp2.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
        ]
        assert manager._active_effect_lamps == {}
        assert manager.zone_record(str(group_a)).active_key is None
        assert manager.zone_record(str(group_a)).previous_key == "candle"
        assert len(cleared) == 1


@pytest.mark.usefixtures("zha")
async def test_forget_lamp_drops_active_effect_lamp(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "candle")
    transport.signify_commands.clear()

    manager.forget_lamp(lamp(1).ieee)
    assert lamp(1).ieee not in manager._active_effect_lamps

    await manager.async_activate(ZONE_ID, "relax")
    assert [ieee for ieee, _, _, _ in transport.signify_commands] == [
        lamp(2).ieee,
        lamp(3).ieee,
    ]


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


async def test_unicast_start_partial_and_total_failure(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    caplog: pytest.LogCaptureFixture,
) -> None:
    color_lamp = lamp(1, LampKind.DYNAMIC, hue_effects=True)
    ct_lamp = lamp(2, LampKind.COLOR_TEMP, hue_effects=True)
    mixed = [color_lamp, ct_lamp]
    candle = HUE_EFFECTS["candle"]
    expected_level = level_from_percent(candle.default_brightness)

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=mixed),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        # candle preset 1 (xy) yields different payloads -> unicast path; ct_lamp fails
        transport.unreachable.add(ct_lamp.ieee)
        with caplog.at_level(logging.WARNING):
            async with manager._locks[ZONE_ID]:
                outcome = await manager._async_activate_locked(ZONE_ID, "candle")

    assert any(
        "Could not start Hue effect" in rec.message and ct_lamp.entity_id in rec.message
        for rec in caplog.records
    )
    assert transport.assumed == {color_lamp.ieee: expected_level}
    assert manager._active_effect_lamps == {color_lamp.ieee: ZONE_ID}
    assert outcome.animating == frozenset({color_lamp.entity_id})
    assert outcome.failed == frozenset({ct_lamp.entity_id})
    assert outcome.expected_levels(mixed, None) == {color_lamp.entity_id: expected_level}
    assert manager.zone_record(ZONE_ID).active_key == "candle"
    assert manager.zone_record(ZONE_ID).dynamic is True

    # total unicast failure raises HomeAssistantError("send_failed") and tracks nothing
    fresh_transport = FakeTransport()
    fresh_transport.unreachable.update({color_lamp.ieee, ct_lamp.ieee})
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=fresh_transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=mixed),
    ):
        fresh_manager = await ZhaScenesManager.async_load(hass, entry)
        with pytest.raises(HomeAssistantError) as err_info:
            await fresh_manager.async_activate(ZONE_ID, "candle")

    assert err_info.value.translation_key == "send_failed"
    assert fresh_transport.assumed == {}
    assert fresh_manager._active_effect_lamps == {}
    assert fresh_manager.zone_record(ZONE_ID).active_key is None


async def test_fallback_turn_on_failure_logs_warning_without_aborting(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    caplog: pytest.LogCaptureFixture,
) -> None:
    hue_lamp = lamp(1)
    fallback = lamp(2, LampKind.COLOR, signify=False, hue_effects=False)

    async def failing_turn_on(_call: object) -> None:
        raise HomeAssistantError("light offline")

    hass.services.async_register("light", "turn_on", failing_turn_on)

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[hue_lamp, fallback]),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        with caplog.at_level(logging.WARNING):
            await manager.async_activate(ZONE_ID, "candle")

    assert any(fallback.entity_id in rec.message for rec in caplog.records)
    assert manager.zone_record(ZONE_ID).active_key == "candle"
    assert manager._active_effect_lamps == {hue_lamp.ieee: ZONE_ID}


async def test_effect_to_effect_across_overlapping_zones_clears_previous_zone(
    hass: HomeAssistant, transport: FakeTransport
) -> None:
    lamp1, lamp2 = lamp(1), lamp(2)
    group_a, group_b, group_c = 0x1001, 0x1002, 0x1003
    zone_map = {
        str(group_a): [lamp1, lamp2],
        str(group_b): [lamp1],
        str(group_c): [lamp2],
    }
    multi_entry = _make_entry(
        hass,
        [
            {"group_id": group_a, "entity_id": "light.zone_a", "effects": ["candle"]},
            {"group_id": group_b, "entity_id": "light.zone_b", "effects": ["fire"]},
            {"group_id": group_c, "entity_id": "light.zone_c", "effects": ["sparkle"]},
        ],
    )

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(
            f"{INTEGRATION}.manager.async_zone_lamps",
            side_effect=lambda _hass, zone, **_kw: zone_map[zone.zone_id],
        ),
    ):
        manager = await ZhaScenesManager.async_load(hass, multi_entry)
        await manager.async_activate(str(group_a), "candle")

        # zone B takes over lamp1 with another effect: B5 clears zone A while lamp2 stays tracked
        await manager.async_activate(str(group_b), "fire")
        assert manager.zone_record(str(group_a)).active_key is None
        assert manager.zone_record(str(group_a)).previous_key == "candle"
        assert manager.zone_record(str(group_b)).active_key == "fire"
        assert manager._active_effect_lamps == {
            lamp1.ieee: str(group_b),
            lamp2.ieee: str(group_a),
        }

        # zone C takes over lamp2 with another effect: lamp2 receives stop before starting sparkle
        transport.signify_commands.clear()
        await manager.async_activate(str(group_c), "sparkle")
        assert (
            lamp2.ieee,
            CLUSTER_HUE_EFFECTS,
            CMD_HUE_EFFECT,
            hue_stop_effect_payload(),
        ) in transport.signify_commands
        assert manager.zone_record(str(group_a)).active_key is None
        assert manager.zone_record(str(group_a)).previous_key == "candle"
        assert manager.zone_record(str(group_b)).active_key == "fire"
        assert manager.zone_record(str(group_c)).active_key == "sparkle"
        assert manager._active_effect_lamps == {
            lamp1.ieee: str(group_b),
            lamp2.ieee: str(group_c),
        }

        # smart-owned effect on zone B is also cleared when zone A takes over lamp1
        async with manager._locks[str(group_b)]:
            await manager._async_activate_locked(
                str(group_b),
                "fire",
                source=ActivationSource.SMART,
                owner_key="smart:cozy",
                owner_kind=SceneKind.SMART,
                emit_activated=False,
            )
        assert manager.zone_record(str(group_b)).active_key == "smart:cozy"
        assert manager.zone_record(str(group_b)).smart_slot_scene == "fire"
        await manager.async_activate(str(group_a), "candle")
        assert manager.zone_record(str(group_b)).active_key is None
        assert manager.zone_record(str(group_b)).previous_key == "smart:cozy"


async def test_forget_lamp_clears_effect_zone_when_last_lamp_dropped(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    lamp1, lamp2 = lamp(1), lamp(2)
    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[lamp1, lamp2]),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        await manager.async_activate(ZONE_ID, "candle")

        # dropping lamp1 leaves lamp2 tracked, so the zone stays active
        manager.forget_lamp(lamp1.ieee)
        assert manager.zone_record(ZONE_ID).active_key == "candle"

        # dropping lamp2 removes the last tracked lamp -> zone is cleared
        manager.forget_lamp(lamp2.ieee)
        assert manager._active_effect_lamps == {}
        assert manager.zone_record(ZONE_ID).active_key is None
        assert manager.zone_record(ZONE_ID).previous_key == "candle"

        # smart-owned effect is also cleared when its last tracked lamp is forgotten
        async with manager._locks[ZONE_ID]:
            await manager._async_activate_locked(
                ZONE_ID,
                "fire",
                source=ActivationSource.SMART,
                owner_key="smart:evening",
                owner_kind=SceneKind.SMART,
                emit_activated=False,
            )
        manager.forget_lamp(lamp1.ieee)
        assert manager.zone_record(ZONE_ID).active_key == "smart:evening"
        manager.forget_lamp(lamp2.ieee)
        assert manager.zone_record(ZONE_ID).active_key is None
        assert manager.zone_record(ZONE_ID).previous_key == "smart:evening"


async def test_deleted_zone_effect_lamp_persists_on_load_and_is_stopped(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    hass_storage: dict,
) -> None:
    shared_lamp = lamp(1)
    hass_storage[DOMAIN] = {
        "version": 1,
        "minor_version": 2,
        "key": DOMAIN,
        "data": {
            "palettes": [],
            STORE_KEY_EFFECT_LAMPS: {shared_lamp.ieee: "9999"},
        },
    }
    async_mock_service(hass, "light", "turn_on")

    with (
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[shared_lamp]),
    ):
        manager = await ZhaScenesManager.async_load(hass, entry)
        assert manager._active_effect_lamps == {shared_lamp.ieee: "9999"}

        await manager.async_activate(ZONE_ID, "relax")

    assert transport.signify_commands == [
        (shared_lamp.ieee, CLUSTER_HUE_EFFECTS, CMD_HUE_EFFECT, hue_stop_effect_payload())
    ]
    assert manager._active_effect_lamps == {}


async def test_zone_ordering_serialization_and_options_flow(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    # empty effects omitted from to_dict(), non-empty preserved
    plain_zone = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    assert "effects" not in plain_zone.to_dict()
    with_effects = ZoneConfig(group_id=GROUP, entity_id="light.zone_group", effects=["fire"])
    assert with_effects.to_dict()["effects"] == ["fire"]
    assert ZoneConfig.from_dict(with_effects.to_dict()).effects == ["fire"]

    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    zone.standard_scenes = ["relax"]
    zone.captured_scenes.append(CapturedScene("captured:1", "Evening", 0x20, {}))
    zone.effects = ["opal", "candle"]  # unordered; output follows EFFECT_KEYS
    zone.palettes = ["custom:a"]

    assert manager.zone_ordered_scenes(zone) == [
        OfferedScene(SceneKind.STANDARD, "relax", "Relax"),
        OfferedScene(SceneKind.SAVED, "captured:1", "Evening", "Evening"),
        OfferedScene(SceneKind.EFFECT, "candle", "Candle"),
        OfferedScene(SceneKind.EFFECT, "opal", "Opal"),
        OfferedScene(SceneKind.PALETTE, "custom:a", "custom:a", "custom:a"),
    ]

    # options flow selects and persists effects through zone_scenes
    result = await hass.config_entries.options.async_init(loaded.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_zone"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"zone": ZONE_ID})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_scenes"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": ["relax", "fire", "candle", "custom:a"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES][0]["effects"] == ["candle", "fire"]
    await hass.async_block_till_done()

    # reopening zone_scenes suggests the saved effects
    result = await hass.config_entries.options.async_init(loaded.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_zone"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"zone": ZONE_ID})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_scenes"}
    )
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == [
        "relax",
        "candle",
        "fire",
        "custom:a",
    ]


@pytest.mark.usefixtures("zha")
async def test_effect_fallback_color_lamp_tracked_on_mireds_chip(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    async_mock_service(hass, "light", "turn_on")
    kelvin_370 = color_temperature_mired_to_kelvin(370)
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON, {ATTR_BRIGHTNESS: 254})

    # sparkle preset 1 sets fallback lamp(4) (COLOR, hue_effects=False) to 370 mireds
    await manager.async_activate(ZONE_ID, "sparkle", color_preset=1)
    freezer.tick(timedelta(seconds=5))

    # reporting colour temperature 370 mireds does NOT clear the zone
    hass.states.async_set(
        lamp(4).entity_id,
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 254,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: kelvin_370,
        },
    )
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "sparkle"

    # switching the fallback lamp manually to XY clears the zone
    hass.states.async_set(
        lamp(4).entity_id,
        STATE_ON,
        {ATTR_BRIGHTNESS: 254, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


@pytest.mark.usefixtures("zha")
async def test_animating_effect_lamp_color_temp_does_not_clear_zone(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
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

    # animating palette still clears when an animating lamp drops from XY to COLOR_TEMP
    hass.states.async_set(
        lamp(1).entity_id,
        STATE_ON,
        {ATTR_BRIGHTNESS: 254, ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: (0.68, 0.31)},
    )
    await hass.async_block_till_done()
    await manager.async_activate(ZONE_ID, "custom:a")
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
    assert manager.zone_record(ZONE_ID).active_key is None


@pytest.mark.usefixtures("zha", "group_device")
async def test_effect_zone_restore_and_takeover_signal(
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

    # cross-zone takeover clearing an effect zone emits SIGNAL_ZONE_CLEARED
    cleared: list[Context | None] = []
    effect_entry.async_on_unload(
        async_dispatcher_connect(hass, SIGNAL_ZONE_CLEARED.format(ZONE_ID), cleared.append)
    )
    await manager.async_activate(ZONE_ID, "candle")
    other = ZoneConfig(group_id=0x1002, entity_id="light.other", standard_scenes=["relax"])
    manager.zones[other.zone_id] = other
    async_mock_service(hass, "light", "turn_on")
    all_four = [lamp(1), lamp(2), lamp(3), lamp(4)]

    def _zone_lamps(_hass: HomeAssistant, z: ZoneConfig, **_kw: object) -> list[Lamp]:
        return all_four[:3] if z.zone_id == other.zone_id else all_four

    with patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=_zone_lamps):
        await manager.async_activate(other.zone_id, "relax")
    assert len(cleared) == 1
    assert manager.zone_record(ZONE_ID).active_key is None
