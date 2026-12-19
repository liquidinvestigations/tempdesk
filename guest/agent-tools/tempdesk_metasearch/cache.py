"""A small SQLite cache of complete `web_search` answers.

A desk is one person's throwaway machine, so one SQLite file in `/tmp` (RAM on a desk) is enough: the same
call within :data:`TTL_S` answers from the file. Only complete answers are stored: an answer
with a blocked or failed source is fetched again next time. The file is capped at
:data:`MAX_BYTES` of stored answers; the oldest go first. Any cache error is ignored, because
the cache only saves time.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from pathlib import Path

log = logging.getLogger(__name__)

CACHE_DIR = Path(os.getenv("TEMPDESK_METASEARCH_CACHE_DIR", "/tmp/tempdesk-metasearch"))
TTL_S = float(os.getenv("TEMPDESK_METASEARCH_CACHE_TTL", str(24 * 3600)))
MAX_BYTES = int(os.getenv("TEMPDESK_METASEARCH_CACHE_BYTES", str(20 * 1024 * 1024)))


def _connect() -> sqlite3.Connection:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(CACHE_DIR / "cache.db", timeout=5)
    con.execute("CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, stored REAL, size INTEGER, body TEXT)")
    return con


def key_for(parts: object) -> str:
    """The cache key of a call: its arguments as canonical JSON."""
    return json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def get(key: str) -> tuple[dict, float] | None:
    """`(answer, stored time)` for a fresh entry, or None."""
    try:
        with _connect() as con:
            row = con.execute("SELECT stored, body FROM answers WHERE key = ?", (key,)).fetchone()
    except (sqlite3.Error, OSError) as exc:
        log.warning("search cache read failed: %s", exc)
        return None
    if not row or time.time() - row[0] > TTL_S:
        return None
    try:
        return json.loads(row[1]), row[0]
    except ValueError:
        return None


def put(key: str, answer: dict) -> None:
    """Store `answer`, then drop expired entries and the oldest ones above the size cap."""
    body = json.dumps(answer, ensure_ascii=False)
    try:
        with _connect() as con:
            now = time.time()
            con.execute("REPLACE INTO answers VALUES (?, ?, ?, ?)", (key, now, len(body), body))
            con.execute("DELETE FROM answers WHERE stored < ?", (now - TTL_S,))
            total = 0
            for k, size in con.execute("SELECT key, size FROM answers ORDER BY stored DESC").fetchall():
                total += size
                if total > MAX_BYTES:
                    con.execute("DELETE FROM answers WHERE key = ?", (k,))
    except (sqlite3.Error, OSError) as exc:
        log.warning("search cache write failed: %s", exc)
