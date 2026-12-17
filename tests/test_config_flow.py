"""Config and options flow."""

from collections.abc import Callable
import json
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import EntitySelector
import pytest
from pytest_homeassistant.common import MockConfigEntry, get_schema_suggested_value

from custom_components.zha_scenes.builtin import PALETTES_FILE, STANDARD_SCENES
from custom_components.zha_scenes.config_flow import AFTER_SCENE_START
from custom_components.zha_scenes.const import (
    CONF_CORRECTIONS,
    CONF_DEFAULT_SCENES,
    CONF_ZONES,
    DOMAIN,
)
from custom_components.zha_scenes.manager import zone_stored_scene_ids
from custom_components.zha_scenes.models import (
    DEFAULT_ZONE_SCENES,
    DEFAULT_ZONE_STANDARD_SCENES,
    EFFECT_KEYS,
    SMART_SCENE_KEYS,
    STANDARD_SCENE_KEYS,
    CapturedScene,
    LampKind,
    PaletteSource,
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
    result = await _menu(hass, empty_entry, "add_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Mine", "colors": "#ff0000 #00ff00", "speed": 0.4, "brightness": 50},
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
        {"name": "Mine", "colors": "bad", "speed": 0.4, "brightness": 50},
    )
    assert result["errors"] == {"colors": "invalid_colors"}
    # zones list palettes by name, so the name of another palette is refused
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "blossom", "colors": "#ff0000,#0000ff", "speed": 0.4, "brightness": 50},
    )
    assert result["errors"] == {"name": "name_taken"}
    # nor the name of a standard scene
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "relax", "colors": "#ff0000,#0000ff", "speed": 0.4, "brightness": 50},
    )
    assert result["errors"] == {"name": "name_taken"}
    # nor the name of a Hue effect
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "candle", "colors": "#ff0000,#0000ff", "speed": 0.4, "brightness": 50},
    )
    assert result["errors"] == {"name": "name_taken"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Renamed", "colors": "#ff0000,#0000ff,#00ff00", "speed": 1, "brightness": 20},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    edited = manager.palettes[created.palette_id]
    assert (edited.name, len(edited.colors), edited.speed) == ("Renamed", 3, 1)

    # saving the colours as shown keeps them exactly; hex RGB would shift them
    result = await _menu(hass, empty_entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": created.palette_id}
    )
    shown = get_schema_suggested_value(result["data_schema"].schema, "colors")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Renamed", "colors": shown, "speed": 0.5, "brightness": 20}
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
            "name": "Renamed",
            "colors": "#ff0000,#0000ff",
            "speed": 1,
            "brightness": 20,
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
    assert [option["value"] for option in options[13:23]] == list(EFFECT_KEYS)
    assert options[13]["label"] == "Candle"
    labels = [option["label"] for option in options[23:]]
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
    shown_brightness = get_schema_suggested_value(result["data_schema"].schema, "brightness")
    assert shown_brightness == original.colors[0].brightness

    # empty/whitespace and over-length names are rejected
    for bad_name in ("   ", "x" * 51):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                "name": bad_name,
                "colors": shown_colors,
                "speed": original.speed,
                "brightness": shown_brightness,
            },
        )
        assert result["errors"] == {"name": "invalid_name"}

    # unchanged colour text and brightness preserve per-colour brightness and color_temperature
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "name": "  Warm Glow  ",
            "colors": shown_colors,
            "speed": 0.7,
            "brightness": shown_brightness,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    edited = empty_entry.runtime_data.palettes[original.palette_id]
    assert edited.name == "Warm Glow"
    assert edited.colors == original.colors
    assert edited.color_temperature == original.color_temperature
    assert edited.speed == 0.7

    # changing brightness updates colours uniformly while still keeping exact xy and ct
    result = await _menu(hass, empty_entry, "edit_palette")
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"palette": original.palette_id}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"name": "Warm Glow", "colors": shown_colors, "speed": 0.7, "brightness": 45},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    recolored = empty_entry.runtime_data.palettes[original.palette_id]
    assert [c.xy for c in recolored.colors] == [c.xy for c in original.colors]
    assert [c.brightness for c in recolored.colors] == [45, 45, 45]
    assert recolored.color_temperature == original.color_temperature

    # creating another palette when at MAX_CUSTOM_PALETTES is rejected
    with patch(f"{INTEGRATION}.config_flow.MAX_CUSTOM_PALETTES", 1):
        result = await _menu(hass, empty_entry, "add_palette")
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {"name": "Extra", "colors": "#ff0000,#00ff00", "speed": 0.5, "brightness": 80},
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
            "name": "Mine",
            "colors": "#ff0000,#00ff00",
            "speed": 0.4,
            "brightness": 50,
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
            "name": "Mine",
            "colors": shown_colors,
            "speed": 0.4,
            "brightness": 50,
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
