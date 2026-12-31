"""Frame encoding against frames captured from a Hue bridge."""

import pytest

from custom_components.scenic_zha.protocol import (
    CMD_ADD_HUE_SCENE,
    CMD_DYNAMIC_PALETTE,
    EFFECT_CANDLE,
    EFFECT_FIRE,
    EFFECT_SPARKLE,
    MANUFACTURER_SIGNIFY,
    MAX_LEVEL,
    GradientSceneContent,
    SceneContent,
    StaticSceneContent,
    add_empty_scene_payload,
    add_scene_payload,
    add_standard_empty_scene_payload,
    add_static_scene_payload,
    deciseconds,
    dynamic_palette_payload,
    gradient_scene_payload,
    hue_effect_payload,
    hue_recall_payload,
    hue_stop_effect_payload,
    level_from_percent,
    move_to_level_payload,
    nearest_planckian_mireds,
    pack_palette_xy,
    planckian_xy,
    recall_scene_payload,
    remove_scene_payload,
    store_scene_payload,
    zcl_frame,
)

# palette colours of Hue gallery scenes, in the order of the bridge's palette
BLOSSOM = [
    (0.3971999, 0.4024999),
    (0.24, 0.2761),
    (0.4418999, 0.4164),
    (0.2674, 0.3018),
    (0.5118999, 0.4249),
]
GIPSKRUID = [
    (0.3453173, 0.3188527),
    (0.2986419, 0.2966608),
    (0.2850921, 0.3300249),
    (0.3090207, 0.3781798),
    (0.3456131, 0.3928372),
]
SPEED_GALLERY = 0.6269841
# gradient points of scenes the Hue bridge stored in a Signe gradient
GRADIENT_5 = [(0.60, 0.30), (0.20, 0.70), (0.15, 0.06), (0.45, 0.41), (0.30, 0.30)]


@pytest.mark.parametrize(
    ("scene_id", "colors", "speed", "brightness", "transition", "expected"),
    [
        (
            0x6D,
            BLOSSOM,
            SPEED_GALLERY,
            None,
            None,
            "00006d0c1350000000a5887b39b5549fc97fd2955c256b82a0",
        ),
        (
            0x6D,
            BLOSSOM,
            SPEED_GALLERY,
            0x34,
            None,
            "00006d0e341350000000a5887b39b5549fc97fd2955c256b82a0",
        ),
        (
            0x6D,
            BLOSSOM,
            SPEED_GALLERY,
            None,
            30,
            "00006d0d1e001350000000a5887b39b5549fc97fd2955c256b82a0",
        ),
        (
            0x6D,
            BLOSSOM,
            SPEED_GALLERY,
            0x80,
            10,
            "00006d0f0a00801350000000a5887b39b5549fc97fd2955c256b82a0",
        ),
        (
            0x6C,
            GIPSKRUID,
            0.7301587,
            None,
            None,
            "00006c0c135000000084d76180065b354665ba0674868778ba",
        ),
    ],
)
def test_dynamic_palette_payload_matches_bridge(
    scene_id: int,
    colors: list[tuple[float, float]],
    speed: float,
    brightness: int | None,
    transition: int | None,
    expected: str,
) -> None:
    payload = dynamic_palette_payload(
        0x0000, scene_id, colors, speed=speed, brightness=brightness, transition=transition
    )
    assert payload.hex() == expected


def test_zcl_frame_headers() -> None:
    payload = b"\xaa"
    for tsn, cmd, manufacturer, disable_default_response, header in (
        (0x2A, CMD_DYNAMIC_PALETTE, MANUFACTURER_SIGNIFY, True, "150b102a00"),
        (0x07, 0x00, None, False, "010700"),
        (0x2A, CMD_ADD_HUE_SCENE, MANUFACTURER_SIGNIFY, False, "050b102a02"),
    ):
        assert (
            zcl_frame(
                tsn,
                cmd,
                payload,
                manufacturer=manufacturer,
                disable_default_response=disable_default_response,
            )
            == bytes.fromhex(header) + payload
        )


