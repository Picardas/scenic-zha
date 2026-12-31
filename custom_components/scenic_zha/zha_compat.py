"""Compatibility adapter isolating Scenic-ZHA from private ZHA `Light` internals."""

from __future__ import annotations

import ast
import asyncio
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass
import functools
import inspect
import logging
import textwrap
from typing import Final

from homeassistant.components.light import ATTR_EFFECT_LIST
from homeassistant.core import HomeAssistant
from zha.application.platforms.light import Light
from zha.application.platforms.light.const import ColorMode

_LOGGER = logging.getLogger(__name__)

_TRANSITION_ATTRS: Final[tuple[str, ...]] = (
    "is_transitioning",
    "_transition_listener",
    "_tracked_handles",
    "_transition_brightness_buffer",
    "_transitioning_individual",
    "_state",
)
_TRANSITION_METHODS: Final[tuple[str, ...]] = (
    "_async_unsub_transition_listener",
    "async_transition_set_flag",
    "transition_off",
    "maybe_emit_state_changed_event",
)
_COLOR_ATTRS: Final[tuple[str, ...]] = ("_color_mode", "_xy_color", "_color_temp")
_CLASS_PROPERTIES: Final[tuple[str, ...]] = (
    "is_transitioning",
    "supported_color_modes",
    "min_mireds",
    "max_mireds",
)
_CLASS_METHODS: Final[tuple[str, ...]] = (
    "async_transition_set_flag",
    "transition_off",
    "_async_unsub_transition_listener",
    "maybe_emit_state_changed_event",
)
_PRIVATE_CLASS_ATTRS: Final[tuple[str, ...]] = (
    "_transition_listener",
    "_transition_brightness_buffer",
    "_transitioning_individual",
    "_tracked_handles",
    "_state",
    "_color_mode",
    "_xy_color",
    "_color_temp",
)
_HUE_NATIVE_EFFECT_NAMES: Final[frozenset[str]] = frozenset(
    {
        "candle",
        "fire",
        "fireplace",
        "glisten",
        "sparkle",
        "underwater",
        "cosmos",
        "sunbeam",
        "enchant",
        "prism",
        "opal",
    }
)


@dataclass(slots=True)
class _CompatState:
    """Tracks runtime degradation flags for private ZHA hooks."""

    transition_degraded: bool = False
    color_degraded: bool = False


_compat_state = _CompatState()
_compat_listeners: list[Callable[[], None]] = []


def transition_guard_degraded() -> bool:
    """Return whether ZHA transition-guard compatibility has degraded."""
    return _compat_state.transition_degraded


def color_cache_degraded() -> bool:
    """Return whether ZHA colour-cache compatibility has degraded."""
    return _compat_state.color_degraded


def add_compat_listener(cb: Callable[[], None]) -> Callable[[], None]:
    """Subscribe `cb` to compatibility degradation transitions; return idempotent unsubscribe."""
    _compat_listeners.append(cb)
    removed = False

    def _unsub() -> None:
        nonlocal removed
        if removed:
            return
        removed = True
        with suppress(ValueError):
            _compat_listeners.remove(cb)

    return _unsub


def _notify_compat_listeners() -> None:
    """Invoke registered compatibility listeners on a snapshot."""
    for listener in tuple(_compat_listeners):
        listener()


@functools.cache
def _warn_transition_changed() -> None:
    """Log once that ZHA changed transition internals and guards fell back gracefully."""
    _LOGGER.warning(
        "ZHA changed how lights track transitions: mid-fade suppression is disabled until "
        "Scenic-ZHA is updated"
    )


@functools.cache
def _warn_light_changed() -> None:
    """Log once that ZHA's lights no longer keep their colour where Scenic-ZHA sets it."""
    _LOGGER.warning(
        "ZHA changed how lights keep their colour: lights may show their old colour after a "
        "scene until Scenic-ZHA is updated"
    )


def _mark_transition_degraded() -> None:
    """Record transition-guard degradation and emit a single warning."""
    was_degraded = _compat_state.transition_degraded
    _compat_state.transition_degraded = True
    _warn_transition_changed()
    if not was_degraded:
        _notify_compat_listeners()


