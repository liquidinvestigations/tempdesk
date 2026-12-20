#!/usr/bin/env python3
"""media.py - offline metadata and verification helpers for images, video, audio and documents.

Python standard library only, plus the desk's ffmpeg/ffprobe (and pdftotext when present).
Reads local files only; nothing is uploaded. The one network-shaped command, `reverse`, only BUILDS
reverse-image-search URLs for an image that is already online; it does not fetch them.

Subcommands:
  meta FILE                         metadata of a JPEG/PNG/TIFF/WebP image, a video/audio file (ffprobe),
                                    an office document (docx/xlsx/pptx/odt/ods/odp) or a PDF
  hash FILE [FILE ...]              size, md5, sha1, sha256
  frames VIDEO [--every SEC | --keyframes] [--out DIR]
                                    extract stills with ffmpeg, for reverse image search
  reverse IMAGE_URL                 reverse-image-search links (Google Lens, Bing, Yandex, TinEye)
  redactions PDF                    text present on pages (pdftotext) + a hint list; checks for
                                    "black box over live text" redactions
Output: JSON on stdout. Errors: stderr, exit 1.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import urllib.parse
import zipfile
import xml.etree.ElementTree as ET


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def out(obj):
    print(json.dumps(obj, indent=1, ensure_ascii=False, default=str))


# ---------------------------------------------------------------- EXIF (TIFF structure)
TAGS_IFD0 = {0x010F: "Make", 0x0110: "Model", 0x0112: "Orientation", 0x0131: "Software",
             0x0132: "DateTime", 0x013B: "Artist", 0x8298: "Copyright", 0x010E: "ImageDescription",
             0xA430: "CameraOwnerName", 0xA431: "BodySerialNumber"}
TAGS_EXIF = {0x9003: "DateTimeOriginal", 0x9004: "DateTimeDigitized", 0x9010: "OffsetTime",
             0x9011: "OffsetTimeOriginal", 0x9012: "OffsetTimeDigitized", 0xA002: "PixelXDimension",
             0xA003: "PixelYDimension", 0xA420: "ImageUniqueID", 0xA430: "CameraOwnerName",
             0xA431: "BodySerialNumber", 0xA433: "LensMake", 0xA434: "LensModel",
             0x920A: "FocalLength", 0xA405: "FocalLengthIn35mmFilm", 0x829A: "ExposureTime",
             0x829D: "FNumber", 0x8827: "ISOSpeedRatings", 0x9286: "UserComment"}
TAGS_GPS = {0x0001: "GPSLatitudeRef", 0x0002: "GPSLatitude", 0x0003: "GPSLongitudeRef",
            0x0004: "GPSLongitude", 0x0005: "GPSAltitudeRef", 0x0006: "GPSAltitude",
            0x0007: "GPSTimeStamp", 0x0010: "GPSImgDirectionRef", 0x0011: "GPSImgDirection",
            0x001D: "GPSDateStamp", 0x0012: "GPSMapDatum"}
TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 11: 4, 12: 8}


def parse_tiff(buf):
    """Parse a TIFF/EXIF blob (starting at the II/MM byte-order mark). Returns a flat dict."""
    if buf[:2] == b"II":
        e = "<"
    elif buf[:2] == b"MM":
        e = ">"
    else:
        return {}
    result = {}

    def val(typ, count, raw_off_bytes):
        size = TYPE_SIZE.get(typ, 1) * count
        if size <= 4:
            data = raw_off_bytes[:size]
        else:
            off = struct.unpack(e + "I", raw_off_bytes)[0]
            data = buf[off:off + size]
            if len(data) < size:
                return None
        if typ == 2:
            return data.rstrip(b"\0").decode("utf-8", "replace").strip()
        if typ == 7:
            if data[:8] in (b"ASCII\0\0\0", b"UNICODE\0"):
                return data[8:].decode("utf-8" if data[0] == 65 else "utf-16", "replace").strip("\0 ")
            return data.hex() if len(data) <= 16 else f"<{len(data)} bytes>"
        fmt = {1: "B", 3: "H", 4: "I", 9: "i", 11: "f", 12: "d"}.get(typ)
        if fmt:
            vals = list(struct.unpack(e + fmt * count, data))
        elif typ in (5, 10):
            f = "I" if typ == 5 else "i"
            pairs = struct.unpack(e + f * 2 * count, data)
            vals = [pairs[i] / pairs[i + 1] if pairs[i + 1] else 0 for i in range(0, len(pairs), 2)]
        else:
            return None
        return vals[0] if count == 1 else vals

    def ifd(off, names, seen):
        if off in seen or off + 2 > len(buf):
            return {}
        seen.add(off)
        n = struct.unpack(e + "H", buf[off:off + 2])[0]
        entries = {}
        for i in range(n):
            p = off + 2 + i * 12
            if p + 12 > len(buf):
                break
            tag, typ, count = struct.unpack(e + "HHI", buf[p:p + 8])
            raw = buf[p + 8:p + 12]
            if tag in (0x8769, 0x8825):  # Exif / GPS sub-IFD pointers
                entries[tag] = struct.unpack(e + "I", raw)[0]
                continue
            if tag in names and count < 100000:
                try:
                    v = val(typ, count, raw)
                except struct.error:
                    v = None
                if v is not None:
                    entries[names[tag]] = v
        return entries

    seen = set()
    first = struct.unpack(e + "I", buf[4:8])[0]
    ifd0 = ifd(first, {**TAGS_IFD0}, seen)
    exif_off = ifd0.pop(0x8769, None)
    gps_off = ifd0.pop(0x8825, None)
    result.update(ifd0)
    if exif_off:
        ex = ifd(exif_off, TAGS_EXIF, seen)
        ex.pop(0x8769, None), ex.pop(0x8825, None)
        result.update(ex)
    if gps_off:
        g = ifd(gps_off, TAGS_GPS, seen)
        result.update({k: v for k, v in g.items() if isinstance(k, str)})
        result.update(gps_decimal(g))
    return result


def gps_decimal(g):
    res = {}

    def dms(v):
        if isinstance(v, list) and len(v) == 3:
            return v[0] + v[1] / 60 + v[2] / 3600
        return None
    lat, lon = dms(g.get("GPSLatitude")), dms(g.get("GPSLongitude"))
    if lat is not None and lon is not None:
        if str(g.get("GPSLatitudeRef", "N")).upper().startswith("S"):
            lat = -lat
        if str(g.get("GPSLongitudeRef", "E")).upper().startswith("W"):
            lon = -lon
        res["gps_lat"] = round(lat, 7)
        res["gps_lon"] = round(lon, 7)
        res["gps_map"] = f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=17/{lat:.6f}/{lon:.6f}"
    alt = g.get("GPSAltitude")
    if isinstance(alt, (int, float)):
        res["gps_alt_m"] = round(-alt if g.get("GPSAltitudeRef") == 1 else alt, 2)
    return res


def xmp_summary(data):
    m = re.search(rb"<x:xmpmeta.*?</x:xmpmeta>", data, re.S)
    if not m:
        return None
    x = m.group(0).decode("utf-8", "replace")
    found = {}
    for key in ("CreatorTool", "CreateDate", "ModifyDate", "MetadataDate", "DocumentID",
                "OriginalDocumentID", "InstanceID", "Producer", "creator", "History",
                "DateCreated", "Credit", "Source"):
        mm = re.search(rf'{key}="([^"]*)"', x) or re.search(
            rf"<[\w]+:{key}>\s*(?:<rdf:\w+>\s*<rdf:li[^>]*>)?([^<]+)", x)
        if mm:
            found[key] = mm.group(1).strip()
    found["c2pa_or_contentcredentials_hint"] = bool(re.search(r"c2pa|contentcredentials", x, re.I))
    found["software_agents"] = sorted(set(re.findall(r'softwareAgent="([^"]+)"', x)))[:20]
    found["xmp_bytes"] = len(x)
    return found


def jpeg_meta(data):
    info = {"format": "jpeg", "segments": []}
    if data[:2] != b"\xff\xd8":
        return {"format": "jpeg?", "warning": "no SOI marker"}
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            break
        marker = data[i + 1]
        if marker in (0xD9, 0xDA):  # EOI / start of scan
            break
        seglen = struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i + 4:i + 2 + seglen]
        name = f"APP{marker - 0xE0}" if 0xE0 <= marker <= 0xEF else f"0x{marker:02X}"
        if marker == 0xE1 and seg.startswith(b"Exif\0\0"):
            info["exif"] = parse_tiff(seg[6:])
            name += ":Exif"
        elif marker == 0xE1 and b"http://ns.adobe.com/xap/1.0/" in seg[:40]:
            name += ":XMP"
        elif marker == 0xE0 and seg.startswith(b"JFIF"):
            name += ":JFIF"
        elif marker == 0xEB:
            name += ":JUMBF(C2PA?)"
            info["c2pa_jumbf_present"] = True
        elif marker == 0xED:
            name += ":IPTC/Photoshop"
        elif marker == 0xFE:
            info.setdefault("comments", []).append(seg.decode("utf-8", "replace")[:500])
        elif marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", seg[1:5])
            info["width"], info["height"] = w, h
        info["segments"].append(name)
        i += 2 + seglen
    x = xmp_summary(data)
    if x:
        info["xmp"] = x
    return info


def png_meta(data):
    info = {"format": "png", "text": {}, "chunks": []}
    i = 8
    while i + 8 <= len(data):
        ln, typ = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + ln]
        t = typ.decode("latin-1")
        info["chunks"].append(t)
        if t == "IHDR":
            info["width"], info["height"] = struct.unpack(">II", body[:8])
        elif t == "tEXt":
            k, _, v = body.partition(b"\0")
            info["text"][k.decode("latin-1")] = v.decode("latin-1")[:2000]
        elif t == "iTXt":
            k, _, rest = body.partition(b"\0")
            comp, _meth = rest[0], rest[1]
            rest = rest[2:]
            _lang, _, rest = rest.partition(b"\0")
            _tk, _, txt = rest.partition(b"\0")
            if comp:
                import zlib
                txt = zlib.decompress(txt)
            info["text"][k.decode("latin-1")] = txt.decode("utf-8", "replace")[:2000]
        elif t == "zTXt":
            import zlib
            k, _, rest = body.partition(b"\0")
            info["text"][k.decode("latin-1")] = zlib.decompress(rest[1:]).decode("latin-1")[:2000]
        elif t == "eXIf":
            info["exif"] = parse_tiff(body)
        elif t == "caBX":
            info["c2pa_jumbf_present"] = True
        elif t == "IEND":
            break
        i += 12 + ln
    info["chunks"] = sorted(set(info["chunks"]))
    x = xmp_summary(data)
    if x:
        info["xmp"] = x
    # AI generators often write their prompt/parameters into PNG text chunks
    keys = " ".join(info["text"]).lower()
    if any(k in keys for k in ("parameters", "prompt", "workflow", "sd-metadata", "dream")):
        info["ai_generator_hint"] = "PNG text chunks look like an image generator's (prompt/parameters/workflow)"
    return info


def webp_meta(data):
    info = {"format": "webp", "chunks": []}
    i = 12
    while i + 8 <= len(data):
        typ, ln = data[i:i + 4].decode("latin-1"), struct.unpack("<I", data[i + 4:i + 8])[0]
        body = data[i + 8:i + 8 + ln]
        info["chunks"].append(typ)
        if typ == "EXIF":
            info["exif"] = parse_tiff(body[6:] if body.startswith(b"Exif\0\0") else body)
        i += 8 + ln + (ln & 1)
    x = xmp_summary(data)
    if x:
        info["xmp"] = x
    return info


# ---------------------------------------------------------------- video / audio
def ffprobe_meta(path):
    if not shutil.which("ffprobe"):
        die("ffprobe not found")
    p = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
                        "-show_streams", path], capture_output=True, text=True, timeout=120)
    if p.returncode:
        die(f"ffprobe failed: {p.stderr.strip()[:300]}")
    j = json.loads(p.stdout)
    fmt = j.get("format", {})
    tags = fmt.get("tags", {}) or {}
    info = {"format": "media", "container": fmt.get("format_name"),
            "duration_s": float(fmt["duration"]) if fmt.get("duration") else None,
            "size": int(fmt.get("size", 0)) or None, "bit_rate": fmt.get("bit_rate"),
            "container_tags": tags, "streams": []}
    for s in j.get("streams", []):
        info["streams"].append({k: v for k, v in {
            "type": s.get("codec_type"), "codec": s.get("codec_name"), "profile": s.get("profile"),
            "width": s.get("width"), "height": s.get("height"),
            "frame_rate": s.get("avg_frame_rate"), "sample_rate": s.get("sample_rate"),
            "channels": s.get("channels"), "duration_s": s.get("duration"),
            "rotation": next((sd.get("rotation") for sd in s.get("side_data_list", []) if "rotation" in sd), None),
            "tags": s.get("tags")}.items() if v not in (None, {}, "")})
    hi = {}
    for k, v in tags.items():
        kl = k.lower()
        if "creation_time" in kl:
            hi["creation_time"] = v
        if "location" in kl or "iso6709" in kl:
            hi["location"] = v
            m = re.match(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", v)
            if m:
                hi["location_lat"], hi["location_lon"] = float(m.group(1)), float(m.group(2))
        if kl in ("encoder", "com.apple.quicktime.software", "software"):
            hi["encoder"] = v
        if kl in ("com.apple.quicktime.make", "com.apple.quicktime.model", "make", "model",
                  "com.android.manufacturer", "com.android.model", "com.android.version"):
            hi[kl.split(".")[-1]] = v
    handlers = sorted({(s.get("tags") or {}).get("handler_name") for s in j.get("streams", [])} - {None})
    if handlers:
        hi["handler_names"] = handlers
    info["highlights"] = hi
    return info


# ---------------------------------------------------------------- office documents
def _xml_text(z, name):
    try:
        root = ET.fromstring(z.read(name))
    except (KeyError, ET.ParseError):
        return {}
    res = {}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if el.text and el.text.strip() and len(el) == 0 and tag != "user-defined":
            res[tag] = el.text.strip()[:500]
        for ak, av in el.attrib.items():
            if tag == "user-defined" and ak.endswith("name"):
                res[f"custom:{av}"] = (el.text or "").strip()
    return res


def office_meta(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        die("not a zip-based office document")
    names = z.namelist()
    info = {"format": "office", "entries": len(names)}
    if "meta.xml" in names:  # OpenDocument
        info["format"] = "opendocument"
        info["meta"] = _xml_text(z, "meta.xml")
    for n in ("docProps/core.xml", "docProps/app.xml", "docProps/custom.xml"):
        if n in names:
            info[n.split("/")[1].replace(".xml", "")] = _xml_text(z, n)
    # people who left tracked changes / comments (docx)
    people = set()
    for n in names:
        if n.startswith(("word/document", "word/comments", "word/people")) and n.endswith(".xml"):
            people.update(re.findall(rb'w:author="([^"]+)"', z.read(n)))
            people.update(re.findall(rb'w15:author="([^"]+)"', z.read(n)))
    if people:
        info["revision_or_comment_authors"] = sorted(p.decode("utf-8", "replace") for p in people)
    ncom = sum(len(re.findall(rb"<w:comment\b", z.read(n))) for n in names
               if n.startswith("word/comments") and n.endswith(".xml"))
    if ncom:
        info["comment_count"] = ncom
    rsids = set()
    if "word/settings.xml" in names:
        rsids = set(re.findall(rb'w:rsid w:val="([0-9A-F]+)"', z.read("word/settings.xml")))
        info["rsid_count"] = len(rsids)
    emb = [n for n in names if "/media/" in n or "/embeddings/" in n or n.startswith("Pictures/")]
    if emb:
        info["embedded_files"] = emb[:100]
    info["note"] = ("Embedded images keep their own EXIF: unzip and run `meta` on them. rsid values "
                    "(Word editing-session ids) can link documents edited in the same sessions.")
    return info


# ---------------------------------------------------------------- PDF
def _pdf_str(s):
    s = s.strip()
    if s.startswith(b"<") and not s.startswith(b"<<"):
        try:
            raw = bytes.fromhex(re.sub(rb"[^0-9A-Fa-f]", b"", s[1:-1]).decode())
        except ValueError:
            return s.decode("latin-1")
    else:
        raw = s[1:-1]
        raw = re.sub(rb"\\([nrtbf()\\])", lambda m: {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b",
                                                    b"f": b"\f"}.get(m.group(1), m.group(1)), raw)
        raw = re.sub(rb"\\([0-7]{1,3})", lambda m: bytes([int(m.group(1), 8) & 255]), raw)
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    return raw.decode("latin-1")


def pdf_date(s):
    m = re.match(r"D?:?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?([Zz+-])?(\d{2})?'?(\d{2})?", s or "")
    if not m:
        return None
    y, mo, d, h, mi, se, z, th, tm = m.groups()
    iso = f"{y}-{mo or '01'}-{d or '01'}T{h or '00'}:{mi or '00'}:{se or '00'}"
    if z in ("Z", "z"):
        iso += "Z"
    elif z in "+-" and z and th:
        iso += f"{z}{th}:{tm or '00'}"
    return iso


def pdf_meta(path):
    data = open(path, "rb").read()
    info = {"format": "pdf", "version": data[5:8].decode("latin-1") if data.startswith(b"%PDF-") else None}
    infod = {}
    for key in (b"Title", b"Author", b"Subject", b"Keywords", b"Creator", b"Producer",
                b"CreationDate", b"ModDate", b"Company", b"SourceModified"):
        vals = re.findall(rb"/" + key + rb"\s*(\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>)", data)
        if vals:
            decoded = []
            for v in vals:
                t = _pdf_str(v)
                if t not in decoded:
                    decoded.append(t)
            infod[key.decode()] = decoded[0] if len(decoded) == 1 else decoded
    for k in ("CreationDate", "ModDate"):
        v = infod.get(k)
        if isinstance(v, str):
            infod[k + "_iso"] = pdf_date(v)
    info["info"] = infod
    x = xmp_summary(data)
    if x:
        info["xmp"] = x
    eofs = data.count(b"%%EOF")
    info["eof_markers"] = eofs
    info["incremental_updates"] = max(0, eofs - 1)
    info["pages_approx"] = len(re.findall(rb"/Type\s*/Page[^s]", data))
    info["encrypted"] = b"/Encrypt" in data
    info["has_javascript"] = bool(re.search(rb"/JavaScript|/JS\s", data))
    info["has_embedded_files"] = b"/EmbeddedFile" in data
    info["signed"] = b"/ByteRange" in data
    info["note"] = ("Info fields inside compressed object streams are not visible to this parser; if "
                    "info is empty, run `pdfinfo` (if present) or render with the pdf skill. "
                    "incremental_updates > 0 means the file was edited/appended after creation; "
                    "earlier versions may be recoverable by truncating after each %%EOF.")
    if shutil.which("pdfinfo"):
        p = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=60)
        if p.returncode == 0:
            info["pdfinfo"] = dict(l.split(":", 1) for l in p.stdout.splitlines() if ":" in l)
            info["pdfinfo"] = {k.strip(): v.strip() for k, v in info["pdfinfo"].items()}
    return info


# ---------------------------------------------------------------- commands
def cmd_meta(a):
    path = a.file
    if not os.path.isfile(path):
        die(f"no such file: {path}")
    with open(path, "rb") as f:
        head = f.read(16)
    st = os.stat(path)
    base = {"file": os.path.abspath(path), "size": st.st_size,
            "fs_mtime_utc": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat(timespec="seconds"),
            "retrieved_at": now()}
    if head.startswith(b"\xff\xd8"):
        res = jpeg_meta(open(path, "rb").read())
    elif head.startswith(b"\x89PNG\r\n\x1a\n"):
        res = png_meta(open(path, "rb").read())
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        res = webp_meta(open(path, "rb").read())
    elif head[:4] in (b"II*\0", b"MM\0*"):
        res = {"format": "tiff", "exif": parse_tiff(open(path, "rb").read())}
    elif head.startswith(b"%PDF"):
        res = pdf_meta(path)
    elif head.startswith(b"PK"):
        res = office_meta(path)
    else:
        res = ffprobe_meta(path)
    base.update(res)
    if not res.get("exif") and res.get("format") in ("jpeg", "png", "webp"):
        base["note"] = ("No EXIF. Normal for images downloaded from social media/messengers (they strip "
                        "it). Absence proves nothing; presence can be forged.")
    out(base)


def cmd_hash(a):
    res = []
    for path in a.files:
        if not os.path.isfile(path):
            die(f"no such file: {path}")
        hs = {n: hashlib.new(n) for n in ("md5", "sha1", "sha256")}
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                for h in hs.values():
                    h.update(chunk)
        res.append({"file": os.path.abspath(path), "size": os.path.getsize(path),
                    **{n: h.hexdigest() for n, h in hs.items()}})
    out({"retrieved_at": now(), "files": res})


def cmd_frames(a):
    if not shutil.which("ffmpeg"):
        die("ffmpeg not found")
    if not os.path.isfile(a.video):
        die(f"no such file: {a.video}")
    stem = os.path.splitext(os.path.basename(a.video))[0]
    outdir = a.out or os.path.join(os.path.dirname(os.path.abspath(a.video)), f"{stem}-frames")
    os.makedirs(outdir, exist_ok=True)
    pattern = os.path.join(outdir, f"{stem}-%04d.jpg")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    if a.keyframes:
        cmd += ["-skip_frame", "nokey", "-i", a.video, "-fps_mode", "vfr", "-frame_pts", "1"]
    else:
        cmd += ["-i", a.video, "-vf", f"fps=1/{a.every}"]
    cmd += ["-q:v", "2", pattern]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if p.returncode:
        die(f"ffmpeg failed: {p.stderr.strip()[:400]}")
    files = sorted(os.path.join(outdir, f) for f in os.listdir(outdir) if f.startswith(stem + "-"))
    out({"retrieved_at": now(), "video": os.path.abspath(a.video), "out_dir": outdir,
         "mode": "keyframes" if a.keyframes else f"every {a.every}s", "count": len(files),
         "frames": files[:500],
         "note": "Upload the sharpest, most distinctive frames to reverse image search (see `reverse`)."})


def cmd_reverse(a):
    u = a.image_url
    if not re.match(r"https?://", u):
        die("give the public http(s) URL of the image; for a local file, open the engine's page "
            "in the browser and upload it by hand")
    q = urllib.parse.quote(u, safe="")
    out({"retrieved_at": now(), "image_url": u, "engines": [
        {"engine": "Google Lens", "url": f"https://lens.google.com/uploadbyurl?url={q}"},
        {"engine": "Bing Visual Search", "url": f"https://www.bing.com/images/searchbyimage?cbir=sbi&imgurl={q}"},
        {"engine": "Yandex Images", "url": f"https://yandex.com/images/search?rpt=imageview&url={q}"},
        {"engine": "TinEye (sort oldest first)", "url": f"https://tineye.com/search?url={q}&sort=crawl_date&order=asc"},
    ], "note": ("Open each URL in Firefox. The engine fetches the image itself. Yandex is often best for "
                "faces/places in Eastern Europe, TinEye for oldest copy, Google Lens for objects/landmarks. "
                "Over Tor, Google/Bing/Yandex often show CAPTCHAs.")})


def cmd_redactions(a):
    if not os.path.isfile(a.pdf):
        die(f"no such file: {a.pdf}")
    res = {"retrieved_at": now(), "file": os.path.abspath(a.pdf)}
    data = open(a.pdf, "rb").read()
    res["incremental_updates"] = max(0, data.count(b"%%EOF") - 1)
    res["redact_annotations"] = len(re.findall(rb"/Subtype\s*/Redact", data))
    if shutil.which("pdftotext"):
        p = subprocess.run(["pdftotext", "-layout", a.pdf, "-"], capture_output=True, timeout=300)
        pages = p.stdout.decode("utf-8", "replace").split("\f")
        res["pages"] = [{"page": i + 1, "chars": len(t.strip()), "text_preview": t.strip()[:300]}
                        for i, t in enumerate(pages) if t.strip() or i < len(pages) - 1]
        res["text_tool"] = "pdftotext"
    else:
        res["text_tool"] = None
        res["hint_no_pdftotext"] = ("pdftotext is not installed: install uv, then "
                                    "`uv run --with pypdf python -c ...` to extract text per page.")
    res["how_to_check"] = [
        "Render each page to an image (pdf skill / pdftoppm) and compare it with the extracted text: "
        "words in the text that are hidden by black boxes on the rendered page are a failed redaction.",
        "Select-all/copy in a PDF viewer over the black box is the manual test.",
        "redact_annotations > 0 means redactions were MARKED but maybe never APPLIED.",
        "incremental_updates > 0: older versions of the file may still be inside it.",
        "Report a failed redaction to your editor before publishing anything from it.",
    ]
    out(res)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("meta", help="metadata of an image, video/audio, office document or PDF")
    p.add_argument("file")
    p.set_defaults(fn=cmd_meta)
    p = sp.add_parser("hash", help="md5/sha1/sha256 of files")
    p.add_argument("files", nargs="+")
    p.set_defaults(fn=cmd_hash)
    p = sp.add_parser("frames", help="extract stills from a video")
    p.add_argument("video")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--every", type=float, default=2.0, help="one frame every N seconds (default 2)")
    g.add_argument("--keyframes", action="store_true", help="only the encoder's keyframes")
    p.add_argument("--out", help="output directory (default: <video>-frames next to the video)")
    p.set_defaults(fn=cmd_frames)
    p = sp.add_parser("reverse", help="reverse image search links for an online image")
    p.add_argument("image_url")
    p.set_defaults(fn=cmd_reverse)
    p = sp.add_parser("redactions", help="check a PDF for text under redaction boxes")
    p.add_argument("pdf")
    p.set_defaults(fn=cmd_redactions)
    a = ap.parse_args()
    try:
        a.fn(a)
    except (OSError, subprocess.SubprocessError) as e:
        die(str(e))


if __name__ == "__main__":
    main()
