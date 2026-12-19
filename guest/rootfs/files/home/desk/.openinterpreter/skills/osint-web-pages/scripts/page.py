#!/usr/bin/env python3
"""page.py - read a public web page the way an investigator needs it, without a browser.

Commands:
  fetch URL      status, final URL after redirects, response headers, title, meta and OpenGraph tags,
                 canonical URL, JSON-LD, counts of links/scripts/forms, page language
  embedded URL   JSON data embedded in the page source: application/ld+json, __NEXT_DATA__ (Next.js),
                 __NUXT__ / window.__INITIAL_STATE__ / __APOLLO_STATE__ style assignments, ytInitialData,
                 ytInitialPlayerResponse, ytcfg, and any <script type="application/json"> block
  links URL      every link on the page with its text, split into internal and external
  --save FILE    (any command) also write the raw HTML to FILE, e.g. <case>/sources/page.html

Sources: only the URL you give it (this request DOES touch the target site).
Python 3 standard library only. JSON on stdout; errors on stderr with exit code 1. The page is parsed, never run.
"""
import argparse
import datetime as dt
import gzip
import html.parser
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
TIMEOUT = 60
MAX_BLOB = 200_000  # characters of each embedded blob printed; use --full to print everything


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def out(obj):
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    print()


def fetch(url):
    last = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                status, final, headers, body = r.status, r.geturl(), dict(r.headers), r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < 2:
                time.sleep(5 * (i + 1))
                last = f"HTTP {e.code}"
                continue
            status, final, headers, body = e.code, url, dict(e.headers), e.read()
            break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = str(e)
            if i < 2:
                time.sleep(5 * (i + 1))
    else:
        die(f"could not fetch {url}: {last}")
    enc = {k.lower(): v for k, v in headers.items()}.get("content-encoding", "")
    if "gzip" in enc:
        body = gzip.decompress(body)
    elif "deflate" in enc:
        body = zlib.decompress(body)
    ctype = {k.lower(): v for k, v in headers.items()}.get("content-type", "")
    m = re.search(r"charset=([\w-]+)", ctype) or re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', body[:4000])
    charset = m.group(1) if m else "utf-8"
    if isinstance(charset, bytes):
        charset = charset.decode()
    try:
        text = body.decode(charset, "replace")
    except LookupError:
        text = body.decode("utf-8", "replace")
    return status, final, headers, text


class Parser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.meta, self.links, self.scripts, self.forms = "", [], [], [], 0
        self.lang, self.canonical, self._in = None, None, None
        self._buf, self._attrs = [], {}

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "html":
            self.lang = a.get("lang")
        elif tag == "title":
            self._in, self._buf = "title", []
        elif tag == "meta":
            key = a.get("property") or a.get("name") or a.get("itemprop") or a.get("http-equiv")
            if key and "content" in a:
                self.meta.append({"key": key, "content": a["content"]})
        elif tag == "link" and "canonical" in a.get("rel", "").split():
            self.canonical = a.get("href")
        elif tag == "a" and a.get("href"):
            self._in, self._buf, self._attrs = "a", [], a
        elif tag == "script":
            self._in, self._buf, self._attrs = "script", [], a
        elif tag == "form":
            self.forms += 1

    def handle_data(self, data):
        if self._in:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "title" and self._in == "title":
            self.title = " ".join("".join(self._buf).split())
        elif tag == "a" and self._in == "a":
            self.links.append({"href": self._attrs.get("href"), "text": " ".join("".join(self._buf).split())[:200],
                               "rel": self._attrs.get("rel") or None})
        elif tag == "script" and self._in == "script":
            self.scripts.append({"type": self._attrs.get("type", ""), "id": self._attrs.get("id", ""),
                                 "src": self._attrs.get("src", ""), "text": "".join(self._buf)})
        else:
            return
        self._in = None


def parse(text):
    p = Parser()
    try:
        p.feed(text)
    except Exception as e:  # noqa: BLE001 - broken HTML should not stop us
        print(f"warning: HTML parser stopped early: {e}", file=sys.stderr)
    return p


def json_after(text, marker):
    """Brace-match the JSON object or array that follows `marker` in the source."""
    out_ = []
    for m in re.finditer(re.escape(marker), text):
        i = m.end()
        while i < len(text) and text[i] not in "{[":
            if text[i] not in " \t\r\n=:(":
                break
            i += 1
        if i >= len(text) or text[i] not in "{[":
            continue
        depth, instr, esc = 0, None, False
        for j in range(i, min(len(text), i + 20_000_000)):
            ch = text[j]
            if instr:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == instr:
                    instr = None
            elif ch in "\"'":
                instr = ch
            elif ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
                if depth == 0:
                    try:
                        out_.append(json.loads(text[i:j + 1]))
                    except json.JSONDecodeError:
                        pass
                    break
    return out_


