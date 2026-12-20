---
name: osint-social-media
description: Use when researching people, accounts, posts or channels on social media - Bluesky, Mastodon/fediverse, Reddit, Hacker News, GitHub, Telegram, X/Twitter, Facebook, Instagram, LinkedIn, TikTok, Threads, VK - profiles, post history, handle history, username search, archived or deleted posts.
---

# Social media OSINT

Public, logged-out collection. Checked against the live services on 2026-12-19.

Script: `python3 -I /home/desk/.openinterpreter/skills/osint-social-media/scripts/social.py <subcommand> ...`
Every subcommand prints JSON with `retrieved_at` and a `source_url` per record. Save it:
`... > /home/desk/Desktop/<case>/social/<platform>-<name>-$(date -u +%Y%m%dT%H%MZ).json`

## Rules (always)

- Never log in to anything with the person's accounts yourself. Never follow, like, reply, DM, join a
  group, or accept a request. Never create accounts.
- Logged-in viewing can notify the subject: LinkedIn shows "who viewed your profile"; Facebook/Instagram
  stories show viewers; Telegram groups show members. Prefer the logged-out methods below.
- Only collect what the investigation needs. Do not publish private details of bystanders.

## Quick start

```bash
S="python3 -I /home/desk/.openinterpreter/skills/osint-social-media/scripts/social.py"
$S bsky-profile someone.bsky.social          # profile, counts, createdAt, DID
$S bsky-posts someone.bsky.social --limit 100 # posts (page with --cursor)
$S bsky-search "exact phrase" --since 2026-01-01T00:00:00Z --sort latest
$S bsky-history someone.bsky.social           # every handle and server the account ever used
$S masto-profile user@instance.social         # profile, verified links (fields), created_at
$S masto-posts user@instance.social --limit 40 --no-boosts   # page with --max-id
$S reddit-user someuser [--comments] [--after 2025-01-01 --before 2026-01-01]
$S reddit-search "phrase" --subreddit greece [--comments]
$S hn-search "phrase" [--author user] [--by-date]
$S hn-user someuser
$S github-user someuser                       # profile, repos, events, commit author names+emails
$S telegram channelname                       # last 20 posts; then --before <number> for older
$S x-post https://x.com/user/status/123       # one X post: text, author, date
```

## Sources

