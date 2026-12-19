"""Data models for palettes, scenes, smart schedules, zones, zone states and lamps."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from itertools import pairwise
import math
from typing import Any

# like the Hue bridge: scenes of a real group would be lost when a lamp leaves that group
# or when a Remove All Scenes is sent to it
SCENE_GROUP = 0x0000
DEFAULT_EFFECT_SPEED = 0.5  # Hue Bridge midpoint speed (~0x80 on 0xFC03)

# keys of the built-in smart scenes, in the order the zones offer them
SMART_SCENE_KEYS = (
    "natural_light",
    "golden_hours",
    "natures_colours",
)
MIN_SMART_SCENE_SLOTS = 2
MAX_SMART_SCENE_SLOTS = 24
DEFAULT_SMART_TRANSITION = 60
MAX_SMART_TRANSITION = 1800
MAX_SOLAR_OFFSET_MINUTES = 720
MAX_NAME_LENGTH = 50
MAX_EFFECT_COLOR_PRESETS = 4
_MIN_EFFECT_VARIANT_PRESET = 2
_MIN_EFFECT_BRIGHTNESS_PCT = 1.0
_MAX_EFFECT_BRIGHTNESS_PCT = 100.0
_XY_PAIR_LEN = 2
_MAX_HOUR = 23
_MAX_MINUTE = 59
_MIN_GAP_FIXED_SLOTS = 2
_MINUTES_PER_DAY = 24 * 60
_SECONDS_PER_MINUTE = 60

# keys of the standard scenes, in the order the zones offer them
STANDARD_SCENE_KEYS = (
    "dimmed",
    "relax",
    "read",
    "bright",
    "nightlight",
    "concentrate",
    "energize",
    "rest",
    "cool_bright",
    "daylight_bright",
)

# default built-in scenes for a newly added or reset zone
DEFAULT_ZONE_SMART_SCENES: tuple[str, ...] = ("natural_light",)
DEFAULT_ZONE_STANDARD_SCENES: tuple[str, ...] = (
    "cool_bright",
    "read",
    "concentrate",
    "energize",
    "relax",
    "rest",
    "nightlight",
)
DEFAULT_ZONE_SCENES: tuple[str, ...] = (
    *DEFAULT_ZONE_SMART_SCENES,
    *DEFAULT_ZONE_STANDARD_SCENES,
)

# keys of the native Hue effects, in the order the zones offer them
EFFECT_KEYS = (
    "candle",
    "fire",
    "glisten",
    "sparkle",
    "underwater",
    "cosmos",
    "sunbeam",
    "enchant",
    "prism",
    "opal",
)


def effect_translation_key(key: str) -> str:
    """Return the entity translation key corresponding to a built-in effect scene key."""
    return key.replace(":", "_")


def parse_builtin_effect_key(key: str) -> tuple[str, int] | None:
    """Return `(base, preset)` if `key` matches a built-in effect key syntax, else None."""
    if key in EFFECT_KEYS:
        return (key, 1)
    base, sep, suffix = key.partition(":")
    if (
        sep
        and base in EFFECT_KEYS
        and suffix.isdigit()
        and _MIN_EFFECT_VARIANT_PRESET <= (preset := int(suffix)) <= MAX_EFFECT_COLOR_PRESETS
        and suffix == str(preset)
    ):
        return (base, preset)
    return None


class PaletteSource(StrEnum):
    """Where a palette comes from."""

    BUILTIN = "builtin"
    CUSTOM = "custom"


class SceneKind(StrEnum):
    """What kind of scene a zone offers under a key."""

    SMART = "smart"
    STANDARD = "standard"
    SAVED = "saved"
    EFFECT = "effect"
    PALETTE = "palette"


class ActivationSource(StrEnum):
    """What started a scene on a zone."""

    USER = "user"
    SMART = "smart"


class TimeSlotKind(StrEnum):
    """How a smart scene slot's start time is anchored."""

    TIME = "time"
    SUNRISE = "sunrise"
    SUNSET = "sunset"


class LampKind(StrEnum):
    """What a lamp in a zone can do with a palette."""

    DYNAMIC = "dynamic"  # Signify colour lamp that animates the palette itself
    COLOR = "color"
    COLOR_TEMP = "color_temp"
    PLAIN = "plain"
    ON_OFF = "on_off"  # no brightness


