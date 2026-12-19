"""Command line: `python -m tempdesk_metasearch "query" ["another query" ...] [options]`.

Prints the `web_search` answer as JSON. There is no browser here, so Google is skipped.

  --sources ddg,bing,wikipedia   only these sources (default: all)
  --max 15                       results to return
  --timelimit d|w|m|y            news sources and ddg_api only
  --refresh                      search again instead of answering from the 24 h cache
  --list                         print the sources and exit
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tempdesk_metasearch",
                                description="Metasearch over web engines, news, reference and archive sources.")
    p.add_argument("queries", nargs="*", help="one or more queries")
    p.add_argument("--sources", help="comma-separated source names")
    p.add_argument("--max", type=int, default=15, dest="max_results")
    p.add_argument("--timelimit", choices=["d", "w", "m", "y"])
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--list", action="store_true", help="list the sources")
    p.add_argument("--verbose", action="store_true", help="log each source to stderr")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.ERROR, stream=sys.stderr,
                        format="%(levelname)s %(name)s: %(message)s")
    from tempdesk_metasearch import tool

    if a.list:
        print(json.dumps(tool.describe(), indent=1, ensure_ascii=False))
        return 0
    if not a.queries:
        p.error("give at least one query")
    sources = [s.strip() for s in a.sources.split(",")] if a.sources else None
    answer = asyncio.run(tool.run(a.queries, sources, a.max_results, a.timelimit, a.refresh))
    print(json.dumps(answer, indent=1, ensure_ascii=False))
    return 0 if answer.get("success") else 1


if __name__ == "__main__":
    sys.exit(main())
