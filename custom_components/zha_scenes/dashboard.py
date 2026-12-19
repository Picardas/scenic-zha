"""Dashboard backend: static frontend scripts and websocket API for ZHA Scenes."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Coroutine, Iterable
from dataclasses import dataclass
from datetime import datetime
import functools
import hashlib
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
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
import probatio as vol

from .builtin import (
    BUILTIN_EFFECT_SCENES,
    EFFECT_CATEGORIES,
    HUE_EFFECTS,
    PALETTE_CATEGORIES,
    SMART_SCENES,
    STANDARD_SCENES,
)
from .const import (
    DEFAULT_SPEED,
    DOMAIN,
    MAX_CUSTOM_EFFECTS,
    MAX_CUSTOM_PALETTES,
    MAX_CUSTOM_SMART_SCENES,
    MIN_PALETTE_COLORS,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
)
from .dashboard_store import (
    AUTOMATION_CONTROL_DOMAINS,
    AUTOMATION_ENTITY_DOMAINS,
    MAX_AUTOMATION_CONTROLS,
    MAX_AUTOMATIONS,
    MAX_LAYOUTS,
    is_domain_entity_id,
    sanitize_scene_layout,
)
from .models import (
    DEFAULT_SMART_TRANSITION,
    EFFECT_KEYS,
    MAX_NAME_LENGTH,
    MAX_SMART_SCENE_SLOTS,
    MAX_SMART_TRANSITION,
    MAX_SOLAR_OFFSET_MINUTES,
    MIN_SMART_SCENE_SLOTS,
    ColorTemperature,
    EffectScene,
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSource,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
    resolve_effect_speed,
    smart_schedule_error,
)
from .protocol import MAX_PALETTE_COLORS
from .routines import collect_switches, display_name, scene_users
from .smart_scenes import ALLOWED_SMART_SLOT_KINDS

if TYPE_CHECKING:
    from .manager import OfferedScene, ZhaScenesManager

ERR_NOT_LOADED = "not_loaded"
ERR_UNKNOWN_SCENE = "unknown_scene"
ERR_TOO_MANY = "too_many"
ERR_NAME_TAKEN = "name_taken"
ERR_INVALID = "invalid"
ERR_SCENE_IN_USE = "scene_in_use"

MAX_SCENE_IDS = 500

FRONTEND = Path(__file__).parent / "frontend"
SCRIPT = FRONTEND / "zha-scenes.js"
URL = f"/{DOMAIN}/zha-scenes.js"
LOADER = FRONTEND / "zha-scenes-loader.js"
LOADER_URL = f"/{DOMAIN}/zha-scenes-loader.js"
DATA_URL: HassKey[str] = HassKey(f"{DOMAIN}_dashboard_url")

_HASH_LENGTH = 8
_MAX_RGB = 255
_MAX_LEVEL = 254
_MIN_BRIGHTNESS_PCT = 1
_MAX_BRIGHTNESS_PCT = 100
_MIN_KELVIN = 1500
_MAX_KELVIN = 9000
_DEFAULT_WARM_MIREDS = 370
_MIN_UMBRELLA_LAMPS = 2
_MAX_ZONE_ID_LENGTH = 255
_MAX_SCENE_ID_LENGTH = 128
_RGB_LEN = 3
_XY_LEN = 2
_XY_DECIMALS = 4
_MAX_HOUR = 23
_MAX_MINUTE = 59
_SHARED_SMART_SLOT_KINDS = frozenset({SceneKind.STANDARD, SceneKind.PALETTE})

_SMART_ICONS: dict[str, str] = {
    "natural_light": "mdi:theme-light-dark",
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
    SceneKind.SMART: "mdi:theme-light-dark",
    SceneKind.STANDARD: "mdi:lightbulb-outline",
    SceneKind.SAVED: "mdi:bookmark-outline",
    SceneKind.EFFECT: "mdi:shimmer",
    SceneKind.PALETTE: "mdi:palette",
}

SCENE_IDS = vol.All(
    list,
    vol.Length(max=MAX_SCENE_IDS),
    [vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH))],
)
SCENE_LAYOUT = vol.Any(
    None,
    {
        vol.Required("order"): SCENE_IDS,
        vol.Required("hidden"): SCENE_IDS,
        vol.Optional("more"): SCENE_IDS,  # Ignored; the card still sends it.
    },
)


def _strict_json_int(value: Any) -> int:  # noqa: ANN401
    """Validate an integer while rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise vol.Invalid("Expected an integer")
    return value


def _validate_xy(value: Any) -> tuple[float, float]:  # noqa: ANN401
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
        raise vol.Invalid("xy must be two finite numbers between 0.0 and 1.0")
    return (float(value[0]), float(value[1]))


