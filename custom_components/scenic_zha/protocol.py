"""
ZCL frames for Hue dynamic palettes, standard and saved scenes and the scenes they start from.

Pure encoding, no Home Assistant or zigpy imports.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import itertools
import math
import struct
from typing import Final

MANUFACTURER_SIGNIFY: Final = 0x100B
CLUSTER_ON_OFF: Final = 0x0006
CLUSTER_LEVEL: Final = 0x0008
CLUSTER_SCENES: Final = 0x0005
CLUSTER_COLOR: Final = 0x0300
CLUSTER_HUE_EFFECTS: Final = 0xFC03

CMD_ADD_SCENE: Final = 0x00
CMD_REMOVE_SCENE: Final = 0x02
CMD_STORE_SCENE: Final = 0x04
CMD_RECALL_SCENE: Final = 0x05
CMD_ENHANCED_ADD_SCENE: Final = 0x40
CMD_MOVE_TO_LEVEL: Final = 0x00  # Level cluster, without on/off
CMD_DYNAMIC_PALETTE: Final = 0x00  # manufacturer specific, same id as Add Scene
CMD_ADD_HUE_SCENE: Final = 0x02  # manufacturer specific, same id as Remove Scene
CMD_HUE_EFFECT: Final = 0x00  # Hue effects cluster (0xFC03)

ATTR_HUE_FEATURES: Final = 0x0001  # manufacturer specific bitmap of the Hue effects cluster
FEATURE_GRADIENT: Final = 0x08

# effect ids captured on the Hue effects cluster (0xFC03)
EFFECT_NONE: Final = 0x00
EFFECT_CANDLE: Final = 0x01
EFFECT_FIRE: Final = 0x02
EFFECT_PRISM: Final = 0x03
EFFECT_SPARKLE: Final = 0x0A
EFFECT_OPAL: Final = 0x0B
EFFECT_GLISTEN: Final = 0x0C
EFFECT_UNDERWATER: Final = 0x0E
EFFECT_COSMOS: Final = 0x0F
EFFECT_SUNBEAM: Final = 0x10
EFFECT_ENCHANT: Final = 0x11

STATUS_SUCCESS: Final = 0x00
STATUS_UNSUP_CLUSTER_COMMAND: Final = 0x81
STATUS_UNSUP_MANUF_CLUSTER_COMMAND: Final = 0x83
STATUS_INVALID_FIELD: Final = 0x85
STATUS_INSUFFICIENT_SPACE: Final = 0x89
STATUS_UNSUPPORTED_CLUSTER: Final = 0xC3
UNSUPPORTED_SCENE_STATUSES: Final[frozenset[int]] = frozenset(
    {
        STATUS_UNSUP_CLUSTER_COMMAND,
        STATUS_UNSUP_MANUF_CLUSTER_COMMAND,
        STATUS_UNSUPPORTED_CLUSTER,
    }
)

MAX_PALETTE_COLORS: Final = 9
MAX_LEVEL: Final = 254

_FC_CLUSTER_SPECIFIC: Final = 0x01
_FC_MANUFACTURER_SPECIFIC: Final = 0x04
_FC_DISABLE_DEFAULT_RESPONSE: Final = 0x10

_FLAG_TRANSITION: Final = 0x01
_FLAG_BRIGHTNESS: Final = 0x02
_FLAG_PALETTE: Final = 0x04
_FLAG_SPEED: Final = 0x08

# flags of the Hue effects state (bifrost's numbering; the fields follow in a fixed order,
# gradient colours before gradient params)
_STATE_ON: Final = 0x0001
_STATE_BRIGHTNESS: Final = 0x0002
_STATE_COLOR_MIREK: Final = 0x0004
_STATE_COLOR_XY: Final = 0x0008
_STATE_FADE: Final = 0x0010
_STATE_EFFECT_TYPE: Final = 0x0020
_STATE_GRADIENT_PARAMS: Final = 0x0040
_STATE_EFFECT_SPEED: Final = 0x0080
_STATE_GRADIENT_COLORS: Final = 0x0100

# palette xy is packed in 12 bits per axis, scaled to these maxima (fitted on Hue bridge frames)
_PALETTE_MAX_X: Final = 0.7347
_PALETTE_MAX_Y: Final = 0.8341
_ZCL_MAX_XY: Final = 0xFEFF
# Kelvin where the cubic splines of the Planckian locus (Kang et al. 2002) change
_LOCUS_SPLIT: Final = 4000
_LOCUS_WARM_SPLIT: Final = 2222
_PLANCKIAN_MIN_KELVIN: Final = 1000.0
_PLANCKIAN_KANG_MIN_KELVIN: Final = 1667.0
_PLANCKIAN_MAX_KELVIN: Final = 25000.0
_LOW_PLANCKIAN_XY: Final[tuple[tuple[float, float, float], ...]] = (
    (1000.0, 0.6528, 0.3445),
    (1100.0, 0.6383, 0.3567),
    (1200.0, 0.6250, 0.3675),
    (1300.0, 0.6119, 0.3772),
    (1400.0, 0.5987, 0.3858),
    (1500.0, 0.5857, 0.3931),
    (1600.0, 0.5732, 0.3993),
    (1667.0, 0.564638, 0.402887),
)
DEFAULT_MIN_MIREDS: Final = 153
DEFAULT_MAX_MIREDS: Final = 500
_PLANCKIAN_MIN_MIREDS: Final = 40
_PLANCKIAN_MAX_MIREDS: Final = 600
_PLANCKIAN_COARSE_STEP: Final = 8

# D65 white point and Philips Hue Gamut C triangle vertices (R, G, B)
WHITE_D65: Final = (0.3127, 0.3290)
GAMUT_C: Final = ((0.6915, 0.3083), (0.17, 0.7), (0.1532, 0.0475))
_GAMUT_VERTICES: Final = len(GAMUT_C)
_GAMUT_EPS: Final = 1e-6
_GAMUT_DENOM_EPS: Final = 1e-9
_GAMUT_MIN_REACH: Final = 0.85
_GAMUT_MAX_REACH: Final = 0.95
_GAMUT_TARGET_REACH: Final = 0.98


@dataclass(frozen=True, slots=True)
class SceneContent:
    """
    State a lamp stores for a scene: on, level and colour.

    :param level: Level 1..254.
    :param x: ZCL CurrentX (CIE x * 65536).
    :param y: ZCL CurrentY (CIE y * 65536).
    """

    level: int
    x: int
    y: int

    @classmethod
    def from_xy(cls, xy: tuple[float, float], brightness: float) -> SceneContent:
        """
        Build the content from CIE xy and a Hue style brightness percentage.

        :param xy: CIE 1931 colour.
        :param brightness: Brightness in percent (0..100); 0 is the lowest level, not off.
        """
        x, y = _zcl_xy(xy)
        return cls(level=level_from_percent(brightness), x=x, y=y)

    @classmethod
    def from_xy_level(cls, xy: tuple[float, float], level: int) -> SceneContent:
        """
        Build the content from CIE xy and a ZCL level (`1..254`).

        :param xy: CIE 1931 colour.
        :param level: ZCL level, clamped into `1..254`.
        """
        x, y = _zcl_xy(xy)
        return cls(level=max(1, min(MAX_LEVEL, level)), x=x, y=y)


@dataclass(frozen=True, slots=True)
class StaticSceneContent:
    """
    State a lamp stores for a standard or saved scene: on, level and colour temperature or colour.

    :param level: Level 1..254.
    :param mireds: Colour temperature in mired; None with `xy`, or for a lamp without colour
        temperature, which stores on and level only.
    :param xy: Colour as CIE 1931 xy, stored instead of a colour temperature.
    :param on: Whether the lamp is on; a lamp that is off stores only that.
    :param stored_state: Cache marker set when a Signify lamp stored the scene via `set_lamp`
        and Store Scene instead of Enhanced Add Scene, so older ZLL cache entries rewrite.
    """

    level: int
    mireds: int | None
    xy: tuple[float, float] | None = None
    on: bool = True
    stored_state: bool = False


@dataclass(frozen=True, slots=True)
class GradientSceneContent:
    """
    State a gradient lamp stores for a scene: on, level and gradient.

    :param level: Level 1..254.
    :param points: Gradient colours as CIE xy.
    """

    level: int
    points: tuple[tuple[float, float], ...]

    @classmethod
    def from_gradient(
        cls, points: Sequence[tuple[float, float]], brightness: float
    ) -> GradientSceneContent:
        """
        Build the content from a Hue gradient and a Hue style brightness percentage.

        :param points: Gradient colours as CIE xy.
        :param brightness: Brightness in percent (0..100); 0 is the lowest level, not off.
        """
        return cls(level=level_from_percent(brightness), points=tuple(points))


def level_from_percent(brightness: float) -> int:
    """Return the level 1..254 for a brightness percentage, as the Hue bridge maps it."""
    return max(1, min(MAX_LEVEL, 1 + math.floor(brightness * 253 / 100 + 0.5)))


def deciseconds(seconds: float) -> int:
    """Return seconds in ZCL 1/10 s units, clamped to 0..0xFFFF."""
    return max(0, min(0xFFFF, round(seconds * 10)))


def richer_xy(xy: tuple[float, float]) -> tuple[float, float] | None:
    """
    Return a vivid colour pushed to 98% of Hue's Gamut C edge along the same hue ray.

    Applies only to colours between 85% and 95% of the way from D65 white to the Gamut C
    boundary; returns None for softer colours, colours already near the edge, or white.

    :param xy: CIE 1931 xy colour.
    """
    dx, dy = xy[0] - WHITE_D65[0], xy[1] - WHITE_D65[1]
    if abs(dx) < _GAMUT_EPS and abs(dy) < _GAMUT_EPS:
        return None
    for i, a in enumerate(GAMUT_C):
        b = GAMUT_C[(i + 1) % _GAMUT_VERTICES]
        ex, ey = b[0] - a[0], b[1] - a[1]
        denom = dx * ey - dy * ex
        if abs(denom) < _GAMUT_DENOM_EPS:
            continue
        ax, ay = a[0] - WHITE_D65[0], a[1] - WHITE_D65[1]
        t = (ax * ey - ay * ex) / denom
        u = (ax * dy - ay * dx) / denom
        if t > 0 and -_GAMUT_EPS <= u <= 1 + _GAMUT_EPS:
            reach = 1.0 / t
            if _GAMUT_MIN_REACH <= reach <= _GAMUT_MAX_REACH:
                scale = _GAMUT_TARGET_REACH * t
                return (round(WHITE_D65[0] + scale * dx, 4), round(WHITE_D65[1] + scale * dy, 4))
            return None
    return None


def planckian_xy(mireds: float) -> tuple[float, float]:
    """
    Return the CIE 1931 xy of a colour temperature on the Planckian locus.

    Uses the CIE 1931 2-degree locus table interpolated linearly for 1000..1667 K and the cubic
    spline of Kang et al. (2002) for 1667..25000 K; temperatures outside 1000..25000 K are
    limited to that range.

    :param mireds: Colour temperature in mired.
    :raises ValueError: `mireds` is not positive.
    """
    if mireds <= 0:
        raise ValueError(f"mireds must be positive, got {mireds}")
    kelvin = min(_PLANCKIAN_MAX_KELVIN, max(_PLANCKIAN_MIN_KELVIN, 1_000_000 / mireds))
    if kelvin < _PLANCKIAN_KANG_MIN_KELVIN:
        for (k0, x0, y0), (k1, x1, y1) in itertools.pairwise(_LOW_PLANCKIAN_XY):
            if k0 <= kelvin <= k1:
                frac = (kelvin - k0) / (k1 - k0)
                return (x0 + (x1 - x0) * frac, y0 + (y1 - y0) * frac)
        return (_LOW_PLANCKIAN_XY[0][1], _LOW_PLANCKIAN_XY[0][2])
    t = 1000 / kelvin
    if kelvin <= _LOCUS_SPLIT:
        x = -0.2661239 * t**3 - 0.2343589 * t**2 + 0.8776956 * t + 0.179910
    else:
        x = -3.0258469 * t**3 + 2.1070379 * t**2 + 0.2226347 * t + 0.240390
    if kelvin <= _LOCUS_WARM_SPLIT:
        y = -1.1063814 * x**3 - 1.34811020 * x**2 + 2.18555832 * x - 0.20219683
    elif kelvin <= _LOCUS_SPLIT:
        y = -0.9549476 * x**3 - 1.37418593 * x**2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x**3 - 5.87338670 * x**2 + 3.75112997 * x - 0.37001483
    return x, y


def _cie1960_uv(x: float, y: float) -> tuple[float, float]:
    """Return CIE 1960 UCS `(u, v)` coordinates for chromaticity `(x, y)`."""
    denom = -2.0 * x + 12.0 * y + 3.0
    if denom <= 0.0:
        return (0.0, 0.0)
    return (4.0 * x / denom, 6.0 * y / denom)


def nearest_planckian_mireds(
    xy: tuple[float, float],
    min_mireds: int | None = None,
    max_mireds: int | None = None,
) -> int:
    """
    Return the integer mired on the Planckian locus closest to `xy` in CIE 1960 UCS.

    :param xy: Target CIE 1931 xy colour.
    :param min_mireds: Coolest lower mired bound; defaults to 153.
    :param max_mireds: Warmest upper mired bound; defaults to 500.
    """
    lo_raw = DEFAULT_MIN_MIREDS if min_mireds is None or min_mireds <= 0 else min_mireds
    hi_raw = DEFAULT_MAX_MIREDS if max_mireds is None or max_mireds <= 0 else max_mireds
    lo = max(_PLANCKIAN_MIN_MIREDS, min(_PLANCKIAN_MAX_MIREDS, lo_raw))
    hi = max(lo, min(_PLANCKIAN_MAX_MIREDS, hi_raw))
    u0, v0 = _cie1960_uv(xy[0], xy[1])

    def _dist_sq(mireds: int) -> float:
        u, v = _cie1960_uv(*planckian_xy(mireds))
        return (u - u0) ** 2 + (v - v0) ** 2

    coarse = list(range(lo, hi + 1, _PLANCKIAN_COARSE_STEP))
    if coarse[-1] != hi:
        coarse.append(hi)
    best = min(coarse, key=_dist_sq)
    fine_lo = max(lo, best - _PLANCKIAN_COARSE_STEP)
    fine_hi = min(hi, best + _PLANCKIAN_COARSE_STEP)
    return min(range(fine_lo, fine_hi + 1), key=_dist_sq)


def zcl_frame(
    tsn: int,
    command_id: int,
    payload: bytes,
    *,
    manufacturer: int | None = None,
    disable_default_response: bool = False,
) -> bytes:
    """Return a cluster specific client-to-server ZCL frame."""
    frame_control = _FC_CLUSTER_SPECIFIC
    if manufacturer is not None:
        frame_control |= _FC_MANUFACTURER_SPECIFIC
    if disable_default_response:
        frame_control |= _FC_DISABLE_DEFAULT_RESPONSE
    header = bytes([frame_control])
    if manufacturer is not None:
        header += struct.pack("<H", manufacturer)
    return header + bytes([tsn, command_id]) + payload


def dynamic_palette_payload(
    group_id: int,
    scene_id: int,
    colors: Sequence[tuple[float, float]],
    *,
    speed: float | None = None,
    brightness: int | None = None,
    transition: int | None = None,
) -> bytes:
    """
    Return the payload of the dynamic palette command.

    The lamps first apply the stored scene (group_id, scene_id), then animate the palette
    starting at the palette colour nearest to the stored colour.

    :param group_id: Group of the stored scene.
    :param scene_id: Id of the stored scene.
    :param colors: Palette colours as CIE xy, at most 9.
    :param speed: Animation speed 0..1.
    :param brightness: Level 1..254 for all lamps instead of the stored level.
    :param transition: Transition time in 1/10 s.
    :raises ValueError: Palette size is outside `1..9`, or `speed` is outside `0..1`.
    """
    if not 0 < len(colors) <= MAX_PALETTE_COLORS:
        raise ValueError(f"a palette needs 1..{MAX_PALETTE_COLORS} colours, got {len(colors)}")
    if speed is not None and (not math.isfinite(speed) or not 0.0 <= speed <= 1.0):
        raise ValueError(f"speed must be between 0 and 1, got {speed}")
    flags, fields = _hue_scene_flags_fields(brightness, transition)
    flags |= _FLAG_PALETTE
    fields += _color_block(colors)
    if speed is not None:
        flags |= _FLAG_SPEED
        fields += bytes([min(255, round(speed * 255))])
    return struct.pack("<HBB", group_id, scene_id, flags) + fields


def hue_recall_payload(
    group_id: int,
    scene_id: int,
    *,
    brightness: int | None = None,
    transition: int | None = None,
) -> bytes:
    """
    Return the payload of the dynamic palette command without a palette.

    Hue lamps apply the stored scene (group_id, scene_id) with the given brightness and/or
    transition in one step, without showing the stored level first. A lamp that stores the
    scene as off stays off.

    :param brightness: Level 1..254 instead of the stored level.
    :param transition: Transition time in 1/10 s.
    :raises ValueError: Neither `brightness` nor `transition` was given.
    """
    if brightness is None and transition is None:
        raise ValueError("hue_recall_payload requires brightness or transition")
    flags, fields = _hue_scene_flags_fields(brightness, transition)
    return struct.pack("<HBB", group_id, scene_id, flags) + fields


def pack_palette_xy(x: float, y: float) -> bytes:
    """Return a palette colour in the 3-byte, 12 bits per axis encoding."""
    cx = max(0.0, min(1.0, x))
    cy = max(0.0, min(1.0, y))
    qx = min(0xFFF, int(cx * 0xFFF / _PALETTE_MAX_X))
    qy = min(0xFFF, int(cy * 0xFFF / _PALETTE_MAX_Y))
    return bytes([qx & 0xFF, ((qx >> 8) & 0x0F) | ((qy & 0x0F) << 4), (qy >> 4) & 0xFF])


def add_scene_payload(
    group_id: int, scene_id: int, content: SceneContent, transition: int
) -> bytes:
    """
    Return the payload of an Enhanced Add Scene with on, level and colour.

    :param transition: Transition time in 1/10 s used when the scene is applied.
    """
    return (
        add_empty_scene_payload(group_id, scene_id, transition)
        + struct.pack("<HBB", CLUSTER_ON_OFF, 1, 1)
        + struct.pack("<HBB", CLUSTER_LEVEL, 1, content.level)
        + struct.pack("<HBHH", CLUSTER_COLOR, 4, content.x, content.y)
    )


def add_static_scene_payload(
    group_id: int,
    scene_id: int,
    content: StaticSceneContent,
    transition: int,
    *,
    fill_xy: bool = False,
) -> bytes:
    """
    Return the payload of an Enhanced Add Scene with on, level and colour temperature or colour.

    :param transition: Transition time in 1/10 s used when the scene is applied.
    :param fill_xy: Also set x and y to the colour temperature's point on the Planckian
        locus, for lamps that store no colour temperature; a colour lamp recalls such a
        scene in xy mode.
    """
    payload = add_empty_scene_payload(group_id, scene_id, transition)
    payload += struct.pack("<HBB", CLUSTER_ON_OFF, 1, int(content.on))
    if not content.on:
        return payload
    payload += struct.pack("<HBB", CLUSTER_LEVEL, 1, content.level)
    if content.xy is not None:
        # the colour set the palette scenes store
        return payload + struct.pack("<HBHH", CLUSTER_COLOR, 4, *_zcl_xy(content.xy))
    if content.mireds is None:
        return payload
    x, y = _zcl_xy(planckian_xy(content.mireds)) if fill_xy else (0, 0)
    # the colour set as Hue lamps store it; with x and y 0 the lamps recall the scene in
    # colour temperature mode
    return payload + struct.pack(
        "<HBHHHBBBHH", CLUSTER_COLOR, 13, x, y, 0, 0, 0, 0, 0, content.mireds
    )


def add_empty_scene_payload(group_id: int, scene_id: int, transition: int) -> bytes:
    """
    Return the payload of an Enhanced Add Scene without state, to be filled by Store Scene.

    :param transition: Transition time in 1/10 s used when the scene is applied.
    """
    return struct.pack("<HBHB", group_id, scene_id, transition, 0)  # empty scene name


def add_standard_empty_scene_payload(group_id: int, scene_id: int, transition_s: int) -> bytes:
    """
    Return the payload of a standard Add Scene without state, to be filled by Store Scene.

    :param transition_s: Transition time in whole seconds (ZCL Add Scene uses seconds).
    """
    return struct.pack("<HBHB", group_id, scene_id, max(0, min(0xFFFF, transition_s)), 0)


def store_scene_payload(group_id: int, scene_id: int) -> bytes:
    """Return the payload of a Store Scene, which stores the lamp's current state."""
    return _scene_ref(group_id, scene_id)


