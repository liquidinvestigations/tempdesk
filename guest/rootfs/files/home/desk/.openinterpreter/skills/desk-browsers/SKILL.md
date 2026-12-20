---
name: desk-browsers
description: "Use before any browser or computer-use step on the desk: opening or reading a web page, searching the web, a bot check (Cloudflare 'Just a moment...', 'Verify you are human'), clicking or typing in Firefox, downloading a file, taking a screenshot as evidence, driving the agent browser (browser_* tools) or reading pages with read_page. Says which browser and which tool fits each job, and has full worked flows with real output in examples/."
---

# Browsers on the desk: which one, which tool, and how

Checked in a private desk (Tor) on 2026-12-20. Read the example for a step before you do it the first
time: each one is a full flow with the exact calls and what they printed.

## Two browsers, two owners

| Browser | Whose | How you use it | Good for |
|---|---|---|---|
| **Firefox ESR** | the person's; the desk's default browser, already open at the start | computer use (`interpreter-app tools builtin-cua-driver ...`), app name `firefox-esr` | pages the person should see, bot checks that the agent browser fails, downloads, uploads, forms, screenshots for evidence |
| **Brave, the agent browser** | yours; a separate window, started on the first call, closed after 15 idle minutes | the `tempdesk-browser` MCP tools: `read_page`, `browser_*`, `web_search` | reading many pages as Markdown, PDFs, clicking through a site by accessibility refs, network requests |

Do not drive the agent browser by computer use, and do not drive Firefox with the `browser_*` tools: each
set of tools reaches only its own browser. Opening an address with `launch_app` `urls` or `xdg-open`
lands in Firefox (the default browser).

## Which tool for which job

| Job | First choice | Then |
|---|---|---|
| find pages about something | `web_search` (many engines at once, results as JSON) | Firefox: DuckDuckGo by computer use (examples/02) |
| read a page or PDF as text | `read_page` (up to 6 URLs; `find`, `offset`, `page_start` for long ones; examples/04) | `fetch` (no browser), osint-web-pages `page.py` |
| page says BLOCKED BY A BOT CHECK | Firefox by computer use, click the checkbox (examples/01) | archived copy (osint-archives), later retry, osint-tor ladder |
| click through a site, fill a form, read the result | `browser_navigate` / `browser_snapshot` / `browser_click` / `browser_type` (examples/03) | Firefox by computer use |
| something the person should see or keep open | Firefox by computer use | |
| download a file | `curl -L -o` or `read_page` for PDFs; a file only a browser gets: Firefox (examples/05) | |
| screenshot as evidence | the `get_app_state` screenshot of Firefox, or `browser_take_screenshot` (examples/05) | |
| a page's hidden API | osint-web-pages `netcapture.py`, or `browser_network_requests` | |

## Computer use on Firefox: the rules that save calls

- The app name is **`firefox-esr`** (`"Firefox ESR"` also matches). It is open from the start; if not,
  `launch_app {"path": "/usr/bin/firefox-esr https://example.org/"}` (a `path` with the address works; `app`
  plus `urls` goes through xdg-open and does not report the window).
- **Always pipe `get_app_state` through the helper.** Its raw answer is 2,000-7,000 tokens (every menu and
  toolbar). The helper prints the window title (= page title), the address bar, the tabs, a bot check with
  the index of its checkbox, the screenshot path, and the page's controls with their `element_index`:
  ```bash
  CU="interpreter-app tools builtin-cua-driver"; S=/home/desk/.openinterpreter/skills/desk-browsers/scripts/cu_state.py
  $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S                 # summary + first 40 controls
  $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --grep 'pdf|text' # only matching controls
  $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --text           # plus the page's text lines
  ```
- **Read the state first.** Key presses and typing sent before any `get_app_state` of the window in this
  turn can be dropped ("no app state cached"): start every chain with `get_app_state ... >/dev/null`.
- **Open an address in the current tab:** `get_app_state`, `press_key ctrl+l`, `type_text` the address, `press_key Return`,
  `sleep 5` (Tor: 8-10), then the helper. Chain them in **one** shell command with `>/dev/null` after the
  actions. Prefer one tab: after `ctrl+t` the accessibility tree can keep showing the old tab's page, so
  the helper lists the wrong page (the window title is still right). Close extra tabs with `ctrl+w`.
- **`run_steps` does not exist here**, although the driver's hints suggest it ("Send known next actions in
  one run_steps call"): the call fails with "Tool 'run_steps' was not found". Chain single calls in one
  shell command instead. Ignore the hints' `next_call: get_window_state` as well; use `get_app_state`.
- Click links, buttons and checkboxes **by `element_index`** from the latest helper output. Indices change
  after every action that changes the page: read again before the next click.
- `effect: "unverifiable"` in an action's answer is normal. It does not mean the action failed; read the
  state to see what happened. Do not repeat a click or a typed text before you have read the state.
- A search result page (DuckDuckGo, Google) may expose no result links in the tree. Read the screenshot
  (`view_image` on the `screenshot:` path), or use `web_search` for the results and Firefox only to open one.
- The tree is cut at about 12,000 characters. For the full text of a page use `read_page` on its address,
  or ctrl+s in Firefox to save it.
- Firefox's own prompts ("... wants to access apps and services on devices connected to your local
  network", camera, location, notifications) appear in the helper as a `browser prompt:` line with the
  indices of Block and Allow. Click **Block**: a page has no business on the desk's own network. (Cloudflare's
  check used to trigger the local-network prompt; Firefox now skips it for Cloudflare's domains.)
- Bot checks: click the checkbox once, wait 5-10 s, read again. A second click after a failure rarely helps;
  go to the next route. Never try to solve an image CAPTCHA.

## The agent browser (tempdesk-browser MCP)

- `read_page {"urls": [...], "goal": "..."}` returns Markdown per page with a `version`; continue a long
  page with `offset` + `version`, find a passage with `find`, read PDF pages 51-100 with `page_start: 51`.
- `browser_navigate`, then `browser_snapshot` (a YAML tree with `ref=` ids), then `browser_click
  {"target": "<ref>"}` / `browser_type {"target": "<ref>", "text": "...", "submit": true}`. Snapshots of big
  pages are long: pass `depth` (e.g. 6) or read the saved snapshot file with grep.
- `browser_tabs {"action": "new", "url": "..."}` opens a tab; at most 6 tabs are kept.
- `agent_browser_close` frees about 0.6 GiB when you are done browsing.

## Examples

- `examples/01-firefox-open-page-bot-check.md`: open congress.gov in Firefox by computer use, pass Cloudflare's "Verify you are human" with one click by element_index, read the title.
- `examples/02-firefox-search-results.md`: a DuckDuckGo search in Firefox, reading results when the tree has none, and why `web_search` comes first.
- `examples/03-agent-browser-mcp.md`: Google search with `browser_navigate` / `browser_snapshot` / `browser_type`, tabs, what a Cloudflare page looks like there.
- `examples/04-read-page-long-pdf-blocked.md`: `read_page` on a long page (`find`, `offset`), a PDF window (`page_start`), and a BLOCKED answer with its next routes.
- `examples/05-firefox-download-and-evidence.md`: click a link in Firefox, download a PDF, move it into the case, record it and a screenshot with `evidence.py file`.
- `scripts/cu_state.py`: the get_app_state filter (`--help`).
