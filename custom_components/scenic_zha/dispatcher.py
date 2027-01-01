"""Low-level Zigbee and Home Assistant dispatch for palettes, effects, and static scenes."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import replace
from functools import partial
import logging
from typing import Any, Final

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_TRANSITION,
    ATTR_XY_COLOR,
    COLOR_MODES_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, SERVICE_TURN_ON, STATE_OFF
from homeassistant.core import Context, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.color import (
    color_temperature_kelvin_to_mired,
    color_temperature_mired_to_kelvin,
)

from .builtin import CT_SUPPORTED_EFFECTS, HUE_EFFECTS, STANDARD_SCENES
from .const import CONF_CORRECTIONS
from .engine import (
    SCENE_TRANSITION,
    ActivationOutcome,
    LampTarget,
    PaletteContent,
    SceneEngine,
    TransportError,
    assign_targets,
    corrected_mireds,
)
from .models import (
    EffectColorChip,
    EffectScene,
    HueEffect,
    Lamp,
    LampKind,
    LampState,
    Palette,
    PaletteSource,
    SceneKind,
    StandardScene,
    ZoneConfig,
    ZoneStateRecord,
)
from .preview import captured_content
from .protocol import (
    MAX_LEVEL,
    GradientSceneContent,
    SceneContent,
    StaticSceneContent,
    deciseconds,
    hue_effect_payload,
    level_from_percent,
    nearest_planckian_mireds,
    planckian_xy,
)
from .zigbee import ZhaSceneTransport, send_failed

_LOGGER = logging.getLogger(__name__)

# lowest brightness sent through `light.turn_on` (see `ha_brightness`)
MIN_LIGHT_TURN_ON_BRIGHTNESS: Final = 2
# cap concurrent `light.turn_on`/`turn_off` calls so previews and fallbacks do not flood ZHA
_MAX_CONCURRENT_TURN_ON: Final = 4
# palettes with fewer than two colours recall statically instead of animating
MIN_ANIMATED_COLORS: Final = 2


async def gather_per_lamp(
    lamps: Sequence[Lamp],
    coros: Iterable[Awaitable[Any]],
    error_message: str,
) -> tuple[list[Lamp], list[Lamp]]:
    """Run per-lamp awaits concurrently, re-raising BaseExceptions such as CancelledError."""
    results = await asyncio.gather(*coros, return_exceptions=True)
    ok: list[Lamp] = []
    failed: list[Lamp] = []
    for lamp, result in zip(lamps, results, strict=True):
        if isinstance(result, BaseException) and not isinstance(result, Exception):
            raise result
        if isinstance(result, Exception):
            _LOGGER.warning(error_message, lamp.entity_id, result)
            failed.append(lamp)
        else:
            ok.append(lamp)
    return ok, failed


def ha_brightness(level: int) -> int:
    """
    Return the brightness to send through `light.turn_on` for a ZCL level.

    Home Assistant sends brightness 1 as a Move to Level with On/Off, which shuts Hue LCA008
    lamps off; direct ZCL scene and level frames are not affected and keep level 1.

    :param level: Level 1..254.
    :return: The level, at least `MIN_LIGHT_TURN_ON_BRIGHTNESS`.
    """
    return max(MIN_LIGHT_TURN_ON_BRIGHTNESS, level)


def light_color_attrs(
    lamp: Lamp,
    *,
    xy: tuple[float, float] | None,
    mireds: int | None,
) -> dict[str, Any]:
    """Return Home Assistant `light.turn_on` colour or CT attributes suited to `lamp`."""
    if lamp.kind in (LampKind.ON_OFF, LampKind.PLAIN):
        return {}
    if lamp.kind is LampKind.COLOR_TEMP:
        resolved_mireds = (
            lamp.clamp_mireds(mireds)
            if mireds is not None
            else nearest_planckian_mireds(xy, lamp.min_mireds, lamp.max_mireds)
            if xy is not None
            else None
        )
        return (
            {ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(resolved_mireds)}
            if resolved_mireds is not None
            else {}
        )
    if xy is not None:
        return {ATTR_XY_COLOR: xy}
    if mireds is not None:
        if lamp.max_mireds is None:
            return {ATTR_XY_COLOR: planckian_xy(mireds)}
        return {
            ATTR_COLOR_TEMP_KELVIN: color_temperature_mired_to_kelvin(lamp.clamp_mireds(mireds))
        }
    return {}


def scale_level(level: int, scale: float) -> int:
    """Scale a Zigbee brightness level `1..MAX_LEVEL` by `scale`, clamped to `1..MAX_LEVEL`."""
    return max(1, min(MAX_LEVEL, round(level * scale)))


def dynamic_start_brightness(
    dynamic_lamps: Sequence[Lamp],
    targets: Mapping[str, LampTarget],
    brightness: int | None,
    brightness_scale: float | None,
) -> int | None:
    """Return the brightness override level for a dynamic palette start, if any."""
    if brightness is not None:
        return min(MAX_LEVEL, brightness)
    if brightness_scale is None:
        return None
    levels = [level_from_percent(targets[lamp.ieee].brightness) for lamp in dynamic_lamps]
    return scale_level(round(sum(levels) / len(levels)), brightness_scale)


def static_target_brightness(
    lamp: Lamp,
    target: LampTarget,
    brightness: int | None,
    brightness_scale: float | None,
) -> int | None:
    """Return the brightness override level for a static palette lamp, if any."""
    if brightness is not None:
        return brightness
    if brightness_scale is None:
        return None
    white = lamp.kind in (LampKind.COLOR_TEMP, LampKind.PLAIN)
    base_pct = (
        target.ct_brightness if white and target.ct_brightness is not None else target.brightness
    )
    return scale_level(level_from_percent(base_pct), brightness_scale)


def fade_poll_targets(
    lamps: Sequence[Lamp],
    outcome: ActivationOutcome,
    brightness: int | None,
    brightness_scale: float | None = None,
) -> list[tuple[Lamp, int]]:
    """Return dimmable ZLL lamps switched on by an activation with their target levels `1..254`."""
    override = None if brightness is None else min(MAX_LEVEL, brightness)
    targets: list[tuple[Lamp, int]] = []
    for lamp in lamps:
        if not lamp.zll or lamp.kind is LampKind.ON_OFF or lamp.entity_id in outcome.failed:
            continue
        if (static := outcome.static_contents.get(lamp.ieee)) is not None:
            if not static.on:
                continue
            level = static.level if override is None else override
            if override is None and brightness_scale is not None:
                level = scale_level(level, brightness_scale)
            targets.append((lamp, level))
        elif (target := outcome.targets.get(lamp.ieee)) is not None:
            if override is not None:
                level = override
            elif (
                lamp.kind in (LampKind.COLOR_TEMP, LampKind.PLAIN)
                and target.ct_brightness is not None
            ):
                level = level_from_percent(target.ct_brightness)
            else:
                level = level_from_percent(target.brightness)
            if override is None and brightness_scale is not None:
                level = scale_level(level, brightness_scale)
            targets.append((lamp, level))
    return targets


def kept_uniform_level(
    states: Sequence[State],
    record: ZoneStateRecord,
    expected_levels: Sequence[int],
) -> int | None:
    """Return a uniform manually dimmed level across `states`, or `record.brightness`."""
    if not states:
        return record.brightness
    levels: list[int] = []
    for state in states:
        level = state.attributes.get(ATTR_BRIGHTNESS)
        if not isinstance(level, int) or isinstance(level, bool):
            return record.brightness
        levels.append(level)
    if max(levels) - min(levels) > 1:
        return record.brightness
    if record.brightness is not None or any(
        abs(level - expected) > 1 for level, expected in zip(levels, expected_levels, strict=True)
    ):
        return max(1, min(MAX_LEVEL, levels[0]))
    return record.brightness


def lamp_state(lamp: Lamp, state: State) -> LampState:
    """Return the state a saved scene stores for a lamp, from its Home Assistant state."""
    if state.state == STATE_OFF:
        return LampState(on=False)
    if lamp.kind is LampKind.ON_OFF:
        return LampState(on=True)
    # a light can report no brightness or colour, like right after it rejoined
    brightness = state.attributes.get(ATTR_BRIGHTNESS)
    level = (
        max(1, min(MAX_LEVEL, int(brightness)))
        if isinstance(brightness, int | float)
        else MAX_LEVEL
    )
    color_mode = state.attributes.get(ATTR_COLOR_MODE)
    kelvin = state.attributes.get(ATTR_COLOR_TEMP_KELVIN)
    xy = state.attributes.get(ATTR_XY_COLOR)
    if color_mode == ColorMode.COLOR_TEMP and isinstance(kelvin, int | float) and kelvin > 0:
        return LampState(on=True, level=level, mireds=color_temperature_kelvin_to_mired(kelvin))
    if color_mode in COLOR_MODES_COLOR and isinstance(xy, list | tuple):
        return LampState(on=True, level=level, xy=tuple(xy))
    return LampState(on=True, level=level)


def runs_native_effect(lamp: Lamp, base: str) -> bool:
    """Return whether `lamp` runs Hue effect `base` natively over cluster `0xFC03`."""
    return lamp.hue_effects and (lamp.kind is LampKind.DYNAMIC or base in CT_SUPPORTED_EFFECTS)


def build_lamp_effect(
    base: str,
    *,
    xy: tuple[float, float] | None,
    mireds: int | None,
    brightness: float | None,
    speed: float | None,
) -> EffectScene:
    """Build a transient `EffectScene` for a single-lamp effect start."""
    base_effect = HUE_EFFECTS[base]
    chip = base_effect.chips[0]
    eff_xy, eff_mireds = (
        (xy, mireds) if xy is not None or mireds is not None else (chip.xy, chip.mireds)
    )
    return EffectScene(
        key=f"_lamp_effect:{base}",
        base=base,
        xy=eff_xy,
        mireds=eff_mireds,
        brightness=float(brightness) if brightness is not None else base_effect.default_brightness,
        speed=float(speed) if speed is not None else base_effect.default_speed,
        name=base,
        source=PaletteSource.CUSTOM,
    )


def effect_color_for_lamp(
    lamp: Lamp, chip: EffectColorChip
) -> tuple[tuple[float, float] | None, int | None]:
    """Return the `(xy, mireds)` pair suited to one lamp for an effect chip."""
    if lamp.kind is LampKind.DYNAMIC:
        if chip.xy is None and chip.mireds is not None and lamp.max_mireds is None:
            return planckian_xy(chip.mireds), None
        xy = chip.xy
        mireds = lamp.clamp_mireds(chip.mireds) if chip.mireds is not None else None
        return xy, mireds
    if lamp.kind is LampKind.COLOR_TEMP:
        return (None, lamp.clamp_mireds(chip.mireds)) if chip.mireds is not None else (None, None)
    return None, None


def effect_payload_for_lamp(
    lamp: Lamp,
    effect: HueEffect,
    chip: EffectColorChip,
    *,
    level: int,
    transition: int | None,
    speed: float | None,
) -> bytes:
    """Return the `0xFC03` effect payload suited to one lamp's colour capabilities."""
    xy, mireds = effect_color_for_lamp(lamp, chip)
    return hue_effect_payload(
        effect.effect_id,
        brightness=level,
        xy=xy,
        mireds=mireds,
        transition=transition,
        speed=speed,
    )


