"""The MCP surface: tool list, forwarded schemas, refusals before the browser starts."""

from __future__ import annotations

import json
import subprocess
import sys

from fastmcp import Client

from tempdesk_browser import server

FORWARDED = {"browser_navigate", "browser_snapshot", "browser_click", "browser_type",
             "browser_select_option", "browser_press_key", "browser_take_screenshot",
             "browser_network_requests", "browser_tabs"}
OWN = {"read_page", "agent_browser_status", "agent_browser_close"}


async def test_the_tool_list():
    async with Client(server.mcp) as client:
        tools = {t.name: t for t in await client.list_tools()}
    assert OWN | FORWARDED <= set(tools)
    assert "target" in tools["browser_click"].inputSchema["properties"]
    assert "urls" in tools["read_page"].inputSchema["properties"]


async def test_forwarded_navigation_to_loopback_is_refused_without_a_browser():
    async with Client(server.mcp) as client:
        result = await client.call_tool_mcp("browser_navigate", {"url": "http://127.0.0.1:9222/json"})
    assert result.content[0].text.startswith("refused")
    from tempdesk_browser.browser import BROWSER
    assert not BROWSER.alive()


async def test_status_without_a_browser():
    async with Client(server.mcp) as client:
        result = await client.call_tool_mcp("agent_browser_status", {})
    assert json.loads(result.content[0].text)["running"] is False


def test_importing_the_server_stays_light():
    code = ("import sys, tempdesk_browser.server as s; "
            "print(int(any(m in sys.modules for m in ('nodriver', 'pypdf', 'tempdesk_browser.browser'))))")
    out = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True).stdout
    assert out.strip() == "0"
