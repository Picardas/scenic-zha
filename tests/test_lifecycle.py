"""The activation lifecycle: zone records, activation outcomes, clearing and restoring zones."""

from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.zha_scenes import async_unload_entry
from custom_components.zha_scenes.const import DOMAIN, SIGNAL_ZONE_ACTIVATED
from custom_components.zha_scenes.engine import ActivationOutcome, LampTarget, TransportError
from custom_components.zha_scenes.manager import (
    STORE_KEY_ZONES,
    Activation,
    OfferedScene,
    ZhaScenesManager,
    _unique_labels,
)
from custom_components.zha_scenes.models import (
    ActivationSource,
    CapturedScene,
    LampKind,
    SceneKind,
    ZoneStateRecord,
)
from custom_components.zha_scenes.protocol import StaticSceneContent, level_from_percent

from .common import PALETTE_GRADIENT, RED, FakeTransport, lamp, palette
from .conftest import ZONE_ID

SELECT = "select.zone_group_scene"


def _stored(data: dict[str, Any]) -> dict[str, Any]:
    """Return the store of the integration at the current version, holding `data`."""
    return {"version": 1, "minor_version": 2, "key": DOMAIN, "data": data}


def _no_frames(transport: FakeTransport) -> bool:
    """Return whether nothing was sent to the lamps."""
    return not (
        transport.requests
        or transport.signify_requests
        or transport.groupcasts
        or transport.unicasts
        or transport.commands
        or transport.group_commands
        or transport.signify_commands
        or transport.signify_group_commands
    )


