"""Whether zones still show their scene: switching off, manual colours, overlaps and restarts."""

from collections.abc import Generator
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_HS_COLOR,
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
    floor_registry as fr,
    label_registry as lr,
)
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util.color import color_temperature_mired_to_kelvin
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.zha_scenes.const import CONF_ZONES, DOMAIN, SIGNAL_ZONE_CLEARED
from custom_components.zha_scenes.engine import ActivationOutcome, LampTarget, TransportError
from custom_components.zha_scenes.manager import STORE_KEY_ZONES, ZhaScenesManager
from custom_components.zha_scenes.models import (
    CapturedScene,
    Lamp,
    LampKind,
    LampState,
    SceneKind,
    ZoneConfig,
    ZoneStateRecord,
)
from custom_components.zha_scenes.protocol import StaticSceneContent
from custom_components.zha_scenes.tracker import (
    ExpectedColor,
    ZoneStateTracker,
    expected_lamps,
    zone_is_definitely_off,
)

from .common import BLUE, GREEN, PALETTE_GRADIENT, RED, FakeTransport, lamp, palette
from .conftest import GROUP, INTEGRATION, ZONE_ID

SELECT = "select.zone_group_scene"
SECOND_GROUP = 0xDD93
SECOND_ZONE_ID = str(SECOND_GROUP)
# a single light zone of lamp 4, which is also a member of both groups
MEMBER_ZONE_ID = lamp(4).ieee
# past the grace period of a start without a transition
SETTLED = timedelta(seconds=5)
RELAX_KELVIN = color_temperature_mired_to_kelvin(447)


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
    signals: list[Context | None] = []
    async_dispatcher_connect(hass, SIGNAL_ZONE_CLEARED.format(zone_id), signals.append)
    return signals


def _stored(data: dict[str, Any]) -> dict[str, Any]:
    return {"version": 1, "minor_version": 2, "key": DOMAIN, "data": data}


def _no_frames(transport: FakeTransport) -> bool:
    return not (
        transport.requests
        or transport.signify_requests
        or transport.groupcasts
        or transport.unicasts
        or transport.commands
        or transport.group_commands
    )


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


async def test_zone_is_definitely_off(hass: HomeAssistant) -> None:
    entities = [_entity(1), _entity(2)]
    # lamps without a state tell nothing, like before ZHA set them up
    assert not zone_is_definitely_off(hass, entities)
    _set_state(hass, 1, STATE_UNAVAILABLE)
    assert not zone_is_definitely_off(hass, entities)
    _set_state(hass, 2, STATE_ON)
    assert not zone_is_definitely_off(hass, entities)
    # an off lamp with an unavailable one is off
    _set_state(hass, 2, STATE_OFF)
    assert zone_is_definitely_off(hass, entities)
    assert not zone_is_definitely_off(hass, [])


def test_expected_lamps() -> None:
    dynamic, failed, ambiance, color, plain, relay = (
        lamp(1),
        lamp(2),
        lamp(3, LampKind.COLOR_TEMP, min_mireds=250),
        lamp(4, LampKind.COLOR),
        lamp(5, LampKind.PLAIN, max_mireds=None),
        lamp(6, LampKind.ON_OFF, max_mireds=None),
    )
    lamps = [dynamic, failed, ambiance, color, plain, relay]
    target = LampTarget(xy=RED.xy, brightness=50.0, gradient=PALETTE_GRADIENT, mirek=200)
    start = ActivationOutcome(
        targets={each.ieee: target for each in lamps},
        animating=frozenset({dynamic.entity_id}),
        failed=frozenset({failed.entity_id}),
    )
    expected = expected_lamps(lamps, start)
    assert expected.on_entities == {each.entity_id for each in lamps}
    assert expected.animating_entities == {dynamic.entity_id}
    # the palette's colour temperature is clamped to what the lamp shows
    assert expected.colors == {
        failed.entity_id: ExpectedColor(xy=RED.xy),
        ambiance.entity_id: ExpectedColor(mireds=250),
        color.entity_id: ExpectedColor(xy=RED.xy),
    }

    recall = ActivationOutcome(
        static_contents={
            dynamic.ieee: StaticSceneContent(143, 447),
            failed.ieee: StaticSceneContent(143, None, xy=GREEN.xy),
            ambiance.ieee: StaticSceneContent(200, 447, on=False),
            plain.ieee: StaticSceneContent(200, None),
            # an on/off light below the full level is switched off
            relay.ieee: StaticSceneContent(200, None),
        }
    )
    expected = expected_lamps(lamps, recall)
    assert expected.on_entities == {dynamic.entity_id, failed.entity_id, plain.entity_id}
    assert expected.animating_entities == set()
    assert expected.colors == {
        dynamic.entity_id: ExpectedColor(mireds=447),
        failed.entity_id: ExpectedColor(xy=GREEN.xy),
    }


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


