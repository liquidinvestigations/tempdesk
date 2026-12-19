"""`web_search` and `list_search_sources`: arguments, cache, admission, the answer.

The tools are registered on the hosting server's FastMCP instance by
:func:`tempdesk_metasearch.register`, and :func:`run` is also what the command line calls.

The answer, a plain dict:

* `results`: `rank`, `title`, `url`, `snippet`, `sources` (the sources that returned the URL:
  the corroboration), `kind` (web, news, reference, archive), `published` when known, and `q`
  (the indexes of the queries that found it) when several queries were asked.
* `sources`: one row per source asked, `name`, `kind`, `status` (`ok`, `blocked`, `no results`,
  `not applicable`, `skipped` (this desk's own request spacing), `error`), `results`, `ms` and `detail` (the reason when not ok). A blocked
  source is missing from the results: the agent can name what it could not search.
* `note`: query corrections, and the instruction to read the pages before relying on them.
"""

from __future__ import annotations

import logging
import os
import re
import time

from tempdesk_metasearch import batching, cache

log = logging.getLogger(__name__)

MAX_QUERIES = int(os.getenv("METASEARCH_MAX_QUERIES", "5"))
MAX_ALLOWED_RESULTS = int(os.getenv("METASEARCH_MAX_ALLOWED_RESULTS", "40"))
REASON_CHARS = 200

WEB_SEARCH_DESCRIPTION = (
    "Search the open web from several angles at once. Pass `queries` as a list, for example "
    "[\"Intellexa sanctions\", \"Predator spyware Greece\"]: every query runs across every source "
    "(DuckDuckGo, Brave, Yahoo, Bing, Google, Mojeek, Startpage, DuckDuckGo News, GDELT, Wikipedia, "
    "Wikidata, Crossref, and the Wayback Machine and archive.today for a host named in a query), "
    "and the results are merged into one ranked list. Each result names the sources that returned "
    "it; a page several sources agree on is better corroborated. The `sources` list in the answer "
    "says which sources were blocked or failed, so you can say what was not searched. Optional "
    "`sources` narrows the search (e.g. [\"gdelt\", \"ddg_news\"] for news, [\"wikidata\"] for "
    "entities, [\"wayback\"] for old versions of a site); `timelimit` d, w, m or y applies to the "
    "news sources and ddg_api. Snippets are short: open a result with read_page before citing it."
)

LIST_SOURCES_DESCRIPTION = (
    "The sources web_search can use, with their kind (web, news, reference, archive) and the "
    "hosts in cooldown after a refusal. Call it only to narrow a search to some sources."
)

_BLOCK_PATTERNS = re.compile(
    r"HTTP (403|429|451|202|5\d\d)|challenge|captcha|cooldown|rate cap|/sorry/|bot wall|"
    r"refused|Startpage Blocked|Access Denied|anomaly|solve failed|above the limit",
    re.IGNORECASE,
)


def short_reason(reason: str) -> str:
    text = " ".join(str(reason).split())
    return text if len(text) <= REASON_CHARS else text[: REASON_CHARS - 3] + "..."


def classify(reason: str) -> str:
    """The status of a source that came back empty, from its reason."""
    if not reason:
        return "ok"
    if reason.startswith("answered with no results") and "selector rot" not in reason:
        return "no results"
    if "names no host" in reason:
        return "not applicable"
    if re.search(r"\bpaced\b|rate cap", reason):
        # This desk's own spacing of requests, not the remote's refusal.
        return "skipped"
    if _BLOCK_PATTERNS.search(reason):
        return "blocked"
    if "no browser in this process" in reason:
        return "not applicable"
    return "error"


def _no_result_note(rows: list[dict]) -> str:
    failed = [r for r in rows if r["status"] in ("blocked", "error")]
    if not failed:
        return "No source returned a result for these queries."
    lines = [f"- {r['name']}: {r['status']}, {r['detail']}" for r in failed]
    return ("No source returned a result. An empty answer here is not evidence that the web has "
            "no answer. These sources were blocked or failed:\n" + "\n".join(lines))


