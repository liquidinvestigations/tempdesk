#!/usr/bin/env python3
"""geo.py - geolocation and chronolocation helpers. Python standard library only.

Sources and endpoints:
  Nominatim (OpenStreetMap geocoder)  https://nominatim.openstreetmap.org/search, /reverse
      policy: max 1 request/second (a browser User-Agent is sent, never a tool name or contact)
  Overpass API (OpenStreetMap queries) https://overpass-api.de/api/interpreter,
      fallback https://overpass.kumi.systems/api/interpreter, https://overpass.private.coffee/api/interpreter
      (both fallbacks were down on 2026-12-19; overpass-api.de worked)
  Sun position: computed locally (NOAA solar position equations), no network.

Subcommands:
  geocode "place" [--limit N] [--lang en]   place name -> coordinates
  reverse LAT LON [--lang en]            coordinates -> address
  overpass FILE|-                        run an Overpass QL query from a file or stdin
  near LAT LON RADIUS_M TAG [TAG ...]    OSM features with TAG (key=value or key) within RADIUS_M
  sun LAT LON "YYYY-MM-DDTHH:MM[+HH:MM|Z]"   sun azimuth/elevation, sunrise/sunset, shadow ratio
  shadow-time LAT LON YYYY-MM-DD AZIMUTH [--tz +HH:MM] [--tol DEG] [--shadow]
                                         times when the sun (or the shadow, --shadow) points at AZIMUTH
  distance LAT1 LON1 LAT2 LON2           great-circle distance and initial bearing
  links LAT LON                          map / satellite / street-level links for a point
Output: JSON on stdout. Errors: stderr, exit 1.
"""
import argparse
import datetime as dt
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"
TIMEOUT = 60
NOMINATIM = "https://nominatim.openstreetmap.org"
OVERPASS = ["https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def out(obj):
    print(json.dumps(obj, indent=1, ensure_ascii=False))


def http(url, data=None, tries=3):
    last = None
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code} from {url.split('?')[0]}"
            if e.code not in (429, 500, 502, 503, 504):
                body = e.read()[:300].decode("utf-8", "replace")
                raise RuntimeError(f"{last}: {body}")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = f"{type(e).__name__}: {e}"
        time.sleep(2 * (attempt + 1) + 1)
    raise RuntimeError(last or "request failed")


# ---------------------------------------------------------------- Nominatim
_last_nominatim = [0.0]


def nominatim(path, params, lang=None):
    wait = 1.1 - (time.time() - _last_nominatim[0])
    if wait > 0:
        time.sleep(wait)
    params = {**params, "format": "jsonv2", "addressdetails": 1, "extratags": 1, "namedetails": 1}
    if lang:
        params["accept-language"] = lang
    url = f"{NOMINATIM}/{path}?{urllib.parse.urlencode(params)}"
    _last_nominatim[0] = time.time()
    return url, http(url)


def place(r):
    return {"name": r.get("name") or None, "display_name": r.get("display_name"),
            "lat": float(r["lat"]), "lon": float(r["lon"]), "category": r.get("category"),
            "type": r.get("type"), "osm": f"https://www.openstreetmap.org/{r.get('osm_type')}/{r.get('osm_id')}",
            "boundingbox": r.get("boundingbox"), "address": r.get("address"),
            "extratags": r.get("extratags") or None}


def cmd_geocode(a):
    url, res = nominatim("search", {"q": a.query, "limit": a.limit}, a.lang)
    out({"retrieved_at": now(), "source_url": url, "query": a.query,
         "results": [{**place(r), "source_url": url} for r in res]})


def cmd_reverse(a):
    url, r = nominatim("reverse", {"lat": a.lat, "lon": a.lon, "zoom": 18}, a.lang)
    if "error" in r:
        die(r["error"])
    out({"retrieved_at": now(), "source_url": url, "result": {**place(r), "source_url": url}})


# ---------------------------------------------------------------- Overpass
def overpass(query):
    errors = []
    for ep in OVERPASS:
        try:
            res = http(ep, data=urllib.parse.urlencode({"data": query}).encode(), tries=2)
            return ep, res
        except RuntimeError as e:
            errors.append(f"{ep}: {e}")
    raise RuntimeError("all Overpass endpoints failed: " + " | ".join(errors))


def feature(el, ep):
    tags = el.get("tags", {})
    lat = el.get("lat") or (el.get("center") or {}).get("lat")
    lon = el.get("lon") or (el.get("center") or {}).get("lon")
    return {"osm": f"https://www.openstreetmap.org/{el['type']}/{el['id']}", "name": tags.get("name"),
            "lat": lat, "lon": lon, "tags": tags, "source_url": ep}


