"""Helpers shared by the tests."""

import asyncio
from collections.abc import AsyncIterator, Generator, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime
import json
import logging
from pathlib import Path
import shutil
from typing import Any, Literal
from unittest.mock import Mock, patch

from homeassistant.auth.models import Credentials, User
from homeassistant.components import websocket_api
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.light import (
    DOMAIN as LIGHT_DOMAIN,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.components.websocket_api import commands as ws_commands
from homeassistant.components.zha.helpers import get_zha_data
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, MockUser, async_mock_service
from zhaquirks.philips import PhilipsRwlRemoteCluster
from zhaquirks.philips.rdm002 import PhilipsRDM002

from custom_components.scenic_zha import dashboard
from custom_components.scenic_zha.const import CONF_ZONES, DOMAIN, SERVICE_ACTIVATE_SCENE
from custom_components.scenic_zha.engine import SceneCache, SceneEngine, TransportError
from custom_components.scenic_zha.manager import ScenicZhaManager
from custom_components.scenic_zha.models import (
    ColorTemperature,
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSource,
    ZoneConfig,
)
from custom_components.scenic_zha.protocol import (
    MANUFACTURER_SIGNIFY,
    STATUS_SUCCESS,
    StaticSceneContent,
)

AUTO_BP_DIR = Path(__file__).resolve().parents[1] / "blueprints" / "automation" / DOMAIN
SELECT = "select.zone_group_scene"
INTEGRATION = "custom_components.scenic_zha"
GROUP = 0xDD92
ZONE_ID = str(GROUP)
GROUP_TWO = 0xDD93
ZONE_TWO_ID = str(GROUP_TWO)
TAP_DIAL_PATH = f"{DOMAIN}/tap_dial.yaml"
TAP_DIAL_IEEE = "00:17:88:01:0b:00:00:01"
TAP_DIAL_TRIGGERS = PhilipsRDM002.device_automation_triggers
DIMMER_IEEE = "00:17:88:01:00:aa:bb:cc"
DIMMER_SELECT = "select.living_room_light_scene"

BASIC_SLOTS = [
    {"kind": "time", "scene_key": "relax", "hour": 8, "minute": 0},
    {"kind": "time", "scene_key": "nightlight", "hour": 22, "minute": 0},
]

COLORS_TWO = [
    {"rgb": [255, 100, 50], "brightness": 80},
    {"rgb": [50, 100, 255], "brightness": 60},
]

RED = PaletteColor(0.68, 0.31, 80.0)
GREEN = PaletteColor(0.17, 0.70, 70.0)
BLUE = PaletteColor(0.15, 0.06, 60.0)
PALETTE_COLORS = [RED.xy, GREEN.xy, BLUE.xy]
# the gradient a gradient lamp gets from `palette()`
PALETTE_GRADIENT = (RED.xy, BLUE.xy, GREEN.xy)

# Hue features bitmaps read on ZHA: a Signe gradient and a colour lamp without gradient
FEATURES_GRADIENT = 0x2F
FEATURES_COLOR = 0x07


def stored_data(data: dict[str, Any]) -> dict[str, Any]:
    """Return the store of the integration at the current version, holding `data`."""
    return {"version": 1, "minor_version": 2, "key": DOMAIN, "data": data}


def fake_astral(
    hass: HomeAssistant, event: str, day: date | datetime | None = None
) -> datetime | None:
    """Return deterministic 06:00 sunrise / 18:00 sunset UTC timestamps for `day`."""
    target = day.date() if isinstance(day, datetime) else (day or date(2026, 4, 15))
    hour = 6 if event == "sunrise" else 18
    return datetime(target.year, target.month, target.day, hour, 0, tzinfo=UTC)


async def ws_token(hass: HomeAssistant, user: MockUser) -> str:
    """Issue a real Home Assistant access token for `user`."""
    credential = Credentials(
        id=f"credential-{user.id}",
        auth_provider_type="homeassistant",
        auth_provider_id=None,
        data={"username": user.id},
        is_new=False,
    )
    user.credentials.append(credential)
    refresh = await hass.auth.async_create_refresh_token(
        user, "https://example.com/app", credential=credential
    )
    return hass.auth.async_create_access_token(refresh)


async def ws_send(client: Any, **msg: Any) -> dict[str, Any]:
    """Send a websocket command and return its direct result reply, skipping events."""
    await client.send_json_auto_id(msg)
    while True:
        reply: dict[str, Any] = await client.receive_json()
        if reply["type"] == "result":
            return reply


def ws_error(reply: dict[str, Any]) -> str | None:
    """Return the error code from a websocket reply, or None when successful."""
    return None if reply["success"] else str(reply["error"]["code"])


async def ws_code(client: Any, command: str, **msg: Any) -> str | None:
    """Send the integration's websocket `command` and return its error code, or None."""
    return ws_error(await ws_send(client, type=f"{DOMAIN}/{command}", **msg))


async def ws_ok(client: Any, command: str, **msg: Any) -> Any:
    """Send the integration's websocket `command`, check it succeeds and return its result."""
    reply = await ws_send(client, type=f"{DOMAIN}/{command}", **msg)
    assert reply["success"], reply
    return reply["result"]


def capture_signal(
    hass: HomeAssistant, signal: str, *, event: asyncio.Event | None = None
) -> list[Any]:
    """Capture dispatcher payloads for `signal` synchronously on the event loop."""
    received: list[Any] = []

    @callback
    def _on_signal(*args: Any) -> None:
        received.append(args[0] if len(args) == 1 else args)
        if event is not None:
            event.set()

    async_dispatcher_connect(hass, signal, _on_signal)
    return received


def call_ws(
    hass: HomeAssistant,
    handler: Any,
    msg: dict[str, Any] | None = None,
    *,
    admin: bool = True,
    connection: Mock | None = None,
) -> Mock:
    """Invoke a websocket command handler with schema validation."""
    conn = connection or Mock(user=Mock(is_admin=admin), subscriptions={})
    payload = {"id": 1, "type": handler._ws_command, **(msg or {})}
    validated = handler._ws_schema(payload) if handler._ws_schema else payload
    handler(hass, conn, validated)
    return conn


def ws_events(conn: Mock) -> list[dict[str, Any]]:
    """Return all event payloads sent via `send_message`."""
    return [call.args[0]["event"] for call in conn.send_message.call_args_list]


async def ws_pushed(hass: HomeAssistant, conn: Mock) -> list[dict[str, Any]]:
    """Return all event payloads once the subscription pushes waiting to go out are sent."""
    await hass.async_block_till_done()
    return ws_events(conn)


@contextmanager
def subscribed(
    hass: HomeAssistant,
    *,
    admin: bool = True,
    connection: Mock | None = None,
) -> Generator[Mock]:
    """Subscribe to dashboard updates and unsubscribe by message id on exit."""
    conn = connection or Mock(user=Mock(is_admin=admin), subscriptions={})
    before = set(conn.subscriptions)
    call_ws(hass, dashboard.websocket_subscribe, connection=conn)
    new_ids = [msg_id for msg_id in conn.subscriptions if msg_id not in before]
    try:
        yield conn
    finally:
        for msg_id in new_ids:
            if (unsub := conn.subscriptions.pop(msg_id, None)) is not None:
                unsub()


async def ws_drain(client: Any) -> list[dict[str, Any]]:
    """Read any already-queued websocket event frames without hanging."""
    events: list[dict[str, Any]] = []
    # Send a cheap ping so every earlier event is flushed ahead of the pong.
    await client.send_json_auto_id({"type": "ping"})
    while True:
        msg: dict[str, Any] = await client.receive_json()
        if msg["type"] == "pong":
            return events
        if msg["type"] == "event":
            events.append(msg["event"])


def schema_field(schema: Any, key: str) -> Any:
    """Return the field validator for `key` from a Voluptuous schema or flow result dict."""
    resolved = schema["data_schema"] if isinstance(schema, Mapping) else schema
    return next(value for marker, value in resolved.schema.items() if marker == key)


async def setup_blueprint_automations(
    hass: HomeAssistant,
    specs: Sequence[tuple[str | Path, str, str, str, dict[str, Any]]],
    *,
    extra_configs: Sequence[dict[str, Any]] = (),
) -> None:
    """Copy blueprint YAML files into hass's config dir and set up their automations."""
    bp_root = Path(hass.config.path("blueprints", "automation"))
    configs: list[dict[str, Any]] = list(extra_configs)
    for source, bp_ref, automation_id, alias, inputs_data in specs:
        target = bp_root / bp_ref
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(source, Path):
            shutil.copy(source, target)
        elif "\n" in source:
            target.write_text(source, encoding="utf-8")
        else:
            shutil.copy(AUTO_BP_DIR / source, target)
        configs.append(
            {
                "id": automation_id,
                "alias": alias,
                "use_blueprint": {"path": bp_ref, "input": inputs_data},
            }
        )
    assert await async_setup_component(hass, AUTOMATION_DOMAIN, {AUTOMATION_DOMAIN: configs})
    await hass.async_block_till_done()


async def setup_tap_dial_automation(
    hass: HomeAssistant,
    inputs: dict[str, Any],
    *,
    automation_id: str = "tap_dial_test",
    alias: str = "Tap Dial",
    extra: Sequence[tuple[str, str, dict[str, Any]]] = (),
) -> str:
    """Register a mocked Tap Dial, set up its blueprint automation(s), and return its device id."""
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha", state=ConfigEntryState.LOADED)
    zha_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", TAP_DIAL_IEEE)},
        model="RDM002",
    )
    entries = [(automation_id, alias, inputs), *extra]
    specs = [
        (
            "tap_dial.yaml",
            TAP_DIAL_PATH,
            auto_id,
            auto_alias,
            {"tap_dial": device.id, **auto_inputs},
        )
        for auto_id, auto_alias, auto_inputs in entries
    ]
    with patch(
        "homeassistant.components.zha.device_trigger._get_device_trigger_data",
        return_value=(TAP_DIAL_IEEE, TAP_DIAL_TRIGGERS),
    ):
        await setup_blueprint_automations(hass, specs)
    return device.id


