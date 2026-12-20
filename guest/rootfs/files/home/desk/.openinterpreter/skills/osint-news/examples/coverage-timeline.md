# Example: who reported a development first, and how coverage is going now

Run on 2026-12-19 from the repo copy of `news.py`. Outputs are real, trimmed.

## Question

"When did the US sanctions on the Intellexa spyware consortium get reported, by whom, and what is the
latest coverage of Intellexa?" (a public company group and a public government action)

## Plan

1. Google News with a date window around the event (`after:` / `before:`) to find the first reports.
2. Google News for the last 30 days, in English and in the Greek edition.
3. GDELT volume timeline for the trend (it may be rate-limited; Google News is enough without it).
4. Open the key articles in Firefox and archive them (osint-archives) before citing.

## Commands

```bash
N=/home/desk/.openinterpreter/skills/osint-news/scripts/news.py
python3 -I $N gnews "Intellexa after:2024-03-01 before:2024-03-31" --max 20 > $OSINT_CASE/sources/gnews-2024-03.json
python3 -I $N gnews "Intellexa" --when 30d --max 60 > $OSINT_CASE/sources/gnews-30d-en.json
python3 -I $N gnews "Intellexa" --hl el --gl GR --when 30d --max 60 > $OSINT_CASE/sources/gnews-30d-el.json
python3 -I $N gdelt '"Intellexa"' --mode timelinevol --timespan 3m > $OSINT_CASE/sources/gdelt-vol.json
```

## Output (trimmed)

March 2024 window, 9 items, oldest relevant first:

```
2024-03-06  International Consortium of Investigative Journalists - ICIJ  Spyware firm Intellexa hit with US sanctions ...
2024-03-28  Amnesty International Security Lab                           Case Study: The Predator Files - Amnesty ...
```

Last 30 days, English edition (60 items; `source_url` values are news.google.com redirects):

```
2026-12-11T14:54  POLITICO.eu                         Spyware merchant says Greek government bought and used illegal spyware
2026-12-11T17:35  Reuters                             Intellexa founder says Greek intelligence service purchased his company's spyware
2026-12-14T03:40  Amnesty International Security Lab  The Spyware Supply Chain: behind Intellexa's zero-day arsenal
2026-12-14T04:06  Lighthouse Reports                  Hidden Exploits - Lighthouse Reports
2026-12-15T22:53  Dark Reading                        Kryptos Logic's Ties to Intellexa Reveals Scope of Spyware Ecosystem
```

Greek edition (titles in Greek, publisher missing in some items):

```
2026-12-11T08:00  Δίκη Predator: Η κατάθεση του Ταλ Ντίλιαν της Intellexa - ...
2026-12-11T08:08  "Βόμβα" Ντίλιαν για υποκλοπές: Η ΕΥΠ αγόρασε το Predator από την Intellexa - ...
```

GDELT, from this machine on this day:

```
HTTP 429, retrying in 30 s
HTTP 429, retrying in 60 s
HTTP 429, retrying in 120 s
error: HTTP 429 from https://api.gdeltproject.org/api/v2/doc/doc?query=%22Intellexa%22&mode=timelinevol...
```

## Interpretation

- The March 2024 window points to the sanctions announcement in the first week of March 2024 (ICIJ item
  dated 6 March). Google News dates are when Google saw the item. Confirm the date in the primary
  source, here the US Treasury press release, before writing "on 5 March".
- December 2026: Greek outlets published testimony coverage on the morning of 11 December (08:00 UTC),
  hours before the English-language agency reports (Reuters 17:35 UTC). Greek media were first on
  this development.
- GDELT gave no data this time. That says nothing about coverage volume; the 60 Google News items do.

## notes.md

```
2026-12-19 gnews "Intellexa after:2024-03-01 before:2024-03-31": 9 items, earliest ICIJ 2024-03-06.
  TODO: primary source = US Treasury press release, archive it.
2026-12-19 gnews Intellexa 30d en: 60 items; el edition: Greek reports from 2026-12-11 08:00 UTC.
2026-12-19 gdelt timelinevol: HTTP 429 for 4 minutes, skipped.
```

## report.md

```
Greek outlets reported Tal Dilian's court testimony about the sale of Predator on the morning of
11 December 2026, and Reuters followed the same afternoon ("Intellexa founder says Greek intelligence
service purchased his company's spyware", Reuters, 11 December 2026, <publisher URL>, archived <Wayback URL>).
```

Replace the news.google.com redirect with the publisher URL after opening it in Firefox.

## Pitfalls met

- GDELT answered 429 for the whole retry window. Do not loop on it; continue with Google News and feeds.
- Google News links are redirects. Never cite `news.google.com/rss/articles/...`.
- The same agency story appears on many sites. Count it once and cite the agency.
