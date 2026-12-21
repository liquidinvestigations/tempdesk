#!/usr/bin/env python3
"""Build osint-catalogue/references/catalogue.json and reachability.md from the trial data."""
import collections, json, os, re, sys, urllib.parse
import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))) + "/"
T = ROOT + "tmp/osint-trial/"

SKILL = ROOT + "guest/rootfs/files/home/desk/.openinterpreter/skills/osint-catalogue/"
entries = json.load(open(T + "entries.json"))
gh = json.load(open(T + "github.json"))
osd = json.load(open(T + "opensearch.json"))
checks = {}
for _desk in ("normal", "private"):
    _p = T + f"{_desk}-templates.jsonl"
    if os.path.exists(_p):
        for _r in map(json.loads, open(_p)):
            c = checks.setdefault(_r["url"], {"example": _r["example"], "query": _r["query"]})
            c[_desk] = "pass" if _r["pass"] else (_r["verdict"] if _r["verdict"] != "ok" else "no-echo")


def jl(name):
    p = T + name
    return {r["url"]: r for r in map(json.loads, open(p))} if os.path.exists(p) else {}


script = {"normal": jl("normal.jsonl"), "private": jl("private.jsonl")}
browser = {"normal": jl("normal-browser.jsonl"), "private": jl("private-browser.jsonl")}


def regdom(host):
    parts = (host or "").lower().removeprefix("www.").split(".")
    return ".".join(parts[-3:] if len(parts) > 2 and len(parts[-2]) <= 3 else parts[-2:])


def kind_of(e):
    u = urllib.parse.urlparse(e["url"]); h = (u.hostname or "").lower(); d = (e["name"] + " " + e["description"]).lower()
    if h in ("github.com", "www.github.com", "gitlab.com", "codeberg.org", "bitbucket.org", "sourceforge.net"):
        return "tool-repo"
    if h in ("t.me", "telegram.me"):
        return "telegram-bot" if ("bot" in d or u.path.lower().rstrip("/").endswith("bot")) else "telegram-channel"
    if h in ("chrome.google.com", "chromewebstore.google.com", "addons.mozilla.org", "microsoftedge.microsoft.com"):
        return "browser-extension"
    if h in ("play.google.com", "apps.apple.com", "itunes.apple.com"):
        return "mobile-app"
    if h in ("www.youtube.com", "youtube.com", "youtu.be", "vimeo.com"):
        return "video"
    if h == "pypi.org":
        return "python-package"
    if any(s in e["section"] for s in ("OSINT Videos", "OSINT Blogs", "OSINT RSS", "Other Resources", "Related Awesome")):
        return "reading"
    return "website"


DEAD = {"parked", "http-404", "http-410"}


def reach(url, desk):
    s, b = script[desk].get(url), browser[desk].get(url)
    if not s:
        return "untested", None
    v = s["verdict"]
    if v == "ok":
        return "script", v
    if v in DEAD:
        return "dead", v
    if b:
        if b["browser"] == "content":
            return "browser", v
        if b["browser"] == "blocked":
            return "bot-check", v
        if re.search(r"Name or service not known|No address associated", (b.get("detail") or "") + (s.get("error") or "")):
            return "dead", "dns"
        return "unreachable", v + "/" + (b.get("detail") or b["browser"])[:80]
    if v == "error" and re.search(r"Name or service not known|nodename|getaddrinfo|No address", s.get("error") or ""):
        return "dead", "dns"
    return "unreachable", v


ACCOUNT = re.compile(r"\b(sign ?up|register|registration|account|log ?in|login|free key|api key|token|members?)\b", re.I)
PAID = re.compile(r"\b(paid|subscription|commercial|premium|pricing|credits|purchase|license fee|trial)\b", re.I)


def template_for(e, n, p):
    """A query URL that searches this resource itself, from its form or its OpenSearch description."""
    site = regdom(urllib.parse.urlparse(e["url"]).hostname)
    for cand in ((n or {}).get("search_template"), (p or {}).get("search_template"), osd.get(e["url"])):
        if cand and regdom(urllib.parse.urlparse(cand).hostname) == site and "{query}" in cand:
            return re.sub(r";_ylt=[^?]*", "", cand)
    return None