async def run(queries: object = None, sources: object = None, max_results: int = 15,
              timelimit: str | None = None, refresh: bool = False) -> dict:
    """One `web_search` call. Never raises: failures are in the answer."""
    from tempdesk_metasearch import pipeline
    from tempdesk_metasearch.admission import Busy
    from tempdesk_metasearch.sources import SOURCES, resolve_sources

    asked = batching.as_list(queries)
    wanted, repeats = batching.dedupe(asked)
    over_cap, wanted = wanted[MAX_QUERIES:], wanted[:MAX_QUERIES]
    notes: list[str] = []
    if repeats:
        notes.append(f"Repeated queries were run once: {', '.join(repeats)}.")
    if over_cap:
        notes.append(f"Only {MAX_QUERIES} queries run per call; not run: {', '.join(over_cap)}.")
    if not wanted:
        return {"success": False, "error": "no query was given; pass one or more queries in `queries`"}
    if timelimit not in (None, "", "d", "w", "m", "y"):
        return {"success": False, "error": "timelimit must be one of 'd', 'w', 'm', 'y'"}
    timelimit = timelimit or None
    try:
        limit = max(1, min(int(max_results), MAX_ALLOWED_RESULTS))
    except (TypeError, ValueError):
        limit = 15
    requested = batching.as_list(sources) or None
    names, unknown = resolve_sources(requested)
    if unknown:
        notes.append(f"Unknown sources ignored: {', '.join(unknown)}.")

    key = cache.key_for(["web_search/1", wanted, names, limit, timelimit])
    if not refresh:
        hit = cache.get(key)
        if hit is not None:
            answer, stored = hit
            answer["note"] = " ".join(filter(None, [
                *notes, f"From the search cache of this desk, fetched "
                f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(stored))}; pass refresh=true to search again.",
                answer.get("note", "")]))
            return answer

    try:
        async with _gate().slot():
            outcome = await pipeline.run_search(wanted, requested_sources=requested,
                                                max_results=limit, timelimit=timelimit)
    except Busy as exc:
        return {"success": False, "queries": wanted, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - reported to the agent, not raised at it
        log.exception("metasearch failed")
        return {"success": False, "queries": wanted, "error": f"{type(exc).__name__}: {exc}"}

    several = len(wanted) > 1
    results = []
    for item in outcome.ranked:
        r = item.result
        row = {"rank": len(results) + 1, "title": r.title, "url": r.url,
               "snippet": (r.snippet or "")[:pipeline.SNIPPET_CHARS],
               "sources": sorted(set(r.engines)), "kind": r.kind or "web"}
        if r.published:
            row["published"] = r.published
        if several:
            forms = sorted({wanted.index(q) for q in item.matched_queries if q in wanted})
            if forms:
                row["q"] = forms
        results.append(row)

    rows = []
    for name in outcome.sources_used:
        reason = outcome.degraded_reasons.get(name, "") if name in outcome.degraded else ""
        count = outcome.source_counts.get(name, 0)
        status = "ok" if count else classify(reason or "answered with no results")
        row = {"name": name, "kind": SOURCES[name].kind, "status": status, "results": count,
               "ms": outcome.source_latency_ms.get(name, 0.0)}
        if status != "ok":
            row["detail"] = short_reason(reason or "answered with no results")
        rows.append(row)

    if results:
        notes.append("These are search snippets. Read the pages (read_page) before relying on or "
                     "citing them, and check the dates.")
    else:
        notes.append(_no_result_note(rows))
    blocked = [r["name"] for r in rows if r["status"] in ("blocked", "error")]
    if results and blocked:
        notes.append(f"Not searched because blocked or failed: {', '.join(blocked)}.")
    answer = {"success": True, "queries": wanted, "results": results, "sources": rows,
              "note": " ".join(notes)}
    if outcome.skipped_queries:
        answer["skipped_queries"] = outcome.skipped_queries
    if results and outcome.complete and not blocked:
        cache.put(key, answer)
    return answer


_GATE = None


def _gate():
    global _GATE
    if _GATE is None:
        from tempdesk_metasearch.admission import Gate

        _GATE = Gate()
    return _GATE


def describe() -> dict:
    """What `list_search_sources` answers."""
    from tempdesk_metasearch.fetch import cooldowns
    from tempdesk_metasearch.sources import ALL_KINDS, configured_sources, describe_sources

    return {"sources": describe_sources(), "kinds": list(ALL_KINDS),
            "configured": configured_sources(), "cooldowns": cooldowns(),
            "admission": _gate().state()}
