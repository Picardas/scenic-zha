"""The built-in palettes, the standard scenes and their names."""

from collections.abc import Mapping
import itertools
import json

from homeassistant.core import HomeAssistant
from homeassistant.util import slugify

from custom_components.zha_scenes.builtin import (
    PALETTES_FILE,
    STANDARD_SCENES,
    async_builtin_palettes,
    async_scene_names,
)
from custom_components.zha_scenes.const import MIN_PALETTE_COLORS
from custom_components.zha_scenes.models import STANDARD_SCENE_KEYS, PaletteSource
from custom_components.zha_scenes.protocol import MAX_PALETTE_COLORS

TRANSLATIONS = PALETTES_FILE.parent / "translations"
# the built-in scenes other than palettes, by key
SCENE_REGISTRIES: tuple[Mapping[str, object], ...] = (STANDARD_SCENES,)


async def test_builtin_palettes(hass: HomeAssistant) -> None:
    palettes = await async_builtin_palettes(hass)

    assert len(palettes) == 44
    for palette_id, palette in palettes.items():
        assert palette.palette_id == palette_id == slugify(palette.name.replace("'", ""))
        assert palette.source is PaletteSource.BUILTIN
        assert MIN_PALETTE_COLORS <= len(palette.colors) <= MAX_PALETTE_COLORS
        assert 0 < palette.speed <= 1
        assert all(0 < color.brightness <= 100 for color in palette.colors)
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
    assert len(dutch) == 54
    assert dutch["rolling_hills"] == "Glooiende heuvels"
    assert dutch["babys_breath"] == "Gipskruid"
    assert dutch["cool_bright"] == "Koel helder"
    assert dutch["daylight_bright"] == "Daglicht helder"
    # a language without translations gets the English names
    assert (await async_scene_names(hass, "de"))["rolling_hills"] == "Rolling hills"
