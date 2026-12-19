"""Live smoke test of every metasearch source. Uses the network; not collected by pytest.

    python tests/smoke_metasearch.py                       # the two default queries
    python tests/smoke_metasearch.py "query" ... [--browser] [--json]

Each query runs once over all sources (no cache), as one `web_search` call would. The table
gives each source's status per query. The archives only answer about a host, so a third call
asks them about `intellexa.com`. `--browser` sends Google through `tempdesk_browser`'s
`render_fetch` (needs that package and its browser); without it Google is "not applicable".
At the end: the peak RSS of this process and of its Anubis solver workers.

Keep live runs small so the machine's address is not flagged: each query is one request per
source (plus Bing's cookie page, Brave's link resolution and a Startpage/Mojeek challenge),
nothing is retried, and the calls are `--gap` seconds apart (default 60). Use `--sources` to
check a few sources; full coverage belongs on a private desk over Tor.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import resource
import sys
import time

DEFAULT_QUERIES = ["Intellexa sanctions", "predator spyware greece"]
ARCHIVE_QUERY = "intellexa.com"


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("queries", nargs="*", default=DEFAULT_QUERIES)
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--sources", default="", help="comma-separated source names")
    parser.add_argument("--gap", type=float, default=60.0, help="seconds between calls")
    parser.add_argument("--no-archive", action="store_true", help="skip the archive host call")
    args = parser.parse_args()

    from tempdesk_metasearch import fetch, tool
    from tempdesk_metasearch.sources import SOURCES

    if args.browser:
        from tempdesk_browser.fetch import render_fetch

        fetch.set_render_fetch(render_fetch)

    only_sources = [n for n in args.sources.split(",") if n] or None
    runs = [(q, only_sources) for q in args.queries[:2]]
    if not args.no_archive:
        runs.append((ARCHIVE_QUERY, ["wayback", "archive_today"]))
    table: dict[str, dict[str, str]] = {}
    answers = []
    for n, (query, only) in enumerate(runs):
        if n:
            await asyncio.sleep(args.gap)
        started = time.monotonic()
        answer = await tool.run([query], sources=only, max_results=15, refresh=True)
        answers.append(answer)
        took = time.monotonic() - started
        print(f"\n== {query!r}: {len(answer.get('results', []))} results in {took:.1f} s"
              + ("" if answer.get("success") else f"  FAILED: {answer.get('error')}"))
        for row in answer.get("sources", []):
            cell = row["status"] if row["status"] == "ok" else f"{row['status']}: {row.get('detail', '')}"
            if row["status"] == "ok":
                cell += f" ({row['results']})"
            table.setdefault(row["name"], {})[query] = cell
        for r in answer.get("results", [])[:5]:
            print(f"  {r['rank']:>2}. {r['title'][:70]}  <{r['url'][:80]}>  [{', '.join(r['sources'])}]")

    print("\n== per source")
    for name in SOURCES:
        cells = table.get(name, {})
        print(f"{name:14} " + " | ".join(f"{q[:24]}: {c[:90]}" for q, c in cells.items()))

    own = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    kids = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    print(f"\npeak RSS: this process {own:.0f} MiB, largest child (solver worker) {kids:.0f} MiB")
    if args.json:
        json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
