import json, re, sys
src, out = sys.argv[1], sys.argv[2]
lines = open(src, encoding="utf-8").read().splitlines()
sec = sub = None; entries = []; skip = {"Table of Contents", "Contributing", "Credits", "License"}
for i, l in enumerate(lines, 1):
    m = re.match(r"^(#{2,3}) (?:\[↑\]\([^)]*\) )?(.*)", l)
    if m:
        name = re.sub(r"^[^\w]+", "", m.group(2)).strip()
        if m.group(1) == "##": sec, sub = name, None
        else: sub = name
        continue
    if not sec or any(s in sec for s in skip): continue
    m = re.match(r"^\s*[*-] \[([^\]]+)\]\((https?://[^)\s]+)\)\s*[-–:]?\s*(.*)$", l)
    if not m: continue
    name, url, desc = m.groups()
    entries.append({"id": f"ao{len(entries)+1:04d}", "section": sec if not sub else f"{sec} / {sub}",
                    "name": name.strip(), "url": url, "description": desc.strip(), "readme_line": i})
json.dump(entries, open(out, "w"), ensure_ascii=False, indent=0)
print(len(entries), "entries;", len({e['url'] for e in entries}), "unique urls")
