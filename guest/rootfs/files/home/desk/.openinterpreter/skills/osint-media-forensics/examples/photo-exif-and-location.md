# Example: where and when was this photo taken, according to its file?

Subject: a public EXIF sample, `DSCN0010.jpg` from github.com/ianare/exif-samples (a Nikon photo with GPS).
Run on 2026-12-19. Outputs are real, trimmed.

## Question

A source sent a photo and says it was taken in Arezzo, Italy, on 22 October 2008. Does the file agree?

## Plan

1. Open a case, keep the original with its hash (evidence ledger).
2. Read the metadata (`media.py meta`, then `exiftool` for every field).
3. Turn the GPS into a place, and compare the clocks inside the file.
4. Check the claim against the picture itself (sun, shadows); metadata alone proves nothing.

## Commands

```bash
E=/home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py
M=/home/desk/.openinterpreter/skills/osint-media-forensics/scripts/media.py
G=/home/desk/.openinterpreter/skills/osint-geolocation/scripts/geo.py
python3 -I $E init "arezzo photo check"
export OSINT_CASE=/home/desk/Desktop/arezzo-photo-check
curl -sL -o $OSINT_CASE/sources/DSCN0010.jpg https://raw.githubusercontent.com/ianare/exif-samples/master/jpg/gps/DSCN0010.jpg
python3 -I $E file $OSINT_CASE/sources/DSCN0010.jpg --source-url https://raw.githubusercontent.com/ianare/exif-samples/master/jpg/gps/DSCN0010.jpg --note "photo as received"
python3 -I $M meta $OSINT_CASE/sources/DSCN0010.jpg
exiftool -a -G1 -s -Make -Model -Software -DateTimeOriginal -ModifyDate -GPSDateStamp -GPSTimeStamp -ThumbnailImage $OSINT_CASE/sources/DSCN0010.jpg
python3 -I $G reverse 43.4674483 11.8851267
python3 -I $G sun 43.4674483 11.8851267 2008-10-23T14:27:07+00:00
```

## Output (trimmed)

```
evidence.py file -> "id": "E001", "sha256": "17307b1207eb6487d7908e9d154890b46e3d2e0192369cfd3f4c33d5a5af4035"

media.py meta -> "Make": "NIKON", "Model": "COOLPIX P6000", "Software": "Nikon Transfer 1.1 W",
  "DateTime": "2008:11:01 21:15:07", "DateTimeOriginal": "2008:10:22 16:28:39",
  "GPSDateStamp": "2008:10:23", "GPSTimeStamp": [14.0, 27.0, 7.24],
  "gps_lat": 43.4674483, "gps_lon": 11.8851267, "segments": ["APP1:Exif", ..., "APP1:XMP"]

exiftool -> [IFD0] ModifyDate : 2008:11:01 21:15:07
            [IFD1] ThumbnailImage : (Binary data 6702 bytes, use -b option to extract)

geo.py reverse -> "display_name": "Via Madonna Laura, Arezzo, Toscana, 52100, Italia", "type": "viewpoint"

geo.py sun -> "sun_azimuth_deg": 234.45, "sun_elevation_deg": 17.06, "shadow_azimuth_compass": "NE",
  "shadow_length_per_unit_height": 3.259, "sunset": "2008-10-23T16:16:11+00:00"
```

## Interpretation

- The GPS points to a viewpoint on Via Madonna Laura in Arezzo. That matches the claimed town.
- The clocks disagree. `DateTimeOriginal` (camera clock, no time zone) says 22 Oct 16:28. The GPS stamp
  (always UTC) says 23 Oct 14:27. Italy was UTC+2 then, so the GPS time is 16:27 local on the 23rd: the
  camera date is one day off, or the GPS fix is stale. Report the date as "22 or 23 October 2008".
- `Software: Nikon Transfer` and `ModifyDate` 1 Nov 2008: the file was copied off the camera with Nikon's
  tool nine days later. It was not passed through a social network (they strip EXIF).
- If the picture was taken outdoors at that time, the sun was low (17 degrees) in the south-west, and
  shadows should point north-east and be about three times as long as the objects. Check this on the image.
  If shadows are short or point another way, the metadata and the picture disagree.
- Not shown: who took the photo. EXIF can be edited in seconds (see the pitfall below).

## notes.md

```
- E001 DSCN0010.jpg sha256 17307b12... EXIF: Nikon COOLPIX P6000, GPS 43.46745,11.88513 (Arezzo, Via
  Madonna Laura viewpoint). Camera date 2008-10-22 16:28 (no TZ) vs GPS 2008-10-23 14:27 UTC: one-day gap.
  Sun at GPS time: az 234, elev 17, shadows NE, ~3.3x height. TODO compare with shadows in the picture.
```

## report.md

```
The photo's embedded GPS data places it in Arezzo, Italy, and its timestamps date it to 22 or 23 October
2008 (file E001, SHA-256 17307b12...; metadata read with exiftool 13.69). Embedded metadata can be edited
and does not by itself prove where or when the photo was taken.
```

## Pitfalls

- Forging is easy. On a copy, `exiftool -GPSLatitude=37.9755 -GPSLongitude=23.7348 -DateTimeOriginal="2024:05:01 12:00:00" copy.jpg`
  made `media.py meta` report Athens and 2024. The edit left `DateTimeDigitized` at 2008 and
  `GPSDateStamp` at 2008-10-23, so compare all date fields: a forger often changes only one.
- `DateTimeOriginal` has no time zone unless `OffsetTimeOriginal` is set (newer phones). Never mix it with
  the GPS time without converting.
