"""Dashboard backend: static frontend scripts and websocket API for ZHA Scenes."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
import functools
import hashlib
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
import probatio as vol

from .builtin import HUE_EFFECTS, SMART_SCENES, STANDARD_SCENES
from .const import (
    DOMAIN,
    SIGNAL_DASHBOARD_UPDATED,
    SIGNAL_LIBRARY_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
)
from .models import Lamp, LampKind, SceneKind, ZoneConfig
from .smart_scenes import ALLOWED_SMART_SLOT_KINDS

if TYPE_CHECKING:
    from .manager import OfferedScene, ZhaScenesManager

ERR_NOT_LOADED = "not_loaded"
ERR_UNKNOWN_SCENE = "unknown_scene"
ERR_TOO_MANY = "too_many"

MAX_LAYOUTS = 500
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
_DEFAULT_WARM_MIREDS = 370
_MIN_UMBRELLA_LAMPS = 2
_MIN_UMBRELLA_AREAS = 2
_MAX_ZONE_ID_LENGTH = 255
_MAX_SCENE_ID_LENGTH = 128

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
        vol.Optional("more"): SCENE_IDS,
    },
)

type _Handler = Callable[
    [HomeAssistant, websocket_api.ActiveConnection, dict[str, Any], ZhaScenesManager],
    None,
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
        websocket_subscribe,
        websocket_claim_dashboard,
        websocket_set_scenes,
    ):
        websocket_api.async_register_command(hass, command)
    hass.data[DATA_URL] = url


@callback
def async_add_script(hass: HomeAssistant) -> Callable[[], None]:
    """Add the dashboard loader module to every frontend page and return its removal callback."""
    url = hass.data[DATA_URL]
    add_extra_js_url(hass, url)
    return lambda: remove_extra_js_url(hass, url)


def sanitize_scene_layout(
    value: object, valid_keys: Collection[str] | None = None
) -> dict[str, list[str]] | None:
    """
    Validate and normalize a zone scene layout (`{order, hidden, more?}`).

    Deduplicates keys while preserving order, drops keys not in `valid_keys` when supplied,
    omits `"more"` unless explicitly saved as a list, and places `"more"` keys at the end of
    `"order"`. Returns None when `value` is malformed.
    """
    if not isinstance(value, dict):
        return None
    raw_order = value.get("order")
    raw_hidden = value.get("hidden")
    if not isinstance(raw_order, list) or not isinstance(raw_hidden, list):
        return None

    def _clean(items: list[object]) -> list[str]:
        return list(
            dict.fromkeys(
                item
                for item in items
                if isinstance(item, str) and item and (valid_keys is None or item in valid_keys)
            )
        )

    order = _clean(raw_order)
    hidden = _clean(raw_hidden)
    raw_more = value.get("more")
    if not isinstance(raw_more, list):
        return {"order": order, "hidden": hidden}
    behind = _clean(raw_more)
    return {
        "order": [*(key for key in order if key not in behind), *behind],
        "hidden": hidden,
        "more": behind,
    }


def parse_dashboard_store(
    raw: object, valid_zone_ids: Collection[str]
) -> tuple[bool, dict[str, dict[str, list[str]]]]:
    """Parse stored dashboard settings, pruning deleted zones and malformed layouts."""
    if not isinstance(raw, dict):
        return False, {}
    added = raw.get("added") is True
    raw_layouts = raw.get("layouts")
    layouts: dict[str, dict[str, list[str]]] = {}
    if isinstance(raw_layouts, dict):
        for zone_id, value in raw_layouts.items():
            if len(layouts) >= MAX_LAYOUTS:
                break
            if not isinstance(zone_id, str) or zone_id not in valid_zone_ids:
                continue
            if (cleaned := sanitize_scene_layout(value)) is not None:
                layouts[zone_id] = cleaned
    return added, layouts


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
            websocket_api.event_message(self._msg_id, _subscribe_payload(manager))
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
    zone_id: str = msg["zone_id"]
    if (zone := manager.zones.get(zone_id)) is None:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "Unknown zone")
        return
    if not _may_control_zone(connection, manager, zone):
        connection.send_error(
            msg["id"],
            websocket_api.ERR_UNAUTHORIZED,
            "You cannot control this zone's lights",
        )
        return
    raw_scenes: dict[str, list[str]] | None = msg["scenes"]
    valid_keys = {scene.key for scene in manager.zone_ordered_scenes(zone)}
    if raw_scenes is not None and any(
        scene_id not in valid_keys
        for scene_id in (
            *raw_scenes["order"],
            *raw_scenes["hidden"],
            *raw_scenes.get("more", ()),
        )
    ):
        connection.send_error(msg["id"], ERR_UNKNOWN_SCENE, "Unknown scene for this zone")
        return
    if (
        raw_scenes is not None
        and zone_id not in manager.dashboard_layouts
        and len(manager.dashboard_layouts) >= MAX_LAYOUTS
    ):
        connection.send_error(msg["id"], ERR_TOO_MANY, "Too many zone layouts stored")
        return
    normalized = None if raw_scenes is None else sanitize_scene_layout(raw_scenes, valid_keys)
    manager.set_dashboard_layout(zone_id, normalized)
    connection.send_result(msg["id"])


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
def _safe_zone_lamps(manager: ZhaScenesManager, zone: ZoneConfig) -> list[Lamp]:
    """Return all lamps of a zone including unavailable ones, falling back to an empty list."""
    try:
        return manager.zone_lamps(zone, include_unavailable=True)
    except HomeAssistantError:
        return []


def _umbrella_zone_ids(zones_info: list[_ResolvedZone]) -> set[str]:
    """
    Identify umbrella group zones.

    A zone is an umbrella iff it is a group (`group_id is not None`) with at least 2 member lamps
    and either its lamps span at least 2 distinct non-None areas OR another configured zone's
    non-empty lamp IEEE set is a strict subset of its lamp IEEE set.
    """
    ieees_by_zone = {info.zone.zone_id: {lamp.ieee for lamp in info.lamps} for info in zones_info}
    umbrellas: set[str] = set()
    for info in zones_info:
        zone = info.zone
        if zone.group_id is None:
            continue
        lamp_ieees = ieees_by_zone[zone.zone_id]
        if len(lamp_ieees) < _MIN_UMBRELLA_LAMPS:
            continue
        distinct_areas = {
            area_id
            for lamp in info.lamps
            if (area_id := info.lamp_areas.get(lamp.entity_id)) is not None
        }
        if len(distinct_areas) >= _MIN_UMBRELLA_AREAS or any(
            other_ieees and other_ieees < lamp_ieees
            for other_id, other_ieees in ieees_by_zone.items()
            if other_id != zone.zone_id
        ):
            umbrellas.add(zone.zone_id)
    return umbrellas


@callback
def _build_config(hass: HomeAssistant, manager: ZhaScenesManager) -> dict[str, Any]:
    """Assemble the `zha_scenes/config` response payload."""
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    areas = ar.async_get(hass)
    floors = fr.async_get(hass)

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
    device = devices.async_get(entry.device_id) if entry and entry.device_id else None
    area_id = _entity_area_id(light_entity_id, entities, devices)
    area = areas.async_get_area(area_id) if area_id is not None else None
    floor = (
        floors.async_get_floor(area.floor_id)
        if area is not None and area.floor_id is not None
        else None
    )

    lamp_entries = sorted(
        (
            {
                "entity_id": lamp.entity_id,
                "ieee": lamp.ieee,
                "name": _lamp_name(hass, lamp, entities, devices),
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

    return {
        "zone_id": zone.zone_id,
        "unique_id": zone.unique_id,
        "is_group": zone.group_id is not None,
        "umbrella": umbrella,
        "name": _zone_name(hass, light_entity_id, entry, device),
        "icon": _zone_icon(hass, zone, light_entity_id, entry, umbrella=umbrella),
        "light_entity_id": light_entity_id,
        "select_entity_id": entities.async_get_entity_id("select", DOMAIN, zone.unique_id),
        "dynamic_switch_entity_id": entities.async_get_entity_id(
            "switch", DOMAIN, f"{zone.unique_id}_dynamic"
        ),
        "area_id": area_id,
        "area_name": area.name if area is not None else None,
        "area_icon": area.icon if area is not None else None,
        "floor_level": floor.level if floor is not None else None,
        "has_color": any(lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR) for lamp in lamps)
        if lamps
        else True,
        "has_dynamic": any(lamp.kind is LampKind.DYNAMIC for lamp in lamps),
        "has_signify": any(lamp.signify for lamp in lamps),
        "lamps": lamp_entries,
        "scenes": scenes_payload,
    }


@callback
def _subscribe_payload(manager: ZhaScenesManager) -> dict[str, Any]:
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
            if smart_key not in SMART_SCENES:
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

    return {"layouts": layouts, "smart_slots": smart_slots}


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


def _zone_name(
    hass: HomeAssistant,
    light_entity_id: str,
    entry: er.RegistryEntry | None,
    device: dr.AnyDeviceEntry | None,
) -> str:
    """Return the display name of a zone from its light state, entity entry or device."""
    if (state := hass.states.get(light_entity_id)) is not None:
        friendly = state.attributes.get("friendly_name")
        if isinstance(friendly, str) and friendly:
            return friendly
    if entry is not None:
        if entry.name:
            return entry.name
        if entry.original_name:
            return entry.original_name
    if device is not None:
        if device.name_by_user:
            return device.name_by_user
        if device.name:
            return device.name
    return light_entity_id


def _lamp_name(
    hass: HomeAssistant,
    lamp: Lamp,
    entities: er.EntityRegistry,
    devices: dr.DeviceRegistry,
) -> str:
    """Return the display name of a member lamp."""
    entry = entities.async_get(lamp.entity_id)
    device = devices.async_get(entry.device_id) if entry and entry.device_id else None
    return _zone_name(hass, lamp.entity_id, entry, device)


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


def _scene_icon(kind: SceneKind, key: str) -> str:
    """Return the MDI icon for a scene by kind and key."""
    if kind is SceneKind.SMART:
        return _SMART_ICONS.get(key, _KIND_DEFAULT_ICONS[kind])
    if kind is SceneKind.STANDARD:
        return _STANDARD_ICONS.get(key, _KIND_DEFAULT_ICONS[kind])
    if kind is SceneKind.EFFECT:
        return _EFFECT_ICONS.get(key, _KIND_DEFAULT_ICONS[kind])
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
    manager: ZhaScenesManager, zone: ZoneConfig, kind: SceneKind, key: str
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
    if kind is SceneKind.EFFECT and (effect := HUE_EFFECTS.get(key)) is not None:
        rgb_colors = [
            _xy_to_rgb(chip.xy)
            if chip.xy is not None
            else _mireds_to_rgb(chip.mireds or _DEFAULT_WARM_MIREDS)
            for chip in effect.chips
        ]
        if rgb_colors:
            pct = _clamp_brightness(effect.default_brightness)
            return rgb_colors, [pct] * len(rgb_colors)
    if kind is SceneKind.SAVED:
        return _saved_scene_swatch(zone, key)
    return _default_swatch()


def _smart_slot_swatch(
    manager: ZhaScenesManager, zone: ZoneConfig, slot_key: str | None
) -> tuple[list[list[int]], list[int]]:
    """Compute RGB swatches and brightness percentages for a smart scene's active slot."""
    if slot_key is None:
        return _default_swatch()
    slot_kind = manager.resolve_scene_kind(zone, slot_key)
    if slot_kind not in ALLOWED_SMART_SLOT_KINDS:
        return _default_swatch()
    return _non_smart_swatch(manager, zone, slot_kind, slot_key)


