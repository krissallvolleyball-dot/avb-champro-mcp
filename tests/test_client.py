"""ChamproClient: auth placement, read-only guard, error mapping, retries, redaction."""

import json
import logging

import httpx
import pytest

from champro_mcp.client import ChamproClient, IP_NOT_ALLOWLISTED_MESSAGE
from champro_mcp.errors import (
    ChamproAPIError,
    ChamproAuthError,
    ChamproIPNotAllowlistedError,
    ChamproReadOnlyError,
)
from tests.conftest import FAKE_KEY


def _client(handler):
    c = ChamproClient(FAKE_KEY)
    c._transport = httpx.MockTransport(handler)

    async def no_sleep(_):
        return None

    c._sleep = no_sleep
    return c


# --- auth placement -----------------------------------------------------------


async def test_get_sends_key_as_query_param():
    seen = {}

    def handler(request):
        seen["url"] = request.url
        return httpx.Response(200, json={"ProductMaster": "JSJ4", "Error": None})

    await _client(handler).get("ProductInfo", {"ProductMaster": "JSJ4"})
    assert seen["url"].path == "/api/Order/ProductInfo"
    assert seen["url"].params["APICustomerKey"] == FAKE_KEY
    assert seen["url"].params["ProductMaster"] == "JSJ4"


async def test_inventory_post_sends_key_in_body():
    seen = {}

    def handler(request):
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        seen["query"] = dict(request.url.params)
        return httpx.Response(200, json={"Inventory": [], "ResponseMessage": None})

    await _client(handler).inventory_lookup({"Orders": [{"OrderItems": [{"SKU": "FJ56ABM"}]}]})
    assert seen["method"] == "POST"
    assert seen["path"] == "/api/Order/Inventory"
    assert seen["body"]["APICustomerKey"] == FAKE_KEY
    assert seen["body"]["Orders"][0]["OrderItems"][0]["SKU"] == "FJ56ABM"
    assert "APICustomerKey" not in seen["query"]


# --- read-only guard ------------------------------------------------------------


@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "PlaceOrder"),
        ("POST", "OrderSandBox"),
        ("POST", "../OrderSandBox"),
        ("GET", "PlaceOrder"),
        ("POST", "ProductInfo"),
        ("GET", "Inventory"),
        ("DELETE", "OrderStatus"),
        ("GET", "GetFile"),
    ],
)
async def test_anything_but_the_three_reads_is_refused_before_the_network(method, path):
    def handler(request):  # pragma: no cover - must never run
        raise AssertionError("request reached the network")

    with pytest.raises(ChamproReadOnlyError):
        await _client(handler)._send(method, path, params={}, body={})


def test_client_has_no_order_placing_methods():
    names = {n.lower() for n in dir(ChamproClient)}
    assert not any("place" in n or "sandbox" in n or "submit" in n for n in names)


# --- error 15: IP not allowlisted -------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"Error": "15"},
        {"Error": "E15: IP address is not allowed."},
        {"Error": "Error code 15. Please contact CHAMPRO API Support."},
        {"Error": "Error 15 - Access denied"},
        {"ResponseMessage": "E15 - request IP is not in the allowed list", "Inventory": None},
        {"ErrorCode": 15},
        {"ErrorCode": "15"},
        {"Code": 15, "Message": "Forbidden"},
        {"ErrorMessages": ["E15: Not allowed IP Address."]},
        {"RequestErrors": [{"Response": "E15: IP is not allowed"}]},
        {"Error": "Your IP address 1.2.3.4 is not allowed."},
        {"Message": "IP Address is not in Allowed IP Addresses list"},
    ],
)
async def test_error_15_says_ip_not_allowlisted(payload):
    client = _client(lambda r: httpx.Response(200, json=payload))
    with pytest.raises(ChamproIPNotAllowlistedError) as exc:
        await client.get("OrderStatus", {"OrderNumber": "1"})
    assert str(exc.value).startswith("Champro hasn't allowlisted this server's IP yet.")
    assert IP_NOT_ALLOWLISTED_MESSAGE.startswith("Champro hasn't allowlisted this server's IP yet.")


