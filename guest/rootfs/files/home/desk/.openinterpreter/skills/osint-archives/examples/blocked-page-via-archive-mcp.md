# Example: a page blocked by a bot check, read from its newest archived copy (MCP tool form)

Question: "What is the title of the congress.gov home page?" `read_page` came back
`BLOCKED BY A BOT CHECK` (Cloudflare over Tor), so the archive is the next route (osint-tor ladder).

## The MCP tool takes the command line as a list

`osint_wayback` runs `wayback.py` with `args` as its command line: subcommand first, then the
positional values, and every option and its value as **separate items**. The date option of `closest` is
`--at YYYYMMDD[hhmmss]`. There is no `--date`, and a date written as a second positional value is refused.

```
osint_wayback {"args": ["closest", "https://www.congress.gov/", "--at", "20261219"]}
```

Wrong forms (each one costs a call):

```
{"args": ["closest", "https://www.congress.gov/", "--date", "2026-12-19"]}   -> unrecognized arguments: --date
{"args": ["closest", "https://www.congress.gov/", "2026-12-19"]}             -> unrecognized arguments: 2026-12-19
{"args": ["closest https://www.congress.gov/"]}                                -> invalid choice (one string)
```

The same from the shell: `python3 -I $W closest https://www.congress.gov/ --at 20261219`.

## Output (real run, 2026-12-20)

```json
{
 "query": "https://www.congress.gov/",
 "at": "20261219",
 "closest": {
  "status": "204",
  "available": true,
  "url": "http://web.archive.org/web/20261220060943/https://www.congress.gov/",
  "timestamp": "20261220060943",
  "raw_url": "https://web.archive.org/web/20261220060943id_/https://www.congress.gov/"
 }
}
```

`closest` returns the capture nearest the date, which can be after it (here 06:09 UTC the next day).
Its `status` is the status of the capture's HTTP response as recorded by the archive.

## Fetch the capture as archived

Use `raw` with the `timestamp` from `closest`, not curl on `raw_url`: `raw` saves the file into the case,
records its sha256, and works over Tor in the same way.

```
osint_wayback {"args": ["raw", "https://www.congress.gov/", "20261220060943", "--out-dir", "/home/desk/Desktop/<case>/sources"]}
```

```json
{
 "status": 200,
 "memento_datetime": "Sun, 20 Dec 2026 06:09:43 GMT",
 "content_type": "text/html; charset=UTF-8",
 "bytes": 440328,
 "sha256": "13d80b1d8739dad8f4af75aecbd376d566f32e52cf1b3752ad44d82149435c60",
 "saved_to": "/home/desk/Desktop/<case>/sources/wayback-20261220060943-www.congress.gov_"
}
```

Then read what you need from the file:

```bash
grep -o '<title[^>]*>[^<]*</title>' /home/desk/Desktop/<case>/sources/wayback-20261220060943-www.congress.gov_
# <title>Congress.gov | Library of Congress</title>
```

For the page's text as Markdown, `read_page` the `url` (the archive's own page, usually no bot check) or
`convert_to_markdown` the saved file (markitdown).

## What to write

> The congress.gov home page title is "Congress.gov | Library of Congress" (Wayback Machine capture of
> 2026-12-20 06:09:43 UTC, https://web.archive.org/web/20261220060943/https://www.congress.gov/,
> sha256 13d80b1d...; the live page showed a Cloudflare bot check over Tor).

Say that it is an archived copy, give its time, and that the live page could not be read and why.