def _validate_speed(value: Any) -> float:  # noqa: ANN401
    """Validate a finite speed float in `[0.0, 1.0]`, rejecting booleans."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise vol.Invalid("speed must be a finite number between 0.0 and 1.0")
    speed = float(value)
    if not math.isfinite(speed) or not 0.0 <= speed <= 1.0:
        raise vol.Invalid("speed must be a finite number between 0.0 and 1.0")
    return speed


def _valid_automation_row_entity_id(value: Any) -> str:  # noqa: ANN401
    """Validate an automation or script entity id."""
    if is_domain_entity_id(value, AUTOMATION_ENTITY_DOMAINS):
        return value
    raise vol.Invalid("Expected an automation or script entity_id")


def _valid_automation_control_entity_id(value: Any) -> str:  # noqa: ANN401
    """Validate a supported automation control entity id."""
    if is_domain_entity_id(value, AUTOMATION_CONTROL_DOMAINS):
        return value
    raise vol.Invalid("Expected a supported control entity_id")


_RGB_SCHEMA = vol.All(
    list,
    vol.Length(_RGB_LEN, _RGB_LEN),
    [vol.All(_strict_json_int, vol.Range(0, _MAX_RGB))],
)
_COLOR_STOP_SCHEMA = {
    vol.Required("rgb"): _RGB_SCHEMA,
    vol.Required("brightness"): vol.All(
        _strict_json_int, vol.Range(_MIN_BRIGHTNESS_PCT, _MAX_BRIGHTNESS_PCT)
    ),
    vol.Optional("xy"): _validate_xy,
}
_PALETTE_COLORS_SCHEMA = vol.All(
    list,
    vol.Length(min=MIN_PALETTE_COLORS, max=MAX_PALETTE_COLORS),
    [_COLOR_STOP_SCHEMA],
)
_COLOR_TEMPERATURE_SCHEMA = vol.Any(
    None,
    {
        vol.Required("kelvin"): vol.All(_strict_json_int, vol.Range(_MIN_KELVIN, _MAX_KELVIN)),
        vol.Required("brightness"): vol.All(
            _strict_json_int, vol.Range(_MIN_BRIGHTNESS_PCT, _MAX_BRIGHTNESS_PCT)
        ),
    },
)
_SMART_SLOT_SCHEMA = {
    vol.Required("kind"): vol.In([kind.value for kind in TimeSlotKind]),
    vol.Required("scene_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
    vol.Optional("hour"): vol.All(_strict_json_int, vol.Range(0, _MAX_HOUR)),
    vol.Optional("minute"): vol.All(_strict_json_int, vol.Range(0, _MAX_MINUTE)),
    vol.Optional("offset_minutes"): vol.All(
        _strict_json_int, vol.Range(-MAX_SOLAR_OFFSET_MINUTES, MAX_SOLAR_OFFSET_MINUTES)
    ),
}
_SMART_SLOTS_SCHEMA = vol.All(
    list,
    vol.Length(min=MIN_SMART_SCENE_SLOTS, max=MAX_SMART_SCENE_SLOTS),
    [_SMART_SLOT_SCHEMA],
)

type _Handler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], ZhaScenesManager],
    None,
]
type _AsyncHandler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], ZhaScenesManager],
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
        websocket_claim_dashboard,
        websocket_set_scenes,
        websocket_set_automations,
        websocket_set_room_order,
        websocket_set_zone_scenes,
        websocket_reset_zone_scenes,
        websocket_save_palette,
        websocket_delete_palette,
        websocket_save_smart_scene,
        websocket_delete_smart_scene,
        websocket_preview_palette,
        websocket_preview_effect,
        websocket_end_preview,
        websocket_save_captured_scene,
        websocket_delete_captured_scene,
        websocket_save_effect_settings,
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
def _get_loaded_manager(hass: HomeAssistant) -> ZhaScenesManager | None:
    """Return the running manager for the loaded config entry, or None."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry.runtime_data is not None:
            manager: ZhaScenesManager = entry.runtime_data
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
            connection.send_error(msg["id"], ERR_NOT_LOADED, "ZHA Scenes is not loaded")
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
            connection.send_error(msg["id"], ERR_NOT_LOADED, "ZHA Scenes is not loaded")
        else:
            await handler(hass, connection, msg, manager)

    return command


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/config"})
@_with_manager
def websocket_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Return dashboard configuration: auto-add flag, zones, lamps and scenes."""
    connection.send_result(msg["id"], _build_config(hass, manager))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/library",
        vol.Optional("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
    }
)
@_with_manager
def websocket_library(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Return the selectable scene library with swatches and kind-specific metadata."""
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


