"""Config and options flow."""

import json
import re
from typing import Any
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry, get_schema_suggested_value

from custom_components.scenic_zha.builtin import (
    PALETTES_FILE,
    STANDARD_SCENES,
)
from custom_components.scenic_zha.const import (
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
from custom_components.scenic_zha.manager import zone_stored_scene_ids
from custom_components.scenic_zha.models import (
    DEFAULT_ZONE_SCENES,
    Lamp,
    LampKind,
    SmartSceneSettings,
    StandardSceneSettings,
    ZoneConfig,
)

from .common import lamp, schema_field
from .conftest import GROUP, INTEGRATION, ZONE_ID


@pytest.mark.usefixtures("zha")
async def test_user_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {CONF_ZONES: []}


async def test_user_flow_without_zha(hass: HomeAssistant) -> None:
    hass.config.components.add("zha")
    with patch(f"{INTEGRATION}.config_flow.async_zha_ready", return_value=False):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "zha_not_ready"


async def test_user_flow_aborts_when_zha_scenes_present(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=LEGACY_DOMAIN).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "zha_scenes_present"


async def test_light_correction(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    controller = lamp(3, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
    hass.states.async_set("light.lamp_03", "on", {"friendly_name": "Strip"})
    with patch(
        f"{INTEGRATION}.config_flow.async_color_temperature_lights",
        return_value={"light.lamp_03": controller},
    ):
        result = await _menu(hass, loaded, "light_correction")
        assert schema_field(result, "light").config["include_entities"] == ["light.lamp_03"]
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"light": "light.lamp_03"}
        )
        assert result["step_id"] == "warmest_white"
        # whole Kelvin values warmer than 300 mired and colder than the warmest setting
        assert result["description_placeholders"] == {
            "light": "Strip",
            "min": "2021",
            "max": "3333",
        }
        selector = schema_field(result, "warmest_white")
        assert selector.config["min"] == 2021
        assert selector.config["max"] == 3333
        for kelvin in (0, 2020, 2020.4, 3333.6, 3334):
            with pytest.raises(InvalidData):
                await hass.config_entries.options.async_configure(
                    result["flow_id"], {"warmest_white": kelvin}
                )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"warmest_white": 2021.4}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"] == dict(loaded.options)
        assert loaded.options[CONF_CORRECTIONS] == {controller.ieee: 2021}
        await hass.async_block_till_done()

        # the current correction is shown, and an empty value clears it
        result = await _menu(hass, loaded, "light_correction")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"light": "light.lamp_03"}
        )
        assert get_schema_suggested_value(result["data_schema"].schema, "warmest_white") == 2021
        result = await hass.config_entries.options.async_configure(result["flow_id"], {})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"] == dict(loaded.options)
        assert loaded.options[CONF_CORRECTIONS] == {}


async def test_light_correction_caps_wide_range_lamp(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    wide = lamp(3, LampKind.COLOR_TEMP, signify=True, min_mireds=50, max_mireds=1000)
    hass.states.async_set("light.lamp_03", "on", {"friendly_name": "LTA015"})
    with patch(
        f"{INTEGRATION}.config_flow.async_color_temperature_lights",
        return_value={"light.lamp_03": wide},
    ):
        result = await _menu(hass, loaded, "light_correction")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"light": "light.lamp_03"}
        )
        assert result["description_placeholders"] == {
            "light": "LTA015",
            "min": "2001",
            "max": "3333",
        }
        with pytest.raises(InvalidData):
            await hass.config_entries.options.async_configure(
                result["flow_id"], {"warmest_white": 1500}
            )


