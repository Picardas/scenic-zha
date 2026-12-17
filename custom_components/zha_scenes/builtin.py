"""The built-in smart scenes, palettes, standard scenes and Hue effects shipped with ZHA Scenes."""

from __future__ import annotations

from functools import cache
import json
from pathlib import Path
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN
from .models import (
    EffectColorChip,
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

PALETTES_FILE = Path(__file__).parent / "palettes.json"

# Philips Hue Scene Gallery categories, in gallery display order
PALETTE_CATEGORIES: tuple[str, ...] = (
    "Daily",
    "Cozy",
    "Serenity",
    "Peaceful",
    "Dreamy",
    "Sunrise",
    "Refreshing",
    "Pure",
    "Lush",
    "Vibrant",
    "Party vibes",
    "Futuristic",
    "Romantic",
    "Luxurious",
    "Wanderlust",
    "Rustic",
    "Winter whisper",
    "Winter holidays",
    "Halloween",
    "Race Day",
    "Sports live",
)

# the white scenes of the Hue app, by key, in the order the zones offer them
STANDARD_SCENES = {
    scene.key: scene
    for scene in (
        StandardScene("dimmed", 10, 30, 370),
        StandardScene("relax", 11, 56.25, 447),
        StandardScene("read", 12, 100, 346),
        StandardScene("bright", 13, 100, 370),
        StandardScene("nightlight", 14, 10, 500, xy=(0.5610, 0.4042)),
        StandardScene("concentrate", 15, 100, 233),
        StandardScene("energize", 16, 100, 156),
        StandardScene("rest", 17, 35, 500, xy=(0.5610, 0.4042)),
        StandardScene("cool_bright", 18, 100, 250),
        StandardScene("daylight_bright", 19, 100, 153),
    )
}

# the native Hue effects and their Bridge-captured colour presets, in the order zones offer them
HUE_EFFECTS: dict[str, HueEffect] = {
    effect.key: effect
    for effect in (
        HueEffect(
            "candle",
            EFFECT_CANDLE,
            26.09,
            (
                EffectColorChip(xy=(0.4900, 0.4100)),
                EffectColorChip(xy=(0.5798, 0.3922)),
                EffectColorChip(mireds=500),
            ),
        ),
        HueEffect(
            "fire",
            EFFECT_FIRE,
            84.19,
            (
                EffectColorChip(xy=(0.5800, 0.3800)),
                EffectColorChip(xy=(0.1741, 0.0577)),
                EffectColorChip(xy=(0.1620, 0.3909)),
            ),
        ),
        HueEffect(
            "glisten",
            EFFECT_GLISTEN,
            100.0,
            (
                EffectColorChip(mireds=357),
                EffectColorChip(xy=(0.2202, 0.1100)),
                EffectColorChip(xy=(0.3837, 0.2460)),
            ),
        ),
        HueEffect(
            "sparkle",
            EFFECT_SPARKLE,
            100.0,
            (
                EffectColorChip(mireds=370),
                EffectColorChip(xy=(0.5899, 0.3846)),
                EffectColorChip(xy=(0.6915, 0.3083)),
                EffectColorChip(mireds=153),
            ),
        ),
        HueEffect(
            "underwater",
            EFFECT_UNDERWATER,
            100.0,
            (
                EffectColorChip(xy=(0.1698, 0.1824)),
                EffectColorChip(xy=(0.1617, 0.3761)),
                EffectColorChip(xy=(0.1598, 0.3048)),
                EffectColorChip(xy=(0.2245, 0.2707)),
            ),
            min_speed=0.1984,
            max_speed=0.5,
        ),
        HueEffect(
            "cosmos",
            EFFECT_COSMOS,
            100.0,
            (
                EffectColorChip(xy=(0.1853, 0.0635)),
                EffectColorChip(xy=(0.5450, 0.3944)),
                EffectColorChip(xy=(0.1532, 0.0476)),
                EffectColorChip(xy=(0.2567, 0.0977)),
            ),
            min_speed=0.25,
            max_speed=0.6151,
        ),
        HueEffect(
            "sunbeam",
            EFFECT_SUNBEAM,
            100.0,
            (
                EffectColorChip(xy=(0.2195, 0.2472)),
                EffectColorChip(xy=(0.4556, 0.3622)),
                EffectColorChip(xy=(0.2180, 0.1496)),
            ),
        ),
        HueEffect(
            "enchant",
            EFFECT_ENCHANT,
            50.2,
            (EffectColorChip(xy=(0.1532, 0.0476)),),
        ),
        HueEffect(
            "prism",
            EFFECT_PRISM,
            100.0,
            (
                EffectColorChip(xy=(0.2116, 0.0759)),
                EffectColorChip(xy=(0.2969, 0.2427)),
            ),
        ),
        HueEffect(
            "opal",
            EFFECT_OPAL,
            100.0,
            (
                EffectColorChip(xy=(0.2969, 0.2427)),
                EffectColorChip(xy=(0.2694, 0.1039)),
            ),
            min_speed=0.3889,
            max_speed=0.5794,
        ),
    )
}


# the built-in smart scene schedules of the Hue app, in canonical 00:00 chronological order
SMART_SCENES: dict[str, SmartSceneSchedule] = {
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
    category = item.get("category")
    if not isinstance(category, str) or not category or category not in PALETTE_CATEGORIES:
        raise ValueError(f"Invalid category {category!r} for palette {item.get('palette_id')!r}")
    return Palette.from_dict({**item, "source": PaletteSource.BUILTIN, "category": category})


@cache
def _load_palettes() -> dict[str, Palette]:
    """Read the built-in palettes, once."""
    palettes: dict[str, Palette] = {}
    for item in json.loads(PALETTES_FILE.read_text(encoding="utf-8")):
        palette = _parse_builtin_palette(item)
        palettes[palette.palette_id] = palette
    return palettes