async def fire_tap_dial(
    hass: HomeAssistant,
    button: str,
    press: str = "remote_button_short_press",
) -> None:
    """Fire a synthetic ZHA Tap Dial event and wait for queued automation actions."""
    hass.bus.async_fire(
        "zha_event",
        {"device_ieee": TAP_DIAL_IEEE, **TAP_DIAL_TRIGGERS[(press, button)]},
    )
    await hass.async_block_till_done()


async def setup_dimmer_automation(
    hass: HomeAssistant,
    extra_inputs: dict[str, Any] | None = None,
    *,
    scene_select: str = DIMMER_SELECT,
    mock_activate: bool = True,
    extra_configs: Sequence[dict[str, Any]] = (),
) -> dict[str, list[ServiceCall]]:
    """Validate and set up the Hue Dimmer blueprint automation with mocked ZHA triggers."""
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    dimmer_device = dr.async_get(hass).async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", DIMMER_IEEE)},
        manufacturer="Philips",
        model="RWL021",
        name="Living Room Dimmer",
    )
    get_zha_data(hass).device_trigger_cache[dimmer_device.id] = (
        DIMMER_IEEE,
        PhilipsRwlRemoteCluster.generate_device_automation_triggers(),
    )

    await setup_blueprint_automations(
        hass,
        [
            (
                "dimmer_switch.yaml",
                f"{DOMAIN}/dimmer_switch.yaml",
                "hue_dimmer_test",
                "Living Room Dimmer",
                {
                    "dimmer": dimmer_device.id,
                    "scene_select": scene_select,
                    **(extra_inputs or {}),
                },
            )
        ],
        extra_configs=extra_configs,
    )

    calls: dict[str, list[ServiceCall]] = {
        "on": async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_ON),
        "off": async_mock_service(hass, LIGHT_DOMAIN, SERVICE_TURN_OFF),
    }
    if mock_activate:
        calls["activate_scene"] = async_mock_service(hass, DOMAIN, SERVICE_ACTIVATE_SCENE)
    return calls


