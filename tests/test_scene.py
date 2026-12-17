"""The scene entities of the zones' palettes and the activate service."""

import logging
from unittest.mock import AsyncMock

from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.zha_scenes.builtin import STANDARD_SCENES
from custom_components.zha_scenes.const import ATTR_SCENE_KEY, CONF_ZONES, DOMAIN
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.models import (
    Lamp,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.zha_scenes.protocol import (
    CMD_ENHANCED_ADD_SCENE,
    CMD_REMOVE_SCENE,
    dynamic_palette_payload,
    remove_scene_payload,
)
from custom_components.zha_scenes.scene import ZoneScene

from .common import BLUE, GREEN, RED, SELECT, FakeTransport, palette
from .conftest import GROUP, ZONE_ID

SCENE_A = "scene.zone_group_custom_a"
SCENE_B = "scene.zone_group_custom_b"
SCENE_BLOSSOM = "scene.zone_group_blossom"
SCENE_COOL_BRIGHT = "scene.zone_group_cool_bright"
SCENE_RELAX = "scene.zone_group_relax"
COLORS = [RED.xy, GREEN.xy, BLUE.xy]


async def test_scene_per_offered_palette(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    group_device: dr.DeviceEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    await _offer(hass, loaded, ["custom:a", "custom:b", "blossom"])

    scenes = {
        entity.entity_id: (entity.unique_id, entity.device_id)
        for entity in er.async_entries_for_config_entry(entity_registry, loaded.entry_id)
        if entity.domain == "scene"
    }
    standard = {
        f"scene.zone_group_{key}": (f"dd92_{key}", group_device.id) for key in STANDARD_SCENES
    }
    assert scenes == {
        **standard,
        SCENE_A: ("dd92_custom:a", group_device.id),
        SCENE_B: ("dd92_custom:b", group_device.id),
        SCENE_BLOSSOM: ("dd92_blossom", group_device.id),
    }
    assert hass.states.get(SCENE_BLOSSOM).name == "Zone group Blossom"
    assert hass.states.get(SCENE_COOL_BRIGHT).name == "Zone group Cool bright"


async def test_zone_without_palettes(
    hass: HomeAssistant, loaded: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    async_mock_service(hass, "light", "turn_on")
    await _offer(hass, loaded, [])

    scenes = [
        entity.unique_id
        for entity in er.async_entries_for_config_entry(entity_registry, loaded.entry_id)
        if entity.domain == "scene"
    ]
    assert sorted(scenes) == sorted(f"dd92_{key}" for key in STANDARD_SCENES)
    assert hass.states.get(SELECT).attributes["options"] == [
        *loaded.runtime_data.standard_scene_names().values()
    ]

    await hass.services.async_call(
        "select", "select_option", {ATTR_ENTITY_ID: SELECT, "option": "Nightlight"}, blocking=True
    )
    assert hass.states.get(SELECT).state == "Nightlight"
    assert hass.states.get("scene.zone_group_nightlight").state != STATE_UNKNOWN


async def test_builtin_palette_names_are_translated(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    hass.config.language = "nl"
    await _offer(hass, loaded, ["custom:a", "blossom"])

    assert hass.states.get("scene.zone_group_bloesem").name == "Zone group Bloesem"
    # registered before the language changed, so it keeps its English entity id
    assert hass.states.get(SCENE_COOL_BRIGHT).name == "Zone group Koel helder"
    assert hass.states.get(SELECT).attributes["options"] == [
        "Gedimd",
        "Ontspannen",
        "Lezen",
        "Helder",
        "Nachtlampje",
        "Concentreren",
        "Energie",
        "Rusten",
        "Koel helder",
        "Daglicht helder",
        "Bloesem",
        "custom:a",
    ]


async def test_turn_on_starts_the_palette(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: SCENE_B, "transition": 2.5}, blocking=True
    )

    assert transport.groupcasts == [
        (GROUP, dynamic_palette_payload(0, 0x80, COLORS, speed=0.5, transition=25))
    ]
    assert [call.data["transition"] for call in calls] == [2.5, 2.5]
    assert hass.states.get(SCENE_B).state != STATE_UNKNOWN


async def test_activate_service(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: SCENE_A, "speed": 0.25, "brightness": 50, "transition": 1.5},
        blocking=True,
    )

    assert transport.groupcasts == [
        (
            GROUP,
            dynamic_palette_payload(0, 0x80, COLORS, speed=0.25, brightness=50, transition=15),
        )
    ]
    assert [(call.data["brightness"], call.data["transition"]) for call in calls] == [
        (50, 1.5),
        (50, 1.5),
    ]
    assert hass.states.get(SCENE_A).state != STATE_UNKNOWN

    with pytest.raises(probatio.Invalid):
        await hass.services.async_call(
            DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, "speed": 1.5}, blocking=True
        )


async def test_select_shows_the_palette_started_last(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    async_mock_service(hass, "light", "turn_on")
    await _offer(hass, loaded, ["custom:a", "blossom"])

    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: SCENE_BLOSSOM}, blocking=True
    )
    assert hass.states.get(SELECT).state == "Blossom"

    await hass.services.async_call(DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    assert hass.states.get(SELECT).state == "custom:a"


async def test_scene_records_starts_from_the_select(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    async_mock_service(hass, "light", "turn_on")
    context = Context()
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: SELECT, "option": "custom:b"},
        blocking=True,
        context=context,
    )
    assert hass.states.get(SCENE_B).state != STATE_UNKNOWN
    assert hass.states.get(SCENE_B).context.id == context.id
    assert hass.states.get(SCENE_A).state == STATE_UNKNOWN


