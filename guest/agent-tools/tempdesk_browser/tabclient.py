"""Navigate and evaluate in one tab over CDP.

Navigation with its own commit tracking, the ready/load/settle wait, the main document's status and Retry-After,
script evaluation, and dismissal of JavaScript dialogs (an open dialog stops every script).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from types import SimpleNamespace

from tempdesk_browser import isolated

log = logging.getLogger(__name__)

LOAD_WAIT_S = 5.0
SETTLE_S = 0.5
READY_POLL_S = 0.2
SCRIPT_TIMEOUT_S = float(os.getenv("READ_PAGE_SCRIPT_TIMEOUT_S", "15"))
_READY_JS = "location.href === 'about:blank' ? 'blank' : document.readyState"


def answer(text: str, error: bool = False) -> SimpleNamespace:
    """A tool answer in the shape of an MCP client result: `.content[i].text`, `.is_error`."""
    return SimpleNamespace(content=[SimpleNamespace(text=text)], is_error=error)


class TabClient:
    """`browser_navigate` and `browser_evaluate` in one nodriver tab."""

    def __init__(self, tab, extra_headers: dict | None = None, referrer: str = "") -> None:
        self.tab = tab
        self.extra_headers = extra_headers or {}
        self.referrer = referrer
        self._enabled = False
        self._own = None
        self._commits: list[str] = []
        self._main_frame = ""
        self._responses: dict[str, tuple[int, str, str]] = {}
        self.seen_url = ""
        self.retry_after = ""
        self.response_status = 0
        self.content_type = ""

    async def call_tool(self, tool: str, arguments: dict, raise_on_error: bool = False):
        timeout = float(arguments.get("timeout") or SCRIPT_TIMEOUT_S)
        try:
            await self._enable()
            if tool == "browser_navigate":
                error = await self._navigate(str(arguments["url"]))
                return answer(error, error=True) if error else answer("")
            if tool == "browser_evaluate":
                return await asyncio.wait_for(self._evaluate(str(arguments["function"])), timeout=timeout)
        except asyncio.TimeoutError:
            return answer(f"{tool} did not finish within {timeout:g}s", error=True)
        except Exception as exc:  # noqa: BLE001 - CDP raises a protocol error per failure
            return answer(f"{tool} failed: {exc}", error=True)
        return answer(f"{tool} is not available in a reader tab", error=True)

    async def _enable(self) -> None:
        if self._enabled:
            return
        from nodriver import cdp

        self.tab.add_handler(cdp.network.ResponseReceived, self._on_response)
        await self.tab.send(cdp.network.enable())
        if self.extra_headers:
            await self.tab.send(cdp.network.set_extra_http_headers(
                headers=cdp.network.Headers(self.extra_headers)))
        self.tab.add_handler(cdp.page.FrameNavigated, self._on_navigated)
        self.tab.add_handler(cdp.page.JavascriptDialogOpening, self._on_dialog)
        await self.tab.send(cdp.page.enable())
        self._enabled = True

    def _on_response(self, event, _tab=None) -> None:
        if str(getattr(event.type_, "value", event.type_)) != "Document":
            return
        frame = str(getattr(event, "frame_id", "") or "")
        if not frame:
            return
        headers = event.response.headers or {}
        retry = next((str(v)[:128] for k, v in headers.items() if str(k).lower() == "retry-after"), "")
        self._responses[frame] = (int(event.response.status), retry, str(event.response.mime_type or ""))
        while len(self._responses) > 16:
            del self._responses[next(iter(self._responses))]
        if frame == self._main_frame:
            self.response_status, self.retry_after, self.content_type = self._responses[frame]

    def _on_navigated(self, event, _tab=None) -> None:
        frame = event.frame
        if getattr(frame, "parent_id", None):
            return
        self._main_frame = str(frame.id_)
        self.response_status, self.retry_after, self.content_type = self._responses.get(
            self._main_frame, (0, "", ""))
        self._commits.append(str(frame.loader_id))
        self.seen_url = str(getattr(frame, "unreachable_url", None) or getattr(frame, "url", None) or "")

    @property
    def commits(self) -> int:
        return len(self._commits)

    async def _on_dialog(self, event, _tab=None) -> None:
        from nodriver import cdp

        kind = str(getattr(event.type_, "value", event.type_))
        try:
            await self.tab.send(cdp.page.handle_java_script_dialog(accept=kind in ("alert", "beforeunload")))
        except Exception:  # noqa: BLE001 - the page can have closed it first
            pass

    def document(self) -> str:
        """`ours` when this client's navigation committed."""
        return "ours" if self._own is not None and self._own in self._commits else "none"

    async def _navigate(self, url: str) -> str:
        from nodriver import cdp

        previous = (self._own, self._commits)
        self._own, self._commits = None, []
        self.seen_url = self.retry_after = self.content_type = ""
        self.response_status = 0
        self._main_frame = ""
        self._responses = {}
        kwargs = {"url": url}
        if self.referrer:
            kwargs["referrer"] = self.referrer
        _frame, loader, error_text, is_download = await self.tab.send(cdp.page.navigate(**kwargs))
        if loader is None and not error_text and not is_download:
            self._own, self._commits = previous[0], previous[1] + self._commits
        else:
            self._own = str(loader) if loader else None
        if is_download:
            return "the URL starts a download and shows no page"
        if error_text:
            return f"navigation failed: {error_text}"
        while await self.ready_state() in ("blank", "loading", ""):
            await asyncio.sleep(READY_POLL_S)
        deadline = time.monotonic() + LOAD_WAIT_S
        while time.monotonic() < deadline and await self.ready_state() != "complete":
            await asyncio.sleep(READY_POLL_S)
        await asyncio.sleep(SETTLE_S)
        return ""

    async def ready_state(self) -> str:
        try:
            remote, exception = await isolated.evaluate(self.tab, _READY_JS)
        except Exception:  # noqa: BLE001 - the context is replaced during a navigation
            return ""
        return "" if exception else str(getattr(remote, "value", "") or "")

    async def _evaluate(self, function: str):
        remote, exception = await isolated.evaluate(self.tab, f"({function})()", await_promise=True)
        if exception:
            detail = getattr(getattr(exception, "exception", None), "description", None)
            return answer(str(detail or exception.text), error=True)
        value = getattr(remote, "value", None)
        return answer(value if isinstance(value, str) else json.dumps(value))


def document_of(chat) -> str:
    check = getattr(getattr(chat, "client", None), "document", None)
    return check() if callable(check) else "ours"
