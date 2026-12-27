"""Run with: python -m pytest -o asyncio_mode=auto tests/test_integration.py

Needs `pytest-homeassistant-custom-component`.
"""

import asyncio
import json
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.config_entries import ConfigEntryState

from custom_components.fellerwiser import main
from custom_components.fellerwiser.feller_client import (
    FellerApiClient,
    FellerApiException,
    FellerApiResult,
)

DOMAIN = "fellerwiser"
DATA = {"host": "gateway", "apikey": "key"}


def _load(load_id, kind):
    return {
        "id": load_id,
        "type": kind,
        "name": f"{kind} {load_id}",
        "unused": False,
    }


LOADS = [_load(1, "dim"), _load(2, "onoff"), _load(3, "motor"), _load(4, "dim"), _load(5, "motor")]
LOAD_STATES = [
    {"id": 1, "state": {"bri": 10000}},
    {"id": 2, "state": {"bri": 0}},
    {"id": 3, "state": {"level": 2550, "moving": "stop"}},
    {"id": 4, "state": {}},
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
        if endpoint == "loads/state":
            return FellerApiResult(200, LOAD_STATES)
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


async def test_entities(hass, gateway, caplog):
    entry = await _setup(hass)

    assert hass.states.get("light.dim_1").state == "on"
    assert hass.states.get("light.onoff_2").state == "off"
    assert hass.states.get("light.dim_4").state == "unknown"
    assert "current_position" not in hass.states.get("cover.motor_5").attributes
    position = hass.states.get("cover.motor_3").attributes["current_position"]
    assert position == 74 and isinstance(position, int)
    climate = hass.states.get("climate.1")
    assert climate.state == "heat"
    assert climate.attributes["hvac_action"] == "heating"
    assert climate.attributes["current_temperature"] == 20.5
    assert climate.attributes["temperature"] == 22
    assert hass.states.get("button.no_job") is None

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.all_up"}, blocking=True
    )
    assert gateway.requests[-1] == ("GET", "jobs/210/trigger")

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not main.WISER_ENTITIES
    assert "provides the deprecated" not in caplog.text


async def test_websocket_messages(hass, gateway):
    await _setup(hass)
    state = HVAC_GROUPS[0]["state"] | {"on": False}
    for message in (
        {"load": {"id": 1, "state": {"bri": 0}}},
        {"load": {"id": 3, "state": {"level": 10000, "moving": "stop"}}},
        {"hvacgroup": {"id": 1, "state": state}},
    ):
        main._handle_websocket_message(json.dumps(message))
    await hass.async_block_till_done()

    assert hass.states.get("light.dim_1").state == "off"
    assert hass.states.get("cover.motor_3").state == "closed"
    assert hass.states.get("climate.1").state == "off"
    assert hass.states.get("climate.1").attributes["hvac_action"] == "off"


async def test_setup_retries_when_gateway_is_offline(hass, gateway):
    gateway.error = FellerApiException("x")
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY

    gateway.error = None
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get("light.dim_1").state == "on"


async def test_timeout_is_retried():
    client = FellerApiClient("gateway", "key", 1)
    with (
        patch("aiohttp.ClientSession.request", side_effect=TimeoutError) as request,
        patch("custom_components.fellerwiser.feller_client.asyncio.sleep"),
        pytest.raises(FellerApiException),
    ):
        await client.get_load_async(1, retry_count=3)
    assert request.call_count == 3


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
