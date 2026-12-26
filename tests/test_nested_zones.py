"""Rooms inside a bigger zone (a Whole House) follow its scenes, 24hr timers and playback."""

from collections.abc import Callable
from datetime import UTC, datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import ATTR_XY_COLOR, DOMAIN as LIGHT_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.scenic_zha.const import (
    DOMAIN,
    SIGNAL_ZONE_ACTIVATED,
    SIGNAL_ZONE_CLEARED,
)
from custom_components.scenic_zha.manager import STORE_KEY_ZONES, ScenicZhaManager
from custom_components.scenic_zha.models import Lamp, LampKind, StandardSceneSettings

from .common import FakeTransport, capture_signal, lamp, stored_data
from .conftest import GROUP, ZONE_ID

# rooms of lamp 3 and of lamp 4, inside the Whole House group of lamps 1-4
ROOMS = (lamp(3).ieee, lamp(4).ieee)
ZONES = (ZONE_ID, *ROOMS)
ZONE = {
    "group_id": GROUP,
    "entity_id": "light.zone_group",
    "clusters": [],
    "palettes": ["custom:a"],
    "smart_scenes": ["natural_light"],
}
MORNING = datetime(2026, 4, 15, 9, 50, tzinfo=UTC)
# natural light moves from energize to concentrate
BOUNDARY = datetime(2026, 4, 15, 9, 59, tzinfo=UTC)


@pytest.fixture
def lamps() -> list[Lamp]:
    """Lamp 3 is a colour temperature lamp of another make, set through `light.turn_on`."""
    return [lamp(1), lamp(2), lamp(3, LampKind.COLOR_TEMP, signify=False), lamp(4, LampKind.COLOR)]


@pytest.fixture
def entry(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    lamps: list[Lamp],
) -> MockConfigEntry:
    """Return the entry with the Whole House and the rooms of lamp 3 and lamp 4."""
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    rooms = []
    for item in lamps[2:]:
        device = device_registry.async_get_or_create(
            config_entry_id=zha_entry.entry_id, identifiers={("zha", item.ieee)}
        )
        light = entity_registry.async_get_or_create(
            "light",
            "zha",
            f"{item.ieee}-11",
            suggested_object_id=item.entity_id.removeprefix("light."),
            config_entry=zha_entry,
            device_id=device.id,
        )
        rooms.append({**ZONE, "group_id": None, "entity_id": light.id, "ieee": item.ieee})
    return make_entry(zones=[ZONE, *rooms])


