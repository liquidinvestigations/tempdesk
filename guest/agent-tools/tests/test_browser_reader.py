"""read_page against a fake tab: bot check wait, BLOCKED report, the person's hand-off,
text shaping and PDFs. No browser, no network."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
import shutil
import subprocess

import pytest

from tempdesk_browser import reader
from tempdesk_browser.reader import PageRead, ReadResult
from tempdesk_browser.tabclient import answer

URL = "https://checked.example/article"
ARTICLE = "An article about checks. " * 40
NODE = os.getenv("TEMPDESK_NODE") or shutil.which("node")


def _probe(check: bool, title: str = "Example", url: str = URL, type_: str = "text/html") -> dict:
    return {"text": "dom" if check else "", "check": check, "url": url, "title": title,
            "type": type_, "status": 200}


class FakeClient:
    """Answers the two sidecar-shaped calls the reader makes: navigate and evaluate."""

    def __init__(self, tab) -> None:
        self.tab = tab
        self.response_status = 200
        self.retry_after = ""

    def document(self) -> str:
        return "ours"

    async def call_tool(self, tool, arguments, raise_on_error=False):
        self.tab.calls.append(tool)
        if tool == "browser_navigate":
            self.tab.url = arguments["url"]
            return answer("")
        if arguments["function"] == reader._CHECK_JS:
            self.tab.probes += 1
            return answer(json.dumps(json.dumps(_probe(self.tab.checking(), self.tab.title(), self.tab.url))))
        return answer(json.dumps(json.dumps({"title": "Article", "url": self.tab.url, "text": ARTICLE, "status": 200})))


class FakeTab:
    def __init__(self, check_probes: int = 0) -> None:
        self.check_probes = check_probes  # probes that still see the check
        self.probes = 0
        self.calls: list[str] = []
        self.url = "about:blank"
        self.closed = False
        self.front = 0

    def checking(self) -> bool:
        return self.probes <= self.check_probes

    def title(self) -> str:
        return "Just a moment..." if self.checking() else "Article"

    async def bring_to_front(self):
        self.front += 1


class FakeBrowser:
    def __init__(self, tab: FakeTab) -> None:
        self.tab = tab
        self.busy = 0
        self.touched = 0

    @contextlib.asynccontextmanager
    async def _slot(self):
        yield

    def slot(self):
        return self._slot()

    async def new_tab(self):
        return self.tab

    async def close_tab(self, tab):
        tab.closed = True

    def touch(self):
        self.touched += 1


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setenv("TEMPDESK_SKIP_DNS_CHECK", "1")
    monkeypatch.setattr(reader, "TabClient", FakeClient)
    monkeypatch.setattr(reader, "HOST_INTERVAL_S", 0)
    monkeypatch.setattr(reader, "BOT_CHECK_POLL_S", 0.01)
    monkeypatch.setattr(reader, "BOT_CHECK_WAIT_S", 0.3)
    monkeypatch.setattr(reader, "TURNSTILE_FIRST_S", 0)
    monkeypatch.setattr(reader, "TURNSTILE_GAP_S", 0)

    async def no_widget(tab):
        return False
    monkeypatch.setattr(reader.turnstile, "click", no_widget)
    monkeypatch.setattr(reader, "_LAST_HOST_VISIT", {})
    monkeypatch.setattr(reader, "_KEPT", {})
    real_sleep = asyncio.sleep
    monkeypatch.setattr(reader.asyncio, "sleep", lambda s: real_sleep(min(s, 0.01)))


async def test_a_page_without_a_check_costs_one_probe():
    tab = FakeTab(check_probes=0)
    result = await reader.read(FakeBrowser(tab), [URL])
    page = result.pages[0]
    assert not page.error and page.text.startswith("An article")
    assert tab.probes == 1 and tab.closed
    assert "An article about checks." in reader.render(result)


async def test_a_check_that_clears_is_read():
    tab = FakeTab(check_probes=3)
    page = (await reader.read(FakeBrowser(tab), [URL])).pages[0]
    assert not page.blocked and page.text.startswith("An article")


async def test_a_check_that_stays_is_blocked_and_closed():
    tab = FakeTab(check_probes=10 ** 6)
    result = await reader.read(FakeBrowser(tab), [URL])
    page = result.pages[0]
    assert page.blocked and not page.text and tab.closed and page.clicks == 0
    text = reader.render(result)
    assert reader.BOT_CHECK_LABEL in text and "Firefox ESR" in text
    assert "person" not in text.lower()


async def test_a_turnstile_checkbox_is_clicked_at_most_twice(monkeypatch):
    tab = FakeTab(check_probes=10 ** 6)
    clicked = []

    async def click(t):
        clicked.append(t)
        return True
    monkeypatch.setattr(reader.turnstile, "click", click)
    result = await reader.read(FakeBrowser(tab), [URL])
    page = result.pages[0]
    assert page.blocked and page.clicks == 2 and clicked == [tab, tab]
    assert "after 2 click(s)" in reader.render(result)


async def test_a_click_that_clears_the_check_is_read(monkeypatch):
    tab = FakeTab(check_probes=10 ** 6)

    async def click(t):
        t.check_probes = t.probes  # the next probe sees the page
        return True
    monkeypatch.setattr(reader.turnstile, "click", click)
    page = (await reader.read(FakeBrowser(tab), [URL])).pages[0]
    assert not page.blocked and page.clicks == 1 and page.text.startswith("An article")


async def test_refused_urls_are_not_navigated():
    tab = FakeTab()
    result = await reader.read(FakeBrowser(tab), ["http://127.0.0.1/admin", "file:///etc/passwd"])
    assert all(p.error.startswith("refused") for p in result.pages) and tab.calls == []


async def test_find_and_offset_reuse_the_kept_text():
    tab = FakeTab()
    browser = FakeBrowser(tab)
    await reader.read(browser, [URL])
    calls = len(tab.calls)
    page = (await reader.read(browser, [URL], find="checks")).pages[0]
    assert len(tab.calls) == calls and page.total_matches == 40


def test_plan_dedupes_and_caps():
    urls = [f"https://e{i}.example/" for i in range(8)] + ["https://e0.example/"]
    to_read, repeats, over, note = reader.plan(urls)
    assert len(to_read) == reader.MAX_URLS and len(over) == 2 and repeats and note


def test_fit_keeps_the_result_under_the_ceiling():
    result = ReadResult(pages=[PageRead(url=f"https://e{i}.example/", title="t", full_text="word " * 20000,
                                        text="word " * 20000, full_chars=100000) for i in range(3)])
    reader.fit(result, 12000)
    assert len(reader.render(result).encode()) < 14000


def test_pdf_text():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(300, 200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 100 Td (Retry-After header) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    data = io.BytesIO()
    writer.write(data)
    title, text, error, extent = reader.pdf_text(data.getvalue())
    assert "Retry-After header" in text and not error
    assert extent == {"pages": 1, "first": 1, "last": 1}
    assert reader.pdf_text(data.getvalue(), page_start=3)[2].startswith("the PDF has 1 pages")
    blank = PdfWriter()
    blank.add_blank_page(100, 100)
    data = io.BytesIO()
    blank.write(data)
    assert reader.pdf_text(data.getvalue())[2] == "the PDF has no text layer"


@pytest.mark.skipif(not NODE, reason="node is not installed")
@pytest.mark.parametrize("title, body, dom, blocked", [
    ("Just a moment...", "Performing security verification", False, True),
    ("Example", "Verify you are human by completing the action below.", False, True),
    ("Example", "Ordinary text.", True, True),
    ("How Cloudflare checks work", "An article. " * 600, False, False),
])
def test_the_probe_detects_check_pages(title, body, dom, blocked):
    page = json.dumps({"title": title, "contentType": "text/html", "body": {"innerText": body}})
    script = (f"global.document = {page}; document.querySelector = () => {json.dumps(dom)}; "
              f"global.location = {{href: {json.dumps(URL)}}}; console.log(({reader._CHECK_JS})());")
    out = subprocess.run([NODE, "-e", script], check=True, capture_output=True, text=True).stdout
    assert json.loads(out)["check"] is blocked
