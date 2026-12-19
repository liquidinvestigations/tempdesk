"""`fetch.py`: one route, the block cooldown, the rate caps, the browser client (the hosting
server's `render_fetch`) and the source deadline.

No network: the clients are replaced by fakes.
"""

from __future__ import annotations

import asyncio
import time

import pytest

from tempdesk_metasearch import fetch as fetch_mod, pacing, sources as sources_mod
from tempdesk_metasearch.fetch import FetchError, FetchResponse


@pytest.fixture(autouse=True)
def no_cooldowns(monkeypatch):
    """Each test starts without cooldowns, waits, browser, and with full rate buckets."""
    monkeypatch.setattr(fetch_mod, "_COOLDOWN", {})
    monkeypatch.setattr(fetch_mod, "_RENDER_FETCH", None)
    pacing.reset()
    monkeypatch.setattr(fetch_mod, "CAPS", {
        name: fetch_mod.RateCap(cap.rate, cap.burst) for name, cap in fetch_mod.CAPS.items()})


@pytest.fixture
def clients(monkeypatch):
    """Replace the wreq, curl_cffi and httpx clients. `answers` is a list of what the next
    requests get: a status, a `FetchResponse` or an exception (default 200). Returns the
    attempts as (client, proxy)."""
    class Attempts(list):
        answers: list[object]

    attempts = Attempts()
    attempts.answers = []

    def fake(client_name):
        async def send(*args):
            proxy = args[0] if client_name != "curl" else args[1]
            attempts.append((client_name, proxy))
            answer = attempts.answers.pop(0) if attempts.answers else 200
            if isinstance(answer, BaseException):
                raise answer
            if isinstance(answer, FetchResponse):
                return answer
            return FetchResponse(status=int(answer), text="<html>ok</html>",
                                 url="https://remote.example/")
        return send

    monkeypatch.setattr(fetch_mod, "_send_httpx", fake("httpx"))
    monkeypatch.setattr(fetch_mod, "_send_wreq", fake("wreq"))
    monkeypatch.setattr(fetch_mod, "_send_curl", fake("curl"))
    return attempts


def _run(coroutine):
    return asyncio.run(coroutine)


class TestOneRoute:
    def test_each_source_names_a_known_client_and_the_direct_route(self):
        for name, transport in fetch_mod.TRANSPORTS.items():
            assert transport.client in (fetch_mod.WREQ, fetch_mod.CURL_CHROME, fetch_mod.CURL_EDGE,
                                        fetch_mod.HTTPX, fetch_mod.BROWSER), name
            assert transport.routes == fetch_mod.DIRECT_ONLY, name

    def test_every_registered_source_has_a_transport(self):
        assert set(sources_mod.SOURCES) <= set(fetch_mod.TRANSPORTS)

    def test_an_answer_is_used_as_it_is_without_a_proxy(self, clients):
        out = _run(fetch_mod.fetch("ddg", "https://html.duckduckgo.com/html/?q=x", timeout=8))
        assert (out.status, out.route) == (200, "direct")
        assert clients == [("wreq", None)]

    def test_a_block_is_an_error_that_names_it_and_starts_a_cooldown(self, clients):
        clients.answers.append(403)
        with pytest.raises(FetchError, match="HTTP 403"):
            _run(fetch_mod.fetch("ddg", "https://html.duckduckgo.com/html/?q=x", timeout=8))
        with pytest.raises(FetchError, match="cooldown"):
            _run(fetch_mod.fetch("ddg", "https://html.duckduckgo.com/html/?q=y", timeout=8))
        assert len(clients) == 1
        # Another host of the same engine family is not affected.
        assert _run(fetch_mod.fetch("ddg_api", "https://lite.duckduckgo.com/lite/", timeout=8)).status == 200

    def test_the_cooldown_ends(self, clients, monkeypatch):
        clients.answers.append(429)
        with pytest.raises(FetchError):
            _run(fetch_mod.fetch("bing", "https://www4.bing.com/search?q=x", timeout=8))
        for key in list(fetch_mod._COOLDOWN):
            fetch_mod._COOLDOWN[key] = time.monotonic() - 1
        assert _run(fetch_mod.fetch("bing", "https://www4.bing.com/search?q=x", timeout=8)).status == 200

    def test_a_retry_after_longer_than_the_cooldown_counts(self, clients, monkeypatch):
        monkeypatch.setattr(fetch_mod, "COOLDOWN_S", 1.0)
        clients.answers.append(FetchResponse(429, "", "https://api.crossref.org/works",
                                             headers={"retry-after": "120"}))
        with pytest.raises(FetchError):
            _run(fetch_mod.fetch("crossref", "https://api.crossref.org/works", timeout=8))
        left = fetch_mod.cooldown_left("direct", "api.crossref.org")
        assert 100 < left <= 120

    def test_a_transport_failure_has_no_cooldown(self, clients):
        clients.answers.append(ConnectionError("reset"))
        with pytest.raises(FetchError, match="ConnectionError: reset"):
            _run(fetch_mod.fetch("ddg", "https://html.duckduckgo.com/html/", timeout=8))
        assert _run(fetch_mod.fetch("ddg", "https://html.duckduckgo.com/html/", timeout=8)).status == 200

    def test_params_are_added_to_the_url(self, clients, monkeypatch):
        seen = []

        async def send(proxy, method, url, *rest):
            seen.append(url)
            return FetchResponse(200, "", url)

        monkeypatch.setattr(fetch_mod, "_send_httpx", send)
        _run(fetch_mod.fetch("wikipedia", "https://en.wikipedia.org/w/api.php?a=1",
                             params={"q": "x y"}, timeout=8))
        assert seen == ["https://en.wikipedia.org/w/api.php?a=1&q=x+y"]

    def test_a_spent_deadline_sends_nothing(self, clients):
        async def run():
            with fetch_mod.source_deadline(time.monotonic() + 0.5):
                await fetch_mod.fetch("ddg", "https://html.duckduckgo.com/html/", timeout=8)

        with pytest.raises(FetchError, match="no time was left"):
            _run(run())
        assert clients == []

    def test_the_route_of_each_answer_is_recorded(self, clients):
        async def run():
            with fetch_mod.record_routes() as routes:
                await fetch_mod.fetch("ddg", "https://html.duckduckgo.com/html/", timeout=8)
            return routes

        assert _run(run()) == ["direct"]


