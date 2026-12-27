"""Data models for palettes, scenes, smart schedules, zones, zone states and lamps."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from itertools import pairwise
import math
from typing import Any, Protocol

# like the Hue bridge: scenes of a real group would be lost when a lamp leaves that group
# or when a Remove All Scenes is sent to it
SCENE_GROUP = 0x0000
DEFAULT_EFFECT_SPEED = 0.5  # Hue Bridge midpoint speed (~0x80 on 0xFC03)
_MIN_MIREDS = 50
_MAX_MIREDS = 1000
_MIN_PALETTE_STOPS = 1
_MAX_PALETTE_STOPS = 9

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
    :param categories: Scene gallery categories for built-in palettes, empty for custom palettes.
    """

    palette_id: str
    name: str
    source: PaletteSource
    colors: list[PaletteColor]
    speed: float
    color_temperature: ColorTemperature | None = None
    categories: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict."""
        data = asdict(self)
        if self.categories:
            data["categories"] = list(self.categories)
        else:
            del data["categories"]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Palette:
        """Create from the stored dict."""
        palette_id = data["palette_id"]
        if not isinstance(palette_id, str) or not palette_id:
            raise ValueError("Invalid palette id")
        name_ok, name = _parse_optional_name(data["name"])
        if not name_ok or name is None:
            raise ValueError("Invalid palette name")
        colors_ok, colors = _parse_palette_colors(data["colors"])
        if not colors_ok or colors is None:
            raise ValueError("Invalid palette colors")
        speed_ok, speed = _parse_optional_unit_float(data["speed"])
        if not speed_ok or speed is None:
            raise ValueError("Invalid palette speed")
        raw_ct = data.get("color_temperature")
        ct_ok, color_temperature = (
            _parse_color_temperature(raw_ct) if raw_ct is not None else (True, None)
        )
        if not ct_ok:
            raise ValueError("Invalid palette color_temperature")
        raw_categories = data.get("categories")
        categories = tuple(raw_categories) if isinstance(raw_categories, list | tuple) else ()
        return cls(
            palette_id=palette_id,
            name=name,
            source=PaletteSource(data["source"]),
            colors=list(colors),
            speed=speed,
            color_temperature=color_temperature,
            categories=categories,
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
    :param categories: Scene gallery categories for built-in standard scenes.
    """

    key: str
    scene_id: int
    brightness: float
    mireds: int
    xy: tuple[float, float] | None = None
    categories: tuple[str, ...] = ()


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
        if (
            not isinstance(key, str)
            or not key.startswith("effect:")
            or len(key) <= len("effect:")
            or not isinstance(base, str)
            or base not in EFFECT_KEYS
        ):
            raise ValueError("Invalid custom effect metadata")
        name_ok, name = _parse_optional_name(data["name"])
        if not name_ok or name is None:
            raise ValueError("Invalid custom effect metadata")
        bri_ok, brightness = _parse_optional_brightness(data["brightness"])
        if not bri_ok or brightness is None:
            raise ValueError("Invalid custom effect brightness")
        speed_ok, speed = _parse_optional_unit_float(data["speed"])
        if not speed_ok or speed is None:
            raise ValueError("Invalid custom effect speed")
        raw_xy = data.get("xy")
        raw_mireds = data.get("mireds")
        if (raw_xy is None) == (raw_mireds is None):
            raise ValueError("Custom effect needs either xy or mireds")
        xy: tuple[float, float] | None = None
        mireds: int | None = None
        if raw_xy is not None:
            xy_ok, xy = _parse_optional_xy(raw_xy)
            if not xy_ok or xy is None:
                raise ValueError("Invalid custom effect xy")
        else:
            mireds_ok, mireds = _parse_optional_mireds(raw_mireds)
            if not mireds_ok or mireds is None:
                raise ValueError("Invalid custom effect mireds")
        return cls(
            key=key,
            base=base,
            xy=xy,
            mireds=mireds,
            brightness=brightness,
            speed=speed,
            name=name,
            preset=1,
            source=PaletteSource.CUSTOM,
        )


def _sparse_dict(**items: object) -> dict[str, Any]:
    """Return a dict containing only entries whose value is not None."""
    return {key: value for key, value in items.items() if value is not None}


