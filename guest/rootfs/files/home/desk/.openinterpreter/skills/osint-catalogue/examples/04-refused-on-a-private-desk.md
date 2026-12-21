# Example 4: an entry refuses Tor; a skill script reaches the same data

Question: is Intellexa on a sanctions list? The catalogue lists OpenSanctions' website (ao0465, People
Investigations). Run on a private desk (Tor) on 2026-12-21. Outputs are real, trimmed.

## 1. The record says it refused Tor in the trial

```bash
K=/home/desk/.openinterpreter/skills/osint-catalogue/scripts/catalogue.py
python3 -I $K show ao0465
```

```
 "url": "https://www.opensanctions.org/search/",
 "access": ["query-url"],
 "normal":  {"reach": "script", "verdict": "ok", "status": 200},
 "private": {"reach": "bot-check", "verdict": "blocked", "status": 403},
 "query_template": "https://www.opensanctions.org/search/?q={query}",
 "next_steps": ["Bot check that the agent browser did not pass: open it in Firefox ESR by computer use and click
                the checkbox (desk-browsers examples/01). ...",
                "Refuses Tor: on a private desk use an archived copy (osint-archives) or list it in the report as
                reachable from a normal desk."]
```

## 2. Check it now from this desk

```bash
python3 -I $K probe ao0465
```

```
   "verdict": "blocked",
   "status": 403,
   "title": "403 Forbidden",
   "seconds": 0.6,
```

A few minutes later, on another Tor exit, the osint-tor ladder got the search page directly:

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-tor/scripts/tor.py fetch 'https://www.opensanctions.org/search/?q=Intellexa' --out /tmp/os.html
```

```
 "rung": "direct",
 "status": 200,
   "rung": "direct",
   "verdict": "ok",
```

Tor blocks depend on the exit. `bot-check` or `unreachable` on a private desk means "refused in the trial",
not "always refused".

## 3. The skill route that does not depend on the website

The catalogue's section table sends Company Research to osint-companies, which covers sanctions. Its script reads OpenSanctions'
bulk file, which the site serves over Tor:

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-companies/scripts/orgs.py sanctions Intellexa --limit 5 \
  > $OSINT_CASE/sources/sanctions-intellexa.json
```

63 s, of which most is the 90 MB download (cached for a day in `/home/desk/Desktop/osint-cache/`):

```
 "source": "OpenSanctions bulk data (sanctions), CC BY-NC 4.0",
 "count": 2,
 "results": [
  {"schema": "Organization", "name": "Intellexa S.A.", "aliases": "Intellexa Anonymi Etaireia", "countries": "gr",
   "sanctions": "CYBER2 - Executive Order 13694 (Cyber) - 2024-03-05;Entity List (EL) - Bureau of Industry and Security ... - 2023-07-17",
   "lists": "US OFAC Specially Designated Nationals (SDN) List;US Trade Consolidated Screening List (CSL)", ...
```

## What to write

```
- Sanctions: Intellexa S.A. (gr) on the US OFAC SDN list (CYBER2, EO 13694, 2024-03-05) and the BIS Entity List
  (2023-07-17). Source: OpenSanctions bulk data, retrieved 2026-12-21 [ledger id].
- opensanctions.org search: 403 to Tor at first, 200 on a later exit. Not needed: the bulk data answered.
```

Order for any catalogue entry that refuses a private desk: the osint-* skill that covers the section, then the
osint-tor ladder (`tor.py fetch`, `read_page` later, Firefox ESR), then "Next steps for you: open it from a normal desk".
