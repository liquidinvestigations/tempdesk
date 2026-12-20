#!/usr/bin/python3 -I
"""search.py - web search from the desk (also over Tor): DuckDuckGo HTML and Lite, Bing, Mwmbl, Wikipedia.

  search.py "query words" [--site example.com] [--time d|w|m|y] [--region gr-el] [--engine auto|ddg|ddg-lite|bing|mwmbl|wikipedia]
            [--limit 10] [--pages 1]

Prints JSON: results with title, url, snippet, rank, engine. --engine auto tries ddg, ddg-lite, bing, mwmbl and
wikipedia in that order and stops at the first one that returns relevant results (each attempt and its block
reason is in "tried"). Searches are spaced 8 s apart: DuckDuckGo CAPTCHAs bursts from one Tor exit.

Why curl: on Tor exits DuckDuckGo shows an image CAPTCHA to Python's HTTP client but answers curl normally
(checked from a private desk on 2026-12-19), so the requests are made with the desk's curl. Google, Brave
Search, Startpage, Mojeek and Qwant block or CAPTCHA Tor exits; use them in Firefox if the person wants to.
Results are leads, not evidence: open and cite the pages themselves.
"""
import argparse
import base64
import datetime as dt
import html
import json
import re
import subprocess
import sys
import time
import urllib.parse

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"


def curl(url):
    pace()
    p = subprocess.run(["curl", "-s", "-L", "--compressed", "-m", "60", "-A", UA, "-H", "Accept-Language: en-US,en;q=0.7",
                        "-w", "\n%{http_code}", url], capture_output=True)
    body, _, code = p.stdout.rpartition(b"\n")
    return int(code or 0), body.decode("utf-8", "replace")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def ddg_target(href):
    href = html.unescape(href)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
    return q["uddg"][0] if "uddg" in q else ("https:" + href if href.startswith("//") else href)


def blocked(code, body):
    low = body.lower()
    if "anomaly-modal" in low or "captcha" in low and "result" not in low:
        return "captcha"
    if code in (202, 403, 429) or code >= 500 or code == 0:
        return f"http-{code}"
    return None


def ddg(q, a, page):
    params = {"q": q, "kl": a.region or "wt-wt"}
    if a.time:
        params["df"] = a.time
    if page:
        params["s"] = str(30 * page)
        params["dc"] = str(30 * page + 1)
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode(params)
    code, body = curl(url)
    res = []
    for m in re.finditer(r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]*class="result__a"|$)',
                         body, re.S):
        if "result--ad" in body[max(0, m.start() - 400):m.start()]:
            continue
        sn = re.search(r'class="result__snippet"[^>]*>(.*?)</a>', m.group(3), re.S)
        res.append({"title": clean(m.group(2)), "url": ddg_target(m.group(1)), "snippet": clean(sn.group(1)) if sn else None})
    return url, code, body, res


def ddg_lite(q, a, page):
    params = {"q": q, "kl": a.region or "wt-wt"}
    if a.time:
        params["df"] = a.time
    if page:
        params["s"] = str(30 * page)
    url = "https://lite.duckduckgo.com/lite/?" + urllib.parse.urlencode(params)
    code, body = curl(url)
    links = re.findall(r'<a[^>]*href="([^"]+)"[^>]*class=.result-link.[^>]*>(.*?)</a>', body, re.S)
    snippets = re.findall(r"class=.result-snippet.[^>]*>(.*?)</td>", body, re.S)
    res = [{"title": clean(t), "url": ddg_target(h), "snippet": clean(snippets[i]) if i < len(snippets) else None}
           for i, (h, t) in enumerate(links)]
    return url, code, body, res


def bing_target(href):
    href = html.unescape(href)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
    u = (q.get("u") or [""])[0]
    if u.startswith("a1"):
        try:
            return base64.urlsafe_b64decode(u[2:] + "=" * (-len(u[2:]) % 4)).decode()
        except Exception:
            pass
    return href


def bing(q, a, page):
    params = {"q": q, "setlang": "en"}
    if a.region:
        params["cc"] = a.region.split("-")[0]
    if page:
        params["first"] = str(10 * page + 1)
    if a.time:
        params["filters"] = {"d": 'ex1:"ez1"', "w": 'ex1:"ez2"', "m": 'ex1:"ez3"', "y": 'ex1:"ez5"'}[a.time]
    url = "https://www.bing.com/search?" + urllib.parse.urlencode(params)
    code, body = curl(url)
    res = []
    for block in re.split(r'<li class="b_algo"', body)[1:]:
        m = re.search(r'<h2[^>]*>\s*<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', block, re.S)
        if not m:
            continue
        sn = re.search(r'<p[^>]*>(.*?)</p>', block, re.S)
        res.append({"title": clean(m.group(2)), "url": bing_target(m.group(1)), "snippet": clean(sn.group(1)) if sn else None})
    return url, code, body, res


