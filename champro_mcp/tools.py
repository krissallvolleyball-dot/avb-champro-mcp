"""The three read-only Champro MCP tools for the AVB team.

Tools never raise on Champro problems: they return ``{"errors": [{"message": ...}]}``.
There is deliberately no order or sandbox-order tool on the team server.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Awaitable, Callable

from .client import get_champro_client
from .errors import ChamproError

logger = logging.getLogger(__name__)

MAX_SKUS = 100
_STYLE_RE = re.compile(r"^[A-Z0-9][A-Z0-9\-_]{0,39}$")


class _ToolInputError(ValueError):
    """Bad tool input; reported back to the model, never sent to Champro."""


def _error(message: str) -> dict[str, Any]:
    return {"errors": [{"message": message}]}


async def _guard(fn: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
    try:
        return await fn()
    except _ToolInputError as e:
        return _error(str(e))
    except ChamproError as e:
        logger.warning("Champro tool error: %s", type(e).__name__)
        return _error(str(e))


def _is_ok(value: Any) -> bool:
    return str(value or "").strip().upper() == "OK"


def _champro_error(text: Any) -> dict[str, Any]:
    return _error(f"Champro: {str(text).strip()}")


def _code(value: str, label: str) -> str:
    code = (value or "").strip().upper()
    if not code:
        raise _ToolInputError(f"{label} is required.")
    if not _STYLE_RE.match(code):
        raise _ToolInputError(f"{label} {value!r} doesn't look like a Champro code (letters and digits only).")
    return code


async def champro_product_info(product_master: str) -> dict[str, Any]:
    """Look up a Champro style (product master, e.g. "JSJ4"): every SKU with its
    configuration, fabric, color and size, the stock and custom minimum order
    quantities, and the available lead times with their extra charge.

    Args:
        product_master: The Champro style code, e.g. "JSJ4" or "JSBJ8". Not a full SKU.
    """

    async def run():
        style = _code(product_master, "product_master")
        data = await get_champro_client().get("ProductInfo", {"ProductMaster": style})
        if data.get("Error"):
            return _champro_error(data["Error"])
        skus = data.get("ProductSKUs") or []
        if not skus:
            return _error(f"Champro returned no SKUs for style {style}. Check the style code.")
        return {
            "product_master": data.get("ProductMaster") or style,
            "moq_stock": data.get("MOQ"),
            "moq_custom": data.get("MOQCustom"),
            "sku_count": len(skus),
            "skus": skus,
            "lead_times": data.get("AvailableLeadTimes") or [],
        }

    return await _guard(run)


async def champro_inventory(skus: list[str] | str) -> dict[str, Any]:
    """Check Champro stock for one or more full SKUs (e.g. "FJ56ABM"), by warehouse
    (IL = Illinois, CA = California, DR = Dominican Republic), plus the date more is
    expected when Champro gives one. SKUs Champro doesn't recognise are listed in
    `sku_errors`.

    Args:
        skus: Full Champro SKUs, as a list or a comma-separated string. Up to 100.
    """

    async def run():
        raw = skus.split(",") if isinstance(skus, str) else list(skus or [])
        wanted: list[str] = []
        for s in raw:
            code = _code(str(s), "SKU")
            if code not in wanted:
                wanted.append(code)
        if not wanted:
            raise _ToolInputError("Give at least one SKU.")
        if len(wanted) > MAX_SKUS:
            raise _ToolInputError(f"Too many SKUs: at most {MAX_SKUS} per call. Split the list.")

        data = await get_champro_client().inventory_lookup(
            {"Orders": [{"OrderItems": [{"SKU": s} for s in wanted]}]}
        )
        inventory = data.get("Inventory") or []
        # Champro reports success as "OK" in ErrorMessages / ResponseMessage; that isn't an error.
        sku_errors = [str(e) for e in (data.get("ErrorMessages") or []) if not _is_ok(e)]
        if not inventory and not sku_errors:
            message = data.get("ResponseMessage")
            if not message or _is_ok(message):
                message = "no inventory returned for those SKUs."
            return _champro_error(message)

        items = []
        for row in inventory:
            warehouses = {
                str(w.get("WarehouseLocation")): int(w.get("Quantity") or 0)
                for w in row.get("Warehouses") or []
            }
            items.append(
                {
                    "sku": row.get("SKU"),
                    "item_id": row.get("ItemID"),
                    "warehouses": warehouses,
                    "total_available": sum(warehouses.values()),
                    "more_expected_on": row.get("MORE_EXPECTED_ON") or None,
                }
            )
        out: dict[str, Any] = {"items": items, "sku_errors": sku_errors}
        return out

    return await _guard(run)


async def champro_order_status(order_number: str) -> dict[str, Any]:
    """Get the status of a Champro order: status, PO, Champro sales ID, and each
    shipment's carrier, service, tracking number and SKUs.

    Args:
        order_number: The Champro order number (the numeric Sub Order ID Champro
            assigned, e.g. "1079914"). Not AVB's PO or Cin7 number.
    """

    async def run():
        number = str(order_number or "").strip()
        if not number.isdigit():
            raise _ToolInputError(
                f"order_number must be Champro's numeric order number (e.g. 1079914), got {order_number!r}."
            )
        data = await get_champro_client().get("OrderStatus", {"OrderNumber": number})
        if data.get("Error"):
            return _champro_error(data["Error"])
        if not data.get("Status") and not data.get("OrderNumber"):
            return _error(f"Champro found no order {number}. Check the number (it's Champro's Sub Order ID).")
        return {
            "order_number": data.get("OrderNumber"),
            "po": data.get("PO"),
            "sales_id": data.get("SalesID") or data.get("SALESID"),
            "status": data.get("Status"),
            "shipments": [
                {
                    "tracking_number": line.get("TrackingNumber"),
                    "carrier": line.get("ShippingCarrier"),
                    "service": line.get("ShippingService"),
                    "skus": line.get("SKUs") or [],
                }
                for line in data.get("Lines") or []
            ],
        }

    return await _guard(run)
