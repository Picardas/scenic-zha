"""Event entity surfacing `zha_scenes_routine` lifecycle events in Home Assistant."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import PurePosixPath
from typing import Any, Final

from homeassistant.components.automation import blueprint_in_automation
from homeassistant.components.event import EventEntity
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ZhaScenesConfigEntry
from .const import DOMAIN, EVENT_ROUTINE

PARALLEL_UPDATES = 0

ROUTINE_EVENT_TYPES: Final[tuple[str, ...]] = (
    "at_sunset",
    "coming_home",
    "leaving_home",
    "goodnight_started",
    "goodnight_lights_off",
    "goodnight_finished",
    "wake_up_started",
    "wake_up_finished",
    "wake_up_cancelled",
    "away_started",
    "away_lights_off",
    "away_finished",
)

_PHASE_EVENT_TYPES: Final[dict[tuple[str, str], str]] = {
    ("leaving", "started"): "leaving_home",
    ("goodnight", "started"): "goodnight_started",
    ("goodnight", "lights_off"): "goodnight_lights_off",
    ("goodnight", "finished"): "goodnight_finished",
    ("wake_up", "started"): "wake_up_started",
    ("wake_up", "finished"): "wake_up_finished",
    ("wake_up", "cancelled"): "wake_up_cancelled",
    ("away", "started"): "away_started",
    ("away", "lights_off"): "away_lights_off",
    ("away", "finished"): "away_finished",
}


@callback
def resolve_routine_event_type(hass: HomeAssistant, data: Mapping[str, Any]) -> str | None:
    """Map a `zha_scenes_routine` bus event payload to a `RoutineEventEntity` event type."""
    routine = data.get("routine")
    phase = data.get("phase")
    if not isinstance(routine, str) or not isinstance(phase, str):
        return None
    if (routine, phase) == ("evening", "started"):
        reason = data.get("reason")
        source = data.get("source")
        if reason == "arrival" or (
            reason != "sunset"
            and isinstance(source, str)
            and (blueprint := blueprint_in_automation(hass, source)) is not None
            and PurePosixPath(blueprint).name == "coming_home.yaml"
        ):
            return "coming_home"
        return "at_sunset"
    return _PHASE_EVENT_TYPES.get((routine, phase))


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ZhaScenesConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the ZHA Scenes routine event entity."""
    async_add_entities([RoutineEventEntity()])


class RoutineEventEntity(EventEntity):
    """Event entity that translates `zha_scenes_routine` bus events into typed HA events."""

    _attr_has_entity_name = True
    _attr_translation_key = "routine"
    _attr_should_poll = False
    _attr_unique_id = f"{DOMAIN}_routine"
    _attr_device_info = DeviceInfo(
        entry_type=DeviceEntryType.SERVICE,
        identifiers={(DOMAIN, "service")},
        name="ZHA Scenes",
    )

    def __init__(self) -> None:
        """Initialize the routine event entity with its supported event types."""
        self._attr_event_types = list(ROUTINE_EVENT_TYPES)

    async def async_added_to_hass(self) -> None:
        """Restore the last routine event and listen for new bus events."""
        await super().async_added_to_hass()
        self.async_on_remove(self.hass.bus.async_listen(EVENT_ROUTINE, self._handle_routine_event))

    @callback
    def _handle_routine_event(self, event: Event) -> None:
        """Record a matching `zha_scenes_routine` bus event on the entity."""
        event_type = resolve_routine_event_type(self.hass, event.data)
        if event_type is None:
            return
        attrs: dict[str, Any] = {
            "routine": event.data["routine"],
            "phase": event.data["phase"],
        }
        if isinstance(reason := event.data.get("reason"), str) and reason:
            attrs["reason"] = reason
        if isinstance(source := event.data.get("source"), str) and source:
            attrs["source"] = source
        if isinstance(zones := event.data.get("zones"), list):
            attrs["zones"] = [zone for zone in zones if isinstance(zone, str)]
        self._trigger_event(event_type, attrs)
        self.async_write_ha_state()
