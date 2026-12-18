"""Config and options flow."""

from collections.abc import Callable
import json
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import (
    FlowResultType,
    InvalidData,
    add_visible_conditions_to_serialized_schema,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.selector import EntitySelector
from homeassistant.util.color import (
    color_temperature_kelvin_to_mired,
    color_temperature_mired_to_kelvin,
)
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, get_schema_suggested_value

from custom_components.zha_scenes.builtin import (
    BUILTIN_EFFECT_KEYS,
    PALETTES_FILE,
    STANDARD_SCENES,
)
from custom_components.zha_scenes.config_flow import AFTER_SCENE_START
from custom_components.zha_scenes.const import (
    CONF_CORRECTIONS,
    CONF_DEFAULT_SCENES,
    CONF_ZONES,
    DEFAULT_SPEED,
    DOMAIN,
)
from custom_components.zha_scenes.manager import zone_stored_scene_ids
from custom_components.zha_scenes.models import (
    DEFAULT_SMART_TRANSITION,
    DEFAULT_ZONE_SCENES,
    DEFAULT_ZONE_STANDARD_SCENES,
    SMART_SCENE_KEYS,
    STANDARD_SCENE_KEYS,
    CapturedScene,
    ColorTemperature,
    LampKind,
    PaletteSource,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
    ZoneConfig,
)

from .common import GROUP_TWO, ZONE_TWO_ID, lamp, open_zone_flow, palette, schema_field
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


@pytest.fixture
async def empty_entry(
    hass: HomeAssistant, make_entry: Callable[..., MockConfigEntry], zha: None
) -> MockConfigEntry:
    """Set up an entry without zones."""
    entry = make_entry(zones=[])
    assert await hass.config_entries.async_setup(entry.entry_id)
    return entry


async def test_custom_palette_add_edit_delete(
    hass: HomeAssistant, empty_entry: MockConfigEntry
) -> None:
    manager = empty_entry.runtime_data
    two_colors = [
        {"color": [255, 0, 0], "brightness": 50},
        {"color": [0, 255, 0], "brightness": 50},
    ]
    result = await _menu(hass, empty_entry, "add_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scene_type": "dynamic", "name": "Mine", "colors": two_colors, "speed": 0.4},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    (created,) = (p for p in manager.palettes.values() if p.source is PaletteSource.CUSTOM)
    assert created.name == "Mine"
    assert [round(c.x, 3) for c in created.colors] == [0.701, 0.172]
    assert {c.brightness for c in created.colors} == {50}

    result = await _menu(hass, empty_entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": created.palette_id}
    )
    assert result["step_id"] == "palette"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scene_type": "dynamic",
            "name": "Mine",
            "colors": [{"color": [255, 0, 0], "brightness": 50}],
            "speed": 0.4,
        },
    )
    assert result["errors"] == {"colors": "invalid_dynamic_colors"}
    # zones list palettes by name, so taken palette, standard or effect names are refused
    for taken in ("blossom", "relax", "candle"):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {"scene_type": "dynamic", "name": taken, "colors": two_colors, "speed": 0.4},
        )
        assert result["errors"] == {"name": "name_taken"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scene_type": "dynamic",
            "name": "Renamed",
            "colors": [
                {"color": [255, 0, 0], "brightness": 20},
                {"color": [0, 0, 255], "brightness": 20},
                {"color": [0, 255, 0], "brightness": 20},
            ],
            "speed": 1,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    edited = manager.palettes[created.palette_id]
    assert (edited.name, len(edited.colors), edited.speed) == ("Renamed", 3, 1)

    # saving the colours as shown keeps them exactly; RGB conversion would shift them
    result = await _menu(hass, empty_entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": created.palette_id}
    )
    shown = get_schema_suggested_value(result["data_schema"].schema, "colors")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scene_type": "dynamic", "name": "Renamed", "colors": shown, "speed": 0.5},
    )
    assert [c.xy for c in manager.palettes[created.palette_id].colors] == [
        c.xy for c in edited.colors
    ]

    result = await _menu(hass, empty_entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": created.palette_id}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scene_type": "dynamic",
            "name": "Renamed",
            "colors": two_colors,
            "speed": 1,
            "delete": True,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert created.palette_id not in manager.palettes


async def test_remove_custom_palettes(hass: HomeAssistant, empty_entry: MockConfigEntry) -> None:
    manager = empty_entry.runtime_data
    result = await hass.config_entries.options.async_init(empty_entry.entry_id)
    # built-in palettes can be neither edited nor removed
    assert result["menu_options"] == [
        "add_palette",
        "add_zone",
        "default_scenes",
        "lamp_correction",
        "dashboard",
    ]

    manager.async_update_palettes([palette("custom:a", name="Mine"), palette("custom:b")])
    result = await _menu(hass, empty_entry, "remove_palettes")
    assert schema_field(result, "palettes").config["options"] == [
        {"value": "custom:b", "label": "custom:b"},
        {"value": "custom:a", "label": "Mine"},
    ]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palettes": ["custom:a"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "custom:a" not in manager.palettes
    assert "custom:b" in manager.palettes


async def test_add_zone_with_cluster(
    hass: HomeAssistant, empty_entry: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    group_light = entity_registry.async_get_or_create(
        "light", "zha", "light_zha_group_0xdd92", suggested_object_id="zone_group"
    )
    empty_entry.runtime_data.async_update_palettes([palette(name="Mine")])
    result = await _menu(hass, empty_entry, "add_zone")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"light": "light.zone_group"}
    )
    # a new zone first gets its scenes: smart scenes (Natural light chosen), then standard scenes
    # (7 app defaults chosen), then Hue effects, then every palette by name (none chosen)
    assert result["step_id"] == "zone_scenes"
    options = schema_field(result, "scenes").config["options"]
    assert [option["value"] for option in options[:3]] == list(SMART_SCENE_KEYS)
    assert options[0]["label"] == "Natural light"
    assert [option["value"] for option in options[3:13]] == list(STANDARD_SCENE_KEYS)
    assert options[4]["label"] == "Relax"
    assert [option["value"] for option in options[13:42]] == list(BUILTIN_EFFECT_KEYS)
    assert options[13]["label"] == "Candle"
    labels = [option["label"] for option in options[42:]]
    assert len(labels) == 134
    assert labels == sorted(labels, key=str.casefold)
    assert labels[:2] == ["Adrift", "Amber bloom"]
    assert "Mine" in labels
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == [
        "natural_light",
        *(k for k in STANDARD_SCENE_KEYS if k in DEFAULT_ZONE_STANDARD_SCENES),
    ]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": [*STANDARD_SCENE_KEYS, "rolling_hills"]}
    )
    assert result["type"] is FlowResultType.MENU
    assert result["step_id"] == "zone"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_cluster"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"lights": ["light.lamp_01"]}
    )
    assert result["errors"] == {"lights": "cluster_too_small"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"lights": ["light.lamp_01", "light.lamp_03"]}
    )
    assert result["step_id"] == "zone"
    assert result["description_placeholders"]["clusters"] == "- light.lamp_01, light.lamp_03"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES] == [
        {
            "group_id": GROUP,
            "entity_id": group_light.id,
            "clusters": [[lamp(1).ieee, lamp(3).ieee]],
            "palettes": ["rolling_hills"],
            "standard_scenes": list(STANDARD_SCENE_KEYS),
            "captured_scenes": [],
        }
    ]
    await hass.async_block_till_done()
    assert hass.states.get("select.scene") is not None
    assert hass.states.get("scene.rolling_hills") is not None
    # storage keys are built from the group id, so it must not stay zigpy's hex printing type
    assert type(empty_entry.runtime_data.zones[ZONE_ID].group_id) is int

    # the only ZHA group is taken now
    result = await _menu(hass, empty_entry, "add_zone")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_lights"

    result = await open_zone_flow(hass, empty_entry, "remove_clusters", zone_id=ZONE_ID)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"clusters": ["0"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "delete_zone"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES] == []


