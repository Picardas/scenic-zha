"""Unit tests for SceneCatalog lookups, overrides, labels, and resolution."""

from __future__ import annotations

from dataclasses import replace

from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha.builtin import BUILTIN_EFFECT_SCENES, STANDARD_SCENES
from custom_components.scenic_zha.catalog import SceneCatalog
from custom_components.scenic_zha.const import CONF_DEFAULT_SCENES, DOMAIN
from custom_components.scenic_zha.models import (
    DEFAULT_ZONE_SCENES,
    BuiltinSceneOverrides,
    CapturedScene,
    EffectScene,
    EffectSettings,
    PaletteSettings,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSettings,
    SmartSceneSlot,
    StandardSceneSettings,
    TimeSlotKind,
    ZoneConfig,
)

from .common import lamp, palette


def _make_catalog(
    *,
    options: dict[str, object] | None = None,
    names: dict[str, str] | None = None,
    builtin_palettes: dict[str, object] | None = None,
) -> tuple[SceneCatalog, ZoneConfig, BuiltinSceneOverrides, dict[str, SmartSceneSchedule]]:
    entry = MockConfigEntry(domain=DOMAIN, options=options or {})
    pal = replace(palette("ocean", name="Ocean"), source=PaletteSource.BUILTIN)
    zone = ZoneConfig(
        group_id=1001,
        entity_id="light.living",
        standard_scenes=["relax", "read"],
        effects=["candle"],
        palettes=["ocean"],
        captured_scenes=[CapturedScene(key="saved:1", name="Movie", scene_id=10, lamps={})],
    )
    overrides = BuiltinSceneOverrides()
    custom_smart: dict[str, SmartSceneSchedule] = {}
    effects = {
        **BUILTIN_EFFECT_SCENES,
        "effect:custom": EffectScene(
            key="effect:custom", name="Aurora", base="candle", source=PaletteSource.CUSTOM
        ),
    }
    catalog = SceneCatalog(
        entry=entry,
        zones={zone.zone_id: zone},
        palettes={pal.palette_id: pal} if builtin_palettes is None else builtin_palettes,  # type: ignore[arg-type]
        custom_smart_scenes=custom_smart,
        effects=effects,
        global_overrides=overrides,
        names=names
        or {
            "ocean": "Oceaan",
            "relax": "Ontspannen",
            "read": "Lezen",
            "natural_light": "Natuurlijk licht",
            "nightlight": "Nachtlicht",
            "dimmed": "Gedimd",
            "effect_candle": "Kaars",
        },
    )
    return catalog, zone, overrides, custom_smart


def test_override_precedence_global_then_zone() -> None:
    catalog, zone, overrides, _custom_smart = _make_catalog()
    overrides.palettes["ocean"] = PaletteSettings(speed=0.2)
    zone.palette_settings["ocean"] = PaletteSettings(speed=0.8)
    assert catalog.zone_palette(None, catalog._palettes["ocean"]).speed == 0.2
    assert catalog.zone_palette(zone, catalog._palettes["ocean"]).speed == 0.8

    overrides.effects["candle"] = EffectSettings(brightness=40)
    zone.effect_settings["candle"] = EffectSettings(brightness=75)
    assert catalog.zone_effect(None, BUILTIN_EFFECT_SCENES["candle"]).brightness == 40
    assert catalog.zone_effect(zone, BUILTIN_EFFECT_SCENES["candle"]).brightness == 75

    overrides.standard_scenes["relax"] = StandardSceneSettings(brightness=30, mireds=420)
    zone.standard_settings["relax"] = StandardSceneSettings(brightness=55)
    std, ct_changed = catalog.zone_standard_scene(zone, STANDARD_SCENES["relax"])
    assert std.brightness == 55
    assert std.mireds == 420
    assert ct_changed is True

    overrides.smart_scenes["natural_light"] = SmartSceneSettings(transition=90)
    zone.smart_scene_settings["natural_light"] = SmartSceneSettings(transition=120)
    assert catalog.resolve_smart_schedule("natural_light", None).transition == 90
    assert catalog.resolve_smart_schedule("natural_light", zone).transition == 120


