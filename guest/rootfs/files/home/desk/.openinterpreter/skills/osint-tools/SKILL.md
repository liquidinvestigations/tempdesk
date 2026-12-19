---
name: osint-tools
description: "Use when a task needs exiftool (metadata), c2patool (Content Credentials), yt-dlp (video/subtitle download), subfinder (subdomains), maigret or sherlock (username search), trafilatura (article text) or uv, or when one of them fails because it is out of date and needs a fresh download."
---

# Preinstalled research tools, and updating them

These are in the image, on the PATH (`/usr/local/bin`), pinned and checksum-verified at build time:

| Tool | Use | Touches target? | Example |
|---|---|---|---|
| `exiftool` 13.69 | every metadata field of photos, video, PDF, Office files | no | `exiftool -a -G1 -s FILE`; thumbnail: `exiftool -b -ThumbnailImage FILE > thumb.jpg` |
| `c2patool` 0.27.23 | Content Credentials (C2PA): who made/edited the file, with which tool, signed by whom | no | `c2patool FILE`; "No claim found" = none (normal, proves nothing) |
| `yt-dlp` 2026.12.12 | video, audio, thumbnails, subtitles, metadata from YouTube and ~1800 sites | the platform | `yt-dlp -J URL` (metadata); `--skip-download --write-auto-subs --sub-langs en` |
| `subfinder` 2.17.0 | subdomains from passive sources | no | `subfinder -silent -d example.org` (check results with `net.py dns`) |
| `maigret` 0.6.7 | accounts with a username on ~3000 sites | **yes**: queries each site | `maigret USER --top-sites 200 --timeout 30 --no-progressbar` |
| `sherlock` 0.16.2 | the same, ~400 sites | **yes** | `sherlock USER --timeout 30 --print-found` |
| `trafilatura` 2.4.0 | clean article text, author, date from a news page | the site | `trafilatura -u URL --json` |
| `deno` 2.9.9 | JavaScript runtime; yt-dlp uses it to solve YouTube's script challenges | n/a | used by yt-dlp automatically |
| `uv` / `uvx` 0.14.0 | Python tools and packages | n/a | `uvx PKG ...`, or a venv (below) |
| `mcp-server-fetch` | the agent's `fetch` MCP tool (page as markdown) | the site | used through MCP, not by hand |

## When a tool fails

Most keep working for months. Tools that scrape platforms (yt-dlp first, then maigret and sherlock) break
when the sites change: errors like "Unable to extract", "HTTP Error 400/403" on every video, "Sign in to
confirm" or sites all reported as errors. Then install the current release into your home and use that copy:

```bash
G=/home/desk/.openinterpreter/skills/osint-tools/scripts/get.py
python3 -I $G install yt-dlp          # or: exiftool c2patool subfinder maigret sherlock trafilatura uv
~/.local/bin/yt-dlp --version         # the new copy; the preinstalled one stays in /usr/local/bin
python3 -I $G clean                   # drop uv's download cache (RAM)
```

`get.py` downloads from the official source and checks the checksum first (GitHub's sha256 digest,
exiftool.org's checksums file, PyPI hashes through uv). Do not update tools that work: it costs time and RAM.

## Python packages for your own scripts

Make a virtual environment inside the task folder, never globally:

```bash
cd /home/desk/Desktop/<task> && python3 -m venv .venv && .venv/bin/pip install requests beautifulsoup4
.venv/bin/python script.py
```

(`uv venv .venv && uv pip install --python .venv/bin/python PKG` is faster.) Use well-known packages
with a real project behind them, and write the list into `requirements.txt` in the folder.

## Rules

- **Prefer the skill scripts** (standard library, tested) when one does the job.
- **RAM.** Everything you install or download is RAM on the desk (about 5 GiB). Clean caches; do not
  install big frameworks (torch, browsers) without need.
- **Only official sources.** No random mirrors, paste sites or unknown install scripts. Tell the person
  what you installed and from where, and note tool versions in `notes.md`.
- **Noisy tools** (maigret, sherlock) send requests to many sites. Fine for public figures and organisations;
  think twice for private people; report hits as unverified leads.

Tested: every tool was installed with `get.py` and run from a private (Tor-only) desk on 2026-12-19.

## Examples

- `/home/desk/.openinterpreter/skills/osint-tools/examples/yt-dlp-broken-update.md`: tell an out-of-date yt-dlp from a bot check, update it with get.py, check the result.
