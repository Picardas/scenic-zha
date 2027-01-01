"""Tests for privacy-safe Home Assistant diagnostics."""

from __future__ import annotations

import json
from unittest.mock import patch

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.scenic_zha import dashboard, diagnostics, routines, zha_compat
from custom_components.scenic_zha.const import (
    CONF_AUTOMATIONS_LABEL,
    CONF_CORRECTIONS,
    CONF_DEFAULT_SCENES,
    CONF_RECOLOUR_LIGHT_CARDS,
    CONF_REDIRECT_OVERVIEW_LIGHTS,
    CONF_SCENE_IMAGES_PATH,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from custom_components.scenic_zha.models import (
    EffectScene,
    PaletteSource,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.scenic_zha.protocol import SceneContent

from .common import INTEGRATION, ZONE_ID, lamp, palette, set_palettes


@pytest.fixture(autouse=True)
def _reset_compat() -> object:
    """Ensure compatibility flags start and end clean."""
    zha_compat.reset_compat_state()
    dashboard.reset_lovelace_compat()
    routines.reset_automations_compat()
    yield
    zha_compat.reset_compat_state()
    dashboard.reset_lovelace_compat()
    routines.reset_automations_compat()


async def test_diagnostics_schema_and_redaction(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Diagnostics exports structured counts and compat probes without leaking private data."""
    manager = loaded.runtime_data
    private_label = "private_dashboard_label"
    private_images = "private_dir/local_tiles"
    private_palette_name = "Private Bedroom Palette"
    private_smart_name = "Private Smart Schedule"
    private_effect_name = "Private Candle Effect"

    hass.config_entries.async_update_entry(
        loaded,
        options={
            **loaded.options,
            CONF_RECOLOUR_LIGHT_CARDS: True,
            CONF_REDIRECT_OVERVIEW_LIGHTS: True,
            CONF_AUTOMATIONS_LABEL: private_label,
            CONF_SCENE_IMAGES_PATH: private_images,
            CONF_DEFAULT_SCENES: ["natural_light", "relax"],
            CONF_CORRECTIONS: {lamp(3).ieee: 2700},
        },
    )
    set_palettes(manager, [palette("custom:a", name=private_palette_name)])
    manager.custom_smart_scenes["smart:private"] = SmartSceneSchedule(
        key="smart:private",
        name=private_smart_name,
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "relax", hour=0, minute=0),
            SmartSceneSlot(TimeSlotKind.TIME, "read", hour=8, minute=0),
        ),
        transition=60,
    )
    manager.effects["effect:private"] = EffectScene(
        key="effect:private",
        name=private_effect_name,
        base="candle",
        source=PaletteSource.CUSTOM,
    )
    await manager.async_activate(ZONE_ID, "custom:a")
    manager.record_dispatch_health((lamp(2).ieee,))
    manager.cache.set_stored(lamp(1).ieee, 0, 0x80, SceneContent(100, 1000, 2000))
    manager.cache.set_gradient(lamp(1).ieee, gradient=True)
    hass.states.async_set(lamp(1).entity_id, "on", {"effect_list": ["candle", "sparkle"]})
    await hass.async_block_till_done()

    with patch(f"{INTEGRATION}.diagnostics.async_zha_ready", return_value=True):
        result = await diagnostics.async_get_config_entry_diagnostics(hass, loaded)

    serialized = json.dumps(result)
    for forbidden in (
        lamp(1).ieee,
        lamp(2).ieee,
        lamp(3).ieee,
        lamp(4).ieee,
        lamp(1).entity_id,
        lamp(2).entity_id,
        "light.zone_group",
        private_label,
        private_images,
        private_palette_name,
        private_smart_name,
        private_effect_name,
        "custom:a",
        "smart:private",
        "effect:private",
    ):
        assert forbidden not in serialized

    assert result["storage"] == {
        "version": STORAGE_VERSION,
        "minor_version": STORAGE_MINOR_VERSION,
    }
    assert result["compatibility"]["zha"]["gateway_proxy_available"] is True
    assert result["compatibility"]["zha"]["native_hue_effects_detected"] is True
    assert result["compatibility"]["zha"]["transition_guard_degraded"] is False
    assert result["compatibility"]["zha"]["color_cache_degraded"] is False
    assert result["compatibility"]["lovelace"] == {"dashboard_path_degraded": False}
    assert result["compatibility"]["automations"] == {"introspection_degraded": False}

    assert len(result["zones"]) == 1
    zone = result["zones"][0]
    assert zone["index"] == 0
    assert zone["is_group"] is True
    assert zone["lamp_count"] == 4
    assert zone["available_lamp_count"] == 4
    assert zone["unresponsive_count"] == 1
    assert zone["has_active_scene"] is True
    assert zone["active_kind"] == "palette"
    assert zone["offered_counts"]["palette"] == 2
    assert result["library"]["custom_palettes"] >= 1
    assert result["library"]["custom_smart_scenes"] == 1
    assert result["library"]["custom_effects"] == 1
    assert result["cache"]["lamps"] >= 1
    assert result["cache"]["stored_scenes"] >= 1
    assert result["cache"]["gradient_lamps"] >= 1
    assert result["options"] == {
        "recolour_light_cards": True,
        "redirect_overview_lights": True,
        "has_automations_label": True,
        "has_scene_images_path": True,
        "default_scenes_count": 2,
        "corrections_count": 1,
    }


async def test_diagnostics_cache_capability_counts_and_redaction(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Diagnostics exports learned capability counts without leaking IEEEs or entity IDs."""
    manager = loaded.runtime_data
    manager.cache.set_scene_mode(lamp(3).ieee, "standard")
    manager.cache.set_scene_mode(lamp(4).ieee, "direct")
    manager.cache.record_scene_limit(lamp(1).ieee, 8)

    with patch(f"{INTEGRATION}.diagnostics.async_zha_ready", return_value=True):
        result = await diagnostics.async_get_config_entry_diagnostics(hass, loaded)

    serialized = json.dumps(result)
    for n in (1, 2, 3, 4):
        assert lamp(n).ieee not in serialized
        assert lamp(n).entity_id not in serialized
    assert result["cache"]["standard_add_lamps"] == 1
    assert result["cache"]["direct_fallback_lamps"] == 1
    assert result["cache"]["limited_table_lamps"] == 1


async def test_diagnostics_reports_degraded_compat_flags(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Diagnostics reflects degraded ZHA, Lovelace, and automation compat probes."""
    zha_compat._mark_transition_degraded()
    zha_compat._mark_color_degraded()
    dashboard._warn_lovelace_changed("missing dashboards mapping")
    routines._warn_automations_changed("missing raw_config")

    with patch(f"{INTEGRATION}.diagnostics.async_zha_ready", return_value=False):
        result = await diagnostics.async_get_config_entry_diagnostics(hass, loaded)

    assert result["compatibility"]["zha"]["gateway_proxy_available"] is False
    assert result["compatibility"]["zha"]["transition_guard_degraded"] is True
    assert result["compatibility"]["zha"]["color_cache_degraded"] is True
    assert result["compatibility"]["lovelace"]["dashboard_path_degraded"] is True
    assert result["compatibility"]["automations"]["introspection_degraded"] is True
