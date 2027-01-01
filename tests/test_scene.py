"""The scene entities of the zones' palettes and the activate service."""

from collections.abc import Callable
import logging
import sys
from unittest.mock import AsyncMock

from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.scenic_zha.builtin import STANDARD_SCENES, async_scene_names
from custom_components.scenic_zha.const import ATTR_SCENE_KEY, CONF_ZONES, DOMAIN
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.models import (
    Lamp,
    SmartSceneSchedule,
    SmartSceneSlot,
    TimeSlotKind,
)
from custom_components.scenic_zha.protocol import dynamic_palette_payload
from custom_components.scenic_zha.scene import ZoneScene

from .common import (
    GROUP,
    PALETTE_COLORS,
    SELECT,
    ZONE_ID,
    FakeTransport,
    palette,
    register_zha_lamps,
    set_palettes,
)

SCENE_A = "scene.zone_group_custom_a"
SCENE_B = "scene.zone_group_custom_b"
SCENE_BLOSSOM = "scene.zone_group_blossom"
SCENE_COOL_BRIGHT = "scene.zone_group_cool_bright"
SCENE_RELAX = "scene.zone_group_relax"


async def test_zone_without_palettes_and_removes_unoffered_scenes(
    hass: HomeAssistant, loaded: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    kept = {entity_id: entity_registry.async_get(entity_id).id for entity_id in (SCENE_A, SELECT)}
    await _offer(hass, loaded, ["custom:a"])
    assert entity_registry.async_get(SCENE_B) is None
    # neither platform removed the other's entities
    assert {
        entity_id: entity_registry.async_get(entity_id).id for entity_id in (SCENE_A, SELECT)
    } == kept

    await _offer(hass, loaded, [])
    scenes = [
        entity.unique_id
        for entity in er.async_entries_for_config_entry(entity_registry, loaded.entry_id)
        if entity.domain == "scene"
    ]
    assert sorted(scenes) == sorted(f"dd92_{key}" for key in STANDARD_SCENES)
    assert hass.states.get(SELECT).attributes["options"] == [
        *loaded.runtime_data.standard_scene_names().values(),
        "off",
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
        "off",
    ]
    manager = loaded.runtime_data
    assert manager.resolve_scene_key(manager.zones[ZONE_ID], "Dimmed") == "dimmed"
    # a language without translations gets the English names
    german = await async_scene_names(hass, "de")
    assert german["rolling_hills"] == "Rolling hills"
    assert german["natures_colours"] == "Nature's colours"


async def test_turn_on_activate_service_and_failed_start(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: SCENE_B, "transition": 2.5}, blocking=True
    )
    assert transport.groupcasts == [
        (GROUP, dynamic_palette_payload(0, 0x80, PALETTE_COLORS, speed=0.5, transition=25))
    ]
    assert [call.data["transition"] for call in calls] == [2.5, 2.5]
    assert hass.states.get(SCENE_B).state != STATE_UNKNOWN

    transport.groupcasts.clear()
    calls.clear()
    await hass.services.async_call(
        DOMAIN,
        "activate",
        {ATTR_ENTITY_ID: SCENE_A, "speed": 0.25, "brightness": 50, "transition": 1.5},
        blocking=True,
    )
    assert transport.groupcasts == [
        (
            GROUP,
            dynamic_palette_payload(
                0, 0x81, PALETTE_COLORS, speed=0.25, brightness=50, transition=15
            ),
        )
    ]
    assert [(call.data["brightness"], call.data["transition"]) for call in calls] == [
        (50, 1.5),
        (50, 1.5),
    ]
    assert hass.states.get(SCENE_A).state != STATE_UNKNOWN

    for bad in ({"speed": 1.5}, {"brightness": True}):
        with pytest.raises(probatio.Invalid):
            await hass.services.async_call(
                DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A, **bad}, blocking=True
            )

    # pins the `_async_activate` override: failed start must not record a new state
    before = hass.states.get(SCENE_A).state
    transport.async_start_dynamic = AsyncMock(side_effect=TransportError("down"))  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("scene", "turn_on", {ATTR_ENTITY_ID: SCENE_A}, blocking=True)
    assert hass.states.get(SCENE_A).state == before


