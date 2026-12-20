# Example: read_page on a long page, a long PDF, and a page behind a bot check

Real runs in a private desk, 2026-12-20. `read_page` opens each URL in a fresh tab of the agent browser
and returns Markdown, at most about 32,000 bytes per call for all pages together.

## 1. A long page: read, find, continue

```
read_page {"urls": ["https://en.wikipedia.org/wiki/Library_of_Congress"], "goal": "founding year and first collection"}
```

The answer starts with `## <title>`, the URL, then the text (6 s). A page longer than the budget ends
with a note naming the `offset` and `version` to continue from.

Jump to what you need with `find` (a literal, case-insensitive):

```
read_page {"urls": ["https://en.wikipedia.org/wiki/Library_of_Congress"], "find": "1800"}
```

```
[find "1800": 15 of 15 matches from offset 0 are shown. The page has 15 matches in 115,087 characters. Version 49fad567cebe0be2.]

[match at 2207, text from 2007 to 2411]
...| Established | April 24, 1800 |...
```

A repeated call for the same URL within 30 minutes reads the kept text (0.01 s), not the network.
Continue the full text from where the first answer stopped:

```
read_page {"urls": ["https://en.wikipedia.org/wiki/Library_of_Congress"], "offset": 31594, "version": "49fad567cebe0be2"}
```

Pass `version` exactly as given: it proves the offsets refer to the same text.

## 2. A long PDF: 50 pages per call

```
read_page {"urls": ["https://www.congress.gov/119/bills/hr1/BILLS-119hr1enr.pdf"]}
```

```
[The text covers PDF pages 1 to 50 of 330 only. Call read_page with {"urls": ["https://www.congress.gov/119/bills/hr1/BILLS-119hr1enr.pdf"], "page_start": 51} for the next pages.]

H. R. 1
One Hundred Nineteenth Congress
of the
United States of America
...
```

```
read_page {"urls": ["https://www.congress.gov/119/bills/hr1/BILLS-119hr1enr.pdf"], "page_start": 51}
```

The first try of this call answered:

```
COULD NOT READ: refused: 'www.congress.gov' does not resolve: [Errno -3] Temporary failure in name resolution
```

That is Tor's DNS failing for a moment, not a block: the same call 10 s later returned pages 51-100. Retry
a DNS or timeout error once before you move on. To find one passage in a 330-page PDF, combine
`find` with `page_start` windows, or save the file (`curl -L -o`, or Firefox, examples/05) and use
`pdftotext` + `grep`.

## 3. A page that stays on a bot check

From a Tor exit that Cloudflare refused, the answer is:

```
## https://www.congress.gov/
https://www.congress.gov/

BLOCKED BY A BOT CHECK: https://www.congress.gov/. The page stayed on its bot check for 45 s after 2 click(s)
on its checkbox. This call has no source text from this page. Do not use this page as a source. Other ways
to its text, in this order: an archived copy (osint_wayback, skill osint-archives) ...
```

`read_page` had already clicked the checkbox twice; calling it again at once rarely helps. In order:

1. Firefox by computer use (examples/01): one click on the checkbox passed the same check there.
2. The newest archived copy: osint-archives `examples/blocked-page-via-archive-mcp.md`.
3. `read_page` again about 10 minutes later (new Tor circuit, another exit).

Measured the same day over Tor, a fresh agent browser per read: congress.gov passed `read_page` 14 of 16
times (the 2 failures on two exits that refused the check); Firefox with one click passed it too.

## Cite

The URL as read, the date, and for a PDF the page numbers (`H. R. 1—51` is printed page 51). If a
passage matters, keep the file itself (examples/05) and hash it.
