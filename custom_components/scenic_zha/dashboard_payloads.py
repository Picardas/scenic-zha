"""Dashboard payload, swatch, colour conversion, and room resolution helpers."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import ATTR_RESTORED
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.util import color as color_util

from .builtin import (
    CT_SUPPORTED_EFFECTS,
    EFFECT_CATEGORIES,
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    STANDARD_SCENES,
)
from .const import DOMAIN
from .dashboard_store import sanitize_scene_layout
from .models import (
    EffectScene,
    Lamp,
    LampKind,
    Palette,
    PaletteSource,
    SceneKind,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
)
from .protocol import DEFAULT_MAX_MIREDS, DEFAULT_MIN_MIREDS, MAX_LEVEL, planckian_xy
from .routines import (
    RoomTarget,
    collect_labelled_plugs,
    collect_room_automations,
    collect_switches,
    display_name,
    format_entity_list_label,
    switch_automation_ids,
    umbrella_zones,
)
from .smart_scenes import ALLOWED_SMART_SLOT_KINDS
from .zigbee import entity_area_id

if TYPE_CHECKING:
    from .library import OfferedScene
    from .manager import ScenicZhaManager
    from .routines import Switch, SwitchSync

MAX_RGB = 255
MIN_BRIGHTNESS_PCT = 1
MAX_BRIGHTNESS_PCT = 100
MIN_KELVIN = 1000
MAX_KELVIN = 20000
_DEFAULT_WARM_MIREDS = 370
_XY_DECIMALS = 4
_XY_MIN_Y: Final = 1e-11
_SRGB_LIN_THRESHOLD: Final = 0.04045
_SRGB_GAMMA_THRESHOLD: Final = 0.0031308
_SRGB_SLOPE: Final = 12.92
_SRGB_OFFSET: Final = 0.055
_SRGB_SCALE: Final = 1.055
_SRGB_GAMMA: Final = 2.4
_SRGB_TO_XYZ_X: Final = (0.4124564, 0.3575761, 0.1804375)
_SRGB_TO_XYZ_Y: Final = (0.2126729, 0.7151522, 0.0721750)
_SRGB_TO_XYZ_Z: Final = (0.0193339, 0.1191920, 0.9503041)
_XYZ_TO_SRGB_R: Final = (3.2404542, -1.5371385, -0.4985314)
_XYZ_TO_SRGB_G: Final = (-0.9692660, 1.8760108, 0.0415560)
_XYZ_TO_SRGB_B: Final = (0.0556434, -0.2040259, 1.0572252)

_SMART_ICONS: dict[str, str] = {
    "natural_light": "mdi:sun-clock",
    "golden_hours": "mdi:weather-sunset",
    "natures_colours": "mdi:leaf",
}
_STANDARD_ICONS: dict[str, str] = {
    "dimmed": "mdi:brightness-4",
    "relax": "mdi:sofa",
    "read": "mdi:book-open-variant",
    "bright": "mdi:brightness-7",
    "nightlight": "mdi:weather-night",
    "concentrate": "mdi:lightbulb-on",
    "energize": "mdi:lightning-bolt",
    "rest": "mdi:candle",
    "cool_bright": "mdi:white-balance-sunny",
    "daylight_bright": "mdi:weather-sunny",
}
_EFFECT_ICONS: dict[str, str] = {
    "candle": "mdi:candle",
    "fire": "mdi:fire",
    "glisten": "mdi:shimmer",
    "sparkle": "mdi:creation",
    "underwater": "mdi:waves",
    "cosmos": "mdi:star-four-points",
    "sunbeam": "mdi:weather-sunny",
    "enchant": "mdi:auto-fix",
    "prism": "mdi:diamond-stone",
    "opal": "mdi:blur",
}
_KIND_DEFAULT_ICONS: dict[SceneKind, str] = {
    SceneKind.SMART: "mdi:sun-clock",
    SceneKind.STANDARD: "mdi:lightbulb-outline",
    SceneKind.SAVED: "mdi:bookmark-outline",
    SceneKind.EFFECT: "mdi:shimmer",
    SceneKind.PALETTE: "mdi:palette",
}


@dataclass(frozen=True, slots=True)
class _ResolvedZone:
    """Resolved runtime metadata for one configured zone."""

    zone: ZoneConfig
    light_entity_id: str
    lamps: list[Lamp]
    lamp_areas: dict[str, str | None]


def rgb_to_xy(
    rgb: Sequence[int], preserve_xy: tuple[float, float] | None = None
) -> tuple[float, float]:
    """Convert `[r, g, b]` to rounded CIE xy (sRGB D65), preserving `preserve_xy` on match."""
    if preserve_xy is not None and xy_to_rgb(preserve_xy) == list(rgb):
        return preserve_xy
    r_lin = _srgb_to_linear(rgb[0])
    g_lin = _srgb_to_linear(rgb[1])
    b_lin = _srgb_to_linear(rgb[2])
    x_val = _SRGB_TO_XYZ_X[0] * r_lin + _SRGB_TO_XYZ_X[1] * g_lin + _SRGB_TO_XYZ_X[2] * b_lin
    y_val = _SRGB_TO_XYZ_Y[0] * r_lin + _SRGB_TO_XYZ_Y[1] * g_lin + _SRGB_TO_XYZ_Y[2] * b_lin
    z_val = _SRGB_TO_XYZ_Z[0] * r_lin + _SRGB_TO_XYZ_Z[1] * g_lin + _SRGB_TO_XYZ_Z[2] * b_lin
    total = x_val + y_val + z_val
    if total <= 0.0:
        return (0.0, 0.0)
    return (round(x_val / total, _XY_DECIMALS), round(y_val / total, _XY_DECIMALS))


def kelvin_to_mired(kelvin: int, preserve_mireds: int | None = None) -> int:
    """Convert Kelvin to mired, preserving `preserve_mireds` when it round-trips to `kelvin`."""
    if (
        preserve_mireds is not None
        and preserve_mireds > 0
        and color_util.color_temperature_mired_to_kelvin(preserve_mireds) == kelvin
    ):
        return preserve_mireds
    return color_util.color_temperature_kelvin_to_mired(kelvin)


def serialize_color_temperature(mirek: int, brightness: float) -> dict[str, int] | None:
    """Serialize a stored mirek and brightness into `{kelvin, brightness}`."""
    if mirek <= 0:
        return None
    return {
        "kelvin": color_util.color_temperature_mired_to_kelvin(mirek),
        "brightness": clamp_brightness(brightness),
    }


@callback
def safe_zone_plugs(manager: ScenicZhaManager, zone: ZoneConfig) -> list[str]:
    """Return the plug entity ids of a zone, falling back to an empty list."""
    try:
        return manager.zone_plugs(zone)
    except HomeAssistantError:
        return []


@callback
def safe_zone_lamps(manager: ScenicZhaManager, zone: ZoneConfig) -> list[Lamp]:
    """Return all lamps of a zone including unavailable ones, falling back to an empty list."""
    return manager.tracked_lamps(zone, [])


def _umbrella_zones(zones_info: list[_ResolvedZone]) -> dict[str, list[ZoneConfig]]:
    """Map each umbrella (Whole House) zone to the rooms inside it."""
    return umbrella_zones(
        [info.zone for info in zones_info],
        {info.zone.zone_id: {lamp.ieee for lamp in info.lamps} for info in zones_info},
    )


def _floor_level(
    info: _ResolvedZone, areas: ar.AreaRegistry, floors: fr.FloorRegistry
) -> int | None:
    """Return the floor level most of a zone's lamps are on (ties go lowest), or None."""
    levels = Counter(
        floor.level
        for area_id in info.lamp_areas.values()
        if area_id is not None
        and (area := areas.async_get_area(area_id)) is not None
        and area.floor_id is not None
        and (floor := floors.async_get_floor(area.floor_id)) is not None
        and floor.level is not None
    )
    return min(levels, key=lambda level: (-levels[level], level)) if levels else None


