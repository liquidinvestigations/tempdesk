---
name: osint-companies
description: Use when researching a company, organisation, owner, director, officer, beneficial owner, shell company, parent/subsidiary, LEI, sanctions or PEP screening, offshore leaks, company registry, SEC filings, public procurement/tenders/contracts, court cases, or lobbying. Ownership tracing and public-records lookups.
---

# Companies, ownership and public records

Script: `/home/desk/.openinterpreter/skills/osint-companies/scripts/orgs.py` (Python standard library only, no install).
It prints JSON. Every record has `source_url`; every output has `retrieved_at`. Cite those.
Checked against the live services on 2026-12-19.

Save every output to a file on the Desktop, so the person keeps it:

```bash
O=/home/desk/.openinterpreter/skills/osint-companies/scripts/orgs.py
mkdir -p /home/desk/Desktop/case
python3 -I $O lei "Siemens Aktiengesellschaft" --tree > /home/desk/Desktop/case/lei-siemens.json
```

## Commands

| Command | Use for |
|---|---|
| `lei NAME\|LEI [--tree]` | GLEIF legal entity: legal/HQ address, registry ID, status. `--tree`: direct parent, ultimate parent, children |
| `wikidata NAME\|Q-ID` | Company or person: owners, parent, subsidiaries, CEO, founders, positions held, party, family, DOB |
| `sec NAME\|TICKER\|CIK [--filings N]` | US-listed company: addresses, former names, recent filings with links |
| `sec-search '"exact phrase"' [--since YYYY-MM-DD] [--forms 10-K,8-K]` | Full text of all SEC filings since 2001: finds a name inside other companies' filings |
| `uk NAME\|NUMBER [--officers] [--psc]` | UK Companies House: officers, persons with significant control (beneficial owners). Needs key |
| `sanctions NAME [--dataset sanctions\|peps\|crime\|default]` | OpenSanctions screening: sanctions lists, politically exposed persons |
| `leaks NAME` | ICIJ Offshore Leaks (Panama, Paradise, Pandora Papers, Bahamas, Offshore Leaks) |
| `fr NAME\|SIREN` | France register, with officers (dirigeants) and birth month/year |
| `no NAME\|ORGNR [--roles]` | Norway register, with board, CEO, auditor |
| `cz NAME\|IČO` | Czech ARES register |
| `ted "words" [--since YYYY-MM-DD]` | EU public tenders and contract awards (buyer, winner, value), newest first |
| `usaspending NAME [--grants]` | US federal contracts (or grants) to a recipient, largest first |
| `courts "words" [--type o\|r]` | US court opinions (o) or RECAP dockets (r). Needs token |

All commands take `--limit N`. Run `python3 -I $O <command> --help` for options.

## Keys (optional, free)

Only set a key if the person gives one. Never print a key into a saved file.

- `SEC_USER_AGENT` (required for `sec`, `sec-search`): SEC refuses clients that do not declare a name and an
  email. Never ask for, set or invent one: it would identify the person to sec.gov. Unless the person set it
  themselves, search EDGAR in Firefox instead: https://www.sec.gov/edgar/search/.
- `COMPANIES_HOUSE_KEY` for `uk`: https://developer.company-information.service.gov.uk/get-started.
  Without it, use https://find-and-update.company-information.service.gov.uk/search?q=NAME in the browser
  (officers and PSC tabs are public).
- `COURTLISTENER_TOKEN` for `courts`: account at https://www.courtlistener.com/register/.
- `OPENSANCTIONS_KEY`: switches `sanctions` from the bulk file to the API (better fuzzy matching). Without a key
  the script downloads the bulk file once a day to `/home/desk/Desktop/osint-cache/` (sanctions 90 MB, peps
  190 MB, default 490 MB). Bulk data is CC BY-NC: free for non-commercial use (journalism, research).

The `uk`, `courts` and API `sanctions` paths were checked only up to the "no/invalid key" answer: no key was
available on 2026-12-19. If they fail with a key, read the error and fall back to the website.

## Sources

| Source | Gives | Key | Touches target? |
|---|---|---|---|
| GLEIF | LEI, legal address, parents/children | no | no |
| Wikidata | links between companies and people | no | no |
| SEC EDGAR | US filings, full text | UA with contact | no |
| Companies House | UK officers, PSC | free key | no |
| OpenSanctions | sanctions, PEPs, crime lists | bulk free / API key | no |
| ICIJ Offshore Leaks | offshore entities, officers, intermediaries | no | no |
| recherche-entreprises (FR) | Sirene + RNE, officers | no | no |
| Brønnøysund (NO) | register, roles | no | no |
| ARES (CZ) | register | no | no |
| TED (EU) | tenders, awards, winners | no | no |
| USAspending | US contracts, grants | no | no |
| CourtListener | US opinions, dockets | free token | no |

Over Tor (private desk, tested 2026-12-19) every subcommand worked except `ted` (EU TED answers 403 to Tor
exits). Websites are worse than the APIs: OpenCorporates, the UK Companies House site and
annuaire-entreprises answer 403 or "verify your browser" to Tor, while their APIs (`uk` with a key, `fr`)
work. The bulk `sanctions` download took 30 s. If a source is blocked, see the osint-tor skill.

