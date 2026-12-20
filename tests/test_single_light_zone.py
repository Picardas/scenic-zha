"""A zone of one ZHA light next to a group zone: stored form, entities and the unicast start."""

from collections.abc import Callable
from dataclasses import replace

from homeassistant.const import ATTR_ENTITY_ID, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.scenic_zha.builtin import STANDARD_SCENES
from custom_components.scenic_zha.const import DOMAIN
from custom_components.scenic_zha.models import EffectScene, Lamp, PaletteSource, ZoneConfig
from custom_components.scenic_zha.protocol import (
    CLUSTER_SCENES,
    CMD_ENHANCED_ADD_SCENE,
    CMD_RECALL_SCENE,
    SceneContent,
    StaticSceneContent,
    add_scene_payload,
    add_static_scene_payload,
    dynamic_palette_payload,
    recall_scene_payload,
)

from .common import BLUE, GREEN, RED, SELECT, FakeTransport, lamp
from .conftest import GROUP

IEEE = lamp(1).ieee
COLORS = [RED.xy, GREEN.xy, BLUE.xy]
GROUP_ZONE = {
    "group_id": GROUP,
    "entity_id": "light.zone_group",
    "clusters": [],
    "palettes": ["custom:a", "custom:b"],
}


@pytest.fixture
def lamp_light(
    hass: HomeAssistant, device_registry: dr.DeviceRegistry, entity_registry: er.EntityRegistry
) -> er.RegistryEntry:
    """Register the device and the light of lamp 1, as ZHA does."""
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=zha_entry.entry_id, identifiers={("zha", IEEE)}, name="Lamp 01"
    )
    return entity_registry.async_get_or_create(
        "light",
        "zha",
        f"{IEEE}-11",
        suggested_object_id="lamp_01",
        config_entry=zha_entry,
        device_id=device.id,
    )


@pytest.fixture
def entry(
    make_entry: Callable[..., MockConfigEntry], lamp_light: er.RegistryEntry
) -> MockConfigEntry:
    """Return the config entry with the group zone and a zone of lamp 1 alone."""
    light_zone = {**GROUP_ZONE, "group_id": None, "entity_id": lamp_light.id, "ieee": IEEE}
    return make_entry(zones=[GROUP_ZONE, light_zone])


def test_zone_ids_and_stored_form() -> None:
    group = ZoneConfig.from_dict(GROUP_ZONE)
    assert (group.zone_id, group.unique_id) == (str(GROUP), "dd92")
    # a zone stored without them offers every standard scene and has no saved scenes
    assert group.to_dict() == {
        **GROUP_ZONE,
        "standard_scenes": list(STANDARD_SCENES),
        "captured_scenes": [],
    }

    stored = {
        **GROUP_ZONE,
        "group_id": None,
        "palettes": ["custom:a"],
        "ieee": IEEE,
        "standard_scenes": ["relax"],
        "captured_scenes": [],
    }
    single = ZoneConfig.from_dict(stored)
    assert (single.zone_id, single.unique_id) == (IEEE, IEEE)
    assert single.to_dict() == stored


