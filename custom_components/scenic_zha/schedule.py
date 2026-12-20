"""Pure schedule resolution for smart scenes, without Home Assistant or zigpy imports."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo

from .models import SmartSceneSchedule, SmartSceneSlot, TimeSlotKind

# given a local calendar date, returns (sunrise_utc, sunset_utc) with None when an event does
# not occur on that date (e.g. polar day or polar night)
type SolarLookup = Callable[[date], tuple[datetime | None, datetime | None]]


@dataclass(frozen=True, slots=True)
class ResolvedSlot:
    """
    A smart scene slot resolved to an exact UTC start instant.

    :param start_utc: UTC instant when the slot takes effect.
    :param slot: The schedule slot.
    """

    start_utc: datetime
    slot: SmartSceneSlot


@dataclass(frozen=True, slots=True)
class ScheduleWindow:
    """
    The active slot and the next scheduled transition at a point in time.

    :param current_slot: The slot active at `now_utc`.
    :param next_fire_utc: UTC instant when the lead-in transition to `next_slot` should start, or
        None when no later slot resolves within the lookahead window.
    :param next_slot: The next slot to transition to, or None when `next_fire_utc` is None.
    :param transition: Effective lead-in transition duration in seconds for `next_slot`.
    """

    current_slot: SmartSceneSlot
    next_fire_utc: datetime | None
    next_slot: SmartSceneSlot | None
    transition: float


def resolve_day_slots(
    day: date,
    slots: Sequence[SmartSceneSlot],
    tz: tzinfo,
    solar: SolarLookup,
) -> list[ResolvedSlot]:
    """
    Resolve a schedule's slots for one local calendar day into strictly ordered UTC instants.

    Fixed local times pick the first occurrence on fall-back DST folds and snap to the exact
    transition instant on spring-forward DST gaps. Solar slots (`sunrise` / `sunset` plus
    `offset_minutes`) are skipped when `solar(day)` returns None for that event, and clamped
    bidirectionally against the nearest surrounding fixed slots in `slots` (wrapping to the
    previous day's last fixed slot or the next day's first fixed slot for edge solar slots) so
    a late sunrise, early sunset or large offset never overtakes neighboring fixed boundaries.
    Exact UTC collisions drop the earlier zero-length slot.
    """
    fixed_utc: dict[int, datetime] = {
        index: _resolve_local_time(day, slot.hour, slot.minute, tz)
        for index, slot in enumerate(slots)
        if slot.kind is TimeSlotKind.TIME
    }
    sunrise_utc: datetime | None = None
    sunset_utc: datetime | None = None
    prev_day_last: datetime | None = None
    next_day_first: datetime | None = None
    if any(slot.kind is not TimeSlotKind.TIME for slot in slots):
        sunrise_utc, sunset_utc = solar(day)
        if fixed_utc:
            first_fixed = slots[min(fixed_utc)]
            last_fixed = slots[max(fixed_utc)]
            prev_day_last = _resolve_local_time(
                day - timedelta(days=1), last_fixed.hour, last_fixed.minute, tz
            )
            next_day_first = _resolve_local_time(
                day + timedelta(days=1), first_fixed.hour, first_fixed.minute, tz
            )

    resolved: list[tuple[datetime, int, SmartSceneSlot]] = []
    for index, slot in enumerate(slots):
        if slot.kind is TimeSlotKind.TIME:
            resolved.append((fixed_utc[index], index, slot))
            continue
        base = sunrise_utc if slot.kind is TimeSlotKind.SUNRISE else sunset_utc
        if base is None:
            continue
        start_utc = _clamp_solar_start(
            base.astimezone(UTC) + timedelta(minutes=slot.offset_minutes),
            index,
            fixed_utc,
            prev_day_last,
            next_day_first,
        )
        resolved.append((start_utc, index, slot))

    resolved.sort(key=lambda item: (item[0], item[1]))
    return _dedupe_resolved(
        [ResolvedSlot(start_utc=start, slot=slot) for start, _, slot in resolved]
    )


def current_and_next_slot(
    now_utc: datetime,
    schedule: SmartSceneSchedule,
    tz: tzinfo,
    solar: SolarLookup,
) -> ScheduleWindow:
    """
    Return the active slot and next boundary transition for `schedule` at `now_utc`.

    Builds a 3-day combined UTC timeline (`day - 1`, `day`, `day + 1` in `tz`) with cross-day
    timestamp collision deduplication (dropping the earlier zero-length slot), then applies
    Hue's lead-in transition (`lead = min(schedule.transition, prev_gap_seconds)`,
    `fire_utc = next_slot.start_utc - timedelta(seconds=lead)`). At `now_utc >= fire_utc` the
    boundary has been crossed, so the transitioned-to slot is active and the next slot follows.

    :raises ValueError: No slot resolves before or at `now_utc`.
    """
    now = now_utc.astimezone(UTC)
    local_day = now.astimezone(tz).date()
    timeline = _build_timeline(local_day, (-1, 0, 1), schedule.slots, tz, solar)
    if not timeline:
        raise ValueError(f"Smart scene {schedule.key!r} has no resolvable slots")

    triggers = _build_triggers(timeline, schedule.transition)
    if now < triggers[0][0]:
        # extreme positive solar offset on day - 1 can land after now; check day - 2
        timeline = _build_timeline(local_day, (-2, -1, 0, 1), schedule.slots, tz, solar)
        triggers = _build_triggers(timeline, schedule.transition)
        if not triggers or now < triggers[0][0]:
            raise ValueError(
                f"Smart scene {schedule.key!r} has no active slot at {now.isoformat()}"
            )

    active_index = 0
    for index, (fire_utc, _, _) in enumerate(triggers):
        if fire_utc <= now:
            active_index = index
        else:
            break

    current_slot = triggers[active_index][2].slot
    if active_index + 1 < len(triggers):
        next_fire_utc, next_transition, next_resolved = triggers[active_index + 1]
        return ScheduleWindow(
            current_slot=current_slot,
            next_fire_utc=next_fire_utc,
            next_slot=next_resolved.slot,
            transition=next_transition,
        )
    return ScheduleWindow(
        current_slot=current_slot,
        next_fire_utc=None,
        next_slot=None,
        transition=0.0,
    )


def _build_timeline(
    local_day: date,
    offsets: Sequence[int],
    slots: Sequence[SmartSceneSlot],
    tz: tzinfo,
    solar: SolarLookup,
) -> list[ResolvedSlot]:
    """Combine and stably deduplicate resolved slots across the given local day offsets."""
    combined: list[ResolvedSlot] = []
    for day_offset in offsets:
        combined.extend(resolve_day_slots(local_day + timedelta(days=day_offset), slots, tz, solar))
    combined.sort(key=lambda item: item.start_utc)
    return _dedupe_resolved(combined)


def _build_triggers(
    timeline: Sequence[ResolvedSlot], transition: int
) -> list[tuple[datetime, float, ResolvedSlot]]:
    """Return `(fire_utc, effective_transition, resolved_slot)` for each slot in `timeline`."""
    max_lead = max(0.0, float(transition))
    triggers: list[tuple[datetime, float, ResolvedSlot]] = []
    for index, item in enumerate(timeline):
        if index == 0:
            triggers.append((item.start_utc, 0.0, item))
        else:
            gap_seconds = (item.start_utc - timeline[index - 1].start_utc).total_seconds()
            lead = min(max_lead, gap_seconds)
            fire_utc = item.start_utc - timedelta(seconds=lead)
            triggers.append((fire_utc, lead, item))
    return triggers


def _dedupe_resolved(items: Sequence[ResolvedSlot]) -> list[ResolvedSlot]:
    """Drop the earlier zero-length slot whenever adjacent slots share an exact UTC timestamp."""
    deduped: list[ResolvedSlot] = []
    for item in items:
        if deduped and deduped[-1].start_utc == item.start_utc:
            deduped[-1] = item
        else:
            deduped.append(item)
    return deduped


def _clamp_solar_start(
    start_utc: datetime,
    index: int,
    fixed_utc: dict[int, datetime],
    prev_day_last: datetime | None,
    next_day_first: datetime | None,
) -> datetime:
    """Clamp a solar slot's UTC start against its surrounding fixed boundaries."""
    lower = _nearest_preceding(fixed_utc, index)
    if lower is None:
        lower = prev_day_last
    upper = _nearest_following(fixed_utc, index)
    if upper is None:
        upper = next_day_first
    if lower is None or upper is None or lower <= upper:
        if lower is not None and start_utc < lower:
            start_utc = lower
        if upper is not None and start_utc > upper:
            start_utc = upper
    return start_utc