async def test_select_takes_the_context_of_a_scene_start(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    async_mock_service(hass, "light", "turn_on")
    context = Context()
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True, context=context
    )
    assert hass.states.get(SELECT).state == "custom:a"
    assert hass.states.get(SELECT).context.id == context.id


async def test_failed_start_is_not_recorded(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    async_mock_service(hass, "light", "turn_on")
    transport.async_start_dynamic = AsyncMock(side_effect=TransportError("down"))  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    assert hass.states.get(SCENE_A).state == STATE_UNKNOWN


async def test_scenes_follow_the_library(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    manager = loaded.runtime_data
    manager.async_update_palettes([palette("custom:b", name="Renamed")])
    manager.async_remove_palettes(["custom:a"])
    await hass.async_block_till_done()

    assert hass.states.get(SCENE_A) is None
    assert entity_registry.async_get(SCENE_A) is None
    assert hass.states.get(SCENE_B).name == "Zone group Renamed"
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]

    manager.async_update_palettes([palette("custom:a")])
    await hass.async_block_till_done()
    assert hass.states.get(SCENE_A) is not None


async def test_setup_removes_scenes_no_longer_offered(
    hass: HomeAssistant, loaded: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    kept = {entity_id: entity_registry.async_get(entity_id).id for entity_id in (SCENE_A, SELECT)}
    await _offer(hass, loaded, ["custom:a"])

    assert entity_registry.async_get(SCENE_B) is None
    # neither platform removed the other's entities
    assert {
        entity_id: entity_registry.async_get(entity_id).id for entity_id in (SCENE_A, SELECT)
    } == kept


async def test_deselected_standard_scene_is_removed(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    entity_registry: er.EntityRegistry,
    lamps: list[Lamp],
) -> None:
    async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_RELAX}, blocking=True)
    transport.requests.clear()

    kept = [key for key in STANDARD_SCENES if key != "relax"]
    await _choose(hass, loaded, [*kept, "custom:a", "custom:b"])

    assert loaded.options[CONF_ZONES][0]["standard_scenes"] == kept
    assert hass.states.get(SCENE_RELAX) is None
    assert entity_registry.async_get(SCENE_RELAX) is None
    assert "Relax" not in hass.states.get(SELECT).attributes["options"]
    # saving the zone removes it from the lamps
    assert transport.requests == [
        (zone_lamp.ieee, CMD_REMOVE_SCENE, remove_scene_payload(GROUP, 11)) for zone_lamp in lamps
    ]

    # palettes stay in the lamps; a standard scene chosen again is written at its next start
    transport.requests.clear()
    await _choose(hass, loaded, [*STANDARD_SCENES, "custom:a"])
    assert transport.requests == []
    await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_RELAX}, blocking=True)
    assert {
        ieee for ieee, command, _ in transport.requests if command == CMD_ENHANCED_ADD_SCENE
    } == {zone_lamp.ieee for zone_lamp in lamps}


