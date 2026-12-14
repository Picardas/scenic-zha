"""Runtime scheduler for smart scenes: slot transitions, restoration and teardown."""

from __future__ import annotations

from datetime import date, datetime, timedelta, tzinfo
import logging
from typing import TYPE_CHECKING

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_point_in_utc_time
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from .builtin import SMART_SCENES
from .const import DOMAIN, SIGNAL_SMART_SCENE_SLOT
from .engine import ActivationOutcome
from .models import (
    ActivationSource,
    Lamp,
    SceneKind,
    SmartSceneSchedule,
    SmartSceneSlot,
    ZoneConfig,
    ZoneStateRecord,
)
from .schedule import ScheduleWindow, current_and_next_slot
from .tracker import zone_is_definitely_off

if TYPE_CHECKING:
    from .manager import ZhaScenesManager

_LOGGER = logging.getLogger(__name__)

# closed union of scene kinds a smart scene slot may target
ALLOWED_SMART_SLOT_KINDS = frozenset({SceneKind.STANDARD, SceneKind.PALETTE, SceneKind.SAVED})


class SmartSceneRunner:
    """
    Runs smart scene schedules per zone, transitioning between slots on UTC boundary timers.

    Exposes `resolve_schedule` and `async_apply_slot` as stable seams for custom schedule editors
    and recovery flows.
    """

    def __init__(self, hass: HomeAssistant, manager: ZhaScenesManager) -> None:
        """Initialize the runner."""
        self._hass = hass
        self._manager = manager
        self._unsub_timers: dict[str, CALLBACK_TYPE] = {}
        self._unsub_catchups: dict[str, CALLBACK_TYPE] = {}
        self._generations: dict[str, int] = {}
        self._stop_epoch = 0

    @callback
    def resolve_schedule(self, zone: ZoneConfig, key: str) -> SmartSceneSchedule:
        """Return the schedule for a smart scene key on `zone`."""
        return zone.smart_scene_schedules.get(key, SMART_SCENES[key])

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
        context: Context | None = None,
        emit_activated: bool = False,
        lamps: list[Lamp] | None = None,
    ) -> ActivationOutcome:
        """
        Apply one slot of `smart_key` on `zone`; the caller must hold the zone's lock.

        Enforces the closed slot target union (`STANDARD | PALETTE | SAVED`) before touching any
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
            transition=transition,
            dynamic=False,
            context=context,
            source=ActivationSource.SMART,
            owner_key=smart_key,
            owner_kind=SceneKind.SMART,
            emit_activated=emit_activated,
            lamps=lamps,
        )

    async def async_activate_locked(
        self,
        zone: ZoneConfig,
        smart_key: str,
        *,
        brightness: int | None = None,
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
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="send_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        outcome = await self.async_apply_slot(
            zone,
            smart_key,
            window.current_slot,
            transition=transition,
            brightness=brightness,
            context=context,
            emit_activated=emit_activated,
            lamps=lamps,
        )
        self._schedule_boundary(zone.zone_id, smart_key, window)
        async_dispatcher_send(
            self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone.zone_id), window.current_slot.scene_key
        )
        return outcome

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
            return
        self._schedule_catchup(zone.zone_id, smart_key)

    @callback
    def stop_zone(self, zone_id: str) -> bool:
        """Cancel any active boundary timer or deferred catch-up for `zone_id`."""
        was_active = self._cancel_zone_callbacks(zone_id)
        self._bump_generation(zone_id)
        return was_active

    @callback
    def async_stop(self) -> None:
        """Cancel all active boundary timers and deferred catch-up callbacks."""
        self._stop_epoch += 1
        for unsub in self._unsub_timers.values():
            unsub()
        self._unsub_timers.clear()
        for unsub in self._unsub_catchups.values():
            unsub()
        self._unsub_catchups.clear()
        self._generations.clear()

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
    def _schedule_boundary(
        self,
        zone_id: str,
        smart_key: str,
        window: ScheduleWindow,
    ) -> None:
        """Arm the next UTC boundary timer for `zone_id`."""
        self._cancel_zone_callbacks(zone_id)
        generation = self._bump_generation(zone_id)
        if window.next_fire_utc is None or window.next_slot is None:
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
            self._hass.async_create_task(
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
    def _schedule_catchup(self, zone_id: str, smart_key: str) -> None:
        """Schedule a cancelable deferred catch-up tick after setup finishes."""
        self._cancel_zone_callbacks(zone_id)
        generation = self._bump_generation(zone_id)
        epoch = self._stop_epoch

        @callback
        def _on_catchup(_now: datetime) -> None:
            self._unsub_catchups.pop(zone_id, None)
            if self._stop_epoch != epoch or self._generations.get(zone_id) != generation:
                return
            self._hass.async_create_task(
                self._async_handle_catchup(zone_id, smart_key, epoch=epoch, generation=generation)
            )

        self._unsub_catchups[zone_id] = async_call_later(self._hass, 0, _on_catchup)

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
            try:
                if self._clear_if_untracked_zone_off(zone):
                    return
                target_slot = slot
                target_transition: float | None = transition
                try:
                    window = self.current_window(zone, smart_key, now)
                except KeyError, ValueError:
                    pass
                else:
                    if window.current_slot != slot:
                        # clock jumped or host suspended past later boundaries; catch up now
                        target_slot = window.current_slot
                        target_transition = None
                await self._async_dispatch_slot(
                    zone, smart_key, target_slot, transition=target_transition
                )
            finally:
                if self._is_still_active(zone_id, smart_key, epoch, generation):
                    self._reschedule(zone, smart_key, max(dt_util.utcnow(), scheduled_fire_utc))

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
                if self._clear_if_untracked_zone_off(
                    zone, force_check=record.smart_slot_scene is None
                ):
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
    ) -> None:
        """Apply one slot during a tick or catch-up, logging and skipping invalid/failed slots."""
        slot_kind = self._manager.resolve_scene_kind(zone, slot.scene_key)
        if slot_kind not in ALLOWED_SMART_SLOT_KINDS:
            _LOGGER.warning(
                "Smart scene %s on zone %s skipped missing or unsupported slot scene %s",
                smart_key,
                zone.zone_id,
                slot.scene_key,
            )
            return
        try:
            await self.async_apply_slot(
                zone,
                smart_key,
                slot,
                transition=transition,
                brightness=None,
                emit_activated=False,
            )
        except HomeAssistantError as err:
            _LOGGER.warning(
                "Smart scene %s on zone %s failed to apply slot %s: %s",
                smart_key,
                zone.zone_id,
                slot.scene_key,
                err,
            )
            return
        async_dispatcher_send(
            self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone.zone_id), slot.scene_key
        )

    @callback
    def _clear_if_untracked_zone_off(self, zone: ZoneConfig, *, force_check: bool = False) -> bool:
        """Clear an untracked zone whose lamps are all definitely off so ticks never re-light it."""
        if zone.track_manual_changes and not force_check:
            return False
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
    def _is_still_active(self, zone_id: str, smart_key: str, epoch: int, generation: int) -> bool:
        """Return whether this runner generation and the zone's smart scene are still active."""
        if self._stop_epoch != epoch or self._generations.get(zone_id) != generation:
            return False
        if zone_id not in self._manager.zones:
            return False
        record = self._manager.zone_record(zone_id)
        return record.active_kind is SceneKind.SMART and record.active_key == smart_key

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
        return (
            self._solar_event_for_local_day(SUN_EVENT_SUNRISE, day, tz),
            self._solar_event_for_local_day(SUN_EVENT_SUNSET, day, tz),
        )
