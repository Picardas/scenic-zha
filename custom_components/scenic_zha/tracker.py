"""
Whether zones still show the scene they were set to.

Lamps do not report what scene they run, so a zone shows its scene until something from
outside the integration changes it: its lamps are switched off, a service call gives them
another colour, or they report a colour that does not fit the scene. Starting a scene on lamps
that another zone shares also ends that zone's scene.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
import math
from typing import Any

from homeassistant.components.light import (
    ATTR_COLOR_MODE,
    ATTR_COLOR_NAME,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    ATTR_PROFILE,
    ATTR_RGB_COLOR,
    ATTR_RGBW_COLOR,
    ATTR_RGBWW_COLOR,
    ATTR_WHITE,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.const import (
    ATTR_AREA_ID,
    ATTR_DEVICE_ID,
    ATTR_DOMAIN,
    ATTR_ENTITY_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
    ATTR_SERVICE,
    ATTR_SERVICE_DATA,
    ENTITY_MATCH_ALL,
    ENTITY_MATCH_NONE,
    EVENT_CALL_SERVICE,
    SERVICE_TOGGLE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    async_call_later,
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids
from homeassistant.util import dt as dt_util
from homeassistant.util.color import color_temperature_kelvin_to_mired

from .engine import SCENE_TRANSITION, ActivationOutcome, LampTarget, TransportError
from .models import Lamp, LampKind, ZoneConfig
from .protocol import MAX_LEVEL, StaticSceneContent, nearest_planckian_mireds, planckian_xy

_LOGGER = logging.getLogger(__name__)

# seconds after a start's transition in which reports of the lamps still settling are ignored
GRACE_MARGIN_SECONDS = 3.0
# how far a lamp's reported colour may drift from its adopted colour, in CIE xy
XY_TOLERANCE = 0.02
# how far a lamp's reported colour temperature may drift from the scene's, in mired
MIRED_TOLERANCE = 15
# relative tolerance for extended-range colour temperatures (> 500 mired)
MIRED_RELATIVE_TOLERANCE = 0.03
# smallest change of a reported colour, in CIE xy, that counts as a new colour
XY_CHANGE_EPSILON = 1e-4

# lightweight current_level polling during long fades (transition >= 30 s)
FADE_POLL_MIN_TRANSITION = 30.0
FADE_POLL_INITIAL_DELAY = 2.0
FADE_POLL_FINAL_DELAY = 2.0
FADE_POLL_MIN_INTERVAL = 15.0
FADE_POLL_MAX_INTERVAL = 60.0
FADE_POLL_END_MARGIN = 5.0
FADE_POLL_LAMP_GAP = 0.2
FADE_POLL_MIN_STALL_STEP = 1.5
FADE_POLL_MAX_STALLS = 2

# light service data that changes the colour of a lamp; brightness, transition and switching on
# or off leave the scene's colours alone
COLOR_SERVICE_ATTRIBUTES = frozenset(
    {
        ATTR_XY_COLOR,
        ATTR_HS_COLOR,
        ATTR_RGB_COLOR,
        ATTR_RGBW_COLOR,
        ATTR_RGBWW_COLOR,
        ATTR_COLOR_NAME,
        ATTR_COLOR_TEMP_KELVIN,
        ATTR_WHITE,
        ATTR_PROFILE,
        ATTR_EFFECT,
    }
)
# service data that targets devices, areas, floors or labels instead of entities
_INDIRECT_TARGETS = (ATTR_DEVICE_ID, ATTR_AREA_ID, ATTR_FLOOR_ID, ATTR_LABEL_ID)
# colour modes in which a lamp reports a colour rather than a colour temperature
_COLOR_MODES = frozenset({ColorMode.XY, ColorMode.HS})


@dataclass(frozen=True, slots=True)
class ExpectedColor:
    """
    The colour or colour temperature a lamp should show for a scene.

    :param xy: Colour as CIE 1931 xy.
    :param mireds: Colour temperature in mired, within what the lamp can show.
    :param baseline_adopted: Whether `xy` is a colour the lamp reported; lamps show a colour
        out of their gamut as the nearest one they can, so the first reported colour is taken
        as the scene's.
    """

    xy: tuple[float, float] | None = None
    mireds: int | None = None
    baseline_adopted: bool = False


@dataclass(frozen=True, slots=True)
class ExpectedLamps:
    """
    What the lamps of a zone should show for a scene.

    :param on_entities: Lamps the scene switches on.
    :param animating_entities: Lamps that animate a palette.
    :param colors: Colour or colour temperature of each lamp that shows one still.
    """

    on_entities: frozenset[str]
    animating_entities: frozenset[str]
    colors: dict[str, ExpectedColor]


@dataclass(slots=True)
class ZoneActiveState:
    """
    A zone that shows a scene, as the tracker watches it.

    :param key: Key of the scene the zone shows.
    :param grace_until: Until when colour reports of the lamps are ignored, as they settle.
    :param tracked_entities: Light entities of all lamps of the zone, available or not.
    :param expected_on_entities: Lamps the scene switched on.
    :param animating_entities: Lamps that animate a palette or Hue effect.
    :param expected_colors: Colour or colour temperature of each lamp that shows one still.
    :param allow_animating_color_temp: Whether animating lamps may change to colour
        temperature without ending the scene (for Hue effects with colour-temperature presets).
    :param unsub_members: Stops listening to the lamps' states; set once the zone is tracked.
    :param suppressed_until: Per-entity UTC deadlines until which colour-drift reports are
        ignored (for example while a re-powered lamp is being caught up).
    """

    key: str
    grace_until: datetime
    tracked_entities: frozenset[str]
    expected_on_entities: frozenset[str]
    animating_entities: frozenset[str]
    expected_colors: dict[str, ExpectedColor]
    allow_animating_color_temp: bool = False
    unsub_members: CALLBACK_TYPE | None = None
    suppressed_until: dict[str, datetime] = field(default_factory=dict)


@callback
def zone_is_definitely_off(hass: HomeAssistant, expected_on_entities: Iterable[str]) -> bool:
    """
    Return whether the lamps a scene switched on are off now.

    At least one of them must be off and none on: a lamp that is unavailable or has no state
    tells nothing, like after a ZHA reload or a power cut by a wall switch.
    """
    any_off = False
    for entity_id in expected_on_entities:
        if (state := hass.states.get(entity_id)) is None:
            continue
        if state.state == STATE_ON:
            return False
        any_off = any_off or state.state == STATE_OFF
    return any_off


def expected_lamps(lamps: Sequence[Lamp], outcome: ActivationOutcome) -> ExpectedLamps:
    """
    Return what the lamps of a zone should show after a scene start.

    :param lamps: Lamps of the zone, unavailable ones included.
    :param outcome: What the start set the lamps to.
    """
    on: set[str] = set()
    colors: dict[str, ExpectedColor] = {}
    for lamp in lamps:
        if (content := outcome.static_contents.get(lamp.ieee)) is not None:
            if not _switched_on(lamp, content):
                continue
            if lamp.entity_id in outcome.animating:
                on.add(lamp.entity_id)
                continue
            expected = _static_color(lamp, content)
        elif (target := outcome.targets.get(lamp.ieee)) is not None:
            if lamp.entity_id in outcome.animating:
                on.add(lamp.entity_id)
                continue
            expected = _target_color(lamp, target)
        else:
            continue
        on.add(lamp.entity_id)
        if expected is not None:
            colors[lamp.entity_id] = expected
    return ExpectedLamps(frozenset(on), frozenset(outcome.animating), colors)


class ZoneStateTracker:
    """
    Watches the zones that show a scene and reports those that stop showing it.

    A zone stops showing its scene when all lamps the scene switched on are off, when a light
    service call changes the colour of one of its lamps, when a lamp that shows a colour still
    reports another one, when an animating lamp drops to a colour temperature, or when another
    zone starts a scene on lamps it shares.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        zones: Mapping[str, ZoneConfig],
        on_clear: Callable[[str, Context | None], None],
    ) -> None:
        """
        Initialize the tracker.

        :param zones: The zones by zone id; the tracker reads it, it does not keep a copy.
        :param on_clear: Called with the zone id and the context of the change when a zone
            stops showing its scene.
        """
        self._hass = hass
        self._zones = zones
        self._on_clear = on_clear
        self._active: dict[str, ZoneActiveState] = {}
        # zone id -> id of the context of the start that runs on it
        self._in_flight: dict[str, str] = {}
        # zone id -> context id and the rooms inside the zone its start marked in flight
        self._nested_flights: dict[str, tuple[str, list[str]]] = {}
        self._unsub_service: CALLBACK_TYPE | None = None

    @callback
    def begin_activation(self, zone_id: str, context_id: str, nested: Iterable[str] = ()) -> None:
        """
        Ignore what a start on a zone does to its lamps until it ends.

        :param nested: Zones inside the zone that show the start too; the start is ignored on
            those not in flight for a start of their own.
        """
        if prev := self._nested_flights.pop(zone_id, None):
            prev_context, prev_marked = prev
            for other in prev_marked:
                if self._in_flight.get(other) == prev_context:
                    self._in_flight.pop(other, None)
        self._in_flight[zone_id] = context_id
        marked = [other for other in nested if other not in self._in_flight]
        self._in_flight.update(dict.fromkeys(marked, context_id))
        self._nested_flights[zone_id] = (context_id, marked)

    @callback
    def end_activation(self, zone_id: str, context_id: str | None = None) -> list[str]:
        """
        End a start on a zone, whether or not it worked.

        Returns the zone ids (including `zone_id` and any nested zones) whose in-flight
        marker was cleared.
        """
        unmarked: list[str] = []
        if (
            context_id is None or self._in_flight.get(zone_id) == context_id
        ) and self._in_flight.pop(zone_id, None) is not None:
            unmarked.append(zone_id)
        nested = self._nested_flights.get(zone_id)
        if nested is not None and (context_id is None or nested[0] == context_id):
            nested_ctx, marked = self._nested_flights.pop(zone_id)
            for other in marked:
                if self._in_flight.get(other) == nested_ctx:
                    del self._in_flight[other]
                    unmarked.append(other)
        return unmarked

    @callback
    def check_zone_off(self, zone_id: str) -> None:
        """Invalidate a tracked zone if every expected-on lamp turned off while in flight."""
        if zone_id in self._in_flight or (state := self._active.get(zone_id)) is None:
            return
        if zone_is_definitely_off(self._hass, state.expected_on_entities):
            self._invalidate(zone_id, None)

    @callback
    def expected_on(self, zone_id: str) -> frozenset[str]:
        """Return the lamps the scene of a watched zone switched on."""
        state = self._active.get(zone_id)
        return frozenset() if state is None else state.expected_on_entities

    @callback
    def suppress_lamp(self, zone_id: str, entity_id: str, duration: float) -> None:
        """Ignore colour-drift reports from `entity_id` on `zone_id` for `duration` seconds."""
        if (state := self._active.get(zone_id)) is None:
            return
        deadline = dt_util.utcnow() + timedelta(seconds=duration)
        existing = state.suppressed_until.get(entity_id)
        state.suppressed_until[entity_id] = (
            deadline if existing is None else max(existing, deadline)
        )

    @callback
    def clear_lamp_expectation(self, zone_id: str, entity_id: str) -> None:
        """Stop checking colour drift for `entity_id` on `zone_id` while keeping other lamps."""
        if (state := self._active.get(zone_id)) is None:
            return
        state.expected_colors.pop(entity_id, None)
        state.suppressed_until.pop(entity_id, None)

    @callback
    def record_activation(
        self,
        zone_id: str,
        key: str,
        lamps: Sequence[Lamp],
        outcome: ActivationOutcome,
        *,
        transition: float | None,
        context: Context,
        allow_animating_color_temp: bool = False,
        keep: Collection[str] = (),
    ) -> None:
        """
        Watch a zone that started a scene.

        Zones that share lamps with it stop showing their scene, except those in `keep`.

        :param key: Key of the scene the zone shows.
        :param lamps: Lamps of the zone, unavailable ones included.
        :param outcome: What the start set the lamps to.
        :param transition: Transition time of the start in seconds.
        :param context: Context of the start.
        :param keep: Zones that show the same scene on lamps inside this zone's; they stay watched.
        :param allow_animating_color_temp: Whether animating lamps may change to colour
            temperature without clearing the zone.
        """
        tracked = frozenset(lamp.entity_id for lamp in lamps)
        for other_id, other in list(self._active.items()):
            if other_id != zone_id and other_id not in keep and other.tracked_entities & tracked:
                self._invalidate(other_id, context)
        self.clear_zone(zone_id)
        if self._in_flight.get(zone_id) == context.id:
            self._in_flight.pop(zone_id, None)
        expected = expected_lamps(lamps, outcome)
        seconds = (
            transition if transition is not None else SCENE_TRANSITION / 10
        ) + GRACE_MARGIN_SECONDS
        self._track(
            zone_id,
            ZoneActiveState(
                key=key,
                grace_until=dt_util.utcnow() + timedelta(seconds=seconds),
                tracked_entities=tracked,
                expected_on_entities=expected.on_entities,
                animating_entities=expected.animating_entities,
                expected_colors=dict(expected.colors),
                allow_animating_color_temp=allow_animating_color_temp,
            ),
        )

    @callback
    def restore_zone(
        self,
        zone_id: str,
        key: str,
        lamps: Sequence[Lamp],
        expected: ExpectedLamps,
        *,
        allow_animating_color_temp: bool = False,
    ) -> None:
        """
        Watch a zone that showed a scene before Home Assistant restarted.

        Expected colours stay un-adopted so each lamp adopts the first changed colour report
        (including ZHA's first poll after a ZCL recall) rather than taking a stale state as the
        baseline, and a report in colour temperature still clears the zone.

        :param key: Key of the scene the zone shows.
        :param lamps: Lamps of the zone, unavailable ones included.
        :param expected: What the lamps should show for the scene.
        :param allow_animating_color_temp: Whether animating lamps may change to colour
            temperature without clearing the zone.
        """
        self.clear_zone(zone_id)
        self._track(
            zone_id,
            ZoneActiveState(
                key=key,
                grace_until=dt_util.utcnow(),
                tracked_entities=frozenset(lamp.entity_id for lamp in lamps),
                expected_on_entities=expected.on_entities,
                animating_entities=expected.animating_entities,
                expected_colors=dict(expected.colors),
                allow_animating_color_temp=allow_animating_color_temp,
            ),
        )

    @callback
    def clear_zone(self, zone_id: str) -> None:
        """Stop watching a zone; does nothing for a zone that is not watched."""
        if (state := self._active.pop(zone_id, None)) is not None and state.unsub_members:
            state.unsub_members()
        if self._unsub_service is not None and not self._active:
            self._unsub_service()
            self._unsub_service = None

    @callback
    def async_stop(self) -> None:
        """Stop watching all zones and light service calls."""
        for zone_id in list(self._active):
            self.clear_zone(zone_id)
        self._in_flight.clear()
        self._nested_flights.clear()
        if self._unsub_service is not None:
            self._unsub_service()
            self._unsub_service = None

    @callback
    def _track(self, zone_id: str, state: ZoneActiveState) -> None:
        """Keep a zone's state and listen to its lamps."""
        self._active[zone_id] = state
        if self._unsub_service is None:
            self._unsub_service = self._hass.bus.async_listen(
                EVENT_CALL_SERVICE, self._handle_service_call, event_filter=_is_color_call
            )

        @callback
        def _member_changed(event: Event[EventStateChangedData]) -> None:
            self._handle_member_state(zone_id, event)

        state.unsub_members = async_track_state_change_event(
            self._hass, state.tracked_entities, _member_changed
        )

    @callback
    def _invalidate(self, zone_id: str, context: Context | None) -> None:
        """Stop watching a zone and report that it no longer shows its scene."""
        _LOGGER.debug("Zone %s no longer shows its scene", zone_id)
        self.clear_zone(zone_id)
        self._on_clear(zone_id, context)

    @callback
    def _is_on(self, entity_id: str) -> bool:
        """Return whether an entity's current Home Assistant state is on."""
        state = self._hass.states.get(entity_id)
        return state is not None and state.state == STATE_ON

    @callback
    def _handle_service_call(self, event: Event[Mapping[str, Any]]) -> None:
        """End the scene of the zones whose lamps a light service call gives another colour."""
        zone_ids = [
            zone_id for zone_id in self._active if self._watches_call(zone_id, event.context)
        ]
        if not zone_ids:
            return
        targeted = _targeted_entities(self._hass, event.data.get(ATTR_SERVICE_DATA) or {})
        is_toggle = event.data.get(ATTR_SERVICE) == SERVICE_TOGGLE
        registry = er.async_get(self._hass)
        for zone_id in zone_ids:
            # what reports a cleared zone may change the zones that are watched
            if (state := self._active.get(zone_id)) is None:
                continue
            zone_entities = self._zone_entities(registry, zone_id, state)
            matched = zone_entities if targeted is None else zone_entities & targeted
            if is_toggle:
                matched = frozenset(
                    entity_id for entity_id in matched if not self._is_on(entity_id)
                )
            if matched:
                self._invalidate(zone_id, event.context)

    @callback
    def _watches_call(self, zone_id: str, context: Context) -> bool:
        """Return whether a service call may end a zone's scene; the zone's own start may not."""
        if zone_id not in self._zones:
            return False
        in_flight = self._in_flight.get(zone_id)
        return in_flight is None or in_flight != context.id

    @callback
    def _zone_entities(
        self, registry: er.EntityRegistry, zone_id: str, state: ZoneActiveState
    ) -> frozenset[str]:
        """Return the light entities of a zone: its group or single light and its lamps."""
        zone = self._zones[zone_id]
        if (resolved := er.async_resolve_entity_id(registry, zone.entity_id)) is None:
            return state.tracked_entities
        return state.tracked_entities | {resolved}

    @callback
    def _handle_member_state(self, zone_id: str, event: Event[EventStateChangedData]) -> None:
        """End a zone's scene when its lamps are switched off or show a colour that misfits."""
        state = self._active.get(zone_id)
        zone = self._zones.get(zone_id)
        if state is None or zone is None:
            return
        if zone_id in self._in_flight or (new_state := event.data["new_state"]) is None:
            return
        if new_state.state != STATE_ON:
            # leaving on counts even while the lamps settle; unavailable lamps alone tell nothing
            if zone_is_definitely_off(self._hass, state.expected_on_entities):
                self._invalidate(zone_id, event.context)
            return
        entity_id = event.data["entity_id"]
        now = dt_util.utcnow()
        if (until := state.suppressed_until.get(entity_id)) is not None:
            if now < until:
                return
            state.suppressed_until.pop(entity_id, None)
        old_state = event.data["old_state"]
        if (
            now < state.grace_until
            or old_state is None
            or old_state.state != STATE_ON
            # right after a scene recall ZHA reports the new brightness with the colour
            # attributes of before the recall, until the next poll
            or not _color_changed(old_state, new_state)
        ):
            return
        if _misfits(state, entity_id, old_state, new_state):
            self._invalidate(zone_id, event.context)