class GradientMode(StrEnum):
    """How a gradient lamp spreads the gradient points, as Hue names it."""

    INTERPOLATED_PALETTE = "interpolated_palette"
    INTERPOLATED_PALETTE_MIRRORED = "interpolated_palette_mirrored"
    RANDOM_PIXELATED = "random_pixelated"
    SEGMENTED_PALETTE = "segmented_palette"


@dataclass(frozen=True, slots=True)
class PaletteColor:
    """
    A palette colour.

    :param x: CIE 1931 x.
    :param y: CIE 1931 y.
    :param brightness: Brightness in percent (0..100).
    """

    x: float
    y: float
    brightness: float

    @property
    def xy(self) -> tuple[float, float]:
        """Return the colour as an xy tuple."""
        return (self.x, self.y)


@dataclass(frozen=True, slots=True)
class ColorTemperature:
    """Colour temperature entry of a palette, for lamps without colour."""

    mirek: int
    brightness: float


@dataclass(frozen=True, slots=True)
class Gradient:
    """
    Colours a gradient lamp shows along its length.

    :param points: Colours as CIE xy, from one end to the other.
    :param mode: How the lamp spreads the points.
    """

    points: tuple[tuple[float, float], ...]
    mode: GradientMode = GradientMode.INTERPOLATED_PALETTE