async def test_add_zone_without_palettes(
    hass: HomeAssistant, empty_entry: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    group_light = entity_registry.async_get_or_create(
        "light", "zha", "light_zha_group_0xdd92", suggested_object_id="zone_group"
    )
    result = await _menu(hass, empty_entry, "add_zone")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"light": "light.zone_group"}
    )
    # nothing chosen: the field is left out
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["step_id"] == "zone"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES] == [
        {
            "group_id": GROUP,
            "entity_id": group_light.id,
            "clusters": [],
            "palettes": [],
            "standard_scenes": [],
            "captured_scenes": [],
        }
    ]


async def test_add_single_light_zone(
    hass: HomeAssistant, empty_entry: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    light = entity_registry.async_get_or_create(
        "light", "zha", f"{lamp(1).ieee}-11", suggested_object_id="lamp_01"
    )
    hass.states.async_set("light.lamp_01", "on", {"friendly_name": "Lamp 01"})
    device_lights = {"light.lamp_01": lamp(1).ieee}
    with patch(f"{INTEGRATION}.config_flow.async_device_lights", return_value=device_lights):
        result = await _menu(hass, empty_entry, "add_zone")
        assert schema_field(result, "light").config["include_entities"] == [
            "light.zone_group",
            "light.lamp_01",
        ]
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"light": "light.lamp_01"}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"scenes": ["relax", "ibiza"]}
        )
        assert result["step_id"] == "zone"
        assert result["description_placeholders"]["zone"] == "Lamp 01"
        # a single light has nothing to cluster
        assert result["menu_options"] == ["zone_scenes", "capture_scene", "delete_zone", "save"]
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "save"}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"][CONF_ZONES] == [
            {
                "group_id": None,
                "entity_id": light.id,
                "clusters": [],
                "palettes": ["ibiza"],
                "ieee": lamp(1).ieee,
                "standard_scenes": ["relax"],
                "captured_scenes": [],
            }
        ]
        await hass.async_block_till_done()
        assert hass.states.get("select.scene") is not None

        # the light is a zone now, the group is still free
        result = await _menu(hass, empty_entry, "add_zone")
        assert schema_field(result, "light").config["include_entities"] == ["light.zone_group"]

    result = await _menu(hass, empty_entry, "edit_zone")
    assert schema_field(result, "zone").config["options"] == [
        {"value": lamp(1).ieee, "label": "Lamp 01"}
    ]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"zone": lamp(1).ieee}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "delete_zone"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES] == []