def cmd_overpass(a):
    q = sys.stdin.read() if a.file == "-" else open(a.file, encoding="utf-8").read()
    if "[out:json]" not in q.replace(" ", ""):
        q = "[out:json][timeout:90];\n" + q
    ep, res = overpass(q)
    els = res.get("elements", [])
    out({"retrieved_at": now(), "source_url": ep, "query": q, "count": len(els),
         "remark": res.get("remark"), "elements": [feature(e, ep) for e in els[:2000]]})


def tag_filter(t):
    if "=" in t:
        k, v = t.split("=", 1)
        return f'["{k}"="{v}"]'
    return f'["{t}"]'


def cmd_near(a):
    parts = []
    for t in a.tags:
        f = tag_filter(t)
        parts.append(f"  nwr{f}(around:{a.radius},{a.lat},{a.lon});")
    q = "[out:json][timeout:90];\n(\n" + "\n".join(parts) + "\n);\nout center tags 500;"
    ep, res = overpass(q)
    els = [feature(e, ep) for e in res.get("elements", [])]
    for e in els:
        if e["lat"] is not None:
            e["distance_m"] = round(haversine(a.lat, a.lon, e["lat"], e["lon"]))
            e["bearing_from_point"] = round(bearing(a.lat, a.lon, e["lat"], e["lon"]), 1)
    els.sort(key=lambda e: e.get("distance_m", 1e12))
    out({"retrieved_at": now(), "source_url": ep, "query": q, "count": len(els), "elements": els})


# ---------------------------------------------------------------- geometry
R_EARTH = 6371008.8


def haversine(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(h))


def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def cmd_distance(a):
    d = haversine(a.lat1, a.lon1, a.lat2, a.lon2)
    out({"retrieved_at": now(), "distance_m": round(d, 1), "distance_km": round(d / 1000, 3),
         "initial_bearing_deg": round(bearing(a.lat1, a.lon1, a.lat2, a.lon2), 2),
         "method": "haversine on a sphere (error < 0.5%)"})


# ---------------------------------------------------------------- sun (NOAA)
def julian_day(t):
    """t: aware datetime -> Julian day (UT)."""
    t = t.astimezone(dt.timezone.utc)
    return t.timestamp() / 86400.0 + 2440587.5


def sun_position(lat, lon, t):
    """NOAA solar calculator equations. Returns azimuth (deg from true north, clockwise),
    elevation (deg, refraction-corrected), equation of time (min), declination (deg)."""
    jc = (julian_day(t) - 2451545.0) / 36525.0
    l0 = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360
    m = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    e = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    mr = math.radians(m)
    c = (math.sin(mr) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
         + math.sin(2 * mr) * (0.019993 - 0.000101 * jc) + math.sin(3 * mr) * 0.000289)
    true_long = l0 + c
    omega = 125.04 - 1934.136 * jc
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    mean_obl = 23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60
    obl = mean_obl + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(obl)) * math.sin(math.radians(app_long))))
    y = math.tan(math.radians(obl / 2)) ** 2
    l0r = math.radians(l0)
    eot = 4 * math.degrees(y * math.sin(2 * l0r) - 2 * e * math.sin(mr) + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
                           - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))
    tu = t.astimezone(dt.timezone.utc)
    minutes = tu.hour * 60 + tu.minute + tu.second / 60 + tu.microsecond / 6e7
    tst = (minutes + eot + 4 * lon) % 1440
    ha = tst / 4 - 180 if tst / 4 >= 0 else tst / 4 + 180
    latr, declr, har = math.radians(lat), math.radians(decl), math.radians(ha)
    cosz = math.sin(latr) * math.sin(declr) + math.cos(latr) * math.cos(declr) * math.cos(har)
    zen = math.degrees(math.acos(max(-1, min(1, cosz))))
    denom = math.cos(latr) * math.sin(math.radians(zen))
    if abs(denom) > 1e-9:
        az_cos = ((math.sin(latr) * math.cos(math.radians(zen))) - math.sin(declr)) / denom
        az_cos = max(-1, min(1, az_cos))
        az = (math.degrees(math.acos(az_cos)) + 180) % 360 if ha > 0 else (540 - math.degrees(math.acos(az_cos))) % 360
    else:
        az = 180.0 if lat > decl else 0.0
    elev = 90 - zen
    # atmospheric refraction (NOAA approximation)
    if elev > 85:
        refr = 0
    else:
        te = math.tan(math.radians(elev))
        if elev > 5:
            refr = 58.1 / te - 0.07 / te ** 3 + 0.000086 / te ** 5
        elif elev > -0.575:
            refr = 1735 + elev * (-518.2 + elev * (103.4 + elev * (-12.79 + elev * 0.711)))
        else:
            refr = -20.772 / te
        refr /= 3600
    return az, elev + refr, eot, decl


