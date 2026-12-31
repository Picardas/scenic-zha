"""Frames and reads through ZHA's zigpy application, with zigpy's own response parsing."""

from collections.abc import Generator
from datetime import timedelta
from functools import partial
from typing import Any
from unittest.mock import AsyncMock, MagicMock, call, patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from zha.application.const import (
    ATTR_TYPE,
    ZHA_GW_MSG,
    ZHA_GW_MSG_DEVICE_JOINED,
    ZHA_GW_MSG_DEVICE_REMOVED,
    ZHA_GW_MSG_GROUP_MEMBER_ADDED,
    ZHA_GW_MSG_GROUP_MEMBER_REMOVED,
    ZHA_GW_MSG_GROUP_REMOVED,
)
from zha.application.platforms.light import Light, LightGroup
from zha.application.platforms.light.const import ColorMode
from zha.application.platforms.switch import Switch
from zigpy.exceptions import DeliveryError, ZigbeeException
from zigpy.profiles import zha as zha_profile, zll as zll_profile
from zigpy.types import EUI64
from zigpy.util import ListenableMixin
from zigpy.zcl import AttributeUpdatedEvent, foundation
from zigpy.zcl.clusters.general import LevelControl, OnOff, Scenes

from custom_components.scenic_zha import zigbee
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.models import Lamp, LampKind, ZoneConfig
from custom_components.scenic_zha.protocol import (
    ATTR_HUE_FEATURES,
    CLUSTER_HUE_EFFECTS,
    CLUSTER_LEVEL,
    CLUSTER_ON_OFF,
    CLUSTER_SCENES,
    CMD_ADD_HUE_SCENE,
    CMD_DYNAMIC_PALETTE,
    CMD_MOVE_TO_LEVEL,
    CMD_RECALL_SCENE,
    MANUFACTURER_SIGNIFY,
)
from custom_components.scenic_zha.zigbee import (
    SEND_RETRIES,
    SEND_RETRY_DELAY,
    ZhaSceneTransport,
    async_color_temperature_lights,
    async_device_lights,
    async_find_rooms,
    async_listen_device_announces,
    async_listen_room_changes,
    async_zone_lamps,
    async_zone_plugs,
)

from .common import GROUP, GROUP_TWO, INTEGRATION, lamp, register_zha_lamps


def _dev(ieee: str, **kwargs: Any) -> MagicMock:
    return MagicMock(ieee=EUI64.convert(ieee), **kwargs)


def _fake_zha_light(device: MagicMock, entity_id: str, entity: object) -> MagicMock:
    ref = MagicMock(ha_entity_id=entity_id)
    ref.entity_data.entity = entity
    ref.entity_data.device_proxy.device = device
    return ref


def _make_rooms_proxy(
    devices: dict[EUI64, MagicMock],
    lights: dict[int, MagicMock],
    groups: dict[int, MagicMock],
    group_names: dict[int, str],
) -> tuple[MagicMock, MagicMock]:
    refs: dict[Any, list[MagicMock]] = {
        device.ieee: [_fake_zha_light(device, f"light.lamp_0{n}", lights[n])]
        for n, device in enumerate(devices.values(), 1)
    }
    group_entity = MagicMock(spec=LightGroup)
    for group_id, name in group_names.items():
        ref = MagicMock(ha_entity_id=f"light.{name}", entity_data=MagicMock(is_group_entity=True))
        ref.entity_data.entity = group_entity
        ref.entity_data.group_proxy.group.group_id = group_id
        refs[f"group_{group_id}"] = [ref]
    proxy = MagicMock(ha_entity_refs=refs)
    proxy.gateway.groups = groups
    proxy.gateway.devices = devices
    return proxy, group_entity


@pytest.fixture
def endpoint() -> Generator[MagicMock]:
    """Return the zigpy endpoint of lamp 1 behind a fake ZHA gateway; its tsn is 0x2a."""
    endpoint = MagicMock()
    device = MagicMock()
    device.device.get_sequence.return_value = 0x2A
    device.device.endpoints = {lamp(1).endpoint_id: endpoint}
    proxy = MagicMock()
    proxy.gateway.devices = {EUI64.convert(lamp(1).ieee): device}
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        yield endpoint


@pytest.fixture
def group(monkeypatch: pytest.MonkeyPatch) -> Generator[MagicMock]:
    """
    Return the zigpy group of the zone behind a fake ZHA gateway; its tsn is 0x2a.

    A failed groupcast is sent again without waiting.
    """
    monkeypatch.setattr(zigbee, "SEND_RETRY_DELAY", 0)
    group = MagicMock()
    group.get_sequence.return_value = 0x2A
    group.request = AsyncMock(return_value=None)
    proxy = MagicMock()
    proxy.gateway.groups = {GROUP: MagicMock(zigpy_group=group)}
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        yield group


@pytest.mark.parametrize("status", [0x00, 0x89])
async def test_signify_add_scene(hass: HomeAssistant, endpoint: MagicMock, status: int) -> None:
    # how a Signe answered the bridge, parsed by zigpy's Scenes cluster
    _, response = Scenes(MagicMock()).deserialize(bytes.fromhex(f"1d0b10e402{status:02x}a8f71e"))
    endpoint.request = AsyncMock(return_value=response)

    result = await ZhaSceneTransport(hass).async_scene_request(
        lamp(1), CMD_ADD_HUE_SCENE, b"\x01\x02", manufacturer=MANUFACTURER_SIGNIFY
    )

    assert result == status
    endpoint.request.assert_awaited_once_with(
        CLUSTER_SCENES,
        0x2A,
        bytes.fromhex("050b102a020102"),
        command_id=CMD_ADD_HUE_SCENE,
        retries=SEND_RETRIES,
        retry_delay=SEND_RETRY_DELAY,
    )


