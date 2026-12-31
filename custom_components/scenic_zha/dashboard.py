"""Dashboard backend: static frontend scripts and websocket API for Scenic-ZHA."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable, Coroutine, Iterable, Sequence, Set as AbstractSet
from dataclasses import dataclass
from datetime import datetime
import functools
import hashlib
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any
import weakref

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.const import ATTR_RESTORED
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util import color as color_util
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.ulid import ulid_now
import probatio

from .builtin import (
    BUILTIN_EFFECT_SCENES,
    CT_SUPPORTED_EFFECTS,
    EFFECT_CATEGORIES,
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    SMART_SCENES,
    STANDARD_SCENES,
)
from .const import (
    CONF_RECOLOUR_LIGHT_CARDS,
    CONF_REDIRECT_OVERVIEW_LIGHTS,
    DEFAULT_SPEED,
    DOMAIN,
    MAX_CUSTOM_EFFECTS,
    MAX_CUSTOM_PALETTES,
    MAX_CUSTOM_SMART_SCENES,
    MIN_PALETTE_COLORS,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
)
from .dashboard_store import (
    MAX_AUTOMATION_ORDER,
    MAX_LAYOUTS,
    is_accessory_entity_id,
    is_routine_entity_id,
    sanitize_scene_layout,
)
from .library import builtin_settings_map
from .models import (
    DEFAULT_SMART_TRANSITION,
    EFFECT_KEYS,
    MAX_NAME_LENGTH,
    MAX_SMART_SCENE_SLOTS,
    MAX_SMART_TRANSITION,
    MAX_SOLAR_OFFSET_MINUTES,
    MIN_SMART_SCENE_SLOTS,
    CapturedScene,
    ColorTemperature,
    EffectScene,
    EffectSettings,
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSettings,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSettings,
    SmartSceneSlot,
    StandardScene,
    StandardSceneSettings,
    TimeSlotKind,
    ZoneConfig,
    resolve_effect_speed,
    smart_schedule_error,
)
from .protocol import (
    DEFAULT_MAX_MIREDS,
    DEFAULT_MIN_MIREDS,
    MAX_PALETTE_COLORS,
    nearest_planckian_mireds,
)
from .routines import (
    RoomTarget,
    collect_labelled_plugs,
    collect_room_automations,
    collect_switches,
    display_name,
    format_entity_list_label,
    scene_users,
)
from .smart_scenes import ALLOWED_SMART_SLOT_KINDS
from .zigbee import entity_area_id

if TYPE_CHECKING:
    from .library import BuiltinSceneSettings, OfferedScene
    from .manager import ScenicZhaManager

ERR_NOT_LOADED = "not_loaded"
ERR_UNKNOWN_SCENE = "unknown_scene"
ERR_TOO_MANY = "too_many"
ERR_NAME_TAKEN = "name_taken"
ERR_INVALID = "invalid"
ERR_SCENE_IN_USE = "scene_in_use"

MAX_SCENE_IDS = 500

FRONTEND = Path(__file__).parent / "frontend"
SCRIPT = FRONTEND / "scenic-zha.js"
URL = f"/{DOMAIN}/scenic-zha.js"
LOADER = FRONTEND / "scenic-zha-loader.js"
LOADER_URL = f"/{DOMAIN}/scenic-zha-loader.js"
DATA_URL: HassKey[str] = HassKey(f"{DOMAIN}_dashboard_url")
DATA_SUBSCRIBE_CACHE: HassKey[_SubscribeCache] = HassKey(f"{DOMAIN}_subscribe_cache")
_DASHBOARD_STRATEGY = "custom:scenic-zha"

_HASH_LENGTH = 8
_MAX_RGB = 255
_MAX_LEVEL = 254
_MIN_BRIGHTNESS_PCT = 1
_MAX_BRIGHTNESS_PCT = 100
_MIN_KELVIN = 1000
_MAX_KELVIN = 20000
_DEFAULT_WARM_MIREDS = 370
_MIN_UMBRELLA_LAMPS = 2
_MAX_ZONE_ID_LENGTH = 255
_MAX_SCENE_ID_LENGTH = 128
_RGB_LEN = 3
_XY_LEN = 2
_XY_DECIMALS = 4
_MAX_HOUR = 23
_MAX_MINUTE = 59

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

_ZONE_ID_SCHEMA = probatio.All(str, probatio.Length(1, _MAX_ZONE_ID_LENGTH))
_SCENE_ID_SCHEMA = probatio.All(str, probatio.Length(1, _MAX_SCENE_ID_LENGTH))
_NAME_SCHEMA = probatio.All(str, probatio.Length(1, MAX_NAME_LENGTH))

SCENE_IDS = probatio.All(
    list,
    probatio.Length(max=MAX_SCENE_IDS),
    [_SCENE_ID_SCHEMA],
)
SCENE_LAYOUT = {
    probatio.Required("order"): SCENE_IDS,
}


def _strict_json_int(value: object) -> int:
    """Validate an integer while rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise probatio.Invalid("Expected an integer")
    return value


def _validate_xy(value: object) -> tuple[float, float]:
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


def _validate_speed(value: object) -> float:
    """Validate a finite speed float in `[0.0, 1.0]`, rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise probatio.Invalid("speed must be a finite number between 0.0 and 1.0")
    speed = float(value)
    if not math.isfinite(speed) or not 0.0 <= speed <= 1.0:
        raise probatio.Invalid("speed must be a finite number between 0.0 and 1.0")
    return speed


_BRIGHTNESS_SCHEMA = probatio.All(
    _strict_json_int, probatio.Range(_MIN_BRIGHTNESS_PCT, _MAX_BRIGHTNESS_PCT)
)
_KELVIN_SCHEMA = probatio.All(_strict_json_int, probatio.Range(_MIN_KELVIN, _MAX_KELVIN))
_RGB_SCHEMA = probatio.All(
    list,
    probatio.Length(_RGB_LEN, _RGB_LEN),
    [probatio.All(_strict_json_int, probatio.Range(0, _MAX_RGB))],
)
_EFFECT_COLOR_FIELDS: dict[str | probatio.Marker, Any] = {
    probatio.Optional("xy"): _validate_xy,
    probatio.Optional("rgb"): _RGB_SCHEMA,
    probatio.Optional("kelvin"): _KELVIN_SCHEMA,
}
_COLOR_STOP_SCHEMA = {
    probatio.Required("rgb"): _RGB_SCHEMA,
    probatio.Required("brightness"): _BRIGHTNESS_SCHEMA,
    probatio.Optional("xy"): _validate_xy,
}
_PALETTE_COLORS_SCHEMA = probatio.All(
    list,
    probatio.Length(min=MIN_PALETTE_COLORS, max=MAX_PALETTE_COLORS),
    [_COLOR_STOP_SCHEMA],
)
_COLOR_TEMPERATURE_SCHEMA = probatio.Any(
    None,
    {
        probatio.Required("kelvin"): _KELVIN_SCHEMA,
        probatio.Required("brightness"): _BRIGHTNESS_SCHEMA,
    },
)
_SMART_SLOT_SCHEMA = {
    probatio.Required("kind"): probatio.In([kind.value for kind in TimeSlotKind]),
    probatio.Required("scene_key"): _SCENE_ID_SCHEMA,
    probatio.Optional("hour"): probatio.All(_strict_json_int, probatio.Range(0, _MAX_HOUR)),
    probatio.Optional("minute"): probatio.All(_strict_json_int, probatio.Range(0, _MAX_MINUTE)),
    probatio.Optional("offset_minutes"): probatio.All(
        _strict_json_int, probatio.Range(-MAX_SOLAR_OFFSET_MINUTES, MAX_SOLAR_OFFSET_MINUTES)
    ),
}
_SMART_SLOTS_SCHEMA = probatio.All(
    list,
    probatio.Length(min=MIN_SMART_SCENE_SLOTS, max=MAX_SMART_SCENE_SLOTS),
    [_SMART_SLOT_SCHEMA],
)

type _Handler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], ScenicZhaManager],
    None,
]
type _AsyncHandler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], ScenicZhaManager],
    Coroutine[Any, Any, None],
]


def _read_frontend_bytes() -> bytes:
    """Read the loader and bundle bytes for cache busting, tolerating missing files."""
    return b"".join(path.read_bytes() if path.exists() else b"" for path in (LOADER, SCRIPT))


async def async_register(hass: HomeAssistant) -> None:
    """Register the static frontend assets and websocket commands once per Home Assistant run."""
    if DATA_URL in hass.data:
        return
    content = await hass.async_add_executor_job(_read_frontend_bytes)
    digest = hashlib.sha256(content).hexdigest()[:_HASH_LENGTH]
    url = f"{LOADER_URL}?v={digest}"
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(URL, str(SCRIPT), cache_headers=True),
            StaticPathConfig(LOADER_URL, str(LOADER), cache_headers=True),
        ]
    )
    for command in (
        websocket_config,
        websocket_library,
        websocket_subscribe,
        websocket_ui_options,
        websocket_claim_dashboard,
        websocket_set_scenes,
        websocket_set_room_order,
        websocket_set_automation_order,
        websocket_set_zone_accessory_order,
        websocket_set_zone_scenes,
        websocket_start_lamp_scene,
        websocket_set_playing,
        websocket_set_lamp_effect,
        websocket_report_lamp_unresponsive,
        websocket_ping_lamp,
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
    ):
        websocket_api.async_register_command(hass, command)
    hass.data[DATA_URL] = url


@callback
def async_add_script(hass: HomeAssistant) -> Callable[[], None]:
    """Add the dashboard loader module to every frontend page and return its removal callback."""
    url = hass.data[DATA_URL]
    add_extra_js_url(hass, url)
    return lambda: remove_extra_js_url(hass, url)


@callback
def _get_loaded_manager(hass: HomeAssistant) -> ScenicZhaManager | None:
    """Return the running manager for the loaded config entry, or None."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data is not None:
            manager: ScenicZhaManager = entry.runtime_data
            return manager
    return None