async def test_entities_on_the_lamp_device(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    group_device: dr.DeviceEntry,
    lamp_light: er.RegistryEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    entities = {
        entity.unique_id: (entity.entity_id, entity.device_id)
        for entity in er.async_entries_for_config_entry(entity_registry, loaded.entry_id)
    }
    # every zone offers the standard scenes
    for key in STANDARD_SCENES:
        assert entities.pop(f"dd92_{key}") == (f"scene.zone_group_{key}", group_device.id)
        assert entities.pop(f"{IEEE}_{key}") == (f"scene.lamp_01_{key}", lamp_light.device_id)
    assert entities == {
        "dd92": (SELECT, group_device.id),
        "dd92_dynamic": ("switch.zone_group_dynamic_playback", group_device.id),
        "dd92_custom:a": ("scene.zone_group_custom_a", group_device.id),
        "dd92_custom:b": ("scene.zone_group_custom_b", group_device.id),
        "scenic_zha_scenes": ("sensor.scenic_zha_scenes", None),
        "scenic_zha_library": ("sensor.scenic_zha_library", None),
        IEEE: ("select.lamp_01_scene", lamp_light.device_id),
        f"{IEEE}_dynamic": ("switch.lamp_01_dynamic_playback", lamp_light.device_id),
        f"{IEEE}_custom:a": ("scene.lamp_01_custom_a", lamp_light.device_id),
        f"{IEEE}_custom:b": ("scene.lamp_01_custom_b", lamp_light.device_id),
    }


async def test_stale_recolour_switch_removed_on_setup(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """A leftover recolour switch entity is cleaned up automatically on setup."""
    stale = entity_registry.async_get_or_create(
        "switch",
        DOMAIN,
        f"{DOMAIN}_recolour_light_cards",
        config_entry=entry,
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entity_registry.async_get(stale.entity_id) is None


async def test_scene_starts_the_palette_with_a_unicast(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    calls = async_mock_service(hass, "light", "turn_on")
    scene = {ATTR_ENTITY_ID: "scene.lamp_01_custom_a"}
    for _ in range(2):
        await hass.services.async_call("scene", "turn_on", scene, blocking=True)

    payload = dynamic_palette_payload(0, 0x80, COLORS, speed=0.5)
    assert transport.unicasts == [(IEEE, payload), (IEEE, payload)]
    assert transport.groupcasts == []
    write = (
        IEEE,
        CMD_ENHANCED_ADD_SCENE,
        add_scene_payload(0, 0x80, SceneContent.from_xy(RED.xy, 80.0), 4),
    )
    assert transport.requests == [write]
    assert calls == []
    assert hass.states.get("select.lamp_01_scene").state == "custom:a"
    assert hass.states.get(SELECT).state == STATE_UNKNOWN

    await hass.services.async_call(
        DOMAIN, "rewrite_scenes", {ATTR_ENTITY_ID: "select.lamp_01_scene"}, blocking=True
    )
    await hass.services.async_call("scene", "turn_on", scene, blocking=True)
    assert transport.requests == [write, write]

    # the group zone holding the same lamp gets a scene id of its own
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_custom_a"}, blocking=True
    )
    assert transport.groupcasts == [(GROUP, dynamic_palette_payload(0, 0x81, COLORS, speed=0.5))]
    await loaded.runtime_data.async_save()
    slots = hass_storage[DOMAIN]["data"]["slots"]
    assert {zone: palettes["custom:a"]["scene_id"] for zone, palettes in slots.items()} == {
        IEEE: 0x80,
        str(GROUP): 0x81,
    }


async def test_standard_scene_is_stored_in_group_zero_and_recalled_with_a_unicast(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport
) -> None:
    scene = {ATTR_ENTITY_ID: "scene.lamp_01_relax"}
    for _ in range(2):
        await hass.services.async_call("scene", "turn_on", scene, blocking=True)

    relax = StaticSceneContent(level=143, mireds=447)
    assert transport.requests == [
        (IEEE, CMD_ENHANCED_ADD_SCENE, add_static_scene_payload(0, 11, relax, 4))
    ]
    recall = (IEEE, CLUSTER_SCENES, CMD_RECALL_SCENE, recall_scene_payload(0, 11))
    assert transport.commands == [recall, recall]
    assert transport.group_commands == []
    assert hass.states.get("select.lamp_01_scene").state == "Relax"

    # the group zone holding the same lamp stores it under its own group
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_relax"}, blocking=True
    )
    assert (
        IEEE,
        CMD_ENHANCED_ADD_SCENE,
        add_static_scene_payload(GROUP, 11, relax, 4),
    ) in transport.requests

    # rewriting the single light forgets only its own scenes
    transport.requests.clear()
    await hass.services.async_call(
        DOMAIN, "rewrite_scenes", {ATTR_ENTITY_ID: "select.lamp_01_scene"}, blocking=True
    )
    await hass.services.async_call(
        "scene", "turn_on", {ATTR_ENTITY_ID: "scene.zone_group_relax"}, blocking=True
    )
    assert transport.requests == []
    await hass.services.async_call("scene", "turn_on", scene, blocking=True)
    assert transport.requests == [
        (IEEE, CMD_ENHANCED_ADD_SCENE, add_static_scene_payload(0, 11, relax, 4))
    ]


async def test_editing_a_shared_effect_refreshes_every_room_running_it(
    hass: HomeAssistant, loaded: MockConfigEntry, transport: FakeTransport, lamps: list[Lamp]
) -> None:
    manager = loaded.runtime_data
    effect = EffectScene(
        key="effect:glow",
        base="candle",
        xy=RED.xy,
        brightness=40.0,
        speed=0.5,
        name="Glow",
        source=PaletteSource.CUSTOM,
    )
    await manager.async_save_custom_effect(IEEE, effect, add_to_zone=True)
    for item in lamps:
        hass.states.async_set(item.entity_id, STATE_ON)
    await manager.async_activate(str(GROUP), effect.key)
    transport.clear()

    # edited from the room of lamp 1, which shows the group's effect
    await manager.async_save_custom_effect(IEEE, replace(effect, xy=BLUE.xy))

    # the whole group is refreshed once, and the room of lamp 1 still mirrors it
    assert {ieee for ieee, *_ in transport.signify_commands} == {item.ieee for item in lamps}
    assert len(transport.signify_commands) == 2 * len(lamps)
    assert manager.zone_record(str(GROUP)).active_key == effect.key
    assert manager.zone_record(IEEE).active_key == effect.key
