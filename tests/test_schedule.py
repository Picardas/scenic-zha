"""Pure schedule calculation for smart scenes: DST, solar clamping, collisions and lead-in."""

import ast
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from custom_components.zha_scenes.builtin import SMART_SCENES
from custom_components.zha_scenes.models import (
    SMART_SCENE_KEYS,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
)
from custom_components.zha_scenes.schedule import (
    ResolvedSlot,
    ScheduleWindow,
    current_and_next_slot,
    resolve_day_slots,
)

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
SCHEDULE_FILE = (
    Path(__file__).resolve().parent.parent / "custom_components" / "zha_scenes" / "schedule.py"
)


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


def test_schedule_module_has_no_ha_or_zigpy_imports() -> None:
    tree = ast.parse(SCHEDULE_FILE.read_text(encoding="utf-8"))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    for name in imported:
        assert not name.startswith(("homeassistant", "zigpy"))


def test_smart_scene_models_roundtrip_and_zone_config_filtering() -> None:
    fixed = SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 30)
    assert fixed.to_dict() == {"kind": "time", "scene_key": "energize", "hour": 7, "minute": 30}
    assert SmartSceneSlot.from_dict(fixed.to_dict()) == fixed

    solar_zero = SmartSceneSlot(TimeSlotKind.SUNSET, "read")
    assert solar_zero.to_dict() == {"kind": "sunset", "scene_key": "read"}
    assert SmartSceneSlot.from_dict(solar_zero.to_dict()) == solar_zero

    solar_offset = SmartSceneSlot(TimeSlotKind.SUNRISE, "concentrate", offset_minutes=-15)
    assert solar_offset.to_dict() == {
        "kind": "sunrise",
        "scene_key": "concentrate",
        "offset_minutes": -15,
    }
    assert SmartSceneSlot.from_dict(solar_offset.to_dict()) == solar_offset

    schedule = SmartSceneSchedule("natural_light", (fixed, solar_zero, solar_offset), transition=45)
    assert SmartSceneSchedule.from_dict(schedule.to_dict()) == schedule

    empty_zone = ZoneConfig(group_id=1, entity_id="light.group")
    assert "smart_scenes" not in empty_zone.to_dict()
    assert ZoneConfig.from_dict(empty_zone.to_dict()).smart_scenes == []

    zone = ZoneConfig(group_id=1, entity_id="light.group", smart_scenes=["natural_light"])
    assert zone.to_dict()["smart_scenes"] == ["natural_light"]
    # unknown and duplicate smart scene keys are filtered to SMART_SCENE_KEYS
    loaded = ZoneConfig.from_dict(
        {
            "group_id": 1,
            "entity_id": "light.group",
            "smart_scenes": ["natural_light", "unknown_future", "natural_light", "golden_hours"],
        }
    )
    assert loaded.smart_scenes == ["natural_light", "golden_hours"]
    assert all(key in SMART_SCENE_KEYS for key in loaded.smart_scenes)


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


def test_resolve_day_slots_dst_spring_forward_gap() -> None:
    # Europe/Amsterdam springs forward on 2026-03-29: 02:00 CET -> 03:00 CEST (01:00 UTC)
    day = date(2026, 3, 29)
    slots = (
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 1, 30),
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 2, 30),  # inside spring-forward gap
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 4, 0),
    )
    resolved = resolve_day_slots(day, slots, AMSTERDAM, _fixed_solar())
    assert [(item.slot.scene_key, item.start_utc) for item in resolved] == [
        ("nightlight", datetime(2026, 3, 29, 0, 30, tzinfo=UTC)),  # 01:30 CET
        ("energize", datetime(2026, 3, 29, 1, 0, tzinfo=UTC)),  # snapped to 03:00 CEST
        ("concentrate", datetime(2026, 3, 29, 2, 0, tzinfo=UTC)),  # 04:00 CEST
    ]

    # when 02:30 (gap) collides with 03:00 at 01:00 UTC, the earlier zero-length slot is dropped
    colliding = (
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 1, 30),
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 2, 30),
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 3, 0),
    )
    resolved_colliding = resolve_day_slots(day, colliding, AMSTERDAM, _fixed_solar())
    assert [(item.slot.scene_key, item.start_utc) for item in resolved_colliding] == [
        ("nightlight", datetime(2026, 3, 29, 0, 30, tzinfo=UTC)),
        ("concentrate", datetime(2026, 3, 29, 1, 0, tzinfo=UTC)),
    ]


def test_resolve_day_slots_dst_fall_back_fold() -> None:
    # Europe/Amsterdam falls back on 2026-10-25: 02:00..02:59 occurs twice (CEST +2, then CET +1)
    day = date(2026, 10, 25)
    slots = (
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 1, 30),
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 2, 30),  # fold=0 -> 00:30 UTC
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 3, 0),  # CET +1 -> 02:00 UTC
    )
    resolved = resolve_day_slots(day, slots, AMSTERDAM, _fixed_solar())
    assert [(item.slot.scene_key, item.start_utc) for item in resolved] == [
        ("nightlight", datetime(2026, 10, 24, 23, 30, tzinfo=UTC)),
        ("energize", datetime(2026, 10, 25, 0, 30, tzinfo=UTC)),
        ("concentrate", datetime(2026, 10, 25, 2, 0, tzinfo=UTC)),
    ]


