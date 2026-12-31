"""Runtime scheduler for smart scenes: slot transitions, restoration and teardown."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable, Coroutine, Sequence
from datetime import date, datetime, timedelta, tzinfo
import logging
from typing import TYPE_CHECKING, Any, Final

from homeassistant.const import (
    ATTR_RESTORED,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    SUN_EVENT_SUNRISE,
    SUN_EVENT_SUNSET,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_SMART_SCENE_SLOT
from .engine import ActivationOutcome
from .models import (
    Lamp,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    ZoneConfig,
    ZoneStateRecord,
)
from .schedule import ScheduleWindow, current_and_next_slot
from .tracker import zone_is_definitely_off
from .zigbee import async_listen_device_announces, send_failed

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)

# closed union of scene kinds a smart scene slot may target
ALLOWED_SMART_SLOT_KINDS: Final = frozenset({SceneKind.STANDARD, SceneKind.PALETTE})

# single-lamp power-recovery tuning during an active smart scene
CATCHUP_TRANSITION_SECONDS: Final = 1.0
CATCHUP_DEBOUNCE_SECONDS: Final = 10.0
CATCHUP_SUPPRESS_SECONDS: Final = 5.0
CATCHUP_RETRY_DELAY: Final = 3.0
# delay before a scheduled slot change that failed is tried once more
SLOT_RETRY_DELAY: Final = 30.0
# max cached local-day sunrise/sunset lookups
_SOLAR_CACHE_MAX_SIZE: Final = 16


class SmartSceneRunner:
    """
    Runs smart scene schedules per zone, transitioning between slots on UTC boundary timers.

    Exposes `resolve_schedule` and `async_apply_slot` as stable seams for custom schedule editors
    and recovery flows.
    """

    def __init__(self, hass: HomeAssistant, manager: ScenicZhaManager) -> None:
        """Initialize the runner."""
        self._hass = hass
        self._manager = manager
        self._unsub_timers: dict[str, CALLBACK_TYPE] = {}
        self._unsub_lamp_timers: dict[str, CALLBACK_TYPE] = {}
        self._unsub_catchups: dict[str, CALLBACK_TYPE] = {}
        self._unsub_announces: dict[str, CALLBACK_TYPE] = {}
        self._unsub_recovery_states: dict[str, CALLBACK_TYPE] = {}
        self._recovery_tasks: dict[tuple[str, str], asyncio.Task[None]] = {}
        self._tick_tasks: set[asyncio.Task[None]] = set()
        self._recovery_debounce: dict[tuple[str, str], datetime] = {}
        self._generations: dict[str, int] = {}
        self._lamp_generations: dict[str, int] = {}
        self._recovery_generations: dict[str, int] = {}
        self._stop_epoch = 0
        self._solar_cache: OrderedDict[
            tuple[date, str, float, float, float, object],
            tuple[datetime | None, datetime | None],
        ] = OrderedDict()

    @property
    def _closed(self) -> bool:
        """Return whether the manager closed: then nothing is armed any more."""
        return self._manager.is_closed

    @callback
    def _spawn_tick_task(self, coro: Coroutine[Any, Any, None]) -> None:
        """Track a spawned boundary or lamp tick task so `async_stop` cancels it."""
        task = self._hass.async_create_task(coro)
        self._tick_tasks.add(task)
        task.add_done_callback(self._tick_tasks.discard)

    @callback
    def _recovery_zones(self, zone_id: str, smart_key: str, entity_id: str) -> tuple[str, ...]:
        """Return `zone_id` plus any mirrored child zones showing `smart_key` with `entity_id`."""
        return (zone_id, *self._manager.mirrored_smart_zones(zone_id, smart_key, entity_id))

    @callback
    def is_scheduled(self, zone_id: str) -> bool:
        """Return whether a slot boundary timer or catch-up is armed for `zone_id`."""
        return zone_id in self._unsub_timers or zone_id in self._unsub_catchups

    @callback
    def resolve_schedule(self, zone: ZoneConfig, key: str) -> SmartSceneSchedule:
        """Return the schedule for a smart scene key on `zone`."""
        schedule = self._manager.resolve_smart_schedule(key, zone)
        if schedule is None:
            raise KeyError(key)
        return schedule

    @callback
    def current_window(
        self, zone: ZoneConfig, smart_key: str, now_utc: datetime | None = None
    ) -> ScheduleWindow:
        """Return the active slot and next transition window for `smart_key` at `now_utc`."""
        schedule = self.resolve_schedule(zone, smart_key)
        now = dt_util.utcnow() if now_utc is None else now_utc
        return current_and_next_slot(now, schedule, self._timezone(), self._solar_for_day)

    async def async_apply_slot(
        self,
        zone: ZoneConfig,
        smart_key: str,
        slot: SmartSceneSlot,
        *,
        transition: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
        context: Context | None = None,
        emit_activated: bool = False,
        lamps: list[Lamp] | None = None,
        only: list[Lamp] | None = None,
    ) -> ActivationOutcome:
        """
        Apply one slot of `smart_key` on `zone`; the caller must hold the zone's lock.

        Enforces the closed slot target union (`STANDARD | PALETTE`) before touching any
        lamps and always recalls palette slots statically (`dynamic=False`).

        :raises HomeAssistantError: The slot scene is missing, disallowed, or failed to send.
        """
        slot_kind = self._manager.resolve_scene_kind(zone, slot.scene_key)
        if slot_kind not in ALLOWED_SMART_SLOT_KINDS:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="invalid_smart_slot",
                translation_placeholders={"scene": slot.scene_key},
            )
        return await self._manager._async_activate_locked(  # noqa: SLF001
            zone.zone_id,
            slot.scene_key,
            brightness=brightness,
            brightness_scale=brightness_scale,
            transition=transition,
            dynamic=False,
            context=context,
            owner_key=smart_key,
            owner_kind=SceneKind.SMART,
            emit_activated=emit_activated,
            lamps=lamps,
            only=only,
            groupcast=only is None,
        )

    async def async_activate_locked(
        self,
        zone: ZoneConfig,
        smart_key: str,
        *,
        brightness: int | None = None,
        brightness_scale: float | None = None,
        transition: float | None = None,
        context: Context | None = None,
        emit_activated: bool = True,
        lamps: list[Lamp] | None = None,
    ) -> ActivationOutcome:
        """
        Start `smart_key` on `zone`, apply its current slot and arm its next boundary timer.

        The caller must hold the zone's lock. If applying the current slot fails, any previous
        smart scene timer on the zone is left untouched.
        """
        try:
            window = self.current_window(zone, smart_key)
        except ValueError as err:
            raise send_failed(err) from err
        outcome = await self.async_apply_slot(
            zone,
            smart_key,
            window.current_slot,
            transition=transition,
            brightness=brightness,
            brightness_scale=brightness_scale,
            context=context,
            emit_activated=emit_activated,
            lamps=lamps,
        )
        if self._closed or self._manager.zone_record(zone.zone_id).active_key != smart_key:
            return outcome
        self._schedule_boundary(zone.zone_id, smart_key, window)
        self._attach_recovery(zone, smart_key)
        async_dispatcher_send(
            self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone.zone_id), window.current_slot.scene_key
        )
        return outcome

    async def async_refresh_zone_locked(self, zone: ZoneConfig, smart_key: str) -> None:
        """
        Re-evaluate and re-arm an active smart scene after its schedule changes.

        The caller must hold the zone's lock. Re-arms the next boundary timer and, when the
        current slot scene changed, best-effort applies the new current slot without
        propagating lamp errors.
        """
        record = self._manager.zone_record(zone.zone_id)
        if record.active_kind is not SceneKind.SMART or record.active_key != smart_key:
            return
        try:
            window = self.current_window(zone, smart_key)
        except (KeyError, ValueError) as err:
            _LOGGER.warning(
                "Smart scene %s on zone %s could not resolve updated schedule: %s",
                smart_key,
                zone.zone_id,
                err,
            )
            return
        self._schedule_boundary(zone.zone_id, smart_key, window)
        if zone.zone_id not in self._unsub_recovery_states:
            self._attach_recovery(zone, smart_key)
        if window.current_slot.scene_key != record.smart_slot_scene:
            if record.smart_slot_scene is None and self._clear_if_zone_off(zone):
                return
            await self._async_dispatch_slot(zone, smart_key, window.current_slot, transition=None)

    @callback
    def restore_zone(self, zone: ZoneConfig, record: ZoneStateRecord) -> None:
        """
        Restore scheduling for a smart scene after restart without sending frames synchronously.

        Arms the next boundary timer directly when the schedule is still on the stored slot;
        otherwise schedules a cancelable deferred catch-up callback after setup finishes.
        """
        if record.active_key is None or record.active_kind is not SceneKind.SMART:
            return
        smart_key = record.active_key
        try:
            window = self.current_window(zone, smart_key)
        except (KeyError, ValueError) as err:
            _LOGGER.warning(
                "Could not restore smart scene %s on zone %s: %s",
                smart_key,
                zone.zone_id,
                err,
            )
            return
        if window.current_slot.scene_key == record.smart_slot_scene:
            self._schedule_boundary(zone.zone_id, smart_key, window)
        else:
            self._schedule_catchup(zone.zone_id, smart_key)
        self._attach_recovery(zone, smart_key)

    @callback
    def stop_zone(self, zone_id: str) -> bool:
        """Cancel any active boundary timer, deferred catch-up or lamp recovery for `zone_id`."""
        was_active = self._cancel_zone_callbacks(zone_id)
        was_recovering = self._stop_recovery(zone_id)
        self._bump_generation(zone_id)
        return was_active or was_recovering

    @callback
    def async_stop(self) -> None:
        """Cancel all active boundary timers, deferred catch-ups and lamp recovery work."""
        self._stop_epoch += 1
        for ieee in list(self._unsub_lamp_timers):
            self.stop_lamp(ieee)
        zone_ids = (
            self._unsub_timers.keys()
            | self._unsub_catchups.keys()
            | self._unsub_announces.keys()
            | self._unsub_recovery_states.keys()
            | {zone_id for zone_id, _ in self._recovery_tasks}
        )
        for zone_id in zone_ids:
            self._cancel_zone_callbacks(zone_id)
            self._stop_recovery(zone_id)
        for task in list(self._tick_tasks):
            if not task.done():
                task.cancel()
        self._tick_tasks.clear()
        self._recovery_debounce.clear()
        self._generations.clear()
        self._lamp_generations.clear()
        self._recovery_generations.clear()

    @callback
    def _cancel_zone_callbacks(self, zone_id: str) -> bool:
        """Cancel registered timer and catch-up callbacks for `zone_id`."""
        had_callback = False
        if (unsub := self._unsub_timers.pop(zone_id, None)) is not None:
            unsub()
            had_callback = True
        if (unsub := self._unsub_catchups.pop(zone_id, None)) is not None:
            unsub()
            had_callback = True
        return had_callback

    @callback
    def _bump_generation(self, zone_id: str) -> int:
        """Advance and return the per-zone callback generation token."""
        generation = self._generations.get(zone_id, 0) + 1
        self._generations[zone_id] = generation
        return generation

    @callback
    def _bump_recovery_generation(self, zone_id: str) -> int:
        """Advance and return the per-zone smart-session generation for lamp recovery."""
        generation = self._recovery_generations.get(zone_id, 0) + 1
        self._recovery_generations[zone_id] = generation
        return generation

    @callback
    def _stop_recovery(self, zone_id: str) -> bool:
        """Unsubscribe lamp recovery listeners and cancel in-flight recovery tasks for a zone."""
        had_recovery = False
        if (unsub := self._unsub_announces.pop(zone_id, None)) is not None:
            unsub()
            had_recovery = True
        if (unsub := self._unsub_recovery_states.pop(zone_id, None)) is not None:
            unsub()
            had_recovery = True
        for key in [k for k in self._recovery_tasks if k[0] == zone_id]:
            task = self._recovery_tasks.pop(key)
            if not task.done():
                task.cancel()
            had_recovery = True
        for key in [k for k in self._recovery_debounce if k[0] == zone_id]:
            self._recovery_debounce.pop(key, None)
        self._bump_recovery_generation(zone_id)
        return had_recovery

    @callback
    def _bind_announces(
        self,
        zone_id: str,
        ieees: Sequence[str],
        on_announce: Callable[[str], None],
    ) -> None:
        """Replace any ZDO device_announce listeners for `zone_id` with fresh subscriptions."""
        if (prev := self._unsub_announces.pop(zone_id, None)) is not None:
            prev()
        self._unsub_announces[zone_id] = async_listen_device_announces(
            self._hass, ieees, on_announce
        )

    @callback
    def refresh_zone_recovery(self, zone: ZoneConfig) -> None:
        """Re-attach power-recovery listeners for a zone with an active smart scene."""
        if self._closed:
            return
        record = self._manager.zone_record(zone.zone_id)
        if record.active_kind is not SceneKind.SMART or record.active_key is None:
            return
        if zone.zone_id in self._unsub_recovery_states or zone.zone_id in self._unsub_announces:
            self._attach_recovery(zone, record.active_key)

    @callback
    def _attach_recovery(self, zone: ZoneConfig, smart_key: str) -> None:
        """Listen for ZDO device announces and `unavailable -> on` transitions on zone lamps."""
        if self._closed:
            return
        zone_id = zone.zone_id
        self._stop_recovery(zone_id)
        recovery_gen = self._recovery_generations[zone_id]
        epoch = self._stop_epoch
        try:
            lamps = self._manager.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError as err:
            _LOGGER.debug("Could not attach power-recovery listeners for zone %s: %s", zone_id, err)
            return
        if not lamps:
            return
        lamp_by_ieee = {lamp.ieee: lamp for lamp in lamps}
        lamp_by_entity = {lamp.entity_id: lamp for lamp in lamps}
        ieees = list(lamp_by_ieee)

        @callback
        def _on_announce(ieee: str) -> None:
            if (lamp := lamp_by_ieee.get(ieee)) is not None:
                self._trigger_lamp_recovery(
                    zone_id,
                    smart_key,
                    lamp,
                    epoch=epoch,
                    recovery_gen=recovery_gen,
                )

        @callback
        def _on_state_change(event: Event[EventStateChangedData]) -> None:
            old_state = event.data["old_state"]
            new_state = event.data["new_state"]
            if (
                old_state is None
                or old_state.state != STATE_UNAVAILABLE
                or new_state is None
                or new_state.state != STATE_ON
                or not self._is_recovery_active(zone_id, smart_key, epoch, recovery_gen)
            ):
                return
            if old_state.attributes.get(ATTR_RESTORED):
                self._bind_announces(zone_id, ieees, _on_announce)
                return
            if (lamp := lamp_by_entity.get(event.data["entity_id"])) is not None:
                self._trigger_lamp_recovery(
                    zone_id,
                    smart_key,
                    lamp,
                    epoch=epoch,
                    recovery_gen=recovery_gen,
                )

        self._bind_announces(zone_id, ieees, _on_announce)
        self._unsub_recovery_states[zone_id] = async_track_state_change_event(
            self._hass, list(lamp_by_entity), _on_state_change
        )

    @callback
    def _trigger_lamp_recovery(
        self,
        zone_id: str,
        smart_key: str,
        lamp: Lamp,
        *,
        epoch: int,
        recovery_gen: int,
    ) -> None:
        """Suppress drift synchronously and schedule a debounced single-lamp catch-up."""
        if not self._is_recovery_active(zone_id, smart_key, epoch, recovery_gen):
            return
        # Arm per-lamp drift suppression synchronously before any await or lock so immediate
        # hardware power-on reports cannot trip manual-change clearing.
        for target_zone_id in self._recovery_zones(zone_id, smart_key, lamp.entity_id):
            self._manager.suppress_lamp(target_zone_id, lamp.entity_id, CATCHUP_SUPPRESS_SECONDS)
        key = (zone_id, lamp.ieee)
        now = dt_util.utcnow()
        last = self._recovery_debounce.get(key)
        if last is not None and (now - last) < timedelta(seconds=CATCHUP_DEBOUNCE_SECONDS):
            return
        self._recovery_debounce[key] = now
        if (existing := self._recovery_tasks.pop(key, None)) is not None and not existing.done():
            existing.cancel()
        task = self._hass.async_create_task(
            self._async_recover_lamp(
                zone_id,
                smart_key,
                lamp.ieee,
                lamp.entity_id,
                epoch=epoch,
                recovery_gen=recovery_gen,
            )
        )
        self._recovery_tasks[key] = task

        @callback
        def _cleanup(done: asyncio.Task[None]) -> None:
            if self._recovery_tasks.get(key) is done:
                self._recovery_tasks.pop(key, None)

        task.add_done_callback(_cleanup)

    async def _async_recover_lamp(
        self,
        zone_id: str,
        smart_key: str,
        ieee: str,
        entity_id: str,
        *,
        epoch: int,
        recovery_gen: int,
    ) -> None:
        """Catch up one re-powered lamp to the active smart scene slot, retrying once on error."""
        succeeded = await self._async_attempt_catchup(
            zone_id,
            smart_key,
            ieee,
            epoch=epoch,
            recovery_gen=recovery_gen,
        )
        if succeeded or not self._is_recovery_active(zone_id, smart_key, epoch, recovery_gen):
            return
        # Sleep strictly outside the zone lock and tracker _in_flight so normal commands and
        # boundary ticks are never blocked while the lamp finishes booting.
        await asyncio.sleep(CATCHUP_RETRY_DELAY)
        if not self._is_recovery_active(zone_id, smart_key, epoch, recovery_gen):
            return
        for target_zone_id in self._recovery_zones(zone_id, smart_key, entity_id):
            self._manager.suppress_lamp(target_zone_id, entity_id, CATCHUP_SUPPRESS_SECONDS)
        succeeded = await self._async_attempt_catchup(
            zone_id,
            smart_key,
            ieee,
            epoch=epoch,
            recovery_gen=recovery_gen,
        )
        if succeeded or not self._is_recovery_active(zone_id, smart_key, epoch, recovery_gen):
            return
        _LOGGER.warning(
            "Smart scene %s on zone %s could not recover lamp %s (%s) after retry",
            smart_key,
            zone_id,
            entity_id,
            ieee,
        )
        for target_zone_id in self._recovery_zones(zone_id, smart_key, entity_id):
            self._manager.clear_lamp_expectation(target_zone_id, entity_id)

    async def _async_attempt_catchup(
        self,
        zone_id: str,
        smart_key: str,
        ieee: str,
        *,
        epoch: int,
        recovery_gen: int,
    ) -> bool:
        """Try once under the zone lock to catch up `ieee`; return whether it succeeded."""
        async with self._manager._locks[zone_id]:  # noqa: SLF001
            if not self._is_recovery_active(zone_id, smart_key, epoch, recovery_gen):
                return True
            zone = self._manager.zones[zone_id]
            record = self._manager.zone_record(zone_id)
            slot_key = record.smart_slot_scene
            if slot_key is None:
                try:
                    slot_key = self.current_window(zone, smart_key).current_slot.scene_key
                except (KeyError, ValueError) as err:
                    _LOGGER.warning(
                        "Smart scene %s on zone %s could not resolve slot for lamp %s: %s",
                        smart_key,
                        zone_id,
                        ieee,
                        err,
                    )
                    return True
            try:
                all_lamps = self._manager.zone_lamps(zone, include_unavailable=True)
            except HomeAssistantError as err:
                _LOGGER.debug(
                    "Smart scene %s on zone %s could not resolve lamps for recovery of %s: %s",
                    smart_key,
                    zone_id,
                    ieee,
                    err,
                )
                return False
            lamp = next((candidate for candidate in all_lamps if candidate.ieee == ieee), None)
            if lamp is None:
                return True
            for target_zone_id in self._recovery_zones(zone_id, smart_key, lamp.entity_id):
                self._manager.suppress_lamp(
                    target_zone_id, lamp.entity_id, CATCHUP_SUPPRESS_SECONDS
                )
            try:
                await self._manager.async_catchup_lamp_locked(
                    zone,
                    slot_key,
                    lamp,
                    all_lamps,
                    brightness=record.brightness,
                )
            except HomeAssistantError as err:
                _LOGGER.debug(
                    "Smart scene %s on zone %s catch-up failed for %s: %s",
                    smart_key,
                    zone_id,
                    lamp.entity_id,
                    err,
                )
                return False
            return True

    @callback
    def _schedule_boundary(
        self,
        zone_id: str,
        smart_key: str,
        window: ScheduleWindow,
    ) -> None:
        """Arm the next UTC boundary timer for `zone_id`."""
        self._cancel_zone_callbacks(zone_id)
        generation = self._bump_generation(zone_id)
        if self._closed or window.next_fire_utc is None or window.next_slot is None:
            return
        epoch = self._stop_epoch
        next_fire_utc = window.next_fire_utc
        next_slot = window.next_slot
        transition = window.transition

        @callback
        def _on_boundary(_now: datetime) -> None:
            self._unsub_timers.pop(zone_id, None)
            if self._stop_epoch != epoch or self._generations.get(zone_id) != generation:
                return
            self._spawn_tick_task(
                self._async_handle_tick(
                    zone_id,
                    smart_key,
                    next_slot,
                    transition,
                    next_fire_utc,
                    epoch=epoch,
                    generation=generation,
                )
            )

        self._unsub_timers[zone_id] = async_track_point_in_utc_time(
            self._hass, _on_boundary, next_fire_utc
        )

    @callback
    def _bump_lamp_generation(self, ieee: str) -> int:
        """Advance and return the per-lamp callback generation token."""
        generation = self._lamp_generations.get(ieee, 0) + 1
        self._lamp_generations[ieee] = generation
        return generation

    @callback
    def start_lamp(
        self, zone: ZoneConfig, smart_key: str, ieee: str, now: datetime | None = None
    ) -> None:
        """Arm the slot boundary of the 24hr Own Scene `smart_key` on lamp `ieee` after `now`."""
        self.stop_lamp(ieee)
        if self._closed:
            return
        try:
            window = self.current_window(zone, smart_key, now)
        except (KeyError, ValueError) as err:
            _LOGGER.warning(
                "Own Scene %s on lamp %s could not be scheduled: %s", smart_key, ieee, err
            )
            return
        if (fire_utc := window.next_fire_utc) is None:
            return
        epoch = self._stop_epoch
        generation = self._bump_lamp_generation(ieee)
        transition = window.transition

        @callback
        def _on_lamp_boundary(_now: datetime) -> None:
            if self._stop_epoch != epoch or self._lamp_generations.get(ieee) != generation:
                return
            self._unsub_lamp_timers.pop(ieee, None)
            self._spawn_tick_task(
                self._async_handle_lamp_tick(
                    zone.zone_id,
                    smart_key,
                    ieee,
                    fire_utc,
                    transition=transition,
                    epoch=epoch,
                    generation=generation,
                )
            )

        self._unsub_lamp_timers[ieee] = async_track_point_in_utc_time(
            self._hass, _on_lamp_boundary, fire_utc
        )

    @callback
    def stop_lamp(self, ieee: str) -> None:
        """Cancel the slot boundary timer of lamp `ieee`."""
        self._bump_lamp_generation(ieee)
        if (unsub := self._unsub_lamp_timers.pop(ieee, None)) is not None:
            unsub()

    async def _async_handle_lamp_tick(
        self,
        zone_id: str,
        smart_key: str,
        ieee: str,
        fire_utc: datetime,
        *,
        transition: float = CATCHUP_TRANSITION_SECONDS,
        epoch: int | None = None,
        generation: int | None = None,
    ) -> None:
        """Move one lamp to its new slot under the zone lock and arm the following boundary."""
        manager = self._manager
        tick_epoch = self._stop_epoch if epoch is None else epoch
        tick_generation = self._lamp_generations.get(ieee) if generation is None else generation
        async with manager._locks[zone_id]:  # noqa: SLF001
            if (
                self._stop_epoch != tick_epoch
                or self._lamp_generations.get(ieee) != tick_generation
                or manager.is_closed
            ):
                return
            own = manager.lamp_scenes.get(ieee)
            if (
                own is None
                or (own.zone_id, own.key) != (zone_id, smart_key)
                or (zone := manager.zones.get(zone_id)) is None
            ):
                return
            try:
                slot = self.current_window(zone, smart_key, max(dt_util.utcnow(), fire_utc))
                all_lamps = manager.zone_lamps(zone, include_unavailable=True)
                lamp = next((item for item in all_lamps if item.ieee == ieee), None)
                # a lamp that is off stays off; the next boundary is armed below
                state = self._hass.states.get(lamp.entity_id) if lamp else None
                if lamp and (state is None or state.state not in (STATE_OFF, STATE_UNAVAILABLE)):
                    await manager.async_apply_lamp_smart_slot_locked(
                        zone,
                        smart_key,
                        slot.current_slot.scene_key,
                        lamp,
                        all_lamps,
                        transition=transition,
                    )
            except (KeyError, ValueError, HomeAssistantError) as err:
                _LOGGER.warning(
                    "Own Scene %s on lamp %s could not change slot: %s", smart_key, ieee, err
                )
            finally:
                if (
                    self._stop_epoch == tick_epoch
                    and self._lamp_generations.get(ieee) == tick_generation
                    and not manager.is_closed
                    and manager.lamp_scenes.get(ieee) == own
                ):
                    # a timer that fired early must not arm the same boundary again
                    self.start_lamp(zone, smart_key, ieee, max(dt_util.utcnow(), fire_utc))

    @callback
    def _schedule_catchup(self, zone_id: str, smart_key: str, delay: float = 0) -> None:
        """Schedule a cancelable deferred catch-up tick, after setup finishes or a failed tick."""
        self._cancel_zone_callbacks(zone_id)
        generation = self._bump_generation(zone_id)
        if self._closed:
            return
        epoch = self._stop_epoch

        @callback
        def _on_catchup(_now: datetime) -> None:
            self._unsub_catchups.pop(zone_id, None)
            if self._stop_epoch != epoch or self._generations.get(zone_id) != generation:
                return
            self._spawn_tick_task(
                self._async_handle_catchup(zone_id, smart_key, epoch=epoch, generation=generation)
            )

        self._unsub_catchups[zone_id] = async_call_later(self._hass, delay, _on_catchup)

    async def _async_handle_tick(
        self,
        zone_id: str,
        smart_key: str,
        slot: SmartSceneSlot,
        transition: float,
        scheduled_fire_utc: datetime,
        *,
        epoch: int,
        generation: int,
    ) -> None:
        """Apply a scheduled slot boundary under the zone lock and arm the following boundary."""
        async with self._manager._locks[zone_id]:  # noqa: SLF001
            if not self._is_still_active(zone_id, smart_key, epoch, generation):
                return
            zone = self._manager.zones[zone_id]
            now = max(dt_util.utcnow(), scheduled_fire_utc)
            applied = True
            try:
                target_slot = slot
                target_transition: float | None = transition
                try:
                    window = self.current_window(zone, smart_key, now)
                except KeyError:
                    return
                except ValueError:
                    pass
                else:
                    if window.current_slot != slot:
                        # clock jumped or host suspended past later boundaries; catch up now
                        target_slot = window.current_slot
                        target_transition = None
                applied = await self._async_dispatch_slot(
                    zone, smart_key, target_slot, transition=target_transition
                )
            finally:
                if self._is_still_active(zone_id, smart_key, epoch, generation):
                    if applied:
                        self._reschedule(zone, smart_key, max(dt_util.utcnow(), scheduled_fire_utc))
                    else:
                        # the catch-up applies the slot again, then arms the next boundary
                        self._schedule_catchup(zone_id, smart_key, SLOT_RETRY_DELAY)

    async def _async_handle_catchup(
        self,
        zone_id: str,
        smart_key: str,
        *,
        epoch: int,
        generation: int,
    ) -> None:
        """Catch up a restored smart scene whose slot changed while Home Assistant was stopped."""
        async with self._manager._locks[zone_id]:  # noqa: SLF001
            if not self._is_still_active(zone_id, smart_key, epoch, generation):
                return
            zone = self._manager.zones[zone_id]
            record = self._manager.zone_record(zone_id)
            now = dt_util.utcnow()
            try:
                if record.smart_slot_scene is None and self._clear_if_zone_off(zone):
                    return
                try:
                    window = self.current_window(zone, smart_key, now)
                except (KeyError, ValueError) as err:
                    _LOGGER.warning(
                        "Smart scene %s on zone %s could not resolve schedule on catch-up: %s",
                        smart_key,
                        zone_id,
                        err,
                    )
                    return
                if window.current_slot.scene_key != record.smart_slot_scene:
                    await self._async_dispatch_slot(
                        zone, smart_key, window.current_slot, transition=None
                    )
            finally:
                if self._is_still_active(zone_id, smart_key, epoch, generation):
                    self._reschedule(zone, smart_key, dt_util.utcnow())

    async def _async_dispatch_slot(
        self,
        zone: ZoneConfig,
        smart_key: str,
        slot: SmartSceneSlot,
        *,
        transition: float | None,
    ) -> bool:
        """
        Apply one slot during a tick or catch-up, logging and skipping invalid/failed slots.

        Lamps that were switched off by hand since the last slot are left off, like Hue does.

        :return: False if the slot could not be sent, so a tick can try again.
        """
        slot_kind = self._manager.resolve_scene_kind(zone, slot.scene_key)
        if slot_kind not in ALLOWED_SMART_SLOT_KINDS:
            _LOGGER.warning(
                "Smart scene %s on zone %s skipped missing or unsupported slot scene %s",
                smart_key,
                zone.zone_id,
                slot.scene_key,
            )
            return True
        lamps, only = self._slot_targets(zone)
        try:
            await self.async_apply_slot(
                zone,
                smart_key,
                slot,
                transition=transition,
                brightness=None,
                emit_activated=False,
                lamps=lamps,
                only=only,
            )
        except HomeAssistantError as err:
            _LOGGER.warning(
                "Smart scene %s on zone %s failed to apply slot %s: %s",
                smart_key,
                zone.zone_id,
                slot.scene_key,
                err,
            )
            return False
        async_dispatcher_send(
            self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone.zone_id), slot.scene_key
        )
        return True

    @callback
    def _slot_targets(self, zone: ZoneConfig) -> tuple[list[Lamp] | None, list[Lamp] | None]:
        """
        Return the lamps of the zone and the ones a slot change is sent to.

        Lamps the zone's scene switched on that are off now were switched off by hand: they
        are skipped. Both are None when no lamp is skipped, so the slot goes to the whole group.
        """
        try:
            all_lamps = self._manager.zone_lamps(zone)
        except HomeAssistantError:
            return None, None
        expected_on = self._manager.zone_expected_on(zone.zone_id)
        send = [
            lamp
            for lamp in all_lamps
            if lamp.entity_id not in expected_on
            or (state := self._hass.states.get(lamp.entity_id)) is None
            or state.state != STATE_OFF
        ]
        if len(send) == len(all_lamps):
            return None, None
        return all_lamps, send

    @callback
    def _clear_if_zone_off(self, zone: ZoneConfig) -> bool:
        """Clear a zone whose lamps are all definitely off so ticks never re-light it."""
        try:
            all_lamps = self._manager.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError as err:
            _LOGGER.warning("Could not resolve lamps for zone %s: %s", zone.zone_id, err)
            return False
        if zone_is_definitely_off(self._hass, [lamp.entity_id for lamp in all_lamps]):
            self._manager.async_clear_zone(zone.zone_id)
            return True
        return False

    @callback
    def _is_smart_active(self, zone_id: str, smart_key: str, epoch: int) -> bool:
        """Return whether this runner epoch still owns `smart_key` on `zone_id`."""
        if self._stop_epoch != epoch or zone_id not in self._manager.zones:
            return False
        record = self._manager.zone_record(zone_id)
        return record.active_kind is SceneKind.SMART and record.active_key == smart_key

    @callback
    def _is_still_active(self, zone_id: str, smart_key: str, epoch: int, generation: int) -> bool:
        """Return whether this runner generation and the zone's smart scene are still active."""
        return self._generations.get(zone_id) == generation and self._is_smart_active(
            zone_id, smart_key, epoch
        )

    @callback
    def _is_recovery_active(
        self, zone_id: str, smart_key: str, epoch: int, recovery_gen: int
    ) -> bool:
        """Return whether this smart-scene recovery session is still active on `zone_id`."""
        return self._recovery_generations.get(zone_id) == recovery_gen and self._is_smart_active(
            zone_id, smart_key, epoch
        )

    @callback
    def _reschedule(self, zone: ZoneConfig, smart_key: str, now_utc: datetime) -> None:
        """Compute and arm the next boundary timer from `now_utc`."""
        try:
            window = self.current_window(zone, smart_key, now_utc)
        except (KeyError, ValueError) as err:
            _LOGGER.warning(
                "Smart scene %s on zone %s could not schedule next boundary: %s",
                smart_key,
                zone.zone_id,
                err,
            )
            return
        self._schedule_boundary(zone.zone_id, smart_key, window)

    @callback
    def _timezone(self) -> tzinfo:
        """Return Home Assistant's configured local timezone."""
        return dt_util.get_time_zone(self._hass.config.time_zone) or dt_util.get_default_time_zone()

    @callback
    def _solar_event_for_local_day(self, event: str, day: date, tz: tzinfo) -> datetime | None:
        """Return the UTC instant of `event` falling on local calendar date `day`, or None."""
        # get_astral_event_date queries astral by UTC date, which can land on an adjacent local
        # calendar day near the International Date Line or extreme longitudes
        for offset in (0, -1, 1):
            candidate = get_astral_event_date(self._hass, event, day + timedelta(days=offset))
            if candidate is not None and candidate.astimezone(tz).date() == day:
                return candidate
        return None

    @callback
    def _solar_for_day(self, day: date) -> tuple[datetime | None, datetime | None]:
        """Return UTC sunrise and sunset for a local calendar day."""
        tz = self._timezone()
        key = (
            day,
            str(tz),
            self._hass.config.latitude,
            self._hass.config.longitude,
            self._hass.config.elevation,
            get_astral_event_date,
        )
        if key in self._solar_cache:
            self._solar_cache.move_to_end(key)
            return self._solar_cache[key]
        result = (
            self._solar_event_for_local_day(SUN_EVENT_SUNRISE, day, tz),
            self._solar_event_for_local_day(SUN_EVENT_SUNSET, day, tz),
        )
        self._solar_cache[key] = result
        if len(self._solar_cache) > _SOLAR_CACHE_MAX_SIZE:
            self._solar_cache.popitem(last=False)
        return result
