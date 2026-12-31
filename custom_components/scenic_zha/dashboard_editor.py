"""Dashboard websocket commands for scene editing, custom CRUD, and live preview."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import replace
import math
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import color as color_util
from homeassistant.util.ulid import ulid_now
import probatio

from .builtin import BUILTIN_EFFECT_SCENES, HUE_EFFECTS, SMART_SCENES, STANDARD_SCENES
from .const import (
    DEFAULT_SPEED,
    DOMAIN,
    MAX_CUSTOM_EFFECTS,
    MAX_CUSTOM_PALETTES,
    MAX_CUSTOM_SMART_SCENES,
)
from .dashboard_payloads import clamp_brightness, kelvin_to_mired, rgb_to_xy, xy_to_rgb
from .dashboard_ws import (
    BRIGHTNESS_SCHEMA,
    COLOR_TEMPERATURE_SCHEMA,
    EFFECT_COLOR_FIELDS,
    ERR_INVALID,
    ERR_NAME_TAKEN,
    ERR_SCENE_IN_USE,
    ERR_TOO_MANY,
    NAME_SCHEMA,
    PALETTE_COLORS_SCHEMA,
    SCENE_ID_SCHEMA,
    SMART_SLOTS_SCHEMA,
    ZONE_ID_SCHEMA,
    async_send_or_ha_error,
    build_effect_color,
    refuse_in_use,
    refuse_save,
    strict_json_int,
    validate_speed,
    with_async_manager,
    with_manager,
    zone_or_error,
)
from .library import builtin_settings_map
from .models import (
    DEFAULT_SMART_TRANSITION,
    EFFECT_KEYS,
    MAX_SMART_SCENE_SLOTS,
    MAX_SMART_TRANSITION,
    MIN_SMART_SCENE_SLOTS,
    ColorTemperature,
    EffectScene,
    EffectSettings,
    Palette,
    PaletteColor,
    PaletteSettings,
    PaletteSource,
    SmartSceneSchedule,
    SmartSceneSettings,
    SmartSceneSlot,
    StandardScene,
    StandardSceneSettings,
    TimeSlotKind,
    ZoneConfig,
    smart_schedule_error,
)
from .protocol import nearest_planckian_mireds
from .smart_scenes import ALLOWED_SMART_SLOT_KINDS

if TYPE_CHECKING:
    from .library import BuiltinSceneSettings, SceneAttr
    from .manager import ScenicZhaManager


def _xy_matches(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Return whether two CIE xy pairs match within rounding tolerance."""
    return math.isclose(a[0], b[0], abs_tol=1e-4) and math.isclose(a[1], b[1], abs_tol=1e-4)


def _speed_override(speed: float | None, default_speed: float) -> float | None:
    """Collapse `speed` to None when it matches `default_speed` within rounding tolerance."""
    if speed is None or math.isclose(speed, default_speed, abs_tol=1e-4):
        return None
    return speed


def _mireds_override(kelvin: int, default_mireds: int, resolved_mireds: int) -> int | None:
    """Convert `kelvin` to a mired override, preserving resolved and collapsing defaults."""
    if (
        default_mireds > 0
        and color_util.color_temperature_mired_to_kelvin(default_mireds) == kelvin
    ):
        return None
    mireds = kelvin_to_mired(kelvin, resolved_mireds)
    return None if mireds == default_mireds else mireds


def _resolve_zone_scene_name(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
) -> tuple[bool, str | None]:
    """Validate optional `name` for a built-in scene override; return `(ok, name_override)`."""
    if "name" not in msg:
        return True, manager.zone_custom_name(zone, scene_key)
    name: str = msg["name"].strip()
    if not name:
        connection.send_error(msg["id"], ERR_INVALID, "Give it a name.")
        return False, None
    default_label = manager.scene_label(None, scene_key)
    current_label = manager.scene_label(zone, scene_key)
    name_override = None if name == default_label else name
    if (
        scene_key in zone.offered_keys
        and name != current_label
        and refuse_in_use(
            connection, msg, manager, scene_key, zone.zone_id, check_routines=True, for_rename=True
        )
    ):
        return False, None
    if (
        name_override is not None
        and name != current_label
        and manager.is_name_taken(name, scene_key, (zone,))
    ):
        connection.send_error(msg["id"], ERR_NAME_TAKEN, "A scene with that name already exists")
        return False, None
    return True, name_override


def _build_zone_palette_colors(
    raw_stops: list[dict[str, Any]],
    default: Palette,
    resolved: Palette,
) -> tuple[PaletteColor, ...] | None:
    """Build palette stop overrides, preserving exact built-in stops and collapsing unchanged."""
    built: list[PaletteColor] = []
    for index, stop in enumerate(raw_stops):
        bri = stop["brightness"]
        if index < len(default.colors):
            def_color = default.colors[index]
            color_same = (
                _xy_matches(stop["xy"], def_color.xy)
                if "xy" in stop
                else stop["rgb"] == xy_to_rgb(def_color.xy)
            )
            if color_same and bri == clamp_brightness(def_color.brightness):
                built.append(def_color)
                continue
        built.extend(_build_palette_colors([stop], resolved))
    if len(built) == len(default.colors) and all(
        _xy_matches(color.xy, def_color.xy)
        and clamp_brightness(color.brightness) == clamp_brightness(def_color.brightness)
        for color, def_color in zip(built, default.colors, strict=True)
    ):
        return None
    return tuple(built)


