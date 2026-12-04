"""FastMCP server setup and tool registration for AVB Champro."""

from fastmcp import FastMCP

from . import tools
from .utils.logging import setup_logging

setup_logging()

INSTRUCTIONS = (
    "AVB Champro: read-only access to Champro Sports (custom and stock uniforms). "
    "`champro_product_info` lists a style's SKUs, minimums and lead times; "
    "`champro_inventory` shows stock by warehouse (IL, CA, DR) for full SKUs; "
    "`champro_order_status` shows status and tracking for a Champro order number. "
    "THIS SERVER IS READ-ONLY: it cannot place, change or test orders. If a user wants "
    "an order placed, tell them to do it in the Champro portal. If a tool says Champro "
    "hasn't allowlisted this server's IP yet, report that plainly; retrying won't help."
)


def create_mcp_server(auth=None) -> FastMCP:
    """Create the FastMCP server with the three read-only tools."""
    mcp = FastMCP(name="AVB Champro", instructions=INSTRUCTIONS, auth=auth)
    mcp.tool()(tools.champro_product_info)
    mcp.tool()(tools.champro_inventory)
    mcp.tool()(tools.champro_order_status)
    return mcp
