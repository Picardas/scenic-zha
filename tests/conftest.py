"""Fixtures for Scenic-ZHA."""

from collections.abc import AsyncIterator, Callable, Generator
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.components.automation import DOMAIN as AUTOMATION_DOMAIN
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.const import ATTR_ENTITY_ID, SERVICE_TURN_OFF, SERVICE_TURN_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import MockConfigEntry, MockUser, async_mock_service
from pytest_homeassistant.typing import WebSocketGenerator

from custom_components.scenic_zha import (
    dashboard,
    engine as engine_module,
    tracker as tracker_module,
)
from custom_components.scenic_zha.const import CONF_ZONES, DOMAIN
from custom_components.scenic_zha.models import Lamp, LampKind, ZoneConfig

from .common import (
    GROUP,
    INTEGRATION,
    DirectWSClient,
    FakeTransport,
    fake_astral,
    lamp,
    palette,
    set_palettes,
    ws_token,
)

_CACHED_FRONTEND_BYTES = dashboard._read_frontend_bytes()


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Use a temporary configuration directory."""
    return hass_tmp_config_dir


@pytest.fixture(autouse=True)
def no_settle(monkeypatch: pytest.MonkeyPatch) -> None:
    """Do not sleep during Store Scene settle delays or fade poll lamp spacing."""
    monkeypatch.setattr(engine_module, "SETTLE_TIME", 0)
    monkeypatch.setattr(tracker_module, "FADE_POLL_LAMP_GAP", 0)
    monkeypatch.setattr(dashboard, "_read_frontend_bytes", lambda: _CACHED_FRONTEND_BYTES)


@pytest.fixture
async def hass(hass: HomeAssistant, request: pytest.FixtureRequest) -> HomeAssistant:
    """Configure UTC, mock light services, and stub http/frontend whenever `hass` is used."""
    await hass.config.async_set_time_zone("UTC")
    async_mock_service(hass, "light", SERVICE_TURN_ON)
    async_mock_service(hass, "light", SERVICE_TURN_OFF)
    if {"ws_clients", "hass_ws_client"} & set(request.fixturenames):
        assert await async_setup_component(hass, "http", {})
        hass.config.components.add("frontend")
    else:
        hass.config.components.update({"http", "frontend"})
        hass.http = Mock(async_register_static_paths=AsyncMock())
    hass.data[DATA_EXTRA_MODULE_URL] = UrlManager(lambda *_: None, [])
    return hass


@pytest.fixture(autouse=True)
def fake_sun() -> Generator[None]:
    """Give every day a 06:00 sunrise and an 18:00 sunset, UTC."""
    with patch(f"{INTEGRATION}.smart_scenes.get_astral_event_date", side_effect=fake_astral):
        yield


@pytest.fixture
async def ws_clients(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    hass_admin_user: MockUser,
    local_auth: Any,
    hass_read_only_user: MockUser,
) -> dict[str, Any]:
    """Return authenticated websocket clients for admin, ordinary, and read-only users."""
    ordinary = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    users = {
        "admin": hass_admin_user,
        "user": ordinary,
        "reader": hass_read_only_user,
    }
    return {
        role: await hass_ws_client(hass, await ws_token(hass, user)) for role, user in users.items()
    }


@pytest.fixture
async def direct_ws_clients(
    hass: HomeAssistant,
    loaded: MockConfigEntry,
    hass_admin_user: MockUser,
    hass_read_only_user: MockUser,
) -> AsyncIterator[dict[str, DirectWSClient]]:
    """Return in-process websocket clients (no HTTP server/TCP) for admin, user, and reader."""
    ordinary = MockUser(groups=[await hass.auth.async_get_group(GROUP_ID_USER)]).add_to_hass(hass)
    clients = {
        "admin": DirectWSClient(hass, hass_admin_user),
        "user": DirectWSClient(hass, ordinary),
        "reader": DirectWSClient(hass, hass_read_only_user),
    }
    try:
        yield clients
    finally:
        for client in clients.values():
            await client.close()


@pytest.fixture
async def cleanup_automations(hass: HomeAssistant) -> AsyncIterator[None]:
    """Turn off test automations and unload sun entries so timers detach cleanly."""
    yield
    if AUTOMATION_DOMAIN in hass.config.components:
        await hass.services.async_call(
            AUTOMATION_DOMAIN, "turn_off", {ATTR_ENTITY_ID: "all"}, blocking=True
        )
    for config_entry in list(hass.config_entries.async_entries("sun")):
        await hass.config_entries.async_unload(config_entry.entry_id)


@pytest.fixture
def lamps() -> list[Lamp]:
    """Lamps of the zone: two dynamic, one colour temperature, one other colour lamp."""
    return [lamp(1), lamp(2), lamp(3, LampKind.COLOR_TEMP), lamp(4, LampKind.COLOR)]


@pytest.fixture
def transport() -> FakeTransport:
    """Return the fake Zigbee transport."""
    return FakeTransport()


@pytest.fixture
def zha(hass: HomeAssistant, lamps: list[Lamp], transport: FakeTransport) -> Generator[None]:
    """Pretend ZHA runs with one group holding the lamps; a single light zone is one lamp."""
    hass.config.components.add("zha")

    def zone_lamps(
        hass: HomeAssistant, zone: ZoneConfig, *, include_unavailable: bool = False
    ) -> list[Lamp]:
        members = lamps if zone.ieee is None else [lamp for lamp in lamps if lamp.ieee == zone.ieee]
        if include_unavailable:
            return members
        return [
            member
            for member in members
            if (state := hass.states.get(member.entity_id)) is None
            or state.state != STATE_UNAVAILABLE
        ]

    with (
        patch(f"{INTEGRATION}.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.config_flow.async_zha_ready", return_value=True),
        patch(f"{INTEGRATION}.manager.ZhaSceneTransport", return_value=transport),
        patch(f"{INTEGRATION}.manager.async_zone_lamps", side_effect=zone_lamps),
        patch(f"{INTEGRATION}.manager.async_zone_plugs", return_value=[]),
        patch(f"{INTEGRATION}.async_listen_scene_losses", return_value=lambda: None),
        patch(f"{INTEGRATION}.manager.async_find_rooms", return_value=None),
        patch(f"{INTEGRATION}.async_listen_room_changes", return_value=lambda: None),
    ):
        yield


@pytest.fixture
def make_entry(hass: HomeAssistant) -> Callable[..., MockConfigEntry]:
    """Return a factory creating and registering a config entry for the test zone."""

    def _factory(
        *,
        zones: list[dict[str, Any]] | None = None,
        options: dict[str, Any] | None = None,
        **zone_overrides: Any,
    ) -> MockConfigEntry:
        if zones is None:
            zones = [
                {
                    "group_id": GROUP,
                    "entity_id": "light.zone_group",
                    "clusters": [],
                    "palettes": ["custom:a", "custom:b"],
                    **zone_overrides,
                }
            ]
        config_entry = MockConfigEntry(
            domain=DOMAIN, options={CONF_ZONES: zones, **(options or {})}
        )
        config_entry.add_to_hass(hass)
        return config_entry

    return _factory


@pytest.fixture
def entry(make_entry: Callable[..., MockConfigEntry]) -> MockConfigEntry:
    """Return the config entry with one zone that offers palettes `custom:a` and `custom:b`."""
    return make_entry()


@pytest.fixture
def group_device(
    hass: HomeAssistant, device_registry: dr.DeviceRegistry, entity_registry: er.EntityRegistry
) -> dr.DeviceEntry:
    """Register the device and the light of the zone's ZHA group, as ZHA does."""
    zha_entry = MockConfigEntry(domain="zha")
    zha_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=zha_entry.entry_id,
        identifiers={("zha", f"{GROUP:04x}")},
        name="Zone group",
    )
    entity_registry.async_get_or_create(
        "light",
        "zha",
        f"light_zha_group_0x{GROUP:04x}",
        suggested_object_id="zone_group",
        config_entry=zha_entry,
        device_id=device.id,
    )
    return device


