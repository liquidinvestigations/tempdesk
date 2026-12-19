#!/usr/bin/env python3
"""Aircraft and ship lookups. Python 3 standard library only. JSON on stdout.

Sources and endpoints (all keyless):
  aircraft  https://api.adsb.lol/v2/{hex|callsign|reg}/X   live ADS-B/MLAT positions (only aircraft flying now)
            https://hexdb.io/api/v1/aircraft/HEX            registration, type, registered owner (static database)
            https://hexdb.io/reg-hex?reg=REG                registration -> ICAO 24-bit hex
            https://hexdb.io/api/v1/route/icao/CALLSIGN     crowd-sourced route for a callsign (can be stale)
  near      https://api.adsb.lol/v2/point/LAT/LON/NM        aircraft within a radius (max 250 nm)
  mil       https://api.adsb.lol/v2/mil                     aircraft flagged military in the adsb.lol database
  opensky   https://opensky-network.org/api/states/all      anonymous state vectors in a bounding box
                                                            (anonymous: current time only, ~400 credits/day)
  mmsi      offline: Maritime Identification Digits table (ITU MID list, as tabulated on
            en.wikipedia.org/wiki/Maritime_identification_digits, captured 2026-12-19)

Usage: python3 -I transport.py <subcommand> ...   (see --help)
"""
import argparse
import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"
TIMEOUT = 60
ADSB = "https://api.adsb.lol/v2"

