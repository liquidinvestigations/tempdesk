#!/usr/bin/env python3
"""testdesk: start, inspect and drive desks of the account test-user, from a machine on the tempdesk WireGuard.

    tmp/pw-venv/bin/python platform/test/testdesk.py <command> [args]

Needs TEST_USERS=1 (install.sh then makes test-user; its password and TOTP secret are in platform.env) and
the deployment's kubeconfig. It acts only on desks whose owner is test-user: every command that names a desk
checks the owner with `desks list` first and refuses anything else. Nothing here works on a real user's desk.

Commands (DESK is a desk id, or `-` for test-user's newest desk):

  start [--kind private|normal]      log in as test-user and start a desk; prints its id when it is ready
  list                               test-user's desks (from `desks list`)
  end DESK | --all                   end one or all of test-user's desks
  exec DESK [--user desk] CMD...     run a shell command in the desk (root, or the desk user with its X display)
                                     and print its output; stdin is /dev/null, limit 115 s (use --bg for longer)
  exec DESK --bg LOG CMD...          start CMD detached (setsid), output to LOG in the desk
  shell DESK [--user desk]           a line-by-line shell: each line is one exec (no TTY, no interactive programs)
  put DESK LOCAL REMOTE              copy a local file into the desk (up to ~1 MB, base64 over the console)
  get DESK REMOTE LOCAL              copy a file out of the desk (in 120 KB pieces, checked with sha256)
  shot DESK [OUT.jpg]                screenshot of the desk's screen (default tmp/testdesk/<desk>.jpg)
  windows DESK                       the visible windows: id, title, geometry
  x DESK XDOTOOL-ARGS...             run xdotool on the desk's display, e.g. `x - key ctrl+l`, `x - type hello`
  say DESK [--new] TEXT | --file F   type a message into the agent app and send it (--new: a new session first)
  agent DESK [--chars N] [--wait S]  the agent's latest session as text: messages, tool calls, outputs;
                                     --wait S polls up to S seconds for the turn to complete first
  applog DESK [PATTERN]              the agent app's log lines (grep -E PATTERN)
  view DESK                          open the desk in a local browser window, logged in as test-user

The desk's serial console takes one command at a time and has no TTY: a command that reads stdin would
swallow the following commands, so every command runs with </dev/null. Screenshots use the Pillow of the
markitdown venv in the guest; files go through base64 on the console, so keep them small.
"""
import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acceptance as A  # noqa: E402  (config.env, platform.env, login(); exits without test accounts)

ROOT = A.ROOT
OWNER = "test-user"
STATE = ROOT / "tmp/testdesk"
SESSION = STATE / "test-user-session.json"
DESKS = f"https://desks.{A.DOMAIN}"
KUBECONFIG = str(A.DEPLOY / "kubeconfig")
EXEC_LIMIT = 115  # desks exec gives up after 120 s
X_ENV = "env DISPLAY=:1 HOME=/home/desk XDG_RUNTIME_DIR=/run/user/1000"


# ---------------------------------------------------------------- cluster side
def kube(*args, timeout=150):
    env = dict(os.environ, KUBECONFIG=os.environ.get("KUBECONFIG", KUBECONFIG))
    p = subprocess.run(["kubectl", "-n", "desks", "exec", "deploy/desks", "-c", "desks", "--", "desks", *args],
                       capture_output=True, text=True, timeout=timeout, env=env)
    if p.returncode != 0 and not p.stdout:
        sys.exit(f"desks {args[0]}: {p.stderr.strip()}")
    return p.stdout


def desks():
    """[{slot, id, owner, kind, state, ...}] from `desks list`."""
    out = []
    for line in kube("list").splitlines():
        if line.startswith("slot="):
            out.append(dict(kv.split("=", 1) for kv in line.split() if "=" in kv))
    return out