def _with_manager(handler: _Handler) -> websocket_api.WebSocketCommandHandler:
    """Wrap a websocket handler so it receives the loaded manager or replies `not_loaded`."""

    @callback
    @functools.wraps(handler)
    def command(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        if (manager := _get_loaded_manager(hass)) is None:
            connection.send_error(msg["id"], ERR_NOT_LOADED, "Scenic-ZHA is not loaded")
        else:
            handler(hass, connection, msg, manager)

    return command


def _with_async_manager(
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
        if (manager := _get_loaded_manager(hass)) is None:
            connection.send_error(msg["id"], ERR_NOT_LOADED, "Scenic-ZHA is not loaded")
        else:
            await handler(hass, connection, msg, manager)

    return command


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/config"})
@_with_manager
def websocket_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Return dashboard configuration: auto-add flag, zones, lamps and scenes."""
    manager.schedule_scene_images_refresh()
    connection.send_result(msg["id"], _build_config(hass, manager))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/library",
        probatio.Optional("zone_id"): _ZONE_ID_SCHEMA,
    }
)
@_with_manager
def websocket_library(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Return the selectable scene library with swatches and kind-specific metadata."""
    manager.schedule_scene_images_refresh()
    zone: ZoneConfig | None = None
    if (zone_id := msg.get("zone_id")) is not None and (zone := manager.zones.get(zone_id)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown zone")
        return
    connection.send_result(msg["id"], _build_library(manager, zone))


@dataclass(frozen=True, slots=True)
class _ResolvedZone:
    """Resolved runtime metadata for one configured zone."""

    zone: ZoneConfig
    light_entity_id: str
    lamps: list[Lamp]
    lamp_areas: dict[str, str | None]


class _SubscribeCache:
    """Shared epoch-keyed `scenic_zha/subscribe` payload cache for one Home Assistant instance."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Attach shared invalidation listeners for active dashboard subscriptions."""
        self._hass = hass
        self._count = 0
        self._epoch = 0
        self._key: tuple[int, int] | None = None
        self._manager_ref: weakref.ReferenceType[ScenicZhaManager] | None = None
        self._last_scene_images_path: str | None = None
        self._last_scene_images_manager: weakref.ReferenceType[ScenicZhaManager] | None = None
        self._payloads: dict[bool, dict[str, Any]] = {}
        self._unsubs: list[CALLBACK_TYPE] = [
            async_dispatcher_connect(hass, SIGNAL_DASHBOARD_UPDATED, self.invalidate),
            async_dispatcher_connect(hass, SIGNAL_LIBRARY_UPDATED, self.invalidate),
            async_dispatcher_connect(hass, SIGNAL_PLAYBACK_UPDATED, self.invalidate),
            hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, self.invalidate),
            hass.bus.async_listen(ar.EVENT_AREA_REGISTRY_UPDATED, self.invalidate),
            hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self.invalidate),
            hass.bus.async_listen(fr.EVENT_FLOOR_REGISTRY_UPDATED, self.invalidate),
        ]

    @callback
    def invalidate(self, *_ignored: object) -> None:
        """Bump cache epoch and drop cached payloads."""
        self._epoch += 1
        self._payloads.clear()

    @callback
    def get(self, manager: ScenicZhaManager, *, is_admin: bool) -> dict[str, Any]:
        """Return the cached subscribe payload for `(manager, token, epoch, is_admin)`."""
        token = int(getattr(manager, "subscribe_cache_token", 0))
        key = (token, self._epoch)
        if key != self._key or self._manager_ref is None or self._manager_ref() is not manager:
            self._payloads.clear()
            self._key = key
            self._manager_ref = weakref.ref(manager)
        if is_admin not in self._payloads:
            self._payloads[is_admin] = _subscribe_payload(manager, is_admin=is_admin)
        return self._payloads[is_admin]

    @callback
    def acquire(self) -> None:
        """Register one active subscriber."""
        self._count += 1

    @callback
    def sync_scene_images_path(self, manager: ScenicZhaManager) -> None:
        """Record the initial `scene_images_path` once when the first subscriber attaches."""
        if self._last_scene_images_manager is None:
            self._last_scene_images_manager = weakref.ref(manager)
            self._last_scene_images_path = manager.scene_images_path

    @callback
    def maybe_refresh_scene_images(self, manager: ScenicZhaManager) -> None:
        """Schedule a scene-images scan only when the manager or configured path changed."""
        images_path = manager.scene_images_path
        same_manager = (
            self._last_scene_images_manager is not None
            and self._last_scene_images_manager() is manager
        )
        if same_manager and images_path == self._last_scene_images_path:
            return
        self._last_scene_images_manager = weakref.ref(manager)
        self._last_scene_images_path = images_path
        manager.schedule_scene_images_refresh()

    @callback
    def release(self) -> None:
        """Unregister one subscriber and clean up listeners when none remain."""
        self._count -= 1
        if self._count > 0:
            return
        while self._unsubs:
            self._unsubs.pop()()
        self._payloads.clear()
        self._manager_ref = None
        self._last_scene_images_manager = None
        self._last_scene_images_path = None
        self._hass.data.pop(DATA_SUBSCRIBE_CACHE, None)


@callback
def _acquire_subscribe_cache(hass: HomeAssistant) -> _SubscribeCache:
    """Return the shared subscribe payload cache for `hass`, creating it when needed."""
    cache = hass.data.get(DATA_SUBSCRIBE_CACHE)
    if cache is None:
        cache = _SubscribeCache(hass)
        hass.data[DATA_SUBSCRIBE_CACHE] = cache
    cache.acquire()
    return cache


class _DashboardSubscription:
    """Manages dispatcher bindings for one `scenic_zha/subscribe` websocket client."""

    def __init__(
        self,
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg_id: int,
        manager: ScenicZhaManager,
    ) -> None:
        """Bind initial global and per-zone smart slot listeners."""
        self._hass = hass
        self._connection = connection
        self._msg_id = msg_id
        self._cache: _SubscribeCache | None = _acquire_subscribe_cache(hass)
        self._cache.sync_scene_images_path(manager)
        self._last: dict[str, Any] | None = None
        self._bound_zones: tuple[str, ...] = ()
        self._slot_unsubs: list[CALLBACK_TYPE] = []
        self._boundary_unsub: CALLBACK_TYPE | None = None
        self._send_handle: asyncio.Handle | None = None
        self._bind_slots(manager)
        self._schedule_boundary(manager)
        self._global_unsubs: list[CALLBACK_TYPE] = [
            async_dispatcher_connect(hass, SIGNAL_DASHBOARD_UPDATED, self._rebind_and_send),
            async_dispatcher_connect(hass, SIGNAL_LIBRARY_UPDATED, self._rebind_and_send),
            async_dispatcher_connect(hass, SIGNAL_PLAYBACK_UPDATED, self._send_current),
            async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._handle_entry_changed),
        ]

    @callback
    def send(self, manager: ScenicZhaManager) -> None:
        """Send the current subscription payload for `manager` if it changed."""
        if self._cache is None:
            return
        payload = self._cache.get(manager, is_admin=self._connection.user.is_admin)
        if payload is self._last or payload == self._last:
            return
        self._last = payload
        self._connection.send_message(websocket_api.event_message(self._msg_id, payload))

    @callback
    def unsubscribe(self) -> None:
        """Remove all global, boundary and per-zone listeners."""
        if self._send_handle is not None:
            self._send_handle.cancel()
            self._send_handle = None
        self._clear_boundary()
        self._clear_slots()
        while self._global_unsubs:
            self._global_unsubs.pop()()
        if self._cache is not None:
            self._cache.release()
            self._cache = None

    @callback
    def _clear_boundary(self) -> None:
        """Cancel the pending smart-scene slot boundary timer."""
        if self._boundary_unsub is not None:
            self._boundary_unsub()
            self._boundary_unsub = None

    @callback
    def _clear_slots(self) -> None:
        """Detach per-zone smart-scene slot listeners."""
        while self._slot_unsubs:
            self._slot_unsubs.pop()()
        self._bound_zones = ()

    @callback
    def _bind_slots(self, manager: ScenicZhaManager) -> None:
        """Subscribe to smart-scene slot signals for the current zone set."""
        zones = tuple(manager.zones)
        if zones == self._bound_zones:
            return
        self._clear_slots()
        self._bound_zones = zones
        self._slot_unsubs.extend(
            async_dispatcher_connect(
                self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), self._invalidate_and_send
            )
            for zone_id in zones
        )

    @callback
    def _schedule_boundary(self, manager: ScenicZhaManager) -> None:
        """Schedule a refresh at the next smart-scene slot boundary UTC timestamp."""
        self._clear_boundary()
        if (next_utc := manager.next_smart_slot_boundary()) is not None:
            self._boundary_unsub = async_track_point_in_utc_time(
                self._hass, self._handle_boundary, next_utc
            )

    @callback
    def _handle_boundary(self, _now: datetime) -> None:
        """Reschedule the next boundary timer and push updated smart slots."""
        self._boundary_unsub = None
        if (current := _get_loaded_manager(self._hass)) is not None:
            self._schedule_boundary(current)
            self._invalidate_and_send()

    @callback
    def _invalidate_and_send(self, *_ignored: object) -> None:
        """Invalidate the shared payload cache and schedule a coalesced send."""
        if self._cache is not None:
            self._cache.invalidate()
        self._send_current()

    @callback
    def _send_current(self, *_ignored: object) -> None:
        """Send once after the signals that arrive together, such as a start's."""
        if self._send_handle is None:
            self._send_handle = self._hass.loop.call_soon(self._flush)

    @callback
    def _flush(self) -> None:
        """Send the coalesced subscription payload for the active manager."""
        self._send_handle = None
        if (current := _get_loaded_manager(self._hass)) is not None:
            self.send(current)

    @callback
    def _rebind_and_send(self) -> None:
        """Rebind zone slot listeners and boundary timer, then schedule a send."""
        if (current := _get_loaded_manager(self._hass)) is not None:
            self._bind_slots(current)
            self._schedule_boundary(current)
            self._send_current()

    @callback
    def _handle_entry_changed(self, _change: ConfigEntryChange, entry: ConfigEntry) -> None:
        """Refresh scene images when their path changed, invalidate cache, and resend."""
        if entry.domain == DOMAIN and entry.state is ConfigEntryState.LOADED:
            if self._cache is not None:
                if (current := _get_loaded_manager(self._hass)) is not None:
                    self._cache.maybe_refresh_scene_images(current)
                self._cache.invalidate()
            self._rebind_and_send()


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/subscribe"})
@_with_manager
def websocket_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Stream dashboard layouts and smart scene slot updates to the caller."""
    subscription = _DashboardSubscription(hass, connection, msg["id"], manager)
    connection.subscriptions[msg["id"]] = subscription.unsubscribe
    connection.send_result(msg["id"])
    subscription.send(manager)


async def async_dashboard_path(hass: HomeAssistant) -> str | None:
    """Return the URL path of the first storage dashboard using the Scenic-ZHA strategy."""
    if (lovelace := hass.data.get(LOVELACE_DATA)) is None:
        return None
    for url_path, dash in lovelace.dashboards.items():
        if not isinstance(url_path, str):
            continue
        try:
            config = await dash.async_load(force=False)
        except HomeAssistantError:  # no config yet, or a broken YAML dashboard
            continue
        if config.get("strategy", {}).get("type") == _DASHBOARD_STRATEGY:
            return f"/{url_path}"
    return None


async def _async_ui_options_payload(
    hass: HomeAssistant, entry: ConfigEntry | None
) -> dict[str, Any]:
    """Build the `scenic_zha/ui_options` event payload for the current entry options."""
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        return {
            CONF_RECOLOUR_LIGHT_CARDS: False,
            CONF_REDIRECT_OVERVIEW_LIGHTS: False,
            "dashboard_path": None,
        }
    recolour = bool(entry.options.get(CONF_RECOLOUR_LIGHT_CARDS, False))
    redirect = bool(entry.options.get(CONF_REDIRECT_OVERVIEW_LIGHTS, False))
    return {
        CONF_RECOLOUR_LIGHT_CARDS: recolour,
        CONF_REDIRECT_OVERVIEW_LIGHTS: redirect,
        "dashboard_path": await async_dashboard_path(hass) if redirect else None,
    }


class _UiOptionsSubscription:
    """Streams global Home Assistant UI options to one `scenic_zha/ui_options` client."""

    def __init__(
        self,
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg_id: int,
    ) -> None:
        """Listen for config entry option changes and reloads."""
        self._hass = hass
        self._connection = connection
        self._msg_id = msg_id
        self._closed = False
        self._gen: int = 0
        self._last: dict[str, Any] | None = None
        self._task: asyncio.Task[None] | None = None
        self._unsub = async_dispatcher_connect(
            hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._handle_entry_changed
        )

    async def async_send(self, entry: ConfigEntry | None) -> None:
        """Send the current UI options if they changed and the subscription is still open."""
        self._gen += 1
        gen = self._gen
        current = asyncio.current_task()
        try:
            payload = await _async_ui_options_payload(self._hass, entry)
            if self._closed or self._gen != gen or payload == self._last:
                return
            self._last = payload
            self._connection.send_message(websocket_api.event_message(self._msg_id, payload))
        finally:
            if self._task is current:
                self._task = None

    @callback
    def _handle_entry_changed(self, _change: ConfigEntryChange, entry: ConfigEntry) -> None:
        """Supersede any in-flight lookup and send updated UI options for this entry."""
        if self._closed or entry.domain != DOMAIN:
            return
        self._gen += 1
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = self._hass.async_create_task(self.async_send(entry))

    @callback
    def unsubscribe(self) -> None:
        """Stop listening and cancel any pending payload lookup."""
        self._closed = True
        self._unsub()
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/ui_options"})
@websocket_api.async_response
@_with_async_manager
async def websocket_ui_options(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Stream global Home Assistant UI options to any authenticated user."""
    entry = next(
        (
            candidate
            for candidate in hass.config_entries.async_entries(DOMAIN)
            if candidate.runtime_data is manager
        ),
        None,
    )
    subscription = _UiOptionsSubscription(hass, connection, msg["id"])
    connection.subscriptions[msg["id"]] = subscription.unsubscribe
    connection.send_result(msg["id"])
    await subscription.async_send(entry)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/claim_dashboard",
        probatio.Optional("release", default=False): bool,
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_claim_dashboard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Claim (or release) the one-time auto-dashboard creation lock."""
    connection.send_result(msg["id"], {"claimed": manager.claim_dashboard(release=msg["release"])})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_scenes",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("scenes"): SCENE_LAYOUT,
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_set_scenes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Save a zone's dashboard scene layout."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    raw_scenes: dict[str, list[str]] = msg["scenes"]
    valid_keys = {scene.key for scene in manager.zone_ordered_scenes(zone)}
    if any(scene_id not in valid_keys for scene_id in raw_scenes["order"]):
        connection.send_error(msg["id"], ERR_UNKNOWN_SCENE, "Unknown scene for this zone")
        return
    if zone_id not in manager.dashboard_layouts and len(manager.dashboard_layouts) >= MAX_LAYOUTS:
        connection.send_error(msg["id"], ERR_TOO_MANY, "Too many saved layouts")
        return
    normalized = sanitize_scene_layout(raw_scenes, valid_keys)
    manager.set_dashboard_layout(zone_id, normalized)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_room_order",
        probatio.Required("order"): probatio.All(
            list,
            probatio.Length(max=MAX_LAYOUTS),
            [_ZONE_ID_SCHEMA],
        ),
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_set_room_order(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Save the shared room order."""
    if any(zone_id not in manager.zones for zone_id in msg["order"]):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown zone")
        return
    manager.set_room_order(msg["order"])
    connection.send_result(msg["id"])