def mwmbl(q, a, page):
    """Mwmbl: a small, open, non-profit index. Fewer results, but it does not block Tor."""
    url = "https://api.mwmbl.org/api/v1/search/?" + urllib.parse.urlencode({"s": q})
    code, body = curl(url)
    try:
        items = json.loads(body) if page == 0 else []
    except ValueError:
        items = []
    join = lambda parts: clean("".join(x.get("value", "") for x in parts or []))
    return url, code, body, [{"title": join(i.get("title")), "url": i.get("url"), "snippet": join(i.get("extract"))}
                             for i in items if i.get("url")]


def wikipedia(q, a, page):
    lang = (a.region or "en").split("-")[-1] if a.region else "en"
    url = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "query", "list": "search", "srsearch": re.sub(r"site:\S+", "", q), "format": "json",
         "srlimit": "20", "sroffset": str(20 * page)})
    code, body = curl(url)
    try:
        items = json.loads(body)["query"]["search"]
    except (ValueError, KeyError):
        items = []
    return url, code, body, [{"title": i["title"], "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(i["title"].replace(" ", "_")),
                              "snippet": clean(i.get("snippet"))} for i in items]


ENGINES = {"ddg": ddg, "ddg-lite": ddg_lite, "bing": bing, "mwmbl": mwmbl, "wikipedia": wikipedia}
STAMP = "/tmp/.tempdesk-search-stamp"
GAP = 8  # seconds between searches: DuckDuckGo answers bursts from one Tor exit with a CAPTCHA


def pace():
    import os
    try:
        wait = GAP - (time.time() - os.path.getmtime(STAMP))
        if wait > 0:
            time.sleep(wait)
    except OSError:
        pass
    open(STAMP, "w").close()


def relevant(q, res):
    """Engines that distrust a client may answer with unrelated popular pages (Bing does). Keep the answer only
    if at least a third of the results mention one of the query's words."""
    words = [w for w in re.findall(r"\w+", re.sub(r"site:\S+", "", q).lower()) if len(w) >= 4]
    if not words or not res:
        return True
    hits = sum(1 for r in res if any(w in f"{r['title']} {r['url']} {r['snippet'] or ''}".lower() for w in words))
    return hits * 3 >= len(res)


def main():
    p = argparse.ArgumentParser(description="Web search (DuckDuckGo HTML/Lite, Bing, Mwmbl, Wikipedia) that works from private desks.")
    p.add_argument("query")
    p.add_argument("--site", help="restrict to a site, e.g. linkedin.com/in or gov.gr")
    p.add_argument("--time", choices=["d", "w", "m", "y"], help="past day/week/month/year")
    p.add_argument("--region", help="DuckDuckGo region code, e.g. gr-el, de-de, us-en (Bing uses the country part)")
    p.add_argument("--engine", default="auto", choices=["auto", *ENGINES])
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--pages", type=int, default=1, help="result pages to read (polite: keep small)")
    a = p.parse_args()
    q = a.query + (f" site:{a.site}" if a.site else "")
    # site:/time filters only work on the general engines; Wikipedia is a last resort for background
    order = ["ddg", "ddg-lite", "bing", "mwmbl", "wikipedia"] if a.engine == "auto" else [a.engine]
    if a.engine == "auto" and (a.site or a.time):
        order = ["ddg", "ddg-lite", "bing"]  # Mwmbl and Wikipedia ignore site: and time filters
    tried = []
    for name in order:
        results, first_url = [], None
        for page in range(a.pages):
            url, code, body, res = ENGINES[name](q, a, page)
            first_url = first_url or url
            if res and not relevant(q, res):
                res, why = [], "unrelated results (the engine distrusts this client)"
            else:
                why = None if res else (blocked(code, body) or "no results")
            tried.append({"engine": name, "page": page + 1, "status": code, "results": len(res), "problem": why})
            results += res
            if not res:
                break
            time.sleep(2)
        if results:
            seen, out = set(), []
            for r in results:
                if r["url"] in seen:
                    continue
                seen.add(r["url"])
                out.append({"rank": len(out) + 1, **r, "engine": name, "source_url": r["url"]})
            json.dump({"retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "query": q,
                       "engine": name, "search_url": first_url, "count": len(out[:a.limit]), "results": out[:a.limit],
                       "tried": tried}, sys.stdout, indent=1, ensure_ascii=False)
            print()
            return 0
    json.dump({"retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "query": q, "engine": None,
               "search_url": None, "count": 0, "results": [], "tried": tried,
               "next": "All engines blocked or empty. Wait ~10 minutes (new Tor circuit) and retry, rephrase, or search "
                       "in Firefox (computer use), where the person can solve a CAPTCHA."}, sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 1


if __name__ == "__main__":
    sys.exit(main())