async def test_read_features(hass: HomeAssistant, endpoint: MagicMock) -> None:
    cluster = endpoint.in_clusters[CLUSTER_HUE_EFFECTS]
    response, _ = foundation.ReadAttributesResponse.deserialize(bytes.fromhex("0100001b2f000000"))
    cluster.read_attributes_raw = AsyncMock(return_value=response)

    assert await ZhaSceneTransport(hass).async_read_features(lamp(1)) == 0x2F
    cluster.read_attributes_raw.assert_awaited_once_with(
        [ATTR_HUE_FEATURES],
        manufacturer=MANUFACTURER_SIGNIFY,
        retries=SEND_RETRIES,
        retry_delay=SEND_RETRY_DELAY,
    )


@pytest.mark.parametrize(
    "response",
    [
        # unsupported attribute
        foundation.ReadAttributesResponse.deserialize(bytes.fromhex("010086"))[0],
        # read rejected: unsupported manufacturer general command
        foundation.DefaultResponse(
            command_id=0x00, status=foundation.Status.UNSUP_MANUF_GENERAL_COMMAND
        ),
    ],
)
async def test_read_features_without_bitmap(
    hass: HomeAssistant, endpoint: MagicMock, response: object
) -> None:
    endpoint.in_clusters[CLUSTER_HUE_EFFECTS].read_attributes_raw = AsyncMock(return_value=response)
    with pytest.raises(TransportError):
        await ZhaSceneTransport(hass).async_read_features(lamp(1))


@pytest.mark.parametrize(
    "case",
    ["dynamic_lamp", "command"],
)
async def test_unicast_command_framing(hass: HomeAssistant, endpoint: MagicMock, case: str) -> None:
    endpoint.request = AsyncMock(return_value=None)
    transport = ZhaSceneTransport(hass)
    if case == "dynamic_lamp":
        await transport.async_start_dynamic_lamp(lamp(1), b"\x01\x02")
        # cluster and manufacturer specific without default response, Signify, tsn, command 0x00
        expected_cluster, expected_cmd, expected_hex = (
            CLUSTER_SCENES,
            CMD_DYNAMIC_PALETTE,
            "150b102a000102",
        )
    else:
        await transport.async_command(lamp(1), CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, b"\xc8")
        # cluster specific without default response, tsn, command 0x00
        expected_cluster, expected_cmd, expected_hex = CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, "112a00c8"

    endpoint.request.assert_awaited_once_with(
        expected_cluster,
        0x2A,
        bytes.fromhex(expected_hex),
        command_id=expected_cmd,
        expect_reply=False,
        retries=SEND_RETRIES,
        retry_delay=SEND_RETRY_DELAY,
    )
    if case == "command":
        endpoint.request = AsyncMock(side_effect=DeliveryError("Send failed: CCA_FAILURE"))
        with pytest.raises(TransportError):
            await transport.async_command(lamp(1), CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, b"\xc8")


@pytest.mark.parametrize(
    ("side_effect", "expected_calls", "error_match"),
    [
        pytest.param(None, 1, None, id="ok"),
        pytest.param([DeliveryError("Send failed: CCA_FAILURE"), None], 2, None, id="retry_ok"),
        pytest.param(
            DeliveryError("Send failed: CCA_FAILURE"),
            SEND_RETRIES + 1,
            "CCA_FAILURE",
            id="exhausted",
        ),
        pytest.param(TimeoutError, 1, "TimeoutError", id="timeout"),
    ],
)
async def test_group_command_retry_and_errors(
    hass: HomeAssistant,
    group: MagicMock,
    side_effect: object,
    expected_calls: int,
    error_match: str | None,
) -> None:
    if isinstance(side_effect, list) or side_effect is not None:
        group.request.side_effect = side_effect

    if error_match is None:
        await ZhaSceneTransport(hass).async_group_command(
            GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, b"\x92\xdd\x0a"
        )
    else:
        with pytest.raises(TransportError, match=error_match):
            await ZhaSceneTransport(hass).async_group_command(
                GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, b"\x92\xdd\x0a"
            )

    frame = call(0x0104, CLUSTER_SCENES, 0x2A, bytes.fromhex("112a0592dd0a"))
    assert group.request.await_args_list == [frame] * expected_calls


async def test_assume_state(hass: HomeAssistant, endpoint: MagicMock) -> None:
    on_off, level = MagicMock(), MagicMock()
    endpoint.in_clusters = {CLUSTER_ON_OFF: on_off, CLUSTER_LEVEL: level}
    transport = ZhaSceneTransport(hass)

    transport.assume_state(lamp(1), 120)
    level.update_attribute.assert_called_once_with(0x0000, 120)
    assert on_off.update_attribute.call_args.args == (0x0000, True)

    transport.assume_state(lamp(1), None)
    level.update_attribute.assert_called_once()
    assert on_off.update_attribute.call_args.args == (0x0000, False)


async def test_ping_reads_on_off_and_translates_errors(
    hass: HomeAssistant, endpoint: MagicMock
) -> None:
    """async_ping reads on_off uncached with zero retries and translates zigpy errors."""
    on_off = MagicMock()
    on_off.read_attributes = AsyncMock(return_value=({OnOff.AttributeDefs.on_off.id: True}, {}))
    endpoint.in_clusters = {CLUSTER_ON_OFF: on_off}
    transport = ZhaSceneTransport(hass)

    await transport.async_ping(lamp(1))
    on_off.read_attributes.assert_awaited_once_with(
        [OnOff.AttributeDefs.on_off.id], allow_cache=False, retries=0
    )

    on_off.read_attributes = AsyncMock(side_effect=DeliveryError("Send failed: MAC_NO_ACK"))
    with pytest.raises(TransportError, match="MAC_NO_ACK"):
        await transport.async_ping(lamp(1))


