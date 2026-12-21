---
name: osint-catalogue
description: "Use when no other osint-* skill covers a source, or to find more resources for a task: the 1,404 entries of the awesome-osint list (search engines, people, e-mail, phone, Telegram, maps, vehicles, data, threat intelligence, ...) with whether each loaded from a normal and a private desk, tested search URLs, install recipes for the tools, and the steps that only the person can take (accounts, payments, Telegram bots, extensions)."
---

# The awesome-osint catalogue

`references/awesome-osint/README.md` is the list as published (jivoi/awesome-osint, commit a31c2c6, CC BY-SA 4.0).
`references/catalogue.json` has one record per entry, with what a desk can do with it. `references/reachability.md`
is the trial table: every entry, loaded or not, from a normal and from a private desk on 2026-12-21.

Use the osint-* skill of a source family first (index in osint-investigation). Come here for what they do not cover,
or for a second source.

```bash
K="python3 -I /home/desk/.openinterpreter/skills/osint-catalogue/scripts/catalogue.py"
$K find telegram search          # entries whose name, description, section or URL hold all the words
$K section                       # the 72 sections with their entry counts
$K section "phone number"        # the entries of one section
$K show ao0336                   # one record in full: reach, query_template, template_check, how, next_steps
$K probe ao0336 ao0465           # fetch them now from this desk and classify the answer
```

The same script is the MCP tool `osint_catalogue` (`{"args": ["find", "telegram", "search"]}`).

## A record

| Field | Meaning |
|---|---|
| `kind` | website, tool-repo, telegram-bot, telegram-channel, browser-extension, mobile-app, video, reading |
| `normal`, `private` | `reach` on that desk kind: `script` (a plain request worked), `browser` (only `read_page` worked), `bot-check` (`read_page` stayed on a check), `unreachable`, `dead` (DNS gone, parked, 404/410). `verdict` is the plain request's classification (tor.py verdicts) |
| `access` | `query-url` (a tested search URL), `install` (a tool), `browse`, `account`, `paid`, `api`, `person` (needs the person: Telegram, extension, phone) |
| `query_template` | a URL that searches this resource; put the URL-encoded words in `{query}` |
| `template_check` | the template filled with a sample query, per desk: `pass` (answered and showed the query), `no-echo` (answered, results drawn by JavaScript: use `read_page`), or the block verdict |
| `how` | the command or tool call that uses the resource from this desk |
| `next_steps` | what to suggest to the person when the agent cannot finish it alone |
| `repo` | for GitHub tools: stacks (python, node, go, ...), release count, archived, stars, licence |
| `readme_line` | the entry's line in the verbatim list |

Results change. Before you rely on one, `probe` it from this desk. A plain request that fails can still work with
`read_page` (JavaScript, Cloudflare checkbox).

## Using an entry

1. **query-url.** Fill `query_template`. If `template_check` for this desk kind is `pass`, `curl`, `fetch` or
   `page.py` get the results. Otherwise use `read_page`. Save what you cite with `evidence.py url`.
2. **browse.** `read_page` the address. For forms and clicks, `browser_navigate` and `browser_snapshot`
   (desk-browsers examples/03). For a bot check that `read_page` does not pass, Firefox ESR by computer use
   (desk-browsers examples/01).
3. **install.** Follow `how`: a venv in the case folder with `uv`, `git clone` into `$CASE/tools/`, or a release
   binary. The desk has no Go, Rust, .NET, Java, PHP, Ruby compiler or Docker. Read the tool's README for its command.
   Tools that call many sites from the desk get rate-limited from both desk kinds (examples/02).
4. **telegram-bot, browser-extension, mobile-app, account, paid.** Do every part the agent can (find, read, prepare
   the query). Put the rest in the report's "Next steps for you" (below) and go on with the task.