def _scene_payload(
    manager: ZhaScenesManager,
    zone: ZoneConfig,
    scene: OfferedScene,
    entities: er.EntityRegistry,
) -> dict[str, Any]:
    """Build one scene entry for `zha_scenes/config`."""
    payload: dict[str, Any] = {
        "key": scene.key,
        "kind": scene.kind.value,
        "name": scene.label,
        "icon": _scene_icon(scene.kind, scene.key),
        "scene_entity_id": entities.async_get_entity_id(
            "scene", DOMAIN, f"{zone.unique_id}_{scene.key}"
        ),
    }
    if scene.kind is SceneKind.SMART:
        slot_key, slot_label = manager.smart_scene_current_slot(zone, scene.key)
        rgb_colors, brightness = _smart_slot_swatch(manager, zone, slot_key)
        payload["rgb_colors"] = rgb_colors
        payload["brightness"] = brightness
        payload["slot_key"] = slot_key
        payload["slot_label"] = slot_label
        return payload

    rgb_colors, brightness = _non_smart_swatch(manager, zone, scene.kind, scene.key)
    payload["rgb_colors"] = rgb_colors
    payload["brightness"] = brightness
    if scene.kind is SceneKind.EFFECT and (effect := HUE_EFFECTS.get(scene.key)) is not None:
        payload["chips"] = len(effect.chips)
    elif (
        scene.kind is SceneKind.PALETTE and (palette := manager.palettes.get(scene.key)) is not None
    ):
        payload["source"] = palette.source.value
        payload["speed"] = palette.speed
    return payload
