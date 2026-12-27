"""Live palette and Hue effect previewing with snapshot restore."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, replace
import logging
from typing import TYPE_CHECKING

from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DEFAULT_SPEED, DOMAIN
from .engine import SCENE_TRANSITION, TransportError, assign_targets
from .models import (
    ColorTemperature,
    EffectScene,
    LampKind,
    LampState,
    Palette,
    PaletteColor,
    PaletteSource,
    SceneKind,
    ZoneConfig,
)
from .protocol import MAX_LEVEL, StaticSceneContent

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)


def _send_failed(err: Exception) -> HomeAssistantError:
    """Return the translated error for a preview command that could not be sent."""
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="send_failed",
        translation_placeholders={"error": str(err)},
    )


def captured_content(state: LampState) -> StaticSceneContent:
    """Return what a lamp stores for its state in a saved scene."""
    # an on/off light has no level, the full level switches it on
    level = MAX_LEVEL if state.level is None else state.level
    return StaticSceneContent(level, state.mireds, xy=state.xy, on=state.on)


@dataclass(frozen=True, slots=True)
class _PreviewSnapshot:
    """Zone state captured before palette previewing began, for restore on cancel."""

    active_key: str | None
    brightness: int | None
    speed: float | None
    dynamic: bool | None
    lamp_states: dict[str, LampState]
    owner: object | None = None


class PreviewRunner:
    """Runs live palette and effect previews on zones and restores prior state on exit."""

    def __init__(self, hass: HomeAssistant, manager: ScenicZhaManager) -> None:
        """Initialize the preview runner."""
        self._hass = hass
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

    async def async_preview_palette(
        self,
        zone_id: str,
        colors: list[PaletteColor],
        *,
        color_temperature: ColorTemperature | None = None,
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Preview palette colours on `zone_id`, capturing a restore snapshot on first preview.

        :raises HomeAssistantError: The zone's group or light is unknown, or sending failed.
        """
        manager = self._manager
        async with manager._locks[zone_id]:  # noqa: SLF001
            if manager.is_closed:
                return
            if (zone := manager.zones.get(zone_id)) is None:
                raise HomeAssistantError(f"Unknown zone {zone_id}")
            lamps = manager.zone_lamps(zone)
            first_preview = self._capture_snapshot(zone, owner)
            manager.async_clear_zone(zone_id, context)
            manager._fade_poller.stop_zone(zone_id)  # noqa: SLF001
            manager._fade_poller.stop_lamps(lamp.ieee for lamp in lamps)  # noqa: SLF001
            manager._clear_lamp_scenes(lamp.ieee for lamp in lamps)  # noqa: SLF001
            if first_preview:
                try:
                    await manager._async_stop_tracked_effect_lamps(zone_id, lamps)  # noqa: SLF001
                except TransportError as err:
                    raise _send_failed(err) from err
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
                await manager._engine.async_gradient_lamps(dynamic_lamps)  # noqa: SLF001
                if dynamic_lamps
                else set()
            )
            for lamp in dynamic_lamps:
                if lamp.ieee in gradient_lamps:
                    target = targets[lamp.ieee]
                    targets[lamp.ieee] = replace(target, xy=target.gradient.points[0])
            results = await asyncio.gather(
                *(
                    manager._async_turn_on(  # noqa: SLF001
                        lamp, targets[lamp.ieee], None, None, context
                    )
                    for lamp in lamps
                ),
                return_exceptions=True,
            )
            for lamp, result in zip(lamps, results, strict=True):
                if isinstance(result, Exception):
                    _LOGGER.warning("Could not preview palette on %s: %s", lamp.entity_id, result)

    async def async_preview_effect(
        self,
        zone_id: str,
        effect: EffectScene,
        *,
        owner: object | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Preview a Hue effect live on `zone_id`, capturing a restore snapshot on first preview.

        :raises HomeAssistantError: The zone's group or light is unknown, or sending failed.
        """
        manager = self._manager
        async with manager._locks[zone_id]:  # noqa: SLF001
            if manager.is_closed:
                return
            if (zone := manager.zones.get(zone_id)) is None:
                raise HomeAssistantError(f"Unknown zone {zone_id}")
            lamps = manager.zone_lamps(zone)
            first_preview = self._capture_snapshot(zone, owner)
            manager.async_clear_zone(zone_id, context)
            manager._fade_poller.stop_zone(zone_id)  # noqa: SLF001
            manager._fade_poller.stop_lamps(lamp.ieee for lamp in lamps)  # noqa: SLF001
            manager._clear_lamp_scenes(lamp.ieee for lamp in lamps)  # noqa: SLF001
            preview_context = Context() if context is None else context
            manager._tracker.begin_activation(zone_id, preview_context.id)  # noqa: SLF001
            try:
                if first_preview:
                    await manager._async_stop_tracked_effect_lamps(zone_id, lamps)  # noqa: SLF001
                await manager._async_start_effect(  # noqa: SLF001
                    zone,
                    lamps,
                    effect,
                    speed=effect.speed,
                    brightness=None,
                    transition=None,
                    color_preset=None,
                    context=preview_context,
                )
                if not manager.is_closed:
                    manager._notify_playback_updated()  # noqa: SLF001
            except TransportError as err:
                raise _send_failed(err) from err
            finally:
                manager._tracker.end_activation(zone_id, preview_context.id)  # noqa: SLF001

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
        async with manager._locks[zone_id]:  # noqa: SLF001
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
            except HomeAssistantError:
                lamps = []
            try:
                await manager._async_stop_tracked_effect_lamps(zone_id, lamps)  # noqa: SLF001
            except TransportError as err:
                # the lamps stay tracked, so the next start stops the effect again
                _LOGGER.warning(
                    "Could not stop the effect on zone %s after preview: %s", zone_id, err
                )
            await self._async_restore_lamp_states(zone, snapshot.lamp_states, context)

    async def _async_restore_preview_scene(
        self,
        zone: ZoneConfig,
        snapshot: _PreviewSnapshot,
        context: Context | None,
    ) -> bool:
        """Restore the previously active scene after a preview; return True when restored."""
        manager = self._manager
        if snapshot.active_key is None:
            return False
        resolved = manager.resolve_scene_kind(zone, snapshot.active_key)
        if resolved is None or (
            resolved is SceneKind.SMART and snapshot.active_key not in zone.smart_scenes
        ):
            return False
        try:
            await manager._async_activate_locked(  # noqa: SLF001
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
        zone: ZoneConfig,
        lamp_states: Mapping[str, LampState],
        context: Context | None,
    ) -> None:
        """Best-effort restore captured per-lamp states on `zone`."""
        manager = self._manager
        try:
            lamps = manager.zone_lamps(zone)
        except HomeAssistantError as err:
            _LOGGER.warning(
                "Could not resolve lamps for zone %s after preview: %s", zone.zone_id, err
            )
            return
        await asyncio.gather(
            *(
                manager._async_set_lamp(  # noqa: SLF001
                    lamp,
                    captured_content(lamp_states[lamp.ieee]),
                    SCENE_TRANSITION,
                    context=context,
                )
                for lamp in lamps
                if lamp.ieee in lamp_states
            )
        )
