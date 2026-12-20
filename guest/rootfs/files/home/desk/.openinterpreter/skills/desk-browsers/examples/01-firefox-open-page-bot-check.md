# Example: open a page in Firefox by computer use and pass a Cloudflare check

Task: "What is the title of the congress.gov home page?" from a private desk (Tor). `read_page` had
answered `BLOCKED BY A BOT CHECK` for this address on some Tor exits; Firefox with one click on the
checkbox gets through. Real run, 2026-12-20.

## 1. Open the address in the current tab

Firefox is open (the person's browser). One shell command: read the state (actions sent before a first
read can be dropped), focus the address bar, type, Enter, wait, read the state through the helper.

```bash
CU="interpreter-app tools builtin-cua-driver"; S=/home/desk/.openinterpreter/skills/desk-browsers/scripts/cu_state.py
$CU get_app_state --json '{"app":"firefox-esr"}' >/dev/null
$CU press_key --json '{"app":"firefox-esr","key":"ctrl+l"}' >/dev/null
$CU type_text --json '{"app":"firefox-esr","text":"https://www.congress.gov/"}' >/dev/null
$CU press_key --json '{"app":"firefox-esr","key":"Return"}' >/dev/null
sleep 10; $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --max 15
```

Each action answers with `"effect": "unverifiable"` and a hint to call `run_steps` or `get_window_state`.
That is normal: `>/dev/null` drops it, and the state read at the end shows what happened. (`run_steps`
is not available on this desk.)

If Firefox was not running, start it with the address in `path` (this form reports the window; `app` +
`urls` goes through xdg-open and returns `"windows": []`):

```bash
$CU launch_app --json '{"path":"/usr/bin/firefox-esr https://www.congress.gov/"}'
```

## 2. The page is a bot check

The state's first element is the window, titled with the challenge page:

```
- [0] frame "Just a moment... — Mozilla Firefox" ...
```

The helper prints a `bot check:` line with the checkbox's `element_index` (here it was `[56]`). If it
says "no checkbox exposed yet", the widget is still loading: wait 5 s and read again.

## 3. Click the checkbox once, by index

```bash
$CU click --json '{"app":"firefox-esr","element_index":"56"}'; sleep 6
$CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --max 12
```

The click's answer (real):

```json
{"delivery": {"mode": "background"}, "effect": "unverifiable", "route": "accessibility",
 "summary": "Clicked element [56] (pid 7947)."}
```

The state after 6 s (real helper output):

```
app: Firefox ESR (firefox-esr) (pid 7947)
window: Congress.gov | Library of Congress — Mozilla Firefox
address: www.congress.gov
screenshot: /home/desk/.config/Interpreter/sandbox/computer-use-firefox-esr-1247-1797773268007-4cx1odbbhux.jpg
elements (91 matches, first 12; page only):
- [46] link "skip to main content" @(82,42) 164x33
- [51] link "Congress.gov" @(211,118) 282x26
- [54] link "Advanced Searches" @(453,118) 143x18
- [56] link "Browse" @(583,118) 54x18
- [59] link "Legislation" @(884,132) 57x14
- [61] link "Congressional Record" @(994,132) 118x14
...
```

The check passed with that one click. The page title is the window title without " — Mozilla Firefox".
Note that `[56]` is now a different element (a link): indices belong to one state only.

## 4. If it does not pass

- A `browser prompt:` line (Firefox asking for a local-network or other permission) is not part of the
  check: click its **Block** index, then read again. Do not click its "Remember my choice" checkbox.

- The window still shows "Just a moment..." after 10 s: read the state again (the checkbox may have been
  replaced by a new one) and click the new index **once** more.
- Still blocked: this Tor exit is refused. Go on with the osint-tor ladder: an archived copy
  (osint-archives `examples/blocked-page-via-archive-mcp.md`), the site's API, or a retry about 10 minutes
  later on another exit. Do not keep clicking, and never try an image CAPTCHA.

## What to write

> The congress.gov home page title is "Congress.gov | Library of Congress" (read in Firefox on
> 2026-12-20 after a Cloudflare check; https://www.congress.gov/).