def _default_room_order(
    hass: HomeAssistant,
    resolved: list[_ResolvedZone],
    umbrellas: AbstractSet[str],
    areas: ar.AreaRegistry,
    floors: fr.FloorRegistry,
) -> list[str]:
    """Order rooms: umbrellas, then floor level ascending (none last), then name."""

    def sort_key(info: _ResolvedZone) -> tuple[bool, bool, int, str]:
        level = _floor_level(info, areas, floors)
        name = display_name(hass, info.light_entity_id, include_device=True).casefold()
        return (info.zone.zone_id not in umbrellas, level is None, level or 0, name)

    return [info.zone.zone_id for info in sorted(resolved, key=sort_key)]


@callback
def _resolve_zones(
    manager: ScenicZhaManager, entities: er.EntityRegistry, devices: dr.DeviceRegistry
) -> list[_ResolvedZone]:
    """Resolve each zone's light entity and lamps, skipping zones without a light."""
    resolved: list[_ResolvedZone] = []
    for zone in manager.zones.values():
        light_entity_id = manager.zone_light_entity_id(zone)
        if light_entity_id is None:
            continue
        lamps = safe_zone_lamps(manager, zone)
        lamp_areas = {
            lamp.entity_id: entity_area_id(lamp.entity_id, entities, devices) for lamp in lamps
        }
        resolved.append(_ResolvedZone(zone, light_entity_id, lamps, lamp_areas))
    return resolved


@callback
def build_config(hass: HomeAssistant, manager: ScenicZhaManager) -> dict[str, Any]:
    """Assemble the `scenic_zha/config` response payload."""
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    areas = ar.async_get(hass)
    floors = fr.async_get(hass)

    resolved = _resolve_zones(manager, entities, devices)
    umbrellas = _umbrella_zones(resolved)

    zones_payload = [
        _zone_payload(
            hass,
            manager,
            info,
            inner_zones=umbrellas.get(info.zone.zone_id, []),
            entities=entities,
            devices=devices,
            areas=areas,
            floors=floors,
        )
        for info in resolved
    ]
    return {
        "add_dashboard": not manager.dashboard_state.added,
        "zones": zones_payload,
    }


