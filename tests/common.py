"""Helpers shared by the tests."""

from datetime import UTC, date, datetime
from typing import Any

from homeassistant.auth.models import Credentials
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockUser

from custom_components.zha_scenes.const import DOMAIN
from custom_components.zha_scenes.engine import TransportError
from custom_components.zha_scenes.models import (
    ColorTemperature,
    Gradient,
    Lamp,
    LampKind,
    Palette,
    PaletteColor,
    PaletteSource,
)
from custom_components.zha_scenes.protocol import MANUFACTURER_SIGNIFY, STATUS_SUCCESS

RED = PaletteColor(0.68, 0.31, 80.0)
GREEN = PaletteColor(0.17, 0.70, 70.0)
BLUE = PaletteColor(0.15, 0.06, 60.0)
# the gradient a gradient lamp gets from `palette()`
PALETTE_GRADIENT = Gradient(points=(RED.xy, BLUE.xy, GREEN.xy))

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
        # ieee -> level a lamp is shown at; None means off
        self.assumed: dict[str, int | None] = {}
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

    async def async_start_dynamic(self, group_id: int, payload: bytes) -> None:
        """Record a groupcast."""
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
    ) -> None:
        """Record a groupcast command."""
        if manufacturer is None:
            self.group_commands.append((group_id, cluster_id, command_id, payload))
        else:
            assert manufacturer == MANUFACTURER_SIGNIFY
            self.signify_group_commands.append((group_id, cluster_id, command_id, payload))

    def assume_state(self, lamp: Lamp, level: int | None) -> None:
        """Record the state a lamp is shown in."""
        self.assumed[lamp.ieee] = level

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
        self.unicasts.clear()
        self.commands.clear()
        self.group_commands.clear()
        self.signify_commands.clear()
        self.signify_group_commands.clear()
        self.assumed.clear()
