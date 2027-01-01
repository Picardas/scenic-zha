"""Live palette and Hue effect previewing with snapshot restore."""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
import logging
from typing import TYPE_CHECKING

from homeassistant.const import STATE_OFF
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DEFAULT_SPEED
from .engine import SCENE_TRANSITION, TransportError, assign_targets
from .models import (
    ColorTemperature,
    EffectScene,
    Lamp,
    LampKind,
    LampState,
    Palette,
    PaletteColor,
    PaletteSource,
    SceneKind,
    ZoneConfig,
)
from .protocol import MAX_LEVEL, StaticSceneContent
from .zigbee import send_failed

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)


def captured_content(state: LampState) -> StaticSceneContent:
    """Return what a lamp stores for its state in a saved scene."""
    # an on/off light has no level, the full level switches it on
    level = MAX_LEVEL if state.level is None else state.level
    return StaticSceneContent(level, state.mireds, xy=state.xy, on=state.on)


@dataclass(frozen=True, slots=True)
class _PreviewSnapshot:
    """Zone state captured before palette or effect previewing began, for restore on cancel."""

    active_key: str | None
    brightness: int | None
    speed: float | None
    dynamic: bool | None
    lamp_states: dict[str, LampState]
    owner: object | None = None
    previewed_ieees: frozenset[str] = frozenset()
    off_previewed_ieees: frozenset[str] = frozenset()


