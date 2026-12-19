# Example: what a company said about itself, and when its site went dark

Question: "How did Intellexa describe its business on its own website, and when did the site stop?"
The live site answers 404 today, so the archive is the only source.

## Plan

1. List captures, one per year, to see the life of the site (`snapshots --collapse timestamp:4`).
2. Read the newest capture before the shutdown as raw HTML (`raw`), and keep the file.
3. List the last captures to date the shutdown. Try Common Crawl as a second archive.

## Commands

```bash
W=/home/desk/.openinterpreter/skills/osint-archives/scripts/wayback.py
python3 -I $W snapshots intellexa.com --collapse timestamp:4 --limit 20 > $OSINT_CASE/sources/intellexa-yearly.json
python3 -I $W snapshots intellexa.com --limit -3
```

Output (trimmed to timestamp, status, mimetype, length, original; real run 2026-12-19):

```
20040407125428 200 text/html 721   http://intellexa.com:80/
20110202005849 200 text/html 10456 http://intellexa.com/
20180117195535 301 text/html 446   http://intellexa.com/
20200615111454 200 text/html 10464 https://intellexa.com/
20210117210144 200 text/html 10822 https://intellexa.com/
20220213035508 200 text/html 11810 https://intellexa.com/
20240124192102 302 text/html 881   http://www.intellexa.com/
20250226120853 301 text/html 632   https://intellexa.com/
-- last three captures:
20260620125410 404 https://intellexa.com/
20260709012304 -   https://intellexa.com/
20260818034223 404 https://intellexa.com/
```

Read the 2022 capture:

```bash
python3 -I $W raw https://intellexa.com/ 20220213035508 --out-dir $OSINT_CASE/sources
```

```json
{"source_url": "https://web.archive.org/web/20220213035508id_/https://intellexa.com/",
 "status": 200, "memento_datetime": "Sun, 13 Feb 2022 03:55:08 GMT", "bytes": 187170,
 "sha256": "c322a02a882b572e0275fa5dc0ef284c1540a19e1a85b9c5cf4092ec3cd39338",
 "saved_to": ".../sources/wayback-20220213035508-intellexa.com_"}
```

Text of the saved page (tags stripped, trimmed):

```
Intellexa - Create insights, win the digital race
001 / CORPORATE  002 / MEDIA  003 / INVESTIGATION DIVISION  004 / CYBER SECURITY DIVISION ...
WE DEVELOP AND INTEGRATE TECHNOLOGIES TO EMPOWER LEAs AND INTELLIGENCE AGENCIES TO HELP PROTECT COMMUNITIES
```

```bash
python3 -I $W commoncrawl intellexa.com --limit 3
```

```json
{"crawls_checked": ["CC-MAIN-2026-51", "CC-MAIN-2026-47", "CC-MAIN-2026-43"], "count": 0}
```

## Interpretation

- The domain is old (2004 captures are a different, small page: check before attributing early captures
  to the same company). The spyware-era site is visible from 2020 to 2022 with 200 pages.
- In February 2022 the site presented the company as a supplier to "LEAs and intelligence agencies".
- From 2024 the site only redirects (302/301), and from June 2026 the archive records 404. So: the site
  stopped serving content between 2022-02 and 2024-01 (narrow it with `snapshots --from 2022 --to 2024`),
  and the domain answered 404 by 2026-06-20.
- Common Crawl's last three crawls have nothing for the domain; that matches a dead site and adds nothing.

## notes.md and report.md

```
- F: intellexa.com in Feb 2022 described the company as developing technology for "LEAs and intelligence agencies" (Wayback 20220213035508, sources/wayback-20220213035508-intellexa.com_, sha256 c322a02a...)
- F: site redirects only from 2024-01-24; 404 from 2026-06-20 (sources/intellexa-yearly.json)
```

```
[3] intellexa.com home page as archived by the Internet Archive on 13 February 2022,
    https://web.archive.org/web/20220213035508/https://intellexa.com/ (retrieved 2026-12-19)
```

## Pitfalls met

- Rows with status `-` and mimetype `warc/revisit` are duplicates of an earlier capture, not new content.
- Cite the capture time (`memento_datetime`), not the date you fetched it.
- One capture can mix times: images and scripts on the page may come from other dates. For claims about
  text, use the HTML of the `raw` capture.
