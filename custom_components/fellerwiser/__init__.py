"""The Feller Wiser integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import REQUEST_TIMEOUT_SECONDS
from .feller_client import FellerApiClient, FellerApiException
from .main import WISER_ENTITIES, establish_websocket

PLATFORMS: list[Platform] = [
    Platform.BUTTON,
    Platform.CLIMATE,
    Platform.COVER,
    Platform.LIGHT,
]


@dataclass
class FellerData:
    """Data fetched once at setup and shared by all platforms."""

    client: FellerApiClient
    loads: list[dict]
    hvac_groups: list[dict]
    scenes: list[dict]


async def _fetch_optional(request) -> list[dict]:
    """Return an empty list if the gateway rejects the request."""
    try:
        return (await request).data
    except FellerApiException as err:
        # No status code means the gateway was not reachable
        if err.status_code is None:
            raise
        return []


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Feller Wiser from a config entry."""
    host = entry.data["host"]
    apikey = entry.data["apikey"]
    client = FellerApiClient(host, apikey, REQUEST_TIMEOUT_SECONDS)

    # One request at a time, the gateway resets connections under load
    try:
        loads = (await client.get_all_loads_async()).data
        load_states = (await client.get_all_load_states_async()).data
        hvac_groups = await _fetch_optional(client.get_all_hvac_groups_async())
        scenes = await _fetch_optional(client.get_all_scenes_async())
    except FellerApiException as err:
        raise ConfigEntryNotReady(str(err)) from err

    states = {load["id"]: load["state"] for load in load_states if "state" in load}
    loads = [load | {"state": states.get(load["id"])} for load in loads]
    entry.runtime_data = FellerData(client, loads, hvac_groups, scenes)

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
