"""Gamut C richer colour boosting and ZLL 0xC05E colour-temperature scene storage."""

from __future__ import annotations

from datetime import timedelta
import json
import struct
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, Mock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode as HAColorMode,
)
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util import color as color_util
import pytest
from zha.application.platforms.light import Light
from zha.application.platforms.light.const import ColorMode
from zigpy.profiles import zha as zha_profile, zll as zll_profile
from zigpy.types import EUI64

from custom_components.scenic_zha.builtin import STANDARD_SCENES
from custom_components.scenic_zha.engine import (
    SCENE_GROUP,
    SceneCache,
    SceneEngine,
    TransportError,
    assign_targets,
)
from custom_components.scenic_zha.manager import ScenicZhaManager
from custom_components.scenic_zha.models import (
    ColorTemperature,
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSource,
    ZoneConfig,
)
from custom_components.scenic_zha.protocol import (
    CLUSTER_HUE_EFFECTS,
    CLUSTER_LEVEL,
    CLUSTER_SCENES,
    CMD_ENHANCED_ADD_SCENE,
    CMD_MOVE_TO_LEVEL,
    CMD_RECALL_SCENE,
    CMD_STORE_SCENE,
    GAMUT_C,
    STATUS_INSUFFICIENT_SPACE,
    WHITE_D65,
    SceneContent,
    StaticSceneContent,
    add_empty_scene_payload,
    add_static_scene_payload,
    dynamic_palette_payload,
    hue_recall_payload,
    level_from_percent,
    move_to_level_payload,
    recall_scene_payload,
    richer_xy,
    store_scene_payload,
)
from custom_components.scenic_zha.zigbee import _lamp

from .common import FakeTransport, Setter, lamp, make_engine
from .conftest import GROUP, INTEGRATION, ZONE_ID

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytest_homeassistant.common import MockConfigEntry

ZONE = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
LIGHT_ZONE = ZoneConfig(group_id=None, entity_id="light.lamp_01", ieee=lamp(1).ieee)

# Hue-Lite reference vivid colours (Nebula & Aurora stops with known richer_xy targets)
AURORA_GREEN = (0.1800, 0.6500)
AURORA_GREEN_RICH = (0.1722, 0.6688)
AURORA_TEAL = (0.1720, 0.4500)
AURORA_TEAL_RICH = (0.1667, 0.4545)
AURORA_CYAN = (0.1720, 0.3200)
AURORA_CYAN_RICH = (0.1632, 0.3194)
AURORA_VIOLET = (0.2600, 0.1300)  # reach < 0.85 -> untouched
AURORA_LIME = (0.3000, 0.5800)
AURORA_LIME_RICH = (0.2991, 0.5978)

NEBULA_BLUE = (0.1650, 0.0700)
NEBULA_BLUE_RICH = (0.1564, 0.0550)
NEBULA_MAGENTA = (0.3500, 0.1650)
NEBULA_MAGENTA_RICH = (0.3537, 0.1487)
NEBULA_PINK = (0.4500, 0.2150)
NEBULA_PINK_RICH = (0.4649, 0.2026)

MINT_XY = color_util.color_RGB_to_xy(71, 255, 163)


def _vivid_palette(*, source: PaletteSource = PaletteSource.CUSTOM) -> Palette:
    return Palette(
        palette_id="custom:vivid" if source is PaletteSource.CUSTOM else "builtin:vivid",
        name="Vivid",
        source=source,
        colors=[
            PaletteColor(*AURORA_GREEN, 65.0),
            PaletteColor(*AURORA_TEAL, 55.0),
            PaletteColor(*AURORA_VIOLET, 40.0),
        ],
        speed=0.5,
        color_temperature=ColorTemperature(mirek=250, brightness=50.0),
    )


