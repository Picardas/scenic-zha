"""Whether zones still show their scene: switching off, manual colours, overlaps and restarts."""

from collections.abc import Generator
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock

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
    SERVICE_TOGGLE,
    SERVICE_TURN_OFF,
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
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.util.color import color_temperature_mired_to_kelvin
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.zha_scenes.const import CONF_ZONES, DOMAIN, SIGNAL_ZONE_CLEARED
from custom_components.zha_scenes.engine import ActivationOutcome, TransportError
from custom_components.zha_scenes.manager import STORE_KEY_ZONES, ZhaScenesManager
from custom_components.zha_scenes.models import (
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSource,
    SceneKind,
    ZoneConfig,
)
from custom_components.zha_scenes.protocol import StaticSceneContent, nearest_planckian_mireds
from custom_components.zha_scenes.tracker import (
    ExpectedColor,
    ZoneStateTracker,
)

from .common import (
    BLUE,
    GREEN,
    RED,
    SELECT,
    FakeTransport,
    capture_signal,
    lamp,
    palette,
    stored_data,
)
from .conftest import GROUP, ZONE_ID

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
    """Register light services that report the lamps like ZHA, in the call's context."""
    calls: list[ServiceCall] = []

    async def handle(call: ServiceCall) -> None:
        calls.append(call)
        for entity_id in cv.ensure_list_csv(call.data.get(ATTR_ENTITY_ID, [])):
            if not valid_entity_id(entity_id):
                continue
            old = hass.states.get(entity_id)
            if call.service == SERVICE_TURN_OFF or (
                call.service == SERVICE_TOGGLE and old is not None and old.state == STATE_ON
            ):
                hass.states.async_set(entity_id, STATE_OFF, context=call.context)
                continue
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

    for service in (SERVICE_TURN_ON, SERVICE_TURN_OFF, SERVICE_TOGGLE):
        hass.services.async_register(LIGHT_DOMAIN, service, handle)
    return calls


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
async def manager(hass: HomeAssistant, loaded: MockConfigEntry) -> ZhaScenesManager:
    """Return the manager of the loaded entry, with light services that report like ZHA."""
    _fake_lights(hass)
    return loaded.runtime_data


