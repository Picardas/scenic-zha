"""Frames and reads through ZHA's zigpy application, with zigpy's own response parsing."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, call, patch

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant.common import MockConfigEntry
from zha.application.platforms.light import Light, LightGroup
from zha.application.platforms.light.const import ColorMode
from zigpy.exceptions import DeliveryError, ZigbeeException
from zigpy.types import EUI64
from zigpy.util import ListenableMixin
from zigpy.zcl import AttributeUpdatedEvent, foundation
from zigpy.zcl.clusters.general import LevelControl, OnOff, Scenes

from custom_components.scenic_zha import zigbee
from custom_components.scenic_zha.engine import TransportError
from custom_components.scenic_zha.models import LampKind, ZoneConfig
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
    async_zone_lamps,
)

from .common import GROUP_TWO, lamp
from .conftest import GROUP, INTEGRATION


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


async def test_start_dynamic_lamp(hass: HomeAssistant, endpoint: MagicMock) -> None:
    endpoint.request = AsyncMock(return_value=None)

    await ZhaSceneTransport(hass).async_start_dynamic_lamp(lamp(1), b"\x01\x02")

    # cluster and manufacturer specific without default response, Signify, tsn, command 0x00
    endpoint.request.assert_awaited_once_with(
        CLUSTER_SCENES,
        0x2A,
        bytes.fromhex("150b102a000102"),
        command_id=CMD_DYNAMIC_PALETTE,
        expect_reply=False,
        retries=SEND_RETRIES,
        retry_delay=SEND_RETRY_DELAY,
    )


async def test_command(hass: HomeAssistant, endpoint: MagicMock) -> None:
    endpoint.request = AsyncMock(return_value=None)

    await ZhaSceneTransport(hass).async_command(lamp(1), CLUSTER_LEVEL, CMD_MOVE_TO_LEVEL, b"\xc8")

    # cluster specific without default response, tsn, command 0x00
    endpoint.request.assert_awaited_once_with(
        CLUSTER_LEVEL,
        0x2A,
        bytes.fromhex("112a00c8"),
        command_id=CMD_MOVE_TO_LEVEL,
        expect_reply=False,
        retries=SEND_RETRIES,
        retry_delay=SEND_RETRY_DELAY,
    )


async def test_group_command(hass: HomeAssistant, group: MagicMock) -> None:
    await ZhaSceneTransport(hass).async_group_command(
        GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, b"\x92\xdd\x0a"
    )

    # the Home Automation profile, cluster specific without default response, command 0x05
    group.request.assert_awaited_once_with(
        0x0104, CLUSTER_SCENES, 0x2A, bytes.fromhex("112a0592dd0a")
    )


async def test_group_command_sent_again(hass: HomeAssistant, group: MagicMock) -> None:
    # the radio found no clear channel the first time
    group.request.side_effect = [DeliveryError("Send failed: CCA_FAILURE"), None]

    await ZhaSceneTransport(hass).async_group_command(
        GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, b"\x92\xdd\x0a"
    )

    frame = call(0x0104, CLUSTER_SCENES, 0x2A, bytes.fromhex("112a0592dd0a"))
    assert group.request.await_args_list == [frame, frame]


async def test_group_command_not_sent(hass: HomeAssistant, group: MagicMock) -> None:
    group.request.side_effect = DeliveryError("Send failed: CCA_FAILURE")
    with pytest.raises(TransportError, match="CCA_FAILURE"):
        await ZhaSceneTransport(hass).async_group_command(
            GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, b"\x92\xdd\x0a"
        )
    assert group.request.await_count == SEND_RETRIES + 1


async def test_group_command_timeout(hass: HomeAssistant, group: MagicMock) -> None:
    group.request.side_effect = TimeoutError
    with pytest.raises(TransportError, match="TimeoutError"):
        await ZhaSceneTransport(hass).async_group_command(
            GROUP, CLUSTER_SCENES, CMD_RECALL_SCENE, b"\x92\xdd\x0a"
        )
    # only a frame that was not sent is sent again
    group.request.assert_awaited_once()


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


@pytest.mark.parametrize("group_fade", [False, True])
async def test_assume_state_ends_a_running_fade(
    hass: HomeAssistant, endpoint: MagicMock, group_fade: bool
) -> None:
    zigpy_endpoint = MagicMock(endpoint_id=lamp(1).endpoint_id)
    on_off = OnOff(zigpy_endpoint, is_server=True)
    level = LevelControl(zigpy_endpoint, is_server=True)
    endpoint.in_clusters = {CLUSTER_ON_OFF: on_off, CLUSTER_LEVEL: level}
    # a light of ZHA itself, fading out
    light = Light.__new__(Light)
    light.__dict__.update(
        _state=False,
        _brightness=1,
        _off_with_transition=True,
        _off_brightness=200,
        _transitioning_individual=not group_fade,
        _transitioning_group=group_fade,
        _transition_listener=None,
        _transition_brightness_buffer=0,
        debug=MagicMock(),
        maybe_emit_state_changed_event=MagicMock(),
    )
    on_off.on_event(AttributeUpdatedEvent.event_type, light.handle_attribute_updated)
    level.on_event(AttributeUpdatedEvent.event_type, light.handle_level_attribute_updated)
    proxy = zigbee.get_zha_gateway_proxy(hass)
    proxy.get_entity_reference.return_value.entity_data.entity = light

    ZhaSceneTransport(hass).assume_state(lamp(1), 120)

    assert light._state is True
    assert light._brightness == 120
    assert not light.is_transitioning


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
        _supported_color_modes={ColorMode.XY, ColorMode.COLOR_TEMP},
        _color_mode=ColorMode.XY,
        _xy_color=(0.2694, 0.1039),
        _color_temp=None,
        _min_mireds=153,
        _max_mireds=500,
        maybe_emit_state_changed_event=MagicMock(),
    )
    proxy = zigbee.get_zha_gateway_proxy(hass)
    proxy.get_entity_reference.return_value.entity_data.entity = light
    transport = ZhaSceneTransport(hass)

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


async def test_start_dynamic_lamp_not_delivered(hass: HomeAssistant, endpoint: MagicMock) -> None:
    endpoint.request = AsyncMock(side_effect=DeliveryError("no route"))
    with pytest.raises(TransportError, match="no route"):
        await ZhaSceneTransport(hass).async_start_dynamic_lamp(lamp(1), b"\x01")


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
    zigpy_endpoint = MagicMock(in_clusters={CLUSTER_HUE_EFFECTS: MagicMock()})
    device = MagicMock(
        ieee=EUI64.convert(lamp(1).ieee),
        available=True,
        manufacturer="Signify Netherlands B.V.",
    )
    device.device.endpoints = {11: zigpy_endpoint}
    light = MagicMock(
        spec=Light,
        device=device,
        supported_color_modes={ColorMode.XY, ColorMode.COLOR_TEMP},
        max_mireds=500,
        min_mireds=153,
    )
    light.endpoint.id = 11
    light_ref = MagicMock(ha_entity_id="light.lamp_01")
    light_ref.entity_data.entity = light
    light_ref.entity_data.device_proxy.device = device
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


@pytest.mark.usefixtures("light_proxy")
async def test_device_lights(hass: HomeAssistant) -> None:
    assert async_device_lights(hass) == {"light.lamp_01": lamp(1).ieee}
    assert async_color_temperature_lights(hass) == {"light.lamp_01": lamp(1)}


async def test_lamp_of_another_brand_without_colour_temperature(
    hass: HomeAssistant, light_proxy: MagicMock, light_zone: ZoneConfig
) -> None:
    light = light_proxy.get_entity_reference("light.lamp_01").entity_data.entity
    light.device.manufacturer = "GLEDOPTO"
    light.supported_color_modes = {ColorMode.BRIGHTNESS}

    assert async_zone_lamps(hass, light_zone) == [
        lamp(1, LampKind.PLAIN, signify=False, max_mireds=None)
    ]
    assert async_color_temperature_lights(hass) == {}


async def test_on_off_light(
    hass: HomeAssistant, light_proxy: MagicMock, light_zone: ZoneConfig
) -> None:
    light = light_proxy.get_entity_reference("light.lamp_01").entity_data.entity
    light.device.manufacturer = "SONOFF"
    light.supported_color_modes = {ColorMode.ONOFF}

    assert async_zone_lamps(hass, light_zone) == [
        lamp(1, LampKind.ON_OFF, signify=False, max_mireds=None)
    ]


@pytest.mark.usefixtures("light_proxy")
async def test_zone_lamps(hass: HomeAssistant, light_zone: ZoneConfig) -> None:
    group_zone = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    # a dynamic lamp: a Signify colour lamp with the Hue effects cluster
    assert async_zone_lamps(hass, group_zone) == [lamp(1)]
    assert async_zone_lamps(hass, light_zone) == [lamp(1)]


async def test_hue_effects_cluster_of_signify_lamps(
    hass: HomeAssistant, light_proxy: MagicMock, light_zone: ZoneConfig
) -> None:
    light = light_proxy.get_entity_reference("light.lamp_01").entity_data.entity
    # a white ambiance lamp has it too
    light.supported_color_modes = {ColorMode.COLOR_TEMP}
    assert async_zone_lamps(hass, light_zone) == [lamp(1, LampKind.COLOR_TEMP)]

    # a colour lamp without it does not animate palettes
    light.device.device.endpoints[11].in_clusters = {}
    light.supported_color_modes = {ColorMode.XY, ColorMode.COLOR_TEMP}
    assert async_zone_lamps(hass, light_zone) == [lamp(1, LampKind.COLOR, hue_effects=False)]


async def test_unavailable_single_light_has_no_lamps(
    hass: HomeAssistant, light_proxy: MagicMock, light_zone: ZoneConfig
) -> None:
    light_proxy.get_entity_reference("light.lamp_01").entity_data.entity.device.available = False
    assert async_zone_lamps(hass, light_zone) == []


async def test_unavailable_lamps_on_request(
    hass: HomeAssistant, light_proxy: MagicMock, light_zone: ZoneConfig
) -> None:
    light_proxy.get_entity_reference("light.lamp_01").entity_data.entity.device.available = False
    group_zone = ZoneConfig(group_id=GROUP, entity_id="light.zone_group")
    assert async_zone_lamps(hass, group_zone) == []
    # a lamp whose wall switch is off still belongs to the zone
    assert async_zone_lamps(hass, group_zone, include_unavailable=True) == [lamp(1)]
    assert async_zone_lamps(hass, light_zone, include_unavailable=True) == [lamp(1)]
    assert lamp(1).min_mireds == 153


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


async def test_listen_device_announces_registers_and_removes_by_identity(
    hass: HomeAssistant,
) -> None:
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

    announced: list[str] = []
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


async def test_listen_device_announces_noop_when_zha_not_ready(hass: HomeAssistant) -> None:
    announced: list[str] = []
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", side_effect=ValueError("not ready")):
        unsub = async_listen_device_announces(hass, [lamp(1).ieee], announced.append)
    unsub()
    unsub()
    assert announced == []


async def test_transport_translates_zha_not_ready_to_transport_error(hass: HomeAssistant) -> None:
    transport = ZhaSceneTransport(hass)
    with patch(f"{INTEGRATION}.zigbee.get_zha_gateway_proxy", side_effect=ValueError("not ready")):
        with pytest.raises(TransportError):
            await transport.async_read_features(lamp(1))
        with pytest.raises(TransportError):
            await transport.async_start_dynamic(GROUP, b"\x00")


async def test_find_rooms(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    # lamps 1 to 4 are A to D; the plug is a member of Living without a light
    devices = {
        EUI64.convert(lamp(n).ieee): MagicMock(ieee=EUI64.convert(lamp(n).ieee))
        for n in range(1, 5)
    }
    lights = {n: MagicMock(spec=Light) for n in range(1, 5)}
    refs = {}
    for n, device in enumerate(devices.values(), 1):
        device.platform_entities = {n: lights[n]}
        refs[device.ieee] = [MagicMock(ha_entity_id=f"light.lamp_0{n}")]
        refs[device.ieee][0].entity_data.entity = lights[n]
        refs[device.ieee][0].entity_data.device_proxy.device = device

    def members(*ns: int) -> list[MagicMock]:
        return [
            MagicMock(device=devices[EUI64.convert(lamp(n).ieee)], associated_entities=[lights[n]])
            for n in ns
        ]

    plug = MagicMock(
        device=MagicMock(ieee=EUI64.convert(lamp(9).ieee)), associated_entities=[MagicMock()]
    )
    group_entity = MagicMock(spec=LightGroup)
    groups = {
        GROUP: MagicMock(members=[*members(1, 2), plug], group_entities={"x": group_entity}),
        GROUP_TWO: MagicMock(members=members(1, 2, 3), group_entities={"y": group_entity}),
    }
    for group_id, name in ((GROUP, "living"), (GROUP_TWO, "house")):
        ref = MagicMock(ha_entity_id=f"light.{name}", entity_data=MagicMock(is_group_entity=True))
        ref.entity_data.entity = group_entity
        ref.entity_data.group_proxy.group.group_id = group_id
        refs[f"group_{group_id}"] = [ref]
    proxy = MagicMock(ha_entity_refs=refs)
    proxy.gateway.groups = groups
    proxy.gateway.devices = devices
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
    lamp_areas = {1: "bedroom", 2: "office", 3: "upstairs", 4: "living_room", 5: "living_room"}
    devices = {
        EUI64.convert(lamp(n).ieee): MagicMock(ieee=EUI64.convert(lamp(n).ieee))
        for n in range(1, 6)
    }
    lights = {n: MagicMock(spec=Light) for n in range(1, 6)}
    refs = {}
    entries = {}
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    for n, device in enumerate(devices.values(), 1):
        device.platform_entities = {n: lights[n]}
        ha_entity_id = f"light.lamp_0{n}"
        dev_entry = device_registry.async_get_or_create(
            config_entry_id=zha_entry.entry_id, identifiers={("zha", lamp(n).ieee)}
        )
        device_registry.async_update_device(dev_entry.id, area_id=area_ids[lamp_areas[n]])
        entries[n] = entity_registry.async_get_or_create(
            "light",
            "zha",
            f"lamp_{n}",
            suggested_object_id=f"lamp_0{n}",
            device_id=dev_entry.id,
        )
        refs[device.ieee] = [MagicMock(ha_entity_id=ha_entity_id)]
        refs[device.ieee][0].entity_data.entity = lights[n]
        refs[device.ieee][0].entity_data.device_proxy.device = device

    def members(*ns: int) -> list[MagicMock]:
        return [
            MagicMock(device=devices[EUI64.convert(lamp(n).ieee)], associated_entities=[lights[n]])
            for n in ns
        ]

    group_entity = MagicMock(spec=LightGroup)
    groups = {GROUP_TWO: MagicMock(members=members(1, 2, 3, 4), group_entities={"y": group_entity})}
    house_ref = MagicMock(ha_entity_id="light.house", entity_data=MagicMock(is_group_entity=True))
    house_ref.entity_data.entity = group_entity
    house_ref.entity_data.group_proxy.group.group_id = GROUP_TWO
    refs[f"group_{GROUP_TWO}"] = [house_ref]
    entries["house"] = entity_registry.async_get_or_create(
        "light", "zha", "house", suggested_object_id="house"
    )
    proxy = MagicMock(ha_entity_refs=refs)
    proxy.gateway.groups = groups
    proxy.gateway.devices = devices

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
        refs[f"group_{GROUP}"] = [living_ref]
        entries["living"] = entity_registry.async_get_or_create(
            "light", "zha", "living", suggested_object_id="living"
        )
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