@dataclass(slots=True)
class Palette:
    """
    A dynamic scene palette.

    :param palette_id: Stable id, unique in the library.
    :param name: Display name; built-in palettes show their translated name instead.
    :param source: Built-in or custom.
    :param colors: Colours the lamps animate through, in order.
    :param speed: Animation speed 0..1.
    :param color_temperature: Colour temperature for lamps without colour.
    :param category: Scene gallery category for built-in palettes, empty for custom palettes.
    """

    palette_id: str
    name: str
    source: PaletteSource
    colors: list[PaletteColor]
    speed: float
    color_temperature: ColorTemperature | None = None
    category: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict."""
        data = asdict(self)
        if not self.category:
            del data["category"]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Palette:
        """Create from the stored dict."""
        color_temperature = data.get("color_temperature")
        return cls(
            palette_id=data["palette_id"],
            name=data["name"],
            source=PaletteSource(data["source"]),
            colors=[PaletteColor(**color) for color in data["colors"]],
            speed=data["speed"],
            color_temperature=(
                ColorTemperature(**color_temperature) if color_temperature else None
            ),
            category=data.get("category", ""),
        )


@dataclass(frozen=True, slots=True)
class StandardScene:
    """
    A standard scene: a white a zone offers, stored in the lamps under the zone's group.

    :param key: Stable id, also the translation key of its name.
    :param scene_id: ZCL scene id.
    :param brightness: Brightness in percent (0..100).
    :param mireds: Colour temperature in mired.
    :param xy: Colour as CIE 1931 xy, stored on colour lamps instead of `mireds` when set.
    """

    key: str
    scene_id: int
    brightness: float
    mireds: int
    xy: tuple[float, float] | None = None


@dataclass(frozen=True, slots=True)
class EffectColorChip:
    """
    A colour preset of a native Hue effect, either CIE xy or a colour temperature.

    :param xy: Colour as CIE 1931 xy, None when `mireds` is set.
    :param mireds: Colour temperature in mired, None when `xy` is set.
    :param name: Official English Hue colour preset label.
    """

    xy: tuple[float, float] | None = None
    mireds: int | None = None
    name: str = ""


@dataclass(frozen=True, slots=True)
class HueEffect:
    """
    A native Hue lamp effect sent on the Hue effects cluster (`0xFC03`).

    :param key: Stable id, also the translation key of its name.
    :param effect_id: Effect id sent in the `0xFC03` state command.
    :param default_brightness: Default brightness in percent (0..100).
    :param chips: Colour presets of the effect, selected 1..N by `color_preset`.
    :param default_speed: Default animation speed 0..1 when no override is configured.
    :param min_speed: Minimum Hue app slider speed 0..1 for this effect.
    :param max_speed: Maximum Hue app slider speed 0..1 for this effect.
    """

    key: str
    effect_id: int
    default_brightness: float
    chips: tuple[EffectColorChip, ...]
    default_speed: float = DEFAULT_EFFECT_SPEED
    min_speed: float = 0.0
    max_speed: float = 1.0


@dataclass(frozen=True, slots=True)
class EffectScene:
    """
    A selectable Hue effect scene: built-in colour preset or user-defined custom effect.

    :param key: Stable id: `base`, `base:<2..N>`, or `effect:<ulid>`.
    :param base: Key of the underlying firmware effect in `EFFECT_KEYS`.
    :param xy: Colour as CIE 1931 xy, None when `mireds` is set.
    :param mireds: Colour temperature in mired, None when `xy` is set.
    :param brightness: Default brightness in percent (1..100).
    :param speed: Custom effect animation speed 0..1; None for built-in presets.
    :param name: Custom display name, or the built-in preset colour label (`"Purple"`).
    :param preset: 1-based preset index for built-in presets; `1` for custom effects.
    :param source: Built-in or custom.
    """

    key: str
    base: str
    xy: tuple[float, float] | None = None
    mireds: int | None = None
    brightness: float = 100.0
    speed: float | None = None
    name: str = ""
    preset: int = 1
    source: PaletteSource = PaletteSource.BUILTIN

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict for a custom effect."""
        data: dict[str, Any] = {
            "key": self.key,
            "base": self.base,
            "name": self.name,
            "brightness": self.brightness,
            "speed": DEFAULT_EFFECT_SPEED if self.speed is None else self.speed,
        }
        if self.xy is not None:
            data["xy"] = [self.xy[0], self.xy[1]]
        if self.mireds is not None:
            data["mireds"] = self.mireds
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EffectScene:
        """Create a custom `EffectScene` from the stored dict."""
        key = data["key"]
        base = data["base"]
        name = data["name"]
        raw_brightness = data["brightness"]
        raw_speed = data["speed"]
        raw_xy = data.get("xy")
        raw_mireds = data.get("mireds")
        if (
            not isinstance(key, str)
            or not key.startswith("effect:")
            or len(key) <= len("effect:")
            or not isinstance(base, str)
            or base not in EFFECT_KEYS
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > MAX_NAME_LENGTH
        ):
            raise ValueError("Invalid custom effect metadata")
        if (
            isinstance(raw_brightness, bool)
            or not isinstance(raw_brightness, int | float)
            or not math.isfinite(float(raw_brightness))
            or not _MIN_EFFECT_BRIGHTNESS_PCT <= float(raw_brightness) <= _MAX_EFFECT_BRIGHTNESS_PCT
        ):
            raise ValueError("Invalid custom effect brightness")
        if (
            isinstance(raw_speed, bool)
            or not isinstance(raw_speed, int | float)
            or not math.isfinite(float(raw_speed))
            or not 0.0 <= float(raw_speed) <= 1.0
        ):
            raise ValueError("Invalid custom effect speed")
        if (raw_xy is None) == (raw_mireds is None):
            raise ValueError("Custom effect needs either xy or mireds")
        xy: tuple[float, float] | None = None
        mireds: int | None = None
        if raw_xy is not None:
            if (
                not isinstance(raw_xy, list | tuple)
                or len(raw_xy) != _XY_PAIR_LEN
                or any(
                    isinstance(c, bool)
                    or not isinstance(c, int | float)
                    or not math.isfinite(float(c))
                    or not 0.0 <= float(c) <= 1.0
                    for c in raw_xy
                )
            ):
                raise ValueError("Invalid custom effect xy")
            xy = (float(raw_xy[0]), float(raw_xy[1]))
        else:
            if isinstance(raw_mireds, bool) or not isinstance(raw_mireds, int) or raw_mireds <= 0:
                raise ValueError("Invalid custom effect mireds")
            mireds = raw_mireds
        return cls(
            key=key,
            base=base,
            xy=xy,
            mireds=mireds,
            brightness=float(raw_brightness),
            speed=float(raw_speed),
            name=name.strip(),
            preset=1,
            source=PaletteSource.CUSTOM,
        )