async def test_all_expected_lamps_off_clears_the_zone(
    hass: HomeAssistant, manager: ZhaScenesManager, freezer: FrozenDateTimeFactory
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
    assert manager._tracker.zone_state(ZONE_ID) is None


@pytest.mark.parametrize("key", ["relax", "custom:a"])
async def test_stale_colour_and_dimming_keep_the_scene(
    hass: HomeAssistant, manager: ZhaScenesManager, freezer: FrozenDateTimeFactory, key: str
) -> None:
    # the lamps showed something else before the scene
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


async def test_colour_temperature_tolerance(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    lamps = [lamp(3, LampKind.COLOR_TEMP)]
    _report(hass, 3, mireds=330)
    await hass.async_block_till_done()
    tracker.record_activation(
        ZONE_ID,
        "white",
        lamps,
        _static(lamps, StaticSceneContent(200, 153)),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    # the report of the scene arrives late, a few mired off
    _report(hass, 3, mireds=153)
    await hass.async_block_till_done()
    _report(hass, 3, mireds=163)
    await hass.async_block_till_done()
    assert cleared == []

    _report(hass, 3, mireds=170)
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
        "captured:green",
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
    state = tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.expected_colors[_entity(4)] == ExpectedColor(
        xy=(0.17, 0.70), baseline_adopted=True
    )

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
        "rest",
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


async def test_animating_lamp_clears_only_on_colour_temperature(
    hass: HomeAssistant, manager: ZhaScenesManager, freezer: FrozenDateTimeFactory
) -> None:
    _report(hass, 1, xy=RED.xy)
    await hass.async_block_till_done()
    await manager.async_activate(ZONE_ID, "custom:a")
    freezer.tick(SETTLED)
    # the palette moves on
    _report(hass, 1, xy=GREEN.xy)
    await hass.async_block_till_done()
    _report(hass, 1, xy=BLUE.xy)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    _report(hass, 1, mireds=366)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_switching_scenes_does_not_clear(
    hass: HomeAssistant,
    manager: ZhaScenesManager,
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
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.key == "custom:a"
    assert hass.states.get(SELECT).state == "custom:a"
    assert hass.states.get(SELECT).attributes["previous_option"] == "Relax"

    # a start that fails keeps the scene the zone showed, and watching it
    transport.async_start_dynamic = AsyncMock(  # type: ignore[method-assign]
        side_effect=TransportError("down")
    )
    with pytest.raises(HomeAssistantError):
        await manager.async_activate(ZONE_ID, "custom:b")
    assert manager._tracker.zone_state(ZONE_ID) is state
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
        "relax",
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
        "relax",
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
    hass: HomeAssistant, zha: None, group_device: dr.DeviceEntry
) -> ZhaScenesManager:
    """Set up two groups of the same lamps and a zone of lamp 4 alone."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {"group_id": GROUP, "entity_id": "light.zone_group", "palettes": ["custom:a"]},
                {
                    "group_id": SECOND_GROUP,
                    "entity_id": "light.other_group",
                    "palettes": ["custom:a"],
                },
                {"group_id": None, "entity_id": _entity(4), "ieee": MEMBER_ZONE_ID},
            ]
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    manager: ZhaScenesManager = entry.runtime_data
    manager.async_update_palettes([palette("custom:a")])
    await hass.async_block_till_done()
    _fake_lights(hass)
    return manager


async def test_overlapping_zones_clear_each_other(
    hass: HomeAssistant, overlapping: ZhaScenesManager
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


@pytest.mark.parametrize(
    ("service", "data", "clears"),
    [
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.lamp_04", ATTR_XY_COLOR: [0.3, 0.3]}, True),
        (SERVICE_TURN_ON, {"area_id": "living_room", "rgb_color": [255, 0, 0]}, True),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.lamp_04", ATTR_BRIGHTNESS: 10}, False),
    ],
)
async def test_light_service_calls(
    hass: HomeAssistant,
    manager: ZhaScenesManager,
    area_registry: ar.AreaRegistry,
    entity_registry: er.EntityRegistry,
    service: str,
    data: dict[str, Any],
    clears: bool,
) -> None:
    area = area_registry.async_create("Living room")
    assert area.id == "living_room"
    entity_registry.async_get_or_create("light", "zha", "lamp-02", suggested_object_id="lamp_02")
    entity_registry.async_update_entity(_entity(2), area_id=area.id)
    await manager.async_activate(ZONE_ID, "relax")

    # a call from the UI: no user or parent in the context of a test
    call = Context()
    await hass.services.async_call(LIGHT_DOMAIN, service, data, blocking=True, context=call)
    await hass.async_block_till_done()
    assert (manager.zone_record(ZONE_ID).active_key is None) is clears
    if clears:
        assert hass.states.get(SELECT).context.id == call.id


async def test_shutdown_stops_watching(
    hass: HomeAssistant, loaded: MockConfigEntry, manager: ZhaScenesManager
) -> None:
    listeners = hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0)
    await manager.async_activate(ZONE_ID, "relax")
    assert hass.bus.async_listeners()[EVENT_CALL_SERVICE] == listeners + 1

    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == listeners
    assert manager._tracker.zone_state(ZONE_ID) is None
    for n in range(1, 5):
        _set_state(hass, n, STATE_OFF)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "relax"


async def _setup_with_record(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict, record: dict[str, Any]
) -> ZhaScenesManager:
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
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.animating_entities == {_entity(1), _entity(2)}
    # expected colours stay un-adopted on restore so the stale state is not adopted
    assert state.expected_colors == {
        _entity(3): ExpectedColor(mireds=400),
        _entity(4): ExpectedColor(xy=BLUE.xy),
    }
    assert not transport.sent

    # ZHA polls the recalled colour: it is adopted instead of clearing
    _report(hass, 4, xy=(0.65, 0.31))
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"
    assert state.expected_colors[_entity(4)] == ExpectedColor(
        xy=(0.65, 0.31), baseline_adopted=True
    )

    # a later colour far from the adopted one clears immediately (no grace after restart)
    _report(hass, 4, xy=(0.3, 0.3))
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_color_temp_lamp_tracks_planckian_fallback_mireds(
    hass: HomeAssistant, manager: ZhaScenesManager, freezer: FrozenDateTimeFactory
) -> None:
    deep_red = (0.69, 0.30)
    manager.async_update_palettes(
        [
            Palette(
                palette_id="custom:red",
                name="Deep Red",
                source=PaletteSource.CUSTOM,
                colors=[PaletteColor(*deep_red, 80.0)],
                speed=0.5,
                color_temperature=None,
            )
        ]
    )
    _report(hass, 3, mireds=250)
    await hass.async_block_till_done()
    await manager.async_activate(ZONE_ID, "custom:red")

    expected_mirek = nearest_planckian_mireds(deep_red)
    assert expected_mirek == 500
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.expected_colors[_entity(3)] == ExpectedColor(mireds=500)

    freezer.tick(SETTLED)
    _report(hass, 3, mireds=500)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "custom:red"

    _report(hass, 3, mireds=250)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_captured_xy_scene_tracks_planckian_mireds_on_color_temp_lamp(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Any]],
    freezer: FrozenDateTimeFactory,
) -> None:
    ct_lamp = lamp(3, LampKind.COLOR_TEMP, max_mireds=454)
    _report(hass, 3, mireds=250)
    await hass.async_block_till_done()
    tracker.record_activation(
        ZONE_ID,
        "captured:red",
        [ct_lamp],
        _static([ct_lamp], StaticSceneContent(180, None, xy=(0.69, 0.30))),
        transition=None,
        context=Context(),
    )
    state = tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.expected_colors[_entity(3)] == ExpectedColor(mireds=454)

    freezer.tick(SETTLED)
    _report(hass, 3, mireds=454)
    await hass.async_block_till_done()
    assert cleared == []

    _report(hass, 3, mireds=250)
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_zone_start_shows_on_rooms_inside_it(
    hass: HomeAssistant, overlapping: ZhaScenesManager, transport: FakeTransport
) -> None:
    manager = overlapping
    member_signals = _cleared_signals(hass, MEMBER_ZONE_ID)

    # the group offers the palette to a room of the same lamps, but not to the lamp alone
    await manager.async_activate(MEMBER_ZONE_ID, "read")
    await manager.async_activate(ZONE_ID, "custom:a")

    shown = manager.zone_record(SECOND_ZONE_ID)
    assert (shown.active_key, shown.active_kind) == ("custom:a", SceneKind.PALETTE)
    assert manager.zone_record(MEMBER_ZONE_ID).active_key is None
    assert len(member_signals) == 1
    assert all(group_id == GROUP for group_id, _ in transport.groupcasts)
    assert manager._tracker.zone_state(SECOND_ZONE_ID) is not None
    assert manager._tracker.zone_state(ZONE_ID) is not None

    # a start in the room afterwards ends the group's, as before
    await manager.async_activate(SECOND_ZONE_ID, "bright")
    assert manager.zone_record(SECOND_ZONE_ID).active_key == "bright"