def own(desk):
    """The id of a test-user desk; `-` is the newest. Refuses any other owner."""
    mine = [d for d in desks() if d.get("owner") == OWNER]
    if desk == "-":
        if not mine:
            sys.exit("test-user has no running desk (testdesk.py start)")
        return sorted(mine, key=lambda d: d.get("started", ""))[-1]["id"]
    for d in desks():
        if d.get("id") == desk:
            if d.get("owner") != OWNER:
                sys.exit(f"desk {desk} belongs to {d.get('owner')}, not {OWNER}: refused")
            return desk
    sys.exit(f"no running desk {desk}")


def run(desk, cmd, user=None, timeout=EXEC_LIMIT):
    """Output of `cmd` in the desk (root, or `user` with the X display). stdin is always /dev/null."""
    if user:
        cmd = f"runuser -u {shlex.quote(user)} -- {X_ENV} sh -c {shlex.quote(cmd)}"
    wrapped = f"timeout {timeout} sh -c {shlex.quote(cmd)} </dev/null"
    out = kube("exec", desk, wrapped, timeout=timeout + 30)
    return out[:-1] if out.endswith("\n") else out


def run_script(desk, code, *args, user=None, timeout=EXEC_LIMIT):
    """Run a Python script (text) in the desk without a file: base64 on the command line."""
    b = base64.b64encode(code.encode()).decode()
    argv = " ".join(shlex.quote(a) for a in args)
    return run(desk, f'python3 -I -c "$(echo {b} | base64 -d)" {argv}', user=user, timeout=timeout)