def _build_zone_palette_ct(
    msg: dict[str, Any],
    default: Palette,
    resolved: Palette,
    existing: PaletteSettings | None,
) -> tuple[bool, ColorTemperature | None]:
    """Build `(has_ct, color_temperature)` override for a built-in palette."""
    if "color_temperature" not in msg:
        if existing is not None:
            return existing.has_ct, existing.color_temperature
        return False, None
    raw_ct = msg["color_temperature"]
    if raw_ct is None:
        return (default.color_temperature is not None), None
    kelvin: int = raw_ct["kelvin"]
    brightness: int = raw_ct["brightness"]
    if (
        default.color_temperature is not None
        and default.color_temperature.mirek > 0
        and color_util.color_temperature_mired_to_kelvin(default.color_temperature.mirek) == kelvin
        and brightness == clamp_brightness(default.color_temperature.brightness)
    ):
        return False, None
    return True, _build_color_temperature(raw_ct, resolved)


def _build_zone_palette_settings(
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    msg: dict[str, Any],
    name_override: str | None,
    *,
    is_global: bool = False,
) -> PaletteSettings | None:
    """Build `PaletteSettings` from a `save_zone_scene` payload."""
    raw = manager.palettes[scene_key]
    base = raw if is_global else manager.zone_palette(None, raw)
    resolved = manager.zone_palette(None if is_global else zone, raw)
    existing = (
        manager.global_overrides.palettes.get(scene_key)
        if is_global
        else zone.palette_settings.get(scene_key)
    )
    colors = (
        _build_zone_palette_colors(msg["colors"], base, resolved)
        if "colors" in msg
        else (existing.colors if existing is not None else None)
    )
    if "speed" in msg:
        speed = _speed_override(msg["speed"], base.speed)
    else:
        speed = existing.speed if existing is not None else None
    has_ct, ct = _build_zone_palette_ct(msg, base, resolved, existing)
    return PaletteSettings(
        colors=colors,
        speed=speed,
        color_temperature=ct,
        has_ct=has_ct,
        name=name_override,
    )


def _standard_ct_override(
    kelvin: int, default: StandardScene, resolved: StandardScene
) -> tuple[int | None, tuple[float, float] | None, bool]:
    """Resolve `(mireds, xy, clear_xy)` overrides for a Kelvin white-temperature choice."""
    return (
        _mireds_override(kelvin, default.mireds, resolved.mireds),
        None,
        default.xy is not None,
    )


def _standard_xy_override(
    data: dict[str, Any], default: StandardScene, resolved: StandardScene
) -> tuple[int | None, tuple[float, float] | None, bool]:
    """Resolve `(mireds, xy, clear_xy)` overrides for an `xy` or `rgb` colour choice."""
    xy = _resolve_standard_xy(data, resolved)
    xy_override = None if (default.xy is not None and _xy_matches(xy, default.xy)) else xy
    planckian = nearest_planckian_mireds(xy)
    return (None if planckian == default.mireds else planckian), xy_override, False


def _standard_stop_color_overrides(
    stop: dict[str, Any],
    raw_ct: dict[str, Any] | None,
    default: StandardScene,
    resolved: StandardScene,
) -> tuple[int | None, tuple[float, float] | None, bool]:
    """Resolve `(mireds, xy, clear_xy)` overrides from a 1-stop `colors` + optional CT payload."""
    if raw_ct is not None and "xy" in stop:
        xy: tuple[float, float] = stop["xy"]
        xy_override = None if (default.xy is not None and _xy_matches(xy, default.xy)) else xy
        return (
            _mireds_override(raw_ct["kelvin"], default.mireds, resolved.mireds),
            xy_override,
            False,
        )
    if raw_ct is not None:
        return _standard_ct_override(raw_ct["kelvin"], default, resolved)
    return _standard_xy_override(stop, default, resolved)


def _resolve_standard_xy(data: dict[str, Any], resolved: StandardScene) -> tuple[float, float]:
    """Resolve `xy` or `rgb` from `data`, preserving `resolved.xy` when RGB matches."""
    if "xy" in data:
        xy: tuple[float, float] = data["xy"]
        return xy
    return rgb_to_xy(data["rgb"], resolved.xy)


def _build_zone_standard_settings(
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    msg: dict[str, Any],
    name_override: str | None,
    *,
    is_global: bool = False,
) -> tuple[StandardSceneSettings | None, str | None]:
    """Build `StandardSceneSettings` from a `save_zone_scene` payload."""
    raw = STANDARD_SCENES[scene_key]
    base = raw if is_global else manager.zone_standard_scene(None, raw)[0]
    resolved, _ = manager.zone_standard_scene(None if is_global else zone, raw)
    existing = (
        manager.global_overrides.standard_scenes.get(scene_key)
        if is_global
        else zone.standard_settings.get(scene_key)
    )
    if "colors" not in msg:
        if any(k in msg for k in ("brightness", "kelvin", "rgb", "xy", "color_temperature")):
            return None, "Standard scenes take a single colour."
        if existing is not None:
            return replace(existing, name=name_override), None
        return StandardSceneSettings(name=name_override), None
    stops: list[dict[str, Any]] = msg["colors"]
    if len(stops) != 1:
        return None, "Standard scenes take a single colour."
    stop = stops[0]
    raw_bri: int = stop["brightness"]
    bri = None if raw_bri == clamp_brightness(base.brightness) else float(raw_bri)
    mireds, xy, clear_xy = _standard_stop_color_overrides(
        stop, msg.get("color_temperature"), base, resolved
    )
    return (
        StandardSceneSettings(
            brightness=bri, mireds=mireds, xy=xy, clear_xy=clear_xy, name=name_override
        ),
        None,
    )


