"""Whether zones still show their scene: switching off, manual colours, overlaps and restarts."""

import asyncio
from collections.abc import AsyncIterator, Callable, Generator
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_XY_COLOR,
    DOMAIN as LIGHT_DOMAIN,
    ColorMode,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_CALL_SERVICE,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Context, HomeAssistant, ServiceCall, valid_entity_id
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
    config_validation as cv,
    entity_registry as er,
)
from homeassistant.util.color import color_temperature_mired_to_kelvin
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.scenic_zha.const import DOMAIN, SIGNAL_ZONE_CLEARED
from custom_components.scenic_zha.engine import ActivationOutcome, TransportError
from custom_components.scenic_zha.manager import STORE_KEY_ZONES, ScenicZhaManager
from custom_components.scenic_zha.models import (
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSource,
    ZoneConfig,
)
from custom_components.scenic_zha.protocol import StaticSceneContent
from custom_components.scenic_zha.tracker import (
    FadePoller,
    ZoneStateTracker,
    fade_poll_offsets,
)

from .common import (
    BLUE,
    GREEN,
    GROUP,
    INTEGRATION,
    RED,
    SELECT,
    ZONE_ID,
    FakeTransport,
    capture_signal,
    lamp,
    open_manager,
    palette,
    stored_data,
)

SECOND_GROUP = 0xDD93
SECOND_ZONE_ID = str(SECOND_GROUP)
# a single light zone of lamp 4, which is also a member of both groups
MEMBER_ZONE_ID = lamp(4).ieee
# past the grace period of a start without a transition
SETTLED = timedelta(seconds=5)


def _entity(n: int) -> str:
    return lamp(n).entity_id


def _report(
    hass: HomeAssistant,
    n: int,
    *,
    mireds: int | None = None,
    xy: tuple[float, float] | None = None,
    brightness: int = 128,
    context: Context | None = None,
) -> None:
    """Report lamp n on with a colour temperature or a colour, as ZHA does."""
    attributes: dict[str, Any] = {ATTR_BRIGHTNESS: brightness}
    if mireds is not None:
        attributes[ATTR_COLOR_MODE] = ColorMode.COLOR_TEMP
        attributes[ATTR_COLOR_TEMP_KELVIN] = color_temperature_mired_to_kelvin(mireds)
    if xy is not None:
        attributes[ATTR_COLOR_MODE] = ColorMode.XY
        attributes[ATTR_XY_COLOR] = xy
    hass.states.async_set(_entity(n), STATE_ON, attributes, context=context)


def _set_state(hass: HomeAssistant, n: int, state: str) -> None:
    hass.states.async_set(_entity(n), state)


