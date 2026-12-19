# Example: find a news clip on a case, date it, and quote it with timestamps

Run on 2026-12-19 from the repo copy of `yt.py`. Outputs are real, trimmed to the parts that matter.

## Question

"Is there broadcast coverage from August 2022 of the Greek Predator spyware case, and what exactly did
it say about who was targeted?" (a public case; the people named are public figures in their public roles)

## Plan

1. Search YouTube, prefer established broadcasters over new low-view channels.
2. Get the video's exact publish date and channel id from the watch page.
3. Pull the transcript, grep for the terms, cite lines with `?t=` links.

## Commands

```bash
E=/home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py
python3 -I $E init "predator broadcast coverage"
export OSINT_CASE=/home/desk/Desktop/predator-broadcast-coverage
Y=/home/desk/.openinterpreter/skills/osint-youtube/scripts/yt.py

python3 -I $Y search "DW Documentary Predator spyware Greece wiretapping" --limit 6 > $OSINT_CASE/sources/yt-search.json
python3 -I $Y video "https://www.youtube.com/watch?v=-E53Zm2WA74" > $OSINT_CASE/sources/yt-E53Zm2WA74-meta.json
python3 -I $Y transcript "https://youtu.be/-E53Zm2WA74" --format txt > $OSINT_CASE/sources/yt-E53Zm2WA74.txt
python3 -I $Y grep "https://youtu.be/-E53Zm2WA74" "Predator" > $OSINT_CASE/sources/yt-E53Zm2WA74-grep.json
```

Note the URL form: this id starts with `-`, and `yt.py video -E53Zm2WA74` fails with "the following
arguments are required" because the id is read as an option. Always pass ids as URLs.

## Output (trimmed)

`search` (id, channel, duration, views, age, title):

```
gvYHuhAMMrg  AT World News        22:41  3 views       3d ago  Greece Spyware Scandal: MEPs Clash Over Rule of Law
UhRcCJl9Slg  EuropeBriefed         2:54  219 views     4d ago  Four Years of Denials: Why Predatorgate Now Threatens...
od2RDGdCK-U  Red Stickman History 12:23  473 views     4d ago  Who Was Listening? Greece's Predator Wiretap Scandal
-E53Zm2WA74  BBC News              5:31  59,393 views  4y ago  Spyware allegations mount pressure on Greek government
```

`video`:

```json
"title": "Spyware allegations mount pressure on Greek government - BBC News",
"channel": "BBC News", "channel_id": "UC16niRr50-MSBwiO3YDb3RA",
"publish_date": "2022-08-18T00:30:00-07:00",
"duration_seconds": 330, "views": "59393", "category": "News & Politics",
"caption_tracks": [{"language": "en", "name": "English (auto-generated)", "auto_generated": true}],
"transcript_panel_available": true
```

`transcript --format txt`:

```
[0:00] want to turn to greece now where the government is facing mounting pressure over a phone tapping scandal it's alleged that the spyware software called
[0:07] predator was planted on people's mobile phones including journalists and the leader of an opposition party ...
[1:05] journalist was notified by the digital rights group citizen lab that he had been under surveillance then nicos andre lacus leader of the socialist opposition
[1:55] diebridge he is director of the citizen lab at the university of toronto's monk school ...
```

`grep ... "Predator"`: 5 matches, each with a link, for example

```json
{"timestamp": "3:43", "text": "his device and say yes for certain you were hacked with predator uh for this period of time it's much more",
 "source_url": "https://youtu.be/-E53Zm2WA74?t=223"}
```

## Interpretation

- Shows: BBC News published a 5:31 segment on 2022-08-18 (07:30 UTC) reporting that Predator was allegedly
  placed on journalists' phones and that the PASOK leader was targeted; at 3:43 the Citizen Lab director
  says crash logs showed one journalist's phone was infected, and that attribution is harder.
- Does not show: who operated the spyware. The segment reports allegations and denials of that date.
- The four newest search hits are channels days old with few views. Do not cite them as sources; at most
  note them as recent commentary.

## notes.md

```
2026-12-19 yt search "DW Documentary Predator spyware Greece wiretapping": BBC News segment -E53Zm2WA74
  (2022-08-18). Other hits: new low-view channels, not used. Transcript is auto-generated: names misspelled
  ("diebridge" = Ron Deibert, "kukakis" = Thanasis Koukakis, "nicos andre lacus" = Nikos Androulakis).
```

## report.md

```
On 18 August 2022 BBC News reported that the Predator spyware had allegedly been placed on journalists'
phones and that the leader of the opposition PASOK party had been targeted (BBC News, "Spyware allegations
mount pressure on Greek government", https://youtu.be/-E53Zm2WA74?t=0, auto-generated transcript,
retrieved 2026-12-19).
```

## Pitfalls met

- Auto-generated captions misspell names. Quote the meaning, check names against a written source, and
  say "auto-generated transcript" in the citation.
- `grep` matches substrings: "predatory spyware" at 1:55 counts as a "Predator" hit. Read each line.
- Upload date is not event date. This clip is about events of July-August 2022; re-uploads of it on other
  channels carry later dates.
