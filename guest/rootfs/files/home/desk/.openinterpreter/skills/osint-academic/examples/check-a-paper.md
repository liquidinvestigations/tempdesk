# Example: check a paper before relying on it (retractions, venue, who cites it)

Run on 2026-12-19 from the repo copy of `scholar.py`. Outputs are real, trimmed.

## Question

"Two papers are cited in a campaign: the 1998 Lancet paper on MMR vaccine and autism
(DOI 10.1016/S0140-6736(97)11096-0) and a 2025 piece on spyware in Europe (DOI 10.1177/29768640251381896).
Are they sound sources?"

## Plan

1. `doi` on each: Crossref metadata, retraction/correction notices, OpenAlex record, citation counts.
2. `cites` to see who builds on the newer piece.
3. Read the venue and type: a retracted article, an editorial and a peer-reviewed article are different
   kinds of evidence.

## Commands

```bash
A=/home/desk/.openinterpreter/skills/osint-academic/scripts/scholar.py
python3 -I $A doi '10.1016/S0140-6736(97)11096-0' > $OSINT_CASE/sources/doi-lancet-1998.json
python3 -I $A doi 10.1177/29768640251381896      > $OSINT_CASE/sources/doi-spyware-2025.json
python3 -I $A cites 10.1177/29768640251381896 --limit 10 > $OSINT_CASE/sources/cites-spyware-2025.json
```

Quote DOIs that contain parentheses, or the shell fails.

## Output (trimmed)

Lancet 1998:

```json
"crossref": {"title": "RETRACTED: Ileal-lymphoid-nodular hyperplasia, non-specific colitis, and pervasive
   developmental disorder in children", "container": "The Lancet", "issued": "1998-2", "cited_by_count": 2060},
"updates": [
  {"type": "correction", "notice_doi": "10.1016/s0140-6736(04)15715-2", "date": "2004-03-06", "data_source": "retraction-watch"},
  {"type": "retraction", "notice_doi": "10.1016/s0140-6736(10)60175-4", "date": "2010-02-06", "data_source": "retraction-watch"}],
"retracted": true
```

2025 piece:

```
retracted: false   type: journal-article   container: Dialogues on Digital Society
authors: Lukas Hess (ORCID 0009-0001-1343-3513, University of Zurich), Reta Barfuss (University of Zurich), Lorenz Naegeli
OpenAlex type (in `works` output): editorial
```

`cites`:

```json
"cited_work": "Spyware against solidarity: Europe's digital drift to the far-right", "total": 1,
{"title": "Platformed migrants: An intersectional feminist perspective on datafied subjects ...", "year": 2026, "type": "editorial"}
```

## Interpretation

- The Lancet paper was retracted on 6 February 2010 (notice 10.1016/s0140-6736(10)60175-4); a correction
  notice from 2004 is also recorded. Its 2060 citations include the many papers that discuss the retraction:
  citation count is not endorsement. It cannot support the campaign's claim.
- The 2025 piece is not retracted. Crossref calls it a journal article, OpenAlex classifies it as an
  editorial: a short argued piece, not an empirical study. Cite it as an opinion of its authors, not as
  evidence for facts. One citing work so far.

## notes.md

```
2026-12-19 doi 10.1016/S0140-6736(97)11096-0: RETRACTED 2010-02-06 (Retraction Watch data via Crossref).
2026-12-19 doi 10.1177/29768640251381896: not retracted; editorial (OpenAlex), Dialogues on Digital Society; 1 citation.
```

## report.md

```
The 1998 Lancet paper cited by the campaign was retracted by the journal in 2010 (retraction notice
https://doi.org/10.1016/s0140-6736(10)60175-4; Crossref/Retraction Watch data retrieved 2026-12-19).
```

## Pitfalls

- `retracted: false` means no notice is recorded in Crossref/Retraction Watch. Check the publisher's page
  for expressions of concern, which are not always recorded.
- Crossref and OpenAlex can disagree on the type. Read the article's first page in Firefox when it matters.
