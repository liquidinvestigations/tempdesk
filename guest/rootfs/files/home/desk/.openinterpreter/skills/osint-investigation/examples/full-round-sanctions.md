# Example: a full round, from question to cited finding

Question from the person: "When and by whom was the Intellexa spyware consortium sanctioned, and who was
named?" Subject: a company group and its founder, both named in a public government act.

## Plan

1. Open a case folder and log the question.
2. Get the primary source (the government's own announcement), not news about it.
3. Capture it as evidence (hash + copy), and find an archived copy for the citation.
4. Write the finding with its source; list what is still open.

## Commands

```bash
E=/home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py
python3 -I $E init "intellexa sanctions"
export OSINT_CASE=/home/desk/Desktop/intellexa-sanctions
python3 -I $E note "Q: when and by whom was Intellexa sanctioned, who was named?"
```

The primary source was found with search (osint-web-pages `search.py "Intellexa sanctions treasury"`):
the US Treasury press release jy2155. Capture it:

```bash
python3 -I $E url https://home.treasury.gov/news/press-releases/jy2155 --note "OFAC press release, 5 March 2024"
```

Output (trimmed):

```json
{
 "record": {
  "type": "url",
  "source_url": "https://home.treasury.gov/news/press-releases/jy2155",
  "status": 200,
  "retrieved_at": "2026-12-19T14:46:05+00:00",
  "bytes": 75485,
  "sha256": "222a9785509765967aa7170410576fc8c99e3930c98b11fbbda02dc9f6fefdc0",
  "path": "evidence/20261219T144605Z-home-treasury-gov-news-press-releases-jy2155/body.html",
  "id": "E001"
 }
}
```

Read the saved copy, not your memory of the page. The captured text says (trimmed):

> Treasury Sanctions Members of the Intellexa Commercial Spyware Consortium ... Tal Jonathan Dilian
> (Dilian) is the founder of the Intellexa Consortium, and is the architect behind its spyware tools ...
> Cytrox AD is a North Macedonia-based company within the Intellexa Consortium and acts as a developer
> of the consortium's Predator spyware.

Find the archived copy made at the time (osint-archives):

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-archives/scripts/wayback.py closest \
  https://home.treasury.gov/news/press-releases/jy2155 --at 20240306
```

```json
"closest": {"status": "200", "timestamp": "20240306233740",
 "url": "http://web.archive.org/web/20240306233740/https://home.treasury.gov/news/press-releases/jy2155"}
```

Log the finding and produce the sources table:

```bash
python3 -I $E note "F: OFAC designated Intellexa entities and founder Tal Dilian on 2024-03-05 (E001)"
python3 -I $E report
```

```
| # | Source | Retrieved (UTC) | SHA-256 (first 16) | Local copy | Archived copy | Note |
| E001 | https://home.treasury.gov/news/press-releases/jy2155 | 2026-12-19T14:46:05+00:00 | 222a978550976596 | evidence/.../body.html |  | OFAC press release, 5 March 2024 |
```

## Interpretation

- Shows: the US Treasury (OFAC) announced the designations on 5 March 2024; it names Tal Dilian as
  founder and lists consortium companies including Cytrox AD.
- Does not show: whether the designations are still in force today, or EU/UK measures. Check the
  current OFAC list (osint-companies `orgs.py sanctions "Tal Dilian"`) and other jurisdictions.
- The press release also names a corporate services provider. Mention people beyond the question only
  if the report needs them.

## notes.md and report.md

notes.md (log lines written by `evidence.py note`):

```
- 2026-12-19T14:46:08+00:00 F: OFAC designated Intellexa entities and founder Tal Dilian on 2024-03-05 (E001)
```

report.md, Findings:

```
1. On 5 March 2024 the US Treasury's OFAC sanctioned members of the Intellexa consortium, naming its
   founder Tal Dilian and the Predator developer Cytrox AD. Confidence: high (primary source). Sources: [1]
...
[1] US Treasury, "Treasury Sanctions Members of the Intellexa Commercial Spyware Consortium", press release
    jy2155, 5 March 2024, https://home.treasury.gov/news/press-releases/jy2155 (retrieved 2026-12-19,
    sha256 222a9785...; archived https://web.archive.org/web/20240306233740/https://home.treasury.gov/news/press-releases/jy2155)
```

## Pitfalls met

- The date in the URL or in a news article can differ from the act itself. Quote the date in the
  primary source.
- `report` leaves "Archived copy" empty unless you used `url --archive`. Either rerun with `--archive`
  (a public capture) or paste the existing Wayback URL into the citation, as above.
