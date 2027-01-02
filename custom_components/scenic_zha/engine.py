"""Start colours, lazily stored scenes, the dynamic palette start and the static scene recall."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from functools import partial
import itertools
import logging
import math
from typing import Any, Final, Protocol

from .models import SCENE_GROUP, Lamp, LampKind, Palette, PaletteSource, ZoneConfig
from .protocol import (
    CLUSTER_HUE_EFFECTS,
    CLUSTER_LEVEL,
    CLUSTER_SCENES,
    CMD_ADD_HUE_SCENE,
    CMD_ADD_SCENE,
    CMD_ENHANCED_ADD_SCENE,
    CMD_HUE_EFFECT,
    CMD_MOVE_TO_LEVEL,
    CMD_RECALL_SCENE,
    CMD_REMOVE_SCENE,
    CMD_STORE_SCENE,
    DEFAULT_MAX_MIREDS,
    DEFAULT_MIN_MIREDS,
    FEATURE_GRADIENT,
    MANUFACTURER_SIGNIFY,
    STATUS_INSUFFICIENT_SPACE,
    STATUS_INVALID_FIELD,
    STATUS_SUCCESS,
    STATUS_UNSUP_CLUSTER_COMMAND,
    STATUS_UNSUP_MANUF_CLUSTER_COMMAND,
    STATUS_UNSUPPORTED_CLUSTER,
    UNSUPPORTED_SCENE_STATUSES,
    GradientSceneContent,
    SceneContent,
    StaticSceneContent,
    add_empty_scene_payload,
    add_scene_payload,
    add_standard_empty_scene_payload,
    add_static_scene_payload,
    dynamic_palette_payload,
    gradient_scene_payload,
    hue_recall_payload,
    hue_stop_effect_payload,
    move_to_level_payload,
    recall_scene_payload,
    remove_scene_payload,
    richer_xy,
    store_scene_payload,
)

_LOGGER = logging.getLogger(__name__)

FIRST_SCENE_ID: Final = 0x80
LAST_SCENE_ID: Final = 0xFE
# ids of the saved scenes, stored under the zone's group like the standard scenes
CAPTURED_SCENE_IDS: Final = range(0x20, 0x80)
SCENE_TRANSITION: Final = 4  # 1/10 s, the Hue default
MAX_GRADIENT_POINTS: Final = 5  # what current Hue gradient lamps take
# seconds for a light set through Home Assistant to reach its state before Store Scene takes it
SETTLE_TIME: Final = 1.0
# colour temperatures in mired up to this one are not corrected
CORRECTION_PIVOT: Final = 300
_STANDARD_FALLBACK_STATUSES: Final[frozenset[int]] = frozenset(
    {
        STATUS_UNSUP_CLUSTER_COMMAND,
        STATUS_UNSUP_MANUF_CLUSTER_COMMAND,
        STATUS_INVALID_FIELD,
    }
)
_DIRECT_FALLBACK_STATUSES: Final[frozenset[int]] = UNSUPPORTED_SCENE_STATUSES | frozenset(
    {STATUS_INVALID_FIELD}
)

type PaletteContent = SceneContent | GradientSceneContent
type StoredContent = PaletteContent | StaticSceneContent
# sets a lamp to a scene state through Home Assistant with a transition in 1/10 s; returns
# whether that worked, never raises
type LampSetter = Callable[[Lamp, StaticSceneContent, int], Awaitable[bool]]


class TransportError(Exception):
    """A frame could not be delivered."""


class SceneTransport(Protocol):
    """Sends Scenes cluster frames to lamps and groups."""

    async def async_scene_request(
        self, lamp: Lamp, command_id: int, payload: bytes, *, manufacturer: int | None = None
    ) -> int:
        """
        Send a Scenes cluster command to one lamp.

        :param manufacturer: Manufacturer code of a manufacturer specific command.
        :return: ZCL status of the lamp's response.
        :raises TransportError: The lamp did not answer.
        """

    async def async_read_features(self, lamp: Lamp) -> int:
        """
        Read the Hue features bitmap of one lamp.

        :raises TransportError: The lamp did not answer or did not report the bitmap.
        """

    async def async_start_dynamic(
        self, group_id: int, payload: bytes, *, expect_on: Sequence[Lamp] = ()
    ) -> None:
        """
        Groupcast the Signify scene command to a Zigbee group.

        :param payload: From `dynamic_palette_payload` or `hue_recall_payload`.
        :param expect_on: See `async_group_command`.
        :raises TransportError: The frame could not be sent.
        """

    async def async_start_dynamic_lamp(self, lamp: Lamp, payload: bytes) -> None:
        """
        Unicast the Signify scene command to one lamp.

        :param payload: From `dynamic_palette_payload` or `hue_recall_payload`.
        :raises TransportError: The frame could not be sent.
        """

    async def async_command(
        self,
        lamp: Lamp,
        cluster_id: int,
        command_id: int,
        payload: bytes,
        *,
        manufacturer: int | None = None,
    ) -> None:
        """
        Unicast a cluster command to one lamp without waiting for a response.

        :param manufacturer: Manufacturer code of a manufacturer specific command.
        :raises TransportError: The frame could not be sent.
        """

    async def async_group_command(
        self,
        group_id: int,
        cluster_id: int,
        command_id: int,
        payload: bytes,
        *,
        manufacturer: int | None = None,
        expect_on: Sequence[Lamp] = (),
    ) -> None:
        """
        Groupcast a cluster command to a Zigbee group.

        :param manufacturer: Manufacturer code of a manufacturer specific command.
        :param expect_on: Lamps that are on once they received the command. When the network does
            not confirm the groupcast and one of them is still off, it is sent again.
        :raises TransportError: The frame could not be sent.
        """

    def guard_transition(
        self, lamps: Sequence[Lamp], *, transition: float | None = None
    ) -> AbstractContextManager[None]:
        """
        Suppress mid-fade level reports on `lamps` while a scene dispatch is in flight.

        :param lamps: Lamps about to receive raw ZCL scene or effect frames.
        :param transition: Expected fade duration in seconds, or None for the default fade.
        """

    def assume_state(
        self,
        lamp: Lamp,
        level: int | None,
        *,
        xy: tuple[float, float] | None = None,
        mireds: int | None = None,
        transition: float | None = None,
    ) -> None:
        """
        Show a lamp in Home Assistant in the state it was started in; sends nothing.

        :param level: Level 1..254 of a lamp that is on; None for a lamp that is off.
        :param xy: Colour as CIE xy when the scene sets a colour.
        :param mireds: Colour temperature in mired when the scene sets a white shade.
        :param transition: Expected fade duration in seconds, or None for the default fade.
        """


@dataclass(frozen=True, slots=True)
class LampTarget:
    """
    Start state of a lamp.

    :param xy: Start colour.
    :param brightness: Brightness in percent (1..100).
    :param gradient: Start gradient for gradient lamps.
    :param mirek: Colour temperature for lamps without colour, if the palette has one.
    :param ct_brightness: Brightness in percent (1..100) of the palette's colour temperature,
        for lamps without colour, if the palette has one.
    """

    xy: tuple[float, float]
    brightness: float
    gradient: tuple[tuple[float, float], ...]
    mirek: int | None = None
    ct_brightness: float | None = None


@dataclass(frozen=True, slots=True)
class ActivationOutcome:
    """
    What an activation set the lamps of a zone to.

    :param targets: Start states of a palette, by lamp IEEE.
    :param static_contents: States of a standard or saved scene, by lamp IEEE.
    :param animating: Entity ids of the lamps that animate a palette or Hue effect.
    :param failed: Entity ids of the lamps whose scene store or effect command failed.
    :param unreached: Entity ids of the lamps that received no command at all during dispatch.
    """

    targets: dict[str, LampTarget] = field(default_factory=dict)
    static_contents: dict[str, StaticSceneContent] = field(default_factory=dict)
    animating: frozenset[str] = frozenset()
    failed: frozenset[str] = frozenset()
    unreached: frozenset[str] = frozenset()


def assign_targets(
    lamps: Sequence[Lamp], clusters: Sequence[Sequence[str]], palette: Palette
) -> dict[str, LampTarget]:
    """
    Return the start state of every lamp, keyed by IEEE.

    Lamps of a cluster share one start state; every other lamp is a cluster of its own.
    The clusters that have a lamp showing colour get the palette colours in turn and
    gradient lamps show the palette colours as a smooth gradient. Clusters of lamps
    without colour take no turn: they get the first palette colour, used when the palette
    has no colour temperature. The result only depends on the input, so lamps keep their
    start colour across activations.

    :param lamps: Lamps of the zone.
    :param clusters: Lists of IEEEs that must share a start colour.
    :param palette: The palette to start.
    """
    known = {lamp.ieee for lamp in lamps}
    units: list[list[str]] = []
    clustered: set[str] = set()
    for cluster in clusters:
        if members := [ieee for ieee in cluster if ieee in known - clustered]:
            units.append(members)
            clustered.update(members)
    units.extend(
        [lamp.ieee]
        for lamp in sorted(lamps, key=lambda lamp: lamp.entity_id)
        if lamp.ieee not in clustered
    )

    spread = itertools.cycle(palette.colors)
    palette_gradient = _shortest_path([color.xy for color in palette.colors[:MAX_GRADIENT_POINTS]])
    boost_wide_gamut = palette.source is PaletteSource.CUSTOM
    rich_gradient = (
        tuple(richer_xy(point) or point for point in palette_gradient)
        if boost_wide_gamut
        else palette_gradient
    )
    mirek = palette.color_temperature.mirek if palette.color_temperature else None
    ct_brightness = palette.color_temperature.brightness if palette.color_temperature else None
    by_ieee = {lamp.ieee: lamp for lamp in lamps}
    shows_color = {lamp.ieee: lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR) for lamp in lamps}
    targets: dict[str, LampTarget] = {}
    for unit in units:
        # units without a colour lamp must not use up a colour stop
        color = next(spread) if any(shows_color[ieee] for ieee in unit) else palette.colors[0]
        rich_xy = richer_xy(color.xy) or color.xy if boost_wide_gamut else color.xy
        for ieee in unit:
            boost = boost_wide_gamut and by_ieee[ieee].wide_gamut
            targets[ieee] = LampTarget(
                xy=rich_xy if boost else color.xy,
                brightness=color.brightness,
                gradient=rich_gradient if boost else palette_gradient,
                mirek=mirek,
                ct_brightness=ct_brightness,
            )
    return targets


def corrected_mireds(mireds: int, max_mireds: int, shown_max_mireds: float) -> int:
    """
    Return the colour temperature to send to a lamp whose warm end looks colder than it claims.

    Colour temperatures up to `CORRECTION_PIVOT` are kept; warmer ones are stretched so that
    `shown_max_mireds` lands on `max_mireds`, and limited to `max_mireds`. Intentionally used
    for standard scenes only, not palette white points.

    :param mireds: Wanted colour temperature in mired.
    :param max_mireds: Warmest colour temperature the lamp accepts.
    :param shown_max_mireds: Warmest colour temperature the lamp really shows, between
        `CORRECTION_PIVOT` and `max_mireds`.
    """
    if mireds <= CORRECTION_PIVOT:
        return mireds
    if mireds > DEFAULT_MAX_MIREDS:
        return min(mireds, max_mireds)
    ceiling = min(max_mireds, DEFAULT_MAX_MIREDS)
    if shown_max_mireds <= CORRECTION_PIVOT:
        return min(mireds, ceiling)
    stretch = (ceiling - CORRECTION_PIVOT) / (shown_max_mireds - CORRECTION_PIVOT)
    return min(ceiling, round(CORRECTION_PIVOT + (mireds - CORRECTION_PIVOT) * stretch))


def scene_key(group_id: int, scene_id: int) -> str:
    """Return the key of a scene in the cache: `<group id>:<scene id>`, both decimal."""
    return f"{group_id}:{scene_id}"


class SceneCache:
    """
    Palette slots per zone, the scene content each lamp is known to store and its gradient support.

    Palette scenes are stored in group 0x0000 and a lamp can be in several zones, so their
    scene ids are unique over all zones. The state is a JSON serializable dict; `save` is
    called after every change.
    """

    def __init__(self, data: dict[str, Any], save: Callable[[], None]) -> None:
        """
        Initialize the cache.

        :param data: State from `as_dict`, or an empty dict.
        :param save: Called after every change to persist `as_dict`.
        """
        # zone id -> palette id -> {"scene_id": int, "used": int}
        self._slots: dict[str, dict[str, dict[str, int]]] = data.get("slots", {})
        # ieee -> `scene_key` -> [level, x, y], {"level": int, "points": [[x, y]], "style": int}
        # or {"level": int, "mireds": int | None} with "xy": [x, y] and "on": false when set
        self._scenes: dict[str, dict[str, list[int] | dict[str, Any]]] = data.get("scenes", {})
        # ieee -> whether the lamp shows gradients
        self._gradient: dict[str, bool] = data.get("gradient", {})
        raw_scene_mode = data.get("scene_mode", {})
        # ieee -> "standard" | "direct"
        self._scene_mode: dict[str, str] = (
            {
                k: v
                for k, v in raw_scene_mode.items()
                if isinstance(k, str) and isinstance(v, str) and v in ("standard", "direct")
            }
            if isinstance(raw_scene_mode, dict)
            else {}
        )
        raw_scene_limits = data.get("scene_limits", {})
        # ieee -> observed maximum stored scene count (> 0)
        self._scene_limits: dict[str, int] = (
            {
                k: v
                for k, v in raw_scene_limits.items()
                if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v > 0
            }
            if isinstance(raw_scene_limits, dict)
            else {}
        )
        self._save = save

    def as_dict(self) -> dict[str, Any]:
        """Return the state to persist."""
        data: dict[str, Any] = {
            "slots": self._slots,
            "scenes": self._scenes,
            "gradient": self._gradient,
        }
        if self._scene_mode:
            data["scene_mode"] = self._scene_mode
        if self._scene_limits:
            data["scene_limits"] = self._scene_limits
        return data

    def stats(self) -> dict[str, int]:
        """Return redacted cache counts without exposing IEEE addresses or scene keys."""
        return {
            "lamps": len(self._scenes),
            "stored_scenes": sum(len(entries) for entries in self._scenes.values()),
            "gradient_lamps": len(self._gradient),
            "standard_add_lamps": sum(
                1 for mode in self._scene_mode.values() if mode == "standard"
            ),
            "direct_fallback_lamps": sum(
                1 for mode in self._scene_mode.values() if mode == "direct"
            ),
            "limited_table_lamps": len(self._scene_limits),
        }

    def slot(self, zone_id: str, palette_id: str) -> int | None:
        """Return the scene id of a palette in a zone, if it has one."""
        if slot := self._slots.get(zone_id, {}).get(palette_id):
            return slot["scene_id"]
        return None

    def slot_or_allocate(self, zone_id: str, palette_id: str) -> int:
        """Return the scene id of a palette in a zone, touching on hit or allocating on miss."""
        if (scene_id := self.slot(zone_id, palette_id)) is not None:
            self.touch(zone_id, palette_id)
            return scene_id
        return self.allocate(zone_id, palette_id)

    def allocate(self, zone_id: str, palette_id: str) -> int:
        """
        Give a palette a scene id in a zone.

        Takes the lowest free id, or the id of the least recently used palette of any zone
        when all are taken; its scene is overwritten when the new palette is stored.
        """
        used = {slot["scene_id"] for slots in self._slots.values() for slot in slots.values()}
        scene_id = next(
            (i for i in range(FIRST_SCENE_ID, LAST_SCENE_ID + 1) if i not in used), None
        )
        if scene_id is None:
            zone, palette = min(
                ((zone, palette) for zone, slots in self._slots.items() for palette in slots),
                key=lambda key: self._slots[key[0]][key[1]]["used"],
            )
            scene_id = self.release(zone, palette)
            assert scene_id is not None
        self._slots.setdefault(zone_id, {})[palette_id] = {
            "scene_id": scene_id,
            "used": self._latest_used() + 1,
        }
        self._save()
        return scene_id

    def slots(self, zone_id: str) -> dict[str, int]:
        """Return the scene id of each palette that has a slot in a zone."""
        return {palette: slot["scene_id"] for palette, slot in self._slots.get(zone_id, {}).items()}

    def eviction_victim(
        self,
        zone_id: str,
        exclude: str,
        ieees: Collection[str],
        *,
        skip_zones: Collection[str] = (),
    ) -> tuple[str, str] | None:
        """
        Return the least recently used slot to free for lamps that are out of space.

        Takes a slot of any zone that one of the lamps is known to store, else one of the zone's
        own, never the slot of palette `exclude` in the zone and never a slot in `skip_zones`.

        :return: Zone id and palette id of the slot, or None.
        """
        slots = [
            (zone, palette, slot)
            for zone, palettes in self._slots.items()
            if zone not in skip_zones
            for palette, slot in palettes.items()
            if (zone, palette) != (zone_id, exclude)
        ]
        held = [
            entry
            for entry in slots
            if any(
                scene_key(SCENE_GROUP, entry[2]["scene_id"]) in self._scenes.get(ieee, {})
                for ieee in ieees
            )
        ]
        victim = min(
            held or [entry for entry in slots if entry[0] == zone_id],
            key=lambda entry: entry[2]["used"],
            default=None,
        )
        return None if victim is None else victim[:2]

    def touch(self, zone_id: str, palette_id: str) -> None:
        """Mark a palette's slot as the most recently used one, if it still exists."""
        if (slot := self._slots.get(zone_id, {}).get(palette_id)) is None:
            return
        slot["used"] = self._latest_used() + 1
        self._save()

    def _latest_used(self) -> int:
        """Return the highest `used` counter across all slots, or 0 when empty."""
        return max(
            (slot["used"] for slots in self._slots.values() for slot in slots.values()),
            default=0,
        )

    def release(
        self, zone_id: str, palette_id: str, *, ieees: Iterable[str] | None = None
    ) -> int | None:
        """
        Drop a palette's slot and its cached scene entries; return its scene id, or None.

        Returns None without saving when the slot is already gone.

        :param ieees: When given, drop cached `_scenes` entries only for these lamps.
        """
        if (slot := self._slots.get(zone_id, {}).pop(palette_id, None)) is None:
            return None
        scene_id = slot["scene_id"]
        key = scene_key(SCENE_GROUP, scene_id)
        if ieees is None:
            for scenes in self._scenes.values():
                scenes.pop(key, None)
        else:
            for ieee in ieees:
                if (lamp_scenes := self._scenes.get(ieee)) is not None:
                    lamp_scenes.pop(key, None)
        self._save()
        return scene_id

    def stored(self, ieee: str, group_id: int, scene_id: int) -> StoredContent | None:
        """Return what a lamp stores for a scene of a group, None if unknown or malformed."""
        if content := self._scenes.get(ieee, {}).get(scene_key(group_id, scene_id)):
            try:
                return _content_from_json(content)
            except KeyError, TypeError, ValueError:
                return None
        return None

    def set_stored(
        self, ieee: str, group_id: int, scene_id: int, content: StoredContent | None
    ) -> None:
        """Record what a lamp stores for a scene of a group; None marks it unknown."""
        key = scene_key(group_id, scene_id)
        if content is None:
            self._scenes.get(ieee, {}).pop(key, None)
        else:
            self._scenes.setdefault(ieee, {})[key] = _content_to_json(content)
        self._save()

    def gradient(self, ieee: str) -> bool | None:
        """Return whether a lamp shows gradients, None if unknown."""
        return self._gradient.get(ieee)

    def set_gradient(self, ieee: str, gradient: bool) -> None:
        """Record whether a lamp shows gradients."""
        self._gradient[ieee] = gradient
        self._save()

    def scene_mode(self, ieee: str) -> str | None:
        """Return the learned ZCL scene mode (`'standard'`, `'direct'`, or None)."""
        return self._scene_mode.get(ieee)

    def set_scene_mode(self, ieee: str, mode: str | None) -> None:
        """Record or clear a lamp's ZCL scene mode (`'standard'`, `'direct'`, or None)."""
        if mode is None:
            if self._scene_mode.pop(ieee, None) is not None:
                self._save()
            return
        if mode not in ("standard", "direct"):
            raise ValueError(f"Invalid scene mode: {mode}")
        if self._scene_mode.get(ieee) == mode:
            return
        self._scene_mode[ieee] = mode
        self._save()

    def scene_limit(self, ieee: str) -> int | None:
        """Return the observed scene-table capacity limit for `ieee`, or None."""
        return self._scene_limits.get(ieee)

    def record_scene_limit(self, ieee: str, limit: int) -> None:
        """Record an observed scene-table capacity limit for `ieee` when `limit > 0`."""
        if isinstance(limit, bool) or limit <= 0:
            return
        existing = self._scene_limits.get(ieee)
        new_limit = limit if existing is None else min(existing, limit)
        if new_limit == existing:
            return
        self._scene_limits[ieee] = new_limit
        self._save()

    def clear_scene_limit_if_exceeded(self, ieee: str) -> None:
        """Clear a recorded scene-table limit when `ieee` now stores more scenes than it."""
        limit = self._scene_limits.get(ieee)
        if limit is not None and self.stored_count(ieee) > limit:
            self._scene_limits.pop(ieee, None)
            self._save()

    def stored_count(self, ieee: str) -> int:
        """Return the number of scenes cached as stored in `ieee`."""
        return len(self._scenes.get(ieee, ()))

    def forget_capabilities(self, ieees: Iterable[str]) -> None:
        """Forget learned scene mode and table-limit capabilities for `ieees`."""
        changed = False
        for ieee in ieees:
            if self._scene_mode.pop(ieee, None) is not None:
                changed = True
            if self._scene_limits.pop(ieee, None) is not None:
                changed = True
        if changed:
            self._save()

    def forget_lamp(self, ieee: str) -> None:
        """Forget all scenes and learned capabilities of a lamp, e.g. after it was reset."""
        scenes = self._scenes.pop(ieee, None)
        gradient = self._gradient.pop(ieee, None)
        scene_mode = self._scene_mode.pop(ieee, None)
        scene_limits = self._scene_limits.pop(ieee, None)
        if (
            scenes is not None
            or gradient is not None
            or scene_mode is not None
            or scene_limits is not None
        ):
            self._save()

    def forget_zone(self, zone_id: str) -> None:
        """Forget what the lamps store for a zone's palettes, so they are written again."""
        self.forget_scenes(
            SCENE_GROUP, (slot["scene_id"] for slot in self._slots.get(zone_id, {}).values())
        )

    def forget_scenes(
        self, group_id: int, scene_ids: Iterable[int], ieee: str | None = None
    ) -> None:
        """
        Forget what lamps store for scenes of a group, so they are written again.

        :param ieee: Only forget them for this lamp.
        """
        keys = {scene_key(group_id, scene_id) for scene_id in scene_ids}
        changed = False
        for lamp_ieee, scenes in self._scenes.items():
            if ieee is None or lamp_ieee == ieee:
                for key in keys & scenes.keys():
                    del scenes[key]
                    changed = True
        if changed:
            self._save()