MID = {
    "201": "Albania", "202": "Andorra", "203": "Austria", "204": "Azores", "205": "Belgium",
    "206": "Belarus", "207": "Bulgaria", "208": "Vatican City", "209": "Cyprus", "210": "Cyprus",
    "211": "Germany", "212": "Cyprus", "213": "Georgia", "214": "Moldova", "215": "Malta", "216": "Armenia",
    "218": "Germany; Germany", "219": "Denmark", "220": "Denmark", "224": "Spain", "225": "Spain",
    "226": "France", "227": "France", "228": "France", "229": "Malta", "230": "Finland",
    "231": "Faroe Islands", "232": "United Kingdom", "233": "United Kingdom", "234": "United Kingdom",
    "235": "United Kingdom", "236": "Gibraltar", "237": "Greece", "238": "Croatia", "239": "Greece",
    "240": "Greece", "241": "Greece", "242": "Morocco", "243": "Hungary", "244": "Netherlands",
    "245": "Netherlands", "246": "Netherlands", "247": "Italy", "248": "Malta", "249": "Malta",
    "250": "Ireland", "251": "Iceland", "252": "Liechtenstein", "253": "Luxembourg", "254": "Monaco",
    "255": "Madeira", "256": "Malta", "257": "Norway", "258": "Norway", "259": "Norway", "261": "Poland",
    "262": "Montenegro", "263": "Portugal", "264": "Romania", "265": "Sweden", "266": "Sweden",
    "267": "Slovakia", "268": "San Marino", "269": "Switzerland", "270": "Czech Republic", "271": "Turkey",
    "272": "Ukraine", "273": "Russian Federation", "274": "North Macedonia", "275": "Latvia",
    "276": "Estonia", "277": "Lithuania", "278": "Slovenia", "279": "Serbia", "301": "Anguilla",
    "303": "Alaska", "304": "Antigua and Barbuda", "305": "Antigua and Barbuda",
    "306": "Bonaire, Sint Eustatius and Saba; Curaçao; Sint Maarten", "307": "Aruba", "308": "Bahamas",
    "309": "Bahamas", "310": "Bermuda", "311": "Bahamas", "312": "Belize", "314": "Barbados",
    "316": "Canada", "319": "Cayman Islands", "321": "Costa Rica", "323": "Cuba", "325": "Dominica",
    "327": "Dominican Republic", "329": "Guadeloupe", "330": "Grenada", "331": "Greenland",
    "332": "Guatemala", "334": "Honduras", "336": "Haiti", "338": "United States", "339": "Jamaica",
    "341": "Saint Kitts and Nevis", "343": "Saint Lucia", "345": "Mexico", "347": "Martinique",
    "348": "Montserrat", "350": "Nicaragua", "351": "Panama", "352": "Panama", "353": "Panama",
    "354": "Panama", "355": "Panama", "356": "Panama", "357": "Panama", "358": "Puerto Rico",
    "359": "El Salvador", "361": "Saint Pierre and Miquelon", "362": "Trinidad and Tobago",
    "364": "Turks and Caicos Islands", "366": "United States", "367": "United States",
    "368": "United States", "369": "United States", "370": "Panama", "371": "Panama", "372": "Panama",
    "373": "Panama", "374": "Panama", "375": "Saint Vincent and the Grenadines",
    "376": "Saint Vincent and the Grenadines", "377": "Saint Vincent and the Grenadines",
    "378": "British Virgin Islands", "379": "United States Virgin Islands", "401": "Afghanistan",
    "403": "Saudi Arabia", "405": "Bangladesh", "408": "Bahrain", "410": "Bhutan", "412": "China",
    "413": "China", "414": "China", "416": "Taiwan", "417": "Sri Lanka", "419": "India", "422": "Iran",
    "423": "Azerbaijan", "425": "Iraq", "428": "Israel", "431": "Japan", "432": "Japan",
    "434": "Turkmenistan", "436": "Kazakhstan", "437": "Uzbekistan", "438": "Jordan", "440": "South Korea",
    "441": "South Korea", "443": "Palestine", "445": "North Korea", "447": "Kuwait", "450": "Lebanon",
    "451": "Kyrgyzstan", "453": "Macau", "455": "Maldives", "457": "Mongolia", "459": "Nepal", "461": "Oman",
    "463": "Pakistan", "466": "Qatar", "468": "Syria", "470": "United Arab Emirates",
    "471": "United Arab Emirates", "472": "Tajikistan", "473": "Yemen", "475": "Yemen", "477": "Hong Kong",
    "478": "Bosnia and Herzegovina", "501": "Adélie Land (French Southern Territories)", "503": "Australia",
    "506": "Myanmar", "508": "Brunei", "510": "Federated States of Micronesia", "511": "Palau",
    "512": "New Zealand", "514": "Cambodia", "515": "Cambodia", "516": "Christmas Island",
    "518": "Cook Islands", "520": "Fiji", "523": "Cocos (Keeling) Islands", "525": "Indonesia",
    "529": "Kiribati", "531": "Laos", "533": "Malaysia", "536": "Northern Mariana Islands",
    "538": "Marshall Islands", "540": "New Caledonia", "542": "Niue", "544": "Nauru",
    "546": "French Polynesia", "548": "Philippines", "550": "Timor-Leste", "553": "Papua New Guinea",
    "555": "Pitcairn Islands", "557": "Solomon Islands", "559": "American Samoa", "561": "Samoa",
    "563": "Singapore", "564": "Singapore", "565": "Singapore", "566": "Singapore", "567": "Thailand",
    "570": "Tonga", "572": "Tuvalu", "574": "Vietnam", "576": "Vanuatu", "577": "Vanuatu",
    "578": "Wallis and Futuna", "601": "South Africa", "603": "Angola", "605": "Algeria",
    "607": "Saint Paul and Amsterdam Islands", "608": "Ascension Island", "609": "Burundi", "610": "Benin",
    "611": "Botswana", "612": "Central African Republic", "613": "Cameroon", "615": "Republic of the Congo",
    "616": "Comoros", "617": "Cape Verde", "618": "Crozet Archipelago", "619": "Ivory Coast",
    "620": "Comoros", "621": "Djibouti", "622": "Egypt", "624": "Ethiopia", "625": "Eritrea", "626": "Gabon",
    "627": "Ghana", "629": "Gambia", "630": "Guinea-Bissau", "631": "Equatorial Guinea", "632": "Guinea",
    "633": "Burkina Faso", "634": "Kenya", "635": "Kerguelen Islands", "636": "Liberia", "637": "Liberia",
    "638": "South Sudan", "642": "Libya", "644": "Lesotho", "645": "Mauritius", "647": "Madagascar",
    "649": "Mali", "650": "Mozambique", "654": "Mauritania", "655": "Malawi", "656": "Niger",
    "657": "Nigeria", "659": "Namibia", "660": "Réunion", "661": "Rwanda", "662": "Sudan", "663": "Senegal",
    "664": "Seychelles", "665": "Saint Helena", "666": "Somalia", "667": "Sierra Leone",
    "668": "São Tomé and Príncipe", "669": "Eswatini", "670": "Chad", "671": "Togo", "672": "Tunisia",
    "674": "Tanzania", "675": "Uganda", "676": "Democratic Republic of the Congo", "677": "Tanzania",
    "678": "Zambia", "679": "Zimbabwe", "701": "Argentina", "710": "Brazil", "720": "Bolivia",
    "725": "Chile", "730": "Colombia", "735": "Ecuador", "740": "Falkland Islands", "745": "French Guiana",
    "750": "Guyana", "755": "Paraguay", "760": "Peru", "765": "Suriname", "770": "Uruguay",
    "775": "Venezuela",
}


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def get_json(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                body = r.read().decode("utf-8", "replace").strip()
                if not body:
                    return None
                try:
                    return json.loads(body)
                except json.JSONDecodeError:
                    return body  # hexdb's reg-hex/hex-reg answer in plain text
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 404:
                return None
            if e.code == 429 or e.code >= 500:
                time.sleep(5 * (i + 1))
                continue
            raise RuntimeError(f"{url}: HTTP {e.code}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def out(obj):
    json.dump({"retrieved_at": now(), **obj}, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")


def ts(epoch):
    return dt.datetime.fromtimestamp(epoch, dt.timezone.utc).isoformat() if epoch else None


def ac_row(a, url, now_ms):
    seen = a.get("seen_pos", a.get("seen"))
    return {"hex": a.get("hex"), "callsign": (a.get("flight") or "").strip() or None, "registration": a.get("r"),
            "type": a.get("t"), "description": a.get("desc"), "owner_operator": a.get("ownOp"),
            "lat": a.get("lat"), "lon": a.get("lon"), "alt_baro_ft": a.get("alt_baro"), "ground_speed_kt": a.get("gs"),
            "track_deg": a.get("track"), "squawk": a.get("squawk"), "emergency": a.get("emergency"),
            "military_flag": bool((a.get("dbFlags") or 0) & 1), "source_type": a.get("type"),
            "position_time": ts(now_ms / 1000 - seen) if (now_ms and seen is not None) else None,
            "source_url": url}


def adsb(path):
    url = f"{ADSB}/{path}"
    d = get_json(url) or {}
    return url, [ac_row(a, url, d.get("now")) for a in d.get("ac", [])]


def cmd_aircraft(a):
    res = {"query": {k: v for k, v in (("hex", a.hex), ("callsign", a.callsign), ("reg", a.reg)) if v}}
    hexcode = a.hex.lower() if a.hex else None
    if a.reg and not hexcode:
        u = f"https://hexdb.io/reg-hex?reg={urllib.parse.quote(a.reg.upper())}"
        h = get_json(u)
        if isinstance(h, str) and len(h) == 6 and h.lower() != "n/a":
            hexcode = h.lower()
            res["reg_to_hex"] = {"hex": hexcode, "source_url": u}
    if a.hex:
        live_url, live = adsb(f"hex/{a.hex.lower()}")
    elif a.callsign:
        live_url, live = adsb(f"callsign/{a.callsign.upper()}")
    else:
        live_url, live = adsb(f"reg/{a.reg.upper()}")
    res["live"] = live
    res["live_note"] = ("Not airborne/visible right now (or the owner blocked it from feeds)." if not live
                        else "Live position from volunteer ADS-B/MLAT receivers.")
    if live and not hexcode:
        hexcode = live[0]["hex"]
    if hexcode and not hexcode.startswith("~"):
        u = f"https://hexdb.io/api/v1/aircraft/{hexcode.upper()}"
        info = get_json(u)
        if isinstance(info, dict) and info.get("ModeS"):
            res["registry"] = {"hex": info.get("ModeS"), "registration": info.get("Registration"),
                               "manufacturer": info.get("Manufacturer"), "type_code": info.get("ICAOTypeCode"),
                               "type": info.get("Type"), "registered_owner": info.get("RegisteredOwners"),
                               "operator_code": info.get("OperatorFlagCode"), "source_url": u}
    cs = a.callsign or (live[0]["callsign"] if live else None)
    if cs:
        u = f"https://hexdb.io/api/v1/route/icao/{urllib.parse.quote(cs.upper())}"
        r = get_json(u)
        if isinstance(r, dict) and r.get("route"):
            res["route"] = {"callsign": r.get("flight"), "route_icao": r.get("route"),
                            "updated": ts(r.get("updatetime")), "source_url": u,
                            "note": "Crowd-sourced schedule route for this callsign; confirm against the live track."}
    res["source_url"] = live_url
    out(res)


def cmd_near(a):
    r = max(1, min(250, int(a.radius_nm)))
    url, rows = adsb(f"point/{a.lat}/{a.lon}/{r}")
    out({"center": [a.lat, a.lon], "radius_nm": r, "count": len(rows), "aircraft": rows, "source_url": url})


def cmd_mil(a):
    url, rows = adsb("mil")
    out({"count": len(rows), "aircraft": rows[: a.limit], "truncated": len(rows) > a.limit,
         "note": "adsb.lol's military flag comes from its database; it is neither complete nor always right.",
         "source_url": url})


def cmd_opensky(a):
    lamin, lomin, lamax, lomax = [float(x) for x in a.bbox.split(",")]
    url = "https://opensky-network.org/api/states/all?" + urllib.parse.urlencode(
        {"lamin": lamin, "lomin": lomin, "lamax": lamax, "lomax": lomax})
    d = get_json(url) or {}
    rows = []
    for s in d.get("states") or []:
        rows.append({"hex": s[0], "callsign": (s[1] or "").strip() or None, "origin_country": s[2],
                     "position_time": ts(s[3]), "lon": s[5], "lat": s[6],
                     "baro_alt_m": s[7], "on_ground": s[8], "velocity_ms": s[9], "track_deg": s[10],
                     "squawk": s[14], "source_url": url})
    out({"bbox": [lamin, lomin, lamax, lomax], "time": ts(d.get("time")), "count": len(rows), "aircraft": rows,
         "note": "origin_country is the country of the ICAO address allocation (state of registry), not the operator.",
         "source_url": url})


def cmd_mmsi(a):
    m = "".join(ch for ch in a.mmsi if ch.isdigit())
    if len(m) != 9:
        raise RuntimeError("an MMSI has 9 digits")
    kind, mid = "ship station", m[:3]
    if m.startswith("00"):
        kind, mid = "coast station", m[2:5]
    elif m.startswith("0"):
        kind, mid = "group of ships", m[1:4]
    elif m.startswith("111"):
        kind, mid = "SAR aircraft", m[3:6]
    elif m.startswith("98"):
        kind, mid = "craft associated with a parent ship", m[2:5]
    elif m.startswith("99"):
        kind, mid = "aid to navigation", m[2:5]
    elif m.startswith("970"):
        kind, mid = "AIS-SART (search and rescue transmitter)", None
    elif m.startswith("972"):
        kind, mid = "MOB (man overboard) device", None
    elif m.startswith("974"):
        kind, mid = "EPIRB-AIS", None
    elif m.startswith("8"):
        kind, mid = "handheld VHF (national use)", m[1:4]
    flag = MID.get(mid) if mid else None
    out({"mmsi": m, "station_type": kind, "mid": mid, "flag": flag,
         "note": "The MID gives the flag state that issued the MMSI, not the owner's country. Flags of convenience "
                 "(Panama, Liberia, Marshall Islands, ...) are common, and AIS identities can be spoofed or reused.",
         "lookup_in_browser": [f"https://www.marinetraffic.com/en/ais/details/ships/mmsi:{m}",
                               f"https://www.vesselfinder.com/vessels?name={m}"],
         "source_url": "https://en.wikipedia.org/wiki/Maritime_identification_digits"})


def main():
    p = argparse.ArgumentParser(description="Aircraft and ship lookups (JSON output).")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("aircraft", help="live position + registry data for one aircraft")
    g = x.add_mutually_exclusive_group(required=True)
    g.add_argument("--hex", help="ICAO 24-bit address, e.g. 4ca7b5")
    g.add_argument("--callsign", help="flight callsign, e.g. RYR9SY (ICAO airline code, not the IATA flight number)")
    g.add_argument("--reg", help="registration / tail number, e.g. EI-EFZ, N628TS")
    x.set_defaults(f=cmd_aircraft)
    x = s.add_parser("near", help="aircraft within a radius of a point")
    x.add_argument("lat", type=float); x.add_argument("lon", type=float)
    x.add_argument("--radius-nm", type=float, default=25); x.set_defaults(f=cmd_near)
    x = s.add_parser("mil", help="aircraft flagged military that are visible right now")
    x.add_argument("--limit", type=int, default=100); x.set_defaults(f=cmd_mil)
    x = s.add_parser("opensky", help="OpenSky state vectors in a bounding box")
    x.add_argument("--bbox", required=True, help="lat_min,lon_min,lat_max,lon_max"); x.set_defaults(f=cmd_opensky)
    x = s.add_parser("mmsi", help="decode a ship MMSI: station type and flag state")
    x.add_argument("mmsi"); x.set_defaults(f=cmd_mmsi)
    a = p.parse_args()
    try:
        a.f(a)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
