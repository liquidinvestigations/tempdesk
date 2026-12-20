# Google News search (`news.py gnews`): query syntax

Each operator below was tested with `gnews` on 2026-12-19 and returned matching items.

| Query | Effect | Tested result |
|---|---|---|
| `Intellexa site:reuters.com` | only that publisher's domain | 55 items, all Reuters, 2021-2026 |
| `intitle:Intellexa` | word must be in the headline | 93 items |
| `"Tal Dilian"` | exact phrase | 100 items |
| `Intellexa -Greece` | exclude a word | 63 items |
| `Predator (Intellexa OR Cytrox)` | either word, grouped | 100 items |
| `Intellexa after:2024-03-01 before:2024-03-31` | date window (YYYY-MM-DD) | 9 items, all March 2024 |
| `--when 30d` (script option) | last N hours/days (`12h`, `7d`, `30d`) | adds `when:30d` to the query |

Script options:

| Option | Meaning | Example |
|---|---|---|
| `--hl` | interface language of the edition | `--hl el` Greek, `--hl de` German |
| `--gl` | country of the edition | `--gl GR`, `--gl DE` |
| `--max` | items to keep (the feed holds up to about 100) | `--max 60` |

Combine for local coverage: `gnews "υποκλοπές Predator" --hl el --gl GR --when 7d`.

Notes:

- One query returns at most about 100 items. For longer periods, split with `after:`/`before:` windows.
- `published` is when Google indexed the item, usually within minutes of publication, sometimes later.
- Search in the language of the place: Greek-language outlets were hours ahead of English ones in testing.
- The feed has no article text. Open the publisher's page (Firefox) to read and cite it.
