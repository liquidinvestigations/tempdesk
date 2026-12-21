# Example 1: find a resource for a gap, query it with its tested URL, follow the result

Question: which public Telegram channels discuss spyware such as Predator? No osint-* skill searches Telegram
channels by topic (osint-social-media reads a channel you already know). Run on a normal desk on 2026-12-21;
the last step on a private desk. Outputs are real, trimmed.

## 1. Find candidates

```bash
K=/home/desk/.openinterpreter/skills/osint-catalogue/scripts/catalogue.py
python3 -I $K find telegram search
```

28 entries. The ones that matter for a topic search, as id, kind, normal reach, private reach, access, name:

```
ao0328 website   script script query-url TgramSearch
ao0331 website   script script query-url Teleteg
ao0336 website   script script query-url TeleSearch
ao0332 website   script script browse    Telegago
ao0339 website   browser script browse   TGScope
ao0350 telegram-bot script script person ChatSearchRobot
ao0355 website   dead   dead   browse    Detectiva
```

Prefer `query-url` entries that are `script` on this desk kind. Telegram bots need the person (examples/03).
Detectiva is dead in the trial: skip it.

## 2. Read the record

```bash
python3 -I $K show ao0336
```

```
 "query_template": "https://telesearch.me/?s={query}",
 "template_check": {"example": "https://telesearch.me/?s=Intellexa", "query": "Intellexa",
                    "normal": "pass", "private": "pass"},
 "how": "read_page {\"urls\": [\"https://telesearch.me/?s={query}\"]} (or fetch / curl when the script check was ok) ...",
 "source": "references/awesome-osint/README.md line 559"
```

## 3. Query several entries at once

`read_page` takes up to 6 URLs. A company name found nothing anywhere:

```
read_page {"urls": ["https://telesearch.me/?s=Intellexa",
                    "https://teleteg.com/search-results/?query=Intellexa",
                    "https://tgramsearch.com/search?query=Intellexa"], "goal": "Telegram channels about Intellexa"}
```

```
## You searched for Intellexa - TeleSearch
# Search Results for: Intellexa
Tekemälläsi haulla ei löytynyt tuloksia.        <- Finnish: "no results"
---
## Teleteg
**Открываем результаты**Секунду.               <- "opening results, one second": drawn by JavaScript later
---
## Результаты поиска по запросу «Intellexa».
# Ничего не найдено                              <- "nothing found"
```

`pass` in `template_check` means the URL works, not that it has results for your words. Teleteg's results load
after the first render: read it again with `find` on a result word, or use `browser_navigate` and
`browser_snapshot`. A broader word found channels:

```
read_page {"urls": ["https://tgramsearch.com/search?query=spyware"], "goal": "Telegram channels about spyware"}
```

```
# Результаты поиска по запросу «spyware»
публичный                                         <- "public"
[i Paranoici 👀](https://tgramsearch.com/join/3016135314)
702+20
Sicurezza informatica,violazioni della privacy,attacchi informatici,malware,spyware ... Telegram -> t.me/iparanoici
публичный
[GJ `°÷°` 🇵🇸](https://tgramsearch.com/join/3733076418)
Gilets Jaunes/Yellow Vest FLOSS Privacy & Security + ... + @pegasus_nso_n_other_spyware + ...
```

Search engines for Telegram are aggregators: the channel description names the real handle (`t.me/iparanoici`,
`@pegasus_nso_n_other_spyware`). Use the handle, not the aggregator's `join` link.

## 4. Read a found channel with the skill that covers it

On a private desk (Tor):

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-social-media/scripts/social.py telegram iparanoici
```

```
"channel": {"name": "iparanoici", "title": "i Paranoici 👀",
            "description": "Sicurezza informatica,violazioni della privacy,attacchi informatici,malware,spyware ...",
            "counters": {"subscribers": "700", "photos": "131", "videos": "5", "file": "1", "links": "4.92K"},
            "source_url": "https://t.me/s/iparanoici"}
```

## notes.md

```
- Telegram topic search (osint-catalogue): TeleSearch, TgramSearch: 0 hits for "Intellexa" (2026-12-21).
  TgramSearch "spyware": i Paranoici (t.me/iparanoici, ~700 subs, IT security, Italian),
  GJ channel lists @pegasus_nso_n_other_spyware. Next: read @pegasus_nso_n_other_spyware with social.py telegram.
- Teleteg: results drawn by JavaScript; not read yet.
```
