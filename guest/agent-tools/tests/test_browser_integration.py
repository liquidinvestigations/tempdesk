"""One run against a real Brave, offline: a local fixture site on 127.0.0.1.

Skipped unless TEMPDESK_BROWSER_INTEGRATION=1, TEMPDESK_BRAVE points at a Brave binary and
DISPLAY is set (a desk, or an Xvfb display). The sidecar part also needs PLAYWRIGHT_MCP_CLI
and TEMPDESK_NODE. The bot check is a fixture page with the markup of a challenge page; no
real challenge site is contacted. The loopback filters (urlcheck, PAC, blocked origins) are
replaced for this test only, since the fixture lives on 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import base64
import io
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

BRAVE = os.getenv("TEMPDESK_BRAVE", "")
pytestmark = pytest.mark.skipif(
    os.getenv("TEMPDESK_BROWSER_INTEGRATION") != "1" or not os.access(BRAVE, os.X_OK) or not os.getenv("DISPLAY"),
    reason="set TEMPDESK_BROWSER_INTEGRATION=1, TEMPDESK_BRAVE and DISPLAY to run the real browser test")

ARTICLE = ("<!doctype html><title>Fixture article</title><main><h1>Fixture article</h1>"
           "<p>The fixture paragraph says marmalade-4711.</p>"
           "<p><a href='/second'>Second page</a></p></main>")
SECOND = "<!doctype html><title>Second page</title><main><h1>Second page</h1><p>Arrived.</p></main>"
CHALLENGE = ("<!doctype html><title>Just a moment...</title><body><div id='challenge-form'>"
             "<p>Performing security verification</p></div><script>"
             "setInterval(async () => { const r = await fetch('/state'); if ((await r.text()) === 'solved') location.reload(); }, 300);"
             "</script></body>")
SOLVED = "<!doctype html><title>Protected article</title><main><p>Behind the check: quince-2024.</p></main>"


def _pdf() -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(300, 200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 100 Td (PDF fixture text pomegranate) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class Site:
    def __init__(self) -> None:
        self.solved = False
        pdf = _pdf()
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split("?")[0]
                body, kind, status = {
                    "/article": (ARTICLE, "text/html", 200),
                    "/second": (SECOND, "text/html", 200),
                    "/doc.pdf": (pdf, "application/pdf", 200),
                    "/state": ("solved" if site.solved else "pending", "text/plain", 200),
                    "/challenge": (SOLVED if site.solved else CHALLENGE, "text/html", 200 if site.solved else 403),
                }.get(path, ("not found", "text/plain", 404))
                data = body if isinstance(body, bytes) else body.encode()
                self.send_response(status)
                self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text") else ""))
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def site():
    s = Site()
    yield s
    s.server.shutdown()


async def test_real_browser_offline(site, monkeypatch, tmp_path):
    from fastmcp import Client

    from tempdesk_browser import browser as browser_mod, fetch, netfilter, reader, server, urlcheck

    allow_all = "function FindProxyForURL(url, host) { return 'DIRECT'; }"
    monkeypatch.setattr(netfilter, "pac_data_url",
                        lambda: "data:application/x-ns-proxy-autoconfig;base64," + base64.b64encode(allow_all.encode()).decode())
    monkeypatch.setattr(netfilter, "blocked_origins", lambda: "http://192.0.2.1:*")
    monkeypatch.setattr(reader, "check_url", lambda url: url)
    monkeypatch.setattr(fetch, "check_url", lambda url: url)
    monkeypatch.setattr(urlcheck, "check_tool_arguments", lambda name, arguments: None)
    monkeypatch.setattr(browser_mod, "BRAVE", BRAVE)
    monkeypatch.setattr(browser_mod, "PROFILE_DIR", str(tmp_path / "profile"))
    monkeypatch.setattr(browser_mod, "PID_FILE", str(tmp_path / "profile.pid"))
    monkeypatch.setattr(reader, "BOT_CHECK_WAIT_S", 3)
    monkeypatch.setattr(reader, "HOST_INTERVAL_S", 0)
    monkeypatch.setattr(reader, "_KEPT", {})
    browser = browser_mod.BROWSER
    try:
        # read_page: an HTML page and a PDF in one call
        result = await reader.read(browser, [f"{site.base}/article", f"{site.base}/doc.pdf"])
        text = reader.render(result)
        assert "marmalade-4711" in text, text
        assert "pomegranate" in text, text
        assert browser.alive()

        # a page that stays on its check: BLOCKED, its tab closed (no Turnstile widget to click)
        result = await reader.read(browser, [f"{site.base}/challenge"])
        page = result.pages[0]
        assert page.blocked and page.clicks == 0, reader.render(result)
        site.solved = True
        text = reader.render(await reader.read(browser, [f"{site.base}/challenge"]))
        assert "quince-2024" in text, text

        # render_fetch, as metasearch uses it
        fetched = await fetch.render_fetch(f"{site.base}/article", {"Accept-Language": "en", "X-Ignored": "1"})
        assert fetched["status"] == 200 and not fetched["error"] and "marmalade-4711" in fetched["html"]

        # the interactive tools through the Playwright MCP sidecar
        if os.path.exists(browser_mod.PLAYWRIGHT_MCP) and os.access(browser_mod.NODE, os.X_OK):
            async with Client(server.mcp) as client:
                nav = await client.call_tool_mcp("browser_navigate", {"url": f"{site.base}/article"})
                assert "Fixture article" in nav.content[0].text
                snap = (await client.call_tool_mcp("browser_snapshot", {})).content[0].text
                ref = re.search(r'link "Second page" \[ref=(\w+)\]', snap).group(1)
                click = await client.call_tool_mcp("browser_click", {"element": "Second page", "target": ref})
                assert "Second page" in click.content[0].text, click.content[0].text
                tabs = await client.call_tool_mcp("browser_tabs", {"action": "list"})
                assert "/second" in tabs.content[0].text
                assert len(await browser.page_tabs()) <= browser_mod.MAX_TABS
    finally:
        pid = browser.proc.pid if browser.proc else None
        await browser.stop()
    assert not browser.alive()
    if pid:
        with pytest.raises(ProcessLookupError):
            os.killpg(pid, 0)
