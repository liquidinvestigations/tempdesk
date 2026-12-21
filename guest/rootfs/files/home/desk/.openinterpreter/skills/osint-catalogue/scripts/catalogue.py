#!/usr/bin/env python3
"""catalogue.py - the awesome-osint resource list as a searchable catalogue, with reachability per desk kind.

Data: ../references/catalogue.json (one record per list entry: id, section, name, url, description,
readme_line, kind, access, normal and private trial results, how to use it, next steps).
The verbatim list is ../references/awesome-osint/README.md (CC BY-SA 4.0, jivoi/awesome-osint).

  find WORDS...             entries whose name, description, section or url contain all the words
  section [NAME]            the sections with counts, or the entries of one section
  show ID|URL               one entry in full
  probe ID|URL... | --all   fetch entries now from this desk and classify the answer (ok, captcha, login-wall, ...)

Python 3 standard library only. Output is JSON on stdout.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "references", "catalogue.json")
sys.path.insert(0, os.path.join(HERE, "..", "..", "osint-tor", "scripts"))
import tor  # noqa: E402  (get, classify, title_of: the same block verdicts as tor.py probe)

PARKED = re.compile(r"domain (is|may be) for sale|buy this domain|this domain is parked|parked free|"
                    r"hugedomains|sedoparking|dan\.com/buy|afternic|godaddy\.com/forsale|domain expired|"
                    r"this site can.t be reached|account suspended|site not found", re.I)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def load():
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


def out(obj):
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")


def brief(e):
    keep = ("id", "section", "name", "url", "description", "kind", "access", "normal", "private", "how")
    return {k: e[k] for k in keep if k in e}


def cmd_find(a):
    words = [w.lower() for w in a.words]
    hits = [brief(e) for e in load()
            if all(w in " ".join([e["name"], e["description"], e["section"], e["url"]]).lower() for w in words)]
    out({"count": len(hits), "results": hits[: a.limit]})


def cmd_section(a):
    data = load()
    if not a.name:
        counts = {}
        for e in data:
            counts[e["section"]] = counts.get(e["section"], 0) + 1
        out({"sections": [{"section": s, "entries": n} for s, n in counts.items()]})
        return
    q = a.name.lower()
    hits = [brief(e) for e in data if q in e["section"].lower()]
    out({"count": len(hits), "results": hits})


def cmd_show(a):
    for e in load():
        if a.key in (e["id"], e["url"]):
            out(e)
            return
    sys.exit(f"no entry {a.key}")


SIGNALS = {
    "signup": re.compile(r"sign ?up|create (an |your )?account|register|join (now|free)", re.I),
    "pricing": re.compile(r"pricing|subscribe|subscription|premium|buy credits|plans? (and|&) pric|per month|/mo\b", re.I),
    "api": re.compile(r"\bapi\b|api key|developers?\b", re.I),
    "login": re.compile(r"log ?in|sign ?in", re.I),
}
FORM = re.compile(r"<form\b([^>]*)>(.*?)</form>", re.I | re.S)
ATTR = re.compile(r"""([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
INPUT = re.compile(r"<input\b([^>]*)>", re.I)
OPENSEARCH = re.compile(r"<link\b[^>]*opensearchdescription[^>]*>", re.I)


def attrs(s):
    return {m.group(1).lower(): next(g for g in m.groups()[1:] if g is not None) for m in ATTR.finditer(s)}


def search_template(base, html):
    """The first GET form with a text or search field, as a URL with {query}; None if the page has none."""
    for m in FORM.finditer(html[:400_000]):
        fa = attrs(m.group(1))
        if fa.get("method", "get").lower() != "get":
            continue
        params, field = [], None
        for im in INPUT.finditer(m.group(2)):
            ia = attrs(im.group(1))
            kind, name = ia.get("type", "text").lower(), ia.get("name")
            if not name:
                continue
            if kind in ("text", "search") and field is None:
                field = name
                params.append(f"{urllib.parse.quote(name)}={{query}}")
            elif kind == "hidden" and len(params) < 6:
                params.append(f"{urllib.parse.quote(name)}={urllib.parse.quote(ia.get('value', ''))}")
        if field:
            action = urllib.parse.urljoin(base, fa.get("action") or base).split("#")[0]
            return action + ("&" if "?" in action else "?") + "&".join(params)
    return None


def probe_one(url, timeout):
    t0 = time.time()
    status, final, headers, body, err = tor.get(url, timeout=timeout)
    verdict = tor.classify(status, headers, body, err)
    text = body[:200_000].decode("utf-8", "replace")
    if verdict == "ok" and PARKED.search(text):
        verdict = "parked"
    if verdict == "ok" and len(body) < 200 and not headers.get("content-type", "").startswith(("application/json", "text/plain")):
        verdict = "empty"
    host, fhost = urllib.parse.urlparse(url).hostname or "", urllib.parse.urlparse(final or url).hostname or ""
    moved = fhost and host.removeprefix("www.") != fhost.removeprefix("www.")
    r = {"url": url, "verdict": verdict, "status": status, "final_url": final if moved else None,
         "title": tor.title_of(body), "seconds": round(time.time() - t0, 1),
         "error": (err or "")[:160] or None, "checked_at": now()}
    if verdict == "ok":
        visible = re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", text, flags=re.S | re.I)
        r["signals"] = [k for k, rx in SIGNALS.items() if rx.search(visible)]
        r["search_template"] = search_template(final or url, text)
        m = OPENSEARCH.search(text)
        r["opensearch"] = urllib.parse.urljoin(final or url, attrs(m.group(0)).get("href", "")) if m else None
    if headers.get("onion-location"):
        r["onion_location"] = headers["onion-location"]
    return r


def cmd_probe(a):
    data = load()
    if a.all:
        targets = data
    else:
        by = {e["id"]: e for e in data} | {e["url"]: e for e in data}
        targets = [by.get(k, {"id": None, "url": k}) for k in a.keys]
    done = set()
    if a.out and os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            done = {json.loads(l)["url"] for l in f if l.strip()}
    todo = []
    seen = set()
    for e in targets:
        if e["url"] not in done and e["url"] not in seen:
            seen.add(e["url"])
            todo.append(e)
    # One request at a time per host, spaced; many hosts at once.
    host_lock, last = {}, {}
    guard = threading.Lock()

    def run(e):
        host = urllib.parse.urlparse(e["url"]).hostname or ""
        with guard:
            lock = host_lock.setdefault(host, threading.Lock())
        with lock:
            wait = last.get(host, 0) + a.host_interval - time.time()
            if wait > 0:
                time.sleep(wait)
            r = probe_one(e["url"], a.timeout)
            last[host] = time.time()
        r["id"] = e.get("id")
        return r

    results, write = [], threading.Lock()
    sink = open(a.out, "a", encoding="utf-8") if a.out else None
    with cf.ThreadPoolExecutor(a.workers) as pool:
        for r in pool.map(run, todo):
            results.append(r)
            if sink:
                with write:
                    sink.write(json.dumps(r, ensure_ascii=False) + "\n")
                    sink.flush()
    if sink:
        sink.close()
        print(json.dumps({"probed": len(results), "skipped_already_done": len(done), "out": a.out}))
    else:
        out({"retrieved_at": now(), "results": results})


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("find", help="search the catalogue")
    x.add_argument("words", nargs="+")
    x.add_argument("--limit", type=int, default=40)
    x.set_defaults(f=cmd_find)
    x = s.add_parser("section", help="list sections, or the entries of one")
    x.add_argument("name", nargs="?")
    x.set_defaults(f=cmd_section)
    x = s.add_parser("show", help="one entry in full")
    x.add_argument("key")
    x.set_defaults(f=cmd_show)
    x = s.add_parser("probe", help="fetch entries from this desk and classify the answer")
    x.add_argument("keys", nargs="*", help="entry ids or URLs")
    x.add_argument("--all", action="store_true")
    x.add_argument("--workers", type=int, default=8)
    x.add_argument("--timeout", type=float, default=45)
    x.add_argument("--host-interval", type=float, default=3, help="seconds between two requests to one host")
    x.add_argument("--out", help="append JSON lines here and skip URLs already in it (resumable)")
    x.set_defaults(f=cmd_probe)
    a = p.parse_args()
    if a.cmd == "probe" and not a.all and not a.keys:
        p.error("probe needs ids, URLs or --all")
    a.f(a)


if __name__ == "__main__":
    main()
