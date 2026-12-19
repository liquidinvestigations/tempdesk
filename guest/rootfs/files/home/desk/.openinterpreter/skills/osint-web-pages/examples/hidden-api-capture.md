# Example: find the JSON API behind a search page, then query it directly

Question: "Does Intellexa have a Legal Entity Identifier (LEI)?" The GLEIF search site
(search.gleif.org) is a JavaScript app: `page.py fetch` returns an empty shell, so capture what it calls.

## Plan

1. Launch a debug browser, open the search page, record its requests for 20 s.
2. Find the requests that return JSON with the data.
3. Replay the useful one with plain HTTP and keep that output as the source.

## Commands

```bash
N=/home/desk/.openinterpreter/skills/osint-web-pages/scripts/netcapture.py
python3 -I $N launch --headless
python3 -I $N capture "https://search.gleif.org/#/search/simpleSearch=intellexa&fulltextFilterId=LEIREC_FULLTEXT&currentPage=1&perPage=15&expertMode=true" \
  --seconds 20 --out $OSINT_CASE/sources/gleif-capture.jsonl
python3 -I $N stop --wipe
```

Output of `capture` (trimmed; real run 2026-12-19):

```json
{
 "requests_seen": 31,
 "requests_saved": 19,
 "api_like_requests": [
  {"method": "GET", "status": 200, "type": "XHR", "mime": "application/json", "url": "https://api.gleif.org/api/v1/fields"},
  {"method": "GET", "status": 200, "type": "XHR", "mime": "application/json", "url": "https://api.gleif.org/api/v1/countries?page%5Bsize%5D=99999"},
  ...
 ]
}
```

Listing the JSONL (url and first bytes of each body) shows the search itself:

```
GET 200 application/json https://api.gleif.org/api/v1/fuzzycompletions?q=intellexa&field=fulltext
  body: {"data":[{"type":"fuzzycompletions","attributes":{"value":"INTELLEGANT"},"relationships":{"lei-records":{"data":{"id":"699400QLUEH5ILYY4B57"} ...
GET 200 application/json https://api.gleif.org/api/v1/autocompletions?q=intellexa&field=fulltext
  body: {"data":[]}
GET 200 text/javascript https://www.google.com/recaptcha/api.js?render=...
```

Replay without the browser:

```bash
curl -s -g 'https://api.gleif.org/api/v1/fuzzycompletions?q=intellexa&field=fulltext' > $OSINT_CASE/sources/gleif-fuzzy-intellexa.json
```

```
INTELLEGANT 699400QLUEH5ILYY4B57
INTELLEXISOLVI S.R.L. 815600D696EF7B358140
INTELLERA CONSULTING S.P.A. 8156008B59B6F4A30C66
Intellexit Investments C.V. 7245005BGHU08MXLV854
```

## Interpretation

- GLEIF's site is a front end for the public API at `api.gleif.org/api/v1/`; no key, no cookies needed.
  (The osint-companies script `orgs.py lei` already uses this API; this example shows how you would
  have found it.)
- The exact search returned nothing and the fuzzy matches are different companies. Result: no LEI
  registered under the name Intellexa on 2026-12-19. Companies are not obliged to have an LEI, so this
  says nothing about whether the companies exist.
- The page also loads Google reCAPTCHA. Replaying the API directly did not need it; if an API answers
  401/403 without the browser, stop and use the website instead of imitating the browser.

## notes.md

```
- D: GLEIF has no LEI for "Intellexa" (exact: 0; fuzzy: unrelated names) on 2026-12-19 (sources/gleif-fuzzy-intellexa.json)
```

## Pitfalls met

- OpenSanctions' search page, captured the same way, made no API calls: its results are in the HTML.
  Then use `page.py embedded` or read the HTML, not netcapture.
- `stop --wipe` deletes the throwaway browser profile; run it, or the debug browser keeps using RAM.
