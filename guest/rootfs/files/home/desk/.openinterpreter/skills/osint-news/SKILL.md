---
name: osint-news
description: Use when the task involves news coverage or media monitoring: find articles about a person, company, event or place, coverage in a given country or language, how coverage volume or tone changed over time, read RSS/Atom feeds, follow a site or channel, or check whether a claim was fact-checked.
---

# News search and media monitoring

Find news articles, track coverage over time, and read feeds, from this desk.
Checked against the live services on 2026-12-19.

## Quick start

```bash
NEWS=/home/desk/.openinterpreter/skills/osint-news/scripts/news.py
python3 -I $NEWS gnews "predator spyware" --hl el --gl GR --when 30d     # Google News, Greek edition
python3 -I $NEWS gdelt '"predator spyware" sourcelang:greek' --timespan 1m --sort datedesc
python3 -I $NEWS gdelt '"predator spyware"' --mode timelinevol --timespan 3m
python3 -I $NEWS rss https://feeds.bbci.co.uk/news/world/rss.xml
```

All output is JSON with `source_url` per item and `retrieved_at`. Save results you use under
`/home/desk/Desktop/` (for example `> /home/desk/Desktop/coverage.json`).

Start with `gnews` (best coverage). Use `gdelt` for other languages and countries, for date ranges, and for
volume/tone timelines. Run several narrow queries rather than one broad one.

## Sources

| Source | Gives | Key | Touches target? | Over Tor |
|---|---|---|---|---|
| Google News RSS (`gnews`) | ~100 newest articles per query, per country edition and language, with publisher | no | no | yes (tested 2026-12-19) |
| GDELT DOC 2.0 (`gdelt`) | articles from worldwide online news in ~65 languages, last ~3 months; volume and tone timelines | no | no | **no**: 429 for minutes, then timeouts (tested); use `gnews` |
| Any RSS/Atom feed (`rss`) | a site's latest items; YouTube channel feeds (`youtube.com/feeds/videos.xml?channel_id=UC...`) | no | yes: the site sees the fetch | usually |
| Google Fact Check Explorer (in Firefox: `toolbox.google.com/factcheck/explorer`) | published fact-checks (ClaimReview) by fact-checkers worldwide | no (web page) | no | may show captcha |
| Google Fact Check Tools API | same, as JSON | yes (Google API key) | no | - |

`news.py` has no fact-check command: the API needs a key, and the keyless ClaimReview dump is 200 MB. Use
the Explorer page in Firefox with computer use.

## GDELT queries

- Phrase: `"exact phrase"`. OR: `(spyware OR wiretap)`. Exclude: `-football`.
- `sourcecountry:greece` (country name without spaces, e.g. `unitedkingdom`), `sourcelang:greek`,
  `domain:reuters.com`, `theme:SURVEILLANCE` (GDELT GKG theme codes), `near20:"spyware journalist"`
  (words within 20 words), `tone<-5` (very negative). Phrase, `sourcecountry:`, `sourcelang:` and `domain:`
  were tested; `theme:`, `near20:` and `tone<` returned zero results in the test, so check them with a
  broad query before trusting an empty answer.
- Time: `--timespan 24h|1w|1m|3m`, or `--start 20261101000000 --end 20261201000000`. Nothing older than
  about 3 months.
- Modes: `artlist` (articles, `--max` up to 250, `--sort datedesc|dateasc|tonedesc|toneasc|hybridrel`),
  `timelinevol` (share of all monitored articles per time step), `timelinetone` (average tone).
- **Rate limit:** GDELT allows one request every 5 s per IP and answers 429 when exceeded; the 429 window
  can last minutes. `news.py` waits 10 s between its own calls and retries up to ~4 minutes. Never run GDELT
  calls in parallel. A `{}` answer or empty timeline means zero matches, not an error.

## Pitfalls

- **GDELT coverage is incomplete.** When tested, `"predator spyware"` found 1 article in a month while
  Google News had dozens. Absence in GDELT proves nothing.
- **GDELT matches machine-translated text.** An English keyword can match a foreign article through a loose
  translation (tested: "predator" matched an unrelated Greek crime story). Read each article.
- **GDELT `sourcecountry` is often wrong** (tested: ifj.org, based in Belgium, was labelled India). Check the
  outlet yourself.
- GDELT titles are cut and spaced oddly ("Belgium : IFJ ..."); `seen` is when GDELT saw the page, not the
  publication time.
- Google News links are `news.google.com/rss/articles/...` redirects. Open them in Firefox to reach the
  article, or search the title on the publisher's site. Titles end with " - Publisher".
- **Syndication:** the same agency story (AP, Reuters, AFP, ANA-MPA) appears on many sites. Count it once,
  and cite the original agency or the outlet that broke it. Look for "with Reuters" and identical text.
- Headlines get edited; machine-translated titles distort meaning. Quote from the article itself.
- Always open and read the original article before citing; note its own publish date and byline.
- Over Tor (private desk) GDELT rate-limits and times out, and some publishers (NYT, Reuters) show a CAPTCHA.
  Use `gnews` and feeds, the publisher's onion mirror or the Wayback copy of the article (osint-tor skill).

## Verify and cite

For each article you rely on: outlet, author, title, publish date from the article page, URL, and the date
you read it. Archive key articles (osint-archives skill, if present) because stories get edited or
taken down. When counting coverage, say which source and query you used and its known gaps.

## Examples

- `/home/desk/.openinterpreter/skills/osint-news/examples/coverage-timeline.md`: who reported first: Google News date windows, English and Greek editions, GDELT 429 handling
- `/home/desk/.openinterpreter/skills/osint-news/references/google-news-queries.md`: tested Google News operators (site:, intitle:, after:/before:, when:)
