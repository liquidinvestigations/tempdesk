"""The HTTP requests of every source: a client for each source, routes in order, block checks.

All source requests go through :func:`fetch`. No other module opens an HTTP connection to a
source. :data:`TRANSPORTS` gives each source its client, its route order and its rate cap.

Clients:

* `wreq`: wreq with the `Chrome153` emulation. Its TLS and HTTP/2 fingerprint is the one of
  the Chromium 154 of the browser server. Brave refuses every other client of this module.
* `curl_cffi:<target>`: curl_cffi with an impersonation target. Yahoo accepts `chrome150` and
  refuses wreq and httpx. Bing uses `edge`, the target of the measured Bing request shape.
* `httpx`: the API sources. They send a browser's user agent (`sources.BROWSER_USER_AGENT`).
* `browser`: the `render_fetch` callable of the hosting MCP server (:func:`set_render_fetch`),
  which loads the page in a tab of the desk's agent browser and returns the HTML of the last
  document. Only Google needs it, because its result page needs script. Without a callable
  (the command-line use), Google is skipped with that reason.

The wreq and curl_cffi clients send the headers of their browser. The callers add no user
agent to them, because a second user agent that differs from the TLS fingerprint marks the
request as a script.

Routes: a desk has one route, `direct`. A private desk reaches the internet only through Tor at
the network level, so `direct` is a Tor exit there; a normal desk uses the server's address.

Attempts: :func:`fetch` sends the request once. An answer is a block when :func:`block_reason`
names a cause: the status 403, 429, 451 or 5xx, the status 202, a Google `/sorry/` page, or a
challenge marker in the body. A block puts the host in cooldown for :data:`COOLDOWN_S`, or for
the `Retry-After` time of the answer when that is longer, and the next requests to that host
fail at once with the reason. This keeps a desk from asking an engine again right after it
refused the desk's address.

Contract:

* :func:`fetch` returns the first :class:`FetchResponse` that is not a block. Its `route`
  names the route that gave it.
* :func:`fetch` raises :class:`FetchError` when no route gave such an answer. The message
  names each attempt and its cause, for example `direct: HTTP 429; tor-de: ConnectTimeout`.
* Redirects are followed unless `follow_redirects` is false. `FetchResponse.url` is the
  final URL.

Pacing: each answer is recorded in :mod:`.pacing`, which keeps the `Retry-After` time of a
429 or 503 answer for the block cooldown.

Rate caps: each search engine has one token bucket (:data:`CAPS`) for all its routes
together. Each attempt takes one token. A request that gets no token before the deadline of
its source fails with the reason "rate cap of <engine>".

The deadline: `timeout` is in seconds. :func:`source_deadline` sets the end of the time that a
source has, as a `time.monotonic()` value, for the fetches of that source. An attempt gets at
most the time left before that end, less :data:`DEADLINE_MARGIN_S`. The source is cancelled
:data:`ANSWER_GRACE_S` after its deadline, so a fetch reports its own cause first.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import datetime
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Iterator
from urllib.parse import urlencode, urlsplit

from tempdesk_metasearch import pacing as outbound_pacing

log = logging.getLogger(__name__)

#: The route without a proxy.
DIRECT = "direct"


#: The route order of every source: a desk has one route.
DIRECT_ONLY = "direct only"

#: The clients.
WREQ = "wreq"
CURL_CHROME = "curl_cffi:chrome150"
CURL_EDGE = "curl_cffi:edge"
HTTPX = "httpx"
BROWSER = "browser"


@dataclass(frozen=True)
class Transport:
    client: str
    routes: str
    #: The name of the rate cap in :data:`CAPS`, or `""` for no cap.
    cap: str = ""


#: The client, the route order and the rate cap of each source. The evidence for each
#: choice is in the README section "Source fetches".
TRANSPORTS: dict[str, Transport] = {
    "ddg": Transport(WREQ, DIRECT_ONLY, "duckduckgo"),
    "ddg_api": Transport(WREQ, DIRECT_ONLY, "duckduckgo"),
    "ddg_news": Transport(CURL_CHROME, DIRECT_ONLY, "duckduckgo"),
    "brave": Transport(WREQ, DIRECT_ONLY, "brave"),
    "yahoo": Transport(CURL_CHROME, DIRECT_ONLY, "yahoo"),
    "bing": Transport(CURL_EDGE, DIRECT_ONLY, "bing"),
    "google": Transport(BROWSER, DIRECT_ONLY, "google"),
    "google_goto": Transport(CURL_CHROME, DIRECT_ONLY, "google_goto"),
    "brave_go": Transport(CURL_CHROME, DIRECT_ONLY, "brave_go"),
    "mojeek": Transport(CURL_CHROME, DIRECT_ONLY, "mojeek"),
    "startpage": Transport(CURL_CHROME, DIRECT_ONLY, "startpage"),
    "gdelt": Transport(HTTPX, DIRECT_ONLY),
    "crossref": Transport(HTTPX, DIRECT_ONLY),
    "wikipedia": Transport(HTTPX, DIRECT_ONLY),
    "wikidata": Transport(HTTPX, DIRECT_ONLY),
    "wayback": Transport(HTTPX, DIRECT_ONLY),
    "archive_today": Transport(WREQ, DIRECT_ONLY),
}

#: Seconds that a host stays in cooldown after a block.
COOLDOWN_S = float(os.getenv("METASEARCH_COOLDOWN_SECONDS", "300"))

#: The browser fetch of the hosting server: `async (url, headers) -> {status, final_url, html}`.
_RENDER_FETCH: Callable[..., Awaitable[dict]] | None = None


def set_render_fetch(render_fetch: Callable[..., Awaitable[dict]] | None) -> None:
    """Give :func:`fetch` the browser of the hosting server, for the `browser` client."""
    global _RENDER_FETCH
    _RENDER_FETCH = render_fetch

#: The time between the end of an attempt and the deadline of the source, in seconds.
DEADLINE_MARGIN_S = 1.0

#: Seconds that a source may run past its deadline, to receive the answer of its last
#: attempt. Under load the browser answer arrives up to about 1 s after the browser's
#: deadline, and the event loop of this server can add more.
ANSWER_GRACE_S = 2.0

#: Extra seconds for the browser fetch, past the deadline of the source.
BROWSER_ANSWER_GRACE_S = 6.0

#: Extra seconds for an attempt past the timeout of its client, before it is cancelled.
CLIENT_GRACE_S = 1.0

#: The end of the time of the current source, or None. See :func:`source_deadline`.
_DEADLINE: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "metasearch_source_deadline", default=None)

#: The routes of the answers of the current source, or None. See :func:`record_routes`.
_ROUTES_USED: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "metasearch_routes_used", default=None)


class FetchError(RuntimeError):
    """No route gave an answer that is not a block. The message names each cause."""


@dataclass
class FetchResponse:
    status: int
    text: str
    url: str
    route: str = DIRECT
    #: The response headers, with lower-case names.
    headers: dict[str, str] = field(default_factory=dict)
    #: The cookies that the answer set, by name.
    cookies: dict[str, str] = field(default_factory=dict)

    def json(self) -> Any:
        """The body parsed as JSON. Raises `ValueError` when the body is not JSON."""
        return json.loads(self.text)


@contextlib.contextmanager
def source_deadline(deadline: float) -> Iterator[None]:
    """Let the fetches inside the block end by `deadline`, a `time.monotonic()` value."""
    token = _DEADLINE.set(deadline)
    try:
        yield
    finally:
        _DEADLINE.reset(token)


@contextlib.contextmanager
def record_routes() -> Iterator[list[str]]:
    """Collect the route of each answer that :func:`fetch` returns inside the block."""
    used: list[str] = []
    token = _ROUTES_USED.set(used)
    try:
        yield used
    finally:
        _ROUTES_USED.reset(token)


# ------------------------------------------------------------------ rate caps


class RateCap:
    """A token bucket: `rate` requests a second, with a burst of `burst` requests."""

    def __init__(self, rate: float, burst: float) -> None:
        self.rate = rate
        self.burst = burst
        self.tokens = burst
        self.at = time.monotonic()
        self._lock: tuple[asyncio.AbstractEventLoop, asyncio.Lock] | None = None

    def _refill(self) -> None:
        now = time.monotonic()
        self.tokens = min(self.burst, self.tokens + (now - self.at) * self.rate)
        self.at = now

    async def take(self, deadline: float) -> bool:
        """Wait for one token. False when no token comes before `deadline`."""
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock[0] is not loop:
            self._lock = (loop, asyncio.Lock())
        # The lock makes the waiters take their tokens in order of arrival.
        async with self._lock[1]:
            self._refill()
            if self.tokens < 1:
                wait = (1 - self.tokens) / self.rate
                if time.monotonic() + wait > deadline:
                    return False
                await asyncio.sleep(wait)
                self._refill()
            self.tokens -= 1
            return True


#: Requests each second for each engine, across all routes.
ENGINE_RATE = float(os.getenv("METASEARCH_ENGINE_RATE", "3"))

#: Requests a second for the resolution of Google `/goto` links. It is a cap of its own, so
#: the resolutions do not take the tokens of the Google searches.
GOOGLE_GOTO_RATE = float(os.getenv("METASEARCH_GOOGLE_GOTO_RATE", "3"))
BRAVE_GO_RATE = float(os.getenv("METASEARCH_BRAVE_GO_RATE", "5"))

CAPS: dict[str, RateCap] = {
    **{name: RateCap(ENGINE_RATE, max(1.0, ENGINE_RATE))
       for name in ("duckduckgo", "brave", "yahoo", "bing", "google", "mojeek", "startpage")},
    "google_goto": RateCap(GOOGLE_GOTO_RATE, max(1.0, GOOGLE_GOTO_RATE)),
    "brave_go": RateCap(BRAVE_GO_RATE, max(1.0, BRAVE_GO_RATE)),
}


# ------------------------------------------------------------------ cooldowns

#: (route, host) -> the `time.monotonic()` value at which the cooldown ends.
_COOLDOWN: dict[tuple[str, str], float] = {}


def cooldown_left(route: str, host: str) -> float:
    """Seconds left of the cooldown of `route` for `host`, or 0."""
    return max(0.0, _COOLDOWN.get((route, host), 0.0) - time.monotonic(),
               outbound_pacing.retry_after_left(host))


def cooldowns() -> dict[str, int]:
    """The hosts in cooldown now, as `"<route> <host>" -> seconds left`."""
    now = time.monotonic()
    return {f"{route} {host}": round(until - now)
            for (route, host), until in sorted(_COOLDOWN.items()) if until > now}


# ------------------------------------------------------------------ blocks

#: Statuses that mean the remote refused this route. A status of 500 or more counts too:
#: Yahoo answers HTTP 500 to a client whose fingerprint it refuses.
BLOCK_STATUSES = frozenset({403, 429, 451})

#: Texts of challenge pages: DuckDuckGo, DataDome, Anubis, Cloudflare, Mojeek, Startpage.
CHALLENGE_MARKERS = (
    "anomaly-modal",
    "captcha-delivery",
    "anubis_challenge",
    'id="challenge-form"',
    "captcha-wrap",
    "Startpage Blocked",
)


def status_block(response: FetchResponse) -> str:
    """The block cause from the status alone, or `""`."""
    if response.status in BLOCK_STATUSES or response.status >= 500:
        return f"HTTP {response.status}"
    return ""


def block_reason(response: FetchResponse) -> str:
    """Why an answer is a block, or `""` when it is not one."""
    reason = status_block(response)
    if reason:
        return reason
    if response.status == 202:
        # DuckDuckGo answers a refused request with HTTP 202 and a captcha page.
        return "HTTP 202 (a bot challenge page)"
    if "/sorry/" in response.url:
        return "a Google /sorry/ page"
    for marker in CHALLENGE_MARKERS:
        if marker in response.text:
            return f"HTTP {response.status} with the challenge marker {marker!r}"
    return ""


# ------------------------------------------------------------------ fetch

#: The longest text of one attempt cause, in characters.
NOTE_CHARS = 160


def _short(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= NOTE_CHARS else text[: NOTE_CHARS - 3] + "..."


async def fetch(
    source: str,
    url: str,
    *,
    timeout: float,
    method: str = "GET",
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    data: dict[str, str] | None = None,
    multipart: dict[str, bytes] | None = None,
    follow_redirects: bool = True,
    blocked: Callable[[FetchResponse], str] | None = block_reason,
    circuit: str = "",
    prefer: str = "",
) -> FetchResponse:
    """Send one request of `source` to `url` and return the answer unless it is a block.

    `timeout` is in seconds, for the whole request when no source deadline is set. `data` is
    a form body. `multipart` is a multipart body and needs a curl_cffi client. `cookies`
    needs a curl_cffi or wreq client. `blocked` names the block cause of an answer, see
    :func:`block_reason`. `circuit` and `prefer` are accepted and have no effect with one
    route.
    """
    transport = TRANSPORTS[source]
    if params:
        url = f"{url}{'&' if '?' in url else '?'}{urlencode(params)}"
    host = (urlsplit(url).hostname or "").lower()
    end = _DEADLINE.get()
    if end is None:
        end = time.monotonic() + float(timeout)
    route = DIRECT
    left = cooldown_left(route, host)
    if left > 0:
        raise FetchError(f"{host} is in cooldown for {left:.0f} s after it refused this desk")
    budget = min(float(timeout), end - time.monotonic() - DEADLINE_MARGIN_S)
    if budget <= 0:
        raise FetchError("no time was left in the deadline of the source")
    if transport.cap:
        if not await CAPS[transport.cap].take(time.monotonic() + budget):
            raise FetchError(f"rate cap of {transport.cap}: no request slot within {budget:.1f} s")
        budget = min(budget, end - time.monotonic() - DEADLINE_MARGIN_S)
    try:
        response = await _send(transport.client, route, method, url, headers, cookies, data,
                                multipart, budget, follow_redirects, circuit)
    except FetchError:
        raise
    except Exception as exc:  # noqa: BLE001 - every transport failure is a cause
        raise FetchError(_short(f"{type(exc).__name__}: {exc}")) from exc
    await outbound_pacing.follow(url, response.url, route=route)
    await outbound_pacing.record(response.url or url, response.status,
                                 response.headers.get("retry-after"), route=route)
    why = blocked(response) if blocked else ""
    if why:
        _COOLDOWN[(route, host)] = time.monotonic() + COOLDOWN_S
        raise FetchError(_short(why))
    response.route = route
    used = _ROUTES_USED.get()
    if used is not None:
        used.append(route)
    return response


async def _send(client, route, method, url, headers, cookies, data, multipart, budget,
                follow_redirects, circuit) -> FetchResponse:
    proxy = None
    if client == BROWSER:
        return await _send_browser(url, headers, budget)
    if client == HTTPX:
        call = _send_httpx(proxy, method, url, headers, data, budget, follow_redirects)
    elif client == WREQ:
        call = _send_wreq(proxy, method, url, headers, cookies, data, budget, follow_redirects)
    elif client.startswith("curl_cffi:"):
        call = _send_curl(client.split(":", 1)[1], proxy, method, url, headers, cookies, data,
                          multipart, budget, follow_redirects)
    else:
        raise ValueError(f"unknown client {client!r}")
    try:
        return await asyncio.wait_for(call, budget + CLIENT_GRACE_S)
    except asyncio.TimeoutError:
        raise FetchError(f"no answer within {budget:.1f} s") from None


#: The httpx client for the direct route and the event loop it belongs to. One client
#: serves all direct API requests and the browser endpoint: a new client builds a TLS
#: context, which takes about 6 ms of the event loop.
_HTTPX: tuple[asyncio.AbstractEventLoop, Any] | None = None


def _httpx_client():
    import httpx

    global _HTTPX
    loop = asyncio.get_running_loop()
    if _HTTPX is None or _HTTPX[0] is not loop:
        _HTTPX = (loop, httpx.AsyncClient(limits=httpx.Limits(max_connections=256)))
    return _HTTPX[1]


def _httpx_response(response) -> FetchResponse:
    return FetchResponse(
        status=response.status_code, text=response.text, url=str(response.url),
        headers={k.lower(): v for k, v in response.headers.items()},
        cookies=dict(response.cookies.items()))


async def _send_httpx(proxy, method, url, headers, data, budget, follow_redirects):
    if proxy is None:
        response = await _httpx_client().request(
            method, url, headers=headers, data=data, timeout=budget,
            follow_redirects=follow_redirects)
        return _httpx_response(response)
    import httpx

    async with httpx.AsyncClient(proxy=proxy, timeout=budget) as client:
        response = await client.request(method, url, headers=headers, data=data,
                                        follow_redirects=follow_redirects)
        return _httpx_response(response)


async def _send_wreq(proxy, method, url, headers, cookies, data, budget, follow_redirects):
    import wreq

    options: dict[str, Any] = {
        "emulation": wreq.Emulation.Chrome153,
        "timeout": datetime.timedelta(seconds=budget),
        "redirect": wreq.redirect.Policy.limited(10) if follow_redirects
        else wreq.redirect.Policy.none(),
    }
    if proxy:
        options["proxies"] = [wreq.Proxy.all(proxy)]
    client = wreq.Client(**options)
    try:
        request: dict[str, Any] = {}
        if headers:
            request["headers"] = headers
        if cookies:
            request["cookies"] = cookies
        if data:
            request["form"] = list(data.items())
        if method == "POST":
            response = await client.post(url, **request)
        else:
            response = await client.get(url, **request)
        text = await response.text()
        return FetchResponse(
            status=response.status.as_int(), text=text, url=str(response.url),
            # A wreq header map yields (name, value) pairs of bytes.
            headers={_header_text(k).lower(): _header_text(v) for k, v in response.headers},
            cookies={c.name: c.value for c in response.cookies})
    finally:
        client.close()


def _header_text(value: Any) -> str:
    return value.decode("latin-1") if isinstance(value, (bytes, bytearray)) else str(value)


async def _send_curl(target, proxy, method, url, headers, cookies, data, multipart, budget,
                     follow_redirects):
    from curl_cffi import CurlMime
    from curl_cffi.requests import AsyncSession

    options: dict[str, Any] = {"impersonate": target, "timeout": budget,
                               "allow_redirects": follow_redirects}
    if proxy:
        options["proxy"] = proxy
    mime = None
    if multipart:
        mime = CurlMime()
        for part, value in multipart.items():
            mime.addpart(name=part, data=value)
    try:
        async with AsyncSession(**options) as session:
            # The cookies go into the session jar for the site domain of the URL (the last
            # two labels of the host), which is the domain that Bing, Mojeek and Startpage
            # set. Measured on Bing: the same cookies as the `cookies` argument of the
            # request, or in the jar for the full host name, gave the results of a request
            # without cookies.
            labels = (urlsplit(url).hostname or "").split(".")
            for name, value in (cookies or {}).items():
                session.cookies.set(name, value, domain="." + ".".join(labels[-2:]))
            response = await session.request(method, url, headers=headers, data=data,
                                             multipart=mime)
            return FetchResponse(
                status=response.status_code, text=response.text, url=str(response.url),
                headers={k.lower(): v for k, v in response.headers.items()},
                # The session jar holds the cookies of every answer, redirects included.
                cookies={c.name: c.value for c in session.cookies.jar})
    finally:
        if mime is not None:
            mime.close()


async def _send_browser(url, headers, budget) -> FetchResponse:
    """The page in a tab of the agent browser, through the hosting server's `render_fetch`.

    Google starts a second navigation from a script, so the HTML of the last document is
    what counts.
    """
    if _RENDER_FETCH is None:
        raise FetchError("no browser in this process (the command-line search skips Google)")
    try:
        answer = await asyncio.wait_for(_RENDER_FETCH(url, dict(headers or {})),
                                        budget + BROWSER_ANSWER_GRACE_S)
    except asyncio.TimeoutError:
        raise FetchError(f"the browser gave no page within {budget:.1f} s") from None
    except FetchError:
        raise
    except Exception as exc:  # noqa: BLE001 - every browser failure is a cause
        raise FetchError(f"the browser fetch failed: {type(exc).__name__}: {exc}") from exc
    if not isinstance(answer, dict):
        raise FetchError("the browser fetch returned no page")
    return FetchResponse(status=int(answer.get("status") or 0), text=str(answer.get("html") or ""),
                         url=str(answer.get("final_url") or url))