def zone_ct_bounds(lamps: Sequence[Lamp]) -> tuple[int | None, int | None]:
    """Return the editor Kelvin range `(min_k, max_k)` for a zone's CT-capable lamps."""
    ct_lamps = [lamp for lamp in lamps if lamp.max_mireds is not None]
    if not ct_lamps:
        return (None, None)
    max_m = max(lamp.max_mireds for lamp in ct_lamps if lamp.max_mireds is not None)
    min_vals = [
        lamp.min_mireds for lamp in ct_lamps if lamp.min_mireds is not None and lamp.min_mireds > 0
    ]
    min_m = min(min_vals) if min_vals else DEFAULT_MIN_MIREDS
    ct_min = (
        max(MIN_KELVIN, color_util.color_temperature_mired_to_kelvin(max_m))
        if max_m > DEFAULT_MAX_MIREDS
        else 2000
    )
    ct_max = (
        min(MAX_KELVIN, color_util.color_temperature_mired_to_kelvin(min_m))
        if min_m < DEFAULT_MIN_MIREDS
        else 6500
    )
    return (ct_min, ct_max)


@callback
def _zone_payload(
    hass: HomeAssistant,
    manager: ScenicZhaManager,
    info: _ResolvedZone,
    *,
    inner_zones: list[ZoneConfig],
    entities: er.EntityRegistry,
    devices: dr.DeviceRegistry,
    areas: ar.AreaRegistry,
    floors: fr.FloorRegistry,
) -> dict[str, Any]:
    """Build one zone entry for `scenic_zha/config`."""
    zone = info.zone
    umbrella = bool(inner_zones)
    light_entity_id = info.light_entity_id
    lamps = info.lamps
    entry = entities.async_get(light_entity_id)
    area_id = _resolved_zone_area_id(info, entities, devices)
    area = areas.async_get_area(area_id) if area_id is not None else None

    lamp_entries = sorted(
        (
            {
                "entity_id": lamp.entity_id,
                "name": display_name(hass, lamp.entity_id, include_device=True),
                "kind": lamp.kind.value,
                "signify": lamp.signify,
                "hue_effects": lamp.hue_effects,
            }
            for lamp in lamps
        ),
        key=lambda item: (str(item["name"]).casefold(), str(item["entity_id"])),
    )

    scenes_payload = [
        _scene_payload(manager, zone, scene, entities)
        for scene in manager.zone_ordered_scenes(zone)
    ]

    plug_ids = dict.fromkeys(
        plug for plug_zone in (zone, *inner_zones) for plug in safe_zone_plugs(manager, plug_zone)
    )

    ct_min_kelvin, ct_max_kelvin = zone_ct_bounds(lamps)
    return {
        "zone_id": zone.zone_id,
        "is_group": zone.group_id is not None,
        "umbrella": umbrella,
        "name": display_name(hass, light_entity_id, include_device=True),
        "icon": _zone_icon(hass, zone, light_entity_id, entry, umbrella=umbrella),
        "light_entity_id": light_entity_id,
        "select_entity_id": entities.async_get_entity_id("select", DOMAIN, zone.unique_id),
        "dynamic_switch_entity_id": entities.async_get_entity_id(
            "switch", DOMAIN, f"{zone.unique_id}_dynamic"
        ),
        "area_id": area_id,
        "area_name": area.name if area is not None else None,
        "area_icon": area.icon if area is not None else None,
        "floor_level": _floor_level(info, areas, floors),
        "has_color": any(lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR) for lamp in lamps)
        if lamps
        else True,
        "has_signify": any(lamp.signify for lamp in lamps),
        "ct_min_kelvin": ct_min_kelvin,
        "ct_max_kelvin": ct_max_kelvin,
        "lamps": lamp_entries,
        "plugs": [
            {"entity_id": plug, "name": display_name(hass, plug, include_device=True)}
            for plug in plug_ids
        ],
        "scenes": scenes_payload,
    }


@callback
def _resolved_zone_area_id(
    info: _ResolvedZone, entities: er.EntityRegistry, devices: dr.DeviceRegistry
) -> str | None:
    """Return the resolved zone's area id, falling back to a single shared member-lamp area."""
    if (area_id := entity_area_id(info.light_entity_id, entities, devices)) is not None:
        return area_id
    distinct = {area_id for area_id in info.lamp_areas.values() if area_id is not None}
    return next(iter(distinct)) if len(distinct) == 1 else None


@callback
def _room_targets(
    manager: ScenicZhaManager,
    resolved: Sequence[_ResolvedZone],
    umbrellas: dict[str, list[ZoneConfig]],
    entities: er.EntityRegistry,
    devices: dr.DeviceRegistry,
) -> list[RoomTarget]:
    """Build `RoomTarget` descriptors for room-scoped automation matching."""
    scenic_scenes = [
        entry
        for entry in entities.entities.values()
        if entry.domain == "scene" and entry.platform == DOMAIN
    ]
    targets: list[RoomTarget] = []
    for info in resolved:
        zone = info.zone
        prefix = f"{zone.unique_id}_"
        own_entities = [info.light_entity_id]
        if (
            select_id := entities.async_get_entity_id("select", DOMAIN, zone.unique_id)
        ) is not None:
            own_entities.append(select_id)
        if (
            switch_id := entities.async_get_entity_id("switch", DOMAIN, f"{zone.unique_id}_dynamic")
        ) is not None:
            own_entities.append(switch_id)
        own_entities.extend(
            entry.entity_id for entry in scenic_scenes if entry.unique_id.startswith(prefix)
        )
        inner = umbrellas.get(zone.zone_id, [])
        targets.append(
            RoomTarget(
                zone_id=zone.zone_id,
                is_group=zone.group_id is not None,
                umbrella=bool(inner),
                area_id=_resolved_zone_area_id(info, entities, devices),
                entity_ids=tuple(dict.fromkeys(own_entities)),
                lamp_entity_ids=tuple(lamp.entity_id for lamp in info.lamps),
                plug_entity_ids=tuple(safe_zone_plugs(manager, zone)),
                inner_zone_ids=tuple(z.zone_id for z in inner),
            )
        )
    return targets


