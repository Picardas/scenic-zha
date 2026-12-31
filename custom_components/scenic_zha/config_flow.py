"""Config and options flow for Scenic-ZHA."""

from __future__ import annotations

from collections.abc import Iterable
import math
from typing import TYPE_CHECKING, Any, Final

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    LabelSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
)
import probatio

from .const import (
    CONF_AUTOMATIONS_LABEL,
    CONF_CORRECTIONS,
    CONF_DEFAULT_SCENES,
    CONF_RECOLOUR_LIGHT_CARDS,
    CONF_REDIRECT_OVERVIEW_LIGHTS,
    CONF_SCENE_IMAGES_PATH,
    CONF_ZONES,
    DOMAIN,
    LEGACY_DOMAIN,
)
from .dashboard import async_dashboard_path
from .dashboard_store import normalize_scene_images_path
from .engine import CORRECTION_PIVOT
from .models import DEFAULT_ZONE_SCENES, Lamp, ZoneConfig
from .protocol import DEFAULT_MAX_MIREDS
from .routines import display_name
from .zigbee import async_color_temperature_lights, async_zha_ready

if TYPE_CHECKING:
    from .manager import ScenicZhaManager

CONF_LIGHT: Final = "light"
CONF_LIGHTS: Final = "lights"
CONF_ROOM: Final = "room"
CONF_SCENES: Final = "scenes"
CONF_WARMEST_WHITE: Final = "warmest_white"

MIN_CLUSTER_LIGHTS: Final = 2


class ScenicZhaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the integration; rooms come from ZHA."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm the setup."""
        if self.hass.config_entries.async_entries(LEGACY_DOMAIN):
            return self.async_abort(reason="zha_scenes_present")
        if not async_zha_ready(self.hass):
            return self.async_abort(reason="zha_not_ready")
        if user_input is not None:
            return self.async_create_entry(title="Scenic-ZHA", data={}, options={CONF_ZONES: []})
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return ScenicZhaOptionsFlow()


def _warmest_white_bounds(lamp: Lamp) -> tuple[int, int] | None:
    """Return the valid (min_k, max_k) whole Kelvin bounds for correcting a lamp, or None."""
    if lamp.max_mireds is None:
        return None
    ceiling = min(lamp.max_mireds, DEFAULT_MAX_MIREDS)
    if ceiling <= CORRECTION_PIVOT:
        return None
    min_k = math.floor(1_000_000 / ceiling) + 1
    max_k = math.ceil(1_000_000 / CORRECTION_PIVOT) - 1
    if min_k > max_k:
        return None
    return min_k, max_k


