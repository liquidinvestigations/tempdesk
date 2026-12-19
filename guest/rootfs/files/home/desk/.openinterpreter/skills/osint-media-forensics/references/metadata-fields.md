# Metadata fields that matter, and how they are faked

Read with `media.py meta FILE` (standard library) or `exiftool -a -G1 -s FILE` (every field, with its group).

## Photos (EXIF / XMP)

| Field (exiftool group) | Tells you | Faked or lost how |
|---|---|---|
| `IFD0:Make`, `IFD0:Model`, `ExifIFD:LensModel` | camera or phone model | one exiftool command; compare with maker notes (`-MakerNotes:all`), which forgers rarely touch |
| `ExifIFD:DateTimeOriginal` | when the shutter fired, camera clock, **no time zone** | edited alone; check `DateTimeDigitized`, `IFD0:ModifyDate`, `GPS:GPSDateStamp` and the thumbnail |
| `ExifIFD:OffsetTimeOriginal` | the camera's UTC offset (phones since ~2018) | often missing; without it the local time is ambiguous |
| `GPS:GPSLatitude/Longitude` | where the device thought it was | edited; stale fix (the last position before indoors); phones in airplane mode |
| `GPS:GPSDateStamp/TimeStamp` | the GPS fix time, **UTC** | compare with DateTimeOriginal converted to UTC |
| `GPS:GPSImgDirection` | which way the camera faced | rare; compare with shadows and landmarks |
| `IFD0:Software` | last program that wrote the file | editors and phone "edit" functions set it; social apps strip all EXIF |
| `IFD1:ThumbnailImage` | the embedded preview | sometimes left from before a crop or edit: extract with `exiftool -b -ThumbnailImage FILE > thumb.jpg` and compare |
| `XMP-xmpMM:History`, `XMP-photoshop:*` | edit history written by Adobe tools | only Adobe tools write it; deleting XMP removes it |
| C2PA manifest (JUMBF) | signed provenance and edit actions | removed by screenshots and most re-encoding; check the signer with `c2patool` |

Platforms that strip EXIF: Facebook, Instagram, X, WhatsApp, Telegram (as photo), Signal. Files sent "as
document" in Telegram/WhatsApp and many email attachments keep it.

## Video (ffprobe tags, `media.py meta`)

| Tag | Tells you | Note |
|---|---|---|
| `creation_time` | encoder's time, usually UTC | reset by re-encoding and by many editors |
| `com.apple.quicktime.location.ISO6709` | iPhone location | only in original files |
| `com.apple.quicktime.model`, `...software` | device and iOS version | |
| `encoder`, `handler_name` | the tool that wrote the file (Lavf = ffmpeg, "Core Media" = Apple) | ffmpeg in the chain means it was processed |

## Office files (`docProps/core.xml`, `app.xml`; ODF `meta.xml`)

| Field | Tells you | Note |
|---|---|---|
| `creator`, `lastModifiedBy` | user names of the accounts that made and last saved it | set from the program's user settings |
| `created`, `modified` | dates (UTC) | copied across "Save as"; templates carry old dates |
| `Application`, `AppVersion`, `Template` | the program and template | converters (pandoc) copy template values: a hint only |
| `TotalTime`, `Revision` | editing minutes, number of saves | |
| `w:rsid*` in document.xml | Word editing-session ids | shared ids link documents edited in the same sessions |
| embedded images (`word/media/`) | keep their own EXIF | unzip and run `meta` on them |

## PDF

| Field | Tells you | Note |
|---|---|---|
| Info `Author`, `Creator`, `Producer` | user, authoring app, PDF library | Producer "Microsoft: Print To PDF", scanners, etc. |
| `CreationDate`, `ModDate` (with offset) | time and time zone of the producing machine | |
| `%%EOF` count / incremental updates | how often it was appended to | older versions may sit inside: truncate after each %%EOF |
| `/Annot /Redact` | redactions marked | marked is not applied: compare text layer with rendering |
| signatures | who signed, whether the file changed after | check in a PDF viewer that validates signatures |
