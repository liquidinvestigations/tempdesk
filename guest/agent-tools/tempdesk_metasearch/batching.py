"""Query lists from tool arguments.

A model sends `queries` as a list, as one string, or as the text of a JSON list (some tool-call
parsers pass `'["a", "b"]'`). :func:`as_list` accepts all three. :func:`dedupe` drops repeats
that differ only in case and spacing, keeping the first form.
"""

from __future__ import annotations

import json


def as_list(value: object) -> list[str]:
    """The non-empty strings of `value`: a list, a string, or a string holding a JSON list."""
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, list):
                return [str(v).strip() for v in parsed if str(v).strip()]
        return [text] if text else []
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            out.extend(as_list(item))
        return out
    text = str(value).strip()
    return [text] if text else []


def dedupe(items: list[str]) -> tuple[list[str], list[str]]:
    """`(kept, repeats)`: the first form of each item, and the later forms that repeat one."""
    seen: set[str] = set()
    kept: list[str] = []
    repeats: list[str] = []
    for item in items:
        key = " ".join(item.lower().split())
        if key in seen:
            repeats.append(item)
            continue
        seen.add(key)
        kept.append(item)
    return kept, repeats
