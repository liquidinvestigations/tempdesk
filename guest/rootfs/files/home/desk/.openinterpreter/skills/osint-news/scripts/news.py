#!/usr/bin/env python3
"""News monitoring: GDELT DOC 2.0 search, Google News RSS search, and any RSS/Atom feed.

Sources and endpoints:
  GDELT DOC 2.0   https://api.gdeltproject.org/api/v2/doc/doc?query=...&mode=...&format=json
                  Worldwide online news, about 65 languages (machine-translated), rolling last 3 months.
                  Rate limit: one request every 5 seconds per IP; this script waits 10 s between its own
                  calls (shared stamp file in /tmp) and backs off on HTTP 429.
  Google News     https://news.google.com/rss/search?q=...&hl=..&gl=..&ceid=..   (RSS, about 100 items)
  RSS / Atom      any feed URL (RSS 2.0, RSS 1.0/RDF, Atom)

Standard library only. JSON on stdout, errors on stderr with exit code 1. Never executes fetched content.
"""
import argparse
import datetime
import email.utils
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
TIMEOUT = 60
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_GAP = 10  # seconds between GDELT calls (documented limit is 5; 5 still got 429s when tested)
STAMP = os.path.join(tempfile.gettempdir(), "osint-news-gdelt.stamp")


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def emit(obj):
    print(json.dumps(obj, indent=1, ensure_ascii=False))


