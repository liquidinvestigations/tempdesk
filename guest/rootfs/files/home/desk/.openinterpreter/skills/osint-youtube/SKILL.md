---
name: osint-youtube
description: Use when the task involves YouTube: search videos, get a video's metadata or upload date, get or search a transcript/subtitles/captions, list a channel's uploads, find where something is said in a video, or download/verify a YouTube video. Works when yt-dlp says "Sign in to confirm you're not a bot".
---

# YouTube research

Search YouTube, read video and channel metadata, and get timestamped transcripts, from this desk.
Checked against the live services on 2026-12-19.

## Read this first

- **yt-dlp and youtube-transcript-api may be blocked.** They use YouTube's player API, which answered "Sign
  in to confirm you're not a bot" from the server's shared IP (normal desks). Browser cookies from the
  desk's fresh Brave profile do not help. Public Invidious/Piped instances were dead when tested. From a
  private desk (Tor) on 2026-12-19, yt-dlp metadata and subtitles worked: if you need the video file, try
  the preinstalled `yt-dlp`; if it is bot-gated, fall back to `yt.py`.
- **What works:** the normal web pages, and the transcript endpoint behind the "Show transcript" button
  (`youtubei/v1/get_panel`). `yt.py` uses only those. No cookies, no account, no API key.
- Do not spend time on yt-dlp player clients, cookies or proxies. Use `yt.py` first.

## Quick start

```bash
YT=/home/desk/.openinterpreter/skills/osint-youtube/scripts/yt.py
python3 -I $YT search "greek surveillance scandal" --limit 10     # about 20 results max
python3 -I $YT video https://www.youtube.com/watch?v=VIDEO_ID      # metadata, dates, keywords
python3 -I $YT transcript VIDEO_ID --format txt                    # or json (default), srt
python3 -I $YT grep VIDEO_ID "predator"                            # matching lines + youtu.be/ID?t=SEC links
python3 -I $YT channel @handle --limit 30                          # or UC... channel id, or channel URL
```

All output is JSON (except `transcript --format txt|srt`). Every record has a `source_url`; the output has
`retrieved_at` (UTC). Save what you use under `/home/desk/Desktop/`, for example
`python3 -I $YT transcript ID > /home/desk/Desktop/ID.transcript.json`.

Many videos: loop in the shell and pause 2-3 s between videos so YouTube does not rate-limit the IP.

## Sources

| Source | Gives | Key | Touches target? | Over Tor |
|---|---|---|---|---|
| `youtube.com/results` page | search results (title, id, channel, duration, views, age) | no | no (YouTube only) | yes (tested) |
| `youtube.com/watch` page | title, channel + id, publish/upload date with time zone, duration, views, likes, category, keywords, description, caption languages | no | no | yes (tested) |
| `youtubei/v1/get_panel` | the transcript (default track) with timestamps | no | no | yes (tested) |
| `youtube.com/@handle/videos` | channel id, description, newest ~30 uploads | no | no | usually |
| `youtube.com/feeds/videos.xml?channel_id=UC...` | newest 15 uploads with exact publish times (Atom) | no | no | yes |
| `i.ytimg.com/vi/ID/maxresdefault.jpg` (or `hqdefault.jpg`) | the thumbnail | no | no | yes |

The channel feed is read with the osint-news skill:
`python3 -I /home/desk/.openinterpreter/skills/osint-news/scripts/news.py rss "https://www.youtube.com/feeds/videos.xml?channel_id=UC..."`.

## Downloading the video itself (yt-dlp)

Only when you need the file (frames, audio, archiving). It works only if the player API is not gated for
this IP; try once, and if it says "Sign in to confirm you're not a bot", stop and tell the person.

```bash
yt-dlp --write-info-json --write-thumbnail -o "/home/desk/Desktop/<case>/sources/%(id)s.%(ext)s" "https://youtu.be/VIDEO_ID"
yt-dlp --skip-download --write-auto-subs --sub-langs en -o "/home/desk/Desktop/<case>/sources/%(id)s" "https://youtu.be/VIDEO_ID"
```

yt-dlp is preinstalled and breaks when YouTube changes. If a preinstalled tool fails because the site changed, install the current version: `python3 -I /home/desk/.openinterpreter/skills/osint-tools/scripts/get.py install NAME`, then call `~/.local/bin/NAME`.

Then extract frames for verification with ffmpeg (installed), for example one frame every 2 seconds:
`ffmpeg -i VIDEO.mp4 -vf fps=1/2 /home/desk/Desktop/frames/%04d.jpg`. Reverse image search and frame
analysis: see the osint-media-forensics skill.

## Pitfalls

- **Upload date is not event date.** `publish_date` is when the video went up. Footage is often re-uploaded
  years later. Look for the earliest copy (search the title, key phrases and the thumbnail) and check the
  content itself (weather, signs, events).
- **"published" in search and channel lists is relative** ("4d ago", "3y ago"). Use `video` for the exact
  date. Dates carry YouTube's time zone offset (Pacific); convert before comparing.
- **Auto-generated transcripts make mistakes**, especially names, numbers and non-English speech. Before
  quoting, open `https://youtu.be/ID?t=SECONDS` and listen. Say "auto-generated transcript" when citing.
- The transcript endpoint returns the default track only (usually the original language). `video` lists the
  other caption languages in `caption_tracks` when the player is not gated; when gated, that list is empty
  even if a transcript exists - try `transcript` anyway.
- `search` returns the first page (about 20 videos); Shorts and playlists are skipped. Rephrase the query for
  more, or add words like the channel name, place or year.
- `channel` returns the newest ~30 uploads only. For older ones use `search` with the channel name.
- Views and likes change; record `retrieved_at` with them.
- If a command says the page had no data: the video is removed or private, or YouTube showed a consent or
  bot page. Wait a minute and retry once; then try in Firefox with computer use to see what the page shows.
- Keep long jobs alive with `setsid nohup ... > /home/desk/Desktop/job.log 2>&1 &`. The runtime refuses
  `rm -rf`; delete files one by one if needed.

## Finding hidden endpoints (how get_panel was found)

When a page shows data that no tool can fetch, capture what the browser requests: start a second Brave
with `--remote-debugging-port=9222 --user-data-dir=/tmp/brave-cdp` (detached with `setsid`), drive it, log
network requests, then replay the request with plain HTTP. Bodies may be gzip-compressed. Stop that Brave
with `pkill -f "[u]ser-data-dir=/tmp/brave-cdp"` (the brackets stop pkill matching its own shell).

## Cite

Cite the video as: channel, title, `https://www.youtube.com/watch?v=ID`, publish date, and the timestamp
link (`https://youtu.be/ID?t=SECONDS`) for quotes, plus the date you retrieved it. Archive important videos
(see the osint-archives skill if present) because uploads get deleted.

## Examples

- `/home/desk/.openinterpreter/skills/osint-youtube/examples/news-clip-transcript.md`: find a broadcast clip on a case, date it, quote the transcript with ?t= links (ids starting with '-')
- `/home/desk/.openinterpreter/skills/osint-youtube/examples/channel-uploads.md`: a channel's newest uploads with exact UTC times from its Atom feed
