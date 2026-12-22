#!/usr/bin/env python3
"""evidence.py - case folders and an evidence ledger for an investigation.

Every investigation lives in its own folder on the Desktop:
  /home/desk/Desktop/<short-topic>/
    notes.md      running log: questions, leads, dead ends
    report.md     the final report, every claim cited
    sources/      downloaded files, transcripts, JSON outputs of the other osint tools
    evidence/     ledger.jsonl + one folder per captured item (raw bytes, headers, sha256)

Commands:
  init NAME              create the case folder skeleton and print its path
  url URL [--note ...]   fetch a URL, keep the raw bytes and headers, hash them, add to the ledger
                         (--archive also asks the Wayback Machine to save it: that is PUBLIC)
  file PATH [--note ...] hash and copy a local file into the case, add to the ledger
  note TEXT              append a timestamped line to notes.md
  list                   print the ledger
  report                 print the ledger as a markdown table (paste into report.md)

The case folder comes from --case DIR or the OSINT_CASE environment variable.
Sources: only the URLs you give it, plus https://web.archive.org/save/ with --archive.
Python 3 standard library only. JSON on stdout; errors on stderr with exit code 1.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
TIMEOUT = 60
DESKTOP = "/home/desk/Desktop"

NOTES_TEMPLATE = """# {title}: notes

Started {ts} (UTC). Running log; newest at the bottom. Mark each line: Q (question), L (lead), D (dead end), F (finding + source).

## Questions
- Q:

## Log
"""

REPORT_TEMPLATE = """# {title}

Date: {date} (UTC). Prepared on a throwaway tempdesk desk.

## Summary
(3-5 sentences: what was asked, what was found, how sure we are.)

## Findings
1. Finding. Confidence: high / medium / low. Sources: [1], [2]

## What we could not establish
-

## Next steps for you
(Steps only the person can take, each with the address, what to do and what it would answer: an account or an
API key to create, a payment, a Telegram bot to message, a CAPTCHA to solve, a request to send, a page to open
from a normal desk. See the osint-catalogue skill.)

## Method
Sources searched, tools used, dates. Anything that touched the subject directly.

