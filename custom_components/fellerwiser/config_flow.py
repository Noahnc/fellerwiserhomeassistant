"""Config flow for Feller Wiser integration."""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import AbortFlow, FlowResult
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN, REQUEST_TIMEOUT_SECONDS
from .feller_client import FellerApiClient, FellerApiException

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required("host"): str,
        vol.Required("apikey"): str,
    }
)


def _normalize_host(host: str) -> str:
    """Reduce a host or URL entered by the user to host[:port]."""
    host = host.strip()
    try:
        netloc = urlparse(host if "://" in host else f"http://{host}").netloc
    except ValueError as err:
        raise CannotConnect from err

    if not netloc:
        raise CannotConnect

    return netloc


async def _validate_connection(host: str, apikey: str) -> None:
    """Check that the gateway is reachable and accepts the API key."""
    client = FellerApiClient(host, apikey, REQUEST_TIMEOUT_SECONDS)
    try:
        await client.get_all_loads_async()
    except FellerApiException as err:
        if err.status_code in (401, 403):
            raise InvalidAuth from err
        raise CannotConnect from err


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Feller Wiser."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Handle the initial step."""
        if user_input is None:
            return self.async_show_form(
                step_id="user", data_schema=STEP_USER_DATA_SCHEMA
            )

        errors = {}

        try:
            host = _normalize_host(user_input["host"])
            apikey = user_input["apikey"].strip()
            self._async_abort_entries_match({"host": host})
            await _validate_connection(host, apikey)
        except CannotConnect:
            errors["base"] = "cannot_connect"
        except InvalidAuth:
            errors["base"] = "invalid_auth"
        except AbortFlow:
            raise
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Unexpected exception")
            errors["base"] = "unknown"
        else:
            return self.async_create_entry(
                title=f"Feller Wiser ({host})", data={"host": host, "apikey": apikey}
            )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )


class CannotConnect(HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(HomeAssistantError):
    """Error to indicate there is invalid auth."""