async def test_edit_zone_scenes(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    loaded.runtime_data.async_remove_palettes(["custom:a"])
    result = await open_zone_flow(hass, loaded, "zone_scenes")
    # the zone's scenes are chosen, except a palette removed from the library
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == [
        *STANDARD_SCENE_KEYS,
        "custom:b",
    ]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": [*STANDARD_SCENE_KEYS, "custom:b", "ibiza"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES][0]["palettes"] == ["custom:b", "ibiza"]
    await hass.async_block_till_done()

    # back to no palettes at all
    result = await open_zone_flow(hass, loaded, "zone_scenes")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": list(STANDARD_SCENE_KEYS)}
    )
    assert result["step_id"] == "zone"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES][0]["palettes"] == []
    # a zone tracks manual changes unless told otherwise, and stores only the other choice
    assert "track_manual_changes" not in result["data"][CONF_ZONES][0]
    await hass.async_block_till_done()


async def test_zone_can_ignore_manual_changes(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    result = await open_zone_flow(hass, loaded, "zone_scenes")
    schema = result["data_schema"].schema
    assert get_schema_suggested_value(schema, "track_manual_changes") is True
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": list(STANDARD_SCENE_KEYS), "track_manual_changes": False}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["data"][CONF_ZONES][0]["track_manual_changes"] is False
    await hass.async_block_till_done()
    assert loaded.runtime_data.zones[ZONE_ID].track_manual_changes is False


async def test_delete_zone_whose_light_is_gone(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    removed = HomeAssistantError("the zone's light was removed from ZHA")
    with patch(f"{INTEGRATION}.config_flow.async_zone_lamps", side_effect=removed):
        result = await open_zone_flow(hass, loaded)
        assert result["step_id"] == "zone"
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "delete_zone"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES] == []


async def test_lamp_correction(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    controller = lamp(3, LampKind.COLOR_TEMP, signify=False, max_mireds=495)
    hass.states.async_set("light.lamp_03", "on", {"friendly_name": "Strip"})
    # saved in their full form
    zones = [ZoneConfig.from_dict(zone).to_dict() for zone in loaded.options[CONF_ZONES]]
    with patch(
        f"{INTEGRATION}.config_flow.async_color_temperature_lights",
        return_value={"light.lamp_03": controller},
    ):
        result = await _menu(hass, loaded, "lamp_correction")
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
        for kelvin in (0, 2020, 3334):
            result = await hass.config_entries.options.async_configure(
                result["flow_id"], {"warmest_white": kelvin}
            )
            assert result["errors"] == {"warmest_white": "invalid_warmest_white"}
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"warmest_white": 2237.0}
        )
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"] == {CONF_ZONES: zones, CONF_CORRECTIONS: {controller.ieee: 2237}}
        await hass.async_block_till_done()

        # the current correction is shown, and an empty value clears it
        result = await _menu(hass, loaded, "lamp_correction")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"light": "light.lamp_03"}
        )
        assert get_schema_suggested_value(result["data_schema"].schema, "warmest_white") == 2237
        result = await hass.config_entries.options.async_configure(result["flow_id"], {})
        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"] == {CONF_ZONES: zones, CONF_CORRECTIONS: {}}


async def test_lamp_correction_without_colour_temperature_lights(
    hass: HomeAssistant, empty_entry: MockConfigEntry
) -> None:
    with patch(f"{INTEGRATION}.config_flow.async_color_temperature_lights", return_value={}):
        result = await _menu(hass, empty_entry, "lamp_correction")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_color_temperature_lights"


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
    for sel in translations.get("selector", {}).values():
        for field_meta in sel.get("fields", {}).values():
            assert isinstance(field_meta, dict)
            assert isinstance(field_meta.get("name"), str)


def test_stored_scene_ids_keeps_standard_scenes_used_by_smart_scenes() -> None:
    zone = ZoneConfig(
        group_id=GROUP,
        entity_id="light.zone_group",
        standard_scenes=["dimmed"],
        smart_scenes=["natural_light"],
    )
    expected_keys = ("dimmed", "nightlight", "energize", "concentrate", "read", "relax", "rest")
    assert zone_stored_scene_ids(zone) == {STANDARD_SCENES[key].scene_id for key in expected_keys}


