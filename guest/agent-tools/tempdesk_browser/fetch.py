"""`render_fetch`: GET a URL in a tab of the agent browser and return its DOM.

An in-process coroutine (no HTTP route, no bearer token): the metasearch package calls it for sources that
need a real browser (Google). The browser sends its own user agent and client hints; of the
caller's headers only Accept-Language is sent and Referer becomes the navigation referrer
(a second user agent that disagrees with the client hints marks the request as a script).
The answer is `document.documentElement.outerHTML` of the last main document, after the main
frame had no new document for DOM_QUIET_S (Google answers the first search of a new browser
with a page whose script loads the same search again).
"""

from __future__ import annotations

import asyncio
import time

from tempdesk_browser.tabclient import TabClient
from tempdesk_browser.urlcheck import UrlNotAllowed, check_url

DOM_QUIET_S = 1.0
MAX_TIMEOUT_S = 60.0
MAX_HTML_CHARS = 8 * 1024 * 1024


def _passed_headers(headers: dict | None) -> tuple[dict[str, str], str]:
    sent: dict[str, str] = {}
    referrer = ""
    for name, value in (headers or {}).items():
        key = str(name).strip().lower()
        if key == "accept-language":
            sent["Accept-Language"] = str(value)
        elif key == "referer":
            referrer = str(value)
    return sent, referrer


async def render_fetch(url: str, headers: dict | None = None, timeout_s: float = 25.0) -> dict:
    """`{"status", "final_url", "html", "error"}` for `url`. Never raises except on cancellation.
    `error` is empty when a document was read; `status` is the main document's HTTP status."""
    from tempdesk_browser.browser import BROWSER

    timeout_s = min(max(1.0, float(timeout_s)), MAX_TIMEOUT_S)
    try:
        await asyncio.to_thread(check_url, url)
    except UrlNotAllowed as exc:
        return {"status": 0, "final_url": url, "html": "", "error": f"refused: {exc}"}
    sent, referrer = _passed_headers(headers)
    try:
        return await asyncio.wait_for(_fetch(BROWSER, url, sent, referrer, timeout_s), timeout_s + 5)
    except asyncio.TimeoutError:
        return {"status": 0, "final_url": url, "html": "", "error": f"no answer within {timeout_s:g} s"}
    except Exception as exc:  # noqa: BLE001 - the caller wants a result, not a traceback
        return {"status": 0, "final_url": url, "html": "", "error": f"browser error: {exc}"}


async def _fetch(browser, url: str, sent: dict, referrer: str, timeout_s: float) -> dict:
    from nodriver import cdp

    deadline = time.monotonic() + timeout_s
    async with browser.slot():
        tab = await browser.new_tab()
        try:
            client = TabClient(tab, extra_headers=sent, referrer=referrer)
            answer = await asyncio.wait_for(client.call_tool("browser_navigate", {"url": url}),
                                            max(1.0, deadline - time.monotonic()))
            nav_error = answer.content[0].text if answer.is_error else ""
            # Wait until no new main document committed for DOM_QUIET_S and the load ended.
            seen = client.commits
            quiet_since = time.monotonic()
            while time.monotonic() < deadline:
                await asyncio.sleep(0.2)
                if client.commits != seen:
                    seen, quiet_since = client.commits, time.monotonic()
                    continue
                if time.monotonic() - quiet_since >= DOM_QUIET_S and await client.ready_state() == "complete":
                    break
            remote, exception = await tab.send(cdp.runtime.evaluate(
                expression="JSON.stringify({u: location.href, h: document.documentElement ? document.documentElement.outerHTML : ''})",
                return_by_value=True))
            if exception:
                return {"status": client.response_status, "final_url": url, "html": "",
                        "error": nav_error or "the document could not be read"}
            import json
            value = json.loads(getattr(remote, "value", "") or "{}")
            html = str(value.get("h") or "")[:MAX_HTML_CHARS]
            return {"status": client.response_status, "final_url": str(value.get("u") or url),
                    "html": html, "error": "" if html else (nav_error or "empty document")}
        finally:
            await browser.close_tab(tab)