class _DashboardSubscription:
    """Manages dispatcher bindings for one `zha_scenes/subscribe` websocket client."""

    def __init__(
        self,
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg_id: int,
        manager: ZhaScenesManager,
    ) -> None:
        """Bind initial global and per-zone smart slot listeners."""
        self._hass = hass
        self._connection = connection
        self._msg_id = msg_id
        self._slot_unsubs: list[CALLBACK_TYPE] = []
        self._boundary_unsub: CALLBACK_TYPE | None = None
        self._bind_slots(manager)
        self._schedule_boundary(manager)
        self._global_unsubs: list[CALLBACK_TYPE] = [
            async_dispatcher_connect(hass, SIGNAL_DASHBOARD_UPDATED, self._rebind_and_send),
            async_dispatcher_connect(hass, SIGNAL_LIBRARY_UPDATED, self._rebind_and_send),
            async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._handle_entry_changed),
        ]

    @callback
    def send(self, manager: ZhaScenesManager) -> None:
        """Send the current subscription payload for `manager`."""
        self._connection.send_message(
            websocket_api.event_message(
                self._msg_id,
                _subscribe_payload(manager, is_admin=self._connection.user.is_admin),
            )
        )

    @callback
    def unsubscribe(self) -> None:
        """Remove all global, boundary and per-zone listeners."""
        self._clear_boundary()
        self._clear_slots()
        while self._global_unsubs:
            self._global_unsubs.pop()()

    @callback
    def _clear_boundary(self) -> None:
        if self._boundary_unsub is not None:
            self._boundary_unsub()
            self._boundary_unsub = None

    @callback
    def _clear_slots(self) -> None:
        while self._slot_unsubs:
            self._slot_unsubs.pop()()

    @callback
    def _bind_slots(self, manager: ZhaScenesManager) -> None:
        self._clear_slots()
        self._slot_unsubs.extend(
            async_dispatcher_connect(
                self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), self._send_current
            )
            for zone_id in manager.zones
        )

    @callback
    def _schedule_boundary(self, manager: ZhaScenesManager) -> None:
        self._clear_boundary()
        if (next_utc := manager.next_smart_slot_boundary()) is not None:
            self._boundary_unsub = async_track_point_in_utc_time(
                self._hass, self._handle_boundary, next_utc
            )

    @callback
    def _handle_boundary(self, _now: datetime) -> None:
        self._boundary_unsub = None
        if (current := _get_loaded_manager(self._hass)) is not None:
            self._schedule_boundary(current)
            self.send(current)

    @callback
    def _send_current(self, _ignored: object = None) -> None:
        if (current := _get_loaded_manager(self._hass)) is not None:
            self.send(current)

    @callback
    def _rebind_and_send(self) -> None:
        if (current := _get_loaded_manager(self._hass)) is not None:
            self._bind_slots(current)
            self._schedule_boundary(current)
            self.send(current)

    @callback
    def _handle_entry_changed(self, _change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == DOMAIN and entry.state is ConfigEntryState.LOADED:
            self._rebind_and_send()


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@_with_manager
def websocket_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Stream dashboard layouts and smart scene slot updates to the caller."""
    subscription = _DashboardSubscription(hass, connection, msg["id"], manager)
    connection.subscriptions[msg["id"]] = subscription.unsubscribe
    connection.send_result(msg["id"])
    subscription.send(manager)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/claim_dashboard",
        vol.Optional("release", default=False): bool,
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_claim_dashboard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Claim (or release) the one-time auto-dashboard creation lock."""
    connection.send_result(msg["id"], {"claimed": manager.claim_dashboard(release=msg["release"])})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_scenes",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("scenes"): SCENE_LAYOUT,
    }
)
@_with_manager
def websocket_set_scenes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Save or reset a zone's dashboard scene layout."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    raw_scenes: dict[str, list[str]] | None = msg["scenes"]
    valid_keys = {scene.key for scene in manager.zone_ordered_scenes(zone)}
    if raw_scenes is not None and any(
        scene_id not in valid_keys
        for scene_id in (
            *raw_scenes["order"],
            *raw_scenes["hidden"],
        )
    ):
        connection.send_error(msg["id"], ERR_UNKNOWN_SCENE, "Unknown scene for this zone")
        return
    if (
        raw_scenes is not None
        and zone_id not in manager.dashboard_layouts
        and len(manager.dashboard_layouts) >= MAX_LAYOUTS
    ):
        connection.send_error(msg["id"], ERR_TOO_MANY, "Too many saved layouts")
        return
    normalized = None if raw_scenes is None else sanitize_scene_layout(raw_scenes, valid_keys)
    manager.set_dashboard_layout(zone_id, normalized)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_automations",
        vol.Required("automations"): vol.All(
            list,
            vol.Length(max=MAX_AUTOMATIONS),
            [
                {
                    vol.Required("entity_id"): _valid_automation_row_entity_id,
                    vol.Optional("controls", default=list): vol.All(
                        list,
                        vol.Length(max=MAX_AUTOMATION_CONTROLS),
                        [_valid_automation_control_entity_id],
                    ),
                }
            ],
        ),
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_set_automations(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Save the list of dashboard-linked automations and scripts."""
    manager.set_dashboard_automations(msg["automations"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_room_order",
        vol.Required("order"): [vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH))],
    }
)
@websocket_api.require_admin
@_with_manager
def websocket_set_room_order(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Save the shared room order."""
    if any(zone_id not in manager.zones for zone_id in msg["order"]):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown zone")
        return
    manager.set_room_order(msg["order"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/set_zone_scenes",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("scenes"): SCENE_IDS,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_set_zone_scenes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Replace the library scenes offered by a zone, syncing entities, layout and lamps."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    chosen = list(dict.fromkeys(msg["scenes"]))
    if any(not manager.is_library_key(key) for key in chosen):
        connection.send_error(msg["id"], ERR_UNKNOWN_SCENE, "Scene not found")
        return
    chosen_set = set(chosen)
    if not connection.user.is_admin and _has_unassigned_custom_scene(manager, chosen_set):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            "Only an admin can add this scene",
        )
        return
    old_keys = zone.offered_keys
    removed_keys = old_keys - chosen_set
    if removed_keys and any(
        slot.scene_key in removed_keys
        for smart_key, schedule in zone.smart_scene_schedules.items()
        if smart_key in chosen_set and smart_key in SMART_SCENES
        for slot in schedule.slots
    ):
        connection.send_error(msg["id"], ERR_SCENE_IN_USE, "This scene is used in a 24hr scene")
        return
    if any(_refuse_in_use(connection, msg, manager, key, zone.zone_id) for key in removed_keys):
        return
    await manager.async_set_zone_scenes(zone.zone_id, chosen, context=connection.context(msg))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/reset_zone_scenes",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_reset_zone_scenes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Reset a zone's built-in scenes and dashboard layout back to defaults."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    await manager.async_reset_zone_scenes(zone.zone_id, context=connection.context(msg))
    connection.send_result(msg["id"])


def _effect_settings_target(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    msg: dict[str, Any],
) -> EffectScene | None:
    """Validate target zone, permission and built-in effect membership, replying on error."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return None
    effect_key: str = msg["effect_key"]
    if (effect := BUILTIN_EFFECT_SCENES.get(effect_key)) is None or effect_key not in zone.effects:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Effect not found")
        return None
    return effect


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_effect_settings",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("effect_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Optional("speed"): vol.Any(None, _validate_speed),
        vol.Optional("apply", default=False): bool,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_save_effect_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Save per-zone speed preference for a built-in Hue effect preset."""
    if (effect := _effect_settings_target(connection, manager, msg)) is None:
        return
    zone_id: str = msg["zone_id"]
    effect_key: str = msg["effect_key"]
    kwargs: dict[str, Any] = {"speed": msg["speed"]} if "speed" in msg else {}
    try:
        updated = await manager.async_save_effect_settings(
            zone_id,
            effect_key,
            apply=msg["apply"],
            context=connection.context(msg),
            **kwargs,
        )
    except KeyError:
        error: tuple[str, str] = (websocket_api.ERR_NOT_FOUND, "Effect not found")
    except ValueError as val_err:
        error = (ERR_INVALID, str(val_err))
    except HomeAssistantError as ha_err:
        error = (websocket_api.ERR_HOME_ASSISTANT_ERROR, str(ha_err))
    else:
        if updated is None:
            connection.send_error(msg["id"], ERR_NOT_LOADED, "ZHA Scenes is not loaded")
            return
        resolved_speed = resolve_effect_speed(
            manager.zones.get(zone_id), effect, HUE_EFFECTS[effect.base]
        )
        connection.send_result(msg["id"], {"speed": resolved_speed})
        return
    connection.send_error(msg["id"], error[0], error[1])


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
        rgb: list[int] = msg["rgb"]
        if existing is not None and existing.xy is not None and _xy_to_rgb(existing.xy) == rgb:
            return (existing.xy, None)
        raw_x, raw_y = color_util.color_RGB_to_xy(rgb[0], rgb[1], rgb[2])
        return ((round(raw_x, _XY_DECIMALS), round(raw_y, _XY_DECIMALS)), None)
    kelvin: int = msg["kelvin"]
    if (
        existing is not None
        and existing.mireds is not None
        and existing.mireds > 0
        and color_util.color_temperature_mired_to_kelvin(existing.mireds) == kelvin
    ):
        return (None, existing.mireds)
    return (None, color_util.color_temperature_kelvin_to_mired(kelvin))


def _custom_effect_target_and_access(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    msg: dict[str, Any],
) -> tuple[ZoneConfig, EffectScene | None] | None:
    """Validate target zone, optional existing custom effect, permissions and capacity."""
    if (zone := _controlled_zone(connection, manager, msg, control=False)) is None:
        return None
    effect_key: str | None = msg.get("effect_key")
    existing: EffectScene | None = None
    if effect_key is not None:
        existing = manager.effects.get(effect_key)
        if existing is None or existing.source is not PaletteSource.CUSTOM:
            connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Effect not found")
            return None
    apply_to_all: bool = msg["apply_to_all_zones"]
    if not _may_modify_library_scene(connection, manager, zone, effect_key) or (
        apply_to_all
        and not all(
            _may_control_zone(connection, manager, other) for other in manager.zones.values()
        )
    ):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            _unauthorized_library_message(connection, manager, zone),
        )
        return None
    if (
        effect_key is None
        and sum(1 for e in manager.effects.values() if e.source is PaletteSource.CUSTOM)
        >= MAX_CUSTOM_EFFECTS
    ):
        connection.send_error(msg["id"], ERR_TOO_MANY, "Scene limit reached. Delete one first.")
        return None
    return zone, existing


def _validate_save_custom_effect(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    msg: dict[str, Any],
) -> tuple[ZoneConfig, EffectScene, bool] | None:
    """Validate `save_custom_effect` input and permissions, replying on error."""
    if (target := _custom_effect_target_and_access(connection, manager, msg)) is None:
        return None
    zone, existing = target
    effect_key: str | None = msg.get("effect_key")
    name = msg["name"].strip()
    if not name:
        connection.send_error(msg["id"], ERR_INVALID, "Give it a name.")
        return None
    check_zones = _name_check_zones(
        manager, zone, effect_key, apply_to_all=msg["apply_to_all_zones"]
    )
    if manager.is_name_taken(name, effect_key, check_zones):
        connection.send_error(msg["id"], ERR_NAME_TAKEN, "A scene with that name already exists")
        return None
    if (
        existing is not None
        and existing.name != name
        and _refuse_in_use(connection, msg, manager, existing.key)
    ) or _refuse_replaces(connection, msg, manager, zone):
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
        vol.Required("type"): f"{DOMAIN}/save_custom_effect",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Optional("effect_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Required("base"): vol.In(EFFECT_KEYS),
        vol.Required("name"): vol.All(str, vol.Length(1, MAX_NAME_LENGTH)),
        vol.Optional("brightness"): vol.All(
            _strict_json_int, vol.Range(_MIN_BRIGHTNESS_PCT, _MAX_BRIGHTNESS_PCT)
        ),
        vol.Required("speed"): _validate_speed,
        vol.Optional("xy"): _validate_xy,
        vol.Optional("rgb"): _RGB_SCHEMA,
        vol.Optional("kelvin"): vol.All(_strict_json_int, vol.Range(_MIN_KELVIN, _MAX_KELVIN)),
        vol.Optional("replaces"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Optional("apply_to_all_zones", default=False): bool,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_save_custom_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Create or edit a custom Hue effect."""
    if (validated := _validate_save_custom_effect(connection, manager, msg)) is None:
        return
    zone, new_effect, is_new = validated
    try:
        await manager.async_save_custom_effect(
            zone.zone_id,
            new_effect,
            add_to_zone=is_new,
            add_to_all_zones=msg["apply_to_all_zones"],
            replaces=msg.get("replaces"),
            context=connection.context(msg),
        )
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
        return
    connection.send_result(msg["id"], {"effect_key": new_effect.key})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/delete_custom_effect",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("effect_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
    }
)
@_with_manager
def websocket_delete_custom_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Delete a custom Hue effect from the library and all zones."""
    if (zone := _controlled_zone(connection, manager, msg, control=False)) is None:
        return
    effect_key: str = msg["effect_key"]
    existing = manager.effects.get(effect_key)
    if existing is None or existing.source is not PaletteSource.CUSTOM:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Effect not found")
        return
    if not _may_modify_library_scene(connection, manager, zone, effect_key):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            _unauthorized_library_message(connection, manager, zone),
        )
        return
    if _refuse_in_use(connection, msg, manager, effect_key):
        return
    manager.async_delete_custom_effect(effect_key, context=connection.context(msg))
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_palette",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Optional("palette_id"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Required("name"): vol.All(str, vol.Length(1, MAX_NAME_LENGTH)),
        vol.Required("colors"): _PALETTE_COLORS_SCHEMA,
        vol.Optional("speed"): _validate_speed,
        vol.Optional("color_temperature"): _COLOR_TEMPERATURE_SCHEMA,
        vol.Optional("replaces"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Optional("apply_to_all_zones", default=False): bool,
    }
)
@_with_manager
def websocket_save_palette(  # noqa: C901, PLR0911
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Create or edit a custom dynamic palette."""
    if (zone := _controlled_zone(connection, manager, msg, control=False)) is None:
        return
    palette_id: str | None = msg.get("palette_id")
    existing: Palette | None = None
    if palette_id is not None:
        existing = manager.palettes.get(palette_id)
        if existing is None or existing.source is not PaletteSource.CUSTOM:
            connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
            return
    apply_to_all: bool = msg["apply_to_all_zones"]
    if not _may_modify_library_scene(connection, manager, zone, palette_id) or (
        apply_to_all
        and not all(
            _may_control_zone(connection, manager, other) for other in manager.zones.values()
        )
    ):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            _unauthorized_library_message(connection, manager, zone),
        )
        return
    if (
        palette_id is None
        and sum(1 for p in manager.palettes.values() if p.source is PaletteSource.CUSTOM)
        >= MAX_CUSTOM_PALETTES
    ):
        connection.send_error(msg["id"], ERR_TOO_MANY, "Scene limit reached. Delete one first.")
        return
    name = msg["name"].strip()
    if not name:
        connection.send_error(msg["id"], ERR_INVALID, "Give it a name.")
        return
    check_zones = _name_check_zones(manager, zone, palette_id, apply_to_all=apply_to_all)
    if manager.is_name_taken(name, palette_id, check_zones):
        connection.send_error(msg["id"], ERR_NAME_TAKEN, "A scene with that name already exists")
        return
    if (
        existing is not None
        and existing.name != name
        and _refuse_in_use(connection, msg, manager, existing.palette_id)
    ):
        return
    if _refuse_replaces(connection, msg, manager, zone):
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
        add_to_zone=(palette_id is None),
        add_to_all_zones=apply_to_all,
        replaces=msg.get("replaces"),
    )
    connection.send_result(msg["id"], {"palette_id": new_palette.palette_id})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/delete_palette",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("palette_id"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
    }
)
@_with_manager
def websocket_delete_palette(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Delete a custom dynamic palette from the library and all zones."""
    if (zone := _controlled_zone(connection, manager, msg, control=False)) is None:
        return
    palette_id: str = msg["palette_id"]
    existing = manager.palettes.get(palette_id)
    if existing is None or existing.source is not PaletteSource.CUSTOM:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return
    if not _may_modify_library_scene(connection, manager, zone, palette_id):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            _unauthorized_library_message(connection, manager, zone),
        )
        return
    if manager.is_scene_in_smart_schedules(palette_id):
        connection.send_error(msg["id"], ERR_SCENE_IN_USE, "This scene is used in a 24hr scene")
        return
    if _refuse_in_use(connection, msg, manager, palette_id):
        return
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
    manager: ZhaScenesManager,
    raw_slots: list[dict[str, Any]],
    transition: int,
) -> tuple[tuple[SmartSceneSlot, ...] | None, str | None]:
    """Validate and convert websocket smart scene slots and transition duration."""
    parsed: list[SmartSceneSlot] = []
    for raw in raw_slots:
        kind = TimeSlotKind(raw["kind"])
        slot_scene_key: str = raw["scene_key"]
        if manager.resolve_scene_kind(None, slot_scene_key) not in _SHARED_SMART_SLOT_KINDS:
            return None, "A 24hr scene can only use static or dynamic scenes."
        if kind is TimeSlotKind.TIME:
            if "hour" not in raw or "minute" not in raw:
                return None, "Every timed slot needs a time."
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
        return None, err
    return slots, None