def repo_recipe(e):
    u = urllib.parse.urlparse(e["url"]); parts = [x for x in u.path.split("/") if x]
    if u.hostname not in ("github.com", "www.github.com") or len(parts) < 2:
        return None, "read its README with read_page; install from its official instructions into the task folder"
    repo = f"{parts[0]}/{parts[1]}".removesuffix(".git"); g = gh.get(repo) or {}
    name = parts[1].removesuffix(".git")
    stacks, rel = g.get("stacks") or [], g.get("releases") or 0
    clone = f"git clone --depth 1 https://github.com/{repo} $CASE/tools/{name}"
    if g.get("status") == 404:
        return g, "the repository is gone (404); look for a fork or an archived copy (osint-archives)"
    if "python" in stacks:
        if any(f in (g.get("root_files") or []) for f in ("pyproject.toml", "setup.py", "setup.cfg")):
            return g, (f"cd $CASE && uv venv .venv && uv pip install --python .venv/bin/python git+https://github.com/{repo}; "
                       f"then .venv/bin/<its command> --help (the command name is in its README)")
        return g, (f"{clone} && cd $CASE/tools/{name} && uv venv .venv && uv pip install --python .venv/bin/python -r requirements.txt; "
                   f"then .venv/bin/python <its main script> --help (see its README)")
    if "node" in stacks:
        return g, f"{clone} && cd $CASE/tools/{name} && npm ci --omit=dev (or npx); entry point in package.json"
    if any(s in stacks for s in ("go", "rust", "dotnet", "java")):
        if rel:
            return g, (f"download the linux-amd64 asset of the latest release from https://github.com/{repo}/releases "
                       f"(check its checksum when published) into $CASE/tools/; chmod +x; run --help. The desk has no compiler.")
        return g, ("no release binaries and the desk has no " + "/".join(s for s in stacks if s in ("go", "rust", "dotnet", "java"))
                   + " toolchain: suggest the person run it on another machine, or pick another tool of the section")
    if "docker" in stacks and not stacks[:1] == ["python"]:
        return g, "Docker-only: the desk has no Docker. Suggest the person run it elsewhere, or pick another tool of the section"
    if "php" in stacks or "ruby" in stacks:
        return g, "PHP/Ruby: not installed on the desk. Suggest the person run it elsewhere, or pick another tool of the section"
    return g, "no install manifest (a list, a dataset or documentation): read its README with read_page and follow its links"


def next_steps(e, kind, access, rn, rp):
    steps = []
    url = e["url"]
    if kind == "telegram-bot":
        steps.append(f"The person opens {url} in Telegram (their own account; web.telegram.org works in Firefox ESR), "
                     "sends the query to the bot, and pastes the answer back. The desk has no Telegram client or account of its own.")
    if kind == "telegram-channel":
        steps.append(f"Read the public channel with social.py telegram {urllib.parse.urlparse(url).path.strip('/')} "
                     "(osint-social-media). Joining or posting needs the person's Telegram account.")
    if kind == "browser-extension":
        steps.append("The person installs it in Firefox ESR from addons.mozilla.org when a Firefox version exists "
                     "(Chrome Web Store items do not install in Firefox). It is gone when the desk ends.")
    if kind == "mobile-app":
        steps.append("A phone app: the person uses it on their own phone. Nothing on the desk can run it.")
    if "account" in access:
        steps.append(f"Needs an account: the person signs up at {url} in Firefox ESR. For an API key, they paste it in the chat; "
                     "the agent exports it for this task's commands only and never writes it into a file.")
    if "paid" in access:
        steps.append("May be paid: give the person the pricing page and what the data would answer; they decide and pay. "
                     "After payment the steps are the same as for an account.")
    if rn == "bot-check" or rp == "bot-check":
        steps.append("Bot check that the agent browser did not pass: open it in Firefox ESR by computer use and click the "
                     "checkbox (desk-browsers examples/01). If it shows an image CAPTCHA, list it for the person in the report.")
    if rn in ("script", "browser") and rp in ("unreachable", "bot-check", "dead"):
        steps.append("Refuses Tor: on a private desk use an archived copy (osint-archives) or list it in the report as reachable from a normal desk.")
    if rn == "dead" and rp == "dead":
        steps.append("Dead in the trial: try its newest Wayback capture (wayback.py closest), or another entry of the same section.")
    return steps


