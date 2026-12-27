"""The Feller Wiser integration."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .main import WISER_ENTITIES, establish_websocket

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(seconds=5)


PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.COVER,
    Platform.LIGHT,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Feller Wiser from a config entry."""
    host = entry.data["host"]
    apikey = entry.data["apikey"]
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Tied to the entry, so it is cancelled on unload
    entry.async_create_background_task(
        hass, establish_websocket(host, apikey), "fellerwiser websocket"
    )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        # ponytail: list is shared by all entries, key it by entry id if
        # more than one gateway needs to be supported
        WISER_ENTITIES.clear()

    return unloaded
