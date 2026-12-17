"""Hue standard and dynamic scenes on lamps paired to ZHA."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from . import dashboard
from .const import DOMAIN, STORAGE_VERSION
from .manager import ZhaScenesManager
from .routine_warnings import clear_routine_repair_issues
from .services import async_setup_services
from .zigbee import async_listen_scene_losses, async_zha_ready

PLATFORMS = [Platform.SCENE, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type ZhaScenesConfigEntry = ConfigEntry[ZhaScenesManager]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and dashboard endpoints."""
    async_setup_services(hass)
    await dashboard.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ZhaScenesConfigEntry) -> bool:
    """Set up the zones."""
    if not async_zha_ready(hass):
        raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="zha_not_ready")
    entry.runtime_data = await ZhaScenesManager.async_load(hass, entry)
    manager = entry.runtime_data
    entry.async_on_unload(manager.async_stop_tracking)
    entry.async_on_unload(dashboard.async_add_script(hass))
    # the zones' records must fit the zones and the library before the entities read them
    await manager.async_restore()
    entry.async_on_unload(
        async_listen_scene_losses(hass, manager.forget_lamp, manager.forget_group)
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ZhaScenesConfigEntry) -> bool:
    """Unload the zones."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        clear_routine_repair_issues(hass)
        await entry.runtime_data.async_shutdown()
        await entry.runtime_data.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ZhaScenesConfigEntry) -> None:
    """Remove stored palettes, smart scenes, dashboard data, scene cache and zone records."""
    clear_routine_repair_issues(hass)
    await Store[dict[str, Any]](hass, STORAGE_VERSION, DOMAIN).async_remove()
