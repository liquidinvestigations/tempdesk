# Reference: grading sources and findings

## Source types, strongest first

| Type | Examples | Use |
|---|---|---|
| Primary record | official register entry, court filing, government press release, the company's own filing, the original video/post | cite directly; capture with `evidence.py url` |
| Primary statement | interview, the subject's own website or account | cite as "X says"; it is a claim, not a fact |
| Secondary, original reporting | investigation by a named outlet with its own documents | cite, and look for the documents it relies on |
| Secondary, aggregated | wire copy, rewrite, Wikipedia, aggregator | use to find primary sources; do not cite alone |
| Unattributed | anonymous post, forum, paste, leaked file without provenance | lead only; never a finding by itself |

## Confidence of a finding

| Confidence | Rule |
|---|---|
| high | a primary record, or two independent sources that do not copy each other, with matching dates and identifiers |
| medium | one reliable secondary source, or primary sources that match on name only (no ID, date of birth, address) |
| low | a single weak source, a name-only match, or an inference; say what would confirm it |

## Matching people and companies

Never treat a name match as the same entity. Confirm with at least one of: registration number, LEI,
date of birth, address, a link the source itself makes (same email, same photo, cross-links between
accounts). Write which identifier made the match.

## Dates

Keep three dates apart: when the event happened, when it was published, when you retrieved or the archive
captured it. Write all times in UTC, or with the offset.

## What to write when nothing was found

"No record was found in X (searched on DATE for TERMS)". Absence in one source is not proof of absence.
