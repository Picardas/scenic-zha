"""Hue standard and dynamic scenes on lamps paired to ZHA."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from . import dashboard
from .const import DOMAIN, STORAGE_VERSION
from .manager import ZhaScenesManager
from .services import async_setup_services
from .zigbee import async_listen_room_changes, async_listen_scene_losses, async_zha_ready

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
    entry.async_on_unload(async_listen_room_changes(hass, manager.async_check_rooms))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _async_remove_legacy(hass, entry)
    return True


@callback
def _async_remove_legacy(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Drop the old missing-scene Repairs issues. Remove this after two releases."""
    for domain, issue_id in list(ir.async_get(hass).issues):
        if domain == DOMAIN and issue_id.startswith("routine_missing_scene_"):
            ir.async_delete_issue(hass, DOMAIN, issue_id)


async def async_unload_entry(hass: HomeAssistant, entry: ZhaScenesConfigEntry) -> bool:
    """Unload the zones."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_shutdown()
        await entry.runtime_data.async_save()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ZhaScenesConfigEntry) -> None:
    """Remove stored palettes, smart scenes, dashboard data, scene cache and zone records."""
    await Store[dict[str, Any]](hass, STORAGE_VERSION, DOMAIN).async_remove()
