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
from custom_components.scenic_zha.const import MAX_CUSTOM_PALETTES
from custom_components.scenic_zha.library import parse_custom_palettes
from custom_components.scenic_zha.models import (
    DEFAULT_EFFECT_SPEED,
    EFFECT_KEYS,
    MAX_EFFECT_COLOR_PRESETS,
    SMART_SCENE_KEYS,
    STANDARD_SCENE_KEYS,
    BuiltinSceneOverrides,
    Palette,
    PaletteColor,
    PaletteSource,
    TimeSlotKind,
    ZoneConfig,
    ZoneStateRecord,
    effect_translation_key,
    smart_schedule_error,
)
from custom_components.scenic_zha.protocol import MAX_PALETTE_COLORS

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

    assert palettes
    assert len(PALETTE_CATEGORIES) == len(set(PALETTE_CATEGORIES))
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
        assert palette.categories
        assert len(palette.categories) == len(set(palette.categories))
        assert set(palette.categories) <= set(PALETTE_CATEGORIES)

    categories_used = {category for palette in palettes.values() for category in palette.categories}
    assert categories_used == set(PALETTE_CATEGORIES)

    raw_palettes = json.loads(PALETTES_FILE.read_text(encoding="utf-8"))
    image_sources = [item["image_source"] for item in raw_palettes if "image_source" in item]
    assert len(image_sources) == len(set(image_sources))
    assert all(isinstance(url, str) and url.startswith("https://") for url in image_sources)


def test_builtin_palette_category_validation_and_model_roundtrip() -> None:
    base = {
        "palette_id": "test_palette",
        "name": "Test palette",
        "colors": [{"x": 0.5, "y": 0.4, "brightness": 80.0}],
        "speed": 0.5,
    }
    with pytest.raises(ValueError, match="Invalid categories"):
        _parse_builtin_palette({**base, "categories": ["Not A Real Category"]})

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
    assert tuple(STANDARD_SCENES) == STANDARD_SCENE_KEYS
    scene_ids = [scene.scene_id for scene in STANDARD_SCENES.values()]
    assert len(scene_ids) == len(set(scene_ids))
    for key, scene in STANDARD_SCENES.items():
        assert key == scene.key
        assert 0 < scene.brightness <= 100
        assert 153 <= scene.mireds <= 500
        assert scene.xy is None or (0 <= scene.xy[0] <= 1 and 0 <= scene.xy[1] <= 1)


def test_hue_effects() -> None:
    assert tuple(HUE_EFFECTS) == EFFECT_KEYS
    effect_ids = [effect.effect_id for effect in HUE_EFFECTS.values()]
    assert len(effect_ids) == len(set(effect_ids))
    for key, effect in HUE_EFFECTS.items():
        assert key == effect.key
        assert 0 < effect.default_brightness <= 100
        assert effect.default_speed == DEFAULT_EFFECT_SPEED
        assert 0.0 <= effect.min_speed <= effect.default_speed <= effect.max_speed <= 1.0
        assert effect.max_speed > effect.min_speed
        assert 1 <= len(effect.chips) <= MAX_EFFECT_COLOR_PRESETS
        assert all((chip.xy is None) != (chip.mireds is None) for chip in effect.chips)
    assert tuple(BUILTIN_EFFECT_SCENES) == BUILTIN_EFFECT_KEYS
    assert len(BUILTIN_EFFECT_KEYS) == len(set(BUILTIN_EFFECT_KEYS))
    assert all(
        effect.name and effect.preset >= 1 and effect.source is PaletteSource.BUILTIN
        for effect in BUILTIN_EFFECT_SCENES.values()
    )
    assert tuple(base for _, _, bases in EFFECT_CATEGORIES for base in bases) == EFFECT_KEYS


def test_smart_scenes() -> None:
    assert tuple(SMART_SCENES) == SMART_SCENE_KEYS
    palettes = {item["palette_id"] for item in json.loads(PALETTES_FILE.read_text())}
    for key, schedule in SMART_SCENES.items():
        assert key == schedule.key
        assert smart_schedule_error(schedule.slots, schedule.transition) is None
        assert schedule.slots[0].kind is TimeSlotKind.TIME
        assert (schedule.slots[0].hour, schedule.slots[0].minute) == (0, 0)
        for slot in schedule.slots:
            assert slot.scene_key in STANDARD_SCENES or slot.scene_key in palettes


def test_unicode_digit_effect_key_rejected() -> None:
    bad = "candle:\u00b2"
    zone = ZoneConfig.from_dict(
        {
            "group_id": 1,
            "entity_id": "light.z",
            "effects": ["candle", bad],
            "effect_settings": {bad: {"speed": 0.4}},
        }
    )
    overrides = BuiltinSceneOverrides.from_dict({"effects": {bad: {"speed": 0.4}}})
    assert zone.effects == ["candle"]
    assert zone.effect_settings == {}
    assert overrides.effects == {}


def test_parse_custom_palettes_and_zone_record_guards() -> None:
    def _raw(pid: str, source: str = "custom") -> dict[str, object]:
        return {
            "palette_id": pid,
            "name": pid,
            "source": source,
            "colors": [{"x": 0.5, "y": 0.4, "brightness": 80.0}],
            "speed": 0.5,
        }

    entries = [
        _raw("custom:bad_src", source="builtin"),
        _raw("relax"),
        _raw("rolling_hills"),
        *(_raw(f"custom:{i}") for i in range(MAX_CUSTOM_PALETTES + 5)),
    ]
    parsed = parse_custom_palettes(entries, builtin_ids=("rolling_hills",))
    assert len(parsed) == MAX_CUSTOM_PALETTES
    assert "custom:bad_src" not in parsed
    assert "relax" not in parsed
    assert "rolling_hills" not in parsed

    assert ZoneStateRecord.from_dict({"active_key": {}}) == ZoneStateRecord()
    assert ZoneStateRecord.from_dict({"brightness": True}) == ZoneStateRecord()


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
