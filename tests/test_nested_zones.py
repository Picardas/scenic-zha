"""Rooms inside a bigger zone (a Whole House) follow its scenes, 24hr timers and playback."""

from collections.abc import Callable
from datetime import UTC, datetime

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import ATTR_XY_COLOR, DOMAIN as LIGHT_DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_ON, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.scenic_zha.const import (
    DOMAIN,
    SIGNAL_ZONE_ACTIVATED,
    SIGNAL_ZONE_CLEARED,
)
from custom_components.scenic_zha.manager import STORE_KEY_ZONES, ScenicZhaManager
from custom_components.scenic_zha.models import Lamp, LampKind, StandardSceneSettings

from .common import (
    GROUP,
    ZONE_ID,
    FakeTransport,
    capture_signal,
    lamp,
    open_manager,
    palette,
    register_zha_lamps,
    stored_data,
)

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
    lights = register_zha_lamps(hass, device_registry, entity_registry, lamps[2:])
    rooms = [
        {**ZONE, "group_id": None, "entity_id": light.id, "ieee": item.ieee}
        for item, light in zip(lamps[2:], lights, strict=True)
    ]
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


@pytest.mark.usefixtures("zha")
async def test_other_rooms_keep_the_schedule_when_one_room_changes(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    async with open_manager(hass, entry, palettes=[palette("custom:a")], restore=True) as manager:
        for by_hand in (False, True):
            freezer.move_to(MORNING)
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


@pytest.mark.usefixtures("zha")
async def test_after_a_restart_only_the_whole_house_runs_the_schedule(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
) -> None:
    now = datetime(2026, 4, 15, 10, 30, tzinfo=UTC)
    freezer.move_to(now)
    record = {"active_key": "natural_light", "active_kind": "smart", "smart_slot_scene": "energize"}
    hass_storage[DOMAIN] = stored_data(
        {"palettes": [], STORE_KEY_ZONES: {zone_id: dict(record) for zone_id in ZONES}}
    )
    cleared = [capture_signal(hass, SIGNAL_ZONE_CLEARED.format(zone_id)) for zone_id in ZONES]
    async with open_manager(hass, entry, restore=True) as manager:
        # a catch-up timer when the slot moved while Home Assistant was down
        assert _timers(manager) == [True, False, False]
        await _fire(hass, freezer, now)

        # the Whole House caught up once and its rooms followed it
        assert _shown(manager) == [("natural_light", "concentrate")] * 3
        assert _timers(manager) == [True, False, False]
        assert cleared == [[], [], []]


@pytest.mark.usefixtures("zha")
async def test_whole_house_start_keeps_its_rooms_in_step(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    cases = (
        ("custom:a", STATE_ON, ("custom:a", None), 1),
        # lamp 1 was switched off by hand, so the step only goes to lamps 2-4
        ("natural_light", STATE_OFF, ("natural_light", "concentrate"), 0),
    )
    async with open_manager(hass, entry, palettes=[palette("custom:a")], restore=True) as manager:
        cleared = capture_signal(hass, SIGNAL_ZONE_CLEARED.format(ROOMS[0]))
        signals = capture_signal(hass, SIGNAL_ZONE_ACTIVATED.format(ROOMS[0]))
        for key, lamp_1, shown, activated in cases:
            freezer.move_to(MORNING)
            hass.states.async_set(lamp(1).entity_id, STATE_ON)
            await manager.async_activate(ZONE_ID, key)
            hass.states.async_set(lamp(1).entity_id, lamp_1)
            await hass.async_block_till_done()
            cleared.clear()
            signals.clear()

            # lamp 3 gets its colour through `light.turn_on`, which must not end its room's scene
            if key == "natural_light":
                await _fire(hass, freezer)
            else:
                await manager.async_activate(ZONE_ID, key)
            assert _shown(manager) == [shown] * 3
            assert cleared == []
            # a slot step does not count as starting the scene again
            assert len(signals) == activated


@pytest.mark.usefixtures("zha")
async def test_pausing_whole_house_and_customized_slot_mismatch(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    async with open_manager(hass, entry, palettes=[palette("custom:a")], restore=True) as manager:
        for dynamic_lamps in (STATE_ON, STATE_OFF):
            await manager.async_activate(ZONE_ID, "custom:a")
            for n in (1, 2):
                hass.states.async_set(lamp(n).entity_id, dynamic_lamps)
            await hass.async_block_till_done()

            await manager.async_set_playing(ZONE_ID, playing=False)
            assert [manager.is_paused(zone_id) for zone_id in ZONES] == [True] * 3
            await manager.async_set_playing(ZONE_ID, playing=True)
            assert [manager.zone_record(zone_id).dynamic for zone_id in ZONES] == [True] * 3

        # A room with a customized slot scene does not match the umbrella's smart scene.
        whole = manager.zones[ZONE_ID]
        room = manager.zones[ROOMS[0]]
        assert manager.zone_scene_matches(whole, room, "natural_light") is True
        room.standard_settings["relax"] = StandardSceneSettings(brightness=15.0)
        assert manager.zone_scene_matches(whole, room, "natural_light") is False
        whole.standard_settings["relax"] = StandardSceneSettings(brightness=15.0)
        assert manager.zone_scene_matches(whole, room, "natural_light") is True

        # Excluding a non-shared lamp on the umbrella keeps the inner room matching;
        # excluding the shared lamp breaks the match until both match.
        whole.scene_excluded_lamps["natural_light"] = [lamp(1).ieee]
        assert manager.zone_scene_matches(whole, room, "natural_light") is True
        whole.scene_excluded_lamps["natural_light"] = [lamp(3).ieee]
        assert manager.zone_scene_matches(whole, room, "natural_light") is False
        room.scene_excluded_lamps["natural_light"] = [lamp(3).ieee]
        assert manager.zone_scene_matches(whole, room, "natural_light") is True


@pytest.mark.usefixtures("zha")
async def test_partial_offline_umbrella_arms_and_mirrors_nested_zones_symmetrically(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    """Umbrella activation with one unresponsive lamp keeps nested mirroring symmetric."""
    async with open_manager(hass, entry, palettes=[palette("custom:a")], restore=True) as manager:
        cleared = [capture_signal(hass, SIGNAL_ZONE_CLEARED.format(zid)) for zid in ZONES]
        manager.record_dispatch_health((lamp(2).ieee,))
        transport.clear()

        await manager.async_activate(ZONE_ID, "custom:a")
        await hass.async_block_till_done()

        assert transport.groupcasts == []
        assert lamp(2).ieee not in {ieee for ieee, _ in transport.unicasts}
        assert lamp(1).ieee in {ieee for ieee, _ in transport.unicasts}
        assert _shown(manager) == [("custom:a", None)] * 3
        assert cleared == [[], [], []]


@pytest.mark.usefixtures("zha")
async def test_mirror_skips_nested_zone_whose_lock_is_held(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Parent activation skips mirroring into a child zone whose activation lock is held."""
    async with open_manager(hass, entry, palettes=[palette("custom:a")], restore=True) as manager:
        async with manager.zone_lock(ROOMS[0]):
            await manager.async_activate(ZONE_ID, "custom:a")

        assert manager.zone_record(ZONE_ID).active_key == "custom:a"
        assert manager.zone_record(ROOMS[0]).active_key is None
        assert manager.zone_record(ROOMS[1]).active_key == "custom:a"