def _mock_zigbee_lamp(
    *,
    manufacturer: str = "Signify Netherlands B.V.",
    model: str | None = "LCT015",
    profile_id: int = zha_profile.PROFILE_ID,
    modes: set[ColorMode] | None = None,
    has_effects: bool = True,
) -> Lamp:
    endpoint = MagicMock(
        profile_id=profile_id,
        in_clusters={CLUSTER_HUE_EFFECTS: MagicMock()} if has_effects else {},
    )
    device = MagicMock(
        ieee=EUI64.convert(lamp(1).ieee),
        manufacturer=manufacturer,
        model=model,
    )
    device.device.endpoints = {11: endpoint}
    light = MagicMock(
        spec=Light,
        device=device,
        supported_color_modes=({ColorMode.XY, ColorMode.COLOR_TEMP} if modes is None else modes),
        max_mireds=500,
        min_mireds=153,
    )
    return _lamp(device, 11, "light.lamp_01", light)


# ---------------------------------------------------------------------------
# 1. richer_xy geometry tests
# ---------------------------------------------------------------------------


def _point_at_reach(vertex: tuple[float, float], reach: float) -> tuple[float, float]:
    return (
        WHITE_D65[0] + reach * (vertex[0] - WHITE_D65[0]),
        WHITE_D65[1] + reach * (vertex[1] - WHITE_D65[1]),
    )


def test_richer_xy_boundaries_and_ray_direction() -> None:
    # White point itself (and points within epsilon) return None
    assert richer_xy(WHITE_D65) is None
    assert richer_xy((WHITE_D65[0] + 1e-7, WHITE_D65[1] - 1e-7)) is None

    # Soft colour (< 85% reach): Aurora violet, halfway to red, and just below 0.85
    assert richer_xy(AURORA_VIOLET) is None
    assert richer_xy(_point_at_reach(GAMUT_C[0], 0.5)) is None
    assert richer_xy(_point_at_reach(GAMUT_C[0], 0.849)) is None

    # Inclusive reach boundaries [0.85, 0.95] boost; > 0.95 and Gamut C corners return None
    assert richer_xy(_point_at_reach(GAMUT_C[0], 0.85)) is not None
    assert richer_xy(_point_at_reach(GAMUT_C[1], 0.95)) is not None
    assert richer_xy(_point_at_reach(GAMUT_C[1], 0.951)) is None
    assert richer_xy(_point_at_reach(GAMUT_C[0], 0.97)) is None
    for vertex in GAMUT_C:
        assert richer_xy(vertex) is None

    # Pushed further from D65 white along the same ray
    boosted = richer_xy(MINT_XY)
    assert boosted is not None
    dx_in, dy_in = MINT_XY[0] - WHITE_D65[0], MINT_XY[1] - WHITE_D65[1]
    dx_out, dy_out = boosted[0] - WHITE_D65[0], boosted[1] - WHITE_D65[1]
    assert abs(dx_in * dy_out - dy_in * dx_out) < 1e-4
    assert dx_out**2 + dy_out**2 > dx_in**2 + dy_in**2


@pytest.mark.parametrize(
    ("xy", "expected"),
    [
        (AURORA_GREEN, AURORA_GREEN_RICH),
        (AURORA_TEAL, AURORA_TEAL_RICH),
        (AURORA_CYAN, AURORA_CYAN_RICH),
        (AURORA_LIME, AURORA_LIME_RICH),
        (NEBULA_BLUE, NEBULA_BLUE_RICH),
        (NEBULA_MAGENTA, NEBULA_MAGENTA_RICH),
        (NEBULA_PINK, NEBULA_PINK_RICH),
    ],
)
def test_richer_xy_matches_hue_lite_vivid_colours(
    xy: tuple[float, float], expected: tuple[float, float]
) -> None:
    assert richer_xy(xy) == expected


# ---------------------------------------------------------------------------
# 2. zigbee._lamp detection for ZLL and Gamut C
# ---------------------------------------------------------------------------


def test_zigbee_lamp_zll_profile_detection() -> None:
    zll_lamp = _mock_zigbee_lamp(model="LCT015", profile_id=zll_profile.PROFILE_ID)
    zha_lamp = _mock_zigbee_lamp(model="LCA008", profile_id=zha_profile.PROFILE_ID)
    assert zll_lamp.zll is True
    assert zha_lamp.zll is False


