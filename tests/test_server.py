"""The team server exposes exactly the three read-only tools. No order tools, ever."""

from champro_mcp.server import create_mcp_server

EXPECTED_TOOLS = {"champro_product_info", "champro_inventory", "champro_order_status"}


async def _tool_names():
    mcp = create_mcp_server()
    return {t.name for t in await mcp.list_tools()}


async def test_exactly_the_three_read_tools():
    assert await _tool_names() == EXPECTED_TOOLS


async def test_no_order_placing_tool():
    names = await _tool_names()
    assert not any("sandbox" in n or "place" in n or "order_create" in n for n in names)


def test_instructions_say_read_only():
    assert "READ-ONLY" in create_mcp_server().instructions
