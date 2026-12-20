# Example 1: Which legal entities carry a brand name, and are they sanctioned?

Question: "Intellexa sold the Predator spyware. Which companies trade under that name, where are they
registered, and are they sanctioned?"

Plan: Wikidata for the organisation and its aliases; OpenSanctions for listed entities (with registry
numbers and addresses); GLEIF and ICIJ for more entities; TED for EU public contracts. Then confirm each
entity in its national register.

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py init "intellexa entities"
export OSINT_CASE=/home/desk/Desktop/intellexa-entities
O=/home/desk/.openinterpreter/skills/osint-companies/scripts/orgs.py
python3 -I $O wikidata "Intellexa" --limit 2
python3 -I $O sanctions "Intellexa" --limit 5 > $OSINT_CASE/sources/sanctions-intellexa.json
python3 -I $O lei "Intellexa" --limit 3
python3 -I $O leaks "Intellexa" --limit 3
python3 -I $O leaks "Dilian" --limit 5
python3 -I $O ted "Intellexa" --limit 3
```

## Output (run 2026-12-19, trimmed)

`wikidata`:
```
"qid": "Q122775553", "label": "Cytrox", "description": "spyware company",
"aliases": ["Balinese Ltd.", "Peterbald Ltd.", "Cytrox Holdings", ..., "Intellexa"],
"country": ["North Macedonia", "Hungary", "Israel"], "inception": ["2017-03-00"]
```

`sanctions` (bulk file, first run downloads about 86 MB to the cache):
```
"name": "Intellexa S.A.", "aliases": "Intellexa Anonymi Etaireia", "countries": "gr",
"identifiers": "154460701000;801326153",
"addresses": "Karaoli Dimitriou 1 & Vasiliss 1, 15231 Athens; Leof Vouliagmenis 47, 16777 Elliniko; ...",
"sanctions": "CYBER2 - Executive Order 13694 (Cyber) - 2024-03-05; Entity List (EL) - Bureau of Industry and Security ... - 2023-07-17",
"lists": "US OFAC Specially Designated Nationals (SDN) List; US Trade Consolidated Screening List (CSL)",
"source_url": "https://www.opensanctions.org/entities/NK-6gzZSTQERtjSiWFZQban8V/"

"name": "Intellexa Limited", "countries": "ie", "identifiers": "665443",
"addresses": "3rd Floor, Ulysses House, Foley Street, Dublin 1",
"sanctions": same two programmes, "source_url": "https://www.opensanctions.org/entities/NK-FYB39vDy8v5BTjEbufkjiV/"
```

`lei "Intellexa"`: `"count": 0`. `leaks "Intellexa"`: `"count": 0`. `ted "Intellexa"`: `"count": 0`.

`leaks "Dilian"`:
```
"name": "4-2, NO. 30 BUILDING, SONGPINGLI ECONOMY TECHNOLOGY EMPLODER ZONE DILIAN, LIAONING PROVINCE, CHINA",
"type": ["Address"], "source_url": "https://offshoreleaks.icij.org/nodes/252302"
```

## Interpretation

- Two legal entities named Intellexa are on US sanctions and export-control lists: Intellexa S.A.
  (Greece; the identifiers look like a GEMI registry number and a Greek tax number) and Intellexa Limited
  (Ireland; 665443 is a CRO company number). Both were added to the Commerce Entity List on 2023-07-17
  and designated by OFAC on 2024-03-05.
- Wikidata merges "Intellexa" into the Cytrox item as an alias. Cytrox and Intellexa are related but
  distinct in the reporting; do not copy Cytrox's facts (country, inception) to Intellexa.
- No LEI, no ICIJ entity and no EU tender for the name. Zero hits mean "not in these datasets", not "does
  not exist": many small companies have no LEI.
- The ICIJ "Dilian" hit is a place name in China, unrelated to the person. Name-only matches are leads to
  discard or confirm, never findings.

Next steps: confirm each entity in its register (Greek GEMI publicity site and the Irish CRO in Firefox:
both are browser-only), list officers, and look for the parent companies the registers name.

## notes.md

```
2026-12-19 Intellexa: OpenSanctions -> Intellexa S.A. (GR, ids 154460701000 / 801326153) and Intellexa Limited (IE, CRO 665443),
both OFAC SDN (CYBER2, 2024-03-05) + BIS Entity List (2023-07-17). sources/sanctions-intellexa.json
Wikidata: alias of Cytrox item (Q122775553): do not merge facts. GLEIF 0, ICIJ 0, TED 0.
ICIJ "Dilian" = Chinese address, unrelated. TODO: GEMI + CRO in browser, officers.
```

## report.md

```
Two companies named Intellexa, Intellexa S.A. in Greece and Intellexa Limited in Ireland, were placed on
the US Commerce Department's Entity List on 17 July 2023 and designated by the US Treasury (OFAC) under
the cyber sanctions programme on 5 March 2024 ([OpenSanctions: Intellexa S.A.](https://www.opensanctions.org/entities/NK-6gzZSTQERtjSiWFZQban8V/);
[Intellexa Limited](https://www.opensanctions.org/entities/NK-FYB39vDy8v5BTjEbufkjiV/), retrieved 2026-12-19).
```

For publication, also cite the primary source: the OFAC press release and the Federal Register notice.
OpenSanctions is an aggregator.

## Pitfalls met

- The bulk sanctions search matches whole words: "Intellexa" finds "Intellexa S.A.", but a typo or a
  transliteration does not. Try variants and the Greek name.
- OpenSanctions bulk data is CC BY-NC: fine for journalism and research, not for commercial reuse.