@dataclass(frozen=True, slots=True)
class EffectSettings:
    """
    Per-zone saved speed preference for a built-in Hue effect preset.

    :param speed: Saved animation speed `0..1`, or None for the effect's default speed.
    """

    speed: float | None = None

    def is_default(self) -> bool:
        """Return whether the speed matches the effect default."""
        return self.speed is None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict containing only non-default overrides."""
        return {} if self.speed is None else {"speed": self.speed}


@dataclass(frozen=True, slots=True)
class SmartSceneSlot:
    """
    One time slot of a smart scene schedule.

    :param kind: Whether the slot starts at a fixed local clock time, sunrise or sunset.
    :param scene_key: Key of the standard, saved or palette scene to activate for this slot.
    :param hour: Local hour (0..23) when `kind` is `TimeSlotKind.TIME`.
    :param minute: Local minute (0..59) when `kind` is `TimeSlotKind.TIME`.
    :param offset_minutes: Signed offset in minutes from sunrise or sunset when `kind` is solar.
    """

    kind: TimeSlotKind
    scene_key: str
    hour: int = 0
    minute: int = 0
    offset_minutes: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict with only the fields relevant to `kind`."""
        data: dict[str, Any] = {
            "kind": str(self.kind),
            "scene_key": self.scene_key,
        }
        if self.kind is TimeSlotKind.TIME:
            data["hour"] = self.hour
            data["minute"] = self.minute
        elif self.offset_minutes:
            data["offset_minutes"] = self.offset_minutes
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SmartSceneSlot:
        """Create from the stored dict."""
        return cls(
            kind=TimeSlotKind(data["kind"]),
            scene_key=data["scene_key"],
            hour=int(data.get("hour", 0)),
            minute=int(data.get("minute", 0)),
            offset_minutes=int(data.get("offset_minutes", 0)),
        )


@dataclass(frozen=True, slots=True)
class SmartSceneSchedule:
    """
    A 24-hour smart scene schedule made of ordered time slots.

    :param key: Stable id, also the translation key of its name for built-in schedules.
    :param slots: Time slots of the schedule, in canonical day order.
    :param transition: Lead-in transition duration in seconds before each slot boundary.
    :param name: Display name for a custom shared smart scene; empty for built-in schedules.
    """

    key: str
    slots: tuple[SmartSceneSlot, ...]
    transition: int = DEFAULT_SMART_TRANSITION
    name: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict."""
        data: dict[str, Any] = {
            "key": self.key,
            "slots": [slot.to_dict() for slot in self.slots],
            "transition": self.transition,
        }
        if self.name:
            data["name"] = self.name
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SmartSceneSchedule:
        """Create from the stored dict."""
        name = raw if isinstance(raw := data.get("name"), str) else ""
        return cls(
            key=data["key"],
            slots=tuple(SmartSceneSlot.from_dict(slot) for slot in data["slots"]),
            transition=int(data.get("transition", DEFAULT_SMART_TRANSITION)),
            name=name,
        )


@dataclass(frozen=True, slots=True)
class LampState:
    """
    State of a lamp in a saved scene.

    :param on: Whether the lamp is on.
    :param level: Level 1..254; None for an on/off light or a lamp that is off.
    :param mireds: Colour temperature in mired, if the lamp showed one.
    :param xy: Colour as CIE 1931 xy, if the lamp showed one.
    """

    on: bool
    level: int | None = None
    mireds: int | None = None
    xy: tuple[float, float] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict without the fields that are not set."""
        data = {
            "on": self.on,
            "level": self.level,
            "mireds": self.mireds,
            "xy": None if self.xy is None else list(self.xy),
        }
        return {key: value for key, value in data.items() if value is not None}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LampState:
        """Create from the stored dict."""
        xy = data.get("xy")
        return cls(
            on=data["on"],
            level=data.get("level"),
            mireds=data.get("mireds"),
            xy=None if xy is None else tuple(xy),
        )