async def fire_dimmer(hass: HomeAssistant, command: str) -> None:
    """Fire a synthetic ZHA dimmer event and wait for queued automation actions."""
    hass.bus.async_fire("zha_event", {"device_ieee": DIMMER_IEEE, "command": command})
    await hass.async_block_till_done()


def lamp(
    n: int,
    kind: LampKind = LampKind.DYNAMIC,
    *,
    signify: bool = True,
    hue_effects: bool | None = None,
    max_mireds: int | None = 500,
    min_mireds: int | None = 153,
    zll: bool = False,
    wide_gamut: bool | None = None,
) -> Lamp:
    """
    Return lamp number n, a Hue lamp with colour temperature unless told otherwise.

    A lamp without a warmest colour temperature has no coolest one either.
    """
    # entity ids sort in lamp order
    return Lamp(
        ieee=f"00:17:88:01:00:00:00:{n:02x}",
        endpoint_id=11,
        entity_id=f"light.lamp_{n:02d}",
        kind=kind,
        signify=signify,
        hue_effects=signify if hue_effects is None else hue_effects,
        max_mireds=max_mireds,
        min_mireds=None if max_mireds is None else min_mireds,
        zll=zll,
        wide_gamut=(
            signify and kind in (LampKind.DYNAMIC, LampKind.COLOR)
            if wide_gamut is None
            else wide_gamut
        ),
    )