def sun_events(lat, lon, day, tz):
    """Sunrise, solar noon, sunset for a local date (tz = tzinfo). Iterates on the noon estimate."""
    base = dt.datetime(day.year, day.month, day.day, 12, tzinfo=tz)
    noon = base
    for _ in range(3):
        _, _, eot, decl = sun_position(lat, lon, noon)
        noon_utc_min = 720 - 4 * lon - eot
        noon = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=noon_utc_min)
        # keep the same local date
        loc = noon.astimezone(tz)
        if loc.date() != day:
            noon += dt.timedelta(days=(day - loc.date()).days)
    res = {"solar_noon": noon.astimezone(tz).isoformat(timespec="seconds")}
    for name, sign in (("sunrise", -1), ("sunset", 1)):
        t = noon
        for _ in range(4):
            _, _, eot, decl = sun_position(lat, lon, t)
            latr, dr = math.radians(lat), math.radians(decl)
            cos_ha = (math.cos(math.radians(90.833)) / (math.cos(latr) * math.cos(dr))) - math.tan(latr) * math.tan(dr)
            if cos_ha > 1:
                res[name] = None
                res["note"] = "polar night: the sun does not rise"
                break
            if cos_ha < -1:
                res[name] = None
                res["note"] = "midnight sun: the sun does not set"
                break
            ha = math.degrees(math.acos(cos_ha))
            mins = 720 - 4 * (lon - sign * ha) - eot
            t = dt.datetime(noon.year, noon.month, noon.day, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=mins)
        else:
            res[name] = t.astimezone(tz).isoformat(timespec="seconds")
    return res


def parse_tz(s):
    if not s or s in ("Z", "z", "UTC"):
        return dt.timezone.utc
    sign = -1 if s[0] == "-" else 1
    hh, _, mm = s.lstrip("+-").partition(":")
    return dt.timezone(sign * dt.timedelta(hours=int(hh), minutes=int(mm or 0)))


def parse_time(s):
    s = s.strip().replace(" ", "T")
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    t = dt.datetime.fromisoformat(s)
    if t.tzinfo is None:
        die("give the time zone in the time, e.g. 2024-06-01T14:30+03:00 or ...Z (UTC). "
            "Local clock time without a zone is ambiguous (DST!).")
    return t


def compass(az):
    pts = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return pts[int((az % 360) / 22.5 + 0.5) % 16]


def cmd_sun(a):
    t = parse_time(a.time)
    az, el, eot, decl = sun_position(a.lat, a.lon, t)
    sh = (az + 180) % 360
    res = {"retrieved_at": now(), "lat": a.lat, "lon": a.lon, "time": t.isoformat(),
           "time_utc": t.astimezone(dt.timezone.utc).isoformat(),
           "sun_azimuth_deg": round(az, 2), "sun_azimuth_compass": compass(az),
           "sun_elevation_deg": round(el, 2),
           "shadow_azimuth_deg": round(sh, 2), "shadow_azimuth_compass": compass(sh),
           "shadow_length_per_unit_height": round(1 / math.tan(math.radians(el)), 3) if el > 0.5 else None,
           "daylight": el > -0.833,
           "declination_deg": round(decl, 3), "equation_of_time_min": round(eot, 2),
           "method": "NOAA solar position equations, computed locally (accuracy ~0.1 deg for 1800-2100)"}
    res.update(sun_events(a.lat, a.lon, t.astimezone(t.tzinfo).date(), t.tzinfo))
    out(res)


def cmd_shadow_time(a):
    tz = parse_tz(a.tz)
    day = dt.date.fromisoformat(a.date)
    target = a.azimuth % 360
    if a.shadow:
        target = (target + 180) % 360  # shadow points away from the sun
    start = dt.datetime(day.year, day.month, day.day, tzinfo=tz)
    hits, prev = [], None
    best = None
    for i in range(0, 24 * 60 + 1):
        t = start + dt.timedelta(minutes=i)
        az, el, _, _ = sun_position(a.lat, a.lon, t)
        diff = (az - target + 180) % 360 - 180
        if el > 0 and abs(diff) <= a.tol:
            if best is None or abs(diff) < abs(best[1]):
                best = (t, diff, az, el)
        elif best is not None:
            hits.append(best)
            best = None
    if best:
        hits.append(best)
    out({"retrieved_at": now(), "lat": a.lat, "lon": a.lon, "date": a.date, "tz": str(tz),
         "observed": "shadow" if a.shadow else "sun", "observed_azimuth_deg": a.azimuth,
         "sun_azimuth_target_deg": round(target, 2), "tolerance_deg": a.tol,
         "matches": [{"time": t.isoformat(timespec="minutes"), "sun_azimuth_deg": round(az, 2),
                      "sun_elevation_deg": round(el, 2),
                      "shadow_length_per_unit_height": round(1 / math.tan(math.radians(el)), 3) if el > 0.5 else None}
                     for t, _, az, el in hits],
         "note": ("Each match is the best minute inside a window where the sun is above the horizon and "
                  "within tolerance. Check the shadow LENGTH too: it separates morning/evening candidates.")})