@dataclass(frozen=True, slots=True)
class EffectSettings:
    """
    Per-zone saved overrides for a built-in Hue effect preset.

    :param speed: Saved animation speed `0..1`, or None for the effect's default speed.
    :param brightness: Saved brightness in percent (`1..100`), or None for default.
    :param xy: Saved CIE 1931 xy colour, mutually exclusive with `mireds`.
    :param mireds: Saved colour temperature in mired (`50..1000`), mutually exclusive with `xy`.
    :param name: Room-local custom display name, or None for the built-in translated name.
    """

    speed: float | None = None
    brightness: float | None = None
    xy: tuple[float, float] | None = None
    mireds: int | None = None
    name: str | None = None

    def is_default(self) -> bool:
        """Return whether every field matches the effect default."""
        return not self.to_dict()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict containing only non-default overrides."""
        return _sparse_dict(
            speed=self.speed,
            brightness=self.brightness,
            xy=None if self.xy is None else [self.xy[0], self.xy[1]],
            mireds=self.mireds,
            name=self.name,
        )


@dataclass(frozen=True, slots=True)
class PaletteSettings:
    """
    Per-zone saved overrides for a built-in palette scene.

    :param colors: Saved palette stops, or None for the built-in stops.
    :param speed: Saved animation speed `0..1`, or None for the built-in speed.
    :param color_temperature: Saved CT override (valid only when `has_ct` is True).
    :param has_ct: Whether `color_temperature` is explicitly overridden (including to None).
    :param name: Room-local custom display name, or None for the built-in translated name.
    """

    colors: tuple[PaletteColor, ...] | None = None
    speed: float | None = None
    color_temperature: ColorTemperature | None = None
    has_ct: bool = False
    name: str | None = None

    def is_default(self) -> bool:
        """Return whether every field matches the palette default."""
        return not self.to_dict()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict containing only non-default overrides."""
        data = _sparse_dict(
            colors=None if self.colors is None else [asdict(color) for color in self.colors],
            speed=self.speed,
        )
        if self.has_ct:
            data["color_temperature"] = (
                None if self.color_temperature is None else asdict(self.color_temperature)
            )
        if self.name is not None:
            data["name"] = self.name
        return data


@dataclass(frozen=True, slots=True)
class StandardSceneSettings:
    """
    Per-zone saved overrides for a built-in standard white scene.

    :param brightness: Saved brightness in percent (`1..100`), or None for default.
    :param mireds: Saved colour temperature in mired (`50..1000`), or None for default.
    :param xy: Saved CIE 1931 xy colour, mutually exclusive with `clear_xy`.
    :param clear_xy: Whether to clear a built-in `xy` so white CT is used exclusively.
    :param name: Room-local custom display name, or None for the built-in translated name.
    """

    brightness: float | None = None
    mireds: int | None = None
    xy: tuple[float, float] | None = None
    clear_xy: bool = False
    name: str | None = None

    def is_default(self) -> bool:
        """Return whether every field matches the standard scene default."""
        return not self.to_dict()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict containing only non-default overrides."""
        return _sparse_dict(
            brightness=self.brightness,
            mireds=self.mireds,
            xy=None if self.xy is None else [self.xy[0], self.xy[1]],
            clear_xy=True if self.clear_xy else None,
            name=self.name,
        )


@dataclass(frozen=True, slots=True)
class SmartSceneSettings:
    """
    Per-zone saved overrides for a built-in 24-hour smart scene.

    :param slots: Saved ordered slot schedule, or None for the built-in slots.
    :param transition: Saved transition duration in seconds, or None for default.
    :param name: Room-local custom display name, or None for the built-in translated name.
    """

    slots: tuple[SmartSceneSlot, ...] | None = None
    transition: int | None = None
    name: str | None = None

    def is_default(self) -> bool:
        """Return whether every field matches the smart scene default."""
        return not self.to_dict()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict containing only non-default overrides."""
        return _sparse_dict(
            slots=None if self.slots is None else [slot.to_dict() for slot in self.slots],
            transition=self.transition,
            name=self.name,
        )