@dataclass(frozen=True, slots=True)
class CapturedScene:
    """
    A scene saved from the state of a zone's lamps, stored in them under the zone's group.

    :param key: Stable id; it never matches a palette id or the key of a standard scene.
    :param name: Display name.
    :param scene_id: ZCL scene id, unique in the zone.
    :param lamps: State of each lamp by IEEE; lamps without a state are left alone.
    """

    key: str
    name: str
    scene_id: int
    lamps: dict[str, LampState]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict."""
        return {
            "key": self.key,
            "name": self.name,
            "scene_id": self.scene_id,
            "lamps": {ieee: state.to_dict() for ieee, state in self.lamps.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CapturedScene:
        """Create from the stored dict."""
        return cls(
            key=data["key"],
            name=data["name"],
            scene_id=data["scene_id"],
            lamps={ieee: LampState.from_dict(state) for ieee, state in data["lamps"].items()},
        )


@dataclass(slots=True)
class ZoneConfig:
    """
    A room found from ZHA: a ZHA group whose lamps play scenes together, or a single ZHA light.

    :param group_id: Zigbee group id of the ZHA group, None for a single light.
    :param entity_id: Entity registry id of the ZHA group light or of the single light.
    :param clusters: Lists of lamp IEEEs that share a start colour.
    :param palettes: Ids of the palettes offered in the zone.
    :param ieee: IEEE address of the single light, None for a group.
    :param standard_scenes: Keys of the standard scenes offered in the zone, in the order of
        `STANDARD_SCENE_KEYS`.
    :param captured_scenes: Scenes saved from the zone's lamps.
    :param effects: Keys of the native Hue effects offered in the zone (built-in keys in
        `EFFECT_KEYS` / `base:preset` form and custom `effect:<ulid>` keys).
    :param smart_scenes: Keys of the smart scenes offered in the zone, in the order of
        `SMART_SCENE_KEYS`.
    :param smart_scene_schedules: Custom schedules overriding built-in smart scenes by key.
    """

    group_id: int | None
    entity_id: str
    clusters: list[list[str]] = field(default_factory=list)
    palettes: list[str] = field(default_factory=list)
    ieee: str | None = None
    standard_scenes: list[str] = field(default_factory=lambda: list(STANDARD_SCENE_KEYS))
    captured_scenes: list[CapturedScene] = field(default_factory=list)
    effects: list[str] = field(default_factory=list)
    effect_settings: dict[str, EffectSettings] = field(default_factory=dict)
    smart_scenes: list[str] = field(default_factory=list)
    smart_scene_schedules: dict[str, SmartSceneSchedule] = field(default_factory=dict)

    @property
    def zone_id(self) -> str:
        """Return the id of the zone: its group id, or the IEEE of its single light."""
        return str(self.group_id) if self.ieee is None else self.ieee

    @property
    def unique_id(self) -> str:
        """Return the base of the unique ids of the zone's entities."""
        return f"{self.group_id:04x}" if self.ieee is None else self.ieee

    @property
    def scene_group(self) -> int:
        """Return the Zigbee group id storing this zone's standard and saved scenes."""
        return SCENE_GROUP if self.group_id is None else self.group_id

    @property
    def offered_keys(self) -> frozenset[str]:
        """Return all library scene keys offered by this zone."""
        return frozenset({*self.smart_scenes, *self.standard_scenes, *self.effects, *self.palettes})

    def to_dict(self) -> dict[str, Any]:
        """
        Return a JSON serializable dict.

        Only a single-light zone has an IEEE, only a zone with effects, smart scenes or custom
        smart scene schedules stores those fields, and only a zone that ignores manual changes
        stores that choice.
        """
        data = asdict(self)
        data["captured_scenes"] = [scene.to_dict() for scene in self.captured_scenes]
        if self.smart_scene_schedules:
            data["smart_scene_schedules"] = {
                key: schedule.to_dict() for key, schedule in self.smart_scene_schedules.items()
            }
        else:
            del data["smart_scene_schedules"]
        if effect_settings := {
            key: settings.to_dict()
            for key, settings in self.effect_settings.items()
            if not settings.is_default()
        }:
            data["effect_settings"] = effect_settings
        else:
            del data["effect_settings"]
        if self.ieee is None:
            del data["ieee"]
        if not self.effects:
            del data["effects"]
        if not self.smart_scenes:
            del data["smart_scenes"]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ZoneConfig:
        """Create from the stored dict."""
        group_id = data.get("group_id")
        return cls(
            group_id=None if group_id is None else int(group_id),
            entity_id=data["entity_id"],
            clusters=[list(cluster) for cluster in data.get("clusters", [])],
            palettes=list(data.get("palettes", [])),
            ieee=data.get("ieee"),
            standard_scenes=list(data.get("standard_scenes", STANDARD_SCENE_KEYS)),
            captured_scenes=[
                CapturedScene.from_dict(scene) for scene in data.get("captured_scenes", [])
            ],
            effects=[
                key
                for key in dict.fromkeys(data.get("effects", []))
                if isinstance(key, str)
                and (
                    parse_builtin_effect_key(key) is not None
                    or (key.startswith("effect:") and len(key) > len("effect:"))
                )
            ],
            effect_settings=_parse_effect_settings(data.get("effect_settings")),
            smart_scenes=[
                key
                for key in dict.fromkeys(data.get("smart_scenes", []))
                if isinstance(key, str)
                and (
                    key in SMART_SCENE_KEYS
                    or (key.startswith("smart:") and len(key) > len("smart:"))
                )
            ],
            smart_scene_schedules=_parse_smart_scene_schedules(data.get("smart_scene_schedules")),
        )


