import json, re, time, urllib.request, collections
import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))) + "/"
T = ROOT + "tmp/osint-trial/"
n = [json.loads(l) for l in open(T + "normal.jsonl")] + [json.loads(l) for l in open(T + "private.jsonl")]
osd = {}
for r in n:
    if r.get("opensearch"): osd.setdefault(r["opensearch"], set()).add(r["url"])
out = {}
for u, sites in osd.items():
    try:
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"})
        x = urllib.request.urlopen(req, timeout=20).read(200_000).decode("utf-8", "replace")
        tpl = None
        for m in re.finditer(r"<Url\b([^>]*)>", x, re.I):
            a = dict(re.findall(r'([\w:]+)\s*=\s*"([^"]*)"', m.group(1)))
            if a.get("type", "").startswith("text/html") and "{searchTerms}" in a.get("template", ""):
                tpl = a["template"].replace("&amp;", "&").replace("{searchTerms}", "{query}")
                tpl = re.sub(r"\{[\w:]+\?\}", "", tpl); break
        for s in sites: out[s] = tpl
    except Exception as e:
        for s in sites: out[s] = None
    time.sleep(0.5)
json.dump(out, open(T + "opensearch.json", "w"), indent=0)
print(len(osd), "descriptors;", sum(1 for v in out.values() if v), "sites with an html template")
