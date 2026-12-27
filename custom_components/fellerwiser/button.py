"""Platform for button integration, exposes the Wiser scenes."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .feller_client import FellerApiClient


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities
) -> None:
    """Set up a button for each Feller Wiser scene."""
    data = entry.runtime_data
    async_add_entities(
        FellerScene(scene, data.client)
        for scene in data.scenes
        if scene.get("job") is not None
    )


class FellerScene(ButtonEntity):
    """Button that triggers a Feller Wiser scene."""

    _attr_should_poll = False

    def __init__(self, data: dict, client: FellerApiClient) -> None:
        """Initialize a Feller scene."""
        self._attr_name = data["name"]
        self._attr_unique_id = f"scene-{data['id']}"
        self._job_id: int = data["job"]
        self._client = client

    async def async_press(self) -> None:
        """Trigger the job behind the scene."""
        await self._client.trigger_job_async(self._job_id)