@pytest.mark.usefixtures("zha")
async def test_zone_records_are_stored_without_defaults(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict
) -> None:
    assert ZoneStateRecord().is_default()
    assert ZoneStateRecord().to_dict() == {}
    assert not ZoneStateRecord(dynamic_preference=False).is_default()
    record = ZoneStateRecord(active_key="relax", active_kind=SceneKind.STANDARD, brightness=10)
    assert record.to_dict() == {"active_key": "relax", "active_kind": "standard", "brightness": 10}
    # unknown fields of a later version are ignored
    assert ZoneStateRecord.from_dict({**record.to_dict(), "later": 1}) == record
    # malformed stored records fall back to defaults instead of breaking startup
    assert ZoneStateRecord.from_dict("not a dict") == ZoneStateRecord()
    assert ZoneStateRecord.from_dict({"active_key": "relax", "active_kind": "future"}) == (
        ZoneStateRecord()
    )

    for bad_zones in ("not a dict", {ZONE_ID: "not a dict"}):
        hass_storage[DOMAIN] = _stored({"palettes": [], STORE_KEY_ZONES: bad_zones})
        bad_manager = await ZhaScenesManager.async_load(hass, entry)
        assert bad_manager.zone_record(ZONE_ID).is_default()

    hass_storage[DOMAIN] = _stored(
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

    # writing a non-default record without activating works through the writer helper
    writer_manager = await ZhaScenesManager.async_load(hass, entry)
    assert writer_manager.zone_record(ZONE_ID).is_default()
    writer_manager._ensure_record(ZONE_ID).dynamic_preference = False
    assert not writer_manager.zone_record(ZONE_ID).dynamic_preference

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


def test_expected_levels() -> None:
    dynamic, relay, ambiance, other = (
        lamp(1),
        lamp(2, LampKind.ON_OFF),
        lamp(3, LampKind.COLOR_TEMP),
        lamp(4, LampKind.COLOR),
    )
    lamps = [dynamic, relay, ambiance, other]
    recall = ActivationOutcome(
        static_contents={
            dynamic.ieee: StaticSceneContent(143, 447),
            relay.ieee: StaticSceneContent(254, None),
            ambiance.ieee: StaticSceneContent(200, 447, on=False),
        }
    )
    # on/off lights, lamps off in the scene and lamps left alone have no level
    assert recall.expected_levels(lamps, None) == {dynamic.entity_id: 143}
    assert recall.expected_levels(lamps, 255) == {dynamic.entity_id: 254}

    target = LampTarget(xy=RED.xy, brightness=50.0, gradient=PALETTE_GRADIENT)
    start = ActivationOutcome(targets={dynamic.ieee: target, relay.ieee: target})
    assert start.expected_levels(lamps, None) == {dynamic.entity_id: level_from_percent(50.0)}
    assert start.expected_levels(lamps, 300) == {dynamic.entity_id: 254}


@pytest.mark.usefixtures("zha")
async def test_clearing_a_zone_keeps_its_scene_as_the_previous_one(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
    # clearing a zone that shows nothing known does nothing
    manager.async_clear_zone(ZONE_ID)
    assert manager.zone_record(ZONE_ID).is_default()

    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "custom:a", speed=0.8, brightness=100)
    started = manager.zone_record(ZONE_ID).updated_at
    assert started is not None
    manager.async_clear_zone(ZONE_ID)

    record = manager.zone_record(ZONE_ID)
    assert record.previous_key == "custom:a"
    assert record.active_key is record.active_kind is record.dynamic is None
    assert record.speed is record.brightness is record.smart_slot_scene is None
    assert record.updated_at is not None
    assert record.updated_at >= started
    cleared = record.to_dict()
    assert cleared == {"previous_key": "custom:a", "updated_at": record.updated_at}

    manager.async_clear_zone(ZONE_ID)
    assert manager.zone_record(ZONE_ID).to_dict() == cleared
    await manager.async_save()
    assert hass_storage[DOMAIN]["data"][STORE_KEY_ZONES] == {ZONE_ID: cleared}


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_clears_a_scene_that_no_longer_exists(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    # the saved scene was deleted while Home Assistant was stopped
    hass_storage[DOMAIN] = _stored(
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
    assert _no_frames(transport)


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_fills_missing_active_kind_without_sending(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    hass_storage[DOMAIN] = _stored(
        {"palettes": [], STORE_KEY_ZONES: {ZONE_ID: {"active_key": "relax"}}}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    record = entry.runtime_data.zone_record(ZONE_ID)
    assert record.active_key == "relax"
    assert record.active_kind is SceneKind.STANDARD
    assert hass.states.get(SELECT).state == "Relax"
    assert _no_frames(transport)


@pytest.mark.usefixtures("zha")
async def test_owned_start_records_the_owner_without_signal(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
    async_mock_service(hass, "light", "turn_on")
    signals: list[tuple[str, Context | None]] = []
    async_dispatcher_connect(
        hass,
        SIGNAL_ZONE_ACTIVATED.format(ZONE_ID),
        lambda key, context: signals.append((key, context)),
    )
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

    # owner key and kind must be passed together
    for owner_key, owner_kind in (("smart:evening", None), (None, SceneKind.SMART)):
        with pytest.raises(ValueError, match="owner_key and owner_kind"):
            async with manager._locks[ZONE_ID]:
                await manager._async_activate_locked(
                    ZONE_ID,
                    "custom:a",
                    owner_key=owner_key,
                    owner_kind=owner_kind,
                )


@pytest.mark.usefixtures("zha")
async def test_previous_key_follows_distinct_starts_and_clears(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
    async_mock_service(hass, "light", "turn_on")

    await manager.async_activate(ZONE_ID, "relax", speed=0.9)
    record = manager.zone_record(ZONE_ID)
    assert record.previous_key is None
    # speed is stored only for palettes
    assert record.speed is None

    # switching directly to another scene keeps the old one as previous
    await manager.async_activate(ZONE_ID, "custom:a")
    assert manager.zone_record(ZONE_ID).previous_key == "relax"

    # starting the same scene again does not erase previous_key
    await manager.async_activate(ZONE_ID, "custom:a")
    assert manager.zone_record(ZONE_ID).previous_key == "relax"

    # clear keeps the cleared scene as previous across the next start
    manager.async_clear_zone(ZONE_ID)
    assert manager.zone_record(ZONE_ID).previous_key == "custom:a"
    await manager.async_activate(ZONE_ID, "custom:b")
    assert manager.zone_record(ZONE_ID).previous_key == "custom:a"


def _spy_hooks(manager: ZhaScenesManager) -> list[tuple[str, Any]]:
    """Record `_before_dispatch`, `_async_start`, `_after_dispatch` and `_finish_dispatch` calls."""
    events: list[tuple[str, Any]] = []
    orig_start = manager._async_start

    async def before(activation: Activation) -> None:
        events.append(("before", activation))

    async def dispatch(*args: Any, **kwargs: Any) -> ActivationOutcome:
        outcome = await orig_start(*args, **kwargs)
        events.append(("dispatch", outcome))
        return outcome

    def after(activation: Activation, outcome: ActivationOutcome) -> None:
        events.append(("after", outcome))
        ZhaScenesManager._after_dispatch(manager, activation, outcome)

    def finish(activation: Activation, outcome: ActivationOutcome | None) -> None:
        events.append(("finish", outcome))

    manager._before_dispatch = before  # type: ignore[method-assign]
    manager._async_start = dispatch  # type: ignore[method-assign]
    manager._after_dispatch = after  # type: ignore[method-assign]
    manager._finish_dispatch = finish  # type: ignore[method-assign]
    return events


@pytest.mark.usefixtures("zha")
async def test_activation_hooks_order_on_success(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette()])
    async_mock_service(hass, "light", "turn_on")
    signals: list[str] = []
    async_dispatcher_connect(
        hass, SIGNAL_ZONE_ACTIVATED.format(ZONE_ID), lambda key, _: signals.append(key)
    )
    events = _spy_hooks(manager)

    await manager.async_activate(ZONE_ID, "custom:a", transition=2.5)
    assert [name for name, _ in events] == ["before", "dispatch", "after", "finish"]
    seen_activation: Activation = events[0][1]
    assert seen_activation.zone.zone_id == ZONE_ID
    assert [member.ieee for member in seen_activation.lamps] == [lamp(n).ieee for n in range(1, 5)]
    assert seen_activation.transition == 2.5
    assert seen_activation.source is ActivationSource.USER
    assert isinstance(events[-1][1], ActivationOutcome)
    assert signals == ["custom:a"]


@pytest.mark.usefixtures("zha")
async def test_activation_hooks_clean_up_on_transport_errors(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    manager.async_update_palettes([palette("custom:a"), palette("custom:b")])
    async_mock_service(hass, "light", "turn_on")
    await manager.async_activate(ZONE_ID, "custom:a")
    before_record = manager.zone_record(ZONE_ID).to_dict()
    signals: list[str] = []
    async_dispatcher_connect(
        hass, SIGNAL_ZONE_ACTIVATED.format(ZONE_ID), lambda key, _: signals.append(key)
    )
    events = _spy_hooks(manager)

    # dispatch TransportError runs finish with outcome=None and keeps record untouched
    transport.async_start_dynamic = AsyncMock(side_effect=TransportError("down"))  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await manager.async_activate(ZONE_ID, "custom:b")
    assert events == [("before", events[0][1]), ("finish", None)]
    assert signals == []
    assert manager.zone_record(ZONE_ID).to_dict() == before_record

    # _before_dispatch raising converts TransportError and still runs _finish_dispatch
    events.clear()

    async def failing_before(activation: Activation) -> None:
        events.append(("before", activation))
        raise TransportError("stop failed")

    manager._before_dispatch = failing_before  # type: ignore[method-assign]
    with pytest.raises(HomeAssistantError):
        await manager.async_activate(ZONE_ID, "custom:a")
    assert events == [("before", events[0][1]), ("finish", None)]
    assert signals == []
    assert manager.zone_record(ZONE_ID).to_dict() == before_record


@pytest.mark.usefixtures("zha")
async def test_unknown_key_fails_before_the_zone_is_touched(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    manager = await ZhaScenesManager.async_load(hass, entry)
    events = _spy_hooks(manager)
    with pytest.raises(KeyError):
        await manager.async_activate(ZONE_ID, "custom:gone")
    assert events == []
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
    # scenes of one kind with the same name are numbered
    twins = [OfferedScene(SceneKind.PALETTE, f"custom:{n}", "Twin") for n in range(2)]
    assert [scene.label for scene in _unique_labels(twins)] == [
        "Twin (palette)",
        "Twin (palette 2)",
    ]


async def test_unload_shuts_the_manager_down(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    manager = loaded.runtime_data
    with patch.object(manager, "async_shutdown", AsyncMock()) as shutdown:
        assert await hass.config_entries.async_unload(loaded.entry_id)
    shutdown.assert_awaited_once()


async def test_failed_unload_keeps_the_manager_running(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    manager = loaded.runtime_data
    with (
        patch.object(manager, "async_shutdown", AsyncMock()) as shutdown,
        patch.object(hass.config_entries, "async_unload_platforms", AsyncMock(return_value=False)),
    ):
        assert not await async_unload_entry(hass, loaded)
    shutdown.assert_not_awaited()
