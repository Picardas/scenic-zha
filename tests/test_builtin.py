"""The built-in palettes, the standard scenes and their names."""

from collections.abc import Mapping
import itertools
import json

from homeassistant.core import HomeAssistant
from homeassistant.util import slugify
import pytest

from custom_components.scenic_zha.builtin import (
    BUILTIN_EFFECT_KEYS,
    BUILTIN_EFFECT_SCENES,
    EFFECT_CATEGORIES,
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    PALETTES_FILE,
    SMART_SCENES,
    STANDARD_SCENES,
    _parse_builtin_palette,
    async_builtin_palettes,
    async_scene_names,
)
from custom_components.scenic_zha.models import (
    DEFAULT_EFFECT_SPEED,
    EFFECT_KEYS,
    MAX_EFFECT_COLOR_PRESETS,
    SMART_SCENE_KEYS,
    STANDARD_SCENE_KEYS,
    EffectColorChip,
    Palette,
    PaletteColor,
    PaletteSource,
    SmartSceneSlot,
    TimeSlotKind,
    effect_translation_key,
    smart_schedule_error,
)
from custom_components.scenic_zha.protocol import (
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
    MAX_PALETTE_COLORS,
)

TRANSLATIONS = PALETTES_FILE.parent / "translations"
# the built-in scenes other than palettes, by key
SCENE_REGISTRIES: tuple[Mapping[str, object], ...] = (
    SMART_SCENES,
    STANDARD_SCENES,
    BUILTIN_EFFECT_SCENES,
)
LEGACY_PALETTE_IDS = {
    "color_burst": "Colour burst",
    "fall_harvest": "Autumn harvest",
    "nighttime": "Night-time",
}


async def test_builtin_palettes(hass: HomeAssistant) -> None:
    palettes = await async_builtin_palettes(hass)

    assert len(palettes) == 133
    for palette_id, palette in palettes.items():
        assert palette.palette_id == palette_id
        if palette_id in LEGACY_PALETTE_IDS:
            assert palette.name == LEGACY_PALETTE_IDS[palette_id]
        else:
            assert palette_id == slugify(palette.name.replace("'", ""))
        assert palette.source is PaletteSource.BUILTIN
        assert 2 <= len(palette.colors) <= MAX_PALETTE_COLORS
        assert 0 < palette.speed <= 1
        assert all(
            0 <= color.x <= 1 and 0 <= color.y <= 1 and 0 < color.brightness <= 100
            for color in palette.colors
        )
        # white lamps show the palette's colour temperature
        assert palette.color_temperature is not None
        assert 153 <= palette.color_temperature.mirek <= 500
        assert 0 < palette.color_temperature.brightness <= 100
    assert palettes["babys_breath"].name == "Baby's breath"
    assert palettes["arctic_aurora"].name == "Arctic Aurora"
    assert palettes["blue_planet"].name == "Blue Planet"
    assert palettes["scarlet_dream"].speed == 0.0515873
    for palette_id in (
        "chinatown",
        "hazy_days",
        "midsummer_sun",
        "midwinter",
        "misty_ridge",
        "sailing_away",
        "shine",
    ):
        assert len(palettes[palette_id].colors) == 4
    assert len(palettes["winter_mountain"].colors) == 3


async def test_builtin_palette_categories(hass: HomeAssistant) -> None:
    palettes = await async_builtin_palettes(hass)

    assert len(PALETTE_CATEGORIES) == 26
    assert len(set(PALETTE_CATEGORIES)) == 26

    for palette in palettes.values():
        assert palette.categories
        assert len(palette.categories) == len(set(palette.categories))
        assert set(palette.categories) <= set(PALETTE_CATEGORIES)

    categories_used = {category for palette in palettes.values() for category in palette.categories}
    assert categories_used == set(PALETTE_CATEGORIES)

    assert palettes["miami"].categories == ("Race Day",)
    assert palettes["malibu_pink"].categories == ("Vibrant", "Summer Glow")
    assert palettes["savanna_sunset"].categories == ("Cosy", "Summer Glow")
    assert palettes["stadium"].categories == ("Sports Live",)
    assert palettes["scarlet_dream"].categories == ("Winding Down", "Luxurious")

    raw_palettes = json.loads(PALETTES_FILE.read_text(encoding="utf-8"))
    image_sources = [item["image_source"] for item in raw_palettes if "image_source" in item]
    assert len(image_sources) == 68
    assert len(set(image_sources)) == 68
    assert all(isinstance(url, str) and url.startswith("https://") for url in image_sources)


