"""Hue standard and dynamic scenes on lamps paired to ZHA."""

from __future__ import annotations

from typing import Any, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from . import dashboard
from .const import DOMAIN, STORAGE_VERSION
from .issues import async_listen_compat_issues, clear_all_issues, sync_compat_issues
from .manager import ScenicZhaManager
from .services import async_setup_services
from .zigbee import async_listen_room_changes, async_listen_scene_losses, async_zha_ready

PLATFORMS: Final[tuple[Platform, ...]] = (
    Platform.SCENE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type ScenicZhaConfigEntry = ConfigEntry[ScenicZhaManager]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and dashboard endpoints."""
    async_setup_services(hass)
    await dashboard.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ScenicZhaConfigEntry) -> bool:
    """Load the manager, dashboard script, listeners, and platforms for the config entry."""
    if not async_zha_ready(hass):
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="zha_not_ready")
    entry.runtime_data = await ScenicZhaManager.async_load(hass, entry)
    manager = entry.runtime_data
    entry.async_on_unload(manager.async_stop_tracking)
    entry.async_on_unload(dashboard.async_add_script(hass))
    # the zones' records must fit the zones and the library before the entities read them
    await manager.async_restore()
    sync_compat_issues(hass, entry.entry_id)
    entry.async_on_unload(async_listen_compat_issues(hass, entry.entry_id))
    entry.async_on_unload(
        async_listen_scene_losses(hass, manager.forget_lamp, manager.forget_group)
    )
    entry.async_on_unload(async_listen_room_changes(hass, manager.async_check_rooms))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ScenicZhaConfigEntry) -> bool:
    """Unload platforms, then shut down and save the manager."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_shutdown()
        await entry.runtime_data.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ScenicZhaConfigEntry) -> None:
    """Remove stored palettes, smart scenes, dashboard data, scene cache and zone records."""
    clear_all_issues(hass)
    await Store[dict[str, Any]](hass, STORAGE_VERSION, DOMAIN).async_remove()