async def test_options_save_keeps_zone_changes_made_while_flow_open(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    # non-zone save preserves a zone edit made from the dashboard while the flow was open
    result = await _menu(hass, loaded, "dashboard")
    loaded.runtime_data.async_save_captured_scene(
        ZONE_ID,
        CapturedScene(key="captured:live", name="Live", scene_id=0x20, lamps={}),
        is_new=True,
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"use_dashboard": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert [s["key"] for s in result["data"][CONF_ZONES][0]["captured_scenes"]] == ["captured:live"]
    await hass.async_block_till_done()

    # edit_zone re-seeds non-dirty zones from current options before editing
    result = await hass.config_entries.options.async_init(loaded.entry_id)
    loaded.runtime_data.async_save_captured_scene(
        ZONE_ID,
        CapturedScene(key="captured:live2", name="Live 2", scene_id=0x21, lamps={}),
        is_new=True,
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_zone"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"zone": ZONE_ID})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_scenes"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": [*STANDARD_SCENE_KEYS, "custom:a", "ibiza"]}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert [s["key"] for s in result["data"][CONF_ZONES][0]["captured_scenes"]] == [
        "captured:live",
        "captured:live2",
    ]
    assert result["data"][CONF_ZONES][0]["palettes"] == ["custom:a", "ibiza"]
    await hass.async_block_till_done()

    # deleting a custom palette via options also strips it from every zone's options
    result = await _menu(hass, loaded, "remove_palettes")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palettes": ["custom:a"]}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES][0]["palettes"] == ["ibiza"]


async def test_palette_edit_preserves_per_colour_brightness_and_ct(
    hass: HomeAssistant, empty_entry: MockConfigEntry
) -> None:
    manager = empty_entry.runtime_data
    original = palette("custom:a", name="Warm")
    manager.async_update_palettes([original])

    result = await _menu(hass, empty_entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": original.palette_id}
    )
    shown_colors = get_schema_suggested_value(result["data_schema"].schema, "colors")
    assert [row["brightness"] for row in shown_colors] == [c.brightness for c in original.colors]

    # empty/whitespace and over-length names are rejected
    for bad_name in ("   ", "x" * 51):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "scene_type": "dynamic",
                "name": bad_name,
                "colors": shown_colors,
                "speed": original.speed,
            },
        )
        assert result["errors"] == {"name": "invalid_name"}

    # unchanged colour rows preserve per-colour brightness, exact xy and color_temperature
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scene_type": "dynamic",
            "name": "  Warm Glow  ",
            "colors": shown_colors,
            "speed": 0.7,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    edited = empty_entry.runtime_data.palettes[original.palette_id]
    assert edited.name == "Warm Glow"
    assert edited.colors == original.colors
    assert edited.color_temperature == original.color_temperature
    assert edited.speed == 0.7

    # updating per-colour brightness still keeps exact xy and color_temperature
    result = await _menu(hass, empty_entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": original.palette_id}
    )
    updated_rows = [
        {"color": row["color"], "brightness": bri}
        for row, bri in zip(shown_colors, (45, 55, 65), strict=True)
    ]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scene_type": "dynamic", "name": "Warm Glow", "colors": updated_rows, "speed": 0.7},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    recolored = empty_entry.runtime_data.palettes[original.palette_id]
    assert [c.xy for c in recolored.colors] == [c.xy for c in original.colors]
    assert [c.brightness for c in recolored.colors] == [45, 55, 65]
    assert recolored.color_temperature == original.color_temperature

    # creating another palette when at MAX_CUSTOM_PALETTES is rejected
    with patch(f"{INTEGRATION}.config_flow.MAX_CUSTOM_PALETTES", 1):
        result = await _menu(hass, empty_entry, "add_palette")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "scene_type": "dynamic",
                "name": "Extra",
                "colors": [
                    {"color": [255, 0, 0], "brightness": 80},
                    {"color": [0, 255, 0], "brightness": 80},
                ],
                "speed": 0.5,
            },
        )
    assert result["errors"] == {"base": "too_many_palettes"}


async def test_zone_save_succeeds_when_group_is_gone(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    gone = HomeAssistantError("the zone's group was removed from ZHA")
    with (
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=gone),
        patch(f"{INTEGRATION}.config_flow.async_zone_lamps", side_effect=gone),
    ):
        result = await open_zone_flow(hass, loaded, "zone_scenes")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"scenes": ["relax"]}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "save"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_ZONES][0]["standard_scenes"] == ["relax"]