async def test_unavailable_lamps_alone_do_not_clear(
    hass: HomeAssistant, manager: ZhaScenesManager
) -> None:
    await manager.async_activate(ZONE_ID, "relax")
    # ZHA reloads or a wall switch cuts the power
    for n in range(1, 5):
        _set_state(hass, n, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "relax"


async def test_lamp_off_in_a_saved_scene_stays_off(
    hass: HomeAssistant, manager: ZhaScenesManager
) -> None:
    zone = manager.zones[ZONE_ID]
    zone.captured_scenes.append(
        CapturedScene(
            "captured:1",
            "Evening",
            0x20,
            {
                lamp(1).ieee: LampState(on=True, level=200, mireds=300),
                lamp(2).ieee: LampState(on=False),
            },
        )
    )
    # the select lists the new scene
    manager.async_update_palettes([])
    await manager.async_activate(ZONE_ID, "captured:1")
    _report(hass, 1, mireds=300)
    _set_state(hass, 2, STATE_OFF)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "captured:1"

    _set_state(hass, 1, STATE_OFF)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None
    assert hass.states.get(SELECT).attributes["previous_option"] == "Evening"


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


@pytest.mark.parametrize(("mireds", "reported"), [(153, 170), (500, 480)])
async def test_colour_temperature_tolerance(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
    mireds: int,
    reported: int,
) -> None:
    lamps = [lamp(3, LampKind.COLOR_TEMP)]
    _report(hass, 3, mireds=330)
    await hass.async_block_till_done()
    tracker.record_activation(
        ZONE_ID,
        "white",
        lamps,
        _static(lamps, StaticSceneContent(200, mireds)),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    # the report of the scene arrives late, a few mired off
    _report(hass, 3, mireds=mireds)
    await hass.async_block_till_done()
    _report(hass, 3, mireds=mireds + (10 if mireds < 300 else -10))
    await hass.async_block_till_done()
    assert cleared == []

    _report(hass, 3, mireds=reported)
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_clamped_colour_temperatures_keep_the_scene(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    warm = lamp(1, LampKind.COLOR_TEMP, max_mireds=454)
    cool = lamp(2, LampKind.COLOR_TEMP, min_mireds=250)
    _report(hass, 1, mireds=300)
    _report(hass, 2, mireds=300)
    await hass.async_block_till_done()
    # rest is warmer than the one lamp, energize cooler than the other
    outcome = ActivationOutcome(
        static_contents={
            warm.ieee: StaticSceneContent(64, 500),
            cool.ieee: StaticSceneContent(254, 156),
        }
    )
    tracker.record_activation(
        ZONE_ID, "mixed", [warm, cool], outcome, transition=None, context=Context()
    )
    freezer.tick(SETTLED)
    _report(hass, 1, mireds=454)
    _report(hass, 2, mireds=250)
    await hass.async_block_till_done()
    assert cleared == []
    assert tracker.zone_state(ZONE_ID) is not None


async def test_colour_temperature_lamp_without_palette_temperature(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    ambiance = lamp(3, LampKind.COLOR_TEMP)
    _report(hass, 3, mireds=200)
    await hass.async_block_till_done()
    target = LampTarget(xy=RED.xy, brightness=50.0, gradient=PALETTE_GRADIENT)
    tracker.record_activation(
        ZONE_ID,
        "custom:a",
        [ambiance],
        ActivationOutcome(targets={ambiance.ieee: target}),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    # the lamp cannot show the colour it was given; whatever it shows fits
    _report(hass, 3, mireds=366)
    await hass.async_block_till_done()
    assert cleared == []


@pytest.mark.parametrize(
    ("later", "clears"),
    [
        ({"xy": (0.18, 0.70)}, False),
        ({"xy": (0.30, 0.60)}, True),
        ({"mireds": 366}, True),
    ],
)
async def test_out_of_gamut_colour_is_adopted_from_the_first_report(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
    later: dict[str, Any],
    clears: bool,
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

    _report(hass, 4, **later)
    await hass.async_block_till_done()
    assert bool(cleared) is clears


async def test_statically_recalled_gradient_lamp(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    gradient = lamp(1)
    _report(hass, 1, xy=BLUE.xy)
    await hass.async_block_till_done()
    # a gradient lamp that could not store the palette shows the gradient's first point
    target = LampTarget(xy=PALETTE_GRADIENT.points[0], brightness=50.0, gradient=PALETTE_GRADIENT)
    tracker.record_activation(
        ZONE_ID,
        "custom:a",
        [gradient],
        ActivationOutcome(targets={gradient.ieee: target}, failed=frozenset({gradient.entity_id})),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    _report(hass, 1, xy=(0.64, 0.33))
    await hass.async_block_till_done()
    assert cleared == []
    _report(hass, 1, mireds=300)
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_first_report_in_colour_temperature_clears(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    color = lamp(4, LampKind.COLOR)
    _report(hass, 4, xy=BLUE.xy)
    await hass.async_block_till_done()
    tracker.record_activation(
        ZONE_ID,
        "captured:red",
        [color],
        _static([color], StaticSceneContent(200, None, xy=RED.xy)),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    _report(hass, 4, mireds=366)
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


async def test_colour_temperature_lamp_in_a_dynamic_zone(
    hass: HomeAssistant, manager: ZhaScenesManager, freezer: FrozenDateTimeFactory
) -> None:
    await manager.async_activate(ZONE_ID, "custom:a")
    # the integration set the ambiance lamp to the palette's colour temperature
    assert hass.states.get(_entity(3)).attributes[ATTR_COLOR_MODE] == ColorMode.COLOR_TEMP
    freezer.tick(SETTLED)
    _report(hass, 3, mireds=400, brightness=10)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"

    _report(hass, 3, mireds=250, brightness=10)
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


async def test_later_colour_in_the_same_context_clears(
    hass: HomeAssistant, manager: ZhaScenesManager
) -> None:
    # a script starts a scene and then sets a colour
    script = Context()
    await manager.async_activate(ZONE_ID, "relax", context=script)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: _entity(4), ATTR_XY_COLOR: RED.xy},
        blocking=True,
        context=script,
    )
    assert manager.zone_record(ZONE_ID).active_key is None
    assert hass.states.get(SELECT).context.id == script.id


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
                {"group_id": SECOND_GROUP, "entity_id": "light.other_group"},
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

    # a group sharing the lamps; it ends the other even when that ignores manual changes
    manager.zones[ZONE_ID].track_manual_changes = False
    await manager.async_activate(SECOND_ZONE_ID, "bright")
    assert len(group_signals) == 2
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager.zone_record(SECOND_ZONE_ID).active_key == "bright"
    assert second_signals == []


@pytest.mark.parametrize(
    ("service", "data", "clears"),
    [
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.lamp_04", ATTR_XY_COLOR: [0.3, 0.3]}, True),
        (SERVICE_TOGGLE, {ATTR_ENTITY_ID: "light.lamp_04", "hs_color": [30, 50]}, True),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.zone_group", "white": 200}, True),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.other, light.lamp_01", "profile": "x"}, True),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: ["light.other", "light.lamp_02"], "effect": "c"}, True),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "all", ATTR_COLOR_TEMP_KELVIN: 3000}, True),
        (SERVICE_TURN_ON, {"area_id": "living_room", "rgb_color": [255, 0, 0]}, True),
        (SERVICE_TURN_ON, {"color_name": "red", "entity_id": "light.lamp_03"}, True),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.lamp_04", ATTR_BRIGHTNESS: 10}, False),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.lamp_04", "transition": 3}, False),
        (SERVICE_TURN_OFF, {ATTR_ENTITY_ID: "light.zone_group"}, False),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "light.other", ATTR_XY_COLOR: [0.3, 0.3]}, False),
        (SERVICE_TURN_ON, {ATTR_ENTITY_ID: "none", ATTR_XY_COLOR: [0.3, 0.3]}, False),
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