def scene_content(target: LampTarget, gradient: bool) -> PaletteContent:
    """Return what a dynamic lamp stores for its start state."""
    if gradient and len(target.gradient) >= MIN_ANIMATED_COLORS:
        return GradientSceneContent.from_gradient(target.gradient, target.brightness)
    return SceneContent.from_xy(target.xy, target.brightness)


class SceneDispatcher:
    """Dispatches scene recalls, dynamic palettes, Hue effects, and catch-ups to lamps."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        engine: SceneEngine,
        transport: ZhaSceneTransport,
        *,
        active_effect_lamps: dict[str, str],
        active_effect_bases: dict[str, str],
        palettes: Mapping[str, Palette],
        resolve_palette: Callable[[ZoneConfig | None, Palette], Palette],
        resolve_standard: Callable[[ZoneConfig | None, StandardScene], tuple[StandardScene, bool]],
        record_health: Callable[[Iterable[str], Iterable[str]], None],
        schedule_save: Callable[[], None],
        notify_playback: Callable[[], None],
    ) -> None:
        """Initialize the scene dispatcher sharing the manager's effect tracking dicts."""
        self.hass = hass
        self._entry = entry
        self._engine = engine
        self._transport = transport
        self.active_effect_lamps = active_effect_lamps
        self.active_effect_bases = active_effect_bases
        self._palettes = palettes
        self._resolve_palette = resolve_palette
        self._resolve_standard = resolve_standard
        self._record_health = record_health
        self._schedule_save = schedule_save
        self._notify_playback = notify_playback
        self._turn_on_sem = asyncio.Semaphore(_MAX_CONCURRENT_TURN_ON)

    async def _async_call_light(
        self,
        lamp: Lamp,
        service: str,
        data: dict[str, Any],
        context: Context | None,
        *,
        settle_transition: float | None = None,
        settle: bool = False,
    ) -> None:
        """Call a HA light service under the concurrency semaphore and optionally settle ZHA."""
        async with self._turn_on_sem:
            await self.hass.services.async_call(
                LIGHT_DOMAIN, service, data, blocking=True, context=context
            )
            if settle:
                self._transport.settle_transition(lamp, transition=settle_transition)

    async def async_stop_effect_lamps(self, zone_id: str, lamps: Sequence[Lamp]) -> None:
        """Stop any `0xFC03` Hue effects currently tracked for `lamps`."""
        to_stop = [lamp for lamp in lamps if lamp.ieee in self.active_effect_lamps]
        if not to_stop:
            return
        await self._engine.async_stop_effect(zone_id, to_stop)
        for lamp in to_stop:
            self.active_effect_lamps.pop(lamp.ieee, None)
            self.active_effect_bases.pop(lamp.ieee, None)
        self._schedule_save()
        self._notify_playback()

    async def async_send_catchup(
        self,
        zone: ZoneConfig,
        key: str,
        kind: SceneKind,
        lamp: Lamp,
        all_lamps: Sequence[Lamp],
        *,
        brightness: int | None,
        transition: float,
        context: Context,
    ) -> None:
        """Send catch-up commands for one re-powered lamp under the caller's tracker flight."""
        level = None if brightness is None else min(MAX_LEVEL, brightness)
        fade = deciseconds(transition)
        try:
            if kind is SceneKind.PALETTE:
                palette = self._resolve_palette(zone, self._palettes[key])
                targets = assign_targets(all_lamps, zone.clusters, palette)
                target = targets[lamp.ieee]
                if lamp.kind is LampKind.DYNAMIC:
                    gradient_lamps = await self._engine.async_gradient_lamps([lamp])
                    is_gradient = lamp.ieee in gradient_lamps
                    content = scene_content(target, is_gradient)
                    failed = await self._engine.async_start(
                        zone,
                        palette,
                        [(lamp, content)],
                        speed=0.0,
                        brightness=level,
                        transition=fade,
                        dynamic=False,
                        groupcast=False,
                        evict=False,
                    )
                    if failed:
                        if is_gradient:
                            target = replace(target, xy=target.gradient[0])
                        await self.async_turn_on(lamp, target, brightness, transition, context)
                else:
                    await self.async_turn_on(lamp, target, brightness, transition, context)
            else:
                recall = self.static_contents(zone, [lamp], key)
                if recall is None or not recall[1]:
                    return
                scene_id, contents = recall
                _, static_content = contents[0]
                if await self._engine.async_recall(
                    zone,
                    scene_id,
                    [(lamp, static_content)],
                    partial(self.async_set_lamp, context=context),
                    brightness=level,
                    transition=fade,
                    groupcast=False,
                ):
                    err = TransportError(f"could not set {lamp.entity_id}")
                    raise send_failed(err) from err
        except TransportError as err:
            raise send_failed(err) from err

    async def async_turn_on(
        self,
        lamp: Lamp,
        target: LampTarget,
        brightness: int | None,
        transition: float | None,
        context: Context | None,
    ) -> None:
        """Set a lamp that does not animate to its start state."""
        if lamp.kind is LampKind.ON_OFF:
            await self._async_call_light(
                lamp, SERVICE_TURN_ON, {ATTR_ENTITY_ID: lamp.entity_id}, context
            )
            return
        white = lamp.kind in (LampKind.COLOR_TEMP, LampKind.PLAIN)
        if brightness is not None:
            level = brightness
        elif white and target.ct_brightness is not None:
            # lamps without colour show the palette's white at its own brightness
            level = level_from_percent(target.ct_brightness)
        else:
            level = level_from_percent(target.brightness)
        fade_s = SCENE_TRANSITION / 10 if transition is None else transition
        data: dict[str, Any] = {
            ATTR_ENTITY_ID: lamp.entity_id,
            ATTR_BRIGHTNESS: ha_brightness(level),
            ATTR_TRANSITION: fade_s,
        }
        data.update(light_color_attrs(lamp, xy=target.xy, mireds=target.mirek or None))
        await self._async_call_light(
            lamp, SERVICE_TURN_ON, data, context, settle_transition=fade_s, settle=True
        )

    async def async_turn_off_lamps(
        self,
        lamps: Sequence[Lamp],
        *,
        transition: float | None = None,
        context: Context | None = None,
    ) -> tuple[list[Lamp], list[Lamp]]:
        """Switch off `lamps` best-effort via Home Assistant, returning `(ok, failed)`."""
        if not lamps:
            return [], []

        def _turn_off_data(lamp: Lamp) -> dict[str, Any]:
            data: dict[str, Any] = {ATTR_ENTITY_ID: lamp.entity_id}
            if (
                transition is not None
                and lamp.kind is not LampKind.ON_OFF
                and (
                    (state := self.hass.states.get(lamp.entity_id)) is None
                    or state.state != STATE_OFF
                )
            ):
                data[ATTR_TRANSITION] = transition
            return data

        return await gather_per_lamp(
            lamps,
            (
                self._async_call_light(lamp, SERVICE_TURN_OFF, _turn_off_data(lamp), context)
                for lamp in lamps
            ),
            "Could not switch off %s: %s",
        )

    async def async_recall_static(
        self,
        zone: ZoneConfig,
        lamps: list[Lamp],
        key: str,
        *,
        brightness: int | None,
        brightness_scale: float | None = None,
        transition: float | None,
        context: Context,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Recall a standard or saved scene on the lamps of a zone.

        :param only: When set, recall it on these lamps only; the outcome still covers all `lamps`.

        :raises TransportError: The recall could not be sent.
        """
        recall = self.static_contents(zone, lamps, key)
        assert recall is not None
        scene_id, contents = recall
        included = {lamp for lamp, _ in contents}
        target_contents = (
            contents if only is None else [(lamp, c) for lamp, c in contents if lamp in only]
        )
        set_lamp = partial(self.async_set_lamp, context=context)
        fade = None if transition is None else deciseconds(transition)
        absent = [lamp for lamp in lamps if lamp not in included]
        scaled: int | None = None
        lamp_brightness: dict[str, int] | None = None
        if brightness is None and brightness_scale is not None:
            dimmable_levels = {
                c.level for lamp, c in target_contents if lamp.kind is not LampKind.ON_OFF and c.on
            }
            if len(dimmable_levels) > 1:
                lamp_brightness = {
                    lamp.ieee: scale_level(content.level, brightness_scale)
                    for lamp, content in target_contents
                    if lamp.kind is not LampKind.ON_OFF and content.on
                }
            else:
                scaled = (
                    scale_level(next(iter(dimmable_levels)), brightness_scale)
                    if dimmable_levels
                    else None
                )
        else:
            scaled = None if brightness is None else min(MAX_LEVEL, brightness)
        failed = await self._engine.async_recall(
            zone,
            scene_id,
            target_contents,
            set_lamp,
            brightness=scaled,
            lamp_brightness=lamp_brightness,
            transition=fade,
            groupcast=groupcast,
            absent=absent,
        )
        failed_ieees = {lamp.ieee for lamp in failed}
        ok_ieees = (
            [lamp.ieee for lamp, _ in target_contents if lamp.ieee not in failed_ieees]
            if zone.group_id is None or not groupcast
            else ()
        )
        self._record_health(failed_ieees, ok_ieees)
        failed_entities = frozenset(lamp.entity_id for lamp in failed)
        return ActivationOutcome(
            static_contents={
                lamp.ieee: content for lamp, content in contents if lamp.ieee not in failed_ieees
            },
            failed=failed_entities,
            unreached=failed_entities,
        )

    async def async_start_palette(
        self,
        zone: ZoneConfig,
        lamps: list[Lamp],
        palette: Palette,
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None = None,
        transition: float | None,
        dynamic: bool = True,
        context: Context,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Start a palette on the lamps of a zone.

        :param only: When set, send only to these lamps and skip the others (so off lamps stay
            off), still assigning start colours from all `lamps`.
        :param groupcast: Whether to groupcast to the zone's group when it has one.
        :raises TransportError: The start could not be sent.
        """
        targets = assign_targets(lamps, zone.clusters, palette)
        send = lamps if only is None else [lamp for lamp in lamps if lamp in only]
        dynamic_lamps = [lamp for lamp in send if lamp.kind is LampKind.DYNAMIC]
        non_dynamic = [lamp for lamp in send if lamp.kind is not LampKind.DYNAMIC]
        failed, gradient_lamps, dynamic_error = await self._async_start_dynamic_lamps(
            zone,
            palette,
            dynamic_lamps,
            targets,
            speed=speed,
            brightness=brightness,
            brightness_scale=brightness_scale,
            transition=transition,
            dynamic=dynamic,
            groupcast=groupcast,
            allow_failure=bool(non_dynamic),
        )
        dynamic_unreached = (
            frozenset(lamp.entity_id for lamp in dynamic_lamps)
            if dynamic_error is not None
            else frozenset()
        )
        dynamic_failed_ieees = (
            frozenset(lamp.ieee for lamp in dynamic_lamps)
            if dynamic_error is not None
            else frozenset()
        )
        # lamps that could not store the scene still get their start colour, gradient lamps
        # the first point of their gradient
        for lamp in failed:
            if lamp.ieee in gradient_lamps:
                target = targets[lamp.ieee]
                targets[lamp.ieee] = replace(target, xy=target.gradient[0])
        static = non_dynamic + failed
        turn_on_ok, turn_on_failed_lamps = await gather_per_lamp(
            static,
            (
                self.async_turn_on(
                    lamp,
                    targets[lamp.ieee],
                    static_target_brightness(
                        lamp, targets[lamp.ieee], brightness, brightness_scale
                    ),
                    transition,
                    context,
                )
                for lamp in static
            ),
            "Could not set %s to its start state: %s",
        )
        ok_ieees = [lamp.ieee for lamp in turn_on_ok]
        turn_on_failed_set = {lamp.entity_id for lamp in turn_on_failed_lamps}
        turn_on_failed_ieees = [lamp.ieee for lamp in turn_on_failed_lamps]
        if dynamic_error is None and (zone.group_id is None or not groupcast):
            ok_ieees.extend(lamp.ieee for lamp in dynamic_lamps if lamp not in failed)
        self._record_health((*dynamic_failed_ieees, *turn_on_failed_ieees), ok_ieees)
        turn_on_failed = frozenset(turn_on_failed_set)
        if dynamic_error is not None and len(turn_on_failed) == len(non_dynamic):
            raise dynamic_error
        return ActivationOutcome(
            targets=targets,
            animating=(
                frozenset(
                    lamp.entity_id
                    for lamp in dynamic_lamps
                    if lamp not in failed and lamp.entity_id not in dynamic_unreached
                )
                if dynamic
                else frozenset()
            ),
            failed=frozenset(lamp.entity_id for lamp in failed)
            | turn_on_failed
            | dynamic_unreached,
            unreached=turn_on_failed | dynamic_unreached,
        )

    async def _async_start_dynamic_lamps(
        self,
        zone: ZoneConfig,
        palette: Palette,
        dynamic_lamps: list[Lamp],
        targets: Mapping[str, LampTarget],
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None,
        transition: float | None,
        dynamic: bool,
        groupcast: bool,
        allow_failure: bool,
    ) -> tuple[list[Lamp], set[str], TransportError | None]:
        """Dispatch dynamic palette lamps, optionally deferring unicast errors to siblings."""
        if not dynamic_lamps:
            return [], set(), None
        gradient_lamps = await self._engine.async_gradient_lamps(dynamic_lamps)
        contents = [
            (lamp, scene_content(targets[lamp.ieee], lamp.ieee in gradient_lamps))
            for lamp in dynamic_lamps
        ]
        dyn_brightness = dynamic_start_brightness(
            dynamic_lamps, targets, brightness, brightness_scale
        )
        try:
            failed = await self._engine.async_start(
                zone,
                palette,
                contents,
                speed=palette.speed if speed is None else speed,
                brightness=dyn_brightness,
                transition=None if transition is None else deciseconds(transition),
                dynamic=dynamic,
                groupcast=groupcast,
            )
        except TransportError as err:
            if (groupcast and zone.group_id is not None) or not allow_failure:
                if zone.group_id is None or not groupcast:
                    self._record_health((lamp.ieee for lamp in dynamic_lamps), ())
                raise
            return [], gradient_lamps, err
        return failed, gradient_lamps, None

    async def async_start_effect(
        self,
        zone: ZoneConfig,
        lamps: list[Lamp],
        effect: EffectScene,
        *,
        speed: float | None,
        brightness: int | None,
        brightness_scale: float | None = None,
        transition: float | None,
        color_preset: int | None,
        context: Context,
        only: Sequence[Lamp] | None = None,
        groupcast: bool = True,
    ) -> ActivationOutcome:
        """
        Start a native Hue effect on the lamps of a zone.

        :param only: When set, send only to these lamps while keeping the outcome across `lamps`.
        :raises TransportError: The effect command could not be sent.
        """
        base_effect = HUE_EFFECTS[effect.base]
        effective_speed = (
            (base_effect.default_speed if effect.speed is None else effect.speed)
            if speed is None
            else speed
        )
        chip = (
            base_effect.chips[color_preset - 1]
            if color_preset is not None
            else EffectColorChip(xy=effect.xy, mireds=effect.mireds)
        )
        base_level = level_from_percent(effect.brightness)
        if brightness is not None:
            level = max(1, min(MAX_LEVEL, brightness))
        elif brightness_scale is not None:
            level = scale_level(base_level, brightness_scale)
        else:
            level = base_level
        transition_tenths = None if transition is None else deciseconds(transition)
        send = lamps if only is None else [lamp for lamp in lamps if lamp in only]
        effect_lamps = [lamp for lamp in send if runs_native_effect(lamp, effect.base)]
        fallback_lamps = [lamp for lamp in send if not runs_native_effect(lamp, effect.base)]
        effect_groupcast = groupcast and not any(lamp.hue_effects for lamp in fallback_lamps)
        failed, effect_error = await self._async_start_native_effects(
            zone,
            effect_lamps,
            effect,
            chip,
            level=level,
            transition_tenths=transition_tenths,
            speed=effective_speed,
            groupcast=effect_groupcast,
            allow_failure=bool(fallback_lamps),
        )
        failed_ieees = {lamp.ieee for lamp in failed}
        fallback_ok, fallback_failed = await gather_per_lamp(
            fallback_lamps,
            (
                self._async_turn_on_effect_fallback(lamp, chip, level, transition, context)
                for lamp in fallback_lamps
            ),
            "Could not set %s for effect: %s",
        )
        fallback_ok_ieees = [lamp.ieee for lamp in fallback_ok]
        fallback_failed_ieees = {lamp.ieee for lamp in fallback_failed}
        fallback_failed_entities = {lamp.entity_id for lamp in fallback_failed}
        if zone.group_id is None or not effect_groupcast:
            fallback_ok_ieees.extend(
                lamp.ieee for lamp in effect_lamps if lamp.ieee not in failed_ieees
            )
        self._record_health((*failed_ieees, *fallback_failed_ieees), fallback_ok_ieees)
        if effect_error is not None and len(fallback_failed_entities) == len(fallback_lamps):
            raise effect_error
        all_failed_ieees = failed_ieees | fallback_failed_ieees
        all_failed_entities = frozenset(lamp.entity_id for lamp in failed) | frozenset(
            fallback_failed_entities
        )
        return ActivationOutcome(
            static_contents={
                lamp.ieee: StaticSceneContent(
                    MAX_LEVEL if lamp.kind is LampKind.ON_OFF else level,
                    chip.mireds,
                    xy=chip.xy,
                )
                for lamp in lamps
                if lamp.ieee not in all_failed_ieees
            },
            animating=frozenset(
                lamp.entity_id for lamp in effect_lamps if lamp.ieee not in failed_ieees
            ),
            failed=all_failed_entities,
            unreached=all_failed_entities,
        )

    async def _async_start_native_effects(
        self,
        zone: ZoneConfig,
        effect_lamps: list[Lamp],
        effect: EffectScene,
        chip: EffectColorChip,
        *,
        level: int,
        transition_tenths: int | None,
        speed: float,
        groupcast: bool,
        allow_failure: bool,
    ) -> tuple[list[Lamp], TransportError | None]:
        """Dispatch native Hue effects, optionally deferring transport errors to fallbacks."""
        if not effect_lamps:
            return [], None
        base_effect = HUE_EFFECTS[effect.base]
        payloads = [
            (
                lamp,
                effect_payload_for_lamp(
                    lamp,
                    base_effect,
                    chip,
                    level=level,
                    transition=transition_tenths,
                    speed=speed,
                ),
            )
            for lamp in effect_lamps
        ]
        assume_levels = {lamp.ieee: level for lamp in effect_lamps}
        assume_colors = {lamp.ieee: effect_color_for_lamp(lamp, chip) for lamp in effect_lamps}
        try:
            failed = await self._engine.async_start_effect(
                zone,
                payloads,
                assume_levels,
                assume_colors=assume_colors,
                transition=transition_tenths,
                # Caller disables groupcast when skipped Hue-effect lamps share the group.
                groupcast=groupcast,
            )
        except TransportError as err:
            if not allow_failure:
                if zone.group_id is None or not groupcast:
                    self._record_health((lamp.ieee for lamp in effect_lamps), ())
                raise
            return list(effect_lamps), err
        failed_ieees = {lamp.ieee for lamp in failed}
        for lamp in effect_lamps:
            if lamp.ieee not in failed_ieees:
                self.active_effect_lamps[lamp.ieee] = zone.zone_id
                self.active_effect_bases[lamp.ieee] = effect.base
        self._schedule_save()
        return failed, None

    async def _async_turn_on_effect_fallback(
        self,
        lamp: Lamp,
        chip: EffectColorChip,
        level: int,
        transition: float | None,
        context: Context | None,
    ) -> None:
        """Set a lamp that does not run an effect natively to a static chip approximation."""
        data: dict[str, Any] = {ATTR_ENTITY_ID: lamp.entity_id}
        is_dimmable = lamp.kind is not LampKind.ON_OFF
        if is_dimmable:
            data[ATTR_BRIGHTNESS] = ha_brightness(level)
            data.update(
                light_color_attrs(
                    lamp,
                    xy=chip.xy,
                    mireds=None if chip.xy is not None else chip.mireds,
                )
            )
            if transition is not None:
                data[ATTR_TRANSITION] = transition
        await self._async_call_light(
            lamp, SERVICE_TURN_ON, data, context, settle_transition=transition, settle=is_dimmable
        )

    async def async_set_lamp(
        self,
        lamp: Lamp,
        content: StaticSceneContent,
        transition: int,
        *,
        context: Context | None,
    ) -> bool:
        """
        Set a lamp to a scene state through Home Assistant; return whether it worked.

        A lamp that is off in the scene is switched off; an on/off light is switched on at the
        full level and off otherwise.
        """
        service = SERVICE_TURN_ON
        data: dict[str, Any] = {ATTR_ENTITY_ID: lamp.entity_id}
        fade_s: float | None = None
        if not content.on:
            service = SERVICE_TURN_OFF
        elif lamp.kind is LampKind.ON_OFF:
            if content.level < MAX_LEVEL:
                service = SERVICE_TURN_OFF
        else:
            fade_s = transition / 10
            data[ATTR_BRIGHTNESS] = ha_brightness(content.level)
            data[ATTR_TRANSITION] = fade_s
            data.update(
                light_color_attrs(
                    lamp,
                    xy=content.xy,
                    mireds=None if content.xy is not None else content.mireds,
                )
            )
        try:
            await self._async_call_light(
                lamp,
                service,
                data,
                context,
                settle_transition=fade_s,
                settle=fade_s is not None,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Could not set %s to the scene: %s", lamp.entity_id, err)
            return False
        return True

    @callback
    def static_contents(
        self, zone: ZoneConfig, lamps: list[Lamp], key: str
    ) -> tuple[int, list[tuple[Lamp, StaticSceneContent]]] | None:
        """
        Return the scene id and the lamps' contents of a standard or saved scene.

        :return: None for a palette or Hue effect.
        """
        if (scene := STANDARD_SCENES.get(key)) is not None:
            resolved, ct_overridden = self._resolve_standard(zone, scene)
            return resolved.scene_id, [
                (lamp, self.standard_content(lamp, resolved, ct_overridden=ct_overridden))
                for lamp in lamps
            ]
        for captured in zone.captured_scenes:
            if captured.key == key:
                # lamps without a saved state are left alone
                return captured.scene_id, [
                    (lamp, captured_content(captured.lamps[lamp.ieee]))
                    for lamp in lamps
                    if lamp.ieee in captured.lamps
                ]
        return None

    @callback
    def standard_content(
        self, lamp: Lamp, scene: StandardScene, *, ct_overridden: bool = False
    ) -> StaticSceneContent:
        """Return what a lamp stores for a standard scene, as xy or corrected mired."""
        level = level_from_percent(scene.brightness)
        if lamp.kind in (LampKind.PLAIN, LampKind.ON_OFF):
            return StaticSceneContent(level, mireds=None)
        if scene.xy is not None and lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
            return StaticSceneContent(level, mireds=None, xy=scene.xy)
        if lamp.max_mireds is None and lamp.kind in (LampKind.DYNAMIC, LampKind.COLOR):
            return StaticSceneContent(level, mireds=None, xy=planckian_xy(scene.mireds))
        mireds = None
        if lamp.max_mireds is not None:
            mireds = scene.mireds
            if (
                not ct_overridden
                and (kelvin := self._entry.options.get(CONF_CORRECTIONS, {}).get(lamp.ieee))
                is not None
            ):
                mireds = corrected_mireds(mireds, lamp.max_mireds, 1_000_000 / kelvin)
            mireds = lamp.clamp_mireds(mireds)
        return StaticSceneContent(level, mireds)
