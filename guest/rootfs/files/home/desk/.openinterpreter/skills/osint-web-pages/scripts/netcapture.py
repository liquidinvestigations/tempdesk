#!/usr/bin/env python3
"""netcapture.py - see the hidden JSON/XHR requests a web page makes, through a debug browser (Chrome DevTools Protocol).

Use it when the data you want is shown in the browser but is not in the page source: the page fetches it later
from an internal API. Capture those requests once, then call the same API with plain HTTP (page.py / urllib).

Commands:
  launch [--port 9222] [--headless]    start a SEPARATE Brave/Chromium with remote debugging and a throwaway
                                        profile (/tmp/cdp-profile-<port>), detached with setsid so it survives
                                        the shell; prints the pid and the DevTools endpoint
  tabs [--port]                         list the open tabs of the debug browser
  capture URL [--seconds 20]            open URL in a new tab and record every request for N seconds
  capture --tab TEXT [--seconds 60]     attach to an already open tab whose URL or title contains TEXT and record
                                        while you (or computer use) click around in it, e.g. "Show transcript"
     --out FILE      JSONL output (default <case>/sources/netcapture-<time>.jsonl if --case/OSINT_CASE, else
                     /home/desk/Desktop/netcapture-<time>.jsonl)
     --filter TEXT   keep only requests whose URL contains TEXT
     --all           keep images/fonts/stylesheets/media too (default: dropped)
     --no-bodies     do not save response bodies (default: saved for XHR/fetch/JSON responses, max 2 MB each)
  stop [--port]                         stop the debug browser started by `launch`

Each JSONL line: url, method, resource_type, request_headers, post_data (gzip/deflate request bodies are
decompressed), status, mime_type, response_headers, body. stdout gets a JSON summary of the API-like requests.

The desk's normal Brave (with the person's profile) cannot be attached to: Chromium refuses remote debugging on
the default profile. This browser has no cookies or logins: that is intended (passive, nothing tied to a person).
Sources: only the pages you open. Python 3 standard library only (built-in minimal WebSocket client).
"""
import argparse
import base64
import datetime as dt
import gzip
import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zlib

BROWSERS = ["/usr/bin/brave-browser-stable", "/opt/brave.com/brave/brave", "/usr/bin/brave-browser",
            "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"]
SKIP_TYPES = {"Image", "Font", "Stylesheet", "Media"}
MAX_BODY = 2_000_000


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def out(obj):
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    print()


def devtools(port, path, method="GET"):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