None of these contact the company or person you research. Visiting the company's own website does.

## Registries without an API (use the browser)

Checked that each opens on 2026-12-19. Some show a captcha or block scripts: use read_page or Firefox, not curl.

- Romania: https://www.onrc.ro/ (official, paid extracts), https://www.listafirme.ro/ (free summary)
- Greece: https://publicity.businessportal.gr/ (GEMI)
- Germany: https://www.handelsregister.de/, https://www.unternehmensregister.de/, https://www.bundesanzeiger.de/ (annual accounts)
- Netherlands: https://www.kvk.nl/ · Italy: https://www.registroimprese.it/ · Luxembourg: https://www.lbr.lu/
- Malta: https://register.mbr.mt/ · Bulgaria: https://portal.registryagency.bg/ · Estonia: https://ariregister.rik.ee/
- Denmark: https://datacvr.virk.dk/ · Ireland: https://core.cro.ie/ · Poland: https://wyszukiwarka-krs.ms.gov.pl/ (these block scripts)
- Czech officers/owners: https://or.justice.cz/ (link given by `cz`)
- Many countries at once: https://opencorporates.com/ (web search free; API needs a paid/approved key),
  https://www.northdata.com/ (DE/EU, partly paid)
- Lobbying: EU https://transparency-register.europa.eu/, https://www.lobbyfacts.eu/, https://www.integritywatch.eu/;
  US https://www.opensecrets.org/
- Beneficial ownership open data: https://bods-data.openownership.org/ (bulk downloads)
- OCCRP Aleph (https://aleph.occrp.org/): leaked and registry data, needs an account; API needs a key.

## Method: tracing who owns and runs a company

1. **Pin the entity.** Find it in its home registry (country-specific command or website). Record the registry
   number, legal form, registered address, creation date. The registry number is the identity, not the name.
2. **People.** List directors and officers with appointment/resignation dates (`uk --officers`, `fr`,
   `no --roles`, registry websites).
3. **Owners.** Beneficial owners / PSC (`uk --psc`; EU registers often restrict access). Shareholders that are
   companies: repeat step 1 for each, in their own country.
4. **Group structure.** `lei NAME --tree` for accounting parents and subsidiaries. `wikidata` for reported
   owners, parents, subsidiaries. `sec`/`sec-search` for US-listed groups (exhibit 21 lists subsidiaries).
5. **Screen** every company and person found: `sanctions NAME`, `sanctions NAME --dataset peps`, `leaks NAME`.
6. **Money and power.** Public contracts (`ted`, `usaspending`), courts (`courts`, national court portals),
   lobbying registers, news (other skills).
7. **Write it down** as a table: entity, ID, relation, date, source_url. Mark each link "documented" (a register
   says so) or "inferred" (you deduced it).

## Pitfalls

- **A name is not an identity.** Common names, transliteration (Δημήτρης / Dimitris / Dimitrios), and name order
  produce false matches. Assert that two records are the same person or company only when IDs, birth date,
  address or registry number also agree. Say which fields matched.
- `sanctions` without a key is a strict word match: every word of the query must appear in one name or alias.
  Try surname only, other spellings, and the company's former names. Zero hits is not proof of absence.
- `ted` uses TED's fuzzy `~` match (a search for "Intracom" also returns "Intrac"). Check every winner name.
- `lei --tree`: a `null` parent means none was reported (GLEIF accepts "reporting exceptions"), not that none
  exists.
- Registry data is self-declared by the company and rarely verified. Owners can hide behind nominees, trusts and
  foreign companies. Dates of filings lag reality by weeks or months.
- Wikidata and OpenCorporates are secondary: confirm each fact in the primary register or document.
- Being in the Offshore Leaks database, or being a PEP, is not evidence of wrongdoing. Report it neutrally.
- Note `retrieved_at` on every finding: registers change; a director today may not have been one then.
- Respect limits: Companies House 600 requests / 5 min, SEC 10 / second, GLEIF and Wikidata: a few per second.
  The script retries 429/5xx itself. Do not loop thousands of queries.
- Private desks reach the internet only through Tor. Some sites refuse Tor (403, captcha). Say so to the person;
  do not try to get around blocks.

## Verify and cite

- For each claim give: what, the `source_url`, the register name, the record ID, `retrieved_at`.
- Open the most important `source_url`s in Firefox and save the page (Ctrl+S) or a PDF into the case folder.
- Prefer the official register over aggregators. If two sources disagree, report both.

## Examples

- `/home/desk/.openinterpreter/skills/osint-companies/examples/01-sanctions-and-entity-check.md`: which legal entities carry a brand name, and their sanctions (Intellexa).
- `/home/desk/.openinterpreter/skills/osint-companies/examples/02-parent-company-and-officers.md`: a subsidiary's parent (GLEIF) and a company's officers (national register).
- `/home/desk/.openinterpreter/skills/osint-companies/references/ownership-tracing.md`: where to look for owners, officers, sanctions, contracts; matching rules.