def test_builtin_palette_category_validation_and_model_roundtrip() -> None:
    base = {
        "palette_id": "test_palette",
        "name": "Test palette",
        "colors": [{"x": 0.5, "y": 0.4, "brightness": 80.0}],
        "speed": 0.5,
    }
    for bad in (
        base,
        {**base, "categories": []},
        {**base, "categories": "Cosy"},
        {**base, "categories": ["Cosy", "Cosy"]},
        {**base, "categories": None},
        {**base, "categories": [123]},
        {**base, "categories": ["Not A Real Category"]},
    ):
        with pytest.raises(ValueError, match="Invalid categories"):
            _parse_builtin_palette(bad)

    custom = Palette(
        "custom:plain",
        "Plain",
        PaletteSource.CUSTOM,
        [PaletteColor(0.5, 0.4, 80.0)],
        0.5,
    )
    assert custom.categories == ()
    assert "categories" not in custom.to_dict()
    assert Palette.from_dict(custom.to_dict()) == custom

    categorized = _parse_builtin_palette({**base, "categories": ["Cosy"]})
    assert categorized.categories == ("Cosy",)
    assert categorized.to_dict()["categories"] == ["Cosy"]
    assert Palette.from_dict(categorized.to_dict()) == categorized


def test_standard_scenes() -> None:
    assert [
        (scene.scene_id, scene.brightness, scene.mireds, scene.xy)
        for scene in STANDARD_SCENES.values()
    ] == [
        (10, 30, 370, None),
        (11, 56.25, 447, None),
        (12, 100, 346, None),
        (13, 100, 370, None),
        (14, 10, 500, (0.5610, 0.4042)),
        (15, 100, 233, None),
        (16, 100, 156, None),
        (17, 35, 500, (0.5610, 0.4042)),
        (18, 100, 250, None),
        (19, 100, 153, None),
    ]
    assert all(key == scene.key for key, scene in STANDARD_SCENES.items())
    # the keys zones offer by default
    assert tuple(STANDARD_SCENES) == STANDARD_SCENE_KEYS
    for key in ("concentrate", "energize", "nightlight", "read", "relax", "rest"):
        assert STANDARD_SCENES[key].categories == ("Waking Up", "All-Day Scenes")
    for key in ("dimmed", "bright", "cool_bright", "daylight_bright"):
        assert STANDARD_SCENES[key].categories == ()


def test_hue_effects() -> None:
    assert tuple(HUE_EFFECTS) == EFFECT_KEYS
    assert [
        (effect.key, effect.effect_id, effect.default_brightness, len(effect.chips))
        for effect in HUE_EFFECTS.values()
    ] == [
        ("candle", EFFECT_CANDLE, 26.09, 3),
        ("fire", EFFECT_FIRE, 84.19, 3),
        ("glisten", EFFECT_GLISTEN, 100.0, 3),
        ("sparkle", EFFECT_SPARKLE, 100.0, 4),
        ("underwater", EFFECT_UNDERWATER, 100.0, 4),
        ("cosmos", EFFECT_COSMOS, 100.0, 4),
        ("sunbeam", EFFECT_SUNBEAM, 100.0, 3),
        ("enchant", EFFECT_ENCHANT, 50.2, 1),
        ("prism", EFFECT_PRISM, 100.0, 2),
        ("opal", EFFECT_OPAL, 100.0, 2),
    ]
    for effect in HUE_EFFECTS.values():
        assert effect.default_speed == DEFAULT_EFFECT_SPEED
        assert 0.0 <= effect.min_speed <= effect.default_speed <= effect.max_speed <= 1.0
        assert effect.max_speed > effect.min_speed
        assert 1 <= len(effect.chips) <= MAX_EFFECT_COLOR_PRESETS
        # each colour preset is either a colour or a colour temperature
        assert all((chip.xy is None) != (chip.mireds is None) for chip in effect.chips)
    assert (
        HUE_EFFECTS["underwater"].min_speed,
        HUE_EFFECTS["underwater"].max_speed,
    ) == (0.1984, 0.5)
    assert (
        HUE_EFFECTS["cosmos"].min_speed,
        HUE_EFFECTS["cosmos"].max_speed,
    ) == (0.25, 0.6151)
    assert (
        HUE_EFFECTS["opal"].min_speed,
        HUE_EFFECTS["opal"].max_speed,
    ) == (0.3889, 0.5794)
    assert (HUE_EFFECTS["candle"].min_speed, HUE_EFFECTS["candle"].max_speed) == (0.0, 1.0)
    assert HUE_EFFECTS["candle"].chips == (
        EffectColorChip(xy=(0.4900, 0.4100), name="Default"),
        EffectColorChip(xy=(0.5798, 0.3922), name="Orange"),
        EffectColorChip(mireds=500, name="Warm White"),
    )
    assert len(BUILTIN_EFFECT_KEYS) == 29
    assert tuple(BUILTIN_EFFECT_SCENES) == BUILTIN_EFFECT_KEYS
    assert all(
        effect.name and effect.preset >= 1 and effect.source is PaletteSource.BUILTIN
        for effect in BUILTIN_EFFECT_SCENES.values()
    )
    assert tuple(key for key, _, _ in EFFECT_CATEGORIES) == (
        "flames",
        "sparkly",
        "wavy",
        "drops",
        "loops",
    )
    assert tuple(base for _, _, bases in EFFECT_CATEGORIES for base in bases) == EFFECT_KEYS