MARKERS = ["ytInitialData", "ytInitialPlayerResponse", "ytcfg.set(", "window.__INITIAL_STATE__",
           "window.__PRELOADED_STATE__", "window.__APOLLO_STATE__", "window.__NUXT__", "window.__remixContext",
           "window.__DATA__", "window.__INITIAL_DATA__"]


def trim(obj, full):
    s = json.dumps(obj, ensure_ascii=False)
    if full or len(s) <= MAX_BLOB:
        return obj
    return {"_truncated": True, "_chars": len(s), "top_level_keys": list(obj)[:100] if isinstance(obj, dict) else None,
            "preview": s[:4000]}


def save(a, text):
    if a.save:
        with open(a.save, "w", encoding="utf-8") as f:
            f.write(text)


def cmd_fetch(a):
    status, final, headers, text = fetch(a.url)
    save(a, text)
    p = parse(text)
    ld = []
    for s in p.scripts:
        if s["type"].lower() == "application/ld+json":
            try:
                ld.append(json.loads(s["text"]))
            except json.JSONDecodeError:
                ld.append({"_unparsed": s["text"][:2000]})
    host = urllib.parse.urlparse(final).netloc
    ext = [l for l in p.links if urllib.parse.urlparse(urllib.parse.urljoin(final, l["href"])).netloc not in ("", host)]
    out({"retrieved_at": now(), "source_url": a.url, "final_url": final, "status": status, "headers": headers,
         "title": p.title, "lang": p.lang, "canonical": p.canonical, "meta": p.meta, "json_ld": ld,
         "counts": {"links": len(p.links), "external_links": len(ext), "scripts": len(p.scripts),
                    "external_scripts": sorted({urllib.parse.urlparse(urllib.parse.urljoin(final, s["src"])).netloc
                                                for s in p.scripts if s["src"]}),
                    "forms": p.forms, "html_chars": len(text)},
         "saved_to": a.save})


def cmd_embedded(a):
    status, final, headers, text = fetch(a.url)
    save(a, text)
    p = parse(text)
    blobs = []
    for s in p.scripts:
        t = s["type"].lower()
        if t in ("application/ld+json", "application/json") or s["id"] == "__NEXT_DATA__":
            try:
                blobs.append({"kind": s["id"] or t, "data": trim(json.loads(s["text"]), a.full)})
            except json.JSONDecodeError:
                pass
    for m in MARKERS:
        if m in text:
            for obj in json_after(text, m):
                blobs.append({"kind": m.rstrip("(").removeprefix("window."), "data": trim(obj, a.full)})
    out({"retrieved_at": now(), "source_url": a.url, "final_url": final, "status": status, "count": len(blobs),
         "blobs": blobs, "saved_to": a.save,
         "note": None if blobs else "no embedded JSON found; the page may load its data later via XHR: "
                                    "use netcapture.py to see those requests"})


def cmd_links(a):
    status, final, headers, text = fetch(a.url)
    save(a, text)
    p = parse(text)
    host = urllib.parse.urlparse(final).netloc
    internal, external, seen = [], [], set()
    for l in p.links:
        u = urllib.parse.urljoin(final, l["href"])
        if not u.startswith(("http://", "https://")) or u in seen:
            continue
        seen.add(u)
        rec = {"url": u, "text": l["text"], "rel": l["rel"]}
        (internal if urllib.parse.urlparse(u).netloc == host else external).append(rec)
    out({"retrieved_at": now(), "source_url": a.url, "final_url": final, "status": status,
         "internal": internal, "external": external})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    for name, f, h in (("fetch", cmd_fetch, "page summary: status, headers, title, meta/OpenGraph, JSON-LD"),
                       ("embedded", cmd_embedded, "JSON data embedded in the page source"),
                       ("links", cmd_links, "all links, internal and external")):
        x = s.add_parser(name, help=h)
        x.add_argument("url")
        x.add_argument("--save", help="also write the raw HTML to this file")
        if name == "embedded":
            x.add_argument("--full", action="store_true", help=f"print blobs longer than {MAX_BLOB} chars in full")
        x.set_defaults(f=f)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