def _mark_color_degraded() -> None:
    """Record colour-cache degradation and emit a single warning."""
    was_degraded = _compat_state.color_degraded
    _compat_state.color_degraded = True
    _warn_light_changed()
    if not was_degraded:
        _notify_compat_listeners()


def reset_compat_state() -> None:
    """Reset runtime degradation flags and once-only warning caches (for tests)."""
    _compat_state.transition_degraded = False
    _compat_state.color_degraded = False
    _compat_listeners.clear()
    _warn_transition_changed.cache_clear()
    _warn_light_changed.cache_clear()


def supports_transition_guard(light: Light) -> bool:
    """Return whether `light` exposes all private ZHA transition attributes and methods."""
    return (
        all(hasattr(light, attr) for attr in _TRANSITION_ATTRS)
        and all(callable(getattr(light, method, None)) for method in _TRANSITION_METHODS)
        and isinstance(getattr(light, "_tracked_handles", None), list)
    )


def _cancel_transition_listener(light: Light) -> None:
    """Cancel any pending transition timer on `light` and drop it from ZHA's handle list."""
    old_handle = light._transition_listener  # noqa: SLF001
    light._async_unsub_transition_listener()  # noqa: SLF001
    if old_handle is not None:
        with suppress(ValueError):
            light._tracked_handles.remove(old_handle)  # noqa: SLF001


def begin_transition_guard(light: Light) -> bool:
    """Set ZHA's transition flag on `light`; return False and degrade cleanly if unsupported."""
    if not supports_transition_guard(light):
        _mark_transition_degraded()
        return False
    _cancel_transition_listener(light)
    light.async_transition_set_flag()
    return True


def end_transition_guard_if_unarmed(light: Light) -> None:
    """Finish a guarded transition if `light` is still transitioning with no armed timer."""
    if (
        supports_transition_guard(light)
        and light.is_transitioning
        and light._transition_listener is None  # noqa: SLF001
    ):
        finish_transition(light)


def clear_transition(light: Light) -> bool:
    """
    Clear an in-progress transition on `light` without flushing a stale brightness buffer.

    :return: False (and records degradation) when ZHA internals no longer match.
    """
    if not supports_transition_guard(light):
        _mark_transition_degraded()
        return False
    light._transition_brightness_buffer = None  # noqa: SLF001
    light.transition_off()  # type: ignore[no-untyped-call]
    light._transitioning_individual = False  # noqa: SLF001
    _cancel_transition_listener(light)
    return True


def finish_transition(light: Light, handle: asyncio.TimerHandle | None = None) -> None:
    """
    End a guarded transition on `light`, discarding non-zero buffered mid-fade brightness.

    Honours a buffered 0 (meaning the lamp reported `on_off = False` while guarded) so a light
    that actually turned off is not left optimistically on.
    """
    if not supports_transition_guard(light):
        _mark_transition_degraded()
        return
    buffered = light._transition_brightness_buffer  # noqa: SLF001
    clear_transition(light)
    if handle is not None:
        with suppress(ValueError):
            light._tracked_handles.remove(handle)  # noqa: SLF001
    if buffered == 0:
        light._state = False  # noqa: SLF001
        light.maybe_emit_state_changed_event()


def arm_transition(light: Light, duration: float) -> bool:
    """
    Arm a transition guard on `light` for `duration` seconds without flushing mid-fade levels.

    :return: False (and records degradation) when ZHA internals no longer match.
    """
    if not supports_transition_guard(light):
        _mark_transition_degraded()
        return False
    _cancel_transition_listener(light)
    light.async_transition_set_flag()
    handle: asyncio.TimerHandle | None = None

    def _on_complete() -> None:
        finish_transition(light, handle)

    handle = asyncio.get_running_loop().call_later(duration, _on_complete)
    light._transition_listener = handle  # noqa: SLF001
    light._tracked_handles.append(handle)  # noqa: SLF001
    return True


