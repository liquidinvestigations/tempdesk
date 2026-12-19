# Reference: Wayback CDX and capture URLs

| Want | wayback.py | Raw CDX parameters |
|---|---|---|
| all captures of one URL, changes only | `snapshots URL` | `url=URL&collapse=digest` |
| one capture per year / month / day | `snapshots URL --collapse timestamp:4` (`:6`, `:8`) | `collapse=timestamp:4` |
| a date range | `--from 2021 --to 2022` (YYYY[MMDD[hhmmss]]) | `from=2021&to=2022` |
| the newest N | `--limit -N` | `limit=-N` |
| everything under a path / host / domain | `--match prefix` / `host` / `domain` | `matchType=prefix` (or `url=example.com/path/*`) |
| only good pages | `--status 200` | `filter=statuscode:200` |
| only PDFs | (raw API) | `filter=mimetype:application/pdf` |

Capture URL forms:

| Form | Meaning |
|---|---|
| `https://web.archive.org/web/TIMESTAMP/URL` | archived page with the Wayback toolbar; cite this |
| `https://web.archive.org/web/TIMESTAMPid_/URL` | the original bytes, no toolbar or rewritten links; read and hash this |
| `https://web.archive.org/web/2024/URL` | redirects to the capture closest to that date |
| `https://web.archive.org/save/URL` | Save Page Now: a new public capture |

CDX row fields: `urlkey` (sorted form), `timestamp` (UTC, YYYYMMDDhhmmss), `original`, `mimetype`
(`warc/revisit` = same content as an earlier capture), `statuscode` (`-` for revisits), `digest` (SHA-1 of
the content: equal digest = identical page), `length` (compressed bytes).

Limits: about 15 requests per minute per address; 429 means wait a minute. Common Crawl
(`commoncrawl` subcommand) is a second archive with monthly crawls; its index refused Tor in testing.