5. **unreachable or dead.** Try the same entry from the other route (`read_page`, an archived copy with
   `wayback.py closest`, the site's onion address from `onion`), then another entry of the same section.

On a private desk, an entry with `private.reach` `unreachable` and `normal.reach` `script` refuses Tor. Use the
osint-tor ladder, a skill script that reaches the same data (examples/04), or list it for the person as reachable
from a normal desk.

## Next steps for you (what the person can do)

Do not stop to ask. Finish what the desk can do, then write the steps in the report's `## Next steps for you`
section (`evidence.py init` makes it) and repeat them briefly in the closing message. One step per item:

- **what** to do and **where** (the address, from `url` or the record's `next_steps`),
- **what it would answer** for this investigation,
- **what to bring back** (an API key pasted in the chat, a file to upload to the desk, a screenshot, a bot's answer),
- **cost or wait**, when the page states one.

| Situation | Step to suggest |
|---|---|
| Account or API key | Sign up at the address in Firefox ESR. Paste the key in the chat; the agent uses it for this task's commands only and keeps it out of files. |
| Paid data or a subscription | The pricing page, what the data would answer, and the cheapest option the page shows. The person decides and pays. |
| Telegram bot | Open `t.me/<bot>` in their own Telegram (web.telegram.org works in Firefox ESR), send the prepared query, paste the answer back. |
| Telegram group or a closed account | Join or follow it from their own account. The agent reads public channels with `social.py telegram`. |
| Browser extension | Install it in Firefox ESR from addons.mozilla.org when a Firefox version exists. It is deleted with the desk. |
| Phone app | Use it on their phone. |
| Image CAPTCHA or a check the agent did not pass | Open the address in Firefox ESR on the desk and pass it there. |
| A site that refuses Tor | Open it from a normal desk, which shows the server's address to the site. |
| A request to send (data access, registry extract, FOI, a question to a press office) | A draft of the message with the recipient's address; the person sends it from their own mail. |
| A tool the desk cannot run (Docker, a compiler, Windows) | The tool's page and the command to run on their own machine. |

## Sections and the skills that already cover them

| Sections | Skill to use first |
|---|---|
| General, Meta, Privacy, Speciality, National search engines | `web_search` (osint-web-pages) |
| Web History and Website Capture | osint-archives |
| Domain and IP, DNS | osint-domains-ip |
| Company Research | osint-companies |
| Major Social Networks, Social Media Tools, Username Check | osint-social-media |
| Image Search, Image Analysis | osint-media-forensics |
| Video Search | osint-youtube |
| Academic, Expert Search | osint-academic |
| Geospatial, Maritime | osint-geolocation, osint-transport |
| News, News Digest, Fact Checking | osint-news |
| Dark Web, VPN, Browsers, Privacy and Encryption | osint-tor |
| Everything else (e-mail, phone, Telegram search, people, vehicles, jobs, pastebins, code, files, data and statistics, threat intelligence, monitoring) | this catalogue |

## Trial of 2026-12-21

Every entry fetched once from each desk kind, then read with `read_page` when the plain request failed.

| reach | normal desk | private desk (Tor) |
|---|---:|---:|
| script (plain request) | 1,054 | 950 |
| browser (`read_page` only) | 124 | 140 |
| bot-check | 100 | 143 |
| unreachable | 101 | 149 |
| dead | 25 | 22 |

- 1,030 entries worked from both desk kinds, 148 only from a normal desk, 60 only from a private desk, 166 from neither.
- 198 entries have a search URL. Filled with a sample query, 108 answered with the query in the page from a normal
  desk and 96 from a private desk; 50 more answered but draw their results with JavaScript (`read_page`).
- 162 tool repositories: 81 Python, 9 Node (install as in examples/02), 15 Go, Rust or .NET (release binaries,
  examples/03), 5 Docker, Ruby or PHP (not on the desk), 52 without an install file (lists, data, documentation).
- 53 Telegram bots, 6 browser extensions: the person's steps.
- 15 sites announce an onion address (`onion` field).

## Examples

- `examples/01-find-and-query.md`: find a Telegram channel search engine, read its results with the tested template, read a found channel.
- `examples/02-install-a-tool.md`: install Holehe from the catalogue's recipe, a missing dependency, and what rate limits do to its answer.
- `examples/03-next-steps-for-the-person.md`: a report section that turns catalogue records into steps for the person.
- `examples/04-refused-on-a-private-desk.md`: OpenSanctions' site refuses Tor; the osint-companies route reaches the same data.
- `references/reachability.md`: the trial table, by section.