@callback
def _room_automation_context(
    manager: ScenicZhaManager,
) -> tuple[er.EntityRegistry, list[_ResolvedZone], dict[str, list[ZoneConfig]], list[RoomTarget]]:
    """Resolve registries, zones, umbrellas, and room targets for automation matching."""
    entities = er.async_get(manager.hass)
    devices = dr.async_get(manager.hass)
    resolved = _resolve_zones(manager, entities, devices)
    umbrellas = _umbrella_zones(resolved)
    targets = _room_targets(manager, resolved, umbrellas, entities, devices)
    return entities, resolved, umbrellas, targets


@callback
def current_room_automation_ids(manager: ScenicZhaManager) -> list[str]:
    """Return all currently matched room automations in default usefulness order."""
    _entities, _resolved, _umbrellas, targets = _room_automation_context(manager)
    switch_ids = switch_automation_ids(collect_switches(manager.hass, manager))
    return [
        item.entity_id
        for item in collect_room_automations(
            manager.hass,
            label_id=manager.automations_label,
            targets=targets,
            excluded_entity_ids=switch_ids,
            manager=manager,
        )
    ]


@callback
def _room_automations_payload(
    manager: ScenicZhaManager,
    entities: er.EntityRegistry,
    targets: Sequence[RoomTarget],
    *,
    switch_ids: AbstractSet[str],
    is_admin: bool,
) -> list[dict[str, Any]]:
    """Serialize labelled room-scoped automations and scripts for subscribe."""
    items = collect_room_automations(
        manager.hass,
        label_id=manager.automations_label,
        targets=targets,
        excluded_entity_ids=switch_ids,
        manager=manager,
    )
    automations: list[dict[str, Any]] = []
    for item in items:
        entry: dict[str, Any] = {
            "entity_id": item.entity_id,
            "zone_ids": list(item.zone_ids),
            "helpers": list(item.helpers),
        }
        if item.summary is not None:
            entry["summary"] = item.summary
        if is_admin:
            entry["config_id"] = _automation_config_id(manager.hass, entities, item.entity_id)
        automations.append(entry)
    return automations


def _serialize_switch_sync(
    manager: ScenicZhaManager,
    entities: er.EntityRegistry,
    item: SwitchSync,
    *,
    is_admin: bool,
) -> dict[str, Any]:
    """Serialize one bound switch sync entry for `scenic_zha/subscribe`."""
    entry: dict[str, Any] = {
        "entity_id": item.entity_id,
        "name": item.name,
        "lights": [display_name(manager.hass, eid, include_device=True) for eid in item.lights],
        "delay": item.delay,
    }
    if is_admin and (config_id := _automation_config_id(manager.hass, entities, item.entity_id)):
        entry["config_id"] = config_id
    return entry


def _serialize_switch_entry(
    manager: ScenicZhaManager,
    entities: er.EntityRegistry,
    switch: Switch,
    umbrellas: Mapping[str, list[ZoneConfig]],
    *,
    is_admin: bool,
) -> dict[str, Any]:
    """Serialize one switch accessory entry for `scenic_zha/subscribe`."""
    entry: dict[str, Any] = {
        "entity_id": switch.entity_id,
        "name": switch.name,
        "kind": switch.kind,
        "zone_ids": [
            *switch.zone_ids,
            *(
                umbrella_id
                for umbrella_id, inner in umbrellas.items()
                if umbrella_id not in switch.zone_ids
                and any(zone.zone_id in switch.zone_ids for zone in inner)
            ),
        ],
        "scenes": [
            _switch_scene_entry(
                manager,
                scene,
                switch.button_off[i] if i < len(switch.button_off) else (),
            )
            for i, scene in enumerate(switch.scenes)
        ],
    }
    if switch.lights:
        entry["lights"] = [
            display_name(manager.hass, eid, include_device=True) for eid in switch.lights
        ]
    if switch.sync:
        entry["sync"] = [
            _serialize_switch_sync(manager, entities, item, is_admin=is_admin)
            for item in switch.sync
        ]
    if is_admin:
        entry["config_id"] = _automation_config_id(manager.hass, entities, switch.entity_id)
    return entry