async def test_error_15_on_a_non_200_status_is_still_recognised():
    client = _client(lambda r: httpx.Response(403, json={"Error": "E15: IP not allowed"}))
    with pytest.raises(ChamproIPNotAllowlistedError):
        await client.get("ProductInfo", {"ProductMaster": "JSJ4"})


async def test_error_15_in_plain_text_body():
    client = _client(lambda r: httpx.Response(403, text="Error code 15"))
    with pytest.raises(ChamproIPNotAllowlistedError):
        await client.get("ProductInfo", {"ProductMaster": "JSJ4"})


@pytest.mark.parametrize(
    "payload",
    [
        {"Error": "E3.15: SKU does not Exist."},
        {"Error": "Order 1500 not found"},
        {"Error": "Lead time is 15 days"},
        {"ErrorMessages": ["E3.1: FJ56ABM15 - SKU does not Exist."]},
        {"OrderNumber": 15, "Error": None},
        {"MOQCustom": 15, "Error": None},
    ],
)
async def test_other_fifteens_are_not_mistaken_for_error_15(payload):
    client = _client(lambda r: httpx.Response(200, json=payload))
    data = await client.get("OrderStatus", {"OrderNumber": "1"})
    assert data == payload


async def test_customer_validation_error_is_an_auth_error():
    body = {"Error": "Customer validation error.Please contact CHAMPRO API Support."}
    client = _client(lambda r: httpx.Response(200, json=body))
    with pytest.raises(ChamproAuthError) as exc:
        await client.get("ProductInfo", {"ProductMaster": "JSJ4"})
    assert "API key" in str(exc.value)


# --- retries -----------------------------------------------------------------------


async def test_retries_5xx_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json={"Error": None})

    assert await _client(handler).get("ProductInfo", {"ProductMaster": "X"}) == {"Error": None}
    assert len(calls) == 3


async def test_gives_up_after_three_5xx():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500, text="boom")

    with pytest.raises(ChamproAPIError):
        await _client(handler).get("ProductInfo", {"ProductMaster": "X"})
    assert len(calls) == 3


async def test_network_errors_retry_and_never_leak_the_key():
    def handler(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")

    with pytest.raises(ChamproAPIError) as exc:
        await _client(handler).get("ProductInfo", {"ProductMaster": "X"})
    assert FAKE_KEY not in str(exc.value)


async def test_non_json_body_is_an_api_error_without_the_key():
    client = _client(lambda r: httpx.Response(200, text=f"<html>{FAKE_KEY}</html>"))
    with pytest.raises(ChamproAPIError) as exc:
        await client.get("ProductInfo", {"ProductMaster": "X"})
    assert FAKE_KEY not in str(exc.value)


# --- secrets -----------------------------------------------------------------------


def test_repr_redacts_key():
    assert FAKE_KEY not in repr(ChamproClient(FAKE_KEY))


def test_from_env_requires_key(monkeypatch):
    with pytest.raises(ChamproAuthError):
        ChamproClient.from_env()
    monkeypatch.setenv("CHAMPRO_API_KEY", FAKE_KEY)
    assert ChamproClient.from_env().base_url == "https://api.champrosports.com/api/Order/"


async def test_key_never_appears_in_logs(capfd, monkeypatch):
    """Real handlers on stderr (what Render captures): retries logged, key never shown."""
    from champro_mcp.utils.logging import setup_logging

    monkeypatch.setenv("CHAMPRO_API_KEY", FAKE_KEY)
    monkeypatch.setenv("MCP_LOG_LEVEL", "DEBUG")
    setup_logging()

    def handler(request):
        return httpx.Response(500, text="boom")

    with pytest.raises(ChamproAPIError):
        await _client(handler).get("ProductInfo", {"ProductMaster": "X"})
    # Backstop filter: even a careless log line with the key gets scrubbed.
    logging.getLogger("champro_mcp.test").warning("oops %s", FAKE_KEY)

    err = capfd.readouterr().err
    assert "status=500 (attempt 1)" in err
    assert "oops <redacted>" in err
    assert FAKE_KEY not in err
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