def resolve_effect_speed(
    zone: ZoneConfig | None, scene: EffectScene, base_effect: HueEffect
) -> float:
    """Return the effective animation speed `0..1` for `scene` on `zone`."""
    if scene.source is PaletteSource.CUSTOM:
        return base_effect.default_speed if scene.speed is None else scene.speed
    saved = zone.effect_settings.get(scene.key) if zone is not None else None
    return (
        saved.speed if saved is not None and saved.speed is not None else base_effect.default_speed
    )


def _parse_one_effect_settings(value: object) -> EffectSettings | None:
    """Parse one stored effect settings mapping, returning None if malformed."""
    if not isinstance(value, dict):
        return None
    raw_speed = value.get("speed")
    if raw_speed is None:
        speed = None
    elif isinstance(raw_speed, bool) or not isinstance(raw_speed, int | float):
        return None
    else:
        speed_float = float(raw_speed)
        if not math.isfinite(speed_float) or not 0.0 <= speed_float <= 1.0:
            return None
        speed = speed_float
    return EffectSettings(speed=speed)


def _parse_effect_settings(raw: object) -> dict[str, EffectSettings]:
    """Defensively parse per-zone Hue effect settings, skipping malformed entries."""
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, EffectSettings] = {}
    for key, value in raw.items():
        if isinstance(key, str) and parse_builtin_effect_key(key) is not None:
            settings = _parse_one_effect_settings(value)
            if settings is not None and not settings.is_default():
                parsed[key] = settings
    return parsed


def slot_minutes(slot: SmartSceneSlot) -> int:
    """Return minutes since midnight for a fixed-time slot."""
    return slot.hour * 60 + slot.minute


def slot_time_key(slot: SmartSceneSlot) -> tuple[TimeSlotKind, int, int, int]:
    """Return the uniqueness key of a slot's scheduled time."""
    if slot.kind is TimeSlotKind.TIME:
        return (slot.kind, slot.hour, slot.minute, 0)
    return (slot.kind, 0, 0, slot.offset_minutes)


def min_fixed_gap_seconds(slots: Sequence[SmartSceneSlot]) -> int | None:
    """Return the smallest gap in seconds between fixed slots across midnight, or None."""
    minutes = sorted(slot_minutes(slot) for slot in slots if slot.kind is TimeSlotKind.TIME)
    if len(minutes) < _MIN_GAP_FIXED_SLOTS:
        return None
    gaps = [
        *(later - earlier for earlier, later in pairwise(minutes)),
        _MINUTES_PER_DAY - minutes[-1] + minutes[0],
    ]
    return min(gaps) * _SECONDS_PER_MINUTE


def valid_smart_transition(transition: int, slots: Sequence[SmartSceneSlot]) -> bool:
    """Return whether `transition` seconds is within `0..1800` and below the min fixed gap."""
    if not 0 <= transition <= MAX_SMART_TRANSITION:
        return False
    min_gap = min_fixed_gap_seconds(slots)
    return min_gap is None or transition < min_gap