@callback
def subscribe_payload(manager: ScenicZhaManager, *, is_admin: bool) -> dict[str, Any]:
    """Assemble the live event payload for `scenic_zha/subscribe`."""
    entities, resolved, umbrellas, targets = _room_automation_context(manager)
    # the rooms build_config shows, so the card sees the same room ids
    zone_scenes = {
        info.zone.zone_id: [
            _scene_payload(manager, info.zone, scene, entities)
            for scene in manager.zone_ordered_scenes(info.zone)
        ]
        for info in resolved
    }

    layouts: dict[str, dict[str, list[str]]] = {}
    for zone_id, layout in manager.dashboard_state.layouts.items():
        if (scenes := zone_scenes.get(zone_id)) is None:
            continue
        valid_keys = {scene["key"] for scene in scenes}
        if (cleaned := sanitize_scene_layout(layout, valid_keys)) is not None:
            layouts[zone_id] = cleaned

    stored_order = [
        zone_id for zone_id in manager.dashboard_state.room_order if zone_id in zone_scenes
    ]
    room_order = list(
        dict.fromkeys(
            (
                *stored_order,
                *_default_room_order(
                    manager.hass,
                    resolved,
                    umbrellas.keys(),
                    ar.async_get(manager.hass),
                    fr.async_get(manager.hass),
                ),
            )
        )
    )
    collected_switches = collect_switches(manager.hass, manager)
    switches = [
        _serialize_switch_entry(manager, entities, switch, umbrellas, is_admin=is_admin)
        for switch in collected_switches
    ]

    room_automations = _room_automations_payload(
        manager,
        entities,
        targets,
        switch_ids=switch_automation_ids(collected_switches),
        is_admin=is_admin,
    )
    labelled_plugs = collect_labelled_plugs(
        manager.hass,
        label_id=manager.automations_label,
        targets=targets,
    )

    return {
        "config_revision": manager.config_revision,
        "layouts": layouts,
        "room_order": room_order,
        "zone_scenes": zone_scenes,
        "lamp_scenes": _lamp_scenes_payload(manager),
        "lamp_effects": _lamp_effects_payload(manager),
        "unresponsive_lamps": manager.unresponsive_lamp_entity_ids(),
        "room_automations": room_automations,
        "switches": switches,
        "labelled_plugs": labelled_plugs,
        "automation_order": list(manager.dashboard_state.automation_order),
        "zone_accessory_orders": {
            zone_id: list(order)
            for zone_id, order in manager.dashboard_state.zone_accessory_orders.items()
            if zone_id in zone_scenes
        },
    }


def _switch_scene_entry(
    manager: ScenicZhaManager,
    scene: tuple[str, str] | None,
    off_ids: tuple[str, ...],
) -> dict[str, Any] | None:
    """Build one button entry for a switch in `scenic_zha/subscribe`."""
    off_label = format_entity_list_label(manager.hass, off_ids) if off_ids else None
    if scene is not None:
        entry: dict[str, Any] = {
            "zone_id": scene[0],
            "key": scene[1],
            "name": manager.scene_label(manager.zones.get(scene[0]), scene[1]) or scene[1],
        }
        if off_label is not None:
            entry["off"] = off_label
        return entry
    if off_label is not None:
        return {
            "zone_id": None,
            "key": None,
            "kind": "off",
            "name": f"Off · {off_label}",
        }
    return None


def _lamp_scenes_payload(manager: ScenicZhaManager) -> dict[str, dict[str, Any]]:
    """Return the Own Scenes keyed by light entity id, skipping lamps that don't resolve."""
    payload: dict[str, dict[str, Any]] = {}
    for ieee, own in manager.lamp_scenes.items():
        if (zone := manager.zones.get(own.zone_id)) is None:
            continue
        for lamp in safe_zone_lamps(manager, zone):
            if lamp.ieee == ieee:
                payload[lamp.entity_id] = {
                    "zone_id": own.zone_id,
                    "key": own.key,
                    "paused": own.paused,
                    "can_pause": manager.lamp_controller.lamp_can_pause(lamp, own),
                }
    return payload


def _lamp_effects_payload(manager: ScenicZhaManager) -> dict[str, str]:
    """Return active Hue effect bases keyed by light entity id."""
    if not (lamp_effects := manager.lamp_effects):
        return {}
    payload: dict[str, str] = {}
    for zone in manager.zones.values():
        for lamp in safe_zone_lamps(manager, zone):
            if (base := lamp_effects.get(lamp.ieee)) is not None:
                payload[lamp.entity_id] = base
    return payload


def _automation_config_id(
    hass: HomeAssistant, entities: er.EntityRegistry, entity_id: str
) -> str | None:
    """Return the UI editor config id for an automation or script, or None."""
    state = hass.states.get(entity_id)
    if state is not None and state.attributes.get(ATTR_RESTORED) is True:
        return None
    entry = entities.async_get(entity_id)
    if entry is not None and entry.unique_id:
        return entry.unique_id
    if (
        entity_id.partition(".")[0] == "automation"
        and state is not None
        and isinstance(auto_id := state.attributes.get("id"), str)
        and auto_id
    ):
        return auto_id
    return None


