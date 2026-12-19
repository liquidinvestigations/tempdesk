# Example 1: What is this military aircraft, and who operates it?

Question: "A tracker shows a military transport with callsign RCH2001 over the Bering Sea. What aircraft
is it, and who owns it?"

Plan: list military aircraft flying now, take the hex code, look it up (live position plus registry), and
read the callsign prefix. All sources are public aggregators; the aircraft and its operator see nothing.

```bash
T=/home/desk/.openinterpreter/skills/osint-transport/scripts/transport.py
python3 -I $T mil --limit 8 > $OSINT_CASE/sources/mil-now.json
python3 -I $T aircraft --hex ae057c > $OSINT_CASE/sources/ae057c.json
```

## Output (run 2026-12-19 14:48 UTC, trimmed)

`mil` (113 military aircraft broadcasting at that moment), first entry:
```
"hex": "ae057c", "callsign": "RCH2001", "registration": "87-0031", "type": "C5M",
"lat": 58.625933, "lon": -167.416443, "alt_baro_ft": 35000, "ground_speed_kt": 476.0,
"squawk": "7471", "military_flag": true, "source_type": "adsb_icao",
"position_time": "2026-12-19T14:48:15.500000+00:00", "source_url": "https://api.adsb.lol/v2/mil"
```

`aircraft --hex ae057c`:
```
"registry": {"hex": "AE057C", "registration": "87-0031", "manufacturer": "Lockheed",
             "type": "C-5M Galaxy", "registered_owner": "United States Air Force",
             "source_url": "https://hexdb.io/api/v1/aircraft/AE057C"}
```

## Interpretation

- Hex AE057C is in the US military block (AE0000-AFFFFF). The registry gives a Lockheed C-5M Galaxy,
  serial 87-0031, owner United States Air Force.
- "RCH" (spoken "Reach") is the callsign prefix of US Air Mobility Command transport flights.
- `source_type: adsb_icao` means the aircraft itself broadcast its position; `mlat` would mean it was
  computed by receivers (less precise, and the aircraft may not be broadcasting position).
- The position is one moment. It does not say where the flight started or will land: military flights
  rarely have public schedules, so `route` is usually empty for them.

## notes.md

```
2026-12-19 14:48Z hex AE057C = C-5M 87-0031, USAF (hexdb). Callsign RCH2001 (AMC). 58.63N 167.42W, FL350, 476 kt, heading 071.
Saved: sources/mil-now.json, sources/ae057c.json. No route data.
```

## report.md

```
At 14:48 UTC on 19 December 2026 the aircraft broadcasting as RCH2001 (ICAO address AE057C) was over
the Bering Sea at 35,000 ft; the address is registered to a US Air Force C-5M Galaxy, serial 87-0031
([adsb.lol](https://api.adsb.lol/v2/hex/ae057c); [hexdb.io](https://hexdb.io/api/v1/aircraft/AE057C)).
```

## Pitfalls met

- Positions are live only. Save the JSON at the moment you see it: the same call a minute later returns a
  different position, and adsb.lol has no history.
- Many military and government flights do not broadcast, or hide the registration. Absence from `mil` is
  not evidence that a flight did not happen.
