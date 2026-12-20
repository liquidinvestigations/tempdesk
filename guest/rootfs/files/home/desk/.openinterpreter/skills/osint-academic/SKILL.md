---
name: osint-academic
description: Use when finding or checking scholarly papers, preprints, researchers or experts - literature search, DOI lookup, retractions and corrections, citations, who cites a paper, author affiliations and ORCID, open-access copies - via OpenAlex, Crossref, Semantic Scholar, arXiv, PubMed.
---

# Academic sources

For literature research and for vetting experts and scientific claims. Checked against the live services
on 2026-12-19.

Script: `python3 -I /home/desk/.openinterpreter/skills/osint-academic/scripts/scholar.py <subcommand> ...`
Output is JSON with `retrieved_at` and a `source_url` per record. Save it under
`/home/desk/Desktop/<case>/academic/`.

## Quick start

```bash
S="python3 -I /home/desk/.openinterpreter/skills/osint-academic/scripts/scholar.py"
$S works "spyware journalists" --from-year 2020 --to-year 2026 --limit 25   # add --oa --most-cited --abstracts --type review
$S author "Firstname Lastname"            # candidates with ORCID, institutions over time, h-index, topics
$S author-works A5023888391 --limit 50    # a candidate's latest works (id from `author`)
$S doi '10.1016/S0140-6736(97)11096-0'    # metadata + retractions/corrections + citation counts + abstract
$S cites 10.1038/nature12373 --limit 50   # who cites it, newest first
$S crossref "title words" --from-year 2015
$S arxiv "spyware detection"              # or field syntax: 'au:lastname', 'ti:word AND abs:word'
$S pubmed "topic words" --by-date
```

Quote DOIs that contain parentheses in the shell: `$S doi '10.1016/S0140-6736(97)11096-0'`.

## Sources

| Source | Gives | Key | Touches target? | Tor |
|---|---|---|---|---|
| OpenAlex | works, authors, institutions, citations, abstracts, retraction flag | optional `OPENALEX_API_KEY` | no | unknown |
| Crossref | publisher metadata, `updated-by` retractions/corrections (incl. Retraction Watch) | no | no | usually works |
| Semantic Scholar | citation and influential-citation counts | no (`S2_API_KEY` optional) | no | often rate limited |
| arXiv API | preprints (1 request per 3 s) | no | no | usually works |
| PubMed E-utilities | biomedical literature (3 req/s) | no (`NCBI_API_KEY` optional) | no | usually works |

OpenAlex without a key shares a small daily budget with everyone on the same IP (all normal desks share
one IP; Tor exits are shared too). If it answers 429, use Crossref or Semantic Scholar
meanwhile and retry OpenAlex later. If the person gave a key (openalex.org/settings/api), run
`export OPENALEX_API_KEY=...`. Never write keys into files on the
Desktop.

Full texts: use `open_access_url` from the output, or the publisher page in Firefox. Do not use shadow
libraries.

## Vetting an expert

1. `author "<name>"`: pick the record by ORCID and institutions; if several records match, they may be
   one person split, or one record may merge namesakes. Confirm on the ORCID page and the institution's
   staff page in the browser.
2. `author-works <id>`: are their papers in the field they are quoted on? Where do they publish?
3. For key papers: `doi <doi>`: check `retracted`, `updates`, venue.

## Checking a claim that cites a study

1. Find the paper (`works`, `crossref`, or the DOI in the article).
2. `doi`: retracted or corrected? peer-reviewed journal or preprint? read the abstract (and the full text
   if open).
3. `cites`: later work that confirms, disputes or fails to replicate it (read titles; open a few).

## Pitfalls

- Preprints (arXiv, SSRN, bioRxiv, OpenAlex `type: preprint`) are not peer-reviewed. Say so.
- Retractions: `retracted: true` or an `updates` entry of type `retraction`/`expression-of-concern`.
  A missing entry is not proof of soundness; `"unknown: DOI not found"` means no metadata was found.
- Predatory journals: unfamiliar venue + `venue_type` missing + fast publishing + broad scope. Check the
  journal in DOAJ (doaj.org) and the publisher's site; do not decide from the name alone.
- Author name ambiguity: always prefer ORCID; transliterated names (Chinese, Greek, Arabic) collide often.
- Citation counts differ between OpenAlex, Crossref, Semantic Scholar and Google Scholar. Name the source
  and date with every count.
- Dates: `issued`/`publication_date` can be online-first or print; give the one you used.
- `arxiv` with plain words requires all of them (AND). For OR or fields, write arXiv syntax yourself.

## Verify and cite

Cite by DOI (`https://doi.org/...`), with the source you used and `retrieved_at`. For a retraction,
cite the retraction notice DOI from `updates`.

## Examples

- `/home/desk/.openinterpreter/skills/osint-academic/examples/vet-an-expert.md`: an expert's OpenAlex profile, duplicate profiles, reports vs peer-reviewed work
- `/home/desk/.openinterpreter/skills/osint-academic/examples/check-a-paper.md`: retraction notices, article type, who cites a paper
