"""Per-lamp Own Scene, targeted unicast activation, and single-lamp Hue effect control."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Sequence
import logging
from typing import TYPE_CHECKING

from homeassistant.const import STATE_OFF
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .builtin import HUE_EFFECTS
from .const import DOMAIN, SIGNAL_PLAYBACK_UPDATED, SIGNAL_ZONE_LAMPS_UPDATED
from .dispatcher import (
    MIN_ANIMATED_COLORS,
    build_lamp_effect,
    fade_poll_targets,
    runs_native_effect,
    scale_level,
    static_target_brightness,
)
from .engine import ActivationOutcome, TransportError, assign_targets
from .models import Lamp, LampKind, LampScene, PaletteSource, SceneKind, ZoneConfig
from .protocol import level_from_percent
from .smart_scenes import CATCHUP_TRANSITION_SECONDS
from .tracker import FADE_POLL_MIN_TRANSITION, expected_lamps
from .zigbee import send_failed

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)


class LampSceneController:
    """Manages per-lamp Own Scenes, targeted unicast starts, and single-lamp Hue effects."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: ScenicZhaManager,
        lamp_scenes: dict[str, LampScene],
        active_keys: dict[str, tuple[str, str]],
    ) -> None:
        """Initialize the per-lamp scene controller sharing manager-owned dicts."""
        self._hass = hass
        self._manager = manager
        self._lamp_scenes = lamp_scenes
        self._lamp_active_keys = active_keys

    def lamp_can_pause(self, lamp: Lamp, own: LampScene) -> bool:
        """Return whether the lamp is a dynamic one running a palette of two or more colours."""
        zone = self._manager.zones.get(own.zone_id)
        raw_palette = self._manager.palettes.get(own.key)
        palette = self._manager.zone_palette(zone, raw_palette) if raw_palette is not None else None
        return (
            lamp.kind is LampKind.DYNAMIC
            and palette is not None
            and len(palette.colors) >= MIN_ANIMATED_COLORS
        )

    @callback
    def lamp_scene_zone_id(self, zone_id: str, entity_id: str) -> str | None:
        """Return the room a light's Own Scene was started from, or None when it has none."""
        lamp = self.resolve_zone_lamp(
            self._manager.zone_lamps(self._manager.zones[zone_id]), entity_id
        )
        return own.zone_id if (own := self._lamp_scenes.get(lamp.ieee)) else None

    async def async_set_lamp_playing(
        self,
        zone_id: str,
        entity_id: str,
        playing: bool,
        *,
        context: Context | None,
    ) -> None:
        """Play or pause a single lamp's Own Scene, retrying once if its owning zone moved."""
        target_zone_id = self.lamp_scene_zone_id(zone_id, entity_id) or zone_id
        for attempt in range(2):
            async with self._manager.zone_lock(target_zone_id):
                if self._manager.is_closed:
                    return
                zone = self._manager.zones[target_zone_id]
                all_lamps = self._manager.zone_lamps(zone)
                lamp = self.resolve_zone_lamp(all_lamps, entity_id)
                own = self._lamp_scenes.get(lamp.ieee)
                if own is None or own.zone_id not in self._manager.zones:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_own_scene"
                    )
                if own.zone_id != target_zone_id:
                    if attempt == 0:
                        target_zone_id = own.zone_id
                        continue
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_own_scene"
                    )
                if not self.lamp_can_pause(lamp, own):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_own_scene"
                    )
                activation_context = context or Context()
                self._manager.tracker.begin_lamp_activation((lamp.ieee,), activation_context.id)
                try:
                    try:
                        outcome = await self._manager.dispatcher.async_start_palette(
                            zone,
                            all_lamps,
                            self._manager.zone_palette(zone, self._manager.palettes[own.key]),
                            speed=None,
                            brightness=None,
                            transition=None,
                            dynamic=playing,
                            context=activation_context,
                            only=[lamp],
                            groupcast=False,
                        )
                        self._filter_reached([lamp], outcome)
                    except TransportError as err:
                        self._manager.mark_lamps_unresponsive((lamp.ieee,))
                        raise send_failed(err) from err
                    if self._manager.closed or self._lamp_scenes.get(lamp.ieee) is not own:
                        return
                    own.paused = not playing
                    self._manager.tracker.record_lamp_activation(
                        zone.zone_id,
                        [lamp],
                        outcome,
                        transition=None,
                        context=activation_context,
                        clear_on_off=True,
                    )
                    self._manager.schedule_save()
                    self._manager.bump_subscribe_cache()
                    async_dispatcher_send(self._hass, SIGNAL_PLAYBACK_UPDATED)
                finally:
                    unmarked_lamps = self._manager.tracker.end_lamp_activation(
                        (lamp.ieee,), activation_context.id
                    )
                    for ieee in unmarked_lamps:
                        self._manager.tracker.check_lamp_off(ieee)
                return

    def _live_smart_slot_key(self, zone: ZoneConfig, smart_key: str) -> str | None:
        """Return the schedule's current slot scene key on `zone`, or None if unresolvable."""
        try:
            return self._manager.smart_runner.current_window(zone, smart_key).current_slot.scene_key
        except KeyError, ValueError:
            return None

    @callback
    def zone_lamp_entity_ids(self, zone: ZoneConfig) -> list[str]:
        """Return all lamp entity ids currently belonging to `zone`, or `[]` if unavailable."""
        try:
            lamps = self._manager.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return []
        return [lamp.entity_id for lamp in lamps]

    @callback
    def lamp_active_scene_keys(self, zone: ZoneConfig) -> dict[str, str]:
        """Return `{light_entity_id: scene_key}` for lamps in `zone` with an active lamp scene."""
        if not self._lamp_active_keys and not self._lamp_scenes:
            return {}
        try:
            lamps = self._manager.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return {}
        result: dict[str, str] = {}
        for lamp in lamps:
            if (active := self._lamp_active_keys.get(lamp.ieee)) is not None:
                if active[0] == zone.zone_id:
                    result[lamp.entity_id] = active[1]
            elif (
                own := self._lamp_scenes.get(lamp.ieee)
            ) is not None and own.zone_id == zone.zone_id:
                result[lamp.entity_id] = own.key
        return result

    async def async_start_lamp_scene(
        self, zone_id: str, entity_id: str, key: str, *, context: Context | None = None
    ) -> None:
        """
        Start a scene on one light of a zone as its Own Scene.

        Clears the scene of every room holding the light, as a hand change, and sends by unicast
        to that light only. The Own Scene lasts until the next room scene press.

        :param zone_id: `ZoneConfig.zone_id` of the zone the scene is offered by.
        :param entity_id: Light to start the scene on.
        :param key: Key of a scene the zone offers.
        :raises HomeAssistantError: The light is not in the zone, the scene has nothing for it,
            or the command could not be sent.
        :raises KeyError: `zone_id` is unknown or the zone does not offer `key`.
        """
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed:
                return
            zone = self._manager.zones[zone_id]
            all_lamps = self._manager.zone_lamps(zone)
            lamp = self.resolve_zone_lamp(all_lamps, entity_id)
            if not any(scene.key == key for scene in self._manager.zone_ordered_scenes(zone)):
                raise KeyError(key)
            key, kind, _ = self._validate_lamps_activation(zone, [lamp], key, None)
            activation_context = context or Context()
            await self._async_run_lamps_activation(
                zone,
                [lamp],
                activation_context,
                send=lambda: self._async_send_lamps_scene(
                    zone,
                    [lamp],
                    all_lamps,
                    key,
                    kind,
                    speed=None,
                    brightness=None,
                    brightness_scale=None,
                    transition=None,
                    dynamic=None,
                    color_preset=None,
                    context=activation_context,
                ),
                on_committed=lambda succeeded: self._commit_lamps_scene(
                    zone, succeeded, key, kind, offered=True, dynamic=None
                ),
                kind=kind,
            )

    async def async_activate_lamps(
        self,
        zone_id: str,
        entity_ids: Sequence[str],
        key: str,
        *,
        speed: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
        transition: float | None = None,
        dynamic: bool | None = None,
        color_preset: int | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Start a library or room scene on specific light(s) of a zone by unicast.

        Leaves every other light in the zone untouched, skips unavailable lamps when other
        targets remain, clears active scene records on rooms holding any targeted light, and
        records Own Scene state (plus 24hr lamp timers) when the scene is offered by the zone.

        :param zone_id: `ZoneConfig.zone_id` of the zone holding `entity_ids`.
        :param entity_ids: Light entity ids in the zone to activate.
        :param key: Key of a smart scene, standard scene, saved scene, effect, or palette.
        :raises HomeAssistantError: Any light is not in the zone, `color_preset` is invalid,
            the scene has nothing for the targeted lights, or sending failed.
        """
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed:
                return
            zone = self._manager.zones[zone_id]
            all_zone_lamps = self._manager.zone_lamps(zone, include_unavailable=True)
            resolved_targets = [
                self.resolve_zone_lamp(all_zone_lamps, eid) for eid in dict.fromkeys(entity_ids)
            ]
            if not resolved_targets:
                return
            available_ieees = {lamp.ieee for lamp in self._manager.zone_lamps(zone)}
            target_lamps = [lamp for lamp in resolved_targets if lamp.ieee in available_ieees]
            if not target_lamps:
                return
            key, kind, color_preset = self._validate_lamps_activation(
                zone, target_lamps, key, color_preset
            )
            offered = any(scene.key == key for scene in self._manager.zone_ordered_scenes(zone))
            activation_context = context or Context()
            await self._async_run_lamps_activation(
                zone,
                target_lamps,
                activation_context,
                send=lambda: self._async_send_lamps_scene(
                    zone,
                    target_lamps,
                    all_zone_lamps,
                    key,
                    kind,
                    speed=speed,
                    brightness=brightness,
                    brightness_scale=brightness_scale,
                    transition=transition,
                    dynamic=dynamic,
                    color_preset=color_preset,
                    context=activation_context,
                ),
                on_committed=lambda succeeded: self._commit_lamps_scene(
                    zone, succeeded, key, kind, offered=offered, dynamic=dynamic
                ),
                can_commit=lambda: (
                    zone.zone_id in self._manager.zones
                    and self._manager.resolve_scene_kind(zone, key) is not None
                ),
                kind=kind,
                transition=transition,
                brightness=brightness,
                brightness_scale=brightness_scale,
            )

    def _validate_lamps_activation(
        self,
        zone: ZoneConfig,
        target_lamps: Sequence[Lamp],
        key: str,
        color_preset: int | None,
    ) -> tuple[str, SceneKind, int | None]:
        """Validate target lamps, effect colour preset, and saved/smart availability."""
        kind = self._manager.resolve_scene_kind(zone, key)
        if kind is None:
            raise KeyError(key)
        if kind is SceneKind.EFFECT and color_preset is not None:
            effect = self._manager.effects[key]
            if effect.source is PaletteSource.CUSTOM or not 1 <= color_preset <= len(
                HUE_EFFECTS[effect.base].chips
            ):
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="invalid_color_preset"
                )
            target_key = effect.base if color_preset == 1 else f"{effect.base}:{color_preset}"
            if target_key in zone.effects:
                key = target_key
                color_preset = None
        if (
            kind is SceneKind.SAVED
            and not any(
                scene.key == key and any(lamp.ieee in scene.lamps for lamp in target_lamps)
                for scene in zone.captured_scenes
            )
        ) or (kind is SceneKind.SMART and self._live_smart_slot_key(zone, key) is None):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="nothing_for_light",
                translation_placeholders={"scene": self._manager.scene_label(zone, key) or key},
            )
        return key, kind, color_preset

    async def _async_run_lamps_activation(
        self,
        zone: ZoneConfig,
        target_lamps: Sequence[Lamp],
        context: Context,
        *,
        send: Callable[[], Awaitable[tuple[ActivationOutcome, list[Lamp]] | None]],
        on_committed: Callable[[list[Lamp]], None],
        can_commit: Callable[[], bool] | None = None,
        kind: SceneKind | None = None,
        transition: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
    ) -> None:
        """Run a multi-lamp unicast activation with effect teardown, clearing, and tracking."""
        zone_id = zone.zone_id
        target_ieees = {lamp.ieee for lamp in target_lamps}
        overlapping = [
            other.zone_id
            for other in self._manager.zones.values()
            if other is not zone and bool(target_ieees & self._manager.zone_ieees(other))
        ]
        self._manager.starting_zones.add(zone_id)
        self._manager.tracker.begin_activation(zone_id, context.id, nested=overlapping)
        self._manager.tracker.begin_lamp_activation(target_ieees, context.id)
        try:
            stopped_prior = False
            for lamp in target_lamps:
                if await self._async_stop_prior_lamp_effect(zone_id, lamp):
                    stopped_prior = True
            try:
                result = await send()
            except TransportError as err:
                self._manager.mark_lamps_unresponsive(target_ieees)
                self._finish_aborted_lamp_stop(stopped_prior)
                raise send_failed(err) from err
            except HomeAssistantError:
                self._finish_aborted_lamp_stop(stopped_prior)
                raise
            if self._manager.closed:
                self._finish_aborted_lamp_stop(stopped_prior)
                return
            succeeded = result[1] if result is not None else list(target_lamps)
            self._manager.clear_lamps_unresponsive((lamp.ieee for lamp in succeeded), notify=False)
            if can_commit is not None and not can_commit():
                self._finish_aborted_lamp_stop(stopped_prior)
                return
            for cleared_id in self._cleared_overlapping_zones(zone_id, overlapping, succeeded):
                self._manager.async_clear_zone(cleared_id, context)
            on_committed(succeeded)
            if result is not None and kind is not None and succeeded:
                self._track_lamps_activation(
                    zone_id,
                    succeeded,
                    result[0],
                    kind=kind,
                    context=context,
                    transition=transition,
                    brightness=brightness,
                    brightness_scale=brightness_scale,
                )
            self._manager.schedule_save()
            self._manager.notify_playback_updated()
        finally:
            self._end_lamps_activation(zone_id, target_ieees, context.id)

    @callback
    def _end_lamps_activation(self, zone_id: str, target_ieees: set[str], context_id: str) -> None:
        """Clear in-flight activation tracking and check for zones/lamps switched off meanwhile."""
        self._manager.starting_zones.discard(zone_id)
        unmarked = self._manager.tracker.end_activation(zone_id, context_id)
        for zid in unmarked:
            self._manager.tracker.check_zone_off(zid)
        unmarked_lamps = self._manager.tracker.end_lamp_activation(target_ieees, context_id)
        for ieee in unmarked_lamps:
            self._manager.tracker.check_lamp_off(ieee)

    def _cleared_overlapping_zones(
        self, zone_id: str, overlapping: Sequence[str], succeeded: Sequence[Lamp]
    ) -> list[str]:
        """Return `zone_id` plus any overlapping zones touched by `succeeded` lamps."""
        succeeded_ieees = {lamp.ieee for lamp in succeeded}
        return [
            zone_id,
            *(
                other_id
                for other_id in overlapping
                if (other := self._manager.zones.get(other_id)) is not None
                and succeeded_ieees & self._manager.zone_ieees(other)
            ),
        ]

    @callback
    def _track_lamps_activation(
        self,
        zone_id: str,
        succeeded: Sequence[Lamp],
        outcome: ActivationOutcome,
        *,
        kind: SceneKind,
        context: Context,
        transition: float | None,
        brightness: int | None,
        brightness_scale: float | None,
    ) -> None:
        """Record per-lamp state tracking and start per-lamp fade polling when long enough."""
        self._manager.tracker.record_lamp_activation(
            zone_id,
            succeeded,
            outcome,
            transition=transition,
            context=context,
            allow_animating_color_temp=kind is SceneKind.EFFECT,
            clear_on_off=kind is not SceneKind.SMART,
        )
        self._manager.fade_poller.stop_lamps(lamp.ieee for lamp in succeeded)
        if transition is None or transition < FADE_POLL_MIN_TRANSITION:
            return
        poll_targets = fade_poll_targets(
            succeeded,
            outcome,
            brightness,
            None if kind is SceneKind.EFFECT else brightness_scale,
        )
        for lamp, level in poll_targets:
            self._manager.fade_poller.start_fade(
                zone_id,
                [(lamp, level)],
                transition,
                context_id=context.id,
                session_key=f"lamp:{lamp.ieee}",
            )

    @callback
    def _commit_lamps_scene(
        self,
        zone: ZoneConfig,
        target_lamps: Sequence[Lamp],
        key: str,
        kind: SceneKind,
        *,
        offered: bool,
        dynamic: bool | None,
    ) -> None:
        """Update Own Scene tracking and 24hr lamp timers after a targeted unicast activation."""
        paused = (
            kind is SceneKind.PALETTE
            and len(self._manager.zone_palette(zone, self._manager.palettes[key]).colors)
            >= MIN_ANIMATED_COLORS
            and dynamic is False
        )
        affected_zones: set[str] = {zone.zone_id}
        for lamp in target_lamps:
            if (prev_own := self._lamp_scenes.get(lamp.ieee)) is not None:
                affected_zones.add(prev_own.zone_id)
            if (prev_active := self._lamp_active_keys.get(lamp.ieee)) is not None:
                affected_zones.add(prev_active[0])
            self._manager.smart_runner.stop_lamp(lamp.ieee)
            self._lamp_active_keys[lamp.ieee] = (zone.zone_id, key)
            if offered:
                self._lamp_scenes[lamp.ieee] = LampScene(zone.zone_id, key, paused=paused)
                if kind is SceneKind.SMART:
                    self._manager.smart_runner.start_lamp(zone, key, lamp.ieee)
            else:
                self._lamp_scenes.pop(lamp.ieee, None)
        self.emit_zone_lamps_updated(affected_zones)

    def _scaled_slot_lamp_brightness(
        self,
        zone: ZoneConfig,
        slot_key: str,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        brightness_scale: float,
    ) -> int | None:
        """Compute scaled brightness `1..MAX_LEVEL` for one lamp on a smart scene slot."""
        if self._manager.resolve_scene_kind(zone, slot_key) is SceneKind.PALETTE:
            palette = self._manager.zone_palette(zone, self._manager.palettes[slot_key])
            target = assign_targets(all_lamps, zone.clusters, palette)[lamp.ieee]
            return static_target_brightness(lamp, target, None, brightness_scale)
        recall = self._manager.dispatcher.static_contents(zone, [lamp], slot_key)
        if recall is not None and recall[1]:
            _, content = recall[1][0]
            if lamp.kind is not LampKind.ON_OFF and content.on:
                return scale_level(content.level, brightness_scale)
        return None

    @staticmethod
    def _filter_reached(targets: Sequence[Lamp], outcome: ActivationOutcome) -> list[Lamp]:
        """Return lamps from `targets` that were reached; raise if none of them were."""
        succeeded = [lamp for lamp in targets if lamp.entity_id not in outcome.unreached]
        if targets and not succeeded:
            raise TransportError(f"could not set {', '.join(lamp.entity_id for lamp in targets)}")
        return succeeded

    async def _async_send_lamps_smart(
        self,
        zone: ZoneConfig,
        target_lamps: list[Lamp],
        all_lamps: list[Lamp],
        key: str,
        slot_key: str,
        *,
        brightness: int | None,
        brightness_scale: float | None,
        transition: float | None,
        context: Context,
    ) -> tuple[ActivationOutcome, list[Lamp]]:
        """Dispatch a 24hr scene slot concurrently across `target_lamps`."""
        fade_s = CATCHUP_TRANSITION_SECONDS if transition is None else transition
        results = await asyncio.gather(
            *(
                self._manager.async_catchup_lamp_locked(
                    zone,
                    slot_key,
                    lamp,
                    all_lamps,
                    brightness=(
                        self._scaled_slot_lamp_brightness(
                            zone, slot_key, lamp, all_lamps, brightness_scale=brightness_scale
                        )
                        if brightness is None and brightness_scale is not None
                        else brightness
                    ),
                    transition=fade_s,
                    context=context,
                )
                for lamp in target_lamps
            ),
            return_exceptions=True,
        )
        succeeded: list[Lamp] = []
        failed_entities: set[str] = set()
        failed_ieees: set[str] = set()
        first_error: Exception | None = None
        for lamp, result in zip(target_lamps, results, strict=True):
            if isinstance(result, BaseException):
                if not isinstance(result, Exception):
                    raise result
                _LOGGER.warning("Could not set %s for smart scene: %s", lamp.entity_id, result)
                failed_entities.add(lamp.entity_id)
                failed_ieees.add(lamp.ieee)
                if first_error is None:
                    first_error = result
            else:
                succeeded.append(lamp)
        self._manager.record_dispatch_health(failed_ieees, (lamp.ieee for lamp in succeeded))
        if not succeeded and first_error is not None:
            raise first_error
        base = self._manager.expected_scene_outcome(
            zone, all_lamps, key, SceneKind.SMART, smart_slot_scene=slot_key
        )
        return (
            ActivationOutcome(
                targets={k: v for k, v in base.targets.items() if k not in failed_ieees},
                static_contents={
                    k: v for k, v in base.static_contents.items() if k not in failed_ieees
                },
                animating=base.animating - failed_entities,
                failed=frozenset(failed_entities),
                unreached=frozenset(failed_entities),
            ),
            succeeded,
        )

    async def _async_send_lamps_scene(
        self,
        zone: ZoneConfig,
        target_lamps: list[Lamp],
        all_lamps: list[Lamp],
        key: str,
        kind: SceneKind,
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None,
        transition: float | None,
        dynamic: bool | None,
        color_preset: int | None,
        context: Context,
    ) -> tuple[ActivationOutcome, list[Lamp]]:
        """Send a scene by unicast only to `target_lamps`, returning `(outcome, succeeded)`."""
        if kind in (SceneKind.STANDARD, SceneKind.SAVED):
            recall = self._manager.dispatcher.static_contents(zone, target_lamps, key)
            included = [lamp for lamp, _ in recall[1]] if recall is not None else []
            outcome = await self._manager.dispatcher.async_recall_static(
                zone,
                all_lamps,
                key,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                context=context,
                only=target_lamps,
                groupcast=False,
            )
            return outcome, self._filter_reached(included, outcome)
        if kind is SceneKind.EFFECT:
            outcome = await self._manager.dispatcher.async_start_effect(
                zone,
                all_lamps,
                self._manager.zone_effect(zone, self._manager.effects[key]),
                speed=speed,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                color_preset=color_preset,
                context=context,
                only=target_lamps,
                groupcast=False,
            )
            return outcome, self._filter_reached(target_lamps, outcome)
        if kind is SceneKind.PALETTE:
            palette = self._manager.zone_palette(zone, self._manager.palettes[key])
            play_dynamic = (
                len(palette.colors) >= MIN_ANIMATED_COLORS if dynamic is None else dynamic
            )
            outcome = await self._manager.dispatcher.async_start_palette(
                zone,
                all_lamps,
                palette,
                speed=speed,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                dynamic=play_dynamic,
                context=context,
                only=target_lamps,
                groupcast=False,
            )
            return outcome, self._filter_reached(target_lamps, outcome)
        if (
            kind is SceneKind.SMART
            and (slot_key := self._live_smart_slot_key(zone, key)) is not None
        ):
            return await self._async_send_lamps_smart(
                zone,
                target_lamps,
                all_lamps,
                key,
                slot_key,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                context=context,
            )
        return ActivationOutcome(), []

    async def async_set_lamp_effect(
        self,
        zone_id: str,
        entity_id: str,
        base: str | None,
        *,
        xy: tuple[float, float] | None = None,
        mireds: int | None = None,
        brightness: float | None = None,
        speed: float | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Start or stop a native Hue effect on one lamp by unicast.

        When `base` is None, stops any running effect on the lamp and clears any active effect
        Own Scene or active effect room record holding it. When `base` is given, validates lamp
        support, sends the effect by unicast only, and clears overlapping room records and any
        prior Own Scene on the lamp.

        :param zone_id: `ZoneConfig.zone_id` of the room holding `entity_id`.
        :param entity_id: Light entity id to target.
        :param base: Hue effect base key (e.g. `"candle"`), or None to stop the running effect.
        :param xy: Optional CIE xy colour override.
        :param mireds: Optional colour temperature override in mired.
        :param brightness: Optional brightness percentage `1..100`.
        :param speed: Optional effect speed `0..1`.
        :param context: Home Assistant context for the call.
        :raises KeyError: `zone_id` or `base` is unknown.
        :raises HomeAssistantError: The light is not in the zone, does not support `base`, or
            sending failed.
        """
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed:
                return
            zone = self._manager.zones[zone_id]
            all_lamps = self._manager.zone_lamps(zone)
            lamp = self.resolve_zone_lamp(all_lamps, entity_id)
            activation_context = context or Context()
            if base is None:
                overlapping = [
                    other.zone_id
                    for other in self._manager.zones.values()
                    if other is not zone and lamp.ieee in self._manager.zone_ieees(other)
                ]
                await self._async_stop_lamp_effect_locked(
                    zone_id, lamp, overlapping, activation_context
                )
                return
            await self._async_start_lamp_effect_locked(
                zone,
                lamp,
                base,
                xy=xy,
                mireds=mireds,
                brightness=brightness,
                speed=speed,
                context=activation_context,
            )

    async def _async_stop_lamp_effect_locked(
        self,
        zone_id: str,
        lamp: Lamp,
        overlapping: Sequence[str],
        context: Context,
    ) -> None:
        """Stop a single lamp's native Hue effect under `zone_id`'s lock."""
        self._manager.starting_zones.add(zone_id)
        try:
            self._manager.fade_poller.stop_lamps((lamp.ieee,))
            if lamp.hue_effects:
                await self._manager.engine.async_stop_effect(zone_id, [lamp])
            if self._manager.closed:
                return
            popped_lamp = (
                self._manager.dispatcher.active_effect_lamps.pop(lamp.ieee, None) is not None
            )
            popped_base = (
                self._manager.dispatcher.active_effect_bases.pop(lamp.ieee, None) is not None
            )
            changed = popped_lamp or popped_base
            affected_lamp_zones: set[str] = set()
            if (
                own := self._lamp_scenes.get(lamp.ieee)
            ) is not None and self._manager.resolve_scene_kind(
                self._manager.zones.get(own.zone_id), own.key
            ) is SceneKind.EFFECT:
                self._lamp_scenes.pop(lamp.ieee, None)
                self._lamp_active_keys.pop(lamp.ieee, None)
                self._manager.tracker.clear_lamp(lamp.ieee)
                affected_lamp_zones.add(own.zone_id)
                changed = True
            elif (
                active := self._lamp_active_keys.get(lamp.ieee)
            ) is not None and self._manager.resolve_scene_kind(
                self._manager.zones.get(active[0]), active[1]
            ) is SceneKind.EFFECT:
                self._lamp_active_keys.pop(lamp.ieee, None)
                self._manager.tracker.clear_lamp(lamp.ieee)
                affected_lamp_zones.add(active[0])
                changed = True
            if lamp.hue_effects or changed:
                for cleared_id in (zone_id, *overlapping):
                    if self._manager.zone_record(cleared_id).active_kind is SceneKind.EFFECT:
                        self._manager.async_clear_zone(cleared_id, context)
                        changed = True
            if changed:
                self._manager.schedule_save()
                self._manager.notify_playback_updated()
                self.emit_zone_lamps_updated(affected_lamp_zones)
        finally:
            self._manager.starting_zones.discard(zone_id)

    async def _async_stop_prior_lamp_effect(self, zone_id: str, lamp: Lamp) -> bool:
        """Stop fade polling and any tracked Hue effect on `lamp`; return True if stopped."""
        self._manager.fade_poller.stop_lamps((lamp.ieee,))
        if lamp.ieee not in self._manager.dispatcher.active_effect_lamps:
            return False
        await self._manager.engine.async_stop_effect(zone_id, [lamp])
        self._manager.dispatcher.active_effect_lamps.pop(lamp.ieee, None)
        self._manager.dispatcher.active_effect_bases.pop(lamp.ieee, None)
        return True

    @callback
    def _finish_aborted_lamp_stop(self, stopped_prior: bool) -> None:
        """Persist and notify subscribers if a prior effect stopped before a failed/closed send."""
        if not stopped_prior:
            return
        self._manager.schedule_save()
        if not self._manager.closed:
            self._manager.notify_playback_updated()

    async def _async_start_lamp_effect_locked(
        self,
        zone: ZoneConfig,
        lamp: Lamp,
        base: str,
        *,
        xy: tuple[float, float] | None,
        mireds: int | None,
        brightness: float | None,
        speed: float | None,
        context: Context,
    ) -> None:
        """Start a native Hue effect on one lamp by unicast under `zone.zone_id`'s lock."""
        if base not in HUE_EFFECTS:
            raise KeyError(base)
        if not runs_native_effect(lamp, base):
            raise HomeAssistantError(f"{lamp.entity_id} does not support {base}")
        effect = build_lamp_effect(base, xy=xy, mireds=mireds, brightness=brightness, speed=speed)

        async def _send() -> None:
            await self._manager.dispatcher.async_start_effect(
                zone,
                [lamp],
                effect,
                speed=effect.speed,
                brightness=level_from_percent(effect.brightness),
                transition=None,
                color_preset=None,
                context=context,
                groupcast=False,
            )

        def _commit(_succeeded: list[Lamp]) -> None:
            affected_zones: set[str] = set()
            self._manager.smart_runner.stop_lamp(lamp.ieee)
            self._manager.tracker.clear_lamp(lamp.ieee)
            if (own := self._lamp_scenes.pop(lamp.ieee, None)) is not None:
                affected_zones.add(own.zone_id)
            if (active := self._lamp_active_keys.pop(lamp.ieee, None)) is not None:
                affected_zones.add(active[0])
            self.emit_zone_lamps_updated(affected_zones)

        await self._async_run_lamps_activation(
            zone, [lamp], context, send=_send, on_committed=_commit
        )

    @callback
    def emit_zone_lamps_updated(self, zone_ids: Iterable[str]) -> None:
        """Emit `SIGNAL_ZONE_LAMPS_UPDATED` once per known zone while the manager is open."""
        if self._manager.is_closed:
            return
        for zone_id in dict.fromkeys(zone_ids):
            if zone_id in self._manager.zones:
                async_dispatcher_send(self._hass, SIGNAL_ZONE_LAMPS_UPDATED.format(zone_id))

    @callback
    def handle_lamp_cleared(self, ieee: str, context: Context | None = None) -> None:
        """Stop fade polling and clear active scene records when a tracked lamp is invalidated."""
        self._manager.fade_poller.stop_lamps((ieee,))
        self.clear((ieee,))

    @callback
    def drop_stale(self) -> None:
        """Forget Own Scenes no longer offered and stale active lamp keys."""
        stale: set[str] = {
            ieee
            for ieee, own in self._lamp_scenes.items()
            if (zone := self._manager.zones.get(own.zone_id)) is None
            or all(scene.key != own.key for scene in self._manager.zone_ordered_scenes(zone))
        }
        stale.update(
            ieee
            for ieee, (zone_id, key) in self._lamp_active_keys.items()
            if (zone := self._manager.zones.get(zone_id)) is None
            or self._manager.resolve_scene_kind(zone, key) is None
        )
        self.clear(stale)

    @callback
    def restart_timers(self) -> None:
        """Arm the slot timers of the stored 24hr Own Scenes, without catching the lamps up."""
        for ieee, own in self._lamp_scenes.items():
            zone = self._manager.zones[own.zone_id]
            if self._manager.resolve_scene_kind(zone, own.key) is SceneKind.SMART:
                self._manager.smart_runner.start_lamp(zone, own.key, ieee)

    @callback
    def clear(self, ieees: Iterable[str]) -> None:
        """Forget the Own Scenes of the lamps and tell the subscribers."""
        changed = False
        affected_zones: set[str] = set()
        for ieee in ieees:
            self._manager.tracker.clear_lamp(ieee)
            if (own := self._lamp_scenes.pop(ieee, None)) is not None:
                changed = True
                affected_zones.add(own.zone_id)
            if (active := self._lamp_active_keys.pop(ieee, None)) is not None:
                changed = True
                affected_zones.add(active[0])
            self._manager.smart_runner.stop_lamp(ieee)
        if changed:
            self._manager.schedule_save()
            self._manager.bump_subscribe_cache()
            async_dispatcher_send(self._hass, SIGNAL_PLAYBACK_UPDATED)
            self.emit_zone_lamps_updated(affected_zones)

    @staticmethod
    def resolve_zone_lamp(lamps: Sequence[Lamp], entity_id: str) -> Lamp:
        """Return the lamp with `entity_id`; raise `HomeAssistantError` when it is not there."""
        if (lamp := next((item for item in lamps if item.entity_id == entity_id), None)) is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="light_not_found",
                translation_placeholders={"light": entity_id},
            )
        return lamp

    async def async_apply_smart_slot_locked(
        self,
        zone: ZoneConfig,
        smart_key: str,
        slot_key: str,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        transition: float = CATCHUP_TRANSITION_SECONDS,
    ) -> None:
        """Apply a 24hr Own Scene slot transition and refresh per-lamp tracking."""
        activation_context = Context()
        self._manager.tracker.begin_lamp_activation((lamp.ieee,), activation_context.id)
        try:
            await self._manager.async_catchup_lamp_locked(
                zone,
                slot_key,
                lamp,
                all_lamps,
                transition=transition,
                context=activation_context,
            )
            if self._manager.closed:
                return
            current_own = self._lamp_scenes.get(lamp.ieee)
            if (
                current_own is None
                or current_own.zone_id != zone.zone_id
                or current_own.key != smart_key
                or zone.zone_id not in self._manager.zones
                or self._manager.resolve_scene_kind(zone, smart_key) is not SceneKind.SMART
                or self._manager.resolve_scene_kind(zone, slot_key) is None
            ):
                return
            outcome = self._manager.expected_scene_outcome(
                zone, all_lamps, smart_key, SceneKind.SMART, smart_slot_scene=slot_key
            )
            self._manager.tracker.record_lamp_activation(
                zone.zone_id,
                [lamp],
                outcome,
                transition=transition,
                context=activation_context,
                clear_on_off=False,
            )
        finally:
            self._manager.tracker.end_lamp_activation((lamp.ieee,), activation_context.id)

    def restore_tracking(self, ieee: str, own: LampScene) -> None:
        """Restore per-lamp tracking for a persisted Own Scene, clearing off non-smart lamps."""
        zone = self._manager.zones.get(own.zone_id)
        if zone is None:
            return
        kind = self._manager.resolve_scene_kind(zone, own.key)
        if kind is None:
            return
        try:
            lamps = self._manager.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError as err:
            _LOGGER.debug("Not watching lamp %s in zone %s: %s", ieee, zone.zone_id, err)
            return
        lamp = next((item for item in lamps if item.ieee == ieee), None)
        if lamp is None:
            return
        slot_key = self._live_smart_slot_key(zone, own.key) if kind is SceneKind.SMART else None
        if kind is SceneKind.SMART and slot_key is None:
            return
        outcome = self._manager.expected_scene_outcome(
            zone,
            lamps,
            own.key,
            kind,
            dynamic=(not own.paused) if kind is SceneKind.PALETTE else None,
            smart_slot_scene=slot_key,
        )
        expected = expected_lamps([lamp], outcome)
        if kind is not SceneKind.SMART and lamp.entity_id in expected.on_entities:
            state = self._hass.states.get(lamp.entity_id)
            if state is not None and state.state == STATE_OFF:
                self.clear((ieee,))
                return
        self._manager.tracker.restore_lamp(
            zone.zone_id,
            lamp,
            expected,
            allow_animating_color_temp=kind is SceneKind.EFFECT,
            clear_on_off=kind is not SceneKind.SMART,
        )