def _valid_routine_entity_id(value: object) -> str:
    """Validate an automation or script entity id."""
    if is_routine_entity_id(value):
        return value
    raise probatio.Invalid("Expected an automation or script entity_id")


def _valid_accessory_entity_id(value: object) -> str:
    """Validate an accessory (automation or switch) entity id."""
    if is_accessory_entity_id(value):
        return value
    raise probatio.Invalid("Expected an automation or switch entity_id")


def _order_list_schema(validator: Callable[[object], str]) -> probatio.All[list[str]]:
    """Return a schema validating an ordered entity id list up to `MAX_AUTOMATION_ORDER`."""
    return probatio.All(list, probatio.Length(max=MAX_AUTOMATION_ORDER), [validator])


def _verify_entities_exist(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    entity_ids: Sequence[str],
    error_msg: str,
) -> bool:
    """Return True when every id exists in the entity registry, else reply `not_found`."""
    entities = er.async_get(hass)
    if any(entities.async_get(eid) is None for eid in entity_ids):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, error_msg)
        return False
    return True


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_automation_order",
        probatio.Required("order"): _order_list_schema(_valid_routine_entity_id),
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_set_automation_order(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Merge a reordered routine slice into the shared automation order."""
    if not _verify_entities_exist(hass, connection, msg, msg["order"], "Unknown automation"):
        return
    baseline = _current_room_automation_ids(manager)
    manager.set_automation_order(msg["order"], baseline=baseline)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_zone_accessory_order",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("order"): _order_list_schema(_valid_accessory_entity_id),
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_set_zone_accessory_order(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Save a room's accessory order."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return
    if not _verify_entities_exist(hass, connection, msg, msg["order"], "Unknown accessory"):
        return
    if (
        msg["order"]
        and zone.zone_id not in manager.zone_accessory_orders
        and len(manager.zone_accessory_orders) >= MAX_LAYOUTS
    ):
        connection.send_error(msg["id"], ERR_TOO_MANY, "Too many saved layouts")
        return
    manager.set_zone_accessory_order(zone.zone_id, msg["order"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_zone_scenes",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("scenes"): SCENE_IDS,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
async def websocket_set_zone_scenes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Replace the library scenes offered by a zone, syncing entities, layout and lamps."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return
    chosen = list(dict.fromkeys(msg["scenes"]))
    if any(not manager.is_library_key(key) for key in chosen):
        connection.send_error(msg["id"], ERR_UNKNOWN_SCENE, "Scene not found")
        return
    removed_keys = zone.offered_keys - set(chosen)
    if any(
        _refuse_in_use(
            connection,
            msg,
            manager,
            key,
            zone.zone_id,
            check_routines=manager.zone_custom_name(zone, key) is not None,
            custom_name_only=True,
        )
        for key in removed_keys
    ):
        return
    await manager.async_set_zone_scenes(zone.zone_id, chosen, context=connection.context(msg))
    connection.send_result(msg["id"])


@callback
def _may_control_zone(
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    zone: ZoneConfig,
) -> bool:
    """Return whether the caller may control the zone's light or any resolved member lamp."""
    user = connection.user
    if user.is_admin:
        return True
    candidates: list[str] = []
    if (light_entity_id := manager.zone_light_entity_id(zone)) is not None:
        candidates.append(light_entity_id)
    candidates.extend(lamp.entity_id for lamp in _safe_zone_lamps(manager, zone))
    return any(
        user.permissions.check_entity(entity_id, POLICY_CONTROL)
        for entity_id in dict.fromkeys(candidates)
    )


def _lamp_scene_target(
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    msg: dict[str, Any],
) -> ZoneConfig | None:
    """Look up the room and check that the caller may control it and the light."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return None
    user = connection.user
    if not _may_control_zone(connection, manager, zone):
        connection.send_error(
            msg["id"], websocket_api.ERR_UNAUTHORIZED, "You can't control this room"
        )
        return None
    if not user.is_admin and not user.permissions.check_entity(msg["entity_id"], POLICY_CONTROL):
        connection.send_error(
            msg["id"], websocket_api.ERR_UNAUTHORIZED, "You can't control this light"
        )
        return None
    return zone


async def _async_send_or_ha_error(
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


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/start_lamp_scene",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("entity_id"): _ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): _SCENE_ID_SCHEMA,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_start_lamp_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Start a scene on one light of a room as its Own Scene."""
    if (zone := _lamp_scene_target(connection, manager, msg)) is None:
        return
    await _async_send_or_ha_error(
        connection,
        msg,
        manager.async_start_lamp_scene(
            zone.zone_id, msg["entity_id"], msg["scene_key"], context=connection.context(msg)
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_playing",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("entity_id"): _ZONE_ID_SCHEMA,
        probatio.Required("playing"): bool,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_set_playing(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Pause or play the moving Own Scene of one light."""
    if (zone := _lamp_scene_target(connection, manager, msg)) is None:
        return
    try:
        own_zone_id = manager.lamp_scene_zone_id(zone.zone_id, msg["entity_id"])
        if own_zone_id is not None and own_zone_id != zone.zone_id:
            own_zone = manager.zones.get(own_zone_id)
            if own_zone is None or not _may_control_zone(connection, manager, own_zone):
                connection.send_error(
                    msg["id"], websocket_api.ERR_UNAUTHORIZED, "You can't control this room"
                )
                return
        await manager.async_set_playing(
            zone.zone_id,
            msg["playing"],
            entity_id=msg["entity_id"],
            context=connection.context(msg),
        )
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
    else:
        connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_lamp_effect",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("entity_id"): _ZONE_ID_SCHEMA,
        probatio.Required("base"): probatio.Any(None, probatio.In(EFFECT_KEYS)),
        probatio.Optional("speed"): _validate_speed,
        probatio.Optional("brightness"): _BRIGHTNESS_SCHEMA,
        **_EFFECT_COLOR_FIELDS,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_set_lamp_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Start or stop a native Hue effect on one light of a room."""
    if (zone := _lamp_scene_target(connection, manager, msg)) is None:
        return
    xy: tuple[float, float] | None = None
    mireds: int | None = None
    if msg["base"] is not None and any(k in msg for k in ("xy", "rgb", "kelvin")):
        if (color := _build_effect_color(msg)) is None:
            connection.send_error(msg["id"], ERR_INVALID, "Pick one colour or white temperature.")
            return
        xy, mireds = color
    await _async_send_or_ha_error(
        connection,
        msg,
        manager.async_set_lamp_effect(
            zone.zone_id,
            msg["entity_id"],
            msg["base"],
            xy=xy,
            mireds=mireds,
            brightness=msg.get("brightness"),
            speed=msg.get("speed"),
            context=connection.context(msg),
        ),
        not_found_msg="Effect not found",
    )


@callback
def _may_control_lamp(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> bool:
    """Return whether the caller may control `msg['entity_id']`, else send `unauthorized`."""
    user = connection.user
    if not user.is_admin and not user.permissions.check_entity(msg["entity_id"], POLICY_CONTROL):
        connection.send_error(
            msg["id"], websocket_api.ERR_UNAUTHORIZED, "You can't control this light"
        )
        return False
    return True


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/report_lamp_unresponsive",
        probatio.Required("entity_id"): _ZONE_ID_SCHEMA,
    }
)
@_with_manager
def websocket_report_lamp_unresponsive(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Record a zone lamp as unresponsive after a failed dashboard light command."""
    if not _may_control_lamp(connection, msg):
        return
    try:
        manager.report_lamp_unresponsive(msg["entity_id"])
    except KeyError:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Light not found")
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/ping_lamp",
        probatio.Required("entity_id"): _ZONE_ID_SCHEMA,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_ping_lamp(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Ping a zone lamp on Zigbee to check reachability and clear unresponsive status."""
    if not _may_control_lamp(connection, msg):
        return
    try:
        reachable = await manager.async_ping_lamp(msg["entity_id"])
    except KeyError:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Light not found")
        return
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
        return
    connection.send_result(msg["id"], {"reachable": reachable})


def _xy_matches(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Return whether two CIE xy pairs match within rounding tolerance."""
    return math.isclose(a[0], b[0], abs_tol=1e-4) and math.isclose(a[1], b[1], abs_tol=1e-4)


def _speed_override(speed: float | None, default_speed: float) -> float | None:
    """Collapse `speed` to None when it matches `default_speed` within rounding tolerance."""
    if speed is None or math.isclose(speed, default_speed, abs_tol=1e-4):
        return None
    return speed


def _rgb_to_xy(
    rgb: Sequence[int], preserve_xy: tuple[float, float] | None = None
) -> tuple[float, float]:
    """Convert `[r, g, b]` to rounded CIE xy, preserving `preserve_xy` when RGB matches."""
    if preserve_xy is not None and _xy_to_rgb(preserve_xy) == list(rgb):
        return preserve_xy
    raw_x, raw_y = color_util.color_RGB_to_xy(rgb[0], rgb[1], rgb[2])
    return (round(raw_x, _XY_DECIMALS), round(raw_y, _XY_DECIMALS))


def _kelvin_to_mired(kelvin: int, preserve_mireds: int | None = None) -> int:
    """Convert Kelvin to mired, preserving `preserve_mireds` when it round-trips to `kelvin`."""
    if (
        preserve_mireds is not None
        and preserve_mireds > 0
        and color_util.color_temperature_mired_to_kelvin(preserve_mireds) == kelvin
    ):
        return preserve_mireds
    return color_util.color_temperature_kelvin_to_mired(kelvin)


def _mireds_override(kelvin: int, default_mireds: int, resolved_mireds: int) -> int | None:
    """Convert `kelvin` to a mired override, preserving resolved and collapsing defaults."""
    if (
        default_mireds > 0
        and color_util.color_temperature_mired_to_kelvin(default_mireds) == kelvin
    ):
        return None
    mireds = _kelvin_to_mired(kelvin, resolved_mireds)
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
        and _refuse_in_use(
            connection, msg, manager, scene_key, zone.zone_id, check_routines=True, for_rename=True
        )
    ):
        return False, None
    if (
        name_override is not None
        and name != current_label
        and manager.is_zone_name_taken(zone, name, exclude_key=scene_key)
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
                else stop["rgb"] == _xy_to_rgb(def_color.xy)
            )
            if color_same and bri == _clamp_brightness(def_color.brightness):
                built.append(def_color)
                continue
        built.extend(_build_palette_colors([stop], resolved))
    if len(built) == len(default.colors) and all(
        _xy_matches(color.xy, def_color.xy)
        and _clamp_brightness(color.brightness) == _clamp_brightness(def_color.brightness)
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
        and brightness == _clamp_brightness(default.color_temperature.brightness)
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
        manager.global_palette_settings.get(scene_key)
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
    return _rgb_to_xy(data["rgb"], resolved.xy)


def _standard_simple_color_overrides(
    msg: dict[str, Any],
    default: StandardScene,
    resolved: StandardScene,
    existing: StandardSceneSettings | None,
) -> tuple[tuple[int | None, tuple[float, float] | None, bool] | None, str | None]:
    """Resolve `(mireds, xy, clear_xy)` overrides for the simple standard-scene form."""
    color_keys = [key for key in ("kelvin", "rgb", "xy") if key in msg]
    if len(color_keys) > 1:
        return None, "Pick one colour or white temperature."
    if not color_keys:
        if existing is not None:
            return (existing.mireds, existing.xy, existing.clear_xy), None
        return (None, None, False), None
    if color_keys[0] == "kelvin":
        return _standard_ct_override(msg["kelvin"], default, resolved), None
    return _standard_xy_override(msg, default, resolved), None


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
        manager.global_standard_settings.get(scene_key)
        if is_global
        else zone.standard_settings.get(scene_key)
    )
    if "colors" in msg:
        stops: list[dict[str, Any]] = msg["colors"]
        if len(stops) != 1:
            return None, "Standard scenes take a single colour."
        stop = stops[0]
        raw_bri: int = stop["brightness"]
        bri = None if raw_bri == _clamp_brightness(base.brightness) else float(raw_bri)
        mireds, xy, clear_xy = _standard_stop_color_overrides(
            stop, msg.get("color_temperature"), base, resolved
        )
        return (
            StandardSceneSettings(
                brightness=bri, mireds=mireds, xy=xy, clear_xy=clear_xy, name=name_override
            ),
            None,
        )
    bri = (
        (
            None
            if msg["brightness"] == _clamp_brightness(base.brightness)
            else float(msg["brightness"])
        )
        if "brightness" in msg
        else (existing.brightness if existing is not None else None)
    )
    color_overrides, err = _standard_simple_color_overrides(msg, base, resolved, existing)
    if err is not None or color_overrides is None:
        return None, err
    mireds, xy, clear_xy = color_overrides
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
    if (color := _build_effect_color(msg, resolved)) is None:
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
        manager.global_effect_settings.get(scene_key)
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
            if msg["brightness"] == _clamp_brightness(base.brightness)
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
        manager.global_smart_settings.get(scene_key)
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
    is_global: bool = False,
) -> tuple[BuiltinSceneSettings | None, str | None, str | None]:
    """Dispatch per-kind settings builder; return `(settings, error_code, error_msg)`."""
    if (target := builtin_settings_map(zone, scene_key, manager.palettes)) is None:
        return None, websocket_api.ERR_NOT_FOUND, "Scene not found"
    attr, _ = target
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
        return None, ERR_INVALID, err or "Invalid settings"
    return settings, None, None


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
        and _refuse_in_use(
            connection, msg, manager, scene_key, zone.zone_id, check_routines=True, for_rename=True
        )
    ):
        return
    action = (
        manager.async_reset_builtin_scene(
            scene_key,
            zone_id=zone.zone_id,
            apply=msg["apply"],
            context=connection.context(msg),
        )
        if is_global
        else manager.async_reset_zone_scene(
            zone.zone_id,
            scene_key,
            apply=msg["apply"],
            context=connection.context(msg),
        )
    )
    await _async_send_or_ha_error(connection, msg, action, result={"scene_key": scene_key})


async def _async_persist_builtin_save(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
    zone: ZoneConfig,
    scene_key: str,
    *,
    is_global: bool,
) -> None:
    """Validate name/settings and persist a global or per-room built-in scene save."""
    if is_global:
        if not _resolve_global_scene_name(connection, msg, manager, scene_key):
            return
        name_override: str | None = None
    else:
        name_ok, name_override = _resolve_zone_scene_name(connection, msg, manager, zone, scene_key)
        if not name_ok:
            return
    settings, err_code, err_msg = _build_zone_scene_settings(
        manager, zone, scene_key, msg, name_override, is_global=is_global
    )
    if err_code is not None or settings is None:
        connection.send_error(msg["id"], err_code or ERR_INVALID, err_msg or "Invalid settings")
        return
    action = (
        manager.async_save_builtin_scene(
            scene_key,
            settings,
            zone_id=zone.zone_id,
            apply=msg["apply"],
            context=connection.context(msg),
        )
        if is_global
        else manager.async_save_zone_scene(
            zone.zone_id,
            scene_key,
            settings,
            apply=msg["apply"],
            context=connection.context(msg),
        )
    )
    await _async_send_or_ha_error(connection, msg, action, result={"scene_key": scene_key})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_zone_scene",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): _SCENE_ID_SCHEMA,
        probatio.Optional("scope", default="zone"): probatio.In(["zone", "global"]),
        probatio.Optional("reset", default=False): bool,
        probatio.Optional("name"): _NAME_SCHEMA,
        probatio.Optional("colors"): _PALETTE_COLORS_SCHEMA,
        probatio.Optional("color_temperature"): _COLOR_TEMPERATURE_SCHEMA,
        probatio.Optional("speed"): probatio.Any(None, _validate_speed),
        probatio.Optional("brightness"): _BRIGHTNESS_SCHEMA,
        **_EFFECT_COLOR_FIELDS,
        probatio.Optional("slots"): _SMART_SLOTS_SCHEMA,
        probatio.Optional("transition"): probatio.All(
            _strict_json_int, probatio.Range(0, MAX_SMART_TRANSITION)
        ),
        probatio.Optional("apply", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
async def websocket_save_zone_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Save or reset per-zone or global overrides for a built-in scene."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return
    scene_key: str = msg["scene_key"]
    if builtin_settings_map(zone, scene_key, manager.palettes) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return
    is_global: bool = msg["scope"] == "global"
    if msg["reset"]:
        await _async_reset_builtin_target(
            connection, msg, manager, zone, scene_key, is_global=is_global
        )
        return
    await _async_persist_builtin_save(
        connection, msg, manager, zone, scene_key, is_global=is_global
    )


def _build_effect_color(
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
        return (_rgb_to_xy(msg["rgb"], existing.xy if existing is not None else None), None)
    return (
        None,
        _kelvin_to_mired(msg["kelvin"], existing.mireds if existing is not None else None),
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
    if (zone := _zone_or_error(connection, manager, msg)) is None:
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
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return None
    item_key: str = msg[key_field]
    if lookup(zone, item_key) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, not_found_msg)
        return None
    if check_smart_schedules and manager.is_scene_in_smart_schedules(item_key):
        connection.send_error(msg["id"], ERR_SCENE_IN_USE, "This scene is used in a 24hr scene")
        return None
    if _refuse_in_use(connection, msg, manager, item_key):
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
    if _refuse_save(connection, msg, manager, existing, key=effect_key):
        return None
    if (color := _build_effect_color(msg, existing)) is None:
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
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Optional("effect_key"): _SCENE_ID_SCHEMA,
        probatio.Required("base"): probatio.In(EFFECT_KEYS),
        probatio.Required("name"): _NAME_SCHEMA,
        probatio.Optional("brightness"): _BRIGHTNESS_SCHEMA,
        probatio.Required("speed"): _validate_speed,
        **_EFFECT_COLOR_FIELDS,
        probatio.Optional("add_to_zone", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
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
    try:
        await manager.async_save_custom_effect(
            zone.zone_id,
            new_effect,
            add_to_zone=(is_new or msg["add_to_zone"]),
            context=connection.context(msg),
        )
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
        return
    connection.send_result(msg["id"], {"effect_key": new_effect.key})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_custom_effect",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("effect_key"): _SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@_with_manager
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
    manager.async_delete_custom_effect(effect_key, context=connection.context(msg))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_palette",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Optional("palette_id"): _SCENE_ID_SCHEMA,
        probatio.Required("name"): _NAME_SCHEMA,
        probatio.Required("colors"): _PALETTE_COLORS_SCHEMA,
        probatio.Optional("speed"): _validate_speed,
        probatio.Optional("color_temperature"): _COLOR_TEMPERATURE_SCHEMA,
        probatio.Optional("add_to_zone", default=False): bool,
    }
)
@websocket_api.require_admin
@_with_manager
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
    if _refuse_save(connection, msg, manager, existing, key=palette_id):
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
    manager.async_save_custom_palette(
        zone.zone_id,
        new_palette,
        add_to_zone=(palette_id is None or msg["add_to_zone"]),
    )
    connection.send_result(msg["id"], {"palette_id": new_palette.palette_id})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_palette",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("palette_id"): _SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@_with_manager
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
    manager.async_delete_custom_palette(palette_id, context=connection.context(msg))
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
) -> SmartSceneSchedule | None:
    """Validate `save_smart_scene` input, replying on error or returning the schedule."""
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
    _zone, existing = target
    scene_key: str | None = msg.get("scene_key")
    name = msg["name"].strip()
    if _refuse_save(connection, msg, manager, existing, key=scene_key):
        return None
    transition: int = msg.get(
        "transition", existing.transition if existing is not None else DEFAULT_SMART_TRANSITION
    )
    slots = _parse_ws_smart_slots(manager, msg["slots"], transition)
    if isinstance(slots, str):
        connection.send_error(msg["id"], ERR_INVALID, slots)
        return None
    return SmartSceneSchedule(
        key=existing.key if existing is not None else f"smart:{ulid_now()}",
        slots=slots,
        transition=transition,
        name=name,
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_smart_scene",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Optional("scene_key"): _SCENE_ID_SCHEMA,
        probatio.Required("name"): _NAME_SCHEMA,
        probatio.Required("slots"): _SMART_SLOTS_SCHEMA,
        probatio.Optional("transition"): probatio.All(
            _strict_json_int, probatio.Range(0, MAX_SMART_TRANSITION)
        ),
        probatio.Optional("add_to_zone", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
async def websocket_save_smart_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Create or edit a custom shared 24-hour smart scene."""
    if (new_schedule := _validate_save_smart_scene(connection, manager, msg)) is None:
        return
    await manager.async_save_custom_smart_scene(
        msg["zone_id"],
        new_schedule,
        add_to_zone=("scene_key" not in msg or msg["add_to_zone"]),
    )
    connection.send_result(msg["id"], {"scene_key": new_schedule.key})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_smart_scene",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): _SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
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
    await manager.async_delete_custom_smart_scene(scene_key, context=connection.context(msg))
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
        if not self._hass.is_stopping and self._manager.has_preview(
            self._zone_id, owner=self._connection
        ):
            self._hass.async_create_task(
                self._manager.async_end_preview(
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
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("colors"): _PALETTE_COLORS_SCHEMA,
        probatio.Optional("color_temperature"): _COLOR_TEMPERATURE_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
async def websocket_preview_palette(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Preview palette colours live on a zone's lamps."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return
    preview = manager.async_preview_palette(
        zone.zone_id,
        _build_palette_colors(msg["colors"]),
        color_temperature=_build_color_temperature(msg.get("color_temperature")),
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
    try:
        await preview
    except HomeAssistantError as err:
        cleanup.in_flight -= 1
        if not cleanup.succeeded and cleanup.in_flight == 0:
            # a failed first preview leaves the room as it was
            await manager.async_end_preview(zone_id, restore=True, owner=connection)
            if connection.subscriptions.get(sub_key) is cleanup:
                connection.subscriptions.pop(sub_key, None)
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
        return
    except BaseException:
        cleanup.in_flight -= 1
        if (
            not cleanup.succeeded
            and cleanup.in_flight == 0
            and connection.subscriptions.get(sub_key) is cleanup
        ):
            connection.subscriptions.pop(sub_key, None)
        raise
    cleanup.in_flight -= 1
    cleanup.succeeded = True
    if (
        cleanup.disconnected or connection.subscriptions.get(sub_key) is not cleanup
    ) and manager.has_preview(zone_id, owner=connection):
        await manager.async_end_preview(zone_id, restore=True, owner=connection)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/preview_effect",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("base"): probatio.In(EFFECT_KEYS),
        probatio.Optional("brightness"): _BRIGHTNESS_SCHEMA,
        probatio.Required("speed"): _validate_speed,
        **_EFFECT_COLOR_FIELDS,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
async def websocket_preview_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Preview a Hue effect live on a zone's lamps without saving it."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return
    if (color := _build_effect_color(msg)) is None:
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
    preview = manager.async_preview_effect(
        zone.zone_id, effect, owner=connection, context=connection.context(msg)
    )
    await _async_run_preview(connection, msg, manager, preview)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/end_preview",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("restore"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
async def websocket_end_preview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """End palette or effect preview on a zone, restoring prior scene or lamp state."""
    if (zone := _zone_or_error(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    connection.subscriptions.pop((DOMAIN, "preview", zone_id), None)
    await manager.async_end_preview(
        zone_id,
        restore=msg["restore"],
        owner=connection,
        context=connection.context(msg),
    )
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/save_captured_scene",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Optional("scene_key"): _SCENE_ID_SCHEMA,
        probatio.Required("name"): _NAME_SCHEMA,
        probatio.Optional("replace", default=False): bool,
    }
)
@websocket_api.require_admin
@_with_manager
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
    if _refuse_save(connection, msg, manager, existing, key=scene_key, zones=[zone]):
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
    manager.async_save_captured_scene(
        zone_id, saved, is_new=(existing is None), replaced=should_replace
    )
    connection.send_result(msg["id"], {"key": saved.key})


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/delete_captured_scene",
        probatio.Required("zone_id"): _ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): _SCENE_ID_SCHEMA,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@_with_async_manager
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
    try:
        await manager.async_delete_captured_scene(
            zone.zone_id, scene_key, context=connection.context(msg)
        )
    except KeyError:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return
    connection.send_result(msg["id"])


@callback
def _refuse_save(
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
        and _refuse_in_use(connection, msg, manager, key, for_rename=True)
    )


@callback
def _refuse_in_use(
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
def _zone_or_error(
    connection: websocket_api.ActiveConnection,
    manager: ScenicZhaManager,
    msg: dict[str, Any],
) -> ZoneConfig | None:
    """Look up `msg['zone_id']`, replying with an error when it is unknown."""
    if (zone := manager.zones.get(msg["zone_id"])) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Room not found")
        return None
    return zone


def _build_palette_colors(
    stops: list[dict[str, Any]], existing: Palette | None = None
) -> list[PaletteColor]:
    """Convert editor colour stops to `PaletteColor`, preserving exact xy on unchanged stops."""
    existing_xy: dict[tuple[int, int, int], tuple[float, float]] = {}
    if existing is not None:
        for prev in existing.colors:
            rgb_key = _xy_to_rgb(prev.xy)
            existing_xy.setdefault((rgb_key[0], rgb_key[1], rgb_key[2]), prev.xy)
    colors: list[PaletteColor] = []
    for stop in stops:
        if "xy" in stop:
            x, y = stop["xy"]
        else:
            rgb = stop["rgb"]
            rgb_tuple = (rgb[0], rgb[1], rgb[2])
            x, y = _rgb_to_xy(rgb_tuple, existing_xy.get(rgb_tuple))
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
        mirek=_kelvin_to_mired(raw["kelvin"], preserve),
        brightness=float(raw["brightness"]),
    )


def _serialize_color_temperature(mirek: int, brightness: float) -> dict[str, int] | None:
    """Serialize a stored mirek and brightness into `{kelvin, mirek, brightness}`."""
    if mirek <= 0:
        return None
    return {
        "kelvin": color_util.color_temperature_mired_to_kelvin(mirek),
        "mirek": mirek,
        "brightness": _clamp_brightness(brightness),
    }


@callback
def _safe_zone_plugs(manager: ScenicZhaManager, zone: ZoneConfig) -> list[str]:
    """Return the plug entity ids of a zone, falling back to an empty list."""
    try:
        return manager.zone_plugs(zone)
    except HomeAssistantError:
        return []


@callback
def _safe_zone_lamps(manager: ScenicZhaManager, zone: ZoneConfig) -> list[Lamp]:
    """Return all lamps of a zone including unavailable ones, falling back to an empty list."""
    try:
        return manager.zone_lamps(zone, include_unavailable=True)
    except HomeAssistantError:
        return []


def _umbrella_zones(zones_info: list[_ResolvedZone]) -> dict[str, list[ZoneConfig]]:
    """
    Map each umbrella (Whole House) zone to the rooms inside it.

    An umbrella is a group whose lamps strictly contain another room's.
    """
    ieees_by_zone = {info.zone.zone_id: {lamp.ieee for lamp in info.lamps} for info in zones_info}
    umbrellas: dict[str, list[ZoneConfig]] = {}
    for info in zones_info:
        own = ieees_by_zone[info.zone.zone_id]
        if info.zone.group_id is None or len(own) < _MIN_UMBRELLA_LAMPS:
            continue
        if inner := [
            other.zone
            for other in zones_info
            if (other_ieees := ieees_by_zone[other.zone.zone_id]) and other_ieees < own
        ]:
            umbrellas[info.zone.zone_id] = inner
    return umbrellas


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
        lamps = _safe_zone_lamps(manager, zone)
        lamp_areas = {
            lamp.entity_id: entity_area_id(lamp.entity_id, entities, devices) for lamp in lamps
        }
        resolved.append(_ResolvedZone(zone, light_entity_id, lamps, lamp_areas))
    return resolved


@callback
def _build_config(hass: HomeAssistant, manager: ScenicZhaManager) -> dict[str, Any]:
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
        "add_dashboard": not manager.dashboard_added,
        "zones": zones_payload,
    }


def _zone_ct_bounds(lamps: Sequence[Lamp]) -> tuple[int | None, int | None]:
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
        max(_MIN_KELVIN, color_util.color_temperature_mired_to_kelvin(max_m))
        if max_m > DEFAULT_MAX_MIREDS
        else 2000
    )
    ct_max = (
        min(_MAX_KELVIN, color_util.color_temperature_mired_to_kelvin(min_m))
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
        plug for plug_zone in (zone, *inner_zones) for plug in _safe_zone_plugs(manager, plug_zone)
    )

    ct_min_kelvin, ct_max_kelvin = _zone_ct_bounds(lamps)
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
                plug_entity_ids=tuple(_safe_zone_plugs(manager, zone)),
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
def _current_room_automation_ids(manager: ScenicZhaManager) -> list[str]:
    """Return all currently matched room automations in default usefulness order."""
    _entities, _resolved, _umbrellas, targets = _room_automation_context(manager)
    switch_ids = {sw.entity_id for sw in collect_switches(manager.hass, manager)}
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


@callback
def _subscribe_payload(manager: ScenicZhaManager, *, is_admin: bool) -> dict[str, Any]:
    """Assemble the live event payload for `scenic_zha/subscribe`."""
    entities, resolved, umbrellas, targets = _room_automation_context(manager)
    # the rooms _build_config shows, so the card sees the same room ids
    zone_scenes = {
        info.zone.zone_id: [
            _scene_payload(manager, info.zone, scene, entities)
            for scene in manager.zone_ordered_scenes(info.zone)
        ]
        for info in resolved
    }

    layouts: dict[str, dict[str, list[str]]] = {}
    for zone_id, layout in manager.dashboard_layouts.items():
        if (scenes := zone_scenes.get(zone_id)) is None:
            continue
        valid_keys = {scene["key"] for scene in scenes}
        if (cleaned := sanitize_scene_layout(layout, valid_keys)) is not None:
            layouts[zone_id] = cleaned

    smart_slots: dict[str, dict[str, dict[str, Any]]] = {}
    for zone_id, scenes in zone_scenes.items():
        zone_slots = {
            scene["key"]: {
                "slot_key": scene["slot_key"],
                "slot_label": scene["slot_label"],
                "rgb_colors": scene["rgb_colors"],
            }
            for scene in scenes
            if scene["kind"] == SceneKind.SMART.value
        }
        if zone_slots:
            smart_slots[zone_id] = zone_slots

    stored_order = [zone_id for zone_id in manager.room_order if zone_id in zone_scenes]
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
    switches = []
    for switch in collect_switches(manager.hass, manager):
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
        if is_admin:
            entry["config_id"] = _automation_config_id(manager.hass, entities, switch.entity_id)
        switches.append(entry)

    room_automations = _room_automations_payload(
        manager,
        entities,
        targets,
        switch_ids={sw["entity_id"] for sw in switches},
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
        "smart_slots": smart_slots,
        "zone_scenes": zone_scenes,
        "lamp_scenes": _lamp_scenes_payload(manager),
        "lamp_effects": _lamp_effects_payload(manager),
        "unresponsive_lamps": manager.unresponsive_lamp_entity_ids(),
        "room_automations": room_automations,
        "switches": switches,
        "labelled_plugs": labelled_plugs,
        "automation_order": list(manager.automation_order),
        "zone_accessory_orders": {
            zone_id: list(order)
            for zone_id, order in manager.zone_accessory_orders.items()
            if zone_id in zone_scenes
        },
    }


def _format_off_label(hass: HomeAssistant, entity_ids: Sequence[str]) -> str:
    """Format one or more turn-off target entity IDs for the switch panel."""
    return format_entity_list_label(hass, entity_ids)


def _switch_scene_entry(
    manager: ScenicZhaManager,
    scene: tuple[str, str] | None,
    off_ids: tuple[str, ...],
) -> dict[str, Any] | None:
    """Build one button entry for a switch in `scenic_zha/subscribe`."""
    off_label = _format_off_label(manager.hass, off_ids) if off_ids else None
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
        for lamp in _safe_zone_lamps(manager, zone):
            if lamp.ieee == ieee:
                payload[lamp.entity_id] = {
                    "zone_id": own.zone_id,
                    "key": own.key,
                    "paused": own.paused,
                    "can_pause": manager.lamp_can_pause(lamp, own),
                }
    return payload


def _lamp_effects_payload(manager: ScenicZhaManager) -> dict[str, str]:
    """Return active Hue effect bases keyed by light entity id."""
    if not (lamp_effects := manager.lamp_effects):
        return {}
    payload: dict[str, str] = {}
    for zone in manager.zones.values():
        for lamp in _safe_zone_lamps(manager, zone):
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


def _clamp_brightness(value: float) -> int:
    """Clamp a brightness percentage to `1..100`."""
    return max(_MIN_BRIGHTNESS_PCT, min(_MAX_BRIGHTNESS_PCT, round(value)))


def _xy_to_rgb(xy: tuple[float, float]) -> list[int]:
    """Convert CIE xy coordinates to an `[r, g, b]` list in `0..255`."""
    return [max(0, min(_MAX_RGB, int(channel))) for channel in color_util.color_xy_to_RGB(*xy)]


def _mireds_to_rgb(mireds: int) -> list[int]:
    """Convert a mired colour temperature to an `[r, g, b]` list in `0..255`."""
    effective = mireds if mireds > 0 else _DEFAULT_WARM_MIREDS
    kelvin = color_util.color_temperature_mired_to_kelvin(effective)
    hs = color_util.color_temperature_to_hs(kelvin)
    return [max(0, min(_MAX_RGB, int(channel))) for channel in color_util.color_hs_to_RGB(*hs)]


def _default_swatch() -> tuple[list[list[int]], list[int]]:
    """Return a fallback warm-white swatch when a scene has no colour data."""
    return [_mireds_to_rgb(_DEFAULT_WARM_MIREDS)], [_MAX_BRIGHTNESS_PCT]


def _saved_scene_swatch(zone: ZoneConfig, key: str) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for a captured scene."""
    captured = next((scene for scene in zone.captured_scenes if scene.key == key), None)
    if captured is None:
        return _default_swatch()
    rgb_colors: list[list[int]] = []
    brightness: list[int] = []
    seen: set[tuple[int, int, int, int]] = set()
    for state in captured.lamps.values():
        if not state.on:
            continue
        if state.xy is not None:
            rgb = _xy_to_rgb(state.xy)
        elif state.mireds is not None:
            rgb = _mireds_to_rgb(state.mireds)
        else:
            rgb = _mireds_to_rgb(_DEFAULT_WARM_MIREDS)
        pct = (
            _MAX_BRIGHTNESS_PCT
            if state.level is None
            else _clamp_brightness(state.level * _MAX_BRIGHTNESS_PCT / _MAX_LEVEL)
        )
        dedupe_key = (rgb[0], rgb[1], rgb[2], pct)
        if dedupe_key not in seen:
            seen.add(dedupe_key)
            rgb_colors.append(rgb)
            brightness.append(pct)
    if not rgb_colors:
        return [_mireds_to_rgb(_DEFAULT_WARM_MIREDS)], [_MIN_BRIGHTNESS_PCT]
    return rgb_colors, brightness


def _non_smart_swatch(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    kind: SceneKind,
    key: str,
    *,
    zone_settings: bool = False,
) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for any non-smart scene."""
    eff_zone = zone if zone_settings else None
    if kind is SceneKind.STANDARD and (raw_std := STANDARD_SCENES.get(key)) is not None:
        standard, _ = manager.zone_standard_scene(eff_zone, raw_std)
        rgb = (
            _xy_to_rgb(standard.xy) if standard.xy is not None else _mireds_to_rgb(standard.mireds)
        )
        return [rgb], [_clamp_brightness(standard.brightness)]
    if kind is SceneKind.PALETTE and (raw_palette := manager.palettes.get(key)) is not None:
        palette = manager.zone_palette(eff_zone, raw_palette)
        if palette.colors:
            return (
                [_xy_to_rgb(color.xy) for color in palette.colors],
                [_clamp_brightness(color.brightness) for color in palette.colors],
            )
        if palette.color_temperature is not None:
            return (
                [_mireds_to_rgb(palette.color_temperature.mirek)],
                [_clamp_brightness(palette.color_temperature.brightness)],
            )
    if kind is SceneKind.EFFECT and (raw_effect := manager.effects.get(key)) is not None:
        effect = manager.zone_effect(eff_zone, raw_effect)
        rgb = (
            _xy_to_rgb(effect.xy)
            if effect.xy is not None
            else _mireds_to_rgb(effect.mireds or _DEFAULT_WARM_MIREDS)
        )
        return [rgb], [_clamp_brightness(effect.brightness)]
    if kind is SceneKind.SAVED and zone is not None:
        return _saved_scene_swatch(zone, key)
    return _default_swatch()


def _smart_slot_swatch(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    slot_key: str | None,
    *,
    zone_settings: bool = False,
) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for a smart scene's active slot."""
    if slot_key is None:
        return _default_swatch()
    slot_kind = manager.resolve_scene_kind(zone, slot_key)
    if slot_kind not in ALLOWED_SMART_SLOT_KINDS:
        return _default_swatch()
    return _non_smart_swatch(manager, zone, slot_kind, slot_key, zone_settings=zone_settings)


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
            ct := _serialize_color_temperature(
                palette.color_temperature.mirek, palette.color_temperature.brightness
            )
        )
        is not None
    ):
        payload["color_temperature"] = ct
    if palette.source is PaletteSource.BUILTIN and palette.categories:
        payload["categories"] = list(palette.categories)


def _add_effect_metadata(
    payload: dict[str, Any], zone: ZoneConfig | None, effect: EffectScene
) -> None:
    """Attach effect icon, speed range, preset and colour metadata to a scene payload."""
    base_effect = HUE_EFFECTS[effect.base]
    payload["icon"] = _scene_icon(SceneKind.EFFECT, effect.key, effect.base)
    payload["source"] = effect.source.value
    payload["base"] = effect.base
    payload["speed"] = resolve_effect_speed(zone, effect, base_effect)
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
        and (ct := _serialize_color_temperature(effect.mireds, effect.brightness)) is not None
    ):
        payload["color_temperature"] = ct


def _smart_scene_entry(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    payload: dict[str, Any],
    key: str,
    *,
    zone_settings: bool,
) -> None:
    """Populate smart-scene fields on a `_scene_entry` payload."""
    eff_zone = zone if zone_settings else None
    slot_key, slot_label = manager.smart_scene_current_slot(eff_zone, key)
    rgb_colors, brightness = _smart_slot_swatch(
        manager, eff_zone, slot_key, zone_settings=zone_settings
    )
    is_custom = key in manager.custom_smart_scenes
    payload["rgb_colors"] = rgb_colors
    payload["brightness"] = brightness
    payload["slot_key"] = slot_key
    payload["slot_label"] = slot_label
    payload["source"] = "custom" if is_custom else "builtin"
    if (schedule := manager.resolve_smart_schedule(key, eff_zone)) is not None:
        payload["transition"] = schedule.transition
        payload["slots"] = [_serialize_smart_slot(slot) for slot in schedule.slots]
        if not is_custom and schedule.categories:
            payload["categories"] = list(schedule.categories)


def _attach_override_flags(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    key: str,
    payload: dict[str, Any],
    *,
    zone_settings: bool,
) -> None:
    """Attach customization flags and canonical `default_name` for overridden built-ins."""
    if zone_settings and manager.zone_has_scene_override(zone, key):
        payload["customized"] = True
    if manager.has_global_scene_override(key):
        payload["global_customized"] = True
    if (
        zone_settings
        and manager.zone_custom_name(zone, key) is not None
        and (default_label := manager.scene_label(None, key)) is not None
    ):
        payload["default_name"] = default_label


def _scene_entry(
    manager: ScenicZhaManager,
    zone: ZoneConfig | None,
    kind: SceneKind,
    key: str,
    name: str,
    *,
    zone_settings: bool,
) -> dict[str, Any]:
    """Build scene metadata shared by `scenic_zha/config`, `subscribe` and `library`."""
    eff_zone = zone if zone_settings else None
    payload: dict[str, Any] = {
        "key": key,
        "kind": kind.value,
        "name": name,
        "icon": _scene_icon(kind, key),
    }
    if kind is SceneKind.SMART:
        _smart_scene_entry(manager, zone, payload, key, zone_settings=zone_settings)
    else:
        rgb_colors, brightness = _non_smart_swatch(
            manager, zone, kind, key, zone_settings=zone_settings
        )
        payload["rgb_colors"] = rgb_colors
        payload["brightness"] = brightness
        if kind is SceneKind.STANDARD and (raw_std := STANDARD_SCENES.get(key)) is not None:
            standard, _ = manager.zone_standard_scene(eff_zone, raw_std)
            payload["source"] = "builtin"
            if standard.xy is not None:
                payload["xy_colors"] = [[standard.xy[0], standard.xy[1]]]
            if (
                ct := _serialize_color_temperature(standard.mireds, standard.brightness)
            ) is not None:
                payload["color_temperature"] = ct
            if raw_std.categories:
                payload["categories"] = list(raw_std.categories)
        elif kind is SceneKind.EFFECT and (raw_effect := manager.effects.get(key)) is not None:
            _add_effect_metadata(payload, eff_zone, manager.zone_effect(eff_zone, raw_effect))
        elif kind is SceneKind.PALETTE and (raw_palette := manager.palettes.get(key)) is not None:
            _add_palette_metadata(payload, manager.zone_palette(eff_zone, raw_palette))
    _attach_override_flags(manager, zone, key, payload, zone_settings=zone_settings)
    if (image_url := manager.scene_images.get(key.replace(":", "_").lower())) is not None:
        payload["image"] = image_url
    return payload


@callback
def _build_library(manager: ScenicZhaManager, zone: ZoneConfig | None) -> dict[str, Any]:
    """Assemble the `scenic_zha/library` response payload."""
    ct_only = False
    if zone is not None:
        lamps = _safe_zone_lamps(manager, zone)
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
        _scene_entry(manager, zone, kind, key, label, zone_settings=False)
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
    payload = _scene_entry(manager, zone, scene.kind, scene.key, scene.label, zone_settings=True)
    payload["scene_entity_id"] = entities.async_get_entity_id(
        "scene", DOMAIN, f"{zone.unique_id}_{scene.key}"
    )
    return payload
