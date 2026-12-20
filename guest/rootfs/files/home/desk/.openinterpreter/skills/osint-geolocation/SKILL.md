---
name: osint-geolocation
description: Use when finding where or when a photo or video was taken - geolocation, chronolocation, sun position and shadow direction, geocoding addresses, coordinates, OpenStreetMap/Overpass searches for churches, towers, shops near a point, satellite imagery, street view, map links, distance and bearing.
---

# Geolocation and chronolocation

Find where (geolocation) and when (chronolocation) an image or video was made, and prove it with a
match anyone can repeat. `geo.py` is python3 standard library only.
Checked against the live services on 2026-12-19 (Nominatim, overpass-api.de). Sun math checked against
pysolar on 400 random points/times (max difference 0.02° elevation, 0.07° azimuth) and against
published sunrise/sunset times.

## Quick start

```bash
G=/home/desk/.openinterpreter/skills/osint-geolocation/scripts/geo.py
python3 -I $G geocode "Syntagma Square, Athens" --lang en   # place -> lat/lon (OpenStreetMap Nominatim)
python3 -I $G reverse 37.9755 23.7349 --lang en             # lat/lon -> address
python3 -I $G near 37.9755 23.7349 500 amenity=place_of_worship man_made=tower
python3 -I $G sun 37.9755 23.7349 "2024-06-01T14:30+03:00"  # sun azimuth/elevation, shadow, sunrise/set
python3 -I $G shadow-time 37.9755 23.7349 2024-06-01 300 --shadow --tz +03:00   # when do shadows point 300°?
python3 -I $G distance 37.9755 23.7349 37.9715 23.7257      # metres + bearing
python3 -I $G links 37.9755 23.7349                         # OSM, satellite, street-level, Copernicus...
echo 'nwr["railway"="station"](around:2000,37.97,23.73); out center;' | python3 -I $G overpass -
```

Times MUST carry a zone (`+03:00` or `Z`). Azimuths are degrees from TRUE north, clockwise.
Nominatim allows 1 request per second: the script waits; do not run it in parallel loops.

## Method: geolocation

1. **Collect clues** from the image, write them down: script and language on signs, phone numbers and
   area codes, shop names/chains, licence plates (colour, format, country band), road markings
   (centre line colour, kerb paint), traffic signs, which side cars drive on, bollards, power poles,
   architecture, vegetation, terrain and mountains, coastline, the sun.
2. **Narrow the area:** country -> region -> town. Use the uploader's other posts and the claim.
3. **Search features:** `near` / `overpass` for combinations (e.g. a church within 200 m of a railway
   and a river). Overpass QL examples:
   - `nwr["amenity"="fuel"]["brand"="Shell"](around:3000,LAT,LON); out center;`
   - `way["bridge"="yes"]["railway"](BBOX_S,BBOX_W,BBOX_N,BBOX_E); out center;`
   Build harder queries manually at https://overpass-turbo.eu in Firefox.
4. **Match** on satellite and street-level imagery (`links`): line up at least 3 independent features
   (building shapes, roof colours, poles, road layout, skyline). Mountain skylines: PeakVisor.
5. **Record** the final coordinates, the viewpoint and view direction (`distance` gives the bearing
   from camera to landmark), and side-by-side screenshots of the matches.

## Method: chronolocation

- Shadows: measure the shadow direction on the satellite image or map (from object to shadow tip),
  then `shadow-time LAT LON DATE AZ --shadow --tz ...` gives the matching time(s). Check
  `shadow_length_per_unit_height` (shadow length / object height) to choose between candidates.
- Known time, unknown date: run `sun` for several dates; the sun's elevation changes with season.
- Other clocks: weather that day (historical weather archives), leaves/snow, events, shop opening
  hours, construction progress visible in dated satellite imagery, upload time (an upper bound only).

## Imagery and maps

| Source | Gives | Key | Touches target? | Over Tor? |
|---|---|---|---|---|
| Nominatim (geo.py geocode/reverse) | addresses, coordinates, OSM ids | no | no | usually; may rate-limit |
| Overpass API (geo.py near/overpass) | OSM features by tag and area | no | no | usually |
| Copernicus Browser / EO Browser | Sentinel-2 10 m imagery every ~5 days since 2015, Landsat | free account for some features | no | yes |
| Google Earth (web) | high-res imagery; historical imagery is in Google Earth Pro desktop only | no | no | CAPTCHA risk |
| Google Maps / Street View | imagery, street level, place names | no | no | CAPTCHA risk |
| Bing Maps aerial, Yandex Maps | alternative imagery; Yandex Panoramas strong in RU/UA/BY/KZ/TR | no | no | Yandex often blocks |
| Mapillary, KartaView | crowd-sourced street-level photos with dates | no | no | yes |
| SunCalc.org | interactive sun/shadow lines to double-check `sun` | no | no | yes |
| PeakVisor | 3D mountain panoramas, skyline matching | no | no | yes |
| Planet, Maxar | very high-res and daily imagery | paid | no | n/a |

## Pitfalls

- **Mirrored images/video:** text reads backwards, cars on the wrong side. Flip before matching.
- **Lens distortion and zoom** change apparent distances and angles; match feature ORDER, not size.
- **Time zones and DST:** always give the offset in effect that day. Camera clocks are often wrong.
- **Satellite date ≠ photo date:** buildings appear and disappear; check the imagery date.
- Shadow direction is ambiguous on slopes and with multiple light sources.
- Map names may be in the local script; use `--lang en` and search both forms.
- One match is a hypothesis; three independent matches are a geolocation.

## Citing

Give coordinates to 5-6 decimals, the view direction, the imagery source and its date, and the
matched features. Include `source_url` from the JSON for Nominatim/Overpass results (OSM data is
© OpenStreetMap contributors, ODbL). For sun claims, give lat/lon, time with zone, and computed
azimuth/elevation.

## Examples

- `/home/desk/.openinterpreter/skills/osint-geolocation/examples/chronolocation-shadow.md`: time of day from a shadow's direction and length (shadow-time, sun).
- `/home/desk/.openinterpreter/skills/osint-geolocation/examples/narrow-candidates-overpass.md`: find a building from visible features with `near` and a custom Overpass query.
- `/home/desk/.openinterpreter/skills/osint-geolocation/references/overpass-and-clues.md`: tested Overpass QL snippets and a clue checklist.