class TestBlocks:
    @pytest.mark.parametrize("status", [403, 429, 451, 500, 503])
    def test_a_refusal_status_is_a_block(self, status):
        assert fetch_mod.block_reason(FetchResponse(status, "", "https://a.example/")) == \
            f"HTTP {status}"

    def test_the_duckduckgo_challenge_is_a_block(self):
        assert fetch_mod.block_reason(FetchResponse(202, "", "https://a.example/")).startswith(
            "HTTP 202")
        page = '<div class="anomaly-modal__title">Select all squares</div>'
        assert "anomaly-modal" in fetch_mod.block_reason(
            FetchResponse(200, page, "https://html.duckduckgo.com/html/"))

    def test_a_google_sorry_page_is_a_block(self):
        assert fetch_mod.block_reason(
            FetchResponse(200, "", "https://www.google.com/sorry/index?continue=x"))

    def test_an_ordinary_page_is_not_a_block(self):
        assert fetch_mod.block_reason(FetchResponse(200, "<p>results</p>", "https://a/")) == ""
        assert fetch_mod.block_reason(FetchResponse(404, "", "https://a/")) == ""


class TestRateCaps:
    def test_the_burst_passes_and_the_next_request_waits(self):
        cap = fetch_mod.RateCap(rate=20.0, burst=3)

        async def run():
            started = time.monotonic()
            for _ in range(4):
                assert await cap.take(time.monotonic() + 5)
            return time.monotonic() - started

        assert 0.03 < _run(run()) < 1.0

    def test_no_token_before_the_deadline_is_refused_at_once(self):
        cap = fetch_mod.RateCap(rate=0.1, burst=1)

        async def run():
            assert await cap.take(time.monotonic() + 5)
            started = time.monotonic()
            assert not await cap.take(time.monotonic() + 1)
            return time.monotonic() - started

        assert _run(run()) < 0.1

    def test_a_capped_source_names_the_cap(self, clients, monkeypatch):
        monkeypatch.setitem(fetch_mod.CAPS, "brave", fetch_mod.RateCap(rate=0.01, burst=1))

        async def run():
            await fetch_mod.fetch("brave", "https://search.brave.com/a", timeout=8)
            with fetch_mod.source_deadline(time.monotonic() + 3):
                await fetch_mod.fetch("brave", "https://search.brave.com/b", timeout=8)

        with pytest.raises(FetchError, match="rate cap of brave"):
            _run(run())
        assert len(clients) == 1

    def test_the_duckduckgo_sources_share_one_cap(self):
        names = {fetch_mod.TRANSPORTS[n].cap for n in ("ddg", "ddg_api", "ddg_news")}
        assert names == {"duckduckgo"}
        assert fetch_mod.TRANSPORTS["google_goto"].cap != fetch_mod.TRANSPORTS["google"].cap

    def test_the_api_sources_have_no_cap(self):
        for name in ("crossref", "wikipedia", "wikidata"):
            assert fetch_mod.TRANSPORTS[name].cap == ""
            assert fetch_mod.TRANSPORTS[name].routes == fetch_mod.DIRECT_ONLY