@pytest.mark.usefixtures("zha", "group_device")
async def test_scene_select_sync_context_and_scene_key(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
    entity_registry: er.EntityRegistry,
) -> None:
    """ZoneScene syncs with select/context and exposes unrecorded scene_key across all kinds."""
    assert ZoneScene._unrecorded_attributes == frozenset({ATTR_SCENE_KEY})
    entry = make_entry(palettes=["custom:a", "custom:b", "blossom"])
    assert await hass.config_entries.async_setup(entry.entry_id)
    set_palettes(entry.runtime_data, [palette("custom:a"), palette("custom:b")])
    await hass.async_block_till_done()

    assert hass.states.get(SCENE_RELAX).attributes[ATTR_SCENE_KEY] == "relax"
    assert hass.states.get(SCENE_BLOSSOM).attributes[ATTR_SCENE_KEY] == "blossom"
    assert hass.states.get(SCENE_A).attributes[ATTR_SCENE_KEY] == "custom:a"

    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: SCENE_BLOSSOM}, blocking=True
    )
    assert hass.states.get(SELECT).state == "Blossom"

    scene_ctx = Context()
    await hass.services.async_call(
        DOMAIN, "activate", {ATTR_ENTITY_ID: SCENE_A}, blocking=True, context=scene_ctx
    )
    assert hass.states.get(SELECT).state == "custom:a"
    assert hass.states.get(SELECT).context.id == scene_ctx.id

    transport.groupcasts.clear()
    scene_a_state = hass.states.get(SCENE_A).state
    select_ctx = Context()
    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: SELECT, "option": "custom:b"},
        blocking=True,
        context=select_ctx,
    )
    assert len(transport.groupcasts) == 1
    assert hass.states.get(SCENE_B).state != STATE_UNKNOWN
    assert hass.states.get(SCENE_B).context.id == select_ctx.id
    assert hass.states.get(SCENE_A).state == scene_a_state

    schedule = SmartSceneSchedule(
        key="smart:test_24hr",
        slots=(
            SmartSceneSlot(TimeSlotKind.TIME, "relax", 8, 0),
            SmartSceneSlot(TimeSlotKind.TIME, "nightlight", 22, 0),
        ),
        transition=60,
        name="My 24hr",
    )
    await entry.runtime_data.editor.async_save_custom_smart_scene(
        ZONE_ID, schedule, add_to_zone=True
    )
    await hass.async_block_till_done()
    smart_entity = entity_registry.async_get_entity_id(
        "scene", DOMAIN, f"{GROUP:04x}_smart:test_24hr"
    )
    assert smart_entity is not None
    assert hass.states.get(smart_entity).attributes[ATTR_SCENE_KEY] == "smart:test_24hr"


async def test_scenes_follow_the_library(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    manager = loaded.runtime_data
    set_palettes(manager, [palette("custom:b", name="Renamed")])
    manager.palettes.pop("custom:a", None)
    manager.library_updated()
    await hass.async_block_till_done()

    assert hass.states.get(SCENE_A) is None
    assert entity_registry.async_get(SCENE_A) is None
    assert hass.states.get(SCENE_B).name == "Zone group Renamed"
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]

    set_palettes(manager, [palette("custom:a")])
    await hass.async_block_till_done()
    assert hass.states.get(SCENE_A) is not None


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
    lamp_entries = register_zha_lamps(
        hass,
        device_registry,
        entity_registry,
        lamps,
        zha_entry=zha_entry_id,
        areas=living.id,
    )
    lamp_devs = [entry.device_id for entry in lamp_entries if entry.device_id is not None]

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


async def test_unchanged_custom_scene_skips_state_write_on_library_update(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """SIGNAL_LIBRARY_UPDATED only writes state for custom scenes whose name changed."""
    manager = loaded.runtime_data
    entity_platform = hass.data["entity_components"]["scene"]
    scene_a = entity_platform.get_entity(SCENE_A)
    scene_b = entity_platform.get_entity(SCENE_B)
    assert isinstance(scene_a, ZoneScene)
    assert isinstance(scene_b, ZoneScene)
    writes_a: list[None] = []
    writes_b: list[None] = []
    orig_a = scene_a.async_write_ha_state
    orig_b = scene_b.async_write_ha_state

    def _spy_a() -> None:
        if sys._getframe(1).f_code.co_name == "_sync_custom_name":
            writes_a.append(None)
        orig_a()

    def _spy_b() -> None:
        if sys._getframe(1).f_code.co_name == "_sync_custom_name":
            writes_b.append(None)
        orig_b()

    scene_a.async_write_ha_state = _spy_a  # type: ignore[method-assign]
    scene_b.async_write_ha_state = _spy_b  # type: ignore[method-assign]

    manager.library_updated()
    await hass.async_block_till_done()
    assert writes_a == []
    assert writes_b == []

    set_palettes(manager, [palette("custom:b", name="Renamed B")])
    await hass.async_block_till_done()
    assert writes_a == []
    assert len(writes_b) == 1
    assert hass.states.get(SCENE_B).name == "Zone group Renamed B"


async def _offer(hass: HomeAssistant, entry: MockConfigEntry, palettes: list[str]) -> None:
    """Let the zone offer these palettes, as the options flow does."""
    zone = {**entry.options[CONF_ZONES][0], "palettes": palettes}
    hass.config_entries.async_update_entry(entry, options={CONF_ZONES: [zone]})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
