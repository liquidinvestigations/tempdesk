# Review: the "SubSearch" transcript site

An agent on a desk built a site that searches YouTube, downloads transcripts and highlights a word in
them (Flask + SQLite + vanilla JS). It worked. This is a review of its first screen and the fixes.

## What the first screen showed

```
▶ SubSearch
Search YouTube · scrape transcripts · highlight your term · cached in SQLite
[ greek surveillance scandal                ] [Search] [↻ Fresh]
Served from cache — 20 results for "greek surveillance scandal". Use ↻ Fresh to search again.
4 cached searches · 43 videos · 37 transcripts in SQLite

[thumbnail] The Goverment listened everything! □ #shorts
            nobodytoldyou · 0:50
            (✓ transcript cached) (web) (search cached)
[thumbnail] SPYWARE MAKER: GREEK INTEL BOUGHT PREDATOR
            ...
            (none) (search cached)
```

Dark theme, a red play symbol as logo, every result in a rounded card with three coloured pills.

## Problems, and why they matter

| Seen | Problem | Fix |
|---|---|---|
| "cached in SQLite", "transcripts in SQLite", "search cached" pills | the page explains its implementation; the person does not care where data is stored | remove; say how old the results are |
| "(✓ transcript cached) (web) (search cached)" on every result | three internal states per item, two identical for all items; noise hides the one useful fact | show only "no transcript available" when it is true |
| "(none)" pill in red | unclear word, alarming colour | "no transcript available", in the meta line, muted |
| "↻ Fresh" button | jargon and a symbol as label | "Search again", shown next to the age of the results |
| tagline with four features and separators | a feature list, not what the page is for | one sentence: what it does, what to click |
| "□" in a title | an emoji the font cannot draw | keep titles as YouTube has them, but the fonts must cover them; do not add emoji yourself |
| thumbnails 150 px wide on every result | take most of the space, do not help find the word | remove, or small and only if the person asks |
| matches only after clicking a card | the job ("where is the word said") is hidden behind a click | show the matching lines with their times directly under each title |
| dark theme by default | harder to read for long sessions and in screenshots for reports | follow the system setting, light by default |

## The fixed first screen

The starter page `/home/desk/.openinterpreter/skills/ui-design/references/starter.html` is this screen:
title and one-line purpose, one search field, a status line ("20 videos, 37 matches. Results from 2 hours
ago. [Search again]"), then a list: title, channel, duration, match count, and the matching lines with
clickable times. Rendered: `references/starter.png`.

## Round, as the agent should do it

1. Job sentence: "Find where a word is said in these videos and jump to that moment."
2. Content order: search field; matches with times; video title and channel; result age; re-search.
3. Words: "Transcript search"; "Find where a word is said in YouTube videos. Click a time to open the
   video at that moment."; "Search"; "Search again"; empty state "No video in the results says
   "WORD". Try another word or a shorter phrase."
4. Copy the starter into the app's `templates/index.html`, wire the form to the existing API, render the
   result list from JSON.
5. Open `http://127.0.0.1:5000` in Firefox, screenshot, go through the checklist in SKILL.md, fix.
6. Tell the person the address and what the page does, in two sentences.
