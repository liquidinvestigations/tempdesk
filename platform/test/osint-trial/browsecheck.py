#!/usr/bin/env python3
"""Stage 2 of the reachability trial: read the URLs that failed as a plain script request with the agent's own
`read_page` tool (tempdesk-browser MCP over stdio: a real Brave window, Cloudflare checkbox clicks).

    python3 -I browsecheck.py IN.jsonl OUT.jsonl [--parallel 3]

IN: the stage-1 JSON lines. Every URL whose verdict is not ok/parked/http-404/http-410 is read once.
OUT: one JSON line per URL: url, browser (content | blocked | could-not-read | timeout), chars, title, seconds.
Resumable: URLs already in OUT are skipped.
"""
import json, os, re, select, subprocess, sys, threading, time

IN, OUT = sys.argv[1], sys.argv[2]
PAR = int(sys.argv[sys.argv.index("--parallel") + 1]) if "--parallel" in sys.argv else 3
SKIP = {"ok", "parked", "http-404", "http-410"}
todo = [json.loads(l) for l in open(IN) if l.strip()]
todo = [r for r in todo if r["verdict"] not in SKIP]
done = {json.loads(l)["url"] for l in open(OUT)} if os.path.exists(OUT) else set()
todo = [r for r in todo if r["url"] not in done]

proc = subprocess.Popen(["/usr/local/bin/tempdesk-browser-mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=open("/tmp/browsecheck-mcp.log", "w"), text=True, bufsize=1)
lock, waiting, results = threading.Lock(), {}, {}


def send(obj):
    with lock:
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()


def reader():
    for line in proc.stdout:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if "id" in msg and msg["id"] in waiting:
            results[msg["id"]] = msg
            waiting[msg["id"]].set()


threading.Thread(target=reader, daemon=True).start()


def call(i, method, params, timeout):
    ev = threading.Event()
    waiting[i] = ev
    send({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
    ok = ev.wait(timeout)
    return results.pop(i, None) if ok else None


call(0, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "trial", "version": "1"}}, 60)
send({"jsonrpc": "2.0", "method": "notifications/initialized"})

sink = open(OUT, "a")
counter = iter(range(1, 10**9))


def classify(text):
    rec = {}
    if "BLOCKED BY A BOT CHECK" in text:
        rec["browser"] = "blocked"
    elif "COULD NOT READ:" in text:
        rec["browser"] = "could-not-read"
        rec["detail"] = text.split("COULD NOT READ:", 1)[1].strip().split("\n")[0][:200]
    else:
        body = text.split("\n\n", 1)[1] if "\n\n" in text else ""
        rec["browser"] = "content" if len(body.strip()) > 200 else "thin"
        rec["chars"] = len(body)
    m = re.match(r"## (.*)", text)
    rec["title"] = m.group(1)[:160] if m else None
    return rec


def read(urls):
    t0 = time.time()
    msg = call(next(counter), "tools/call", {"name": "read_page", "arguments": {
        "urls": urls, "goal": "reachability trial", "links": False}}, 120 + 60 * len(urls))
    if msg is None:
        return None, round(time.time() - t0, 1)
    text = "".join(c.get("text", "") for c in (msg.get("result") or {}).get("content", []))
    if msg.get("error") or (msg.get("result") or {}).get("isError"):
        return [{"browser": "error", "detail": (text or json.dumps(msg.get("error")))[:200]}] * len(urls), round(time.time() - t0, 1)
    blocks = [b for b in re.split(r"\n\n---\n\n(?=## |NOTE: )", text) if not b.startswith("NOTE: ")]
    if len(blocks) != len(urls):
        return "mismatch", round(time.time() - t0, 1)
    return [classify(b) for b in blocks], round(time.time() - t0, 1)


def emit(url, rec, seconds):
    sink.write(json.dumps(dict({"url": url, "seconds": seconds}, **rec), ensure_ascii=False) + "\n")
    sink.flush()


for i in range(0, len(todo), 6):
    urls = [r["url"] for r in todo[i:i + 6]]
    recs, sec = read(urls)
    if recs == "mismatch":
        for u in urls:
            one, s = read([u])
            emit(u, one[0] if isinstance(one, list) and one else {"browser": "timeout" if one is None else "mismatch"}, s)
        continue
    if recs is None:
        for u in urls:
            emit(u, {"browser": "timeout"}, sec)
        continue
    for u, rec in zip(urls, recs):
        emit(u, rec, sec)
print(json.dumps({"read": len(todo), "out": OUT}))
proc.terminate()