def _switched_on(lamp: Lamp, content: StaticSceneContent) -> bool:
    """Return whether a standard or saved scene switches a lamp on."""
    # an on/off light is switched on only at the full level, as the scene recall does
    return content.on and (lamp.kind is not LampKind.ON_OFF or content.level >= MAX_LEVEL)


def _static_color(lamp: Lamp, content: StaticSceneContent) -> ExpectedColor | None:
    """Return what a lamp should show for a standard or saved scene."""
    if lamp.kind in (LampKind.PLAIN, LampKind.ON_OFF):
        return None
    if content.xy is not None:
        if lamp.kind is LampKind.COLOR_TEMP:
            return ExpectedColor(
                mireds=nearest_planckian_mireds(content.xy, lamp.min_mireds, lamp.max_mireds)
            )
        return ExpectedColor(xy=content.xy)
    if content.mireds is not None:
        if lamp.max_mireds is not None:
            return ExpectedColor(mireds=_clamped_mireds(lamp, content.mireds))
        if lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
            return ExpectedColor(xy=planckian_xy(content.mireds))
    return None


def _target_color(lamp: Lamp, target: LampTarget) -> ExpectedColor | None:
    """Return what a lamp that does not animate should show for a palette's start state."""
    if lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
        return ExpectedColor(xy=target.xy)
    if lamp.kind is LampKind.COLOR_TEMP:
        mireds = (
            _clamped_mireds(lamp, target.mirek)
            if target.mirek
            else nearest_planckian_mireds(target.xy, lamp.min_mireds, lamp.max_mireds)
        )
        return ExpectedColor(mireds=mireds)
    # plain and on/off lamps report no colour
    return None