def recall_scene_payload(group_id: int, scene_id: int, transition: int | None = None) -> bytes:
    """
    Return the payload of a Recall Scene.

    :param transition: Transition time in 1/10 s instead of the stored one.
    """
    payload = _scene_ref(group_id, scene_id)
    return payload if transition is None else payload + struct.pack("<H", transition)


def move_to_level_payload(level: int, transition: int) -> bytes:
    """
    Return the payload of a Move to Level (without on/off).

    :param level: Level 1..254.
    :param transition: Transition time in 1/10 s.
    """
    return struct.pack("<BH", max(1, min(MAX_LEVEL, level)), transition)


def gradient_scene_payload(
    group_id: int, scene_id: int, content: GradientSceneContent, transition: int
) -> bytes:
    """
    Return the payload of the Signify Add Scene with on, level and gradient.

    :param transition: Transition time in 1/10 s used when the scene is applied.
    """
    flags = (
        _STATE_ON
        | _STATE_BRIGHTNESS
        | _STATE_FADE
        | _STATE_GRADIENT_COLORS
        | _STATE_GRADIENT_PARAMS
    )
    return (
        struct.pack("<HBHBBH", group_id, scene_id, flags, 1, content.level, transition)
        + _color_block(content.points)
        # gradient params: scale (the point count as fixed point 5.3) and offset
        + bytes([len(content.points) << 3, 0x00])
    )


