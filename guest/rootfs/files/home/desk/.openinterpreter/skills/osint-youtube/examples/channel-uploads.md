# Example: list a channel's recent uploads with exact times

Run on 2026-12-19. Outputs are real, trimmed.

## Question

"What did the BBC News YouTube channel publish today, with exact publication times?"

## Plan

1. `yt.py channel` resolves the @handle to the channel id and lists the newest uploads (relative ages only).
2. The channel's Atom feed gives the newest 15 uploads with exact UTC times, including Shorts.

## Commands

```bash
Y=/home/desk/.openinterpreter/skills/osint-youtube/scripts/yt.py
N=/home/desk/.openinterpreter/skills/osint-news/scripts/news.py
python3 -I $Y channel @BBCNews --limit 3 > $OSINT_CASE/sources/bbcnews-channel.json
python3 -I $N rss "https://www.youtube.com/feeds/videos.xml?channel_id=UC16niRr50-MSBwiO3YDb3RA" --max 15 \
  > $OSINT_CASE/sources/bbcnews-feed.json
```

## Output (trimmed)

`channel`:

```
"channel": "BBC News", "channel_id": "UC16niRr50-MSBwiO3YDb3RA"
CCBWpF-QpJI  1h ago   Judge suspends legendary explorer's wife's power of attorney
xFG7gZWL8tA  2h ago   Spies, hacks and existential threats: A year of AI chaos
ZBSjuW46_Ic  13h ago  Why Donald Trump wants to scrap Daylight Saving Time
```

`rss` on the channel feed:

```json
{"feed": "BBC News", "count": 15}
{"title": "Can the avengers assemble more UK jobs in film industry? #BBCNews",
 "published": "2026-12-19T13:25:45+00:00", "source_url": "https://www.youtube.com/shorts/PBVCzJxYmW4"}
{"title": "Judge suspends legendary explorer's wife's power of attorney | BBC News",
 "published": "2026-12-19T13:00:18+00:00", "source_url": "https://www.youtube.com/watch?v=CCBWpF-QpJI"}
{"title": "Spies, hacks and existential threats: A year of AI chaos | BBC News",
 "published": "2026-12-19T12:00:23+00:00", "source_url": "https://www.youtube.com/watch?v=xFG7gZWL8tA"}
```

## Interpretation

- The feed gives exact times (13:00:18 UTC) where the channel page says "1h ago". Use the feed time, or
  `yt.py video ID` for one video.
- The feed includes Shorts (`/shorts/` URLs); `channel` skips them. Use both if Shorts matter.
- Neither shows deleted or private videos. For removed uploads, look up the watch URL in the Wayback Machine
  (osint-archives).

## notes.md / report.md

```
notes: 2026-12-19 14:51 UTC BBC News channel UC16niRr50-MSBwiO3YDb3RA, 15 newest uploads saved (feed).
report: BBC News published "Judge suspends ..." on YouTube at 13:00 UTC on 19 December 2026
  (https://www.youtube.com/watch?v=CCBWpF-QpJI, channel feed retrieved 2026-12-19).
```

## Pitfalls

- The feed holds only 15 items and `channel` about 30. For a longer history, re-run regularly and keep the
  saved files, or use `yt-dlp --flat-playlist -J "https://www.youtube.com/@BBCNews/videos"` (preinstalled).
- A handle can change; the `UC...` channel id does not. Record the id.