@pytest.mark.parametrize(
    ("manufacturer", "model", "modes", "expected"),
    [
        ("Philips", "LCT015", {ColorMode.XY, ColorMode.COLOR_TEMP}, True),
        ("Signify Netherlands B.V.", "LCA008", {ColorMode.XY, ColorMode.COLOR_TEMP}, True),
        ("Philips", "lct003_rev2", {ColorMode.XY, ColorMode.COLOR_TEMP}, False),
        ("Signify Netherlands B.V.", "LTW010", {ColorMode.COLOR_TEMP}, False),
        ("IKEA of Sweden", "TRADFRI bulb", {ColorMode.XY, ColorMode.COLOR_TEMP}, False),
        ("GLEDOPTO", "GL-C-008", {ColorMode.XY, ColorMode.COLOR_TEMP}, False),
    ],
)
def test_zigbee_lamp_wide_gamut_detection(
    manufacturer: str, model: str, modes: set[ColorMode], expected: bool
) -> None:
    result = _mock_zigbee_lamp(manufacturer=manufacturer, model=model, modes=modes)
    assert result.wide_gamut is expected


# ---------------------------------------------------------------------------
# 3. Gamut C boosting in assign_targets, SceneEngine.async_start, and preview
# ---------------------------------------------------------------------------


def test_assign_targets_boosts_custom_vivid_only_for_wide_gamut() -> None:
    wide = lamp(1, wide_gamut=True)
    narrow = lamp(2, wide_gamut=False)
    ikea = lamp(3, LampKind.COLOR, signify=False, wide_gamut=False)
    custom = _vivid_palette(source=PaletteSource.CUSTOM)

    # Wide and narrow lamps in the same cluster share the stop, but only wide boosts
    targets = assign_targets([wide, narrow, ikea], [[wide.ieee, narrow.ieee]], custom)
    assert targets[wide.ieee].xy == AURORA_GREEN_RICH
    assert targets[narrow.ieee].xy == AURORA_GREEN
    assert targets[ikea.ieee].xy == AURORA_TEAL

    # Gradient points are boosted for wide_gamut and untouched for narrow_gamut (same order)
    narrow_pts = targets[narrow.ieee].gradient.points
    wide_pts = targets[wide.ieee].gradient.points
    assert set(narrow_pts) == {AURORA_GREEN, AURORA_TEAL, AURORA_VIOLET}
    assert wide_pts == tuple(richer_xy(point) or point for point in narrow_pts)
    assert set(wide_pts) == {AURORA_GREEN_RICH, AURORA_TEAL_RICH, AURORA_VIOLET}

    # Built-in palettes are never boosted, even on wide_gamut lamps
    builtin = _vivid_palette(source=PaletteSource.BUILTIN)
    builtin_targets = assign_targets([wide, narrow], [], builtin)
    assert builtin_targets[wide.ieee].xy == AURORA_GREEN
    assert builtin_targets[narrow.ieee].xy == AURORA_TEAL
    assert builtin_targets[wide.ieee].gradient == builtin_targets[narrow.ieee].gradient