def test_smart_scenes() -> None:
    assert tuple(SMART_SCENES) == SMART_SCENE_KEYS
    palettes = {item["palette_id"] for item in json.loads(PALETTES_FILE.read_text())}
    for key, schedule in SMART_SCENES.items():
        assert key == schedule.key
        assert schedule.transition == 60
        assert smart_schedule_error(schedule.slots, schedule.transition) is None
        assert schedule.slots[0].kind is TimeSlotKind.TIME
        assert (schedule.slots[0].hour, schedule.slots[0].minute) == (0, 0)
        for slot in schedule.slots:
            assert slot.scene_key in STANDARD_SCENES or slot.scene_key in palettes
    assert SMART_SCENES["natural_light"].categories == ("All-Day Scenes",)
    assert SMART_SCENES["golden_hours"].categories == ("All-Day Scenes", "Harvest Hues")
    assert SMART_SCENES["natures_colours"].categories == ("All-Day Scenes",)
    assert SMART_SCENES["natural_light"].slots == (
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 0, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
        SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
        SmartSceneSlot(TimeSlotKind.TIME, "relax", 20, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "rest", 22, 0),
    )


def test_every_scene_is_named_in_each_language() -> None:
    names = {item["palette_id"]: item["name"] for item in json.loads(PALETTES_FILE.read_text())}
    # the keys share the scene entities' unique ids and translations with the palette ids
    registries = [names.keys(), *(registry.keys() for registry in SCENE_REGISTRIES)]
    for first, second in itertools.combinations(registries, 2):
        assert not first & second
    keys = {effect_translation_key(key) for key in set().union(*registries)}
    for language in ("en", "nl"):
        scenes = json.loads((TRANSLATIONS / f"{language}.json").read_text())["entity"]["scene"]
        assert scenes.keys() == keys
        # zones list their scenes by name
        assert len({scene["name"].casefold() for scene in scenes.values()}) == len(scenes)
    english = json.loads((TRANSLATIONS / "en.json").read_text())["entity"]["scene"]
    assert {palette_id: english[palette_id]["name"] for palette_id in names} == names


async def test_scene_names(hass: HomeAssistant) -> None:
    dutch = await async_scene_names(hass, "nl")
    assert len(dutch) == 175
    assert dutch["natural_light"] == "Natuurlijk licht"
    assert dutch["rolling_hills"] == "Glooiende heuvels"
    assert dutch["babys_breath"] == "Gipskruid"
    assert dutch["cool_bright"] == "Koel helder"
    assert dutch["daylight_bright"] == "Daglicht helder"
    assert dutch["fire"] == "Haardvuur"
    # a language without translations gets the English names
    german = await async_scene_names(hass, "de")
    assert german["rolling_hills"] == "Rolling hills"
    assert german["natures_colours"] == "Nature's colours"
