"""The built-in palettes, the standard scenes and their names."""

from collections.abc import Mapping
import itertools
import json

from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from custom_components.zha_scenes.builtin import (
    HUE_EFFECTS,
    PALETTES_FILE,
    STANDARD_SCENES,
    async_builtin_palettes,
    async_scene_names,
)
from custom_components.zha_scenes.const import MIN_PALETTE_COLORS
from custom_components.zha_scenes.models import (
    EFFECT_KEYS,
    STANDARD_SCENE_KEYS,
    EffectColorChip,
    PaletteSource,
)
from custom_components.zha_scenes.protocol import (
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
SCENE_REGISTRIES: tuple[Mapping[str, object], ...] = (STANDARD_SCENES, HUE_EFFECTS)


async def test_builtin_palettes(hass: HomeAssistant) -> None:
    palettes = await async_builtin_palettes(hass)

    assert len(palettes) == 133
    for palette_id, palette in palettes.items():
        assert palette.palette_id == palette_id == slugify(palette.name.replace("'", ""))
        assert palette.source is PaletteSource.BUILTIN
        assert MIN_PALETTE_COLORS <= len(palette.colors) <= MAX_PALETTE_COLORS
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
    assert sum(len(effect.chips) for effect in HUE_EFFECTS.values()) == 29
    for key, effect in HUE_EFFECTS.items():
        assert key == effect.key
        for chip in effect.chips:
            assert isinstance(chip, EffectColorChip)
            assert (chip.xy is None) != (chip.mireds is None)
    assert HUE_EFFECTS["candle"].chips == (
        EffectColorChip(xy=(0.4900, 0.4100)),
        EffectColorChip(xy=(0.5798, 0.3922)),
        EffectColorChip(mireds=500),
    )
    assert HUE_EFFECTS["sparkle"].chips[0] == EffectColorChip(mireds=370)
    assert HUE_EFFECTS["sparkle"].chips[3] == EffectColorChip(mireds=153)
    assert HUE_EFFECTS["enchant"].chips == (EffectColorChip(xy=(0.1532, 0.0476)),)


def test_every_scene_is_named_in_each_language() -> None:
    names = {item["palette_id"]: item["name"] for item in json.loads(PALETTES_FILE.read_text())}
    # the keys share the scene entities' unique ids and translations with the palette ids
    registries = [names.keys(), *(registry.keys() for registry in SCENE_REGISTRIES)]
    for first, second in itertools.combinations(registries, 2):
        assert not first & second
    keys = set().union(*registries)
    for language in ("en", "nl"):
        scenes = json.loads((TRANSLATIONS / f"{language}.json").read_text())["entity"]["scene"]
        assert scenes.keys() == keys
        # zones list their scenes by name
        assert len({scene["name"].casefold() for scene in scenes.values()}) == len(scenes)
    english = json.loads((TRANSLATIONS / "en.json").read_text())["entity"]["scene"]
    assert {palette_id: english[palette_id]["name"] for palette_id in names} == names


async def test_scene_names(hass: HomeAssistant) -> None:
    dutch = await async_scene_names(hass, "nl")
    assert len(dutch) == 153
    assert dutch["rolling_hills"] == "Glooiende heuvels"
    assert dutch["babys_breath"] == "Gipskruid"
    assert dutch["cool_bright"] == "Koel helder"
    assert dutch["daylight_bright"] == "Daglicht helder"
    assert dutch["candle"] == "Kaars"
    assert dutch["fire"] == "Haardvuur"
    # a language without translations gets the English names
    german = await async_scene_names(hass, "de")
    assert german["rolling_hills"] == "Rolling hills"
    assert german["candle"] == "Candle"
    assert german["fire"] == "Fireplace"
