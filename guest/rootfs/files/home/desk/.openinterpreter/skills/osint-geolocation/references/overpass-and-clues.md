# Overpass QL snippets and a geolocation clue checklist

Run a query with `python3 -I /home/desk/.openinterpreter/skills/osint-geolocation/scripts/geo.py overpass FILE`.
Always start with `[out:json][timeout:60];` and end with `out center tags;` (centre point for ways/areas).
`around:R,LAT,LON` is a circle in metres; `(S,W,N,E)` is a bounding box.

```
// 1. All objects with a tag near a point
nwr(around:500,37.9755,23.7348)["amenity"="pharmacy"];

// 2. A name, any spelling, in a box (regex, case-insensitive)
nwr(37.90,23.65,38.05,23.85)["name"~"karyts|καρύτσ",i];

// 3. One feature next to another (A within 30 m of any B)
node(around:2000,37.9755,23.7348)["railway"="tram_stop"]->.b;
nwr(around.b:30)["amenity"="fuel"];

// 4. Two features near each other, both near a point: a church and a petrol station within 100 m
nwr(around:3000,37.9755,23.7348)["amenity"="place_of_worship"]->.c;
nwr(around.c:100)["amenity"="fuel"]->.f;
nwr.c(around.f:100);

// 5. Buildings with a given number of floors
way(around:800,37.9755,23.7348)["building"]["building:levels"="8"];

// 6. Roads by part of the name and by type (OSM often omits words like "Avenue"/"Λεωφόρος" from names)
way(around:1500,37.9755,23.7348)["highway"~"primary|secondary|tertiary"]["name"~"Αμαλίας|Amalias",i];

// 7. Things inside a named area (use the exact OSM name of the boundary: for Athens the municipality is
//    "Δήμος Αθηναίων"; "Αθήνα" matched no boundary and returned 0 results)
area["name"="Δήμος Αθηναίων"]["boundary"="administrative"]->.a;
nwr(area.a)["amenity"="library"];

// 8. Masts, towers, chimneys (landmarks on a skyline)
nwr(around:5000,37.9755,23.7348)["man_made"~"mast|tower|chimney"];

// 9. Bridges over water
way(around:3000,37.9755,23.7348)["bridge"="yes"]["highway"];
```

Large areas time out. Narrow the box, or split it. Overpass data is OpenStreetMap: complete for roads and
famous places, patchy for shops, building heights and rural areas.

## Clue checklist

Write each clue into notes.md with its frame/timestamp before searching.

| Clue | What it narrows | Where to check |
|---|---|---|
| Script and language on signs | country or region | translate the text yourself; script differs (Cyrillic variants, Arabic vs Persian) |
| Phone numbers, web addresses, shop names | country, city, exact shop | `search.py`, the shop's site, Overpass name regex |
| Licence plates (colour, layout, EU band) | country, sometimes region | plate reference sites in Firefox |
| Road markings (centre line colour, dashes), kerb colours | country | compare with street-level imagery |
| Driving side | country group | |
| Traffic signs, bollards, street lights, utility poles | country | |
| Architecture, roofs, balconies, building materials | region | |
| Vegetation, soil colour, terrain, snow | climate zone, season | satellite view of candidates |
| Mountains or skyline | exact position | PeakVisor, Google Earth 3D in Firefox |
| Sun position and shadows | direction, time, date | `geo.py sun`, `shadow-time` |
| Weather (wet roads, clouds) | date | historical weather records for the candidate date |
| Landmarks (towers, churches, bridges) | exact position | Overpass, Wikipedia/Wikidata coordinates |

Method: country -> region -> town -> street -> camera position. Confirm with at least two independent
features (for example a building facade and a skyline line-up), and record the final coordinates, the
camera direction, and the links to the imagery you compared.
