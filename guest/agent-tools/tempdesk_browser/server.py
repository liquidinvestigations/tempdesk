"""`tempdesk-browser-mcp`: the agent browser (and metasearch) as one MCP server over stdio.

The agent app starts this at desk start, so it is in the warm snapshot: imports stay light and
nothing starts until a tool is called. Tools:

* `read_page` (reader.py), `agent_browser_status`, `agent_browser_close`;
* the interactive tools of @playwright/mcp (pinned, attached to the same Brave over CDP),
  forwarded with their own schemas (playwright_tools.json, captured from 0.0.87 on Patchright);
* `web_search` and friends from `tempdesk_metasearch`, when that package is installed; it gets
  `render_fetch` (fetch.py) for sources that need a real browser.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import warnings
from importlib import resources
from typing import Any

warnings.filterwarnings("ignore", category=DeprecationWarning)
try:  # authlib (imported by fastmcp) turns its own warnings on at import; turn them off after it
    import authlib.deprecate  # noqa: F401
except ImportError:
    pass
warnings.filterwarnings("ignore", module="authlib")
warnings.filterwarnings("ignore", message=r".* is deprecated, please use ")
os.environ.setdefault("FASTMCP_SHOW_CLI_BANNER", "false")
os.environ.setdefault("FASTMCP_LOG_LEVEL", "WARNING")

from fastmcp import FastMCP  # noqa: E402
from fastmcp.tools.tool import Tool, ToolResult  # noqa: E402
from mcp.types import TextContent  # noqa: E402

log = logging.getLogger("tempdesk_browser")

INSTRUCTIONS = (
    "The agent browser: a Brave window of its own on the desk's screen, which the person can see. "
    "read_page reads up to 6 URLs as Markdown (PDFs too); it clicks a Cloudflare checkbox itself, and a "
    "page that stays on a bot check comes back BLOCKED with the other ways to its text. "
    "The browser_* tools act on the same browser (navigate, snapshot, click, type, screenshot). "
    "web_search searches several engines at once when available. The browser closes itself after 15 "
    "idle minutes and starts again on the next call."
)

mcp = FastMCP("tempdesk-browser", instructions=INSTRUCTIONS)


def _browser():
    from tempdesk_browser.browser import BROWSER
    return BROWSER


@mcp.tool
async def read_page(urls: list[str] | str, goal: str = "", find: str = "", offset: int = 0,
                    version: str = "", page_start: int = 1, links: bool = True) -> str:
    """Read up to 6 web pages or PDFs in the agent browser and return their text as Markdown.

    urls: http(s) addresses. goal: what you are looking for (recorded). find: return only the
    passages around this literal text (case-insensitive) from `offset` on. offset/version: continue
    a long page from the character offset that the previous result named, with its version.
    page_start: first page of a PDF window (50 pages per read). links: keep links in the text.
    A Cloudflare checkbox is clicked with the desk's pointer; a page that stays on a bot check
    (Cloudflare, Anubis, a CAPTCHA) for 45 s is reported as BLOCKED, with the other ways to its text.
    """
    from tempdesk_browser import reader

    browser = _browser()
    browser.busy += 1
    try:
        result = await reader.read(browser, urls, goal=goal, offset=max(0, int(offset or 0)),
                                   find=find or "", version=(version or "").strip(),
                                   links=links is not False, page_start=max(1, int(page_start or 1)))
        return reader.render(result)
    finally:
        browser.busy -= 1


@mcp.tool
async def agent_browser_status() -> str:
    """Whether the agent browser runs, and its tabs."""
    browser = _browser()
    info = browser.describe()
    if browser.alive():
        info["tabs"] = [getattr(getattr(t, "target", None), "url", "") for t in await browser.page_tabs()]
    return json.dumps(info, indent=1)


@mcp.tool
async def agent_browser_close() -> str:
    """Close the agent browser now (it frees about 0.6 GiB of RAM). It starts again on the next call."""
    await _browser().stop()
    return "The agent browser is closed."


class ForwardedTool(Tool):
    """A tool of @playwright/mcp, declared with its own schema and forwarded on call."""

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        from tempdesk_browser.urlcheck import UrlNotAllowed, check_tool_arguments

        browser = _browser()
        try:
            check_tool_arguments(self.name, arguments)
        except UrlNotAllowed as exc:
            return ToolResult(content=[TextContent(type="text", text=f"refused: {exc}")])
        browser.busy += 1
        try:
            for attempt in (1, 2):
                try:
                    client = await browser.sidecar_client()
                    result = await client.call_tool_mcp(self.name, arguments)
                    break
                except Exception as exc:  # noqa: BLE001 - a dead sidecar or browser
                    log.warning("%s failed (%s); restarting the sidecar", self.name, exc)
                    await browser._stop_sidecar()
                    if attempt == 2:
                        return ToolResult(content=[TextContent(type="text", text=f"{self.name} failed: {exc}")])
            if self.name in ("browser_navigate", "browser_tabs"):
                await browser.enforce_tab_cap()
            return ToolResult(content=list(result.content or []))
        finally:
            browser.busy -= 1
            browser.touch()


def _forwarded_tools() -> list[ForwardedTool]:
    schemas = json.loads(resources.files("tempdesk_browser").joinpath("playwright_tools.json").read_text())
    tools = []
    for spec in schemas:
        tools.append(ForwardedTool(
            name=spec["name"],
            description=(spec.get("description") or "") + " (Acts on the agent browser window.)",
            parameters=spec.get("inputSchema") or {"type": "object", "properties": {}},
            annotations=spec.get("annotations"),
        ))
    return tools


for _tool in _forwarded_tools():
    mcp.add_tool(_tool)


def _register_metasearch() -> None:
    try:
        import tempdesk_metasearch
    except ImportError:
        return
    from tempdesk_browser.fetch import render_fetch

    try:
        tempdesk_metasearch.register(mcp, render_fetch)
    except Exception:  # noqa: BLE001 - search must not take the browser tools down
        log.exception("tempdesk_metasearch.register failed")


_register_metasearch()


def _exit_on_signal(signum, _frame) -> None:
    raise SystemExit(128 + signum)  # runs atexit, which stops the browser's process group


def main() -> None:
    import signal

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, _exit_on_signal)
    logging.basicConfig(level=os.getenv("TEMPDESK_BROWSER_LOG", "WARNING"), stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    mcp.run(show_banner=False)


if __name__ == "__main__":
    main()