def _clamped_mireds(lamp: Lamp, mireds: int) -> int:
    """Return the colour temperature a lamp shows when set to one, within its range."""
    if lamp.max_mireds is not None:
        mireds = min(mireds, lamp.max_mireds)
    if lamp.min_mireds is not None:
        mireds = max(mireds, lamp.min_mireds)
    return mireds


def fade_poll_offsets(transition: float) -> list[float]:
    """
    Return the seconds after fade start when `current_level` should be polled.

    Returns an empty list for transitions shorter than `FADE_POLL_MIN_TRANSITION`.
    """
    if transition < FADE_POLL_MIN_TRANSITION:
        return []
    interval = _fade_poll_interval(transition)
    offsets = [FADE_POLL_INITIAL_DELAY]
    step = 1
    while (tick := step * interval) <= transition - FADE_POLL_END_MARGIN:
        offsets.append(tick)
        step += 1
    offsets.append(transition + FADE_POLL_FINAL_DELAY)
    return offsets


def _fade_poll_interval(transition: float) -> float:
    """Return the scaled polling interval in seconds for a fade of `transition` seconds."""
    return min(FADE_POLL_MAX_INTERVAL, max(FADE_POLL_MIN_INTERVAL, transition / 6.0))


def _update_lamp_stall(lamp_state: _FadeLampState, level: int, total_intervals: float) -> bool:
    """Update stall tracking for one reading; return True when the lamp should be dropped."""
    if lamp_state.initial_level is None:
        lamp_state.initial_level = level
    if lamp_state.last_level is not None and level == lamp_state.last_level:
        if level == lamp_state.target_level:
            return True
        lamp_state.stall_count += 1
        return (
            abs(lamp_state.target_level - lamp_state.initial_level) / total_intervals
            >= FADE_POLL_MIN_STALL_STEP
            and lamp_state.stall_count >= FADE_POLL_MAX_STALLS
        )
    lamp_state.last_level = level
    lamp_state.stall_count = 0
    return False