class ScenicZhaOptionsFlow(OptionsFlow):
    """
    Configure Scenic-ZHA options and maintenance actions.

    Covers default scenes, global built-in override resets, matched lights, light corrections,
    Home Assistant UI options, and adding the dashboard.
    """

    def __init__(self) -> None:
        """Initialize the flow."""
        self._zone_id: str | None = None
        self._lamp: Lamp | None = None

    @callback
    def _loaded_manager(self) -> ScenicZhaManager | None:
        """Return the running manager, or None when the integration is not loaded."""
        if (
            self.config_entry.state is not ConfigEntryState.LOADED
            or self.config_entry.runtime_data is None
        ):
            return None
        manager: ScenicZhaManager = self.config_entry.runtime_data
        return manager

    @callback
    def _merged_options(self, **changes: object) -> dict[str, Any]:
        """Return current options merged with `changes`; None removes a key."""
        options = dict(self.config_entry.options)
        for key, value in changes.items():
            if value is None:
                options.pop(key, None)
            else:
                options[key] = value
        return options

    @callback
    def _update_options(self, **changes: object) -> None:
        """Save changes on top of the current options; None removes a key."""
        self.hass.config_entries.async_update_entry(
            self.config_entry, options=self._merged_options(**changes)
        )

    @callback
    def _zone_name(self, manager: ScenicZhaManager, zone: ZoneConfig) -> str:
        """Return the name the dashboard shows for a room."""
        entity_id = manager.zone_light_entity_id(zone)
        return (
            zone.zone_id
            if entity_id is None
            else display_name(self.hass, entity_id, include_device=True)
        )

    @callback
    def _zone_lamps(self, manager: ScenicZhaManager, zone: ZoneConfig) -> list[Lamp]:
        """Return a room's lamps; none when ZHA no longer has its group or light."""
        try:
            return manager.zone_lamps(zone, include_unavailable=True)
        except HomeAssistantError:
            return []

    @callback
    def _room_options(
        self, manager: ScenicZhaManager, zones: Iterable[ZoneConfig]
    ) -> list[SelectOptionDict]:
        """Return rooms as selector options, sorted by name."""
        options = [
            SelectOptionDict(value=z.zone_id, label=self._zone_name(manager, z)) for z in zones
        ]
        return sorted(options, key=lambda option: option["label"].casefold())

    def _room_form(
        self, manager: ScenicZhaManager, step_id: str, zones: Iterable[ZoneConfig]
    ) -> ConfigFlowResult:
        """Show the room dropdown."""
        schema = probatio.Schema(
            {
                probatio.Required(CONF_ROOM): SelectSelector(
                    SelectSelectorConfig(options=self._room_options(manager, zones))
                )
            }
        )
        return self.async_show_form(step_id=step_id, data_schema=schema)

    @callback
    def _scene_selector(self, manager: ScenicZhaManager) -> SelectSelector:
        """Return a multi-select selector of all shared library scenes."""
        options = [
            SelectOptionDict(value=key, label=label)
            for _, key, label in manager.available_scene_options()
        ]
        return SelectSelector(SelectSelectorConfig(options=options, multiple=True))

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show what can be changed."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        menu = ["default_scenes", "matched_lights", "light_correction", "home_assistant"]
        if manager.dashboard_added and await async_dashboard_path(self.hass) is None:
            menu.append("add_dashboard")
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the default scenes menu."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        menu = ["edit_default_scenes", "reset_room", "reset_default_scenes"]
        if manager.global_builtin_override_keys():
            menu.append("reset_builtin_overrides")
        menu.append("init")
        return self.async_show_menu(step_id="default_scenes", menu_options=menu)

    async def async_step_reset_builtin_overrides(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose global built-in scene overrides to reset back to built-in defaults."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        override_keys = manager.global_builtin_override_keys()
        if not override_keys:
            return await self.async_step_default_scenes()
        if user_input is not None:
            selected = [key for key in user_input[CONF_SCENES] if key in override_keys]
            if selected:
                await manager.async_reset_builtin_scenes(selected)
            return await self.async_step_default_scenes()
        options = [
            SelectOptionDict(value=key, label=manager.scene_label(None, key) or key)
            for key in override_keys
        ]
        schema = probatio.Schema(
            {
                probatio.Optional(CONF_SCENES, default=list): SelectSelector(
                    SelectSelectorConfig(options=options, multiple=True)
                )
            }
        )
        return self.async_show_form(
            step_id="reset_builtin_overrides",
            data_schema=self.add_suggested_values_to_schema(schema, {CONF_SCENES: override_keys}),
        )

    async def async_step_edit_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the scenes new and reset rooms start with; the order is the order added."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        if user_input is not None:
            scenes = manager.ordered_library_keys(user_input[CONF_SCENES])
            self._update_options(
                **{CONF_DEFAULT_SCENES: None if scenes == list(DEFAULT_ZONE_SCENES) else scenes}
            )
            return await self.async_step_default_scenes()
        schema = probatio.Schema(
            {probatio.Optional(CONF_SCENES, default=list): self._scene_selector(manager)}
        )
        return self.async_show_form(
            step_id="edit_default_scenes",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_SCENES: manager.default_zone_scenes()}
            ),
        )

    async def async_step_reset_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the room to reset to the default scenes."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        if not manager.zones:
            return self.async_abort(reason="no_rooms")
        if user_input is not None:
            self._zone_id = user_input[CONF_ROOM]
            return await self.async_step_reset_room_ask()
        return self._room_form(manager, "reset_room", manager.zones.values())

    async def async_step_reset_room_ask(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm resetting a room."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        assert self._zone_id is not None
        if (zone := manager.zones.get(self._zone_id)) is None:
            return self.async_abort(reason="room_gone")
        return self.async_show_menu(
            step_id="reset_room_ask",
            menu_options=["confirm_reset_room", "default_scenes"],
            description_placeholders={"room": self._zone_name(manager, zone)},
        )

    async def async_step_confirm_reset_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reset the room to the default scenes."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        assert self._zone_id is not None
        await manager.async_reset_zone_scenes(self._zone_id)
        return await self.async_step_default_scenes()

    async def async_step_reset_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm resetting the default scenes to the app defaults."""
        if self._loaded_manager() is None:
            return self.async_abort(reason="not_loaded")
        return self.async_show_menu(
            step_id="reset_default_scenes",
            menu_options=["confirm_reset_default_scenes", "default_scenes"],
        )

    async def async_step_confirm_reset_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Restore the default scenes to the app defaults."""
        if self._loaded_manager() is None:
            return self.async_abort(reason="not_loaded")
        self._update_options(**{CONF_DEFAULT_SCENES: None})
        return await self.async_step_default_scenes()

    async def async_step_matched_lights(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose a room with more than one light."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        zones = [
            zone for zone in manager.zones.values() if len(self._zone_lamps(manager, zone)) > 1
        ]
        if not zones:
            return self.async_abort(reason="no_matched_rooms")
        if user_input is not None:
            self._zone_id = user_input[CONF_ROOM]
            return await self.async_step_matched_lights_room()
        return self._room_form(manager, "matched_lights", zones)

    async def async_step_matched_lights_room(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the lights of a room that always start with the same colour."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        assert self._zone_id is not None
        if (zone := manager.zones.get(self._zone_id)) is None or not (
            lamps := self._zone_lamps(manager, zone)
        ):
            return self.async_abort(reason="room_gone")
        ieee_by_entity = {lamp.entity_id: lamp.ieee for lamp in lamps}
        errors: dict[str, str] = {}
        if user_input is not None:
            raw_lights = list(dict.fromkeys(user_input[CONF_LIGHTS]))
            chosen = [ieee_by_entity[e] for e in raw_lights if e in ieee_by_entity]
            if len(chosen) != len(raw_lights):
                errors[CONF_LIGHTS] = "invalid_light"
            elif 0 < len(chosen) < MIN_CLUSTER_LIGHTS:
                errors[CONF_LIGHTS] = "cluster_too_small"
            else:
                manager.set_zone_clusters(zone.zone_id, [chosen] if chosen else [])
                return self.async_create_entry(title="", data=dict(self.config_entry.options))
        matched = {ieee for cluster in zone.clusters for ieee in cluster}
        schema = probatio.Schema(
            {
                probatio.Optional(CONF_LIGHTS, default=list): EntitySelector(
                    EntitySelectorConfig(include_entities=list(ieee_by_entity), multiple=True)
                )
            }
        )
        return self.async_show_form(
            step_id="matched_lights_room",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                user_input
                or {CONF_LIGHTS: [e for e, ieee in ieee_by_entity.items() if ieee in matched]},
            ),
            errors=errors,
            description_placeholders={"room": self._zone_name(manager, zone)},
        )

    async def async_step_light_correction(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the light whose warmest white to correct."""
        if self._loaded_manager() is None:
            return self.async_abort(reason="not_loaded")
        lamps = {
            entity_id: lamp
            for entity_id, lamp in async_color_temperature_lights(self.hass).items()
            if _warmest_white_bounds(lamp) is not None
        }
        if not lamps:
            return self.async_abort(reason="no_color_temperature_lights")
        errors: dict[str, str] = {}
        if user_input is not None:
            if (lamp := lamps.get(user_input[CONF_LIGHT])) is not None:
                self._lamp = lamp
                return await self.async_step_warmest_white()
            errors[CONF_LIGHT] = "invalid_light"
        return self.async_show_form(
            step_id="light_correction",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_LIGHT): EntitySelector(
                        EntitySelectorConfig(include_entities=list(lamps))
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_warmest_white(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set or clear the warmest white the light really shows, and save."""
        if self._loaded_manager() is None:
            return self.async_abort(reason="not_loaded")
        assert self._lamp is not None
        lamp = self._lamp
        bounds = _warmest_white_bounds(lamp)
        assert bounds is not None  # only lights with valid Kelvin bounds are offered
        min_k, max_k = bounds
        corrections: dict[str, int] = dict(self.config_entry.options.get(CONF_CORRECTIONS, {}))
        errors: dict[str, str] = {}
        if user_input is not None:
            kelvin = user_input.get(CONF_WARMEST_WHITE)
            if kelvin is None:
                corrections.pop(lamp.ieee, None)
            elif (
                isinstance(kelvin, int | float)
                and not isinstance(kelvin, bool)
                and math.isfinite(kelvin)
                and min_k <= (rounded := round(kelvin)) <= max_k
            ):
                corrections[lamp.ieee] = rounded
            else:
                errors[CONF_WARMEST_WHITE] = "invalid_warmest_white"
            if not errors:
                options = {**self.config_entry.options, CONF_CORRECTIONS: corrections}
                return self.async_create_entry(title="", data=options)
        schema = probatio.Schema(
            {
                probatio.Optional(CONF_WARMEST_WHITE): NumberSelector(
                    NumberSelectorConfig(
                        min=min_k,
                        max=max_k,
                        step=1,
                        unit_of_measurement="K",
                        mode=NumberSelectorMode.BOX,
                    )
                )
            }
        )
        current = corrections.get(lamp.ieee)
        return self.async_show_form(
            step_id="warmest_white",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                user_input or ({} if current is None else {CONF_WARMEST_WHITE: current}),
            ),
            errors=errors,
            description_placeholders={
                "light": display_name(self.hass, lamp.entity_id),
                "min": str(min_k),
                "max": str(max_k),
            },
        )

    async def async_step_home_assistant(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure Home Assistant card recolouring, Overview redirect, label and scene images."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        errors: dict[str, str] = {}
        if user_input is not None:
            raw_label = user_input.get(CONF_AUTOMATIONS_LABEL)
            label = raw_label.strip() if isinstance(raw_label, str) and raw_label.strip() else None
            raw_images = user_input.get(CONF_SCENE_IMAGES_PATH)
            try:
                images_path = normalize_scene_images_path(raw_images)
            except ValueError, TypeError:
                errors[CONF_SCENE_IMAGES_PATH] = "invalid_scene_images_path"
                images_path = None
            if not errors:
                new_options = self._merged_options(
                    **{
                        CONF_RECOLOUR_LIGHT_CARDS: True
                        if user_input[CONF_RECOLOUR_LIGHT_CARDS]
                        else None,
                        CONF_REDIRECT_OVERVIEW_LIGHTS: True
                        if user_input[CONF_REDIRECT_OVERVIEW_LIGHTS]
                        else None,
                        CONF_AUTOMATIONS_LABEL: label,
                        CONF_SCENE_IMAGES_PATH: images_path,
                    }
                )
                if images_path is not None and images_path == self.config_entry.options.get(
                    CONF_SCENE_IMAGES_PATH
                ):
                    manager.schedule_scene_images_refresh(force=True)
                return self.async_create_entry(title="", data=new_options)
        schema = probatio.Schema(
            {
                probatio.Required(CONF_RECOLOUR_LIGHT_CARDS, default=False): BooleanSelector(),
                probatio.Required(CONF_REDIRECT_OVERVIEW_LIGHTS, default=False): BooleanSelector(),
                probatio.Optional(CONF_AUTOMATIONS_LABEL): LabelSelector(),
                probatio.Optional(CONF_SCENE_IMAGES_PATH): TextSelector(TextSelectorConfig()),
            }
        )
        if user_input is not None:
            suggested: dict[str, Any] = dict(user_input)
        else:
            suggested = {
                CONF_RECOLOUR_LIGHT_CARDS: bool(
                    self.config_entry.options.get(CONF_RECOLOUR_LIGHT_CARDS, False)
                ),
                CONF_REDIRECT_OVERVIEW_LIGHTS: bool(
                    self.config_entry.options.get(CONF_REDIRECT_OVERVIEW_LIGHTS, False)
                ),
            }
            current_label = self.config_entry.options.get(CONF_AUTOMATIONS_LABEL)
            if isinstance(current_label, str) and current_label.strip():
                suggested[CONF_AUTOMATIONS_LABEL] = current_label.strip()
            current_images = self.config_entry.options.get(CONF_SCENE_IMAGES_PATH)
            if isinstance(current_images, str) and current_images.strip():
                suggested[CONF_SCENE_IMAGES_PATH] = current_images.strip()
        return self.async_show_form(
            step_id="home_assistant",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    async def async_step_add_dashboard(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm adding the Lights dashboard."""
        if self._loaded_manager() is None:
            return self.async_abort(reason="not_loaded")
        return self.async_show_menu(
            step_id="add_dashboard", menu_options=["confirm_add_dashboard", "init"]
        )

    async def async_step_confirm_add_dashboard(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the next page load add the Lights dashboard."""
        if (manager := self._loaded_manager()) is None:
            return self.async_abort(reason="not_loaded")
        manager.reset_dashboard_added()
        return self.async_create_entry(title="", data=dict(self.config_entry.options))
