"""Custom scene CRUD, built-in overrides, and live scene re-application."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import replace
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_ON
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .builtin import BUILTIN_EFFECT_SCENES, HUE_EFFECTS, STANDARD_SCENES
from .const import SIGNAL_LIBRARY_UPDATED
from .dispatcher import kept_uniform_level, runs_native_effect
from .library import (
    SETTINGS_TYPE_BY_ATTR,
    BuiltinSceneSettings,
    SceneAttr,
    builtin_override_map,
    builtin_settings_map,
    drop_zone_attr_key,
    effect_signature,
    strip_zone_non_name_override,
    zone_stored_scene_ids,
)
from .models import (
    CapturedScene,
    EffectScene,
    Lamp,
    LampKind,
    Palette,
    SceneKind,
    SmartSceneSchedule,
    StandardScene,
    ZoneConfig,
    ZoneStateRecord,
)
from .protocol import level_from_percent

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

_LOGGER = logging.getLogger(__name__)


class SceneEditor:
    """Edits custom scenes, zone offerings, and global/per-zone built-in overrides."""

    def __init__(self, hass: HomeAssistant, manager: ScenicZhaManager) -> None:
        """Initialize the scene editor attached to `manager`."""
        self._hass = hass
        self._manager = manager

    @callback
    def default_layout_order(self, zone: ZoneConfig) -> list[str]:
        """Return `zone`'s scenes in `default_zone_scenes()` order, with any extras after."""
        ordered = [item.key for item in self._manager.zone_ordered_scenes(zone)]
        offered = set(ordered)
        return list(
            dict.fromkeys(
                [*(key for key in self._manager.default_zone_scenes() if key in offered), *ordered]
            )
        )

    def _append_to_layout(self, zone: ZoneConfig, key: str) -> None:
        """Append `key` to a zone's layout, first creating one from the default scene order."""
        self._manager.dashboard_state.append_layout_key(
            zone.zone_id, key, self.default_layout_order(zone)
        )

    @callback
    def _add_keys_to_zone(self, zone: ZoneConfig, keys: Iterable[str]) -> bool:
        """Add missing library `keys` to `zone` and its dashboard layout; return if changed."""
        new_keys = [key for key in dict.fromkeys(keys) if key not in zone.offered_keys]
        if not new_keys:
            return False
        self._manager.partition_zone_scenes(
            zone,
            [
                *zone.smart_scenes,
                *zone.standard_scenes,
                *zone.effects,
                *zone.palettes,
                *new_keys,
            ],
        )
        for key in new_keys:
            self._append_to_layout(zone, key)
        return True

    @callback
    def _offer_on_zones(self, zone_id: str, key: str, *, add_to_zone: bool) -> bool:
        """Add `key` to `zone_id` and the zones sharing its lamps; return if changed."""
        if not add_to_zone or (zone := self._manager.zones.get(zone_id)) is None:
            return False
        zones_changed = False
        for target in (zone, *self._manager.zones_sharing_lamps(zone)):
            zones_changed |= self._add_keys_to_zone(target, (key,))
        return zones_changed

    @callback
    def _withdraw_from_zones(
        self,
        zones: Iterable[ZoneConfig],
        key: str,
        *,
        attr: SceneAttr | None = None,
        context: Context | None = None,
        schedule_layout_save: bool = False,
    ) -> bool:
        """Remove `key` from zones' scene list, active records and layouts; return if changed."""
        zones_changed = False
        for zone in zones:
            if drop_zone_attr_key(zone, key, attr):
                zones_changed = True
            if self._manager.zone_record(zone.zone_id).active_key == key:
                self._manager.async_clear_zone(zone.zone_id, context)
            self._manager.dashboard_state.drop_layout_keys(
                zone.zone_id, (key,), schedule_save=schedule_layout_save
            )
        return zones_changed

    @callback
    def set_scene_excluded_lamps(
        self,
        zone: ZoneConfig,
        scene_key: str,
        excluded_ieees: Sequence[str] | None,
    ) -> bool:
        """Update `zone.scene_excluded_lamps[scene_key]`; return whether it changed."""
        if excluded_ieees is None:
            return False
        cleaned = list(dict.fromkeys(ieee for ieee in excluded_ieees if ieee))
        existing = zone.scene_excluded_lamps.get(scene_key)
        if not cleaned:
            return zone.scene_excluded_lamps.pop(scene_key, None) is not None
        if existing == cleaned:
            return False
        zone.scene_excluded_lamps[scene_key] = cleaned
        return True

    @callback
    def async_save_custom_palette(
        self,
        zone_id: str,
        palette: Palette,
        *,
        add_to_zone: bool = False,
        excluded_ieees: Sequence[str] | None = None,
    ) -> None:
        """Save a custom palette, optionally adding it to its zone without reloading."""
        self._manager.palettes[palette.palette_id] = palette
        changed = self._offer_on_zones(zone_id, palette.palette_id, add_to_zone=add_to_zone)
        zone = self._manager.zones.get(zone_id)
        excluded_changed = (
            self.set_scene_excluded_lamps(zone, palette.palette_id, excluded_ieees)
            if zone is not None
            else False
        )
        if changed or excluded_changed:
            self._manager.persist_zones()
        if (
            excluded_changed
            and zone is not None
            and self._manager.zone_record(zone_id).active_key == palette.palette_id
        ):
            self._manager.retrack_active_zone(zone)
        self._manager.library_updated()
        self._manager.dashboard_state.notify()

    async def async_save_custom_smart_scene(
        self,
        zone_id: str,
        schedule: SmartSceneSchedule,
        *,
        add_to_zone: bool = False,
        excluded_ieees: Sequence[str] | None = None,
    ) -> None:
        """Save a custom shared smart scene, optionally adding it to its zone."""
        self._manager.custom_smart_scenes[schedule.key] = schedule
        changed = self._offer_on_zones(zone_id, schedule.key, add_to_zone=add_to_zone)
        zone = self._manager.zones.get(zone_id)
        before_excluded = zone.excluded_lamps_for(schedule.key) if zone is not None else frozenset()
        excluded_changed = (
            self.set_scene_excluded_lamps(zone, schedule.key, excluded_ieees)
            if zone is not None
            else False
        )
        newly_excluded = (
            zone.excluded_lamps_for(schedule.key) - before_excluded
            if zone is not None
            else frozenset()
        )
        if changed or excluded_changed:
            self._manager.persist_zones()
        self._manager.library_updated()
        self._manager.lamp_controller.restart_timers()
        await self._async_refresh_smart_scene(
            schedule.key,
            newly_excluded_by_zone={zone_id: newly_excluded} if newly_excluded else None,
        )
        if not self._manager.is_closed:
            self._manager.sync_smart_timers()
            self._manager.dashboard_state.notify()

    def _is_covered_smart_refresh(
        self,
        candidate_zone: ZoneConfig,
        lamps: frozenset[str],
        schedule_key: str,
        slot_scene: str | None,
        refreshed: Sequence[tuple[ZoneConfig, frozenset[str]]],
    ) -> bool:
        """Return whether an already-refreshed outer zone covers `candidate_zone` on the slot."""
        if not lamps:
            return False
        return any(
            lamps <= other_lamps
            and (other_rec := self._manager.zone_record(other_zone.zone_id)).active_kind
            is SceneKind.SMART
            and other_rec.active_key == schedule_key
            and slot_scene == other_rec.smart_slot_scene
            and self._manager.zone_scene_matches(candidate_zone, other_zone, schedule_key)
            for other_zone, other_lamps in refreshed
        )

    async def _async_refresh_smart_scene(
        self,
        schedule_key: str,
        *,
        newly_excluded_by_zone: Mapping[str, Collection[str]] | None = None,
    ) -> None:
        """Refresh zones offering or running a built-in or custom smart scene outermost-first."""
        candidates = {
            zone.zone_id: frozenset(
                lamp.entity_id for lamp in self._manager.tracked_lamps(zone, [])
            )
            for zone in self._manager.zones.values()
            # Include offering rooms so an edit waits on an in-flight activation's lock.
            if schedule_key in zone.smart_scenes
            or (
                (rec := self._manager.zone_record(zone.zone_id)).active_kind is SceneKind.SMART
                and rec.active_key == schedule_key
            )
        }
        refreshed: list[tuple[ZoneConfig, frozenset[str]]] = []
        for candidate_zone_id in sorted(
            candidates, key=lambda target: len(candidates[target]), reverse=True
        ):
            lamps = candidates[candidate_zone_id]
            newly_excluded = (
                newly_excluded_by_zone.get(candidate_zone_id, ()) if newly_excluded_by_zone else ()
            )
            async with self._manager.zone_lock(candidate_zone_id):
                if (
                    self._manager.is_closed
                    or (candidate_zone := self._manager.zones.get(candidate_zone_id)) is None
                ):
                    continue
                rec = self._manager.zone_record(candidate_zone_id)
                if rec.active_kind is not SceneKind.SMART or rec.active_key != schedule_key:
                    continue
                if not newly_excluded and self._is_covered_smart_refresh(
                    candidate_zone, lamps, schedule_key, rec.smart_slot_scene, refreshed
                ):
                    self._manager.smart_runner.stop_zone(candidate_zone_id)
                    continue
                await self._manager.smart_runner.async_refresh_zone_locked(
                    candidate_zone, schedule_key, newly_excluded=newly_excluded
                )
                after = self._manager.zone_record(candidate_zone_id)
                if after.active_kind is SceneKind.SMART and after.active_key == schedule_key:
                    try:
                        expected_slot = self._manager.smart_runner.current_window(
                            candidate_zone, schedule_key
                        ).current_slot.scene_key
                    except KeyError:
                        continue
                    if after.smart_slot_scene == expected_slot:
                        refreshed.append((candidate_zone, lamps))

    async def async_delete_custom_smart_scene(
        self, scene_key: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom smart scene from all zones, active records, layouts and the library."""
        self._manager.custom_smart_scenes.pop(scene_key, None)
        zones_changed = False
        for target_zone_id in list(self._manager.zones):
            async with self._manager.zone_lock(target_zone_id):
                if (
                    self._manager.is_closed
                    or (zone := self._manager.zones.get(target_zone_id)) is None
                ):
                    continue
                zones_changed |= self._withdraw_from_zones(
                    [zone], scene_key, attr="smart_scenes", context=context
                )
                if self._manager.zone_record(target_zone_id).active_key is None:
                    self._manager.smart_runner.stop_zone(target_zone_id)
        if self._manager.is_closed:
            return
        if zones_changed:
            self._manager.persist_zones()
        self._manager.library_updated()

    @callback
    def async_delete_custom_palette(
        self, palette_id: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom palette from all zones, active records, layouts and the library."""
        self._manager.palettes.pop(palette_id, None)
        if self._withdraw_from_zones(
            self._manager.zones.values(), palette_id, attr="palettes", context=context
        ):
            self._manager.persist_zones()
        self._manager.library_updated()
        self._manager.schedule_release_palettes(palette_id)

    @callback
    def async_save_captured_scene(
        self,
        zone_id: str,
        scene: CapturedScene,
        *,
        is_new: bool,
        replaced: bool = False,
        excluded_ieees: Sequence[str] | None = None,
    ) -> None:
        """Save or update a captured scene on `zone_id` without reloading the entry."""
        zone = self._manager.zones[zone_id]
        if is_new:
            zone.captured_scenes.append(scene)
            self._append_to_layout(zone, scene.key)
        else:
            for index, existing in enumerate(zone.captured_scenes):
                if existing.key == scene.key:
                    zone.captured_scenes[index] = scene
                    break
            if replaced:
                self._manager.cache.forget_scenes(zone.scene_group, [scene.scene_id], zone.ieee)
        excluded_changed = self.set_scene_excluded_lamps(zone, scene.key, excluded_ieees)
        self._manager.persist_zones()
        if excluded_changed and self._manager.zone_record(zone_id).active_key == scene.key:
            self._manager.retrack_active_zone(zone)
        async_dispatcher_send(self._hass, SIGNAL_LIBRARY_UPDATED)
        self._manager.dashboard_state.notify()

    async def async_save_and_apply_captured_scene(
        self,
        zone_id: str,
        scene: CapturedScene,
        *,
        is_new: bool,
        replaced: bool = False,
        excluded_ieees: Sequence[str] | None = None,
        context: Context | None = None,
    ) -> None:
        """Save a captured scene and turn off newly excluded lamps if it is currently active."""
        zone = self._manager.zones[zone_id]
        before_excluded = zone.excluded_lamps_for(scene.key)
        self.async_save_captured_scene(
            zone_id,
            scene,
            is_new=is_new,
            replaced=replaced,
            excluded_ieees=excluded_ieees,
        )
        newly_excluded = zone.excluded_lamps_for(scene.key) - before_excluded
        if newly_excluded and self._manager.zone_record(zone_id).active_key == scene.key:
            async with self._manager.zone_lock(zone_id):
                if (
                    not self._manager.is_closed
                    and (current_zone := self._manager.zones.get(zone_id)) is not None
                    and self._manager.zone_record(zone_id).active_key == scene.key
                ):
                    await self._manager.async_turn_off_ieees_locked(
                        current_zone, newly_excluded, context=context
                    )

    async def async_delete_captured_scene(
        self,
        zone_id: str,
        scene_key: str,
        *,
        context: Context | None = None,
    ) -> None:
        """Delete a captured scene from `zone_id` and best-effort remove it from lamps."""
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed or (zone := self._manager.zones.get(zone_id)) is None:
                return
            scene = next((other for other in zone.captured_scenes if other.key == scene_key), None)
            if scene is None:
                raise KeyError(scene_key)
            zone.captured_scenes.remove(scene)
            self._withdraw_from_zones([zone], scene.key, context=context, schedule_layout_save=True)
            self._manager.persist_zones()
            self._manager.library_updated()
            await self._manager.async_remove_scenes_best_effort(zone, {scene.scene_id})

    async def async_set_zone_scenes(
        self,
        zone_id: str,
        chosen: Sequence[str],
        *,
        context: Context | None = None,
    ) -> None:
        """Replace the library scenes offered by `zone_id` without reloading the entry."""
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed or (zone := self._manager.zones.get(zone_id)) is None:
                return
            deduped = self._manager.ordered_library_keys(chosen)
            old_stored_ids = zone_stored_scene_ids(
                zone, self._manager.custom_smart_scenes, self._manager.global_overrides.smart_scenes
            )
            old_keys = zone.offered_keys
            self._manager.partition_zone_scenes(zone, deduped)
            new_keys = zone.offered_keys
            removed_keys = old_keys - new_keys
            if self._manager.zone_record(zone_id).active_key in removed_keys:
                self._manager.async_clear_zone(zone_id, context)
            self._manager.dashboard_state.drop_layout_keys(zone_id, removed_keys)
            added = [key for key in deduped if key not in old_keys]
            for key in added:
                self._append_to_layout(zone, key)
            for other in self._manager.zones_sharing_lamps(zone):
                self._add_keys_to_zone(other, added)
            self._manager.persist_zones()
            self._manager.lamp_controller.drop_stale()
            self._manager.sync_smart_timers()
            async_dispatcher_send(self._hass, SIGNAL_LIBRARY_UPDATED)
            self._manager.dashboard_state.notify()
            removed_ids = old_stored_ids - zone_stored_scene_ids(
                zone, self._manager.custom_smart_scenes, self._manager.global_overrides.smart_scenes
            )
        if not self._manager.is_closed:
            await self._manager.async_remove_scenes_best_effort(zone, removed_ids)

    async def async_reset_zone_scenes(
        self,
        zone_id: str,
        *,
        context: Context | None = None,
    ) -> None:
        """Reset a zone's scenes, per-room overrides and dashboard layout back to defaults."""
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed or (zone := self._manager.zones.get(zone_id)) is None:
                return
            old_stored_ids = zone_stored_scene_ids(
                zone, self._manager.custom_smart_scenes, self._manager.global_overrides.smart_scenes
            )
            old_keys = zone.offered_keys
            chosen = list(self._manager.default_zone_scenes())
            self._manager.partition_zone_scenes(zone, chosen)
            new_keys = zone.offered_keys
            removed_keys = old_keys - new_keys
            active_key = self._manager.zone_record(zone_id).active_key
            had_active_exclusion = (
                active_key is not None
                and active_key in zone.scene_excluded_lamps
                and active_key not in removed_keys
            )
            reset_smart_keys = sorted(
                (zone.smart_scene_settings.keys() | zone.scene_excluded_lamps.keys())
                & set(zone.smart_scenes)
            )
            zone.effect_settings = {}
            zone.palette_settings = {}
            zone.standard_settings = {}
            zone.smart_scene_settings = {}
            zone.scene_excluded_lamps = {}
            if active_key in removed_keys:
                self._manager.async_clear_zone(zone_id, context)
            order = self.default_layout_order(zone)
            self._manager.dashboard_state.set_layout(
                zone_id, {"order": order} if order else None, notify=False
            )
            self._manager.persist_zones()
            self._manager.lamp_controller.drop_stale()
            self._manager.bump_subscribe_cache()
            async_dispatcher_send(self._hass, SIGNAL_LIBRARY_UPDATED)
            await self._async_refresh_reset_smart_scenes_locked(zone, reset_smart_keys)
            if (
                had_active_exclusion
                and self._manager.zone_record(zone_id).active_kind is not SceneKind.SMART
            ):
                self._manager.retrack_active_zone(zone)
            self._manager.dashboard_state.notify()
            removed_ids = old_stored_ids - zone_stored_scene_ids(
                zone, self._manager.custom_smart_scenes, self._manager.global_overrides.smart_scenes
            )
        if not self._manager.is_closed:
            await self._manager.async_remove_scenes_best_effort(zone, removed_ids)

    async def _async_refresh_reset_smart_scenes_locked(
        self, zone: ZoneConfig, smart_keys: Sequence[str]
    ) -> None:
        """Restart lamp timers and refresh any active default smart scenes after a zone reset."""
        if smart_keys:
            self._manager.lamp_controller.restart_timers()
            for smart_key in smart_keys:
                await self._manager.smart_runner.async_refresh_zone_locked(zone, smart_key)
        self._manager.sync_smart_timers()

    @callback
    def _effect_apply_brightness(
        self,
        lamps: Sequence[Lamp],
        brightness_pct: float,
        record: ZoneStateRecord,
        base: str,
    ) -> int | None:
        """Preserve a uniform manual dim level when re-applying an active effect."""
        candidates = [lamp for lamp in lamps if runs_native_effect(lamp, base)]
        if not candidates:
            candidates = [lamp for lamp in lamps if lamp.kind is not LampKind.ON_OFF]
        on_states = [
            state
            for lamp in candidates
            if (state := self._hass.states.get(lamp.entity_id)) is not None
            and state.state == STATE_ON
        ]
        default_level = level_from_percent(brightness_pct)
        return kept_uniform_level(on_states, record, [default_level] * len(on_states))

    async def _async_apply_updated_effect_locked(
        self,
        zone: ZoneConfig,
        effect: EffectScene,
        *,
        only_if_active: bool,
        previous_brightness: float | None = None,
        newly_excluded: Collection[str] = (),
        context: Context | None,
    ) -> None:
        """Apply updated settings or custom definition to `zone` under its lock."""
        record = self._manager.zone_record(zone.zone_id)
        is_active = record.active_key == effect.key and record.active_kind is SceneKind.EFFECT
        if only_if_active and not is_active:
            return
        all_lamps = self._manager.zone_lamps(zone)
        zone_lamps = self._manager.scene_included_lamps(zone, all_lamps, effect.key)
        if is_active and newly_excluded:
            to_off = [lamp for lamp in all_lamps if lamp.ieee in newly_excluded]
            if to_off:
                await self._manager.async_turn_off_lamps_locked(
                    zone, to_off, context=context, skip_own_effect_clear=True
                )
            if self._manager.is_closed:
                return
        if is_active:
            on_lamps = [
                lamp
                for lamp in zone_lamps
                if (state := self._hass.states.get(lamp.entity_id)) is not None
                and state.state == STATE_ON
            ]
            if not on_lamps:
                self._manager.retrack_active_zone(zone)
                return
            only: list[Lamp] | None = on_lamps if len(on_lamps) < len(zone_lamps) else None
            if previous_brightness is not None and level_from_percent(
                previous_brightness
            ) != level_from_percent(effect.brightness):
                apply_brightness = None
            else:
                apply_brightness = self._effect_apply_brightness(
                    on_lamps,
                    effect.brightness if previous_brightness is None else previous_brightness,
                    record,
                    effect.base,
                )
            use_groupcast = only is None
        else:
            only = None
            apply_brightness = None
            use_groupcast = True
        await self._manager.async_activate_locked(
            zone.zone_id,
            effect.key,
            brightness=apply_brightness,
            context=context,
            lamps=all_lamps,
            only=only,
            groupcast=use_groupcast,
            turn_off_excluded=not is_active,
        )

    @callback
    def _ensure_builtin_offered(self, zone: ZoneConfig, key: str, attr: SceneAttr) -> bool:
        """Ensure built-in `key` is offered on `zone` and propagate uncustomized to siblings."""
        if key in getattr(zone, attr):
            return False
        for target in (zone, *self._manager.zones_sharing_lamps(zone)):
            self._add_keys_to_zone(target, (key,))
        return True

    @callback
    def _builtin_settings_target(
        self,
        zone: ZoneConfig,
        scene_key: str,
        settings: BuiltinSceneSettings,
    ) -> tuple[SceneAttr, dict[str, Any]]:
        """Validate `(scene_key, settings)` pair and return `(zone_attr, settings_map)`."""
        target = builtin_settings_map(zone, scene_key, self._manager.palettes)
        if target is None or not isinstance(settings, SETTINGS_TYPE_BY_ATTR[target[0]]):
            raise KeyError(scene_key)
        return target

    async def _async_finish_builtin_common(
        self,
        attr: SceneAttr,
        scene_key: str,
        before_standards: Mapping[str, StandardScene],
        *,
        persist: bool,
        refresh_smart: Callable[[], Any],
    ) -> None:
        """Invalidate caches, persist if needed, refresh smart timers, and notify."""
        if attr == "standard_scenes":
            self._forget_changed_standards(scene_key, before_standards)
        if persist:
            self._manager.persist_zones()
        self._manager.library_updated()
        if attr == "smart_scenes":
            self._manager.lamp_controller.restart_timers()
            await refresh_smart()
            self._manager.sync_smart_timers()
        elif attr in ("standard_scenes", "palettes"):
            self._manager.sync_smart_timers()
        if not self._manager.is_closed:
            self._manager.dashboard_state.notify()

    async def _async_finish_zone_builtin_locked(
        self,
        zone: ZoneConfig,
        attr: SceneAttr,
        scene_key: str,
        before_standards: Mapping[str, StandardScene],
        before_effects: Mapping[str, EffectScene],
        *,
        apply: bool,
        only_if_active: bool,
        newly_excluded: Collection[str] = (),
        context: Context | None,
    ) -> None:
        """Persist, clear caches, notify, and optionally reapply after a zone built-in edit."""
        await self._async_finish_builtin_common(
            attr,
            scene_key,
            before_standards,
            persist=True,
            refresh_smart=lambda: self._manager.smart_runner.async_refresh_zone_locked(
                zone, scene_key, newly_excluded=newly_excluded
            ),
        )
        if apply and attr == "effects" and not self._manager.is_closed:
            before_effect = before_effects.get(zone.zone_id)
            await self._async_apply_updated_effect_locked(
                zone,
                self._manager.zone_effect(zone, BUILTIN_EFFECT_SCENES[scene_key]),
                only_if_active=only_if_active,
                previous_brightness=before_effect.brightness if before_effect is not None else None,
                newly_excluded=newly_excluded,
                context=context,
            )

    async def async_save_zone_scene(
        self,
        zone_id: str,
        scene_key: str,
        settings: BuiltinSceneSettings,
        *,
        apply: bool = False,
        excluded_ieees: Sequence[str] | None = None,
        context: Context | None = None,
    ) -> None:
        """
        Save per-zone overrides for a built-in scene, offering it first when absent.

        Overrides are persisted before any lamp re-apply, so a send failure leaves the saved
        settings intact.

        :raises KeyError: `zone_id` is unknown or `scene_key` does not match a built-in scene of
            `settings`'s kind.
        :raises HomeAssistantError: `apply` is True for an effect and sending to lamps failed.
        """
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed:
                return
            zone = self._manager.zones.get(zone_id)
            if zone is None:
                raise KeyError(zone_id)
            attr, settings_map = self._builtin_settings_target(zone, scene_key, settings)
            before_standards, before_effects = self._snapshot_builtins(
                attr, scene_key, zones=(zone,)
            )
            self._ensure_builtin_offered(zone, scene_key, attr)
            # partition_zone_scenes replaces the zone's settings dicts when adding a key.
            _, settings_map = self._builtin_settings_target(zone, scene_key, settings)
            if settings.is_default():
                settings_map.pop(scene_key, None)
            else:
                settings_map[scene_key] = settings
            before_excluded = zone.excluded_lamps_for(scene_key)
            excluded_changed = self.set_scene_excluded_lamps(zone, scene_key, excluded_ieees)
            newly_excluded = zone.excluded_lamps_for(scene_key) - before_excluded
            await self._async_finish_zone_builtin_locked(
                zone,
                attr,
                scene_key,
                before_standards,
                before_effects,
                apply=apply,
                only_if_active=False,
                newly_excluded=newly_excluded,
                context=context,
            )
            if (
                excluded_changed
                and attr != "smart_scenes"
                and not (apply and attr == "effects")
                and self._manager.zone_record(zone_id).active_key == scene_key
            ):
                self._manager.retrack_active_zone(zone)

    @callback
    def _global_settings_target(
        self,
        scene_key: str,
        settings: BuiltinSceneSettings,
    ) -> tuple[SceneAttr, dict[str, Any]]:
        """Validate global `(scene_key, settings)` pair and return `(attr, settings_map)`."""
        target = builtin_override_map(
            self._manager.global_overrides, scene_key, self._manager.palettes
        )
        if target is None or not isinstance(settings, SETTINGS_TYPE_BY_ATTR[target[0]]):
            raise KeyError(scene_key)
        return target

    @callback
    def _snapshot_builtins(
        self,
        attr: SceneAttr,
        scene_key: str,
        *,
        zones: Iterable[ZoneConfig] | None = None,
    ) -> tuple[dict[str, StandardScene], dict[str, EffectScene]]:
        """Snapshot resolved standard or effect definitions for `zones` (all zones if None)."""
        target_zones = self._manager.zones.values() if zones is None else zones
        if attr == "standard_scenes":
            raw_std = STANDARD_SCENES[scene_key]
            return (
                {
                    zone.zone_id: self._manager.zone_standard_scene(zone, raw_std)[0]
                    for zone in target_zones
                },
                {},
            )
        if attr == "effects":
            raw_eff = BUILTIN_EFFECT_SCENES[scene_key]
            return (
                {},
                {zone.zone_id: self._manager.zone_effect(zone, raw_eff) for zone in target_zones},
            )
        return {}, {}

    @callback
    def _forget_changed_standards(
        self, scene_key: str, before: Mapping[str, StandardScene]
    ) -> None:
        """Invalidate cached standard scenes for zones whose resolved state changed."""
        raw = STANDARD_SCENES[scene_key]
        for zid, prev in before.items():
            if (zone := self._manager.zones.get(zid)) is None:
                continue
            after, _ = self._manager.zone_standard_scene(zone, raw)
            if (prev.brightness, prev.mireds, prev.xy) != (
                after.brightness,
                after.mireds,
                after.xy,
            ):
                self._manager.cache.forget_scenes(zone.scene_group, [prev.scene_id], zone.ieee)

    @staticmethod
    def _effect_refresh_sig(effect: EffectScene) -> tuple[Any, ...]:
        """Return a comparable signature for an effect's resolved output."""
        return (
            effect.base,
            effect.brightness,
            HUE_EFFECTS[effect.base].default_speed if effect.speed is None else effect.speed,
            effect.xy,
            effect.mireds,
        )

    @staticmethod
    def _is_covered_effect_refresh(
        target_ieees: set[str],
        target_sig: tuple[Any, ...],
        refreshed: Sequence[tuple[tuple[Any, ...], set[str]]],
    ) -> bool:
        """Return whether an already-refreshed outer zone applied the same effect to all lamps."""
        return bool(target_ieees) and any(
            target_ieees <= ieees and target_sig == applied_sig for applied_sig, ieees in refreshed
        )

    async def _async_refresh_active_effects(
        self,
        running: Mapping[str, set[str]],
        resolve_effect: Callable[[ZoneConfig], EffectScene],
        previous_brightness: Callable[[str], float | None],
        *,
        apply_zone_id: str | None = None,
        newly_excluded_by_zone: Mapping[str, Collection[str]] | None = None,
        context: Context | None = None,
    ) -> None:
        """Refresh active effect rooms outermost-first; re-raise only for `apply_zone_id`."""
        refreshed: list[tuple[tuple[Any, ...], set[str]]] = []
        refreshed_zones: set[str] = set()
        for target_zone_id in sorted(running, key=lambda zid: len(running[zid]), reverse=True):
            if (zone := self._manager.zones.get(target_zone_id)) is None:
                continue
            target_ieees = running[target_zone_id]
            target_sig = self._effect_refresh_sig(resolve_effect(zone))
            newly_excluded = (
                newly_excluded_by_zone.get(target_zone_id, ()) if newly_excluded_by_zone else ()
            )
            if not newly_excluded and self._is_covered_effect_refresh(
                target_ieees, target_sig, refreshed
            ):
                refreshed_zones.add(target_zone_id)
                continue
            applied_sig = await self._async_refresh_one_effect_zone(
                target_zone_id,
                resolve_effect,
                previous_brightness(target_zone_id),
                only_if_active=True,
                reraise=target_zone_id == apply_zone_id,
                newly_excluded=newly_excluded,
                context=context,
            )
            if applied_sig is not None:
                refreshed.append((applied_sig, target_ieees))
                refreshed_zones.add(target_zone_id)
        if apply_zone_id is not None and apply_zone_id not in refreshed_zones:
            await self._async_refresh_one_effect_zone(
                apply_zone_id,
                resolve_effect,
                previous_brightness(apply_zone_id),
                only_if_active=False,
                reraise=True,
                newly_excluded=(
                    newly_excluded_by_zone.get(apply_zone_id, ()) if newly_excluded_by_zone else ()
                ),
                context=context,
            )

    async def _async_refresh_one_effect_zone(
        self,
        target_zone_id: str,
        resolve_effect: Callable[[ZoneConfig], EffectScene],
        prev_brightness: float | None,
        *,
        only_if_active: bool,
        reraise: bool,
        newly_excluded: Collection[str] = (),
        context: Context | None,
    ) -> tuple[Any, ...] | None:
        """Refresh a single effect zone under its lock; return the applied signature or None."""
        async with self._manager.zone_lock(target_zone_id):
            if self._manager.is_closed or (zone := self._manager.zones.get(target_zone_id)) is None:
                return None
            effect = resolve_effect(zone)
            try:
                await self._async_apply_updated_effect_locked(
                    zone,
                    effect,
                    only_if_active=only_if_active,
                    previous_brightness=prev_brightness,
                    newly_excluded=newly_excluded,
                    context=context,
                )
            except HomeAssistantError as err:
                if reraise:
                    raise
                _LOGGER.warning("Could not refresh effect on zone %s: %s", target_zone_id, err)
                return None
            return self._effect_refresh_sig(effect)

    async def _async_refresh_changed_effects(
        self,
        scene_key: str,
        before: Mapping[str, EffectScene],
        *,
        apply_zone_id: str | None = None,
        context: Context | None = None,
    ) -> None:
        """Refresh active rooms whose resolved built-in effect changed, outermost-first."""
        raw = BUILTIN_EFFECT_SCENES[scene_key]
        running = {
            zone.zone_id: self._manager.zone_ieees(zone)
            for zone in self._manager.zones.values()
            if self._manager.zone_record(zone.zone_id).active_key == scene_key
            and (prev := before.get(zone.zone_id)) is not None
            and effect_signature(self._manager.zone_effect(zone, raw)) != effect_signature(prev)
        }

        def _prev_brightness(zid: str) -> float | None:
            prev_effect = before.get(zid)
            return None if prev_effect is None else prev_effect.brightness

        await self._async_refresh_active_effects(
            running,
            lambda zone: self._manager.zone_effect(zone, raw),
            _prev_brightness,
            apply_zone_id=apply_zone_id,
            context=context,
        )

    async def _async_finish_builtin_change(
        self,
        attr: SceneAttr,
        scene_key: str,
        before_standards: Mapping[str, StandardScene],
        before_effects: Mapping[str, EffectScene],
        *,
        apply_zone_id: str | None = None,
        context: Context | None = None,
    ) -> None:
        """Invalidate caches, notify listeners, and live-refresh rooms after a global edit."""
        await self._async_finish_builtin_common(
            attr,
            scene_key,
            before_standards,
            persist=False,
            refresh_smart=lambda: self._async_refresh_smart_scene(scene_key),
        )
        if attr == "effects" and not self._manager.is_closed:
            await self._async_refresh_changed_effects(
                scene_key,
                before_effects,
                apply_zone_id=apply_zone_id,
                context=context,
            )

    async def async_reset_zone_scene(
        self,
        zone_id: str,
        scene_key: str,
        *,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """Clear per-room overrides for one built-in scene without adding it when absent."""
        async with self._manager.zone_lock(zone_id):
            if self._manager.is_closed:
                return
            zone = self._manager.zones.get(zone_id)
            if zone is None:
                raise KeyError(zone_id)
            target = builtin_settings_map(zone, scene_key, self._manager.palettes)
            if target is None:
                raise KeyError(scene_key)
            attr, settings_map = target
            before_standards, before_effects = self._snapshot_builtins(
                attr, scene_key, zones=(zone,)
            )
            removed_settings = settings_map.pop(scene_key, None) is not None
            removed_excluded = zone.scene_excluded_lamps.pop(scene_key, None) is not None
            if not removed_settings and not removed_excluded:
                return
            await self._async_finish_zone_builtin_locked(
                zone,
                attr,
                scene_key,
                before_standards,
                before_effects,
                apply=apply,
                only_if_active=True,
                context=context,
            )
            if (
                removed_excluded
                and attr != "smart_scenes"
                and not (apply and attr == "effects")
                and self._manager.zone_record(zone_id).active_key == scene_key
            ):
                self._manager.retrack_active_zone(zone)

    async def async_save_builtin_scene(
        self,
        scene_key: str,
        settings: BuiltinSceneSettings,
        *,
        zone_id: str | None = None,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """Save global (all-room) overrides for a built-in scene and refresh affected rooms."""
        if self._manager.is_closed:
            return
        attr, settings_map = self._global_settings_target(scene_key, settings)
        zone: ZoneConfig | None = None
        if zone_id is not None and (zone := self._manager.zones.get(zone_id)) is None:
            raise KeyError(zone_id)
        cleaned: BuiltinSceneSettings = (
            replace(settings, name=None) if settings.name is not None else settings
        )
        before_standards, before_effects = self._snapshot_builtins(attr, scene_key)
        if cleaned.is_default():
            settings_map.pop(scene_key, None)
        else:
            settings_map[scene_key] = cleaned
        if zone is not None:
            offered_changed = self._ensure_builtin_offered(zone, scene_key, attr)
            stripped_changed = strip_zone_non_name_override(zone, scene_key, attr)
            if offered_changed or stripped_changed:
                self._manager.persist_zones()
        await self._async_finish_builtin_change(
            attr,
            scene_key,
            before_standards,
            before_effects,
            apply_zone_id=zone_id if apply else None,
            context=context,
        )

    async def async_reset_builtin_scene(
        self,
        scene_key: str,
        *,
        zone_id: str | None = None,
        apply: bool = False,
        context: Context | None = None,
    ) -> None:
        """Clear global overrides for one built-in scene and refresh affected rooms."""
        if self._manager.is_closed:
            return
        target = builtin_override_map(
            self._manager.global_overrides, scene_key, self._manager.palettes
        )
        if target is None:
            raise KeyError(scene_key)
        if zone_id is not None and zone_id not in self._manager.zones:
            raise KeyError(zone_id)
        attr, settings_map = target
        if scene_key not in settings_map:
            return
        before_standards, before_effects = self._snapshot_builtins(attr, scene_key)
        settings_map.pop(scene_key, None)
        await self._async_finish_builtin_change(
            attr,
            scene_key,
            before_standards,
            before_effects,
            apply_zone_id=zone_id if apply else None,
            context=context,
        )

    async def async_reset_builtin_scenes(
        self,
        scene_keys: Sequence[str],
        *,
        context: Context | None = None,
    ) -> None:
        """Reset each specified built-in scene that currently has a global override."""
        for key in dict.fromkeys(scene_keys):
            if self._manager.has_global_scene_override(key):
                await self.async_reset_builtin_scene(key, context=context)

    async def async_save_custom_effect(
        self,
        zone_id: str,
        effect: EffectScene,
        *,
        add_to_zone: bool = False,
        excluded_ieees: Sequence[str] | None = None,
        context: Context | None = None,
    ) -> None:
        """Save a custom Hue effect, optionally offering it and refreshing the rooms running it."""
        previous_effect = self._manager.effects.get(effect.key)
        self._manager.effects[effect.key] = effect
        changed = self._offer_on_zones(zone_id, effect.key, add_to_zone=add_to_zone)
        zone = self._manager.zones.get(zone_id)
        before_excluded = zone.excluded_lamps_for(effect.key) if zone is not None else frozenset()
        excluded_changed = (
            self.set_scene_excluded_lamps(zone, effect.key, excluded_ieees)
            if zone is not None
            else False
        )
        newly_excluded = (
            zone.excluded_lamps_for(effect.key) - before_excluded
            if zone is not None
            else frozenset()
        )
        if changed or excluded_changed:
            self._manager.persist_zones()
        self._manager.library_updated()
        self._manager.dashboard_state.notify()
        if previous_effect is None:
            return
        running = {
            other.zone_id: self._manager.zone_ieees(other)
            for other in self._manager.zones.values()
            if self._manager.zone_record(other.zone_id).active_key == effect.key
        }
        await self._async_refresh_active_effects(
            running,
            lambda _zone: effect,
            lambda _zid: previous_effect.brightness,
            newly_excluded_by_zone={zone_id: newly_excluded} if newly_excluded else None,
            context=context,
        )

    @callback
    def async_delete_custom_effect(
        self, effect_key: str, *, context: Context | None = None
    ) -> None:
        """Remove a custom effect from all zones, active records, layouts and the library."""
        self._manager.effects.pop(effect_key, None)
        if self._withdraw_from_zones(
            self._manager.zones.values(), effect_key, attr="effects", context=context
        ):
            self._manager.persist_zones()
        self._manager.library_updated()
        self._manager.dashboard_state.notify()
