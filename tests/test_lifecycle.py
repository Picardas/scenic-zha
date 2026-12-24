"""The activation lifecycle: zone records, activation outcomes, clearing and restoring zones."""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
import json
from typing import Literal
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.scenic_zha.const import DOMAIN, SIGNAL_ZONE_ACTIVATED
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.manager import (
    SAVE_DELAY,
    STORE_KEY_ZONES,
    OfferedScene,
    ScenicZhaManager,
)
from custom_components.scenic_zha.models import (
    ActivationSource,
    CapturedScene,
    SceneKind,
)

from .common import (
    SELECT,
    FakeTransport,
    capture_signal,
    gated_group_command,
    lamp,
    palette,
    stored_data,
)
from .conftest import INTEGRATION, ZONE_ID


@pytest.mark.usefixtures("zha")
async def test_zone_records_are_stored_without_defaults(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict
) -> None:
    hass_storage[DOMAIN] = stored_data(
        # a zone that was deleted keeps no record
        {"palettes": [], STORE_KEY_ZONES: {"9999": {"active_key": "relax"}}}
    )
    manager = await ScenicZhaManager.async_load(hass, entry)
    await manager.async_restore()
    manager.async_update_palettes([palette()])
    await manager.async_save()
    # a zone that shows nothing known stores nothing
    assert STORE_KEY_ZONES not in hass_storage[DOMAIN]["data"]
    assert manager.zone_record("9999").is_default()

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

    reloaded = await ScenicZhaManager.async_load(hass, entry)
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
    manager = await ScenicZhaManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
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
    manager = await ScenicZhaManager.async_load(hass, entry)
    manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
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
    manager = await ScenicZhaManager.async_load(hass, entry)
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
    # the select lists both scenes of the same name, plus `off`
    assert hass.states.get(SELECT).attributes["options"] == [
        "Relax",
        "Read",
        "evening (saved)",
        "custom:a",
        "Evening (palette)",
        "Rolling hills",
        "off",
    ]


@pytest.mark.usefixtures("zha", "group_device")
@pytest.mark.parametrize("drained", [True, False], ids=["start ends meanwhile", "start outlives"])
async def test_reload_during_a_start_leaves_no_manager_running(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    transport: FakeTransport,
    hass_storage: dict,
    freezer: FrozenDateTimeFactory,
    drained: bool,
) -> None:
    freezer.move_to(datetime(2026, 4, 15, 9, 50, tzinfo=UTC))
    entry = make_entry(smart_scenes=["natural_light"])
    with (
        patch(f"{INTEGRATION}.manager.SHUTDOWN_DRAIN", 10 if drained else 0),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        old = entry.runtime_data
        async with gated_group_command(transport) as (entered, gate):

            class _Lock(asyncio.Lock):
                """A zone lock that lets the start go on once the shutdown waits for it."""

                async def acquire(self) -> Literal[True]:
                    if drained and self.locked():
                        gate.set()
                    return await super().acquire()

            old._locks[ZONE_ID] = _Lock()
            start = hass.async_create_task(old.async_activate(ZONE_ID, "natural_light"))
            await entered.wait()
            assert await hass.config_entries.async_reload(entry.entry_id)
            gate.set()
            await start
        new = entry.runtime_data
        new.async_update_palettes([palette("custom:new")])
        await new.async_save()
        freezer.tick(timedelta(seconds=SAVE_DELAY + 1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    # the old manager saved, watched and armed nothing after it closed
    assert "custom:new" in json.dumps(hass_storage[DOMAIN]["data"]["palettes"])
    assert not old.zone_expected_on(ZONE_ID)
    assert not old._smart_scenes.is_scheduled(ZONE_ID)
    # a start that ended while the entry unloaded carries over to the new manager
    assert new.zone_record(ZONE_ID).active_key == ("natural_light" if drained else None)
    assert new._smart_scenes.is_scheduled(ZONE_ID) is drained
