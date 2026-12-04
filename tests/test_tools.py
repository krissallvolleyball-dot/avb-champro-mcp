"""The three read-only MCP tools: input checks, response shaping, clean errors."""

from unittest.mock import AsyncMock, patch

import pytest

from champro_mcp import tools
from champro_mcp.errors import ChamproAPIError, ChamproIPNotAllowlistedError

GET = "champro_mcp.tools.get_champro_client"


def _mock_client(get=None, inventory=None):
    client = AsyncMock()
    if get is not None:
        client.get.side_effect = get if callable(get) or isinstance(get, Exception) else None
        if not (callable(get) or isinstance(get, Exception)):
            client.get.return_value = get
    if inventory is not None:
        if isinstance(inventory, Exception):
            client.inventory_lookup.side_effect = inventory
        else:
            client.inventory_lookup.return_value = inventory
    return client


PRODUCT = {
    "ProductMaster": "JSJ4",
    "MOQ": 0,
    "MOQCustom": 12,
    "ProductSKUs": [
        {"SKU": "JSJ4YAS", "Configuration": "YOUTH", "Fabric": "F1", "Color": "", "Size": "S"},
        {"SKU": "JSJ4AAL", "Configuration": "ADULT", "Fabric": "F1", "Color": "", "Size": "L"},
    ],
    "AvailableLeadTimes": [{"LeadTimeName": "JUICE Standard", "LeadTime": "15", "LeadTimeCharge": "0.00"}],
    "Error": None,
}


# --- product info ----------------------------------------------------------------


async def test_product_info_returns_skus_and_lead_times():
    client = _mock_client(get=PRODUCT)
    with patch(GET, return_value=client):
        out = await tools.champro_product_info(" jsj4 ")
    client.get.assert_awaited_once_with("ProductInfo", {"ProductMaster": "JSJ4"})
    assert out["product_master"] == "JSJ4"
    assert out["moq_stock"] == 0 and out["moq_custom"] == 12
    assert out["sku_count"] == 2
    assert out["skus"][0]["SKU"] == "JSJ4YAS"
    assert out["lead_times"][0]["LeadTimeName"] == "JUICE Standard"
    assert "errors" not in out


async def test_product_info_unknown_style_is_a_clean_error():
    body = {"ProductMaster": "NOPE", "ProductSKUs": None, "Error": "Product Master does not exist."}
    with patch(GET, return_value=_mock_client(get=body)):
        out = await tools.champro_product_info("NOPE")
    assert out == {"errors": [{"message": "Champro: Product Master does not exist."}]}


async def test_product_info_requires_a_style():
    client = _mock_client(get=PRODUCT)
    with patch(GET, return_value=client):
        out = await tools.champro_product_info("   ")
    assert "errors" in out
    client.get.assert_not_called()


# --- inventory -------------------------------------------------------------------


INVENTORY = {
    "SessionID": "abc",
    "Inventory": [
        {
            "ItemID": "FJ56",
            "SKU": "FJ56ABM",
            "MORE_EXPECTED_ON": "1/15/2027",
            "Warehouses": [
                {"WarehouseLocation": "IL", "Quantity": 532},
                {"WarehouseLocation": "CA", "Quantity": 24},
                {"WarehouseLocation": "DR", "Quantity": 0},
            ],
        }
    ],
    "ResponseMessage": None,
    "ErrorMessages": ["E3.1: BOGUS1 - SKU does not Exist."],
}


async def test_inventory_totals_by_warehouse():
    client = _mock_client(inventory=INVENTORY)
    with patch(GET, return_value=client):
        out = await tools.champro_inventory(["fj56abm", "BOGUS1", "FJ56ABM"])
    client.inventory_lookup.assert_awaited_once_with(
        {"Orders": [{"OrderItems": [{"SKU": "FJ56ABM"}, {"SKU": "BOGUS1"}]}]}
    )
    item = out["items"][0]
    assert item == {
        "sku": "FJ56ABM",
        "item_id": "FJ56",
        "warehouses": {"IL": 532, "CA": 24, "DR": 0},
        "total_available": 556,
        "more_expected_on": "1/15/2027",
    }
    assert out["sku_errors"] == ["E3.1: BOGUS1 - SKU does not Exist."]


async def test_inventory_drops_champros_ok_status_from_sku_errors():
    """Live Champro sends ErrorMessages: ["OK"] on success; that's not an error."""
    body = {**INVENTORY, "ErrorMessages": ["OK"], "ResponseMessage": "OK"}
    with patch(GET, return_value=_mock_client(inventory=body)):
        out = await tools.champro_inventory(["FJ56ABM"])
    assert out["sku_errors"] == []
    assert out["items"][0]["total_available"] == 556