@pytest.mark.parametrize(
    ("mode", "groupcast", "transition"),
    [
        pytest.param("all_wide_group", True, None, id="all_wide_group"),
        pytest.param("all_wide_unicast", False, 25, id="all_wide_unicast"),
        pytest.param("mixed_gamut", True, None, id="mixed_gamut"),
        pytest.param("static", True, None, id="static"),
        pytest.param("builtin", True, None, id="builtin"),
    ],
)
async def test_engine_start_gamut_c_palettes(
    mode: str, groupcast: bool, transition: int | None
) -> None:
    transport, _, engine = make_engine()
    source = PaletteSource.BUILTIN if mode == "builtin" else PaletteSource.CUSTOM
    pal = _vivid_palette(source=source)
    if mode.startswith("all_wide"):
        zone_lamps = [lamp(1, wide_gamut=True), lamp(2, wide_gamut=True)]
    else:
        zone_lamps = [lamp(1, wide_gamut=True), lamp(2, wide_gamut=False)]
    targets = assign_targets(zone_lamps, [], pal)
    contents = [
        (item, SceneContent.from_xy(targets[item.ieee].xy, targets[item.ieee].brightness))
        for item in zone_lamps
    ]
    rich = [AURORA_GREEN_RICH, AURORA_TEAL_RICH, AURORA_VIOLET]
    base = [AURORA_GREEN, AURORA_TEAL, AURORA_VIOLET]

    failed = await engine.async_start(
        ZONE,
        pal,
        contents,
        speed=0.5,
        brightness=150 if mode == "mixed_gamut" else None,
        transition=transition,
        dynamic=mode != "static",
        groupcast=groupcast,
    )
    assert failed == []
    if mode == "all_wide_group":
        assert transport.groupcasts == [
            (GROUP, dynamic_palette_payload(SCENE_GROUP, 0x80, rich, speed=0.5))
        ]
        assert transport.unicasts == []
    elif mode == "all_wide_unicast":
        payload = dynamic_palette_payload(SCENE_GROUP, 0x80, rich, speed=0.5, transition=transition)
        assert transport.groupcasts == []
        assert transport.unicasts == [(item.ieee, payload) for item in zone_lamps]
    elif mode == "mixed_gamut":
        assert transport.groupcasts == []
        assert transport.unicasts == [
            (
                zone_lamps[0].ieee,
                dynamic_palette_payload(SCENE_GROUP, 0x80, rich, speed=0.5, brightness=150),
            ),
            (
                zone_lamps[1].ieee,
                dynamic_palette_payload(SCENE_GROUP, 0x80, base, speed=0.5, brightness=150),
            ),
        ]
    elif mode == "static":
        assert transport.groupcasts == []
        assert transport.unicasts == []
        assert transport.group_commands == [
            (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(SCENE_GROUP, 0x80))
        ]
    else:
        assert transport.groupcasts == [
            (GROUP, dynamic_palette_payload(SCENE_GROUP, 0x80, base, speed=0.5))
        ]
        assert transport.unicasts == []


@pytest.mark.usefixtures("zha", "group_device")
async def test_manager_preview_palette_boosts_wide_gamut_only(
    hass: HomeAssistant,
    entry: MockConfigEntry,
) -> None:
    wide = lamp(1, wide_gamut=True)
    narrow = lamp(2, wide_gamut=False)
    calls: list[ServiceCall] = []

    async def handle_turn_on(call: ServiceCall) -> None:
        calls.append(call)

    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_ON, handle_turn_on)
    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[wide, narrow]):
        assert await hass.config_entries.async_setup(entry.entry_id)
        manager: ScenicZhaManager = entry.runtime_data
        await manager.async_preview_palette(ZONE_ID, [PaletteColor(*MINT_XY, 70.0)])

    sent = {call.data[ATTR_ENTITY_ID]: tuple(call.data[ATTR_XY_COLOR]) for call in calls}
    assert sent == {
        wide.entity_id: richer_xy(MINT_XY),
        narrow.entity_id: MINT_XY,
    }


# ---------------------------------------------------------------------------
# 4. ZLL 0xC05E CT scene storage fix
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("scene_key", "single_lamp", "preseed_old"),
    [
        pytest.param("energize", False, False, id="group_energize"),
        pytest.param("relax", False, False, id="group_relax"),
        pytest.param("energize", True, True, id="single_upgrade"),
        pytest.param("relax", False, True, id="group_upgrade_mixed"),
    ],
)
async def test_zll_ct_scene_store_and_cache_upgrade(
    scene_key: str, single_lamp: bool, preseed_old: bool
) -> None:
    scene = STANDARD_SCENES[scene_key]
    zll_lamp = lamp(1, zll=True)
    zha_lamp = lamp(2, zll=False)
    content = StaticSceneContent(level=level_from_percent(scene.brightness), mireds=scene.mireds)
    group_id = SCENE_GROUP if single_lamp else GROUP
    initial: dict[str, Any] = {}
    if preseed_old:
        old_entry = {"level": content.level, "mireds": content.mireds}
        initial = {"scenes": {zll_lamp.ieee: {f"{group_id}:{scene.scene_id}": dict(old_entry)}}}
        if not single_lamp:
            initial["scenes"][zha_lamp.ieee] = {f"{group_id}:{scene.scene_id}": dict(old_entry)}

    transport, cache, engine = make_engine(initial)
    setter = Setter(transport)
    if single_lamp:
        await engine.async_recall_single_lamp(LIGHT_ZONE, scene.scene_id, zll_lamp, content, setter)
    else:
        targets = [(zll_lamp, content)] + ([(zha_lamp, content)] if preseed_old else [])
        await engine.async_recall(ZONE, scene.scene_id, targets, setter)

    assert transport.requests == [
        (
            zll_lamp.ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_empty_scene_payload(group_id, scene.scene_id, 4),
        ),
        (zll_lamp.ieee, CMD_STORE_SCENE, store_scene_payload(group_id, scene.scene_id)),
    ]
    assert setter.calls == [(zll_lamp.ieee, content, 0, 1)]
    assert cache.stored(zll_lamp.ieee, group_id, scene.scene_id) == StaticSceneContent(
        level=content.level, mireds=content.mireds, stored_state=True
    )
    assert (
        cache.as_dict()["scenes"][zll_lamp.ieee][f"{group_id}:{scene.scene_id}"]["stored_state"]
        is True
    )
    if preseed_old and not single_lamp:
        assert (
            "stored_state"
            not in cache.as_dict()["scenes"][zha_lamp.ieee][f"{group_id}:{scene.scene_id}"]
        )

    # Subsequent recall (even after JSON round-trip) is a cache hit
    restored = SceneCache(json.loads(json.dumps(cache.as_dict())), Mock())
    engine_after = SceneEngine(transport, restored)
    transport.requests.clear()
    setter.calls.clear()
    if single_lamp:
        await engine_after.async_recall_single_lamp(
            LIGHT_ZONE, scene.scene_id, zll_lamp, content, setter
        )
    else:
        targets = [(zll_lamp, content)] + ([(zha_lamp, content)] if preseed_old else [])
        await engine_after.async_recall(ZONE, scene.scene_id, targets, setter)
    assert transport.requests == []
    assert setter.calls == []