def assume_light_color(
    light: Light,
    *,
    xy: tuple[float, float] | None,
    mireds: int | None,
) -> bool:
    """
    Update ZHA's cached colour mode and value on `light`; return whether it changed.

    Degrades cleanly (logging once) if ZHA changes its private colour attributes.
    """
    supported = getattr(light, "supported_color_modes", None)
    if not isinstance(supported, set | frozenset):
        _mark_color_degraded()
        return False
    # ZHA's Light entity does not listen to Color cluster reports, and
    # restore_external_state_attributes leaves the inactive attribute set across mode switches.
    if xy is not None and ColorMode.XY in supported:
        return _set_light_color(light, ColorMode.XY, xy, None)
    if mireds is not None and ColorMode.COLOR_TEMP in supported:
        lo = getattr(light, "min_mireds", None)
        hi = getattr(light, "max_mireds", None)
        if lo and hi and lo <= hi:
            mireds = min(max(mireds, lo), hi)
        return _set_light_color(light, ColorMode.COLOR_TEMP, None, mireds)
    return False


def _set_light_color(
    light: Light, mode: ColorMode, xy: tuple[float, float] | None, mireds: int | None
) -> bool:
    """Set ZHA's private colour state of `light`; degrade cleanly if ZHA changed it."""
    if not all(hasattr(light, attr) for attr in _COLOR_ATTRS):
        _mark_color_degraded()
        return False
    light._color_mode, light._xy_color, light._color_temp = mode, xy, mireds  # noqa: SLF001
    return True


def emit_state_changed(light: Light) -> None:
    """Emit ZHA's state-changed event if supported; otherwise record colour degradation."""
    emit = getattr(light, "maybe_emit_state_changed_event", None)
    if callable(emit):
        emit()
    else:
        _mark_color_degraded()


def _assigned_self_attrs(cls: type[object]) -> set[str]:
    """Return `self.<attr>` names assigned in `cls`'s source, or empty set on inspection error."""
    try:
        source = textwrap.dedent(inspect.getsource(cls))
        tree = ast.parse(source)
    except OSError, TypeError, SyntaxError:
        return set()
    found: set[str] = set()

    def _collect(target: ast.expr) -> None:
        if (
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == "self"
        ):
            found.add(target.attr)
        elif isinstance(target, ast.Tuple | ast.List):
            for elt in target.elts:
                _collect(elt)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                _collect(target)
        elif isinstance(node, ast.AnnAssign):
            _collect(node.target)
    return found


@functools.cache
def probe_zha_class_compat() -> dict[str, bool]:
    """Inspect the installed ZHA `Light` class hierarchy for required hooks and attributes."""
    results: dict[str, bool] = {}
    for prop in _CLASS_PROPERTIES:
        results[f"light_has_{prop}"] = hasattr(Light, prop)
    for method in _CLASS_METHODS:
        results[f"light_has_{method}"] = callable(getattr(Light, method, None))
    assigned: set[str] = set()
    for cls in Light.__mro__:
        if cls is object:
            continue
        assigned.update(_assigned_self_attrs(cls))
    for attr in _PRIVATE_CLASS_ATTRS:
        results[f"light_assigns_{attr}"] = attr in assigned
    return results


def detect_native_hue_effects(hass: HomeAssistant, entity_ids: Iterable[str]) -> bool:
    """Return whether any lamp entity advertises Hue-native effects in `effect_list`."""
    for entity_id in entity_ids:
        state = hass.states.get(entity_id)
        if state is None:
            continue
        effect_list = state.attributes.get(ATTR_EFFECT_LIST)
        if not isinstance(effect_list, list | tuple | set | frozenset):
            continue
        for item in effect_list:
            if isinstance(item, str) and item.strip().casefold() in _HUE_NATIVE_EFFECT_NAMES:
                return True
    return False


def probe_zha_compat(
    hass: HomeAssistant,
    *,
    zha_ready: bool,
    lamp_entity_ids: Iterable[str] = (),
) -> dict[str, bool]:
    """Return privacy-safe ZHA compatibility probe results for diagnostics."""
    return {
        "gateway_proxy_available": zha_ready,
        "transition_guard_degraded": _compat_state.transition_degraded,
        "color_cache_degraded": _compat_state.color_degraded,
        "native_hue_effects_detected": detect_native_hue_effects(hass, lamp_entity_ids),
        **probe_zha_class_compat(),
    }