def register_zha_lamps(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    lamps: Sequence[Lamp],
    *,
    zha_entry: MockConfigEntry | str | None = None,
    areas: str | Mapping[str, str] | None = None,
) -> list[er.RegistryEntry]:
    """Register ZHA device and light entity entries for `lamps` and return the entity entries.

    Creates and adds a `MockConfigEntry(domain="zha")` when `zha_entry` is `None`;
    accepts either a `MockConfigEntry` or a config entry id string.
    `areas` may be a single area id applied to every lamp device, or a mapping keyed
    by `lamp.ieee` or `lamp.entity_id`.
    """
    config_entry: MockConfigEntry | None
    if zha_entry is None:
        config_entry = MockConfigEntry(domain="zha")
        config_entry.add_to_hass(hass)
        config_entry_id = config_entry.entry_id
    elif isinstance(zha_entry, str):
        config_entry = None
        config_entry_id = zha_entry
    else:
        config_entry = zha_entry
        config_entry_id = zha_entry.entry_id

    entries: list[er.RegistryEntry] = []
    for item in lamps:
        dev = device_registry.async_get_or_create(
            config_entry_id=config_entry_id,
            identifiers={("zha", item.ieee)},
            name=item.entity_id.split(".", 1)[1].replace("_", " ").capitalize(),
        )
        area_id = (
            areas
            if areas is None or isinstance(areas, str)
            else areas.get(item.ieee, areas.get(item.entity_id))
        )
        if area_id is not None:
            device_registry.async_update_device(dev.id, area_id=area_id)
        ent = entity_registry.async_get_or_create(
            "light",
            "zha",
            item.ieee,
            suggested_object_id=item.entity_id.split(".", 1)[1],
            config_entry=config_entry,
            device_id=dev.id,
        )
        entries.append(ent)
    return entries


def palette(palette_id: str = "custom:a", *, name: str | None = None) -> Palette:
    """Return a three colour custom palette, named like its id unless a name is given."""
    return Palette(
        palette_id=palette_id,
        name=name or palette_id,
        source=PaletteSource.CUSTOM,
        colors=[RED, GREEN, BLUE],
        speed=0.5,
        color_temperature=ColorTemperature(mirek=400, brightness=50.0),
    )


