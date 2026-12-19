"""Shared test setup for the metasearch tests: no cooldowns, waits, browser or cache carry
over from one test to the next, and the answer cache lives in a temporary directory."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _metasearch_clean_state(monkeypatch, tmp_path):
    monkeypatch.setenv("TEMPDESK_METASEARCH_CACHE_DIR", str(tmp_path / "metasearch-cache"))
    try:
        from tempdesk_metasearch import cache, fetch, pacing
    except ImportError:
        yield
        return
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "metasearch-cache", raising=False)
    monkeypatch.setattr(fetch, "_COOLDOWN", {})
    monkeypatch.setattr(fetch, "_RENDER_FETCH", None)
    pacing.reset()
    yield
    pacing.reset()
