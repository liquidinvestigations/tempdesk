# Aircraft and ship identifiers: what each one tells you

| Identifier | Example | Assigned by | Tells you | Does not tell you |
|---|---|---|---|---|
| ICAO 24-bit address ("hex", Mode S) | `AE057C` | the state of registry, in blocks per country | the airframe (stays with the aircraft across owners in most countries); its block shows the registering state (AE-AF = US military) | who is on board; it can be reassigned when the aircraft is re-registered abroad |
| Registration ("tail number") | `SX-NEK`, `87-0031` | national registry | owner/operator via the national register; prefix = country (SX Greece, N USA, D Germany, G UK, 9H Malta, VP-B Bermuda) | the user of a leased or trust-owned aircraft |
| Callsign / flight number | `AEE674`, `RCH2001` | the operator (ICAO 3-letter code + number) | operator (AEE Aegean, RYR Ryanair, RCH US Air Mobility Command) and the scheduled flight | the airframe: the same callsign flies different aircraft on different days |
| Squawk | `7471` | air traffic control, per flight | little; 7500 hijack, 7600 radio failure, 7700 emergency | identity |
| MMSI | `237026500` | national telecom authority | the flag state (first 3 digits = MID; 237 Greece, 351-373 Panama, 636 Liberia, 538 Marshall Islands); 9-digit numbers starting 00/0 or 970-974 are coast stations, group calls or emergency beacons | owner, name or type; changes when the ship changes flag |
| IMO number | `IMO 1234567` (7 digits, last is a check digit) | IHS Markit for the IMO, once per hull | the hull for its whole life, across renames and reflagging | current owner (check Equasis with an account) |
| Call sign (ship) | `SVA1234` | flag state | flag | owner |

Rules of thumb:

- Pivot on the identifier that does not change: ICAO hex for aircraft, IMO number for ships.
- Live trackers show what is broadcast now; history needs paid accounts (ADS-B Exchange, OpenSky with an
  account, MarineTraffic). Save the JSON at the moment you see it.
- Private and government flights can be filtered (FAA LADD/PIA, operator requests) or not broadcast at all.
- Ships turn AIS off, spoof positions or swap MMSIs, especially around sanctions evasion. Corroborate with
  satellite imagery (osint-geolocation) or port records.