class FakeTransport:
    """Records frames; lamps answer SUCCESS and have no gradient unless told otherwise."""

    def __init__(self) -> None:
        """Initialize the fake."""
        self.requests: list[tuple[str, int, bytes]] = []
        # manufacturer specific (Signify) unicasts
        self.signify_requests: list[tuple[str, int, bytes]] = []
        self.groupcasts: list[tuple[int, bytes]] = []
        # lamps that should be on after each Recall Scene, effect, or Signify scene groupcast
        self.expected_on: list[list[Lamp]] = []
        # Signify scene commands sent to one lamp
        self.unicasts: list[tuple[str, bytes]] = []
        # other commands sent without waiting for a response: (ieee or group, cluster, command,
        # payload)
        self.commands: list[tuple[str, int, int, bytes]] = []
        self.group_commands: list[tuple[int, int, int, bytes]] = []
        # manufacturer specific (Signify) commands without waiting for a response
        self.signify_commands: list[tuple[str, int, int, bytes]] = []
        self.signify_group_commands: list[tuple[int, int, int, bytes]] = []
        # ieee -> statuses to answer in turn; None means no response
        self.answers: dict[str, list[int | None]] = {}
        # ieee -> Hue features bitmap; None means no response
        self.features: dict[str, int | None] = {}
        self.feature_reads: list[str] = []
        # ieee -> current_level values to answer in turn; None means unavailable
        self.levels: dict[str, list[int | None]] = {}
        self.level_reads: list[str] = []
        self.pings: list[str] = []
        # ieee -> level a lamp is shown at; None means off
        self.assumed: dict[str, int | None] = {}
        # ieee -> (xy, mireds) colour a lamp is shown in
        self.assumed_colors: dict[str, tuple[tuple[float, float] | None, int | None]] = {}
        # ieee -> transition duration in seconds passed to assume_state
        self.assumed_transitions: dict[str, float | None] = {}
        # (ieees, transition_s) recorded for each guard_transition entry
        self.guard_calls: list[tuple[list[str], float | None]] = []
        self.active_guard: list[str] | None = None
        # lamps a command to one lamp cannot be sent to
        self.unreachable: set[str] = set()

    async def async_scene_request(
        self, lamp: Lamp, command_id: int, payload: bytes, *, manufacturer: int | None = None
    ) -> int:
        """Record a unicast and answer it."""
        if manufacturer is None:
            self.requests.append((lamp.ieee, command_id, payload))
        else:
            assert manufacturer == MANUFACTURER_SIGNIFY
            self.signify_requests.append((lamp.ieee, command_id, payload))
        if answers := self.answers.get(lamp.ieee):
            if (status := answers.pop(0)) is None:
                raise TransportError("no response")
            return status
        return STATUS_SUCCESS

    async def async_read_features(self, lamp: Lamp) -> int:
        """Record a features read and answer it."""
        self.feature_reads.append(lamp.ieee)
        if (features := self.features.get(lamp.ieee, FEATURES_COLOR)) is None:
            raise TransportError("no response")
        return features

    async def async_read_level(self, lamp: Lamp) -> int | None:
        """Record a current_level read and return the queued level or 128."""
        self.level_reads.append(lamp.ieee)
        if lamp.ieee in self.unreachable:
            raise TransportError("no response")
        if queued := self.levels.get(lamp.ieee):
            return queued.pop(0)
        return 128

    async def async_ping(self, lamp: Lamp) -> None:
        """Record an On/Off reachability ping and raise when lamp is unreachable."""
        self.pings.append(lamp.ieee)
        if lamp.ieee in self.unreachable:
            raise TransportError("no response")

    async def async_start_dynamic(
        self, group_id: int, payload: bytes, *, expect_on: Sequence[Lamp] = ()
    ) -> None:
        """Record a groupcast."""
        if expect_on:
            self.expected_on.append(list(expect_on))
        self.groupcasts.append((group_id, payload))

    async def async_start_dynamic_lamp(self, lamp: Lamp, payload: bytes) -> None:
        """Record a Signify scene command sent to one lamp."""
        self.unicasts.append((lamp.ieee, payload))
        if lamp.ieee in self.unreachable:
            raise TransportError("not sent")

    async def async_command(
        self,
        lamp: Lamp,
        cluster_id: int,
        command_id: int,
        payload: bytes,
        *,
        manufacturer: int | None = None,
    ) -> None:
        """Record a command sent to one lamp."""
        if manufacturer is None:
            self.commands.append((lamp.ieee, cluster_id, command_id, payload))
        else:
            assert manufacturer == MANUFACTURER_SIGNIFY
            self.signify_commands.append((lamp.ieee, cluster_id, command_id, payload))
        if lamp.ieee in self.unreachable:
            raise TransportError("not sent")

    async def async_group_command(
        self,
        group_id: int,
        cluster_id: int,
        command_id: int,
        payload: bytes,
        *,
        manufacturer: int | None = None,
        expect_on: Sequence[Lamp] = (),
    ) -> None:
        """Record a groupcast command."""
        if expect_on:
            self.expected_on.append(list(expect_on))
        if manufacturer is None:
            self.group_commands.append((group_id, cluster_id, command_id, payload))
        else:
            assert manufacturer == MANUFACTURER_SIGNIFY
            self.signify_group_commands.append((group_id, cluster_id, command_id, payload))

    @contextmanager
    def guard_transition(
        self, lamps: Sequence[Lamp], *, transition: float | None = None
    ) -> Generator[None]:
        """Record a transition-guard window around a scene dispatch."""
        ieees = [item.ieee for item in lamps]
        self.guard_calls.append((ieees, transition))
        previous = self.active_guard
        self.active_guard = ieees
        try:
            yield
        finally:
            self.active_guard = previous

    def settle_transition(self, lamp: Lamp, *, transition: float | None = None) -> None:
        """No-op stub for post-`light.turn_on` transition settle guard."""

    def assume_state(
        self,
        lamp: Lamp,
        level: int | None,
        *,
        xy: tuple[float, float] | None = None,
        mireds: int | None = None,
        transition: float | None = None,
    ) -> None:
        """Record the state a lamp is shown in."""
        self.assumed[lamp.ieee] = level
        self.assumed_transitions[lamp.ieee] = transition
        if level is not None and (xy is not None or mireds is not None):
            self.assumed_colors[lamp.ieee] = (xy, mireds)
        else:
            self.assumed_colors.pop(lamp.ieee, None)

    @property
    def sent(self) -> bool:
        """Return whether any Zigbee frame has been recorded."""
        return bool(
            self.requests
            or self.signify_requests
            or self.groupcasts
            or self.unicasts
            or self.commands
            or self.group_commands
            or self.signify_commands
            or self.signify_group_commands
        )

    def clear(self) -> None:
        """Clear all recorded Zigbee frames and assumed levels."""
        self.requests.clear()
        self.signify_requests.clear()
        self.groupcasts.clear()
        self.expected_on.clear()
        self.unicasts.clear()
        self.commands.clear()
        self.group_commands.clear()
        self.signify_commands.clear()
        self.signify_group_commands.clear()
        self.assumed.clear()
        self.assumed_colors.clear()
        self.assumed_transitions.clear()
        self.guard_calls.clear()
        self.level_reads.clear()


