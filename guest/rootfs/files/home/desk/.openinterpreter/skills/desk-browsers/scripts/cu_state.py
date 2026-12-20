#!/usr/bin/env python3
"""cu_state.py - make a computer-use get_app_state answer short enough to read.

get_app_state returns 2,000-7,000 tokens per call (every menu, button and section of the window). Pipe it
through this script and read 20-40 lines instead:

    CU="interpreter-app tools builtin-cua-driver"
    S=/home/desk/.openinterpreter/skills/desk-browsers/scripts/cu_state.py
    $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S
    $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --grep 'search|result' --max 60
    $CU get_app_state --json '{"app":"firefox-esr"}' | python3 -I $S --text      # also the page's text lines

It prints the window title, the address bar, the tabs, a bot check if one shows (with the index of its
checkbox), the screenshot path, and the page's controls with their element_index (browser toolbars and
menus are left out unless --all). Indices are valid only until the next action. Standard library only.
"""
import argparse
import json
import re
import sys

ELEMENT = re.compile(r'^\s*- \[(\d+)\] ([a-z][a-z ]*?) "((?:[^"\\]|\\.)*)"(.*)$')
TEXT = re.compile(r'^\s*- (static|label|heading|image|paragraph|text)(?: [^=]*)? = "((?:[^"\\]|\\.)*)"')
VALUE = re.compile(r'value="((?:[^"\\]|\\.)*)"')
BOX = re.compile(r'@\((-?\d+),(-?\d+)\) (\d+)x(\d+)')
CHECK_TITLES = re.compile(r"just a moment|attention required|verify you are human|security check|"
                          r"checking your browser|ddos-guard|are you a robot|captcha|access denied", re.I)
CHECK_BOX = re.compile(r"verify|human|robot|captcha|challenge|cloudflare|turnstile", re.I)
CHROME_ROLES = {"menu", "menu bar", "menu item", "tool bar", "page tab list", "toggle button", "frame",
                "scroll pane", "internal frame", "panel"}
CONTAINERS = {"section", "list", "list item", "landmark", "form", "panel", "scroll pane", "table", "row", "cell",
              "grouping", "document web"}
OBJ = "\ufffc"  # the object-replacement character that accessibility values are full of


def clean(s):
    """Without object-replacement and icon-font (private use) characters."""
    s = s.replace(OBJ, "").replace('\\"', '"')
    return "".join(ch for ch in s if not "\ue000" <= ch <= "\uf8ff").strip()


