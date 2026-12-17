"""Config and options flow for ZHA Scenes."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import replace
import math
from typing import TYPE_CHECKING, Any, Literal

from homeassistant import data_entry_flow
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.field_visibility import ConditionOperator, FieldCondition
from homeassistant.helpers.selector import (
    BooleanSelector,
    ChooseSelector,
    ChooseSelectorChoiceConfig,
    ChooseSelectorConfig,
    ColorRGBSelector,
    ColorTempSelector,
    ColorTempSelectorConfig,
    ColorTempSelectorUnit,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    ObjectSelector,
    ObjectSelectorConfig,
    ObjectSelectorField,
    SelectOptionDict,
    Selector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util.color import (
    color_RGB_to_xy,
    color_temperature_kelvin_to_mired,
    color_temperature_mired_to_kelvin,
    color_temperature_to_rgb,
    color_xy_to_RGB,
)
from homeassistant.util.ulid import ulid_now
import probatio

from .builtin import HUE_EFFECTS, SMART_SCENES
from .const import (
    CONF_CORRECTIONS,
    CONF_DEFAULT_SCENES,
    CONF_USE_DASHBOARD,
    CONF_ZONES,
    DEFAULT_SPEED,
    DOMAIN,
    MAX_CUSTOM_PALETTES,
    MAX_CUSTOM_SMART_SCENES,
)
from .engine import CORRECTION_PIVOT
from .manager import zone_stored_scene_ids
from .models import (
    DEFAULT_SMART_TRANSITION,
    DEFAULT_ZONE_SCENES,
    MAX_NAME_LENGTH,
    MAX_SMART_SCENE_SLOTS,
    MAX_SMART_TRANSITION,
    MAX_SOLAR_OFFSET_MINUTES,
    MIN_SMART_SCENE_SLOTS,
    CapturedScene,
    ColorTemperature,
    Lamp,
    Palette,
    PaletteColor,
    PaletteSource,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
    max_valid_smart_transition,
    slot_minutes,
    smart_schedule_error,
    valid_smart_transition,
)
from .protocol import MAX_PALETTE_COLORS
from .routine_warnings import display_name
from .smart_scenes import ALLOWED_SMART_SLOT_KINDS
from .zigbee import (
    async_color_temperature_lights,
    async_device_lights,
    async_group_lights,
    async_group_name,
    async_zha_ready,
    async_zone_lamps,
)

if TYPE_CHECKING:
    from .manager import ZhaScenesManager

CONF_AFTER_SCENE = "after_scene"
CONF_AFTER_SLOT = "after_slot"
CONF_BRIGHTNESS = "brightness"
CONF_CLUSTERS = "clusters"
CONF_COLOR = "color"
CONF_COLORS = "colors"
CONF_DELETE = "delete"
CONF_KIND = "kind"
CONF_LIGHT = "light"
CONF_LIGHTS = "lights"
CONF_NAME = "name"
CONF_OFFSET_MINUTES = "offset_minutes"
CONF_PALETTE = "palette"
CONF_PALETTES = "palettes"
CONF_REPLACE = "replace"
CONF_SCENE = "scene"
CONF_SCENE_TYPE = "scene_type"
CONF_SCENES = "scenes"
CONF_SLOT = "slot"
CONF_SLOTS = "slots"
CONF_SPEED = "speed"
CONF_TIME = "time"
CONF_TRACK_MANUAL_CHANGES = "track_manual_changes"
CONF_TRANSITION = "transition"
CONF_WARMEST_WHITE = "warmest_white"
CONF_ZONE = "zone"

SCENE_TYPE_STATIC = "static"
SCENE_TYPE_DYNAMIC = "dynamic"
SCENE_TYPE_SMART = "smart"
MIN_KELVIN = 2000
MAX_KELVIN = 6500
MIN_DYNAMIC_COLORS = 2
STATIC_DEFAULT_BRIGHTNESS = 75
_DEFAULT_STATIC_RGB = [255, 178, 94]
_DEFAULT_DYNAMIC_COLORS = [
    {CONF_COLOR: [255, 122, 47], CONF_BRIGHTNESS: 90},
    {CONF_COLOR: [138, 77, 255], CONF_BRIGHTNESS: 75},
]

AFTER_SCENE_START = "__start__"
AFTER_SLOT_START = "start"
DEFAULT_BRIGHTNESS = 80
MIN_CLUSTER_LIGHTS = 2
_MIN_REORDER_SCENES = 2
_MINUTES_PER_DAY = 24 * 60
_NOMINAL_SOLAR_MINUTES = {
    TimeSlotKind.SUNRISE: 6 * 60,
    TimeSlotKind.SUNSET: 18 * 60,
}

CAPTURED_SCENE_SCHEMA = probatio.Schema({probatio.Required(CONF_NAME): TextSelector()})
_BRIGHTNESS_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=1,
        max=100,
        step=1,
        unit_of_measurement="%",
        mode=NumberSelectorMode.SLIDER,
    )
)
_TRANSITION_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=0,
        max=MAX_SMART_TRANSITION,
        step=1,
        unit_of_measurement="s",
        mode=NumberSelectorMode.BOX,
    )
)


class ZhaScenesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the integration; zones and palettes are managed in the options."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm the setup."""
        if not async_zha_ready(self.hass):
            return self.async_abort(reason="zha_not_ready")
        if user_input is not None:
            return self.async_create_entry(title="ZHA Scenes", data={}, options={CONF_ZONES: []})
        return self.async_show_form(step_id="user")

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return ZhaScenesOptionsFlow()