async def test_ignoring_manual_changes(
    hass: HomeAssistant, manager: ZhaScenesManager, freezer: FrozenDateTimeFactory
) -> None:
    zone = manager.zones[ZONE_ID]
    zone.track_manual_changes = False
    assert zone.to_dict()["track_manual_changes"] is False
    assert ZoneConfig.from_dict(zone.to_dict()).track_manual_changes is False
    await manager.async_activate(ZONE_ID, "relax")
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.unsub_members is None
    freezer.tick(SETTLED)

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: "light.zone_group", ATTR_XY_COLOR: RED.xy},
        blocking=True,
    )
    for n in range(1, 5):
        _set_state(hass, n, STATE_OFF)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "relax"

    zone.track_manual_changes = True
    assert "track_manual_changes" not in zone.to_dict()
    assert ZoneConfig.from_dict(zone.to_dict()).track_manual_changes is True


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
    hass_storage[DOMAIN] = _stored(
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
    assert _no_frames(transport)


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_watches_a_zone_that_is_on(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    _report(hass, 1, xy=(0.6, 0.3))
    _set_state(hass, 2, STATE_OFF)
    _report(hass, 4, xy=(0.6, 0.3))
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
    # expected colours stay un-adopted on restore so a stale pre-poll state is not adopted
    assert state.expected_colors == {
        _entity(3): ExpectedColor(mireds=400),
        _entity(4): ExpectedColor(xy=BLUE.xy),
    }
    assert _no_frames(transport)

    # first changed colour report is adopted cleanly without grace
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


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_before_poll_and_color_temp_change(
    hass: HomeAssistant, entry: MockConfigEntry, transport: FakeTransport, hass_storage: dict
) -> None:
    # lamp 4 still shows a stale colour temperature from before a ZCL recall when HA reloads
    _report(hass, 4, mireds=447)
    manager = await _setup_with_record(
        hass,
        entry,
        hass_storage,
        {"active_key": "custom:a", "active_kind": "palette", "dynamic": True},
    )
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.expected_colors[_entity(4)] == ExpectedColor(xy=BLUE.xy, baseline_adopted=False)

    # ZHA polls the recalled colour: adopted cleanly instead of falsely clearing
    _report(hass, 4, xy=(0.64, 0.32))
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "custom:a"
    assert state.expected_colors[_entity(4)] == ExpectedColor(
        xy=(0.64, 0.32), baseline_adopted=True
    )

    # restoring again while lamp 4 is in COLOR_TEMP still catches a COLOR_TEMP change
    _report(hass, 4, mireds=447)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None

    manager._restore_tracking(
        manager.zones[ZONE_ID],
        ZoneStateRecord(active_key="custom:a", active_kind=SceneKind.PALETTE, dynamic=True),
    )
    manager._ensure_record(ZONE_ID).active_key = "custom:a"
    _report(hass, 4, mireds=250)
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None
    assert _no_frames(transport)


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_without_lamps_keeps_the_scene(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict
) -> None:
    for n in range(1, 5):
        _set_state(hass, n, STATE_OFF)
    with patch(
        f"{INTEGRATION}.manager.async_zone_lamps", side_effect=HomeAssistantError("no ZHA group")
    ):
        manager = await _setup_with_record(
            hass, entry, hass_storage, {"active_key": "relax", "active_kind": "standard"}
        )
    assert manager.zone_record(ZONE_ID).active_key == "relax"
    assert manager._tracker.zone_state(ZONE_ID) is None
    assert hass.states.get(SELECT).state == "Relax"


async def test_unavailable_lamp_is_tracked_on_activation(
    hass: HomeAssistant, manager: ZhaScenesManager, transport: FakeTransport
) -> None:
    _set_state(hass, 4, STATE_UNAVAILABLE)
    await manager.async_activate(ZONE_ID, "relax")

    # lamp 4 was unavailable during dispatch so nothing was written to it, yet it is tracked
    assert lamp(4).ieee not in {ieee for ieee, _, _ in transport.requests}
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert _entity(4) in state.tracked_entities
    assert _entity(4) not in state.expected_on_entities

    # a manual colour call targeting the unavailable lamp still clears the zone
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: _entity(4), ATTR_XY_COLOR: RED.xy},
        blocking=True,
    )
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_hs_color_mode_reports(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
    freezer: FrozenDateTimeFactory,
) -> None:
    color = lamp(4, LampKind.COLOR)
    hass.states.async_set(
        _entity(4),
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.COLOR_TEMP,
            ATTR_COLOR_TEMP_KELVIN: RELAX_KELVIN,
        },
    )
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

    # first HS report adopts xy_color as baseline
    hass.states.async_set(
        _entity(4),
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_HS_COLOR: (120.0, 80.0),
            ATTR_XY_COLOR: (0.17, 0.70),
        },
    )
    await hass.async_block_till_done()
    assert cleared == []

    # within tolerance keeps the scene
    hass.states.async_set(
        _entity(4),
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_HS_COLOR: (121.0, 80.0),
            ATTR_XY_COLOR: (0.18, 0.70),
        },
    )
    await hass.async_block_till_done()
    assert cleared == []

    # far HS report clears the zone
    hass.states.async_set(
        _entity(4),
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_HS_COLOR: (20.0, 90.0),
            ATTR_XY_COLOR: (0.55, 0.35),
        },
    )
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]

    # animating lamp in HS mode stays active across HS changes and clears on COLOR_TEMP
    cleared.clear()
    dyn = lamp(1)
    hass.states.async_set(
        _entity(1),
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_HS_COLOR: (10.0, 90.0),
            ATTR_XY_COLOR: RED.xy,
        },
    )
    target = LampTarget(xy=RED.xy, brightness=50.0, gradient=PALETTE_GRADIENT)
    tracker.record_activation(
        ZONE_ID,
        "custom:a",
        [dyn],
        ActivationOutcome(targets={dyn.ieee: target}, animating=frozenset({dyn.entity_id})),
        transition=None,
        context=Context(),
    )
    freezer.tick(SETTLED)
    hass.states.async_set(
        _entity(1),
        STATE_ON,
        {
            ATTR_BRIGHTNESS: 128,
            ATTR_COLOR_MODE: ColorMode.HS,
            ATTR_HS_COLOR: (120.0, 90.0),
            ATTR_XY_COLOR: GREEN.xy,
        },
    )
    await hass.async_block_till_done()
    assert cleared == []
    _report(hass, 1, mireds=366)
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]