def test_resolve_day_slots_bidirectional_solar_clamping() -> None:
    # summer late sunset (22:05) in natural_light is clamped to following fixed 20:00 (relax),
    # dropping zero-length "read" so sunset never overtakes relax/rest
    summer = date(2026, 6, 21)
    natural = resolve_day_slots(
        summer, SMART_SCENES["natural_light"].slots, AMSTERDAM, _fixed_solar((5, 18), (22, 5))
    )
    assert [item.slot.scene_key for item in natural] == [
        "nightlight",
        "energize",
        "concentrate",
        "relax",
        "rest",
    ]

    # winter early sunset (14:48) in golden_hours is clamped up to preceding fixed 16:00 (shine),
    # dropping zero-length "shine" so bright daytime does not return after sunset
    winter = date(2026, 12, 21)
    golden = resolve_day_slots(
        winter, SMART_SCENES["golden_hours"].slots, AMSTERDAM, _fixed_solar((8, 45), (14, 48))
    )
    assert [item.slot.scene_key for item in golden] == [
        "nighttime",
        "arise",
        "storybook",
        "unwind",
        "sleepy",
    ]
    assert golden[2] == ResolvedSlot(
        start_utc=datetime(2026, 12, 21, 15, 0, tzinfo=UTC),  # 16:00 CET
        slot=SmartSceneSlot(TimeSlotKind.SUNSET, "storybook"),
    )

    # sunrise clamping in both directions between fixed 07:00 and 10:00
    sunrise_slots = (
        SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 7, 0),
        SmartSceneSlot(TimeSlotKind.SUNRISE, "energize"),
        SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
    )
    # early sunrise (05:00) clamps up to 07:00 -> drops nightlight
    early = resolve_day_slots(summer, sunrise_slots, AMSTERDAM, _fixed_solar((5, 0), (21, 0)))
    assert [item.slot.scene_key for item in early] == ["energize", "concentrate"]
    # late sunrise (10:30) clamps down to 10:00 -> drops energize
    late = resolve_day_slots(winter, sunrise_slots, AMSTERDAM, _fixed_solar((10, 30), (15, 0)))
    assert [item.slot.scene_key for item in late] == ["nightlight", "concentrate"]


def test_resolve_day_slots_polar_none_and_exact_collision() -> None:
    day = date(2026, 6, 21)
    resolved = resolve_day_slots(
        day, SMART_SCENES["natural_light"].slots, UTC, lambda _: (None, None)
    )
    assert [item.slot.scene_key for item in resolved] == [
        "nightlight",
        "energize",
        "concentrate",
        "relax",
        "rest",
    ]

    duplicate = (
        SmartSceneSlot(TimeSlotKind.TIME, "dimmed", 7, 0),
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
    )
    assert [
        item.slot.scene_key for item in resolve_day_slots(day, duplicate, UTC, _fixed_solar())
    ] == ["energize"]


def test_current_and_next_slot_lead_in_boundary_edges() -> None:
    schedule = SMART_SCENES["natural_light"]
    solar = _fixed_solar((6, 30), (18, 0), tz=UTC)
    # 10:00 concentrate has 60s lead-in -> fire_utc = 09:59:00 UTC
    fire_utc = datetime(2026, 4, 15, 9, 59, 0, tzinfo=UTC)
    sunset_fire = datetime(2026, 4, 15, 17, 59, 0, tzinfo=UTC)

    # 1 microsecond before fire_utc: still energize, next is concentrate at 09:59:00
    before = current_and_next_slot(fire_utc - timedelta(microseconds=1), schedule, UTC, solar)
    assert before == ScheduleWindow(
        current_slot=SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
        next_fire_utc=fire_utc,
        next_slot=SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
        transition=60.0,
    )

    # exact fire_utc, inside lead window, and exact slot.start_utc: already transitioned to
    # concentrate, next is sunset (read) at 17:59:00
    for instant in (
        fire_utc,
        fire_utc + timedelta(seconds=30),
        datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC),
    ):
        window = current_and_next_slot(instant, schedule, UTC, solar)
        assert window == ScheduleWindow(
            current_slot=SmartSceneSlot(TimeSlotKind.TIME, "concentrate", 10, 0),
            next_fire_utc=sunset_fire,
            next_slot=SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
            transition=60.0,
        )


