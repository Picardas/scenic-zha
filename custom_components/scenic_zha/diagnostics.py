"""Redacted Home Assistant diagnostics for Scenic-ZHA."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_AUTOMATIONS_LABEL,
    CONF_CORRECTIONS,
    CONF_DEFAULT_SCENES,
    CONF_RECOLOUR_LIGHT_CARDS,
    CONF_REDIRECT_OVERVIEW_LIGHTS,
    CONF_SCENE_IMAGES_PATH,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
)
from .dashboard import lovelace_compat_degraded
from .models import Lamp, PaletteSource, ZoneConfig
from .routines import automations_compat_degraded
from .zha_compat import probe_zha_compat
from .zigbee import async_zha_ready

if TYPE_CHECKING:
    from . import ScenicZhaConfigEntry
    from .manager import ScenicZhaManager


def _safe_zone_lamps(
    manager: ScenicZhaManager, zone: ZoneConfig, *, include_unavailable: bool
) -> list[Lamp]:
    """Return lamps for `zone`, falling back to empty when ZHA cannot resolve it."""
    try:
        return manager.zone_lamps(zone, include_unavailable=include_unavailable)
    except HomeAssistantError:
        return []


def _safe_zone_plug_count(manager: ScenicZhaManager, zone: ZoneConfig) -> int:
    """Return plug count for `zone`, falling back to zero when ZHA cannot resolve it."""
    try:
        return len(manager.zone_plugs(zone))
    except HomeAssistantError:
        return 0


def _zone_summary(
    index: int,
    zone: ZoneConfig,
    manager: ScenicZhaManager,
    unresponsive: set[str],
) -> tuple[dict[str, Any], list[str]]:
    """Return an anonymized summary for `zone` and its lamp entity ids for compat probing."""
    all_lamps = _safe_zone_lamps(manager, zone, include_unavailable=True)
    available_lamps = _safe_zone_lamps(manager, zone, include_unavailable=False)
    lamp_kinds = dict(sorted(Counter(lamp.kind.value for lamp in all_lamps).items()))
    lamp_ids = [lamp.entity_id for lamp in all_lamps]
    record = manager.zone_record(zone.zone_id)
    summary: dict[str, Any] = {
        "index": index,
        "is_group": zone.group_id is not None,
        "lamp_count": len(all_lamps),
        "available_lamp_count": len(available_lamps),
        "lamp_kinds": lamp_kinds,
        "zll_count": sum(1 for lamp in all_lamps if lamp.zll),
        "hue_effects_count": sum(1 for lamp in all_lamps if lamp.hue_effects),
        "wide_gamut_count": sum(1 for lamp in all_lamps if lamp.wide_gamut),
        "plug_count": _safe_zone_plug_count(manager, zone),
        "offered_counts": {
            "smart": len(zone.smart_scenes),
            "standard": len(zone.standard_scenes),
            "saved": len(zone.captured_scenes),
            "effect": len(zone.effects),
            "palette": len(zone.palettes),
        },
        "has_active_scene": record.active_key is not None,
        "active_kind": record.active_kind.value if record.active_kind is not None else None,
        "dynamic": record.dynamic,
        "has_smart_slot": record.smart_slot_scene is not None,
        "unresponsive_count": sum(1 for entity_id in lamp_ids if entity_id in unresponsive),
    }
    return summary, lamp_ids


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ScenicZhaConfigEntry
) -> dict[str, Any]:
    """Return privacy-safe diagnostics for a Scenic-ZHA config entry."""
    manager = entry.runtime_data
    unresponsive = set(manager.unresponsive_lamp_entity_ids())
    zone_summaries: list[dict[str, Any]] = []
    all_lamp_entity_ids: list[str] = []
    for index, zone in enumerate(manager.zones.values()):
        summary, lamp_ids = _zone_summary(index, zone, manager, unresponsive)
        zone_summaries.append(summary)
        all_lamp_entity_ids.extend(lamp_ids)

    default_scenes = entry.options.get(CONF_DEFAULT_SCENES)
    corrections = entry.options.get(CONF_CORRECTIONS)
    return {
        "storage": {
            "version": STORAGE_VERSION,
            "minor_version": STORAGE_MINOR_VERSION,
        },
        "compatibility": {
            "zha": probe_zha_compat(
                hass,
                zha_ready=async_zha_ready(hass),
                lamp_entity_ids=all_lamp_entity_ids,
            ),
            "lovelace": {
                "dashboard_path_degraded": lovelace_compat_degraded(),
            },
            "automations": {
                "introspection_degraded": automations_compat_degraded(),
            },
        },
        "zones": zone_summaries,
        "library": {
            "builtin_palettes": sum(
                1 for pal in manager.palettes.values() if pal.source is PaletteSource.BUILTIN
            ),
            "custom_palettes": sum(
                1 for pal in manager.palettes.values() if pal.source is PaletteSource.CUSTOM
            ),
            "custom_smart_scenes": len(manager.custom_smart_scenes),
            "custom_effects": sum(
                1 for eff in manager.effects.values() if eff.source is PaletteSource.CUSTOM
            ),
            "global_builtin_overrides": len(manager.global_builtin_override_keys()),
        },
        "cache": manager.cache.stats(),
        "options": {
            "recolour_light_cards": bool(entry.options.get(CONF_RECOLOUR_LIGHT_CARDS, False)),
            "redirect_overview_lights": bool(
                entry.options.get(CONF_REDIRECT_OVERVIEW_LIGHTS, False)
            ),
            "has_automations_label": bool(entry.options.get(CONF_AUTOMATIONS_LABEL)),
            "has_scene_images_path": bool(entry.options.get(CONF_SCENE_IMAGES_PATH)),
            "default_scenes_count": len(default_scenes) if isinstance(default_scenes, list) else 0,
            "corrections_count": len(corrections) if isinstance(corrections, dict) else 0,
        },
    }