async def test_device_last_seen(hass: HomeAssistant) -> None:
    """device_last_seen returns numeric timestamps and None when unavailable or non-numeric."""
    dev = MagicMock(last_seen=1234.5)
    proxy = MagicMock()
    proxy.gateway.devices = {EUI64.convert(lamp(1).ieee): dev}
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        assert zigbee.device_last_seen(hass, lamp(1).ieee) == 1234.5
        assert zigbee.device_last_seen(hass, lamp(2).ieee) is None
        dev.last_seen = True
        assert zigbee.device_last_seen(hass, lamp(1).ieee) is None
        dev.last_seen = None
        assert zigbee.device_last_seen(hass, lamp(1).ieee) is None
        assert zigbee.device_last_seen(hass, "not-an-ieee") is None

    with patch(
        f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", side_effect=HomeAssistantError("not ready")
    ):
        assert zigbee.device_last_seen(hass, lamp(1).ieee) is None


@pytest.mark.parametrize("group_fade", [False, True])
async def test_assume_state_ends_a_running_fade(
    hass: HomeAssistant, endpoint: MagicMock, group_fade: bool
) -> None:
    zigpy_endpoint = MagicMock(endpoint_id=lamp(1).endpoint_id)
    on_off = OnOff(zigpy_endpoint, is_server=True)
    level = LevelControl(zigpy_endpoint, is_server=True)
    endpoint.in_clusters = {CLUSTER_ON_OFF: on_off, CLUSTER_LEVEL: level}
    old_timer = MagicMock()
    # a light of ZHA itself, fading out with a stale buffered level and active timer
    light = Light.__new__(Light)
    light.__dict__.update(
        _state=False,
        _brightness=1,
        _off_with_transition=True,
        _off_brightness=200,
        _transitioning_individual=not group_fade,
        _transitioning_group=group_fade,
        _transition_listener=old_timer,
        _transition_brightness_buffer=42,
        _tracked_handles=[],
        debug=MagicMock(),
        maybe_emit_state_changed_event=MagicMock(),
    )
    on_off.on_event(AttributeUpdatedEvent.event_type, light.handle_attribute_updated)
    level.on_event(AttributeUpdatedEvent.event_type, light.handle_level_attribute_updated)
    proxy = zigbee.get_zha_gateway_proxy(hass)
    proxy.get_entity_reference.return_value.entity_data.entity = light

    try:
        ZhaSceneTransport(hass).assume_state(lamp(1), 120)

        old_timer.cancel.assert_called_once()
        assert light._state is True
        assert light._brightness == 120
        assert light._transition_brightness_buffer is None
        # stale buffered 42 never emitted before level and on_off applied
        assert light.maybe_emit_state_changed_event.call_count == 2
        assert light.is_transitioning
        assert light._transition_listener is not None
        assert not light._transition_listener.cancelled()
        assert light._transition_listener in light._tracked_handles
    finally:
        light._async_unsub_transition_listener()


def _zha_light_with_clusters(
    hass: HomeAssistant, endpoint: MagicMock
) -> tuple[Light, OnOff, LevelControl]:
    """Attach a real ZHA Light instance to fake `endpoint` with OnOff and LevelControl clusters."""
    zigpy_endpoint = MagicMock(endpoint_id=lamp(1).endpoint_id)
    on_off = OnOff(zigpy_endpoint, is_server=True)
    level = LevelControl(zigpy_endpoint, is_server=True)
    endpoint.in_clusters = {CLUSTER_ON_OFF: on_off, CLUSTER_LEVEL: level}
    light = Light.__new__(Light)
    light.__dict__.update(
        _state=True,
        _brightness=200,
        _off_with_transition=False,
        _off_brightness=None,
        _transitioning_individual=False,
        _transitioning_group=False,
        _transition_listener=None,
        _transition_brightness_buffer=None,
        _tracked_handles=[],
        debug=MagicMock(),
        maybe_emit_state_changed_event=MagicMock(),
    )
    on_off.on_event(AttributeUpdatedEvent.event_type, light.handle_attribute_updated)
    level.on_event(AttributeUpdatedEvent.event_type, light.handle_level_attribute_updated)
    proxy = zigbee.get_zha_gateway_proxy(hass)
    proxy.get_entity_reference.return_value.entity_data.entity = light
    return light, on_off, level


async def test_guard_transition_discards_stale_mid_fade_and_honors_off(
    hass: HomeAssistant, endpoint: MagicMock
) -> None:
    light, on_off, level = _zha_light_with_clusters(hass, endpoint)
    transport = ZhaSceneTransport(hass)

    try:
        # 1. Mid-fade reports buffered during send or fade are discarded when the guard expires.
        with transport.guard_transition([lamp(1)], transition=0.4):
            level.update_attribute(0x0000, 42)
            assert light._brightness == 200
            transport.assume_state(lamp(1), 150, transition=0.4)
        handle = light._transition_listener
        assert handle is not None
        level.update_attribute(0x0000, 110)
        assert light._transition_brightness_buffer == 110
        handle._run()
        assert light._brightness == 150
        assert light._state is True
        assert not light.is_transitioning
        assert handle not in light._tracked_handles

        # 2. A real on_off=False report while guarded (buffered 0) is honoured on expiry.
        light.maybe_emit_state_changed_event.reset_mock()
        transport.assume_state(lamp(1), 150, transition=0.4)
        on_off.update_attribute(0x0000, 0)
        assert light._transition_brightness_buffer == 0
        off_handle = light._transition_listener
        assert off_handle is not None
        off_handle._run()
        assert light._state is False
        light.maybe_emit_state_changed_event.assert_called()

        # 3. Long fades (>= 30 s) stay unguarded; errors release without flushing stale buffer.
        with transport.guard_transition([lamp(1)], transition=30.0):
            assert not light.is_transitioning
            transport.assume_state(lamp(1), 180, transition=30.0)
        assert not light.is_transitioning

        def _fail_under_guard() -> None:
            with transport.guard_transition([lamp(1)], transition=0.4):
                level.update_attribute(0x0000, 55)
                raise RuntimeError("boom")

        with pytest.raises(RuntimeError, match="boom"):
            _fail_under_guard()
        assert not light.is_transitioning
        assert light._brightness == 180
    finally:
        light._async_unsub_transition_listener()