async def test_light_service_indirect_targets(
    hass: HomeAssistant,
    manager: ZhaScenesManager,
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    floor_registry: fr.FloorRegistry,
    label_registry: lr.LabelRegistry,
) -> None:
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", lamp(2).ieee)},
        name="Lamp 2",
    )
    floor = floor_registry.async_create("Ground floor")
    area = area_registry.async_create("Living room", floor_id=floor.floor_id)
    device_registry.async_update_device(device.id, area_id=area.id)
    label = label_registry.async_create("Accent")
    entity_registry.async_get_or_create(
        "light",
        "zha",
        "lamp-02",
        suggested_object_id="lamp_02",
        config_entry=zha_entry,
        device_id=device.id,
    )
    entity_registry.async_update_entity(_entity(2), labels={label.label_id})

    for target_key, target_id in (
        ("device_id", device.id),
        ("floor_id", floor.floor_id),
        ("label_id", label.label_id),
    ):
        await manager.async_activate(ZONE_ID, "relax")
        call = Context()
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {target_key: target_id, ATTR_XY_COLOR: [0.3, 0.3]},
            blocking=True,
            context=call,
        )
        await hass.async_block_till_done()
        assert manager.zone_record(ZONE_ID).active_key is None
        assert hass.states.get(SELECT).context.id == call.id


