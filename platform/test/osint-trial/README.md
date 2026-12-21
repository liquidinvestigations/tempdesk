# The awesome-osint reachability trial

These scripts build the desk skill `osint-catalogue` (`references/catalogue.json`, `references/reachability.md`)
from a trial on real desks of test-user. Work files go in `tmp/osint-trial/` (not tracked).
Drive the desks with `platform/test/testdesk.py`; run a normal and a private desk at the same time.

| Step | Where | Command |
|---|---|---|
| 1. Entries | here | `python3 -I platform/test/osint-trial/parse.py SKILL/references/awesome-osint/README.md tmp/osint-trial/entries.json`, then copy it to `SKILL/references/catalogue.json` (the probe reads that file) |
| 2. Plain requests | each desk | `put` catalogue.py and catalogue.json into the skill folder; `exec --bg` `catalogue.py probe --all --workers 16 --timeout 30 --out /home/desk/Desktop/osint-trial/<kind>.jsonl` (private: `--workers 24 --timeout 45`), then `get` the file to `tmp/osint-trial/` |
| 3. GitHub tools | here | `python3 -I platform/test/osint-trial/gh.py` (repo manifests, releases, archived; public pages, 1.5 s apart) |
| 4. OpenSearch | here | `python3 -I platform/test/osint-trial/opensearch.py` (needs step 2 files) |
| 5. Build | here | `python3 -I platform/test/osint-trial/build.py` (writes catalogue.json and reachability.md) |
| 6. Templates | each desk | `put` the built catalogue.json and `tplcheck.py`; run `tplcheck.py catalogue-built.json <kind>-templates.jsonl` from `/home/desk/Desktop/osint-trial` |
| 7. Browser | each desk | `put` `browsecheck.py`; run `browsecheck.py <kind>.jsonl <kind>-browser.jsonl` from `/home/desk/Desktop/osint-trial` (the MCP server reads `.env` from its working directory, so `cd` first; use a runner script with `exec --bg`) |
| 8. Build again | here | `get` the `-templates` and `-browser` files, then step 5 |

Every desk-side step appends JSON lines and skips URLs already in its output, so a stopped run resumes.
`mcpcall.py SERVER TOOL 'JSON'` makes one MCP tool call on a desk (used for the skill's examples).

Timing on 2026-12-21: step 2 takes about 7 minutes per desk; step 7 reads one batch of up to 6 pages at a
time through the agent's own `read_page` (one browser per desk), about 1 to 2 hours on a private desk.