def _smart_scene_target_and_access(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    msg: dict[str, Any],
) -> tuple[ZoneConfig, SmartSceneSchedule | None] | None:
    """Validate target zone, optional existing custom smart scene, permissions and capacity."""
    if (zone := _controlled_zone(connection, manager, msg, control=False)) is None:
        return None
    scene_key: str | None = msg.get("scene_key")
    existing: SmartSceneSchedule | None = None
    if scene_key is not None and (existing := manager.custom_smart_scenes.get(scene_key)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return None
    apply_to_all: bool = msg["apply_to_all_zones"]
    if not _may_modify_library_scene(connection, manager, zone, scene_key) or (
        apply_to_all
        and not all(
            _may_control_zone(connection, manager, other) for other in manager.zones.values()
        )
    ):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            _unauthorized_library_message(connection, manager, zone),
        )
        return None
    if scene_key is None and len(manager.custom_smart_scenes) >= MAX_CUSTOM_SMART_SCENES:
        connection.send_error(msg["id"], ERR_TOO_MANY, "Scene limit reached. Delete one first.")
        return None
    return zone, existing


def _validate_save_smart_scene(  # noqa: PLR0911
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    msg: dict[str, Any],
) -> SmartSceneSchedule | None:
    """Validate `save_smart_scene` input, replying on error or returning the schedule."""
    if (target := _smart_scene_target_and_access(connection, manager, msg)) is None:
        return None
    zone, existing = target
    if not connection.user.is_admin and _has_unassigned_custom_scene(
        manager, (raw["scene_key"] for raw in msg["slots"])
    ):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            "Only an admin can add this scene",
        )
        return None
    scene_key: str | None = msg.get("scene_key")
    name = msg["name"].strip()
    if not name:
        connection.send_error(msg["id"], ERR_INVALID, "Give it a name.")
        return None
    check_zones = _name_check_zones(
        manager, zone, scene_key, apply_to_all=msg["apply_to_all_zones"]
    )
    if manager.is_name_taken(name, scene_key, check_zones):
        connection.send_error(msg["id"], ERR_NAME_TAKEN, "A scene with that name already exists")
        return None
    if (
        existing is not None
        and existing.name != name
        and _refuse_in_use(connection, msg, manager, existing.key)
    ):
        return None
    if _refuse_replaces(connection, msg, manager, zone):
        return None
    transition: int = msg.get(
        "transition", existing.transition if existing is not None else DEFAULT_SMART_TRANSITION
    )
    slots, slot_err = _parse_ws_smart_slots(manager, msg["slots"], transition)
    if slot_err is not None or slots is None:
        assert slot_err is not None
        connection.send_error(msg["id"], ERR_INVALID, slot_err)
        return None
    return SmartSceneSchedule(
        key=existing.key if existing is not None else f"smart:{ulid_now()}",
        slots=slots,
        transition=transition,
        name=name,
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_smart_scene",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Optional("scene_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Required("name"): vol.All(str, vol.Length(1, MAX_NAME_LENGTH)),
        vol.Required("slots"): _SMART_SLOTS_SCHEMA,
        vol.Optional("transition"): vol.All(_strict_json_int, vol.Range(0, MAX_SMART_TRANSITION)),
        vol.Optional("replaces"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Optional("apply_to_all_zones", default=False): bool,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_save_smart_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Create or edit a custom shared 24-hour smart scene."""
    if (new_schedule := _validate_save_smart_scene(connection, manager, msg)) is None:
        return
    await manager.async_save_custom_smart_scene(
        msg["zone_id"],
        new_schedule,
        add_to_zone=("scene_key" not in msg),
        add_to_all_zones=msg["apply_to_all_zones"],
        replaces=msg.get("replaces"),
    )
    connection.send_result(msg["id"], {"scene_key": new_schedule.key})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/delete_smart_scene",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("scene_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_delete_smart_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Delete a custom shared smart scene from the library and all zones."""
    if (zone := _controlled_zone(connection, manager, msg, control=False)) is None:
        return
    scene_key: str = msg["scene_key"]
    if scene_key not in manager.custom_smart_scenes:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return
    if not _may_modify_library_scene(connection, manager, zone, scene_key):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            _unauthorized_library_message(connection, manager, zone),
        )
        return
    if _refuse_in_use(connection, msg, manager, scene_key):
        return
    await manager.async_delete_custom_smart_scene(scene_key, context=connection.context(msg))
    connection.send_result(msg["id"])


def _register_preview_cleanup(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    zone_id: str,
) -> tuple[tuple[str, str, str], bool]:
    """Ensure closing the websocket restores any active preview snapshot owned by `connection`."""
    sub_key = (DOMAIN, "preview", zone_id)
    registered = sub_key not in connection.subscriptions
    if registered:

        @callback
        def _cleanup_preview(
            _zone_id: str = zone_id,
            _conn: websocket_api.ActiveConnection = connection,
        ) -> None:
            if not hass.is_stopping and manager.has_preview(_zone_id, owner=_conn):
                hass.async_create_task(
                    manager.async_end_preview(_zone_id, restore=True, owner=_conn),
                    f"{DOMAIN} end preview {_zone_id}",
                )

        connection.subscriptions[sub_key] = _cleanup_preview
    return sub_key, registered


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/preview_palette",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("colors"): _PALETTE_COLORS_SCHEMA,
        vol.Optional("color_temperature"): _COLOR_TEMPERATURE_SCHEMA,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_preview_palette(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Preview palette colours live on a zone's lamps."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    colors = _build_palette_colors(msg["colors"])
    color_temperature = _build_color_temperature(msg.get("color_temperature"))
    sub_key, registered = _register_preview_cleanup(hass, connection, manager, zone_id)
    try:
        await manager.async_preview_palette(
            zone_id,
            colors,
            color_temperature=color_temperature,
            owner=connection,
            context=connection.context(msg),
        )
    except HomeAssistantError as err:
        if registered:
            connection.subscriptions.pop(sub_key, None)
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, str(err))
        return
    if sub_key not in connection.subscriptions and manager.has_preview(zone_id, owner=connection):
        await manager.async_end_preview(zone_id, restore=True, owner=connection)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/preview_effect",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("base"): vol.In(EFFECT_KEYS),
        vol.Optional("brightness"): vol.All(
            _strict_json_int, vol.Range(_MIN_BRIGHTNESS_PCT, _MAX_BRIGHTNESS_PCT)
        ),
        vol.Required("speed"): _validate_speed,
        vol.Optional("xy"): _validate_xy,
        vol.Optional("rgb"): _RGB_SCHEMA,
        vol.Optional("kelvin"): vol.All(_strict_json_int, vol.Range(_MIN_KELVIN, _MAX_KELVIN)),
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_preview_effect(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Preview a Hue effect live on a zone's lamps without saving it."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    if (color := _build_effect_color(msg)) is None:
        connection.send_error(msg["id"], ERR_INVALID, "Pick one colour or white temperature.")
        return
    xy, mireds = color
    zone_id = zone.zone_id
    preview = EffectScene(
        key="_preview_effect",
        base=msg["base"],
        xy=xy,
        mireds=mireds,
        brightness=float(msg.get("brightness", HUE_EFFECTS[msg["base"]].default_brightness)),
        speed=float(msg["speed"]),
        name="Preview",
        source=PaletteSource.CUSTOM,
    )
    sub_key, registered = _register_preview_cleanup(hass, connection, manager, zone_id)
    try:
        await manager.async_preview_effect(
            zone_id,
            preview,
            owner=connection,
            context=connection.context(msg),
        )
    except HomeAssistantError as err:
        if registered:
            connection.subscriptions.pop(sub_key, None)
        connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
        return
    if sub_key not in connection.subscriptions and manager.has_preview(zone_id, owner=connection):
        await manager.async_end_preview(zone_id, restore=True, owner=connection)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/end_preview",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("restore"): bool,
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_end_preview(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """End palette or effect preview on a zone, restoring prior scene or lamp state."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    connection.subscriptions.pop((DOMAIN, "preview", zone_id), None)
    await manager.async_end_preview(
        zone_id, restore=msg["restore"], context=connection.context(msg)
    )
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/save_captured_scene",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Optional("scene_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
        vol.Required("name"): vol.All(str, vol.Length(1, MAX_NAME_LENGTH)),
        vol.Optional("replace", default=False): bool,
    }
)
@_with_manager
def websocket_save_captured_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Capture a new saved scene or rename/replace an existing one on a zone."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    scene_key: str | None = msg.get("scene_key")
    existing = (
        next((scene for scene in zone.captured_scenes if scene.key == scene_key), None)
        if scene_key is not None
        else None
    )
    if scene_key is not None and existing is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return
    name = msg["name"].strip()
    if not name or manager.is_name_taken(name, scene_key, [zone]):
        code, text = (
            (ERR_INVALID, "Give it a name.")
            if not name
            else (ERR_NAME_TAKEN, "A scene with that name already exists")
        )
        connection.send_error(msg["id"], code, text)
        return
    if (
        existing is not None
        and existing.name != name
        and _refuse_in_use(connection, msg, manager, existing.key)
    ):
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
        vol.Required("type"): f"{DOMAIN}/delete_captured_scene",
        vol.Required("zone_id"): vol.All(str, vol.Length(1, _MAX_ZONE_ID_LENGTH)),
        vol.Required("scene_key"): vol.All(str, vol.Length(1, _MAX_SCENE_ID_LENGTH)),
    }
)
@websocket_api.async_response
@_with_async_manager
async def websocket_delete_captured_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
) -> None:
    """Delete a saved scene from a zone and best-effort remove it from the lamps."""
    if (zone := _controlled_zone(connection, manager, msg)) is None:
        return
    scene_key: str = msg["scene_key"]
    if not any(candidate.key == scene_key for candidate in zone.captured_scenes):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return
    if manager.is_scene_in_smart_schedules(scene_key, [zone]):
        connection.send_error(msg["id"], ERR_SCENE_IN_USE, "This scene is used in a 24hr scene")
        return
    if _refuse_in_use(connection, msg, manager, scene_key):
        return
    await manager.async_delete_captured_scene(
        zone.zone_id, scene_key, context=connection.context(msg)
    )
    connection.send_result(msg["id"])


@callback
def _refuse_replaces(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
    zone: ZoneConfig,
) -> bool:
    """Reply with an error and return True when `replaces` is not offered or is in use."""
    if (replaces := msg.get("replaces")) is None:
        return False
    if replaces not in zone.offered_keys:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Scene not found")
        return True
    return _refuse_in_use(connection, msg, manager, replaces, zone.zone_id)


@callback
def _refuse_in_use(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ZhaScenesManager,
    key: str,
    zone_id: str | None = None,
) -> bool:
    """Reply that a switch or routine uses scene `key` and return True, or return False."""
    if not (users := scene_users(manager.hass, manager, key, zone_id=zone_id)):
        return False
    label = manager.scene_label(manager.zones.get(msg["zone_id"]), key)
    connection.send_error(msg["id"], ERR_SCENE_IN_USE, f"{users[0]} uses {label}")
    return True


@callback
def _controlled_zone(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    msg: dict[str, Any],
    *,
    control: bool = True,
) -> ZoneConfig | None:
    """Look up `msg['zone_id']` and optionally verify zone control, replying on error."""
    if (zone := manager.zones.get(msg["zone_id"])) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Room not found")
        return None
    if control and not _may_control_zone(connection, manager, zone):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            "You can't control this room",
        )
        return None
    return zone


def _has_unassigned_custom_scene(manager: ZhaScenesManager, keys: Iterable[str]) -> bool:
    """Return whether any key in `keys` is a custom scene offered in zero zones."""
    assigned_palettes = {key for other in manager.zones.values() for key in other.palettes}
    assigned_effects = {key for other in manager.zones.values() for key in other.effects}
    assigned_smart = {key for other in manager.zones.values() for key in other.smart_scenes}
    for key in keys:
        if (
            key not in assigned_palettes
            and (palette := manager.palettes.get(key)) is not None
            and palette.source is PaletteSource.CUSTOM
        ):
            return True
        if (
            key not in assigned_effects
            and (effect := manager.effects.get(key)) is not None
            and effect.source is PaletteSource.CUSTOM
        ):
            return True
        if key not in assigned_smart and key in manager.custom_smart_scenes:
            return True
    return False


def _name_check_zones(
    manager: ZhaScenesManager,
    zone: ZoneConfig,
    key: str | None,
    *,
    apply_to_all: bool,
) -> Iterable[ZoneConfig]:
    """Return the zones whose saved scene names must not collide with `key`."""
    if apply_to_all:
        return manager.zones.values()
    if key is None:
        return [zone]
    return [zone, *(other for other in manager.zones.values() if key in other.offered_keys)]


@callback
def _may_control_zone(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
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


@callback
def _may_modify_library_scene(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    zone: ZoneConfig,
    key: str | None,
) -> bool:
    """Return whether the caller may modify a library scene across all affected zones."""
    if not _may_control_zone(connection, manager, zone):
        return False
    if key is None:
        return True
    using = manager.zones_using_scene(key)
    if not using:
        return connection.user.is_admin
    return all(_may_control_zone(connection, manager, other) for other in using)


@callback
def _unauthorized_library_message(
    connection: websocket_api.ActiveConnection,
    manager: ZhaScenesManager,
    zone: ZoneConfig,
) -> str:
    """Return the single-zone or multi-zone unauthorized error message."""
    if not _may_control_zone(connection, manager, zone):
        return "You can't control this room"
    return "You can't control every room that uses this scene"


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
            if (preserved := existing_xy.get(rgb_tuple)) is not None:
                x, y = preserved
            else:
                raw_x, raw_y = color_util.color_RGB_to_xy(*rgb_tuple)
                x, y = round(raw_x, _XY_DECIMALS), round(raw_y, _XY_DECIMALS)
        colors.append(PaletteColor(x=x, y=y, brightness=float(stop["brightness"])))
    return colors


def _build_color_temperature(
    raw: dict[str, Any] | None, existing: Palette | None = None
) -> ColorTemperature | None:
    """Convert optional `{kelvin, brightness}` payload into `ColorTemperature`."""
    if raw is None:
        return None
    kelvin: int = raw["kelvin"]
    brightness = float(raw["brightness"])
    if (
        existing is not None
        and existing.color_temperature is not None
        and existing.color_temperature.mirek > 0
        and color_util.color_temperature_mired_to_kelvin(existing.color_temperature.mirek) == kelvin
    ):
        mirek = existing.color_temperature.mirek
    else:
        mirek = color_util.color_temperature_kelvin_to_mired(kelvin)
    return ColorTemperature(mirek=mirek, brightness=brightness)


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
def _safe_zone_plugs(manager: ZhaScenesManager, zone: ZoneConfig) -> list[str]:
    """Return the plug entity ids of a zone, falling back to an empty list."""
    try:
        return manager.zone_plugs(zone)
    except HomeAssistantError:
        return []


@callback
def _safe_zone_lamps(manager: ZhaScenesManager, zone: ZoneConfig) -> list[Lamp]:
    """Return all lamps of a zone including unavailable ones, falling back to an empty list."""
    try:
        return manager.zone_lamps(zone, include_unavailable=True)
    except HomeAssistantError:
        return []


def _umbrella_zone_ids(zones_info: list[_ResolvedZone]) -> set[str]:
    """Identify umbrella (Whole House) zones: groups whose lamps strictly contain another room's."""
    ieees_by_zone = {info.zone.zone_id: {lamp.ieee for lamp in info.lamps} for info in zones_info}
    return {
        info.zone.zone_id
        for info in zones_info
        if info.zone.group_id is not None
        and len(ieees_by_zone[info.zone.zone_id]) >= _MIN_UMBRELLA_LAMPS
        and any(
            other_ieees and other_ieees < ieees_by_zone[info.zone.zone_id]
            for other_id, other_ieees in ieees_by_zone.items()
            if other_id != info.zone.zone_id
        )
    }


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
    umbrellas: set[str],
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
    manager: ZhaScenesManager, entities: er.EntityRegistry, devices: dr.DeviceRegistry
) -> list[_ResolvedZone]:
    """Resolve each zone's light entity and lamps, skipping zones without a light."""
    resolved: list[_ResolvedZone] = []
    for zone in manager.zones.values():
        light_entity_id = manager.zone_light_entity_id(zone)
        if light_entity_id is None:
            continue
        lamps = _safe_zone_lamps(manager, zone)
        lamp_areas = {
            lamp.entity_id: _entity_area_id(lamp.entity_id, entities, devices) for lamp in lamps
        }
        resolved.append(_ResolvedZone(zone, light_entity_id, lamps, lamp_areas))
    return resolved


@callback
def _build_config(hass: HomeAssistant, manager: ZhaScenesManager) -> dict[str, Any]:
    """Assemble the `zha_scenes/config` response payload."""
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    areas = ar.async_get(hass)
    floors = fr.async_get(hass)

    resolved = _resolve_zones(manager, entities, devices)
    umbrellas = _umbrella_zone_ids(resolved)

    zones_payload = [
        _zone_payload(
            hass,
            manager,
            info,
            umbrella=info.zone.zone_id in umbrellas,
            entities=entities,
            devices=devices,
            areas=areas,
            floors=floors,
        )
        for info in resolved
    ]
    return {
        "add_dashboard": manager.use_dashboard and not manager.dashboard_added,
        "zones": zones_payload,
    }


@callback
def _zone_payload(
    hass: HomeAssistant,
    manager: ZhaScenesManager,
    info: _ResolvedZone,
    *,
    umbrella: bool,
    entities: er.EntityRegistry,
    devices: dr.DeviceRegistry,
    areas: ar.AreaRegistry,
    floors: fr.FloorRegistry,
) -> dict[str, Any]:
    """Build one zone entry for `zha_scenes/config`."""
    zone = info.zone
    light_entity_id = info.light_entity_id
    lamps = info.lamps
    lamp_areas = info.lamp_areas
    entry = entities.async_get(light_entity_id)
    area_id = _entity_area_id(light_entity_id, entities, devices)
    area = areas.async_get_area(area_id) if area_id is not None else None

    lamp_entries = sorted(
        (
            {
                "entity_id": lamp.entity_id,
                "ieee": lamp.ieee,
                "name": display_name(hass, lamp.entity_id, include_device=True),
                "area_id": lamp_areas[lamp.entity_id],
                "kind": lamp.kind.value,
                "signify": lamp.signify,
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
        plug
        for plug_zone in (manager.zones.values() if umbrella else [zone])
        for plug in _safe_zone_plugs(manager, plug_zone)
    )

    return {
        "zone_id": zone.zone_id,
        "unique_id": zone.unique_id,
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
        "has_dynamic": any(lamp.kind is LampKind.DYNAMIC for lamp in lamps),
        "has_signify": any(lamp.signify for lamp in lamps),
        "lamps": lamp_entries,
        "plugs": [
            {"entity_id": plug, "name": display_name(hass, plug, include_device=True)}
            for plug in plug_ids
        ],
        "scenes": scenes_payload,
    }


@callback
def _subscribe_payload(manager: ZhaScenesManager, *, is_admin: bool) -> dict[str, Any]:
    """Assemble the live event payload for `zha_scenes/subscribe`."""
    layouts: dict[str, dict[str, list[str]]] = {}
    for zone_id, layout in manager.dashboard_layouts.items():
        if (zone := manager.zones.get(zone_id)) is None:
            continue
        valid_keys = {scene.key for scene in manager.zone_ordered_scenes(zone)}
        if (cleaned := sanitize_scene_layout(layout, valid_keys)) is not None:
            layouts[zone_id] = cleaned

    smart_slots: dict[str, dict[str, dict[str, Any]]] = {}
    for zone_id, zone in manager.zones.items():
        zone_slots: dict[str, dict[str, Any]] = {}
        for smart_key in zone.smart_scenes:
            if smart_key not in SMART_SCENES and smart_key not in manager.custom_smart_scenes:
                continue
            slot_key, slot_label = manager.smart_scene_current_slot(zone, smart_key)
            rgb_colors, _ = _smart_slot_swatch(manager, zone, slot_key)
            zone_slots[smart_key] = {
                "slot_key": slot_key,
                "slot_label": slot_label,
                "rgb_colors": rgb_colors,
            }
        if zone_slots:
            smart_slots[zone_id] = zone_slots

    entities = er.async_get(manager.hass)
    zone_scenes = {
        zone_id: [
            _scene_payload(manager, zone, scene, entities)
            for scene in manager.zone_ordered_scenes(zone)
        ]
        for zone_id, zone in manager.zones.items()
    }
    automations = [
        _automation_subscribe_entry(manager, entities, item, is_admin=is_admin)
        for item in manager.dashboard_automations
    ]

    resolved = _resolve_zones(manager, entities, dr.async_get(manager.hass))
    umbrellas = _umbrella_zone_ids(resolved)
    stored_order = [zone_id for zone_id in manager.room_order if zone_id in manager.zones]
    room_order = list(
        dict.fromkeys(
            (
                *stored_order,
                *_default_room_order(
                    manager.hass,
                    resolved,
                    umbrellas,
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
            "zone_ids": list(dict.fromkeys((*switch.zone_ids, *umbrellas))),
            "scenes": [
                None
                if scene is None
                else {
                    "zone_id": scene[0],
                    "key": scene[1],
                    "name": manager.scene_label(manager.zones.get(scene[0]), scene[1]),
                }
                for scene in switch.scenes
            ],
        }
        if is_admin:
            entry["config_id"] = _automation_config_id(manager.hass, entities, switch.entity_id)
        switches.append(entry)

    return {
        "layouts": layouts,
        "room_order": room_order,
        "smart_slots": smart_slots,
        "zone_scenes": zone_scenes,
        "automations": automations,
        "switches": switches,
        "default_scenes": manager.default_zone_scenes(),
    }


def _automation_subscribe_entry(
    manager: ZhaScenesManager,
    entities: er.EntityRegistry,
    item: dict[str, Any],
    *,
    is_admin: bool,
) -> dict[str, Any]:
    """Build one serialized automation entry for the live dashboard subscribe payload."""
    entry: dict[str, Any] = {
        "entity_id": item["entity_id"],
        "controls": list(item["controls"]),
    }
    if is_admin:
        entry["config_id"] = _automation_config_id(manager.hass, entities, item["entity_id"])
    return entry


def _automation_config_id(
    hass: HomeAssistant, entities: er.EntityRegistry, entity_id: str
) -> str | None:
    """Return the UI editor config id for a linked automation or script, or None."""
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


def _entity_area_id(
    entity_id: str, entities: er.EntityRegistry, devices: dr.DeviceRegistry
) -> str | None:
    """Resolve an entity's area id from the entity registry entry or its device."""
    entry = entities.async_get(entity_id)
    if entry is None:
        return None
    if entry.area_id is not None:
        return entry.area_id
    if entry.device_id is not None and (device := devices.async_get(entry.device_id)) is not None:
        return device.area_id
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
    manager: ZhaScenesManager, zone: ZoneConfig | None, kind: SceneKind, key: str
) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for any non-smart scene."""
    if kind is SceneKind.STANDARD and (standard := STANDARD_SCENES.get(key)) is not None:
        rgb = (
            _xy_to_rgb(standard.xy) if standard.xy is not None else _mireds_to_rgb(standard.mireds)
        )
        return [rgb], [_clamp_brightness(standard.brightness)]
    if kind is SceneKind.PALETTE and (palette := manager.palettes.get(key)) is not None:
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
    if kind is SceneKind.EFFECT and (effect := manager.effects.get(key)) is not None:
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
    manager: ZhaScenesManager, zone: ZoneConfig | None, slot_key: str | None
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
    """Attach palette source, speed, xy stops, optional CT, and category to a payload."""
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
    if palette.source is PaletteSource.BUILTIN and palette.category:
        payload["category"] = palette.category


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


def _scene_entry(
    manager: ZhaScenesManager,
    zone: ZoneConfig | None,
    kind: SceneKind,
    key: str,
    name: str,
) -> dict[str, Any]:
    """Build scene metadata shared by `zha_scenes/config`, `subscribe` and `library`."""
    payload: dict[str, Any] = {
        "key": key,
        "kind": kind.value,
        "name": name,
        "icon": _scene_icon(kind, key),
    }
    if kind is SceneKind.SMART:
        slot_key, slot_label = manager.smart_scene_current_slot(zone, key)
        rgb_colors, brightness = _smart_slot_swatch(manager, zone, slot_key)
        payload["rgb_colors"] = rgb_colors
        payload["brightness"] = brightness
        payload["slot_key"] = slot_key
        payload["slot_label"] = slot_label
        payload["source"] = "custom" if key in manager.custom_smart_scenes else "builtin"
        if (schedule := manager.resolve_smart_schedule(zone, key)) is not None:
            payload["transition"] = schedule.transition
            payload["slots"] = [_serialize_smart_slot(slot) for slot in schedule.slots]
        return payload

    rgb_colors, brightness = _non_smart_swatch(manager, zone, kind, key)
    payload["rgb_colors"] = rgb_colors
    payload["brightness"] = brightness
    if kind is SceneKind.STANDARD and (standard := STANDARD_SCENES.get(key)) is not None:
        if standard.xy is not None:
            payload["xy_colors"] = [[standard.xy[0], standard.xy[1]]]
        if (ct := _serialize_color_temperature(standard.mireds, standard.brightness)) is not None:
            payload["color_temperature"] = ct
    elif kind is SceneKind.EFFECT and (effect := manager.effects.get(key)) is not None:
        _add_effect_metadata(payload, zone, effect)
    elif kind is SceneKind.PALETTE and (palette := manager.palettes.get(key)) is not None:
        _add_palette_metadata(payload, palette)
    return payload


@callback
def _build_library(manager: ZhaScenesManager, zone: ZoneConfig | None) -> dict[str, Any]:
    """Assemble the `zha_scenes/library` response payload."""
    return {
        "palette_categories": list(PALETTE_CATEGORIES),
        "effect_categories": [
            {"key": key, "name": name, "effects": list(effects)}
            for key, name, effects in EFFECT_CATEGORIES
        ],
        "scenes": [
            _scene_entry(manager, zone, kind, key, label)
            for kind, key, label in manager.available_scene_options()
        ],
    }


def _scene_payload(
    manager: ZhaScenesManager,
    zone: ZoneConfig,
    scene: OfferedScene,
    entities: er.EntityRegistry,
) -> dict[str, Any]:
    """Build one scene entry for `zha_scenes/config` and `subscribe`."""
    payload = _scene_entry(manager, zone, scene.kind, scene.key, scene.label)
    payload["scene_entity_id"] = entities.async_get_entity_id(
        "scene", DOMAIN, f"{zone.unique_id}_{scene.key}"
    )
    return payload