@pytest.mark.usefixtures("zha")
async def test_custom_palette_zone_assignment(
    hass: HomeAssistant, make_entry: Callable[..., MockConfigEntry]
) -> None:
    entry = make_entry(
        zones=[
            {"group_id": GROUP, "entity_id": "light.zone_group", "palettes": []},
            {"group_id": GROUP_TWO, "entity_id": "light.zone_two", "palettes": []},
        ]
    )
    assert await hass.config_entries.async_setup(entry.entry_id)

    result = await _menu(hass, entry, "add_palette")
    zones_field = schema_field(result, "zones")
    assert isinstance(zones_field, EntitySelector)
    assert zones_field.config["include_entities"] == ["light.zone_group", "light.zone_two"]
    assert zones_field.config["multiple"] is True
    serialized_entity = zones_field.serialize()["selector"]["entity"]
    assert serialized_entity["include_entities"] == ["light.zone_group", "light.zone_two"]
    assert serialized_entity["multiple"] is True
    assert get_schema_suggested_value(result["data_schema"].schema, "zones") == []
    # concurrent edit on an untouched zone is preserved when creating the palette
    entry.runtime_data.async_save_captured_scene(
        ZONE_ID,
        CapturedScene(key="captured:live", name="Live", scene_id=0x20, lamps={}),
        is_new=True,
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scene_type": "dynamic",
            "name": "Mine",
            "colors": [
                {"color": [255, 0, 0], "brightness": 50},
                {"color": [0, 255, 0], "brightness": 50},
            ],
            "speed": 0.4,
            "zones": ["light.zone_two"],
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    (created,) = (
        p for p in entry.runtime_data.palettes.values() if p.source is PaletteSource.CUSTOM
    )
    assert result["data"][CONF_ZONES][0]["palettes"] == []
    assert [s["key"] for s in result["data"][CONF_ZONES][0]["captured_scenes"]] == ["captured:live"]
    assert result["data"][CONF_ZONES][1]["palettes"] == [created.palette_id]

    result = await _menu(hass, entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": created.palette_id}
    )
    assert get_schema_suggested_value(result["data_schema"].schema, "zones") == ["light.zone_two"]
    shown_colors = get_schema_suggested_value(result["data_schema"].schema, "colors")
    entry.runtime_data.async_save_captured_scene(
        ZONE_TWO_ID,
        CapturedScene(key="captured:live2", name="Live 2", scene_id=0x21, lamps={}),
        is_new=True,
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scene_type": "dynamic",
            "name": "Mine",
            "colors": shown_colors,
            "speed": 0.4,
            "zones": ["light.zone_group"],
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert result["data"][CONF_ZONES][0]["palettes"] == [created.palette_id]
    assert result["data"][CONF_ZONES][1]["palettes"] == []
    assert [s["key"] for s in result["data"][CONF_ZONES][1]["captured_scenes"]] == [
        "captured:live2"
    ]


async def test_default_scenes_config_flow_and_reset(
    hass: HomeAssistant, empty_entry: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    entity_registry.async_get_or_create(
        "light", "zha", "light_zha_group_0xdd92", suggested_object_id="zone_group"
    )
    empty_entry.runtime_data.async_update_palettes([palette("custom:mine", name="Mine")])

    result = await _default_flow(hass, empty_entry)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == [
        "edit_default_scenes",
        "reorder_default_scenes",
        "reset_default_scenes",
        "save_default_scenes",
    ]
    default_lines = result["description_placeholders"]["scenes"].splitlines()
    assert (len(default_lines), default_lines[0], default_lines[1], default_lines[-1]) == (
        8,
        "1. Natural light",
        "2. Cool bright",
        "8. Nightlight",
    )

    result = await _flow_steps(result, hass, {"next_step_id": "edit_default_scenes"})
    assert result["step_id"] == "edit_default_scenes"
    assert "reset_defaults" not in result["data_schema"].schema
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == list(
        DEFAULT_ZONE_SCENES
    )
    result = await _flow_steps(
        result,
        hass,
        {"scenes": ["custom:mine", "candle", "relax"]},
        {"next_step_id": "reorder_default_scenes"},
    )
    assert result["step_id"] == "reorder_default_scenes"
    assert result["description_placeholders"]["scenes"] == "1. Mine\n2. Candle\n3. Relax"
    assert schema_field(result, "after_scene").config["options"][0]["value"] == AFTER_SCENE_START
    result = await _flow_steps(
        result,
        hass,
        {"scene": "relax", "after_scene": AFTER_SCENE_START},
        {"next_step_id": "reorder_default_scenes"},
        {"scene": "candle", "after_scene": "relax"},
        {"next_step_id": "reorder_default_scenes"},
        {"scene": "candle", "after_scene": "candle"},
    )
    assert result["description_placeholders"]["scenes"] == "1. Relax\n2. Candle\n3. Mine"
    await _finish_flow(result, hass, {"next_step_id": "save_default_scenes"})
    assert empty_entry.options[CONF_DEFAULT_SCENES] == ["relax", "candle", "custom:mine"]
    assert empty_entry.runtime_data.default_zone_scenes() == ["relax", "candle", "custom:mine"]

    result = await _menu(hass, empty_entry, "add_zone")
    result = await _flow_steps(result, hass, {"light": "light.zone_group"})
    assert get_schema_suggested_value(result["data_schema"].schema, "scenes") == [
        "relax",
        "candle",
        "custom:mine",
    ]
    await _finish_flow(
        result, hass, {"scenes": ["dimmed", "custom:mine"]}, {"next_step_id": "save"}
    )

    empty_entry.runtime_data.async_delete_custom_palette("custom:mine")
    assert empty_entry.runtime_data.default_zone_scenes() == ["relax", "candle"]
    await empty_entry.runtime_data.async_reset_zone_scenes(ZONE_ID)
    zone = empty_entry.runtime_data.zones[ZONE_ID]
    assert (zone.smart_scenes, zone.standard_scenes, zone.effects, zone.palettes) == (
        [],
        ["relax"],
        ["candle"],
        [],
    )

    result = await _default_flow(
        hass, empty_entry, {"next_step_id": "edit_default_scenes"}, {"scenes": []}
    )
    assert result["menu_options"] == [
        "edit_default_scenes",
        "reset_default_scenes",
        "save_default_scenes",
    ]
    assert result["description_placeholders"]["scenes"] == "-"
    await _finish_flow(result, hass, {"next_step_id": "save_default_scenes"})
    assert (
        empty_entry.options[CONF_DEFAULT_SCENES],
        empty_entry.runtime_data.default_zone_scenes(),
    ) == ([], [])

    # Same 8 app defaults in a different order must still persist CONF_DEFAULT_SCENES.
    reordered_defaults = [
        "cool_bright",
        "natural_light",
        "read",
        "concentrate",
        "energize",
        "relax",
        "rest",
        "nightlight",
    ]
    result = await _default_flow(
        hass,
        empty_entry,
        {"next_step_id": "edit_default_scenes"},
        {"scenes": list(DEFAULT_ZONE_SCENES)},
        {"next_step_id": "reorder_default_scenes"},
        {"scene": "cool_bright", "after_scene": AFTER_SCENE_START},
    )
    await _finish_flow(result, hass, {"next_step_id": "save_default_scenes"})
    assert empty_entry.options[CONF_DEFAULT_SCENES] == reordered_defaults

    # Cancelling reset preserves CONF_DEFAULT_SCENES; confirming clears it.
    result = await _default_flow(hass, empty_entry, {"next_step_id": "reset_default_scenes"})
    assert result["menu_options"] == ["confirm_reset_default_scenes", "default_scenes"]
    assert len(result["description_placeholders"]["defaults"].splitlines()) == 8
    result = await _flow_steps(
        result,
        hass,
        {"next_step_id": "default_scenes"},
        {"next_step_id": "reset_default_scenes"},
    )
    assert empty_entry.options[CONF_DEFAULT_SCENES] == reordered_defaults
    await _finish_flow(result, hass, {"next_step_id": "confirm_reset_default_scenes"})
    assert CONF_DEFAULT_SCENES not in empty_entry.options
    assert empty_entry.runtime_data.default_zone_scenes() == list(DEFAULT_ZONE_SCENES)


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


async def _finish_flow(result: dict, hass: HomeAssistant, *inputs: dict[str, object]) -> None:
    final = await _flow_steps(result, hass, *inputs)
    assert final["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def _default_flow(
    hass: HomeAssistant, entry: MockConfigEntry, *inputs: dict[str, object]
) -> dict:
    return await _flow_steps(await _menu(hass, entry, "default_scenes"), hass, *inputs)


def _serialized_visible_map(result: dict) -> dict[str, object]:
    schema = result["data_schema"]
    serialized = probatio.to_field_list(schema, custom_serializer=cv.custom_serializer)
    add_visible_conditions_to_serialized_schema(schema, serialized)
    return {field["name"]: field["visible"] for field in serialized if "visible" in field}


async def test_static_rgb_kelvin_and_static_dynamic_conversion(
    hass: HomeAssistant, empty_entry: MockConfigEntry
) -> None:
    manager = empty_entry.runtime_data
    result = await _menu(hass, empty_entry, "add_palette")
    assert _serialized_visible_map(result) == {
        "color": {"field": "scene_type", "value": "static"},
        "brightness": {"field": "scene_type", "value": "static"},
        "colors": {"field": "scene_type", "value": "dynamic"},
        "speed": {"field": "scene_type", "value": "dynamic"},
        "slots": {"field": "scene_type", "value": "smart"},
        "transition": {"field": "scene_type", "value": "smart"},
    }
    await _finish_flow(
        result,
        hass,
        {
            "scene_type": "static",
            "name": "Amber",
            "color": {"active_choice": "color", "color": [255, 120, 40]},
            "brightness": 60,
        },
    )
    (created,) = (p for p in manager.palettes.values() if p.source is PaletteSource.CUSTOM)
    assert (len(created.colors), created.colors[0].brightness, created.speed) == (
        1,
        60.0,
        DEFAULT_SPEED,
    )
    assert created.color_temperature is None
    orig_xy = created.colors[0].xy

    # Editing static RGB keeping shown RGB preserves exact xy; switching to Kelvin stores CT
    edit_res = await _flow_steps(
        await _menu(hass, empty_entry, "edit_palette"), hass, {"palette": created.palette_id}
    )
    assert _serialized_visible_map(edit_res) == {
        "color": {"field": "scene_type", "value": "static"},
        "brightness": {"field": "scene_type", "value": "static"},
        "colors": {"field": "scene_type", "value": "dynamic"},
        "speed": {"field": "scene_type", "value": "dynamic"},
    }
    schema = edit_res["data_schema"].schema
    assert get_schema_suggested_value(schema, "scene_type") == "static"
    shown_rgb = get_schema_suggested_value(schema, "color")
    await _finish_flow(
        edit_res,
        hass,
        {"scene_type": "static", "name": "Amber", "color": shown_rgb, "brightness": 40},
    )
    assert manager.palettes[created.palette_id].colors[0].xy == orig_xy
    assert manager.palettes[created.palette_id].colors[0].brightness == 40.0

    await _finish_flow(
        await _flow_steps(
            await _menu(hass, empty_entry, "edit_palette"), hass, {"palette": created.palette_id}
        ),
        hass,
        {
            "scene_type": "static",
            "name": "Amber",
            "color": {"active_choice": "color_temp", "color_temp": 2700},
            "brightness": 85,
        },
    )
    kelvin_palette = manager.palettes[created.palette_id]
    expected_mirek = color_temperature_kelvin_to_mired(2700)
    assert kelvin_palette.color_temperature == ColorTemperature(
        mirek=expected_mirek, brightness=85.0
    )

    # Re-opening Kelvin static pre-populates Kelvin + 2-row seed; converting -> Dynamic clears CT
    reopen = await _flow_steps(
        await _menu(hass, empty_entry, "edit_palette"), hass, {"palette": created.palette_id}
    )
    assert get_schema_suggested_value(
        reopen["data_schema"].schema, "color"
    ) == color_temperature_mired_to_kelvin(expected_mirek)
    assert len(get_schema_suggested_value(reopen["data_schema"].schema, "colors")) == 2
    await _finish_flow(
        reopen,
        hass,
        {
            "scene_type": "dynamic",
            "name": "Amber",
            "colors": [
                {"color": [255, 0, 0], "brightness": 70},
                {"color": [0, 0, 255], "brightness": 90},
            ],
            "speed": 0.45,
        },
    )
    dyn = manager.palettes[created.palette_id]
    assert (len(dyn.colors), dyn.speed, dyn.color_temperature) == (2, 0.45, None)

    # Convert back Dynamic -> Static preserving exact first xy
    first_xy = dyn.colors[0].xy
    back = await _flow_steps(
        await _menu(hass, empty_entry, "edit_palette"), hass, {"palette": created.palette_id}
    )
    assert get_schema_suggested_value(back["data_schema"].schema, "scene_type") == "dynamic"
    shown_first_rgb = get_schema_suggested_value(back["data_schema"].schema, "color")
    await _finish_flow(
        back,
        hass,
        {"scene_type": "static", "name": "Amber", "color": shown_first_rgb, "brightness": 55},
    )
    back_static = manager.palettes[created.palette_id]
    assert (
        len(back_static.colors),
        back_static.colors[0].xy,
        back_static.colors[0].brightness,
    ) == (
        1,
        first_xy,
        55.0,
    )


async def test_custom_smart_scene_configure_crud_and_validation(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    manager = loaded.runtime_data
    manager.zones[ZONE_ID].captured_scenes.append(
        CapturedScene(key="captured:local", name="Local", scene_id=0x20, lamps={})
    )
    result = await _menu(hass, loaded, "add_palette")
    slots_sel = schema_field(result, "slots")
    slot_scenes = {
        opt["value"] for opt in slots_sel.config["fields"]["scene"]["selector"].config["options"]
    }
    assert {"captured:local", "custom:a", "relax"} & slot_scenes == {"custom:a", "relax"}
    kind_options = slots_sel.config["fields"]["kind"]["selector"].config["options"]
    assert kind_options[0] == {"value": "time", "label": "Fixed time"}

    t_08 = {"kind": "time", "time": "08:00", "scene": "relax"}
    t_20 = {"kind": "time", "time": "20:00", "scene": "read"}
    with patch(f"{INTEGRATION}.config_flow.MAX_CUSTOM_SMART_SCENES", 0):
        blocked = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {"scene_type": "smart", "name": "Day", "slots": [t_08, t_20], "transition": 60},
        )
        assert blocked["errors"] == {"base": "too_many_smart_scenes"}
        assert get_schema_suggested_value(blocked["data_schema"].schema, "color") == [255, 178, 94]

    with pytest.raises(InvalidData):
        await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "scene_type": "smart",
                "name": "Day",
                "slots": [{"kind": "time", "time": "08:00", "scene": "captured:local"}, t_20],
                "transition": 60,
            },
        )

    bad_cases: list[tuple[list[dict[str, object]], float, dict[str, str]]] = [
        ([{"kind": "time", "scene": "relax"}, t_20], 60, {"slots": "invalid_time"}),
        ([t_08], 60, {"slots": "slot_count"}),
        (
            [
                {"kind": "sunrise", "offset_minutes": 0, "scene": "energize"},
                {"kind": "sunset", "offset_minutes": 0, "scene": "relax"},
            ],
            60,
            {"slots": "no_fixed_slot"},
        ),
        (
            [t_08, {"kind": "time", "time": "08:00", "scene": "read"}],
            60,
            {"slots": "duplicate_slot_time"},
        ),
        ([t_20, t_08], 60, {"slots": "slots_not_ascending"}),
        (
            [t_08, {"kind": "time", "time": "08:05", "scene": "read"}],
            600,
            {"slots": "slot_gap_too_small"},
        ),
        ([t_08, t_20], 30.5, {"transition": "invalid_transition"}),
    ]
    for slots_in, transition_in, expected_errors in bad_cases:
        err_res = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {"scene_type": "smart", "name": "Day", "slots": slots_in, "transition": transition_in},
        )
        assert err_res["errors"] == expected_errors

    await _finish_flow(
        result,
        hass,
        {
            "scene_type": "smart",
            "name": "All Day",
            "slots": [
                {"kind": "time", "time": "08:00", "scene": "custom:a"},
                {"kind": "sunset", "offset_minutes": -15, "scene": "relax"},
            ],
            "transition": DEFAULT_SMART_TRANSITION,
            "zones": ["light.zone_group"],
        },
    )
    (smart_key,) = manager.custom_smart_scenes
    assert manager.custom_smart_scenes[smart_key] == SmartSceneSchedule(
        key=smart_key,
        name="All Day",
        transition=DEFAULT_SMART_TRANSITION,
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "custom:a", 8, 0),
            SmartSceneSlot(TimeSlotKind.SUNSET, "relax", offset_minutes=-15),
        ),
    )
    assert smart_key in loaded.options[CONF_ZONES][0]["smart_scenes"]

    edit_menu = await _menu(hass, loaded, "edit_palette")
    assert [opt["label"] for opt in schema_field(edit_menu, "palette").config["options"]] == [
        "All Day",
        "custom:a",
        "custom:b",
    ]
    edit_smart = await _flow_steps(edit_menu, hass, {"palette": smart_key})
    assert edit_smart["step_id"] == "custom_smart_scene"
    assert get_schema_suggested_value(edit_smart["data_schema"].schema, "name") == "All Day"
    assert get_schema_suggested_value(edit_smart["data_schema"].schema, "zones") == [
        "light.zone_group"
    ]
    await _finish_flow(
        edit_smart,
        hass,
        {
            "name": "Weekday",
            "slots": [
                {"kind": "time", "time": "07:30", "scene": "custom:a"},
                {"kind": "sunset", "offset_minutes": 0, "scene": "relax"},
            ],
            "transition": 90,
            "zones": [],
        },
    )
    assert loaded.runtime_data.custom_smart_scenes[smart_key].name == "Weekday"
    assert smart_key not in loaded.options[CONF_ZONES][0].get("smart_scenes", [])