out, rows = [], []
for e in entries:
    kind = kind_of(e)
    n, p = script["normal"].get(e["url"]), script["private"].get(e["url"])
    rn, vn = reach(e["url"], "normal"); rp, vp = reach(e["url"], "private")
    access, how = [], None
    text = e["name"] + " " + e["description"]
    tpl = template_for(e, n, p) if kind not in ("tool-repo", "telegram-bot", "telegram-channel") else None
    g = None
    if kind == "tool-repo":
        g, how = repo_recipe(e); access.append("install")
    elif tpl:
        access.append("query-url")
        how = f'read_page {{"urls": ["{tpl}"]}}  (or fetch / curl when the script check was ok); replace {{query}} with the URL-encoded words'
    elif kind in ("website", "reading", "video", "python-package"):
        access.append("browse")
        how = ("read_page on the address; for forms or clicks, browser_navigate + browser_snapshot "
               "(desk-browsers examples/03); the agent browser keeps no logins")
    if ACCOUNT.search(text) or "login-wall" in (vn, vp):
        access.append("account")
    if PAID.search(text):
        access.append("paid")
    if re.search(r"\bAPI\b", text):
        access.append("api")
    if kind in ("telegram-bot", "browser-extension", "mobile-app"):
        access.append("person")
    rec = dict(e, kind=kind, access=sorted(set(access)),
               normal={"reach": rn, "verdict": vn, "status": (n or {}).get("status"), "seconds": (n or {}).get("seconds")},
               private={"reach": rp, "verdict": vp, "status": (p or {}).get("status"), "seconds": (p or {}).get("seconds")},
               title=(n or {}).get("title") or (p or {}).get("title"))
    if tpl:
        rec["query_template"] = tpl
        if e["url"] in checks:
            rec["template_check"] = checks[e["url"]]
    onion = (n or {}).get("onion_location") or (p or {}).get("onion_location")
    if onion:
        rec["onion"] = onion
    if g:
        rec["repo"] = {k: g.get(k) for k in ("stacks", "releases", "archived", "stars", "license") if g.get(k) is not None}
    if how:
        rec["how"] = how
    st = next_steps(e, kind, access, rn, rp)
    if st:
        rec["next_steps"] = st
    rec["source"] = f"references/awesome-osint/README.md line {e['readme_line']}"
    out.append(rec)

with open(SKILL + "references/catalogue.json", "w") as f:  # one record per line: valid JSON, and grep finds a record
    f.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in out) + "\n]\n")

# The trial table, one row per entry, grouped by section.
mark = {"script": "ok", "browser": "browser", "bot-check": "bot check", "unreachable": "no", "dead": "dead", "untested": "-"}
lines = ["# Reachability of the awesome-osint resources from tempdesk desks", "",
         "Trial of 2026-12-21: every entry of references/awesome-osint/README.md (commit a31c2c6) fetched once from a",
         "normal desk (server address) and once from a private desk (Tor), with `catalogue.py probe`. Entries that failed",
         "as a plain request were read once more with the agent's `read_page` (Brave, Cloudflare checkbox clicked).", "",
         "| Mark | Meaning |", "|---|---|",
         "| ok | a plain request (curl, page.py, fetch, catalogue.py probe) got the page |",
         "| browser | only `read_page` got it (JavaScript or a checkbox bot check) |",
         "| bot check | `read_page` stayed on a bot check: Firefox ESR by computer use, or an archived copy |",
         "| no | refused, timed out or an error in both stages |",
         "| dead | DNS gone, parked domain, 404 or 410 |", "",
         "Access: query-url = has a tested search URL (`catalogue.py show ID`), install = a tool to install, browse = read or",
         "click through, account / paid / api = signals from the description or the page, person = needs the person (Telegram,",
         "extension, phone app). Results change: rerun `catalogue.py probe ID` before relying on one.", ""]
summary = collections.Counter()
for sec in dict.fromkeys(r["section"] for r in out):
    lines += [f"## {sec}", "", "| id | resource | kind | normal | private | access |", "|---|---|---|---|---|---|"]
    for r in out:
        if r["section"] != sec:
            continue
        summary[(r["normal"]["reach"], r["private"]["reach"])] += 1
        name = r["name"].replace("|", "/")
        lines.append(f"| {r['id']} | [{name}]({r['url']}) | {r['kind']} | {mark[r['normal']['reach']]} | "
                     f"{mark[r['private']['reach']]} | {', '.join(r['access'])} |")
    lines.append("")
open(SKILL + "references/reachability.md", "w").write("\n".join(lines))
c = collections.Counter
print("entries", len(out))
for desk in ("normal", "private"):
    print(desk, c(r[desk]["reach"] for r in out).most_common())
print("kinds", c(r["kind"] for r in out).most_common())
print("access", c(a for r in out for a in r["access"]).most_common())
print("templates", sum(1 for r in out if r.get("query_template")))
