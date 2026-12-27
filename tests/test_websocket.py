"""Run with: python tests/test_websocket.py (needs only `websockets`)."""

import asyncio
import json
import logging
from pathlib import Path
import sys

import websockets.exceptions

sys.path.insert(
    0, str(Path(__file__).parents[1] / "custom_components" / "fellerwiser")
)
import main  # noqa: E402


class FakeEntity:
    def __init__(self, hass=True, kind="load"):
        self.wiser_entity_id = 1
        self.wiser_kind = kind
        self.hass = hass
        self.messages = []
        self.refreshes = 0

    def update_from_websocket_message(self, message):
        self.messages.append(message[self.wiser_kind]["state"]["bri"])

    def async_schedule_update_ha_state(self, force_refresh=False):
        self.refreshes += force_refresh


class FakeConnection:
    """Delivers one bad and one good message, then drops (first one) or idles."""

    count = 0

    def __init__(self, *args, **kwargs):
        FakeConnection.count += 1
        self.number = FakeConnection.count
        self.queue = [
            "not json",
            json.dumps({"load": {"id": 1, "state": {"bri": self.number}}}),
        ]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def send(self, message):
        assert json.loads(message) == {"command": "dump_loads"}
        self.dumped = True

    async def recv(self):
        assert self.dumped
        if self.queue:
            return self.queue.pop(0)
        if self.number == 1:
            raise websockets.exceptions.ConnectionClosedError(None, None)
        await asyncio.Event().wait()

    async def ping(self):
        raise websockets.exceptions.ConnectionClosedError(None, None)


async def demo():
    """Dropped connection: reconnects, refreshes states, receives again."""
    main.RECONNECT_DELAY_SECONDS = 0.05
    websockets.connect = FakeConnection
    load, group = FakeEntity(), FakeEntity(kind="hvacgroup")
    disabled = FakeEntity(hass=None)
    main.WISER_ENTITIES.extend([group, load, disabled])

    task = asyncio.create_task(main.establish_websocket("gateway", "key"))
    await asyncio.sleep(0.5)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert task.cancelled()

    assert load.messages == [1, 2], load.messages
    assert load.refreshes == 0
    assert group.messages == [] and group.refreshes == 1
    assert disabled.messages == [] and disabled.refreshes == 0


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    asyncio.run(demo())
    print("ok")