class TestBrowserClient:
    """Only `google` uses the browser, through the hosting server's `render_fetch`."""

    def test_without_a_browser_google_is_skipped_with_the_reason(self):
        with pytest.raises(FetchError, match="no browser in this process"):
            _run(fetch_mod.fetch("google", "https://www.google.com/search?q=x", timeout=8))

    def test_the_page_comes_from_render_fetch(self):
        calls = []

        async def render(url, headers=None):
            calls.append((url, headers))
            return {"status": 200, "final_url": url + "&x=1", "html": "<html>g</html>"}

        fetch_mod.set_render_fetch(render)
        out = _run(fetch_mod.fetch("google", "https://www.google.com/search",
                                   params={"q": "x y"}, timeout=8))
        assert (out.status, out.text, out.url) == (200, "<html>g</html>",
                                                  "https://www.google.com/search?q=x+y&x=1")
        assert calls == [("https://www.google.com/search?q=x+y", {})]

    def test_a_failing_browser_is_a_fetch_error_that_names_it(self):
        async def render(url, headers=None):
            raise RuntimeError("tab crashed")

        fetch_mod.set_render_fetch(render)
        with pytest.raises(FetchError, match="RuntimeError: tab crashed"):
            _run(fetch_mod.fetch("google", "https://www.google.com/", timeout=8))

    def test_a_slow_browser_stops_at_the_deadline(self, monkeypatch):
        monkeypatch.setattr(fetch_mod, "BROWSER_ANSWER_GRACE_S", 0.1)

        async def render(url, headers=None):
            await asyncio.sleep(10)

        fetch_mod.set_render_fetch(render)

        async def run():
            with fetch_mod.source_deadline(time.monotonic() + 1.6):
                await fetch_mod.fetch("google", "https://www.google.com/", timeout=8)

        started = time.monotonic()
        with pytest.raises(FetchError, match="no page within"):
            _run(run())
        assert time.monotonic() - started < 2.0

    def test_a_google_sorry_page_from_the_browser_is_a_block(self):
        async def render(url, headers=None):
            return {"status": 200, "final_url": "https://www.google.com/sorry/index", "html": ""}

        fetch_mod.set_render_fetch(render)
        with pytest.raises(FetchError, match="sorry"):
            _run(fetch_mod.fetch("google", "https://www.google.com/search?q=x", timeout=8))

    def test_the_fan_out_reports_a_missing_browser_for_google(self):
        _, _, degraded, reasons, _ = _run(sources_mod.fetch_all("q", ["google"]))
        assert degraded == ["google"] and "no browser" in reasons["google"]


class TestGdeltPacing:
    def test_a_second_request_inside_the_gap_is_skipped_at_once(self, monkeypatch):
        calls = []

        async def request(query, max_results, timelimit):
            calls.append(query)
            return []

        monkeypatch.setattr(sources_mod, "_gdelt_request", request)
        monkeypatch.setattr(sources_mod, "_GDELT_PACE", {"busy": False, "next": 0.0})
        assert _run(sources_mod._fetch_gdelt("a", 5, None)) == []
        with pytest.raises(sources_mod.SourceUnavailable, match="gdelt paced"):
            _run(sources_mod._fetch_gdelt("b", 5, None))
        assert calls == ["a"]

    def test_one_request_in_flight(self, monkeypatch):
        monkeypatch.setattr(sources_mod, "_GDELT_PACE", {"busy": True, "next": 0.0})
        with pytest.raises(sources_mod.SourceUnavailable, match="another GDELT request"):
            _run(sources_mod._fetch_gdelt("a", 5, None))