def _fake_lights(hass: HomeAssistant) -> list[ServiceCall]:
    """Register light.turn_on that reports the lamps like ZHA, in the call's context."""
    calls: list[ServiceCall] = []

    async def handle(call: ServiceCall) -> None:
        calls.append(call)
        for entity_id in cv.ensure_list_csv(call.data.get(ATTR_ENTITY_ID, [])):
            if not valid_entity_id(entity_id):
                continue
            old = hass.states.get(entity_id)
            attributes = dict(old.attributes) if old is not None else {}
            if (xy := call.data.get(ATTR_XY_COLOR)) is not None:
                attributes.pop(ATTR_COLOR_TEMP_KELVIN, None)
                attributes.update({ATTR_COLOR_MODE: ColorMode.XY, ATTR_XY_COLOR: tuple(xy)})
            if (kelvin := call.data.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
                attributes.pop(ATTR_XY_COLOR, None)
                attributes.update(
                    {ATTR_COLOR_MODE: ColorMode.COLOR_TEMP, ATTR_COLOR_TEMP_KELVIN: kelvin}
                )
            if (brightness := call.data.get(ATTR_BRIGHTNESS)) is not None:
                attributes[ATTR_BRIGHTNESS] = brightness
            hass.states.async_set(entity_id, STATE_ON, attributes, context=call.context)

    hass.services.async_register(LIGHT_DOMAIN, SERVICE_TURN_ON, handle)
    return calls


async def _advance(hass: HomeAssistant, freezer: FrozenDateTimeFactory, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _cleared_signals(hass: HomeAssistant, zone_id: str = ZONE_ID) -> list[Context | None]:
    return capture_signal(hass, SIGNAL_ZONE_CLEARED.format(zone_id))


@pytest.fixture
def cleared() -> list[tuple[str, Context | None]]:
    return []


@pytest.fixture
def tracker(
    hass: HomeAssistant, cleared: list[tuple[str, Context | None]]
) -> Generator[ZoneStateTracker]:
    """Return a tracker of one group zone that records the zones it clears."""
    zones = {ZONE_ID: ZoneConfig(group_id=GROUP, entity_id="light.zone_group")}
    tracker = ZoneStateTracker(
        hass, zones, lambda zone_id, context: cleared.append((zone_id, context))
    )
    yield tracker
    tracker.async_stop()


def _static(lamps: list[Lamp], content: StaticSceneContent) -> ActivationOutcome:
    return ActivationOutcome(static_contents={lamp.ieee: content for lamp in lamps})


@pytest.fixture
async def manager(hass: HomeAssistant, loaded: MockConfigEntry) -> ScenicZhaManager:
    """Return the manager of the loaded entry, with light services that report like ZHA."""
    _fake_lights(hass)
    return loaded.runtime_data


async def test_all_expected_lamps_off_clears_the_zone(
    hass: HomeAssistant, manager: ScenicZhaManager, freezer: FrozenDateTimeFactory
) -> None:
    signals = _cleared_signals(hass)
    await manager.async_activate(ZONE_ID, "relax")
    assert hass.states.get(SELECT).state == "Relax"
    for n in (1, 2, 3):
        _report(hass, n, mireds=447)
    # a lamp whose wall switch is off is unavailable and tells nothing
    _set_state(hass, 4, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    freezer.tick(SETTLED)

    _set_state(hass, 1, STATE_OFF)
    _set_state(hass, 2, STATE_OFF)
    await hass.async_block_till_done()
    assert signals == []
    off = Context()
    hass.states.async_set(_entity(3), STATE_OFF, context=off)
    await hass.async_block_till_done()

    assert [context.id for context in signals if context] == [off.id]
    record = manager.zone_record(ZONE_ID)
    assert record.active_key is None
    assert record.previous_key == "relax"
    state = hass.states.get(SELECT)
    assert state.state == STATE_UNKNOWN
    assert state.attributes["previous_option"] == "Relax"
    assert state.context.id == off.id
    assert not manager.tracker.expected_on(ZONE_ID)


@pytest.mark.usefixtures("zha")
async def test_stale_colour_dimming_and_animating_ct_clear(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    _fake_lights(hass)
    async with open_manager(hass, entry, palettes=[palette()]) as manager:
        for key in ("relax", "custom:a"):
            _report(hass, 1, xy=BLUE.xy, brightness=200)
            _report(hass, 3, mireds=250, brightness=200)
            await hass.async_block_till_done()
            await manager.async_activate(ZONE_ID, key)
            freezer.tick(SETTLED)

            # right after a recall ZHA reports the new brightness with the colours of before
            _report(hass, 1, xy=BLUE.xy, brightness=90)
            if key == "relax":
                _report(hass, 3, mireds=250, brightness=90)
            await hass.async_block_till_done()
            # dimming from a remote or the app leaves the colours alone
            _report(hass, 1, xy=BLUE.xy, brightness=10)
            await hass.async_block_till_done()
            assert manager.zone_record(ZONE_ID).active_key == key

        # Animating palette ignores xy moves but clears on a colour-temperature report.
        _report(hass, 1, xy=RED.xy)
        await hass.async_block_till_done()
        await manager.async_activate(ZONE_ID, "custom:a")
        freezer.tick(SETTLED)
        _report(hass, 1, xy=GREEN.xy)
        _report(hass, 1, xy=BLUE.xy)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key == "custom:a"
        _report(hass, 1, mireds=366)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key is None


async def test_colour_temperature_tolerance(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    cases = (
        (153, 153, 500, 163, 170),
        (500, 50, 1000, 485, 484),
        (1000, 50, 1000, 977, 900),
    )
    for target_mireds, min_mireds, max_mireds, keep_mireds, clear_mireds in cases:
        cleared.clear()
        lamps = [lamp(3, LampKind.COLOR_TEMP, min_mireds=min_mireds, max_mireds=max_mireds)]
        _report(hass, 3, mireds=330)
        await hass.async_block_till_done()
        tracker.record_activation(
            ZONE_ID,
            lamps,
            _static(lamps, StaticSceneContent(128, target_mireds)),
            transition=None,
            context=Context(),
        )
        freezer.tick(SETTLED)
        _report(hass, 3, mireds=keep_mireds)
        await hass.async_block_till_done()
        assert cleared == []

        _report(hass, 3, mireds=clear_mireds)
        await hass.async_block_till_done()
        assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_out_of_gamut_colour_is_adopted_from_the_first_report(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    color = lamp(4, LampKind.COLOR)
    _report(hass, 4, mireds=366)
    await hass.async_block_till_done()
    tracker.record_activation(
        ZONE_ID,
        [color],
        _static([color], StaticSceneContent(200, None, xy=(0.17, 0.75))),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    # the lamp shows the saved green as the nearest green it can
    _report(hass, 4, xy=(0.17, 0.70))
    await hass.async_block_till_done()
    assert cleared == []

    _report(hass, 4, xy=(0.18, 0.70))
    await hass.async_block_till_done()
    assert cleared == []
    _report(hass, 4, xy=(0.30, 0.60))
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_long_transition_has_a_long_grace_period(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    ambiance = lamp(3, LampKind.COLOR_TEMP)
    _report(hass, 3, mireds=200)
    await hass.async_block_till_done()
    tracker.record_activation(
        ZONE_ID,
        [ambiance],
        _static([ambiance], StaticSceneContent(64, 500)),
        transition=60,
        context=Context(),
    )
    # the lamp still fades
    freezer.tick(timedelta(seconds=30))
    _report(hass, 3, mireds=350)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=30))
    _report(hass, 3, mireds=450)
    await hass.async_block_till_done()
    assert cleared == []

    freezer.tick(timedelta(seconds=5))
    _report(hass, 3, mireds=200)
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_switching_scenes_does_not_clear(
    hass: HomeAssistant,
    manager: ScenicZhaManager,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    signals = _cleared_signals(hass)
    await manager.async_activate(ZONE_ID, "relax")
    for n in range(1, 5):
        _report(hass, n, mireds=447)
    await hass.async_block_till_done()
    freezer.tick(SETTLED)

    # the palette sets the static lamps through Home Assistant while it starts
    await manager.async_activate(ZONE_ID, "custom:a")
    await hass.async_block_till_done()
    assert signals == []
    assert hass.states.get(SELECT).state == "custom:a"
    assert hass.states.get(SELECT).attributes["previous_option"] == "Relax"

    # a start that fails keeps the scene the zone showed, and watching it
    transport.async_start_dynamic = AsyncMock(  # type: ignore[method-assign]
        side_effect=TransportError("down")
    )
    with pytest.raises(HomeAssistantError):
        await manager.async_activate(ZONE_ID, "custom:b")
    assert manager._tracker._in_flight == {}
    assert signals == []

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: _entity(4), ATTR_XY_COLOR: BLUE.xy},
        blocking=True,
    )
    assert len(signals) == 1
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_own_start_is_ignored_while_it_runs(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
) -> None:
    _fake_lights(hass)
    lamps = [lamp(4, LampKind.COLOR)]
    tracker.record_activation(
        ZONE_ID,
        lamps,
        _static(lamps, StaticSceneContent(200, 447)),
        transition=None,
        context=Context(),
    )
    start = Context()
    tracker.begin_activation(ZONE_ID, start.id)
    data = {ATTR_ENTITY_ID: _entity(4), ATTR_XY_COLOR: RED.xy}
    await hass.services.async_call(
        LIGHT_DOMAIN, SERVICE_TURN_ON, data, blocking=True, context=start
    )
    hass.states.async_set(_entity(4), STATE_OFF, context=start)
    await hass.async_block_till_done()
    assert cleared == []

    # an automation triggered by an activation state change has parent_id == start.id and counts
    child = Context(parent_id=start.id)
    await hass.services.async_call(
        LIGHT_DOMAIN, SERVICE_TURN_ON, data, blocking=True, context=child
    )
    assert cleared == [(ZONE_ID, child)]

    cleared.clear()
    tracker.record_activation(
        ZONE_ID,
        lamps,
        _static(lamps, StaticSceneContent(200, 447)),
        transition=None,
        context=Context(),
    )
    tracker.begin_activation(ZONE_ID, start.id)
    tracker.end_activation(ZONE_ID)
    await hass.services.async_call(
        LIGHT_DOMAIN, SERVICE_TURN_ON, data, blocking=True, context=start
    )
    assert cleared == [(ZONE_ID, start)]


@pytest.fixture
async def overlapping(
    hass: HomeAssistant,
    make_entry: Callable[..., MockConfigEntry],
    zha: None,
) -> AsyncIterator[ScenicZhaManager]:
    """Set up two groups of the same lamps and a zone of lamp 4 alone."""
    entry = make_entry(
        zones=[
            {"group_id": GROUP, "entity_id": "light.zone_group", "palettes": ["custom:a"]},
            {"group_id": SECOND_GROUP, "entity_id": "light.other_group", "palettes": ["custom:a"]},
            {"group_id": None, "entity_id": _entity(4), "ieee": MEMBER_ZONE_ID},
        ]
    )
    async with open_manager(hass, entry, palettes=[palette("custom:a")]) as manager:
        _fake_lights(hass)
        yield manager


async def test_overlapping_zones_clear_each_other(
    hass: HomeAssistant, overlapping: ScenicZhaManager
) -> None:
    manager = overlapping
    group_signals = _cleared_signals(hass)
    member_signals = _cleared_signals(hass, MEMBER_ZONE_ID)
    second_signals = _cleared_signals(hass, SECOND_ZONE_ID)

    # group, then its member
    await manager.async_activate(ZONE_ID, "relax")
    member_start = Context()
    await manager.async_activate(MEMBER_ZONE_ID, "read", context=member_start)
    assert [context.id for context in group_signals if context] == [member_start.id]
    assert manager.zone_record(ZONE_ID).previous_key == "relax"
    assert manager.zone_record(MEMBER_ZONE_ID).active_key == "read"

    # member, then a dynamic palette on its group
    await manager.async_activate(ZONE_ID, "custom:a")
    assert len(member_signals) == 1
    assert manager.zone_record(MEMBER_ZONE_ID).active_key is None
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    # a group of the same lamps shows the scene on the other too
    await manager.async_activate(SECOND_ZONE_ID, "bright")
    assert len(group_signals) == 1
    assert manager.zone_record(ZONE_ID).active_key == "bright"
    assert manager.zone_record(SECOND_ZONE_ID).active_key == "bright"
    assert len(second_signals) == 1


async def test_light_service_calls(
    hass: HomeAssistant,
    manager: ScenicZhaManager,
    area_registry: ar.AreaRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    area = area_registry.async_create("Living room")
    assert area.id == "living_room"
    entity_registry.async_get_or_create("light", "zha", "lamp-02", suggested_object_id="lamp_02")
    entity_registry.async_update_entity(_entity(2), area_id=area.id)
    cases = (
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.lamp_04", ATTR_XY_COLOR: [0.3, 0.3]}, True),
        (SERVICE_TURN_ON, {"area_id": "living_room", "rgb_color": [255, 0, 0]}, True),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.lamp_04", ATTR_BRIGHTNESS: 10}, False),
    )
    for service, data, clears in cases:
        await manager.async_activate(ZONE_ID, "relax")
        call = Context()
        await hass.services.async_call(LIGHT_DOMAIN, service, data, blocking=True, context=call)
        await hass.async_block_till_done()
        assert (manager.zone_record(ZONE_ID).active_key is None) is clears
        if clears:
            assert hass.states.get(SELECT).context.id == call.id


async def test_shutdown_stops_watching(
    hass: HomeAssistant, loaded: MockConfigEntry, manager: ScenicZhaManager
) -> None:
    listeners = hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0)
    await manager.async_activate(ZONE_ID, "relax")
    assert hass.bus.async_listeners()[EVENT_CALL_SERVICE] == listeners + 1

    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == listeners
    for n in range(1, 5):
        _set_state(hass, n, STATE_OFF)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "relax"


async def _setup_with_record(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict, record: dict[str, Any]
) -> ScenicZhaManager:
    hass_storage[DOMAIN] = stored_data(
        {"palettes": [palette("custom:a").to_dict()], STORE_KEY_ZONES: {ZONE_ID: record}}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_clears_a_zone_switched_off_meanwhile(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    for n in (1, 2, 3):
        _set_state(hass, n, STATE_OFF)
    _set_state(hass, 4, STATE_UNAVAILABLE)
    manager = await _setup_with_record(
        hass, entry, hass_storage, {"active_key": "relax", "active_kind": "standard"}
    )
    record = manager.zone_record(ZONE_ID)
    assert record.active_key is None
    assert record.previous_key == "relax"
    state = hass.states.get(SELECT)
    assert state.state == STATE_UNKNOWN
    assert state.attributes["previous_option"] == "Relax"
    assert not transport.sent


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_watches_a_zone_that_is_on(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    _report(hass, 1, xy=(0.6, 0.3))
    _set_state(hass, 2, STATE_OFF)
    # lamp 4 still shows the colour temperature of before a recall when Home Assistant starts
    _report(hass, 4, mireds=447)
    manager = await _setup_with_record(
        hass,
        entry,
        hass_storage,
        {"active_key": "custom:a", "active_kind": "palette", "dynamic": True},
    )
    assert hass.states.get(SELECT).state == "custom:a"
    assert not transport.sent

    # lamp 1 animates any colour; lamp 3 shows the palette's white
    for xy in (GREEN.xy, BLUE.xy):
        _report(hass, 1, xy=xy)
    for mireds in (300, 400):
        _report(hass, 3, mireds=mireds)
    # the stale colour temperature of lamp 4 was not adopted: ZHA polls the recalled colour, and
    # it is adopted instead of clearing
    _report(hass, 4, xy=(0.65, 0.31))
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    # a later colour far from the adopted one clears immediately (no grace after restart)
    _report(hass, 4, xy=(0.3, 0.3))
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


@pytest.mark.usefixtures("zha")
async def test_color_temp_lamp_tracks_planckian_mireds(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Any]],
    freezer: FrozenDateTimeFactory,
) -> None:
    deep_red = (0.69, 0.30)
    ct_lamp = lamp(3, LampKind.COLOR_TEMP, max_mireds=454)
    _report(hass, 3, mireds=250)
    await hass.async_block_till_done()
    tracker.record_activation(
        ZONE_ID,
        [ct_lamp],
        _static([ct_lamp], StaticSceneContent(180, None, xy=deep_red)),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    _report(hass, 3, mireds=454)
    await hass.async_block_till_done()
    assert cleared == []
    _report(hass, 3, mireds=250)
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]

    _fake_lights(hass)
    deep_red_pal = Palette(
        palette_id="custom:red",
        name="Deep Red",
        source=PaletteSource.CUSTOM,
        colors=[PaletteColor(*deep_red, 80.0)],
        speed=0.5,
        color_temperature=None,
    )
    async with open_manager(hass, entry, palettes=[deep_red_pal]) as manager:
        _report(hass, 3, mireds=250)
        await hass.async_block_till_done()
        await manager.async_activate(ZONE_ID, "custom:red")
        freezer.tick(SETTLED)
        _report(hass, 3, mireds=500)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key == "custom:red"
        _report(hass, 3, mireds=250)
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key is None


@pytest.mark.parametrize(
    ("transition", "expected"),
    [
        (29.9, []),
        (30.0, [2.0, 15.0, 32.0]),
        (60.0, [2.0, 15.0, 30.0, 45.0, 62.0]),
        (300.0, [2.0, 50.0, 100.0, 150.0, 200.0, 250.0, 302.0]),
        (1800.0, [2.0, *[60.0 * i for i in range(1, 30)], 1802.0]),
        (3600.0, [2.0, *[60.0 * i for i in range(1, 60)], 3602.0]),
    ],
)
def test_fade_poll_offsets(transition: float, expected: list[float]) -> None:
    assert fade_poll_offsets(transition) == expected


@pytest.mark.usefixtures("zha")
async def test_fade_poll_lifecycle_manual_touch_and_listener_cleanup(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    zb3_lamps = [lamp(1), lamp(2), lamp(3, LampKind.COLOR_TEMP), lamp(4, LampKind.COLOR)]
    zll_lamps = [
        lamp(1, zll=True),
        lamp(2, zll=True),
        lamp(3, LampKind.COLOR_TEMP),
        lamp(4, LampKind.COLOR),
    ]
    async with open_manager(hass, entry) as manager:
        base_listeners = hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0)

        with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=zb3_lamps):
            await manager.async_activate(ZONE_ID, "read", transition=30.0)
            assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == base_listeners + 1
            for delta in (2, 13, 17):
                await _advance(hass, freezer, delta)
            assert transport.level_reads == []

        with patch(f"{INTEGRATION}.manager.async_zone_lamps", return_value=zll_lamps):
            await manager.async_activate(ZONE_ID, "read", transition=29.9)
            assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == base_listeners + 1
            await _advance(hass, freezer, 40)
            assert transport.level_reads == []

            for n in (1, 2):
                transport.levels[lamp(n).ieee] = [20, 128, 254]
            await manager.async_activate(ZONE_ID, "read", transition=30.0)
            assert hass.bus.async_listeners()[EVENT_CALL_SERVICE] == base_listeners + 2
            for delta, expected_rounds in ((2, 1), (13, 2), (17, 3)):
                await _advance(hass, freezer, delta)
                assert len(transport.level_reads) == 2 * expected_rounds
                assert set(transport.level_reads) == {lamp(1).ieee, lamp(2).ieee}
            assert hass.bus.async_listeners()[EVENT_CALL_SERVICE] == base_listeners + 1
            await _advance(hass, freezer, 60)
            assert len(transport.level_reads) == 6

            transport.level_reads.clear()
            await manager.async_activate(ZONE_ID, "read", transition=60.0)
            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: lamp(1).entity_id, ATTR_BRIGHTNESS: 90},
                blocking=True,
            )
            await _advance(hass, freezer, 2)
            assert transport.level_reads == [lamp(2).ieee]
            assert manager.zone_record(ZONE_ID).active_key == "read"

            transport.level_reads.clear()
            await hass.services.async_call(
                LIGHT_DOMAIN,
                SERVICE_TURN_ON,
                {ATTR_ENTITY_ID: "light.zone_group", ATTR_BRIGHTNESS: 120},
                blocking=True,
            )
            await _advance(hass, freezer, 15)
            assert transport.level_reads == []
            assert manager.zone_record(ZONE_ID).active_key == "read"

            await manager.async_activate(ZONE_ID, "read", transition=60.0)
            manager.async_clear_zone(ZONE_ID)
            await _advance(hass, freezer, 10)
            assert transport.level_reads == []


@pytest.mark.parametrize(
    "lamps",
    [
        [
            lamp(1, zll=True),
            lamp(2, zll=True),
            lamp(3, LampKind.COLOR_TEMP, zll=True),
            lamp(4, LampKind.COLOR, zll=True),
        ]
    ],
)
async def test_fade_poll_overlapping_zones_dedupe_and_handoff(
    hass: HomeAssistant,
    overlapping: ScenicZhaManager,
    transport: FakeTransport,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = overlapping
    await manager.async_activate(ZONE_ID, "read", transition=60.0)
    # Starting a scene on SECOND_ZONE_ID drops its lamps from ZONE_ID's fade poll
    await manager.async_activate(SECOND_ZONE_ID, "bright", transition=60.0)

    await _advance(hass, freezer, 2)
    assert len(transport.level_reads) == len(set(transport.level_reads))
    assert {lamp(1).ieee, lamp(2).ieee, lamp(3).ieee, lamp(4).ieee} == set(transport.level_reads)


async def test_fade_poll_drops_errors_none_off_unavailable_and_stalls(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    zones = {ZONE_ID: ZoneConfig(group_id=GROUP, entity_id="light.zone_group")}
    lamps = [lamp(n) for n in range(1, 8)]
    responses: dict[str, list[int | Exception | None]] = {
        lamp(1).ieee: [TransportError("offline")],
        lamp(2).ieee: [None],
        lamp(5).ieee: [254, 254, 254],  # at target -> drops on 2nd read
        lamp(6).ieee: [100, 100, 100, 100],  # stalled mid-fade -> drops on 3rd read
        lamp(7).ieee: [20, 20, 20, 20],  # slow Nightlight fade -> keeps polling
    }
    reads: list[str] = []

    async def read_level(target: Lamp) -> int | None:
        reads.append(target.ieee)
        item = responses[target.ieee].pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    hass.states.async_set(lamp(3).entity_id, STATE_OFF)
    hass.states.async_set(lamp(4).entity_id, STATE_UNAVAILABLE)

    poller = FadePoller(hass, zones, read_level)
    try:
        poller.start_fade(
            ZONE_ID,
            [(item, 26 if item == lamp(7) else 254) for item in lamps],
            1800.0,
        )
        for delta, expected in (
            (2, {lamp(1).ieee, lamp(2).ieee, lamp(5).ieee, lamp(6).ieee, lamp(7).ieee}),
            (58, {lamp(5).ieee, lamp(6).ieee, lamp(7).ieee}),
            (60, {lamp(6).ieee, lamp(7).ieee}),
            (60, {lamp(7).ieee}),
        ):
            reads.clear()
            await _advance(hass, freezer, delta)
            assert set(reads) == expected
    finally:
        poller.async_stop()


async def test_fade_poll_serializes_concurrent_rooms_and_cancels_on_shutdown(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
) -> None:
    zones = {
        ZONE_ID: ZoneConfig(group_id=GROUP, entity_id="light.zone_group"),
        SECOND_ZONE_ID: ZoneConfig(group_id=SECOND_GROUP, entity_id="light.second_group"),
    }
    in_flight = 0
    max_in_flight = 0
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_read(target: Lamp) -> int | None:
        nonlocal in_flight, max_in_flight
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        started.set()
        try:
            await release.wait()
            return 100
        finally:
            in_flight -= 1

    poller = FadePoller(hass, zones, slow_read)
    poller.start_fade(ZONE_ID, [(lamp(1), 254)], 60.0)
    poller.start_fade(SECOND_ZONE_ID, [(lamp(2), 254)], 60.0)

    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await started.wait()
    await asyncio.sleep(0)
    assert max_in_flight == 1

    poller.async_stop()
    await asyncio.sleep(0)
    assert poller._sessions == {}
    assert in_flight == 0
    assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == 0


def _report_effect(
    hass: HomeAssistant,
    n: int,
    *,
    effect: str | None,
    mireds: int | None = None,
    xy: tuple[float, float] | None = None,
    brightness: int = 128,
) -> None:
    """Report lamp n on with an optional native `effect` attribute."""
    attributes: dict[str, Any] = {ATTR_BRIGHTNESS: brightness}
    if mireds is not None:
        attributes[ATTR_COLOR_MODE] = ColorMode.COLOR_TEMP
        attributes[ATTR_COLOR_TEMP_KELVIN] = color_temperature_mired_to_kelvin(mireds)
    if xy is not None:
        attributes[ATTR_COLOR_MODE] = ColorMode.XY
        attributes[ATTR_XY_COLOR] = xy
    if effect is not None:
        attributes["effect"] = effect
    hass.states.async_set(_entity(n), STATE_ON, attributes)


async def test_native_effect_reports_on_static_and_palette_scenes(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Static and dynamic palette scenes clear on external effect start, not stale stop."""
    # Static scene: stale "candle" -> None / "off" does not clear; external None -> "candle" does.
    static_lamp = lamp(1, LampKind.COLOR_TEMP)
    _report_effect(hass, 1, effect="candle", mireds=350)
    tracker.record_activation(
        ZONE_ID,
        [static_lamp],
        ActivationOutcome(static_contents={static_lamp.ieee: StaticSceneContent(128, 350)}),
        transition=0.4,
        context=Context(),
    )
    await _advance(hass, freezer, 5)
    _report_effect(hass, 1, effect=None, mireds=350)
    assert cleared == []
    _report_effect(hass, 1, effect="candle", mireds=350)
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]

    # Dynamic palette: stale "fire" -> "off" keeps scene; external "off" -> "candle" clears.
    cleared.clear()
    dyn_lamp = lamp(1, LampKind.DYNAMIC)
    _report_effect(hass, 1, effect="fire", xy=RED)
    tracker.record_activation(
        ZONE_ID,
        [dyn_lamp],
        ActivationOutcome(animating=frozenset({dyn_lamp.entity_id})),
        transition=0.4,
        context=Context(),
    )
    await _advance(hass, freezer, 5)
    _report_effect(hass, 1, effect="off", xy=RED)
    assert cleared == []
    _report_effect(hass, 1, effect="candle", xy=RED)
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_native_effect_reports_on_hue_effect_and_lamp_own_scenes(
    hass: HomeAssistant,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    """Hue effect scenes accept initial None->effect report and clear on switch or stop."""
    lamp_cleared: list[str] = []
    zones = {ZONE_ID: ZoneConfig(group_id=GROUP, entity_id="light.zone_group")}
    tracker = ZoneStateTracker(
        hass,
        zones,
        lambda zone_id, context: cleared.append((zone_id, context)),
        lambda ieee, _context: lamp_cleared.append(ieee),
    )
    dyn_lamp = lamp(1, LampKind.DYNAMIC)
    try:
        # Zone Hue effect scene: grace ignores everything; post-grace None -> candle stays active.
        _report_effect(hass, 1, effect=None, xy=RED)
        tracker.record_activation(
            ZONE_ID,
            [dyn_lamp],
            ActivationOutcome(animating=frozenset({dyn_lamp.entity_id})),
            transition=0.4,
            context=Context(),
            allow_animating_color_temp=True,
        )
        _report_effect(hass, 1, effect="candle", xy=RED)
        _report_effect(hass, 1, effect="fire", xy=RED)
        _report_effect(hass, 1, effect=None, xy=RED)
        assert cleared == []

        await _advance(hass, freezer, 5)
        _report_effect(hass, 1, effect="candle", xy=RED)
        assert cleared == []
        _report_effect(hass, 1, effect="fire", xy=RED)
        assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]

        # Stopping effect ("fire" -> "off") also clears a zone effect scene.
        cleared.clear()
        tracker.record_activation(
            ZONE_ID,
            [dyn_lamp],
            ActivationOutcome(animating=frozenset({dyn_lamp.entity_id})),
            transition=0.4,
            context=Context(),
            allow_animating_color_temp=True,
        )
        await _advance(hass, freezer, 5)
        _report_effect(hass, 1, effect="off", xy=RED)
        assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]

        # Individual lamp Own Scene follows identical rules.
        _report_effect(hass, 1, effect=None, xy=RED)
        tracker.record_lamp_activation(
            ZONE_ID,
            [dyn_lamp],
            ActivationOutcome(animating=frozenset({dyn_lamp.entity_id})),
            transition=0.4,
            context=Context(),
            allow_animating_color_temp=True,
        )
        await _advance(hass, freezer, 5)
        _report_effect(hass, 1, effect="candle", xy=RED)
        assert lamp_cleared == []
        _report_effect(hass, 1, effect=None, xy=RED)
        assert lamp_cleared == [dyn_lamp.ieee]
    finally:
        tracker.async_stop()
