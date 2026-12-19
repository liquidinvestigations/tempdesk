"""`tool.run` (the `web_search` answer), the SQLite cache, the argument helpers, Retry-After
pacing, `register` on a FastMCP server and lazy imports.

No network is used: the pipeline's fan-out is replaced by fakes.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time

import pytest

from tempdesk_metasearch import batching, cache, pacing, sources as sources_mod, tool
from tempdesk_metasearch.engines import SearchResult


def _stub(monkeypatch, per_source, reasons=None):
    """`fetch_all` answers `per_source` (name → results) and `reasons` for empty sources."""
    calls = []

    async def fetch_all(query, names, max_results=10, timelimit=None, **_):
        calls.append(query)
        out = {n: list(per_source.get(n, [])) for n in names}
        degraded = [n for n in names if not out[n]]
        why = {n: (reasons or {}).get(n, "answered with no results") for n in degraded}
        return out, {n: 1.0 for n in names}, degraded, why, {}

    monkeypatch.setattr(sources_mod, "fetch_all", fetch_all)
    monkeypatch.setattr(sources_mod, "resolve_sources",
                        lambda requested: (list(per_source) + list(reasons or {}), []))
    return calls


class TestClassify:
    @pytest.mark.parametrize("reason,status", [
        ("", "ok"),
        ("answered with no results", "no results"),
        ("answered with no results (selector rot?)", "error"),
        ("HTTP 429", "blocked"),
        ("HTTP 403 from www.bing.com", "blocked"),
        ("html.duckduckgo.com is in cooldown for 280 s after it refused this desk", "blocked"),
        ("Mojeek ALTCHA solve failed", "blocked"),
        ("redirected to /sorry/", "blocked"),
        ("answered with no results (selector rot?), page title 'Access Denied - Startpage'", "blocked"),
        ("gdelt paced: the next GDELT request can start in 10 s", "skipped"),
        ("the question names no host", "not applicable"),
        ("no browser in this process (the command-line search skips Google)", "not applicable"),
        ("ConnectError: name resolution failed", "error"),
    ])
    def test_reasons_map_to_statuses(self, reason, status):
        assert tool.classify(reason) == status


class TestRun:
    def test_the_answer_names_results_sources_and_a_blocked_one(self, monkeypatch):
        _stub(monkeypatch,
              {"ddg": [SearchResult("A", "https://a.example/", "snip a"),
                       SearchResult("B", "https://b.example/", "snip b")],
               "brave": [SearchResult("A", "https://a.example/", "snip a")]},
              reasons={"bing": "HTTP 429"})
        out = asyncio.run(tool.run(["q"]))
        assert out["success"] is True
        assert [r["url"] for r in out["results"]] == ["https://a.example/", "https://b.example/"]
        assert out["results"][0]["sources"] == ["brave", "ddg"]
        assert out["results"][0]["rank"] == 1
        rows = {r["name"]: r for r in out["sources"]}
        assert rows["ddg"]["status"] == "ok" and rows["ddg"]["results"] == 2
        assert rows["bing"]["status"] == "blocked" and rows["bing"]["detail"] == "HTTP 429"
        assert "bing" in out["note"]

    def test_several_queries_say_which_found_each_result(self, monkeypatch):
        calls = _stub(monkeypatch, {"ddg": [SearchResult("A", "https://a.example/")]})
        out = asyncio.run(tool.run(["one", "two", "One "]))
        assert out["queries"] == ["one", "two"] and sorted(calls) == ["one", "two"]
        assert out["results"][0]["q"] == [0, 1]
        assert "Repeated" in out["note"]

    def test_a_json_list_string_is_several_queries(self, monkeypatch):
        _stub(monkeypatch, {"ddg": [SearchResult("A", "https://a.example/")]})
        assert asyncio.run(tool.run('["one", "two"]'))["queries"] == ["one", "two"]

    def test_queries_above_the_cap_are_named_not_run(self, monkeypatch):
        calls = _stub(monkeypatch, {"ddg": [SearchResult("A", "https://a.example/")]})
        out = asyncio.run(tool.run([f"q{i}" for i in range(tool.MAX_QUERIES + 2)]))
        assert len(set(calls)) == tool.MAX_QUERIES
        assert f"q{tool.MAX_QUERIES + 1}" in out["note"]

    def test_bad_arguments_are_errors_in_the_answer(self):
        assert asyncio.run(tool.run([]))["success"] is False
        assert "timelimit" in asyncio.run(tool.run(["q"], timelimit="x"))["error"]

    def test_an_empty_answer_says_it_is_not_evidence(self, monkeypatch):
        _stub(monkeypatch, {}, reasons={"ddg": "HTTP 403", "brave": "answered with no results"})
        out = asyncio.run(tool.run(["q"]))
        assert out["results"] == [] and "not evidence" in out["note"]

    def test_a_complete_answer_is_cached_and_refresh_skips_the_cache(self, monkeypatch):
        calls = _stub(monkeypatch, {"ddg": [SearchResult("A", "https://a.example/")]})
        first = asyncio.run(tool.run(["q"]))
        second = asyncio.run(tool.run(["q"]))
        assert len(calls) == 1
        assert second["results"] == first["results"] and "search cache" in second["note"]
        asyncio.run(tool.run(["q"], refresh=True))
        assert len(calls) == 2

    def test_an_answer_with_a_blocked_source_is_not_cached(self, monkeypatch):
        calls = _stub(monkeypatch, {"ddg": [SearchResult("A", "https://a.example/")]},
                      reasons={"bing": "HTTP 429"})
        asyncio.run(tool.run(["q"]))
        asyncio.run(tool.run(["q"]))
        assert len(calls) == 2

    def test_a_crash_in_the_pipeline_is_reported_not_raised(self, monkeypatch):
        from tempdesk_metasearch import pipeline

        async def boom(*a, **k):
            raise RuntimeError("kaput")

        monkeypatch.setattr(pipeline, "run_search", boom)
        out = asyncio.run(tool.run(["q"]))
        assert out == {"success": False, "queries": ["q"], "error": "RuntimeError: kaput"}

    def test_describe_lists_every_source(self):
        names = {s["name"] for s in tool.describe()["sources"]}
        assert {"ddg", "google", "mojeek", "startpage", "gdelt", "wikidata", "wayback"} <= names


class TestCache:
    def test_a_stored_answer_comes_back_until_it_expires(self, monkeypatch):
        key = cache.key_for(["x", 1])
        cache.put(key, {"a": 1})
        assert cache.get(key)[0] == {"a": 1}
        monkeypatch.setattr(cache, "TTL_S", -1)
        assert cache.get(key) is None

    def test_the_oldest_answers_go_above_the_size_cap(self, monkeypatch):
        monkeypatch.setattr(cache, "MAX_BYTES", 300)
        for i in range(5):
            cache.put(f"k{i}", {"body": "x" * 100})
            time.sleep(0.01)
        assert cache.get("k0") is None and cache.get("k4") is not None

    def test_an_unusable_directory_is_ignored(self, monkeypatch, tmp_path):
        blocker = tmp_path / "file"
        blocker.write_text("")
        monkeypatch.setattr(cache, "CACHE_DIR", blocker / "sub")
        cache.put("k", {"a": 1})
        assert cache.get("k") is None


class TestBatching:
    def test_as_list(self):
        assert batching.as_list(None) == []
        assert batching.as_list("one") == ["one"]
        assert batching.as_list('["a", "b"]') == ["a", "b"]
        assert batching.as_list(["a", " ", "b"]) == ["a", "b"]

    def test_dedupe_ignores_case_and_spacing(self):
        assert batching.dedupe(["A b", "a  B", "c"]) == (["A b", "c"], ["a  B"])


class TestPacing:
    def test_retry_after_is_kept_per_host(self):
        asyncio.run(pacing.record("https://api.crossref.org/works", 429, "30"))
        assert 25 < pacing.retry_after_left("api.crossref.org") <= 30
        assert pacing.retry_after_left("www.wikidata.org") == 0

    def test_retry_after_is_capped_and_ignored_on_success(self):
        asyncio.run(pacing.record("https://a.example/", 503, "999999"))
        assert pacing.retry_after_left("a.example") <= 3600
        asyncio.run(pacing.record("https://b.example/", 200, "60"))
        assert pacing.retry_after_left("b.example") == 0


class TestRegister:
    def test_the_two_tools_are_registered_and_google_uses_render_fetch(self, monkeypatch):
        fastmcp = pytest.importorskip("fastmcp")
        from tempdesk_metasearch import fetch as fetch_mod, register

        async def render(url, headers=None):
            return {"status": 200, "final_url": url, "html": ""}

        mcp = fastmcp.FastMCP("t")
        register(mcp, render)
        names = {t.name for t in asyncio.run(mcp.get_tools()).values()}
        assert {"web_search", "list_search_sources"} <= names
        assert fetch_mod._RENDER_FETCH is render


def test_importing_the_package_loads_nothing_heavy():
    """The server is in the desk's warm snapshot: importing must not pull in the HTTP clients."""
    code = ("import sys, tempdesk_metasearch; heavy = [m for m in ('httpx', 'selectolax', "
            "'curl_cffi', 'wreq', 'fastmcp', 'pydantic', 'concurrent.futures.process') "
            "if m in sys.modules]; print(heavy)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"
