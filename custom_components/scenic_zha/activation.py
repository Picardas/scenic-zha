"""Scene activation orchestration, per-zone locking, nested mirroring, and tracking sync."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
import contextlib
from dataclasses import dataclass, replace
import logging
from typing import TYPE_CHECKING

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_ON
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .builtin import SMART_SCENES, STANDARD_SCENES
from .const import (
    DOMAIN,
    SIGNAL_PLAYBACK_UPDATED,
    SIGNAL_SMART_SCENE_SLOT,
    SIGNAL_ZONE_ACTIVATED,
    SIGNAL_ZONE_CLEARED,
)
from .dispatcher import (
    MIN_ANIMATED_COLORS,
    fade_poll_targets,
    kept_uniform_level,
    runs_native_effect,
)
from .engine import ActivationOutcome, TransportError, assign_targets
from .health import LampHealthTracker
from .models import Lamp, LampKind, SceneKind, ZoneConfig, ZoneStateRecord
from .protocol import MAX_LEVEL, StaticSceneContent, level_from_percent
from .smart_scenes import (
    ALLOWED_SMART_SLOT_KINDS,
    CATCHUP_SUPPRESS_SECONDS,
    CATCHUP_TRANSITION_SECONDS,
)
from .tracker import FADE_POLL_MIN_TRANSITION, expected_lamps, zone_is_definitely_off
from .zigbee import send_failed

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Activation:
    """
    Resolved parameters and context of one scene start on a zone.

    :param zone: Target zone.
    :param lamps: Available lamps of the zone at the time of the start.
    :param key: Key of the scene being started on the lamps.
    :param kind: Kind of `key`.
    :param owner_key: Key the zone should record for the start (equals `key` unless owned by
        another scene such as a smart scene).
    :param owner_kind: Kind of `owner_key`.
    :param emit_activated: Whether to send `SIGNAL_ZONE_ACTIVATED`.
    :param dynamic: Whether a palette animates, passed as input to lifecycle hooks; None for
        non-palette activations.
    :param color_preset: Optional 1-based colour chip index for a Hue effect.
    """

    zone: ZoneConfig
    lamps: list[Lamp]
    key: str
    kind: SceneKind
    speed: float | None
    brightness: int | None
    transition: float | None
    context: Context
    owner_key: str
    owner_kind: SceneKind | None
    emit_activated: bool
    brightness_scale: float | None = None
    dynamic: bool | None = None
    color_preset: int | None = None


class ActivationCoordinator:
    """Coordinates per-zone locks, scene dispatch, umbrella mirroring, and tracker sync."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: ScenicZhaManager,
        *,
        active_effect_lamps: dict[str, str],
        active_effect_bases: dict[str, str],
        health: LampHealthTracker,
    ) -> None:
        """
        Initialize the activation coordinator attached to `manager`.

        :param active_effect_lamps: Shared map of lamp IEEE -> zone id running a `0xFC03` effect.
        :param active_effect_bases: Shared map of lamp IEEE -> active Hue effect base name.
        :param health: Runtime unresponsive lamp tracker.
        """
        self._hass = hass
        self._manager = manager
        self._active_effect_lamps = active_effect_lamps
        self._active_effect_bases = active_effect_bases
        self._health = health
        self._locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        # zones with a start in flight, which a shutdown waits for
        self._starting: set[str] = set()
        # zones whose running effect lamps were stopped by an activation in progress
        self._stopped_effect_zones: dict[str, set[str]] = {}

    @property
    def locks(self) -> defaultdict[str, asyncio.Lock]:
        """Return the per-zone activation lock mapping."""
        return self._locks

    @property
    def starting_zones(self) -> set[str]:
        """Return zone ids with an activation currently in flight."""
        return self._starting

    @callback
    def zone_lock(self, zone_id: str) -> asyncio.Lock:
        """Return the per-zone activation lock."""
        return self._locks[zone_id]

    async def async_activate(
        self,
        zone_id: str,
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
        """Start a scene on a zone under its per-zone lock."""
        async with self._locks[zone_id]:
            if self._manager.is_closed:
                return
            await self.async_activate_locked(
                zone_id,
                key,
                speed=speed,
                brightness=brightness,
                brightness_scale=brightness_scale,
                transition=transition,
                dynamic=dynamic,
                color_preset=color_preset,
                context=context,
            )

    async def async_set_playing(
        self,
        zone_id: str,
        playing: bool,
        *,
        entity_id: str | None = None,
        context: Context | None = None,
    ) -> None:
        """Play or pause the palette a zone runs, or a single lamp's Own Scene."""
        if entity_id is not None:
            await self._manager.lamp_controller.async_set_lamp_playing(
                zone_id, entity_id, playing, context=context
            )
            return
        async with self._locks[zone_id]:
            if self._manager.is_closed:
                return
            zone = self._manager.zones[zone_id]
            record = self._manager.storage.record(zone_id)
            palette = (
                self._manager.catalog.zone_palette(zone, self._manager.palettes[record.active_key])
                if record.active_key is not None and record.active_key in self._manager.palettes
                else None
            )
            if (
                record.active_key is None
                or record.active_kind is not SceneKind.PALETTE
                or palette is None
                or record.dynamic is None
                or record.dynamic == playing
                or (
                    len(palette.colors) < MIN_ANIMATED_COLORS
                    and not (record.dynamic is True and not playing)
                )
            ):
                return
            all_lamps = self._manager.catalog.scene_included_lamps(
                zone, self._manager.zone_lamps(zone), record.active_key
            )
            all_dynamic = [lamp for lamp in all_lamps if lamp.kind is LampKind.DYNAMIC]
            on_dynamic = [
                (lamp, state)
                for lamp in all_dynamic
                if (state := self._hass.states.get(lamp.entity_id)) is not None
                and state.state == STATE_ON
            ]
            if on_dynamic:
                targets = assign_targets(all_lamps, zone.clusters, palette)
                brightness = kept_uniform_level(
                    [state for _, state in on_dynamic],
                    record,
                    [level_from_percent(targets[lamp.ieee].brightness) for lamp, _ in on_dynamic],
                )
                await self.async_activate_locked(
                    zone_id,
                    record.active_key,
                    speed=record.speed,
                    brightness=brightness,
                    dynamic=playing,
                    context=context,
                    emit_activated=False,
                    lamps=all_lamps,
                    only=[lamp for lamp, _ in on_dynamic],
                    groupcast=len(on_dynamic) == len(all_dynamic),
                    turn_off_excluded=False,
                )
            else:
                # the rooms inside the zone that show the palette pause or play with it
                nested = self._nested_zones(
                    zone_id,
                    self.tracked_lamps(zone, all_lamps),
                    palette.palette_id,
                    palette.palette_id,
                    partial=True,
                )
                for shown in (zone, *(nested_zone for nested_zone, _ in nested)):
                    self._manager.storage.ensure_record(shown.zone_id).dynamic = playing
            self._manager.schedule_save()
            self._manager.bump_subscribe_cache()
            async_dispatcher_send(self._hass, SIGNAL_PLAYBACK_UPDATED)

    @callback
    def async_clear_zone(self, zone_id: str, context: Context | None = None) -> None:
        """Forget the scene a zone shows, keeping its key as the previous one."""
        self._manager.tracker.clear_zone(zone_id)
        self._manager.fade_poller.stop_zone(zone_id)
        stopped_smart = self._manager.smart_runner.stop_zone(zone_id)
        record = self._manager.storage.zone_records.get(zone_id)
        if record is None or record.active_key is None:
            if stopped_smart:
                self._manager.bump_subscribe_cache()
                async_dispatcher_send(self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)
            return
        was_smart = record.active_kind is SceneKind.SMART
        record.previous_key = record.active_key
        record.active_key = None
        record.active_kind = None
        record.dynamic = None
        record.smart_slot_scene = None
        record.speed = None
        record.brightness = None
        record.updated_at = dt_util.utcnow().isoformat()
        self._manager.schedule_save()
        async_dispatcher_send(self._hass, SIGNAL_ZONE_CLEARED.format(zone_id), context)
        if was_smart or stopped_smart:
            self._manager.bump_subscribe_cache()
            async_dispatcher_send(self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)
        if was_smart and not self._manager.is_closed:
            self.sync_smart_timers()

    @callback
    def sync_smart_timers(self) -> None:
        """Run each zone's 24hr scene timer on the outermost zone that shows the scene."""
        zone_records = self._manager.storage.zone_records
        showing: list[tuple[str, str, frozenset[str]]] = []
        for zone_id, zone in self._manager.zones.items():
            record = zone_records.get(zone_id)
            if record is not None and record.active_kind is SceneKind.SMART and record.active_key:
                lamps = frozenset(lamp.entity_id for lamp in self.tracked_lamps(zone, []))
                showing.append((zone_id, record.active_key, lamps))
        for index, (zone_id, key, lamps) in enumerate(showing):
            if lamps and any(
                other_key == key
                and lamps <= other_lamps
                and (lamps != other_lamps or other_index < index)
                and self.zone_scene_matches(
                    self._manager.zones[zone_id], self._manager.zones[other_zone_id], key
                )
                for other_index, (other_zone_id, other_key, other_lamps) in enumerate(showing)
                if other_index != index
            ):
                self._manager.smart_runner.stop_zone(zone_id)
            elif not self._manager.smart_runner.is_scheduled(zone_id):
                self._manager.smart_runner.restore_zone(
                    self._manager.zones[zone_id], zone_records[zone_id]
                )

    @callback
    def mirrored_smart_zones(self, zone_id: str, smart_key: str, entity_id: str) -> list[str]:
        """Return child zone ids mirroring `smart_key` from `zone_id` that hold `entity_id`."""
        if (zone := self._manager.zones.get(zone_id)) is None:
            return []
        parent_entities = {lamp.entity_id for lamp in self.tracked_lamps(zone, [])}
        if entity_id not in parent_entities:
            return []
        zone_records = self._manager.storage.zone_records
        found: list[str] = []
        for other_id, other in self._manager.zones.items():
            if other_id == zone_id:
                continue
            record = zone_records.get(other_id)
            if (
                record is None
                or record.active_kind is not SceneKind.SMART
                or record.active_key != smart_key
                or not self.zone_scene_matches(zone, other, smart_key)
            ):
                continue
            other_entities = {lamp.entity_id for lamp in self.tracked_lamps(other, [])}
            if entity_id in other_entities and other_entities <= parent_entities:
                found.append(other_id)
        return found

    async def async_catchup_lamp_locked(
        self,
        zone: ZoneConfig,
        key: str,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        brightness: int | None = None,
        transition: float = CATCHUP_TRANSITION_SECONDS,
        context: Context | None = None,
    ) -> None:
        """Catch up a single re-powered lamp to an active smart scene slot."""
        kind = self._manager.catalog.resolve_scene_kind(zone, key)
        if kind not in ALLOWED_SMART_SLOT_KINDS:
            return
        own_flight = context is None
        activation_context = Context() if context is None else context
        mirrored: list[str] = []
        if own_flight:
            record = self._manager.storage.record(zone.zone_id)
            if record.active_kind is SceneKind.SMART and record.active_key is not None:
                mirrored = self.mirrored_smart_zones(
                    zone.zone_id, record.active_key, lamp.entity_id
                )
            self._manager.tracker.begin_activation(
                zone.zone_id, activation_context.id, nested=mirrored
            )
        try:
            await self._manager.dispatcher.async_send_catchup(
                zone,
                key,
                kind,
                lamp,
                all_lamps,
                brightness=brightness,
                transition=transition,
                context=activation_context,
            )
        finally:
            if own_flight:
                for zid in (zone.zone_id, *mirrored):
                    self._manager.tracker.suppress_lamp(
                        zid, lamp.entity_id, CATCHUP_SUPPRESS_SECONDS
                    )
                unmarked = self._manager.tracker.end_activation(zone.zone_id, activation_context.id)
                for zid in unmarked:
                    self._manager.tracker.check_zone_off(zid)

    async def async_activate_locked(
        self,
        zone_id: str,
        key: str,
        *,
        speed: float | None = None,
        brightness: int | None = None,
        brightness_scale: float | None = None,
        transition: float | None = None,
        dynamic: bool | None = None,
        color_preset: int | None = None,
        context: Context | None = None,
        owner_key: str | None = None,
        owner_kind: SceneKind | None = None,
        emit_activated: bool = True,
        lamps: list[Lamp] | None = None,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
        turn_off_excluded: bool = True,
    ) -> ActivationOutcome:
        """Start a scene on a zone; the caller must hold `self._locks[zone_id]`."""
        if self._manager.is_closed:
            return ActivationOutcome()
        if (owner_key is None) != (owner_kind is None):
            msg = "owner_key and owner_kind must both be passed or both None"
            raise ValueError(msg)
        zone = self._manager.zones[zone_id]
        kind = self._manager.catalog.resolve_scene_kind(zone, key)
        if kind is None:
            raise KeyError(key)
        self._manager.previews.discard_zone(zone_id)
        effective_scale = (
            brightness_scale
            if brightness is None and brightness_scale is not None and brightness_scale < 1.0
            else None
        )
        if kind is SceneKind.SMART:
            if owner_key is not None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="invalid_smart_slot",
                    translation_placeholders={"scene": key},
                )
            return await self._manager.smart_runner.async_activate_locked(
                zone,
                key,
                brightness=brightness,
                brightness_scale=effective_scale,
                transition=transition,
                context=context,
                emit_activated=emit_activated,
                lamps=lamps,
            )
        effective_owner_key = key if owner_key is None else owner_key
        if (
            resolved := self._resolve_activation_targets(
                zone, effective_owner_key, lamps, only, groupcast
            )
        ) is None:
            return ActivationOutcome()
        included_lamps, excluded_lamps, effective_only, effective_groupcast = resolved
        run_dynamic: bool | None = (
            len(self._manager.catalog.zone_palette(zone, self._manager.palettes[key]).colors)
            >= MIN_ANIMATED_COLORS
            and dynamic is not False
            if kind is SceneKind.PALETTE
            else None
        )
        # one context for the lamps, the record and the entities that show the start
        activation_context = context if context is not None else Context()
        activation = Activation(
            zone=zone,
            lamps=included_lamps,
            key=key,
            kind=kind,
            speed=speed,
            brightness=brightness,
            brightness_scale=effective_scale,
            transition=transition,
            context=activation_context,
            owner_key=effective_owner_key,
            owner_kind=kind if owner_kind is None else owner_kind,
            emit_activated=emit_activated,
            dynamic=run_dynamic,
            color_preset=color_preset,
        )
        activation = self._validate_activation(activation)
        outcome: ActivationOutcome | None = None
        dispatch_only = self._filter_responsive_targets(zone, included_lamps, lamps, effective_only)
        dispatch_groupcast = effective_groupcast and dispatch_only is effective_only
        self._starting.add(zone_id)
        try:
            try:
                await self._before_dispatch(activation, effective_only, sent_only=dispatch_only)
                outcome = await self._dispatch_activation(
                    activation, only=dispatch_only, groupcast=dispatch_groupcast
                )
            except TransportError as err:
                if zone.group_id is None and len(included_lamps) == 1:
                    self._manager.record_dispatch_health((included_lamps[0].ieee,))
                raise send_failed(err) from err
            await self._async_complete_activation(
                activation,
                outcome,
                excluded_lamps,
                effective_only,
                dispatch_only,
                turn_off_excluded=turn_off_excluded,
            )
        finally:
            self._starting.discard(zone_id)
            self._finish_dispatch(activation, outcome)
        return outcome

    async def _async_complete_activation(
        self,
        activation: Activation,
        outcome: ActivationOutcome,
        excluded_lamps: list[Lamp],
        effective_only: Sequence[Lamp] | None,
        dispatch_only: Sequence[Lamp] | None,
        *,
        turn_off_excluded: bool,
    ) -> None:
        """Turn off excluded lamps, record tracking, and switch on plugs after dispatch."""
        if turn_off_excluded and effective_only is None and excluded_lamps:
            await self.async_turn_off_lamps_locked(
                activation.zone,
                excluded_lamps,
                transition=activation.transition,
                context=activation.context,
                record_stopped_effects=True,
            )
            if self._manager.is_closed:
                return
        self._after_dispatch(activation, outcome, effective_only, sent_only=dispatch_only)
        if activation.emit_activated:
            await self._async_switch_on_plugs(activation.zone, activation.context)

    @callback
    def _resolve_activation_targets(
        self,
        zone: ZoneConfig,
        effective_owner_key: str,
        lamps: list[Lamp] | None,
        only: Sequence[Lamp] | None,
        groupcast: bool,
    ) -> tuple[list[Lamp], list[Lamp], Sequence[Lamp] | None, bool] | None:
        """Filter activation targets by exclusions; return None when nothing should be sent."""
        zone_lamps = self._manager.zone_lamps(zone) if lamps is None else lamps
        excluded_ieees = zone.excluded_lamps_for(effective_owner_key)
        has_exclusions = bool(excluded_ieees)
        included_lamps = self._manager.catalog.scene_included_lamps(
            zone, zone_lamps, effective_owner_key
        )
        excluded_lamps = (
            [lamp for lamp in zone_lamps if lamp.ieee in excluded_ieees] if has_exclusions else []
        )
        if zone_lamps and not included_lamps:
            all_included = self._manager.catalog.scene_included_lamps(
                zone, self.tracked_lamps(zone, zone_lamps), effective_owner_key
            )
            if not all_included:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="nothing_for_light",
                    translation_placeholders={
                        "scene": self._manager.catalog.scene_label(zone, effective_owner_key)
                        or effective_owner_key
                    },
                )
            return None
        effective_only: Sequence[Lamp] | None
        if only is not None:
            effective_only = [lamp for lamp in only if lamp in included_lamps]
            if not effective_only:
                return None
        else:
            effective_only = None
        return included_lamps, excluded_lamps, effective_only, groupcast and not has_exclusions

    @callback
    def _filter_responsive_targets(
        self,
        zone: ZoneConfig,
        zone_lamps: Sequence[Lamp],
        lamps: list[Lamp] | None,
        only: Sequence[Lamp] | None,
    ) -> Sequence[Lamp] | None:
        """Skip known-unresponsive members in partial-offline groups without hiding all-offline."""
        if lamps is not None or zone.group_id is None or not self._health.unresponsive_ieees:
            return only
        base_targets = zone_lamps if only is None else list(only)
        responsive = [
            lamp for lamp in base_targets if lamp.ieee not in self._health.unresponsive_ieees
        ]
        if responsive and len(responsive) < len(base_targets):
            return responsive
        return only

    async def _async_switch_on_plugs(self, zone: ZoneConfig, context: Context) -> None:
        """Switch on the zone's plugs (and inner 1-light-group plugs) that are not on."""
        try:
            plug_ids = list(self._manager.zone_plugs(zone))
            if zone.group_id is not None and (zone_ieees := self._manager.zone_ieees(zone)):
                for other in self._manager.zones.values():
                    if (
                        other is not zone
                        and other.group_id is None
                        and (other_ieees := self._manager.zone_ieees(other))
                        and other_ieees <= zone_ieees
                    ):
                        with contextlib.suppress(HomeAssistantError):
                            plug_ids.extend(self._manager.zone_plugs(other))
            plugs = [
                entity_id
                for entity_id in dict.fromkeys(plug_ids)
                if (state := self._hass.states.get(entity_id)) is None or state.state != STATE_ON
            ]
            if plugs:
                await self._hass.services.async_call(
                    SWITCH_DOMAIN,
                    SERVICE_TURN_ON,
                    {ATTR_ENTITY_ID: plugs},
                    blocking=False,
                    context=context,
                )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not switch on the plugs of zone %s: %s", zone.zone_id, err)

    @callback
    def _validate_activation(self, activation: Activation) -> Activation:
        """Validate an effect's colour preset and remap offered preset keys before dispatch."""
        if activation.color_preset is None or activation.kind is not SceneKind.EFFECT:
            return activation
        target_key, color_preset = self._manager.catalog.resolve_effect_preset(
            activation.zone, activation.key, activation.color_preset
        )
        if target_key != activation.key or color_preset != activation.color_preset:
            new_owner = (
                target_key if activation.owner_key == activation.key else activation.owner_key
            )
            return replace(
                activation, key=target_key, owner_key=new_owner, color_preset=color_preset
            )
        return activation

    async def _dispatch_activation(
        self,
        activation: Activation,
        *,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """Send the scene start for `activation` according to its resolved kind."""
        if activation.kind in (SceneKind.STANDARD, SceneKind.SAVED):
            return await self._manager.dispatcher.async_recall_static(
                activation.zone,
                activation.lamps,
                activation.key,
                brightness=activation.brightness,
                brightness_scale=activation.brightness_scale,
                transition=activation.transition,
                context=activation.context,
                only=only,
                groupcast=groupcast,
            )
        if activation.kind is SceneKind.EFFECT:
            return await self._manager.dispatcher.async_start_effect(
                activation.zone,
                activation.lamps,
                self._manager.catalog.zone_effect(
                    activation.zone, self._manager.effects[activation.key]
                ),
                speed=activation.speed,
                brightness=activation.brightness,
                brightness_scale=activation.brightness_scale,
                transition=activation.transition,
                color_preset=activation.color_preset,
                context=activation.context,
                only=only,
                groupcast=groupcast,
            )
        assert activation.dynamic is not None
        return await self._manager.dispatcher.async_start_palette(
            activation.zone,
            activation.lamps,
            self._manager.catalog.zone_palette(
                activation.zone, self._manager.palettes[activation.key]
            ),
            speed=activation.speed,
            brightness=activation.brightness,
            brightness_scale=activation.brightness_scale,
            transition=activation.transition,
            dynamic=activation.dynamic,
            context=activation.context,
            only=only,
            groupcast=groupcast,
        )

    async def _before_dispatch(
        self,
        activation: Activation,
        only: Sequence[Lamp] | None,
        *,
        sent_only: Sequence[Lamp] | None = None,
    ) -> None:
        """Ignore the start's own lamp changes and best-effort stop any running Hue effects."""
        zone = activation.zone
        zone_id = zone.zone_id
        tracked = self._manager.catalog.scene_included_lamps(
            zone, self.tracked_lamps(zone, activation.lamps), activation.owner_key
        )
        # rooms inside the zone that show the start too must not end on its own light calls
        nested = self._nested_zones(
            zone_id,
            tracked,
            activation.owner_key,
            activation.key,
            partial=(only is not None or bool(zone.excluded_lamps_for(activation.owner_key))),
        )
        self._manager.tracker.begin_activation(
            zone_id, activation.context.id, [nested_zone.zone_id for nested_zone, _ in nested]
        )
        effect_targets = only if sent_only is None else sent_only
        to_stop = [
            lamp
            for lamp in activation.lamps
            if (effect_targets is None or lamp in effect_targets)
            and lamp.ieee in self._active_effect_lamps
        ]
        if not to_stop:
            return
        affected = {self._active_effect_lamps[lamp.ieee] for lamp in to_stop}
        await self._manager.engine.async_stop_effect(zone_id, to_stop)
        self._stopped_effect_zones[zone_id] = affected
        for lamp in to_stop:
            self._active_effect_lamps.pop(lamp.ieee, None)
            self._active_effect_bases.pop(lamp.ieee, None)
        self._manager.schedule_save()

    @callback
    def _after_dispatch(
        self,
        activation: Activation,
        outcome: ActivationOutcome,
        only: Sequence[Lamp] | None = None,
        *,
        sent_only: Sequence[Lamp] | None = None,
    ) -> None:
        """Record a successful start on the zone and, unless told not to, signal it."""
        if self._manager.closed:
            return
        zone_id = activation.zone.zone_id
        zone = self._manager.zones.get(zone_id)
        if (
            zone is None
            or self._manager.catalog.resolve_scene_kind(zone, activation.key) is None
            or self._manager.catalog.resolve_scene_kind(zone, activation.owner_key) is None
        ):
            self.async_clear_zone(zone_id, activation.context)
            return
        was_smart = self._record_start(zone_id, activation, outcome)
        stopped_smart = False
        if activation.owner_kind is not SceneKind.SMART:
            stopped_smart = self._manager.smart_runner.stop_zone(zone_id)
        lamps = self._manager.catalog.scene_included_lamps(
            zone, self.tracked_lamps(zone, activation.lamps), activation.owner_key
        )
        nested = self._nested_zones(
            zone_id,
            lamps,
            activation.owner_key,
            activation.key,
            partial=(only is not None or bool(zone.excluded_lamps_for(activation.owner_key))),
        )
        keep = [zone_id, *(nested_zone.zone_id for nested_zone, _ in nested)]
        self._manager.tracker.record_activation(
            zone_id,
            lamps,
            outcome,
            transition=activation.transition,
            context=activation.context,
            allow_animating_color_temp=activation.kind is SceneKind.EFFECT,
            keep=keep,
        )
        for nested_zone, nested_lamps in nested:
            self._mirror_start(nested_zone, nested_lamps, activation, outcome, keep)
        sent_lamps = (
            activation.lamps
            if sent_only is None
            else [lamp for lamp in activation.lamps if lamp in sent_only]
        )
        self._manager.fade_poller.stop_zone(zone_id)
        self._manager.fade_poller.stop_lamps(lamp.ieee for lamp in sent_lamps)
        if activation.transition is not None and activation.transition >= FADE_POLL_MIN_TRANSITION:
            self._manager.fade_poller.start_fade(
                zone_id,
                fade_poll_targets(
                    sent_lamps,
                    outcome,
                    activation.brightness,
                    None if activation.kind is SceneKind.EFFECT else activation.brightness_scale,
                ),
                activation.transition,
                context_id=activation.context.id,
            )
        # lamps the start skipped (switched off by hand or unresponsive) keep their Own Scene
        self._manager.lamp_controller.clear(
            lamp.ieee for lamp in lamps if sent_only is None or lamp in sent_only
        )
        self._notify_after_dispatch(
            zone_id, activation, was_smart=was_smart, stopped_smart=stopped_smart
        )

    @callback
    def _notify_after_dispatch(
        self,
        zone_id: str,
        activation: Activation,
        *,
        was_smart: bool,
        stopped_smart: bool,
    ) -> None:
        """Emit post-activation signals and invalidate the subscribe cache when needed."""
        if activation.emit_activated:
            async_dispatcher_send(
                self._hass,
                SIGNAL_ZONE_ACTIVATED.format(zone_id),
                activation.owner_key,
                activation.context,
            )
        if activation.owner_kind is SceneKind.SMART:
            self._manager.bump_subscribe_cache()
        elif was_smart or stopped_smart:
            self._manager.bump_subscribe_cache()
            async_dispatcher_send(self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)
        if activation.kind is SceneKind.EFFECT or zone_id in self._stopped_effect_zones:
            self._manager.notify_playback_updated()

    @callback
    def tracked_lamps(self, zone: ZoneConfig, fallback: list[Lamp]) -> list[Lamp]:
        """Return a zone's lamps, unavailable ones included, or `fallback` when ZHA can't tell."""
        try:
            return self._manager.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return fallback

    @callback
    def _record_start(
        self, zone_id: str, activation: Activation, outcome: ActivationOutcome
    ) -> bool:
        """Store a start as the zone's record; return whether it showed a smart scene before."""
        record = self._manager.storage.ensure_record(zone_id)
        was_smart = record.active_kind is SceneKind.SMART
        if record.active_key is not None and record.active_key != activation.owner_key:
            record.previous_key = record.active_key
        record.active_key = activation.owner_key
        record.active_kind = activation.owner_kind
        animated = activation.kind in (SceneKind.PALETTE, SceneKind.EFFECT)
        if not animated:
            record.dynamic = None
        else:
            # a start that asked to play but found nothing to animate is not paused
            record.dynamic = True if outcome.animating else (None if activation.dynamic else False)
        record.smart_slot_scene = (
            activation.key if activation.owner_kind is SceneKind.SMART else None
        )
        record.speed = activation.speed if animated else None
        record.brightness = activation.brightness
        record.updated_at = dt_util.utcnow().isoformat()
        self._manager.schedule_save()
        return was_smart

    @callback
    def zone_scene_matches(self, zone: ZoneConfig, other: ZoneConfig, key: str) -> bool:
        """Return whether `zone` and `other` resolve identical lamp behavior for `key`."""
        shared = self._manager.zone_ieees(zone) & self._manager.zone_ieees(other)
        if (zone.excluded_lamps_for(key) & shared) != (other.excluded_lamps_for(key) & shared):
            return False
        if (std := STANDARD_SCENES.get(key)) is not None:
            return self._manager.catalog.zone_standard_scene(
                zone, std
            ) == self._manager.catalog.zone_standard_scene(other, std)
        if (eff := self._manager.effects.get(key)) is not None:
            e1 = self._manager.catalog.zone_effect(zone, eff)
            e2 = self._manager.catalog.zone_effect(other, eff)
            return (e1.xy, e1.mireds, e1.brightness, e1.speed) == (
                e2.xy,
                e2.mireds,
                e2.brightness,
                e2.speed,
            )
        if (pal := self._manager.palettes.get(key)) is not None:
            p1 = self._manager.catalog.zone_palette(zone, pal)
            p2 = self._manager.catalog.zone_palette(other, pal)
            return (p1.colors, p1.speed, p1.color_temperature) == (
                p2.colors,
                p2.speed,
                p2.color_temperature,
            )
        if key in SMART_SCENES or key in self._manager.custom_smart_scenes:
            s1 = self._manager.catalog.resolve_smart_schedule(key, zone)
            s2 = self._manager.catalog.resolve_smart_schedule(key, other)
            return (
                s1 is not None
                and s2 is not None
                and s1.slots == s2.slots
                and s1.transition == s2.transition
                and all(self.zone_scene_matches(zone, other, slot.scene_key) for slot in s1.slots)
            )
        return True

    @callback
    def _nested_zones(
        self, zone_id: str, lamps: Sequence[Lamp], owner_key: str, key: str, *, partial: bool
    ) -> list[tuple[ZoneConfig, list[Lamp]]]:
        """Return other zones whose lamps all lie inside `lamps` and that offer the scene."""
        zone = self._manager.zones[zone_id]
        entity_ids = {lamp.entity_id for lamp in lamps}
        found = []
        for other in self._manager.zones.values():
            other_lock = self._locks.get(other.zone_id)
            if (
                other.zone_id == zone_id
                or other.zone_id in self._starting
                or (other_lock is not None and other_lock.locked())
                or self._manager.zone_light_entity_id(other) is None
            ):
                continue
            if (
                (
                    owner_key not in other.offered_keys
                    and all(captured.key != owner_key for captured in other.captured_scenes)
                )
                or self._manager.catalog.resolve_scene_kind(other, key) is None
                or (partial and self._manager.storage.record(other.zone_id).active_key != owner_key)
                or not self.zone_scene_matches(zone, other, owner_key)
                or (key != owner_key and not self.zone_scene_matches(zone, other, key))
            ):
                continue
            try:
                other_lamps = self._manager.zone_lamps(other, include_unavailable=True)
            except HomeAssistantError:
                continue
            if other_lamps and {lamp.entity_id for lamp in other_lamps} <= entity_ids:
                found.append((other, other_lamps))
        return found

    @callback
    def _mirror_start(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        activation: Activation,
        outcome: ActivationOutcome,
        keep: Collection[str],
    ) -> None:
        """Show a start of a bigger zone on `zone`, without sending anything to its lamps."""
        zone_id = zone.zone_id
        was_smart = self._record_start(zone_id, activation, outcome)
        # the bigger zone drives the lamps, so this zone runs no timer of its own
        stopped = self._manager.smart_runner.stop_zone(zone_id)
        self._manager.tracker.record_activation(
            zone_id,
            lamps,
            outcome,
            transition=activation.transition,
            context=activation.context,
            allow_animating_color_temp=activation.kind is SceneKind.EFFECT,
            keep=keep,
        )
        if activation.emit_activated:
            async_dispatcher_send(
                self._hass,
                SIGNAL_ZONE_ACTIVATED.format(zone_id),
                activation.owner_key,
                activation.context,
            )
        if activation.owner_kind is SceneKind.SMART:
            self._manager.bump_subscribe_cache()
            async_dispatcher_send(
                self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), activation.key
            )
        elif was_smart or stopped:
            self._manager.bump_subscribe_cache()
            async_dispatcher_send(self._hass, SIGNAL_SMART_SCENE_SLOT.format(zone_id), None)

    @callback
    def _clear_emptied_effect_zones(
        self,
        affected_zones: Iterable[str],
        context: Context | None,
        *,
        skip_zone_id: str | None = None,
    ) -> None:
        """Clear effect zones that no longer have any active effect lamps."""
        zone_records = self._manager.storage.zone_records
        for affected_zone_id in affected_zones:
            if affected_zone_id == skip_zone_id:
                continue
            if (
                (rec := zone_records.get(affected_zone_id)) is not None
                and rec.active_kind is SceneKind.EFFECT
                and affected_zone_id not in self._active_effect_lamps.values()
            ):
                self.async_clear_zone(affected_zone_id, context)

    async def async_turn_off_lamps_locked(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        *,
        transition: float | None = None,
        context: Context | None = None,
        skip_unresponsive: bool = True,
        record_stopped_effects: bool = False,
        skip_own_effect_clear: bool = False,
    ) -> list[Lamp]:
        """Switch off `lamps` in `zone` under the zone lock and clear their per-lamp state."""
        targets = (
            [lamp for lamp in lamps if lamp.ieee not in self._health.unresponsive_ieees]
            if skip_unresponsive and zone.group_id is not None and self._health.unresponsive_ieees
            else list(lamps)
        )
        if not targets:
            return []
        ok, failed = await self._manager.dispatcher.async_turn_off_lamps(
            targets, transition=transition, context=context
        )
        if self._manager.is_closed:
            return ok
        self._manager.record_dispatch_health(
            (lamp.ieee for lamp in failed), (lamp.ieee for lamp in ok)
        )
        if not ok:
            return []
        ok_ieees = [lamp.ieee for lamp in ok]
        self._manager.fade_poller.stop_lamps(ok_ieees)
        self._manager.lamp_controller.clear(ok_ieees)
        affected_effect_zones: set[str] = set()
        for lamp in ok:
            if (prev_zone_id := self._active_effect_lamps.pop(lamp.ieee, None)) is not None:
                affected_effect_zones.add(prev_zone_id)
            self._active_effect_bases.pop(lamp.ieee, None)
        if affected_effect_zones:
            self._manager.schedule_save()
            if record_stopped_effects:
                self._stopped_effect_zones.setdefault(zone.zone_id, set()).update(
                    affected_effect_zones
                )
            else:
                self._clear_emptied_effect_zones(
                    affected_effect_zones,
                    context,
                    skip_zone_id=zone.zone_id if skip_own_effect_clear else None,
                )
                self._manager.notify_playback_updated()
        return ok

    async def async_turn_off_ieees_locked(
        self,
        zone: ZoneConfig,
        ieees: Collection[str],
        *,
        context: Context | None = None,
        skip_own_effect_clear: bool = False,
    ) -> list[Lamp]:
        """Resolve available `ieees` in `zone` and switch them off under the zone lock."""
        if not ieees:
            return []
        try:
            lamps = [lamp for lamp in self._manager.zone_lamps(zone) if lamp.ieee in ieees]
        except HomeAssistantError:
            return []
        if not lamps:
            return []
        return await self.async_turn_off_lamps_locked(
            zone, lamps, context=context, skip_own_effect_clear=skip_own_effect_clear
        )

    @callback
    def _finish_dispatch(self, activation: Activation, outcome: ActivationOutcome | None) -> None:
        """Clear stolen effect zones and restore external change tracking for the zone."""
        try:
            affected = self._stopped_effect_zones.pop(activation.zone.zone_id, set())
            zones_to_check = (
                affected | {activation.zone.zone_id} if outcome is None and affected else affected
            )
            self._clear_emptied_effect_zones(
                zones_to_check,
                activation.context,
                skip_zone_id=activation.zone.zone_id if outcome is not None else None,
            )
            if outcome is None and affected:
                self._manager.notify_playback_updated()
        finally:
            unmarked = self._manager.tracker.end_activation(
                activation.zone.zone_id, activation.context.id
            )
            if outcome is None:
                for zid in unmarked:
                    self._manager.tracker.check_zone_off(zid)

    @callback
    def retrack_active_zone(self, zone: ZoneConfig) -> None:
        """Re-apply tracker expectations for `zone`'s active scene after exclusions change."""
        if (record := self._manager.storage.record(zone.zone_id)).active_key is not None:
            self.restore_tracking(zone, record)

    @callback
    def restore_tracking(self, zone: ZoneConfig, record: ZoneStateRecord) -> None:
        """Watch a zone that shows a scene since before restart, or clear it when it is off."""
        assert record.active_key is not None
        try:
            lamps = self._manager.catalog.scene_included_lamps(
                zone,
                self._manager.zone_lamps(zone, include_unavailable=True),
                record.active_key,
            )
        except HomeAssistantError as err:
            _LOGGER.debug("Not watching zone %s: %s", zone.zone_id, err)
            return
        expected = expected_lamps(
            lamps,
            self.expected_scene_outcome(
                zone,
                lamps,
                record.active_key,
                record.active_kind,
                dynamic=record.dynamic,
                smart_slot_scene=record.smart_slot_scene,
            ),
        )
        if zone_is_definitely_off(self._hass, expected.on_entities):
            self.async_clear_zone(zone.zone_id)
            return
        self._manager.tracker.restore_zone(
            zone.zone_id,
            lamps,
            expected,
            allow_animating_color_temp=record.active_kind is SceneKind.EFFECT,
        )

    @callback
    def expected_scene_outcome(
        self,
        zone: ZoneConfig,
        lamps: Sequence[Lamp],
        key: str | None,
        kind: SceneKind | None,
        *,
        dynamic: bool | None = None,
        smart_slot_scene: str | None = None,
    ) -> ActivationOutcome:
        """Return what a scene or smart slot sets `lamps` to, from its definition."""
        owner_key = key
        is_smart = kind is SceneKind.SMART
        if is_smart and smart_slot_scene is not None:
            key = smart_slot_scene
            kind = self._manager.catalog.resolve_scene_kind(zone, key)
        if key is None:
            return ActivationOutcome()
        lamp_list = self._manager.catalog.scene_included_lamps(zone, lamps, owner_key)
        if kind in (SceneKind.STANDARD, SceneKind.SAVED) and (
            recall := self._manager.dispatcher.static_contents(zone, lamp_list, key)
        ):
            return ActivationOutcome(static_contents={lamp.ieee: c for lamp, c in recall[1]})
        if kind is SceneKind.EFFECT and (raw_effect := self._manager.effects.get(key)) is not None:
            effect = self._manager.catalog.zone_effect(zone, raw_effect)
            level = level_from_percent(effect.brightness)
            return ActivationOutcome(
                static_contents={
                    lamp.ieee: StaticSceneContent(
                        MAX_LEVEL if lamp.kind is LampKind.ON_OFF else level,
                        effect.mireds,
                        xy=effect.xy,
                    )
                    for lamp in lamp_list
                },
                animating=frozenset(
                    lamp.entity_id for lamp in lamp_list if runs_native_effect(lamp, effect.base)
                ),
            )
        if (
            kind is SceneKind.PALETTE
            and (raw_palette := self._manager.palettes.get(key)) is not None
        ):
            palette = self._manager.catalog.zone_palette(zone, raw_palette)
            # dynamic lamps animate unless the start found none that could; smart scenes recall
            # palette slots statically unless a record explicitly states dynamic=True
            animate = len(palette.colors) >= MIN_ANIMATED_COLORS and (
                dynamic is True if is_smart else dynamic is not False
            )
            return ActivationOutcome(
                targets=assign_targets(lamp_list, zone.clusters, palette),
                animating=frozenset(
                    lamp.entity_id
                    for lamp in lamp_list
                    if animate and lamp.kind is LampKind.DYNAMIC
                ),
            )
        return ActivationOutcome()
