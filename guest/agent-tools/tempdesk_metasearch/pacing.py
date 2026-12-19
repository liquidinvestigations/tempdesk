"""Retry-After bookkeeping of one desk's searches, in this process.

A desk has one search process, so the pacing state lives in this process:

* :func:`record` reads each answer. A 429 or 503 answer with a `Retry-After` header stores the
  time before which the host should not be asked again.
* :func:`follow` does nothing: the source deadlines and the
  per-engine rate caps of :mod:`.fetch` already bound the requests of one search.

:func:`retry_after_left` gives the stored wait for a host. The block cooldown of :mod:`.fetch`
uses the longer of its own cooldown and this wait.
"""

from __future__ import annotations

import email.utils
import time
from urllib.parse import urlsplit

#: The longest wait that a `Retry-After` header can set, in seconds.
MAX_RETRY_AFTER_S = 3600.0

#: host -> `time.monotonic()` value before which the host should not be asked again.
_NOT_BEFORE: dict[str, float] = {}


def _host(url: str) -> str:
    return (urlsplit(url or "").hostname or "").lower()


def retry_after_seconds(value: object) -> float | None:
    """Seconds from a `Retry-After` value (seconds or an HTTP date), or None."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return max(0.0, min(MAX_RETRY_AFTER_S, float(text)))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    return max(0.0, min(MAX_RETRY_AFTER_S, when.timestamp() - time.time()))


async def follow(start_url: str, final_url: str, *, route: str = "") -> None:
    """Kept for the call sites of :mod:`.fetch`. Nothing to do in one process."""
    return None


async def record(url: str, status: int | None, retry_after: object = None, *, route: str = "") -> None:
    """Store the `Retry-After` wait of a 429 or 503 answer for the host of `url`."""
    if status not in (429, 503):
        return
    wait = retry_after_seconds(retry_after)
    if wait:
        host = _host(url)
        _NOT_BEFORE[host] = max(_NOT_BEFORE.get(host, 0.0), time.monotonic() + wait)


def retry_after_left(host: str) -> float:
    """Seconds left of the stored `Retry-After` wait of `host`, or 0."""
    return max(0.0, _NOT_BEFORE.get(host.lower(), 0.0) - time.monotonic())


def reset() -> None:
    """Forget every stored wait (tests)."""
    _NOT_BEFORE.clear()
