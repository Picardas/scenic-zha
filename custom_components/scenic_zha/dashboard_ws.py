"""Shared websocket error codes, probatio schemas, auth/target helpers, and decorators."""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Iterable, Sequence
import functools
import math
from typing import TYPE_CHECKING, Any, Final

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
import probatio

from .const import (
    DOMAIN,
    MIN_PALETTE_COLORS,
)
from .dashboard_payloads import (
    MAX_BRIGHTNESS_PCT,
    MAX_KELVIN,
    MAX_RGB,
    MIN_BRIGHTNESS_PCT,
    MIN_KELVIN,
    kelvin_to_mired,
)
from .dashboard_store import MAX_SCENE_IDS
from .models import (
    MAX_NAME_LENGTH,
    MAX_SMART_SCENE_SLOTS,
    MAX_SOLAR_OFFSET_MINUTES,
    MIN_SMART_SCENE_SLOTS,
    CapturedScene,
    EffectScene,
    Palette,
    SmartSceneSchedule,
    TimeSlotKind,
    ZoneConfig,
)
from .protocol import MAX_PALETTE_COLORS
from .routines import scene_users

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

ERR_NOT_LOADED = "not_loaded"
ERR_UNKNOWN_SCENE = "unknown_scene"
ERR_TOO_MANY = "too_many"
ERR_NAME_TAKEN = "name_taken"
ERR_INVALID = "invalid"
ERR_SCENE_IN_USE = "scene_in_use"

_MAX_ZONE_ID_LENGTH = 255
_MAX_SCENE_ID_LENGTH = 128
_RGB_LEN = 3
_XY_LEN = 2
_MAX_HOUR = 23
_MAX_MINUTE = 59
_XY_DECIMALS: Final = 4
_SRGB_LIN_THRESHOLD: Final = 0.04045
_SRGB_SLOPE: Final = 12.92
_SRGB_OFFSET: Final = 0.055
_SRGB_SCALE: Final = 1.055
_SRGB_GAMMA: Final = 2.4
_SRGB_TO_XYZ_X: Final = (0.4124564, 0.3575761, 0.1804375)
_SRGB_TO_XYZ_Y: Final = (0.2126729, 0.7151522, 0.0721750)
_SRGB_TO_XYZ_Z: Final = (0.0193339, 0.1191920, 0.9503041)


ZONE_ID_SCHEMA = probatio.All(str, probatio.Length(1, _MAX_ZONE_ID_LENGTH))
SCENE_ID_SCHEMA = probatio.All(str, probatio.Length(1, _MAX_SCENE_ID_LENGTH))
NAME_SCHEMA = probatio.All(str, probatio.Length(1, MAX_NAME_LENGTH))

SCENE_IDS = probatio.All(
    list,
    probatio.Length(max=MAX_SCENE_IDS),
    [SCENE_ID_SCHEMA],
)
SCENE_LAYOUT = {
    probatio.Required("order"): SCENE_IDS,
}


def strict_json_int(value: object) -> int:
    """Validate an integer while rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise probatio.Invalid("Expected an integer")
    return value


def validate_xy(value: object) -> tuple[float, float]:
    """Validate CIE xy as a 2-item list of finite numbers in `[0.0, 1.0]`, rejecting booleans."""
    if (
        not isinstance(value, list)
        or len(value) != _XY_LEN
        or any(
            isinstance(coord, bool)
            or not isinstance(coord, int | float)
            or not math.isfinite(coord)
            or not 0.0 <= coord <= 1.0
            for coord in value
        )
    ):
        raise probatio.Invalid("xy must be two finite numbers between 0.0 and 1.0")
    return (float(value[0]), float(value[1]))


def validate_speed(value: object) -> float:
    """Validate a finite speed float in `[0.0, 1.0]`, rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise probatio.Invalid("speed must be a finite number between 0.0 and 1.0")
    speed = float(value)
    if not math.isfinite(speed) or not 0.0 <= speed <= 1.0:
        raise probatio.Invalid("speed must be a finite number between 0.0 and 1.0")
    return speed


BRIGHTNESS_SCHEMA = probatio.All(
    strict_json_int, probatio.Range(MIN_BRIGHTNESS_PCT, MAX_BRIGHTNESS_PCT)
)
KELVIN_SCHEMA = probatio.All(strict_json_int, probatio.Range(MIN_KELVIN, MAX_KELVIN))
RGB_SCHEMA = probatio.All(
    list,
    probatio.Length(_RGB_LEN, _RGB_LEN),
    [probatio.All(strict_json_int, probatio.Range(0, MAX_RGB))],
)
EFFECT_COLOR_FIELDS: dict[str | probatio.Marker, Any] = {
    probatio.Optional("xy"): validate_xy,
    probatio.Optional("rgb"): RGB_SCHEMA,
    probatio.Optional("kelvin"): KELVIN_SCHEMA,
}
COLOR_STOP_SCHEMA = {
    probatio.Required("rgb"): RGB_SCHEMA,
    probatio.Required("brightness"): BRIGHTNESS_SCHEMA,
    probatio.Optional("xy"): validate_xy,
}
PALETTE_COLORS_SCHEMA = probatio.All(
    list,
    probatio.Length(min=MIN_PALETTE_COLORS, max=MAX_PALETTE_COLORS),
    [COLOR_STOP_SCHEMA],
)
COLOR_TEMPERATURE_SCHEMA = probatio.Any(
    None,
    {
        probatio.Required("kelvin"): KELVIN_SCHEMA,
        probatio.Required("brightness"): BRIGHTNESS_SCHEMA,
    },
)
SMART_SLOT_SCHEMA = {
    probatio.Required("kind"): probatio.In([kind.value for kind in TimeSlotKind]),
    probatio.Required("scene_key"): SCENE_ID_SCHEMA,
    probatio.Optional("hour"): probatio.All(strict_json_int, probatio.Range(0, _MAX_HOUR)),
    probatio.Optional("minute"): probatio.All(strict_json_int, probatio.Range(0, _MAX_MINUTE)),
    probatio.Optional("offset_minutes"): probatio.All(
        strict_json_int, probatio.Range(-MAX_SOLAR_OFFSET_MINUTES, MAX_SOLAR_OFFSET_MINUTES)
    ),
}
SMART_SLOTS_SCHEMA = probatio.All(
    list,
    probatio.Length(min=MIN_SMART_SCENE_SLOTS, max=MAX_SMART_SCENE_SLOTS),
    [SMART_SLOT_SCHEMA],
)

