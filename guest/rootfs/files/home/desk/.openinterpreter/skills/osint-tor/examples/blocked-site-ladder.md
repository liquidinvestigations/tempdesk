# Example: a source refuses the private desk

Question: "Find the company records of Siemens on OpenCorporates and the NYT's coverage of the Greek
wiretapping case", on a private (Tor-only) desk. Both sites refused Tor exits on 2026-12-19.

All outputs below are from the private desk on 2026-12-19 (trimmed).

## Plan

1. Confirm the desk is on Tor and see what the site answers (`status`, `probe`).
2. Climb the ladder with `fetch`: direct, official onion, newest good Wayback capture.
3. If that fails or is too old, use another source for the same facts (an API, a registry).

## Commands

```bash
T=/home/desk/.openinterpreter/skills/osint-tor/scripts/tor.py
python3 -I $T status
```

```json
{"tor": true, "exit_ip": "45.66.35.44", "source_url": "https://check.torproject.org/api/ip"}
```

```bash
python3 -I $T probe https://opencorporates.com/companies?q=siemens https://www.nytimes.com/
```

```
blocked              403 3.4 s  https://opencorporates.com/companies?q=siemens  "Verify your browser · OpenCorporates"
captcha              403 0.5 s  https://www.nytimes.com/                         "nytimes.com"
```

```bash
python3 -I $T fetch "https://opencorporates.com/companies?q=siemens" --out $OSINT_CASE/sources/oc-siemens.html
```

```
rung: wayback-latest, status 200, capture_timestamp 20241010072219
tried: [direct: blocked] [wayback-latest: ok]
```

```bash
python3 -I $T fetch https://www.nytimes.com/ --out $OSINT_CASE/sources/nyt-home.html
```

```
rung: null
tried: [direct: captcha] [onion: error (TLS reset)] [wayback-latest: rate-limited]
next: "Open it in Firefox (the person can solve a CAPTCHA there), try osint-archives (archive.today), the
       site's API or another source, wait ~10 minutes for a new Tor circuit, or use a normal desk ..."
```

## Interpretation

- OpenCorporates: the archived search page is from 10 October 2024, over two years old. It can show
  which Siemens entities existed then; it cannot show today's status. For current data use the
  registries' own APIs (osint-companies: `orgs.py lei "Siemens AG"`, which worked over Tor) and cite
  those. Cite the archived page only as "as listed by OpenCorporates in October 2024".
- NYT: all three rungs failed in this session. The Wayback Machine had rate-limited the exit after many
  requests; retrying a few minutes later is reasonable. For a specific article, `fetch` the article URL,
  not the home page: articles are captured far more often.
- Neither block says anything about the content. Record them as access problems, not as findings.

## notes.md

```
- D: opencorporates.com 403 over Tor (2026-12-19 14:05 UTC); used Wayback capture 20241010072219 as historical view only
- D: nytimes.com CAPTCHA over Tor, onion TLS reset, Wayback 429; retry the article URL with read_page about 10 minutes later, then in Firefox ESR by computer use
```

## Pitfalls met

- A 200 page can still be a block: `probe` reads the page for challenge markers (Cloudflare, AWS WAF,
  DuckDuckGo's anomaly page, CAPTCHA scripts) and reports those instead of "ok".
- An archived page may contain the site's own CAPTCHA script; `fetch` treats a 200 from the archive as
  content, not as a live challenge.
- `--save-public` would ask the Internet Archive for a fresh capture. It is public and permanent: ask the
  person before using it on sensitive research.

## After the fix (private desk, 2026-12-19, later the same day)

The Wayback step now asks for the newest capture archived with HTTP 200 (the newest NYT capture was an
empty 204) and waits once on a 429. The same three blocked sites, rerun from the private desk:

```
https://www.nytimes.com/  -> wayback-latest 200 20261125014202 "The New York Times - Breaking News, US News, World"
                             tried: direct=captcha, onion=error, wayback-latest=ok
https://tineye.com/       -> wayback-latest 200 20261219103503   tried: direct=cloudflare-challenge, wayback-latest=ok
https://www.reuters.com/  -> wayback-latest 200 20261019212502 "Reuters | Breaking International News & Views"
                             tried: direct=blocked, wayback-latest=ok
```

Cite these as archived copies with their capture dates, not as the live pages.