async def test_custom_smart_scene_removal_and_delete(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    manager = loaded.runtime_data
    await manager.async_save_custom_smart_scene(
        ZONE_ID,
        SmartSceneSchedule(
            key="smart:day",
            name="All Day",
            slots=(
                SmartSceneSlot(TimeSlotKind.TIME, "custom:a", 8, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "relax", 22, 0),
            ),
        ),
        add_to_zone=True,
    )

    rem = await _menu(hass, loaded, "remove_palettes")
    blocked_rem = await _flow_steps(rem, hass, {"palettes": ["custom:a"]})
    assert blocked_rem["errors"] == {"palettes": "scene_in_use"}
    await _finish_flow(rem, hass, {"palettes": ["smart:day", "custom:a"]})
    assert "smart:day" not in loaded.runtime_data.custom_smart_scenes
    assert "custom:a" not in loaded.runtime_data.palettes
    assert "custom:a" not in loaded.options[CONF_ZONES][0]["palettes"]
    assert "smart:day" not in loaded.options[CONF_ZONES][0].get("smart_scenes", [])

    # Deleting via custom_smart_scene (delete=True) preserves concurrent captured_scene additions
    await loaded.runtime_data.async_save_custom_smart_scene(
        ZONE_ID,
        SmartSceneSchedule(
            key="smart:temp",
            name="Temp",
            slots=(
                SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
                SmartSceneSlot(TimeSlotKind.TIME, "rest", 22, 0),
            ),
        ),
        add_to_zone=True,
    )
    del_flow = await _flow_steps(
        await _menu(hass, loaded, "edit_palette"), hass, {"palette": "smart:temp"}
    )
    loaded.runtime_data.async_save_captured_scene(
        ZONE_ID,
        CapturedScene(key="captured:live", name="Live", scene_id=0x22, lamps={}),
        is_new=True,
    )
    await _finish_flow(
        del_flow,
        hass,
        {
            "name": "Temp",
            "slots": [
                {"kind": "time", "time": "08:00", "scene": "relax"},
                {"kind": "time", "time": "22:00", "scene": "rest"},
            ],
            "transition": 60,
            "delete": True,
        },
    )
    assert "smart:temp" not in loaded.runtime_data.custom_smart_scenes
    assert "smart:temp" not in loaded.options[CONF_ZONES][0].get("smart_scenes", [])
    assert [s["key"] for s in loaded.options[CONF_ZONES][0]["captured_scenes"]] == ["captured:live"]


@pytest.mark.usefixtures("zha")
async def test_slot_form_visible_conditions(
    hass: HomeAssistant, make_entry: Callable[..., MockConfigEntry]
) -> None:
    entry = make_entry(smart_scenes=["natural_light"])
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await _flow_steps(
        await open_zone_flow(hass, entry, "edit_smart_scene"),
        hass,
        {"scene": "natural_light"},
        {"next_step_id": "edit_slot"},
        {"slot": "0"},
    )
    assert _serialized_visible_map(result) == {
        "time": {"field": "kind", "value": "time"},
        "offset_minutes": {"field": "kind", "operator": "not_eq", "value": "time"},
        "after_slot": {"field": "kind", "operator": "not_eq", "value": "time"},
    }