# ---------------------------------------------------------------- links
def cmd_links(a):
    la, lo = a.lat, a.lon
    out({"retrieved_at": now(), "lat": la, "lon": lo, "links": {
        "openstreetmap": f"https://www.openstreetmap.org/?mlat={la}&mlon={lo}#map=17/{la}/{lo}",
        "google_maps": f"https://www.google.com/maps/@?api=1&map_action=map&center={la},{lo}&zoom=18&basemap=satellite",
        "google_street_view": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={la},{lo}",
        "google_earth_web": f"https://earth.google.com/web/@{la},{lo},300a,800d,35y,0h,0t,0r",
        "bing_maps_aerial": f"https://www.bing.com/maps?cp={la}~{lo}&lvl=18&style=a",
        "yandex_maps": f"https://yandex.com/maps/?ll={lo},{la}&z=17&l=sat",
        "mapillary": f"https://www.mapillary.com/app/?lat={la}&lng={lo}&z=17",
        "kartaview": f"https://kartaview.org/map/@{la},{lo},17z",
        "copernicus_browser": f"https://browser.dataspace.copernicus.eu/?zoom=14&lat={la}&lng={lo}",
        "sentinel_hub_eo_browser": f"https://apps.sentinel-hub.com/eo-browser/?zoom=14&lat={la}&lng={lo}",
        "wikimapia": f"https://wikimapia.org/#lat={la}&lon={lo}&z=17&m=w",
        "peakvisor": f"https://peakvisor.com/panorama.html?lat={la}&lng={lo}&alt=0",
        "suncalc": f"https://www.suncalc.org/#/{la},{lo},17/null/null/null/null",
        "geohack_all_maps": f"https://geohack.toolforge.org/geohack.php?params={la};{lo}",
    }, "note": "Open in Firefox. Over Tor, Google and Yandex often ask for a CAPTCHA; OSM, Mapillary and Copernicus usually work."})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("geocode")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--lang", help="answer language, e.g. en (default: local names)")
    p.set_defaults(fn=cmd_geocode)
    p = sp.add_parser("reverse")
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("--lang", help="answer language, e.g. en (default: local names)")
    p.set_defaults(fn=cmd_reverse)
    p = sp.add_parser("overpass")
    p.add_argument("file", help="file with Overpass QL, or - for stdin")
    p.set_defaults(fn=cmd_overpass)
    p = sp.add_parser("near")
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("radius", type=int, help="metres")
    p.add_argument("tags", nargs="+", help="e.g. amenity=place_of_worship building=church man_made=tower")
    p.set_defaults(fn=cmd_near)
    p = sp.add_parser("sun")
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("time", help="ISO time WITH zone: 2024-06-01T14:30+03:00 or 2024-06-01T11:30Z")
    p.set_defaults(fn=cmd_sun)
    p = sp.add_parser("shadow-time")
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.add_argument("date", help="YYYY-MM-DD (local date)")
    p.add_argument("azimuth", type=float, help="degrees from true north, clockwise")
    p.add_argument("--tz", default="Z", help="local UTC offset for the date and output, e.g. +03:00")
    p.add_argument("--tol", type=float, default=3.0, help="tolerance in degrees (default 3)")
    p.add_argument("--shadow", action="store_true", help="AZIMUTH is the direction shadows point, not the sun")
    p.set_defaults(fn=cmd_shadow_time)
    p = sp.add_parser("distance")
    for n in ("lat1", "lon1", "lat2", "lon2"):
        p.add_argument(n, type=float)
    p.set_defaults(fn=cmd_distance)
    p = sp.add_parser("links")
    p.add_argument("lat", type=float)
    p.add_argument("lon", type=float)
    p.set_defaults(fn=cmd_links)
    a = ap.parse_args()
    try:
        a.fn(a)
    except (RuntimeError, OSError, ValueError) as e:
        die(str(e))


if __name__ == "__main__":
    main()