async def test_settle_transition_replaces_zha_timer_and_discards_mid_fade(
    hass: HomeAssistant, endpoint: MagicMock
) -> None:
    light, _, level = _zha_light_with_clusters(hass, endpoint)
    transport = ZhaSceneTransport(hass)

    try:
        light._brightness = 158
        zha_timer = MagicMock()
        light._transitioning_individual = True
        light._transition_listener = zha_timer
        light._transition_brightness_buffer = 90
        light._tracked_handles = [zha_timer]

        transport.settle_transition(lamp(1), transition=0.4)
        zha_timer.cancel.assert_called_once()
        assert zha_timer not in light._tracked_handles
        assert light._transition_brightness_buffer is None
        handle = light._transition_listener
        assert handle is not None
        level.update_attribute(0x0000, 107)
        handle._run()
        assert light._brightness == 158
        assert not light.is_transitioning

        # Inactive lights or long fades are left alone.
        transport.settle_transition(lamp(1), transition=0.4)
        assert not light.is_transitioning
        light._transitioning_individual = True
        transport.settle_transition(lamp(1), transition=30.0)
        assert light._transition_listener is None
    finally:
        light._async_unsub_transition_listener()


async def test_assume_state_updates_light_color_cache(
    hass: HomeAssistant, endpoint: MagicMock
) -> None:
    on_off, level = MagicMock(), MagicMock()
    endpoint.in_clusters = {CLUSTER_ON_OFF: on_off, CLUSTER_LEVEL: level}
    light = Light.__new__(Light)
    light.__dict__.update(
        _state=True,
        _brightness=200,
        _off_with_transition=False,
        _off_brightness=None,
        _transitioning_individual=False,
        _transitioning_group=False,
        _transition_listener=None,
        _transition_brightness_buffer=0,
        _tracked_handles=[],
        _supported_color_modes={ColorMode.XY, ColorMode.COLOR_TEMP},
        _color_mode=ColorMode.XY,
        _xy_color=(0.2694, 0.1039),
        _color_temp=None,
        _min_mireds=153,
        _max_mireds=500,
        debug=MagicMock(),
        maybe_emit_state_changed_event=MagicMock(),
    )
    proxy = zigbee.get_zha_gateway_proxy(hass)
    proxy.get_entity_reference.return_value.entity_data.entity = light
    transport = ZhaSceneTransport(hass)

    try:
        # 1. Switching to colour temperature clears stale xy and clamps to bulb range.
        transport.assume_state(lamp(1), 200, mireds=700)
        assert light._color_mode == ColorMode.COLOR_TEMP
        assert light._color_temp == 500
        assert light._xy_color is None
        light.maybe_emit_state_changed_event.assert_called_once()

        # 2. Switching to xy updates xy_color and clears color_temp.
        light.maybe_emit_state_changed_event.reset_mock()
        transport.assume_state(lamp(1), 200, xy=(0.561, 0.4042))
        assert light._color_mode == ColorMode.XY
        assert light._xy_color == (0.561, 0.4042)
        assert light._color_temp is None
        light.maybe_emit_state_changed_event.assert_called_once()

        # 3. Unsupported colour mode or turning off does not mutate colour or emit extra events.
        light.maybe_emit_state_changed_event.reset_mock()
        light._supported_color_modes = {ColorMode.COLOR_TEMP}
        transport.assume_state(lamp(1), 200, xy=(0.15, 0.05))
        assert light._xy_color == (0.561, 0.4042)
        light.maybe_emit_state_changed_event.assert_not_called()

        transport.assume_state(lamp(1), None, mireds=350)
        light.maybe_emit_state_changed_event.assert_not_called()

        # Inverted mired bounds never clamp out-of-band.
        light._min_mireds = 500
        light._max_mireds = 153
        transport.assume_state(lamp(1), 150, mireds=350)
        assert light._color_temp == 350
    finally:
        light._async_unsub_transition_listener()


@pytest.mark.parametrize("missing", ["device", "endpoint", "group", "cluster"])
async def test_missing_zha_object_raises_transport_error(hass: HomeAssistant, missing: str) -> None:
    ep = MagicMock(in_clusters={} if missing == "cluster" else {CLUSTER_HUE_EFFECTS: MagicMock()})
    device = MagicMock()
    device.device.endpoints = {} if missing == "endpoint" else {lamp(1).endpoint_id: ep}
    proxy = MagicMock()
    proxy.gateway.devices = {} if missing == "device" else {EUI64.convert(lamp(1).ieee): device}
    proxy.gateway.groups = {} if missing == "group" else {GROUP: MagicMock()}
    proxy.get_entity_reference.return_value = None
    transport = ZhaSceneTransport(hass)
    actions = {
        "device": lambda: transport.async_scene_request(lamp(1), CMD_ADD_HUE_SCENE, b"\x01"),
        "endpoint": lambda: transport.async_command(
            lamp(1), CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, b"\xc8"
        ),
        "group": lambda: transport.async_group_command(
            GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, b"\x92\xdd\x0a"
        ),
        "cluster": lambda: transport.async_read_features(lamp(1)),
    }
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        with pytest.raises(TransportError):
            await actions[missing]()
        if missing != "group":
            transport.assume_state(lamp(1), 120)