def http(url, waits=(15, 30, 60), pace=None):
    for attempt in range(len(waits) + 1):
        if pace:
            pace()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < len(waits):
                print(f"HTTP {e.code}, retrying in {waits[attempt]} s", file=sys.stderr)
                time.sleep(waits[attempt])
                continue
            raise RuntimeError(f"HTTP {e.code} from {url}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < len(waits):
                time.sleep(waits[attempt])
                continue
            raise RuntimeError(f"network error for {url}: {e}") from None


def gdelt_pace():
    try:
        last = os.path.getmtime(STAMP)
    except OSError:
        last = 0
    wait = GDELT_GAP - (time.time() - last)
    if wait > 0:
        time.sleep(wait)
    with open(STAMP, "w"):
        pass


def gdelt_date(s):
    # 20261124T234500Z -> 2026-11-24T23:45:00Z
    try:
        return datetime.datetime.strptime(s, "%Y%m%dT%H%M%SZ").strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return s


def cmd_gdelt(a):
    params = {"query": a.query, "mode": a.mode, "format": "json"}
    if a.start:
        params["startdatetime"] = a.start
        if a.end:
            params["enddatetime"] = a.end
    else:
        params["timespan"] = a.timespan
    if a.mode == "artlist":
        params["maxrecords"] = str(a.max)
        if a.sort:
            params["sort"] = a.sort
    url = GDELT + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
    raw = http(url, waits=(30, 60, 120), pace=gdelt_pace).decode("utf-8", "replace").strip()
    if not raw.startswith("{"):
        fail(f"GDELT answered with text, not JSON (bad query syntax?): {raw[:300]}")
    data = json.loads(raw)
    out = {"query": a.query, "mode": a.mode, "api_url": url, "retrieved_at": now()}
    if a.mode == "artlist":
        out["articles"] = [{
            "title": x.get("title"), "domain": x.get("domain"), "language": x.get("language"),
            "sourcecountry": x.get("sourcecountry"), "seen": gdelt_date(x.get("seendate")),
            "image": x.get("socialimage") or None, "source_url": x.get("url"),
        } for x in data.get("articles", [])]
        if not out["articles"]:
            out["note"] = "no matches (GDELT returns {} for zero results)"
    else:
        series = []
        for s in data.get("timeline", []):
            series.append({"series": s.get("series"),
                           "points": [{"date": gdelt_date(p.get("date")), "value": p.get("value")}
                                      for p in s.get("data", [])]})
        out["timeline"] = series
        out["source_url"] = url
        out["value_note"] = ("timelinevol: % of all monitored articles matching" if a.mode == "timelinevol"
                             else "timelinetone: average tone, negative = negative coverage")
    emit(out)


# ------------------------------------------------------------------ feeds
def local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def child_text(el, *names):
    for c in el:
        if local(c.tag) in names and (c.text or "").strip():
            return c.text.strip()
    return None


def iso(s):
    if not s:
        return None
    try:
        return email.utils.parsedate_to_datetime(s).astimezone(datetime.timezone.utc).isoformat()
    except (TypeError, ValueError):
        return s  # Atom dates are already ISO 8601


def parse_feed(blob):
    try:
        root = ET.fromstring(blob)
    except ET.ParseError as e:
        raise RuntimeError(f"not an RSS/Atom feed: {e}") from None
    items = []
    feed_title = None
    for el in root.iter():
        name = local(el.tag)
        if name in ("channel", "feed") and feed_title is None:
            feed_title = child_text(el, "title")
        if name == "item":  # RSS 2.0 and RSS 1.0
            src = next((c for c in el if local(c.tag) == "source"), None)
            items.append({
                "title": child_text(el, "title"),
                "published": iso(child_text(el, "pubDate", "date")),
                "publisher": (src.text.strip() if src is not None and src.text else None),
                "publisher_url": src.get("url") if src is not None else None,
                "summary": child_text(el, "description"),
                "source_url": child_text(el, "link") or child_text(el, "guid"),
            })
        elif name == "entry":  # Atom
            link = None
            for c in el:
                if local(c.tag) == "link" and c.get("rel", "alternate") == "alternate":
                    link = c.get("href")
                    break
            author = next((child_text(c, "name") for c in el if local(c.tag) == "author"), None)
            items.append({
                "title": child_text(el, "title"),
                "published": child_text(el, "published", "updated"),
                "publisher": author,
                "summary": child_text(el, "summary", "content"),
                "source_url": link,
            })
    return feed_title, items


def cmd_rss(a):
    try:
        title, items = parse_feed(http(a.url))
    except RuntimeError as e:
        fail(str(e))
    emit({"feed": title, "feed_url": a.url, "retrieved_at": now(), "count": len(items),
          "items": items[: a.max]})


def cmd_gnews(a):
    q = a.query + (f" when:{a.when}" if a.when else "")
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": q, "hl": a.hl, "gl": a.gl, "ceid": f"{a.gl}:{a.hl.split('-')[0]}"})
    try:
        title, items = parse_feed(http(url))
    except RuntimeError as e:
        fail(str(e) + " (Google often blocks Tor exits; use the gdelt subcommand instead)")
    for it in items:
        it["summary"] = None  # Google's description is just the title as HTML
    emit({"query": q, "feed_url": url, "retrieved_at": now(), "count": len(items),
          "note": "source_url is a news.google.com redirect; open it in the browser to reach the article",
          "items": items[: a.max]})


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("gdelt", help="search world news with GDELT DOC 2.0")
    s.add_argument("query", help='GDELT query, e.g. \'"predator spyware" sourcecountry:greece\'')
    s.add_argument("--mode", choices=["artlist", "timelinevol", "timelinetone"], default="artlist")
    s.add_argument("--timespan", default="1w", help="e.g. 24h, 1w, 1m, 3m (max about 3 months)")
    s.add_argument("--start", help="YYYYMMDDHHMMSS instead of --timespan")
    s.add_argument("--end", help="YYYYMMDDHHMMSS (with --start)")
    s.add_argument("--max", type=int, default=75, help="artlist: up to 250")
    s.add_argument("--sort", choices=["datedesc", "dateasc", "tonedesc", "toneasc", "hybridrel"])
    s.set_defaults(fn=cmd_gdelt)
    s = sub.add_parser("rss", help="read any RSS or Atom feed")
    s.add_argument("url")
    s.add_argument("--max", type=int, default=100)
    s.set_defaults(fn=cmd_rss)
    s = sub.add_parser("gnews", help="Google News search (RSS)")
    s.add_argument("query")
    s.add_argument("--hl", default="en-US", help="interface language, e.g. el, de, en-GB")
    s.add_argument("--gl", default="US", help="edition country, e.g. GR, DE, GB")
    s.add_argument("--when", help="limit age, e.g. 1d, 7d, 1y")
    s.add_argument("--max", type=int, default=100)
    s.set_defaults(fn=cmd_gnews)
    a = p.parse_args()
    try:
        a.fn(a)
    except RuntimeError as e:
        fail(str(e))


if __name__ == "__main__":
    main()