@pytest.fixture
async def loaded(
    hass: HomeAssistant, entry: MockConfigEntry, zha: None, group_device: dr.DeviceEntry
) -> MockConfigEntry:
    """Set up the entry with two palettes in the library."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    set_palettes(entry.runtime_data, [palette("custom:a"), palette("custom:b")])
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def empty_entry(
    hass: HomeAssistant, make_entry: Callable[..., MockConfigEntry], zha: None
) -> MockConfigEntry:
    """Set up an entry without zones."""
    config_entry = make_entry(zones=[])
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


@pytest.fixture
def smart_entry(make_entry: Callable[..., MockConfigEntry]) -> MockConfigEntry:
    """Return a config entry with smart scenes, relax, candle effect, and `custom:a`."""
    return make_entry(
        smart_scenes=["natural_light", "golden_hours"],
        standard_scenes=["relax"],
        effects=["candle"],
        palettes=["custom:a"],
    )


@pytest.fixture
async def smart_loaded(
    hass: HomeAssistant,
    smart_entry: MockConfigEntry,
    zha: None,
    group_device: dr.DeviceEntry,
) -> MockConfigEntry:
    """Set up `smart_entry` with palette `custom:a` in the library."""
    assert await hass.config_entries.async_setup(smart_entry.entry_id)
    set_palettes(smart_entry.runtime_data, [palette("custom:a")])
    await hass.async_block_till_done()
    return smart_entry
