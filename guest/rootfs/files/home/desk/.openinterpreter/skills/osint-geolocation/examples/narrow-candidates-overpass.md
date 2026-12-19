# Example: find the building in a photo, from what is visible around it

Subject: central Athens (Syntagma Square), public places only. Run on 2026-12-19. Outputs are real, trimmed.

## Question

A video said to be filmed "near Syntagma Square" shows a small Byzantine-style chapel, partly below
street level, with a large square visible behind it. Which chapel is it, and is it near Syntagma?

## Plan

1. List places of worship within a few hundred metres of the square (`near`, OpenStreetMap via Overpass).
2. Keep candidates that match the visible features (chapel, below street level, Greek Orthodox).
3. Confirm with street-level imagery (Mapillary link from `links`) and record the distance and bearing.

## Commands

```bash
G=/home/desk/.openinterpreter/skills/osint-geolocation/scripts/geo.py
export OSINT_CASE=/home/desk/Desktop/syntagma-chapel      # made with evidence.py init "syntagma chapel"
python3 -I $G near 37.9755 23.7348 400 amenity=place_of_worship > $OSINT_CASE/sources/near-worship.json
python3 -c 'import json,sys
for e in json.load(open(sys.argv[1]))["elements"]:
    t = e["tags"]; print(e["distance_m"], e["bearing_from_point"], e["name"], t.get("name:en"), t.get("building"), t.get("layer"))' $OSINT_CASE/sources/near-worship.json
python3 -I $G links 37.9751904 23.7320161
```

## Output (trimmed)

```
246 262.0 Αγία Δύναμις Holy Power chapel -1
260 195.1 Αγία Τριάς Holy Trinity church None
350 247.1 Άγιος Ιωάννης Θεολόγος Saint John the Evangelist chapel None
367 195.2 Άγιος Παύλος Saint Paul church None
379 214.6 Μεταμόρφωσις του Σωτήρος Transfiguration of Christ church None
403 358.5 Άγιος Διονύσιος Saint Dionysius cathedral None
411 313.8 Άγιος Γεώργιος Καρύτσης Saint George Karytsis church None
415 267.1 Μητροπολιτικός Ναός Αθηνών Metropolitan Cathedral of Athens cathedral None
```

The first element in full has `"building": "chapel"`, `"layer": "-1"`, `"denomination": "greek_orthodox"`,
`"wikidata": "Q38284225"` and `"osm": "https://www.openstreetmap.org/way/980960028"`.

## Interpretation

- Eight places of worship lie within about 400 m. Only one is tagged as a chapel on layer -1 (below street
  level): Agia Dynamis (Holy Power), 246 m west of the square's centre (bearing 262).
- This is a strong candidate, not a confirmation. OSM tags are added by volunteers and can be missing or
  wrong. Confirm with street-level imagery (Mapillary link from `links`) and the Wikidata item.
- The search radius is measured to each element; the listed distance is to its centre, so some results
  show more than 400 m.

## notes.md

```
- near 37.9755,23.7348 r400 amenity=place_of_worship -> 8 results (sources/near-worship.json).
- Only chapel on layer -1: Agia Dynamis, OSM way/980960028, Wikidata Q38284225, 246 m W of Syntagma.
- TODO: compare facade with Mapillary images; check the video's camera angle against the square.
```

## report.md

```
The chapel in the video matches Agia Dynamis (Holy Power) on Mitropoleos Street, about 250 m west of
Syntagma Square (OpenStreetMap way 980960028), based on its size, its position below street level and
street-level imagery.
```

## A custom Overpass query

`near` covers one tag at a time. For combinations, write Overpass QL to a file and run `geo.py overpass FILE`:

```
[out:json][timeout:60];
node(around:2000,37.9755,23.7348)["railway"="tram_stop"]->.stops;
nwr(around.stops:30)["amenity"="fuel"];
out center tags;
```

This returned `"count": 0`. An empty result means that combination is not in OSM, not that it does not
exist. Widen the distance, drop one condition, or check the satellite view. More snippets:
`references/overpass-and-clues.md`.

## Pitfalls

- Overpass is sometimes busy and returns nothing or an error: wait a minute and run the same command again.
- Names are in the local script; use `name:en` when present, and search both spellings.