def _nearest_preceding(fixed_utc: dict[int, datetime], index: int) -> datetime | None:
    """Return the UTC start time of the nearest fixed slot before `index`."""
    for candidate in range(index - 1, -1, -1):
        if candidate in fixed_utc:
            return fixed_utc[candidate]
    return None


def _nearest_following(fixed_utc: dict[int, datetime], index: int) -> datetime | None:
    """Return the UTC start time of the nearest fixed slot after `index`."""
    if not fixed_utc:
        return None
    for candidate in range(index + 1, max(fixed_utc) + 1):
        if candidate in fixed_utc:
            return fixed_utc[candidate]
    return None


def _resolve_local_time(day: date, hour: int, minute: int, tz: tzinfo) -> datetime:
    """
    Resolve a local wall clock time to UTC, handling DST folds and spring-forward gaps.

    On a fall-back fold the first occurrence (`fold=0`) is chosen. On a spring-forward gap where
    the wall time does not exist, the exact transition instant (start of the post-gap offset) is
    returned so slots stay monotonic with surrounding wall times.
    """
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz, fold=0)
    utc = local.astimezone(UTC)
    if utc.astimezone(tz).replace(tzinfo=None) == local.replace(tzinfo=None):
        return utc
    pre_offset = local.utcoffset()
    lo = int(local.replace(fold=1).astimezone(UTC).timestamp())
    hi = int(utc.timestamp())
    if lo > hi:
        lo, hi = hi, lo
    while lo < hi:
        mid = (lo + hi) // 2
        if datetime.fromtimestamp(mid, UTC).astimezone(tz).utcoffset() == pre_offset:
            lo = mid + 1
        else:
            hi = mid
    return datetime.fromtimestamp(lo, UTC)
