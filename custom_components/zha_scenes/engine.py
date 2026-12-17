"""Start colours, lazily stored scenes, the dynamic palette start and the static scene recall."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
import itertools
import logging
import math
from typing import Any, Protocol

from .models import Gradient, Lamp, LampKind, Palette, PaletteSource, ZoneConfig
from .protocol import (
    CLUSTER_HUE_EFFECTS,
    CLUSTER_LEVEL,
    CLUSTER_SCENES,
    CMD_ADD_HUE_SCENE,
    CMD_ENHANCED_ADD_SCENE,
    CMD_HUE_EFFECT,
    CMD_MOVE_TO_LEVEL,
    CMD_RECALL_SCENE,
    CMD_REMOVE_SCENE,
    CMD_STORE_SCENE,
    FEATURE_GRADIENT,
    MANUFACTURER_SIGNIFY,
    MAX_LEVEL,
    STATUS_INSUFFICIENT_SPACE,
    STATUS_SUCCESS,
    GradientSceneContent,
    SceneContent,
    StaticSceneContent,
    add_empty_scene_payload,
    add_scene_payload,
    add_static_scene_payload,
    dynamic_palette_payload,
    gradient_scene_payload,
    hue_recall_payload,
    hue_stop_effect_payload,
    level_from_percent,
    move_to_level_payload,
    recall_scene_payload,
    remove_scene_payload,
    richer_xy,
    store_scene_payload,
)

_LOGGER = logging.getLogger(__name__)

FIRST_SCENE_ID = 0x80
LAST_SCENE_ID = 0xFE
# ids of the saved scenes, stored under the zone's group like the standard scenes
CAPTURED_SCENE_IDS = range(0x20, 0x80)
# like the Hue bridge: scenes of a real group would be lost when a lamp leaves that group
# or when a Remove All Scenes is sent to it
SCENE_GROUP = 0x0000
SCENE_TRANSITION = 4  # 1/10 s, the Hue default
MAX_GRADIENT_POINTS = 5  # what current Hue gradient lamps take
# seconds for a light set through Home Assistant to reach its state before Store Scene takes it
SETTLE_TIME = 1.0
# colour temperatures in mired up to this one are not corrected
CORRECTION_PIVOT = 300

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

    async def async_start_dynamic(self, group_id: int, payload: bytes) -> None:
        """
        Groupcast the Signify scene command to a Zigbee group.

        :param payload: From `dynamic_palette_payload` or `hue_recall_payload`.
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
    ) -> None:
        """
        Groupcast a cluster command to a Zigbee group.

        :param manufacturer: Manufacturer code of a manufacturer specific command.
        :raises TransportError: The frame could not be sent.
        """

    def assume_state(self, lamp: Lamp, level: int | None) -> None:
        """
        Show a lamp in Home Assistant in the state it was started in; sends nothing.

        :param level: Level 1..254 of a lamp that is on; None for a lamp that is off.
        """


