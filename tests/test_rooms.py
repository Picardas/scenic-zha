"""Rooms found from ZHA: the stored zones follow them at setup and when the groups change."""

from collections.abc import Callable
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.zha_scenes.const import DOMAIN
from custom_components.zha_scenes.manager import STORE_KEY_ZONES, ZhaScenesManager
from custom_components.zha_scenes.models import ZoneConfig

from .common import GROUP, GROUP_TWO, INTEGRATION, ZONE_TWO_ID, lamp, stored_data
from .conftest import ZONE_ID

IEEE = lamp(1).ieee
GROUP_ZONE = {
    "group_id": GROUP,
    "entity_id": "light.zone_group",
    "clusters": [[lamp(1).ieee, lamp(2).ieee]],
    "palettes": ["custom:a"],
}


def scan(*zones: ZoneConfig, known: set[str] | None = None) -> object:
    """Patch the room scan to find `zones`."""
    return patch(
        f"{INTEGRATION}.manager.async_find_rooms",
        return_value=({zone.zone_id: zone for zone in zones}, frozenset(known or ())),
    )


def group(group_id: int) -> ZoneConfig:
    """Return the bare zone of a found group."""
    return ZoneConfig(group_id, f"light.group_{group_id}")


async def test_rooms_found_on_setup(
    hass: HomeAssistant, make_entry: Callable[..., MockConfigEntry], zha: None, group_device: object
) -> None:
    entry: MockConfigEntry = make_entry(zones=[GROUP_ZONE])
    light = ZoneConfig(None, "light.lamp_01", ieee=IEEE)
    with scan(group(GROUP), group(GROUP_TWO), light):
        assert await hass.config_entries.async_setup(entry.entry_id)
    manager = entry.runtime_data
    kept = manager.zones[ZONE_ID]
    assert (kept.palettes, kept.clusters) == (["custom:a"], GROUP_ZONE["clusters"])
    assert list(manager.zones) == [ZONE_ID, ZONE_TWO_ID, IEEE]
    for room in (manager.zones[ZONE_TWO_ID], manager.zones[IEEE]):
        assert room.offered_keys == set(manager.default_zone_scenes())
    assert [zone["group_id"] for zone in entry.options["zones"]] == [GROUP, GROUP_TWO, None]


async def test_group_change_reloads_rooms(
    hass: HomeAssistant, loaded: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    assert entity_registry.async_get_entity_id("select", DOMAIN, "dd92") is not None
    with scan(group(GROUP_TWO)):
        loaded.runtime_data.async_check_rooms()
        await hass.async_block_till_done()
    assert entity_registry.async_get_entity_id("select", DOMAIN, "dd92") is None
    assert entity_registry.async_get_entity_id("select", DOMAIN, "dd93") is not None


async def test_hand_made_zones_migrate(
    hass: HomeAssistant, make_entry: Callable[..., MockConfigEntry], zha: None, group_device: object
) -> None:
    light_zone = {**GROUP_ZONE, "group_id": None, "ieee": IEEE, "clusters": []}
    known_zone = {**GROUP_ZONE, "group_id": 0xDD94}
    entry: MockConfigEntry = make_entry(
        zones=[GROUP_ZONE, light_zone, {**GROUP_ZONE, "group_id": GROUP_TWO}, known_zone]
    )
    with (
        scan(group(GROUP), known={"56724"}),
        patch.object(
            ZhaScenesManager, "async_remove_scenes_best_effort", new_callable=AsyncMock
        ) as remove,
        patch.object(ZhaScenesManager, "_async_release_palettes", new_callable=AsyncMock) as free,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert list(entry.runtime_data.zones) == [ZONE_ID, "56724"]
    assert entry.runtime_data.zones[ZONE_ID].palettes == ["custom:a"]
    (zone, scene_ids), _ = remove.call_args
    assert (remove.call_count, zone.ieee) == (1, IEEE)
    assert scene_ids
    # the palettes of all dropped rooms are freed
    (zones,), _ = free.call_args
    assert [zone.zone_id for zone in zones] == [IEEE, ZONE_TWO_ID]


async def test_group_below_two_lights_keeps_its_data(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
    group_device: object,
    entity_registry: er.EntityRegistry,
    hass_storage: dict,
) -> None:
    """A room whose group lost its light entity stays stored and returns with its data."""
    gone = {**GROUP_ZONE, "entity_id": "0" * 32}
    entry: MockConfigEntry = make_entry(zones=[gone])
    hass_storage[DOMAIN] = stored_data(
        {STORE_KEY_ZONES: {ZONE_ID: {"active_key": "custom:a", "active_kind": "palette"}}}
    )
    with scan(known={ZONE_ID}):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entity_registry.async_get_entity_id("select", DOMAIN, "dd92") is not None
    # nothing keeps running on a room without its light
    assert entry.runtime_data.zone_record(ZONE_ID).active_key is None
    assert entry.runtime_data.zones[ZONE_ID].palettes == ["custom:a"]
    assert entry.options["zones"][0]["palettes"] == ["custom:a"]

    with scan(group(GROUP)):
        entry.runtime_data.async_check_rooms()
        await hass.async_block_till_done()
    zone = entry.runtime_data.zones[ZONE_ID]
    assert (zone.entity_id, zone.palettes) == (f"light.group_{GROUP}", ["custom:a"])