## Sources
(Paste `evidence.py report` here; number the sources [1], [2], ... and cite them above.)
"""


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def out(obj):
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    print()


def slugify(text, n=60):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:n].strip("-") or "item"


def case_dir(a, must_exist=True):
    c = a.case or os.environ.get("OSINT_CASE")
    if not c:
        die("no case folder. Run `evidence.py init <short-topic>` first, then pass --case <folder> "
            "or export OSINT_CASE=<folder>.")
    c = os.path.abspath(c)
    if must_exist and not os.path.isdir(c):
        die(f"case folder {c} does not exist. Create it with `evidence.py init <short-topic>`.")
    os.makedirs(os.path.join(c, "evidence"), exist_ok=True)
    return c


def ledger_path(c):
    return os.path.join(c, "evidence", "ledger.jsonl")


def read_ledger(c):
    p = ledger_path(c)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def append_ledger(c, rec):
    recs = read_ledger(c)
    rec["id"] = f"E{len(recs) + 1:03d}"
    with open(ledger_path(c), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ext_for(ctype, url):
    ctype = (ctype or "").split(";")[0].strip().lower()
    table = {"text/html": ".html", "application/json": ".json", "application/pdf": ".pdf", "text/plain": ".txt",
             "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
             "application/xml": ".xml", "text/xml": ".xml", "text/csv": ".csv", "video/mp4": ".mp4"}
    if ctype in table:
        return table[ctype]
    m = re.search(r"\.([A-Za-z0-9]{1,5})$", urllib.parse.urlparse(url).path)
    return "." + m.group(1).lower() if m else ".bin"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url):
    last = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.status, r.geturl(), list(r.headers.items()), r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < 2:
                time.sleep(5 * (i + 1))
                continue
            return e.code, url, list(e.headers.items()), e.read()  # keep error pages too: they are evidence
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = str(e)
            if i < 2:
                time.sleep(5 * (i + 1))
    die(f"could not fetch {url}: {last}")


def wayback_save(url):
    """Anonymous Save Page Now. Returns the capture URL or an error string."""
    try:
        req = urllib.request.Request("https://web.archive.org/save/" + url, headers={"User-Agent": UA})
        urllib.request.build_opener(_NoRedirect).open(req, timeout=120)
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location") or ""
        if re.search(r"/web/\d{14}", loc):
            return urllib.parse.urljoin("https://web.archive.org/", loc), None
        return None, f"Wayback save failed: HTTP {e.code}"
    except Exception as e:  # noqa: BLE001 - report any network failure as text
        return None, f"Wayback save failed: {e}"
    return None, "Wayback save returned no capture URL"


def cmd_init(a):
    root = a.root or DESKTOP
    slug = slugify(a.name)
    c = os.path.join(root, slug)
    created = not os.path.exists(c)
    for d in ("sources", "evidence"):
        os.makedirs(os.path.join(c, d), exist_ok=True)
    title = a.name.strip()
    for fn, tpl in (("notes.md", NOTES_TEMPLATE), ("report.md", REPORT_TEMPLATE)):
        p = os.path.join(c, fn)
        if not os.path.exists(p):
            with open(p, "w", encoding="utf-8") as f:
                f.write(tpl.format(title=title, ts=now(), date=now()[:10]))
    out({"retrieved_at": now(), "case": c, "created": created,
         "next": f"export OSINT_CASE={c}; tempdesk-show {c}"})


def cmd_url(a):
    c = case_dir(a)
    status, final, headers, body = fetch(a.url)
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    host = urllib.parse.urlparse(final).netloc
    d = os.path.join(c, "evidence", f"{ts}-{slugify(host + urllib.parse.urlparse(final).path, 50)}")
    os.makedirs(d, exist_ok=True)
    ctype = dict((k.lower(), v) for k, v in headers).get("content-type", "")
    body_path = os.path.join(d, "body" + ext_for(ctype, final))
    with open(body_path, "wb") as f:
        f.write(body)
    with open(os.path.join(d, "headers.json"), "w", encoding="utf-8") as f:
        json.dump({"requested_url": a.url, "final_url": final, "status": status, "headers": headers},
                  f, indent=1, ensure_ascii=False)
    rec = {"type": "url", "source_url": a.url, "final_url": final, "status": status, "retrieved_at": now(),
           "content_type": ctype, "bytes": len(body), "sha256": sha256_bytes(body),
           "path": os.path.relpath(body_path, c), "note": a.note or ""}
    if a.archive:
        print("note: --archive makes a PUBLIC Wayback capture; the site sees a request from the Internet Archive.",
              file=sys.stderr)
        rec["archived_url"], err = wayback_save(a.url)
        if err:
            rec["archive_error"] = err
    rec = append_ledger(c, rec)
    with open(os.path.join(d, "record.json"), "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=1, ensure_ascii=False)
    if status >= 400:
        print(f"warning: HTTP {status}; the error page was kept as evidence", file=sys.stderr)
    out({"retrieved_at": rec["retrieved_at"], "case": c, "record": rec})


def cmd_file(a):
    c = case_dir(a)
    src = os.path.abspath(a.path)
    if not os.path.isfile(src):
        die(f"{src} is not a file")
    digest = sha256_file(src)
    inside = os.path.commonpath([src, c]) == c
    if inside:
        dst = src
    else:
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        d = os.path.join(c, "evidence", f"{ts}-{slugify(os.path.basename(src), 50)}")
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, os.path.basename(src))
        shutil.copy2(src, dst)
    st = os.stat(src)
    rec = {"type": "file", "source_url": a.source_url or "", "original_path": src, "retrieved_at": now(),
           "file_mtime": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).replace(microsecond=0).isoformat(),
           "bytes": st.st_size, "sha256": digest, "path": os.path.relpath(dst, c), "note": a.note or ""}
    rec = append_ledger(c, rec)
    out({"retrieved_at": rec["retrieved_at"], "case": c, "record": rec})


def cmd_note(a):
    c = case_dir(a)
    p = os.path.join(c, "notes.md")
    line = f"- {now()} {' '.join(a.text)}\n"
    with open(p, "a", encoding="utf-8") as f:
        f.write(line)
    out({"retrieved_at": now(), "case": c, "appended": line.strip()})


def cmd_list(a):
    c = case_dir(a)
    recs = read_ledger(c)
    out({"retrieved_at": now(), "case": c, "count": len(recs), "records": recs})


def cmd_report(a):
    c = case_dir(a)
    recs = read_ledger(c)
    print("| # | Source | Retrieved (UTC) | SHA-256 (first 16) | Local copy | Archived copy | Note |")
    print("|---|---|---|---|---|---|---|")
    for r in recs:
        src = r.get("source_url") or r.get("original_path", "")
        cell = lambda s: str(s or "").replace("|", "\\|").replace("\n", " ")  # noqa: E731
        print(f"| {r['id']} | {cell(src)} | {r['retrieved_at']} | {r['sha256'][:16]} | {cell(r['path'])} | "
              f"{cell(r.get('archived_url'))} | {cell(r.get('note'))} |")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)

    def sub(name, help_, f, case=True):
        x = s.add_parser(name, help=help_)
        if case:
            x.add_argument("--case", help="case folder (default: $OSINT_CASE)")
        x.set_defaults(f=f)
        return x

    x = sub("init", "create /home/desk/Desktop/<short-topic>/ with notes.md, report.md, sources/, evidence/",
            cmd_init, case=False)
    x.add_argument("name", help="short topic, e.g. 'greek predator spyware'")
    x.add_argument("--root", help=f"parent folder (default {DESKTOP})")
    x = sub("url", "fetch a URL and record it in the ledger", cmd_url)
    x.add_argument("url")
    x.add_argument("--note", help="why this matters")
    x.add_argument("--archive", action="store_true", help="also request a PUBLIC Wayback Machine capture")
    x = sub("file", "hash and copy a local file into the case and record it", cmd_file)
    x.add_argument("path")
    x.add_argument("--note")
    x.add_argument("--source-url", help="where the file came from")
    x = sub("note", "append a timestamped line to notes.md", cmd_note)
    x.add_argument("text", nargs="+")
    sub("list", "print the ledger as JSON", cmd_list)
    sub("report", "print the ledger as a markdown table", cmd_report)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