def test_small_payload_packers() -> None:
    # group, scene, flags (palette only), block size, count << 4, style, reserved, colours
    assert (
        dynamic_palette_payload(0xDD92, 0x80, BLOSSOM[:2]).hex()
        == "92dd80" + "04" + "0a" + "20" + "00" + "0000" + "a5887b39b554"
    )
    assert pack_palette_xy(0.8, 0.9) == bytes([0xFF, 0xFF, 0xFF])
    assert remove_scene_payload(0xDD92, 0x80).hex() == "92dd80"
    assert add_empty_scene_payload(0xDD92, 0x0A, 4).hex() == "92dd0a" + "0400" + "00"
    assert store_scene_payload(0xDD92, 0x0A).hex() == "92dd0a"
    assert recall_scene_payload(0xDD92, 0x0A).hex() == "92dd0a"
    assert recall_scene_payload(0xDD92, 0x0A, 25).hex() == "92dd0a" + "1900"
    assert (deciseconds(2.5), deciseconds(-1), deciseconds(7000)) == (25, 0, 0xFFFF)
    assert move_to_level_payload(0xC8, 4).hex() == "c8" + "0400"
    assert move_to_level_payload(255, 15).hex() == "fe" + "0f00"
    assert [level_from_percent(p) for p in (0, 20, 50, 100)] == [1, 0x34, 0x80, 254]


def test_hue_recall_payload() -> None:
    # as six Hue lamps took it: group, scene, flags (transition, brightness), transition, level
    payload = hue_recall_payload(0xD80D, 13, brightness=101, transition=2)
    assert payload == bytes.fromhex("0dd80d03020065")
    # without a transition only the brightness flag; the level is limited to 254
    assert hue_recall_payload(0xDD92, 0x0C, brightness=255).hex() == "92dd0c" + "02" + "fe"
    # without a brightness only the transition flag (18000 = 0x4650)
    assert hue_recall_payload(0xDD92, 0x0C, transition=18000).hex() == "92dd0c" + "01" + "5046"
    with pytest.raises(ValueError, match="brightness or transition"):
        hue_recall_payload(0xDD92, 0x0C)


def test_add_scene_payload() -> None:
    content = SceneContent(level=0xCB, x=0x1234, y=0x5678)
    assert (
        add_scene_payload(0xDD92, 0x80, content, 4).hex()
        == (
            "92dd80" + "0400" + "00"  # group, scene, transition, empty name
            "0600" + "01" + "01"  # on/off: on
            "0800" + "01" + "cb"  # level
            "0003" + "04" + "3412" + "7856"  # colour: current x, current y
        )
    )


@pytest.mark.parametrize(
    ("scene_id", "content", "fill_xy", "expected"),
    [
        (
            0x0B,
            StaticSceneContent(level=0x8F, mireds=447),
            False,
            "92dd0b040000" + "06000101" + "0800018f" + "00030d0000000000000000000000bf01",
        ),
        (
            0x0B,
            StaticSceneContent(level=0x8F, mireds=None),
            False,
            "92dd0b040000" + "06000101" + "0800018f",
        ),
        (
            0x0A,
            StaticSceneContent(level=0x99, mireds=370),
            True,
            "92dd0a040000" + "06000101" + "08000199" + "00030d87751e69000000000000007201",
        ),
        (
            0x20,
            StaticSceneContent(level=0xC8, mireds=None, xy=(0.5, 0.25)),
            False,
            "92dd20040000" + "06000101" + "080001c8" + "00030400800040",
        ),
        (
            0x20,
            StaticSceneContent(level=0x8F, mireds=447, on=False),
            False,
            "92dd20040000" + "06000100",
        ),
    ],
    ids=["ct", "no_ct", "fill_xy", "xy_color", "off"],
)
def test_add_static_scene_payload(
    scene_id: int, content: StaticSceneContent, fill_xy: bool, expected: str
) -> None:
    assert add_static_scene_payload(0xDD92, scene_id, content, 4, fill_xy=fill_xy).hex() == expected


@pytest.mark.parametrize(
    ("mireds", "xy"),
    [
        (153, (0.3129, 0.3231)),
        (370, (0.4591, 0.4106)),
        (500, (0.5269, 0.4133)),
        (600, (0.5646, 0.4029)),
        (667, (0.5857, 0.3931)),
        (1000, (0.6528, 0.3445)),
        (2000, (0.6528, 0.3445)),
    ],
)
def test_planckian_xy(mireds: int, xy: tuple[float, float]) -> None:
    assert planckian_xy(mireds) == pytest.approx(xy, abs=1e-4)


