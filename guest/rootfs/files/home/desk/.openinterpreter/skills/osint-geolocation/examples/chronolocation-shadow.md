# Example: at what time was this photo taken, from its shadows?

Subject: a public landmark, the Eiffel Tower (Paris). Run on 2026-12-19. Outputs are real, trimmed.

## Question

A photo of the Eiffel Tower is claimed to show a protest "on the evening of 21 June 2024". In the photo
the tower's shadow falls towards the north-east, and it is shorter than the tower. Does that fit an
evening?

## Plan

1. Get exact coordinates for the place (`geocode`).
2. Ask which times on that date put the shadow towards the observed direction (`shadow-time --shadow`).
3. Check the shadow length at those times and at the claimed time (`sun`).

## Commands

```bash
G=/home/desk/.openinterpreter/skills/osint-geolocation/scripts/geo.py
export OSINT_CASE=/home/desk/Desktop/eiffel-protest-photo     # made with evidence.py init "eiffel protest photo"
python3 -I $G geocode "Tour Eiffel, Paris" --limit 1 > $OSINT_CASE/sources/geocode.json
python3 -I $G shadow-time 48.8584 2.2945 2024-06-21 45 --shadow --tz +02:00
python3 -I $G sun 48.8584 2.2945 2024-06-21T19:30+02:00
```

Measure the shadow direction on a map, not on the photo frame: find two points the shadow line passes
through (the tower base and the shadow tip next to a known building), read their coordinates in
OpenStreetMap, and get the bearing with `geo.py distance LAT1 LON1 LAT2 LON2` (`initial_bearing_deg`).
Here the bearing was 45 degrees (north-east).

## Output (trimmed)

```
geocode -> "name": "Tour Eiffel", "lat": 48.8582599, "lon": 2.2945006, "type": "tower"

shadow-time -> "observed": "shadow", "observed_azimuth_deg": 45.0, "sun_azimuth_target_deg": 225.0,
  "matches": [{"time": "2024-06-21T15:28+02:00", "sun_azimuth_deg": 224.99,
               "sun_elevation_deg": 58.42, "shadow_length_per_unit_height": 0.615}]

sun 19:30 -> "sun_azimuth_deg": 281.94, "sun_elevation_deg": 21.11,
  "shadow_azimuth_compass": "ESE", "shadow_length_per_unit_height": 2.59
```

## Interpretation

- On 21 June 2024 a north-east shadow happens once: at about 15:28 local time (CEST), when the sun is high
  (58 degrees) and the shadow is about 0.6 times the height. For the 330 m tower that is about 200 m.
- At 19:30, an "evening" time, the shadow points east-south-east and is 2.6 times the height (over 850 m).
- So the photo fits mid-afternoon, not the evening. Either the time in the claim is wrong, or the photo
  is from another day. Check other dates: the sun's position at a given clock time changes with the season.
- Not shown: the date. The same shadow direction occurs at slightly different times on other days.

## notes.md

```
- Shadow of tower in photo: bearing 45 deg (measured on OSM from base to shadow tip), shorter than tower.
- geo.py shadow-time 2024-06-21: only match 15:28 CEST (elev 58, length 0.6x). At 19:30: ESE, 2.6x.
- Conclusion: photo consistent with mid-afternoon, not evening. TODO: check other dates in June.
```

## report.md

```
The shadows in the photo are consistent with mid-afternoon (about 15:30 local time) on 21 June 2024, not
with the evening as claimed: at 19:30 the tower's shadow would point east-south-east and be about four
times longer (sun position computed with the NOAA equations for 48.8584 N, 2.2945 E).
```

## Pitfalls

- A mirrored image flips the shadow direction. Check text and signs in the photo before measuring.
- Use the date's real UTC offset (`--tz`): summer time changes it by one hour.
- Shadows on slopes or walls are longer or bent; measure on flat ground.