@dataclass(frozen=True, slots=True)
class LampTarget:
    """
    Start state of a lamp.

    :param xy: Start colour.
    :param brightness: Brightness in percent (0..100).
    :param gradient: Start gradient for gradient lamps.
    :param mirek: Colour temperature for lamps without colour, if the palette has one.
    :param ct_brightness: Brightness in percent (0..100) of the palette's colour temperature,
        for lamps without colour, if the palette has one.
    """

    xy: tuple[float, float]
    brightness: float
    gradient: Gradient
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
    """

    targets: dict[str, LampTarget] = field(default_factory=dict)
    static_contents: dict[str, StaticSceneContent] = field(default_factory=dict)
    animating: frozenset[str] = frozenset()
    failed: frozenset[str] = frozenset()

    def expected_levels(self, lamps: Sequence[Lamp], brightness: int | None) -> dict[str, int]:
        """
        Return the level each lamp that the activation switched on should show.

        On/off lights, lamps that are off in the scene and lamps the activation left alone
        are left out.

        :param lamps: Lamps of the zone.
        :param brightness: Brightness 1..255 the activation used instead of the scene's.
        :return: Level 1..254 by entity id.
        """
        override = None if brightness is None else min(MAX_LEVEL, brightness)
        levels: dict[str, int] = {}
        for lamp in lamps:
            if lamp.kind is LampKind.ON_OFF:
                continue
            if (content := self.static_contents.get(lamp.ieee)) is not None:
                if content.on:
                    levels[lamp.entity_id] = content.level if override is None else override
            elif (target := self.targets.get(lamp.ieee)) is not None:
                if override is not None:
                    levels[lamp.entity_id] = override
                elif (
                    lamp.kind in (LampKind.COLOR_TEMP, LampKind.PLAIN)
                    and target.ct_brightness is not None
                ):
                    # lamps without colour show the palette's white, as `_async_turn_on` sets them
                    levels[lamp.entity_id] = level_from_percent(target.ct_brightness)
                else:
                    levels[lamp.entity_id] = level_from_percent(target.brightness)
        return levels


def assign_targets(
    lamps: Sequence[Lamp], clusters: Sequence[Sequence[str]], palette: Palette
) -> dict[str, LampTarget]:
    """
    Return the start state of every lamp, keyed by IEEE.

    Lamps of a cluster share one start state; every other lamp is a cluster of its own.
    The clusters that have a lamp showing colour get the palette colours in turn and
    gradient lamps show the palette colours as a smooth gradient. Clusters of lamps
    without colour take no turn: they get the first palette colour, used when the palette
    has no colour temperature. The result only depends
    on the input, so lamps keep their start colour across activations.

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
    palette_gradient = Gradient(
        points=_shortest_path([color.xy for color in palette.colors[:MAX_GRADIENT_POINTS]])
    )
    boost_wide_gamut = palette.source is PaletteSource.CUSTOM
    rich_gradient = (
        Gradient(points=tuple(richer_xy(point) or point for point in palette_gradient.points))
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
    `shown_max_mireds` lands on `max_mireds`, and limited to `max_mireds`.

    :param mireds: Wanted colour temperature in mired.
    :param max_mireds: Warmest colour temperature the lamp accepts.
    :param shown_max_mireds: Warmest colour temperature the lamp really shows, between
        `CORRECTION_PIVOT` and `max_mireds`.
    """
    if mireds <= CORRECTION_PIVOT:
        return mireds
    stretch = (max_mireds - CORRECTION_PIVOT) / (shown_max_mireds - CORRECTION_PIVOT)
    return min(max_mireds, round(CORRECTION_PIVOT + (mireds - CORRECTION_PIVOT) * stretch))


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
        self._save = save

    def as_dict(self) -> dict[str, Any]:
        """Return the state to persist."""
        return {"slots": self._slots, "scenes": self._scenes, "gradient": self._gradient}

    def slot(self, zone_id: str, palette_id: str) -> int | None:
        """Return the scene id of a palette in a zone, if it has one."""
        if slot := self._slots.get(zone_id, {}).get(palette_id):
            return slot["scene_id"]
        return None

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
        self._slots.setdefault(zone_id, {})[palette_id] = {"scene_id": scene_id, "used": 0}
        self._save()
        return scene_id

    def least_recently_used(self, zone_id: str, exclude: str) -> str | None:
        """Return the palette id of the zone's least recently used slot other than `exclude`."""
        slots = self._slots.get(zone_id, {})
        candidates = [palette_id for palette_id in slots if palette_id != exclude]
        return min(candidates, key=lambda p: slots[p]["used"], default=None)

    def touch(self, zone_id: str, palette_id: str) -> None:
        """Mark a palette's slot as the most recently used one."""
        latest = max(slot["used"] for slots in self._slots.values() for slot in slots.values())
        self._slots[zone_id][palette_id]["used"] = latest + 1
        self._save()

    def release(self, zone_id: str, palette_id: str) -> int:
        """Drop a palette's slot and everything known about it; return its scene id."""
        scene_id = self._slots[zone_id].pop(palette_id)["scene_id"]
        for scenes in self._scenes.values():
            scenes.pop(scene_key(SCENE_GROUP, scene_id), None)
        self._save()
        return scene_id

    def stored(self, ieee: str, group_id: int, scene_id: int) -> StoredContent | None:
        """Return what a lamp stores for a scene of a group, None if unknown."""
        if content := self._scenes.get(ieee, {}).get(scene_key(group_id, scene_id)):
            return _content_from_json(content)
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

    def forget_lamp(self, ieee: str) -> None:
        """Forget all scenes and the gradient support of a lamp, e.g. after it was reset."""
        scenes = self._scenes.pop(ieee, None)
        gradient = self._gradient.pop(ieee, None)
        if scenes is not None or gradient is not None:
            self._save()

    def forget_zone(self, zone_id: str) -> None:
        """Forget what the lamps store for a zone's palettes, so they are written again."""
        keys = {
            scene_key(SCENE_GROUP, slot["scene_id"])
            for slot in self._slots.get(zone_id, {}).values()
        }
        for scenes in self._scenes.values():
            for key in keys & scenes.keys():
                del scenes[key]
        self._save()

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
    ) -> list[Lamp]:
        """
        Start a palette on a zone, dynamically or statically.

        Writes the palette's scene to the lamps whose stored content is unknown or
        different, then starts the palette with one groupcast to the zone's group, so all
        lamps start together, or with unicasts when `groupcast` is False or the zone is a
        single light. When `dynamic` is False, the stored scene is recalled statically
        without starting the animation.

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
        :return: Lamps that could not store the scene and will not animate.
        :raises TransportError: The start could not be sent.
        """
        zone_id = zone.zone_id
        async with self._locks[zone_id]:
            lamps = [lamp for lamp, _ in contents]
            scene_id = self._cache.slot(zone_id, palette.palette_id)
            if scene_id is None:
                scene_id = self._cache.allocate(zone_id, palette.palette_id)
            pending = [
                (lamp, content)
                for lamp, content in contents
                if self._cache.stored(lamp.ieee, SCENE_GROUP, scene_id) != content
            ]
            failed = await self._async_write(zone_id, palette.palette_id, scene_id, pending, lamps)
            self._cache.touch(zone_id, palette.palette_id)
            if dynamic:
                await self._async_start_dynamic(
                    zone,
                    palette,
                    lamps,
                    scene_id,
                    speed=speed,
                    brightness=brightness,
                    transition=transition,
                    groupcast=groupcast,
                )
            elif brightness is not None:
                payload = hue_recall_payload(
                    SCENE_GROUP, scene_id, brightness=brightness, transition=transition
                )
                await self._async_send_signify(zone, lamps, payload, groupcast=groupcast)
            else:
                payload = recall_scene_payload(SCENE_GROUP, scene_id, transition=transition)
                if zone.group_id is None or not groupcast:
                    for lamp in lamps:
                        await self._transport.async_command(
                            lamp, CLUSTER_SCENES, CMD_RECALL_SCENE, payload
                        )
                else:
                    await self._transport.async_group_command(
                        zone.group_id, CLUSTER_SCENES, CMD_RECALL_SCENE, payload
                    )
            # the groupcast is not answered and lamps can report late
            for lamp, content in contents:
                if lamp not in failed:
                    self._transport.assume_state(
                        lamp, content.level if brightness is None else brightness
                    )
            return failed

    async def async_start_single_lamp(
        self,
        zone: ZoneConfig,
        palette: Palette,
        lamp: Lamp,
        content: PaletteContent,
        *,
        brightness: int | None = None,
        transition: int | None = None,
    ) -> bool:
        """
        Statically recall a palette on a single lamp using unicast only.

        Writes the palette's stored scene to `lamp` if unknown or different (without evicting
        other zone palettes on insufficient space), then recalls it strictly via unicast so
        sibling lamps in the zone are untouched.

        :param zone: Zone owning the palette slot.
        :param palette: Palette to recall.
        :param lamp: Target dynamic lamp.
        :param content: Scene or gradient content for `lamp`.
        :param brightness: Optional level 1..254 instead of the stored level.
        :param transition: Optional transition time in 1/10 s.
        :return: False if storing the scene on `lamp` failed (caller should fall back to
            `light.turn_on`), True once the unicast recall succeeded.
        :raises TransportError: The unicast recall could not be sent.
        """
        zone_id = zone.zone_id
        async with self._locks[zone_id]:
            scene_id = self._cache.slot(zone_id, palette.palette_id)
            if scene_id is None:
                scene_id = self._cache.allocate(zone_id, palette.palette_id)
            if self._cache.stored(lamp.ieee, SCENE_GROUP, scene_id) != content:
                status = await self._async_add(lamp, scene_id, content)
                if status != STATUS_SUCCESS:
                    _LOGGER.warning(
                        "%s could not store scene 0x%02x of zone %s (%s)",
                        lamp.entity_id,
                        scene_id,
                        zone_id,
                        "no response" if status is None else f"status 0x{status:02x}",
                    )
                    return False
            self._cache.touch(zone_id, palette.palette_id)
            if brightness is not None:
                payload = hue_recall_payload(
                    SCENE_GROUP, scene_id, brightness=brightness, transition=transition
                )
                await self._transport.async_start_dynamic_lamp(lamp, payload)
            else:
                payload = recall_scene_payload(SCENE_GROUP, scene_id, transition=transition)
                await self._transport.async_command(lamp, CLUSTER_SCENES, CMD_RECALL_SCENE, payload)
            self._transport.assume_state(lamp, content.level if brightness is None else brightness)
            return True

    async def async_recall(
        self,
        zone: ZoneConfig,
        scene_id: int,
        contents: Sequence[tuple[Lamp, StaticSceneContent]],
        set_lamp: LampSetter,
        *,
        brightness: int | None = None,
        transition: int | None = None,
    ) -> None:
        """
        Recall a standard or saved scene on a zone.

        First stores the scene in the lamps whose stored content is unknown or different:
        Signify lamps take it silently, other lamps are set to it with `set_lamp` and store
        their state. Then recalls it with one groupcast to the zone's group, or a unicast to
        the lamp of a single-light zone, followed by Move to Level for `brightness`. With
        `brightness`, lamps with the Hue effects cluster get the scene at that level in one
        Signify command instead; the other lamps of their zone then get the recall and Move
        to Level as unicasts. Lamps that could not store the scene, or not get those
        unicasts, are set with `set_lamp` instead. On/off lights store nothing; they are set
        with `set_lamp` to their content, without `brightness`.

        :param zone: The zone to recall the scene on.
        :param scene_id: ZCL scene id; the scene is stored under the zone's group, under group
            0x0000 for a single light.
        :param contents: The lamps of the zone with their content for the scene.
        :param set_lamp: Sets a lamp to a scene state through Home Assistant.
        :param brightness: Level 1..254 for all lamps instead of the scene's.
        :param transition: Transition time in 1/10 s instead of the stored one.
        :raises TransportError: The recall could not be sent.
        """
        group_id = SCENE_GROUP if zone.group_id is None else zone.group_id
        fade = SCENE_TRANSITION if transition is None else transition
        on_off = [(lamp, content) for lamp, content in contents if lamp.kind is LampKind.ON_OFF]
        dimmable = [
            (lamp, content) for lamp, content in contents if lamp.kind is not LampKind.ON_OFF
        ]
        async with self._locks[zone.zone_id]:
            pending = [
                (lamp, content)
                for lamp, content in dimmable
                if self._cache.stored(lamp.ieee, group_id, scene_id)
                != _cached_static_content(lamp, content)
            ]
            direct = [
                (lamp, content) for lamp, content in pending if _direct_static_add(lamp, content)
            ]
            indirect = [
                (lamp, content)
                for lamp, content in pending
                if not _direct_static_add(lamp, content)
            ]
            added = await asyncio.gather(
                *(
                    self._async_request(
                        lamp,
                        CMD_ENHANCED_ADD_SCENE,
                        add_static_scene_payload(
                            group_id,
                            scene_id,
                            content,
                            SCENE_TRANSITION,
                            # older white ambiance lamps store xy, not the colour temperature;
                            # colour lamps would recall a scene with xy in xy mode
                            fill_xy=lamp.kind is LampKind.COLOR_TEMP,
                        ),
                    )
                    for lamp, content in direct
                ),
                *(
                    self._async_request(
                        lamp,
                        CMD_ENHANCED_ADD_SCENE,
                        add_empty_scene_payload(group_id, scene_id, SCENE_TRANSITION),
                    )
                    for lamp, _ in indirect
                ),
            )
            missing: list[tuple[Lamp, StaticSceneContent]] = []
            to_store: list[tuple[Lamp, StaticSceneContent]] = []
            for (lamp, content), status in zip([*direct, *indirect], added, strict=True):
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

            hue = [lamp for lamp, _ in dimmable if lamp.hue_effects]
            if brightness is not None and hue:
                # Hue lamps take the scene at the brightness in one command; a Move to Level after
                # the Recall Scene would show them the scene's own level first
                payload = hue_recall_payload(
                    group_id, scene_id, brightness=brightness, transition=transition
                )
                if zone.group_id is None:
                    for lamp in hue:
                        await self._transport.async_start_dynamic_lamp(lamp, payload)
                else:
                    await self._transport.async_start_dynamic(zone.group_id, payload)
                # unicasts to the other lamps, so the Hue lamps do not get the Recall Scene
                skipped = {lamp.ieee for lamp, _ in missing}
                others = [
                    (lamp, content)
                    for lamp, content in dimmable
                    if not lamp.hue_effects and lamp.ieee not in skipped
                ]
                recall = recall_scene_payload(group_id, scene_id, transition)
                level = move_to_level_payload(brightness, fade)
                sent = await asyncio.gather(
                    *(self._async_recall_lamp(lamp, recall, level) for lamp, _ in others)
                )
                missing += [entry for entry, ok in zip(others, sent, strict=True) if not ok]
            else:
                payload = recall_scene_payload(group_id, scene_id, transition)
                await self._async_send(zone, dimmable, CLUSTER_SCENES, CMD_RECALL_SCENE, payload)
                if brightness is not None:
                    payload = move_to_level_payload(brightness, fade)
                    await self._async_send(
                        zone, dimmable, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, payload
                    )
            unset = {lamp.ieee for lamp, _ in missing}
            for lamp, content in dimmable:
                if lamp.ieee not in unset:
                    shown = (brightness or content.level) if content.on else None
                    self._transport.assume_state(lamp, shown)
            await asyncio.gather(
                *(
                    set_lamp(
                        lamp,
                        content if brightness is None else replace(content, level=brightness),
                        fade,
                    )
                    for lamp, content in missing
                ),
                *(set_lamp(lamp, content, fade) for lamp, content in on_off),
            )

    async def async_recall_single_lamp(
        self,
        zone: ZoneConfig,
        scene_id: int,
        lamp: Lamp,
        content: StaticSceneContent,
        set_lamp: LampSetter,
        *,
        brightness: int | None = None,
        transition: int | None = None,
    ) -> None:
        """
        Recall a standard or saved scene on a single lamp using unicast only.

        Stores the scene on `lamp` if unknown or different, falling back to `set_lamp` when
        storing fails, then recalls strictly via unicast (never groupcast) so sibling lamps in
        the zone are untouched. On/off lights are set through `set_lamp` directly.

        :param zone: Zone owning the scene.
        :param scene_id: ZCL scene id stored under the zone's group (or `0x0000` for a single
            light).
        :param lamp: Target lamp.
        :param content: Scene content for `lamp`.
        :param set_lamp: Sets `lamp` through Home Assistant.
        :param brightness: Optional level 1..254 instead of the scene's.
        :param transition: Optional transition time in 1/10 s.
        :raises TransportError: The unicast recall or fallback `set_lamp` failed.
        """
        fade = SCENE_TRANSITION if transition is None else transition
        if lamp.kind is LampKind.ON_OFF:
            if not await set_lamp(lamp, content, fade):
                raise TransportError(f"could not set {lamp.entity_id}")
            return
        group_id = SCENE_GROUP if zone.group_id is None else zone.group_id
        async with self._locks[zone.zone_id]:
            stored = True
            expected_cached = _cached_static_content(lamp, content)
            if self._cache.stored(lamp.ieee, group_id, scene_id) != expected_cached:
                if _direct_static_add(lamp, content):
                    status = await self._async_request(
                        lamp,
                        CMD_ENHANCED_ADD_SCENE,
                        add_static_scene_payload(
                            group_id,
                            scene_id,
                            content,
                            SCENE_TRANSITION,
                            fill_xy=lamp.kind is LampKind.COLOR_TEMP,
                        ),
                    )
                    stored = self._record(
                        zone, lamp, group_id, scene_id, expected_cached, status=status
                    )
                else:
                    status = await self._async_request(
                        lamp,
                        CMD_ENHANCED_ADD_SCENE,
                        add_empty_scene_payload(group_id, scene_id, SCENE_TRANSITION),
                    )
                    if status == STATUS_SUCCESS:
                        unset = await self._async_store_state(
                            zone, group_id, scene_id, [(lamp, content)], set_lamp
                        )
                        stored = (
                            not unset
                            and self._cache.stored(lamp.ieee, group_id, scene_id) == expected_cached
                        )
                    else:
                        self._record(zone, lamp, group_id, scene_id, expected_cached, status=status)
                        stored = False
            if not stored:
                fallback = content if brightness is None else replace(content, level=brightness)
                if not await set_lamp(lamp, fallback, fade):
                    raise TransportError(f"could not set {lamp.entity_id}")
                return
            if brightness is not None and lamp.hue_effects:
                payload = hue_recall_payload(
                    group_id, scene_id, brightness=brightness, transition=transition
                )
                await self._transport.async_start_dynamic_lamp(lamp, payload)
            else:
                await self._transport.async_command(
                    lamp,
                    CLUSTER_SCENES,
                    CMD_RECALL_SCENE,
                    recall_scene_payload(group_id, scene_id, transition),
                )
                if brightness is not None:
                    await self._transport.async_command(
                        lamp,
                        CLUSTER_LEVEL,
                        CMD_MOVE_TO_LEVEL,
                        move_to_level_payload(brightness, fade),
                    )
            shown = (
                None if not content.on else (content.level if brightness is None else brightness)
            )
            self._transport.assume_state(lamp, shown)

    async def async_start_effect(
        self,
        zone: ZoneConfig,
        payloads: Sequence[tuple[Lamp, bytes]],
        assume_levels: Mapping[str, int],
        *,
        groupcast: bool = True,
    ) -> list[Lamp]:
        """
        Start a native Hue effect on the zone's Hue effects lamps.

        Sends one groupcast when `groupcast` is True, the zone has a group and every lamp takes
        the same payload, or concurrent unicasts per lamp otherwise, then assumes each started
        lamp's level in Home Assistant.

        :param zone: Target zone.
        :param payloads: Lamps with the `0xFC03` cluster and their encoded effect payloads.
        :param assume_levels: Level 1..254 to show per lamp IEEE.
        :param groupcast: Whether to groupcast to the zone's group when eligible.
        :return: Lamps whose unicast effect command failed.
        :raises TransportError: The groupcast failed, or every unicast failed.
        """
        if not payloads:
            return []
        distinct = {payload for _, payload in payloads}
        async with self._locks[zone.zone_id]:
            if groupcast and zone.group_id is not None and len(distinct) == 1:
                await self._transport.async_group_command(
                    zone.group_id,
                    CLUSTER_HUE_EFFECTS,
                    CMD_HUE_EFFECT,
                    payloads[0][1],
                    manufacturer=MANUFACTURER_SIGNIFY,
                )
                for lamp, _ in payloads:
                    self._transport.assume_state(lamp, assume_levels[lamp.ieee])
                return []
            errors = await asyncio.gather(
                *(
                    self._async_start_effect_lamp(zone.zone_id, lamp, payload)
                    for lamp, payload in payloads
                )
            )
            succeeded = [
                lamp for (lamp, _), err in zip(payloads, errors, strict=True) if err is None
            ]
            failed = [
                lamp for (lamp, _), err in zip(payloads, errors, strict=True) if err is not None
            ]
            if not succeeded:
                first_error = next(err for err in errors if err is not None)
                raise first_error
            for lamp in succeeded:
                self._transport.assume_state(lamp, assume_levels[lamp.ieee])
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
                *(self._async_stop_effect_lamp(zone_id, lamp, payload) for lamp in lamps)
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
        group_id = SCENE_GROUP if zone.group_id is None else zone.group_id
        ids = sorted(scene_ids)
        removals = [
            (lamp, scene_id)
            for lamp in lamps
            if lamp.kind is not LampKind.ON_OFF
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

    async def _async_write(
        self,
        zone_id: str,
        palette_id: str,
        scene_id: int,
        pending: Sequence[tuple[Lamp, PaletteContent]],
        lamps: Sequence[Lamp],
    ) -> list[Lamp]:
        """Add the scene to the pending lamps; return the lamps that failed."""
        statuses = list(
            await asyncio.gather(
                *(self._async_add(lamp, scene_id, content) for lamp, content in pending)
            )
        )
        full = [i for i, status in enumerate(statuses) if status == STATUS_INSUFFICIENT_SPACE]
        if full and (victim := self._cache.least_recently_used(zone_id, exclude=palette_id)):
            await self._async_evict(zone_id, victim, lamps)
            retried = await asyncio.gather(
                *(self._async_add(pending[i][0], scene_id, pending[i][1]) for i in full)
            )
            for i, status in zip(full, retried, strict=True):
                statuses[i] = status

        failed: list[Lamp] = []
        for (lamp, _), status in zip(pending, statuses, strict=True):
            if status != STATUS_SUCCESS:
                _LOGGER.warning(
                    "%s could not store scene 0x%02x of zone %s (%s)",
                    lamp.entity_id,
                    scene_id,
                    zone_id,
                    "no response" if status is None else f"status 0x{status:02x}",
                )
                failed.append(lamp)
        return failed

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

        :return: The lamps that could not be set; they store nothing.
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
        for (lamp, content), status in zip(to_store, statuses, strict=True):
            self._record(
                zone,
                lamp,
                group_id,
                scene_id,
                _cached_static_content(lamp, content),
                status=status,
            )
        return unset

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
    ) -> None:
        """Send the dynamic palette command, boosting Gamut C colours for custom palettes."""
        base_colors = [color.xy for color in palette.colors]
        rich_colors = (
            [richer_xy(xy) or xy for xy in base_colors]
            if palette.source is PaletteSource.CUSTOM
            else base_colors
        )
        if rich_colors != base_colors and any(lamp.wide_gamut for lamp in lamps):
            rich_payload = dynamic_palette_payload(
                SCENE_GROUP,
                scene_id,
                rich_colors,
                speed=speed,
                brightness=brightness,
                transition=transition,
            )
            if all(lamp.wide_gamut for lamp in lamps):
                await self._async_send_signify(zone, lamps, rich_payload, groupcast=groupcast)
                return
            base_payload = dynamic_palette_payload(
                SCENE_GROUP,
                scene_id,
                base_colors,
                speed=speed,
                brightness=brightness,
                transition=transition,
            )
            for lamp in lamps:
                await self._transport.async_start_dynamic_lamp(
                    lamp, rich_payload if lamp.wide_gamut else base_payload
                )
            return
        payload = dynamic_palette_payload(
            SCENE_GROUP,
            scene_id,
            base_colors,
            speed=speed,
            brightness=brightness,
            transition=transition,
        )
        await self._async_send_signify(zone, lamps, payload, groupcast=groupcast)

    async def _async_send_signify(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        payload: bytes,
        *,
        groupcast: bool = True,
    ) -> None:
        """Groupcast a Signify scene command to a group, or unicast it to the lamps."""
        if zone.group_id is None or not groupcast:
            for lamp in lamps:
                await self._transport.async_start_dynamic_lamp(lamp, payload)
        else:
            await self._transport.async_start_dynamic(zone.group_id, payload)

    async def _async_send(
        self,
        zone: ZoneConfig,
        contents: Sequence[tuple[Lamp, StaticSceneContent]],
        cluster_id: int,
        command_id: int,
        payload: bytes,
    ) -> None:
        """Groupcast a command to the zone's group, or unicast it to the lamp of a single light."""
        if zone.group_id is None:
            for lamp, _ in contents:
                await self._transport.async_command(lamp, cluster_id, command_id, payload)
        else:
            await self._transport.async_group_command(
                zone.group_id, cluster_id, command_id, payload
            )

    async def _async_start_effect_lamp(
        self, zone_id: str, lamp: Lamp, payload: bytes
    ) -> TransportError | None:
        """Unicast a `0xFC03` effect payload to one lamp; return the error on failure."""
        try:
            await self._transport.async_command(
                lamp,
                CLUSTER_HUE_EFFECTS,
                CMD_HUE_EFFECT,
                payload,
                manufacturer=MANUFACTURER_SIGNIFY,
            )
        except TransportError as err:
            _LOGGER.warning(
                "Could not start Hue effect on %s of zone %s: %s",
                lamp.entity_id,
                zone_id,
                err,
            )
            return err
        return None

    async def _async_stop_effect_lamp(self, zone_id: str, lamp: Lamp, payload: bytes) -> None:
        """Unicast the `0xFC03` stop payload to one lamp; log and ignore transport errors."""
        try:
            await self._transport.async_command(
                lamp,
                CLUSTER_HUE_EFFECTS,
                CMD_HUE_EFFECT,
                payload,
                manufacturer=MANUFACTURER_SIGNIFY,
            )
        except TransportError as err:
            _LOGGER.warning(
                "Could not stop Hue effect on %s of zone %s: %s",
                lamp.entity_id,
                zone_id,
                err,
            )

    async def _async_recall_lamp(self, lamp: Lamp, recall: bytes, level: bytes) -> bool:
        """Unicast Recall Scene and Move to Level to one lamp; return whether both were sent."""
        try:
            await self._transport.async_command(lamp, CLUSTER_SCENES, CMD_RECALL_SCENE, recall)
            await self._transport.async_command(lamp, CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, level)
        except TransportError:
            return False
        return True

    async def _async_request(self, lamp: Lamp, command_id: int, payload: bytes) -> int | None:
        """Send a Scenes command to one lamp; return the ZCL status, None without response."""
        try:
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
            return True
        self._cache.set_stored(lamp.ieee, group_id, scene_id, None)
        _LOGGER.warning(
            "%s could not store scene 0x%02x of zone %s (%s)",
            lamp.entity_id,
            scene_id,
            zone.zone_id,
            "no response" if status is None else f"status 0x{status:02x}",
        )
        return False

    async def _async_add(self, lamp: Lamp, scene_id: int, content: PaletteContent) -> int | None:
        """Add the scene to one lamp; return the ZCL status, None without response."""
        try:
            if isinstance(content, GradientSceneContent):
                status = await self._transport.async_scene_request(
                    lamp,
                    CMD_ADD_HUE_SCENE,
                    gradient_scene_payload(SCENE_GROUP, scene_id, content, SCENE_TRANSITION),
                    manufacturer=MANUFACTURER_SIGNIFY,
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
            lamp.ieee, SCENE_GROUP, scene_id, content if status == STATUS_SUCCESS else None
        )
        return status

    async def _async_evict(self, zone_id: str, palette_id: str, lamps: Sequence[Lamp]) -> None:
        """Remove a palette's scene from the zone's lamps and free its slot."""
        scene_id = self._cache.release(zone_id, palette_id)
        _LOGGER.debug("Evicting scene 0x%02x of zone %s", scene_id, zone_id)
        # a lamp without the scene or response is fine
        await asyncio.gather(*(self._async_remove(lamp, SCENE_GROUP, scene_id) for lamp in lamps))

    async def _async_remove(self, lamp: Lamp, group_id: int, scene_id: int) -> bool:
        """Remove a scene from one lamp; return whether the lamp answered, with or without it."""
        payload = remove_scene_payload(group_id, scene_id)
        return await self._async_request(lamp, CMD_REMOVE_SCENE, payload) is not None

    async def _async_read_gradient(self, lamp: Lamp) -> None:
        """Ask a lamp whether it shows gradients and remember the answer."""
        try:
            features = await self._transport.async_read_features(lamp)
        except TransportError as err:
            _LOGGER.debug("Cannot read the Hue features of %s: %s", lamp.entity_id, err)
            return
        self._cache.set_gradient(lamp.ieee, bool(features & FEATURE_GRADIENT))


def _direct_static_add(lamp: Lamp, content: StaticSceneContent) -> bool:
    """Return whether `lamp` can store `content` silently via Enhanced Add Scene."""
    if not lamp.signify:
        return False
    return not (
        lamp.zll
        and lamp.kind is not LampKind.COLOR_TEMP
        and content.on
        and content.xy is None
        and content.mireds is not None
    )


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
            "style": content.style,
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
        return GradientSceneContent(
            level=data["level"],
            points=tuple((x, y) for x, y in data["points"]),
            style=data["style"],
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
