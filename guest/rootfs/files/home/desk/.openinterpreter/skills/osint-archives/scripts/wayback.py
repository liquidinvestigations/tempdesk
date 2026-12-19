#!/usr/bin/env python3
"""wayback.py - find and fetch archived copies of web pages.

Sources (public, no key):
  - Internet Archive Wayback CDX API     https://web.archive.org/cdx/search/cdx
  - Wayback availability API             https://archive.org/wayback/available
  - Wayback raw snapshots (id_ suffix)   https://web.archive.org/web/<ts>id_/<url>
  - Wayback Save Page Now (anonymous)    https://web.archive.org/save/<url>   (PUBLIC: anyone can see the capture)
  - Common Crawl index API               https://index.commoncrawl.org/

Python 3 standard library only. Output is JSON on stdout; errors go to stderr with exit code 1.
Files are saved to <case>/sources/ when --case or OSINT_CASE is set, else /home/desk/Desktop/archives/.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
TIMEOUT = 60


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def http(url, headers=None, tries=3, raw=False, follow=True):
    """GET with retries on 429/5xx and network errors. Returns (status, headers, body, final url)."""
    h = {"User-Agent": UA}
    h.update(headers or {})
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=h)
            opener = urllib.request.build_opener() if follow else urllib.request.build_opener(_NoRedirect)
            with opener.open(req, timeout=TIMEOUT) as r:
                return r.status, dict(r.headers), r.read(), r.geturl()
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code} for {url}"
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(5 * (i + 1) * (3 if e.code == 429 else 1))
                continue
            if raw or (not follow and 300 <= e.code < 400):
                return e.code, dict(e.headers), e.read(), url
            die(last)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = f"{e} for {url}"
            if i < tries - 1:
                time.sleep(5 * (i + 1))
    die(last)


def out(obj):
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    print()


def snap_url(ts, original, raw=False):
    return f"https://web.archive.org/web/{ts}{'id_' if raw else ''}/{original}"


def cmd_snapshots(a):
    q = {"url": a.url, "output": "json", "limit": str(a.limit)}
    if a.from_:
        q["from"] = a.from_
    if a.to:
        q["to"] = a.to
    if a.match:
        q["matchType"] = a.match
    if a.collapse:
        q["collapse"] = a.collapse
    if a.status:
        q["filter"] = f"statuscode:{a.status}"
    api = "https://web.archive.org/cdx/search/cdx?" + urllib.parse.urlencode(q)
    _, _, body, _ = http(api)
    rows = json.loads(body) if body.strip() else []
    recs = []
    if rows:
        keys = rows[0]
        for r in rows[1:]:
            d = dict(zip(keys, r))
            d["view_url"] = snap_url(d["timestamp"], d["original"])
            d["raw_url"] = snap_url(d["timestamp"], d["original"], raw=True)
            d["source_url"] = api
            recs.append(d)
    out({"retrieved_at": now(), "query": a.url, "count": len(recs), "snapshots": recs})


def cmd_closest(a):
    q = {"url": a.url}
    if a.at:
        q["timestamp"] = a.at
    api = "https://archive.org/wayback/available?" + urllib.parse.urlencode(q)
    _, _, body, _ = http(api)
    d = json.loads(body).get("archived_snapshots", {}).get("closest")
    if d:
        m = re.match(r"https?://web\.archive\.org/web/\d{14}/(.*)", d.get("url", ""))
        d["raw_url"] = snap_url(d["timestamp"], m.group(1) if m else a.url, raw=True)
        d["source_url"] = api
    out({"retrieved_at": now(), "query": a.url, "at": a.at, "closest": d,
         "note": None if d else "no snapshot found (try `snapshots` with --match prefix)"})


def out_dir(a):
    case = a.case or os.environ.get("OSINT_CASE")
    return a.out_dir or (os.path.join(case, "sources") if case else "/home/desk/Desktop/archives")


def cmd_raw(a):
    url = snap_url(a.timestamp, a.url, raw=True)
    status, headers, body, final = http(url)
    d = out_dir(a)
    os.makedirs(d, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", re.sub(r"^https?://", "", a.url))[:80]
    path = os.path.join(d, f"wayback-{a.timestamp}-{slug}")
    with open(path, "wb") as f:
        f.write(body)
    out({"retrieved_at": now(), "source_url": url, "final_url": final, "status": status,
         "memento_datetime": headers.get("Memento-Datetime") or headers.get("memento-datetime"),
         "content_type": headers.get("Content-Type") or headers.get("content-type"), "bytes": len(body),
         "sha256": hashlib.sha256(body).hexdigest(), "saved_to": path})


def cmd_save(a):
    url = "https://web.archive.org/save/" + a.url
    print("note: Save Page Now captures are public; the target site sees a request from the Internet Archive.",
          file=sys.stderr)
    status, headers, body, final = http(url, tries=2, raw=True, follow=False)
    loc = headers.get("Location") or headers.get("location") or ""
    cloc = headers.get("Content-Location") or headers.get("content-location")
    archived = None
    if re.search(r"/web/\d{14}", loc):
        archived = urllib.parse.urljoin("https://web.archive.org/", loc)
    elif cloc:
        archived = "https://web.archive.org" + cloc
    else:
        m = re.search(rb"/web/(\d{14})/", body or b"")
        if m:
            archived = snap_url(m.group(1).decode(), a.url)
    if not archived:
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", " ",
                      (body or b"").decode("utf-8", "replace"))))
        m = re.search(r"Sorry (.{0,300}?)(Please email|Return to)", text)
        if m:
            die(f"Wayback refused (HTTP {status}): {m.group(1).strip()}")
        die(f"save request returned HTTP {status}; no capture URL found (rate limited or blocked). "
            "Wait a minute and retry, or use the form at https://web.archive.org/save in the browser.")
    ts = re.search(r"/web/(\d{14})", archived).group(1)
    out({"retrieved_at": now(), "source_url": url, "status": status, "archived_url": archived,
         "capture_timestamp": ts,
         "note": "If the timestamp is older than a few minutes, the Wayback Machine returned an existing recent "
                 "capture instead of making a new one; cite it with its own timestamp."})


def cmd_commoncrawl(a):
    _, _, body, _ = http("https://index.commoncrawl.org/collinfo.json")
    colls = json.loads(body)[: a.indexes]
    recs = []
    for c in colls:
        api = c["cdx-api"] + "?" + urllib.parse.urlencode({"url": a.url, "output": "json", "limit": str(a.limit)})
        status, _, b, _ = http(api, raw=True)
        if status == 404:  # no captures in this crawl
            continue
        if status != 200:
            print(f"warning: {c['id']} returned HTTP {status}", file=sys.stderr)
            continue
        for line in b.decode("utf-8", "replace").splitlines():
            if line.strip():
                d = json.loads(line)
                d["crawl"] = c["id"]
                d["source_url"] = api
                recs.append(d)
        time.sleep(1)
    out({"retrieved_at": now(), "query": a.url, "crawls_checked": [c["id"] for c in colls],
         "count": len(recs), "captures": recs,
         "note": "Each capture is a WARC record (filename, offset, length). Get the bytes with: "
                 "curl -r OFFSET-END https://data.commoncrawl.org/FILENAME | gunzip  (END = OFFSET+LENGTH-1)"})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("snapshots", help="list Wayback captures of a URL (CDX API)")
    x.add_argument("url")
    x.add_argument("--from", dest="from_", help="YYYY[MMDDhhmmss]")
    x.add_argument("--to", help="YYYY[MMDDhhmmss]")
    x.add_argument("--limit", type=int, default=50, help="max rows; negative = the most recent N")
    x.add_argument("--match", choices=["exact", "prefix", "host", "domain"], help="prefix = every URL under it")
    x.add_argument("--collapse", default="digest",
                   help="CDX collapse field; default 'digest' skips identical copies; pass '' to keep all")
    x.add_argument("--status", help="only captures with this HTTP status, e.g. 200")
    x.set_defaults(f=cmd_snapshots)
    x = s.add_parser("closest", help="the capture closest to a date")
    x.add_argument("url")
    x.add_argument("--at", help="YYYYMMDD[hhmmss]; default: most recent")
    x.set_defaults(f=cmd_closest)
    x = s.add_parser("raw", help="download the original bytes of one capture")
    x.add_argument("url")
    x.add_argument("timestamp", help="14-digit timestamp from `snapshots`")
    x.add_argument("--case", help="case folder; saves to <case>/sources/ (default: $OSINT_CASE)")
    x.add_argument("--out-dir", help="explicit output folder")
    x.set_defaults(f=cmd_raw)
    x = s.add_parser("save", help="ask the Wayback Machine to capture a URL now (public!)")
    x.add_argument("url")
    x.set_defaults(f=cmd_save)
    x = s.add_parser("commoncrawl", help="look a URL up in recent Common Crawl indexes")
    x.add_argument("url", help="URL; a trailing * means prefix, e.g. example.com/news/*")
    x.add_argument("--indexes", type=int, default=3, help="how many recent crawls to check (default 3)")
    x.add_argument("--limit", type=int, default=20)
    x.set_defaults(f=cmd_commoncrawl)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
