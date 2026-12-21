#!/usr/bin/env python3
"""Stage 3: fill each catalogue query template with a sample query for its section and fetch it from this desk.

    python3 -I tplcheck.py CATALOGUE.json OUT.jsonl

A template passes when the answer is ok (tor.py verdicts) and holds the query text. Resumable.
"""
import json, os, re, sys, time, urllib.parse
import concurrent.futures as cf
sys.path.insert(0, "/home/desk/.openinterpreter/skills/osint-tor/scripts")
import tor  # noqa: E402

SAMPLES = [  # (section words, sample query)
    ("Domain and IP", "bellingcat.com"), ("DNS", "bellingcat.com"), ("Web History", "bellingcat.com"),
    ("Threat", "bellingcat.com"), ("Live Cyber", "bellingcat.com"), ("Email", "info@bellingcat.com"),
    ("Data Breach", "bellingcat.com"), ("Username", "bellingcat"), ("Phone", "+442079460000"),
    ("Geospatial", "Athens"), ("Vehicle", "Toyota Corolla"), ("Company", "Intellexa"), ("Job", "investigative journalist"),
    ("Academic", "spyware"), ("Expert", "spyware"), ("Code", "osint"), ("GitHub", "osint"), ("Image", "Eiffel Tower"),
    ("Video", "Predator spyware"), ("Data and Statistics", "population Greece"), ("Infographics", "population"),
]
DEFAULT = "Intellexa"


def sample_for(section):
    for words, q in SAMPLES:
        if words.lower() in section.lower():
            return q
    return DEFAULT


cat = json.load(open(sys.argv[1]))
OUT = sys.argv[2]
done = {json.loads(l)["url"] for l in open(OUT)} if os.path.exists(OUT) else set()
todo = [r for r in cat if r.get("query_template") and r["url"] not in done]


def one(r):
    q = sample_for(r["section"])
    url = r["query_template"].replace("{query}", urllib.parse.quote(q))
    t0 = time.time()
    status, final, headers, body, err = tor.get(url, timeout=40)
    v = tor.classify(status, headers, body, err)
    text = body[:600_000].decode("utf-8", "replace").lower()
    echoed = q.lower() in text or urllib.parse.quote(q).lower() in text or q.split("@")[0].lower() in text
    return {"url": r["url"], "example": url, "query": q, "verdict": v, "status": status,
            "echoed": echoed, "pass": v == "ok" and echoed, "seconds": round(time.time() - t0, 1)}


with open(OUT, "a") as sink, cf.ThreadPoolExecutor(8) as pool:
    for res in pool.map(one, todo):
        sink.write(json.dumps(res, ensure_ascii=False) + "\n")
        sink.flush()
print(json.dumps({"checked": len(todo)}))