type _Handler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], ScenicZhaManager],
    None,
]
type _AsyncHandler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], ScenicZhaManager],
    Coroutine[Any, Any, None],
]


@callback
def get_loaded_manager(hass: HomeAssistant) -> ScenicZhaManager | None:
    """Return the running manager for the loaded config entry, or None."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data is not None:
            manager: ScenicZhaManager = entry.runtime_data
            return manager
    return None


def with_manager(handler: _Handler) -> websocket_api.WebSocketCommandHandler:
    """Wrap a websocket handler so it receives the loaded manager or replies `not_loaded`."""

    @callback
    @functools.wraps(handler)
    def command(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        if (manager := get_loaded_manager(hass)) is None:
            connection.send_error(msg["id"], ERR_NOT_LOADED, "Scenic-ZHA is not loaded")
        else:
            handler(hass, connection, msg, manager)

    return command


def with_async_manager(
    handler: _AsyncHandler,
) -> Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any]],
    Coroutine[Any, Any, None],
]:
    """Wrap an async websocket handler so it receives the loaded manager or replies `not_loaded`."""

    @functools.wraps(handler)
    async def command(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        if (manager := get_loaded_manager(hass)) is None:
            connection.send_error(msg["id"], ERR_NOT_LOADED, "Scenic-ZHA is not loaded")
        else:
            await handler(hass, connection, msg, manager)

    return command


async def async_send_or_ha_error(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    action: Coroutine[Any, Any, None],
    *,
    not_found_msg: str = "Scene not found",
    result: dict[str, Any] | None = None,
) -> None:
    """Await `action`, mapping `KeyError` and `HomeAssistantError` to websocket errors."""
    try:
        await action
    except KeyError:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, not_found_msg)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
    else:
        connection.send_result(msg["id"], result)


def _srgb_to_linear(channel: int) -> float:
    """Convert an sRGB byte channel (`0..255`) to linear light (`0..1`)."""
    norm = max(0.0, min(1.0, channel / MAX_RGB))
    if norm <= _SRGB_LIN_THRESHOLD:
        return norm / _SRGB_SLOPE
    return float(((norm + _SRGB_OFFSET) / _SRGB_SCALE) ** _SRGB_GAMMA)


def rgb_to_xy(rgb: Sequence[int]) -> tuple[float, float]:
    """Convert `[r, g, b]` to rounded CIE xy (sRGB D65)."""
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


def build_effect_color(
    msg: dict[str, Any], existing: EffectScene | None = None
) -> tuple[tuple[float, float] | None, int | None] | None:
    """Resolve exactly one of `xy`, `rgb` or `kelvin` into `(xy, mireds)`, or None if invalid."""
    sources = [key for key in ("xy", "rgb", "kelvin") if key in msg]
    if len(sources) != 1:
        return None
    source = sources[0]
    if source == "xy":
        return (msg["xy"], None)
    if source == "rgb":
        return (rgb_to_xy(msg["rgb"]), None)
    return (
        None,
        kelvin_to_mired(msg["kelvin"], existing.mireds if existing is not None else None),
    )


@callback
def refuse_save(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    existing: Palette | EffectScene | SmartSceneSchedule | CapturedScene | None,
    *,
    key: str | None,
    zones: Iterable[ZoneConfig] | None = None,
) -> bool:
    """
    Reply with an error and return True when a scene can't be saved under `msg['name']`.

    That is when the name is empty or taken in `zones` (all zones by default), or when `existing`
    is renamed while in use.
    """
    name = msg["name"].strip()
    if not name:
        connection.send_error(msg["id"], ERR_INVALID, "Give it a name.")
        return True
    if manager.is_name_taken(name, key, manager.zones.values() if zones is None else zones):
        connection.send_error(msg["id"], ERR_NAME_TAKEN, "A scene with that name already exists")
        return True
    return bool(
        existing is not None
        and existing.name != name
        and key is not None
        and refuse_in_use(connection, msg, manager, key, for_rename=True)
    )


@callback
def refuse_in_use(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    key: str,
    zone_id: str | None = None,
    *,
    check_routines: bool = False,
    custom_name_only: bool = False,
    for_rename: bool = False,
) -> bool:
    """Reply that a switch or routine uses scene `key` and return True, or return False."""
    if not (
        users := scene_users(
            manager.hass,
            manager,
            key,
            zone_id=zone_id,
            check_routines=check_routines,
            custom_name_only=custom_name_only,
            for_rename=for_rename,
        )
    ):
        return False
    label = manager.scene_label(manager.zones.get(msg["zone_id"]), key)
    connection.send_error(msg["id"], ERR_SCENE_IN_USE, f"{users[0]} uses {label}")
    return True


@callback
def zone_or_error(
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    msg: dict[str, Any],
) -> ZoneConfig | None:
    """Look up `msg['zone_id']`, replying with an error when it is unknown."""
    if (zone := manager.zones.get(msg["zone_id"])) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Room not found")
        return None
    return zone