async def test_off_to_unavailable_clears_while_all_unavailable_stays_active(
    hass: HomeAssistant,
    tracker: ZoneStateTracker,
    cleared: list[tuple[str, Context | None]],
) -> None:
    lamps = [lamp(1), lamp(2)]
    outcome = _static(lamps, StaticSceneContent(200, 447))

    # [off, on] -> [off, unavailable] clears consistently with restart
    _report(hass, 1, mireds=447)
    _report(hass, 2, mireds=447)
    tracker.record_activation(ZONE_ID, "relax", lamps, outcome, transition=None, context=Context())
    _set_state(hass, 1, STATE_OFF)
    await hass.async_block_till_done()
    assert cleared == []
    _set_state(hass, 2, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert [zone_id for zone_id, _ in cleared] == [ZONE_ID]

    # [off, on] -> [unavailable, on] stays active
    cleared.clear()
    _report(hass, 1, mireds=447)
    _report(hass, 2, mireds=447)
    tracker.record_activation(ZONE_ID, "relax", lamps, outcome, transition=None, context=Context())
    _set_state(hass, 1, STATE_OFF)
    await hass.async_block_till_done()
    _set_state(hass, 1, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert cleared == []

    # [on, on] -> [unavailable, unavailable] stays active
    _set_state(hass, 2, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert cleared == []


async def test_toggle_with_color_on_already_on_lamp_does_not_clear(
    hass: HomeAssistant, manager: ZhaScenesManager
) -> None:
    await manager.async_activate(ZONE_ID, "relax")
    for n in range(1, 5):
        _report(hass, n, mireds=447)
    hass.states.async_set("light.zone_group", STATE_ON)
    await hass.async_block_till_done()

    # toggling one already-on lamp off with colour kwargs does not falsely clear
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TOGGLE,
        {ATTR_ENTITY_ID: _entity(4), ATTR_XY_COLOR: RED.xy},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "relax"

    # toggling `all` while every zone entity is already on does not clear either
    _report(hass, 4, mireds=447)
    await hass.async_block_till_done()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TOGGLE,
        {ATTR_ENTITY_ID: "all", ATTR_XY_COLOR: RED.xy},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key == "relax"

    # toggling a lamp that is currently off applies colour and clears the zone
    _set_state(hass, 4, STATE_OFF)
    await hass.async_block_till_done()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TOGGLE,
        {ATTR_ENTITY_ID: _entity(4), ATTR_XY_COLOR: RED.xy},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert manager.zone_record(ZONE_ID).active_key is None


async def test_call_service_listener_lazy_attach_and_detach(
    hass: HomeAssistant, cleared: list[tuple[str, Context | None]]
) -> None:
    zones = {
        "z_off": ZoneConfig(
            group_id=0x0001, entity_id="light.group_off", track_manual_changes=False
        ),
        "z_one": ZoneConfig(group_id=0x0002, entity_id="light.group_one"),
        "z_two": ZoneConfig(group_id=0x0003, entity_id="light.group_two"),
    }
    tracker = ZoneStateTracker(
        hass, zones, lambda zone_id, context: cleared.append((zone_id, context))
    )
    baseline = hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0)
    try:
        # a zone with track_manual_changes=False does not attach the call_service listener
        tracker.record_activation(
            "z_off",
            "relax",
            [lamp(1)],
            _static([lamp(1)], StaticSceneContent(200, 447)),
            transition=None,
            context=Context(),
        )
        assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == baseline
        assert tracker._unsub_service is None

        # activating a tracking zone attaches one listener
        tracker.record_activation(
            "z_one",
            "relax",
            [lamp(2)],
            _static([lamp(2)], StaticSceneContent(200, 447)),
            transition=None,
            context=Context(),
        )
        assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == baseline + 1

        # a second tracking zone shares the single listener
        tracker.record_activation(
            "z_two",
            "relax",
            [lamp(3)],
            _static([lamp(3)], StaticSceneContent(200, 447)),
            transition=None,
            context=Context(),
        )
        assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == baseline + 1

        # clearing one tracking zone keeps the listener while the other remains active
        tracker.clear_zone("z_one")
        assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == baseline + 1

        # clearing the last tracking zone detaches it even while z_off stays active
        tracker.clear_zone("z_two")
        assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == baseline
        assert tracker._unsub_service is None
        assert tracker.zone_state("z_off") is not None
    finally:
        tracker.async_stop()


@pytest.mark.usefixtures("zha", "group_device")
async def test_failed_setup_cleans_up_tracker_listeners(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage: dict
) -> None:
    baseline = hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0)
    hass_storage[DOMAIN] = _stored(
        {
            "palettes": [],
            STORE_KEY_ZONES: {ZONE_ID: {"active_key": "relax", "active_kind": "standard"}},
        }
    )
    seen_listeners: list[int] = []

    def fail_setup(*_: object) -> None:
        seen_listeners.append(hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0))
        raise RuntimeError("platform boom")

    with patch.object(
        hass.config_entries,
        "async_forward_entry_setups",
        AsyncMock(side_effect=fail_setup),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert seen_listeners == [baseline + 1]
    assert hass.bus.async_listeners().get(EVENT_CALL_SERVICE, 0) == baseline
    assert entry.runtime_data._tracker.zone_state(ZONE_ID) is None
    for n in range(1, 5):
        _set_state(hass, n, STATE_OFF)
    await hass.async_block_till_done()
    assert entry.runtime_data.zone_record(ZONE_ID).active_key == "relax"


@pytest.mark.usefixtures("zha", "group_device")
async def test_restore_saved_and_smart_scenes(
    hass: HomeAssistant, transport: FakeTransport, hass_storage: dict
) -> None:
    saved_entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "clusters": [],
                    "palettes": ["custom:a"],
                    "captured_scenes": [
                        {
                            "key": "captured:1",
                            "name": "Evening",
                            "scene_id": 0x20,
                            "lamps": {
                                lamp(1).ieee: {"on": True, "level": 200, "xy": list(GREEN.xy)},
                                lamp(2).ieee: {"on": False},
                                lamp(3).ieee: {"on": True, "level": 150, "mireds": 300},
                            },
                        }
                    ],
                }
            ]
        },
    )
    saved_entry.add_to_hass(hass)
    _report(hass, 1, xy=GREEN.xy)
    _set_state(hass, 2, STATE_OFF)
    _report(hass, 3, mireds=300)
    manager = await _setup_with_record(
        hass,
        saved_entry,
        hass_storage,
        {"active_key": "captured:1", "active_kind": "saved"},
    )
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.key == "captured:1"
    assert state.expected_on_entities == {_entity(1), _entity(3)}
    assert state.animating_entities == set()
    assert state.expected_colors == {
        _entity(1): ExpectedColor(xy=GREEN.xy),
        _entity(3): ExpectedColor(mireds=300),
    }
    assert _no_frames(transport)

    # restoring a smart scene resolves its active slot scene (palette, animating vs static)
    zone = manager.zones[ZONE_ID]
    smart_dynamic = ZoneStateRecord(
        active_key="smart:evening",
        active_kind=SceneKind.SMART,
        smart_slot_scene="custom:a",
        dynamic=True,
    )
    manager._restore_tracking(zone, smart_dynamic)
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.key == "smart:evening"
    assert state.animating_entities == {_entity(1), _entity(2)}
    assert state.expected_colors == {
        _entity(3): ExpectedColor(mireds=400),
        _entity(4): ExpectedColor(xy=BLUE.xy),
    }

    smart_static = ZoneStateRecord(
        active_key="smart:evening",
        active_kind=SceneKind.SMART,
        smart_slot_scene="custom:a",
        dynamic=False,
    )
    manager._restore_tracking(zone, smart_static)
    state = manager._tracker.zone_state(ZONE_ID)
    assert state is not None
    assert state.animating_entities == set()
    assert _entity(1) in state.expected_colors
    assert _entity(2) in state.expected_colors

    # smart scene whose slot scene's lamps are all off clears on restore
    for n in range(1, 5):
        _set_state(hass, n, STATE_OFF)
    record = manager._ensure_record(ZONE_ID)
    record.active_key = "smart:evening"
    record.active_kind = SceneKind.SMART
    record.smart_slot_scene = "relax"
    manager._restore_tracking(zone, record)
    assert manager.zone_record(ZONE_ID).active_key is None
    assert manager.zone_record(ZONE_ID).previous_key == "smart:evening"