def fetch(desk, remote):
    """The bytes of a file in the desk: gzipped in the desk, then read in 120 KB pieces (the console keeps only
    the last few hundred KB of output), each as base64 lines; the whole is checked with sha256."""
    r = shlex.quote(remote)
    tmp = f"/tmp/.testdesk-get-{os.getpid()}.gz"
    head = run(desk, f"test -r {r} || {{ echo NOFILE; exit; }}; sha256sum < {r} | cut -c1-64; "
                     f"gzip -9c {r} > {tmp} && stat -c %s {tmp}").split()
    if not head or head[0] == "NOFILE" or len(head) < 2:
        sys.exit(f"cannot read {remote} in the desk")
    want, size, piece = head[0], int(head[1]), 120_000
    data = b""
    for i in range((size + piece - 1) // piece):
        out = run(desk, f"dd if={tmp} bs={piece} skip={i} count=1 2>/dev/null | base64 -w76")
        data += base64.b64decode("".join(out.split()))
    run(desk, f"rm -f {tmp}")
    data = gzip.decompress(data)
    if hashlib.sha256(data).hexdigest() != want:
        sys.exit(f"{remote}: the copy is damaged (sha256 differs)")
    return data


# ---------------------------------------------------------------- web side (test-user's session)
def browser_page(pw, headless=True):
    """A page logged in as test-user at the desks board, reusing the saved session when it is still valid."""
    b = pw.chromium.launch(executable_path=A.CHROMIUM, headless=headless)
    ctx = b.new_context(storage_state=str(SESSION) if SESSION.exists() else None,
                        viewport=None if not headless else {"width": 1400, "height": 900})
    page = ctx.new_page()
    page.goto(DESKS + "/", wait_until="load")
    if page.url.startswith(A.AUTH):
        A.login(page, OWNER, A.env["TEST_USER_PASSWORD"], A.env["TEST_USER_TOTP_SECRET"], start=page.url)
        page.wait_for_url(re.compile(rf"{re.escape(DESKS)}/.*"), timeout=30000)
        STATE.mkdir(parents=True, exist_ok=True)
        ctx.storage_state(path=str(SESSION))
        os.chmod(SESSION, 0o600)
    return b, page


def api(page, path, body):
    return page.evaluate("""async ([path, body]) => { const r = await fetch(path, {method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Tempdesk-Action': '1'}, body: JSON.stringify(body)});
        return {status: r.status, body: await r.text()}; }""", [path, body])


# ---------------------------------------------------------------- commands
def cmd_start(a):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b, page = browser_page(pw)
        r = api(page, "/api/desks", {"kind": a.kind, "slot": 0})
        b.close()
    if r["status"] != 200:
        sys.exit(f"start refused ({r['status']}): {r['body'].strip()} (running: {len(desks())})")
    desk = json.loads(r["body"])["id"]
    for _ in range(60):
        d = next((d for d in desks() if d["id"] == desk), None)
        if d and d.get("state") == "running":
            break
        time.sleep(2)
    print(desk)


def cmd_list(a):
    for d in desks():
        if d.get("owner") == OWNER:
            print(" ".join(f"{k}={d[k]}" for k in ("id", "kind", "state", "clients", "rss_mib", "started") if k in d))


def cmd_end(a):
    from playwright.sync_api import sync_playwright
    ids = [d["id"] for d in desks() if d.get("owner") == OWNER] if a.all else [own(a.desk)]
    if not ids:
        print("no desks of test-user")
        return
    with sync_playwright() as pw:
        b, page = browser_page(pw)
        for desk in ids:
            r = api(page, f"/api/desks/{desk}/end", {})
            print(desk, "ended" if r["status"] == 200 else f"{r['status']} {r['body'].strip()}")
        b.close()


def cmd_exec(a):
    desk = own(a.desk)
    rest = list(a.cmd)
    while rest and rest[0] in ("--user", "--bg") and len(rest) > 1:  # options written after DESK
        setattr(a, rest[0][2:], rest[1]); rest = rest[2:]
    if not rest:
        sys.exit("exec: a command to run")
    cmd = " ".join(rest)
    if a.bg:
        log = shlex.quote(a.bg)
        inner = f"setsid nohup sh -c {shlex.quote(cmd)} >{log} 2>&1 </dev/null & echo started, output in {log}"
        print(run(desk, inner, user=a.user))
    else:
        print(run(desk, cmd, user=a.user))


def cmd_shell(a):
    desk = own(a.desk)
    who = a.user or "root"
    print(f"desk {desk} as {who}: one command per line, no TTY; Ctrl-D to leave", file=sys.stderr)
    while True:
        try:
            line = input(f"{desk}:{who}$ ")
        except EOFError:
            print()
            return
        if line.strip():
            print(run(desk, line, user=a.user))


def cmd_put(a):
    desk = own(a.desk)
    data = Path(a.local).read_bytes()
    b = base64.b64encode(gzip.compress(data)).decode()
    if len(b) > 1_400_000:
        sys.exit("too big for the console (about 1 MB compressed at most): split it or fetch it from inside")
    chunks = [b[i:i + 60000] for i in range(0, len(b), 60000)]
    tmp = f"/tmp/.testdesk-put-{os.getpid()}"
    run(desk, f"rm -f {tmp}")
    for c in chunks:
        run(desk, f"printf %s {c} >> {tmp}")
    r = shlex.quote(a.remote)
    print(run(desk, f"base64 -d {tmp} | gunzip > {r} && rm -f {tmp} && chmod 644 {r} && ls -la {r}"))


def cmd_get(a):
    desk = own(a.desk)
    Path(a.local).write_bytes(fetch(desk, a.remote))
    print(f"{a.local}: {Path(a.local).stat().st_size} bytes")


SHOT_PY = """
from PIL import ImageGrab
import base64, io
im = ImageGrab.grab(xdisplay=":1").convert("RGB")
buf = io.BytesIO(); im.save(buf, "JPEG", quality=60)
print(base64.b64encode(buf.getvalue()).decode())
"""


def cmd_shot(a):
    desk = own(a.desk)
    b = base64.b64encode(SHOT_PY.encode()).decode()
    out = run(desk, f'/opt/tempdesk-tools/uv/markitdown-mcp/bin/python -I -c "$(echo {b} | base64 -d)"', user="desk")
    path = Path(a.out or STATE / f"{desk}.jpg")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(base64.b64decode(out.strip().splitlines()[-1]))
    except Exception:
        sys.exit(f"no screenshot: {out[:300]}")
    print(path)


def cmd_windows(a):
    desk = own(a.desk)
    print(run(desk, 'for w in $(xdotool search --onlyvisible --name .); do '
                    'eval $(xdotool getwindowgeometry --shell $w); '
                    'echo "$w ${WIDTH}x${HEIGHT}+$X+$Y $(xdotool getwindowname $w)"; done', user="desk"))


def cmd_x(a):
    desk = own(a.desk)
    print(run(desk, "xdotool " + " ".join(shlex.quote(x) for x in a.args), user="desk"))


SAY_SH = r"""
w=$(xdotool search --onlyvisible --name '^Interpreter$' | head -1)
[ -n "$w" ] || { echo "the agent app's window is not open"; exit 1; }
xdotool windowactivate --sync "$w"; sleep 0.5
eval $(xdotool getwindowgeometry --shell "$w")
if [ "$NEW" = 1 ]; then xdotool key ctrl+n; sleep 1.5; xdotool mousemove $((X+WIDTH/2+130)) $((Y+300)) click 1
else xdotool mousemove $((X+WIDTH/2+130)) $((Y+HEIGHT-125)) click 1; fi
sleep 0.3; xdotool type --delay 6 --file "$F"; sleep 0.3; xdotool key Return; echo sent
"""


def cmd_say(a):
    desk = own(a.desk)
    text = Path(a.file).read_text() if a.file else " ".join(a.text)
    if not text.strip():
        sys.exit("nothing to say")
    text = " ".join(text.split())  # one line: a newline in the composer would send early
    b = base64.b64encode(text.encode()).decode()
    f = f"/tmp/.testdesk-say-{os.getpid()}"
    run(desk, f"echo {b} | base64 -d > {f} && chmod 644 {f}")
    # Before the first message the composer sits in the middle of an empty session, not at the bottom.
    fresh = run(desk, "ls /home/desk/.openinterpreter/sessions 2>/dev/null | head -1").strip() == ""
    print(run(desk, f"NEW={1 if a.new or fresh else 0} F={f} sh -c {shlex.quote(SAY_SH)}", user="desk"))
    run(desk, f"rm -f {f}")
    # Return once the agent has the message, so a following `agent --wait` reads this turn, not the last one.
    probe = text[:60]
    for _ in range(12):
        if run_script(desk, SEEN_PY, probe).strip() == "yes":
            return
        time.sleep(3)
    print("the message did not show up in the agent's session within 36 s (look with `shot`)", file=sys.stderr)


SEEN_PY = r"""
import json, glob, os, sys
files = sorted(glob.glob('/home/desk/.openinterpreter/sessions/*/*/*/*.jsonl'), key=os.path.getmtime)
seen = False
if files:
    last_user = ''
    for l in open(files[-1]):
        try: p = json.loads(l).get('payload', {})
        except Exception: continue
        if p.get('type') == 'message' and p.get('role') == 'user':
            last_user = ' '.join(c.get('text', '') for c in p.get('content', []) if isinstance(c, dict))
    seen = sys.argv[1] in last_user
print('yes' if seen else 'no')
"""


AGENT_PY = r"""
import json, glob, os, sys
N = int(sys.argv[1]); WAIT = float(sys.argv[2])
import time
end = time.time() + WAIT
def latest():
    files = sorted(glob.glob('/home/desk/.openinterpreter/sessions/*/*/*/*.jsonl'), key=os.path.getmtime)
    return files[-1] if files else None
def done(f):
    last = None
    for l in open(f):
        try: o = json.loads(l)
        except Exception: continue
        p = o.get('payload', {})
        t = p.get('type') or o.get('type')
        if t in ('task_started', 'task_complete', 'turn_aborted') or (t == 'message' and p.get('role') == 'user'):
            last = t
    return last in ('task_complete', 'turn_aborted')
f = latest()
while WAIT and time.time() < end and (not f or not done(f)):
    time.sleep(5); f = latest()
if not f:
    print('no agent session yet'); sys.exit()
def s(x):
    x = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)
    return x if len(x) <= N else x[:N] + f' [... {len(x) - N} more chars]'
print('SESSION', f)
for l in open(f):
    try: o = json.loads(l)
    except Exception: continue
    p = o.get('payload', {}); t = p.get('type') or o.get('type')
    if t == 'message' and p.get('role') in ('user', 'assistant'):
        txt = ' '.join(c.get('text', '') for c in p.get('content', []) if isinstance(c, dict) and 'text' in c)
        if txt.startswith('<environment_context>') or (txt.startswith('<workstation-context>') and len(txt) < 120):
            continue
        print('\n## ' + p['role'] + ': ' + s(txt))
    elif t in ('function_call', 'custom_tool_call'):
        print('\n>> ' + str(p.get('name')) + ' ' + s(p.get('arguments') or p.get('input')))
    elif t in ('function_call_output', 'custom_tool_call_output'):
        out = p.get('output')
        if isinstance(out, list):
            out = ' '.join(c.get('text', '[image]') if isinstance(c, dict) else str(c) for c in out)
        print('<< ' + s(out))
    elif t in ('task_complete', 'turn_aborted'):
        print(f'\n[{t}]')
print('\n[the turn is ' + ('complete]' if done(f) else 'still running]'))
"""


def cmd_agent(a):
    desk = own(a.desk)
    wait = min(a.wait, EXEC_LIMIT - 10)
    print(run_script(desk, AGENT_PY, str(a.chars), str(wait)))
    left = a.wait - wait
    while left > 0:  # longer waits: poll again
        out = run_script(desk, AGENT_PY, "0", str(min(left, EXEC_LIMIT - 10)))
        left -= EXEC_LIMIT - 10
        if "turn is complete" in out:
            print(run_script(desk, AGENT_PY, str(a.chars), "0"))
            break


def cmd_applog(a):
    desk = own(a.desk)
    pat = shlex.quote(a.pattern or ".")
    print(run(desk, f"cat $(ls -t /home/desk/.config/interpreter/logs/session-*.log | grep -v agent | head -1)"
                    f" | grep -E {pat} | tail -{a.lines} | cut -c1-{a.width}"))


def cmd_view(a):
    from playwright.sync_api import sync_playwright
    desk = own(a.desk)
    with sync_playwright() as pw:
        b, page = browser_page(pw, headless=False)
        page.goto(f"{DESKS}/d/{desk}/", wait_until="load")
        print(f"viewing desk {desk}; close the window to quit", file=sys.stderr)
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        b.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__.split("\n\n", 2)[2])
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start"); s.add_argument("--kind", choices=["private", "normal"], default="private")
    sub.add_parser("list")
    s = sub.add_parser("end"); s.add_argument("desk", nargs="?"); s.add_argument("--all", action="store_true")
    s = sub.add_parser("exec"); s.add_argument("desk"); s.add_argument("--user"); s.add_argument("--bg", metavar="LOG")
    s.add_argument("cmd", nargs=argparse.REMAINDER)
    s = sub.add_parser("shell"); s.add_argument("desk"); s.add_argument("--user")
    s = sub.add_parser("put"); s.add_argument("desk"); s.add_argument("local"); s.add_argument("remote")
    s = sub.add_parser("get"); s.add_argument("desk"); s.add_argument("remote"); s.add_argument("local")
    s = sub.add_parser("shot"); s.add_argument("desk"); s.add_argument("out", nargs="?")
    s = sub.add_parser("windows"); s.add_argument("desk")
    s = sub.add_parser("x"); s.add_argument("desk"); s.add_argument("args", nargs=argparse.REMAINDER)
    s = sub.add_parser("say"); s.add_argument("desk"); s.add_argument("--new", action="store_true")
    s.add_argument("--file"); s.add_argument("text", nargs="*")
    s = sub.add_parser("agent"); s.add_argument("desk"); s.add_argument("--chars", type=int, default=1500)
    s.add_argument("--wait", type=float, default=0)
    s = sub.add_parser("applog"); s.add_argument("desk"); s.add_argument("pattern", nargs="?")
    s.add_argument("--lines", type=int, default=60); s.add_argument("--width", type=int, default=300)
    s = sub.add_parser("view"); s.add_argument("desk")
    a = ap.parse_args()
    if a.command == "end" and not (a.desk or a.all):
        ap.error("end: a desk id, `-` or --all")
    if a.command == "exec" and not a.cmd:
        ap.error("exec: a command to run")
    globals()["cmd_" + a.command](a)


if __name__ == "__main__":
    main()
