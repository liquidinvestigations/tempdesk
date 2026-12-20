# Example: web search, and what to do when engines refuse

Question: "Find recent coverage of the Intellexa/Predator spyware case."

## Plan

1. `search.py` in auto mode: it tries DuckDuckGo, DuckDuckGo Lite, Bing, Mwmbl, Wikipedia in turn.
2. Read `tried` to see which engine answered and why others failed.
3. Open the results that matter; cite the pages, not the search.

## Commands

```bash
S=/home/desk/.openinterpreter/skills/osint-web-pages/scripts/search.py
python3 -I $S "Intellexa Predator spyware" --limit 5 > $OSINT_CASE/sources/search-intellexa.json
```

Output (trimmed; real run 2026-12-19 from a machine DuckDuckGo had rate-limited):

```
engine: mwmbl, count: 5
1 Intellexa Predator spyware infects phones via ads and 2G exploits | https://cyberinsider.com/intellexa-predator-spyware-infects-phones-via-ads-and-2...
2 Risky Bulletin: Predator spyware alive despite US sanctions      | http://risky.biz/RBNEWS437/
3 Latest Intellexa news                                            | https://www.bleepingcomputer.com/tag/intellexa/
4 US sanctions Predator spyware makers for targeting gov't officia | https://therecord.media/predator-spyware-makers-sanctioned-for-targeting-governm...
5 Global: "Intellexa Leaks" investigation provides further evidenc | https://www.amnesty.org/en/latest/news/2025/12/intellexa-spyware/
tried:
 ddg      202 captcha
 ddg-lite 202 captcha
 bing     200 unrelated results (the engine distrusts this client)
 mwmbl    200 19 results
```

A site-restricted search in the same minute:

```bash
python3 -I $S "Cytrox Predator" --site citizenlab.ca --limit 5
```

```
count: 0
tried: ddg captcha, ddg-lite captcha, bing unrelated results
next: "All engines blocked or empty. Wait ~10 minutes (new Tor circuit) and retry, rephrase, or search in Firefox ..."
```

## Interpretation

- Mwmbl is a small index: it found real, relevant pages, but far fewer than DuckDuckGo would. Treat the
  list as a start, not as complete coverage.
- `--site` and `--time` are only sent to DuckDuckGo and Bing (Mwmbl and Wikipedia ignore them), so with
  those two blocked the site search returns nothing. That is a block, not an absence of pages.
- The Amnesty result points to a primary investigation ("Intellexa Leaks", December 2025): open it and
  capture it with `evidence.py url`.

## What to do next

- Wait 10 minutes and rerun: DuckDuckGo's CAPTCHA after a burst of searches usually clears.
- For one site, use the site's own search or sitemap: `page.py links https://citizenlab.ca/` or the
  site's search page through `page.py fetch`.
- Or search in Firefox with computer use; the person can solve a CAPTCHA there.

## notes.md

```
- L: search "Intellexa Predator spyware" (mwmbl; ddg/bing blocked) -> Amnesty "Intellexa Leaks" 2025-12, The Record on sanctions (sources/search-intellexa.json)
- D: site:citizenlab.ca search blocked on all engines at 14:52 UTC; retry later
```

## Pitfalls met

- Search snippets are often outdated or rewritten by the engine. Quote the page, never the snippet.
- An empty result with every engine marked captcha/blocked is not "no results exist".