def _zone_icon(
    hass: HomeAssistant,
    zone: ZoneConfig,
    light_entity_id: str,
    entry: er.RegistryEntry | None,
    *,
    umbrella: bool,
) -> str:
    """Return the MDI icon for a zone."""
    if umbrella:
        return "mdi:home"
    if entry is not None and entry.icon:
        return entry.icon
    if (state := hass.states.get(light_entity_id)) is not None:
        state_icon = state.attributes.get("icon")
        if isinstance(state_icon, str) and state_icon:
            return state_icon
    if entry is not None and entry.original_icon:
        return entry.original_icon
    return "mdi:lightbulb-group" if zone.group_id is not None else "mdi:lightbulb"


def _scene_icon(kind: SceneKind, key: str, base: str | None = None) -> str:
    """Return the MDI icon for a scene by kind and key."""
    if kind is SceneKind.SMART:
        return _SMART_ICONS.get(key, _KIND_DEFAULT_ICONS[kind])
    if kind is SceneKind.STANDARD:
        return _STANDARD_ICONS.get(key, _KIND_DEFAULT_ICONS[kind])
    if kind is SceneKind.EFFECT:
        return _EFFECT_ICONS.get(base or key, _KIND_DEFAULT_ICONS[kind])
    return _KIND_DEFAULT_ICONS[kind]


def clamp_brightness(value: float) -> int:
    """Clamp a brightness percentage to `1..100`."""
    return max(MIN_BRIGHTNESS_PCT, min(MAX_BRIGHTNESS_PCT, round(value)))


def _srgb_to_linear(channel: int) -> float:
    """Convert an sRGB byte channel (`0..255`) to linear light (`0..1`)."""
    norm = max(0.0, min(1.0, channel / MAX_RGB))
    if norm <= _SRGB_LIN_THRESHOLD:
        return norm / _SRGB_SLOPE
    return float(((norm + _SRGB_OFFSET) / _SRGB_SCALE) ** _SRGB_GAMMA)


def _linear_to_srgb_byte(linear: float) -> int:
    """Encode a non-negative linear channel (`0..1`) to an sRGB byte (`0..255`)."""
    encoded = (
        _SRGB_SLOPE * linear
        if linear <= _SRGB_GAMMA_THRESHOLD
        else _SRGB_SCALE * (linear ** (1.0 / _SRGB_GAMMA)) - _SRGB_OFFSET
    )
    return max(0, min(MAX_RGB, round(encoded * MAX_RGB)))


def xy_to_rgb(xy: tuple[float, float]) -> list[int]:
    """Convert CIE xy coordinates to an `[r, g, b]` list in `0..255` (sRGB D65)."""
    vy = max(xy[1], _XY_MIN_Y)
    x_val = xy[0] / vy
    y_val = 1.0
    z_val = (1.0 - xy[0] - xy[1]) / vy
    r_lin = max(
        0.0, _XYZ_TO_SRGB_R[0] * x_val + _XYZ_TO_SRGB_R[1] * y_val + _XYZ_TO_SRGB_R[2] * z_val
    )
    g_lin = max(
        0.0, _XYZ_TO_SRGB_G[0] * x_val + _XYZ_TO_SRGB_G[1] * y_val + _XYZ_TO_SRGB_G[2] * z_val
    )
    b_lin = max(
        0.0, _XYZ_TO_SRGB_B[0] * x_val + _XYZ_TO_SRGB_B[1] * y_val + _XYZ_TO_SRGB_B[2] * z_val
    )
    peak = max(r_lin, g_lin, b_lin)
    if peak <= 0.0:
        return [0, 0, 0]
    return [
        _linear_to_srgb_byte(r_lin / peak),
        _linear_to_srgb_byte(g_lin / peak),
        _linear_to_srgb_byte(b_lin / peak),
    ]


def mireds_to_rgb(mireds: int) -> list[int]:
    """Convert a mired colour temperature to an `[r, g, b]` list via the Planckian locus."""
    effective = mireds if mireds > 0 else _DEFAULT_WARM_MIREDS
    return xy_to_rgb(planckian_xy(effective))


def _default_swatch() -> tuple[list[list[int]], list[int]]:
    """Return a fallback warm-white swatch when a scene has no colour data."""
    return [mireds_to_rgb(_DEFAULT_WARM_MIREDS)], [MAX_BRIGHTNESS_PCT]