class SceneEngine:
    """Stores scenes in the lamps when needed, starts palettes and recalls static scenes."""

    def __init__(self, transport: SceneTransport, cache: SceneCache) -> None:
        """Initialize the engine."""
        self._transport = transport
        self._cache = cache
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._unicast_sem = asyncio.Semaphore(4)

    async def async_gradient_lamps(self, lamps: Sequence[Lamp]) -> set[str]:
        """
        Return the IEEEs of the lamps that show gradients.

        A lamp is asked once and remembered until it is forgotten. A lamp that does not
        answer counts as one without gradient and is asked again next time.
        """
        unknown = [lamp for lamp in lamps if self._cache.gradient(lamp.ieee) is None]
        await asyncio.gather(*(self._async_read_gradient(lamp) for lamp in unknown))
        return {lamp.ieee for lamp in lamps if self._cache.gradient(lamp.ieee)}

    async def async_start(
        self,
        zone: ZoneConfig,
        palette: Palette,
        contents: Sequence[tuple[Lamp, PaletteContent]],
        *,
        speed: float,
        brightness: int | None = None,
        transition: int | None = None,
        dynamic: bool = True,
        groupcast: bool = True,
        evict: bool = True,
    ) -> list[Lamp]:
        """
        Start a palette on a zone, dynamically or statically.

        Writes the palette's scene to the lamps whose stored content is unknown or
        different, then starts the palette with one groupcast to the zone's group, so all
        lamps start together, or with unicasts when `groupcast` is False or the zone is a
        single light; the unicasts skip the lamps that could not store the scene. When
        `dynamic` is False, the stored scene is recalled statically without starting the
        animation.

        :param zone: The zone to start the palette on.
        :param palette: The palette to start.
        :param contents: The dynamic lamps of the zone with the scene content they start from;
            gradient content for gradient lamps.
        :param speed: Animation speed 0..1.
        :param brightness: Level 1..254 for all lamps instead of their own.
        :param transition: Transition time in 1/10 s.
        :param dynamic: Whether to animate the palette; False recalls the stored scene
            statically.
        :param groupcast: Whether to groupcast to the zone's group when it has one; False
            unicasts to each lamp in `contents` instead.
        :param evict: Whether a lamp out of space may free the slot of another palette.
        :return: Lamps that could not store the scene or did not get the unicast command.
        :raises TransportError: The start could not be sent.
        """
        zone_id = zone.zone_id
        async with self._locks[zone_id]:
            lamps = [lamp for lamp, _ in contents]
            scene_id = self._cache.slot_or_allocate(zone_id, palette.palette_id)
            pending = [
                (lamp, content)
                for lamp, content in contents
                if self._cache.stored(lamp.ieee, SCENE_GROUP, scene_id) != content
            ]
            failed = await self._async_write(
                zone_id, palette.palette_id, scene_id, pending, lamps if evict else None
            )
            if not groupcast or zone.group_id is None:
                # a lamp without the scene would start an empty or stale slot
                lamps = [lamp for lamp in lamps if lamp not in failed]
            fade_s = (SCENE_TRANSITION if transition is None else transition) / 10
            expect_on = [lamp for lamp in lamps if lamp not in failed]
            with self._transport.guard_transition(lamps, transition=fade_s):
                if dynamic:
                    send_failed = await self._async_start_dynamic(
                        zone,
                        palette,
                        lamps,
                        scene_id,
                        speed=speed,
                        brightness=brightness,
                        transition=transition,
                        groupcast=groupcast,
                        expect_on=expect_on,
                    )
                elif brightness is not None or (
                    transition is not None and any(lamp.zll for lamp in lamps)
                ):
                    payload = hue_recall_payload(
                        SCENE_GROUP, scene_id, brightness=brightness, transition=transition
                    )
                    send_failed = await self._async_send(
                        zone, lamps, payload, groupcast=groupcast, expect_on=expect_on
                    )
                else:
                    payload = recall_scene_payload(SCENE_GROUP, scene_id, transition=transition)
                    send_failed = await self._async_send(
                        zone,
                        lamps,
                        payload,
                        command=(CLUSTER_SCENES, CMD_RECALL_SCENE),
                        groupcast=groupcast,
                        expect_on=expect_on,
                    )
                for lamp in send_failed:
                    if lamp not in failed:
                        failed.append(lamp)
                # the groupcast is not answered and lamps can report late
                for lamp, content in contents:
                    if lamp not in failed:
                        self._transport.assume_state(
                            lamp,
                            content.level if brightness is None else brightness,
                            xy=_palette_content_xy(content),
                            transition=fade_s,
                        )
            return failed

    async def async_recall(
        self,
        zone: ZoneConfig,
        scene_id: int,
        contents: Sequence[tuple[Lamp, StaticSceneContent]],
        set_lamp: LampSetter,
        *,
        brightness: int | None = None,
        lamp_brightness: Mapping[str, int] | None = None,
        transition: int | None = None,
        groupcast: bool = True,
        absent: Sequence[Lamp] = (),
    ) -> list[Lamp]:
        """
        Recall a standard or saved scene on a zone.

        First stores the scene in the lamps whose stored content is unknown or different:
        Signify lamps take it silently, other lamps are set to it with `set_lamp` and store
        their state. Then recalls it with one groupcast to the zone's group, or unicasts when
        `groupcast` is False or the zone is a single light, followed by Move to Level for
        `brightness`. With `brightness` (or `lamp_brightness`), lamps with the Hue effects
        cluster get the scene at that level in one Signify command instead; with `transition`,
        ZLL lamps with the Hue effects cluster also use that Signify command because ZLL ignores
        ZCL rev 7 Recall Scene transition times. The other lamps of their zone then get the
        recall (and Move to Level when a level is set) as unicasts. Distinct per-lamp levels in
        `lamp_brightness` also force unicasts so each lamp receives its own level. Lamps that
        could not store the scene, or not get those unicasts, are set with `set_lamp` instead;
        the unicasts skip them. On/off lights store nothing; they are set with `set_lamp` to
        their content, without `brightness`.

        :param zone: The zone to recall the scene on.
        :param scene_id: ZCL scene id; the scene is stored under the zone's group, under group
            0x0000 for a single light.
        :param contents: The lamps of the zone with their content for the scene.
        :param set_lamp: Sets a lamp to a scene state through Home Assistant.
        :param brightness: Level 1..254 for all lamps instead of the scene's.
        :param lamp_brightness: Optional mapping of lamp IEEE to level 1..254, taking
            precedence over `brightness` for mapped lamps.
        :param transition: Transition time in 1/10 s instead of the stored one.
        :param groupcast: Whether to groupcast the recall to the zone's group when it has one;
            False sends it to `contents` only.
        :param absent: The zone's lamps the scene leaves alone. Any dimmable lamp here forces
            unicast recalls so those lamps are never hit by a groupcast recall.
        :return: Lamps that `set_lamp` could not set.
        :raises TransportError: The recall could not be sent.
        """
        group_id = zone.scene_group
        fade = SCENE_TRANSITION if transition is None else transition
        fade_s = fade / 10
        has_absent_dimmable = any(lamp.kind is not LampKind.ON_OFF for lamp in absent)
        unicast = not groupcast or zone.group_id is None or has_absent_dimmable
        on_off = [(lamp, content) for lamp, content in contents if lamp.kind is LampKind.ON_OFF]
        dimmable = [
            (lamp, content) for lamp, content in contents if lamp.kind is not LampKind.ON_OFF
        ]

        async with self._locks[zone.zone_id]:
            direct = [entry for entry in dimmable if _uses_direct_fallback(entry[0], self._cache)]
            capable = [
                entry for entry in dimmable if not _uses_direct_fallback(entry[0], self._cache)
            ]
            pending = [
                (lamp, content)
                for lamp, content in capable
                if self._cache.stored(lamp.ieee, group_id, scene_id)
                != _cached_static_content(lamp, content)
            ]
            ordered = [
                *(entry for entry in pending if _direct_static_add(*entry)),
                *(entry for entry in pending if not _direct_static_add(*entry)),
            ]
            added = await asyncio.gather(
                *(
                    self._async_add_static(lamp, group_id, scene_id, content)
                    for lamp, content in ordered
                )
            )
            missing: list[tuple[Lamp, StaticSceneContent]] = list(direct)
            to_store: list[tuple[Lamp, StaticSceneContent]] = []
            for (lamp, content), status in zip(ordered, added, strict=True):
                if status == STATUS_SUCCESS and not _direct_static_add(lamp, content):
                    to_store.append((lamp, content))
                elif not self._record(
                    zone,
                    lamp,
                    group_id,
                    scene_id,
                    _cached_static_content(lamp, content),
                    status=status,
                ):
                    missing.append((lamp, content))
            missing += await self._async_store_state(zone, group_id, scene_id, to_store, set_lamp)
            with self._transport.guard_transition([lamp for lamp, _ in capable], transition=fade_s):
                missing += await self._async_dispatch_recall(
                    zone,
                    group_id,
                    scene_id,
                    dimmable,
                    {lamp.ieee for lamp, _ in missing},
                    already_set={lamp.ieee for lamp, _ in to_store},
                    unicast=unicast,
                    brightness=brightness,
                    lamp_brightness=lamp_brightness,
                    transition=transition,
                    fade=fade,
                )
                unset = {lamp.ieee for lamp, _ in missing}
                for lamp, content in dimmable:
                    if lamp.ieee not in unset:
                        _assume_static_state(
                            self._transport,
                            lamp,
                            content,
                            _level_for(lamp, brightness, lamp_brightness),
                            transition=fade_s,
                        )
            fallback = [
                *(
                    (
                        lamp,
                        content
                        if (lvl := _level_for(lamp, brightness, lamp_brightness)) is None
                        else replace(content, level=lvl),
                    )
                    for lamp, content in missing
                ),
                *on_off,
            ]
            done = await asyncio.gather(
                *(set_lamp(lamp, content, fade) for lamp, content in fallback)
            )
            return [lamp for (lamp, _), ok in zip(fallback, done, strict=True) if not ok]

    async def _async_dispatch_recall(
        self,
        zone: ZoneConfig,
        group_id: int,
        scene_id: int,
        dimmable: Sequence[tuple[Lamp, StaticSceneContent]],
        skipped: set[str],
        *,
        already_set: Collection[str] = (),
        unicast: bool,
        brightness: int | None,
        lamp_brightness: Mapping[str, int] | None,
        transition: int | None,
        fade: int,
    ) -> list[tuple[Lamp, StaticSceneContent]]:
        """Send groupcast or per-lamp recall frames; return dimmable entries that failed."""

        async def _recall_unicast(
            targets: Sequence[tuple[Lamp, StaticSceneContent]],
        ) -> list[tuple[Lamp, StaticSceneContent]]:
            recall = recall_scene_payload(group_id, scene_id, transition)
            sent = await asyncio.gather(
                *(
                    self._async_recall_lamp(
                        lamp,
                        recall,
                        None
                        if (lvl := _level_for(lamp, brightness, lamp_brightness)) is None
                        else move_to_level_payload(lvl, fade),
                    )
                    for lamp, _ in targets
                )
            )
            return [entry for entry, ok in zip(targets, sent, strict=True) if not ok]

        if all(lamp.ieee in skipped for lamp, _ in dimmable):
            return []
        # lamps that were just set to the scene are on without the recall
        excluded = skipped | set(already_set)
        expect_on = [lamp for lamp, content in dimmable if content.on and lamp.ieee not in excluded]
        # a lamp without the scene would recall an empty or stale slot
        reached_all = [lamp for lamp, _ in dimmable if not (unicast and lamp.ieee in skipped)]
        distinct_levels = {_level_for(lamp, brightness, lamp_brightness) for lamp in reached_all}
        heterogeneous = lamp_brightness is not None and len(distinct_levels) > 1
        force_unicast = unicast or heterogeneous
        reached = (
            [lamp for lamp, _ in dimmable if lamp.ieee not in skipped]
            if force_unicast
            else reached_all
        )
        shared_brightness = next(iter(distinct_levels)) if len(distinct_levels) == 1 else None
        use_hue_recall = any(
            _level_for(lamp, brightness, lamp_brightness) is not None and lamp.hue_effects
            for lamp in reached
        ) or (transition is not None and any(lamp.zll and lamp.hue_effects for lamp in reached))
        if use_hue_recall:
            hue = [
                lamp
                for lamp in reached
                if lamp.hue_effects
                and (
                    _level_for(lamp, brightness, lamp_brightness) is not None
                    or transition is not None
                )
            ]
            hue_ieees = {lamp.ieee for lamp in hue}
            if heterogeneous:
                failed_hue = await self._async_each_lamp(
                    hue,
                    lambda lamp: self._transport.async_start_dynamic_lamp(
                        lamp,
                        hue_recall_payload(
                            group_id,
                            scene_id,
                            brightness=_level_for(lamp, brightness, lamp_brightness),
                            transition=transition,
                        ),
                    ),
                )
            else:
                payload = hue_recall_payload(
                    group_id,
                    scene_id,
                    brightness=shared_brightness,
                    transition=transition,
                )
                failed_hue = await self._async_send(
                    zone,
                    hue,
                    payload,
                    groupcast=not force_unicast,
                    expect_on=[lamp for lamp in expect_on if lamp.ieee in hue_ieees],
                )
            failed_ieees = {lamp.ieee for lamp in failed_hue}
            failed_entries = [
                (lamp, content) for lamp, content in dimmable if lamp.ieee in failed_ieees
            ]
            others = [
                (lamp, content)
                for lamp, content in dimmable
                if lamp.ieee not in hue_ieees and lamp.ieee not in skipped
            ]
            return failed_entries + await _recall_unicast(others)
        if heterogeneous:
            others = [(lamp, content) for lamp, content in dimmable if lamp.ieee not in skipped]
            return await _recall_unicast(others)
        payload = recall_scene_payload(group_id, scene_id, transition)
        failed_recall = await self._async_send(
            zone,
            reached,
            payload,
            command=(CLUSTER_SCENES, CMD_RECALL_SCENE),
            groupcast=not force_unicast,
            expect_on=expect_on,
        )
        failed_ieees = {lamp.ieee for lamp in failed_recall}
        if shared_brightness is not None:
            level_targets = [lamp for lamp in reached if lamp.ieee not in failed_ieees]
            payload = move_to_level_payload(shared_brightness, fade)
            failed_level = await self._async_send(
                zone,
                level_targets,
                payload,
                command=(CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL),
                groupcast=not force_unicast,
            )
            failed_ieees.update(lamp.ieee for lamp in failed_level)
        return [(lamp, content) for lamp, content in dimmable if lamp.ieee in failed_ieees]

    async def async_start_effect(
        self,
        zone: ZoneConfig,
        payloads: Sequence[tuple[Lamp, bytes]],
        assume_levels: Mapping[str, int],
        *,
        assume_colors: Mapping[str, tuple[tuple[float, float] | None, int | None]] | None = None,
        transition: int | None = None,
        groupcast: bool = True,
    ) -> list[Lamp]:
        """
        Start a native Hue effect on the zone's Hue effects lamps.

        Sends one groupcast when `groupcast` is True, the zone has a group and every lamp takes
        the same payload, or concurrent unicasts per lamp otherwise, then assumes each started
        lamp's level and colour in Home Assistant.

        :param zone: Target zone.
        :param payloads: Lamps with the `0xFC03` cluster and their encoded effect payloads.
        :param assume_levels: Level 1..254 to show per lamp IEEE.
        :param assume_colors: Optional `(xy, mireds)` colour tuple per lamp IEEE.
        :param transition: Optional transition time in 1/10 s.
        :param groupcast: Whether to groupcast to the zone's group when eligible.
        :return: Lamps whose unicast effect command failed.
        :raises TransportError: The groupcast failed, or every unicast failed.
        """
        if not payloads:
            return []
        distinct = {payload for _, payload in payloads}
        fade_s = (SCENE_TRANSITION if transition is None else transition) / 10
        lamps = [lamp for lamp, _ in payloads]
        async with self._locks[zone.zone_id]:
            with self._transport.guard_transition(lamps, transition=fade_s):
                if groupcast and zone.group_id is not None and len(distinct) == 1:
                    await self._transport.async_group_command(
                        zone.group_id,
                        CLUSTER_HUE_EFFECTS,
                        CMD_HUE_EFFECT,
                        payloads[0][1],
                        manufacturer=MANUFACTURER_SIGNIFY,
                        expect_on=lamps,
                    )
                    failed: list[Lamp] = []
                else:
                    payload_by_ieee = {lamp.ieee: payload for lamp, payload in payloads}
                    failed = await self._async_each_lamp(
                        lamps,
                        lambda lamp: self._transport.async_command(
                            lamp,
                            CLUSTER_HUE_EFFECTS,
                            CMD_HUE_EFFECT,
                            payload_by_ieee[lamp.ieee],
                            manufacturer=MANUFACTURER_SIGNIFY,
                        ),
                    )
                failed_ieees = {lamp.ieee for lamp in failed}
                _assume_effect_lamps(
                    self._transport,
                    [lamp for lamp in lamps if lamp.ieee not in failed_ieees],
                    assume_levels,
                    assume_colors,
                    transition=fade_s,
                )
                return failed

    async def async_stop_effect(self, zone_id: str, lamps: Sequence[Lamp]) -> None:
        """
        Stop a running Hue effect on the given lamps.

        Concurrently unicasts the `0xFC03` stop payload to each lamp under `zone_id`'s lock.
        Unreachable lamps are logged and skipped so a single offline lamp cannot block the zone.

        :param zone_id: Zone whose lock serialises the stop with other Zigbee sends.
        :param lamps: Lamps running a Hue effect to stop.
        """
        if not lamps:
            return
        payload = hue_stop_effect_payload()
        async with self._locks[zone_id]:
            await asyncio.gather(
                *(self._async_effect_lamp(zone_id, lamp, payload, verb="stop") for lamp in lamps)
            )

    async def async_remove(
        self, zone: ZoneConfig, scene_ids: Iterable[int], lamps: Sequence[Lamp]
    ) -> None:
        """
        Remove standard or saved scenes of a zone from its lamps and forget them.

        On/off lights store no such scenes and are left alone. A lamp that does not answer is
        logged and may keep a scene.

        :param scene_ids: ZCL scene ids; the scenes are stored under the zone's group, under
            group 0x0000 for a single light.
        :param lamps: The lamps of the zone.
        """
        group_id = zone.scene_group
        ids = sorted(scene_ids)
        removals = [
            (lamp, scene_id)
            for lamp in lamps
            if lamp.kind is not LampKind.ON_OFF and not _uses_direct_fallback(lamp, self._cache)
            for scene_id in ids
        ]
        async with self._locks[zone.zone_id]:
            self._cache.forget_scenes(group_id, ids, zone.ieee)
            answered = await asyncio.gather(
                *(self._async_remove(lamp, group_id, scene_id) for lamp, scene_id in removals)
            )
        for (lamp, scene_id), done in zip(removals, answered, strict=True):
            if not done:
                _LOGGER.warning(
                    "%s did not answer the removal of scene 0x%02x of zone %s",
                    lamp.entity_id,
                    scene_id,
                    zone.zone_id,
                )

    async def async_release(
        self, zone_id: str, lamps: Sequence[Lamp], palette_ids: Collection[str] | None = None
    ) -> None:
        """
        Free palette slots of a zone and remove their scenes from the lamps known to store them.

        A lamp that does not answer keeps a scene.

        :param lamps: Lamps that may store the scenes, of any zone.
        :param palette_ids: The palettes to free; None frees all of the zone's.
        """
        async with self._locks[zone_id]:
            for palette_id, scene_id in self._cache.slots(zone_id).items():
                if palette_ids is not None and palette_id not in palette_ids:
                    continue
                if self._cache.slot(zone_id, palette_id) != scene_id:
                    continue
                holders = [
                    lamp
                    for lamp in lamps
                    if self._cache.stored(lamp.ieee, SCENE_GROUP, scene_id) is not None
                ]
                await self._async_release(zone_id, palette_id, holders)

    async def _async_write(
        self,
        zone_id: str,
        palette_id: str,
        scene_id: int,
        pending: Sequence[tuple[Lamp, PaletteContent]],
        lamps: Sequence[Lamp] | None,
    ) -> list[Lamp]:
        """
        Add the scene to the pending lamps; return the lamps that failed.

        :param lamps: The lamps to remove a freed slot's scene from when a lamp is out of space;
            None frees no slot.
        """
        await self._async_evict_to_limit(zone_id, palette_id, scene_id, pending, lamps)
        statuses = list(
            await asyncio.gather(
                *(self._async_add(lamp, scene_id, content) for lamp, content in pending)
            )
        )
        full = [i for i, status in enumerate(statuses) if status == STATUS_INSUFFICIENT_SPACE]
        max_attempts = len(full)
        for _ in range(max_attempts):
            if not full or lamps is None:
                break
            if not await self._async_evict_one(
                zone_id, palette_id, {pending[i][0].ieee for i in full}, lamps
            ):
                break
            retried = await asyncio.gather(
                *(self._async_add(pending[i][0], scene_id, pending[i][1]) for i in full)
            )
            progressed = False
            next_full: list[int] = []
            for i, status in zip(full, retried, strict=True):
                statuses[i] = status
                if status == STATUS_SUCCESS:
                    progressed = True
                elif status == STATUS_INSUFFICIENT_SPACE:
                    next_full.append(i)
            full = next_full
            if not progressed:
                break

        failed: list[Lamp] = []
        for (lamp, _), status in zip(pending, statuses, strict=True):
            if status != STATUS_SUCCESS:
                _log_store_failure(lamp, scene_id, zone_id, status)
                failed.append(lamp)
        return failed

    async def _async_evict_to_limit(
        self,
        zone_id: str,
        palette_id: str,
        scene_id: int,
        pending: Sequence[tuple[Lamp, PaletteContent]],
        lamps: Sequence[Lamp] | None,
    ) -> None:
        """Proactively evict LRU palette slots for new writes that would exceed a known limit."""
        if lamps is None:
            return
        for lamp, _ in pending:
            if self._cache.stored(lamp.ieee, SCENE_GROUP, scene_id) is not None:
                continue
            while (
                limit := self._cache.scene_limit(lamp.ieee)
            ) is not None and self._cache.stored_count(lamp.ieee) >= limit:
                if not await self._async_evict_one(zone_id, palette_id, {lamp.ieee}, lamps):
                    break

    async def _async_evict_one(
        self,
        zone_id: str,
        palette_id: str,
        full_ieees: Collection[str],
        lamps: Sequence[Lamp],
    ) -> bool:
        """Free one non-busy victim slot while holding its owning zone's lock."""
        busy = {z for z, lock in list(self._locks.items()) if z != zone_id and lock.locked()}
        victim = self._cache.eviction_victim(zone_id, palette_id, full_ieees, skip_zones=busy)
        if victim is None:
            return False
        victim_zone_id, victim_palette_id = victim
        if victim_zone_id == zone_id:
            await self._async_release(victim_zone_id, victim_palette_id, lamps)
        else:
            async with self._locks[victim_zone_id]:
                await self._async_release(victim_zone_id, victim_palette_id, lamps)
        return True

    async def _async_store_state(
        self,
        zone: ZoneConfig,
        group_id: int,
        scene_id: int,
        pending: Sequence[tuple[Lamp, StaticSceneContent]],
        set_lamp: LampSetter,
    ) -> list[tuple[Lamp, StaticSceneContent]]:
        """
        Set lamps that hold an empty scene entry to the scene and store their state in it.

        :return: The lamps that could not be set or store the scene.
        """
        if not pending:
            return []
        results = await asyncio.gather(*(set_lamp(lamp, content, 0) for lamp, content in pending))
        unset = [item for item, done in zip(pending, results, strict=True) if not done]
        for lamp, _ in unset:
            self._cache.set_stored(lamp.ieee, group_id, scene_id, None)
        to_store = [item for item, done in zip(pending, results, strict=True) if done]
        if to_store:
            await asyncio.sleep(SETTLE_TIME)
        statuses = await asyncio.gather(
            *(
                self._async_request(lamp, CMD_STORE_SCENE, store_scene_payload(group_id, scene_id))
                for lamp, _ in to_store
            )
        )
        failed: list[tuple[Lamp, StaticSceneContent]] = list(unset)
        for (lamp, content), status in zip(to_store, statuses, strict=True):
            if not lamp.signify and status is not None and status in _DIRECT_FALLBACK_STATUSES:
                self._cache.set_scene_mode(lamp.ieee, "direct")
            if not self._record(
                zone,
                lamp,
                group_id,
                scene_id,
                _cached_static_content(lamp, content),
                status=status,
            ):
                failed.append((lamp, content))
        return failed

    async def _async_start_dynamic(
        self,
        zone: ZoneConfig,
        palette: Palette,
        lamps: Sequence[Lamp],
        scene_id: int,
        *,
        speed: float,
        brightness: int | None,
        transition: int | None,
        groupcast: bool,
        expect_on: Sequence[Lamp] = (),
    ) -> list[Lamp]:
        """Send the dynamic palette command, boosting Gamut C colours for custom palettes."""
        base_colors = [color.xy for color in palette.colors]
        rich_colors = (
            [richer_xy(xy) or xy for xy in base_colors]
            if palette.source is PaletteSource.CUSTOM
            else base_colors
        )
        build = partial(
            dynamic_palette_payload,
            SCENE_GROUP,
            scene_id,
            speed=speed,
            brightness=brightness,
            transition=transition,
        )
        if rich_colors != base_colors and any(lamp.wide_gamut for lamp in lamps):
            rich_payload = build(rich_colors)
            if all(lamp.wide_gamut for lamp in lamps):
                return await self._async_send(
                    zone, lamps, rich_payload, groupcast=groupcast, expect_on=expect_on
                )
            base_payload = build(base_colors)
            return await self._async_each_lamp(
                lamps,
                lambda lamp: self._transport.async_start_dynamic_lamp(
                    lamp, rich_payload if lamp.wide_gamut else base_payload
                ),
            )
        return await self._async_send(
            zone, lamps, build(base_colors), groupcast=groupcast, expect_on=expect_on
        )

    async def _async_send(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        payload: bytes,
        *,
        command: tuple[int, int] | None = None,
        groupcast: bool = True,
        expect_on: Sequence[Lamp] = (),
    ) -> list[Lamp]:
        """
        Groupcast a command to the zone's group, or unicast it to each lamp.

        Sends a Signify scene command when `command` is None, or `(cluster_id, command_id)`
        otherwise.

        :return: Lamps whose unicast failed (always empty for a groupcast).
        """
        if not lamps:
            return []
        if zone.group_id is not None and groupcast:
            if command is None:
                await self._transport.async_start_dynamic(
                    zone.group_id, payload, expect_on=expect_on
                )
            else:
                await self._transport.async_group_command(
                    zone.group_id, command[0], command[1], payload, expect_on=expect_on
                )
            return []
        if command is None:
            return await self._async_each_lamp(
                lamps,
                lambda lamp: self._transport.async_start_dynamic_lamp(lamp, payload),
            )
        cluster_id, command_id = command
        return await self._async_each_lamp(
            lamps,
            lambda lamp: self._transport.async_command(lamp, cluster_id, command_id, payload),
        )

    async def _async_each_lamp(
        self,
        lamps: Sequence[Lamp],
        send: Callable[[Lamp], Awaitable[None]],
    ) -> list[Lamp]:
        """
        Unicast to every lamp, so one lamp cut at the wall does not keep the others from it.

        :return: Lamps whose unicast failed.
        :raises TransportError: No lamp got it.
        """
        if not lamps:
            return []

        async def _send_one(lamp: Lamp) -> TransportError | None:
            try:
                async with self._unicast_sem:
                    await send(lamp)
            except TransportError as err:
                _LOGGER.warning("%s did not get the command: %s", lamp.entity_id, err)
                return err
            return None

        results = await asyncio.gather(*(_send_one(lamp) for lamp in lamps))
        errors = [err for err in results if err is not None]
        if errors and len(errors) == len(lamps):
            raise errors[0]
        return [lamp for lamp, err in zip(lamps, results, strict=True) if err is not None]

    async def _async_effect_lamp(
        self, zone_id: str, lamp: Lamp, payload: bytes, *, verb: str
    ) -> TransportError | None:
        """Unicast a `0xFC03` effect payload to one lamp; log and return any transport error."""
        try:
            async with self._unicast_sem:
                await self._transport.async_command(
                    lamp,
                    CLUSTER_HUE_EFFECTS,
                    CMD_HUE_EFFECT,
                    payload,
                    manufacturer=MANUFACTURER_SIGNIFY,
                )
        except TransportError as err:
            _LOGGER.warning(
                "Could not %s Hue effect on %s of zone %s: %s",
                verb,
                lamp.entity_id,
                zone_id,
                err,
            )
            return err
        return None

    async def _async_recall_lamp(
        self, lamp: Lamp, recall: bytes, level: bytes | None = None
    ) -> bool:
        """Unicast Recall Scene (and optional Move to Level) to one lamp; return if sent."""
        try:
            async with self._unicast_sem:
                await self._transport.async_command(lamp, CLUSTER_SCENES, CMD_RECALL_SCENE, recall)
                if level is not None:
                    await self._transport.async_command(
                        lamp, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, level
                    )
        except TransportError:
            return False
        return True

    async def _async_add_static(
        self, lamp: Lamp, group_id: int, scene_id: int, content: StaticSceneContent
    ) -> int | None:
        """Send Enhanced or standard Add Scene for a static scene, downgrading on rejection."""
        if _direct_static_add(lamp, content):
            payload = add_static_scene_payload(
                group_id,
                scene_id,
                content,
                SCENE_TRANSITION,
                # older white ambiance lamps store xy, not the colour temperature;
                # colour lamps would recall a scene with xy in xy mode
                fill_xy=lamp.kind is LampKind.COLOR_TEMP,
            )
            return await self._async_request(lamp, CMD_ENHANCED_ADD_SCENE, payload)
        if lamp.signify:
            payload = add_empty_scene_payload(group_id, scene_id, SCENE_TRANSITION)
            return await self._async_request(lamp, CMD_ENHANCED_ADD_SCENE, payload)

        transition_s = round(SCENE_TRANSITION / 10)
        if self._cache.scene_mode(lamp.ieee) == "standard":
            payload = add_standard_empty_scene_payload(group_id, scene_id, transition_s)
            status = await self._async_request(lamp, CMD_ADD_SCENE, payload)
            if status is not None and status in _DIRECT_FALLBACK_STATUSES:
                self._cache.set_scene_mode(lamp.ieee, "direct")
            return status

        payload = add_empty_scene_payload(group_id, scene_id, SCENE_TRANSITION)
        status = await self._async_request(lamp, CMD_ENHANCED_ADD_SCENE, payload)
        if status == STATUS_UNSUPPORTED_CLUSTER:
            self._cache.set_scene_mode(lamp.ieee, "direct")
            return status
        if status is not None and status in _STANDARD_FALLBACK_STATUSES:
            _LOGGER.info(
                "%s rejected Enhanced Add Scene (status 0x%02x);"
                " falling back to standard Add Scene",
                lamp.entity_id,
                status,
            )
            self._cache.set_scene_mode(lamp.ieee, "standard")
            standard_payload = add_standard_empty_scene_payload(group_id, scene_id, transition_s)
            status = await self._async_request(lamp, CMD_ADD_SCENE, standard_payload)
            if status is not None and status in _DIRECT_FALLBACK_STATUSES:
                self._cache.set_scene_mode(lamp.ieee, "direct")
        return status

    async def _async_request(self, lamp: Lamp, command_id: int, payload: bytes) -> int | None:
        """Send a Scenes command to one lamp; return the ZCL status, None without response."""
        try:
            async with self._unicast_sem:
                return await self._transport.async_scene_request(lamp, command_id, payload)
        except TransportError:
            return None

    def _record(
        self,
        zone: ZoneConfig,
        lamp: Lamp,
        group_id: int,
        scene_id: int,
        content: StaticSceneContent,
        *,
        status: int | None,
    ) -> bool:
        """Record what a lamp stores after a write and return whether the write succeeded."""
        if status == STATUS_SUCCESS:
            self._cache.set_stored(lamp.ieee, group_id, scene_id, content)
            self._cache.clear_scene_limit_if_exceeded(lamp.ieee)
            return True
        self._cache.set_stored(lamp.ieee, group_id, scene_id, None)
        if (
            status == STATUS_INSUFFICIENT_SPACE
            and (count := self._cache.stored_count(lamp.ieee)) > 0
        ):
            self._cache.record_scene_limit(lamp.ieee, count)
        _log_store_failure(lamp, scene_id, zone.zone_id, status)
        return False

    async def _async_add_gradient_or_fallback(
        self, lamp: Lamp, scene_id: int, content: GradientSceneContent
    ) -> tuple[int, PaletteContent]:
        """Add gradient content, falling back once to a single-colour scene if unsupported."""
        if self._cache.gradient(lamp.ieee) is False and content.points:
            fallback = SceneContent.from_xy_level(content.points[0], content.level)
            status = await self._transport.async_scene_request(
                lamp,
                CMD_ENHANCED_ADD_SCENE,
                add_scene_payload(SCENE_GROUP, scene_id, fallback, SCENE_TRANSITION),
            )
            return status, fallback
        status = await self._transport.async_scene_request(
            lamp,
            CMD_ADD_HUE_SCENE,
            gradient_scene_payload(SCENE_GROUP, scene_id, content, SCENE_TRANSITION),
            manufacturer=MANUFACTURER_SIGNIFY,
        )
        if status in _DIRECT_FALLBACK_STATUSES:
            self._cache.set_gradient(lamp.ieee, gradient=False)
            if content.points:
                fallback = SceneContent.from_xy_level(content.points[0], content.level)
                status = await self._transport.async_scene_request(
                    lamp,
                    CMD_ENHANCED_ADD_SCENE,
                    add_scene_payload(SCENE_GROUP, scene_id, fallback, SCENE_TRANSITION),
                )
                return status, fallback
        return status, content

    async def _async_add(self, lamp: Lamp, scene_id: int, content: PaletteContent) -> int | None:
        """Add the scene to one lamp; return the ZCL status, None without response."""
        status: int | None
        stored_content: PaletteContent = content
        try:
            async with self._unicast_sem:
                if isinstance(content, GradientSceneContent):
                    status, stored_content = await self._async_add_gradient_or_fallback(
                        lamp, scene_id, content
                    )
                else:
                    status = await self._transport.async_scene_request(
                        lamp,
                        CMD_ENHANCED_ADD_SCENE,
                        add_scene_payload(SCENE_GROUP, scene_id, content, SCENE_TRANSITION),
                    )
        except TransportError:
            status = None
        self._cache.set_stored(
            lamp.ieee, SCENE_GROUP, scene_id, stored_content if status == STATUS_SUCCESS else None
        )
        if status == STATUS_SUCCESS:
            self._cache.clear_scene_limit_if_exceeded(lamp.ieee)
        elif (
            status == STATUS_INSUFFICIENT_SPACE
            and (count := self._cache.stored_count(lamp.ieee)) > 0
        ):
            self._cache.record_scene_limit(lamp.ieee, count)
        return status

    async def _async_release(self, zone_id: str, palette_id: str, lamps: Sequence[Lamp]) -> None:
        """Free a palette's slot and remove its scene from the lamps."""
        scene_id = self._cache.release(zone_id, palette_id, ieees=(lamp.ieee for lamp in lamps))
        if scene_id is None:
            return
        _LOGGER.debug("Freeing scene 0x%02x of zone %s", scene_id, zone_id)
        # a lamp without the scene or response is fine
        await asyncio.gather(*(self._async_remove(lamp, SCENE_GROUP, scene_id) for lamp in lamps))

    async def _async_remove(self, lamp: Lamp, group_id: int, scene_id: int) -> bool:
        """Remove a scene from one lamp; return whether the lamp answered, with or without it."""
        payload = remove_scene_payload(group_id, scene_id)
        return await self._async_request(lamp, CMD_REMOVE_SCENE, payload) is not None

    async def _async_read_gradient(self, lamp: Lamp) -> None:
        """Ask a lamp whether it shows gradients and remember the answer."""
        try:
            async with self._unicast_sem:
                features = await self._transport.async_read_features(lamp)
        except TransportError as err:
            _LOGGER.debug("Cannot read the Hue features of %s: %s", lamp.entity_id, err)
            return
        self._cache.set_gradient(lamp.ieee, bool(features & FEATURE_GRADIENT))


