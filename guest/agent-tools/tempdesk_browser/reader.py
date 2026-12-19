"""`read_page`: open up to six URLs in the agent browser, return their text as Markdown.

Planning, goal focus, text versions, offset/find continuations, byte budget, PDF windows and
a bot-check probe, and:

* one attempt per URL in a fresh tab of the agent browser (private desks are already on Tor
  at the network level);
* a bot check gets READ_PAGE_BOT_CHECK_WAIT_S (default 45 s) to clear: Anubis proof-of-work
  pages solve themselves in a real browser, and a Cloudflare Turnstile checkbox is clicked with
  the desk's real pointer (turnstile.py), at most TURNSTILE_CLICKS times;
* a page still on a check is reported as blocked, its tab closed, with the other ways to the
  text: later on another Tor exit, an archive, an onion address, Firefox ESR by computer use.
  Nothing asks the person; image CAPTCHAs are not solved.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from types import SimpleNamespace
from urllib.parse import urlsplit

from tempdesk_browser import batching, turnstile
from tempdesk_browser.markdown_walker import extract_script
from tempdesk_browser.tabclient import TabClient, document_of as _document
from tempdesk_browser.urlcheck import UrlNotAllowed, check_url

log = logging.getLogger(__name__)

#: The UTF-8 byte ceiling of one read_page result (all pages together).
DEFAULT_PAGE_BYTES = int(os.getenv("READ_PAGE_MAX_BYTES", "32000"))
KEEP_SECONDS = 1800
FIND_CONTEXT_CHARS = 200
FIND_MAX_CHARS = 200
MAX_URLS = int(os.getenv("READ_PAGE_MAX_URLS", "6"))
NAVIGATE_TIMEOUT_MS = int(os.getenv("READ_PAGE_NAVIGATE_TIMEOUT_MS", "40000"))
CALL_TIMEOUT_S = float(os.getenv("READ_PAGE_CALL_TIMEOUT_S", "240"))
BOT_CHECK_WAIT_S = float(os.getenv("READ_PAGE_BOT_CHECK_WAIT_S", "45"))
#: Turnstile checkbox clicks per page, the first after TURNSTILE_FIRST_S, then every TURNSTILE_GAP_S.
TURNSTILE_CLICKS = int(os.getenv("READ_PAGE_TURNSTILE_CLICKS", "2"))
TURNSTILE_FIRST_S = 3.0
#: After a check clears, how long the page behind it may take to load before it is read.
AFTER_CHECK_LOAD_S = 15.0
TURNSTILE_GAP_S = 15.0
BOT_CHECK_POLL_S = 0.5
BOT_CHECK_LABEL = "BLOCKED BY A BOT CHECK"
BOT_CHECK_ERROR = "blocked by a bot check"
PDF_MAX_BYTES = int(os.getenv("READ_PAGE_PDF_MAX_BYTES", str(32 * 1024 * 1024)))
PDF_MAX_PAGES = 50
PDF_SLICE_BYTES = 1024 * 1024
#: Seconds between two navigations to the same host (in-process pacing).
HOST_INTERVAL_S = float(os.getenv("OUTBOUND_INTERVAL_SECONDS", "3"))

BLOCKED_HINT = (
    "Do not use this page as a source. Other ways to its text, in this order: an archived copy "
    "(osint_wayback, skill osint-archives); the site's onion address or another mirror (skill osint-tor); "
    "read_page again in about 10 minutes, when Tor has moved to another exit; open the page in Firefox ESR "
    "with computer use and click the check there; another source with the same facts."
)


@dataclass
class PageRead:
    """One URL's outcome. `text` is empty when `error` is set."""

    url: str
    outcome: str = "content"
    status: int = 0
    retry_after_s: float = 0
    challenge_signal: bool = False
    pdf_data: bytes | None = None
    title: str = ""
    final_url: str = ""
    text: str = ""
    full_chars: int = 0
    offset: int = 0
    full_text: str = ""
    error: str = ""
    truncated: bool = False
    links: bool = True
    blocked: bool = False
    clicks: int = 0
    note: str = ""
    version: str = ""
    find: str = ""
    matches: list[tuple[int, int, int]] = field(default_factory=list)
    total_matches: int = 0
    matches_after: int = 0
    shown_matches: int = 0
    next_offset: int | None = None
    page_start: int = 1
    extent: dict = field(default_factory=dict)


@dataclass
class ReadResult:
    pages: list[PageRead] = field(default_factory=list)
    note: str = ""