class Setter:
    """Records the lamps set through Home Assistant, with the requests sent before."""

    def __init__(self, transport: FakeTransport, failing: frozenset[str] = frozenset()) -> None:
        """Initialize the setter; lamps in `failing` cannot be set."""
        self.transport = transport
        self.failing = failing
        self.calls: list[tuple[str, StaticSceneContent, int, int]] = []

    async def __call__(self, lamp: Lamp, content: StaticSceneContent, transition: int) -> bool:
        """Record a lamp being set."""
        self.calls.append((lamp.ieee, content, transition, len(self.transport.requests)))
        return lamp.ieee not in self.failing


def make_engine(
    data: dict[str, Any] | None = None,
) -> tuple[FakeTransport, SceneCache, SceneEngine]:
    """Return a FakeTransport, SceneCache (backed by `data` or empty) and SceneEngine."""
    transport = FakeTransport()
    cache = SceneCache(data if data is not None else {}, Mock())
    return transport, cache, SceneEngine(transport, cache)


class TimedEvent(asyncio.Event):
    """An event whose wait times out, so a mis-gated test fails instead of hanging."""

    async def wait(self) -> Literal[True]:
        async with asyncio.timeout(10):
            return await super().wait()


@asynccontextmanager
async def gated_group_command(
    transport: FakeTransport,
) -> AsyncIterator[tuple[asyncio.Event, asyncio.Event]]:
    """Gate `transport.async_group_command` behind `(entered, gate)` events that time out."""
    entered = TimedEvent()
    gate = TimedEvent()
    real_group_cmd = transport.async_group_command

    async def _slow_group_command(*args: Any, **kwargs: Any) -> None:
        entered.set()
        await gate.wait()
        await real_group_cmd(*args, **kwargs)

    with patch.object(transport, "async_group_command", side_effect=_slow_group_command):
        try:
            yield entered, gate
        finally:
            gate.set()