class ZhaScenesOptionsFlow(OptionsFlowWithReload):
    """Edit palettes, zones, clusters, smart schedules, lamp corrections and the dashboard."""

    def __init__(self) -> None:
        """Initialize the flow."""
        self._options: dict[str, Any] = {}
        self._zones: dict[str, ZoneConfig] = {}
        self._dirty_zone_ids: set[str] = set()
        self._deleted_zone_ids: set[str] = set()
        self._zone: ZoneConfig | None = None
        self._palette_id: str | None = None
        self._custom_smart_key: str | None = None
        self._scene_key: str | None = None
        self._smart_scene_key: str | None = None
        self._slot_index: int | None = None
        self._slot_translations: dict[str, str] | None = None
        self._lamp: Lamp | None = None
        self._default_scenes: list[str] | None = None

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show what can be changed."""
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        self._options = dict(self.config_entry.options)
        self._zones = self._load_current_zones()
        self._dirty_zone_ids = set()
        self._deleted_zone_ids = set()
        self._default_scenes = None
        menu = ["add_palette"]
        if self._custom_palettes or self._custom_smart_scenes:
            menu += ["edit_palette", "remove_palettes"]
        menu.append("add_zone")
        if self._zones:
            menu.append("edit_zone")
        menu.append("default_scenes")
        menu.append("lamp_correction")
        menu.append("dashboard")
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_add_palette(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a custom static, dynamic, or 24-hour scene."""
        return await self._async_custom_scene_form("add_palette", None, user_input)

    async def async_step_edit_palette(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the custom scene to edit."""
        if user_input is not None:
            selected = user_input[CONF_PALETTE]
            if selected in self._manager.custom_smart_scenes:
                self._custom_smart_key = selected
                return await self.async_step_custom_smart_scene()
            self._palette_id = selected
            return await self.async_step_palette()
        return self.async_show_form(
            step_id="edit_palette",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_PALETTE): SelectSelector(
                        SelectSelectorConfig(options=self._custom_scene_options())
                    )
                }
            ),
        )

    async def async_step_palette(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit or delete a custom static or dynamic scene."""
        assert self._palette_id is not None
        return await self._async_custom_scene_form(
            "palette", self._manager.palettes[self._palette_id], user_input
        )

    async def async_step_custom_smart_scene(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit or delete a custom 24-hour smart scene."""
        assert self._custom_smart_key is not None
        schedule = self._manager.custom_smart_scenes[self._custom_smart_key]
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(CONF_DELETE):
                self._refresh_zones()
                await self._async_delete_custom_smart_scenes([schedule.key])
                return self._async_save()
            if result := await self._async_save_smart_scene_input(schedule, user_input, errors):
                return result
        else:
            self._refresh_zones()
        slot_labels = await self._async_slot_translations()
        schema_fields: dict[Any, Any] = {
            probatio.Required(CONF_NAME): TextSelector(),
            probatio.Required(CONF_SLOTS): self._smart_slots_selector(slot_labels),
            probatio.Required(CONF_TRANSITION): _TRANSITION_SELECTOR,
        }
        values: dict[str, Any] = {
            CONF_NAME: schedule.name or schedule.key,
            CONF_SLOTS: [_serialize_slot_for_form(slot) for slot in schedule.slots],
            CONF_TRANSITION: schedule.transition,
        }
        if entity_to_zone := self._zone_light_entities():
            schema_fields[probatio.Optional(CONF_ZONES)] = EntitySelector(
                EntitySelectorConfig(include_entities=list(entity_to_zone), multiple=True)
            )
            values[CONF_ZONES] = [
                entity_id
                for entity_id, zid in entity_to_zone.items()
                if schedule.key in self._zones[zid].smart_scenes
            ]
        schema_fields[probatio.Optional(CONF_DELETE)] = BooleanSelector()
        suggested = values if user_input is None else {**values, **user_input}
        return self.async_show_form(
            step_id="custom_smart_scene",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(schema_fields), suggested
            ),
            errors=errors,
        )

    async def async_step_remove_palettes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove custom scenes from the library."""
        errors: dict[str, str] = {}
        if user_input is not None:
            selected = list(user_input[CONF_PALETTES])
            smart_ids = [sid for sid in selected if sid in self._manager.custom_smart_scenes]
            palette_ids = [pid for pid in selected if pid in self._manager.palettes]
            excluded_smart = set(smart_ids)
            if any(
                self._is_palette_in_remaining_smart_schedules(palette_id, excluded_smart)
                for palette_id in palette_ids
            ):
                errors[CONF_PALETTES] = "scene_in_use"
            else:
                self._refresh_zones()
                await self._async_delete_custom_smart_scenes(smart_ids)
                self._delete_custom_palettes(palette_ids)
                return self._async_save()
        schema = probatio.Schema(
            {
                probatio.Required(CONF_PALETTES): SelectSelector(
                    SelectSelectorConfig(options=self._custom_scene_options(), multiple=True)
                )
            }
        )
        return self.async_show_form(
            step_id="remove_palettes",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_add_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a zone by picking the light entity of a ZHA group or a single ZHA light."""
        zones = self._zones.values()
        zoned = {zone.group_id for zone in zones} | {zone.ieee for zone in zones}
        groups = {
            entity_id: group_id
            for entity_id, group_id in async_group_lights(self.hass).items()
            if group_id not in zoned
        }
        lamps = {
            entity_id: ieee
            for entity_id, ieee in async_device_lights(self.hass).items()
            if ieee not in zoned
        }
        if not groups and not lamps:
            return self.async_abort(reason="no_lights")
        if user_input is not None:
            entity_id = user_input[CONF_LIGHT]
            entry = er.async_get(self.hass).async_get(entity_id)
            assert entry is not None  # ZHA lights have a unique id
            self._zone = ZoneConfig(
                group_id=groups.get(entity_id),
                entity_id=entry.id,
                ieee=lamps.get(entity_id),
            )
            self._manager.partition_zone_scenes(self._zone, self._manager.default_zone_scenes())
            self._zones[self._zone.zone_id] = self._zone
            self._dirty_zone_ids.add(self._zone.zone_id)
            self._deleted_zone_ids.discard(self._zone.zone_id)
            return await self.async_step_zone_scenes()
        return self.async_show_form(
            step_id="add_zone",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_LIGHT): EntitySelector(
                        EntitySelectorConfig(include_entities=[*groups, *lamps])
                    )
                }
            ),
        )

    async def async_step_edit_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the zone to edit."""
        self._refresh_zones()
        if user_input is not None:
            self._zone = self._zones[user_input[CONF_ZONE]]
            return await self.async_step_zone()
        return self.async_show_form(
            step_id="edit_zone",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ZONE): SelectSelector(
                        SelectSelectorConfig(options=self._zone_options())
                    )
                }
            ),
        )

    async def async_step_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the default scenes and order menu."""
        scenes = self._current_default_scenes()
        menu = ["edit_default_scenes"]
        if len(scenes) >= _MIN_REORDER_SCENES:
            menu.append("reorder_default_scenes")
        menu.extend(["reset_default_scenes", "save_default_scenes"])
        return self.async_show_menu(
            step_id="default_scenes",
            menu_options=menu,
            description_placeholders={"scenes": self._numbered_scenes(scenes)},
        )

    async def async_step_edit_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the default scenes offered when adding or resetting a zone."""
        scenes = self._current_default_scenes()
        if user_input is not None:
            self._default_scenes = self._manager.ordered_library_keys(user_input[CONF_SCENES])
            return await self.async_step_default_scenes()
        schema = probatio.Schema(
            {probatio.Optional(CONF_SCENES, default=list): self._scene_selector()}
        )
        return self.async_show_form(
            step_id="edit_default_scenes",
            data_schema=self.add_suggested_values_to_schema(schema, {CONF_SCENES: list(scenes)}),
        )

    async def async_step_reorder_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Move a scene within the default scene order."""
        scenes = self._current_default_scenes()
        if len(scenes) < _MIN_REORDER_SCENES:
            return await self.async_step_default_scenes()
        if user_input is not None:
            self._default_scenes = _move_scene(
                scenes, user_input[CONF_SCENE], user_input[CONF_AFTER_SCENE]
            )
            return await self.async_step_default_scenes()
        labels = self._scene_labels()
        translations = await self._async_slot_translations()
        numbered = [
            SelectOptionDict(value=key, label=f"{i}. {labels.get(key, key)}")
            for i, key in enumerate(scenes, 1)
        ]
        return self.async_show_form(
            step_id="reorder_default_scenes",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_SCENE): SelectSelector(
                        SelectSelectorConfig(options=numbered)
                    ),
                    probatio.Required(CONF_AFTER_SCENE): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=AFTER_SCENE_START, label=translations["list_start"]
                                ),
                                *numbered,
                            ]
                        )
                    ),
                }
            ),
            description_placeholders={"scenes": self._numbered_scenes(scenes)},
        )

    async def async_step_reset_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm resetting default scenes and order back to app defaults."""
        return self.async_show_menu(
            step_id="reset_default_scenes",
            menu_options=["confirm_reset_default_scenes", "default_scenes"],
            description_placeholders={"defaults": self._numbered_scenes(DEFAULT_ZONE_SCENES)},
        )

    async def async_step_confirm_reset_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Restore default scenes and order to app defaults and save."""
        self._default_scenes = list(DEFAULT_ZONE_SCENES)
        self._options.pop(CONF_DEFAULT_SCENES, None)
        return self._async_save()

    async def async_step_save_default_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Save the edited default scenes and order."""
        current = (
            self._manager.default_zone_scenes()
            if self._default_scenes is None
            else self._manager.ordered_library_keys(self._default_scenes)
        )
        if current == list(DEFAULT_ZONE_SCENES):
            self._options.pop(CONF_DEFAULT_SCENES, None)
        else:
            self._options[CONF_DEFAULT_SCENES] = current
        return self._async_save()

    async def async_step_zone(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show what can be changed in a zone."""
        zone = self._current_zone
        names = self._lamp_names(zone)
        clusters = [
            ", ".join(names.get(ieee, ieee) for ieee in cluster) for cluster in zone.clusters
        ]
        menu = ["zone_scenes", "capture_scene"]
        if zone.captured_scenes:
            menu.append("edit_captured_scene")
        if any(key in SMART_SCENES for key in zone.smart_scenes):
            menu.append("edit_smart_scene")
        if zone.group_id is not None:  # a single light has nothing to cluster
            menu.append("add_cluster")
        if zone.clusters:
            menu.append("remove_clusters")
        menu += ["delete_zone", "save"]
        return self.async_show_menu(
            step_id="zone",
            menu_options=menu,
            description_placeholders={
                "zone": self._zone_name(zone),
                "clusters": "\n".join(f"- {cluster}" for cluster in clusters) or "-",
            },
        )

    async def async_step_zone_scenes(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the standard scenes, Hue effects and palettes a zone offers, and tracking."""
        zone = self._current_zone
        if user_input is not None:
            self._manager.partition_zone_scenes(zone, user_input[CONF_SCENES])
            zone.track_manual_changes = bool(
                user_input.get(CONF_TRACK_MANUAL_CHANGES, zone.track_manual_changes)
            )
            self._dirty_zone_ids.add(zone.zone_id)
            return await self.async_step_zone()
        palettes = self._manager.palettes
        schema = probatio.Schema(
            {
                probatio.Optional(CONF_SCENES, default=list): self._scene_selector(),
                probatio.Optional(CONF_TRACK_MANUAL_CHANGES): BooleanSelector(),
            }
        )
        chosen = [
            *(
                smart_key
                for smart_key in zone.smart_scenes
                if smart_key in SMART_SCENES or smart_key in self._manager.custom_smart_scenes
            ),
            *zone.standard_scenes,
            *(effect_key for effect_key in zone.effects if effect_key in HUE_EFFECTS),
            *(palette_id for palette_id in zone.palettes if palette_id in palettes),
        ]
        return self.async_show_form(
            step_id="zone_scenes",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {CONF_SCENES: chosen, CONF_TRACK_MANUAL_CHANGES: zone.track_manual_changes},
            ),
        )

    async def async_step_capture_scene(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Save the current state of the zone's lamps as a scene."""
        return await self._async_captured_scene_form("capture_scene", None, user_input)

    async def async_step_edit_captured_scene(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the saved scene to edit."""
        if user_input is not None:
            self._scene_key = user_input[CONF_SCENE]
            return await self.async_step_captured_scene()
        options = [
            SelectOptionDict(value=scene.key, label=scene.name)
            for scene in self._current_zone.captured_scenes
        ]
        return self.async_show_form(
            step_id="edit_captured_scene",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_SCENE): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_captured_scene(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Rename, replace or delete a saved scene."""
        scene = next(
            other for other in self._current_zone.captured_scenes if other.key == self._scene_key
        )
        return await self._async_captured_scene_form("captured_scene", scene, user_input)

    async def async_step_edit_smart_scene(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the smart scene schedule to edit."""
        if user_input is not None:
            self._smart_scene_key = user_input[CONF_SCENE]
            return await self.async_step_smart_scene()
        names = self._manager.smart_scene_names()
        options = [
            SelectOptionDict(value=key, label=names.get(key, key))
            for key in self._current_zone.smart_scenes
            if key in SMART_SCENES
        ]
        return self.async_show_form(
            step_id="edit_smart_scene",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_SCENE): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_smart_scene(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the schedule of a smart scene and what can be changed in it."""
        zone = self._current_zone
        schedule = self._current_smart_schedule
        labels = await self._async_slot_translations()
        menu = ["smart_scene_transition", "edit_slot"]
        if len(schedule.slots) < MAX_SMART_SCENE_SLOTS:
            menu.append("add_slot")
        if len(schedule.slots) > MIN_SMART_SCENE_SLOTS:
            menu.append("remove_slot")
        if schedule.key in zone.smart_scene_schedules:
            menu.append("reset_smart_scene")
        menu.append("zone")
        return self.async_show_menu(
            step_id="smart_scene",
            menu_options=menu,
            description_placeholders={
                "scene": self._manager.smart_scene_names().get(schedule.key, schedule.key),
                "transition": str(schedule.transition),
                "slots": "\n".join(
                    f"- {self._slot_label(zone, slot, labels)}" for slot in schedule.slots
                ),
            },
        )

    async def async_step_smart_scene_transition(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit the lead-in transition duration of the current smart scene schedule."""
        schedule = self._current_smart_schedule
        errors: dict[str, str] = {}
        if user_input is not None:
            raw_transition = user_input[CONF_TRANSITION]
            if (
                math.isfinite(raw_transition)
                and float(raw_transition).is_integer()
                and valid_smart_transition(transition := round(raw_transition), schedule.slots)
            ):
                self._set_smart_schedule(replace(schedule, transition=transition))
                return await self.async_step_smart_scene()
            errors[CONF_TRANSITION] = "invalid_transition"
        schema = probatio.Schema(
            {
                probatio.Required(CONF_TRANSITION): NumberSelector(
                    NumberSelectorConfig(
                        step=1, unit_of_measurement="s", mode=NumberSelectorMode.BOX
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="smart_scene_transition",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or {CONF_TRANSITION: schedule.transition}
            ),
            errors=errors,
            description_placeholders={"max": str(max_valid_smart_transition(schedule.slots))},
        )

    async def async_step_edit_slot(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the slot of the smart scene schedule to edit."""
        if user_input is not None:
            self._slot_index = int(user_input[CONF_SLOT])
            return await self.async_step_slot()
        zone = self._current_zone
        schedule = self._current_smart_schedule
        labels = await self._async_slot_translations()
        options = [
            SelectOptionDict(value=str(index), label=self._slot_label(zone, slot, labels))
            for index, slot in enumerate(schedule.slots)
        ]
        return self.async_show_form(
            step_id="edit_slot",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_SLOT): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_slot(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Edit one slot of the current smart scene schedule."""
        assert self._slot_index is not None
        return await self._async_slot_form("slot", self._slot_index, user_input)

    async def async_step_add_slot(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a slot to the current smart scene schedule."""
        return await self._async_slot_form("add_slot", None, user_input)

    async def async_step_remove_slot(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove a slot from the current smart scene schedule."""
        zone = self._current_zone
        schedule = self._current_smart_schedule
        errors: dict[str, str] = {}
        if user_input is not None:
            if len(schedule.slots) <= MIN_SMART_SCENE_SLOTS:
                return await self.async_step_smart_scene()
            removed = int(user_input[CONF_SLOT])
            new_slots = tuple(slot for index, slot in enumerate(schedule.slots) if index != removed)
            error = smart_schedule_error(new_slots, schedule.transition, check_max_slots=False)
            if error is None:
                self._set_smart_schedule(replace(schedule, slots=new_slots))
                return await self.async_step_smart_scene()
            error_field = CONF_SLOT if error == "slot_gap_too_small" else "base"
            errors[error_field] = error
        labels = await self._async_slot_translations()
        options = [
            SelectOptionDict(value=str(index), label=self._slot_label(zone, slot, labels))
            for index, slot in enumerate(schedule.slots)
        ]
        return self.async_show_form(
            step_id="remove_slot",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_SLOT): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_reset_smart_scene(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Revert the current smart scene schedule to its built-in default."""
        assert self._smart_scene_key is not None
        zone = self._current_zone
        zone.smart_scene_schedules.pop(self._smart_scene_key, None)
        self._dirty_zone_ids.add(zone.zone_id)
        return await self.async_step_smart_scene()

    async def async_step_add_cluster(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a cluster: lamps that start with the same colour."""
        zone = self._current_zone
        clustered = {ieee for cluster in zone.clusters for ieee in cluster}
        ieee_by_entity = {
            lamp.entity_id: lamp.ieee
            for lamp in async_zone_lamps(self.hass, zone)
            if lamp.ieee not in clustered
        }
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen_ieees = [
                ieee
                for entity_id in user_input[CONF_LIGHTS]
                if (ieee := ieee_by_entity.get(entity_id)) is not None
            ]
            if len(chosen_ieees) != len(user_input[CONF_LIGHTS]):
                errors[CONF_LIGHTS] = "invalid_light"
            elif len(chosen_ieees) < MIN_CLUSTER_LIGHTS:
                errors[CONF_LIGHTS] = "cluster_too_small"
            else:
                zone.clusters.append(chosen_ieees)
                self._dirty_zone_ids.add(zone.zone_id)
                return await self.async_step_zone()
        return self.async_show_form(
            step_id="add_cluster",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_LIGHTS): EntitySelector(
                        EntitySelectorConfig(include_entities=list(ieee_by_entity), multiple=True)
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_remove_clusters(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove clusters from a zone."""
        zone = self._current_zone
        if user_input is not None:
            removed = {int(index) for index in user_input[CONF_CLUSTERS]}
            zone.clusters = [c for i, c in enumerate(zone.clusters) if i not in removed]
            self._dirty_zone_ids.add(zone.zone_id)
            return await self.async_step_zone()
        names = self._lamp_names(zone)
        options = [
            SelectOptionDict(
                value=str(index),
                label=", ".join(names.get(ieee, ieee) for ieee in cluster),
            )
            for index, cluster in enumerate(zone.clusters)
        ]
        return self.async_show_form(
            step_id="remove_clusters",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_CLUSTERS): SelectSelector(
                        SelectSelectorConfig(options=options, multiple=True)
                    )
                }
            ),
        )

    async def async_step_delete_zone(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Delete the zone and save."""
        zone = self._current_zone
        if (saved := self._load_current_zones().get(zone.zone_id)) is not None:
            await self._manager.async_remove_scenes_best_effort(
                saved, zone_stored_scene_ids(saved, self._manager.custom_smart_scenes)
            )
        self._zones.pop(zone.zone_id, None)
        self._dirty_zone_ids.discard(zone.zone_id)
        self._deleted_zone_ids.add(zone.zone_id)
        return self._async_save()

    async def async_step_save(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """
        Save the zone.

        Standard and saved scenes the zone no longer offers are removed from its lamps.
        """
        zone = self._current_zone
        if (saved := self._load_current_zones().get(zone.zone_id)) is not None:
            removed = zone_stored_scene_ids(
                saved, self._manager.custom_smart_scenes
            ) - zone_stored_scene_ids(zone, self._manager.custom_smart_scenes)
            if removed:
                await self._manager.async_remove_scenes_best_effort(zone, removed)
        return self._async_save()

    async def async_step_lamp_correction(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the light whose warmest white to correct."""
        lamps = async_color_temperature_lights(self.hass)
        if not lamps:
            return self.async_abort(reason="no_color_temperature_lights")
        errors: dict[str, str] = {}
        if user_input is not None:
            if (lamp := lamps.get(user_input[CONF_LIGHT])) is not None:
                self._lamp = lamp
                return await self.async_step_warmest_white()
            errors[CONF_LIGHT] = "invalid_light"
        return self.async_show_form(
            step_id="lamp_correction",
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
        assert self._lamp is not None
        lamp = self._lamp
        assert lamp.max_mireds is not None  # only lights with colour temperature are offered
        corrections: dict[str, int] = dict(self._options.get(CONF_CORRECTIONS, {}))
        errors: dict[str, str] = {}
        if user_input is not None:
            kelvin = user_input.get(CONF_WARMEST_WHITE)
            if kelvin is None:
                corrections.pop(lamp.ieee, None)
            elif kelvin > 0 and CORRECTION_PIVOT < 1_000_000 / kelvin < lamp.max_mireds:
                corrections[lamp.ieee] = round(kelvin)
            else:
                errors[CONF_WARMEST_WHITE] = "invalid_warmest_white"
            if not errors:
                self._options[CONF_CORRECTIONS] = corrections
                return self._async_save()
        schema = probatio.Schema(
            {
                probatio.Optional(CONF_WARMEST_WHITE): NumberSelector(
                    NumberSelectorConfig(
                        step=1, unit_of_measurement="K", mode=NumberSelectorMode.BOX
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
                # the valid whole Kelvin values
                "min": str(math.floor(1_000_000 / lamp.max_mireds) + 1),
                "max": str(math.ceil(1_000_000 / CORRECTION_PIVOT) - 1),
            },
        )

    async def async_step_dashboard(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure whether ZHA Scenes adds its Lights dashboard."""
        if user_input is not None:
            use_dashboard = bool(user_input[CONF_USE_DASHBOARD])
            self._options[CONF_USE_DASHBOARD] = use_dashboard
            if not use_dashboard:
                self._manager.reset_dashboard_added()
            return self._async_save()
        schema = probatio.Schema(
            {probatio.Required(CONF_USE_DASHBOARD, default=True): BooleanSelector()}
        )
        return self.async_show_form(
            step_id="dashboard",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {CONF_USE_DASHBOARD: bool(self._options.get(CONF_USE_DASHBOARD, True))},
            ),
        )

    @property
    def _manager(self) -> ZhaScenesManager:
        """Return the running manager."""
        manager: ZhaScenesManager = self.config_entry.runtime_data
        return manager

    @property
    def _current_zone(self) -> ZoneConfig:
        """Return the zone being edited."""
        assert self._zone is not None
        return self._zone

    @property
    def _current_smart_schedule(self) -> SmartSceneSchedule:
        """Return the effective schedule of the smart scene being edited."""
        assert self._smart_scene_key is not None
        schedule = self._manager.resolve_smart_schedule(self._current_zone, self._smart_scene_key)
        if schedule is None:
            raise KeyError(self._smart_scene_key)
        return schedule

    @callback
    def _set_smart_schedule(self, schedule: SmartSceneSchedule) -> None:
        """Store a custom schedule on the current zone, dropping overrides equal to the default."""
        zone = self._current_zone
        default = SMART_SCENES.get(schedule.key)
        if default is None:
            return
        if schedule == default:
            zone.smart_scene_schedules.pop(schedule.key, None)
        else:
            zone.smart_scene_schedules[schedule.key] = schedule
        self._dirty_zone_ids.add(zone.zone_id)

    @callback
    def _delete_custom_palettes(self, palette_ids: Iterable[str]) -> None:
        """Delete custom palettes through the manager and strip them from local zone copies."""
        ids = list(palette_ids)
        removed = set(ids)
        for palette_id in ids:
            self._manager.async_delete_custom_palette(palette_id)
        for zone in self._zones.values():
            zone.palettes = [pid for pid in zone.palettes if pid not in removed]

    async def _async_delete_custom_smart_scenes(self, smart_ids: Iterable[str]) -> None:
        """Delete custom smart scenes via the manager and strip them from local zone copies."""
        ids = list(smart_ids)
        if not ids:
            return
        removed = set(ids)
        for smart_id in ids:
            await self._manager.async_delete_custom_smart_scene(smart_id)
        for zone in self._zones.values():
            zone.smart_scenes = [key for key in zone.smart_scenes if key not in removed]

    @property
    def _custom_palettes(self) -> list[Palette]:
        """Return the custom palettes of the library."""
        return [
            palette
            for palette in self._manager.palettes.values()
            if palette.source is PaletteSource.CUSTOM
        ]

    @property
    def _custom_smart_scenes(self) -> list[SmartSceneSchedule]:
        """Return the custom 24-hour smart scenes of the library."""
        return list(self._manager.custom_smart_scenes.values())

    @callback
    def _custom_scene_options(self) -> list[SelectOptionDict]:
        """Return all custom palettes and custom 24-hour scenes sorted by display label."""
        options = [
            SelectOptionDict(value=palette.palette_id, label=self._manager.palette_name(palette))
            for palette in self._custom_palettes
        ]
        options.extend(
            SelectOptionDict(value=schedule.key, label=schedule.name or schedule.key)
            for schedule in self._custom_smart_scenes
        )
        return sorted(options, key=lambda option: option["label"].casefold())

    @callback
    def _is_palette_in_remaining_smart_schedules(
        self, palette_id: str, excluded_smart_ids: set[str]
    ) -> bool:
        """Return whether `palette_id` is used in any schedule outside `excluded_smart_ids`."""
        if any(
            slot.scene_key == palette_id
            for key, schedule in self._manager.custom_smart_scenes.items()
            if key not in excluded_smart_ids
            for slot in schedule.slots
        ):
            return True
        return any(
            slot.scene_key == palette_id
            for zone in self._manager.zones.values()
            for smart_key, schedule in zone.smart_scene_schedules.items()
            if smart_key in zone.smart_scenes and smart_key not in excluded_smart_ids
            for slot in schedule.slots
        )

    @callback
    def _name_error(
        self, name: str, own_key: str | None, zones: Iterable[ZoneConfig]
    ) -> str | None:
        """Return the validation error key for a scene or palette name, or None if valid."""
        if not name or len(name) > MAX_NAME_LENGTH:
            return "invalid_name"
        if self._manager.is_name_taken(name, own_key, zones):
            return "name_taken"
        return None

    @callback
    def _sync_zone_assignment(
        self,
        key: str,
        attr: Literal["palettes", "smart_scenes"],
        user_input: dict[str, Any],
    ) -> None:
        """Update zones' `attr` list from `CONF_ZONES` in `user_input`."""
        if CONF_ZONES not in user_input:
            return
        self._refresh_zones()
        entity_to_zone = self._zone_light_entities()
        selected_zones = {
            entity_to_zone[eid] for eid in user_input[CONF_ZONES] if eid in entity_to_zone
        }
        for zone_id in entity_to_zone.values():
            zone = self._zones[zone_id]
            offered: list[str] = getattr(zone, attr)
            if zone_id in selected_zones and key not in offered:
                offered.append(key)
                self._dirty_zone_ids.add(zone_id)
            elif zone_id not in selected_zones and key in offered:
                setattr(zone, attr, [item for item in offered if item != key])
                self._dirty_zone_ids.add(zone_id)

    @callback
    def _save_palette_input(
        self, palette: Palette | None, user_input: dict[str, Any], errors: dict[str, str]
    ) -> ConfigFlowResult | None:
        """Validate and persist a static or dynamic custom palette submission."""
        if palette is None and len(self._custom_palettes) >= MAX_CUSTOM_PALETTES:
            errors["base"] = "too_many_palettes"
        name = user_input[CONF_NAME].strip()
        own_id = None if palette is None else palette.palette_id
        if name_err := self._name_error(name, own_id, self._manager.zones.values()):
            errors[CONF_NAME] = name_err

        scene_type: str = user_input[CONF_SCENE_TYPE]
        if scene_type == SCENE_TYPE_STATIC:
            colors, color_temperature = _resolve_static_palette(
                palette, user_input[CONF_COLOR], float(user_input[CONF_BRIGHTNESS])
            )
            speed = palette.speed if palette is not None else DEFAULT_SPEED
        else:
            raw_colors: list[dict[str, Any]] = user_input[CONF_COLORS]
            if not MIN_DYNAMIC_COLORS <= len(raw_colors) <= MAX_PALETTE_COLORS:
                errors[CONF_COLORS] = "invalid_dynamic_colors"
                colors = []
            else:
                colors = _resolve_dynamic_palette_colors(palette, raw_colors)
            color_temperature = (
                None if palette is None or len(palette.colors) <= 1 else palette.color_temperature
            )
            speed = float(user_input[CONF_SPEED])

        if errors:
            return None
        palette_id = palette.palette_id if palette else f"custom:{ulid_now()}"
        self._manager.async_update_palettes(
            [
                Palette(
                    palette_id=palette_id,
                    name=name,
                    source=PaletteSource.CUSTOM,
                    colors=colors,
                    speed=speed,
                    color_temperature=color_temperature,
                )
            ]
        )
        self._sync_zone_assignment(palette_id, "palettes", user_input)
        return self._async_save()

    async def _async_save_smart_scene_input(
        self,
        schedule: SmartSceneSchedule | None,
        user_input: dict[str, Any],
        errors: dict[str, str],
    ) -> ConfigFlowResult | None:
        """Validate and persist a custom 24-hour smart scene submission."""
        if schedule is None and len(self._manager.custom_smart_scenes) >= MAX_CUSTOM_SMART_SCENES:
            errors["base"] = "too_many_smart_scenes"
        name = user_input[CONF_NAME].strip()
        own_key = None if schedule is None else schedule.key
        if name_err := self._name_error(name, own_key, self._manager.zones.values()):
            errors[CONF_NAME] = name_err

        transition = _validate_smart_transition_value(user_input[CONF_TRANSITION])
        if transition is None:
            errors[CONF_TRANSITION] = "invalid_transition"

        allowed_scenes = {option["value"] for option in self._shared_slot_scene_options()}
        slots, slot_err = _parse_smart_slots_input(
            user_input[CONF_SLOTS],
            allowed_scenes,
            0 if transition is None else transition,
            transition_valid=transition is not None,
        )
        if slot_err is not None:
            errors[CONF_SLOTS] = slot_err

        if errors or transition is None or slots is None:
            return None

        new_schedule = SmartSceneSchedule(
            key=schedule.key if schedule is not None else f"smart:{ulid_now()}",
            slots=slots,
            transition=transition,
            name=name,
        )
        await self._manager.async_save_custom_smart_scene(
            "", new_schedule, add_to_zone=False, add_to_all_zones=False
        )
        self._sync_zone_assignment(new_schedule.key, "smart_scenes", user_input)
        return self._async_save()

    @callback
    def _smart_slots_selector(self, slot_labels: dict[str, str]) -> ObjectSelector:
        """Return the `ObjectSelector` for editing custom 24-hour schedule slots."""
        return ObjectSelector(
            ObjectSelectorConfig(
                multiple=True,
                translation_key="smart_slot",
                label_field=CONF_SCENE,
                description_field=CONF_KIND,
                fields={
                    CONF_KIND: ObjectSelectorField(
                        selector=SelectSelector(
                            SelectSelectorConfig(
                                options=[
                                    SelectOptionDict(
                                        value=kind.value, label=slot_labels[kind.value]
                                    )
                                    for kind in TimeSlotKind
                                ],
                                translation_key="slot_kind",
                            )
                        ),
                        required=True,
                        default=TimeSlotKind.TIME.value,
                    ),
                    CONF_TIME: ObjectSelectorField(selector=TimeSelector(), required=False),
                    CONF_OFFSET_MINUTES: ObjectSelectorField(
                        selector=NumberSelector(
                            NumberSelectorConfig(
                                min=-MAX_SOLAR_OFFSET_MINUTES,
                                max=MAX_SOLAR_OFFSET_MINUTES,
                                step=1,
                                unit_of_measurement="min",
                                mode=NumberSelectorMode.BOX,
                            )
                        ),
                        required=False,
                        default=0,
                    ),
                    CONF_SCENE: ObjectSelectorField(
                        selector=SelectSelector(
                            SelectSelectorConfig(options=self._shared_slot_scene_options())
                        ),
                        required=True,
                    ),
                },
            )
        )

    @callback
    def _custom_scene_schema(
        self, palette: Palette | None, *, slot_labels: dict[str, str] | None = None
    ) -> probatio.Schema:
        """Build the conditional custom scene schema for `add_palette` or `palette`."""
        type_options = (
            [SCENE_TYPE_STATIC, SCENE_TYPE_DYNAMIC, SCENE_TYPE_SMART]
            if slot_labels is not None
            else [SCENE_TYPE_STATIC, SCENE_TYPE_DYNAMIC]
        )
        initial_type = (
            SCENE_TYPE_STATIC if palette is None or len(palette.colors) <= 1 else SCENE_TYPE_DYNAMIC
        )
        static_visible: FieldCondition = {"field": CONF_SCENE_TYPE, "value": SCENE_TYPE_STATIC}
        dynamic_visible: FieldCondition = {"field": CONF_SCENE_TYPE, "value": SCENE_TYPE_DYNAMIC}
        fields: dict[Any, Any] = {
            data_entry_flow.Required(CONF_SCENE_TYPE, default=initial_type): SelectSelector(
                SelectSelectorConfig(
                    options=type_options,
                    mode=SelectSelectorMode.LIST,
                    translation_key="scene_type",
                )
            ),
            probatio.Required(CONF_NAME): TextSelector(),
            data_entry_flow.Required(CONF_COLOR, visible=static_visible): _static_color_selector(),
            data_entry_flow.Required(CONF_BRIGHTNESS, visible=static_visible): _BRIGHTNESS_SELECTOR,
            data_entry_flow.Required(
                CONF_COLORS, visible=dynamic_visible
            ): _dynamic_colors_selector(),
            data_entry_flow.Required(CONF_SPEED, visible=dynamic_visible): NumberSelector(
                NumberSelectorConfig(min=0, max=1, step=0.01, mode=NumberSelectorMode.SLIDER)
            ),
        }
        if slot_labels is not None:
            smart_visible: FieldCondition = {"field": CONF_SCENE_TYPE, "value": SCENE_TYPE_SMART}
            fields[data_entry_flow.Required(CONF_SLOTS, visible=smart_visible)] = (
                self._smart_slots_selector(slot_labels)
            )
            fields[data_entry_flow.Required(CONF_TRANSITION, visible=smart_visible)] = (
                _TRANSITION_SELECTOR
            )
        if entity_to_zone := self._zone_light_entities():
            fields[probatio.Optional(CONF_ZONES)] = EntitySelector(
                EntitySelectorConfig(include_entities=list(entity_to_zone), multiple=True)
            )
        if palette is not None:
            fields[probatio.Optional(CONF_DELETE)] = BooleanSelector()
        return probatio.Schema(fields)

    @callback
    def _custom_scene_defaults(self, palette: Palette | None) -> dict[str, Any]:
        """Return suggested values for all branches of `add_palette` or `palette`."""
        entity_to_zone = self._zone_light_entities()
        if palette is None:
            defaults: dict[str, Any] = {
                CONF_SCENE_TYPE: SCENE_TYPE_STATIC,
                CONF_COLOR: list(_DEFAULT_STATIC_RGB),
                CONF_BRIGHTNESS: STATIC_DEFAULT_BRIGHTNESS,
                CONF_COLORS: [dict(item) for item in _DEFAULT_DYNAMIC_COLORS],
                CONF_SPEED: DEFAULT_SPEED,
                CONF_SLOTS: [
                    _serialize_slot_for_form(slot) for slot in SMART_SCENES["natural_light"].slots
                ],
                CONF_TRANSITION: DEFAULT_SMART_TRANSITION,
            }
            if entity_to_zone:
                defaults[CONF_ZONES] = []
            return defaults

        defaults = {
            CONF_SCENE_TYPE: (
                SCENE_TYPE_STATIC if len(palette.colors) <= 1 else SCENE_TYPE_DYNAMIC
            ),
            CONF_NAME: palette.name,
            CONF_COLOR: _static_color_suggested_value(palette),
            CONF_BRIGHTNESS: palette.colors[0].brightness,
            CONF_COLORS: _dynamic_colors_suggested_value(palette),
            CONF_SPEED: palette.speed,
        }
        if entity_to_zone:
            defaults[CONF_ZONES] = [
                entity_id
                for entity_id, zid in entity_to_zone.items()
                if palette.palette_id in self._zones[zid].palettes
            ]
        return defaults

    async def _async_custom_scene_form(
        self, step_id: str, palette: Palette | None, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Show and handle the unified form for adding or editing a custom scene."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if palette is not None and user_input.get(CONF_DELETE):
                if self._manager.is_scene_in_smart_schedules(palette.palette_id):
                    errors[CONF_DELETE] = "scene_in_use"
                else:
                    self._delete_custom_palettes([palette.palette_id])
                    return self._async_save()
            elif palette is None and user_input.get(CONF_SCENE_TYPE) == SCENE_TYPE_SMART:
                if result := await self._async_save_smart_scene_input(None, user_input, errors):
                    return result
            elif result := self._save_palette_input(palette, user_input, errors):
                return result
        else:
            self._refresh_zones()

        slot_labels = await self._async_slot_translations() if palette is None else None
        schema = self._custom_scene_schema(palette, slot_labels=slot_labels)
        defaults = self._custom_scene_defaults(palette)
        suggested = defaults if user_input is None else {**defaults, **user_input}
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    @callback
    def _save_captured_scene_input(
        self,
        zone: ZoneConfig,
        scene: CapturedScene | None,
        user_input: dict[str, Any],
        errors: dict[str, str],
    ) -> bool:
        """Validate and apply a saved scene submission on `zone`; return whether it succeeded."""
        name = user_input[CONF_NAME].strip()
        own_key = None if scene is None else scene.key
        if name_err := self._name_error(name, own_key, [zone]):
            errors[CONF_NAME] = name_err
            return False
        try:
            saved = self._manager.build_captured_scene(
                zone, scene, name, replace=bool(user_input.get(CONF_REPLACE))
            )
        except HomeAssistantError:
            errors["base"] = "capture_failed"
            return False
        if saved is None:
            errors["base"] = "too_many_scenes"
            return False
        if scene is None:
            zone.captured_scenes.append(saved)
        else:
            zone.captured_scenes[zone.captured_scenes.index(scene)] = saved
        self._dirty_zone_ids.add(zone.zone_id)
        return True

    async def _async_captured_scene_form(
        self, step_id: str, scene: CapturedScene | None, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Show and handle the form of a saved scene; the zone's Save stores the change."""
        zone = self._current_zone
        errors: dict[str, str] = {}
        if user_input is not None:
            if scene is not None and user_input.get(CONF_DELETE):
                if self._manager.is_scene_in_smart_schedules(scene.key, [zone]):
                    errors[CONF_DELETE] = "scene_in_use"
                else:
                    zone.captured_scenes.remove(scene)
                    self._dirty_zone_ids.add(zone.zone_id)
                    return await self.async_step_zone()
            elif self._save_captured_scene_input(zone, scene, user_input, errors):
                return await self.async_step_zone()
        schema = CAPTURED_SCENE_SCHEMA
        values: dict[str, Any] = {}
        if scene is not None:
            schema = schema.extend(
                {
                    probatio.Optional(CONF_REPLACE): BooleanSelector(),
                    probatio.Optional(CONF_DELETE): BooleanSelector(),
                }
            )
            values = {CONF_NAME: scene.name}
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, user_input or values),
            errors=errors,
        )

    async def _async_slot_form(
        self, step_id: str, slot_index: int | None, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Show and handle the form to add or edit a smart scene schedule slot."""
        zone = self._current_zone
        schedule = self._current_smart_schedule
        remaining = [slot for index, slot in enumerate(schedule.slots) if index != slot_index]
        scene_options = self._slot_scene_options(zone)
        allowed_scenes = {option["value"] for option in scene_options}
        errors: dict[str, str] = {}
        if user_input is not None:
            new_slot, errors = self._parse_slot_input(zone, user_input, allowed_scenes)
            if new_slot is not None and not errors:
                new_slots = _place_slot(
                    remaining,
                    new_slot,
                    after_slot=user_input.get(CONF_AFTER_SLOT),
                    previous_index=slot_index,
                )
                error = smart_schedule_error(new_slots, schedule.transition)
                if error is None:
                    self._set_smart_schedule(replace(schedule, slots=new_slots))
                    return await self.async_step_smart_scene()
                errors[_slot_error_field(error, new_slot.kind)] = error

        labels = await self._async_slot_translations()
        after_options = [
            SelectOptionDict(value=AFTER_SLOT_START, label=labels["start"]),
            *(
                SelectOptionDict(value=str(index), label=self._slot_label(zone, slot, labels))
                for index, slot in enumerate(remaining)
            ),
        ]
        schema = probatio.Schema(
            {
                probatio.Required(CONF_KIND): SelectSelector(
                    SelectSelectorConfig(
                        options=[kind.value for kind in TimeSlotKind],
                        translation_key="slot_kind",
                    )
                ),
                data_entry_flow.Optional(
                    CONF_TIME, visible={"field": CONF_KIND, "value": TimeSlotKind.TIME.value}
                ): TimeSelector(),
                data_entry_flow.Optional(
                    CONF_OFFSET_MINUTES,
                    visible={
                        "field": CONF_KIND,
                        "operator": ConditionOperator.NOT_EQ,
                        "value": TimeSlotKind.TIME.value,
                    },
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=-MAX_SOLAR_OFFSET_MINUTES,
                        max=MAX_SOLAR_OFFSET_MINUTES,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                data_entry_flow.Optional(
                    CONF_AFTER_SLOT,
                    visible={
                        "field": CONF_KIND,
                        "operator": ConditionOperator.NOT_EQ,
                        "value": TimeSlotKind.TIME.value,
                    },
                ): SelectSelector(SelectSelectorConfig(options=after_options)),
                probatio.Required(CONF_SCENE): SelectSelector(
                    SelectSelectorConfig(options=scene_options)
                ),
            }
        )
        values = self._slot_suggested_values(schedule.slots, slot_index, allowed_scenes)
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, user_input or values),
            errors=errors,
        )

    @callback
    def _parse_slot_input(
        self,
        zone: ZoneConfig,
        user_input: dict[str, Any],
        allowed_scenes: set[str],
    ) -> tuple[SmartSceneSlot | None, dict[str, str]]:
        """Validate slot form input and return the slot or field errors."""
        errors: dict[str, str] = {}
        kind = TimeSlotKind(user_input[CONF_KIND])
        scene_key: str = user_input[CONF_SCENE]
        if (
            scene_key not in allowed_scenes
            or self._manager.resolve_scene_kind(zone, scene_key) not in ALLOWED_SMART_SLOT_KINDS
        ):
            errors[CONF_SCENE] = "invalid_scene"
        if kind is TimeSlotKind.TIME:
            raw_time = user_input.get(CONF_TIME)
            if not raw_time:
                errors[CONF_TIME] = "invalid_time"
                return None, errors
            parsed = cv.time(raw_time)
            return SmartSceneSlot(TimeSlotKind.TIME, scene_key, parsed.hour, parsed.minute), errors
        raw_offset = user_input.get(CONF_OFFSET_MINUTES, 0)
        offset_minutes = 0 if raw_offset is None else round(raw_offset)
        return SmartSceneSlot(kind, scene_key, offset_minutes=offset_minutes), errors

    @callback
    def _slot_suggested_values(
        self,
        slots: Sequence[SmartSceneSlot],
        slot_index: int | None,
        allowed_scenes: set[str],
    ) -> dict[str, Any]:
        """Return initial suggested values for the slot add/edit form."""
        if slot_index is None:
            return {
                CONF_KIND: TimeSlotKind.TIME.value,
                CONF_OFFSET_MINUTES: 0,
            }
        current = slots[slot_index]
        values: dict[str, Any] = {
            CONF_KIND: current.kind.value,
            CONF_OFFSET_MINUTES: current.offset_minutes,
            CONF_AFTER_SLOT: AFTER_SLOT_START if slot_index == 0 else str(slot_index - 1),
        }
        if current.kind is TimeSlotKind.TIME:
            values[CONF_TIME] = f"{current.hour:02d}:{current.minute:02d}:00"
        if current.scene_key in allowed_scenes:
            values[CONF_SCENE] = current.scene_key
        return values

    @callback
    def _shared_slot_scene_options(self) -> list[SelectOptionDict]:
        """Return shared standard whites and palettes allowed in custom 24-hour slots."""
        standard = [
            SelectOptionDict(value=key, label=label)
            for key, label in self._manager.standard_scene_names().items()
        ]
        palettes = self._palette_options(self._manager.palettes.values())
        return [*standard, *palettes]

    @callback
    def _slot_scene_options(self, zone: ZoneConfig) -> list[SelectOptionDict]:
        """Return the closed union of scenes allowed as smart scene slot targets."""
        standard = [
            SelectOptionDict(value=key, label=label)
            for key, label in self._manager.standard_scene_names().items()
        ]
        saved = [
            SelectOptionDict(value=scene.key, label=scene.name) for scene in zone.captured_scenes
        ]
        palettes = self._palette_options(self._manager.palettes.values())
        return [*standard, *saved, *palettes]

    async def _async_slot_translations(self) -> dict[str, str]:
        """Return translated labels for solar anchors and list-start placement."""
        if self._slot_translations is None:
            translations = await async_get_translations(
                self.hass, self.hass.config.language, "selector", [DOMAIN]
            )
            prefix = f"component.{DOMAIN}.selector."
            self._slot_translations = {
                "time": translations.get(f"{prefix}slot_kind.options.time", "Fixed time"),
                "sunrise": translations.get(f"{prefix}slot_kind.options.sunrise", "Sunrise"),
                "sunset": translations.get(f"{prefix}slot_kind.options.sunset", "Sunset"),
                "start": translations.get(f"{prefix}after_slot.options.start", "Start of day"),
                "list_start": translations.get(
                    f"{prefix}after_scene.options.start", "Start of list"
                ),
            }
        return self._slot_translations

    @callback
    def _current_default_scenes(self) -> list[str]:
        """Return the working default scene list, initializing from options on first access."""
        if self._default_scenes is None:
            self._default_scenes = self._manager.default_zone_scenes()
        return self._default_scenes

    @callback
    def _scene_labels(self) -> dict[str, str]:
        """Return display labels for shared library scenes keyed by scene key."""
        return {key: label for _, key, label in self._manager.available_scene_options()}

    @callback
    def _numbered_scenes(self, keys: Sequence[str]) -> str:
        """Return a 1-based numbered Markdown list of scene labels, or `-` when empty."""
        labels = self._scene_labels()
        return "\n".join(f"{i}. {labels.get(key, key)}" for i, key in enumerate(keys, 1)) or "-"

    @callback
    def _slot_label(self, zone: ZoneConfig, slot: SmartSceneSlot, labels: dict[str, str]) -> str:
        """Return a human-readable summary of one smart scene slot."""
        if slot.kind is TimeSlotKind.TIME:
            time_part = f"{slot.hour:02d}:{slot.minute:02d}"
        else:
            anchor = labels["sunrise"] if slot.kind is TimeSlotKind.SUNRISE else labels["sunset"]
            time_part = f"{anchor} {slot.offset_minutes:+d} min" if slot.offset_minutes else anchor
        scene_name = self._manager.scene_label(zone, slot.scene_key) or slot.scene_key
        return f"{time_part} — {scene_name}"

    @callback
    def _refresh_zones(self) -> None:
        """Refresh non-dirty local zone copies from current config entry options."""
        current_zones = self._load_current_zones()
        for zone_id in list(self._zones):
            if zone_id not in current_zones and zone_id not in self._dirty_zone_ids:
                del self._zones[zone_id]
        for zone_id, zone in current_zones.items():
            if zone_id not in self._dirty_zone_ids and zone_id not in self._deleted_zone_ids:
                self._zones[zone_id] = zone

    @callback
    def _zone_light_entities(self) -> dict[str, str]:
        """Return `{entity_id: zone_id}` for zones whose light entity resolves."""
        registry = er.async_get(self.hass)
        return {
            entity_id: zone.zone_id
            for zone in self._zones.values()
            if (entity_id := er.async_resolve_entity_id(registry, zone.entity_id)) is not None
        }

    @callback
    def _zone_options(self) -> list[SelectOptionDict]:
        """Return the current zones as selector options."""
        return [
            SelectOptionDict(value=zone_id, label=self._zone_name(zone))
            for zone_id, zone in self._zones.items()
        ]

    @callback
    def _scene_selector(self) -> SelectSelector:
        """Return a multi-select selector of all shared library scenes."""
        options = [
            SelectOptionDict(value=key, label=label)
            for _, key, label in self._manager.available_scene_options()
        ]
        return SelectSelector(SelectSelectorConfig(options=options, multiple=True))

    @callback
    def _load_current_zones(self) -> dict[str, ZoneConfig]:
        """Return the zones currently stored in the config entry options by zone id."""
        return {
            zone.zone_id: zone
            for zone in map(ZoneConfig.from_dict, self.config_entry.options.get(CONF_ZONES, []))
        }

    @callback
    def _async_save(self) -> ConfigFlowResult:
        """Save the options; a changed zone setup reloads the integration."""
        merged = self._load_current_zones()
        for zone_id in self._deleted_zone_ids:
            merged.pop(zone_id, None)
        for zone_id in self._dirty_zone_ids:
            if (zone := self._zones.get(zone_id)) is not None:
                merged[zone_id] = zone
        return self.async_create_entry(
            data={**self._options, CONF_ZONES: [z.to_dict() for z in merged.values()]}
        )

    @callback
    def _zone_name(self, zone: ZoneConfig) -> str:
        """Return the name of a zone's ZHA group or light."""
        if zone.group_id is not None:
            return async_group_name(self.hass, zone.group_id) or f"0x{zone.group_id:04x}"
        entity_id = er.async_resolve_entity_id(er.async_get(self.hass), zone.entity_id)
        if not entity_id:
            return zone.zone_id
        return display_name(self.hass, entity_id, include_device=True)

    @callback
    def _lamp_names(self, zone: ZoneConfig) -> dict[str, str]:
        """Return the names of a zone's lamps by IEEE, empty when its group or light is gone."""
        try:
            lamps = async_zone_lamps(self.hass, zone)
        except HomeAssistantError:
            return {}
        return {lamp.ieee: display_name(self.hass, lamp.entity_id) for lamp in lamps}

    @callback
    def _palette_selector(
        self, palettes: Iterable[Palette], *, multiple: bool = False
    ) -> SelectSelector:
        """Return a selector of palettes by name."""
        return SelectSelector(
            SelectSelectorConfig(options=self._palette_options(palettes), multiple=multiple)
        )

    @callback
    def _palette_options(self, palettes: Iterable[Palette]) -> list[SelectOptionDict]:
        """Return palettes as selector options, sorted by name."""
        return sorted(
            (
                SelectOptionDict(
                    value=palette.palette_id, label=self._manager.palette_name(palette)
                )
                for palette in palettes
            ),
            key=lambda option: option["label"].casefold(),
        )


def _slot_error_field(error: str, kind: TimeSlotKind) -> str:
    """Map a smart-schedule validation error code to the slot form field or `base`."""
    if error == "duplicate_slot_time":
        return CONF_TIME if kind is TimeSlotKind.TIME else CONF_OFFSET_MINUTES
    if error == "slot_gap_too_small":
        return CONF_TIME if kind is TimeSlotKind.TIME else "base"
    return "base"


def _nominal_minutes(slot: SmartSceneSlot) -> int:
    """Return nominal chronological minutes for default slot placement."""
    if slot.kind is TimeSlotKind.TIME:
        return slot_minutes(slot)
    return max(
        0,
        min(_MINUTES_PER_DAY - 1, _NOMINAL_SOLAR_MINUTES[slot.kind] + slot.offset_minutes),
    )


def _move_scene(scenes: Sequence[str], scene_key: str, after_key: str) -> list[str]:
    """Move `scene_key` in `scenes` to the start or immediately after `after_key`."""
    if scene_key not in scenes or scene_key == after_key:
        return list(scenes)
    remaining = [key for key in scenes if key != scene_key]
    index = (
        0
        if after_key == AFTER_SCENE_START or after_key not in remaining
        else remaining.index(after_key) + 1
    )
    remaining.insert(index, scene_key)
    return remaining


def _place_slot(
    remaining: Sequence[SmartSceneSlot],
    slot: SmartSceneSlot,
    *,
    after_slot: str | None,
    previous_index: int | None,
) -> tuple[SmartSceneSlot, ...]:
    """Insert `slot` into `remaining`, keeping fixed slots in 00:00 chronological order."""
    preferred: int | None = None
    if after_slot == AFTER_SLOT_START:
        preferred = 0
    elif after_slot is not None and after_slot.isdigit():
        preferred = min(int(after_slot) + 1, len(remaining))
    elif previous_index is not None:
        preferred = min(previous_index, len(remaining))

    if slot.kind is not TimeSlotKind.TIME:
        if preferred is not None:
            index = preferred
        else:
            target_nominal = _nominal_minutes(slot)
            index = min(
                (
                    pos
                    for pos, other in enumerate(remaining)
                    if _nominal_minutes(other) > target_nominal
                ),
                default=len(remaining),
            )
        return (*remaining[:index], slot, *remaining[index:])

    target = slot_minutes(slot)
    last_before = max(
        (
            index
            for index, other in enumerate(remaining)
            if other.kind is TimeSlotKind.TIME and slot_minutes(other) < target
        ),
        default=None,
    )
    first_after = min(
        (
            index
            for index, other in enumerate(remaining)
            if other.kind is TimeSlotKind.TIME and slot_minutes(other) > target
        ),
        default=None,
    )
    min_index = 0 if last_before is None else last_before + 1
    max_index = len(remaining) if first_after is None else first_after
    if preferred is not None and min_index <= preferred <= max_index:
        index = preferred
    else:
        index = min(
            (
                pos
                for pos in range(min_index, max_index)
                if _nominal_minutes(remaining[pos]) > target
            ),
            default=max_index,
        )
    return (*remaining[:index], slot, *remaining[index:])


def _serialized_selector(selector: Selector[Any]) -> dict[str, Any]:
    """Return the serialized inner selector dict for `ChooseSelectorChoiceConfig`."""
    return dict(selector.serialize()["selector"])


def _static_color_selector() -> ChooseSelector:
    """Return the RGB or Kelvin colour selector for static custom scenes."""
    return ChooseSelector(
        ChooseSelectorConfig(
            translation_key="static_color",
            choices={
                "color": ChooseSelectorChoiceConfig(
                    selector=_serialized_selector(ColorRGBSelector())
                ),
                "color_temp": ChooseSelectorChoiceConfig(
                    selector=_serialized_selector(
                        ColorTempSelector(
                            ColorTempSelectorConfig(
                                unit=ColorTempSelectorUnit.KELVIN,
                                min=MIN_KELVIN,
                                max=MAX_KELVIN,
                            )
                        )
                    )
                ),
            },
        )
    )


def _dynamic_colors_selector() -> ObjectSelector:
    """Return the repeatable RGB + brightness selector for dynamic custom scenes."""
    return ObjectSelector(
        ObjectSelectorConfig(
            multiple=True,
            translation_key="palette_color",
            fields={
                CONF_COLOR: ObjectSelectorField(
                    selector=ColorRGBSelector(),
                    required=True,
                    default=[255, 178, 94],
                ),
                CONF_BRIGHTNESS: ObjectSelectorField(
                    selector=_BRIGHTNESS_SELECTOR,
                    required=True,
                    default=DEFAULT_BRIGHTNESS,
                ),
            },
        )
    )


def _serialize_slot_for_form(slot: SmartSceneSlot) -> dict[str, Any]:
    """Serialize one `SmartSceneSlot` into a form dict for `ObjectSelector`."""
    data: dict[str, Any] = {
        CONF_KIND: slot.kind.value,
        CONF_SCENE: slot.scene_key,
    }
    if slot.kind is TimeSlotKind.TIME:
        data[CONF_TIME] = f"{slot.hour:02d}:{slot.minute:02d}:00"
    else:
        data[CONF_OFFSET_MINUTES] = slot.offset_minutes
    return data


def _static_color_suggested_value(palette: Palette) -> int | list[int]:
    """Return the initial Kelvin or RGB suggested value for editing a palette in static mode."""
    if (
        palette.color_temperature is not None
        and len(palette.colors) == 1
        and MIN_KELVIN
        <= (kelvin := color_temperature_mired_to_kelvin(palette.color_temperature.mirek))
        <= MAX_KELVIN
    ):
        return kelvin
    return list(color_xy_to_RGB(palette.colors[0].x, palette.colors[0].y))


def _dynamic_colors_suggested_value(palette: Palette) -> list[dict[str, Any]]:
    """Return the initial `ObjectSelector` rows for editing a palette in dynamic mode."""
    if len(palette.colors) >= MIN_DYNAMIC_COLORS:
        return [
            {
                CONF_COLOR: list(color_xy_to_RGB(color.x, color.y)),
                CONF_BRIGHTNESS: color.brightness,
            }
            for color in palette.colors
        ]
    first = palette.colors[0]
    return [
        {
            CONF_COLOR: list(color_xy_to_RGB(first.x, first.y)),
            CONF_BRIGHTNESS: first.brightness,
        },
        {CONF_COLOR: [138, 77, 255], CONF_BRIGHTNESS: STATIC_DEFAULT_BRIGHTNESS},
    ]


def _resolve_static_palette(
    palette: Palette | None,
    raw_color: list[int] | float,
    brightness: float,
) -> tuple[list[PaletteColor], ColorTemperature | None]:
    """Resolve a static RGB or Kelvin selection into `(colors, color_temperature)`."""
    if isinstance(raw_color, list):
        if (
            palette is not None
            and palette.colors
            and list(color_xy_to_RGB(palette.colors[0].x, palette.colors[0].y)) == raw_color
        ):
            x, y = palette.colors[0].x, palette.colors[0].y
            color_temp = (
                ColorTemperature(mirek=palette.color_temperature.mirek, brightness=brightness)
                if palette.color_temperature is not None
                else None
            )
        else:
            x, y = color_RGB_to_xy(raw_color[0], raw_color[1], raw_color[2])
            color_temp = None
    else:
        kelvin = round(raw_color)
        red, green, blue = color_temperature_to_rgb(kelvin)
        x, y = color_RGB_to_xy(round(red), round(green), round(blue))
        color_temp = ColorTemperature(
            mirek=color_temperature_kelvin_to_mired(kelvin),
            brightness=brightness,
        )
    return [PaletteColor(x, y, brightness)], color_temp


def _resolve_dynamic_palette_colors(
    palette: Palette | None,
    raw_colors: list[dict[str, Any]],
) -> list[PaletteColor]:
    """Resolve dynamic `ObjectSelector` colour rows, preserving exact xy when RGB is unchanged."""
    colors: list[PaletteColor] = []
    for index, item in enumerate(raw_colors):
        rgb: list[int] = item[CONF_COLOR]
        brightness = float(item[CONF_BRIGHTNESS])
        if (
            palette is not None
            and index < len(palette.colors)
            and list(color_xy_to_RGB(palette.colors[index].x, palette.colors[index].y)) == rgb
        ):
            x, y = palette.colors[index].x, palette.colors[index].y
        else:
            x, y = color_RGB_to_xy(rgb[0], rgb[1], rgb[2])
        colors.append(PaletteColor(x, y, brightness))
    return colors


def _validate_smart_transition_value(raw_transition: object) -> int | None:
    """Return an integer transition in `0..MAX_SMART_TRANSITION`, or None if invalid."""
    if (
        isinstance(raw_transition, bool)
        or not isinstance(raw_transition, int | float)
        or not math.isfinite(raw_transition)
        or not float(raw_transition).is_integer()
    ):
        return None
    transition = round(raw_transition)
    return transition if 0 <= transition <= MAX_SMART_TRANSITION else None


def _parse_one_smart_slot(
    item: dict[str, Any], allowed_scenes: set[str]
) -> tuple[SmartSceneSlot | None, str | None]:
    """Parse and validate a single `ObjectSelector` slot row."""
    slot: SmartSceneSlot | None = None
    error: str | None = None
    try:
        kind = TimeSlotKind(item[CONF_KIND])
    except ValueError:
        return None, "invalid_slot"

    scene_key = str(item.get(CONF_SCENE, ""))
    if scene_key not in allowed_scenes:
        error = "invalid_scene"
    elif kind is TimeSlotKind.TIME:
        raw_time = item.get(CONF_TIME)
        if not raw_time:
            error = "invalid_time"
        else:
            try:
                parsed_time = cv.time(raw_time)
            except probatio.Invalid:
                error = "invalid_time"
            else:
                slot = SmartSceneSlot(
                    TimeSlotKind.TIME, scene_key, parsed_time.hour, parsed_time.minute
                )
    else:
        raw_offset = item.get(CONF_OFFSET_MINUTES, 0)
        if (
            isinstance(raw_offset, bool)
            or not isinstance(raw_offset, int | float)
            or not -MAX_SOLAR_OFFSET_MINUTES
            <= (offset := round(raw_offset))
            <= MAX_SOLAR_OFFSET_MINUTES
        ):
            error = "invalid_slot"
        else:
            slot = SmartSceneSlot(kind, scene_key, offset_minutes=offset)
    return slot, error


def _parse_smart_slots_input(
    raw_slots: list[dict[str, Any]],
    allowed_scenes: set[str],
    transition: int,
    *,
    transition_valid: bool = True,
) -> tuple[tuple[SmartSceneSlot, ...] | None, str | None]:
    """Parse and validate `ObjectSelector` slot rows against schedule rules."""
    parsed: list[SmartSceneSlot] = []
    for item in raw_slots:
        slot, err = _parse_one_smart_slot(item, allowed_scenes)
        if err is not None or slot is None:
            return None, err
        parsed.append(slot)
    slots = tuple(parsed)
    effective_transition = transition if transition_valid else 0
    if (err := smart_schedule_error(slots, effective_transition)) is not None:
        return None, err
    return slots, None
