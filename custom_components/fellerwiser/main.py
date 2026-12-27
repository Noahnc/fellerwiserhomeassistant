"""Websocket connection to the Wiser gateway."""

from __future__ import annotations

import asyncio
import json
import logging

import websockets

_LOGGER = logging.getLogger(__name__)

RECONNECT_DELAY_SECONDS = 10

WISER_ENTITIES = []


async def establish_websocket(host, apikey):
    """Establishes a websocket connection to the Wiser API and updates entities based on the messages received."""

    connection_lost = False

    while True:
        _LOGGER.info("Creating new websocket connection")
        try:
            # Keep the default ping timeout: without it a silently dropped
            # connection is not detected and recv() blocks.
            async with websockets.connect(
                "ws://" + host + "/api",
                additional_headers={"authorization": "Bearer " + apikey},
            ) as ws:
                if connection_lost:
                    _LOGGER.warning("Websocket connection to Wiser restored")
                    connection_lost = False
                    _refresh_entities()

                while True:
                    _handle_websocket_message(await ws.recv())

        except Exception as e:  # noqa: BLE001
            connection_lost = True
            _LOGGER.warning(
                "Websocket connection to Wiser failed, retrying in %s sec: %r",
                RECONNECT_DELAY_SECONDS,
                e,
            )

        await asyncio.sleep(RECONNECT_DELAY_SECONDS)


def _refresh_entities():
    """Fetch the current states, since changes during the outage were missed."""
    for entity in WISER_ENTITIES:
        # hass is None for entities disabled in the registry
        if entity.hass is not None:
            entity.async_schedule_update_ha_state(force_refresh=True)


def _handle_websocket_message(result):
    _LOGGER.debug("Received the following message from wiser: %s", result)

    # A single bad message must not tear down the connection
    try:
        message = json.loads(result)
        wiser_entity_id = _get_wiser_entity_id(message)

        if wiser_entity_id is None:
            return

        # Loads and hvac groups can share the same id. Entities ignore messages
        # of the other kind, so pass the message to every match.
        for entity in WISER_ENTITIES:
            if entity.wiser_entity_id == wiser_entity_id and entity.hass is not None:
                entity.update_from_websocket_message(message)
    except Exception:
        _LOGGER.exception("Failed to process websocket message: %s", result)


def _get_wiser_entity_id(message) -> str | None:
    if "load" in message:
        if "id" not in message["load"]:
            _LOGGER.debug("No id in websocket message for load, ignoring")
            return None
        return message["load"]["id"]

    if "hvacgroup" in message:
        if "id" not in message["hvacgroup"]:
            _LOGGER.debug("No id in websocket message for hvacgroup, ignoring")
            return None
        return message["hvacgroup"]["id"]

    return None
