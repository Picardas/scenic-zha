"""Dashboard persistence state, scene-image scanning, and registry/routine listeners."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
import time
from typing import Any, Final

from homeassistant.components.automation import EVENT_AUTOMATION_RELOADED
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.const import ATTR_RESTORED, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import (
    CALLBACK_TYPE,
    CoreState,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers import (
    area_registry as ar,
    device_registry as dr,
    entity_registry as er,
    floor_registry as fr,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import TrackStates, async_track_state_change_filtered

from .const import DOMAIN, SIGNAL_DASHBOARD_UPDATED
from .dashboard_store import (
    append_to_layout,
    drop_from_layout,
    is_accessory_entity_id,
    is_routine_entity_id,
    merge_automation_order,
    parse_automation_order,
    parse_dashboard_store,
    parse_zone_accessory_orders,
    sanitize_accessory_order,
    scan_scene_images,
)

type SceneImageScanFn = Callable[[Path, str], dict[str, str]]

SCENE_IMAGES_REFRESH_COOLDOWN: Final[float] = 5.0


class DashboardState:
    """
    Holds dashboard persistence state, scene image URLs, and HA update listeners.

    Keeps zero dependency on `.dashboard` or `.manager`; communicates through callbacks so
    the manager remains the single owner of save scheduling, cache tokens, and shutdown state.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        raw_dashboard: object,
        zones: Iterable[str],
        *,
        schedule_save: Callable[[], None],
        on_change: Callable[[], None],
        is_closed: Callable[[], bool],
        get_scene_images_path: Callable[[], str | None],
        get_automations_label: Callable[[], str | None],
        on_entry_images_changed: Callable[[], None] | None = None,
    ) -> None:
        """Initialize dashboard state from the stored `dashboard` payload."""
        self._hass = hass
        self._schedule_save = schedule_save
        self._on_change = on_change
        self._is_closed = is_closed
        self._get_scene_images_path = get_scene_images_path
        self._get_automations_label = get_automations_label
        self._on_entry_images_changed = on_entry_images_changed
        valid_zone_ids = set(zones)
        self.added, self.layouts, self.room_order = parse_dashboard_store(
            raw_dashboard, valid_zone_ids
        )
        self.automation_order: list[str] = parse_automation_order(raw_dashboard)
        self.zone_accessory_orders: dict[str, list[str]] = parse_zone_accessory_orders(
            raw_dashboard, valid_zone_ids
        )
        self.scene_images: dict[str, str] = {}
        self._scene_images_rescan = False
        self._scene_images_rescan_force = False
        self._last_scene_images_path: str | None = None
        self._last_scene_images_scan_at: float | None = None
        self._inflight_scene_images_path: str | None = None
        self._scene_images_task: asyncio.Task[None] | None = None
        self._unsub_entity_registry: CALLBACK_TYPE | None = None
        self._unsub_device_registry: CALLBACK_TYPE | None = None
        self._unsub_area_registry: CALLBACK_TYPE | None = None
        self._unsub_floor_registry: CALLBACK_TYPE | None = None
        self._unsub_automation_reloaded: CALLBACK_TYPE | None = None
        self._unsub_script_states: CALLBACK_TYPE | None = None
        self._unsub_ha_started: CALLBACK_TYPE | None = None
        self._unsub_entry_changed: CALLBACK_TYPE | None = None

    @callback
    def notify(self) -> None:
        """Bump the subscription cache token and notify dashboard subscribers."""
        self._on_change()
        async_dispatcher_send(self._hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def claim(self, *, release: bool = False) -> bool:
        """Claim (or release) the one-time auto-dashboard creation lock."""
        if release:
            if self.added:
                self.added = False
                self._schedule_save()
            return False
        if self.added:
            return False
        self.added = True
        self._schedule_save()
        return True

    @callback
    def set_layout(
        self, zone_id: str, layout: dict[str, list[str]] | None, *, notify: bool = True
    ) -> None:
        """Store a zone's dashboard scene layout, or reset it to defaults with None."""
        if layout is None:
            self.layouts.pop(zone_id, None)
        else:
            self.layouts[zone_id] = layout
        self._schedule_save()
        if notify:
            self.notify()

    @callback
    def append_layout_key(self, zone_id: str, key: str, default_order: Sequence[str]) -> None:
        """Append `key` to a zone's layout, initializing from `default_order` if absent."""
        layout = self.layouts.get(zone_id) or {"order": list(default_order)}
        self.layouts[zone_id] = append_to_layout(layout, key)
        self._schedule_save()

    @callback
    def drop_layout_keys(
        self, zone_id: str, keys: Iterable[str], *, schedule_save: bool = True
    ) -> bool:
        """Remove `keys` from `zone_id`'s layout if present; return whether a layout existed."""
        if (layout := self.layouts.get(zone_id)) is None:
            return False
        for key in keys:
            layout = drop_from_layout(layout, key)
        self.layouts[zone_id] = layout
        if schedule_save:
            self._schedule_save()
        return True

    @callback
    def set_room_order(self, order: Sequence[str]) -> None:
        """Store the shared room order and notify subscribers."""
        self.room_order = list(dict.fromkeys(order))
        self._schedule_save()
        self.notify()

    @callback
    def set_automation_order(self, order: Sequence[str], *, baseline: Sequence[str] = ()) -> None:
        """Merge a reordered routine slice into the shared automation order, or clear when empty."""
        self.automation_order = merge_automation_order(self.automation_order, order, baseline)
        self._schedule_save()
        self.notify()

    @callback
    def set_zone_accessory_order(self, zone_id: str, order: Sequence[str]) -> None:
        """Store a room's accessory order, or clear it when empty."""
        cleaned = sanitize_accessory_order(list(order))
        if cleaned:
            self.zone_accessory_orders[zone_id] = cleaned
        else:
            self.zone_accessory_orders.pop(zone_id, None)
        self._schedule_save()
        self.notify()

    @callback
    def serialize(self) -> dict[str, Any] | None:
        """Return dashboard persistence payload, or None when everything is default."""
        if not (
            self.added
            or self.layouts
            or self.room_order
            or self.automation_order
            or self.zone_accessory_orders
        ):
            return None
        data: dict[str, Any] = {
            "added": self.added,
            "layouts": {
                zone_id: {key: list(values) for key, values in layout.items()}
                for zone_id, layout in self.layouts.items()
            },
        }
        if self.room_order:
            data["room_order"] = list(self.room_order)
        if self.automation_order:
            data["automation_order"] = list(self.automation_order)
        if self.zone_accessory_orders:
            data["zone_accessory_orders"] = {
                zone_id: list(ids) for zone_id, ids in self.zone_accessory_orders.items()
            }
        return data

    async def async_refresh_scene_images(
        self,
        *,
        notify: bool = False,
        scan_fn: SceneImageScanFn = scan_scene_images,
    ) -> None:
        """Rescan the configured `www` scene images folder in the executor when changed."""
        rel = self._get_scene_images_path()
        if rel is None:
            images: dict[str, str] = {}
        else:
            www_root = Path(self._hass.config.path("www"))
            images = await self._hass.async_add_executor_job(scan_fn, www_root, rel)
            if self._is_closed() or self._get_scene_images_path() != rel:
                return
        self._last_scene_images_path = rel
        self._last_scene_images_scan_at = time.monotonic()
        changed = images != self.scene_images
        self.scene_images = images
        if changed:
            self._on_change()
        if changed and notify and not self._is_closed():
            async_dispatcher_send(self._hass, SIGNAL_DASHBOARD_UPDATED)

    @callback
    def schedule_scene_images_refresh(
        self,
        *,
        force: bool = False,
        scan_fn: SceneImageScanFn = scan_scene_images,
    ) -> None:
        """Coalesce a background refresh of the scene images folder when enabled or clearing."""
        if self._is_closed():
            return
        if self._scene_images_task is not None and not self._scene_images_task.done():
            if force or self._get_scene_images_path() != self._inflight_scene_images_path:
                self._scene_images_rescan = True
                self._scene_images_rescan_force = self._scene_images_rescan_force or force
            return
        rel = self._get_scene_images_path()
        if rel is None and not self.scene_images:
            return
        if (
            not force
            and rel == self._last_scene_images_path
            and self._last_scene_images_scan_at is not None
            and (time.monotonic() - self._last_scene_images_scan_at) < SCENE_IMAGES_REFRESH_COOLDOWN
        ):
            return
        self._scene_images_rescan = False
        self._scene_images_rescan_force = False
        self._inflight_scene_images_path = rel
        task = self._hass.async_create_task(
            self.async_refresh_scene_images(notify=True, scan_fn=scan_fn)
        )
        self._scene_images_task = task

        def _clear(done_task: asyncio.Task[None]) -> None:
            if self._scene_images_task is done_task:
                self._scene_images_task = None
                self._inflight_scene_images_path = None
                if self._scene_images_rescan and not self._is_closed():
                    rescan_force = self._scene_images_rescan_force
                    self._scene_images_rescan = False
                    self._scene_images_rescan_force = False
                    self.schedule_scene_images_refresh(force=rescan_force, scan_fn=scan_fn)

        task.add_done_callback(_clear)

    @callback
    def start_listeners(self) -> None:
        """Attach registry, config-entry, automation, script, and startup listeners."""
        if self._unsub_entity_registry is None:
            self._unsub_entity_registry = self._hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._handle_entity_registry_updated
            )
        if self._unsub_device_registry is None:
            self._unsub_device_registry = self._hass.bus.async_listen(
                dr.EVENT_DEVICE_REGISTRY_UPDATED, self._handle_device_registry_updated
            )
        if self._unsub_area_registry is None:
            self._unsub_area_registry = self._hass.bus.async_listen(
                ar.EVENT_AREA_REGISTRY_UPDATED, self._handle_layout_registry_updated
            )
        if self._unsub_floor_registry is None:
            self._unsub_floor_registry = self._hass.bus.async_listen(
                fr.EVENT_FLOOR_REGISTRY_UPDATED, self._handle_layout_registry_updated
            )
        if self._unsub_automation_reloaded is None:
            self._unsub_automation_reloaded = self._hass.bus.async_listen(
                EVENT_AUTOMATION_RELOADED, self._handle_automations_changed
            )
        if self._unsub_script_states is None:
            self._unsub_script_states = async_track_state_change_filtered(
                self._hass,
                TrackStates(all_states=False, entities=set(), domains={"script"}),
                self._handle_script_state_changed,
            ).async_remove
        if self._hass.state is not CoreState.running and self._unsub_ha_started is None:
            self._unsub_ha_started = self._hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, self._handle_ha_started
            )
        if self._on_entry_images_changed is not None and self._unsub_entry_changed is None:
            self._unsub_entry_changed = async_dispatcher_connect(
                self._hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._handle_entry_changed
            )

    @callback
    def stop_listeners(self) -> None:
        """Detach all dashboard listeners and cancel any in-flight scene-image scan."""
        for attr in (
            "_unsub_entity_registry",
            "_unsub_device_registry",
            "_unsub_area_registry",
            "_unsub_floor_registry",
            "_unsub_automation_reloaded",
            "_unsub_script_states",
            "_unsub_ha_started",
            "_unsub_entry_changed",
        ):
            if (unsub := getattr(self, attr)) is not None:
                unsub()
                setattr(self, attr, None)
        self._scene_images_rescan = False
        self._scene_images_rescan_force = False
        self._inflight_scene_images_path = None
        if self._scene_images_task is not None and not self._scene_images_task.done():
            self._scene_images_task.cancel()
        self._scene_images_task = None

    @callback
    def _handle_entry_changed(self, _change: ConfigEntryChange, entry: ConfigEntry) -> None:
        """Schedule a coalesced scene-image refresh when the configured path changes."""
        if (
            self._is_closed()
            or self._on_entry_images_changed is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            return
        if self._get_scene_images_path() != self._last_scene_images_path:
            self._on_entry_images_changed()

    @callback
    def _handle_layout_registry_updated(self, _event: Event[Any]) -> None:
        """Refresh the dashboard when areas or floors change while running."""
        if self._hass.state is CoreState.running:
            self.notify()

    @callback
    def _handle_automations_changed(self, _event: Event) -> None:
        """Tell the dashboard that the automations changed."""
        self.notify()

    @callback
    def _handle_script_state_changed(self, event: Event[EventStateChangedData]) -> None:
        """Refresh the dashboard on script reload/add/remove or restored transitions."""
        if self._hass.state is not CoreState.running or self._get_automations_label() is None:
            return
        old_state = event.data["old_state"]
        new_state = event.data["new_state"]
        if (
            old_state is None
            or new_state is None
            or bool(old_state.attributes.get(ATTR_RESTORED))
            != bool(new_state.attributes.get(ATTR_RESTORED))
        ):
            self.notify()

    @callback
    def _handle_ha_started(self, event: Event) -> None:
        """Tell the dashboard once Home Assistant finishes starting."""
        self._unsub_ha_started = None
        self._handle_automations_changed(event)

    @callback
    def _handle_device_registry_updated(
        self, event: Event[dr.EventDeviceRegistryUpdatedData]
    ) -> None:
        """Refresh the dashboard when a light or switch device changes area, label, or name."""
        if self._hass.state is not CoreState.running:
            return
        data = event.data
        if data["action"] != "update":
            return
        changes = set(data["changes"])
        light_or_plug_changed = bool(changes & {"area_id", "name", "name_by_user"})
        plug_labels_changed = self._get_automations_label() is not None and "labels" in changes
        if not (light_or_plug_changed or plug_labels_changed):
            return
        domains = ("light", "switch") if light_or_plug_changed else ("switch",)
        entities = er.async_get(self._hass)
        if any(
            entry.domain in domains
            for entry in er.async_entries_for_device(
                entities, data["device_id"], include_disabled_entities=True
            )
        ):
            self.notify()

    @callback
    def _handle_entity_registry_updated(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        """Refresh the dashboard when registry updates affect routines or stored orders."""
        data = event.data
        synced = self._sync_entity_orders_from_registry(data)
        changed = (
            self._hass.state is CoreState.running and _affects_routines(self._hass, data)
        ) or synced
        if changed:
            self.notify()

    @callback
    def _sync_entity_orders_from_registry(self, data: er.EventEntityRegistryUpdatedData) -> bool:
        """Keep stored entity orders aligned with entity registry renames and removals."""
        if not (self.automation_order or self.zone_accessory_orders):
            return False
        changed = False
        if (
            updated := _sync_entity_order_list(self.automation_order, data, is_routine_entity_id)
        ) is not None:
            self.automation_order = updated
            changed = True
        for zone_id, order in list(self.zone_accessory_orders.items()):
            if (updated := _sync_entity_order_list(order, data, is_accessory_entity_id)) is None:
                continue
            if updated:
                self.zone_accessory_orders[zone_id] = updated
            else:
                self.zone_accessory_orders.pop(zone_id, None)
            changed = True
        if changed:
            self._schedule_save()
        return changed


def _sync_entity_order_list(
    order: list[str],
    data: er.EventEntityRegistryUpdatedData,
    is_valid: Callable[[object], bool],
) -> list[str] | None:
    """Return an updated entity id order for a remove or same-domain rename, else None."""
    action = data["action"]
    entity_id = data["entity_id"]
    if action == "remove":
        return [eid for eid in order if eid != entity_id] if entity_id in order else None
    old_entity_id = data.get("old_entity_id")
    if (
        action != "update"
        or not isinstance(old_entity_id, str)
        or old_entity_id == entity_id
        or old_entity_id not in order
        or old_entity_id.partition(".")[0] != entity_id.partition(".")[0]
        or not is_valid(entity_id)
    ):
        return None
    return list(dict.fromkeys(entity_id if eid == old_entity_id else eid for eid in order))


_SWITCH_CHANGES: Final[frozenset[str]] = frozenset(
    {
        "area_id",
        "device_id",
        "entity_id",
        "labels",
        "disabled_by",
        "name",
        "original_name",
        "entity_category",
    }
)


def _affects_routines(hass: HomeAssistant, data: er.EventEntityRegistryUpdatedData) -> bool:
    """Return whether an entity registry event can affect routines or standalone plugs."""
    action = data["action"]
    if action not in ("create", "remove", "update"):
        return False
    if data["action"] == "update" and set(data["changes"]) <= {"capabilities"}:
        return False  # the select's option list follows the library, which pushes on its own
    entity_id = data["entity_id"]
    old_entity_id = data.get("old_entity_id")
    is_routine = entity_id.startswith(("automation.", "script.")) or (
        isinstance(old_entity_id, str) and old_entity_id.startswith(("automation.", "script."))
    )
    is_switch = entity_id.startswith("switch.") or (
        isinstance(old_entity_id, str) and old_entity_id.startswith("switch.")
    )
    is_switch_change = is_switch and (
        action in ("create", "remove")
        or (data["action"] == "update" and bool(set(data["changes"]) & _SWITCH_CHANGES))
    )
    is_member_area = (
        data["action"] == "update"
        and entity_id.startswith("light.")
        and bool(set(data["changes"]) & {"area_id", "device_id", "entity_id"})
    )
    if is_routine or is_switch_change or is_member_area:
        return True
    if entity_id.startswith("select.") or (
        isinstance(old_entity_id, str) and old_entity_id.startswith("select.")
    ):
        if action == "remove":
            return True
        entry = er.async_get(hass).async_get(entity_id)
        return entry is not None and entry.platform == DOMAIN
    return False