#: Detects a bot check page. Runs in the page and returns a JSON string
#: `{text, check, url, title, type, status}`, where `text` names the signal that matched and
#: `type` is the document's content type.
_CHECK_JS = """
() => {
  const t = (document.title || '').toLowerCase();
  const b = ((document.body && document.body.innerText) || '').slice(0, 4000).toLowerCase();
  // Ordinary pages can contain precursor scripts after a successful verification.
  const dom = !!document.querySelector('#challenge-form, #challenge-running, #challenge-stage, '
    + 'script[src*="/cdn-cgi/challenge-platform/"][src*="/orchestrate/"]');
  const titles = ['just a moment', 'attention required', 'checking your browser', 'please wait', 'ddos-guard', 'access denied'];
  const phrases = ['performing security verification', 'verify you are human', 'checking your browser',
                   'verify that you are human', 'confirm that you are human',
                   'enable javascript and cookies to continue', 'verifies you are not a bot'];
  // Myra uses a separate title and human verification text in both languages.
  const myra = ['security check', 'sicherheitsüberprüfung'].includes(t.trim())
    && (b.includes('myra') || b.includes('unusual traffic') || b.includes('mensch'));
  const verification = t.trim() === 'security verification'
    && b.includes('verification could not be completed');
  const blockPhrases = ['prove your humanity', 'blocked by network security', "you\'ve been blocked",
    'you have been blocked', 'unusual traffic from your computer network',
    'are you a robot', 'complete the security check', 'access to this page has been denied',
    'request blocked', 'please verify you are a human'];
  const blocked = ((document.body && document.body.innerText) || '').length < 5000
    ? blockPhrases.find(x => t.includes(x) || b.includes(x)) : '';
  const hit = dom ? 'dom' : (myra ? 'security check' :
    (verification ? 'security verification' :
      (blocked || titles.find(x => t.includes(x)) || phrases.find(x => b.includes(x)) || '')));
  return JSON.stringify({ text: hit, check: !!hit, url: location.href, title: document.title || '',
                          type: document.contentType || '',
                          status: Number(globalThis.performance?.getEntriesByType?.('navigation')?.[0]?.responseStatus) || 0 });
}
"""


#: Reads one slice of the PDF the page shows. The request runs inside the page, so the
#: browser's proxy filter applies to it. The bytes stay on `window` between the slices.
_PDF_SLICE_JS = """
async () => {
  if (!window.__tdpdf) {
    const response = await fetch(location.href, { credentials: 'omit', redirect: 'error' });
    if (!response.ok || response.status !== 200) throw Error('The PDF response is incomplete.');
    window.__tdpdf = new Uint8Array(await response.arrayBuffer());
    window.__tdpdfHeaders = Object.fromEntries(response.headers.entries());
  }
  const all = window.__tdpdf;
  const part = all.subarray(START, Math.min(all.length, START + SIZE));
  let binary = '';
  for (let i = 0; i < part.length; i += 32768) {
    binary += String.fromCharCode.apply(null, part.subarray(i, i + 32768));
  }
  return JSON.stringify({ text: btoa(binary), total: all.length, url: location.href, headers: START === 0 ? window.__tdpdfHeaders : null });
}
"""


def plan(raw_urls: object) -> tuple[list[str], list[str], list[str], str]:
    """`(to_read, repeats, over_cap, note)`, everything decided before a browser is touched.

    Separated from the fetching so the whole argument-shaping contract is testable without
    a Chromium: this is where a model's malformed list, its duplicate URLs and its
    twenty-at-once call are turned into a plan and a sentence explaining it.
    """
    urls = batching.as_list(raw_urls)
    kept, repeats = batching.dedupe(urls, casefold=False)
    over_cap = kept[MAX_URLS:]
    to_read = kept[:MAX_URLS]

    note = batching.corrective_note(
        batching.repeats_note(repeats, "URL"),
        (
            f"{len(over_cap)} URLs beyond the {MAX_URLS}-per-call limit were not read: "
            f"{', '.join(over_cap)}. Read the most promising ones first, then call again."
            if over_cap
            else ""
        ),
    )
    for url in to_read:
        try:
            parsed = urlsplit(url)
        except ValueError:
            continue
        if parsed.hostname == "gitlab.com" and "/-/blob/" in parsed.path:
            raw_url = parsed._replace(path=parsed.path.replace("/-/blob/", "/-/raw/", 1)).geturl()
            note = batching.corrective_note(
                note,
                f"{url} is a file viewer. Its text can omit the file. "
                f"Read the file at {raw_url}. Use find to search its text.",
            )
    return to_read, repeats, over_cap, note


