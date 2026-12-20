---
name: osint-tor
description: "Use when working from a private (Tor-only) desk, or when a site answers with a CAPTCHA, 'Just a moment...', 403, 429, a JavaScript wall or a login wall: check the Tor connection, recognise the block type, use an official .onion mirror, an archived copy, an API or another source instead."
---

# Working over Tor (private desks)

A **private desk** sends every connection through Tor (a transparent gateway: no proxy settings needed,
`.onion` names resolve). Sites see a Tor exit address, shared with many other Tor users, so some of them
slow down, rate-limit, CAPTCHA or refuse it. Exits change for new connections about every 10 minutes; you
cannot force a new circuit from the desk. A **normal desk** uses the server's own address instead.

Script: `T=/home/desk/.openinterpreter/skills/osint-tor/scripts/tor.py`

```bash
python3 -I $T status                       # {"tor": true, "exit_ip": ...}
python3 -I $T probe URL [URL...]           # verdict per URL: ok, cloudflare-challenge, aws-waf-challenge, captcha,
                                           #   javascript-wall, login-wall, blocked, rate-limited, http-NNN, error
python3 -I $T onion [name]                 # official onion mirrors, and whether they load from scripts
python3 -I $T fetch URL --out FILE         # ladder: direct -> official onion -> latest Wayback capture
python3 -I $T fetch URL --save-public      # ... -> fresh Save Page Now capture (PUBLIC: anyone can see it)
```

Web search that works over Tor: `osint-web-pages/scripts/search.py` (DuckDuckGo through curl, Bing, Mwmbl,
Wikipedia, with pacing and a relevance check). Updating preinstalled tools over Tor: the `osint-tools` skill.

## What worked from a private desk (tested 2026-12-19)

| Works over Tor | Blocks Tor or needs the browser |
|---|---|
| All skill scripts except the right column (academic, archives, companies, domains, geolocation, social, transport, YouTube, web pages, news RSS and Google News RSS) | **GDELT** (429 for minutes, then timeouts), **EU TED** (403), **Common Crawl index** (TLS reset), **Shodan InternetDB** (403) |
| YouTube watch pages, search, transcripts (`osint-youtube`), and yt-dlp metadata + subtitles | **Google** search (JavaScript wall), **Google Scholar** (CAPTCHA), **Google Lens** (CAPTCHA) |
| DuckDuckGo HTML/Lite **via curl** (Python's HTTP client gets the CAPTCHA); bursts of searches get a CAPTCHA for some minutes | **Brave Search** (429), **Startpage**, **Mojeek** (CAPTCHA), **Qwant** (403), **Yandex** web search (403) |
| Bing (often serves unrelated pages to scripts: search.py discards them), Mwmbl, Wikipedia API | **Bing** sometimes; **TinEye**, **MarineTraffic**, **Flightradar24**, **ResearchGate** (Cloudflare challenge) |
| X single posts (oEmbed), Telegram `t.me/s/`, Bluesky, Mastodon, Reddit (+ old.reddit, onion), VK; TikTok, Instagram and LinkedIn public pages load (logged-out content only, 40-60 s) | **Threads** (429), **Facebook** (400 to scripts; its onion fails from scripts: use Brave) |
| Wayback Machine (CDX, captures, Save Page Now), archive.today (resolves to IPv6 only; often CAPTCHA in the browser) | **OpenCorporates** (403 "verify your browser"), **UK Companies House** website (403), **annuaire-entreprises** website (403: the API in osint-companies works) |
| SEC EDGAR, OpenSanctions, ICIJ API, OpenStreetMap/Nominatim/Overpass, Copernicus Browser, ADS-B Exchange, Yandex Images | **ICIJ** and **Semantic Scholar** websites (AWS WAF JavaScript challenge: the APIs work) |
| BBC, DW, ProPublica (clearnet), BBC/DW/Reddit/DuckDuckGo/SecureDrop/Tor Project onions; GitHub, PyPI, astral.sh | **NYT**, **Reuters** (CAPTCHA), **Guardian** (406 to scripts) |

## When something is blocked: the ladder

1. **Is it really blocked?** `tor.py probe URL`. A 200 can still be a challenge page; trust the verdict.
2. **Use the site's API or data instead of its pages.** Most skills already do (ICIJ, Semantic Scholar,
   companies registries, Reddit archives). APIs are rarely behind CAPTCHAs.