| Source | Gives | Key | Touches target? | Tor |
|---|---|---|---|---|
| Bluesky AppView `api.bsky.app` | profiles, posts, full-text search | no | no | usually works |
| `plc.directory` audit log | handle + server history of a Bluesky DID | no | no | usually works |
| Mastodon instance API | profile, posts (on the account's own instance) | no | the instance admin sees requests | some instances block Tor |
| Arctic Shift (Reddit archive) | Reddit posts/comments incl. many deleted ones | no | no | unknown |
| HN Algolia + Firebase | HN stories, comments, users | no | no | works |
| GitHub API | profile, repos, events, commit emails | optional `GITHUB_TOKEN` (60 req/h without) | no | often rate limited |
| `t.me/s/<channel>` | public channel posts, views, forwards, links | no | no | usually works |
| `publish.twitter.com/oembed` | one X post's text, author, date | no | no | unknown |

reddit.com itself answers 403 to scripts without OAuth: use `reddit-user`/`reddit-search` (archive, can lag
days) and view live threads in Firefox. PullPush (`api.pullpush.io`) is a second Reddit archive if Arctic
Shift is down.

## Closed platforms: what works

Tested 2026-12-19 from a server IP, logged out. "Browser" = open in Firefox with computer use, logged out.

- **X/Twitter**: `x-post URL` works for single posts (also deleted-post check: a 404 means deleted,
  protected or suspended). Profiles and timelines need login; Nitter instances are mostly dead. Use
  archives (osint-archives: Wayback has many `x.com/<user>` and `/status/` captures), and search engines
  (`site:x.com "<name>"`) in the browser. The official API is paid.
- **Facebook**: pages and profiles return a login wall or HTTP 400 to scripts. Browser, logged out, shows
  public Pages and some public posts. Facebook/Instagram oEmbed needs a Meta app token. Use archives.
- **Instagram**: profile pages and API paths need login for scripts. Browser shows a few posts before the
  login wall. Use archives and search engines (`site:instagram.com "<name>"`).
- **Threads**: `threads.net/@user` answered 200 to a logged-out fetch; open it in the browser, read the posts there and archive them.
- **LinkedIn**: public company pages (`linkedin.com/company/<slug>`) load logged out and contain
  `application/ld+json` with name, address, size. Personal profiles mostly hit the authwall; use search
  engines (`site:linkedin.com/in "<name>" "<employer>"`). If the person chooses to log in with their own
  account, tell them first to set Settings > Visibility > Profile viewing options to Private mode, or the
  subject sees the visit.
- **TikTok**: oEmbed returns only a player iframe (no caption/author): not useful. Open the video or
  profile in the browser and read caption, date, counts from the page. To keep a copy, use yt-dlp
  (osint-youtube / video skills) if it is available.
- **VK**: the API needs an access token; public pages (`vk.com/<name>`) partly render logged out in the
  browser.
- **Telegram**: channels via `telegram`. Groups and users have no public preview; do not join groups.
- **All of them**: search engines in the browser (`site:` queries; try DuckDuckGo, Bing, Yandex and Mojeek:
  their indexes differ). Scripted DuckDuckGo HTML search answered 403 in testing, so do searches in Firefox.

Researcher access (for academics and some NGOs; needs an application, takes weeks): Meta Content Library
(Facebook + Instagram public content, applications via ICPSR/University of Michigan, for qualifying
academic and non-profit researchers); TikTok Research API (non-profit academic researchers in the US/EU,
and some EU researchers under DSA Art. 40); X API (paid tiers); YouTube Researcher Program (academics).
Mention these when someone needs systematic data; do not pretend to have them.

## Username search across sites

Noisy (it sends requests to hundreds of sites from this desk) and false-positive-prone: every hit must be
opened and checked by hand. Both are preinstalled (they ran from a private desk on 2026-12-19: maigret
found 15 accounts for a test username in 80 s, sherlock 3 of 6 sites in 30 s):

```bash
maigret someuser --top-sites 200 --timeout 30 -J simple --folderoutput /home/desk/Desktop/<case>/social/maigret
sherlock someuser --timeout 30 --folderoutput /home/desk/Desktop/<case>/social/sherlock
```

If a preinstalled tool fails because the site changed, install the current version: `python3 -I /home/desk/.openinterpreter/skills/osint-tools/scripts/get.py install NAME`, then call `~/.local/bin/NAME`.

Long runs: start with `setsid nohup ... > log 2>&1 &` and check the log.

## Pitfalls

- Impersonation and parody accounts: check creation date, history, links back from a known official site.
- Handles get reused: a Bluesky handle can move between accounts. The DID is the stable identity; check
  `bsky-history`. On Mastodon the stable identity is `user@instance`; accounts can migrate.
- Timestamps: Bluesky `createdAt` is set by the client and can be backdated; `indexedAt` is server time.
  All script timestamps are UTC; say so when reporting.
- Counts on Telegram ("2.79M") are rounded; record them as shown, with the retrieval time.
- GitHub commit emails can be `@users.noreply.github.com` (hidden) or someone else's (commits can be
  authored with any name/email): treat as a lead, not proof.
- Deleted content: try osint-archives (Wayback) and the Reddit archive before concluding it never existed.
- Archive data (Arctic Shift) reflects when it was captured: scores and edits may differ from live.

## Verify and cite

For each finding keep: the `source_url`, `retrieved_at`, the stable ID (DID, Mastodon account id, Reddit
id, Telegram post number, tweet id), and a screenshot or archive copy (osint-archives). Confirm identity
across at least two independent signals (same photo, linked from an official site, matching history)
before saying two accounts belong to the same person.

## Examples

- `/home/desk/.openinterpreter/skills/osint-social-media/examples/verify-official-account.md`: tie a Bluesky account to an organisation's domain, handle history, reposts in feeds
- `/home/desk/.openinterpreter/skills/osint-social-media/examples/collect-public-statements.md`: an X post (oEmbed + screenshot evidence), Telegram channel pages, Mastodon verified links
