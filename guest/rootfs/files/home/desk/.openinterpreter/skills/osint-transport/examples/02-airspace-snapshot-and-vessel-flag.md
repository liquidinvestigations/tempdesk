# Example 2: What is flying over a place right now, and what does a ship's MMSI tell you?

Question: "Which aircraft are near Athens airport right now, and where is flight AEE674 going? A post also
quotes a vessel with MMSI 237026500: which flag is it?"

Plan: a radius query around the airport, a callsign lookup for registry and route, an offline MMSI decode,
then the browser for the vessel's identity.

```bash
T=/home/desk/.openinterpreter/skills/osint-transport/scripts/transport.py
python3 -I $T near 37.936 23.944 --radius-nm 25 > $OSINT_CASE/sources/athens-now.json
python3 -I $T aircraft --callsign AEE674
python3 -I $T mmsi 237026500
```

## Output (run 2026-12-19 14:48 UTC, trimmed)

`near` (6 aircraft):
```
hex     callsign  registration  type  alt_ft  speed_kt
46864e  -         SX-ARN        P28A  2200    88
46b8ab  AEE674    SX-NEK        A20N  6850    234
48c2b8  RYR1243   SP-RZV        B38M  2150    167
46ced4  SEH311    SX-SVT        AT76  6625    234
"source_url": "https://api.adsb.lol/v2/point/37.936/23.944/25"
```

`aircraft --callsign AEE674`:
```
"registry": {"registration": "SX-NEK", "type": "A320 271NSL", "registered_owner": "Aegean Airlines"},
"route": {"route_icao": "LGAV-LIRQ", "updated": "2025-05-18T18:30:22+00:00",
          "note": "Crowd-sourced schedule route for this callsign; confirm against the live track."}
```

`mmsi 237026500`:
```
"station_type": "ship station", "mid": "237", "flag": "Greece",
"note": "The MID gives the flag state that issued the MMSI, not the owner's country. ...",
"lookup_in_browser": ["https://www.marinetraffic.com/en/ais/details/ships/mmsi:237026500", ...]
```

## Interpretation

- Six aircraft within 25 nm, mostly airliners climbing out of or descending into Athens (LGAV). SX- is the
  Greek registration prefix, SP- Polish; the P28A without a callsign is a light aircraft.
- AEE674 is an Aegean Airlines A320neo; the crowd-sourced route is Athens (LGAV) to Florence (LIRQ), last
  updated in May 2025. Confirm with the airline's timetable or the live track before stating it.
- MMSI 237026500: MID 237 = Greece, ship station. That is the flag, not the owner or the ship's name.
  The vessel's name, IMO number and type need a lookup in the browser (MarineTraffic or VesselFinder),
  and those sites often block Tor.

## notes.md

```
2026-12-19 14:48Z near LGAV 25 nm: 6 aircraft (sources/athens-now.json). AEE674 = SX-NEK A320neo Aegean, route LGAV-LIRQ (hexdb, crowd-sourced, 2025-05).
MMSI 237026500: Greek flag (MID 237). Name/IMO not yet checked (MarineTraffic in Firefox).
```

## report.md

```
The vessel's MMSI, 237026500, carries the maritime identification digits 237, assigned to Greece, which
means the identity was issued under the Greek flag ([ITU MID list via Wikipedia](https://en.wikipedia.org/wiki/Maritime_identification_digits)).
```

## Pitfalls met

- adsb.lol caps `near` at 250 nm and returns only aircraft seen in the last minute.
- AIS identities can be spoofed or reused; a flag from the MMSI must be checked against the registry
  data (IMO number) before it goes into a report.