3. **Official onion mirror.** `tor.py onion` / the site's `Onion-Location` header. `curl` refuses `.onion`
   names by design: use `tor.py fetch`, `page.py`, `read_page` or Firefox.
4. **An archived copy.** `tor.py fetch URL` falls back to the newest Wayback capture; cite it *as an archived
   copy with its date*. For a fresh copy, `--save-public` asks the Internet Archive to fetch the page from its
   own address. That capture is public and permanent: ask the person first when the research is sensitive.
5. **Wait and retry.** Rate limits (429, DuckDuckGo's CAPTCHA) often clear within 5-10 minutes, and new
   connections get a new circuit after about 10 minutes. Space requests out; never hammer.
6. **The agent browser.** `read_page` (tempdesk-browser MCP) opens the page in the agent browser, a
   Brave window on the desk, and gives a check 45 s to clear. Anubis proof-of-work pages clear by
   themselves; a Cloudflare "Verify you are human" checkbox is clicked with the desk's real pointer, at
   most twice. Most Tor exits pass after that click; some exits never do. If it answers BLOCKED, go on
   with rungs 1-4 for that page, and try `read_page` again about 10 minutes later (another exit).
7. **Firefox ESR by computer use.** Firefox is the person's browser and already open: ctrl+l, type the
   address, Return, wait 8-10 s, `get_app_state` piped through `desk-browsers/scripts/cu_state.py`, which
   names the "Verify you are human" checkbox and its element_index; click it once by that index, wait,
   read again. On 2026-12-20 that one click passed congress.gov's check on the first try. Firefox passes
   some checks that Brave does not. Full flow: desk-browsers `examples/01-firefox-open-page-bot-check.md`.
8. **Report it.** Work on unattended: do not stop to ask the person to solve a check. Only when every rung
   above has failed, say in the final report which pages stayed blocked and that a normal (non-Tor)
   desk can reach them, accepting that the site then sees the server's address.

Never: CAPTCHA-solving services, rotating proxies, fake accounts, or third-party "unblocker"/reader proxies
(they see everything you fetch and break the privacy the private desk exists for). `web_search` computes
the proof-of-work checks that Startpage (Anubis) and Mojeek (ALTCHA) ask every client to compute; that is
what those checks are designed for.

## Pitfalls

- **Exit location.** Sites localise by the exit's country: language, prices, search results and cookie
  walls change between requests. Set the language explicitly (`--hl`, `--region`, `Accept-Language`).
- **Fingerprints.** Some sites treat curl, Python and Brave differently (DuckDuckGo: curl passes, Python
  does not). If one client is blocked, try another before giving up.
- **Speed.** Expect 1-60 s per request; heavy pages (Instagram, LinkedIn, TikTok, YouTube) take 40-90 s.
  Use generous timeouts, and download only what you need (the desk's files are in RAM).
- **Logging in over Tor** (only if the person does it themselves) often triggers "suspicious login"
  checks and can lock their account. Prefer logged-out sources.
- **Onion services fail too:** some load only in a Tor-aware browser. `onion` shows which ones loaded from
  scripts in testing.

Checked against the live services from a private desk on 2026-12-19.

## Examples

- `/home/desk/.openinterpreter/skills/osint-tor/examples/blocked-site-ladder.md`: two sites that refuse Tor, the `fetch` ladder, and how to record the result.
- `/home/desk/.openinterpreter/skills/osint-tor/examples/script-results-over-tor.md`: what every skill script did on a private desk: same, slower, failed, and the alternatives.