def remove_scene_payload(group_id: int, scene_id: int) -> bytes:
    """Return the payload of a standard Remove Scene."""
    return _scene_ref(group_id, scene_id)


def hue_effect_payload(
    effect_id: int,
    *,
    brightness: int | None = None,
    xy: tuple[float, float] | None = None,
    mireds: int | None = None,
    transition: int | None = None,
    speed: float | None = None,
) -> bytes:
    """
    Return the payload of the Hue effects state command (`0xFC03`, command `0x00`).

    Turns the lamp on and starts `effect_id` with any optional brightness, colour,
    transition and speed. When `speed` is None, the speed field is left out so the lamp
    keeps its native default speed for the effect.

    :param effect_id: Effect id (for example `EFFECT_CANDLE`).
    :param brightness: Level 1..254, clamped into that range.
    :param xy: Colour as CIE 1931 xy; mutually exclusive with `mireds`.
    :param mireds: Colour temperature in mired; mutually exclusive with `xy`.
    :param transition: Transition time in 1/10 s.
    :param speed: Animation speed 0..1; None omits the speed byte.
    :raises ValueError: Both `xy` and `mireds` were given, or `speed` is outside `0..1`.
    """
    if xy is not None and mireds is not None:
        raise ValueError("cannot set both xy and mireds")
    if speed is not None and not 0.0 <= speed <= 1.0:
        raise ValueError(f"speed must be between 0 and 1, got {speed}")
    flags = _STATE_ON | _STATE_EFFECT_TYPE
    fields = bytes([1])
    if brightness is not None:
        flags |= _STATE_BRIGHTNESS
        fields += bytes([max(1, min(MAX_LEVEL, brightness))])
    if mireds is not None:
        flags |= _STATE_COLOR_MIREK
        fields += struct.pack("<H", mireds)
    if xy is not None:
        flags |= _STATE_COLOR_XY
        fields += struct.pack("<HH", *_effect_xy(xy))
    if transition is not None:
        flags |= _STATE_FADE
        fields += struct.pack("<H", transition)
    fields += bytes([effect_id])
    if speed is not None:
        flags |= _STATE_EFFECT_SPEED
        fields += bytes([min(255, round(speed * 255))])
    return struct.pack("<H", flags) + fields