def _saved_scene_swatch(zone: ZoneConfig, key: str) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for a captured scene."""
    captured = next((scene for scene in zone.captured_scenes if scene.key == key), None)
    if captured is None:
        return _default_swatch()
    rgb_colors: list[list[int]] = []
    brightness: list[int] = []
    seen: set[tuple[int, int, int, int]] = set()
    excluded = zone.excluded_lamps_for(key)
    for ieee, state in captured.lamps.items():
        if ieee in excluded or not state.on:
            continue
        if state.xy is not None:
            rgb = xy_to_rgb(state.xy)
        elif state.mireds is not None:
            rgb = mireds_to_rgb(state.mireds)
        else:
            rgb = mireds_to_rgb(_DEFAULT_WARM_MIREDS)
        pct = (
            MAX_BRIGHTNESS_PCT
            if state.level is None
            else clamp_brightness(state.level * MAX_BRIGHTNESS_PCT / MAX_LEVEL)
        )
        dedupe_key = (rgb[0], rgb[1], rgb[2], pct)
        if dedupe_key not in seen:
            seen.add(dedupe_key)
            rgb_colors.append(rgb)
            brightness.append(pct)
    if not rgb_colors:
        return [mireds_to_rgb(_DEFAULT_WARM_MIREDS)], [MIN_BRIGHTNESS_PCT]
    return rgb_colors, brightness


def _non_smart_swatch(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    kind: SceneKind,
    key: str,
) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for any non-smart scene."""
    if kind is SceneKind.STANDARD and (raw_std := STANDARD_SCENES.get(key)) is not None:
        standard, _ = manager.zone_standard_scene(zone, raw_std)
        rgb = xy_to_rgb(standard.xy) if standard.xy is not None else mireds_to_rgb(standard.mireds)
        return [rgb], [clamp_brightness(standard.brightness)]
    if kind is SceneKind.PALETTE and (raw_palette := manager.palettes.get(key)) is not None:
        palette = manager.zone_palette(zone, raw_palette)
        if palette.colors:
            return (
                [xy_to_rgb(color.xy) for color in palette.colors],
                [clamp_brightness(color.brightness) for color in palette.colors],
            )
        if palette.color_temperature is not None:
            return (
                [mireds_to_rgb(palette.color_temperature.mirek)],
                [clamp_brightness(palette.color_temperature.brightness)],
            )
    if kind is SceneKind.EFFECT and (raw_effect := manager.effects.get(key)) is not None:
        effect = manager.zone_effect(zone, raw_effect)
        rgb = (
            xy_to_rgb(effect.xy)
            if effect.xy is not None
            else mireds_to_rgb(effect.mireds or _DEFAULT_WARM_MIREDS)
        )
        return [rgb], [clamp_brightness(effect.brightness)]
    if kind is SceneKind.SAVED and zone is not None:
        return _saved_scene_swatch(zone, key)
    return _default_swatch()


def _smart_slot_swatch(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    slot_key: str | None,
) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for a smart scene's active slot."""
    if slot_key is None:
        return _default_swatch()
    slot_kind = manager.resolve_scene_kind(zone, slot_key)
    if slot_kind not in ALLOWED_SMART_SLOT_KINDS:
        return _default_swatch()
    return _non_smart_swatch(manager, zone, slot_kind, slot_key)


def _serialize_smart_slot(slot: SmartSceneSlot) -> dict[str, Any]:
    """Serialize a smart scene slot for dashboard payloads, always including solar offsets."""
    data: dict[str, Any] = {
        "kind": str(slot.kind),
        "scene_key": slot.scene_key,
    }
    if slot.kind is TimeSlotKind.TIME:
        data["hour"] = slot.hour
        data["minute"] = slot.minute
    else:
        data["offset_minutes"] = slot.offset_minutes
    return data


def _add_palette_metadata(payload: dict[str, Any], palette: Palette) -> None:
    """Attach palette source, speed, xy stops, optional CT, and categories to a payload."""
    payload["source"] = palette.source.value
    payload["speed"] = palette.speed
    if palette.colors:
        payload["xy_colors"] = [[color.x, color.y] for color in palette.colors]
    if (
        palette.color_temperature is not None
        and (
            ct := serialize_color_temperature(
                palette.color_temperature.mirek, palette.color_temperature.brightness
            )
        )
        is not None
    ):
        payload["color_temperature"] = ct
    if palette.source is PaletteSource.BUILTIN and palette.categories:
        payload["categories"] = list(palette.categories)


def _add_effect_metadata(payload: dict[str, Any], effect: EffectScene) -> None:
    """Attach effect icon, speed range, preset and colour metadata to a scene payload."""
    base_effect = HUE_EFFECTS[effect.base]
    payload["icon"] = _scene_icon(SceneKind.EFFECT, effect.key, effect.base)
    payload["source"] = effect.source.value
    payload["base"] = effect.base
    payload["speed"] = base_effect.default_speed if effect.speed is None else effect.speed
    payload["default_speed"] = base_effect.default_speed
    payload["min_speed"] = base_effect.min_speed
    payload["max_speed"] = base_effect.max_speed
    if effect.source is PaletteSource.BUILTIN:
        payload["preset"] = effect.preset
        payload["chip_name"] = effect.name
    if effect.xy is not None:
        payload["xy_colors"] = [[effect.xy[0], effect.xy[1]]]
    if (
        effect.mireds is not None
        and (ct := serialize_color_temperature(effect.mireds, effect.brightness)) is not None
    ):
        payload["color_temperature"] = ct


def _smart_scene_entry(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    payload: dict[str, Any],
    key: str,
) -> None:
    """Populate smart-scene fields on a `_scene_entry` payload."""
    slot_key, slot_label = manager.smart_scene_current_slot(zone, key)
    rgb_colors, brightness = _smart_slot_swatch(manager, zone, slot_key)
    is_custom = key in manager.custom_smart_scenes
    payload["rgb_colors"] = rgb_colors
    payload["brightness"] = brightness
    payload["slot_key"] = slot_key
    payload["slot_label"] = slot_label
    payload["source"] = "custom" if is_custom else "builtin"
    if (schedule := manager.resolve_smart_schedule(key, zone)) is not None:
        payload["transition"] = schedule.transition
        payload["slots"] = [_serialize_smart_slot(slot) for slot in schedule.slots]
        if not is_custom and schedule.categories:
            payload["categories"] = list(schedule.categories)