@pytest.fixture
def light_proxy() -> Generator[MagicMock]:
    """
    Return a ZHA gateway proxy with Hue lamp 1 as light.lamp_01 and a group holding it.

    The group's light is light.zone_group.
    """
    zigpy_endpoint = MagicMock(
        profile_id=zha_profile.PROFILE_ID, in_clusters={CLUSTER_HUE_EFFECTS: MagicMock()}
    )
    device = _dev(lamp(1).ieee, available=True, manufacturer="Signify Netherlands B.V.", model=None)
    device.device.endpoints = {11: zigpy_endpoint}
    light = MagicMock(
        spec=Light,
        device=device,
        supported_color_modes={ColorMode.XY, ColorMode.COLOR_TEMP},
        max_mireds=500,
        min_mireds=153,
    )
    light.endpoint.id = 11
    light_ref = _fake_zha_light(device, "light.lamp_01", light)
    group_ref = MagicMock(ha_entity_id="light.zone_group")
    group_ref.entity_data.entity = MagicMock(spec=LightGroup)
    member = MagicMock(device=device, endpoint_id=11, associated_entities=[light])

    proxy = MagicMock()
    proxy.ha_entity_refs = {device.ieee: [light_ref], f"group_0x{GROUP:04x}": [group_ref]}
    proxy.get_entity_reference = {"light.lamp_01": light_ref}.get
    proxy.gateway.groups = {GROUP: MagicMock(members=[member])}
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        yield proxy


@pytest.fixture
def light_zone(entity_registry: er.EntityRegistry) -> ZoneConfig:
    """Return a zone of light.lamp_01 alone, as the options flow stores it."""
    entry = entity_registry.async_get_or_create(
        "light", "zha", f"{lamp(1).ieee}-11", suggested_object_id="lamp_01"
    )
    return ZoneConfig(group_id=None, entity_id=entry.id, ieee=lamp(1).ieee)


@pytest.mark.parametrize(
    ("manufacturer", "model", "profile_id", "modes", "has_effects", "expected", "ct_map"),
    [
        pytest.param(
            "Signify Netherlands B.V.",
            None,
            zha_profile.PROFILE_ID,
            {ColorMode.XY, ColorMode.COLOR_TEMP},
            True,
            lamp(1),
            {"light.lamp_01": lamp(1)},
            id="signify_dynamic",
        ),
        pytest.param(
            "Signify Netherlands B.V.",
            "LCT015",
            zll_profile.PROFILE_ID,
            {ColorMode.XY, ColorMode.COLOR_TEMP},
            True,
            lamp(1, zll=True, wide_gamut=True),
            {"light.lamp_01": lamp(1, zll=True, wide_gamut=True)},
            id="zll_wide_gamut",
        ),
        pytest.param(
            "Signify Netherlands B.V.",
            "LCA008",
            zha_profile.PROFILE_ID,
            {ColorMode.XY, ColorMode.COLOR_TEMP},
            True,
            lamp(1, wide_gamut=True),
            {"light.lamp_01": lamp(1, wide_gamut=True)},
            id="zb3_wide_gamut",
        ),
        pytest.param(
            "Signify Netherlands B.V.",
            "lct003_rev2",
            zha_profile.PROFILE_ID,
            {ColorMode.XY, ColorMode.COLOR_TEMP},
            True,
            lamp(1, wide_gamut=False),
            {"light.lamp_01": lamp(1, wide_gamut=False)},
            id="signify_legacy_gamut",
        ),
        pytest.param(
            "Signify Netherlands B.V.",
            "LTW010",
            zha_profile.PROFILE_ID,
            {ColorMode.COLOR_TEMP},
            True,
            lamp(1, LampKind.COLOR_TEMP),
            {"light.lamp_01": lamp(1, LampKind.COLOR_TEMP)},
            id="signify_ct",
        ),
        pytest.param(
            "Signify Netherlands B.V.",
            None,
            zha_profile.PROFILE_ID,
            {ColorMode.XY, ColorMode.COLOR_TEMP},
            False,
            lamp(1, LampKind.COLOR, hue_effects=False),
            {"light.lamp_01": lamp(1, LampKind.COLOR, hue_effects=False)},
            id="signify_no_effects",
        ),
        pytest.param(
            "IKEA of Sweden",
            "TRADFRI bulb",
            zha_profile.PROFILE_ID,
            {ColorMode.XY, ColorMode.COLOR_TEMP},
            False,
            lamp(1, LampKind.COLOR, signify=False, hue_effects=False, wide_gamut=False),
            {
                "light.lamp_01": lamp(
                    1, LampKind.COLOR, signify=False, hue_effects=False, wide_gamut=False
                )
            },
            id="ikea_narrow_gamut",
        ),
        pytest.param(
            "GLEDOPTO",
            "GL-C-008",
            zha_profile.PROFILE_ID,
            {ColorMode.BRIGHTNESS},
            True,
            lamp(1, LampKind.PLAIN, signify=False, max_mireds=None),
            {},
            id="other_plain",
        ),
        pytest.param(
            "SONOFF",
            None,
            zha_profile.PROFILE_ID,
            {ColorMode.ONOFF},
            True,
            lamp(1, LampKind.ON_OFF, signify=False, max_mireds=None),
            {},
            id="other_on_off",
        ),
    ],
)
async def test_lamp_classification(
    hass: HomeAssistant,
    light_proxy: MagicMock,
    light_zone: ZoneConfig,
    manufacturer: str,
    model: str | None,
    profile_id: int,
    modes: set[ColorMode],
    has_effects: bool,
    expected: Lamp,
    ct_map: dict[str, Lamp],
) -> None:
    light = light_proxy.get_entity_reference("light.lamp_01").entity_data.entity
    light.device.manufacturer = manufacturer
    light.device.model = model
    light.supported_color_modes = modes
    ep = light.device.device.endpoints[11]
    ep.profile_id = profile_id
    ep.in_clusters = {CLUSTER_HUE_EFFECTS: MagicMock()} if has_effects else {}
    group_zone = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    assert async_device_lights(hass) == {"light.lamp_01": lamp(1).ieee}
    assert async_color_temperature_lights(hass) == ct_map
    assert async_zone_lamps(hass, group_zone) == [expected]
    assert async_zone_lamps(hass, light_zone) == [expected]


async def test_unavailable_lamps_on_request(
    hass: HomeAssistant, light_proxy: MagicMock, light_zone: ZoneConfig
) -> None:
    light_proxy.get_entity_reference("light.lamp_01").entity_data.entity.device.available = False
    group_zone = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    assert async_zone_lamps(hass, group_zone) == []
    assert async_zone_lamps(hass, light_zone) == []
    # a lamp whose wall switch is off still belongs to the zone
    assert async_zone_lamps(hass, group_zone, include_unavailable=True) == [lamp(1)]
    assert async_zone_lamps(hass, light_zone, include_unavailable=True) == [lamp(1)]


