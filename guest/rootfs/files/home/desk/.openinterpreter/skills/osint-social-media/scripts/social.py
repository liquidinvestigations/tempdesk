#!/usr/bin/env python3
"""Public, logged-out social media collection for OSINT. Python 3 stdlib only; prints JSON.

Sources and endpoints (all keyless, checked 2026-12-19):
  Bluesky   api.bsky.app/xrpc: app.bsky.actor.getProfile, app.bsky.feed.getAuthorFeed,
            app.bsky.feed.searchPosts (public.api.bsky.app refuses search with 403),
            com.atproto.identity.resolveHandle; plc.directory/<did>/log/audit (handle history)
  Mastodon  <instance>/api/v1/accounts/lookup, /api/v1/accounts/<id>/statuses
  Reddit    arctic-shift.photon-reddit.com/api/{posts,comments}/search (archive; reddit.com
            itself answers 403 without OAuth)
  HN        hn.algolia.com/api/v1/search, hacker-news.firebaseio.com/v0/user/<id>.json
  GitHub    api.github.com/users/<u>, /users/<u>/repos, /users/<u>/events/public,
            /repos/<r>/commits?author=<u> (60 req/h
            keyless; set GITHUB_TOKEN for 5000 req/h)
  Telegram  t.me/s/<channel> (public channel web preview, HTML)
  X         publish.twitter.com/oembed (one post: text, author, date)

Usage: python3 -I social.py <subcommand> ... (see --help)
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
BSKY = "https://api.bsky.app/xrpc/"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fetch(url, headers=None, want_json=True):
    h = {"User-Agent": UA, "Accept": "application/json" if want_json else "text/html"}
    h.update(headers or {})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
                body = r.read().decode("utf-8", "replace")
            return json.loads(body) if want_json else body
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(int(e.headers.get("Retry-After") or 0) or 5 * (attempt + 1))
                continue
            raise SystemExit(f"HTTP {e.code} from {url}: {e.read()[:300].decode('utf-8', 'replace')}")
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise SystemExit(f"network error for {url}: {e}")


def q(d):
    return urllib.parse.urlencode({k: v for k, v in d.items() if v is not None})


def out(source, records, **extra):
    print(json.dumps({"retrieved_at": now(), "source": source, **extra, "count": len(records),
                      "results": records}, indent=1, ensure_ascii=False))


def ts(epoch):
    return dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc).isoformat() if epoch else None


# ---------------------------------------------------------------- Bluesky
def bsky_post(p):
    rec = p.get("post", p)
    a = rec.get("author", {})
    rkey = rec.get("uri", "").rsplit("/", 1)[-1]
    return {"author": a.get("handle"), "did": a.get("did"),
            "created_at": rec.get("record", {}).get("createdAt"),
            "text": rec.get("record", {}).get("text"),
            "likes": rec.get("likeCount"), "reposts": rec.get("repostCount"), "replies": rec.get("replyCount"),
            "uri": rec.get("uri"),
            "source_url": f"https://bsky.app/profile/{a.get('handle')}/post/{rkey}"}


def cmd_bsky_profile(a):
    url = BSKY + "app.bsky.actor.getProfile?" + q({"actor": a.handle})
    p = fetch(url)
    rec = {k: p.get(k) for k in ("did", "handle", "displayName", "description", "createdAt", "indexedAt",
                                 "followersCount", "followsCount", "postsCount", "avatar")}
    rec["source_url"] = f"https://bsky.app/profile/{p.get('handle')}"
    rec["api_url"] = url
    out("bluesky", [rec])


def cmd_bsky_posts(a):
    url = BSKY + "app.bsky.feed.getAuthorFeed?" + q({"actor": a.handle, "limit": a.limit, "cursor": a.cursor})
    d = fetch(url)
    out("bluesky", [bsky_post(i) for i in d.get("feed", [])], next_cursor=d.get("cursor"))


def cmd_bsky_search(a):
    url = BSKY + "app.bsky.feed.searchPosts?" + q({"q": a.query, "limit": a.limit, "sort": a.sort,
                                                   "author": a.author, "since": a.since, "until": a.until})
    d = fetch(url)
    out("bluesky", [bsky_post(i) for i in d.get("posts", [])], next_cursor=d.get("cursor"))


def cmd_bsky_history(a):
    did = a.handle
    if not did.startswith("did:"):
        did = fetch(BSKY + "com.atproto.identity.resolveHandle?" + q({"handle": a.handle}))["did"]
    if not did.startswith("did:plc:"):
        raise SystemExit(f"{did} is not a did:plc; it has no PLC audit log (did:web identities live on their own domain)")
    url = f"https://plc.directory/{did}/log/audit"
    recs = []
    for e in fetch(url):
        op = e.get("operation", {})
        handles = [x.replace("at://", "") for x in op.get("alsoKnownAs", [])] or ([op["handle"]] if op.get("handle") else [])
        pds = (op.get("services", {}).get("atproto_pds", {}) or {}).get("endpoint") or op.get("service")
        recs.append({"at": e.get("createdAt"), "handles": handles, "pds": pds, "type": op.get("type"),
                     "nullified": e.get("nullified"), "source_url": url})
    out("plc.directory", recs, did=did)


# ---------------------------------------------------------------- Mastodon / fediverse
def split_acct(acct):
    acct = acct.lstrip("@")
    if "@" not in acct:
        raise SystemExit("give the full address: user@instance (e.g. Gargron@mastodon.social)")
    user, host = acct.split("@", 1)
    return user, host


def masto_account(acct):
    user, host = split_acct(acct)
    return host, fetch(f"https://{host}/api/v1/accounts/lookup?" + q({"acct": user}))


def cmd_masto_profile(a):
    host, p = masto_account(a.acct)
    rec = {k: p.get(k) for k in ("id", "username", "acct", "display_name", "created_at", "followers_count",
                                 "following_count", "statuses_count", "last_status_at", "bot", "locked")}
    rec["note_html"] = p.get("note")
    rec["fields"] = [{"name": f.get("name"), "value": re.sub("<[^>]+>", "", f.get("value", "")),
                      "verified_at": f.get("verified_at")} for f in p.get("fields", [])]
    rec["source_url"] = p.get("url")
    out(f"mastodon:{host}", [rec])


def cmd_masto_posts(a):
    host, p = masto_account(a.acct)
    url = f"https://{host}/api/v1/accounts/{p['id']}/statuses?" + q({"limit": a.limit, "max_id": a.max_id,
                                                                      "exclude_reblogs": "true" if a.no_boosts else None})
    recs = []
    for s in fetch(url):
        orig = s.get("reblog") or s
        recs.append({"created_at": s.get("created_at"), "boost_of": (s.get("reblog") or {}).get("url"),
                     "text": html.unescape(re.sub("<[^>]+>", " ", orig.get("content", ""))).strip(),
                     "replies": orig.get("replies_count"), "boosts": orig.get("reblogs_count"),
                     "favourites": orig.get("favourites_count"), "id": s.get("id"),
                     "media": [m.get("url") for m in orig.get("media_attachments", [])],
                     "source_url": orig.get("url") or s.get("uri")})
    out(f"mastodon:{host}", recs, next_max_id=recs[-1]["id"] if recs else None)


# ---------------------------------------------------------------- Reddit (Arctic Shift archive)
def cmd_reddit_user(a):
    kind = "comments" if a.comments else "posts"
    url = f"https://arctic-shift.photon-reddit.com/api/{kind}/search?" + q(
        {"author": a.user, "limit": a.limit, "before": a.before, "after": a.after, "sort": "desc"})
    recs = [reddit_rec(r) for r in fetch(url).get("data", [])]
    out("arctic-shift (Reddit archive)", recs)


def cmd_reddit_search(a):
    if not a.subreddit:
        # Arctic Shift only searches text within a subreddit or author; site-wide keyword search goes to PullPush.
        def epoch(d):
            return int(dt.datetime.fromisoformat(d).replace(tzinfo=dt.timezone.utc).timestamp()) if d else None
        url = (f"https://api.pullpush.io/reddit/search/{'comment' if a.comments else 'submission'}/?"
               + q({"q": a.query, "size": a.limit, "before": epoch(a.before), "after": epoch(a.after)}))
        out("pullpush (Reddit archive)", [reddit_rec(r) for r in fetch(url).get("data", [])])
        return
    kind = "comments" if a.comments else "posts"
    field = "body" if a.comments else "query"
    url = f"https://arctic-shift.photon-reddit.com/api/{kind}/search?" + q(
        {field: a.query, "subreddit": a.subreddit, "limit": a.limit, "before": a.before, "after": a.after,
         "sort": "desc"})
    out("arctic-shift (Reddit archive)", [reddit_rec(r) for r in fetch(url).get("data", [])])


def reddit_rec(r):
    link = r.get("permalink")
    return {"author": r.get("author"), "subreddit": r.get("subreddit"), "created_at": ts(r.get("created_utc")),
            "title": r.get("title"), "text": r.get("selftext") or r.get("body"), "url": r.get("url"),
            "score": r.get("score"), "id": r.get("id"),
            "source_url": ("https://www.reddit.com" + link) if link else None}


# ---------------------------------------------------------------- Hacker News
def cmd_hn_search(a):
    url = "https://hn.algolia.com/api/v1/" + ("search_by_date" if a.by_date else "search") + "?" + q(
        {"query": a.query, "hitsPerPage": a.limit, "tags": f"author_{a.author}" if a.author else None})
    recs = [{"author": h.get("author"), "created_at": h.get("created_at"), "title": h.get("title") or h.get("story_title"),
             "text": re.sub("<[^>]+>", " ", h.get("comment_text") or h.get("story_text") or "").strip() or None,
             "url": h.get("url"), "points": h.get("points"),
             "source_url": f"https://news.ycombinator.com/item?id={h.get('objectID')}"} for h in fetch(url).get("hits", [])]
    out("hn.algolia.com", recs)


def cmd_hn_user(a):
    u = fetch(f"https://hacker-news.firebaseio.com/v0/user/{urllib.parse.quote(a.user)}.json")
    if not u:
        raise SystemExit("no such HN user")
    out("hacker-news", [{"id": u.get("id"), "created_at": ts(u.get("created")), "karma": u.get("karma"),
                         "about": html.unescape(re.sub("<[^>]+>", " ", u.get("about") or "")).strip(),
                         "items_submitted": len(u.get("submitted", [])),
                         "source_url": f"https://news.ycombinator.com/user?id={u.get('id')}"}])


# ---------------------------------------------------------------- GitHub
def gh(path):
    h = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    return fetch("https://api.github.com" + path, h)


def cmd_github_user(a):
    u = gh(f"/users/{urllib.parse.quote(a.user)}")
    prof = {k: u.get(k) for k in ("login", "id", "name", "company", "blog", "location", "email", "bio",
                                  "twitter_username", "public_repos", "followers", "following", "created_at", "updated_at")}
    prof["source_url"] = u.get("html_url")
    repos = [{"name": r["full_name"], "fork": r["fork"], "description": r.get("description"), "language": r.get("language"),
              "created_at": r["created_at"], "pushed_at": r["pushed_at"], "stars": r["stargazers_count"],
              "source_url": r["html_url"]} for r in gh(f"/users/{urllib.parse.quote(a.user)}/repos?per_page=100&sort=pushed")]
    events = [{"type": e["type"], "repo": e["repo"]["name"], "created_at": e["created_at"],
               "source_url": "https://github.com/" + e["repo"]["name"]}
              for e in gh(f"/users/{urllib.parse.quote(a.user)}/events/public?per_page=100")]
    # Commit author names/emails: from the user's own commits in their 3 most recently pushed non-fork repos.
    emails = set()
    for r in [r for r in repos if not r["fork"]][:3]:
        try:
            for c in gh(f"/repos/{r['name']}/commits?" + q({"author": a.user, "per_page": 30})):
                au = c.get("commit", {}).get("author") or {}
                if au.get("email"):
                    emails.add(f"{au.get('name')} <{au['email']}>")
        except SystemExit as e:  # empty repo (409) or rate limit: keep going
            print(f"warning: {e}", file=sys.stderr)
    out("github", [prof], repos=repos, recent_events=events[:50], commit_authors=sorted(emails))


# ---------------------------------------------------------------- Telegram
def cmd_telegram(a):
    chan = a.channel.lstrip("@").replace("https://t.me/", "").replace("s/", "").strip("/")
    url = f"https://t.me/s/{urllib.parse.quote(chan)}" + (f"?before={a.before}" if a.before else "")
    page = fetch(url, want_json=False)
    title = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    desc = re.search(r'<meta property="og:description" content="([^"]*)"', page)
    counters = dict((v, k) for k, v in re.findall(
        r'<span class="counter_value">([^<]*)</span>\s*<span class="counter_type">([^<]*)</span>', page))
    recs = []
    for block in re.split(r'(?=<div class="tgme_widget_message_wrap)', page)[1:]:
        post = re.search(r'data-post="([^"]+)"', block)
        if not post:
            continue
        text = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        when = re.search(r'<time datetime="([^"]+)"', block)
        views = re.search(r'<span class="tgme_widget_message_views">([^<]+)</span>', block)
        fwd = re.search(r'tgme_widget_message_forwarded_from_name"[^>]*href="([^"]+)"', block)
        links = sorted(set(u for u in re.findall(r'href="(https?://[^"]+)"', text.group(1) if text else "")))
        body = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>", "\n", text.group(1)))).strip() if text else None
        recs.append({"post": post.group(1), "date": when.group(1) if when else None, "views": views.group(1) if views else None,
                     "forwarded_from": fwd.group(1) if fwd else None, "text": body, "links": links,
                     "has_media": "tgme_widget_message_photo" in block or "tgme_widget_message_video" in block,
                     "source_url": "https://t.me/" + post.group(1)})
    if not recs and (not title or title.group(1).startswith("Telegram: Contact")):
        raise SystemExit("no public preview: the channel does not exist, is private, or is a group/user (only channels have t.me/s/)")
    oldest = min((int(r["post"].rsplit("/", 1)[1]) for r in recs), default=None)
    out("telegram", recs, channel={"name": chan, "title": html.unescape(title.group(1)) if title else None,
                                   "description": html.unescape(desc.group(1)) if desc else None,
                                   "counters": counters, "source_url": f"https://t.me/s/{chan}"},
        older_page_hint=f"--before {oldest}" if oldest else None)


# ---------------------------------------------------------------- X single post via oEmbed
def oembed(source, endpoint, url):
    d = fetch(endpoint + "?" + q({"url": url}))
    text = html.unescape(re.sub(r"<[^>]+>", " ", d.get("html", ""))).strip()
    rec = {"author_name": d.get("author_name"), "author_url": d.get("author_url"), "title": d.get("title"),
           "embed_text": re.sub(r"\s+", " ", text), "source_url": d.get("url") or url}
    out(source, [rec])


def cmd_x_post(a):
    oembed("x (oembed)", "https://publish.twitter.com/oembed", a.url)



def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)

    def sub(name, fn, help_):
        x = s.add_parser(name, help=help_)
        x.set_defaults(fn=fn)
        return x

    x = sub("bsky-profile", cmd_bsky_profile, "Bluesky profile (handle or DID)"); x.add_argument("handle")
    x = sub("bsky-posts", cmd_bsky_posts, "Bluesky posts of an account"); x.add_argument("handle")
    x.add_argument("--limit", type=int, default=50); x.add_argument("--cursor")
    x = sub("bsky-search", cmd_bsky_search, "search all Bluesky posts"); x.add_argument("query")
    x.add_argument("--limit", type=int, default=50); x.add_argument("--sort", choices=["top", "latest"], default="latest")
    x.add_argument("--author"); x.add_argument("--since", help="ISO date, e.g. 2026-01-01T00:00:00Z"); x.add_argument("--until")
    x = sub("bsky-history", cmd_bsky_history, "handle/PDS history of a Bluesky account (PLC audit log)"); x.add_argument("handle")
    x = sub("masto-profile", cmd_masto_profile, "Mastodon/fediverse profile: user@instance"); x.add_argument("acct")
    x = sub("masto-posts", cmd_masto_posts, "Mastodon posts: user@instance"); x.add_argument("acct")
    x.add_argument("--limit", type=int, default=40); x.add_argument("--max-id"); x.add_argument("--no-boosts", action="store_true")
    x = sub("reddit-user", cmd_reddit_user, "a Reddit user's posts (or --comments) from the Arctic Shift archive"); x.add_argument("user")
    x.add_argument("--comments", action="store_true"); x.add_argument("--limit", type=int, default=100)
    x.add_argument("--before", help="date YYYY-MM-DD"); x.add_argument("--after", help="date YYYY-MM-DD")
    x = sub("reddit-search", cmd_reddit_search, "search Reddit archive; --subreddit recommended"); x.add_argument("query")
    x.add_argument("--subreddit"); x.add_argument("--comments", action="store_true"); x.add_argument("--limit", type=int, default=100)
    x.add_argument("--before"); x.add_argument("--after")
    x = sub("hn-search", cmd_hn_search, "search Hacker News stories and comments"); x.add_argument("query")
    x.add_argument("--author"); x.add_argument("--by-date", action="store_true"); x.add_argument("--limit", type=int, default=30)
    x = sub("hn-user", cmd_hn_user, "Hacker News user"); x.add_argument("user")
    x = sub("github-user", cmd_github_user, "GitHub profile, repos, recent public events, commit author emails"); x.add_argument("user")
    x = sub("telegram", cmd_telegram, "public Telegram channel posts (20 per page)"); x.add_argument("channel")
    x.add_argument("--before", type=int, help="post number: page older posts")
    x = sub("x-post", cmd_x_post, "one X/Twitter post by URL (text, author, date)"); x.add_argument("url")
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