async def test_zll_xy_off_zha30_and_white_ambiance_keep_direct_enhanced_add() -> None:
    transport, cache, engine = make_engine()
    setter = Setter(transport)
    zll_color = lamp(1, zll=True)
    zha_color = lamp(2, zll=False)
    zll_white_amb = lamp(3, LampKind.COLOR_TEMP, zll=True)

    # 1. ZLL xy scenes (Nightlight & Rest) use direct EnhancedAddScene
    for scene_key in ("nightlight", "rest"):
        scene = STANDARD_SCENES[scene_key]
        xy_content = StaticSceneContent(
            level=level_from_percent(scene.brightness), mireds=None, xy=scene.xy
        )
        transport.requests.clear()
        await engine.async_recall(ZONE, scene.scene_id, [(zll_color, xy_content)], setter)
        assert transport.requests == [
            (
                zll_color.ieee,
                CMD_ENHANCED_ADD_SCENE,
                add_static_scene_payload(GROUP, scene.scene_id, xy_content, 4),
            )
        ]
        assert setter.calls == []
        assert (
            "stored_state"
            not in cache.as_dict()["scenes"][zll_color.ieee][f"{GROUP}:{scene.scene_id}"]
        )

    # 2. ZLL off-state saved scene uses direct EnhancedAddScene
    off_content = StaticSceneContent(level=254, mireds=None, on=False)
    transport.requests.clear()
    await engine.async_recall(ZONE, 0x20, [(zll_color, off_content)], setter)
    assert transport.requests == [
        (
            zll_color.ieee,
            CMD_ENHANCED_ADD_SCENE,
            add_static_scene_payload(GROUP, 0x20, off_content, 4),
        )
    ]
    assert setter.calls == []

    # 3. Zigbee 3.0 (0x0104) Signify colour lamp and ZLL White Ambiance (COLOR_TEMP) use direct add
    ct_content = StaticSceneContent(level=254, mireds=156)
    transport.requests.clear()
    await engine.async_recall(
        ZONE, 16, [(zha_color, ct_content), (zll_white_amb, ct_content)], setter
    )
    assert setter.calls == []
    assert [cmd for _, cmd, _ in transport.requests] == [
        CMD_ENHANCED_ADD_SCENE,
        CMD_ENHANCED_ADD_SCENE,
    ]
    # ZHA 3.0 colour lamp has x=0, y=0; ZLL White Ambiance has fill_xy=True (non-zero x, y)
    by_ieee = {
        ieee: struct.unpack("<HHHBBBHH", payload[-13:]) for ieee, _, payload in transport.requests
    }
    assert by_ieee[zha_color.ieee][:2] == (0, 0)
    assert by_ieee[zll_white_amb.ieee][0] > 0
    assert by_ieee[zll_white_amb.ieee][1] > 0
    assert by_ieee[zll_white_amb.ieee][-1] == 156


