"""Services of Scenic-ZHA."""

from __future__ import annotations

import math
import re
from typing import Any, Final

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_TRANSITION
from homeassistant.components.scene import DOMAIN as SCENE_DOMAIN
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, service
import probatio

from .const import (
    ATTR_BRIGHTNESS_SCALE,
    ATTR_COLOR_PRESET,
    ATTR_DYNAMIC,
    ATTR_LIGHTS,
    ATTR_SCENE,
    ATTR_SPEED,
    DOMAIN,
    EVENT_ROUTINE,
    SERVICE_ACTIVATE,
    SERVICE_ACTIVATE_SCENE,
    SERVICE_FIRE_ROUTINE_EVENT,
    SERVICE_REWRITE_SCENES,
)

_EVENT_TYPE_RE: Final = re.compile(r"[a-z0-9][a-z0-9_]{0,63}")
_RESERVED_EVENT_TYPES: Final = frozenset(
    {
        "state_changed",
        "call_service",
        "service_registered",
        "service_removed",
        "core_config_updated",
        "component_loaded",
        "time_changed",
        "zha_event",
        EVENT_ROUTINE,
    }
)
_RESERVED_EVENT_PREFIXES: Final = (
    "homeassistant_",
    "automation_",
    "script_",
    "entity_registry_",
    "device_registry_",
    "area_registry_",
    "floor_registry_",
    "label_registry_",
    "category_registry_",
    "config_entry_",
    "lovelace_",
    "themes_",
    "panels_",
    "user_",
    "persistent_notifications_",
    "system_log_",
    "repairs_",
    "recorder_",
    "logbook_",
)


def _validate_routine_event_type(raw: str) -> str:
    """Validate and normalize a custom routine bus event type."""
    event_type = raw.strip()
    if (
        not _EVENT_TYPE_RE.fullmatch(event_type)
        or event_type in _RESERVED_EVENT_TYPES
        or event_type.startswith(_RESERVED_EVENT_PREFIXES)
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_event_type",
            translation_placeholders={"event_type": raw},
        )
    return event_type


def _strict_int(value: object) -> int:
    """Return `value` as an int, accepting integral floats and rejecting bools and other floats."""
    if isinstance(value, bool):
        raise probatio.Invalid("expected an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    raise probatio.Invalid("expected an integer")


def _finite_float(value: object) -> float:
    """Return `value` as a finite float, rejecting bools, NaN, and Inf."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise probatio.Invalid("expected a finite number")
    try:
        parsed = float(value)
    except ValueError as err:
        raise probatio.Invalid("expected a finite number") from err
    if not math.isfinite(parsed):
        raise probatio.Invalid("expected a finite number")
    return parsed


_ACTIVATE_OVERRIDE_SCHEMA: Final[dict[Any, Any]] = {
    probatio.Optional(ATTR_SPEED): probatio.All(_finite_float, probatio.Range(min=0, max=1)),
    probatio.Optional(ATTR_BRIGHTNESS): probatio.All(_strict_int, probatio.Range(min=1, max=255)),
    probatio.Optional(ATTR_BRIGHTNESS_SCALE): probatio.All(
        _finite_float, probatio.Range(min=0.01, max=1.0)
    ),
    probatio.Optional(ATTR_TRANSITION): probatio.All(
        _finite_float, probatio.Range(min=0, max=6553)
    ),
    probatio.Optional(ATTR_DYNAMIC): cv.boolean,
    probatio.Optional(ATTR_COLOR_PRESET): probatio.All(_strict_int, probatio.Range(min=1, max=4)),
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register Scenic-ZHA entity and routine event services."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_ACTIVATE,
        entity_domain=SCENE_DOMAIN,
        schema=_ACTIVATE_OVERRIDE_SCHEMA,
        # the entry point of `scene.turn_on`, which records the activation
        func="_async_activate",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_ACTIVATE_SCENE,
        entity_domain=SELECT_DOMAIN,
        schema={
            probatio.Required(ATTR_SCENE): cv.string,
            probatio.Optional(ATTR_LIGHTS): cv.entity_ids,
            **_ACTIVATE_OVERRIDE_SCHEMA,
        },
        func="async_activate_scene",
    )
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        SERVICE_REWRITE_SCENES,
        entity_domain=SELECT_DOMAIN,
        schema=None,
        func="async_rewrite_scenes",
    )

    async def _async_fire_routine_event(call: ServiceCall) -> None:
        """Validate and fire a custom routine event on the Home Assistant bus."""
        event_type = _validate_routine_event_type(call.data["event_type"])
        event_data = dict(call.data.get("event_data", {}))
        hass.bus.async_fire(event_type, event_data, context=call.context)

    # Home Assistant only lets admins fire events; automations carry no user id and stay allowed
    service.async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_FIRE_ROUTINE_EVENT,
        _async_fire_routine_event,
        schema=probatio.Schema(
            {
                probatio.Required("event_type"): cv.string,
                probatio.Optional("event_data", default=dict): dict,
            }
        ),
    )