@pytest.mark.parametrize(
    ("xy", "min_mireds", "max_mireds", "expected"),
    [
        # Deep red -> warmest white; deep blue -> coolest white
        ((0.69, 0.30), None, None, 500),
        ((0.14, 0.05), None, None, 153),
        # Exact points on the Planckian locus round-trip cleanly
        (planckian_xy(153), None, None, 153),
        (planckian_xy(370), None, None, 370),
        (planckian_xy(500), None, None, 500),
        # Custom bulb mired limits and clamped/zero bounds
        ((0.69, 0.30), 153, 454, 454),
        ((0.14, 0.05), 200, 500, 200),
        ((0.69, 0.30), 20, 900, 600),
        ((0.69, 0.30), 0, 0, 500),
    ],
)
def test_nearest_planckian_mireds(
    xy: tuple[float, float],
    min_mireds: int | None,
    max_mireds: int | None,
    expected: int,
) -> None:
    assert nearest_planckian_mireds(xy, min_mireds, max_mireds) == expected


def test_gradient_scene_payload_matches_bridge() -> None:
    content = GradientSceneContent.from_gradient(GRADIENT_5, 60)
    assert (
        gradient_scene_payload(0xF7A8, 0x1E, content, 4).hex()
        == "a8f71e5301019904001350000000100d5c5ac4d6446312ccc97d88065c2800"
    )


def test_hue_effect_payload() -> None:
    # flags: on (0x0001) and effect type (0x0020); speed 0.5 adds 0x0080 and scales to 0x80
    assert hue_effect_payload(EFFECT_CANDLE).hex() == "2100" + "01" + "01"
    assert hue_effect_payload(EFFECT_CANDLE, speed=0.5).hex() == "a100" + "01" + "01" + "80"
    # on, brightness (clamped to 254), xy scaled to 0xFFFF, fade and effect
    payload = hue_effect_payload(EFFECT_FIRE, brightness=255, xy=(0.5, 0.25), transition=15)
    assert payload.hex() == "3b00" + "01" + "fe" + "0080" + "0040" + "0f00" + "02"
    # on, brightness, mirek, fade, effect and speed in field order
    payload = hue_effect_payload(
        EFFECT_SPARKLE, brightness=128, mireds=370, transition=4, speed=0.25
    )
    assert payload.hex() == "b700" + "01" + "80" + "7201" + "0400" + "0a" + "40"
    assert hue_stop_effect_payload() == bytes.fromhex("200000")


def test_xy_packing_and_input_validation() -> None:
    assert pack_palette_xy(-0.5, 1.5) == pack_palette_xy(0.0, 1.0)
    assert SceneContent.from_xy((-0.2, 1.4), 100) == SceneContent.from_xy((0.0, 1.0), 100)
    assert hue_effect_payload(EFFECT_CANDLE, xy=(-0.1, 1.2)) == hue_effect_payload(
        EFFECT_CANDLE, xy=(0.0, 1.0)
    )
    # S6: zero brightness/level clamps to 1; out-of-range/NaN speed and zero mireds raise
    assert dynamic_palette_payload(0, 0x80, BLOSSOM[:1], brightness=0) == dynamic_palette_payload(
        0, 0x80, BLOSSOM[:1], brightness=1
    )
    assert hue_recall_payload(0, 0x0C, brightness=0) == hue_recall_payload(0, 0x0C, brightness=1)
    assert move_to_level_payload(0, 4) == move_to_level_payload(1, 4)
    for bad_speed in (-0.1, 1.1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="speed"):
            dynamic_palette_payload(0, 0x80, BLOSSOM[:1], speed=bad_speed)
    for count in (0, 10):
        with pytest.raises(ValueError, match="colours"):
            dynamic_palette_payload(0, 0x80, [(0.3, 0.3)] * count)
    with pytest.raises(ValueError, match="positive"):
        planckian_xy(0)


def test_add_standard_empty_scene_payload() -> None:
    assert add_standard_empty_scene_payload(0xDD92, 0x0A, 4).hex() == "92dd0a" + "0400" + "00"
    assert add_standard_empty_scene_payload(0x0001, 0x20, 300).hex() == "010020" + "2c01" + "00"
    assert add_standard_empty_scene_payload(0xDD92, 0x0A, -5).hex() == "92dd0a" + "0000" + "00"
    assert add_standard_empty_scene_payload(0xDD92, 0x0A, 0x10000).hex() == "92dd0a" + "ffff" + "00"


def test_scene_content_from_xy_level() -> None:
    assert SceneContent.from_xy_level((0.5, 0.25), 200) == SceneContent(
        level=200, x=0x8000, y=0x4000
    )
    assert SceneContent.from_xy_level((0.5, 0.25), 0).level == 1
    assert SceneContent.from_xy_level((0.5, 0.25), -10).level == 1
    assert SceneContent.from_xy_level((0.5, 0.25), 300).level == MAX_LEVEL
    assert SceneContent.from_xy_level((-0.2, 1.4), 200) == SceneContent.from_xy_level(
        (0.0, 1.0), 200
    )
