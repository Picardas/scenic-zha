"""Pure schedule calculation for smart scenes: DST, solar clamping and lead-in."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from custom_components.scenic_zha.builtin import SMART_SCENES
from custom_components.scenic_zha.models import SmartSceneSchedule, SmartSceneSlot, TimeSlotKind
from custom_components.scenic_zha.schedule import (
    ResolvedSlot,
    ScheduleWindow,
    current_and_next_slot,
    resolve_day_slots,
)

AMSTERDAM = ZoneInfo("Europe/Amsterdam")


def _fixed_solar(
    sunrise: tuple[int, int] | None = (6, 30),
    sunset: tuple[int, int] | None = (18, 30),
    tz: ZoneInfo = AMSTERDAM,
):
    """Return a solar lookup with fixed local clock times on every requested date."""

    def lookup(day: date) -> tuple[datetime | None, datetime | None]:
        sr = (
            None
            if sunrise is None
            else datetime(
                day.year, day.month, day.day, sunrise[0], sunrise[1], tzinfo=tz
            ).astimezone(UTC)
        )
        ss = (
            None
            if sunset is None
            else datetime(day.year, day.month, day.day, sunset[0], sunset[1], tzinfo=tz).astimezone(
                UTC
            )
        )
        return sr, ss

    return lookup


def test_resolve_day_slots_fixed_and_solar_with_offsets() -> None:
    day = date(2026, 4, 15)  # CEST (UTC+2)
    slots = (
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 0, 0),
        SmartSceneSlot(TimeSlotKind.SUNRISE, "energize", offset_minutes=30),
        SmartSceneSlot(TimeSlotKind.SUNSET, "read", offset_minutes=-20),
        SmartSceneSlot(TimeSlotKind.TIME, "rest", 22, 0),
    )
    resolved = resolve_day_slots(day, slots, AMSTERDAM, _fixed_solar((6, 45), (20, 30)))
    assert [(item.slot.scene_key, item.start_utc) for item in resolved] == [
        ("nightlight", datetime(2026, 4, 14, 22, 0, tzinfo=UTC)),
        ("energize", datetime(2026, 4, 15, 5, 15, tzinfo=UTC)),  # 07:15 CEST
        ("read", datetime(2026, 4, 15, 18, 10, tzinfo=UTC)),  # 20:10 CEST
        ("rest", datetime(2026, 4, 15, 20, 0, tzinfo=UTC)),  # 22:00 CEST
    ]
    # polar day or night: solar slots are left out
    polar = resolve_day_slots(day, slots, AMSTERDAM, lambda _: (None, None))
    assert [item.slot.scene_key for item in polar] == ["nightlight", "rest"]


def test_resolve_day_slots_across_dst_changes() -> None:
    slots = (
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 1, 30),
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 2, 30),
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 4, 0),
    )
    # Europe/Amsterdam springs forward on 2026-03-29: 02:30 falls in the gap
    spring = resolve_day_slots(date(2026, 3, 29), slots, AMSTERDAM, _fixed_solar())
    assert [(item.slot.scene_key, item.start_utc) for item in spring] == [
        ("nightlight", datetime(2026, 3, 29, 0, 30, tzinfo=UTC)),  # 01:30 CET
        ("energize", datetime(2026, 3, 29, 1, 0, tzinfo=UTC)),  # snapped to 03:00 CEST
        ("concentrate", datetime(2026, 3, 29, 2, 0, tzinfo=UTC)),  # 04:00 CEST
    ]
    # and falls back on 2026-10-25: 02:30 occurs twice and the first one counts
    fall = resolve_day_slots(date(2026, 10, 25), slots, AMSTERDAM, _fixed_solar())
    assert [(item.slot.scene_key, item.start_utc) for item in fall] == [
        ("nightlight", datetime(2026, 10, 24, 23, 30, tzinfo=UTC)),
        ("energize", datetime(2026, 10, 25, 0, 30, tzinfo=UTC)),
        ("concentrate", datetime(2026, 10, 25, 3, 0, tzinfo=UTC)),
    ]


def test_resolve_day_slots_clamps_solar_slots_between_fixed_ones() -> None:
    # a late summer sunset does not overtake the fixed 20:00 relax: read is dropped
    summer = resolve_day_slots(
        date(2026, 6, 21),
        SMART_SCENES["natural_light"].slots,
        AMSTERDAM,
        _fixed_solar((5, 18), (22, 5)),
    )
    assert [item.slot.scene_key for item in summer] == [
        "nightlight",
        "energize",
        "concentrate",
        "relax",
        "rest",
    ]
    # an early winter sunset is clamped up to the fixed 16:00 shine, which is dropped
    winter = resolve_day_slots(
        date(2026, 12, 21),
        SMART_SCENES["golden_hours"].slots,
        AMSTERDAM,
        _fixed_solar((8, 45), (14, 48)),
    )
    assert [item.slot.scene_key for item in winter] == [
        "nighttime",
        "arise",
        "storybook",
        "unwind",
        "sleepy",
    ]
    assert winter[2] == ResolvedSlot(
        start_utc=datetime(2026, 12, 21, 15, 0, tzinfo=UTC),  # 16:00 CET
        slot=SmartSceneSlot(TimeSlotKind.SUNSET, "storybook"),
    )


def test_current_and_next_slot_starts_the_transition_early() -> None:
    schedule = SMART_SCENES["natural_light"]
    solar = _fixed_solar((6, 30), (18, 0), tz=UTC)
    # 10:00 concentrate fades in over 60 s, so it fires at 09:59
    fire_utc = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)

    before = current_and_next_slot(fire_utc - timedelta(microseconds=1), schedule, UTC, solar)
    assert before == ScheduleWindow(
        current_slot=SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
        next_fire_utc=fire_utc,
        next_slot=SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
        transition=60.0,
    )
    assert current_and_next_slot(fire_utc, schedule, UTC, solar) == ScheduleWindow(
        current_slot=SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
        next_fire_utc=datetime(2026, 4, 15, 17, 59, 0, tzinfo=UTC),
        next_slot=SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
        transition=60.0,
    )


def test_edge_solar_slot_is_clamped_by_adjacent_days_fixed_slots() -> None:
    leading = (
        SmartSceneSlot(TimeSlotKind.SUNRISE, "energize", offset_minutes=-720),
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 9, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "rest", 22, 0),
    )
    utc_solar = _fixed_solar((7, 0), (19, 0), tz=UTC)
    resolved = resolve_day_slots(date(2026, 4, 15), leading, UTC, utc_solar)
    assert [(item.slot.scene_key, item.start_utc) for item in resolved] == [
        ("energize", datetime(2026, 4, 14, 22, 0, tzinfo=UTC)),
        ("concentrate", datetime(2026, 4, 15, 9, 0, tzinfo=UTC)),
        ("rest", datetime(2026, 4, 15, 22, 0, tzinfo=UTC)),
    ]
    # 07:00 sunrise - 720 min would be 19:00 the day before, which must not overtake 22:00
    window = current_and_next_slot(
        datetime(2026, 4, 14, 20, 0, tzinfo=UTC),
        SmartSceneSchedule("natural_light", leading, transition=60),
        UTC,
        utc_solar,
    )
    assert window.current_slot == leading[1]
    assert window.next_slot == leading[0]
    assert window.next_fire_utc == datetime(2026, 4, 14, 21, 59, 0, tzinfo=UTC)

    # DST spring-forward (2026-03-29): adjacent bounds resolve in local wall time, not +/-24 h
    spring_leading = resolve_day_slots(
        date(2026, 3, 29), leading, AMSTERDAM, _fixed_solar((7, 0), (19, 0))
    )
    assert spring_leading[0] == ResolvedSlot(
        start_utc=datetime(2026, 3, 28, 21, 0, tzinfo=UTC),  # 22:00 CET on 2026-03-28
        slot=leading[0],
    )
    trailing = (
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 12, 0),
        SmartSceneSlot(TimeSlotKind.SUNSET, "read", offset_minutes=720),
    )
    spring_trailing = resolve_day_slots(
        date(2026, 3, 28), trailing, AMSTERDAM, _fixed_solar((7, 0), (19, 30))
    )
    assert spring_trailing[-1] == ResolvedSlot(
        start_utc=datetime(2026, 3, 29, 5, 0, tzinfo=UTC),  # 07:00 CEST on 2026-03-29
        slot=trailing[-1],
    )

    # legacy solar-only schedules have no fixed slots and resolve without error
    solar_only = (
        SmartSceneSlot(TimeSlotKind.SUNRISE, "energize"),
        SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
    )
    resolved_solar_only = resolve_day_slots(date(2026, 4, 15), solar_only, UTC, utc_solar)
    assert [(item.slot.scene_key, item.start_utc) for item in resolved_solar_only] == [
        ("energize", datetime(2026, 4, 15, 7, 0, tzinfo=UTC)),
        ("read", datetime(2026, 4, 15, 19, 0, tzinfo=UTC)),
    ]
