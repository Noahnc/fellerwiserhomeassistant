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
                # Changes made while not connected were missed
                await ws.send(json.dumps({"command": "dump_loads"}))

                if connection_lost:
                    _LOGGER.warning("Websocket connection to Wiser restored")
                    connection_lost = False
                    _refresh_hvac_groups()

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


def _refresh_hvac_groups():
    """Fetch the current states, dump_loads does not include hvac groups."""
    for entity in WISER_ENTITIES:
        # hass is None for entities disabled in the registry
        if entity.wiser_kind == "hvacgroup" and entity.hass is not None:
            entity.async_schedule_update_ha_state(force_refresh=True)


def _handle_websocket_message(result):
    _LOGGER.debug("Received the following message from wiser: %s", result)

    # A single bad message must not tear down the connection
    try:
        message = json.loads(result)

        for entity in WISER_ENTITIES:
            # Loads and hvac groups can share the same id, so match the kind too
            if (
                entity.hass is not None
                and entity.wiser_kind in message
                and message[entity.wiser_kind].get("id") == entity.wiser_entity_id
            ):
                entity.update_from_websocket_message(message)
    except Exception:
        _LOGGER.exception("Failed to process websocket message: %s", result)