def focus(text: str, goal: str, limit: int) -> tuple[str, bool]:
    """Reduce `text` to `limit` characters, keeping the part that answers `goal`.

    With no goal this is a plain head truncation, which is the right default: a page's
    opening is its summary far more often than not. With a goal, paragraphs carrying the
    goal's words are kept first and the rest fills what is left, so a term appearing
    forty thousand characters down a reference page survives a budget that would otherwise
    have cut at the table of contents.

    No model is consulted. See the module docstring.
    """
    if len(text) <= limit:
        return (text, False)

    terms = {w for w in goal.casefold().split() if len(w) > 3}
    if not terms:
        return batching.truncate(text, limit)

    paragraphs = [p for p in text.split("\n\n") if p.strip()]
    scored = [
        (sum(1 for t in terms if t in p.casefold()), i, p) for i, p in enumerate(paragraphs)
    ]
    chosen: list[tuple[int, str]] = []
    used = 0
    for score, index, para in sorted(scored, key=lambda s: (-s[0], s[1])):
        if score == 0 and used > 0:
            break
        if used + len(para) + 2 > limit:
            continue
        chosen.append((index, para))
        used += len(para) + 2
    if not chosen:
        return batching.truncate(text, limit)

    kept = "\n\n".join(p for _, p in sorted(chosen))
    remaining = limit - len(kept)
    if remaining > batching.MIN_ITEM_CHARS:
        picked = {i for i, _ in chosen}
        filler = "\n\n".join(p for i, p in enumerate(paragraphs) if i not in picked)
        extra, _ = batching.truncate(filler, remaining - 2)
        if extra:
            kept = f"{kept}\n\n{extra}"
    return (kept, True)


#: The format of a PDF capture whose version hashes its text with its extent. A capture
#: without the field (a web page) has a version that hashes its text alone.
CAPTURE_FORMAT = 2


def capture_extent(extent: dict | None) -> dict:
    """The normalized extent of a PDF read: the page count and the first and last extracted
    page, as integers. Empty for a read without an extent."""
    if not extent:
        return {}
    return {key: int((extent or {}).get(key) or 0) for key in ("pages", "first", "last")}