@pytest.mark.parametrize(
    ("zll", "answers", "failing_setter", "brightness", "transition", "raises"),
    [
        pytest.param(True, [STATUS_INSUFFICIENT_SPACE], False, None, None, False, id="zll_add"),
        pytest.param(
            True, [0x00, STATUS_INSUFFICIENT_SPACE], False, 120, 20, False, id="zll_store"
        ),
        pytest.param(True, [], True, None, None, True, id="zll_set_fails"),
        pytest.param(False, [STATUS_INSUFFICIENT_SPACE], False, None, 10, False, id="direct_add"),
    ],
)
async def test_single_lamp_storage_failure_fallback(
    zll: bool,
    answers: list[int | None],
    failing_setter: bool,
    brightness: int | None,
    transition: int | None,
    raises: bool,
) -> None:
    transport, cache, engine = make_engine()
    target = lamp(1, zll=zll)
    setter = Setter(transport, failing=frozenset({target.ieee}) if failing_setter else frozenset())
    content = StaticSceneContent(level=254, mireds=156)
    if answers:
        transport.answers[target.ieee] = list(answers)

    if raises:
        with pytest.raises(TransportError):
            await engine.async_recall_single_lamp(
                LIGHT_ZONE,
                16,
                target,
                content,
                setter,
                brightness=brightness,
                transition=transition,
            )
    else:
        await engine.async_recall_single_lamp(
            LIGHT_ZONE,
            16,
            target,
            content,
            setter,
            brightness=brightness,
            transition=transition,
        )

    assert cache.stored(target.ieee, SCENE_GROUP, 16) is None
    assert transport.unicasts == []
    assert transport.commands == []
    expected_add = (
        add_empty_scene_payload(SCENE_GROUP, 16, 4)
        if zll
        else add_static_scene_payload(SCENE_GROUP, 16, content, 4)
    )
    expected_requests = [(target.ieee, CMD_ENHANCED_ADD_SCENE, expected_add)]
    if len(answers) == 2:
        expected_requests.append(
            (target.ieee, CMD_STORE_SCENE, store_scene_payload(SCENE_GROUP, 16))
        )
    assert transport.requests == expected_requests

    if not raises:
        expected_content = (
            content if brightness is None else StaticSceneContent(level=brightness, mireds=156)
        )
        fade = 4 if transition is None else transition
        expected_calls = [(target.ieee, content, 0, 1)] if len(answers) == 2 else []
        expected_calls.append((target.ieee, expected_content, fade, len(expected_requests)))
        assert setter.calls == expected_calls


async def test_zll_group_failures_and_mixed_zone_brightness_transition() -> None:
    # 1. Group ZLL add failure & set_lamp failure fall back via `missing`
    transport, cache, engine = make_engine()
    zll_fail_add = lamp(1, zll=True)
    zll_fail_set = lamp(2, zll=True)
    content = StaticSceneContent(level=254, mireds=156)
    transport.answers[zll_fail_add.ieee] = [STATUS_INSUFFICIENT_SPACE]
    setter = Setter(transport, failing=frozenset({zll_fail_set.ieee}))

    await engine.async_recall(
        ZONE,
        16,
        [(zll_fail_add, content), (zll_fail_set, content)],
        setter,
        brightness=90,
        transition=15,
    )

    assert cache.stored(zll_fail_add.ieee, GROUP, 16) is None
    assert cache.stored(zll_fail_set.ieee, GROUP, 16) is None
    fallback = StaticSceneContent(level=90, mireds=156)
    assert (zll_fail_add.ieee, fallback, 15) in [(i, c, t) for i, c, t, _ in setter.calls]
    assert (zll_fail_set.ieee, fallback, 15) in [(i, c, t) for i, c, t, _ in setter.calls]

    # 2. Mixed zone (ZLL Signify + Zigbee 3.0 Signify + non-Signify) with brightness & transition
    transport2, _, engine2 = make_engine()
    zll_hue = lamp(1, zll=True, hue_effects=True)
    zha_hue = lamp(2, zll=False, hue_effects=True)
    other = lamp(3, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
    setter2 = Setter(transport2)

    await engine2.async_recall(
        ZONE,
        16,
        [(zll_hue, content), (zha_hue, content), (other, content)],
        setter2,
        brightness=100,
        transition=20,
    )

    assert [ieee for ieee, _, _, _ in setter2.calls] == [zll_hue.ieee, other.ieee]
    assert transport2.groupcasts == [
        (GROUP, hue_recall_payload(GROUP, 16, brightness=100, transition=20))
    ]
    assert transport2.commands == [
        (other.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 16, 20)),
        (other.ieee, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, move_to_level_payload(100, 20)),
    ]