def _effect_color_overrides(
    msg: dict[str, Any],
    default: EffectScene,
    resolved: EffectScene,
    existing: EffectSettings | None,
) -> tuple[tuple[tuple[float, float] | None, int | None] | None, str | None]:
    """Resolve `(xy, mireds)` overrides for a built-in effect scene."""
    if not any(key in msg for key in ("xy", "rgb", "kelvin")):
        if existing is not None:
            return (existing.xy, existing.mireds), None
        return (None, None), None
    if (color := build_effect_color(msg, resolved)) is None:
        return None, "Pick one colour or white temperature."
    cand_xy, cand_mireds = color
    if cand_xy is not None:
        xy = None if (default.xy is not None and _xy_matches(cand_xy, default.xy)) else cand_xy
        return (xy, None), None
    if (
        cand_mireds is not None
        and default.mireds is not None
        and default.mireds > 0
        and color_util.color_temperature_mired_to_kelvin(default.mireds)
        == color_util.color_temperature_mired_to_kelvin(cand_mireds)
    ):
        return (None, None), None
    return (None, cand_mireds), None


def _build_zone_effect_settings(
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    msg: dict[str, Any],
    name_override: str | None,
    *,
    is_global: bool = False,
) -> tuple[EffectSettings | None, str | None]:
    """Build `EffectSettings` from a `save_zone_scene` payload."""
    raw = BUILTIN_EFFECT_SCENES[scene_key]
    base = raw if is_global else manager.zone_effect(None, raw)
    resolved = manager.zone_effect(None if is_global else zone, raw)
    base_effect = HUE_EFFECTS[raw.base]
    base_speed = base_effect.default_speed if base.speed is None else base.speed
    existing = (
        manager.global_overrides.effects.get(scene_key)
        if is_global
        else zone.effect_settings.get(scene_key)
    )
    speed = (
        _speed_override(msg["speed"], base_speed)
        if "speed" in msg
        else (existing.speed if existing is not None else None)
    )
    brightness = (
        (
            None
            if msg["brightness"] == clamp_brightness(base.brightness)
            else float(msg["brightness"])
        )
        if "brightness" in msg
        else (existing.brightness if existing is not None else None)
    )
    color_overrides, err = _effect_color_overrides(msg, base, resolved, existing)
    if err is not None or color_overrides is None:
        return None, err
    xy, mireds = color_overrides
    return (
        EffectSettings(
            speed=speed,
            brightness=brightness,
            xy=xy,
            mireds=mireds,
            name=name_override,
        ),
        None,
    )


def _build_zone_smart_settings(
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    msg: dict[str, Any],
    name_override: str | None,
    *,
    is_global: bool = False,
) -> tuple[SmartSceneSettings | None, str | None]:
    """Build `SmartSceneSettings` from a `save_zone_scene` payload."""
    raw = SMART_SCENES[scene_key]
    base = raw if is_global else (manager.resolve_smart_schedule(scene_key, None) or raw)
    existing = (
        manager.global_overrides.smart_scenes.get(scene_key)
        if is_global
        else zone.smart_scene_settings.get(scene_key)
    )
    if "transition" in msg:
        transition: int = msg["transition"]
    else:
        transition = (
            existing.transition
            if existing is not None and existing.transition is not None
            else base.transition
        )
    if "slots" in msg:
        parsed = _parse_ws_smart_slots(manager, msg["slots"], transition)
        if isinstance(parsed, str):
            return None, parsed
        slots = parsed
    else:
        slots = (
            existing.slots if existing is not None and existing.slots is not None else base.slots
        )
        if (err := _validate_smart_slots_rules(slots, transition)) is not None:
            return None, err
    stored_slots = None if slots == base.slots else slots
    keep_transition = transition != base.transition or (
        (stored_slots is not None or not is_global)
        and smart_schedule_error(slots, DEFAULT_SMART_TRANSITION) is not None
    )
    return (
        SmartSceneSettings(
            slots=stored_slots,
            transition=transition if keep_transition else None,
            name=name_override,
        ),
        None,
    )


def _build_zone_scene_settings(
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    msg: dict[str, Any],
    name_override: str | None,
    *,
    attr: SceneAttr,
    is_global: bool = False,
) -> tuple[BuiltinSceneSettings | None, str | None]:
    """Dispatch per-kind settings builder; return `(settings, error_msg)`."""
    settings: BuiltinSceneSettings | None
    if attr == "smart_scenes":
        settings, err = _build_zone_smart_settings(
            manager, zone, scene_key, msg, name_override, is_global=is_global
        )
    elif attr == "standard_scenes":
        settings, err = _build_zone_standard_settings(
            manager, zone, scene_key, msg, name_override, is_global=is_global
        )
    elif attr == "effects":
        settings, err = _build_zone_effect_settings(
            manager, zone, scene_key, msg, name_override, is_global=is_global
        )
    else:
        settings = _build_zone_palette_settings(
            manager, zone, scene_key, msg, name_override, is_global=is_global
        )
        err = None
    if err is not None or settings is None:
        return None, err or "Invalid settings"
    return settings, None


def _resolve_global_scene_name(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    scene_key: str,
) -> bool:
    """Reject custom display names when saving a global built-in scene override."""
    if "name" not in msg:
        return True
    name: str = msg["name"].strip()
    if not name or name != manager.scene_label(None, scene_key):
        connection.send_error(
            msg["id"],
            ERR_INVALID,
            "Built-in scenes cannot be renamed for all rooms.",
        )
        return False
    return True


