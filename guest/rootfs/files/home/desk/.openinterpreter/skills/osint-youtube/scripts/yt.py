#!/usr/bin/env python3
"""YouTube search, video metadata, channel uploads and transcripts without the player API.

Why: yt-dlp and youtube-transcript-api use YouTube's player API, which answers "Sign in to confirm you're
not a bot" from shared or Tor IPs. The public web pages and the transcript panel endpoint behind the
"Show transcript" button usually still work with plain HTTP and no cookies. This script uses only those.

Endpoints (all https://www.youtube.com):
  /results?search_query=Q          search, parsed from the embedded ytInitialData JSON
  /watch?v=ID                      metadata from ytInitialPlayerResponse (microformat, videoDetails) and
                                   ytInitialData; also the INNERTUBE_CONTEXT and transcript panel params
  /youtubei/v1/get_panel           POST {context, panelId: "PAmodern_transcript_view", params} -> transcript
  /@handle/videos, /channel/ID/videos   first page of a channel's uploads (about 30)

Standard library only. Output is JSON on stdout (except transcript --format txt|srt). Errors go to stderr,
exit code 1.
"""
import argparse
import datetime
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BASE = "https://www.youtube.com"
PANEL_ID = "PAmodern_transcript_view"
TIMEOUT = 60
# SOCS/CONSENT cookies: meant to avoid the EU cookie-consent interstitial; redirects are followed anyway.
HEADERS = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9", "Cookie": "SOCS=CAI; CONSENT=PENDING+987"}


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def http(url, data=None, headers=None):
    h = dict(HEADERS)
    h.update(headers or {})
    for attempt in range(4):
        req = urllib.request.Request(url, data=data, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"HTTP {e.code} from {url}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"network error for {url}: {e}") from None


def embedded_json(html, marker):
    i = html.find(marker)
    if i < 0:
        return None
    start = html.find("{", i)
    try:
        return json.JSONDecoder().raw_decode(html[start:])[0]
    except ValueError:
        return None


def walk(obj, key, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                out.append(v)
            walk(v, key, out)
    elif isinstance(obj, list):
        for x in obj:
            walk(x, key, out)
    return out


def text(node):
    if not node:
        return None
    if isinstance(node, str):
        return node
    if "simpleText" in node:
        return node["simpleText"]
    if "runs" in node:
        return "".join(r.get("text", "") for r in node["runs"])
    if "content" in node:
        return node["content"]
    return None


def clock_to_seconds(value):
    if not value or ":" not in str(value):
        return None
    try:
        s = 0
        for part in str(value).split(":"):
            s = s * 60 + int(part)
        return s
    except ValueError:
        return None


def video_id(arg):
    arg = arg.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", arg):
        return arg
    m = re.search(r"(?:v=|youtu\.be/|/shorts/|/embed/|/live/)([A-Za-z0-9_-]{11})", arg)
    if not m:
        fail(f"not a YouTube video id or URL: {arg}")
    return m.group(1)


# ------------------------------------------------------------------ list parsing (search + channel)
def parse_video_renderer(v):
    vid = v.get("videoId")
    owner = (v.get("ownerText") or v.get("longBylineText") or {}).get("runs") or [{}]
    be = owner[0].get("navigationEndpoint", {}).get("browseEndpoint", {})
    return {
        "video_id": vid,
        "title": text(v.get("title")),
        "channel": owner[0].get("text"),
        "channel_id": be.get("browseId"),
        "duration": text(v.get("lengthText")),
        "duration_seconds": clock_to_seconds(text(v.get("lengthText"))),
        "views": text(v.get("viewCountText")),
        "published": text(v.get("publishedTimeText")),
        "snippet": text((v.get("detailedMetadataSnippets") or [{}])[0].get("snippetText"))
                   or text(v.get("descriptionSnippet")),
        "source_url": f"{BASE}/watch?v={vid}",
    }


def parse_lockup(x, channel=None, channel_id=None):
    if x.get("contentType") != "LOCKUP_CONTENT_TYPE_VIDEO":
        return None
    vid = x.get("contentId")
    md = x.get("metadata", {}).get("lockupMetadataViewModel", {})
    parts = []
    for row in walk(md, "metadataParts", []):
        for p in row:
            t = text(p.get("text"))
            if t:
                parts.append(t)
    badges = [b.get("text") for b in walk(x, "thumbnailBadgeViewModel", []) if b.get("text")]
    duration = next((b for b in badges if re.fullmatch(r"\d+(:\d\d)+", b)), None)
    views = next((p for p in parts if "view" in p.lower() or re.fullmatch(r"[\d.,]+[KMB]?", p)), None)
    published = next((p for p in parts if "ago" in p or "Streamed" in p or "Premiered" in p), None)
    return {
        "video_id": vid,
        "title": text(md.get("title")),
        "channel": channel,
        "channel_id": channel_id,
        "duration": duration,
        "duration_seconds": clock_to_seconds(duration),
        "views": views,
        "published": published,
        "source_url": f"{BASE}/watch?v={vid}",
    }


def cmd_search(a):
    url = f"{BASE}/results?search_query={urllib.parse.quote_plus(a.query)}"
    data = embedded_json(http(url), "var ytInitialData =")
    if not data:
        fail("search page had no ytInitialData (blocked or consent page?)")
    out, seen = [], set()
    for v in walk(data, "videoRenderer", []):
        r = parse_video_renderer(v)
        if r["video_id"] and r["video_id"] not in seen:
            seen.add(r["video_id"])
            out.append(r)
    for x in walk(data, "lockupViewModel", []):
        r = parse_lockup(x)
        if r and r["video_id"] not in seen:
            seen.add(r["video_id"])
            out.append(r)
    emit({"query": a.query, "search_url": url, "retrieved_at": now(), "results": out[: a.limit]})


def cmd_channel(a):
    arg = a.channel.strip()
    if arg.startswith("http"):
        path = urllib.parse.urlparse(arg).path.rstrip("/")
        path = re.sub(r"/(videos|featured|streams|shorts)$", "", path)
    elif arg.startswith("@"):
        path = "/" + arg
    elif re.fullmatch(r"UC[A-Za-z0-9_-]{22}", arg):
        path = "/channel/" + arg
    else:
        path = "/@" + arg
    url = f"{BASE}{path}/videos"
    data = embedded_json(http(url), "var ytInitialData =")
    if not data:
        fail("channel page had no ytInitialData")
    meta = (walk(data, "channelMetadataRenderer", []) or [{}])[0]
    name, cid = meta.get("title"), meta.get("externalId")
    vids = []
    for x in walk(data, "lockupViewModel", []):
        r = parse_lockup(x, name, cid)
        if r:
            vids.append(r)
    for v in walk(data, "videoRenderer", []) + walk(data, "gridVideoRenderer", []):
        r = parse_video_renderer(v)
        r["channel"], r["channel_id"] = name, cid
        vids.append(r)
    emit({
        "channel": name, "channel_id": cid,
        "handle_url": meta.get("vanityChannelUrl"), "channel_url": meta.get("channelUrl"),
        "description": meta.get("description"),
        "source_url": url, "retrieved_at": now(),
        "note": "first page of uploads only (newest first, about 30)",
        "videos": vids[: a.limit],
    })


# ------------------------------------------------------------------ watch page
def watch_page(vid):
    url = f"{BASE}/watch?v={vid}"
    return url, http(url)


def cmd_video(a):
    vid = video_id(a.video)
    url, html = watch_page(vid)
    pr = embedded_json(html, "var ytInitialPlayerResponse =") or {}
    init = embedded_json(html, "var ytInitialData =") or {}
    vd = pr.get("videoDetails", {})
    mf = pr.get("microformat", {}).get("playerMicroformatRenderer", {})
    tracks = pr.get("captions", {}).get("playerCaptionsTracklistRenderer", {}).get("captionTracks", [])
    primary = (walk(init, "videoPrimaryInfoRenderer", []) or [{}])[0]
    secondary = (walk(init, "videoSecondaryInfoRenderer", []) or [{}])[0]
    owner = secondary.get("owner", {}).get("videoOwnerRenderer", {})
    desc = mf.get("description", {}).get("simpleText") or vd.get("shortDescription") \
        or text(secondary.get("attributedDescription"))
    if not (vd or mf or primary):
        fail("watch page had no video data (removed, private, or blocked)")
    emit({
        "video_id": vid,
        "title": vd.get("title") or text(mf.get("title")) or text(primary.get("title")),
        "channel": vd.get("author") or mf.get("ownerChannelName") or text(owner.get("title")),
        "channel_id": vd.get("channelId") or mf.get("externalChannelId"),
        "channel_url": mf.get("ownerProfileUrl"),
        "publish_date": mf.get("publishDate"),
        "upload_date": mf.get("uploadDate"),
        "date_text": text(primary.get("dateText")),
        "duration_seconds": int(vd.get("lengthSeconds") or mf.get("lengthSeconds") or 0) or None,
        "views": vd.get("viewCount") or mf.get("viewCount"),
        "likes": mf.get("likeCount"),
        "category": mf.get("category"),
        "is_live_content": vd.get("isLiveContent"),
        "live_broadcast": mf.get("liveBroadcastDetails"),
        "is_unlisted": mf.get("isUnlisted"),
        "available_countries_count": len(mf.get("availableCountries") or []) or None,
        "keywords": vd.get("keywords"),
        "description": desc,
        "playability": pr.get("playabilityStatus", {}).get("status"),
        "playability_reason": pr.get("playabilityStatus", {}).get("reason"),
        "caption_tracks": [{"language": t.get("languageCode"), "name": text(t.get("name")),
                            "auto_generated": t.get("kind") == "asr"} for t in tracks],
        "transcript_panel_available": PANEL_ID in html,
        "thumbnail": f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg",
        "source_url": url,
        "retrieved_at": now(),
    })


def fetch_transcript(vid):
    url, html = watch_page(vid)
    ctx = embedded_json(html, '"INNERTUBE_CONTEXT":')
    i = html.find(PANEL_ID)
    m = re.search(r'"params":\s*"([^"]+)"', html[i:i + 800]) if i >= 0 else None
    if not ctx or not m:
        raise RuntimeError("no transcript for this video (no captions, or the watch page was blocked)")
    pr = embedded_json(html, "var ytInitialPlayerResponse =") or {}
    tracks = pr.get("captions", {}).get("playerCaptionsTracklistRenderer", {}).get("captionTracks", [])
    client = ctx.get("client", {})
    body = json.dumps({"context": ctx, "panelId": PANEL_ID, "params": m.group(1)}).encode()
    resp = http(f"{BASE}/youtubei/v1/get_panel?prettyPrint=false", data=body, headers={
        "Content-Type": "application/json", "Origin": BASE, "Referer": url,
        "X-Goog-Visitor-Id": client.get("visitorData", ""),
        "X-Youtube-Client-Name": "1", "X-Youtube-Client-Version": client.get("clientVersion", ""),
    })
    data = json.loads(resp)
    cues = []
    for item in walk(data, "macroMarkersPanelItemViewModel", []):
        start = (walk(item.get("onTap", {}), "watchEndpoint", []) or [{}])[0].get("startTimeSeconds")
        for seg in walk(item, "transcriptSegmentViewModel", []):
            t = (seg.get("simpleText") or "").strip()
            if not t:
                continue
            s = float(start) if start is not None else float(clock_to_seconds(seg.get("timestamp")) or 0)
            cues.append({"start": round(s, 2), "timestamp": seg.get("timestamp"), "text": t,
                         "source_url": f"https://youtu.be/{vid}?t={int(s)}"})
    if not cues:  # older layout: segments without the macro-marker wrapper
        for seg in walk(data, "transcriptSegmentViewModel", []):
            t = (seg.get("simpleText") or "").strip()
            s = clock_to_seconds(seg.get("timestamp")) or 0
            if t:
                cues.append({"start": s, "timestamp": seg.get("timestamp"), "text": t,
                             "source_url": f"https://youtu.be/{vid}?t={s}"})
    if not cues:
        raise RuntimeError("transcript panel returned no segments")
    title = (pr.get("videoDetails") or {}).get("title")
    return {"video_id": vid, "title": title, "source_url": url, "retrieved_at": now(),
            "caption_languages": [t.get("languageCode") for t in tracks],
            "language_note": "the panel returns the default track; usually the original language, "
                             "auto-generated (ASR) when no manual captions exist",
            "cues": cues}


def srt_time(s):
    ms = int(round(s * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    sec, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"


def cmd_transcript(a):
    try:
        t = fetch_transcript(video_id(a.video))
    except RuntimeError as e:
        fail(str(e))
    if a.format == "json":
        emit(t)
    elif a.format == "txt":
        print(f"# {t['title']}\n# {t['source_url']}  retrieved {t['retrieved_at']}")
        for c in t["cues"]:
            print(f"[{c['timestamp']}] {c['text']}")
    else:
        cues = t["cues"]
        for n, c in enumerate(cues, 1):
            end = cues[n]["start"] if n < len(cues) else c["start"] + 5
            print(f"{n}\n{srt_time(c['start'])} --> {srt_time(end)}\n{c['text']}\n")


def cmd_grep(a):
    try:
        t = fetch_transcript(video_id(a.video))
    except RuntimeError as e:
        fail(str(e))
    rx = re.compile(re.escape(a.term), re.I)
    cues = t["cues"]
    hits = []
    for i, c in enumerate(cues):
        if rx.search(c["text"]):
            ctx = " ".join(x["text"] for x in cues[max(0, i - a.context): i + a.context + 1])
            hits.append({"timestamp": c["timestamp"], "start": c["start"], "text": c["text"],
                         "context": ctx, "source_url": c["source_url"]})
    emit({"video_id": t["video_id"], "title": t["title"], "term": a.term, "matches": len(hits),
          "source_url": t["source_url"], "retrieved_at": t["retrieved_at"], "hits": hits})


def emit(obj):
    print(json.dumps(obj, indent=1, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search", help="search videos (first results page, about 20)")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(fn=cmd_search)
    s = sub.add_parser("video", help="metadata of one video")
    s.add_argument("video", help="video id or URL")
    s.set_defaults(fn=cmd_video)
    s = sub.add_parser("transcript", help="timestamped transcript")
    s.add_argument("video", help="video id or URL")
    s.add_argument("--format", choices=["json", "txt", "srt"], default="json")
    s.set_defaults(fn=cmd_transcript)
    s = sub.add_parser("channel", help="recent uploads of a channel (@handle, UC... id, or URL)")
    s.add_argument("channel")
    s.add_argument("--limit", type=int, default=30)
    s.set_defaults(fn=cmd_channel)
    s = sub.add_parser("grep", help="transcript lines containing TERM, with timestamped links")
    s.add_argument("video", help="video id or URL")
    s.add_argument("term")
    s.add_argument("--context", type=int, default=1, help="neighbouring lines to include (default 1)")
    s.set_defaults(fn=cmd_grep)
    # Video ids can start with "-" (e.g. -E53Zm2WA74), which argparse would read as an option: pass them as URLs.
    argv = ["https://youtu.be/" + x if re.fullmatch(r"-[A-Za-z0-9_-]{10}", x) else x for x in sys.argv[1:]]
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except RuntimeError as e:
        fail(str(e))


if __name__ == "__main__":
    main()