@pytest.mark.usefixtures("light_proxy")
async def test_unknown_single_light(hass: HomeAssistant) -> None:
    zone = ZoneConfig(group_id=None, entity_id="light.gone", ieee=lamp(2).ieee)
    with pytest.raises(HomeAssistantError) as err:
        async_zone_lamps(hass, zone)
    assert err.value.translation_key == "light_not_found"


class _FakeZdo(ListenableMixin):
    """Minimal zigpy ListenableMixin matching ZDO listener registration and removal."""

    def __init__(self) -> None:
        self._listeners: dict[int, tuple[object, bool]] = {}


@pytest.mark.parametrize("ready", [True, False], ids=["ready", "not_ready"])
async def test_listen_device_announces(hass: HomeAssistant, ready: bool) -> None:
    announced: list[str] = []
    if not ready:
        with patch(
            f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", side_effect=ValueError("not ready")
        ):
            unsub = async_listen_device_announces(hass, [lamp(1).ieee], announced.append)
        unsub()
        unsub()
        assert announced == []
        return

    zdo_1 = _FakeZdo()
    zdo_2 = _FakeZdo()
    dev_1 = MagicMock()
    dev_1.device.ieee = EUI64.convert(lamp(1).ieee)
    dev_1.device.zdo = zdo_1
    dev_2 = MagicMock()
    dev_2.device.ieee = EUI64.convert(lamp(2).ieee)
    dev_2.device.zdo = zdo_2
    proxy = MagicMock()
    proxy.gateway.devices = {
        EUI64.convert(lamp(1).ieee): dev_1,
        EUI64.convert(lamp(2).ieee): dev_2,
    }

    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        # duplicate and unknown IEEEs are handled cleanly
        unsub = async_listen_device_announces(
            hass,
            [lamp(1).ieee, lamp(1).ieee, lamp(2).ieee, lamp(9).ieee],
            announced.append,
        )

    assert len(zdo_1._listeners) == 1
    assert len(zdo_2._listeners) == 1

    zdo_1.listener_event("device_announce", dev_1.device)
    zdo_2.listener_event("device_announce", dev_2.device)
    assert announced == [lamp(1).ieee, lamp(2).ieee]

    # unsubscribe removes the exact listener object and is idempotent
    unsub()
    unsub()
    assert zdo_1._listeners == {}
    assert zdo_2._listeners == {}

    zdo_1.listener_event("device_announce", dev_1.device)
    assert announced == [lamp(1).ieee, lamp(2).ieee]


async def test_transport_translates_zha_not_ready_to_transport_error(hass: HomeAssistant) -> None:
    transport = ZhaSceneTransport(hass)
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", side_effect=ValueError("not ready")):
        with pytest.raises(TransportError):
            await transport.async_read_features(lamp(1))
        with pytest.raises(TransportError):
            await transport.async_start_dynamic(GROUP, b"\x00")