def _attach_override_flags(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    key: str,
    payload: dict[str, Any],
) -> None:
    """Attach customization flags and canonical `default_name` for overridden built-ins."""
    if zone is not None and manager.zone_has_scene_override(zone, key):
        payload["customized"] = True
    if manager.has_global_scene_override(key):
        payload["global_customized"] = True
    if (
        zone is not None
        and manager.zone_custom_name(zone, key) is not None
        and (default_label := manager.scene_label(None, key)) is not None
    ):
        payload["default_name"] = default_label


def _attach_excluded_lights(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    key: str,
    payload: dict[str, Any],
) -> None:
    """Attach room-scoped `excluded_lights` entity IDs to `payload` when exclusions exist."""
    if zone is None or not (excluded := zone.excluded_lamps_for(key)):
        return
    excluded_lights = [
        lamp.entity_id for lamp in safe_zone_lamps(manager, zone) if lamp.ieee in excluded
    ]
    if excluded_lights:
        payload["excluded_lights"] = excluded_lights


def _scene_image_url(
    manager: ScenicZhaManager,
    kind: SceneKind,
    key: str,
    payload: dict[str, Any],
) -> str | None:
    """Resolve a scene's custom image URL, falling back to `effect.base` for effects."""
    images = manager.dashboard_state.scene_images
    if (url := images.get(key.replace(":", "_").lower())) is not None:
        return url
    if kind is SceneKind.EFFECT and isinstance(base := payload.get("base"), str):
        return images.get(base.lower())
    return None


def _scene_entry(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    kind: SceneKind,
    key: str,
    name: str,
) -> dict[str, Any]:
    """Build scene metadata shared by `scenic_zha/config`, `subscribe` and `library`."""
    payload: dict[str, Any] = {
        "key": key,
        "kind": kind.value,
        "name": name,
        "icon": _scene_icon(kind, key),
    }
    if kind is SceneKind.SMART:
        _smart_scene_entry(manager, zone, payload, key)
    else:
        rgb_colors, brightness = _non_smart_swatch(manager, zone, kind, key)
        payload["rgb_colors"] = rgb_colors
        payload["brightness"] = brightness
        if kind is SceneKind.STANDARD and (raw_std := STANDARD_SCENES.get(key)) is not None:
            standard, _ = manager.zone_standard_scene(zone, raw_std)
            payload["source"] = "builtin"
            if standard.xy is not None:
                payload["xy_colors"] = [[standard.xy[0], standard.xy[1]]]
            if (
                ct := serialize_color_temperature(standard.mireds, standard.brightness)
            ) is not None:
                payload["color_temperature"] = ct
            if raw_std.categories:
                payload["categories"] = list(raw_std.categories)
        elif kind is SceneKind.EFFECT and (raw_effect := manager.effects.get(key)) is not None:
            _add_effect_metadata(payload, manager.zone_effect(zone, raw_effect))
        elif kind is SceneKind.PALETTE and (raw_palette := manager.palettes.get(key)) is not None:
            _add_palette_metadata(payload, manager.zone_palette(zone, raw_palette))
    _attach_override_flags(manager, zone, key, payload)
    _attach_excluded_lights(manager, zone, key, payload)
    if (image_url := _scene_image_url(manager, kind, key, payload)) is not None:
        payload["image"] = image_url
    return payload


@callback
def build_library(manager: ScenicZhaManager, zone: ZoneConfig | None) -> dict[str, Any]:
    """Assemble the `scenic_zha/library` response payload."""
    ct_only = False
    if zone is not None:
        lamps = safe_zone_lamps(manager, zone)
        ct_only = bool(lamps) and not any(
            lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR) for lamp in lamps
        )
    effect_categories = []
    for key, name, effects in EFFECT_CATEGORIES:
        filtered = (
            [effect for effect in effects if effect in CT_SUPPORTED_EFFECTS]
            if ct_only
            else list(effects)
        )
        if filtered:
            effect_categories.append({"key": key, "name": name, "effects": filtered})
    scenes = [
        _scene_entry(manager, None, kind, key, label)
        for kind, key, label in manager.available_scene_options()
        if not (
            ct_only
            and kind is SceneKind.EFFECT
            and (effect := manager.effects.get(key)) is not None
            and effect.base not in CT_SUPPORTED_EFFECTS
        )
    ]
    return {
        "palette_categories": list(PALETTE_CATEGORIES),
        "effect_categories": effect_categories,
        "scenes": scenes,
    }


def _scene_payload(
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene: OfferedScene,
    entities: er.EntityRegistry,
) -> dict[str, Any]:
    """Build one scene entry for `scenic_zha/config` and `subscribe`."""
    payload = _scene_entry(manager, zone, scene.kind, scene.key, scene.label)
    payload["scene_entity_id"] = entities.async_get_entity_id(
        "scene", DOMAIN, f"{zone.unique_id}_{scene.key}"
    )
    return payload
