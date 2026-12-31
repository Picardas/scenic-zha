"""Runtime tracking and Zigbee recovery for unresponsive lamps."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import TYPE_CHECKING

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event

from .zigbee import async_listen_device_announces, device_last_seen

if TYPE_CHECKING:
    from .models import Lamp, ZoneConfig


class LampHealthTracker:
    """Track lamps that failed Zigbee delivery and clear them on real recovery signals."""

    def __init__(
        self,
        hass: HomeAssistant,
        zones: Mapping[str, ZoneConfig],
        zone_lamps: Callable[[ZoneConfig], list[Lamp]],
        on_change: Callable[[], None],
    ) -> None:
        """Initialize the lamp health tracker."""
        self._hass = hass
        self._zones = zones
        self._zone_lamps = zone_lamps
        self._on_change = on_change
        # lamp IEEE -> device_last_seen snapshot when marked unresponsive
        self._unresponsive: dict[str, float | None] = {}
        self._entity_to_ieee: dict[str, str] = {}
        self._unsub_announces: CALLBACK_TYPE | None = None
        self._unsub_states: CALLBACK_TYPE | None = None

    @property
    def unresponsive_ieees(self) -> frozenset[str]:
        """Return the set of lamp IEEEs currently marked unresponsive."""
        return frozenset(self._unresponsive)

    @callback
    def resolve_lamp(self, entity_id: str) -> Lamp | None:
        """Return the first zone lamp matching `entity_id`, or None if unknown."""
        for zone in self._zones.values():
            try:
                lamps = self._zone_lamps(zone)
            except HomeAssistantError:
                continue
            for lamp in lamps:
                if lamp.entity_id == entity_id:
                    return lamp
        return None

    @callback
    def unresponsive_entity_ids(self) -> list[str]:
        """Return sorted entity ids marked unresponsive while still available in HA."""
        if not self._unresponsive:
            return []
        entities: set[str] = set()
        for zone in self._zones.values():
            try:
                lamps = self._zone_lamps(zone)
            except HomeAssistantError:
                continue
            for lamp in lamps:
                if lamp.ieee not in self._unresponsive:
                    continue
                state = self._hass.states.get(lamp.entity_id)
                if state is not None and state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                    continue
                entities.add(lamp.entity_id)
        return sorted(entities)

    @callback
    def mark(self, ieees: Iterable[str], *, notify: bool = True) -> bool:
        """Record lamp IEEEs as unresponsive and arm ZDO/state recovery listeners."""
        before = set(self._unresponsive)
        added = False
        for ieee in ieees:
            if ieee not in self._unresponsive:
                self._unresponsive[ieee] = device_last_seen(self._hass, ieee)
                added = True
        if added:
            self._sync_listeners()
        changed = set(self._unresponsive) != before
        if changed and notify:
            self._on_change()
        return changed

    @callback
    def clear(self, ieees: Iterable[str], *, notify: bool = True) -> bool:
        """Clear unresponsive status for lamp IEEEs and refresh recovery listeners."""
        changed = False
        for ieee in ieees:
            if self._unresponsive.pop(ieee, None) is not None:
                changed = True
        if changed:
            self._sync_listeners()
            if notify:
                self._on_change()
        return changed

    @callback
    def record_dispatch(
        self,
        failed_ieees: Iterable[str],
        ok_ieees: Iterable[str] = (),
        *,
        notify: bool = True,
    ) -> None:
        """Update unresponsive status from per-lamp dispatch outcomes with a single sync/notify."""
        before = set(self._unresponsive)
        mutated = False
        for ieee in failed_ieees:
            if ieee not in self._unresponsive:
                self._unresponsive[ieee] = device_last_seen(self._hass, ieee)
                mutated = True
        for ieee in ok_ieees:
            if self._unresponsive.pop(ieee, None) is not None:
                mutated = True
        if mutated:
            self._sync_listeners()
        if set(self._unresponsive) != before and notify:
            self._on_change()

    @callback
    def refresh_listeners(self) -> None:
        """Refresh recovery listeners and prune unresponsive lamps removed from all zones."""
        if self._unresponsive:
            self._sync_listeners()

    @callback
    def report_entity(self, entity_id: str) -> bool:
        """Mark a zone lamp unresponsive after a failed dashboard service call."""
        if (lamp := self.resolve_lamp(entity_id)) is None:
            raise KeyError(entity_id)
        state = self._hass.states.get(lamp.entity_id)
        if state is not None and state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return False
        return self.mark((lamp.ieee,))

    @callback
    def stop(self) -> None:
        """Detach ZDO announce and HA state listeners watching unresponsive lamps."""
        if self._unsub_announces is not None:
            self._unsub_announces()
            self._unsub_announces = None
        if self._unsub_states is not None:
            self._unsub_states()
            self._unsub_states = None
        self._entity_to_ieee = {}

    @callback
    def _collect_entities(self) -> tuple[dict[str, str], set[str], bool]:
        """Return `(entity_to_ieee, seen_ieees, any_zone_failed)` for unresponsive lamps."""
        entity_to_ieee: dict[str, str] = {}
        seen_ieees: set[str] = set()
        any_zone_failed = False
        for zone in self._zones.values():
            try:
                lamps = self._zone_lamps(zone)
            except HomeAssistantError:
                any_zone_failed = True
                continue
            for lamp in lamps:
                if lamp.ieee in self._unresponsive:
                    entity_to_ieee[lamp.entity_id] = lamp.ieee
                    seen_ieees.add(lamp.ieee)
        return entity_to_ieee, seen_ieees, any_zone_failed

    @callback
    def _sync_listeners(self) -> None:
        """Keep ZDO announce and HA state listeners aligned with `_unresponsive`."""
        self.stop()
        if not self._unresponsive:
            return
        entity_to_ieee, seen_ieees, any_zone_failed = self._collect_entities()
        if not any_zone_failed:
            for stale in list(self._unresponsive):
                if stale not in seen_ieees:
                    self._unresponsive.pop(stale, None)
        if not self._unresponsive:
            return
        self._entity_to_ieee = entity_to_ieee
        self._unsub_announces = async_listen_device_announces(
            self._hass, list(self._unresponsive), self._handle_announce
        )
        if entity_to_ieee:
            self._unsub_states = async_track_state_change_event(
                self._hass, list(entity_to_ieee), self._handle_state_change
            )

    @callback
    def _handle_announce(self, ieee: str) -> None:
        """Clear unresponsive status immediately when a lamp re-announces on Zigbee."""
        self.clear((ieee,))

    @callback
    def _handle_state_change(self, event: Event[EventStateChangedData]) -> None:
        """Clear unresponsive status when HA marks a lamp unavailable or receives real traffic."""
        entity_id = event.data["entity_id"]
        ieee = self._entity_to_ieee.get(entity_id)
        if ieee is None or ieee not in self._unresponsive:
            return
        old_state = event.data["old_state"]
        new_state = event.data["new_state"]
        if new_state is None or new_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            self.clear((ieee,))
            return
        if (
            old_state is not None
            and old_state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
            and new_state.state in (STATE_ON, STATE_OFF)
        ):
            self.clear((ieee,))
            return
        if new_state.state in (STATE_ON, STATE_OFF):
            recorded = self._unresponsive.get(ieee)
            current = device_last_seen(self._hass, ieee)
            # Ignore synthetic ZHA group assumed-state updates where last_seen did not advance.
            if current is not None and (recorded is None or current > recorded):
                self.clear((ieee,))