def hue_stop_effect_payload() -> bytes:
    """Return the `0xFC03` payload that stops a running Hue effect without touching power."""
    return struct.pack("<HB", _STATE_EFFECT_TYPE, EFFECT_NONE)


def _hue_scene_flags_fields(brightness: int | None, transition: int | None) -> tuple[int, bytes]:
    """Return `(flags, fields)` for optional transition and brightness on Hue scene commands."""
    flags, fields = 0, b""
    if transition is not None:
        flags |= _FLAG_TRANSITION
        fields += struct.pack("<H", transition)
    if brightness is not None:
        flags |= _FLAG_BRIGHTNESS
        fields += bytes([max(1, min(MAX_LEVEL, brightness))])
    return flags, fields


def _scene_ref(group_id: int, scene_id: int) -> bytes:
    """Return the packed group and scene id reference."""
    return struct.pack("<HB", group_id, scene_id)


def _scale_xy(xy: tuple[float, float], scale: int, ceiling: int) -> tuple[int, int]:
    """Scale clamped CIE xy coordinates by `scale` and cap each axis at `ceiling`."""
    return (
        min(ceiling, round(max(0.0, min(1.0, xy[0])) * scale)),
        min(ceiling, round(max(0.0, min(1.0, xy[1])) * scale)),
    )


def _effect_xy(xy: tuple[float, float]) -> tuple[int, int]:
    """Return CIE xy scaled to 0xFFFF as captured on the Hue effects cluster (`0xFC03`)."""
    return _scale_xy(xy, 0xFFFF, 0xFFFF)


def _zcl_xy(xy: tuple[float, float]) -> tuple[int, int]:
    """Return CIE xy as ZCL CurrentX and CurrentY."""
    return _scale_xy(xy, 65536, _ZCL_MAX_XY)


def _color_block(colors: Sequence[tuple[float, float]]) -> bytes:
    """Return a size prefixed block of packed colours, as palettes and gradients send them."""
    block = bytes([len(colors) << 4, 0x00, 0x00, 0x00]) + b"".join(
        pack_palette_xy(*xy) for xy in colors
    )
    return bytes([len(block)]) + block
