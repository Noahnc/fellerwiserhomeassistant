"""Run with: python -m pytest -o asyncio_mode=auto tests/test_integration.py

Needs `pytest-homeassistant-custom-component`.
"""

import asyncio
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.fellerwiser.feller_client import (
    FellerApiClient,
    FellerApiException,
    FellerApiResult,
)

DOMAIN = "fellerwiser"
DATA = {"host": "gateway", "apikey": "key"}


def _load(load_id, kind, state):
    return {
        "id": load_id,
        "type": kind,
        "name": f"{kind} {load_id}",
        "unused": False,
        "state": state,
    }


LOADS = [
    _load(1, "dim", {"bri": 10000}),
    _load(2, "onoff", {"bri": 0}),
    _load(3, "motor", {"level": 2550, "moving": "stop"}),
]
HVAC_GROUPS = [
    {
        "id": 1,
        "name": "living",
        "loads": [],
        "min_temperature": 10,
        "max_temperature": 28,
        "state": {
            "on": True,
            "ambient_temperature": 20.5,
            "target_temperature": 22,
            "heating_cooling_level": 5000,
        },
    }
]
SCENES = [
    {"id": 211, "name": "all up", "type": 20, "kind": 24, "job": 210},
    {"id": 212, "name": "no job", "type": 20, "kind": 24},
]


class FakeGateway:
    """Answers the client's requests from memory and records them."""

    def __init__(self):
        self.requests = []
        self.error = None

    async def request(self, endpoint, method="GET", data=None):
        self.requests.append((method, endpoint))
        if self.error:
            raise self.error
        name, _, rest = endpoint.partition("/")
        items = {"loads": LOADS, "hvacgroups": HVAC_GROUPS, "scenes": SCENES}.get(name)
        if items is None:
            return FellerApiResult(200, {})
        if rest:
            items = next(i for i in items if str(i["id"]) == rest)
        return FellerApiResult(200, items)


@pytest.fixture
def gateway(enable_custom_integrations):
    fake = FakeGateway()

    async def no_websocket(*args):
        await asyncio.Event().wait()

    with (
        patch.object(
            FellerApiClient,
            "_send_request_async",
            lambda self, *args, **kwargs: fake.request(*args, **kwargs),
        ),
        patch("custom_components.fellerwiser.establish_websocket", no_websocket),
    ):
        yield fake


async def _setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, data=DATA)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _submit(hass, **data):
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}, data=DATA | data
    )


async def test_entities(hass, gateway):
    entry = await _setup(hass)

    assert hass.states.get("light.dim_1").state == "on"
    assert hass.states.get("light.onoff_2").state == "off"
    position = hass.states.get("cover.motor_3").attributes["current_position"]
    assert position == 74 and isinstance(position, int)
    assert hass.states.get("climate.1").state == "heat"
    assert hass.states.get("button.no_job") is None

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.all_up"}, blocking=True
    )
    assert gateway.requests[-1] == ("GET", "jobs/210/trigger")

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_config_flow(hass, gateway):
    result = await _submit(hass, host=" http://gateway/ ", apikey=" key ")
    assert result["type"] == "create_entry"
    assert result["data"] == DATA

    result = await _submit(hass)
    assert (result["type"], result["reason"]) == ("abort", "already_configured")


@pytest.mark.parametrize(
    ("host", "error", "expected"),
    [
        ("gateway", FellerApiException("x", status_code=401), "invalid_auth"),
        ("gateway", FellerApiException("x"), "cannot_connect"),
        ("http://", None, "cannot_connect"),
        ("http://[bad", None, "cannot_connect"),
    ],
)
async def test_config_flow_errors(hass, gateway, host, error, expected):
    gateway.error = error
    result = await _submit(hass, host=host)
    assert result["errors"] == {"base": expected}
