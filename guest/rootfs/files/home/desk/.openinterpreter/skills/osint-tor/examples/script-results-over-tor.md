# Example: what the skill scripts did on a private desk

Real results of one run of every skill script from a private (Tor-only) desk on 2026-12-19, compared with
the same commands on a direct connection. Use it to predict which step of a plan will need another route.

## Commands that behaved the same over Tor

Most finished in 1-4 s with output identical to the direct run, for example (output trimmed):

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-social-media/scripts/social.py telegram durov
```

```json
{"source": "telegram", "channel": {"name": "durov", "title": "Pavel Durov",
 "description": "Founder/CEO/Owner of Telegram. ..."}, "count": 20}
```

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-youtube/scripts/yt.py transcript dQw4w9WgXcQ --format txt
```

```
# Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)
[0:18] We're no strangers to love ... (1.9 s)
```

Same result over Tor: academic (OpenAlex, Crossref, arXiv, PubMed), Wayback CDX and captures, GLEIF,
Wikidata, SEC, OpenSanctions bulk file (30 s), ICIJ, French/Norwegian/Czech registries, USAspending, RDAP,
DNS over HTTPS, urlscan, Nominatim, Bluesky, Mastodon, Reddit archives, Hacker News, GitHub, Telegram,
X oEmbed, adsb.lol, page.py, netcapture, all YouTube subcommands, Google News RSS.

## Slower over Tor

| Command | Direct | Tor |
|---|---|---|
| `net.py history bellingcat.com` | 7.5 s | 82.8 s |
| `transport.py opensky --bbox ...` | 0.2 s | 99.0 s |
| `geo.py near` / `overpass` | 36 s | 40-44 s (mostly the Overpass server itself) |

## Failed over Tor

```
news.py gdelt "spyware" --timespan 1w        HTTP 429, retrying in 30 s | 60 s | 120 s
                                             error: ... The handshake operation timed out   (347.7 s)
orgs.py ted "surveillance software"          403 ERROR - The request could not be satisfied (CloudFront)
wayback.py commoncrawl https://citizenlab.ca/   [SSL: UNEXPECTED_EOF_WHILE_READING] ... index.commoncrawl.org
net.py ip 1.1.1.1                            "shodan_internetdb": {"error": "HTTP Error 403: Forbidden"} (rest of the output fine)
```

## What to do with this

- News volume over time: use `news.py gnews` and RSS instead of GDELT on a private desk.
- EU procurement: TED's website in Firefox (the person may need to solve a challenge), or a normal desk.
- Common Crawl: use the Wayback Machine; it covers the same need.
- Shodan InternetDB: note it as unavailable; `net.py ip` still returns RIPEstat and DNS data.
- Set expectations: tell the person when a step will take minutes, and run long steps with
  `setsid nohup ... &` writing to a log in the case folder.