def _level_for(
    lamp: Lamp, brightness: int | None, lamp_brightness: Mapping[str, int] | None
) -> int | None:
    """Return the brightness override for `lamp`, preferring `lamp_brightness`."""
    if lamp_brightness is not None and lamp.ieee in lamp_brightness:
        return lamp_brightness[lamp.ieee]
    return brightness


def _assume_effect_lamps(
    transport: SceneTransport,
    lamps: Sequence[Lamp],
    assume_levels: Mapping[str, int],
    assume_colors: Mapping[str, tuple[tuple[float, float] | None, int | None]] | None,
    *,
    transition: float | None = None,
) -> None:
    """Update Home Assistant's assumed level and colour for each started effect lamp."""
    for lamp in lamps:
        xy, mireds = assume_colors.get(lamp.ieee, (None, None)) if assume_colors else (None, None)
        transport.assume_state(
            lamp, assume_levels[lamp.ieee], xy=xy, mireds=mireds, transition=transition
        )


def _assume_static_state(
    transport: SceneTransport,
    lamp: Lamp,
    content: StaticSceneContent,
    brightness: int | None,
    *,
    transition: float | None = None,
) -> None:
    """Update Home Assistant's assumed on/off, level and colour for a static scene lamp."""
    if not content.on:
        transport.assume_state(lamp, None, transition=transition)
        return
    transport.assume_state(
        lamp,
        content.level if brightness is None else brightness,
        xy=content.xy,
        mireds=content.mireds,
        transition=transition,
    )