def has_fixed_time_slot(slots: Sequence[SmartSceneSlot]) -> bool:
    """Return whether `slots` contains at least one fixed-time slot."""
    return any(slot.kind is TimeSlotKind.TIME for slot in slots)


def has_unique_slot_times(slots: Sequence[SmartSceneSlot]) -> bool:
    """Return whether every slot in `slots` has a distinct scheduled time key."""
    return len({slot_time_key(slot) for slot in slots}) == len(slots)


def fixed_slots_ascending(slots: Sequence[SmartSceneSlot]) -> bool:
    """Return whether fixed-time slots appear in strictly ascending clock-time order."""
    fixed = [slot_minutes(slot) for slot in slots if slot.kind is TimeSlotKind.TIME]
    return all(earlier < later for earlier, later in pairwise(fixed))


def valid_smart_slot(slot: SmartSceneSlot) -> bool:
    """Return whether a deserialized smart scene slot has valid basic field values."""
    if not isinstance(slot.scene_key, str) or not slot.scene_key:
        return False
    if slot.kind is TimeSlotKind.TIME:
        return 0 <= slot.hour <= _MAX_HOUR and 0 <= slot.minute <= _MAX_MINUTE
    return -MAX_SOLAR_OFFSET_MINUTES <= slot.offset_minutes <= MAX_SOLAR_OFFSET_MINUTES


def valid_raw_slot_ints(slot_data: Mapping[str, object]) -> bool:
    """Return whether integer fields in a stored smart slot dict are valid strict ints."""
    if slot_data.get("kind") == "time" and ("hour" not in slot_data or "minute" not in slot_data):
        return False
    for field_name in ("hour", "minute", "offset_minutes"):
        if field_name in slot_data:
            value = slot_data[field_name]
            if isinstance(value, bool) or not isinstance(value, int):
                return False
    return True


def smart_schedule_error(
    slots: Sequence[SmartSceneSlot],
    transition: int,
    *,
    stored: bool = False,
    check_max_slots: bool | None = None,
) -> str | None:
    """Return the first validation error code for `slots` and `transition`, or None if valid."""
    enforce_max = not stored if check_max_slots is None else check_max_slots
    error: str | None = None
    if len(slots) < MIN_SMART_SCENE_SLOTS or (enforce_max and len(slots) > MAX_SMART_SCENE_SLOTS):
        error = "slot_count"
    elif not all(valid_smart_slot(slot) for slot in slots):
        error = "invalid_slot"
    elif not stored and not has_fixed_time_slot(slots):
        error = "no_fixed_slot"
    elif not has_unique_slot_times(slots):
        error = "duplicate_slot_time"
    elif not stored and not fixed_slots_ascending(slots):
        error = "slots_not_ascending"
    elif not valid_smart_transition(transition, slots):
        error = "slot_gap_too_small"
    return error


def _parse_smart_scene_schedules(raw: object) -> dict[str, SmartSceneSchedule]:
    """Defensively parse custom smart scene schedules, skipping unknown or malformed entries."""
    if not isinstance(raw, dict):
        return {}
    schedules: dict[str, SmartSceneSchedule] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key not in SMART_SCENE_KEYS or not isinstance(value, dict):
            continue
        raw_slots = value.get("slots")
        if not isinstance(raw_slots, list | tuple) or not all(
            isinstance(item, dict) and valid_raw_slot_ints(item) for item in raw_slots
        ):
            continue
        raw_transition = value.get("transition", DEFAULT_SMART_TRANSITION)
        if isinstance(raw_transition, bool) or not isinstance(raw_transition, int):
            continue
        try:
            schedule = SmartSceneSchedule.from_dict(value)
        except KeyError, TypeError, ValueError:
            continue
        if (
            schedule.key != key
            or smart_schedule_error(schedule.slots, schedule.transition, stored=True) is not None
        ):
            continue
        schedules[key] = schedule
    return schedules


