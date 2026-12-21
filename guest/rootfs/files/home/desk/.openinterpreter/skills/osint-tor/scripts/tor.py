#!/usr/bin/python3 -I
"""tor.py - work from a private (Tor-only) desk: check the connection, recognise blocks, find another way in.

Subcommands
  status            is this desk on Tor, and with which exit address (check.torproject.org API)
  probe URL...      fetch each URL and classify the answer: ok, cloudflare-challenge, captcha, login-wall,
                    blocked (403/451), rate-limited (429), error; report the site's Onion-Location header
  onion [NAME]      official onion addresses of well-known sites, and whether they load from scripts
  fetch URL         the ladder: the page directly -> its official onion mirror -> the latest Wayback
                    capture -> (only with --save-public) a fresh Save Page Now capture, fetched from the
                    archive. Prints which rung worked and saves the body with --out.

Only legitimate routes: official onion services, public archives, the site's own API. Nothing here solves
or evades CAPTCHAs or bot checks. Standard library only; JSON on stdout.
Endpoints: check.torproject.org/api/ip, web.archive.org (availability API, id_ captures, /save), and the
URLs/onions you pass.
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"
TIMEOUT = 60

# Official onion services (from the sites' own Onion-Location headers or announcements). "scripts": loaded from
# Python on a private desk on 2026-12-19 (twice); False: TLS failed from scripts both times - try them in Firefox.
ONIONS = {
    "bbc": ("https://www.bbc.com", "https://www.bbcnewsd73hkzno2ini43t4gblxvycyac5aw4gnv7t2rccijh7745uqd.onion", True),
    "duckduckgo": ("https://duckduckgo.com", "https://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion", True),
    "reddit": ("https://www.reddit.com", "https://www.reddittorjg6rue252oqsxryoxengawnmo46qy4kyii5wtqnwfj4ooad.onion", True),
    "dw": ("https://www.dw.com", "http://www.dwnewsgngmhlplxy6o2twtfgjnrnjxbegbwqx6wnotdhkzt562tszfid.onion", True),
    "securedrop": ("https://securedrop.org", "http://sdolvtfhatvsysc6l34d65ymdwxcujausv7k5jk4cy5ttzhjoi6fzvyd.onion", True),
    "torproject": ("https://www.torproject.org", "http://2gzyxa5ihm7nsggfxnu52rck2vv4rvmdlkiu3zzui5du4xyclen53wid.onion", True),
    "facebook": ("https://www.facebook.com", "https://www.facebookwkhpilnemxj7asaniu7vnjjbiltxjqhye3mhbshg7kx5tfyd.onion", False),
    "nytimes": ("https://www.nytimes.com", "https://www.nytimesn7cgmftshazwhfgzm37qxb44r64ytbb2dj3x62d2lljsciiyd.onion", False),
    "propublica": ("https://www.propublica.org", "http://p53lf57qovyuvwsc6xnrppyply3vtqm7l6pcobkmyqsiofyeznfu5uqd.onion", False),
    "internet-archive": ("https://archive.org", "https://archivep75mbjunhxc6x4j5mwjmomyxb573v42baldlqu56ruil2oiad.onion", False),
}

SIGNS = [  # (verdict, regex on the first 200 kB of the body, lower-cased)
    ("cloudflare-challenge", r"just a moment\.\.\.|cf-chl-|challenge-platform|attention required! \| cloudflare|cf-turnstile"),
    ("aws-waf-challenge", r"gokuprops|awswaf"),
    ("captcha", r"g-recaptcha|hcaptcha|captcha-delivery|px-captcha|/sorry/index|unusual traffic from your computer|are you a robot|confirm you.?re not a bot|verify you are human|anomaly-modal"),
    ("javascript-wall", r"/httpservice/retry/enablejs|please enable javascript to continue|you need to enable javascript to run this app"),
    ("akamai-block", r"access denied.{0,200}reference #|errors\.edgesuite\.net"),
    ("login-wall", r"log ?in to (continue|see)|sign in to (continue|see)|join now to see|you must log in|authwall|login_required"),
]


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def out(obj):
    obj.setdefault("retrieved_at", now())
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")


def get(url, timeout=TIMEOUT, method="GET"):
    """(status, final_url, headers dict, body bytes, error) without raising."""
    req = urllib.request.Request(url, method=method, headers={
        "User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.7"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.geturl(), {k.lower(): v for k, v in r.headers.items()}, r.read(4_000_000), None
    except urllib.error.HTTPError as e:
        try:
            body = e.read(400_000)
        except Exception:
            body = b""
        return e.code, url, {k.lower(): v for k, v in (e.headers or {}).items()}, body, None
    except Exception as e:  # DNS, TLS, timeout, reset
        return None, url, {}, b"", f"{type(e).__name__}: {e}"


def classify(status, headers, body, err):
    if err:
        return "error"
    text = body[:200_000].decode("utf-8", "replace").lower()
    for verdict, rx in SIGNS:
        if re.search(rx, text):
            return verdict
    if status == 429:
        return "rate-limited"
    if status in (401, 403, 451) or (status == 503 and "cloudflare" in headers.get("server", "")):
        return "blocked"
    if status and status >= 400:
        return f"http-{status}"
    return "ok"


def title_of(body):
    m = re.search(rb"<title[^>]*>(.*?)</title>", body[:300_000], re.S | re.I)
    return re.sub(r"\s+", " ", m.group(1).decode("utf-8", "replace")).strip()[:160] if m else None


def probe_one(url):
    t0 = time.time()
    status, final, headers, body, err = get(url)
    return {"url": url, "final_url": final, "status": status, "verdict": classify(status, headers, body, err),
            "title": title_of(body), "bytes": len(body), "seconds": round(time.time() - t0, 1),
            "onion_location": headers.get("onion-location"), "server": headers.get("server"),
            "error": err, "source_url": url}


def onion_for(url):
    def site(h):  # registrable part, good enough for the table above: www.bbc.com -> bbc.com
        return ".".join((h or "").split(".")[-2:])

    host = urllib.parse.urlsplit(url).hostname
    for name, (clear, onion, _ok) in ONIONS.items():
        if site(host) == site(urllib.parse.urlsplit(clear).hostname):
            parts = urllib.parse.urlsplit(url)
            o = urllib.parse.urlsplit(onion)
            return urllib.parse.urlunsplit((o.scheme, o.netloc, parts.path, parts.query, ""))
    return None


def wayback_latest(url):
    """Newest capture that was archived with HTTP 200 (the newest capture can be an empty 204/3xx/4xx)."""
    api = "https://web.archive.org/cdx/search/cdx?" + urllib.parse.urlencode(
        {"url": url, "output": "json", "filter": "statuscode:200", "limit": "-1", "fl": "timestamp"})
    status, _, _, body, err = get(api)
    if err or status != 200:
        return None
    try:
        rows = json.loads(body or b"[]")
    except ValueError:
        return None
    if len(rows) < 2:
        return None
    ts = rows[-1][0]
    return ts, f"https://web.archive.org/web/{ts}id_/{url}"


def cmd_status(a):
    status, _, _, body, err = get("https://check.torproject.org/api/ip")
    if err or status != 200:
        out({"tor": None, "error": err or f"HTTP {status}", "source_url": "https://check.torproject.org/api/ip"})
        return 1
    d = json.loads(body)
    out({"tor": d.get("IsTor"), "exit_ip": d.get("IP"), "source_url": "https://check.torproject.org/api/ip",
         "note": "Private desks exit through Tor; normal desks show the server's address. Circuits (and so the "
                 "exit address) change for new connections about every 10 minutes."})
    return 0


def cmd_probe(a):
    res = [probe_one(u) for u in a.urls]
    out({"results": res})
    return 0


def cmd_onion(a):
    rows = [{"name": n, "clearnet": c, "onion": o, "works_from_scripts": ok} for n, (c, o, ok) in ONIONS.items()
            if not a.name or a.name in n]
    out({"onions": rows, "note": "curl refuses .onion names: use this script, page.py, read_page or Firefox. Also check a site's "
                                 "Onion-Location header (tor.py probe URL). works_from_scripts=false: read_page it or open it in Firefox."})
    return 0 if rows else 1


def cmd_fetch(a):
    tried = []

    def done(rung, url, status, headers, body, extra=None):
        rec = {"rung": rung, "url": url, "status": status, "bytes": len(body), "title": title_of(body),
               "source_url": url, "tried": tried}
        if extra:
            rec.update(extra)
        if a.out:
            with open(a.out, "wb") as fh:
                fh.write(body)
            rec["saved_to"] = a.out
        out(rec)
        return 0

    status, final, headers, body, err = get(a.url)
    v = classify(status, headers, body, err)
    tried.append({"rung": "direct", "url": a.url, "verdict": v, "status": status, "error": err})
    if v == "ok":
        return done("direct", final, status, headers, body)
    onion = headers.get("onion-location") or onion_for(a.url)
    if onion:
        status, final, headers, body, err = get(onion)
        v = classify(status, headers, body, err)
        tried.append({"rung": "onion", "url": onion, "verdict": v, "status": status, "error": err})
        if v == "ok":
            return done("onion", final, status, headers, body)
    wb = wayback_latest(a.url)
    if wb:
        ts, wurl = wb
        status, final, headers, body, err = get(wurl)
        v = classify(status, headers, body, err)
        if v == "rate-limited":  # the Wayback Machine allows ~15 requests a minute per address: wait once
            time.sleep(45)
            status, final, headers, body, err = get(wurl)
            v = classify(status, headers, body, err)
        if status == 200 and not err:  # an archived page may contain a site's CAPTCHA script; it is not a live challenge
            v = "ok"
        tried.append({"rung": "wayback-latest", "url": wurl, "verdict": v, "status": status, "error": err})
        if v == "ok":
            return done("wayback-latest", wurl, status, headers, body,
                        {"capture_timestamp": ts, "note": "an archived copy, not the live page: cite it with its date"})
    else:
        tried.append({"rung": "wayback-latest", "verdict": "no capture"})
    if a.save_public:
        status, final, headers, body, err = get("https://web.archive.org/save/" + a.url, timeout=180)
        m = re.search(r"/web/(\d{14})", final or "")
        tried.append({"rung": "save-page-now", "status": status, "final_url": final, "error": err})
        if m:
            wurl = f"https://web.archive.org/web/{m.group(1)}id_/{a.url}"
            status, final, headers, body, err = get(wurl)
            v = classify(status, headers, body, err)
            if status == 200 and not err:
                v = "ok"
            tried.append({"rung": "save-page-now-fetch", "url": wurl, "verdict": v, "status": status})
            if v == "ok":
                return done("save-page-now", wurl, status, headers, body,
                            {"capture_timestamp": m.group(1), "note": "fresh public capture made by the Internet Archive"})
    out({"rung": None, "url": a.url, "tried": tried, "source_url": a.url,
         "next": "Open it in Firefox ESR by computer use and click its checkbox (desk-browsers examples/01), "
                 "try osint-archives (archive.today), the site's API or another source, wait ~10 minutes for a "
                 "new Tor circuit, or name the page in the report as reachable from a normal desk."
                 + ("" if a.save_public else " Or rerun with --save-public (public Save Page Now capture).")})
    return 1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="am I on Tor, which exit").set_defaults(f=cmd_status)
    s = sub.add_parser("probe", help="fetch URLs and classify blocks")
    s.add_argument("urls", nargs="+")
    s.set_defaults(f=cmd_probe)
    s = sub.add_parser("onion", help="official onion mirrors")
    s.add_argument("name", nargs="?")
    s.set_defaults(f=cmd_onion)
    s = sub.add_parser("fetch", help="direct -> onion -> Wayback -> (opt-in) Save Page Now")
    s.add_argument("url")
    s.add_argument("--out", help="save the body here")
    s.add_argument("--save-public", action="store_true", help="allow a fresh public Save Page Now capture")
    s.set_defaults(f=cmd_fetch)
    a = p.parse_args()
    sys.exit(a.f(a))


if __name__ == "__main__":
    main()
