# Example: yt-dlp stopped working. Recognise it, update it, check it

Run on 2026-12-19. The failing run used an old yt-dlp release (2024.03.10) to show what an out-of-date
copy looks like against today's YouTube; the update used `get.py`. Outputs are real, trimmed.

## Question

The person wants the title and upload date of a YouTube video, and `yt-dlp` fails.

## Plan

1. Read the error: is it the tool (out of date) or access (bot check, private video, Tor block)?
2. If it is the tool: install the current release with `get.py` into the agent's home.
3. Run the same command with the new copy. Do not update tools that work.

## The failure

```bash
yt-dlp --version            # the old copy printed 2024.03.10
yt-dlp --skip-download --print "%(title)s|%(upload_date)s" "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
```

```
WARNING: [youtube] HTTP Error 400: Bad Request. Retrying (3/3)...
WARNING: [youtube] YouTube said: ERROR - Precondition check failed.
WARNING: [youtube] dQw4w9WgXcQ: Signature extraction failed: Some formats may be missing
WARNING: Only images are available for download. use --list-formats to see them
ERROR: [youtube] dQw4w9WgXcQ: Requested format is not available. Use --list-formats for a list of available formats
```

How to read it:

| Message | Means | Do |
|---|---|---|
| "Precondition check failed", "Signature extraction failed", "Unable to extract", "nsig extraction failed" | the site changed; this yt-dlp is out of date | update (below) |
| "Sign in to confirm you're not a bot" | the address is bot-gated | not a tool problem: use `osint-youtube/scripts/yt.py` for metadata and transcripts |
| "Private video", "Video unavailable", "This video has been removed" | access or removal | record it; look for archived copies (osint-archives) |
| HTTP 403 on every request over Tor | the exit is blocked | wait ~10 minutes and retry, see osint-tor |

## The update

```bash
G=/home/desk/.openinterpreter/skills/osint-tools/scripts/get.py
python3 -I $G install yt-dlp
~/.local/bin/yt-dlp --version
~/.local/bin/yt-dlp --skip-download --print "%(title)s|%(upload_date)s" "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
python3 -I $G list
```

```
{"bin_dir": "/home/desk/.openinterpreter/home/.local/bin",
 "results": [{"name": "yt-dlp", "version": ["2026.12.12"], "source_url": "https://pypi.org/project/yt-dlp/",
   "installed": {"yt-dlp": "/home/desk/.openinterpreter/home/.local/bin/yt-dlp"},
   "note": "uv cache cleaned (it is RAM on a desk)"}]}

2026.12.12
WARNING: [youtube] dQw4w9WgXcQ: Signature solving failed: Some (or all) formats may be missing. Ensure you
have a supported JavaScript runtime ...
Rick Astley - Never Gonna Give You Up (Official Video) (4K Remaster)|20091025

list -> {"name": "yt-dlp", "preinstalled": "/usr/local/bin/yt-dlp",
         "home_copy": "/home/desk/.openinterpreter/home/.local/bin/yt-dlp"}
```

The install took about 3 seconds and 54 MB (uv included).

## Interpretation

- The new copy returns the metadata: the old one was out of date.
- The remaining warning is about video formats: current YouTube needs a JavaScript runtime for some
  downloads, which the desk does not have. Metadata, thumbnails and subtitles work without it. If the
  person needs the video file and no format downloads, say so, and use the subtitles/transcript and
  thumbnails instead.
- From now on call `~/.local/bin/yt-dlp` (absolute path) in this desk. The preinstalled copy in
  `/usr/local/bin` stays as it is; the next desk starts with the image's version again.

## notes.md

```
- /usr/local/bin/yt-dlp (version from `yt-dlp --version`) failed with "Precondition check failed";
  installed current yt-dlp with get.py (2026.12.12 from PyPI) into ~/.local/bin; metadata OK.
  Format warning: no JS runtime on the desk.
```

## Pitfalls

- Do not "fix" access errors by updating: a bot check or a Tor block looks different (table above).
- `pip install yt-dlp` into a random venv also works, but `get.py` keeps one known place and cleans the
  cache, which is RAM on a desk.
