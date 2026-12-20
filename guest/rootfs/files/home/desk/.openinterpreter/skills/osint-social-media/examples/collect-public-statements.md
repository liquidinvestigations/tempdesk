# Example: collect public statements across X, Telegram and Mastodon

Run on 2026-12-19 from the repo copy of `social.py`. Outputs are real, trimmed.

## Question

"Collect, with exact dates, (a) a specific X post, (b) the latest posts of a public figure's Telegram
channel, (c) the verified website of an organisation's Mastodon account." Subjects: X co-founder Jack
Dorsey's first post, Telegram CEO Pavel Durov's public channel, the Electronic Frontier Foundation.

## Plan

1. X: one post by URL through oEmbed (no login). Try a Wayback capture; keep a screenshot as evidence.
2. Telegram: the public web preview `t.me/s/<channel>`, 20 posts per page, older pages with `--before`.
3. Mastodon: the account lookup on its own server; `fields` with `verified_at` are links the server
   checked (the website links back to the profile).

## Commands

```bash
S=/home/desk/.openinterpreter/skills/osint-social-media/scripts/social.py
E=/home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py
python3 -I $S x-post https://x.com/jack/status/20 > $OSINT_CASE/sources/x-jack-20.json
python3 -I $E url https://x.com/jack/status/20 --archive --note "first X post, oEmbed has date only"
# then open the post in Firefox, take a screenshot, and: python3 -I $E file /home/desk/Desktop/<shot>.png --source-url https://x.com/jack/status/20
python3 -I $S telegram durov > $OSINT_CASE/sources/tg-durov-p1.json
python3 -I $S telegram durov --before 563 > $OSINT_CASE/sources/tg-durov-p2.json
python3 -I $S masto-profile EFF@mastodon.social > $OSINT_CASE/sources/masto-eff.json
```

## Output (trimmed)

`x-post`:

```json
{"author_name": "jack", "author_url": "https://x.com/jack",
 "embed_text": "just setting up my twttr — jack (@jack) March 21, 2006", "source_url": "https://x.com/jack/status/20"}
```

`evidence.py url --archive` on the X post:

```json
"status": 200, "bytes": 15130, "sha256": "c2e5096d...", "archived_url": null,
"archive_error": "Wayback save failed: HTTP 523", "id": "E001"
```

`telegram durov`:

```json
"channel": {"title": "Pavel Durov", "counters": {"subscribers": "9.68M"}, "source_url": "https://t.me/s/durov"},
"older_page_hint": "--before 563", "count": 20,
{"post": "durov/563", "date": "2026-11-16T17:06:39+00:00", "views": "2.79M", "forwarded_from": null,
 "text": "Patent trolls are running rampant, empowered by AI. ...", "source_url": "https://t.me/durov/563"}
```

`masto-profile EFF@mastodon.social`:

```json
"acct": "eff", "display_name": "Electronic Frontier Foundation", "created_at": "2017-04-04T00:00:00.000Z",
"followers_count": 124190, "statuses_count": 24262,
"fields": [{"name": "Website", "value": "https://www.eff.org", "verified_at": "2023-11-02T21:28:54.864+00:00"}]
```

## Interpretation

- X: oEmbed confirms the text and author and gives the date (21 March 2006) but no time and no counts.
  The 15 kB page evidence.py saved is X's JavaScript shell without the post text, and Save Page Now
  failed (523). The evidence for an X post is the oEmbed JSON plus a Firefox screenshot added with
  `evidence.py file`; retry the Wayback capture later or check for an existing one (osint-archives).
- Telegram: each post has an exact UTC time, a view count at retrieval time and a permanent link
  (`t.me/durov/563`). `forwarded_from` shows when a post was copied from another channel.
- Mastodon: `verified_at` means mastodon.social confirmed that eff.org links back to this profile. It is
  the organisation's own claim, checked by the server; it is not an official verification badge.

## notes.md

```
2026-12-19 x-post jack/20: "just setting up my twttr", 2006-03-21 (oEmbed). Page fetch = JS shell (E001), SPN 523; screenshot E002.
2026-12-19 telegram durov: 20 posts, newest-older page via --before 563; views are as of retrieval.
2026-12-19 masto EFF@mastodon.social: website eff.org verified 2023-11-02.
```

## report.md

```
Pavel Durov wrote on his Telegram channel on 16 November 2026 that "patent trolls are running rampant,
empowered by AI" (https://t.me/durov/563, 2.79 million views when retrieved on 2026-12-19).
```

## Pitfalls

- View counts and follower counts change. Always state the retrieval date with them.
- X post text in oEmbed is the rendered text: links are shortened and media are missing. For images,
  open the post in Firefox (computer use) and save a screenshot as evidence (`evidence.py file`).
- Telegram pages list posts oldest-to-newest within the page; sort by `date` before quoting "the latest".