def test_resolve_scene_kind_and_key_with_english_aliases() -> None:
    catalog, zone, _overrides, custom_smart = _make_catalog()
    custom_smart["smart:work"] = SmartSceneSchedule(
        key="smart:work",
        name="Focus Day",
        slots=(SmartSceneSlot(TimeSlotKind.TIME, "read", hour=9, minute=0),),
        transition=60,
    )
    assert catalog.resolve_scene_kind(zone, "smart:work") is SceneKind.SMART
    assert catalog.resolve_scene_kind(zone, "relax") is SceneKind.STANDARD
    assert catalog.resolve_scene_kind(zone, "saved:1") is SceneKind.SAVED
    assert catalog.resolve_scene_kind(zone, "candle") is SceneKind.EFFECT
    assert catalog.resolve_scene_kind(zone, "ocean") is SceneKind.PALETTE
    assert catalog.resolve_scene_kind(zone, "missing") is None

    assert catalog.resolve_scene_key(zone, "ocean") == "ocean"
    assert catalog.resolve_scene_key(zone, "  oceaan  ") == "ocean"
    assert catalog.resolve_scene_key(zone, "movie") == "saved:1"
    assert catalog.resolve_scene_key(zone, "Natural Light") == "natural_light"
    assert catalog.resolve_scene_key(zone, "unknown") is None


def test_is_name_taken_across_library_saved_and_local_renames() -> None:
    catalog, zone, _overrides, _custom_smart = _make_catalog()
    zone.palette_settings["ocean"] = PaletteSettings(name="Deep Blue")

    assert catalog.is_name_taken("ontspannen", None, [zone]) is True
    assert catalog.is_name_taken("ontspannen", "relax", [zone]) is False
    assert catalog.is_name_taken("movie", None, [zone]) is True
    assert catalog.is_name_taken("deep blue", None, [zone]) is True
    assert catalog.is_name_taken("deep blue", "ocean", [zone]) is False
    assert catalog.is_name_taken("aurora", None, [zone]) is True
    assert catalog.is_name_taken("unused name", None, [zone]) is False


def test_resolve_effect_preset_remap_and_validation() -> None:
    catalog, zone, _overrides, _custom_smart = _make_catalog()
    assert catalog.resolve_effect_preset(zone, "candle", None) == ("candle", None)
    assert catalog.resolve_effect_preset(zone, "candle", 1) == ("candle", None)
    # preset 2 is not offered on zone, so it stays parameterized
    assert catalog.resolve_effect_preset(zone, "candle", 2) == ("candle", 2)
    zone.effects.append("candle:2")
    assert catalog.resolve_effect_preset(zone, "candle", 2) == ("candle:2", None)

    with pytest.raises(HomeAssistantError):
        catalog.resolve_effect_preset(zone, "effect:custom", 1)
    with pytest.raises(HomeAssistantError):
        catalog.resolve_effect_preset(zone, "candle", 99)


def test_scene_included_lamps_and_default_zone_scenes() -> None:
    catalog_default, zone, _overrides, _custom_smart = _make_catalog()
    assert catalog_default.default_zone_scenes() == list(DEFAULT_ZONE_SCENES)

    catalog_custom, _z, _o, _c = _make_catalog(
        options={CONF_DEFAULT_SCENES: ["read", "missing", "relax", "read"]}
    )
    assert catalog_custom.default_zone_scenes() == ["read", "relax"]

    l1, l2 = lamp(1), lamp(2)
    zone.scene_excluded_lamps["relax"] = [l2.ieee]
    assert catalog_default.scene_included_lamps(zone, [l1, l2], "relax") == [l1]
    assert catalog_default.scene_included_lamps(zone, [l1, l2], "read") == [l1, l2]