def _palette_content_xy(content: PaletteContent) -> tuple[float, float] | None:
    """Return the CIE xy colour stored in a palette scene or gradient content."""
    if isinstance(content, SceneContent):
        return (content.x / 65536, content.y / 65536)
    return content.points[0] if content.points else None


def _log_store_failure(lamp: Lamp, scene_id: int, zone_id: str, status: int | None) -> None:
    """Log that a lamp failed to store a scene."""
    _LOGGER.warning(
        "%s could not store scene 0x%02x of zone %s (%s)",
        lamp.entity_id,
        scene_id,
        zone_id,
        "no response" if status is None else f"status 0x{status:02x}",
    )


def _uses_direct_fallback(lamp: Lamp, cache: SceneCache) -> bool:
    """Return whether a non-Signify lamp should bypass ZCL Scenes and use Home Assistant."""
    return not lamp.signify and (not lamp.scenes_cluster or cache.scene_mode(lamp.ieee) == "direct")


def _direct_static_add(lamp: Lamp, content: StaticSceneContent) -> bool:
    """Return whether `lamp` can store `content` silently via Enhanced Add Scene."""
    if not lamp.signify:
        return False
    if content.on and content.xy is None and content.mireds is not None:
        if lamp.zll and lamp.kind is not LampKind.COLOR_TEMP:
            return False
        if lamp.kind is LampKind.COLOR_TEMP and (
            content.mireds > DEFAULT_MAX_MIREDS or content.mireds < DEFAULT_MIN_MIREDS
        ):
            return False
    return True