class PreviewRunner:
    """Runs live palette and effect previews on zones and restores prior state on exit."""

    def __init__(self, manager: ScenicZhaManager) -> None:
        """Initialize the preview runner."""
        self._manager = manager
        self.snapshots: dict[str, _PreviewSnapshot] = {}

    @callback
    def has_preview(self, zone_id: str, *, owner: object | None = None) -> bool:
        """Return whether `zone_id` holds an active preview snapshot (optionally for `owner`)."""
        snapshot = self.snapshots.get(zone_id)
        if snapshot is None:
            return False
        return owner is None or snapshot.owner is owner

    @callback
    def discard_zone(self, zone_id: str) -> None:
        """Drop any stored preview snapshot for `zone_id` without restoring."""
        self.snapshots.pop(zone_id, None)

    @callback
    def clear(self) -> None:
        """Drop all stored preview snapshots."""
        self.snapshots.clear()

    @callback
    def _capture_snapshot(self, zone: ZoneConfig, owner: object | None) -> bool:
        """Capture the zone's active scene and lamp states once; return if newly created."""
        zone_id = zone.zone_id
        if (existing := self.snapshots.get(zone_id)) is None:
            record = self._manager.zone_record(zone_id)
            self.snapshots[zone_id] = _PreviewSnapshot(
                active_key=record.active_key,
                brightness=record.brightness,
                speed=record.speed,
                dynamic=record.dynamic,
                lamp_states=self._manager.capture_lamp_states(zone),
                owner=owner,
            )
            return True
        if owner is not None and existing.owner is not owner:
            self.snapshots[zone_id] = replace(existing, owner=owner)
        return False

    async def _async_prepare_preview(
        self,
        zone_id: str,
        owner: object | None,
        context: Context | None,
        excluded_ieees: Collection[str] = (),
    ) -> tuple[ZoneConfig, list[Lamp], bool, bool]:
        """Capture a snapshot once, turn off excluded lamps, and prep included lamps."""
        manager = self._manager
        if (zone := manager.zones.get(zone_id)) is None:
            raise HomeAssistantError(f"Unknown zone {zone_id}")
        lamps = manager.zone_lamps(zone)
        excluded_set = frozenset(excluded_ieees)
        included = [lamp for lamp in lamps if lamp.ieee not in excluded_set]
        if not included:
            return zone, included, False, bool(excluded_set)
        first_preview = self._capture_snapshot(zone, owner)
        snapshot = self.snapshots[zone_id]
        manager.async_clear_zone(zone_id, context)
        for other in manager.zones_sharing_lamps(zone):
            manager.async_clear_zone(other.zone_id, context)
        to_turn_off = [
            lamp
            for lamp in lamps
            if lamp.ieee in excluded_set
            and lamp.ieee not in snapshot.off_previewed_ieees
            and (
                lamp.ieee in snapshot.previewed_ieees
                or (state := manager.hass.states.get(lamp.entity_id)) is None
                or state.state != STATE_OFF
            )
        ]
        turned_off = await manager.async_turn_off_lamps_locked(
            zone, to_turn_off, context=context, skip_unresponsive=False
        )
        if manager.is_closed:
            return zone, included, first_preview, bool(excluded_set)
        included_ieees = {lamp.ieee for lamp in included}
        turned_off_ieees = {lamp.ieee for lamp in turned_off}
        if (latest := self.snapshots.get(zone_id)) is not None:
            updated_previewed = latest.previewed_ieees | included_ieees | turned_off_ieees
            updated_off = (latest.off_previewed_ieees - included_ieees) | turned_off_ieees
            if (
                updated_previewed != latest.previewed_ieees
                or updated_off != latest.off_previewed_ieees
            ):
                self.snapshots[zone_id] = replace(
                    latest,
                    previewed_ieees=updated_previewed,
                    off_previewed_ieees=updated_off,
                )
        manager.fade_poller.stop_lamps(included_ieees)
        manager.lamp_controller.clear(included_ieees)
        return zone, included, first_preview, bool(excluded_set)

    async def async_preview_palette(
        self,
        zone_id: str,
        colors: list[PaletteColor],
        *,
        color_temperature: ColorTemperature | None = None,
        excluded_ieees: Collection[str] = (),
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Preview palette colours on `zone_id`, capturing a restore snapshot on first preview.

        :raises HomeAssistantError: The zone's group or light is unknown, or sending failed.
        """
        manager = self._manager
        async with manager.zone_lock(zone_id):
            if manager.is_closed:
                return
            zone, lamps, _, _ = await self._async_prepare_preview(
                zone_id, owner, context, excluded_ieees
            )
            if manager.is_closed or not lamps:
                return
            await manager.dispatcher.async_stop_effect_lamps(zone_id, lamps)
            preview_palette = Palette(
                palette_id="_preview",
                name="Preview",
                source=PaletteSource.CUSTOM,
                colors=colors,
                speed=DEFAULT_SPEED,
                color_temperature=color_temperature,
            )
            targets = assign_targets(lamps, zone.clusters, preview_palette)
            dynamic_lamps = [lamp for lamp in lamps if lamp.kind is LampKind.DYNAMIC]
            gradient_lamps = (
                await manager.engine.async_gradient_lamps(dynamic_lamps) if dynamic_lamps else set()
            )
            for lamp in dynamic_lamps:
                if lamp.ieee in gradient_lamps:
                    target = targets[lamp.ieee]
                    targets[lamp.ieee] = replace(target, xy=target.gradient[0])
            results = await asyncio.gather(
                *(
                    manager.dispatcher.async_turn_on(lamp, targets[lamp.ieee], None, None, context)
                    for lamp in lamps
                ),
                return_exceptions=True,
            )
            for lamp, result in zip(lamps, results, strict=True):
                if isinstance(result, BaseException) and not isinstance(result, Exception):
                    raise result
                if isinstance(result, Exception):
                    _LOGGER.warning("Could not preview palette on %s: %s", lamp.entity_id, result)

    async def async_preview_effect(
        self,
        zone_id: str,
        effect: EffectScene,
        *,
        excluded_ieees: Collection[str] = (),
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Preview a Hue effect live on `zone_id`, capturing a restore snapshot on first preview.

        :raises HomeAssistantError: The zone's group or light is unknown, or sending failed.
        """
        manager = self._manager
        async with manager.zone_lock(zone_id):
            if manager.is_closed:
                return
            zone, lamps, first_preview, has_exclusions = await self._async_prepare_preview(
                zone_id, owner, context, excluded_ieees
            )
            if manager.is_closed or not lamps:
                return
            preview_context = Context() if context is None else context
            try:
                if first_preview:
                    await manager.dispatcher.async_stop_effect_lamps(zone_id, lamps)
                await manager.dispatcher.async_start_effect(
                    zone,
                    lamps,
                    effect,
                    speed=effect.speed,
                    brightness=None,
                    transition=None,
                    color_preset=None,
                    context=preview_context,
                    groupcast=not has_exclusions,
                )
                if not manager.is_closed:
                    manager.notify_playback_updated()
            except TransportError as err:
                raise send_failed(err) from err

    async def async_end_preview(
        self,
        zone_id: str,
        *,
        restore: bool,
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """Finish a palette or effect preview on `zone_id`, restoring prior state when requested."""
        manager = self._manager
        async with manager.zone_lock(zone_id):
            if manager.is_closed:
                return
            if owner is not None and (
                (current := self.snapshots.get(zone_id)) is None or current.owner is not owner
            ):
                return
            snapshot = self.snapshots.pop(zone_id, None)
            if not restore or snapshot is None:
                return
            if (zone := manager.zones.get(zone_id)) is None:
                return
            if snapshot.active_key is not None and await self._async_restore_preview_scene(
                zone, snapshot, context
            ):
                return
            try:
                lamps = manager.zone_lamps(zone)
            except HomeAssistantError as err:
                _LOGGER.warning(
                    "Could not resolve lamps for zone %s after preview: %s", zone.zone_id, err
                )
                return
            restore_lamps = (
                [lamp for lamp in lamps if lamp.ieee in snapshot.previewed_ieees]
                if snapshot.previewed_ieees
                else lamps
            )
            await manager.dispatcher.async_stop_effect_lamps(zone_id, restore_lamps)
            await self._async_restore_lamp_states(restore_lamps, snapshot.lamp_states, context)

    async def _async_restore_preview_scene(
        self,
        zone: ZoneConfig,
        snapshot: _PreviewSnapshot,
        context: Context | None,
    ) -> bool:
        """Restore the previously active scene after a preview; return True when restored."""
        manager = self._manager
        assert snapshot.active_key is not None
        resolved = manager.resolve_scene_kind(zone, snapshot.active_key)
        if resolved is None or (
            resolved is SceneKind.SMART and snapshot.active_key not in zone.smart_scenes
        ):
            return False
        try:
            await manager.async_activate_locked(
                zone.zone_id,
                snapshot.active_key,
                brightness=snapshot.brightness,
                speed=snapshot.speed,
                dynamic=snapshot.dynamic,
                context=context,
            )
        except (HomeAssistantError, KeyError) as err:
            _LOGGER.warning(
                "Could not restore scene %s on zone %s after preview: %s",
                snapshot.active_key,
                zone.zone_id,
                err,
            )
            return False
        return True

    async def _async_restore_lamp_states(
        self,
        lamps: Sequence[Lamp],
        lamp_states: Mapping[str, LampState],
        context: Context | None,
    ) -> None:
        """Best-effort restore captured per-lamp states on `lamps`."""
        manager = self._manager
        await asyncio.gather(
            *(
                manager.dispatcher.async_set_lamp(
                    lamp,
                    captured_content(lamp_states[lamp.ieee]),
                    SCENE_TRANSITION,
                    context=context,
                )
                for lamp in lamps
                if lamp.ieee in lamp_states
            )
        )