@asynccontextmanager
async def setup_two_zones(
    hass: HomeAssistant,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
    transport: FakeTransport,
) -> AsyncIterator[tuple[MockConfigEntry, list[Lamp], list[Lamp]]]:
    """Set up an entry with two distinct ZHA group zones and separate member lamps."""
    hass.config.components.add("zha")
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)

    zone1_lamps = [lamp(1), lamp(2)]
    zone2_lamps = [lamp(5), lamp(6)]
    by_group = {GROUP: zone1_lamps, GROUP_TWO: zone2_lamps}

    for gid, slug, title in (
        (GROUP, "zone_one", "Zone One"),
        (GROUP_TWO, "zone_two", "Zone Two"),
    ):
        dev = device_registry.async_get_or_create(
            config_entry_id=zha_entry.entry_id,
            identifiers={("zha", f"{gid:04x}")},
            name=title,
        )
        entity_registry.async_get_or_create(
            "light",
            "zha",
            f"light_zha_group_0x{gid:04x}",
            suggested_object_id=slug,
            config_entry=zha_entry,
            device_id=dev.id,
        )

    def zone_lamps(
        hass_arg: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
    ) -> list[Lamp]:
        members = by_group.get(zone.group_id or 0, [])
        if include_unavailable:
            return members
        return [
            member
            for member in members
            if (state := hass_arg.states.get(member.entity_id)) is None
            or state.state != STATE_UNAVAILABLE
        ]

    entry = MockConfigEntry(
        domain=DOMAIN,
        options={
            CONF_ZONES: [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_one",
                    "clusters": [],
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["relax", "bright"],
                    "palettes": ["custom:a"],
                },
                {
                    "group_id": GROUP_TWO,
                    "entity_id": "light.zone_two",
                    "clusters": [],
                    "smart_scenes": ["natural_light"],
                    "standard_scenes": ["relax", "bright"],
                    "palettes": [],
                },
            ]
        },
    )
    entry.add_to_hass(hass)

    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=zone_lamps),
        patch(f"{INTEGRATION}.manager.async_zone_plugs", return_value=[]),
        patch(f"{INTEGRATION}.async_listen_scene_losses", return_value=lambda: None),
        patch(f"{INTEGRATION}.async_listen_room_changes", return_value=lambda: None),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        set_palettes(entry.runtime_data, [palette("custom:a", name="Warm Glow")])
        await hass.async_block_till_done()
        yield entry, zone1_lamps, zone2_lamps


def set_palettes(manager: ScenicZhaManager, palettes: Iterable[Palette]) -> None:
    """Add custom palettes to `manager.palettes` (or replace by id) and notify listeners."""
    for item in palettes:
        manager.palettes[item.palette_id] = item
    manager.library_updated()


async def load_manager(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    *,
    palettes: Sequence[Palette] = (),
    restore: bool = False,
) -> ScenicZhaManager:
    """Load `ScenicZhaManager` directly without setting up HA entity platforms."""
    manager = await ScenicZhaManager.async_load(hass, entry)
    if palettes:
        set_palettes(manager, palettes)
    if restore:
        await manager.async_restore()
    return manager


@asynccontextmanager
async def open_manager(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    *,
    palettes: Sequence[Palette] = (),
    restore: bool = False,
) -> AsyncIterator[ScenicZhaManager]:
    """Load `ScenicZhaManager` directly and shut it down on exit without HA entity platforms."""
    manager = await load_manager(hass, entry, palettes=palettes, restore=restore)
    try:
        yield manager
    finally:
        await manager.async_shutdown()


class DirectWSClient:
    """In-process websocket client backed by HA's real `ActiveConnection` (no HTTP/TCP)."""

    def __init__(self, hass: HomeAssistant, user: User) -> None:
        """Create a direct connection for `user` and ensure core WS commands exist."""
        handlers = hass.data.setdefault(websocket_api.DOMAIN, {})
        if "ping" not in handlers:
            websocket_api.async_register_command(hass, ws_commands.handle_ping)
        if "unsubscribe_events" not in handlers:
            websocket_api.async_register_command(hass, ws_commands.handle_unsubscribe_events)
        self._hass = hass
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._next_id = 0
        self._closed = False
        self.connection = websocket_api.ActiveConnection(
            logging.getLogger(__name__),
            hass,
            self._enqueue,
            user,
            None,
            None,
        )

    def _enqueue(self, payload: Any) -> None:
        """Decode and enqueue outgoing frames, matching aiohttp WS JSON framing."""
        if self._closed:
            return
        if callable(payload):
            payload = payload()
        if isinstance(payload, (bytes, bytearray, str)):
            data: dict[str, Any] = json.loads(payload)
        else:
            data = json.loads(json.dumps(payload, default=str))
        self._queue.put_nowait(data)

    async def send_json_auto_id(self, message: dict[str, Any]) -> None:
        """Dispatch `message` through `ActiveConnection.async_handle` with an auto id."""
        if message.get("type") == "ping":
            await self._hass.async_block_till_done()
        self._next_id += 1
        wire = json.loads(json.dumps({**message, "id": self._next_id}, default=str))
        self.connection.async_handle(wire)
        await asyncio.sleep(0)

    async def receive_json(self) -> dict[str, Any]:
        """Return the next queued JSON frame."""
        return await self._queue.get()

    async def close(self) -> None:
        """Close the connection idempotently, triggering subscription cleanups."""
        if self._closed:
            return
        self._closed = True
        self.connection.async_handle_close()