@dataclass(frozen=True, slots=True)
class Lamp:
    """
    A light in a zone.

    :param ieee: IEEE address as ZHA prints it.
    :param endpoint_id: Endpoint of the light, the member of the zone's group.
    :param entity_id: Home Assistant light entity.
    :param kind: What the lamp can do with a palette.
    :param signify: Whether it is a Signify (Hue) lamp.
    :param hue_effects: Whether it is a Signify lamp with the Hue effects cluster (`0xFC03`).
    :param max_mireds: Warmest colour temperature in mired; None for a lamp without colour
        temperature.
    :param min_mireds: Coolest colour temperature in mired; None for a lamp without colour
        temperature.
    :param zll: Whether the lamp endpoint uses the Zigbee Light Link profile (`0xC05E`).
    :param wide_gamut: Whether the lamp is a Signify XY colour bulb not in the older Gamut A/B
        narrow-gamut list.
    """

    ieee: str
    endpoint_id: int
    entity_id: str
    kind: LampKind
    signify: bool
    hue_effects: bool
    max_mireds: int | None
    min_mireds: int | None = None
    zll: bool = False
    wide_gamut: bool = False


@dataclass(slots=True)
class ZoneStateRecord:
    """
    What a zone shows, as far as the integration knows: lamps do not report what they run.

    :param active_key: Key of the scene the zone shows; None when nothing is known to run.
    :param active_kind: Kind of the active scene.
    :param dynamic: Whether lamps animate the active palette; None for a static scene.
    :param previous_key: Key of the previous distinct scene the zone showed, before it was cleared
        or another scene started.
    :param smart_slot_scene: Key of the scene a smart scene started for its current slot.
    :param speed: Animation speed 0..1 the active scene was started with, if given.
    :param brightness: Brightness 1..255 the active scene was started with, if given.
    :param updated_at: When the record last changed, as an ISO 8601 UTC time.
    """

    active_key: str | None = None
    active_kind: SceneKind | None = None
    dynamic: bool | None = None
    previous_key: str | None = None
    smart_slot_scene: str | None = None
    speed: float | None = None
    brightness: int | None = None
    updated_at: str | None = None

    def is_default(self) -> bool:
        """Return whether the record holds nothing worth storing."""
        return all(
            value is None
            for value in (
                self.active_key,
                self.active_kind,
                self.dynamic,
                self.previous_key,
                self.smart_slot_scene,
                self.speed,
                self.brightness,
                self.updated_at,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict without the fields that hold their default."""
        data: dict[str, Any] = {
            "active_key": self.active_key,
            "active_kind": None if self.active_kind is None else str(self.active_kind),
            "dynamic": self.dynamic,
            "previous_key": self.previous_key,
            "smart_slot_scene": self.smart_slot_scene,
            "speed": self.speed,
            "brightness": self.brightness,
            "updated_at": self.updated_at,
        }
        return {key: value for key, value in data.items() if value is not None}

    @classmethod
    def from_dict(cls, data: object) -> ZoneStateRecord:
        """Create from the stored dict; malformed records load as defaults."""
        if not isinstance(data, dict):
            return cls()
        raw_kind = data.get("active_kind")
        if raw_kind is None:
            active_kind: SceneKind | None = None
        else:
            try:
                active_kind = SceneKind(raw_kind)
            except ValueError:
                return cls()
        return cls(
            active_key=data.get("active_key"),
            active_kind=active_kind,
            dynamic=data.get("dynamic"),
            previous_key=data.get("previous_key"),
            smart_slot_scene=data.get("smart_slot_scene"),
            speed=data.get("speed"),
            brightness=data.get("brightness"),
            updated_at=data.get("updated_at"),
        )


@dataclass(slots=True)
class LampScene:
    """
    The Own Scene of one lamp: a scene started on that lamp alone, until the next room scene.

    :param zone_id: Room the lamp's scene was started from.
    :param key: Key of the scene.
    :param paused: Whether the lamp's moving palette is paused.
    """

    zone_id: str
    key: str
    paused: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict without `paused` when it is False."""
        data: dict[str, Any] = {"zone_id": self.zone_id, "key": self.key}
        if self.paused:
            data["paused"] = True
        return data

    @classmethod
    def from_dict(cls, data: object) -> LampScene | None:
        """Create from the stored dict; None when malformed."""
        if (
            not isinstance(data, dict)
            or not isinstance(zone_id := data.get("zone_id"), str)
            or not isinstance(key := data.get("key"), str)
        ):
            return None
        return cls(zone_id, key, data.get("paused") is True)