def text_version(text: str, extent: dict | None = None) -> str:
    """The version of an extracted text: the first 16 hex characters of a SHA-256. Without
    an extent (a web page), the hash of the text. With the extent of
    a PDF window, the hash of the canonical JSON of the capture format, the text and the
    extent."""
    normalized = capture_extent(extent)
    if not normalized:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    value = json.dumps({"format": CAPTURE_FORMAT, "text": text, "extent": normalized},
                       ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


#: The `read_page` arguments, with the type of each.
READ_ARGUMENTS = {"urls": list, "goal": str, "offset": int, "find": str, "links": bool,
                  "version": str, "page_start": int, "screenshot": bool}


def continuation_arguments(page: "PageRead", *, offset: int | None = None, find: str = "",
                           screenshot: bool = False, page_start: int | None = None) -> dict:
    """The `read_page` arguments that continue `page`. They keep its URL, its PDF window,
    its links mode and its version, and add the operation: `offset` for the next part or
    match, `find`, or `screenshot`. `page_start` names another PDF window, which has no
    kept version yet."""
    window = page.page_start if page_start is None else page_start
    arguments: dict = {"urls": [page.url]}
    if window > 1:
        arguments["page_start"] = window
    if not page.links:
        arguments["links"] = False
    if page.version and page_start is None:
        arguments["version"] = page.version
    if find:
        arguments["find"] = find
    if offset is not None:
        arguments["offset"] = offset
    if screenshot:
        arguments["screenshot"] = True
    for key, value in arguments.items():
        if key not in READ_ARGUMENTS or not isinstance(value, READ_ARGUMENTS[key]):
            raise ValueError(f"read_page has no argument {key} of type {type(value).__name__}")
    return arguments


def arguments_text(arguments: dict) -> str:
    """The argument object as the result prints it."""
    return json.dumps(arguments, ensure_ascii=False, separators=(", ", ": "))


def _positive_int(value: object, default: int) -> int:
    """`value` as an integer of 1 or more, else `default`."""
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return number if number >= 1 else default


#: A find with no match in a page of at most this many characters shows the whole text. A
#: model that read the viewer page of a large file in place of the file searched it again and
#: again, because a count of characters alone did not show which page it had read.
FIND_SHORT_PAGE_CHARS = 1_000


def extent_text(page: PageRead) -> str:
    """The sentence that names the extracted pages of a PDF read, or empty."""
    extent = page.extent or {}
    first, last, total = (int(extent.get(k) or 0) for k in ("first", "last", "pages"))
    if not first or not last:
        return ""
    if total and first == 1 and last >= total:
        return f"The text covers all {total} pages of the PDF."
    of = f" of {total}" if total else ""
    text = f"The text covers PDF pages {first} to {last}{of} only."
    if not total or last < total:
        text += (" Call read_page with "
                 f"{arguments_text(continuation_arguments(page, page_start=last + 1))} for the next pages.")
    return text


def _find_block(page: PageRead) -> str:
    """The text of a `find` result for one page."""
    literal = json.dumps(page.find, ensure_ascii=False)
    kept = f" Version {page.version}." if page.version else ""
    extent = extent_text(page)
    tail = (f"The page has {page.total_matches} matches in {page.full_chars:,} characters."
            f"{kept}{' ' + extent if extent else ''}]")
    if not page.matches_after:
        block = f"[find {literal}: no match from offset {page.offset}. {tail}"
        if 0 < page.full_chars <= FIND_SHORT_PAGE_CHARS:
            block += f"\n\nThe whole text of the page follows.\n\n{page.full_text}"
        return block
    parts = [f"[find {literal}: {page.shown_matches} of {page.matches_after} matches from "
             f"offset {page.offset} are shown. {tail}"]
    for match_start, start, end in page.matches:
        parts.append(f"[match at {match_start}, text from {start} to {end}]\n"
                     f"{page.full_text[start:end]}")
    if page.next_offset is not None:
        left = page.matches_after - page.shown_matches
        arguments = continuation_arguments(page, find=page.find, offset=page.next_offset)
        parts.append(f"[more: {left} matches from offset {page.next_offset}. Call read_page "
                     f"with {arguments_text(arguments)} for the next matches]")
    return "\n\n".join(parts)


def render(result: ReadResult) -> str:
    """The text block the model reads. One clearly delimited section per page."""
    blocks: list[str] = []
    for page in result.pages:
        head = f"## {page.title or page.url}\n{page.final_url or page.url}"
        if page.blocked:
            where = page.final_url or page.url
            cause = (f"The page stayed on its bot check for {BOT_CHECK_WAIT_S:g} s"
                     + (f" after {page.clicks} click(s) on its checkbox" if page.clicks else "")
                     if page.error == BOT_CHECK_ERROR else page.error or BOT_CHECK_ERROR)
            blocks.append(
                f"{head}\n\n{BOT_CHECK_LABEL}: {where}. {cause}. "
                "This call has no source text from this page. "
                + BLOCKED_HINT
            )
            continue
        if page.error and page.extent and page.extent.get("first"):
            # One window without text says nothing of the other pages of the PDF.
            blocks.append(
                f"{head}\n\nCOULD NOT READ: {page.error}\n[{extent_text(page)}]\n\n"
                "This call gives no text from these pages. The other pages of the PDF can "
                "have text."
            )
            continue
        if page.error:
            blocks.append(
                f"{head}\n\nCOULD NOT READ: {page.error}\n\n"
                "This call gives no text from this page. "
                "Read another source or omit this page's claims and address."
            )
            continue
        if page.find:
            blocks.append(f"{head}\n\n{_find_block(page)}")
            continue
        if page.full_chars and page.offset >= page.full_chars:
            blocks.append(
                f"{head}\n\n[offset {page.offset} is at or past the page's "
                f"{page.full_chars:,} characters]"
            )
            continue
        extent = extent_text(page)
        if extent:
            head = f"{head}\n[{extent}]"
        following = continuation_arguments(page, offset=page.offset + len(page.text))
        tail = (
            f"\n\n[cut: this call read {len(page.text):,} of the page's "
            f"{page.full_chars:,} characters. Call read_page with {arguments_text(following)} "
            "for the next part. To find a text anywhere in the page, call read_page with find]"
            if page.truncated else ""
        )
        blocks.append(f"{head}\n\n{page.text}{tail}")
    if result.note:
        blocks.append(f"NOTE: {result.note}")
    return "\n\n---\n\n".join(blocks) if blocks else "No pages were read."


def _bytes(text: str) -> int:
    return len(text.encode("utf-8"))


def _head_within(text: str, limit: int) -> str:
    """The longest start of `text` whose UTF-8 form has at most `limit` bytes."""
    if limit <= 0:
        return ""
    head = text[:limit]
    encoded = head.encode("utf-8")
    if len(encoded) <= limit:
        return head
    return encoded[:limit].decode("utf-8", "ignore")


def _fill(page: PageRead, share: int) -> None:
    """Choose the text of one page within `share` bytes of content."""
    if page.find:
        _fill_find(page, share)
        return
    page.text = _head_within(page.full_text[page.offset:], share)
    page.truncated = page.offset + len(page.text) < page.full_chars


def _fill_find(page: PageRead, share: int) -> None:
    """Choose the matches of one page within `share` bytes. A match is shown whole or not
    at all. The first match that does not fit is the next offset."""
    pattern = re.compile(re.escape(page.find), re.IGNORECASE)
    text = page.full_text
    page.total_matches = sum(1 for _ in pattern.finditer(text))
    found = [(m.start(), m.end()) for m in pattern.finditer(text, page.offset)]
    page.matches_after = len(found)
    page.matches, page.shown_matches, page.next_offset = [], 0, None
    used = 0
    shown_to = 0
    i = 0
    while i < len(found):
        match_start, match_end = found[i]
        start = max(shown_to, match_start - FIND_CONTEXT_CHARS)
        end = min(len(text), match_end + FIND_CONTEXT_CHARS)
        overhead = 48 + len(str(match_start)) + len(str(start)) + len(str(end))
        room = share - used - overhead
        if room < _bytes(text[match_start:match_end]):
            page.next_offset = match_start
            break
        while _bytes(text[start:end]) > room and (start < match_start or end > match_end):
            start = min(match_start, start + max(1, (match_start - start) // 2))
            end = max(match_end, end - max(1, (end - match_end) // 2))
        # The text holds every match that starts in it, whole.
        j = i + 1
        while j < len(found) and found[j][0] < end:
            end = max(end, found[j][1])
            j += 1
        page.matches.append((match_start, start, end))
        page.shown_matches += j - i
        used += overhead + _bytes(text[start:end])
        shown_to = end
        i = j


def fit(result: ReadResult, ceiling: int, reserved: int = 0) -> None:
    """Choose the text of every page so that `render(result)` and `reserved` bytes stay
    within `ceiling` UTF-8 bytes. Each page with text gets an equal part of what the headings,
    the notes and the cut lines leave."""
    pages = [p for p in result.pages if p.full_text and not p.error and not p.blocked
             and (p.find or p.offset < p.full_chars)]
    budget = ceiling - reserved
    if not pages:
        return
    for page in pages:
        page.text, page.truncated = "", not page.find
        page.matches, page.shown_matches = [], 0
        page.next_offset = page.offset if page.find else None
    fixed = _bytes(render(result))
    share = max(0, (budget - fixed) // len(pages))
    for _ in range(6):
        for page in pages:
            _fill(page, share)
        over = _bytes(render(result)) - budget
        if over <= 0 or share == 0:
            break
        share = max(0, share - over // len(pages) - 1)
    if _bytes(render(result)) > budget:
        for page in pages:
            _fill(page, 0)


async def _validate_final(page: PageRead, final_url: str) -> bool:
    """Keep validated HTTP destinations apart from extension pages and refused redirects."""
    page.final_url = ""
    try:
        scheme = urlsplit(final_url).scheme.lower()
    except ValueError:
        scheme = ""
    if scheme in ("chrome-extension", "moz-extension"):
        page.outcome = "extension_block"
        page.blocked = True
        page.error = "A browser extension blocked the requested page."
        return False
    if scheme not in ("http", "https"):
        page.outcome = "transport_error"
        page.error = "The final page address is not permitted."
        return False
    try:
        await asyncio.to_thread(check_url, final_url)
    except (UrlNotAllowed, ValueError):
        page.outcome = "transport_error"
        page.error = "The final page address is not permitted."
        return False
    page.final_url = final_url
    return True


def retry_after_seconds(value: str) -> float:
    """Parse a delay or HTTP date without extending the shared deadline."""
    from datetime import datetime, timezone
    from email.utils import parsedate_to_datetime
    try:
        if value.strip().isdigit():
            return float(int(value.strip()))
        date = parsedate_to_datetime(value)
        return max(0, (date - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 0


def _response_status(page: PageRead, payload: dict) -> None:
    status = payload.get("status")
    page.status = status if isinstance(status, int) and status else page.status
    page.error = _http_error(payload)
    if page.error:
        page.outcome = {403: "forbidden", 429: "rate_limited", 451: "legal_restriction",
                        503: "unavailable"}.get(page.status, "transport_error")
        page.blocked = page.status in (403, 429, 451, 503)


def _extract(
    page: PageRead, url: str, goal: str, limit: int, navigated: str, called: tuple[str, str]
) -> None:
    """Fill `page` from the extraction's `(error, text)` result."""
    failure, body = called
    payload = _decode(body) if not failure else None
    if payload is None:
        page.error = navigated or "the page returned no readable text"
        return
    page.title = str(payload.get("title") or "")
    page.final_url = str(payload.get("url") or url)
    _response_status(page, payload)
    if page.error:
        return
    text = str(payload.get("text") or "")
    if not text.strip():
        page.error = navigated or "the page returned no readable text"
    else:
        page.full_text = text
        page.text, page.truncated = focus(text, goal or "", limit)


def _http_error(payload: dict) -> str:
    """Reject a known HTTP error without classifying an unknown status as an error."""
    status = payload.get("status")
    if isinstance(status, int) and 400 <= status < 600:
        return f"the page returned HTTP {status}"
    return ""


async def _probe(chat) -> dict | None:
    """Run the bot check probe. `None` when the call or its decode fails."""
    failure, body = await _call(chat, "browser_evaluate", {"function": _CHECK_JS})
    return None if failure else _decode(body)


async def _settle(chat, limit: float = AFTER_CHECK_LOAD_S) -> None:
    """Wait until the document is complete (at most `limit` s), then half a second more."""
    ready = getattr(chat.client, "ready_state", None)
    if ready is None:
        return
    end = time.monotonic() + limit
    while time.monotonic() < end and await ready() != "complete":
        await asyncio.sleep(0.25)
    await asyncio.sleep(0.5)


async def _wait_out_check(chat, probe: dict | None) -> str | None:
    """Wait while the page shows a bot check. `None` when no check remains.

    `probe` is the first probe, taken after the navigation. A page with no check costs no
    wait. A page that is still a check after `BOT_CHECK_WAIT_S` returns the URL the last
    probe saw, which can be an empty string.
    """
    if not (probe and probe.get("check")):
        return None
    last_url = str(probe.get("url") or "")
    start = time.monotonic()
    deadline = min(start + BOT_CHECK_WAIT_S, getattr(chat, "deadline", float("inf")))
    next_click = start + TURNSTILE_FIRST_S
    while time.monotonic() < deadline:
        await asyncio.sleep(min(BOT_CHECK_POLL_S, max(0, deadline - time.monotonic())))
        tab = getattr(chat, "tab", None)
        if (tab is not None and getattr(chat, "clicks", 0) < TURNSTILE_CLICKS
                and time.monotonic() >= next_click):
            if await turnstile.click(tab):
                chat.clicks = getattr(chat, "clicks", 0) + 1
                next_click = time.monotonic() + TURNSTILE_GAP_S
            else:
                next_click = time.monotonic() + 1.0
        probe = await _probe(chat)
        if probe is None:
            # The redirect after a passed check destroys the page context. Poll again.
            continue
        last_url = str(probe.get("url") or last_url)
        if not probe.get("check"):
            # The page behind the check is loading now: wait for it as after a navigation.
            await asyncio.sleep(min(BOT_CHECK_POLL_S, max(0, deadline - time.monotonic())))
            await _settle(chat)
            return None
    return last_url


async def _read_pdf(chat, page: PageRead, url: str, goal: str, limit: int, probe: dict,
                    page_start: int = 1) -> None:
    """Read the text of the PDF the page shows, from page `page_start`, into `page`."""
    page.final_url = str(probe.get("url") or url)
    page.error = _http_error(probe)
    if page.error:
        return
    data = bytearray()
    total = 0
    while len(data) < PDF_MAX_BYTES:
        size = min(PDF_SLICE_BYTES, PDF_MAX_BYTES - len(data))
        script = _PDF_SLICE_JS.replace("START", str(len(data))).replace("SIZE", str(size))
        failure, body = await _call(chat, "browser_evaluate", {"function": script})
        payload = None if failure else _decode(body)
        if payload is None:
            page.error = failure or "the PDF could not be fetched in the page"
            return
        chunk = base64.b64decode(str(payload.get("text") or ""))
        total = int(payload.get("total") or 0)
        if total > PDF_MAX_BYTES:
            # A PDF keeps its cross-reference table at the end, so a cut file gives no text.
            page.error = (
                f"the PDF has {total} bytes, above the read limit of {PDF_MAX_BYTES} "
                "bytes (READ_PAGE_PDF_MAX_BYTES), so it was not read"
            )
            return
        data.extend(chunk)
        if not chunk or len(data) >= total:
            break
    if len(data) != total or not total:
        page.error = "The PDF response is incomplete."
        return
    page.pdf_data = bytes(data)
    page.status = 200
    title, text, error, extent = await asyncio.to_thread(pdf_text, page.pdf_data, page_start)
    page.title = title
    page.extent = extent
    if error:
        page.error = error
    else:
        page.full_text = text
        page.text, page.truncated = focus(text, goal or "", limit)


def pdf_text(data: bytes, page_start: int = 1) -> tuple[str, str, str, dict]:
    """`(title, text, error, extent)` of at most `PDF_MAX_PAGES` pages of a PDF, from page
    `page_start`. `extent` holds the page count and the first and last extracted page."""
    from pypdf import PdfReader

    # pypdf logs a warning for each font it cannot parse in full, many for each page.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    start = max(1, int(page_start or 1))
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        total = len(reader.pages)
        if start > total:
            return ("", "", f"the PDF has {total} pages, so page_start {start} is past its end",
                    {"pages": total, "first": 0, "last": 0})
        last = min(total, start - 1 + PDF_MAX_PAGES)
        pages = [(reader.pages[i].extract_text() or "").strip() for i in range(start - 1, last)]
        title = str((reader.metadata or {}).get("/Title") or "")
    except Exception as exc:  # noqa: BLE001 - a damaged or cut PDF raises many types
        return ("", "", f"the PDF could not be read: {exc}", {})
    extent = {"pages": total, "first": start, "last": last}
    text = "\n\n".join(p for p in pages if p)
    if not text:
        whole = start == 1 and last >= total
        return (title, "", "the PDF has no text layer" if whole
                else f"PDF pages {start} to {last} have no text layer", extent)
    return (title, text, "", extent)


async def _call(chat, tool: str, arguments: dict) -> tuple[str, str]:
    """Forward one sidecar call. `(error, text)`, exactly one of the two is non-empty.

    The unbound sidecar tools are still *callable* (they stopped being advertised, not
    routable) which is what lets this compose `browser_evaluate` without exposing it.
    """
    try:
        call = await chat.client.call_tool(tool, arguments, raise_on_error=False)
    except Exception as exc:  # noqa: BLE001 - a dead sidecar looks like this
        return (f"{tool} failed: {exc}", "")
    text = _text(call)
    if getattr(call, "is_error", False):
        return (text[:300] or f"{tool} failed", "")
    return ("", text)


def _text(call) -> str:
    parts = []
    for block in getattr(call, "content", None) or []:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "\n".join(parts).strip()


def _decode(body: str) -> dict | None:
    """The extraction's return value, which the sidecar wraps in prose around JSON.

    `browser_evaluate` answers with a `### Result` heading and the value beneath it, so
    the JSON object has to be found rather than parsed off the front. The extraction
    returns a *string* of JSON, which the sidecar then JSON-encodes again, hence the
    second decode.
    """
    decoder = json.JSONDecoder()
    for index, char in enumerate(body or ""):
        if char not in '{"':
            continue
        try:
            value, _ = decoder.raw_decode(body, index)
        except ValueError:
            continue
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                continue
        if isinstance(value, dict) and "text" in value:
            return value
    return None


def valid_text(text: str) -> str:
    """Join surrogate pairs and replace lone surrogates before UTF-8 serialization."""
    if not any("\ud800" <= char <= "\udfff" for char in text):
        return text
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def valid_page(page: PageRead) -> None:
    """Normalize page strings before rendering, hashing, and storing them."""
    for name in ("url", "title", "final_url", "text", "full_text", "error", "note", "find"):
        setattr(page, name, valid_text(getattr(page, name)))


# ---------------------------------------------------------------------------------- reading
#: Kept texts: (url, links, page_start) -> (expires, title, final_url, full_text, version, extent)
_KEPT: dict[tuple, tuple] = {}
_LAST_HOST_VISIT: dict[str, float] = {}
_HOST_LOCK = asyncio.Lock()


async def _pace(url: str) -> None:
    """Wait so that two navigations to one host are HOST_INTERVAL_S apart."""
    host = (urlsplit(url).hostname or "").lower()
    async with _HOST_LOCK:
        now = time.monotonic()
        at = max(now, _LAST_HOST_VISIT.get(host, 0) + HOST_INTERVAL_S)
        _LAST_HOST_VISIT[host] = at
    if at > now:
        await asyncio.sleep(at - now)


def _keep(page: PageRead, url: str, links: bool, page_start: int) -> None:
    now = time.monotonic()
    for key, entry in list(_KEPT.items()):
        if entry[0] <= now:
            del _KEPT[key]
    _KEPT[(url, links, page_start)] = (now + KEEP_SECONDS, page.title, page.final_url,
                                       page.full_text, page.version, dict(page.extent))


async def read(browser, raw_urls: object, goal: str = "", offset: int = 0, find: str = "",
               version: str = "", ceiling: int = DEFAULT_PAGE_BYTES, links: bool = True,
               page_start: int = 1) -> ReadResult:
    """Read the URLs in parallel (at most READER_SLOTS at once) and keep their texts."""
    page_start = max(1, int(page_start or 1))
    deadline = time.monotonic() + CALL_TIMEOUT_S
    to_read, _repeats, _over, note = plan(raw_urls)
    result = ReadResult(note=note)
    if not to_read:
        result.note = batching.corrective_note(note, "No URL was given. Pass `urls` as a list of http or https addresses.")
        return result
    find = (find or "")[:FIND_MAX_CHARS]
    jobs: list = []
    for url in to_read:
        kept = _KEPT.get((url, links, page_start))
        if kept and kept[0] <= time.monotonic():
            kept = None
        if version and (not kept or kept[4] != version):
            page = PageRead(url=url, find=find, offset=offset)
            page.error = (f"the page changed: the kept text is version {kept[4]}, not {version}; read it again from offset 0"
                          if kept else f"the text of version {version} is no longer kept (kept {KEEP_SECONDS // 60} minutes); "
                          "call read_page without version")
            jobs.append(page)
        elif kept and (version or offset or find):
            jobs.append(PageRead(url=url, title=kept[1], final_url=kept[2], full_text=kept[3],
                                 version=kept[4], extent=dict(kept[5]), page_start=page_start))
        else:
            jobs.append(asyncio.create_task(_read_fresh(browser, url, goal, deadline, links, page_start)))
    tasks = [j for j in jobs if isinstance(j, asyncio.Task)]
    try:
        if tasks:
            await asyncio.wait(tasks, timeout=max(0.0, deadline - time.monotonic()))
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
    for url, job in zip(to_read, jobs):
        if isinstance(job, PageRead):
            page = job
        elif job.cancelled():
            page = PageRead(url=url, error="The page read reached its call deadline.", outcome="timeout")
        elif job.exception() is not None:
            page = PageRead(url=url, error=f"The page could not be read: {job.exception()}", outcome="transport_error")
        else:
            page = job.result()
            valid_page(page)
            if not page.error and page.full_text:
                page.version = text_version(page.full_text, page.extent)
                _keep(page, url, links, page_start)
        valid_page(page)
        page.links = links
        if page.full_text:
            page.offset = offset
            page.find = find
            page.full_chars = len(page.full_text)
        page.page_start = page_start
        if page_start > 1 and not page.extent and not page.error:
            page.note = batching.corrective_note(page.note, f"{url} is not a PDF, so page_start {page_start} selects nothing.")
        result.pages.append(page)
        result.note = batching.corrective_note(result.note, page.note)
    fit(result, ceiling)
    return result


async def _read_fresh(browser, url: str, goal: str, deadline: float, links: bool, page_start: int) -> PageRead:
    try:
        await asyncio.to_thread(check_url, url)
    except UrlNotAllowed as exc:
        return PageRead(url=url, error=f"refused: {exc}", outcome="transport_error")
    async with browser.slot():
        await _pace(url)
        tab = await browser.new_tab()
        try:
            chat = SimpleNamespace(client=TabClient(tab), tab=tab, deadline=deadline, clicks=0)
            page = await _read_one(chat, url, goal, links, page_start)
            page.clicks = chat.clicks
            return page
        finally:
            await browser.close_tab(tab)


async def _read_one(chat, url: str, goal: str, links: bool = True, page_start: int = 1) -> PageRead:
    page = PageRead(url=url, page_start=page_start)
    try:
        navigated, _ = await asyncio.wait_for(_call(chat, "browser_navigate", {"url": url}),
                                              timeout=NAVIGATE_TIMEOUT_MS / 1000.0)
    except asyncio.TimeoutError:
        navigated = f"navigation did not settle within {NAVIGATE_TIMEOUT_MS / 1000:g}s"
    if _document(chat) != "ours":
        page.error = navigated or "The page did not load."
        page.outcome = "timeout" if "did not settle" in page.error else "transport_error"
        return page
    first = await _probe(chat)
    page.status = int((first or {}).get("status") or getattr(chat.client, "response_status", 0))
    page.retry_after_s = retry_after_seconds(getattr(chat.client, "retry_after", ""))
    page.challenge_signal = bool(first and first.get("check"))
    if not await _validate_final(page, str((first or {}).get("url") or url)):
        return page
    blocked_at = await _wait_out_check(chat, first)
    if blocked_at is not None:
        page.blocked = True
        page.outcome = "challenge"
        page.error = BOT_CHECK_ERROR
        await _validate_final(page, blocked_at or url)
        return page
    current = await _probe(chat) if page.challenge_signal else first
    if not await _validate_final(page, str((current or {}).get("url") or url)):
        return page
    response = dict(current or {})
    response["status"] = response.get("status") or getattr(chat.client, "response_status", 0)
    _response_status(page, response)
    if page.error:
        pass
    elif current and current.get("type") == "application/pdf":
        await _read_pdf(chat, page, url, goal, 10 ** 9, current, page_start)
    else:
        _extract(page, url, goal, 10 ** 9, navigated,
                 await _call(chat, "browser_evaluate", {"function": extract_script(links)}))
        if not await _validate_final(page, page.final_url or url):
            page.full_text = page.text = ""
    if page.error and page.outcome == "content":
        page.outcome = "timeout" if "did not settle" in page.error else "transport_error"
    return page