@dataclass(slots=True)
class BuiltinSceneOverrides:
    """
    Global (all-room) overrides for built-in scenes, layered beneath per-zone overrides.

    Custom display names are never stored globally so routine blueprints keep canonical names.
    """

    smart_scenes: dict[str, SmartSceneSettings] = field(default_factory=dict)
    standard_scenes: dict[str, StandardSceneSettings] = field(default_factory=dict)
    effects: dict[str, EffectSettings] = field(default_factory=dict)
    palettes: dict[str, PaletteSettings] = field(default_factory=dict)

    def is_empty(self) -> bool:
        """Return whether no global built-in scene overrides are set."""
        return not (self.smart_scenes or self.standard_scenes or self.effects or self.palettes)

    def to_dict(self) -> dict[str, Any]:
        """Return a sparse JSON serializable dict omitting empty categories and defaults."""
        data: dict[str, Any] = {}
        for field_name, settings_map in (
            ("smart_scenes", self.smart_scenes),
            ("standard_scenes", self.standard_scenes),
            ("effects", self.effects),
            ("palettes", self.palettes),
        ):
            if serialized := {
                key: settings.to_dict()
                for key, settings in settings_map.items()
                if not settings.is_default()
            }:
                data[field_name] = serialized
        return data

    @classmethod
    def from_dict(cls, raw: object) -> BuiltinSceneOverrides:
        """Create global built-in scene overrides from a stored dict, stripping custom names."""
        if not isinstance(raw, dict):
            return cls()

        def _no_name_smart(value: object) -> SmartSceneSettings | None:
            parsed = _parse_one_smart_settings(value)
            return (
                replace(parsed, name=None)
                if parsed is not None and parsed.name is not None
                else parsed
            )

        def _no_name_standard(value: object) -> StandardSceneSettings | None:
            parsed = _parse_one_standard_settings(value)
            return (
                replace(parsed, name=None)
                if parsed is not None and parsed.name is not None
                else parsed
            )

        def _no_name_effect(value: object) -> EffectSettings | None:
            parsed = _parse_one_effect_settings(value)
            return (
                replace(parsed, name=None)
                if parsed is not None and parsed.name is not None
                else parsed
            )

        def _no_name_palette(value: object) -> PaletteSettings | None:
            parsed = _parse_one_palette_settings(value)
            return (
                replace(parsed, name=None)
                if parsed is not None and parsed.name is not None
                else parsed
            )

        return cls(
            smart_scenes=_parse_settings_map(
                raw.get("smart_scenes"),
                lambda key: key in SMART_SCENE_KEYS,
                _no_name_smart,
            ),
            standard_scenes=_parse_settings_map(
                raw.get("standard_scenes"),
                lambda key: key in STANDARD_SCENE_KEYS,
                _no_name_standard,
            ),
            effects=_parse_settings_map(
                raw.get("effects"),
                lambda key: parse_builtin_effect_key(key) is not None,
                _no_name_effect,
            ),
            palettes=_parse_settings_map(
                raw.get("palettes"),
                lambda key: bool(key) and not key.startswith("custom:"),
                _no_name_palette,
            ),
        )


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
    :param slots: Time slots of the schedule (fixed slots in ascending clock order plus solar).
    :param transition: Lead-in transition duration in seconds before each slot boundary.
    :param name: Display name for a custom shared smart scene; empty for built-in schedules.
    :param categories: Scene gallery categories for built-in schedules.
    """

    key: str
    slots: tuple[SmartSceneSlot, ...]
    transition: int = DEFAULT_SMART_TRANSITION
    name: str = ""
    categories: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON serializable dict."""
        data: dict[str, Any] = {
            "key": self.key,
            "slots": [slot.to_dict() for slot in self.slots],
            "transition": self.transition,
        }
        if self.name:
            data["name"] = self.name
        if self.categories:
            data["categories"] = list(self.categories)
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SmartSceneSchedule:
        """Create from the stored dict."""
        name = raw if isinstance(raw := data.get("name"), str) else ""
        raw_categories = data.get("categories")
        categories = tuple(raw_categories) if isinstance(raw_categories, list | tuple) else ()
        return cls(
            key=data["key"],
            slots=tuple(SmartSceneSlot.from_dict(slot) for slot in data["slots"]),
            transition=int(data.get("transition", DEFAULT_SMART_TRANSITION)),
            name=name,
            categories=categories,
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
    :param effect_settings: Per-zone overrides for built-in Hue effects.
    :param palette_settings: Per-zone overrides for built-in palette scenes.
    :param standard_settings: Per-zone overrides for built-in standard scenes.
    :param smart_scene_settings: Per-zone overrides for built-in smart scenes.
    :param smart_scenes: Keys of the smart scenes offered in the zone (built-in keys in
        `SMART_SCENE_KEYS` and custom `smart:<ulid>` keys).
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
    palette_settings: dict[str, PaletteSettings] = field(default_factory=dict)
    standard_settings: dict[str, StandardSceneSettings] = field(default_factory=dict)
    smart_scene_settings: dict[str, SmartSceneSettings] = field(default_factory=dict)
    smart_scenes: list[str] = field(default_factory=list)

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

        Only a single-light zone has an IEEE, and only a zone with effects, per-zone settings or
        smart scenes stores those fields.
        """
        data = asdict(self)
        data["captured_scenes"] = [scene.to_dict() for scene in self.captured_scenes]
        for field_name, settings_map in (
            ("effect_settings", self.effect_settings),
            ("palette_settings", self.palette_settings),
            ("standard_settings", self.standard_settings),
            ("smart_scene_settings", self.smart_scene_settings),
        ):
            if serialized := {
                key: settings.to_dict()
                for key, settings in settings_map.items()
                if not settings.is_default()
            }:
                data[field_name] = serialized
            else:
                del data[field_name]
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
            effect_settings=_parse_settings_map(
                data.get("effect_settings"),
                lambda key: parse_builtin_effect_key(key) is not None,
                _parse_one_effect_settings,
            ),
            palette_settings=_parse_settings_map(
                data.get("palette_settings"),
                lambda key: bool(key) and not key.startswith("custom:"),
                _parse_one_palette_settings,
            ),
            standard_settings=_parse_settings_map(
                data.get("standard_settings"),
                lambda key: key in STANDARD_SCENE_KEYS,
                _parse_one_standard_settings,
            ),
            smart_scene_settings=_parse_settings_map(
                data.get("smart_scene_settings"),
                lambda key: key in SMART_SCENE_KEYS,
                _parse_one_smart_settings,
            ),
            smart_scenes=[
                key
                for key in dict.fromkeys(data.get("smart_scenes", []))
                if isinstance(key, str)
                and (
                    key in SMART_SCENE_KEYS
                    or (key.startswith("smart:") and len(key) > len("smart:"))
                )
            ],
        )


def resolve_effect_speed(
    zone: ZoneConfig | None, scene: EffectScene, base_effect: HueEffect
) -> float:
    """Return the effective animation speed `0..1` for `scene` on `zone`."""
    if scene.source is PaletteSource.CUSTOM:
        return base_effect.default_speed if scene.speed is None else scene.speed
    saved = zone.effect_settings.get(scene.key) if zone is not None else None
    if saved is not None and saved.speed is not None:
        return saved.speed
    return base_effect.default_speed if scene.speed is None else scene.speed


def _parse_optional_unit_float(value: object) -> tuple[bool, float | None]:
    """Parse None or a finite float in `0..1`."""
    if value is None:
        return (True, None)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return (False, None)
    parsed = float(value)
    if not math.isfinite(parsed) or not 0.0 <= parsed <= 1.0:
        return (False, None)
    return (True, parsed)


def _parse_optional_brightness(value: object) -> tuple[bool, float | None]:
    """Parse None or a finite brightness percentage in `1..100`."""
    if value is None:
        return (True, None)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return (False, None)
    parsed = float(value)
    if (
        not math.isfinite(parsed)
        or not _MIN_EFFECT_BRIGHTNESS_PCT <= parsed <= _MAX_EFFECT_BRIGHTNESS_PCT
    ):
        return (False, None)
    return (True, parsed)


def _parse_optional_xy(value: object) -> tuple[bool, tuple[float, float] | None]:
    """Parse None or a CIE xy float pair in `0..1`."""
    if value is None:
        return (True, None)
    if not isinstance(value, list | tuple) or len(value) != _XY_PAIR_LEN:
        return (False, None)
    x_ok, x_val = _parse_optional_unit_float(value[0])
    y_ok, y_val = _parse_optional_unit_float(value[1])
    if not x_ok or not y_ok or x_val is None or y_val is None:
        return (False, None)
    return (True, (x_val, y_val))


def _parse_optional_mireds(value: object) -> tuple[bool, int | None]:
    """Parse None or a strict integer colour temperature in `50..1000` mired."""
    if value is None:
        return (True, None)
    if isinstance(value, bool) or not isinstance(value, int):
        return (False, None)
    if not _MIN_MIREDS <= value <= _MAX_MIREDS:
        return (False, None)
    return (True, value)


def _parse_optional_name(value: object) -> tuple[bool, str | None]:
    """Parse None or a non-empty stripped string up to `MAX_NAME_LENGTH`."""
    if value is None:
        return (True, None)
    if not isinstance(value, str):
        return (False, None)
    stripped = value.strip()
    if not stripped or len(stripped) > MAX_NAME_LENGTH:
        return (False, None)
    return (True, stripped)


def _parse_palette_colors(value: object) -> tuple[bool, tuple[PaletteColor, ...] | None]:
    """Parse None or a list of 1..9 valid `PaletteColor` dicts."""
    if value is None:
        return (True, None)
    if (
        not isinstance(value, list | tuple)
        or not _MIN_PALETTE_STOPS <= len(value) <= _MAX_PALETTE_STOPS
    ):
        return (False, None)
    colors: list[PaletteColor] = []
    for item in value:
        if not isinstance(item, dict):
            return (False, None)
        x_ok, x_val = _parse_optional_unit_float(item.get("x"))
        y_ok, y_val = _parse_optional_unit_float(item.get("y"))
        bri_ok, bri_val = _parse_optional_brightness(item.get("brightness"))
        if not x_ok or not y_ok or not bri_ok or x_val is None or y_val is None or bri_val is None:
            return (False, None)
        colors.append(PaletteColor(x=x_val, y=y_val, brightness=bri_val))
    return (True, tuple(colors))


def _parse_color_temperature(value: object) -> tuple[bool, ColorTemperature | None]:
    """Parse None or a valid `ColorTemperature` dict."""
    if value is None:
        return (True, None)
    if not isinstance(value, dict):
        return (False, None)
    mirek_ok, mirek_val = _parse_optional_mireds(value.get("mirek"))
    bri_ok, bri_val = _parse_optional_brightness(value.get("brightness"))
    if not mirek_ok or not bri_ok or mirek_val is None or bri_val is None:
        return (False, None)
    return (True, ColorTemperature(mirek=mirek_val, brightness=bri_val))


def _parse_smart_slots(value: object) -> tuple[bool, tuple[SmartSceneSlot, ...] | None]:
    """Parse None or a sequence of valid `SmartSceneSlot` dicts."""
    if value is None:
        return (True, None)
    if not isinstance(value, list | tuple):
        return (False, None)
    slots: list[SmartSceneSlot] = []
    for item in value:
        if not isinstance(item, dict) or not valid_raw_slot_ints(item):
            return (False, None)
        try:
            slots.append(SmartSceneSlot.from_dict(item))
        except KeyError, TypeError, ValueError:
            return (False, None)
    return (True, tuple(slots))


def _parse_one_effect_settings(value: object) -> EffectSettings | None:
    """Parse one stored effect settings mapping, returning None if malformed."""
    if not isinstance(value, dict):
        return None
    speed_ok, speed = _parse_optional_unit_float(value.get("speed"))
    bri_ok, brightness = _parse_optional_brightness(value.get("brightness"))
    xy_ok, xy = _parse_optional_xy(value.get("xy"))
    mireds_ok, mireds = _parse_optional_mireds(value.get("mireds"))
    name_ok, name = _parse_optional_name(value.get("name"))
    if not all((speed_ok, bri_ok, xy_ok, mireds_ok, name_ok)) or (
        xy is not None and mireds is not None
    ):
        return None
    return EffectSettings(speed=speed, brightness=brightness, xy=xy, mireds=mireds, name=name)


def _parse_one_palette_settings(value: object) -> PaletteSettings | None:
    """Parse one stored palette settings mapping, returning None if malformed."""
    if not isinstance(value, dict):
        return None
    colors_ok, colors = _parse_palette_colors(value.get("colors"))
    speed_ok, speed = _parse_optional_unit_float(value.get("speed"))
    has_ct = "color_temperature" in value
    ct_ok, ct = _parse_color_temperature(value.get("color_temperature")) if has_ct else (True, None)
    name_ok, name = _parse_optional_name(value.get("name"))
    if not all((colors_ok, speed_ok, ct_ok, name_ok)):
        return None
    return PaletteSettings(
        colors=colors,
        speed=speed,
        color_temperature=ct,
        has_ct=has_ct,
        name=name,
    )


def _parse_one_standard_settings(value: object) -> StandardSceneSettings | None:
    """Parse one stored standard scene settings mapping, returning None if malformed."""
    if not isinstance(value, dict):
        return None
    bri_ok, brightness = _parse_optional_brightness(value.get("brightness"))
    mireds_ok, mireds = _parse_optional_mireds(value.get("mireds"))
    xy_ok, xy = _parse_optional_xy(value.get("xy"))
    raw_clear_xy = value.get("clear_xy", False)
    name_ok, name = _parse_optional_name(value.get("name"))
    if (
        not all((bri_ok, mireds_ok, xy_ok, name_ok))
        or not isinstance(raw_clear_xy, bool)
        or (xy is not None and raw_clear_xy)
    ):
        return None
    return StandardSceneSettings(
        brightness=brightness,
        mireds=mireds,
        xy=xy,
        clear_xy=raw_clear_xy,
        name=name,
    )


def _parse_one_smart_settings(value: object) -> SmartSceneSettings | None:
    """Parse one stored smart scene settings mapping, returning None if malformed."""
    if not isinstance(value, dict):
        return None
    slots_ok, slots = _parse_smart_slots(value.get("slots"))
    raw_transition = value.get("transition")
    transition_ok = raw_transition is None or (
        not isinstance(raw_transition, bool)
        and isinstance(raw_transition, int)
        and 0 <= raw_transition <= MAX_SMART_TRANSITION
    )
    transition = raw_transition if isinstance(raw_transition, int) and transition_ok else None
    name_ok, name = _parse_optional_name(value.get("name"))
    if not all((slots_ok, transition_ok, name_ok)):
        return None
    if slots is not None:
        effective_transition = DEFAULT_SMART_TRANSITION if transition is None else transition
        if smart_schedule_error(slots, effective_transition) is not None:
            return None
    return SmartSceneSettings(slots=slots, transition=transition, name=name)


class _Defaultable(Protocol):
    def is_default(self) -> bool: ...


def _parse_settings_map[SettingsT: _Defaultable](
    raw: object,
    valid_key: Callable[[str], bool],
    parse_one: Callable[[object], SettingsT | None],
) -> dict[str, SettingsT]:
    """Defensively parse per-zone built-in scene settings, skipping malformed entries."""
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, SettingsT] = {}
    for key, value in raw.items():
        if isinstance(key, str) and valid_key(key):
            settings = parse_one(value)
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


def smart_schedule_error(slots: Sequence[SmartSceneSlot], transition: int) -> str | None:
    """Return the first validation error code for `slots` and `transition`, or None if valid."""
    error: str | None = None
    if not MIN_SMART_SCENE_SLOTS <= len(slots) <= MAX_SMART_SCENE_SLOTS:
        error = "slot_count"
    elif not all(valid_smart_slot(slot) for slot in slots):
        error = "invalid_slot"
    elif not has_fixed_time_slot(slots):
        error = "no_fixed_slot"
    elif not has_unique_slot_times(slots):
        error = "duplicate_slot_time"
    elif not fixed_slots_ascending(slots):
        error = "slots_not_ascending"
    elif not valid_smart_transition(transition, slots):
        error = "slot_gap_too_small"
    return error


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

    def clamp_mireds(self, mireds: int) -> int:
        """Return `mireds` clamped to this lamp's reported colour temperature bounds."""
        if self.max_mireds is not None:
            mireds = min(mireds, self.max_mireds)
        if self.min_mireds is not None:
            mireds = max(mireds, self.min_mireds)
        return mireds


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
        return not self.to_dict()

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
