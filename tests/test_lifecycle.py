"""The activation lifecycle: zone records, activation outcomes, clearing and restoring zones."""

from unittest.mock import AsyncMock

from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.zha_scenes.const import DOMAIN, SIGNAL_ZONE_ACTIVATED
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.manager import (
    STORE_KEY_ZONES,
    OfferedScene,
    ZhaScenesManager,
)
from custom_components.zha_scenes.models import (
    ActivationSource,
    CapturedScene,
    SceneKind,
)

from .common import SELECT, FakeTransport, capture_signal, lamp, palette, stored_data
from .conftest import ZONE_ID


@pytest.mark.usefixtures("zha")
async def test_zone_records_are_stored_without_defaults(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict
) -> None:
    hass_storage[DOMAIN] = stored_data(
        # a zone that was deleted keeps no record
        {"palettes": [], STORE_KEY_ZONES: {"9999": {"active_key": "relax"}}}
    )
    manager = await ZhaScenesManager.async_load(hass, entry)
    await manager.async_restore()
    manager.async_update_palettes([palette()])
    await manager.async_save()
    # a zone that shows nothing known stores nothing
    assert STORE_KEY_ZONES not in hass_storage[DOMAIN]["data"]
    assert manager.zone_record("9999").is_default()

    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "custom:a", brightness=200)
    await manager.async_save()
    assert hass_storage[DOMAIN]["minor_version"] == 2
    stored = hass_storage[DOMAIN]["data"][STORE_KEY_ZONES]
    assert list(stored) == [ZONE_ID]
    assert stored[ZONE_ID] == {
        "active_key": "custom:a",
        "active_kind": "palette",
        "dynamic": True,
        "brightness": 200,
        "updated_at": stored[ZONE_ID]["updated_at"],
    }

    reloaded = await ZhaScenesManager.async_load(hass, entry)
    assert reloaded.zone_record(ZONE_ID) == manager.zone_record(ZONE_ID)

    # a cleared zone keeps only its scene as the previous one
    manager.async_clear_zone(ZONE_ID)
    await manager.async_save()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_ZONES] == {
        ZONE_ID: {"previous_key": "custom:a", "updated_at": manager.zone_record(ZONE_ID).updated_at}
    }


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_clears_a_scene_that_no_longer_exists(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    # the saved scene was deleted while Home Assistant was stopped
    hass_storage[DOMAIN] = stored_data(
        {
            "palettes": [],
            STORE_KEY_ZONES: {ZONE_ID: {"active_key": "captured:gone", "active_kind": "saved"}},
        }
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    record = entry.runtime_data.zone_record(ZONE_ID)
    assert record.active_key is None
    assert record.previous_key == "captured:gone"
    assert hass.states.get(SELECT).state == STATE_UNKNOWN
    # the lamps keep what they run
    assert not transport.sent


@pytest.mark.usefixtures("zha")
async def test_owned_start_records_the_owner_without_signal(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
    async_mock_service(hass, "light", "turn_on")
    signals = capture_signal(hass, SIGNAL_ZONE_ACTIVATED.format(ZONE_ID))
    transport.answers[lamp(2).ieee] = [None]

    async with manager._locks[ZONE_ID]:
        outcome = await manager._async_activate_locked(
            ZONE_ID,
            "custom:a",
            source=ActivationSource.SMART,
            owner_key="smart:evening",
            owner_kind=SceneKind.SMART,
            emit_activated=False,
        )

    assert signals == []
    # the dynamic lamp that could not store the scene does not animate
    assert outcome.animating == {lamp(1).entity_id}
    assert outcome.failed == {lamp(2).entity_id}
    assert set(outcome.targets) == {lamp(n).ieee for n in range(1, 5)}
    record = manager.zone_record(ZONE_ID)
    assert record.active_key == "smart:evening"
    assert record.active_kind is SceneKind.SMART
    assert record.smart_slot_scene == "custom:a"
    assert record.dynamic is True

    # a plain start signals its own key, with a context even when none was given
    await manager.async_activate(ZONE_ID, "custom:a")
    assert [key for key, _ in signals] == ["custom:a"]
    assert signals[0][1] is not None
    assert manager.zone_record(ZONE_ID).smart_slot_scene is None


@pytest.mark.usefixtures("zha")
async def test_activation_hooks_clean_up_on_transport_errors(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "custom:a")
    before_record = manager.zone_record(ZONE_ID).to_dict()
    signals = capture_signal(hass, SIGNAL_ZONE_ACTIVATED.format(ZONE_ID))

    # dispatch TransportError emits no activated signal and keeps the zone record untouched
    transport.async_start_dynamic = AsyncMock(side_effect=TransportError("down"))  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await manager.async_activate(ZONE_ID, "custom:b")
    assert signals == []
    assert manager.zone_record(ZONE_ID).to_dict() == before_record


@pytest.mark.usefixtures("zha")
async def test_unknown_key_fails_before_the_zone_is_touched(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    with pytest.raises(KeyError):
        await manager.async_activate(ZONE_ID, "custom:gone")
    assert not transport.sent
    assert manager._tracker._in_flight == {}
    assert manager.zone_record(ZONE_ID).is_default()


async def test_zone_scenes_are_ordered_with_unique_labels(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    manager = loaded.runtime_data
    zone = manager.zones[ZONE_ID]
    zone.standard_scenes = ["read", "relax"]
    zone.palettes.extend(["rolling_hills", "rolling_hills"])
    zone.captured_scenes.append(CapturedScene("captured:1", "evening", 0x20, {}))
    manager.async_update_palettes([palette("custom:b", name="Evening")])
    await hass.async_block_till_done()

    assert manager.zone_ordered_scenes(zone) == [
        OfferedScene(SceneKind.STANDARD, "relax", "Relax"),
        OfferedScene(SceneKind.STANDARD, "read", "Read"),
        OfferedScene(SceneKind.SAVED, "captured:1", "evening (saved)", "evening"),
        OfferedScene(SceneKind.PALETTE, "custom:a", "custom:a", "custom:a"),
        OfferedScene(SceneKind.PALETTE, "custom:b", "Evening (palette)", "Evening"),
        OfferedScene(SceneKind.PALETTE, "rolling_hills", "Rolling hills"),
    ]
    # the select lists both scenes of the same name
    assert hass.states.get(SELECT).attributes["options"] == [
        "Relax",
        "Read",
        "evening (saved)",
        "custom:a",
        "Evening (palette)",
        "Rolling hills",
    ]