# ---------------------------------------------------------------- minimal WebSocket client (RFC 6455)
class WS:
    def __init__(self, url, timeout=60):
        u = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + ("?" + u.query if u.query else "")
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
                          .encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("websocket handshake failed")
            resp += chunk
        head, self.buf = resp.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise ConnectionError("websocket handshake refused: " + head.split(b"\r\n")[0].decode())

    def _recv_exact(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(1 << 16)
            if not chunk:
                raise ConnectionError("websocket closed")
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def send(self, text):
        data = text.encode()
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 1 << 16:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        hdr += mask
        self.sock.sendall(bytes(hdr) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self):
        """Return the next text message (str); handles fragmentation, ping and close."""
        parts = []
        while True:
            b1, b2 = self._recv_exact(2)
            op, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if b2 & 0x80 else None
            payload = self._recv_exact(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if op == 0x8:
                raise ConnectionError("websocket closed by browser")
            if op == 0x9:  # ping -> pong
                self.sock.sendall(bytes([0x8A, 0x80 | len(payload)]) + b"\0\0\0\0" + payload)
                continue
            if op in (0x1, 0x2, 0x0):
                parts.append(payload)
                if b1 & 0x80:
                    return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        try:
            self.sock.sendall(bytes([0x88, 0x80]) + b"\0\0\0\0")
            self.sock.close()
        except OSError:
            pass


class CDP:
    def __init__(self, ws_url):
        self.ws = WS(ws_url)
        self.next_id = 0
        self.events = []

    def call(self, method, params=None, timeout=30):
        self.next_id += 1
        mid = self.next_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)
        raise TimeoutError(method)

    def poll(self, seconds):
        self.ws.sock.settimeout(0.5)
        end = time.time() + seconds
        while time.time() < end:
            try:
                msg = json.loads(self.ws.recv())
            except (socket.timeout, TimeoutError):
                continue
            if "method" in msg:
                self.events.append(msg)
        self.ws.sock.settimeout(60)


# ---------------------------------------------------------------- commands
def find_browser(given):
    if given:
        return given
    for b in BROWSERS:
        if os.path.exists(b):
            return b
    die("no Brave/Chromium found; pass --browser PATH")


def cmd_launch(a):
    try:
        v = devtools(a.port, "/json/version")
        out({"retrieved_at": now(), "already_running": True, "port": a.port, "browser": v.get("Browser"),
             "devtools": v.get("webSocketDebuggerUrl")})
        return
    except OSError:
        pass
    profile = f"/tmp/cdp-profile-{a.port}"
    os.makedirs(profile, exist_ok=True)
    cmd = [find_browser(a.browser), f"--user-data-dir={profile}", f"--remote-debugging-port={a.port}",
           "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check",
           "--disable-gpu", "--password-store=basic", "--disable-background-networking", "--disable-component-update"]
    if a.headless:
        cmd.append("--headless=new")
    cmd.append("about:blank")
    log = open(os.path.join(profile, "launch.log"), "ab")
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    with open(os.path.join(profile, "launch.pid"), "w") as f:
        f.write(str(proc.pid))
    for _ in range(40):
        time.sleep(0.5)
        try:
            v = devtools(a.port, "/json/version")
            out({"retrieved_at": now(), "pid": proc.pid, "port": a.port, "profile": profile,
                 "browser": v.get("Browser"), "devtools": v.get("webSocketDebuggerUrl"),
                 "command": " ".join(cmd), "stop_with": f"netcapture.py stop --port {a.port}"})
            return
        except OSError:
            if proc.poll() is not None:
                break
    die(f"browser did not open port {a.port}; see {profile}/launch.log")


def cmd_tabs(a):
    try:
        tabs = devtools(a.port, "/json/list")
    except OSError:
        die(f"no debug browser on port {a.port}; run `netcapture.py launch` first")
    out({"retrieved_at": now(), "tabs": [{"id": t["id"], "title": t.get("title"), "url": t.get("url")}
                                         for t in tabs if t.get("type") == "page"]})


def decode_post(req):
    """Request body as text; gzip/deflate bodies (YouTube does this) are decompressed."""
    raw = None
    entries = req.get("postDataEntries") or []
    if entries and all("bytes" in e for e in entries):
        raw = b"".join(base64.b64decode(e["bytes"]) for e in entries)
    elif req.get("postData") is not None:
        pd = req["postData"]
        raw = pd.encode("utf-8") if any(ord(c) > 255 for c in pd) else pd.encode("latin-1")
    if raw is None:
        return None, None
    enc = None
    try:
        if raw[:2] == b"\x1f\x8b":
            raw, enc = gzip.decompress(raw), "gzip"
        elif raw[:1] == b"\x78":
            raw, enc = zlib.decompress(raw), "deflate"
    except (OSError, zlib.error):
        pass
    return raw.decode("utf-8", "replace"), enc


def cmd_capture(a):
    if not a.url and not a.tab:
        die("give a URL to open, or --tab TEXT to attach to an open tab")
    try:
        tabs = devtools(a.port, "/json/list")
    except OSError:
        die(f"no debug browser on port {a.port}; run `netcapture.py launch` first")
    created = False
    if a.tab:
        match = [t for t in tabs if t.get("type") == "page"
                 and (a.tab in (t.get("url") or "") or a.tab in (t.get("title") or ""))]
        if not match:
            die(f"no open tab matches {a.tab!r}; see `netcapture.py tabs`")
        target = match[0]
    else:
        target = devtools(a.port, "/json/new?about:blank", method="PUT")
        created = True
    cdp = CDP(target["webSocketDebuggerUrl"])
    cdp.call("Network.enable", {"maxPostDataSize": 1_000_000})
    cdp.call("Page.enable")
    if a.url:
        cdp.call("Page.navigate", {"url": a.url})
    print(f"recording for {a.seconds}s ...", file=sys.stderr)
    cdp.poll(a.seconds)

    reqs = {}
    for ev in cdp.events:
        m, p = ev["method"], ev.get("params", {})
        rid = p.get("requestId")
        if m == "Network.requestWillBeSent":
            r = p["request"]
            reqs[rid] = {"url": r["url"], "method": r["method"], "resource_type": p.get("type"),
                         "request_headers": r.get("headers"), "_req": r, "started": p.get("wallTime")}
        elif m == "Network.responseReceived" and rid in reqs:
            r = p["response"]
            reqs[rid].update({"status": r.get("status"), "mime_type": r.get("mimeType"),
                              "response_headers": r.get("headers"), "remote_ip": r.get("remoteIPAddress")})
            reqs[rid]["resource_type"] = p.get("type") or reqs[rid]["resource_type"]
        elif m == "Network.loadingFinished" and rid in reqs:
            reqs[rid]["_finished"] = True
        elif m == "Network.loadingFailed" and rid in reqs:
            reqs[rid]["error"] = p.get("errorText")

    case = a.case or os.environ.get("OSINT_CASE")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = a.out or (os.path.join(case, "sources", f"netcapture-{stamp}.jsonl") if case
                     else f"/home/desk/Desktop/netcapture-{stamp}.jsonl")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    kept, summary = 0, []
    with open(path, "w", encoding="utf-8") as f:
        for rid, r in reqs.items():
            if a.filter and a.filter not in r["url"]:
                continue
            if not a.all and r.get("resource_type") in SKIP_TYPES:
                continue
            if r["url"].startswith("data:"):
                continue
            req = r.pop("_req")
            if req.get("hasPostData") and not req.get("postData") and not req.get("postDataEntries"):
                try:
                    req["postData"] = cdp.call("Network.getRequestPostData", {"requestId": rid}).get("postData")
                except (RuntimeError, TimeoutError):
                    pass
            r["post_data"], r["post_encoding"] = decode_post(req)
            mime = (r.get("mime_type") or "").lower()
            textual = any(k in mime for k in ("json", "text/", "javascript", "xml", "x-www-form", "protobuf"))
            api_like = (r.get("resource_type") in ("XHR", "Fetch") or "json" in mime) and \
                not mime.startswith(("image/", "video/", "audio/", "font/"))
            if api_like and textual and r.pop("_finished", False) and not a.no_bodies:
                try:
                    b = cdp.call("Network.getResponseBody", {"requestId": rid})
                    body = b.get("body", "")
                    if b.get("base64Encoded"):
                        body = base64.b64decode(body).decode("utf-8", "replace")
                    r["body"] = body[:MAX_BODY]
                    r["body_truncated"] = len(body) > MAX_BODY
                except (RuntimeError, TimeoutError):
                    r["body"] = None
            r.pop("_finished", None)
            r["source_url"] = a.url or target.get("url")
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            kept += 1
            if api_like:
                summary.append({"method": r["method"], "status": r.get("status"), "type": r.get("resource_type"),
                                "mime": r.get("mime_type"), "url": r["url"][:300],
                                "post_bytes": len(r["post_data"] or ""), "body_bytes": len(r.get("body") or "")})
    if created and not a.keep_tab:
        try:
            devtools(a.port, f"/json/close/{target['id']}")
        except (OSError, json.JSONDecodeError):
            pass
    cdp.ws.close()
    out({"retrieved_at": now(), "source_url": a.url or target.get("url"), "requests_seen": len(reqs),
         "requests_saved": kept, "saved_to": path, "api_like_requests": summary,
         "next": "Read the JSONL; find the request that returns your data; replay it with plain HTTP "
                 "(same URL, method, post_data and the few headers it needs)."})


def cmd_stop(a):
    profile = f"/tmp/cdp-profile-{a.port}"
    try:
        pid = int(open(os.path.join(profile, "launch.pid")).read())
    except (OSError, ValueError):
        die(f"no launch.pid in {profile}; was it started with `netcapture.py launch --port {a.port}`?")
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    os.remove(os.path.join(profile, "launch.pid"))
    if a.wipe:
        time.sleep(1)
        shutil.rmtree(profile, ignore_errors=True)
    out({"retrieved_at": now(), "stopped_pid": pid, "profile_wiped": bool(a.wipe)})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("launch", help="start a separate debug Brave/Chromium (throwaway profile, detached)")
    x.add_argument("--port", type=int, default=9222)
    x.add_argument("--headless", action="store_true", help="no window (default: a normal window you can click in)")
    x.add_argument("--browser", help="browser binary (default: Brave, then Chromium)")
    x.set_defaults(f=cmd_launch)
    x = s.add_parser("tabs", help="list tabs of the debug browser")
    x.add_argument("--port", type=int, default=9222)
    x.set_defaults(f=cmd_tabs)
    x = s.add_parser("capture", help="record the network requests of a page")
    x.add_argument("url", nargs="?", help="URL to open in a new tab")
    x.add_argument("--tab", help="attach to an open tab whose URL or title contains this text instead")
    x.add_argument("--seconds", type=float, default=20)
    x.add_argument("--port", type=int, default=9222)
    x.add_argument("--out", help="JSONL output file")
    x.add_argument("--case", help="case folder; output goes to <case>/sources/ (default: $OSINT_CASE)")
    x.add_argument("--filter", help="keep only URLs containing this text")
    x.add_argument("--all", action="store_true", help="also keep images, fonts, stylesheets, media")
    x.add_argument("--no-bodies", action="store_true", help="do not save response bodies")
    x.add_argument("--keep-tab", action="store_true", help="leave the new tab open afterwards")
    x.set_defaults(f=cmd_capture)
    x = s.add_parser("stop", help="stop the debug browser started by launch")
    x.add_argument("--port", type=int, default=9222)
    x.add_argument("--wipe", action="store_true", help="also delete its throwaway profile")
    x.set_defaults(f=cmd_stop)
    a = p.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