# ---------------------------------------------------------------------------
# 5. Integration test: ZLL LCT015 recalling Energize with ZoneStateTracker
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("zha", "group_device")
async def test_zll_lct015_energize_integration_keeps_scene_active_on_ct_report(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    zll_lct015 = lamp(1, LampKind.DYNAMIC, signify=True, zll=True, wide_gamut=True)
    turn_on_calls: list[ServiceCall] = []

    async def handle_turn_on(call: ServiceCall) -> None:
        turn_on_calls.append(call)
        entity_id = call.data[ATTR_ENTITY_ID]
        attrs: dict[str, Any] = {
            ATTR_BRIGHTNESS: call.data.get(ATTR_BRIGHTNESS, 254),
            ATTR_COLOR_MODE: HAColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: call.data[ATTR_COLOR_TEMP_KELVIN],
        }
        hass.states.async_set(entity_id, STATE_ON, attrs, context=call.context)

    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_ON, handle_turn_on)
    entry = make_entry(palettes=[])

    with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=[zll_lct015]):
        assert await hass.config_entries.async_setup(entry.entry_id)
        manager: ScenicZhaManager = entry.runtime_data

        # Start from a warm state before recalling Energize (156 mired -> 6410 K)
        hass.states.async_set(
            zll_lct015.entity_id,
            STATE_ON,
            {
                ATTR_BRIGHTNESS: 120,
                ATTR_COLOR_MODE: HAColorMode.COLOR_TEMP,
                ATTR_COLOR_TEMP_KELVIN: 2700,
            },
        )
        await hass.async_block_till_done()

        await manager.async_activate(ZONE_ID, "energize")
        await hass.async_block_till_done()

        # Stored via empty EnhancedAddScene + light.turn_on(color_temp_kelvin=6410) + Store Scene
        energize = STANDARD_SCENES["energize"]
        assert transport.requests == [
            (
                zll_lct015.ieee,
                CMD_ENHANCED_ADD_SCENE,
                add_empty_scene_payload(GROUP, energize.scene_id, 4),
            ),
            (
                zll_lct015.ieee,
                CMD_STORE_SCENE,
                store_scene_payload(GROUP, energize.scene_id),
            ),
        ]
        assert len(turn_on_calls) == 1
        assert turn_on_calls[0].data[ATTR_COLOR_TEMP_KELVIN] == 6410
        assert manager.zone_record(ZONE_ID).active_key == "energize"

        # After the grace period, lamp reports COLOR_TEMP at 6410 K: scene stays active!
        freezer.tick(timedelta(seconds=5))
        hass.states.async_set(
            zll_lct015.entity_id,
            STATE_ON,
            {
                ATTR_BRIGHTNESS: 254,
                ATTR_COLOR_MODE: HAColorMode.COLOR_TEMP,
                ATTR_COLOR_TEMP_KELVIN: 6410,
            },
        )
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key == "energize"
        assert manager.zone_expected_on(ZONE_ID)


