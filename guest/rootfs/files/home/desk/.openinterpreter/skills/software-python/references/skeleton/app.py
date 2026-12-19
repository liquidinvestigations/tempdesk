"""Skeleton of a small local web tool: a form, a JSON API, a SQLite cache, one HTML page.

Run:   .venv/bin/python app.py            (serves http://127.0.0.1:5000)
Keep:  mkdir -p data && setsid nohup .venv/bin/python app.py > data/server.log 2>&1 < /dev/null &
Stop:  kill $(cat data/server.pid)
"""
import html
import json
import os
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from pathlib import Path

from flask import Flask, jsonify, render_template, request

HERE = Path(__file__).resolve().parent
DB = HERE / "data" / "cache.db"
app = Flask(__name__)


def db():
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, fetched_at REAL, body TEXT)")
    return con


def cached_get_json(url, max_age=24 * 3600):
    """GET a JSON URL once per max_age seconds; the copy in SQLite is returned otherwise."""
    with db() as con:
        row = con.execute("SELECT fetched_at, body FROM cache WHERE key = ?", (url,)).fetchone()
        if row and time.time() - row[0] < max_age:
            return json.loads(row[1]), row[0]
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"})
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode()
        now = time.time()
        con.execute("REPLACE INTO cache VALUES (?, ?, ?)", (url, now, body))
        return json.loads(body), now


def safe_snippet(s):
    """Remote HTML is never trusted: keep only the match markers, escape everything else."""
    s = re.sub(r'<span class="searchmatch">(.*?)</span>', "\x01\\1\x02", s)
    s = html.escape(html.unescape(re.sub(r"<[^>]+>", "", s)))
    return s.replace("\x01", "<mark>").replace("\x02", "</mark>")


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/search")
def search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify(error="Type a word to search for."), 400
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "query", "list": "search", "srsearch": q, "format": "json", "srlimit": 10})
    try:
        data, fetched_at = cached_get_json(url)
    except Exception as e:  # report the failure in plain words, keep the server running
        return jsonify(error=f"The source did not answer ({type(e).__name__}). Try again in a minute."), 502
    items = [{"title": i["title"], "snippet": safe_snippet(i["snippet"]),
              "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(i["title"].replace(" ", "_"))}
             for i in data["query"]["search"]]
    return jsonify(query=q, fetched_at=fetched_at, results=items)


if __name__ == "__main__":
    DB.parent.mkdir(exist_ok=True)
    (HERE / "data" / "server.pid").write_text(str(os.getpid()))  # for: kill $(cat data/server.pid)
    app.run(host="127.0.0.1", port=5000, debug=False)