def test_current_and_next_slot_transition_exceeds_gap() -> None:
    # 10:00 -> 10:00:30 gap is 30s, shorter than schedule.transition (60s)
    # Using solar offset to place a slot 30s after 10:00:00
    schedule = SmartSceneSchedule(
        "tight",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "energize", 10, 0),
            SmartSceneSlot(TimeSlotKind.SUNRISE, "concentrate"),
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 10, 5),
        ),
        transition=60,
    )

    def solar(day: date) -> tuple[datetime | None, datetime | None]:
        return (datetime(day.year, day.month, day.day, 10, 0, 30, tzinfo=UTC), None)

    # lead for concentrate = min(60, 30) = 30s -> fire_utc = 10:00:00 UTC!
    t_fire = datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC)
    before = current_and_next_slot(t_fire - timedelta(microseconds=1), schedule, UTC, solar)
    assert before.current_slot.scene_key == "energize"
    assert before.next_slot is not None
    assert before.next_slot.scene_key == "concentrate"
    assert before.next_fire_utc == t_fire
    assert before.transition == 30.0

    at_fire = current_and_next_slot(t_fire, schedule, UTC, solar)
    assert at_fire.current_slot.scene_key == "concentrate"
    assert at_fire.next_slot is not None
    assert at_fire.next_slot.scene_key == "relax"
    assert at_fire.next_fire_utc == datetime(2026, 4, 15, 10, 4, 0, tzinfo=UTC)
    assert at_fire.transition == 60.0


def test_current_and_next_slot_cross_day_collision_and_midnight_lead_in() -> None:
    # day - 1 sunset (23:30) + 30m offset lands exactly on day's 00:00 -> cross-day collision
    # drops earlier zero-length sunset slot and keeps day's 00:00 nightlight
    schedule = SmartSceneSchedule(
        "cross_day",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 0, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
            SmartSceneSlot(TimeSlotKind.SUNSET, "read", offset_minutes=30),
        ),
        transition=60,
    )
    solar = _fixed_solar((6, 0), (23, 30), tz=UTC)
    at_midnight_lead = datetime(2026, 4, 14, 23, 59, 0, tzinfo=UTC)
    window = current_and_next_slot(at_midnight_lead, schedule, UTC, solar)
    assert window.current_slot.scene_key == "nightlight"
    assert window.next_slot is not None
    assert window.next_slot.scene_key == "energize"
    assert window.next_fire_utc == datetime(2026, 4, 15, 6, 59, 0, tzinfo=UTC)


def test_current_and_next_slot_zero_transition_and_empty_error() -> None:
    zero = SmartSceneSchedule(
        "zero",
        (
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 0, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
        ),
        transition=0,
    )
    at_0659 = current_and_next_slot(
        datetime(2026, 4, 15, 6, 59, 59, tzinfo=UTC), zero, UTC, _fixed_solar()
    )
    assert at_0659.current_slot.scene_key == "nightlight"
    assert at_0659.next_fire_utc == datetime(2026, 4, 15, 7, 0, 0, tzinfo=UTC)
    assert at_0659.transition == 0.0

    empty = SmartSceneSchedule("empty", ())
    with pytest.raises(ValueError, match="no resolvable slots"):
        current_and_next_slot(datetime(2026, 4, 15, 12, 0, tzinfo=UTC), empty, UTC, _fixed_solar())


def test_resolve_day_slots_adjacent_solar_slots_clamped_to_same_bound() -> None:
    day = date(2026, 6, 21)
    slots = (
        SmartSceneSlot(TimeSlotKind.TIME, "energize", 7, 0),
        SmartSceneSlot(TimeSlotKind.SUNRISE, "concentrate"),
        SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
        SmartSceneSlot(TimeSlotKind.TIME, "rest", 12, 0),
    )
    # sunrise at 13:00 and sunset at 14:00 both clamp down to the 12:00 upper fixed bound ->
    # only the latest slot at 12:00 ("rest") survives deduplication
    resolved = resolve_day_slots(day, slots, UTC, _fixed_solar((13, 0), (14, 0), tz=UTC))
    assert [(item.slot.scene_key, item.start_utc) for item in resolved] == [
        ("energize", datetime(2026, 6, 21, 7, 0, tzinfo=UTC)),
        ("rest", datetime(2026, 6, 21, 12, 0, tzinfo=UTC)),
    ]

    # sunrise at 14:00 and sunset at 15:00 both clamp up to the 16:00 preceding fixed bound ->
    # earlier zero-length sunrise slot is dropped and sunset survives
    early_slots = (
        SmartSceneSlot(TimeSlotKind.TIME, "shine", 16, 0),
        SmartSceneSlot(TimeSlotKind.SUNRISE, "concentrate"),
        SmartSceneSlot(TimeSlotKind.SUNSET, "read"),
        SmartSceneSlot(TimeSlotKind.TIME, "rest", 22, 0),
    )
    clamped_up = resolve_day_slots(day, early_slots, UTC, _fixed_solar((14, 0), (15, 0), tz=UTC))
    assert [(item.slot.scene_key, item.start_utc) for item in clamped_up] == [
        ("read", datetime(2026, 6, 21, 16, 0, tzinfo=UTC)),
        ("rest", datetime(2026, 6, 21, 22, 0, tzinfo=UTC)),
    ]
