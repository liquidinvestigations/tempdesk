# Example: download a file from a page in Firefox, keep it and a screenshot as evidence

Task: "Keep the PDF of the enacted text of H.R. 1 (119th Congress) in the case." Real run in a private
desk, 2026-12-20, case folder made with `evidence.py init "browser flow test"`.

## Shortest route: get the file's URL, then fetch it

A download link is a URL. When you have it, `curl -L -o` (normal desk) or `read_page` (a PDF's text,
works over Tor and through bot checks) needs no clicking. Ways to the URL:

- `read_page` on the page lists its links (with `links: true`, the default); look for `.pdf`.
- In Firefox, the link's target shows in the status bar when the link has focus (see step 2).
- The site's own pattern: congress.gov enacted texts are `https://www.congress.gov/119/plaws/publ21/PLAW-119publ21.pdf`.

Use Firefox for the download when the file needs the browser's session (a cookie after a bot check, a
login the person did) or when curl is refused.

## 1. Find the link on the page

On `www.congress.gov/bill/119th-congress/house-bill/1/text` the screenshot showed
"Text available as: USLM | TXT (1MB) | PDF (946KB)", but those links were **not in the accessibility
tree**: the helper found only the heading.

```bash
$CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --grep '946|uslm|txt|download|available'
```

```
elements (1 match; page only):
- [239] heading "Text available as:" @(558,199) 99x16
```

What did not work, and cost 15 calls in the real run:
- `scroll` with an `element_index` (about 20 s per call, moved the page little);
- clicks at coordinates estimated from the screenshot (nothing happened; the screenshot is not always at
  screen scale). The `@(x,y)` of an element in the helper output **is** in screen points (the centre of
  the element), so a coordinate click at those values hits it; estimates from the image may not.

What worked: focus the control just before the links, then `Tab` until the status bar shows the PDF's
address, then `Return`.

```bash
$CU click --json '{"app":"firefox-esr","element_index":"231"}' >/dev/null   # the "versions" combo box
for i in 1 2 3 4; do $CU press_key --json '{"app":"firefox-esr","key":"Tab"}' >/dev/null; done
$CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --max 3      # then view_image the screenshot:
# the status bar read www.congress.gov/119/plaws/publ21/PLAW-119publ21.pdf
$CU press_key --json '{"app":"firefox-esr","key":"Return"}' >/dev/null; sleep 8
```

To scroll a page, click an empty part of it once (`click` with x,y of blank page area), then
`press_key Page_Down` / `Page_Up`; read again after each.

## 2. Save the PDF

The PDF opened in Firefox's own viewer in a new tab:

```
window: untitled - PLAW-119publ21.pdf — Mozilla Firefox
address: www.congress.gov/119/plaws/publ21/PLAW-119publ21.pdf
```

The viewer's toolbar is not in the tree. `ctrl+s` opens "Save As" with the file name and the Downloads
folder filled in; `Return` saves:

```bash
$CU press_key --json '{"app":"firefox-esr","key":"ctrl+s"}' >/dev/null; sleep 3
$CU press_key --json '{"app":"firefox-esr","key":"Return"}' >/dev/null; sleep 4
ls -l /home/desk/Downloads/
# -rw-r--r-- 1 desk desk 968588 Dec 20 13:37 PLAW-119publ21.pdf
```

The `ctrl+s` answer confirms the dialog (`"appeared: window ... \"Save As - untitled - PLAW-119publ21.pdf\""`).
A link that downloads directly (no viewer) lands in `/home/desk/Downloads/` without a dialog.

## 3. Move it into the case and record it

`evidence.py` options go **after** the subcommand (`evidence.py file PATH --case DIR ...`), or set
`export OSINT_CASE=DIR` once. `evidence.py --case DIR file ...` fails ("invalid choice").

```bash
C=/home/desk/Desktop/browser-flow-test; E=/home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py
mv /home/desk/Downloads/PLAW-119publ21.pdf $C/sources/
python3 -I $E file $C/sources/PLAW-119publ21.pdf --case $C \
  --source-url https://www.congress.gov/119/plaws/publ21/PLAW-119publ21.pdf --note "H.R.1 enacted text, saved from Firefox"
```

```json
{"record": {"type": "file", "source_url": "https://www.congress.gov/119/plaws/publ21/PLAW-119publ21.pdf",
  "bytes": 968588, "sha256": "42f86c3d408bccb1a663c11a51a90d207b3dbc25e689240da51726154be51c8b",
  "path": "sources/PLAW-119publ21.pdf", "id": "E001"}}
```

## 4. A screenshot as evidence

Every `get_app_state` saves a JPEG of the Firefox window; the helper prints its path. Copy it into
`evidence/` and record it with the page's URL:

```bash
SHOT=$($CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --max 1 | awk '/^screenshot:/{print $2}')
cp "$SHOT" $C/evidence/ && python3 -I $E file "$C/evidence/$(basename "$SHOT")" --case $C \
  --source-url https://www.congress.gov/119/plaws/publ21/PLAW-119publ21.pdf --note "Firefox showing the PDF"
```

Real result: `E002`, 69,288 bytes, sha256 `4187fa04...5917`. It shows the Firefox window only (no clock or
desktop). For a full page, `browser_take_screenshot {"fullPage": true}` in the agent browser, or
Firefox's own "Take Screenshot" (ctrl+shift+s), which saves into Downloads.

## What to write

> PDF of Public Law 119-21 (H.R. 1), https://www.congress.gov/119/plaws/publ21/PLAW-119publ21.pdf,
> saved 2026-12-20 13:37 UTC, 968,588 bytes, sha256 42f86c3d...c8b (evidence E001).