async def test_light_correction_filters_cool_only_lights(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    cool = lamp(3, LampKind.COLOR_TEMP, signify=False, max_mireds=300)
    warm = lamp(4, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
    with patch(
        f"{INTEGRATION}.config_flow.async_color_temperature_lights",
        return_value={"light.lamp_03": cool},
    ):
        result = await _menu(hass, loaded, "light_correction")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_color_temperature_lights"

    with patch(
        f"{INTEGRATION}.config_flow.async_color_temperature_lights",
        return_value={"light.lamp_03": cool, "light.lamp_04": warm},
    ):
        result = await _menu(hass, loaded, "light_correction")
    assert schema_field(result, "light").config["include_entities"] == ["light.lamp_04"]


async def test_reset_room_without_zones_aborts(
    hass: HomeAssistant, empty_entry: MockConfigEntry
) -> None:
    result = await _menu(hass, empty_entry, "default_scenes")
    result = await _flow_steps(result, hass, {"next_step_id": "reset_room"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_rooms"


async def test_options_substep_aborts_when_unloaded_mid_flow(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    result = await _menu(hass, loaded, "default_scenes")
    assert await hass.config_entries.async_unload(loaded.entry_id)
    result = await _flow_steps(result, hass, {"next_step_id": "reset_room"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_loaded"


@pytest.mark.parametrize("language", ["en", "nl"])
def test_menu_titles_take_no_placeholders(language: str) -> None:
    path = PALETTES_FILE.parent / "translations" / f"{language}.json"
    translations = json.loads(path.read_text())
    steps = [*translations["config"]["step"].items(), *translations["options"]["step"].items()]
    # the frontend shows a menu title without the step's description placeholders
    assert not [
        step_id
        for step_id, step in steps
        if "menu_options" in step and "{" in step.get("title", "")
    ]


@pytest.mark.parametrize("language", ["en", "nl"])
def test_translations_contain_no_html(language: str) -> None:
    path = PALETTES_FILE.parent / "translations" / f"{language}.json"
    stack: list[Any] = [json.loads(path.read_text())]
    html_strings: list[str] = []
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, str) and re.search(r"<[^>]+>", item):
            html_strings.append(item)
    assert not html_strings


def test_stored_scene_ids_keeps_standard_scenes_used_by_smart_scenes() -> None:
    zone = ZoneConfig(
        group_id=GROUP,
        entity_id="light.zone_group",
        standard_scenes=["dimmed"],
        smart_scenes=["natural_light"],
    )
    expected_keys = ("dimmed", "nightlight", "energize", "concentrate", "read", "relax", "rest")
    assert zone_stored_scene_ids(zone) == {STANDARD_SCENES[key].scene_id for key in expected_keys}


async def test_default_scenes_config_flow_and_reset(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    manager = loaded.runtime_data
    result = await _menu(hass, loaded, "default_scenes")
    assert result["menu_options"] == [
        "edit_default_scenes",
        "reset_room",
        "reset_default_scenes",
        "init",
    ]

    # Submit saves, keeping the order added, and returns to the menu
    result = await _flow_steps(result, hass, {"next_step_id": "edit_default_scenes"})
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == list(
        DEFAULT_ZONE_SCENES
    )
    result = await _flow_steps(result, hass, {"scenes": ["custom:a", "candle", "relax"]})
    assert result["step_id"] == "default_scenes"
    assert loaded.options[CONF_DEFAULT_SCENES] == ["custom:a", "candle", "relax"]
    assert manager.default_zone_scenes() == ["custom:a", "candle", "relax"]

    # Reset a Room asks first, then applies the defaults to that room
    result = await _flow_steps(result, hass, {"next_step_id": "reset_room"}, {"room": ZONE_ID})
    assert result["step_id"] == "reset_room_ask"
    assert result["menu_options"] == ["confirm_reset_room", "default_scenes"]
    assert result["description_placeholders"] == {"room": "Zone group"}
    with patch.object(manager, "async_reset_zone_scenes") as reset:
        result = await _flow_steps(result, hass, {"next_step_id": "confirm_reset_room"})
    reset.assert_awaited_once_with(ZONE_ID)
    assert result["step_id"] == "default_scenes"

    # Reset to App Defaults asks first, then drops the key
    result = await _flow_steps(result, hass, {"next_step_id": "reset_default_scenes"})
    assert result["menu_options"] == ["confirm_reset_default_scenes", "default_scenes"]
    result = await _flow_steps(result, hass, {"next_step_id": "confirm_reset_default_scenes"})
    assert result["step_id"] == "default_scenes"
    assert CONF_DEFAULT_SCENES not in loaded.options
    assert manager.default_zone_scenes() == list(DEFAULT_ZONE_SCENES)

    # Back returns to the top-level options menu
    result = await _flow_steps(result, hass, {"next_step_id": "init"})
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "init"


async def test_matched_lights(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    manager = loaded.runtime_data
    # a room with one light has nothing to match
    single = ZoneConfig(group_id=None, ieee=lamp(1).ieee, entity_id="light.lamp_01")
    manager.zones[single.zone_id] = single
    # a dormant room, whose ZHA group is gone, is left out
    dormant = ZoneConfig(group_id=GROUP + 1, entity_id="light.gone")
    manager.zones[dormant.zone_id] = dormant
    zone_lamps = manager.zone_lamps

    def _zone_lamps(zone: ZoneConfig, **kwargs: Any) -> list[Lamp]:
        if zone is dormant:
            raise HomeAssistantError("group gone")
        return zone_lamps(zone, **kwargs)

    with patch.object(manager, "zone_lamps", side_effect=_zone_lamps):
        result = await _menu(hass, loaded, "matched_lights")
    assert [o["value"] for o in schema_field(result, "room").config["options"]] == [ZONE_ID]

    result = await _flow_steps(result, hass, {"room": ZONE_ID})
    assert result["step_id"] == "matched_lights_room"
    assert schema_field(result, "lights").config["include_entities"] == [
        "light.lamp_01",
        "light.lamp_02",
        "light.lamp_03",
        "light.lamp_04",
    ]
    result = await _flow_steps(result, hass, {"lights": ["light.lamp_01", "light.lamp_02"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == dict(loaded.options)
    cluster = [lamp(1).ieee, lamp(2).ieee]
    assert manager.zones[ZONE_ID].clusters == [cluster]

    # the picker shows the saved cluster, and an empty Submit clears it
    result = await _menu(hass, loaded, "matched_lights")
    result = await _flow_steps(result, hass, {"room": ZONE_ID})
    assert get_schema_suggested_value(result["data_schema"].schema, "lights") == [
        "light.lamp_01",
        "light.lamp_02",
    ]
    result = await _flow_steps(result, hass, {"lights": []})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == dict(loaded.options)
    assert manager.zones[ZONE_ID].clusters == []

    # a room removed while the flow is open ends it
    result = await _menu(hass, loaded, "matched_lights")
    result = await _flow_steps(result, hass, {"room": ZONE_ID})
    zone = manager.zones.pop(ZONE_ID)
    result = await _flow_steps(result, hass, {"lights": []})
    manager.zones[ZONE_ID] = zone
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "room_gone"


async def test_home_assistant_options(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Home Assistant options default unset, persist values, reload suggested, and clear."""
    result = await _menu(hass, loaded, "home_assistant")
    assert result["step_id"] == "home_assistant"
    assert (
        get_schema_suggested_value(result["data_schema"].schema, CONF_RECOLOUR_LIGHT_CARDS) is False
    )
    assert (
        get_schema_suggested_value(result["data_schema"].schema, CONF_REDIRECT_OVERVIEW_LIGHTS)
        is False
    )
    assert get_schema_suggested_value(result["data_schema"].schema, CONF_AUTOMATIONS_LABEL) is None
    assert get_schema_suggested_value(result["data_schema"].schema, CONF_SCENE_IMAGES_PATH) is None

    # Invalid traversal path is rejected and keeps the form open.
    result = await _flow_steps(
        result,
        hass,
        {
            CONF_RECOLOUR_LIGHT_CARDS: False,
            CONF_REDIRECT_OVERVIEW_LIGHTS: False,
            CONF_SCENE_IMAGES_PATH: "../secrets",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_SCENE_IMAGES_PATH: "invalid_scene_images_path"}

    result = await _flow_steps(
        result,
        hass,
        {
            CONF_RECOLOUR_LIGHT_CARDS: True,
            CONF_REDIRECT_OVERVIEW_LIGHTS: True,
            CONF_AUTOMATIONS_LABEL: "scenic_zha",
            CONF_SCENE_IMAGES_PATH: "/local/scenic_zha/scenes/",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == dict(loaded.options)
    assert loaded.options[CONF_RECOLOUR_LIGHT_CARDS] is True
    assert loaded.options[CONF_REDIRECT_OVERVIEW_LIGHTS] is True
    assert loaded.options[CONF_AUTOMATIONS_LABEL] == "scenic_zha"
    assert loaded.options[CONF_SCENE_IMAGES_PATH] == "scenic_zha/scenes"

    result = await _menu(hass, loaded, "home_assistant")
    assert (
        get_schema_suggested_value(result["data_schema"].schema, CONF_RECOLOUR_LIGHT_CARDS) is True
    )
    assert (
        get_schema_suggested_value(result["data_schema"].schema, CONF_REDIRECT_OVERVIEW_LIGHTS)
        is True
    )
    assert (
        get_schema_suggested_value(result["data_schema"].schema, CONF_AUTOMATIONS_LABEL)
        == "scenic_zha"
    )
    assert (
        get_schema_suggested_value(result["data_schema"].schema, CONF_SCENE_IMAGES_PATH)
        == "scenic_zha/scenes"
    )

    result = await _flow_steps(
        result,
        hass,
        {CONF_RECOLOUR_LIGHT_CARDS: False, CONF_REDIRECT_OVERVIEW_LIGHTS: False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == dict(loaded.options)
    assert CONF_RECOLOUR_LIGHT_CARDS not in loaded.options
    assert CONF_REDIRECT_OVERVIEW_LIGHTS not in loaded.options
    assert CONF_AUTOMATIONS_LABEL not in loaded.options
    assert CONF_SCENE_IMAGES_PATH not in loaded.options


async def test_default_scenes_reset_builtin_overrides(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """Reset Built-in Scene Overrides appears only when global overrides exist and resets chosen."""
    manager = loaded.runtime_data
    # Hidden when no global overrides exist.
    result = await _menu(hass, loaded, "default_scenes")
    assert "reset_builtin_overrides" not in result["menu_options"]

    await manager.async_save_builtin_scene("relax", StandardSceneSettings(brightness=42.0))
    await manager.async_save_builtin_scene("natural_light", SmartSceneSettings(transition=120))
    assert manager.global_builtin_override_keys() == ["natural_light", "relax"]

    result = await _menu(hass, loaded, "default_scenes")
    assert result["menu_options"] == [
        "edit_default_scenes",
        "reset_room",
        "reset_default_scenes",
        "reset_builtin_overrides",
        "init",
    ]
    result = await _flow_steps(result, hass, {"next_step_id": "reset_builtin_overrides"})
    assert result["step_id"] == "reset_builtin_overrides"
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == [
        "natural_light",
        "relax",
    ]

    # Reset only natural_light; relax stays overridden and the menu item stays visible.
    result = await _flow_steps(result, hass, {"scenes": ["natural_light"]})
    assert result["step_id"] == "default_scenes"
    assert "reset_builtin_overrides" in result["menu_options"]
    assert manager.global_builtin_override_keys() == ["relax"]
    assert manager.resolve_smart_schedule("natural_light", None).transition == 60
    assert manager.zone_standard_scene(None, STANDARD_SCENES["relax"])[0].brightness == 42.0

    # Reset the remaining override; menu item disappears again.
    result = await _flow_steps(
        result, hass, {"next_step_id": "reset_builtin_overrides"}, {"scenes": ["relax"]}
    )
    assert result["step_id"] == "default_scenes"
    assert "reset_builtin_overrides" not in result["menu_options"]
    assert manager.global_builtin_override_keys() == []
    assert (
        manager.zone_standard_scene(None, STANDARD_SCENES["relax"])[0].brightness
        == STANDARD_SCENES["relax"].brightness
    )


async def _menu(hass: HomeAssistant, entry: MockConfigEntry, step: str) -> dict:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


async def _flow_steps(result: dict, hass: HomeAssistant, *inputs: dict[str, object]) -> dict:
    for user_input in inputs:
        result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)
    return result
