# Example 2: Who is behind a subsidiary, and who runs a company?

Questions: "Who owns Siemens Advanta Solutions GmbH?" and "Who are the chief executive and board of the
Norwegian state-controlled oil company Equinor?"

Plan: GLEIF for the ownership chain (parents reported by the companies themselves), then a national
register (Norway's Brønnøysund) for officers. Both are official, keyless APIs.

```bash
O=/home/desk/.openinterpreter/skills/osint-companies/scripts/orgs.py
python3 -I $O lei "Siemens Advanta Solutions" --limit 1 --tree > $OSINT_CASE/sources/lei-siemens-advanta.json
python3 -I $O no "Equinor ASA" --limit 1 --roles > $OSINT_CASE/sources/brreg-equinor.json
```

## Output (run 2026-12-19, trimmed)

`lei --tree`:
```
"lei": "529900VGZ27M5ZHAEZ97", "name": "Siemens Advanta Solutions GmbH", "jurisdiction": "DE",
"registered_as": "HRB 209510", "registered_at": "RA000304",
"legal_address": "Werner-von-Siemens-Str. 1, c/o Siemens Aktiengesellschaft, 80333, München, DE",
"corroboration": "FULLY_CORROBORATED",
"direct_parent":   {"lei": "W38RGI023J3WT1HWRP32", "name": "Siemens Aktiengesellschaft", "registered_as": "HRB 6684"},
"ultimate_parent": {"lei": "W38RGI023J3WT1HWRP32", "name": "Siemens Aktiengesellschaft"},
"direct_children_total": 0,
"source_url": "https://search.gleif.org/#/record/529900VGZ27M5ZHAEZ97"
```

`no --roles`:
```
"orgnr": "923609016", "name": "EQUINOR ASA", "form": "Allmennaksjeselskap", "founded": "1972-09-18",
"address": {"adresse": ["Forusbeen 50"], "poststed": "STAVANGER"}, "employees": 21160,
"roles": [{"role": "Daglig leder", "person": "Anders Opedal", "resigned": null},
          {"role": "Styre", "person": "Jarle Kjell Roth", "resigned": null}, ... (board members)],
"source_url": "https://virksomhet.brreg.no/nb/oppslag/enheter/923609016"
```

## Interpretation

- Siemens Advanta Solutions GmbH is registered at the Munich local court (register RA000304, HRB 209510).
  Its direct and ultimate parent, as reported to GLEIF, is Siemens AG (HRB 6684). "FULLY_CORROBORATED"
  means GLEIF's issuer checked the data against the register.
- GLEIF parents are accounting consolidation parents, not beneficial owners (people). For people, use
  registers of beneficial owners where they are public (UK PSC, `uk --psc` with a key) or annual reports.
- Equinor ASA: "Daglig leder" is the chief executive (Anders Opedal), "Styre" the board. The register also
  lists birth dates; use them only to tell namesakes apart, and do not copy them into reports about people
  in their public role.
- Not shown: shareholders. The Norwegian state's majority stake is documented in the company's annual
  report and the government's ownership report, not in this register.

## notes.md

```
2026-12-19 Siemens Advanta Solutions GmbH LEI 529900VGZ27M5ZHAEZ97, HRB 209510 Munich; parent = ultimate parent Siemens AG (LEI W38RGI023J3WT1HWRP32). GLEIF, fully corroborated.
Equinor ASA orgnr 923609016: CEO (daglig leder) Anders Opedal; board listed in sources/brreg-equinor.json.
```

## report.md

```
Siemens Advanta Solutions GmbH (Munich, HRB 209510) reports Siemens AG as both its direct and its
ultimate parent ([GLEIF record 529900VGZ27M5ZHAEZ97](https://search.gleif.org/#/record/529900VGZ27M5ZHAEZ97),
retrieved 2026-12-19).
```

## Pitfalls met

- A plain full-text LEI search for "Siemens" lists subsidiaries before the parent; `lei` tries the exact
  legal name first. Always check `registered_as` and the address.
- Register data is declared by the company and can be out of date; check `lei_last_update` and the
  register's own "last changed" date.