# ---------------------------------------------------------------------------
# 6. ZLL Hue transition recalls use hue_recall_payload
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mixed_group", [False, True], ids=["single_hue", "mixed_group"])
async def test_zll_transition_recalls(mixed_group: bool) -> None:
    zll_hue = lamp(1, zll=True, hue_effects=True)
    zha_hue = lamp(2, zll=False, hue_effects=True)
    other = lamp(3, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
    content = StaticSceneContent(level=254, mireds=156)
    group_id = GROUP if mixed_group else SCENE_GROUP
    cached: dict[str, Any] = {
        "scenes": {
            zll_hue.ieee: {
                f"{group_id}:16": {
                    "level": content.level,
                    "mireds": content.mireds,
                    "stored_state": True,
                }
            }
        }
    }
    if mixed_group:
        cached["scenes"][zha_hue.ieee] = {
            f"{GROUP}:16": {"level": content.level, "mireds": content.mireds}
        }
        cached["scenes"][other.ieee] = {
            f"{GROUP}:16": {"level": content.level, "mireds": content.mireds}
        }
    transport, _, engine = make_engine(cached)
    setter = Setter(transport)

    if not mixed_group:
        await engine.async_recall(LIGHT_ZONE, 16, [(zll_hue, content)], setter, transition=18000)
        assert transport.unicasts == [
            (zll_hue.ieee, hue_recall_payload(SCENE_GROUP, 16, transition=18000))
        ]
        assert transport.commands == []
        assert transport.groupcasts == []
        assert transport.group_commands == []
        assert setter.calls == []
        transport.unicasts.clear()
        await engine.async_recall(LIGHT_ZONE, 16, [(zll_hue, content)], setter)
        assert transport.unicasts == []
        assert transport.commands == [
            (zll_hue.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(SCENE_GROUP, 16))
        ]
        return

    await engine.async_recall(
        ZONE,
        16,
        [(zll_hue, content), (zha_hue, content), (other, content)],
        setter,
        transition=18000,
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(GROUP, 16, transition=18000))]
    assert transport.commands == [
        (other.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 16, 18000))
    ]
    assert transport.group_commands == []
    assert setter.calls == []

    # When the non-Hue unicast fails, it falls back to set_lamp with the same fade
    transport.groupcasts.clear()
    transport.commands.clear()
    transport.unreachable.add(other.ieee)
    await engine.async_recall(
        ZONE,
        16,
        [(zll_hue, content), (zha_hue, content), (other, content)],
        setter,
        transition=18000,
    )
    assert transport.groupcasts == [(GROUP, hue_recall_payload(GROUP, 16, transition=18000))]
    assert transport.commands == [
        (other.ieee, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(GROUP, 16, 18000))
    ]
    assert setter.calls == [(other.ieee, content, 18000, 0)]


async def test_static_palette_transition_recall_for_zll_vs_zb3_hue() -> None:
    palette = Palette(
        palette_id="custom:zll_fade",
        name="ZLL Fade",
        source=PaletteSource.CUSTOM,
        colors=[PaletteColor(*AURORA_GREEN, 100)],
        speed=0.5,
    )
    scene_content = SceneContent.from_xy(AURORA_GREEN, 100)
    zll_hue = lamp(1, zll=True, hue_effects=True)
    zha_hue = lamp(2, zll=False, hue_effects=True)

    # Group with a ZLL Hue lamp uses hue_recall_payload
    transport, _, engine = make_engine()
    await engine.async_start(
        ZONE,
        palette,
        [(zll_hue, scene_content)],
        speed=0.5,
        transition=18000,
        dynamic=False,
    )
    assert transport.groupcasts == [
        (GROUP, hue_recall_payload(SCENE_GROUP, 0x80, transition=18000))
    ]
    assert transport.group_commands == []

    # Single-light ZLL Hue lamp uses unicast hue_recall_payload
    transport_single, _, engine_single = make_engine()
    await engine_single.async_start(
        LIGHT_ZONE,
        palette,
        [(zll_hue, scene_content)],
        speed=0.5,
        transition=18000,
        dynamic=False,
    )
    assert transport_single.unicasts == [
        (zll_hue.ieee, hue_recall_payload(SCENE_GROUP, 0x80, transition=18000))
    ]
    assert transport_single.commands == []

    # Zigbee 3.0 Hue group keeps standard Recall Scene
    transport_zb3, _, engine_zb3 = make_engine()
    await engine_zb3.async_start(
        ZONE,
        palette,
        [(zha_hue, scene_content)],
        speed=0.5,
        transition=18000,
        dynamic=False,
    )
    assert transport_zb3.group_commands == [
        (GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(SCENE_GROUP, 0x80, 18000))
    ]
    assert transport_zb3.groupcasts == []
