# Ownership tracing: where to look for what

| You have | You want | Look in | Command / place | Notes |
|---|---|---|---|---|
| a brand or trade name | the legal entities | sanctions lists, Wikidata, web search, the website's imprint/terms page | `sanctions`, `wikidata`, `search.py "NAME" --site ...` | one brand often = several companies in several countries |
| a legal name + country | registry number, status, address, officers | the national register | `fr`, `no`, `cz`, `uk` (key), others in Firefox | the register is the primary source; cite it |
| a company | its parent companies | GLEIF (LEI relationships), annual reports, SEC filings | `lei NAME --tree`, `sec NAME` | GLEIF parents = accounting consolidation, not people |
| a company | its beneficial owners (people) | public beneficial-owner registers (UK PSC, some EU states), leaks, court files | `uk NAME --psc` (key), `leaks` | many EU registers closed public access in 2022-2023 |
| a person in a public role | companies they direct | registers with officer search (UK, NO, FR), OpenCorporates (browser), leaks | `uk`, `no --roles`, `fr`, `leaks` | match on more than the name: birth month/year, address, nationality |
| a company or person | sanctions, PEP status | OpenSanctions (bulk or API), official lists (OFAC, EU, UK) | `sanctions NAME`, `--dataset peps` | cite the official list for publication |
| a company | public contracts | EU TED, USAspending, national procurement portals | `ted`, `usaspending` | TED blocks Tor exits |
| a company | court cases | CourtListener (US, token), national court portals | `courts` (token) | |
| an address | other companies there | leaks, registers with address search, OpenCorporates | `leaks "ADDRESS"` | formation agents host thousands of companies at one address |

Decision rules:

1. Never assert that two records are the same entity or person on the name alone. Require two more
   matching attributes (registry number, address, date of birth, nationality, officer overlap).
2. Primary over secondary: register > GLEIF > aggregator (OpenSanctions, OpenCorporates) > news > Wikidata.
3. Record dates: when the register was last updated, when you retrieved it.
4. Zero hits is not absence. Try other spellings, transliterations (Greek, Cyrillic), former names.
5. Being in a leak, on a PEP list, or at a formation-agent address is not evidence of wrongdoing.
