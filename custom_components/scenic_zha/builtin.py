"""The built-in smart scenes, palettes, standard scenes and Hue effects shipped with Scenic-ZHA."""

from __future__ import annotations

from functools import cache
import json
from pathlib import Path
from typing import Any, Final

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN
from .models import (
    EffectColorChip,
    EffectScene,
    HueEffect,
    Palette,
    PaletteSource,
    SmartSceneSchedule,
    SmartSceneSlot,
    StandardScene,
    TimeSlotKind,
)
from .protocol import (
    EFFECT_CANDLE,
    EFFECT_COSMOS,
    EFFECT_ENCHANT,
    EFFECT_FIRE,
    EFFECT_GLISTEN,
    EFFECT_OPAL,
    EFFECT_PRISM,
    EFFECT_SPARKLE,
    EFFECT_SUNBEAM,
    EFFECT_UNDERWATER,
)

PALETTES_FILE: Final = Path(__file__).parent / "palettes.json"

# Philips Hue Scene Gallery categories, in gallery display order
PALETTE_CATEGORIES: Final[tuple[str, ...]] = (
    "Get Cosy",
    "Winding Down",
    "Waking Up",
    "Christmas",
    "Daily",
    "All-Day Scenes",
    "Harvest Hues",
    "Cosy",
    "Refreshing",
    "Wanderlust",
    "Vibrant",
    "Party Vibes",
    "Rustic",
    "Romantic",
    "Serenity",
    "Peaceful",
    "Sunrise",
    "Luxurious",
    "Pure",
    "Lush",
    "Summer Glow",
    "Futuristic",
    "Dreamy",
    "Race Day",
    "Halloween",
    "Sports Live",
)

# the white scenes of the Hue app, by key, in the order the zones offer them
STANDARD_SCENES: Final[dict[str, StandardScene]] = {
    scene.key: scene
    for scene in (
        StandardScene("dimmed", 10, 30, 370),
        StandardScene("relax", 11, 56.25, 447, categories=("Waking Up", "All-Day Scenes")),
        StandardScene("read", 12, 100, 346, categories=("Waking Up", "All-Day Scenes")),
        StandardScene("bright", 13, 100, 370),
        StandardScene(
            "nightlight",
            14,
            10,
            500,
            xy=(0.5610, 0.4042),
            categories=("Waking Up", "All-Day Scenes"),
        ),
        StandardScene("concentrate", 15, 100, 233, categories=("Waking Up", "All-Day Scenes")),
        StandardScene("energize", 16, 100, 156, categories=("Waking Up", "All-Day Scenes")),
        StandardScene(
            "rest",
            17,
            35,
            500,
            xy=(0.5610, 0.4042),
            categories=("Waking Up", "All-Day Scenes"),
        ),
        StandardScene("cool_bright", 18, 100, 250),
        StandardScene("daylight_bright", 19, 100, 153),
    )
}

# native effects advertised by Signify White Ambiance (CT-only) lamps such as LTA015
CT_SUPPORTED_EFFECTS: Final[frozenset[str]] = frozenset({"candle", "sparkle", "glisten"})

# Philips Hue effect categories, in Hue app display order
EFFECT_CATEGORIES: Final[tuple[tuple[str, str, tuple[str, ...]], ...]] = (
    ("flames", "Flames", ("candle", "fire")),
    ("sparkly", "Sparkly", ("glisten", "sparkle")),
    ("wavy", "Wavy", ("underwater", "cosmos")),
    ("drops", "Drops", ("sunbeam", "enchant")),
    ("loops", "Loops", ("prism", "opal")),
)

# the native Hue effects and their Bridge-captured colour presets, in the order zones offer them
HUE_EFFECTS: Final[dict[str, HueEffect]] = {
    effect.key: effect
    for effect in (
        HueEffect(
            "candle",
            EFFECT_CANDLE,
            26.09,
            (
                EffectColorChip(xy=(0.4900, 0.4100), name="Default"),
                EffectColorChip(xy=(0.5798, 0.3922), name="Orange"),
                EffectColorChip(mireds=500, name="Warm White"),
            ),
        ),
        HueEffect(
            "fire",
            EFFECT_FIRE,
            84.19,
            (
                EffectColorChip(xy=(0.5800, 0.3800), name="Default"),
                EffectColorChip(xy=(0.1741, 0.0577), name="Purple"),
                EffectColorChip(xy=(0.1620, 0.3909), name="Green"),
            ),
        ),
        HueEffect(
            "glisten",
            EFFECT_GLISTEN,
            100.0,
            (
                EffectColorChip(mireds=357, name="Default"),
                EffectColorChip(xy=(0.2202, 0.1100), name="Purple"),
                EffectColorChip(xy=(0.3837, 0.2460), name="Pink"),
            ),
        ),
        HueEffect(
            "sparkle",
            EFFECT_SPARKLE,
            100.0,
            (
                EffectColorChip(mireds=370, name="Default"),
                EffectColorChip(xy=(0.5899, 0.3846), name="Orange"),
                EffectColorChip(xy=(0.6915, 0.3083), name="Red"),
                EffectColorChip(mireds=153, name="Cool White"),
            ),
        ),
        HueEffect(
            "underwater",
            EFFECT_UNDERWATER,
            100.0,
            (
                EffectColorChip(xy=(0.1698, 0.1824), name="Blue"),
                EffectColorChip(xy=(0.1617, 0.3761), name="Green"),
                EffectColorChip(xy=(0.1598, 0.3048), name="Turquoise"),
                EffectColorChip(xy=(0.2245, 0.2707), name="Light Blue"),
            ),
            min_speed=0.1984,
            max_speed=0.5,
        ),
        HueEffect(
            "cosmos",
            EFFECT_COSMOS,
            100.0,
            (
                EffectColorChip(xy=(0.1853, 0.0635), name="Purple"),
                EffectColorChip(xy=(0.5450, 0.3944), name="Gold"),
                EffectColorChip(xy=(0.1532, 0.0476), name="Blue"),
                EffectColorChip(xy=(0.2567, 0.0977), name="Pink"),
            ),
            min_speed=0.25,
            max_speed=0.6151,
        ),
        HueEffect(
            "sunbeam",
            EFFECT_SUNBEAM,
            100.0,
            (
                EffectColorChip(xy=(0.2195, 0.2472), name="Default"),
                EffectColorChip(xy=(0.4556, 0.3622), name="Orange"),
                EffectColorChip(xy=(0.2180, 0.1496), name="Purple"),
            ),
        ),
        HueEffect(
            "enchant",
            EFFECT_ENCHANT,
            50.2,
            (EffectColorChip(xy=(0.1532, 0.0476), name="Default"),),
        ),
        HueEffect(
            "prism",
            EFFECT_PRISM,
            100.0,
            (
                EffectColorChip(xy=(0.2116, 0.0759), name="Default"),
                EffectColorChip(xy=(0.2969, 0.2427), name="Pastel"),
            ),
        ),
        HueEffect(
            "opal",
            EFFECT_OPAL,
            100.0,
            (
                EffectColorChip(xy=(0.2969, 0.2427), name="Default"),
                EffectColorChip(xy=(0.2694, 0.1039), name="Purple"),
            ),
            min_speed=0.3889,
            max_speed=0.5794,
        ),
    )
}