async def test_scene_area_sync_and_manual_override(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
    lamps: list[Lamp],
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    living = area_registry.async_create("Living")
    kitchen = area_registry.async_create("Kitchen")
    office = area_registry.async_create("Office")
    zha_entry_id = group_device.config_entry_id
    assert zha_entry_id is not None
    lamp_devs: list[str] = []
    for idx, zone_lamp in enumerate(lamps, start=1):
        lamp_dev = device_registry.async_get_or_create(
            config_entry_id=zha_entry_id,
            identifiers={("zha", zone_lamp.ieee)},
            name=f"Lamp {idx}",
        )
        lamp_devs.append(lamp_dev.id)
        device_registry.async_update_device(lamp_dev.id, area_id=living.id)
        entity_registry.async_get_or_create(
            "light",
            "zha",
            f"{zone_lamp.ieee}-11",
            suggested_object_id=f"lamp_{idx:02d}",
            device_id=lamp_dev.id,
        )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # Single shared member-lamp area populates scene.* entities when group has no area.
    assert entity_registry.async_get("scene.zone_group_relax").area_id == living.id

    # Manual override on a specific scene.* entity stays untouched across zone area changes.
    entity_registry.async_update_entity("scene.zone_group_dimmed", area_id=office.id)

    # Group device area fallback updates synced scenes on device registry update.
    device_registry.async_update_device(group_device.id, area_id=kitchen.id)
    await hass.async_block_till_done()
    assert entity_registry.async_get("scene.zone_group_relax").area_id == kitchen.id
    assert entity_registry.async_get("scene.zone_group_dimmed").area_id == office.id

    # Group light entity area takes precedence and updates on entity registry update.
    entity_registry.async_update_entity("light.zone_group", name="Zone Light", area_id=living.id)
    await hass.async_block_till_done()
    assert entity_registry.async_get("scene.zone_group_relax").area_id == living.id

    # Multi-room umbrella (distinct lamp areas, no group area) clears synced scene areas to None.
    entity_registry.async_update_entity("light.zone_group", area_id=None)
    device_registry.async_update_device(group_device.id, area_id=None)
    device_registry.async_update_device(lamp_devs[1], area_id=kitchen.id)
    await hass.async_block_till_done()
    assert entity_registry.async_get("scene.zone_group_relax").area_id is None
    assert entity_registry.async_get("scene.zone_group_dimmed").area_id == office.id

    # Unload detaches registry listeners cleanly.
    assert await hass.config_entries.async_unload(entry.entry_id)
    entity_registry.async_update_entity("light.zone_group", area_id=living.id)
    await hass.async_block_till_done()
    assert entity_registry.async_get("scene.zone_group_relax").area_id is None


async def test_scene_exposes_unrecorded_scene_key(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """ZoneScene exposes unrecorded scene_key on built-in, custom, and 24hr scenes."""
    assert ZoneScene._unrecorded_attributes == frozenset({ATTR_SCENE_KEY})

    await _offer(hass, loaded, ["custom:a", "blossom"])
    assert hass.states.get(SCENE_RELAX).attributes[ATTR_SCENE_KEY] == "relax"
    assert hass.states.get(SCENE_BLOSSOM).attributes[ATTR_SCENE_KEY] == "blossom"
    assert hass.states.get(SCENE_A).attributes[ATTR_SCENE_KEY] == "custom:a"

    schedule = SmartSceneSchedule(
        key="smart:test_24hr",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
        ),
        transition=60,
        name="My 24hr",
    )
    await loaded.runtime_data.async_save_custom_smart_scene(ZONE_ID, schedule, add_to_zone=True)
    await hass.async_block_till_done()
    smart_entity = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_smart:test_24hr"
    )
    assert smart_entity is not None
    assert hass.states.get(smart_entity).attributes[ATTR_SCENE_KEY] == "smart:test_24hr"


async def _choose(hass: HomeAssistant, entry: MockConfigEntry, scenes: list[str]) -> None:
    """Choose the scenes the zone offers in the options flow and save the zone."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_zone"}
    )
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"zone": ZONE_ID})
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "zone_scenes"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scenes": scenes}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "save"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()


async def _offer(hass: HomeAssistant, entry: MockConfigEntry, palettes: list[str]) -> None:
    """Let the zone offer these palettes, as the options flow does."""
    zone = {**entry.options[CONF_ZONES][0], "palettes": palettes}
    hass.config_entries.async_update_entry(entry, options={CONF_ZONES: [zone]})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
