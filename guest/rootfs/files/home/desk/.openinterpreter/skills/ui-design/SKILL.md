---
name: ui-design
description: "Use when you build or change any web page, dashboard, report page or small app interface for the person (Flask/HTML/CSS/JS, a local site, a results viewer): method, layout and copy rules, the patterns that make a page look machine-generated, and a tested starter page."
---

# Designing a page the person will use

People here use what you build to read results and make decisions. A plain page that shows the data
clearly beats a decorated one. Start from the starter page and change it; do not start from a blank
"modern dark dashboard".

Starter: `/home/desk/.openinterpreter/skills/ui-design/references/starter.html` (a search page with a
form, a status line, a result list with highlighted matches and an empty state; light and dark via the
system setting; rendered in `references/starter.png`).

## Method

1. **Write down the job in one sentence**: who uses the page and for what ("find where a word is said in
   these videos and jump to that moment"). Everything on the page serves that sentence.
2. **List the content and actions**, most important first: the input, the results, the one or two
   actions per result. Anything else (counts, cache status, settings) is secondary or removed.
3. **Write the words first.** Title, one line saying what the page does, button labels as verbs ("Search",
   "Download CSV"), messages for each state. Plain words the person uses, not your implementation's.
4. **Lay it out in one column**, max ~52rem wide, with the starter's spacing (multiples of 4/8 px) and
   type sizes. Tables for tabular data. Lists for results.
5. **Design every state**: empty (before the first search), loading (what is happening, how long),
   no results (what to try), partial (some items failed: say which and why, inline), error (what went
   wrong in plain words, and what to do).
6. **Check it in Firefox** at the desk's window size: open it, `get_app_state`, take a screenshot, and go
   through the checklist below. Fix, then look again. Use keyboard Tab once through the page.

## What makes a page look generated (avoid)

- Showing the implementation: "cached in SQLite", "powered by Flask", job ids, "source: web", "search
  cached" badges, database counters. Show what the person needs: "Results from 2 hours ago. Search again".
- Badge and pill soup: coloured chips on every item for internal states. Use one short line of plain
  text, and show a state only when it changes what the person can do ("no transcript available").
- Taglines listing features with separators ("Search · scrape · highlight · cache").
- Emoji or Unicode symbols as icons and decoration (▶ ↻ ✓ ✨ 🚀), emoji in titles, broken glyph boxes.
- Dark theme by default, neon accents, gradients, glows, glassmorphism, large rounded cards with shadows
  around every item, oversized hero headers, centred everything.
- Jargon labels ("Fresh", "Run job", "Submit query"), title case everywhere, exclamation marks, fake
  enthusiasm ("Your results are ready!").
- Invented content: placeholder stats, fake testimonials, lorem ipsum, made-up numbers.
- More than one accent colour; colour used without meaning; low-contrast grey text on dark grey.
- Thumbnails or images that do not help the decision on the page.

## Checklist before you show it

- The job sentence is answered on the first screen without scrolling.
- Every visible word is plain, specific and needed; no implementation terms.
- Body text ≥ 16 px, contrast ≥ 4.5:1, focus outline visible, every input has a label, the page works
  with the keyboard, links look like links.
- Every state from step 5 exists and was seen once.
- Numbers line up (tabular figures), dates are absolute ("19 Dec 2026, 11:32") or relative with the
  absolute date on hover, times say the time zone when it matters.
- No console errors (`netcapture.py`, or Firefox's DevTools); the page works without the network for its
  own assets (no CDN fonts or frameworks: the desk may be on Tor and the person may be offline later).

## Practical rules for this desk

- Serve local apps on `127.0.0.1` with a fixed port and tell the person the address; see software-python.
- Ship the CSS in the page or one file; system fonts; no build step unless the task needs one.
- Keep pages readable when printed or saved as PDF (results often end up in a report).

## Examples

- `/home/desk/.openinterpreter/skills/ui-design/examples/subsearch-review.md`: a review of a page an agent
  built here (YouTube transcript search), the problems found, and the fixed version.
- `/home/desk/.openinterpreter/skills/ui-design/references/starter.html`: the starter page.