async def test_find_rooms(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    # lamps 1 to 4 are A to D; the plug is a member of Living without a light
    devices = {EUI64.convert(lamp(n).ieee): _dev(lamp(n).ieee) for n in range(1, 5)}
    lights = {n: MagicMock(spec=Light) for n in range(1, 5)}
    for n, device in enumerate(devices.values(), 1):
        device.platform_entities = {n: lights[n]}

    def members(*ns: int) -> list[MagicMock]:
        return [
            MagicMock(device=devices[EUI64.convert(lamp(n).ieee)], associated_entities=[lights[n]])
            for n in ns
        ]

    plug = MagicMock(device=_dev(lamp(9).ieee), associated_entities=[MagicMock()])
    groups: dict[int, MagicMock] = {}
    proxy, group_entity = _make_rooms_proxy(
        devices, lights, groups, {GROUP: "living", GROUP_TWO: "house"}
    )
    groups[GROUP] = MagicMock(members=[*members(1, 2), plug], group_entities={"x": group_entity})
    groups[GROUP_TWO] = MagicMock(members=members(1, 2, 3), group_entities={"y": group_entity})
    entries = {
        name: entity_registry.async_get_or_create("light", "zha", name, suggested_object_id=name)
        for name in ("living", "house", "lamp_03", "lamp_04")
    }

    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        found, known = async_find_rooms(hass)
        assert found == {
            str(GROUP): ZoneConfig(group_id=GROUP, entity_id=entries["living"].id),
            str(GROUP_TWO): ZoneConfig(group_id=GROUP_TWO, entity_id=entries["house"].id),
            lamp(3).ieee: ZoneConfig(
                group_id=None, entity_id=entries["lamp_03"].id, ieee=lamp(3).ieee
            ),
            lamp(4).ieee: ZoneConfig(
                group_id=None, entity_id=entries["lamp_04"].id, ieee=lamp(4).ieee
            ),
        }
        assert known == set(found)

        # a room without its entity yet is still known
        entity_registry.async_remove(entries["lamp_04"].entity_id)
        found, known = async_find_rooms(hass)
        assert lamp(4).ieee not in found
        assert lamp(4).ieee in known

        # a stray one-lamp group does not make a room a Whole House group, unless it is a room
        groups[7] = MagicMock(members=members(1), group_entities={})
        assert lamp(1).ieee not in async_find_rooms(hass)[1]
        assert lamp(1).ieee in async_find_rooms(hass, {"7"})[1]

        # with no room groups, a group holding every light is a Whole House group
        del groups[7], groups[GROUP]
        assert lamp(1).ieee not in async_find_rooms(hass)[1]
        groups[GROUP_TWO].members = members(1, 2, 3, 4)
        found, known = async_find_rooms(hass)
        assert str(GROUP_TWO) in found
        assert {lamp(n).ieee for n in range(1, 5)} <= known


async def test_find_rooms_keeps_multi_area_whole_house_and_single_lights(
    hass: HomeAssistant,
    area_registry: ar.AreaRegistry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    area_ids = {
        name: area_registry.async_create(name).id
        for name in ("bedroom", "office", "upstairs", "living_room")
    }
    # 1=bedroom, 2=office, 3=upstairs, 4=living_room_light, 5=lta015 (living_room)
    lamp_list = [lamp(n) for n in range(1, 6)]
    lamp_areas = {
        lamp(1).ieee: "bedroom",
        lamp(2).ieee: "office",
        lamp(3).ieee: "upstairs",
        lamp(4).ieee: "living_room",
        lamp(5).ieee: "living_room",
    }
    area_map = {ieee: area_ids[name] for ieee, name in lamp_areas.items()}
    register_zha_lamps(hass, device_registry, entity_registry, lamp_list, areas=area_map)
    devices = {EUI64.convert(item.ieee): _dev(item.ieee) for item in lamp_list}
    lights = {n: MagicMock(spec=Light) for n in range(1, 6)}
    for n, device in enumerate(devices.values(), 1):
        device.platform_entities = {n: lights[n]}

    def members(*ns: int) -> list[MagicMock]:
        return [
            MagicMock(device=devices[EUI64.convert(lamp(n).ieee)], associated_entities=[lights[n]])
            for n in ns
        ]

    groups: dict[int, MagicMock] = {}
    proxy, group_entity = _make_rooms_proxy(devices, lights, groups, {GROUP_TWO: "house"})
    groups[GROUP_TWO] = MagicMock(members=members(1, 2, 3, 4), group_entities={"y": group_entity})
    entity_registry.async_get_or_create("light", "zha", "house", suggested_object_id="house")

    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        # Before Living Room group exists, Whole House misses lamp 5 (LTA015) yet keeps 1..5 single
        found, known = async_find_rooms(hass)
        assert {lamp(n).ieee for n in (1, 2, 3, 4, 5)} <= set(found)
        assert {lamp(n).ieee for n in (1, 2, 3, 4, 5)} <= known

        # After creating Living Room group {4, 5}, lamps 1, 2, 3 stay visible as single rooms
        groups[GROUP] = MagicMock(members=members(4, 5), group_entities={"x": group_entity})
        living_ref = MagicMock(
            ha_entity_id="light.living", entity_data=MagicMock(is_group_entity=True)
        )
        living_ref.entity_data.entity = group_entity
        living_ref.entity_data.group_proxy.group.group_id = GROUP
        proxy.ha_entity_refs[f"group_{GROUP}"] = [living_ref]
        entity_registry.async_get_or_create("light", "zha", "living", suggested_object_id="living")
        found, _ = async_find_rooms(hass)
        assert str(GROUP_TWO) in found
        assert str(GROUP) in found
        assert {lamp(n).ieee for n in (1, 2, 3)} <= set(found)
        assert lamp(4).ieee not in found
        assert lamp(5).ieee not in found


async def test_read_level(hass: HomeAssistant, endpoint: MagicMock) -> None:
    attr_id = LevelControl.AttributeDefs.current_level.id
    cluster = endpoint.in_clusters[CLUSTER_LEVEL]
    cluster.read_attributes = AsyncMock(return_value=({attr_id: 142}, {}))

    assert await ZhaSceneTransport(hass).async_read_level(lamp(1)) == 142
    cluster.read_attributes.assert_awaited_once_with([attr_id], allow_cache=False, retries=0)

    # Clamps out-of-range ints and returns None for missing, bool, or non-int values
    for returned, expected in (
        ({attr_id: 255}, 254),
        ({attr_id: -3}, 0),
        ({}, None),
        ({attr_id: True}, None),
        ({attr_id: "50"}, None),
    ):
        cluster.read_attributes = AsyncMock(return_value=(returned, {}))
        assert await ZhaSceneTransport(hass).async_read_level(lamp(1)) == expected

    cluster.read_attributes = AsyncMock(side_effect=ZigbeeException("timeout"))
    with pytest.raises(TransportError):
        await ZhaSceneTransport(hass).async_read_level(lamp(1))

    del endpoint.in_clusters[CLUSTER_LEVEL]
    with pytest.raises(TransportError):
        await ZhaSceneTransport(hass).async_read_level(lamp(1))


async def test_async_zone_plugs(hass: HomeAssistant) -> None:
    """async_zone_plugs returns Switch plugs for groups and 1-light groups, never umbrellas."""
    plug_dev, plug_switch, config_switch = _dev(lamp(2).ieee), MagicMock(spec=Switch), MagicMock()
    umbrella_dev, umbrella_switch = _dev(lamp(6).ieee), MagicMock(spec=Switch)
    cfg_dev, cfg_ent = _dev(lamp(3).ieee), MagicMock()
    lamp_dev, lamp_ent = _dev(lamp(1).ieee), MagicMock(spec=Light)
    lamp_dev_2, lamp_ent_2 = _dev(lamp(5).ieee), MagicMock(spec=Light)
    unmapped_dev = _dev(lamp(4).ieee)

    proxy = MagicMock()
    proxy.ha_entity_refs = {
        lamp_dev.ieee: [_fake_zha_light(lamp_dev, "light.lamp_01", lamp_ent)],
        lamp_dev_2.ieee: [_fake_zha_light(lamp_dev_2, "light.lamp_05", lamp_ent_2)],
        plug_dev.ieee: [
            _fake_zha_light(plug_dev, "switch.desk_plug_child_lock", config_switch),
            _fake_zha_light(plug_dev, "switch.desk_plug", plug_switch),
        ],
        umbrella_dev.ieee: [_fake_zha_light(umbrella_dev, "switch.umbrella_plug", umbrella_switch)],
        cfg_dev.ieee: [_fake_zha_light(cfg_dev, "switch.lamp_03_power_on_behavior", cfg_ent)],
        unmapped_dev.ieee: [],
    }
    proxy.gateway.groups = {
        GROUP: MagicMock(
            members=[
                MagicMock(device=lamp_dev, associated_entities=[lamp_ent]),
                MagicMock(device=plug_dev, associated_entities=[config_switch, plug_switch]),
                MagicMock(device=cfg_dev, associated_entities=[cfg_ent]),
                MagicMock(device=unmapped_dev, associated_entities=[MagicMock(spec=Switch)]),
            ]
        ),
        GROUP + 2: MagicMock(
            members=[
                MagicMock(device=lamp_dev, associated_entities=[lamp_ent]),
                MagicMock(device=plug_dev, associated_entities=[plug_switch]),
            ]
        ),
        GROUP + 3: MagicMock(
            members=[
                MagicMock(device=lamp_dev, associated_entities=[lamp_ent]),
                MagicMock(device=lamp_dev_2, associated_entities=[lamp_ent_2]),
                MagicMock(device=umbrella_dev, associated_entities=[umbrella_switch]),
            ]
        ),
    }

    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", return_value=proxy):
        assert async_zone_plugs(
            hass, ZoneConfig(group_id=None, entity_id="light.lamp_01", ieee=lamp(1).ieee)
        ) == ["switch.desk_plug"]
        assert (
            async_zone_plugs(
                hass, ZoneConfig(group_id=None, entity_id="light.lamp_05", ieee=lamp(5).ieee)
            )
            == []
        )
        assert (
            async_zone_plugs(hass, ZoneConfig(group_id=None, entity_id="light.lamp_01", ieee=None))
            == []
        )
        assert async_zone_plugs(hass, ZoneConfig(group_id=GROUP, entity_id="light.zone_group")) == [
            "switch.desk_plug"
        ]
        with pytest.raises(HomeAssistantError) as err:
            async_zone_plugs(hass, ZoneConfig(group_id=GROUP_TWO, entity_id="light.missing"))
        assert err.value.translation_key == "group_not_found"


async def test_async_listen_room_changes_debounces(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """async_listen_room_changes filters relevant events and debounces bursts by 5 s."""
    calls: list[None] = []
    unsub = async_listen_room_changes(hass, lambda: calls.append(None))

    async def _advance(seconds: float) -> None:
        freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    async def _check_steps(steps: list[tuple[Any, int]]) -> None:
        expected = len(calls)
        for trigger, delta in steps:
            trigger()
            await _advance(5)
            expected += delta
            assert len(calls) == expected

    try:
        async_dispatcher_send(hass, ZHA_GW_MSG, {ATTR_TYPE: ZHA_GW_MSG_DEVICE_JOINED})
        sensor = entity_registry.async_get_or_create("sensor", "test", "temp")
        entity_registry.async_update_entity(sensor.entity_id, area_id="kitchen")
        light_ent = entity_registry.async_get_or_create("light", "zha", "l1")
        await hass.async_block_till_done()
        assert calls == []
        await _advance(4)
        assert calls == []
        await _advance(1)
        assert len(calls) == 1

        entity_registry.async_update_entity(light_ent.entity_id, name="Renamed")
        zha_entry = MockConfigEntry(domain="zha")
        zha_entry.add_to_hass(hass)
        dev = device_registry.async_get_or_create(
            config_entry_id=zha_entry.entry_id, identifiers={("zha", "plug-1")}
        )
        device_registry.async_update_device(dev.id, name_by_user="Desk")
        await _advance(6)
        assert len(calls) == 1

        async_dispatcher_send(hass, ZHA_GW_MSG, {ATTR_TYPE: ZHA_GW_MSG_GROUP_MEMBER_ADDED})
        await _advance(3)
        assert len(calls) == 1
        async_dispatcher_send(hass, ZHA_GW_MSG, {ATTR_TYPE: ZHA_GW_MSG_DEVICE_REMOVED})
        await _advance(2)
        assert len(calls) == 2

        light_id, update_ent = light_ent.entity_id, entity_registry.async_update_entity
        await _check_steps(
            [
                *(
                    (partial(async_dispatcher_send, hass, ZHA_GW_MSG, {ATTR_TYPE: msg_type}), 1)
                    for msg_type in (
                        ZHA_GW_MSG_GROUP_MEMBER_ADDED,
                        ZHA_GW_MSG_GROUP_MEMBER_REMOVED,
                        ZHA_GW_MSG_GROUP_REMOVED,
                        ZHA_GW_MSG_DEVICE_REMOVED,
                    )
                ),
                (partial(update_ent, light_id, area_id="living"), 1),
                (partial(update_ent, light_id, new_entity_id="light.l1_renamed"), 1),
                (
                    partial(
                        update_ent, "light.l1_renamed", disabled_by=er.RegistryEntryDisabler.USER
                    ),
                    1,
                ),
                (partial(device_registry.async_update_device, dev.id, area_id="office"), 1),
                (partial(entity_registry.async_remove, "light.l1_renamed"), 1),
            ]
        )
        switch_id = entity_registry.async_get_or_create("switch", "zha", "p1").entity_id
        await _advance(5)
        await _check_steps(
            [
                (partial(update_ent, switch_id, name="Desk plug"), 0),
                (partial(update_ent, switch_id, area_id="office"), 1),
                (partial(update_ent, switch_id, new_entity_id="switch.p1_renamed"), 1),
                (
                    partial(
                        update_ent, "switch.p1_renamed", disabled_by=er.RegistryEntryDisabler.USER
                    ),
                    1,
                ),
                (partial(entity_registry.async_remove, "switch.p1_renamed"), 1),
            ]
        )
        expected = len(calls)
        async_dispatcher_send(hass, ZHA_GW_MSG, {ATTR_TYPE: ZHA_GW_MSG_GROUP_MEMBER_ADDED})
        unsub()
        await _advance(10)
        assert len(calls) == expected
    finally:
        unsub()