def parse(state):
    """(text of the state, screenshot path) from the JSON that get_app_state prints."""
    try:
        data = json.loads(state)
    except json.JSONDecodeError:
        return state, ""
    texts, shot = [], ""
    for c in data.get("content", []):
        t = c.get("text", "") if isinstance(c, dict) else ""
        m = re.search(r"Image content is available at: (\S+)", t)
        if m:
            shot = m.group(1)
        else:
            texts.append(t)
    shot = shot or (data.get("imagePaths") or [""])[0]
    return "\n".join(texts), shot


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--grep", help="only elements (and text lines) matching this regex, case-insensitive")
    ap.add_argument("--max", type=int, default=40, help="most elements shown (default 40)")
    ap.add_argument("--text", action="store_true", help="also print the page's text lines (static, labels, headings)")
    ap.add_argument("--all", action="store_true", help="include the browser's own toolbars, tabs and menus")
    a = ap.parse_args()
    raw = sys.stdin.read()
    text, shot = parse(raw)
    if "Computer Use state" not in text:
        print(raw.strip()[:2000])  # an error or another tool's answer: show it as it is
        return 1
    want = re.compile(a.grep, re.I) if a.grep else None

    window = (re.search(r'^Window: "(.*)", App: ', text, re.M) or [None, ""])[1]
    app = (re.search(r"^App=(.*)$", text, re.M) or [None, ""])[1]
    interactive = text.split("<interactive_elements>", 1)[-1].split("</interactive_elements>", 1)[0]
    tree = text.split("<app_state>", 1)[-1]

    elements, seen = [], set()
    doc_index = None
    for line in (interactive + "\n" + tree).splitlines():
        m = ELEMENT.match(line)
        if not m:
            continue
        idx, role, name, rest = int(m.group(1)), m.group(2), clean(m.group(3)), m.group(4)
        if role == "document web" and doc_index is None:
            doc_index = idx
        if idx in seen:
            continue
        seen.add(idx)
        value = clean((VALUE.search(rest) or [None, ""])[1])
        box = BOX.search(rest)
        disabled = "enabled=false" in rest
        elements.append((idx, role, name, value, box.group(0) if box else "", disabled))
    elements.sort()

    address = next((v for i, r, n, v, b, d in elements
                    if r in ("combo box", "entry") and re.search(r"address|search with", n, re.I)), "")
    tabs = [(i, n) for i, r, n, v, b, d in elements if r == "page tab"]
    page = [e for e in elements if a.all or (doc_index is not None and e[0] > doc_index)
            or (doc_index is None and e[1] not in CHROME_ROLES)]
    # Containers without a name, and a list item that only wraps the link after it, say nothing.
    names = {(e[0], e[2]) for e in page}
    page = [e for e in page if not (e[1] in CONTAINERS and not e[2])
            and not (e[1] == "list item" and (e[0] + 1, e[2]) in names)]

    print(f"app: {app}")
    print(f"window: {window}")
    if address:
        print(f"address: {address}")
    if len(tabs) > 1 or a.all:
        print("tabs: " + "; ".join(f"[{i}] {n}" for i, n in tabs))
    # Firefox's own prompts (permissions, "wants to access ... your local network") sit before the page in the
    # tree; their "Remember my choice" checkbox is not a bot check.
    in_page = [e for e in elements if doc_index is None or e[0] > doc_index]
    chrome_buttons = {e[2]: e[0] for e in elements if doc_index is not None and e[0] < doc_index and e[1] == "button"}
    if "Allow" in chrome_buttons and "Block" in chrome_buttons:
        print(f'browser prompt: Firefox asks for a permission: [{chrome_buttons["Block"]}] Block, '
              f'[{chrome_buttons["Allow"]}] Allow (screenshot shows the question; a local-network request: Block)')
    boxes = [e for e in in_page if e[1] == "check box" and CHECK_BOX.search(e[2] + " " + e[3])]
    if CHECK_TITLES.search(window) or boxes:
        if not boxes and CHECK_TITLES.search(window):
            boxes = [e for e in in_page if e[1] == "check box"]
        where = ", ".join(f'[{i}] check box "{n}" {b}' for i, r, n, v, b, d in boxes) or "no checkbox exposed yet"
        print(f"bot check: the page shows a check ({where}). Click the checkbox by element_index once, wait 5-10 s, "
              f"read again; see desk-browsers examples/01")
    if shot:
        print(f"screenshot: {shot}")

    shown = [e for e in page if not want or want.search(f"{e[1]} {e[2]} {e[3]}")]
    print(f"elements ({len(shown)} match{'es' if len(shown) != 1 else ''}"
          f"{', first ' + str(a.max) if len(shown) > a.max else ''}; page only{'' if not a.all else ' + browser'}):")
    for i, r, n, v, b, d in shown[:a.max]:
        extra = f' value="{v[:80]}"' if v and v != n else ""
        print(f'- [{i}] {r} "{n[:100]}"{extra}{" (disabled)" if d else ""} {b}'.rstrip())
    if a.text:
        lines = []
        for line in tree.splitlines():
            m = TEXT.match(line)
            if m and clean(m.group(2)) and (not want or want.search(m.group(2))):
                lines.append(f"{m.group(1)}: {clean(m.group(2))[:200]}")
        print(f"text ({len(lines)} lines):")
        print("\n".join(lines[:a.max * 2]))
        if "accessibility tree truncated" in tree:
            print("(the state's tree was cut by the driver: for the full text use read_page on the URL)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