def _cached_static_content(lamp: Lamp, content: StaticSceneContent) -> StaticSceneContent:
    """Return the cache entry recorded for `lamp` storing `content`."""
    if lamp.signify and not _direct_static_add(lamp, content):
        return replace(content, stored_state=True)
    return content


def _content_to_json(content: StoredContent) -> list[int] | dict[str, Any]:
    """Return scene content in the cache's JSON form."""
    if isinstance(content, GradientSceneContent):
        return {
            "level": content.level,
            "points": [list(point) for point in content.points],
        }
    if isinstance(content, StaticSceneContent):
        data: dict[str, Any] = {"level": content.level, "mireds": content.mireds}
        # only when set, so the content of a standard scene keeps its form
        if content.xy is not None:
            data["xy"] = list(content.xy)
        if not content.on:
            data["on"] = False
        if content.stored_state:
            data["stored_state"] = True
        return data
    return [content.level, content.x, content.y]


def _content_from_json(data: list[int] | dict[str, Any]) -> StoredContent:
    """Return scene content from the cache's JSON form."""
    if isinstance(data, list):
        return SceneContent(*data)
    if "points" in data:
        # Ignore legacy "style" keys written before GradientMode was removed.
        return GradientSceneContent(
            level=data["level"],
            points=tuple((x, y) for x, y in data["points"]),
        )
    xy = data.get("xy")
    return StaticSceneContent(
        level=data["level"],
        mireds=data["mireds"],
        xy=None if xy is None else tuple(xy),
        on=data.get("on", True),
        stored_state=bool(data.get("stored_state", False)),
    )


def _shortest_path(points: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """Return the points in the order that makes the shortest path through them."""
    # neighbouring gradient points blend, so like the Hue app the gradient runs along the shortest
    # path; there are a few points only, so every order is tried and the first shortest one wins
    return min(
        itertools.permutations(points),
        key=lambda path: sum(itertools.starmap(math.dist, itertools.pairwise(path))),
    )