@pytest.fixture(autouse=True)
async def morning(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Run at 09:50 UTC with every lamp on."""
    freezer.move_to(MORNING)
    for n in range(1, 5):
        hass.states.async_set(lamp(n).entity_id, STATE_ON)


def _shown(manager: ScenicZhaManager) -> list[tuple[str | None, str | None]]:
    """Return the scene and 24hr slot the Whole House and its rooms show."""
    return [
        (manager.zone_record(zone_id).active_key, manager.zone_record(zone_id).smart_slot_scene)
        for zone_id in ZONES
    ]


def _timers(manager: ScenicZhaManager) -> list[bool]:
    """Return which of the Whole House and its rooms run a 24hr timer."""
    return [manager._smart_scenes.is_scheduled(zone_id) for zone_id in ZONES]


async def _fire(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, when: datetime = BOUNDARY
) -> None:
    """Move to `when`, by default the 09:59 slot boundary, and let the timers due run."""
    freezer.move_to(when)
    async_fire_time_changed(hass, when)
    await hass.async_block_till_done()


@pytest.mark.parametrize("by_hand", [False, True], ids=["room scene", "lamp by hand"])
async def test_other_rooms_keep_the_schedule_when_one_room_changes(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
    by_hand: bool,
) -> None:
    manager = loaded.runtime_data
    await manager.async_activate(ZONE_ID, "natural_light")
    assert _shown(manager) == [("natural_light", "energize")] * 3
    assert _timers(manager) == [True, False, False]

    transport.clear()
    if by_hand:
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {ATTR_ENTITY_ID: lamp(3).entity_id, ATTR_XY_COLOR: [0.3, 0.3]},
            blocking=True,
        )
        await hass.async_block_till_done()
        # the room of lamp 4 takes over without sending anything
        assert not transport.sent
    else:
        await manager.async_activate(ROOMS[0], "relax")
    room = (None, None) if by_hand else ("relax", None)
    assert _shown(manager) == [(None, None), room, ("natural_light", "energize")]
    assert _timers(manager) == [False, False, True]

    transport.clear()
    await _fire(hass, freezer)
    assert _shown(manager)[2] == ("natural_light", "concentrate")
    assert transport.sent


@pytest.mark.parametrize(
    "now", [MORNING, datetime(2026, 4, 15, 10, 30, tzinfo=UTC)], ids=["same slot", "slot moved"]
)
@pytest.mark.usefixtures("zha", "group_device")
async def test_after_a_restart_only_the_whole_house_runs_the_schedule(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
    now: datetime,
) -> None:
    freezer.move_to(now)
    record = {"active_key": "natural_light", "active_kind": "smart", "smart_slot_scene": "energize"}
    hass_storage[DOMAIN] = stored_data(
        {"palettes": [], STORE_KEY_ZONES: {zone_id: dict(record) for zone_id in ZONES}}
    )
    cleared = [capture_signal(hass, SIGNAL_ZONE_CLEARED.format(zone_id)) for zone_id in ZONES]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    # a timer, or a catch-up when the slot moved while Home Assistant was down
    assert _timers(manager) == [True, False, False]
    await _fire(hass, freezer, max(now, BOUNDARY))

    # the Whole House caught up or stepped once and its rooms followed it
    assert _shown(manager) == [("natural_light", "concentrate")] * 3
    assert _timers(manager) == [True, False, False]
    assert cleared == [[], [], []]


@pytest.mark.parametrize(
    ("key", "lamp_1", "shown", "activated"),
    [
        ("custom:a", STATE_ON, ("custom:a", None), 1),
        # lamp 1 was switched off by hand, so the step only goes to lamps 2-4
        ("natural_light", STATE_OFF, ("natural_light", "concentrate"), 0),
    ],
    ids=["palette start", "partial 24hr step"],
)
async def test_whole_house_start_keeps_its_rooms_in_step(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    key: str,
    lamp_1: str,
    shown: tuple[str, str | None],
    activated: int,
) -> None:
    manager = loaded.runtime_data
    await manager.async_activate(ZONE_ID, key)
    hass.states.async_set(lamp(1).entity_id, lamp_1)
    await hass.async_block_till_done()
    cleared = capture_signal(hass, SIGNAL_ZONE_CLEARED.format(ROOMS[0]))
    signals = capture_signal(hass, SIGNAL_ZONE_ACTIVATED.format(ROOMS[0]))

    # lamp 3 gets its colour through `light.turn_on`, which must not end its room's scene
    if key == "natural_light":
        await _fire(hass, freezer)
    else:
        await manager.async_activate(ZONE_ID, key)
    assert _shown(manager) == [shown] * 3
    assert cleared == []
    # a slot step does not count as starting the scene again
    assert len(signals) == activated


@pytest.mark.parametrize("dynamic_lamps", [STATE_ON, STATE_OFF])
async def test_pausing_the_whole_house_pauses_its_rooms(
    hass: HomeAssistant, loaded: MockConfigEntry, dynamic_lamps: str
) -> None:
    manager = loaded.runtime_data
    await manager.async_activate(ZONE_ID, "custom:a")
    for n in (1, 2):
        hass.states.async_set(lamp(n).entity_id, dynamic_lamps)
    await hass.async_block_till_done()

    await manager.async_set_playing(ZONE_ID, playing=False)
    assert [manager.is_paused(zone_id) for zone_id in ZONES] == [True] * 3
    await manager.async_set_playing(ZONE_ID, playing=True)
    assert [manager.zone_record(zone_id).dynamic for zone_id in ZONES] == [True] * 3


async def test_smart_scene_mismatch_when_slot_scene_customized(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """A room with a customized slot scene does not match the umbrella's smart scene."""
    manager = loaded.runtime_data
    whole = manager.zones[ZONE_ID]
    room = manager.zones[ROOMS[0]]
    assert manager._zone_scene_matches(whole, room, "natural_light") is True

    room.standard_settings["relax"] = StandardSceneSettings(brightness=15.0)
    assert manager._zone_scene_matches(whole, room, "natural_light") is False

    whole.standard_settings["relax"] = StandardSceneSettings(brightness=15.0)
    assert manager._zone_scene_matches(whole, room, "natural_light") is True
