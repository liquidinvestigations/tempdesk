---
name: osint-media-forensics
description: Use when verifying a photo, video, audio file, PDF or Word/Excel/office document - reading EXIF/GPS, camera, creation dates, author, software, edit history, hashing evidence, extracting video frames, reverse image search, checking failed PDF redactions, spotting AI-generated or edited media.
---

# Media and document forensics

Read what a file says about itself, keep a provable copy, and find where it first appeared.
Everything in `media.py` runs offline on local files (python3 + the desk's ffmpeg/ffprobe/pdftotext).
Tested on sample files on 2026-12-19 (JPEG/PNG/WebP with EXIF+GPS, MP4 with location, DOCX, ODT, PDF).

## Quick start

```bash
M=/home/desk/.openinterpreter/skills/osint-media-forensics/scripts/media.py
python3 -I $M hash FILE                      # do this FIRST, before opening/editing anything
python3 -I $M meta FILE                      # image, video/audio, docx/xlsx/pptx/odt, pdf
python3 -I $M frames VIDEO --every 2         # stills to /path/VIDEO-frames/ (or --keyframes, --out DIR)
python3 -I $M reverse https://site/img.jpg   # reverse image search links for an ONLINE image
python3 -I $M redactions FILE.pdf            # text under black boxes? marked-but-unapplied redactions?
```

Output is JSON. Save it next to the file: `python3 -I $M meta x.jpg > x.jpg.meta.json`.
Work in `/home/desk/Desktop/<case>/`. Keep the original untouched; work on copies.

## What `meta` reports

- **Images (JPEG/PNG/WebP/TIFF):** Make, Model, Software, DateTimeOriginal, OffsetTime*, serial numbers,
  lens, `gps_lat`/`gps_lon`/`gps_alt_m` + an OSM link, XMP (CreatorTool, edit history software,
  DocumentID), JPEG comments, C2PA/JUMBF presence, PNG text chunks (`ai_generator_hint` when they look like
  Stable Diffusion/ComfyUI prompt data).
- **Video/audio (ffprobe):** container, codecs, duration, rotation, `creation_time`, `location`
  (ISO 6709, decoded to `location_lat`/`location_lon`), encoder, phone make/model, handler names.
- **Office (docx/xlsx/pptx, odt/ods/odp):** creator, lastModifiedBy, created/modified, Application,
  Template, revision, TotalTime/editing-duration, company, tracked-change and comment authors, comment
  count, rsid count, embedded media (unzip and run `meta` on those too).
- **PDF:** Info dictionary (Author, Creator, Producer, dates as ISO), XMP, `incremental_updates`
  (edits appended after creation), JavaScript, embedded files, signatures, plus `pdfinfo` if installed.

## Verification workflow

1. **Hash and store** the original (`hash`). Record the hash, source URL and time in the case notes
   (osint-investigation skill, evidence ledger).
2. **Metadata** (`meta`). Treat it as a lead, never as proof:
   - Facebook, Instagram, X, WhatsApp, Telegram (compressed) strip EXIF. No EXIF proves nothing.
   - Metadata is trivial to forge or change. Look for inconsistencies instead: Software = an editor,
     DateTime later than DateTimeOriginal, GPS far from the claimed place, timezone offset not matching
     the claimed country, a Template or author name that ties a document to an organisation.
   - Camera clock may be wrong or in another time zone; `creation_time` in MP4 is usually UTC.
3. **First-seen search.** Find the earliest copy online: `reverse` gives Google Lens, Bing, Yandex and
   TinEye links (TinEye sorted oldest first). For video, run `frames`, pick 3-5 distinctive stills
   (signs, buildings, skyline, faces only if needed) and upload them by hand in Firefox on each engine's
   page. Also search the caption/keywords on the platform itself and on archives (osint-archives).
   An older copy with a different context = the claim is false or recycled.
4. **Content checks.** Compare what is visible with the claim: weather that day (historic weather
   archives), shadows and sun angle (osint-geolocation `sun`), signage language, plates, uniforms,
   seasons/vegetation, landmarks. Geolocate it (osint-geolocation).
5. **Source.** Who posted first, their history, were they there? Contact the uploader if safe.
6. **Write down** each check, its result, and what would change your conclusion.

## AI-generated and edited media

- Cues (none conclusive): warped text and signs, wrong hands/teeth/ears/jewellery, inconsistent shadows
  and reflections, repeated textures, "too clean" skin, background people melting, missing EXIF with
  generator data in PNG text chunks, C2PA manifests naming a generator.
- AI-detector websites are unreliable (high false positive and false negative rates). Never publish a
  detector score as evidence; at most report it as one weak signal.
- Error level analysis (ELA, e.g. FotoForensics) is easy to misread: re-saving, resizing and
  screenshots change it. Use it only to choose where to look closer.
- **C2PA / Content Credentials:** `meta` reports `c2pa_jumbf_present` (JPEG APP11 / PNG caBX) and XMP
  hints. To read and validate a manifest, open https://contentcredentials.org/verify in Firefox and upload
  the file, or run the preinstalled `c2patool FILE`. Most media has no C2PA; "No claim found" means none,
  and absence proves nothing. For metadata `media.py` does not read (maker notes, XMP edit history,
  embedded thumbnails), use the preinstalled `exiftool -a -G1 -s FILE`.

## PDF redactions and document leaks

- `redactions` lists the text `pdftotext` can extract per page. If words appear that are covered by
  black boxes on the rendered page, the redaction failed (the text is still there). Render pages with the
  pdf skill to compare. `redact_annotations > 0` = redactions marked but possibly never applied.
- `incremental_updates > 0`: older revisions may be recoverable by cutting the file after each `%%EOF`.
- Leaked documents can identify the source (author names, printer dots, rsids, unique wording). Before
  publishing anything, strip metadata from copies you share and talk to your editor about source safety.

## Sources and tools

| Source | Gives | Key | Touches target? | Over Tor? |
|---|---|---|---|---|
| media.py meta/hash/frames/redactions | metadata, hashes, stills, text | no | no (offline) | n/a |
| Google Lens / Bing / Yandex / TinEye | earlier copies of an image | no | no (engine fetches image) | often CAPTCHA |
| contentcredentials.org/verify | C2PA manifest | no | no (uploads file to Adobe-run site) | usually |
| FotoForensics (ELA) | error level analysis | no | uploads file publicly | usually |
| InVID-WeVerify plugin | video keyframes, many tools | no | no | n/a (browser extension, not installed) |

Uploading a file to any website gives it to that site. Do not upload unpublished leaked material or
images of vulnerable people; use the offline commands and URL-based search of already-public copies.

## Pitfalls

- `meta` on a file saved from a web page shows what the platform left, not the original camera data.
- Screenshots have the screenshotting device's data, not the original's.
- `fs_mtime_utc` is when the file was written on THIS desk, not when it was made.
- Office XML dates are UTC (`Z`); ODF dates have no zone; PDF dates carry their own offset.
- Video `creation_time` is often 1904-01-01 or 1970-01-01 when unset, or the export time after editing.

## Citing

Quote the field and its value, the file's sha256, and the tool: "EXIF DateTimeOriginal
2024:03:05 14:22:11 (+02:00), read with media.py; sha256 0df0…". Say what metadata can and cannot show.

## Examples

- `/home/desk/.openinterpreter/skills/osint-media-forensics/examples/photo-exif-and-location.md`: GPS photo, clocks that disagree, sun check, a forged copy.
- `/home/desk/.openinterpreter/skills/osint-media-forensics/examples/content-credentials-c2pa.md`: read a C2PA manifest with c2patool; untrusted signer; "No claim found".
- `/home/desk/.openinterpreter/skills/osint-media-forensics/examples/document-metadata.md`: DOCX/PDF author, software, time zone, revisions, redaction check.
- `/home/desk/.openinterpreter/skills/osint-media-forensics/references/metadata-fields.md`: the EXIF/XMP/video/Office/PDF fields that matter and how they are faked.
