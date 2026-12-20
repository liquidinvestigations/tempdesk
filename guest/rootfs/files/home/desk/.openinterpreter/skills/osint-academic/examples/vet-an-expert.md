# Example: vet an expert quoted in the press

Run on 2026-12-19 from the repo copy of `scholar.py`. Outputs are real, trimmed.

## Question

"A news segment quotes Ron Deibert, director of the Citizen Lab, on spyware. What is his research record
on the topic, and which of his recent works can we cite?" (a public figure in his professional role)

## Plan

1. `author` to find the OpenAlex profile(s); pick the one whose institutions match.
2. `author-works` for recent output; note which items are peer-reviewed and which are reports.
3. `works` on the topic to see who else publishes on it (for balance, and second sources).

## Commands

```bash
A=/home/desk/.openinterpreter/skills/osint-academic/scripts/scholar.py
python3 -I $A author "Ronald Deibert" --limit 3 > $OSINT_CASE/sources/openalex-author.json
python3 -I $A author-works A5008201959 --limit 10 > $OSINT_CASE/sources/openalex-deibert-works.json
python3 -I $A works "mercenary spyware journalists" --from-year 2020 --limit 10 > $OSINT_CASE/sources/openalex-topic.json
```

## Output (trimmed)

`author` (two candidates):

```json
{"name": "Ronald J. Deibert", "orcid": null, "works_count": 155, "cited_by_count": 6201, "h_index": 36,
 "last_known_institutions": ["University of Toronto", "The Citizen Lab"],
 "openalex_id": "https://openalex.org/A5008201959"}
{"name": "Ronald Deibert", "orcid": null, "works_count": 1, "cited_by_count": 16, "h_index": 1,
 "last_known_institutions": [], "openalex_id": "https://openalex.org/A5161238175"}
```

`author-works A5008201959` (year, citations, type, title, DOI):

```
2024   2  article       The Ethical and Legal Dilemmas of Digital Accountability Research ...  10.1017/aju.2024.3
2023  12  report        Triple Threat: NSO Group's Pegasus Spyware Returns in 2022 ...          None
2023   4  book-chapter  8 The Negative Externalities of Cyberspace Insecurity ...               10.1515/9781399512510-011
```

`works "mercenary spyware journalists" --from-year 2020`:

```
2022  13  report     TSpace (University of Toronto)  Hooking Candiru: Another Mercenary Spyware Vendor ...  None
2025   1  editorial  Dialogues on Digital Society    Spyware against solidarity: Europe's digital drift ...  10.1177/29768640251381896
2026   3  article    The International Journal of Human Rights  Civil society and access to justice ...    10.1080/13642987.2025.2603540
```

## Interpretation

- OpenAlex split the same person into two profiles; the second has one work and no institution. Use the
  profile with matching institutions (University of Toronto, Citizen Lab). No ORCID is linked, so confirm
  on the Citizen Lab staff page in Firefox.
- His spyware output is mostly technical reports (type `report`, no DOI, published by Citizen Lab via the
  university repository), plus peer-reviewed articles and chapters. Reports are not peer-reviewed; say so
  when citing them.
- The topic search shows other researchers publishing on spyware and civil society: second sources for
  claims, and other experts to ask.

## notes.md

```
2026-12-19 OpenAlex: Deibert = A5008201959 (155 works, h-index 36, U Toronto / Citizen Lab). Duplicate
  profile A5161238175 (1 work) ignored. No ORCID linked. Recent: AJIL Unbound 2024 article (10.1017/aju.2024.3).
```

## report.md

```
Ronald Deibert directs the Citizen Lab at the University of Toronto and has published on digital
surveillance for over two decades, including peer-reviewed work on the ethics of digital accountability
research (AJIL Unbound, 2024, https://doi.org/10.1017/aju.2024.3; OpenAlex profile
https://openalex.org/A5008201959, retrieved 2026-12-19).
```

## Pitfalls met

- Name splits and merges: one person, two OpenAlex profiles. Check institutions and topics, and prefer
  ORCID when it exists.
- h-index and citation counts differ between OpenAlex, Google Scholar and Semantic Scholar. Name the index.
