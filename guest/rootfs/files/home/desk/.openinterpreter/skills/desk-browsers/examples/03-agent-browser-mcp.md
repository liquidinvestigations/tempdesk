# Example: click through a site in the agent browser (browser_* tools)

Task: "Search for the Library of Congress web archives and open the first result." Real run in a
private desk, 2026-12-20. The agent browser is a Brave window of its own on the desk, started by the
first call (about 10-15 s the first time).

## 1. Navigate

```
browser_navigate {"url": "https://duckduckgo.com/html/?q=library+of+congress+web+archives"}
```

```
### Page
- Page URL: https://html.duckduckgo.com/html/?q=library+of+congress+web+archives
- Page Title: library of congress web archives at DuckDuckGo
### Snapshot
- [Snapshot](../.cache/tempdesk-agent-browser/playwright-output/page-2026-12-20T13-40-04-071Z.yml)
```

DuckDuckGo's `html/` version has no scripts and a small tree; it works over Tor more often than the
full page. The answer links the snapshot as a file; `browser_snapshot` prints it.

## 2. Snapshot, then click by ref

```
browser_snapshot {"depth": 8}
```

```yaml
  - generic [ref=f1e15]:
    - generic [ref=f1e17]:
      - heading [level=2] [ref=f1e18]:
        - link "Collections with Web Archives - Library of Congress" [ref=f1e19] [cursor=pointer]:
          - /url: https://www.loc.gov/web-archives/collections/
```

The region list (60 `option` lines) came before the results: `depth` limits nesting, not length. For a
long page, grep the snapshot file instead of printing it:
`grep -n 'link "' /home/desk/.cache/tempdesk-agent-browser/playwright-output/page-*.yml | head -40`.

```
browser_click {"target": "f1e19", "element": "first search result"}
```

```
- Page URL: https://www.loc.gov/web-archives/collections/
- Page Title: Just a moment...
- HTTP status: 403
```

## 3. A bot check in the agent browser

`browser_snapshot` of that page showed Cloudflare's interstitial:

```yaml
      - heading "www.loc.gov" [level=1] [ref=f2e5]
      - heading "Performing security verification" [level=2] [ref=f2e6]
      - paragraph [ref=f2e7]: This website uses a security service to protect against malicious bots. ...
        - code [ref=f2e17]: a6cf0eac6a88e526        # the Ray ID
```

`browser_tabs {"action": "new", "url": "https://www.congress.gov/"}` gave the same (`Just a moment...`,
403). The `browser_*` tools do **not** click the Cloudflare checkbox (a synthetic click is refused
anyway). Next routes, in order:

1. `read_page` on the same URL: it waits for the check and clicks the checkbox with the desk's real
   pointer (passes on most Tor exits).
2. Firefox by computer use (`examples/01`).
3. An archived copy (osint-archives).

## 4. Tabs, status, closing

```
agent_browser_status {}
```

```json
{"running": true, "cdp_port": 44153, "pid": 13339, "sidecar": true, "idle_seconds": 2.6,
 "tabs": ["https://www.loc.gov/web-archives/collections/", "https://www.congress.gov/"]}
```

At most 6 tabs are kept (the oldest are closed). When you are done browsing, `agent_browser_close {}`
("The agent browser is closed.") frees about 0.6 GiB; the next call starts it again.

## Which tool when

- You need the **text** of a page: `read_page`, not navigate + snapshot (it returns Markdown, handles
  PDFs and bot checks, and is one call).
- You need to **act** on a page (a search form, a filter, "load more", a cookie wall): `browser_navigate`,
  `browser_snapshot`, `browser_click` / `browser_type {"target": "<ref>", "text": "...", "submit": true}` /
  `browser_select_option`, then `browser_snapshot` again (refs change after the page changes).
- You need the **requests** a page makes (a hidden API): `browser_network_requests`, or osint-web-pages
  `netcapture.py`.