# selectable built-in effect scenes (preset 1 uses bare base key; presets 2..N use `base:preset`)
BUILTIN_EFFECT_SCENES: Final[dict[str, EffectScene]] = {
    scene.key: scene
    for effect in HUE_EFFECTS.values()
    for idx, chip in enumerate(effect.chips, start=1)
    for scene in (
        EffectScene(
            key=effect.key if idx == 1 else f"{effect.key}:{idx}",
            base=effect.key,
            xy=chip.xy,
            mireds=chip.mireds,
            brightness=effect.default_brightness,
            speed=None,
            name=chip.name,
            preset=idx,
            source=PaletteSource.BUILTIN,
        ),
    )
}
BUILTIN_EFFECT_KEYS: Final[tuple[str, ...]] = tuple(BUILTIN_EFFECT_SCENES)


# the built-in smart scene schedules of the Hue app, in canonical 00:00 chronological order
SMART_SCENES: Final[dict[str, SmartSceneSchedule]] = {
    schedule.key: schedule
    for schedule in (
        SmartSceneSchedule(
            "natural_light",
            (
                SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 0, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
                SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
                SmartSceneSlot(TimeSlotKind.TIME, "relax", 20, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "rest", 22, 0),
            ),
            transition=60,
            categories=("All-Day Scenes",),
        ),
        SmartSceneSchedule(
            "golden_hours",
            (
                SmartSceneSlot(TimeSlotKind.TIME, "nighttime", 0, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "arise", 7, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "shine", 16, 0),
                SmartSceneSlot(TimeSlotKind.SUNSET, "storybook"),
                SmartSceneSlot(TimeSlotKind.TIME, "unwind", 20, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "sleepy", 22, 0),
            ),
            transition=60,
            categories=("All-Day Scenes", "Harvest Hues"),
        ),
        SmartSceneSchedule(
            "natures_colours",
            (
                SmartSceneSlot(TimeSlotKind.TIME, "nighttime", 0, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "babys_breath", 7, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "blossom", 10, 0),
                SmartSceneSlot(TimeSlotKind.SUNSET, "amber_bloom"),
                SmartSceneSlot(TimeSlotKind.TIME, "pensive", 20, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "dreamy_dusk", 22, 0),
            ),
            transition=60,
            categories=("All-Day Scenes",),
        ),
    )
}


async def async_builtin_palettes(hass: HomeAssistant) -> dict[str, Palette]:
    """Return the built-in palettes by id."""
    return await hass.async_add_executor_job(_load_palettes)


async def async_scene_names(hass: HomeAssistant, language: str) -> dict[str, str]:
    """
    Return the names of built-in smart scenes, palettes, standard scenes and Hue effects by id.

    These are the names of their scene entities; a name missing in the language is English.
    """
    translations = await async_get_translations(hass, language, "entity", [DOMAIN])
    prefix = f"component.{DOMAIN}.entity.{Platform.SCENE}."
    return {
        key.removeprefix(prefix).removesuffix(".name"): name
        for key, name in translations.items()
        if key.startswith(prefix) and key.endswith(".name")
    }


def _parse_builtin_palette(item: dict[str, Any]) -> Palette:
    """Validate and construct one built-in palette from its JSON entry."""
    categories = item.get("categories")
    if (
        not isinstance(categories, list)
        or not categories
        or any(not isinstance(cat, str) or cat not in PALETTE_CATEGORIES for cat in categories)
        or len(set(categories)) != len(categories)
    ):
        raise ValueError(
            f"Invalid categories for built-in palette {item.get('palette_id')!r}: {categories!r}"
        )
    return Palette.from_dict({**item, "source": PaletteSource.BUILTIN, "categories": categories})


@cache
def _load_palettes() -> dict[str, Palette]:
    """Read the built-in palettes, once."""
    palettes: dict[str, Palette] = {}
    for item in json.loads(PALETTES_FILE.read_text(encoding="utf-8")):
        palette = _parse_builtin_palette(item)
        palettes[palette.palette_id] = palette
    return palettes
