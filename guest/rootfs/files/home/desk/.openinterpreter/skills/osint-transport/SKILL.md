---
name: osint-transport
description: Use when tracking or identifying aircraft or ships: flight tracking, ADS-B, tail number/registration, ICAO hex, callsign, private or government jets, military flights, aircraft owner; vessels, AIS, MMSI, IMO, flag state, ship tracking, fishing vessels, sanctions evasion at sea.
---

# Aircraft and ships

Live aircraft positions and registry data from free public feeds, plus MMSI decoding for ships.
Historical tracks and most ship positions need accounts or paid services: say so instead of guessing.

Script: `/home/desk/.openinterpreter/skills/osint-transport/scripts/transport.py`

## Quick start

```bash
T="python3 -I /home/desk/.openinterpreter/skills/osint-transport/scripts/transport.py"
$T aircraft --reg N628TS           # registration -> hex, owner, type; live position if flying now
$T aircraft --hex 4ca7b5           # ICAO 24-bit address (6 hex digits)
$T aircraft --callsign RYR9SY      # ICAO callsign (airline ICAO code + number, e.g. BAW81, not BA81)
$T near 51.47 -0.45 --radius-nm 25 # everything flying near a point (max 250 nm)
$T mil                             # aircraft flagged military visible right now
$T opensky --bbox 51.3,-0.6,51.6,-0.2   # second source: lat_min,lon_min,lat_max,lon_max
$T mmsi 538001234                  # ship MMSI -> station type and flag state, plus browser lookup links
```

## Aircraft workflow

1. Identify: `aircraft --reg` or `--hex`. `registry` gives owner and type; `live` is empty when it is not flying.
2. Watch it on a map in Firefox: `https://globe.adsb.lol/?icao=<hex>` or `https://globe.adsbexchange.com/?icao=<hex>`.
   Both show today's track; the replay button shows recent days (ADS-B Exchange web, not the API).
3. Owner: US tail numbers (N…) → `https://registry.faa.gov/AircraftInquiry/Search/NNumberResult?nNumberTxt=N628TS`.
   Other countries have national registers (G-INFO UK, etc.). Owners are often trusts or shell LLCs: follow with
   company-registry research.
4. Second source: `opensky` on the same area at the same time. Screenshot the map with the timestamp visible.

## Ships workflow

1. `mmsi`: the first digits (MID) give the flag state; leading 00/0/111/98/99/970 mark coast stations,
   groups, SAR aircraft, auxiliary craft, navigation aids, rescue beacons.
2. Open the `lookup_in_browser` links (MarineTraffic, VesselFinder) for name, IMO, type and last position.
   Free tiers show the last position only; history is paid.
3. IMO number (7 digits, permanent for the hull, survives renames and reflagging) is the stable identifier;
   MMSI and name change. Equasis (free account) gives owner/manager history by IMO.
4. Fishing and dark-vessel activity: Global Fishing Watch map in the browser; its API needs a free
   non-commercial token.

## Sources

| Source | Gives | Key | Touches target | Over Tor |
|---|---|---|---|---|
| api.adsb.lol (v2 hex/callsign/reg/point/mil) | live positions, unfiltered community feed | no | no | likely yes |
| hexdb.io | hex↔registration, owner, type, callsign route | no | no | likely yes |
| OpenSky `/api/states/all` | live state vectors in a box | no (anonymous: current time only, ~400 credits/day) | no | sometimes blocked |
| OpenSky flights/tracks history | past flights of an aircraft | **account** (anonymous returns 403) | no | — |
| ADS-B Exchange globe (web) | live map, recent replay | no for the web map; API is paid | no | captchas likely |
| FAA registry (web) | US owner of record | no | no | usually |
| MarineTraffic, VesselFinder, MyShipTracking (web) | vessel details, last AIS position | no for basics; history paid | no | Cloudflare blocks common |
| Global Fishing Watch API | vessel identity, fishing/loitering events | free token, non-commercial | no | — |
| Equasis | IMO owner/manager/flag history, inspections | free account | no | — |

## Pitfalls

- **Only what transmits is visible.** No result does not mean it did not fly. Many military and state
  aircraft fly with transponders off or are filtered on commercial sites. FlightRadar24 and FlightAware
  hide aircraft on the owner's request; adsb.lol and ADS-B Exchange filter far less, so check them first.
- **Privacy programs.** US LADD/PIA let owners hide the tail number or use a temporary hex. A hex starting
  with `~` is a non-ICAO (TIS-B/MLAT) track. PIA hexes are not linked to the real registration in public data.
- **Callsign ≠ flight number.** Use the ICAO form (BAW81), not the IATA form (BA81). Private jets often fly
  under the registration as callsign.
- **hexdb route data is crowd-sourced** and can be years old (see `updated`). Confirm with the live track.
- **OpenSky `origin_country`** is the country of the ICAO address block, not the operator.
- **AIS is self-reported**: names, destinations and positions can be spoofed, and ships switch it off
  ("going dark"). Gaps are not proof of wrongdoing; coverage is thin far from shore without satellite AIS.
- **All times are UTC.** Convert to local time only in the final text, and say which zone.
- **Private individuals.** Tracking a private person's jet is legal with public data in most places but
  sensitive: report it only when it serves the investigation.

## Verify and cite

- Cite `source_url` and `retrieved_at` for every position; positions are snapshots and change by the second.
- Confirm identity with two sources (adsb.lol + hexdb, or OpenSky + map screenshot).
- Save JSON and screenshots under `/home/desk/Desktop/` before the desk ends: the desk is deleted with
  everything in it.

Checked against the live services on 2026-12-19.

## Examples

- `/home/desk/.openinterpreter/skills/osint-transport/examples/01-identify-a-government-aircraft.md`: identify a military aircraft from a live track (hex, registry, callsign prefix).
- `/home/desk/.openinterpreter/skills/osint-transport/examples/02-airspace-snapshot-and-vessel-flag.md`: aircraft near an airport, a flight's route, a ship's flag from its MMSI.
- `/home/desk/.openinterpreter/skills/osint-transport/references/identifiers.md`: ICAO hex, registration, callsign, squawk, MMSI, IMO: what each tells you.
