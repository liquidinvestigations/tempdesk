# Example: search in Firefox and read the results by computer use

Task: "Find the official text of H.R. 1 of the 119th Congress." Real run in a private desk, 2026-12-20.

**First choice is `web_search`**: it asks many engines at once and returns titles, URLs and snippets as
JSON in one call, without the screen. Search in Firefox when the person should see it, when you need one
engine's own view (filters, its news tab), or when `web_search` reports every engine blocked.

## 1. Search: put the query in the address, one shell command

DuckDuckGo takes the query in the URL, so there is no search box to find and click.

```bash
CU="interpreter-app tools builtin-cua-driver"; S=/home/desk/.openinterpreter/skills/desk-browsers/scripts/cu_state.py
$CU get_app_state --json '{"app":"firefox-esr"}' >/dev/null
$CU press_key --json '{"app":"firefox-esr","key":"ctrl+l"}' >/dev/null
$CU type_text --json '{"app":"firefox-esr","text":"https://duckduckgo.com/?q=congress.gov+H.R.+1+119th+congress+text"}' >/dev/null
$CU press_key --json '{"app":"firefox-esr","key":"Return"}' >/dev/null
sleep 6; $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --grep 'heading|›' --max 20
```

(In the real run these were four separate calls; one chained command does the same in one turn.)

## 2. Read the results

Real helper output:

```
app: Firefox ESR (firefox-esr) (pid 7947)
window: congress.gov H.R. 1 119th congress text at DuckDuckGo — Mozilla Firefox
address: congress.gov H.R. 1 119th congress text
screenshot: /home/desk/.config/Interpreter/sandbox/computer-use-firefox-esr-1247-1797773470984-1l42ej1rsv6.jpg
elements (11 matches; page only):
- [141] link "https://www.congress.gov › bill › 119th-congress › house-bill › 1" @(335,424) 371x18
- [144] heading "H.R.1 - 119th Congress (2025-2026): An act to provide for ..." @(424,458) 628x26
- [157] link "https://www.congress.gov › bill › 119th-congress › house-bill › 1 › text" @(352,574) 405x18
- [160] heading "Congress.gov" @(424,607) 628x27
- [176] heading "H.R. 1 (EH) - One Big Beautiful Bill Act - BILLS-119hr1eh - GovInfo" @(424,736) 628x27
- [192] heading "PDF One Hundred Nineteenth Congress of the United States of America" @(424,907) 628x26
...
```

DuckDuckGo shows each result as a URL line (`link "https://... › ..."`) and a title (`heading`); the title
also exists as a `link` with the same name, which is what you click. Results lower on the page are in
the tree too (y above 769 is below the visible area); no scrolling is needed to read them.

When the tree has no results (this happened once after opening the search in a **new tab**: the tree
still showed the previous tab's page), read the screenshot with `view_image` on the `screenshot:` path,
or close the extra tab with `ctrl+w` and read again. Prefer one tab.

## 3. Open a result

Click the title link by index, wait, read the new page:

```bash
$CU click --json '{"app":"firefox-esr","element_index":"145"}' >/dev/null; sleep 6
$CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --max 5
```

```
window: H.R.1 - 119th Congress (2025-2026): An act to provide for reconciliation pursuant to title II of H. Con. Res. 14. | Congress.gov | Library of Congress — Mozilla Firefox
address: www.congress.gov/bill/119th-congress/house-bill/1
```

The window title is the page title, the `address:` line is the page's URL (without `https://`). For the
page's text, `read_page` that URL: the state's tree is cut at about 12,000 characters.

## What to write

List each result with its title and full URL as shown (`https://www.congress.gov/bill/119th-congress/house-bill/1`),
the engine, the query, and the date of the search. Results differ by engine, region (DuckDuckGo chose
"Netherlands" for a Tor exit) and time.