async def test_inventory_keeps_real_errors_next_to_ok():
    body = {**INVENTORY, "ErrorMessages": ["ok", "E3.1: BOGUS1 - SKU does not Exist."]}
    with patch(GET, return_value=_mock_client(inventory=body)):
        out = await tools.champro_inventory(["FJ56ABM", "BOGUS1"])
    assert out["sku_errors"] == ["E3.1: BOGUS1 - SKU does not Exist."]


async def test_inventory_only_ok_and_no_items_is_still_an_error():
    body = {"Inventory": [], "ResponseMessage": "OK", "ErrorMessages": ["OK"]}
    with patch(GET, return_value=_mock_client(inventory=body)):
        out = await tools.champro_inventory(["X"])
    assert "errors" in out


async def test_inventory_accepts_a_single_comma_separated_string():
    client = _mock_client(inventory=INVENTORY)
    with patch(GET, return_value=client):
        await tools.champro_inventory("FJ56ABM, BOGUS1")
    sent = client.inventory_lookup.await_args.args[0]
    assert [i["SKU"] for i in sent["Orders"][0]["OrderItems"]] == ["FJ56ABM", "BOGUS1"]


async def test_inventory_request_error_is_clean():
    body = {"SessionID": None, "Inventory": None, "ResponseMessage": "REQUEST DATA IS INCORRECT.", "ErrorMessages": None}
    with patch(GET, return_value=_mock_client(inventory=body)):
        out = await tools.champro_inventory(["X"])
    assert out == {"errors": [{"message": "Champro: REQUEST DATA IS INCORRECT."}]}


async def test_inventory_limits_sku_count():
    client = _mock_client(inventory=INVENTORY)
    with patch(GET, return_value=client):
        out = await tools.champro_inventory([f"SKU{i}" for i in range(tools.MAX_SKUS + 1)])
    assert "errors" in out
    client.inventory_lookup.assert_not_called()


# --- order status ----------------------------------------------------------------


STATUS = {
    "OrderNumber": 1079914,
    "PO": "DFRANK051523",
    "SalesID": "SO-2000712",
    "Lines": [
        {
            "TrackingNumber": "772307173547",
            "ShippingCarrier": "FedEx",
            "ShippingService": "FedEx, Ground",
            "SKUs": [{"SKU": "HXMCBLS", "Quantity": 1}],
        }
    ],
    "Status": "Invoiced",
    "Error": None,
}


async def test_order_status_happy_path():
    client = _mock_client(get=STATUS)
    with patch(GET, return_value=client):
        out = await tools.champro_order_status(" 1079914 ")
    client.get.assert_awaited_once_with("OrderStatus", {"OrderNumber": "1079914"})
    assert out["status"] == "Invoiced"
    assert out["po"] == "DFRANK051523"
    assert out["sales_id"] == "SO-2000712"
    assert out["shipments"][0]["tracking_number"] == "772307173547"


async def test_order_status_fake_number_errors_cleanly():
    body = {"OrderNumber": 0, "PO": None, "SalesID": None, "Lines": None, "Status": None,
            "Error": "Order Number 999999999 does not exist."}
    with patch(GET, return_value=_mock_client(get=body)):
        out = await tools.champro_order_status("999999999")
    assert out == {"errors": [{"message": "Champro: Order Number 999999999 does not exist."}]}


async def test_order_status_empty_answer_without_error_text_is_still_an_error():
    body = {"OrderNumber": 0, "PO": None, "SalesID": None, "Lines": None, "Status": None, "Error": None}
    with patch(GET, return_value=_mock_client(get=body)):
        out = await tools.champro_order_status("999999999")
    assert "errors" in out
    assert "999999999" in out["errors"][0]["message"]


@pytest.mark.parametrize("bad", ["", "  ", "SO-123", "12 34", "1;DROP"])
async def test_order_status_rejects_non_numeric_input(bad):
    client = _mock_client(get=STATUS)
    with patch(GET, return_value=client):
        out = await tools.champro_order_status(bad)
    assert "errors" in out
    client.get.assert_not_called()


# --- shared error handling ----------------------------------------------------------


async def test_ip_not_allowlisted_surfaces_plainly():
    err = ChamproIPNotAllowlistedError("Champro hasn't allowlisted this server's IP yet.")
    with patch(GET, return_value=_mock_client(get=err)):
        out = await tools.champro_order_status("1")
    assert out["errors"][0]["message"].startswith("Champro hasn't allowlisted this server's IP yet.")


async def test_api_errors_never_raise_out_of_a_tool():
    with patch(GET, return_value=_mock_client(inventory=ChamproAPIError("boom"))):
        out = await tools.champro_inventory(["X"])
    assert out == {"errors": [{"message": "boom"}]}


async def test_missing_key_is_a_clean_error():
    out = await tools.champro_product_info("JSJ4")
    assert "CHAMPRO_API_KEY" in out["errors"][0]["message"]
