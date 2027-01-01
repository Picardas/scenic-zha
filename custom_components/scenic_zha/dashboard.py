"""Dashboard backend: static frontend scripts and core websocket API for Scenic-ZHA."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
import functools
import hashlib
import logging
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
from homeassistant.util.hass_dict import HassKey
import probatio

from .const import (
    CONF_RECOLOUR_LIGHT_CARDS,
    CONF_REDIRECT_OVERVIEW_LIGHTS,
    DOMAIN,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
)
from .dashboard_editor import EDITOR_WS_COMMANDS
from .dashboard_payloads import (
    build_config,
    build_library,
    current_room_automation_ids,
    safe_zone_lamps,
    subscribe_payload,
)
from .dashboard_store import (
    MAX_AUTOMATION_ORDER,
    MAX_LAYOUTS,
    is_accessory_entity_id,
    is_routine_entity_id,
    sanitize_scene_layout,
)
from .dashboard_ws import (
    BRIGHTNESS_SCHEMA,
    EFFECT_COLOR_FIELDS,
    ERR_INVALID,
    ERR_TOO_MANY,
    ERR_UNKNOWN_SCENE,
    SCENE_ID_SCHEMA,
    SCENE_IDS,
    SCENE_LAYOUT,
    ZONE_ID_SCHEMA,
    async_send_or_ha_error,
    build_effect_color,
    get_loaded_manager,
    refuse_in_use,
    validate_speed,
    with_async_manager,
    with_manager,
    zone_or_error,
)
from .models import EFFECT_KEYS, ZoneConfig

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

FRONTEND = Path(__file__).parent / "frontend"
SCRIPT = FRONTEND / "scenic-zha.js"
URL = f"/{DOMAIN}/scenic-zha.js"
LOADER = FRONTEND / "scenic-zha-loader.js"
LOADER_URL = f"/{DOMAIN}/scenic-zha-loader.js"
DATA_URL: HassKey[str] = HassKey(f"{DOMAIN}_dashboard_url")
DATA_SUBSCRIBE_CACHE: HassKey[_SubscribeCache] = HassKey(f"{DOMAIN}_subscribe_cache")
_DASHBOARD_STRATEGY = "custom:scenic-zha"

_HASH_LENGTH = 8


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
        *EDITOR_WS_COMMANDS,
    ):
        websocket_api.async_register_command(hass, command)
    hass.data[DATA_URL] = url


@callback
def async_add_script(hass: HomeAssistant) -> Callable[[], None]:
    """Add the dashboard loader module to every frontend page and return its removal callback."""
    url = hass.data[DATA_URL]
    add_extra_js_url(hass, url)
    return lambda: remove_extra_js_url(hass, url)


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/config"})
@with_manager
def websocket_config(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Return dashboard configuration: auto-add flag, zones, lamps and scenes."""
    manager.dashboard_state.schedule_scene_images_refresh()
    connection.send_result(msg["id"], build_config(hass, manager))


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/library",
        probatio.Optional("zone_id"): ZONE_ID_SCHEMA,
    }
)
@with_manager
def websocket_library(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Return the selectable scene library with swatches and kind-specific metadata."""
    manager.dashboard_state.schedule_scene_images_refresh()
    zone: ZoneConfig | None = None
    if (zone_id := msg.get("zone_id")) is not None and (zone := manager.zones.get(zone_id)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown zone")
        return
    connection.send_result(msg["id"], build_library(manager, zone))


class _SubscribeCache:
    """Shared epoch-keyed `scenic_zha/subscribe` payload cache for one Home Assistant instance."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Attach shared invalidation listeners for active dashboard subscriptions."""
        self._hass = hass
        self._count = 0
        self._epoch = 0
        self._key: tuple[int, int] | None = None
        self._manager_ref: weakref.ReferenceType[ScenicZhaManager] | None = None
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
        key = (manager.subscribe_cache_token, self._epoch)
        if key != self._key or self._manager_ref is None or self._manager_ref() is not manager:
            self._payloads.clear()
            self._key = key
            self._manager_ref = weakref.ref(manager)
        if is_admin not in self._payloads:
            self._payloads[is_admin] = subscribe_payload(manager, is_admin=is_admin)
        return self._payloads[is_admin]

    @callback
    def acquire(self) -> None:
        """Register one active subscriber."""
        self._count += 1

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
        if (current := get_loaded_manager(self._hass)) is not None:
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
        if (current := get_loaded_manager(self._hass)) is not None:
            self.send(current)

    @callback
    def _rebind_and_send(self) -> None:
        """Rebind zone slot listeners and boundary timer, then schedule a send."""
        if (current := get_loaded_manager(self._hass)) is not None:
            self._bind_slots(current)
            self._schedule_boundary(current)
            self._send_current()

    @callback
    def _handle_entry_changed(self, _change: ConfigEntryChange, entry: ConfigEntry) -> None:
        """Invalidate cache and resend when the loaded config entry changes."""
        if entry.domain == DOMAIN and entry.state is ConfigEntryState.LOADED:
            if self._cache is not None:
                self._cache.invalidate()
            self._rebind_and_send()


@websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/subscribe"})
@with_manager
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


_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class _LovelaceCompatState:
    """Tracks whether inspecting Home Assistant Lovelace dashboard internals has degraded."""

    degraded: bool = False


_lovelace_compat = _LovelaceCompatState()
_lovelace_compat_listeners: list[Callable[[], None]] = []


def add_lovelace_compat_listener(cb: Callable[[], None]) -> Callable[[], None]:
    """Subscribe `cb` to Lovelace degradation transitions; return idempotent unsubscribe."""
    _lovelace_compat_listeners.append(cb)
    removed = False

    def _unsub() -> None:
        nonlocal removed
        if removed:
            return
        removed = True
        with suppress(ValueError):
            _lovelace_compat_listeners.remove(cb)

    return _unsub


@functools.cache
def _warn_lovelace_changed(reason: str) -> None:
    """Log once per reason that Home Assistant's Lovelace data shape changed."""
    was_degraded = _lovelace_compat.degraded
    _lovelace_compat.degraded = True
    _LOGGER.warning(
        "Can't inspect Home Assistant's Lovelace dashboards (%s): dashboard lookup degraded "
        "until Scenic-ZHA is updated",
        reason,
    )
    if not was_degraded:
        for listener in tuple(_lovelace_compat_listeners):
            listener()


def lovelace_compat_degraded() -> bool:
    """Return whether Lovelace `LOVELACE_DATA` inspection has degraded."""
    return _lovelace_compat.degraded


def reset_lovelace_compat() -> None:
    """Reset Lovelace compatibility degradation state and warning cache (for tests)."""
    _lovelace_compat.degraded = False
    _lovelace_compat_listeners.clear()
    _warn_lovelace_changed.cache_clear()


async def async_dashboard_path(hass: HomeAssistant) -> str | None:
    """Return the URL path of the first storage dashboard using the Scenic-ZHA strategy."""
    if (lovelace := hass.data.get(LOVELACE_DATA)) is None:
        return None
    dashboards = getattr(lovelace, "dashboards", None)
    if not isinstance(dashboards, Mapping):
        _warn_lovelace_changed("missing dashboards mapping")
        return None
    for url_path, dash in dashboards.items():
        if not isinstance(url_path, str):
            continue
        async_load = getattr(dash, "async_load", None)
        if not callable(async_load):
            _warn_lovelace_changed("dashboard missing async_load")
            continue
        try:
            config = await async_load(force=False)
        except HomeAssistantError, AttributeError, TypeError:
            continue
        if not isinstance(config, Mapping):
            continue
        strategy = config.get("strategy")
        if isinstance(strategy, Mapping) and strategy.get("type") == _DASHBOARD_STRATEGY:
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
@with_async_manager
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
            for candidate in hass.config_entries.async_loaded_entries(DOMAIN)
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
@with_manager
def websocket_claim_dashboard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Claim (or release) the one-time auto-dashboard creation lock."""
    connection.send_result(
        msg["id"], {"claimed": manager.dashboard_state.claim(release=msg["release"])}
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_scenes",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("scenes"): SCENE_LAYOUT,
    }
)
@websocket_api.require_admin
@with_manager
def websocket_set_scenes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Save a zone's dashboard scene layout."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return
    zone_id = zone.zone_id
    raw_scenes: dict[str, list[str]] = msg["scenes"]
    valid_keys = {scene.key for scene in manager.zone_ordered_scenes(zone)}
    if any(scene_id not in valid_keys for scene_id in raw_scenes["order"]):
        connection.send_error(msg["id"], ERR_UNKNOWN_SCENE, "Unknown scene for this zone")
        return
    layouts = manager.dashboard_state.layouts
    if zone_id not in layouts and len(layouts) >= MAX_LAYOUTS:
        connection.send_error(msg["id"], ERR_TOO_MANY, "Too many saved layouts")
        return
    normalized = sanitize_scene_layout(raw_scenes, valid_keys)
    manager.dashboard_state.set_layout(zone_id, normalized)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_room_order",
        probatio.Required("order"): probatio.All(
            list,
            probatio.Length(max=MAX_LAYOUTS),
            [ZONE_ID_SCHEMA],
        ),
    }
)
@websocket_api.require_admin
@with_manager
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
    manager.dashboard_state.set_room_order(msg["order"])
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
@with_manager
def websocket_set_automation_order(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Merge a reordered routine slice into the shared automation order."""
    if not _verify_entities_exist(hass, connection, msg, msg["order"], "Unknown automation"):
        return
    baseline = current_room_automation_ids(manager)
    manager.dashboard_state.set_automation_order(msg["order"], baseline=baseline)
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_zone_accessory_order",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("order"): _order_list_schema(_valid_accessory_entity_id),
    }
)
@websocket_api.require_admin
@with_manager
def websocket_set_zone_accessory_order(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Save a room's accessory order."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return
    if not _verify_entities_exist(hass, connection, msg, msg["order"], "Unknown accessory"):
        return
    accessory_orders = manager.dashboard_state.zone_accessory_orders
    if (
        msg["order"]
        and zone.zone_id not in accessory_orders
        and len(accessory_orders) >= MAX_LAYOUTS
    ):
        connection.send_error(msg["id"], ERR_TOO_MANY, "Too many saved layouts")
        return
    manager.dashboard_state.set_zone_accessory_order(zone.zone_id, msg["order"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_zone_scenes",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("scenes"): SCENE_IDS,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
@with_async_manager
async def websocket_set_zone_scenes(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Replace the library scenes offered by a zone, syncing entities, layout and lamps."""
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return
    chosen = list(dict.fromkeys(msg["scenes"]))
    if any(not manager.is_library_key(key) for key in chosen):
        connection.send_error(msg["id"], ERR_UNKNOWN_SCENE, "Scene not found")
        return
    removed_keys = zone.offered_keys - set(chosen)
    if any(
        refuse_in_use(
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
    await manager.editor.async_set_zone_scenes(
        zone.zone_id, chosen, context=connection.context(msg)
    )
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
    candidates.extend(lamp.entity_id for lamp in safe_zone_lamps(manager, zone))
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
    if (zone := zone_or_error(connection, manager, msg)) is None:
        return None
    if not _may_control_zone(connection, manager, zone):
        connection.send_error(
            msg["id"], websocket_api.ERR_UNAUTHORIZED, "You can't control this room"
        )
        return None
    if not _may_control_lamp(connection, msg):
        return None
    return zone


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/start_lamp_scene",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("entity_id"): ZONE_ID_SCHEMA,
        probatio.Required("scene_key"): SCENE_ID_SCHEMA,
    }
)
@websocket_api.async_response
@with_async_manager
async def websocket_start_lamp_scene(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    manager: ScenicZhaManager,
) -> None:
    """Start a scene on one light of a room as its Own Scene."""
    if (zone := _lamp_scene_target(connection, manager, msg)) is None:
        return
    await async_send_or_ha_error(
        connection,
        msg,
        manager.lamp_controller.async_start_lamp_scene(
            zone.zone_id, msg["entity_id"], msg["scene_key"], context=connection.context(msg)
        ),
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/set_playing",
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("entity_id"): ZONE_ID_SCHEMA,
        probatio.Required("playing"): bool,
    }
)
@websocket_api.async_response
@with_async_manager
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
        own_zone_id = manager.lamp_controller.lamp_scene_zone_id(zone.zone_id, msg["entity_id"])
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
        probatio.Required("zone_id"): ZONE_ID_SCHEMA,
        probatio.Required("entity_id"): ZONE_ID_SCHEMA,
        probatio.Required("base"): probatio.Any(None, probatio.In(EFFECT_KEYS)),
        probatio.Optional("speed"): validate_speed,
        probatio.Optional("brightness"): BRIGHTNESS_SCHEMA,
        **EFFECT_COLOR_FIELDS,
    }
)
@websocket_api.async_response
@with_async_manager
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
        if (color := build_effect_color(msg)) is None:
            connection.send_error(msg["id"], ERR_INVALID, "Pick one colour or white temperature.")
            return
        xy, mireds = color
    await async_send_or_ha_error(
        connection,
        msg,
        manager.lamp_controller.async_set_lamp_effect(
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
        probatio.Required("entity_id"): ZONE_ID_SCHEMA,
    }
)
@with_manager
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
        probatio.Required("entity_id"): ZONE_ID_SCHEMA,
    }
)
@websocket_api.async_response
@with_async_manager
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