@dataclass(slots=True)
class _FadeLampState:
    """Per-lamp progress tracked while polling a fading zone."""

    lamp: Lamp
    target_level: int
    initial_level: int | None = None
    last_level: int | None = None
    stall_count: int = 0


@dataclass(slots=True)
class _FadeSession:
    """Active polling schedule for one fading zone."""

    zone_id: str
    context_id: str | None
    started_at: datetime
    offsets: tuple[float, ...]
    total_intervals: float
    lamps: dict[str, _FadeLampState]
    step_index: int = 0
    unsub_timer: CALLBACK_TYPE | None = None
    poll_task: asyncio.Task[None] | None = None


class FadePoller:
    """
    Polls `LevelControl.current_level` lightly while long scene fades run.

    Reads sequentially across all active zones under a single lock so at most one read is in
    flight on the Zigbee coordinator at any time. Stops automatically when the fade finishes,
    a bulb turns off/unavailable/fails/stalls, a light service call touches it, or the zone
    changes scene.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        zones: Mapping[str, ZoneConfig],
        read_level: Callable[[Lamp], Awaitable[int | None]],
    ) -> None:
        """Initialize the poller."""
        self._hass = hass
        self._zones = zones
        self._read_level = read_level
        self._sessions: dict[str, _FadeSession] = {}
        self._unsub_service: CALLBACK_TYPE | None = None
        self._read_lock = asyncio.Lock()

    @callback
    def start_fade(
        self,
        zone_id: str,
        targets: Sequence[tuple[Lamp, int]],
        transition: float,
        *,
        context_id: str | None = None,
    ) -> None:
        """Start polling `targets` for `zone_id` over `transition` seconds if long enough."""
        self.stop_zone(zone_id)
        self.stop_lamps(lamp.ieee for lamp, _ in targets)
        offsets = fade_poll_offsets(transition)
        if not offsets or not targets:
            return
        interval = _fade_poll_interval(transition)
        lamps = {
            lamp.ieee: _FadeLampState(lamp=lamp, target_level=max(0, min(MAX_LEVEL, target_level)))
            for lamp, target_level in targets
        }
        session = _FadeSession(
            zone_id=zone_id,
            context_id=context_id,
            started_at=dt_util.utcnow(),
            offsets=tuple(offsets),
            total_intervals=transition / interval,
            lamps=lamps,
        )
        self._sessions[zone_id] = session
        if self._unsub_service is None:
            self._unsub_service = self._hass.bus.async_listen(
                EVENT_CALL_SERVICE,
                self._handle_service_call,
                event_filter=_is_light_control_call,
            )
        self._schedule_next(session)

    @callback
    def stop_zone(self, zone_id: str) -> None:
        """Cancel polling for `zone_id` and detach the service listener if idle."""
        session = self._sessions.pop(zone_id, None)
        if session is not None:
            if session.unsub_timer is not None:
                session.unsub_timer()
                session.unsub_timer = None
            if session.poll_task is not None and not session.poll_task.done():
                session.poll_task.cancel()
            session.poll_task = None
        if self._unsub_service is not None and not self._sessions:
            self._unsub_service()
            self._unsub_service = None

    @callback
    def stop_lamps(self, ieees: Iterable[str]) -> None:
        """Drop `ieees` from every active fade session, stopping any session left empty."""
        drop = set(ieees)
        if not drop or not self._sessions:
            return
        for zone_id, session in list(self._sessions.items()):
            for ieee in drop:
                session.lamps.pop(ieee, None)
            if not session.lamps:
                self.stop_zone(zone_id)

    @callback
    def async_stop(self) -> None:
        """Cancel all active fade polls and detach the service listener."""
        for zone_id in list(self._sessions):
            self.stop_zone(zone_id)
        if self._unsub_service is not None:
            self._unsub_service()
            self._unsub_service = None

    @callback
    def _schedule_next(self, session: _FadeSession) -> None:
        """Schedule the next poll tick, skipping missed intermediate offsets."""
        if session.unsub_timer is not None:
            session.unsub_timer()
            session.unsub_timer = None
        now = dt_util.utcnow()
        last_index = len(session.offsets) - 1
        while (
            session.step_index < last_index
            and session.started_at + timedelta(seconds=session.offsets[session.step_index]) <= now
        ):
            session.step_index += 1
        fire_utc = session.started_at + timedelta(seconds=session.offsets[session.step_index])

        @callback
        def _on_tick(_now: datetime) -> None:
            session.unsub_timer = None
            if self._sessions.get(session.zone_id) is not session:
                return
            session.poll_task = self._hass.async_create_task(self._async_poll_session(session))

        if fire_utc > now:
            session.unsub_timer = async_track_point_in_utc_time(self._hass, _on_tick, fire_utc)
        else:
            session.unsub_timer = async_call_later(self._hass, 0, _on_tick)

    async def _async_poll_session(self, session: _FadeSession) -> None:
        """Read each remaining lamp in `session` sequentially, then advance or finish."""
        is_final = session.step_index == len(session.offsets) - 1
        completed = False
        try:
            for lamp_state in list(session.lamps.values()):
                await self._async_poll_lamp(session, lamp_state, is_final=is_final)
            completed = True
        finally:
            if self._sessions.get(session.zone_id) is session:
                session.poll_task = None
                if not completed or not session.lamps or is_final:
                    self.stop_zone(session.zone_id)
                else:
                    session.step_index += 1
                    self._schedule_next(session)

    async def _async_poll_lamp(
        self, session: _FadeSession, lamp_state: _FadeLampState, *, is_final: bool
    ) -> None:
        """Poll one lamp under the global read lock and drop it if inactive or stalled."""
        lamp = lamp_state.lamp
        if not self._is_live(session, lamp.ieee):
            return
        state = self._hass.states.get(lamp.entity_id)
        if state is not None and state.state in (STATE_OFF, STATE_UNAVAILABLE):
            session.lamps.pop(lamp.ieee, None)
            return
        async with self._read_lock:
            if not self._is_live(session, lamp.ieee):
                return
            try:
                level = await self._read_level(lamp)
            except TransportError as err:
                _LOGGER.debug(
                    "Stopping fade poll for %s in zone %s: %s",
                    lamp.entity_id,
                    session.zone_id,
                    err,
                )
                session.lamps.pop(lamp.ieee, None)
                return
            if FADE_POLL_LAMP_GAP > 0:
                await asyncio.sleep(FADE_POLL_LAMP_GAP)
        if not self._is_live(session, lamp.ieee):
            return
        if level is None:
            session.lamps.pop(lamp.ieee, None)
            return
        if not is_final and _update_lamp_stall(lamp_state, level, session.total_intervals):
            session.lamps.pop(lamp.ieee, None)

    @callback
    def _is_live(self, session: _FadeSession, ieee: str) -> bool:
        """Return whether `ieee` is still part of the active `session`."""
        return self._sessions.get(session.zone_id) is session and ieee in session.lamps

    @callback
    def _handle_service_call(self, event: Event[Mapping[str, Any]]) -> None:
        """Stop polling fading zones or lamps touched by a manual light control call."""
        active = [
            (zone_id, session)
            for zone_id, session in self._sessions.items()
            if session.context_id is None or event.context.id != session.context_id
        ]
        if not active:
            return
        targeted = _targeted_entities(self._hass, event.data.get(ATTR_SERVICE_DATA) or {})
        registry = er.async_get(self._hass)
        for zone_id, session in active:
            if targeted is None:
                self.stop_zone(zone_id)
                continue
            zone = self._zones.get(zone_id)
            resolved = (
                er.async_resolve_entity_id(registry, zone.entity_id) if zone is not None else None
            )
            if resolved is not None and resolved in targeted:
                self.stop_zone(zone_id)
                continue
            matched = [
                ieee
                for ieee, lamp_state in session.lamps.items()
                if lamp_state.lamp.entity_id in targeted
            ]
            if matched:
                for ieee in matched:
                    session.lamps.pop(ieee, None)
                if not session.lamps:
                    self.stop_zone(zone_id)


@callback
def _is_light_control_call(data: Mapping[str, Any]) -> bool:
    """Return whether service call data turns, dims or toggles a light."""
    return data.get(ATTR_DOMAIN) == LIGHT_DOMAIN and data.get(ATTR_SERVICE) in (
        SERVICE_TURN_ON,
        SERVICE_TURN_OFF,
        SERVICE_TOGGLE,
    )


@callback
def _is_color_call(data: Mapping[str, Any]) -> bool:
    """Return whether service call data is a light service call that sets a colour."""
    if data.get(ATTR_DOMAIN) != LIGHT_DOMAIN or data.get(ATTR_SERVICE) not in (
        SERVICE_TURN_ON,
        SERVICE_TOGGLE,
    ):
        return False
    service_data = data.get(ATTR_SERVICE_DATA)
    return isinstance(service_data, Mapping) and not COLOR_SERVICE_ATTRIBUTES.isdisjoint(
        service_data
    )


def _targeted_entities(hass: HomeAssistant, service_data: Mapping[str, Any]) -> set[str] | None:
    """
    Return the entities a service call targets.

    :return: None when it targets all entities.
    """
    entity_ids = _split_ids(service_data.get(ATTR_ENTITY_ID))
    if ENTITY_MATCH_ALL in entity_ids:
        return None
    config: dict[str, list[str]] = {ATTR_ENTITY_ID: sorted(entity_ids)}
    for key in _INDIRECT_TARGETS:
        config[key] = sorted(_split_ids(service_data.get(key)))
    selected = async_extract_referenced_entity_ids(hass, TargetSelection(config))
    return selected.referenced | selected.indirectly_referenced


def _split_ids(value: object) -> set[str]:
    """Return the ids of a target, given as one id, comma separated ids or a list of either."""
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple, set, frozenset)):
        values = [item for item in value if isinstance(item, str)]
    else:
        return set()
    ids = {part.strip() for item in values for part in item.split(",")}
    return ids - {"", ENTITY_MATCH_NONE}


def _reported_xy(state: State) -> tuple[float, float] | None:
    """Return the colour a light reports as CIE xy."""
    match state.attributes.get(ATTR_XY_COLOR):
        case (int() | float() as x, int() | float() as y):
            return (float(x), float(y))
        case _:
            return None


def _color_changed(old_state: State, new_state: State) -> bool:
    """Return whether a light reports another colour mode, colour temperature or colour."""
    for attribute in (ATTR_COLOR_MODE, ATTR_COLOR_TEMP_KELVIN):
        if old_state.attributes.get(attribute) != new_state.attributes.get(attribute):
            return True
    old_xy, new_xy = _reported_xy(old_state), _reported_xy(new_state)
    if old_xy is None or new_xy is None:
        return old_xy != new_xy
    return max(abs(old_xy[0] - new_xy[0]), abs(old_xy[1] - new_xy[1])) > XY_CHANGE_EPSILON


def _misfits(state: ZoneActiveState, entity_id: str, old_state: State, new_state: State) -> bool:
    """
    Return whether a lamp's new colour does not fit the zone's scene.

    The first colour a lamp that shows one still reports is adopted as the scene's.
    """
    new_mode = new_state.attributes.get(ATTR_COLOR_MODE)
    if entity_id in state.animating_entities:
        if state.allow_animating_color_temp:
            return False
        # an animating lamp reports ever new colours; only a colour temperature ends it
        return (
            old_state.attributes.get(ATTR_COLOR_MODE) in _COLOR_MODES
            and new_mode == ColorMode.COLOR_TEMP
        )
    if (expected := state.expected_colors.get(entity_id)) is None:
        return False
    if expected.mireds is not None:
        return _mireds_misfit(expected.mireds, new_state)
    if expected.xy is None:
        return False
    return _xy_misfit(state, entity_id, expected, new_state)


def _xy_misfit(
    state: ZoneActiveState, entity_id: str, expected: ExpectedColor, new_state: State
) -> bool:
    """
    Return whether a light reports a colour temperature or a colour far from the scene's.

    Adopts the first colour the light reports, without comparing it.
    """
    assert expected.xy is not None
    new_mode = new_state.attributes.get(ATTR_COLOR_MODE)
    if new_mode == ColorMode.COLOR_TEMP:
        return True
    if new_mode not in _COLOR_MODES or (new_xy := _reported_xy(new_state)) is None:
        return False
    if not expected.baseline_adopted:
        # a lamp shows a colour out of its gamut as the nearest one it can
        state.expected_colors[entity_id] = ExpectedColor(xy=new_xy, baseline_adopted=True)
        return False
    return math.hypot(new_xy[0] - expected.xy[0], new_xy[1] - expected.xy[1]) > XY_TOLERANCE


def _mireds_misfit(expected: int, new_state: State) -> bool:
    """Return whether a light reports no colour temperature or one too far from the scene's."""
    if new_state.attributes.get(ATTR_COLOR_MODE) != ColorMode.COLOR_TEMP:
        return True
    kelvin = new_state.attributes.get(ATTR_COLOR_TEMP_KELVIN)
    if not isinstance(kelvin, int | float) or kelvin <= 0:
        return False
    tolerance = max(MIRED_TOLERANCE, round(expected * MIRED_RELATIVE_TOLERANCE))
    return abs(color_temperature_kelvin_to_mired(kelvin) - expected) > tolerance