async def _async_reset_builtin_target(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    *,
    is_global: bool,
) -> None:
    """Reset a global or per-room built-in scene override from `save_zone_scene`."""
    if (
        not is_global
        and manager.zone_custom_name(zone, scene_key) is not None
        and refuse_in_use(
            connection, msg, manager, scene_key, zone.zone_id, check_routines=True, for_rename=True
        )
    ):
        return
    action = (
        manager.editor.async_reset_builtin_scene(
            scene_key,
            zone_id=zone.zone_id,
            apply=msg["apply"],
            context=connection.context(msg),
        )
        if is_global
        else manager.editor.async_reset_zone_scene(
            zone.zone_id,
            scene_key,
            apply=msg["apply"],
            context=connection.context(msg),
        )
    )
    await async_send_or_ha_error(connection, msg, action, result={"scene_key": scene_key})


EXCLUDED_LIGHTS_SCHEMA: Final = probatio.All([str], probatio.Length(max=64))


def _resolve_excluded_ieees(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    zone: ZoneConfig,
) -> tuple[bool, list[str] | None]:
    """Validate optional `excluded_lights` entity ids and return `(ok, excluded_ieees)`."""
    if "excluded_lights" not in msg:
        return True, None
    raw: list[str] = msg["excluded_lights"]
    by_entity = {lamp.entity_id: lamp.ieee for lamp in manager.tracked_lamps(zone, [])}
    ieees: list[str] = []
    for entity_id in raw:
        if (ieee := by_entity.get(entity_id)) is None:
            connection.send_error(msg["id"], ERR_INVALID, "Unknown light for this room.")
            return False, None
        if ieee not in ieees:
            ieees.append(ieee)
    if by_entity and len(ieees) >= len(by_entity):
        connection.send_error(msg["id"], ERR_INVALID, "Keep at least one light in the scene.")
        return False, None
    return True, ieees


async def _async_persist_builtin_save(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    *,
    attr: SceneAttr,
    is_global: bool,
) -> None:
    """Validate name/settings and persist a global or per-room built-in scene save."""
    if is_global:
        if "excluded_lights" in msg:
            connection.send_error(
                msg["id"], ERR_INVALID, "Light selection only applies to a single room."
            )
            return
        if not _resolve_global_scene_name(connection, msg, manager, scene_key):
            return
        name_override: str | None = None
        excluded_ieees: list[str] | None = None
    else:
        name_ok, name_override = _resolve_zone_scene_name(connection, msg, manager, zone, scene_key)
        if not name_ok:
            return
        excluded_ok, excluded_ieees = _resolve_excluded_ieees(connection, msg, manager, zone)
        if not excluded_ok:
            return
    settings, err_msg = _build_zone_scene_settings(
        manager, zone, scene_key, msg, name_override, attr=attr, is_global=is_global
    )
    if err_msg is not None or settings is None:
        connection.send_error(msg["id"], ERR_INVALID, err_msg or "Invalid settings")
        return
    action = (
        manager.editor.async_save_builtin_scene(
            scene_key,
            settings,
            zone_id=zone.zone_id,
            apply=msg["apply"],
            context=connection.context(msg),
        )
        if is_global
        else manager.editor.async_save_zone_scene(
            zone.zone_id,
            scene_key,
            settings,
            apply=msg["apply"],
            excluded_ieees=excluded_ieees,
            context=connection.context(msg),
        )
    )
    await async_send_or_ha_error(connection, msg, action, result={"scene_key": scene_key})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_zone_scene",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): SCENE_ID_SCHEMA,
        probatio.Optional("scope", default="zone"): probatio.In(["zone", "global"]),
        probatio.Optional("reset", default=False): bool,
        probatio.Optional("name"): NAME_SCHEMA,
        probatio.Optional("colors"): PALETTE_COLORS_SCHEMA,
        probatio.Optional("color_temperature"): COLOR_TEMPERATURE_SCHEMA,
        probatio.Optional("speed"): probatio.Any(None, validate_speed),
        probatio.Optional("brightness"): BRIGHTNESS_SCHEMA,
        **EFFECT_COLOR_FIELDS,
        probatio.Optional("slots"): SMART_SLOTS_SCHEMA,
        probatio.Optional("transition"): probatio.All(
            strict_json_int, probatio.Range(0, MAX_SMART_TRANSITION)
        ),
        probatio.Optional("excluded_lights"): EXCLUDED_LIGHTS_SCHEMA,
        probatio.Optional("apply", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_save_zone_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Save or reset per-zone or global overrides for a built-in scene."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return
    scene_key: str = msg["scene_key"]
    if (target := builtin_settings_map(zone, scene_key, manager.palettes)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return
    is_global: bool = msg["scope"] == "global"
    if msg["reset"]:
        await _async_reset_builtin_target(
            connection, msg, manager, zone, scene_key, is_global=is_global
        )
        return
    await _async_persist_builtin_save(
        connection, msg, manager, zone, scene_key, attr=target[0], is_global=is_global
    )


def _custom_effect(manager: ScenicZhaManager, effect_key: str) -> EffectScene | None:
    """Return a custom effect by key, or None if missing or built-in."""
    existing = manager.effects.get(effect_key)
    return existing if existing is not None and existing.source is PaletteSource.CUSTOM else None


def _custom_palette(manager: ScenicZhaManager, palette_id: str) -> Palette | None:
    """Return a custom palette by id, or None if missing or built-in."""
    existing = manager.palettes.get(palette_id)
    return existing if existing is not None and existing.source is PaletteSource.CUSTOM else None


def _resolve_custom_save_target[T](
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    msg: dict[str, Any],
    *,
    key_field: str,
    lookup: Callable[[ZoneConfig, str], T | None],
    not_found_msg: str = "Scene not found",
    limit: tuple[int, int] | None = None,
) -> tuple[ZoneConfig, T | None] | None:
    """Validate target zone, optional existing custom item, and optional capacity."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return None
    item_key: str | None = msg.get(key_field)
    existing: T | None = None
    if item_key is not None and (existing := lookup(zone, item_key)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, not_found_msg)
        return None
    if item_key is None and limit is not None and limit[0] >= limit[1]:
        connection.send_error(msg["id"], ERR_TOO_MANY, "Scene limit reached. Delete one first.")
        return None
    return zone, existing


def _resolve_custom_delete_target[T](
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    msg: dict[str, Any],
    *,
    key_field: str,
    lookup: Callable[[ZoneConfig, str], T | None],
    not_found_msg: str = "Scene not found",
    check_smart_schedules: bool = False,
) -> tuple[ZoneConfig, str] | None:
    """Validate target zone, existing custom item, optional smart-schedule lock, and usage."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return None
    item_key: str = msg[key_field]
    if lookup(zone, item_key) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, not_found_msg)
        return None
    if check_smart_schedules and manager.is_scene_in_smart_schedules(item_key):
        connection.send_error(msg["id"], ERR_SCENE_IN_USE, "This scene is used in a 24hr scene")
        return None
    if refuse_in_use(connection, msg, manager, item_key):
        return None
    return zone, item_key


def _validate_save_custom_effect(
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    msg: dict[str, Any],
) -> tuple[ZoneConfig, EffectScene, bool] | None:
    """Validate `save_custom_effect` input and permissions, replying on error."""
    custom_count = sum(1 for e in manager.effects.values() if e.source is PaletteSource.CUSTOM)
    if (
        target := _resolve_custom_save_target(
            connection,
            manager,
            msg,
            key_field="effect_key",
            lookup=lambda _zone, key: _custom_effect(manager, key),
            not_found_msg="Effect not found",
            limit=(custom_count, MAX_CUSTOM_EFFECTS),
        )
    ) is None:
        return None
    zone, existing = target
    effect_key: str | None = msg.get("effect_key")
    name = msg["name"].strip()
    if refuse_save(connection, msg, manager, existing, key=effect_key):
        return None
    if (color := build_effect_color(msg, existing)) is None:
        connection.send_error(msg["id"], ERR_INVALID, "Pick one colour or white temperature.")
        return None
    xy, mireds = color
    base = msg["base"]
    default_brightness = (
        existing.brightness
        if existing is not None and existing.base == base
        else HUE_EFFECTS[base].default_brightness
    )
    new_effect = EffectScene(
        key=existing.key if existing is not None else f"effect:{ulid_now()}",
        base=base,
        xy=xy,
        mireds=mireds,
        brightness=float(msg.get("brightness", default_brightness)),
        speed=float(msg["speed"]),
        name=name,
        preset=1,
        source=PaletteSource.CUSTOM,
    )
    return zone, new_effect, effect_key is None


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_custom_effect",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Optional("effect_key"): SCENE_ID_SCHEMA,
        probatio.Required("base"): probatio.In(EFFECT_KEYS),
        probatio.Required("name"): NAME_SCHEMA,
        probatio.Optional("brightness"): BRIGHTNESS_SCHEMA,
        probatio.Required("speed"): validate_speed,
        **EFFECT_COLOR_FIELDS,
        probatio.Optional("excluded_lights"): EXCLUDED_LIGHTS_SCHEMA,
        probatio.Optional("add_to_zone", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_save_custom_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Create or edit a custom Hue effect."""
    if (validated := _validate_save_custom_effect(connection, manager, msg)) is None:
        return
    zone, new_effect, is_new = validated
    excluded_ok, excluded_ieees = _resolve_excluded_ieees(connection, msg, manager, zone)
    if not excluded_ok:
        return
    await async_send_or_ha_error(
        connection,
        msg,
        manager.editor.async_save_custom_effect(
            zone.zone_id,
            new_effect,
            add_to_zone=(is_new or msg["add_to_zone"]),
            excluded_ieees=excluded_ieees,
            context=connection.context(msg),
        ),
        result={"effect_key": new_effect.key},
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_custom_effect",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("effect_key"): SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@with_manager
def websocket_delete_custom_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Delete a custom Hue effect from the library and all zones."""
    if (
        target := _resolve_custom_delete_target(
            connection,
            manager,
            msg,
            key_field="effect_key",
            lookup=lambda _zone, key: _custom_effect(manager, key),
            not_found_msg="Effect not found",
        )
    ) is None:
        return
    _zone, effect_key = target
    manager.editor.async_delete_custom_effect(effect_key, context=connection.context(msg))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_palette",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Optional("palette_id"): SCENE_ID_SCHEMA,
        probatio.Required("name"): NAME_SCHEMA,
        probatio.Required("colors"): PALETTE_COLORS_SCHEMA,
        probatio.Optional("speed"): validate_speed,
        probatio.Optional("color_temperature"): COLOR_TEMPERATURE_SCHEMA,
        probatio.Optional("excluded_lights"): EXCLUDED_LIGHTS_SCHEMA,
        probatio.Optional("add_to_zone", default=False): bool,
    }
)
@websocket_api.require_admin
@with_manager
def websocket_save_palette(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Create or edit a custom dynamic palette."""
    custom_count = sum(1 for p in manager.palettes.values() if p.source is PaletteSource.CUSTOM)
    if (
        target := _resolve_custom_save_target(
            connection,
            manager,
            msg,
            key_field="palette_id",
            lookup=lambda _zone, key: _custom_palette(manager, key),
            limit=(custom_count, MAX_CUSTOM_PALETTES),
        )
    ) is None:
        return
    zone, existing = target
    palette_id: str | None = msg.get("palette_id")
    name = msg["name"].strip()
    if refuse_save(connection, msg, manager, existing, key=palette_id):
        return
    excluded_ok, excluded_ieees = _resolve_excluded_ieees(connection, msg, manager, zone)
    if not excluded_ok:
        return
    if "color_temperature" in msg:
        color_temperature = _build_color_temperature(msg["color_temperature"], existing)
    else:
        color_temperature = existing.color_temperature if existing is not None else None
    new_palette = Palette(
        palette_id=existing.palette_id if existing is not None else f"custom:{ulid_now()}",
        name=name,
        source=PaletteSource.CUSTOM,
        colors=_build_palette_colors(msg["colors"], existing),
        speed=msg.get("speed", existing.speed if existing is not None else DEFAULT_SPEED),
        color_temperature=color_temperature,
    )
    manager.editor.async_save_custom_palette(
        zone.zone_id,
        new_palette,
        add_to_zone=(palette_id is None or msg["add_to_zone"]),
        excluded_ieees=excluded_ieees,
    )
    connection.send_result(msg["id"], {"palette_id": new_palette.palette_id})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_palette",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("palette_id"): SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@with_manager
def websocket_delete_palette(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Delete a custom dynamic palette from the library and all zones."""
    if (
        target := _resolve_custom_delete_target(
            connection,
            manager,
            msg,
            key_field="palette_id",
            lookup=lambda _zone, key: _custom_palette(manager, key),
            check_smart_schedules=True,
        )
    ) is None:
        return
    _zone, palette_id = target
    manager.editor.async_delete_custom_palette(palette_id, context=connection.context(msg))
    connection.send_result(msg["id"])


_SMART_SCHEDULE_ERRORS: dict[str, str] = {
    "slot_count": f"Use {MIN_SMART_SCENE_SLOTS} to {MAX_SMART_SCENE_SLOTS} slots.",
    "invalid_slot": "One of the slots isn't valid.",
    "no_fixed_slot": "Add at least one slot at a set time.",
    "duplicate_slot_time": "Two slots start at the same time.",
    "slots_not_ascending": "Put timed slots in time order.",
    "slot_gap_too_small": "Fade must be shorter than the gap between timed slots.",
}


def _validate_smart_slots_rules(slots: tuple[SmartSceneSlot, ...], transition: int) -> str | None:
    """Validate structural and transition rules for smart scene slots, returning error text."""
    if (code := smart_schedule_error(slots, transition)) is None:
        return None
    return _SMART_SCHEDULE_ERRORS.get(code, code)


def _parse_ws_smart_slots(
    manager: ScenicZhaManager,
    raw_slots: list[dict[str, Any]],
    transition: int,
) -> tuple[SmartSceneSlot, ...] | str:
    """Validate and convert websocket smart scene slots, returning slots or an error message."""
    parsed: list[SmartSceneSlot] = []
    for raw in raw_slots:
        kind = TimeSlotKind(raw["kind"])
        slot_scene_key: str = raw["scene_key"]
        if manager.resolve_scene_kind(None, slot_scene_key) not in ALLOWED_SMART_SLOT_KINDS:
            return "A 24hr scene can only use static or dynamic scenes."
        if kind is TimeSlotKind.TIME:
            if "hour" not in raw or "minute" not in raw:
                return "Every timed slot needs a time."
            parsed.append(
                SmartSceneSlot(
                    TimeSlotKind.TIME, slot_scene_key, hour=raw["hour"], minute=raw["minute"]
                )
            )
        else:
            parsed.append(
                SmartSceneSlot(kind, slot_scene_key, offset_minutes=raw.get("offset_minutes", 0))
            )
    slots = tuple(parsed)
    if (err := _validate_smart_slots_rules(slots, transition)) is not None:
        return err
    return slots


def _validate_save_smart_scene(
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    msg: dict[str, Any],
) -> tuple[ZoneConfig, SmartSceneSchedule] | None:
    """Validate `save_smart_scene` input, replying on error or returning `(zone, schedule)`."""
    if (
        target := _resolve_custom_save_target(
            connection,
            manager,
            msg,
            key_field="scene_key",
            lookup=lambda _zone, key: manager.custom_smart_scenes.get(key),
            limit=(len(manager.custom_smart_scenes), MAX_CUSTOM_SMART_SCENES),
        )
    ) is None:
        return None
    zone, existing = target
    scene_key: str | None = msg.get("scene_key")
    name = msg["name"].strip()
    if refuse_save(connection, msg, manager, existing, key=scene_key):
        return None
    transition: int = msg.get(
        "transition", existing.transition if existing is not None else DEFAULT_SMART_TRANSITION
    )
    slots = _parse_ws_smart_slots(manager, msg["slots"], transition)
    if isinstance(slots, str):
        connection.send_error(msg["id"], ERR_INVALID, slots)
        return None
    return (
        zone,
        SmartSceneSchedule(
            key=existing.key if existing is not None else f"smart:{ulid_now()}",
            slots=slots,
            transition=transition,
            name=name,
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_smart_scene",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Optional("scene_key"): SCENE_ID_SCHEMA,
        probatio.Required("name"): NAME_SCHEMA,
        probatio.Required("slots"): SMART_SLOTS_SCHEMA,
        probatio.Optional("transition"): probatio.All(
            strict_json_int, probatio.Range(0, MAX_SMART_TRANSITION)
        ),
        probatio.Optional("excluded_lights"): EXCLUDED_LIGHTS_SCHEMA,
        probatio.Optional("add_to_zone", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_save_smart_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Create or edit a custom shared 24-hour smart scene."""
    if (validated := _validate_save_smart_scene(connection, manager, msg)) is None:
        return
    zone, new_schedule = validated
    excluded_ok, excluded_ieees = _resolve_excluded_ieees(connection, msg, manager, zone)
    if not excluded_ok:
        return
    await manager.editor.async_save_custom_smart_scene(
        zone.zone_id,
        new_schedule,
        add_to_zone=("scene_key" not in msg or msg["add_to_zone"]),
        excluded_ieees=excluded_ieees,
    )
    connection.send_result(msg["id"], {"scene_key": new_schedule.key})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_smart_scene",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_delete_smart_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Delete a custom shared smart scene from the library and all zones."""
    if (
        target := _resolve_custom_delete_target(
            connection,
            manager,
            msg,
            key_field="scene_key",
            lookup=lambda _zone, key: manager.custom_smart_scenes.get(key),
        )
    ) is None:
        return
    _zone, scene_key = target
    await manager.editor.async_delete_custom_smart_scene(scene_key, context=connection.context(msg))
    connection.send_result(msg["id"])


class _PreviewCleanup:
    """Tracks preview calls tied to one websocket connection and zone."""

    def __init__(
        self,
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        manager: ScenicZhaManager,
        zone_id: str,
    ) -> None:
        """Initialize preview cleanup state for one connection/zone pair."""
        self._hass = hass
        self._connection = connection
        self._manager = manager
        self._zone_id = zone_id
        self.in_flight = 0
        self.succeeded = False
        self.disconnected = False

    @callback
    def __call__(self) -> None:
        """Restore the zone when the owning websocket disconnects."""
        self.disconnected = True
        if not self._hass.is_stopping and self._manager.previews.has_preview(
            self._zone_id, owner=self._connection
        ):
            self._hass.async_create_task(
                self._manager.previews.async_end_preview(
                    self._zone_id, restore=True, owner=self._connection
                ),
                f"{DOMAIN} end preview {self._zone_id}",
            )


def _register_preview_cleanup(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    zone_id: str,
) -> tuple[tuple[str, str, str], _PreviewCleanup]:
    """Ensure closing the websocket restores any active preview snapshot owned by `connection`."""
    sub_key = (DOMAIN, "preview", zone_id)
    existing = connection.subscriptions.get(sub_key)
    if isinstance(existing, _PreviewCleanup):
        return sub_key, existing
    cleanup = _PreviewCleanup(hass, connection, manager, zone_id)
    connection.subscriptions[sub_key] = cleanup
    return sub_key, cleanup


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/preview_palette",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("colors"): PALETTE_COLORS_SCHEMA,
        probatio.Optional("color_temperature"): COLOR_TEMPERATURE_SCHEMA,
        probatio.Optional("excluded_lights"): EXCLUDED_LIGHTS_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_preview_palette(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Preview palette colours live on a zone's lamps."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return
    excluded_ok, excluded_ieees = _resolve_excluded_ieees(connection, msg, manager, zone)
    if not excluded_ok:
        return
    preview = manager.previews.async_preview_palette(
        zone.zone_id,
        _build_palette_colors(msg["colors"]),
        color_temperature=_build_color_temperature(msg.get("color_temperature")),
        excluded_ieees=excluded_ieees or (),
        owner=connection,
        context=connection.context(msg),
    )
    await _async_run_preview(connection, msg, manager, preview)


async def _async_run_preview(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    preview: Coroutine[Any, Any, None],
) -> None:
    """Run a preview on `msg['zone_id']`, tied to the connection, and reply."""
    zone_id: str = msg["zone_id"]
    sub_key, cleanup = _register_preview_cleanup(manager.hass, connection, manager, zone_id)
    cleanup.in_flight += 1
    error: HomeAssistantError | None = None
    try:
        await preview
    except HomeAssistantError as err:
        error = err
        if not cleanup.succeeded and cleanup.in_flight == 1:
            # a failed first preview leaves the room as it was
            await manager.previews.async_end_preview(zone_id, restore=True, owner=connection)
    else:
        cleanup.succeeded = True
    finally:
        cleanup.in_flight -= 1
        if (
            not cleanup.succeeded
            and cleanup.in_flight == 0
            and connection.subscriptions.get(sub_key) is cleanup
        ):
            connection.subscriptions.pop(sub_key, None)
    if error is not None:
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(error))
        return
    if (
        cleanup.disconnected or connection.subscriptions.get(sub_key) is not cleanup
    ) and manager.previews.has_preview(zone_id, owner=connection):
        await manager.previews.async_end_preview(zone_id, restore=True, owner=connection)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/preview_effect",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("base"): probatio.In(EFFECT_KEYS),
        probatio.Optional("brightness"): BRIGHTNESS_SCHEMA,
        probatio.Required("speed"): validate_speed,
        **EFFECT_COLOR_FIELDS,
        probatio.Optional("excluded_lights"): EXCLUDED_LIGHTS_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_preview_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Preview a Hue effect live on a zone's lamps without saving it."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return
    excluded_ok, excluded_ieees = _resolve_excluded_ieees(connection, msg, manager, zone)
    if not excluded_ok:
        return
    if (color := build_effect_color(msg)) is None:
        connection.send_error(msg["id"], ERR_INVALID, "Pick one colour or white temperature.")
        return
    xy, mireds = color
    effect = EffectScene(
        key="_preview_effect",
        base=msg["base"],
        xy=xy,
        mireds=mireds,
        brightness=float(msg.get("brightness", HUE_EFFECTS[msg["base"]].default_brightness)),
        speed=float(msg["speed"]),
        name="Preview",
        source=PaletteSource.CUSTOM,
    )
    preview = manager.previews.async_preview_effect(
        zone.zone_id,
        effect,
        excluded_ieees=excluded_ieees or (),
        owner=connection,
        context=connection.context(msg),
    )
    await _async_run_preview(connection, msg, manager, preview)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/end_preview",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("restore"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_end_preview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """End palette or effect preview on a zone, restoring prior scene or lamp state."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    connection.subscriptions.pop((DOMAIN, "preview", zone_id), None)
    await manager.previews.async_end_preview(
        zone_id,
        restore=msg["restore"],
        owner=connection,
        context=connection.context(msg),
    )
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_captured_scene",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Optional("scene_key"): SCENE_ID_SCHEMA,
        probatio.Required("name"): NAME_SCHEMA,
        probatio.Optional("replace", default=False): bool,
        probatio.Optional("excluded_lights"): EXCLUDED_LIGHTS_SCHEMA,
    }
)
@websocket_api.require_admin
@with_manager
def websocket_save_captured_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Capture a new saved scene or rename/replace an existing one on a zone."""
    if (
        target := _resolve_custom_save_target(
            connection,
            manager,
            msg,
            key_field="scene_key",
            lookup=lambda z, key: next((s for s in z.captured_scenes if s.key == key), None),
        )
    ) is None:
        return
    zone, existing = target
    zone_id = zone.zone_id
    scene_key: str | None = msg.get("scene_key")
    name = msg["name"].strip()
    # a saved scene belongs to its room, so only that room's names count
    if refuse_save(connection, msg, manager, existing, key=scene_key, zones=[zone]):
        return
    excluded_ok, excluded_ieees = _resolve_excluded_ieees(connection, msg, manager, zone)
    if not excluded_ok:
        return
    should_replace: bool = msg["replace"]
    try:
        saved = manager.build_captured_scene(zone, existing, name, replace=should_replace)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, str(err))
        return
    if saved is None:
        connection.send_error(msg["id"], ERR_TOO_MANY, "Scene limit reached. Delete one first.")
        return
    manager.editor.async_save_captured_scene(
        zone_id,
        saved,
        is_new=(existing is None),
        replaced=should_replace,
        excluded_ieees=excluded_ieees,
    )
    connection.send_result(msg["id"], {"key": saved.key})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_captured_scene",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_delete_captured_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Delete a saved scene from a zone and best-effort remove it from the lamps."""
    if (
        target := _resolve_custom_delete_target(
            connection,
            manager,
            msg,
            key_field="scene_key",
            lookup=lambda z, key: next((c for c in z.captured_scenes if c.key == key), None),
        )
    ) is None:
        return
    zone, scene_key = target
    await async_send_or_ha_error(
        connection,
        msg,
        manager.editor.async_delete_captured_scene(
            zone.zone_id, scene_key, context=connection.context(msg)
        ),
    )


def _build_palette_colors(
    stops: list[dict[str, Any]], existing: Palette | None = None
) -> list[PaletteColor]:
    """Convert editor colour stops to `PaletteColor`, preserving exact xy on unchanged stops."""
    existing_xy: dict[tuple[int, int, int], tuple[float, float]] = {}
    if existing is not None:
        for prev in existing.colors:
            rgb_key = xy_to_rgb(prev.xy)
            existing_xy.setdefault((rgb_key[0], rgb_key[1], rgb_key[2]), prev.xy)
    colors: list[PaletteColor] = []
    for stop in stops:
        if "xy" in stop:
            x, y = stop["xy"]
        else:
            rgb = stop["rgb"]
            rgb_tuple = (rgb[0], rgb[1], rgb[2])
            x, y = rgb_to_xy(rgb_tuple, existing_xy.get(rgb_tuple))
        colors.append(PaletteColor(x=x, y=y, brightness=float(stop["brightness"])))
    return colors


def _build_color_temperature(
    raw: dict[str, Any] | None, existing: Palette | None = None
) -> ColorTemperature | None:
    """Convert optional `{kelvin, brightness}` payload into `ColorTemperature`."""
    if raw is None:
        return None
    preserve = (
        existing.color_temperature.mirek
        if existing is not None and existing.color_temperature is not None
        else None
    )
    return ColorTemperature(
        mirek=kelvin_to_mired(raw["kelvin"], preserve),
        brightness=float(raw["brightness"]),
    )


EDITOR_WS_COMMANDS: Final = (
    websocket_save_palette,
    websocket_delete_palette,
    websocket_save_smart_scene,
    websocket_delete_smart_scene,
    websocket_preview_palette,
    websocket_preview_effect,
    websocket_end_preview,
    websocket_save_captured_scene,
    websocket_delete_captured_scene,
    websocket_save_zone_scene,
    websocket_save_custom_effect,
    websocket_delete_custom_effect,
)
