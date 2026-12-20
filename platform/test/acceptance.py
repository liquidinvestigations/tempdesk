#!/usr/bin/env python3
"""tempdesk platform acceptance, from a machine on the tempdesk WireGuard.

    python3 -m venv tmp/pw-venv && tmp/pw-venv/bin/pip install playwright pyotp
    tmp/pw-venv/bin/python platform/test/acceptance.py [step ...]

Steps: login, invite, desks, vpn, usage (default: all). Needs TEST_USERS=1 in config.env (install.sh then
makes the accounts test-admin and test-user); reads config.env and platform.env, prints no secret.
Screenshots go to tmp/acceptance/. Uses the system Chromium (CHROMIUM=/usr/bin/chromium).
"""
import hashlib
import json
import os
import re
import secrets
import ssl
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pyotp
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / "tmp/acceptance"
CHROMIUM = os.environ.get("CHROMIUM", "/usr/bin/chromium")


def read_env(path):
    out = {}
    for line in path.read_text().splitlines():
        line = line.split(" #", 1)[0].strip()
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


cfg = read_env(ROOT / "config.env")
DEPLOY = Path(cfg["DEPLOYMENT_DIR"]) if cfg["DEPLOYMENT_DIR"].startswith("/") else ROOT / cfg["DEPLOYMENT_DIR"]
env = read_env(DEPLOY / "platform.env")
if "TEST_USER_PASSWORD" not in env:
    sys.exit("no test accounts: set TEST_USERS=1 in config.env and run platform/install.sh")
DOMAIN = cfg["DOMAIN"]
AUTH = f"https://auth.{DOMAIN}"

results = []


def check(name, ok, evidence=""):
    results.append((name, bool(ok), evidence))
    print(("PASS " if ok else "FAIL ") + name + (f": {evidence}" if evidence else ""), flush=True)


_STEPS = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "tempdesk-totp-steps.json"


def totp_code(secret):
    """A fresh code. authentik refuses a code twice, also across runs of this script, so the last
    used time step per secret is kept in a small file (no secret in it) and we wait if needed."""
    key = hashlib.sha256(secret.encode()).hexdigest()[:12]
    used = json.loads(_STEPS.read_text()) if _STEPS.exists() else {}
    if used.get(key, -1) >= int(time.time() // 30):
        time.sleep(30 - time.time() % 30 + 1)
    used[key] = int(time.time() // 30)
    _STEPS.write_text(json.dumps(used))
    return pyotp.TOTP(secret).now()


def api(method, path, body=None):
    """authentik API as akadmin (bootstrap token)."""
    req = urllib.request.Request(
        AUTH + "/api/v3/" + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + env["AUTHENTIK_BOOTSTRAP_TOKEN"], "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, context=ssl.create_default_context()) as r:
        data = r.read()
        return json.loads(data) if data else None


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=False)


def login(page, user, password, secret, start=None):
    page.goto(start or AUTH + "/", wait_until="networkidle")
    page.fill("input[name=uidField]", user)
    page.fill("input[name=password]", password)
    page.click("button[type=submit]")
    code = page.locator("ak-stage-authenticator-validate-code input[name=code]")
    code.wait_for(state="visible", timeout=20000)
    code.fill(totp_code(secret))
    page.get_by_role("button", name="Continue").click()


def my_apps(page):
    r = page.request.get(AUTH + "/api/v3/core/applications/@accessible/?page_size=50")
    j = r.json()
    if "results" not in j:
        raise RuntimeError(f"applications API {r.status}: {str(j)[:200]}")
    return sorted(a["slug"] for a in j["results"])


def step_login(b):
    for user, pw, sec, want in [
        ("test-user", env["TEST_USER_PASSWORD"], env["TEST_USER_TOTP_SECRET"], ["desks", "vpn"]),
        ("test-admin", env["TEST_ADMIN_PASSWORD"], env["TEST_ADMIN_TOTP_SECRET"], ["desks", "usage", "vpn"]),
    ]:
        ctx = b.new_context()
        page = ctx.new_page()
        login(page, user, pw, sec)
        page.wait_for_url(re.compile(r".*/if/user/.*"), timeout=30000)
        page.wait_for_timeout(2500)
        shot(page, f"home-{user}")
        apps = my_apps(page)
        check(f"{user} logs in with password + TOTP and sees tiles {want}", apps == want, f"apps={apps} url={page.url}")
        if user == "test-user":
            logo = page.evaluate(
                "() => { const f = (r) => { for (const e of r.querySelectorAll('*')) {"
                " if (e.tagName === 'IMG' && /brand\\/logo\\.svg/.test(e.src)) return e.src;"
                " if (e.shadowRoot) { const x = f(e.shadowRoot); if (x) return x; } } return null; };"
                " return f(document); }"
            )
            ok = False
            if logo:
                r = page.request.get(logo)
                ok = r.status == 200 and b"<svg" in r.body()
            check("brand shows the tempdesk logo", ok, f"img={logo and logo.split('?')[0]}")
            check("title is tempdesk", "tempdesk" in page.title(), page.title())
        ctx.close()


def step_invite(b):
    flow = api("GET", "flows/instances/?slug=tempdesk-enrollment")["results"][0]["pk"]
    username = "invitee-" + secrets.token_hex(3)
    inv = api("POST", "stages/invitation/invitations/", {
        "name": username, "flow": flow, "single_use": True, "fixed_data": {"username": username},
    })
    ctx = b.new_context()
    page = ctx.new_page()
    config = {}

    def on_resp(r):
        if "/api/v3/flows/executor/" in r.url:
            try:
                j = r.json()
            except Exception:
                return
            if "config_url" in j:
                config["url"] = j["config_url"]

    page.on("response", on_resp)
    page.goto(f"{AUTH}/if/flow/tempdesk-enrollment/?itoken={inv['pk']}", wait_until="networkidle")
    page.fill("input[name=name]", "Invited Person")
    pw = secrets.token_urlsafe(18)
    page.fill("input[name=password]", pw)
    page.fill("input[name=password_repeat]", pw)
    shot(page, "enroll-1-prompt")
    page.click("button[type=submit]")
    page.wait_for_selector("input[name=code]", timeout=20000)
    page.wait_for_timeout(1000)
    secret = re.search(r"secret=([A-Z2-7]+)", config.get("url", "")).group(1)
    page.fill("input[name=code]", totp_code(secret))
    page.get_by_role("button", name="Continue").click()
    page.wait_for_url(re.compile(r".*/if/user/.*"), timeout=30000)
    page.wait_for_timeout(2000)
    shot(page, "enroll-3-home")
    apps = my_apps(page)
    u = api("GET", f"core/users/?username={username}")["results"]
    devices = [d for d in api("GET", "authenticators/admin/totp/?page_size=200")["results"]
               if u and d["user"]["pk"] == u[0]["pk"]]
    check("invitation (API) -> enrollment with TOTP", u and devices and apps == ["desks", "vpn"],
          f"user={username} totp_devices={len(devices)} apps={apps}")
    # The invitation is single use.
    left = api("GET", f"stages/invitation/invitations/?name={username}")["results"]
    check("invitation is used up", not left, f"remaining={len(left)}")
    ctx.close()
    if u:
        api("DELETE", f"core/users/{u[0]['pk']}/")


def step_desks(b):
    """desks.<domain>: OIDC login, then the backend. With ECHO=1, a temporary rule /__echo of the desks
    route points at an echo server (platform/README.md), which shows the headers the backend gets."""
    ctx = b.new_context(extra_http_headers={"X-Tempdesk-User": "mallory", "X-Tempdesk-Groups": "tempdesk-admins"})
    page = ctx.new_page()
    page.goto(f"https://desks.{DOMAIN}/", wait_until="load")
    check("desks redirects to authentik", page.url.startswith(AUTH), page.url.split("?")[0])
    login(page, "test-user", env["TEST_USER_PASSWORD"], env["TEST_USER_TOTP_SECRET"], start=page.url)
    page.wait_for_url(re.compile(rf"https://desks\.{re.escape(DOMAIN)}/.*"), timeout=30000)
    resp = page.request.get(f"https://desks.{DOMAIN}/")
    page.wait_for_timeout(2000)
    shot(page, "desks-backend")
    check("after login the desks backend answers", resp.status in (200, 503), f"HTTP {resp.status}")
    if os.environ.get("ECHO"):
        r = page.request.get(f"https://desks.{DOMAIN}/__echo")
        h = {k.lower(): v for k, v in r.json()["headers"].items()}
        got = {k: h.get(k) for k in ("x-tempdesk-user", "x-tempdesk-name", "x-tempdesk-groups")}
        got["id-token header present"] = "x-tempdesk-id-token" in h   # never print the token
        check("desks backend gets X-Tempdesk-* from the ID token; client copies stripped; no token header",
              got["x-tempdesk-user"] == "test-user" and got["x-tempdesk-name"] == "Test User"
              and not got["x-tempdesk-groups"] and not got["id-token header present"], json.dumps(got))
    page.goto(f"https://desks.{DOMAIN}/logout", wait_until="load")
    page.wait_for_timeout(2000)
    shot(page, "desks-logout")
    page.goto(f"https://desks.{DOMAIN}/", wait_until="load")
    page.wait_for_timeout(2000)
    check("desks /logout ends the authentik session (login form again)",
          page.url.startswith(AUTH) and page.locator("input[name=uidField]").count() == 1, page.url.split("?")[0])
    ctx.close()
    if os.environ.get("ECHO"):
        # An admin: the groups header carries tempdesk-admins.
        ctx = b.new_context()
        page = ctx.new_page()
        page.goto(f"https://desks.{DOMAIN}/__echo", wait_until="load")
        login(page, "test-admin", env["TEST_ADMIN_PASSWORD"], env["TEST_ADMIN_TOTP_SECRET"], start=page.url)
        page.wait_for_url(re.compile(rf"https://desks\.{re.escape(DOMAIN)}/.*"), timeout=30000)
        h = {k.lower(): v for k, v in page.request.get(f"https://desks.{DOMAIN}/__echo").json()["headers"].items()}
        got = {k: h.get(k) for k in ("x-tempdesk-user", "x-tempdesk-name", "x-tempdesk-groups")}
        check("admin's X-Tempdesk-Groups", got["x-tempdesk-groups"] == "tempdesk-admins" and got["x-tempdesk-user"] == "test-admin",
              json.dumps(got))
        ctx.close()


VPN = f"https://vpn.{DOMAIN}"


def wgp_api(method, path, body=None):
    """wg-portal REST API v1 with the break-glass admin's API token (setup and cleanup only).
    Through a kubectl port-forward: peer ids are base64 and may hold "/", which Envoy's path
    normalisation (escaped slashes -> redirect) would not pass."""
    import base64
    import subprocess
    global _pf
    if "_pf" not in globals():
        os.environ.setdefault("KUBECONFIG", str(DEPLOY / "kubeconfig"))
        _pf = subprocess.Popen(["kubectl", "-n", "wg-portal", "port-forward", "svc/wg-portal", "18898:8888"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3)
    tok = base64.b64encode(f"{env['WGP_ADMIN_USER']}:{env['WGP_ADMIN_API_TOKEN']}".encode()).decode()
    req = urllib.request.Request("http://127.0.0.1:18898/api/v1/" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Basic " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        data = r.read()
        return json.loads(data) if data else None


def vpn_login(b, user, password, secret):
    ctx = b.new_context(viewport={"width": 1400, "height": 900}, accept_downloads=True)
    page = ctx.new_page()
    page.goto(VPN + "/app/#/login", wait_until="networkidle")
    page.get_by_text("Log in with tempdesk").click()
    page.wait_for_load_state("networkidle")
    login(page, user, password, secret, start=page.url)
    page.wait_for_url(re.compile(rf"{re.escape(VPN)}/.*"), timeout=30000)
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(1500)
    return ctx, page


def wait_prefilled(page):
    """The peer dialog fills its defaults (keys, name) from the server after it opens."""
    page.wait_for_function(
        "() => { const e = document.querySelector('.modal.show input[placeholder=\\'The descriptive name for the peer\\']');"
        " return e && e.value.startsWith('Peer '); }", timeout=15000)
    page.wait_for_timeout(300)


def step_vpn(b):
    """Strict mode: an admin (OIDC, tempdesk-admins) makes a person's first peer and downloads it;
    the person then logs in through authentik, sees it, and adds devices up to 3 in total."""
    who, peer = "test-user", "test-user-first-" + secrets.token_hex(2)
    for p in wgp_api("GET", f"peer/by-user/{who}") or []:      # a clean start
        wgp_api("DELETE", f"peer/by-id/{urllib.parse.quote(p['Identifier'], safe='')}")
    ctx, page = vpn_login(b, "test-admin", env["TEST_ADMIN_PASSWORD"], env["TEST_ADMIN_TOTP_SECRET"])
    admin = page.locator("a", has_text="USERS").count() > 0
    shot(page, "vpn-admin-home")
    check("wg-portal login through authentik; test-admin is a wg-portal admin", admin, page.url)
    page.goto(VPN + "/app/#/users", wait_until="networkidle")
    page.wait_for_timeout(1000)
    if page.locator("tr", has_text=who).count() == 0:
        page.locator("a[title='Add User']").click()
        m = page.locator(".modal.show")
        m.get_by_placeholder("The unique user identifier").fill(who)
        m.get_by_placeholder("Firstname").fill("Test User")
        m.get_by_placeholder("A super secret password").fill(secrets.token_urlsafe(24))  # never used
        m.get_by_role("button", name="Save").click()
        page.wait_for_timeout(1500)
    page.goto(VPN + "/app/#/interfaces", wait_until="networkidle")
    page.wait_for_timeout(1500)
    page.locator("a[title='Add Peer']").first.click()
    m = page.locator(".modal.show")
    wait_prefilled(page)
    m.get_by_placeholder("The descriptive name for the peer").fill(peer)
    m.get_by_placeholder("The user account which owns this peer").fill(who)
    m.get_by_role("button", name="Save").click()
    page.wait_for_timeout(2000)
    shot(page, "vpn-admin-peers")
    row = page.locator("tr", has_text=peer)
    row.locator("a[title='Show Peer']").click()
    page.wait_for_timeout(1000)
    with page.expect_download() as dl:
        page.locator(".modal.show").get_by_role("button", name="Download configuration").click()
    conf = Path(dl.value.path()).read_text()
    fields = {k: v for k, v in re.findall(r"^(Address|AllowedIPs|Endpoint)\s*=\s*(.+)$", conf, re.M)}
    check("admin creates the first peer for a user and downloads its config",
          "PrivateKey" in conf and fields.get("Endpoint") == cfg["WG_ENDPOINT"]
          and fields.get("AllowedIPs") == "10.77.0.1/32", json.dumps(fields))
    ctx.close()

    ctx, page = vpn_login(b, who, env["TEST_USER_PASSWORD"], env["TEST_USER_TOTP_SECRET"])
    page.goto(VPN + "/app/#/profile", wait_until="networkidle")
    page.wait_for_timeout(1500)
    shot(page, "vpn-user-profile")
    sees = page.locator("tr", has_text=peer).count() == 1
    not_admin = page.locator("a", has_text="USERS").count() == 0
    check("the person logs in through authentik and sees the admin-made peer (not an admin)", sees and not_admin,
          f"sees={sees} admin_menu={not not_admin}")
    made = 0
    for i in range(3):
        page.locator("a[title='Add Peer'], button[title='Add Peer']").first.click()
        page.wait_for_timeout(800)
        m = page.locator(".modal.show")
        wait_prefilled(page)
        m.get_by_placeholder("The descriptive name for the peer").fill(f"{who}-device-{i + 2}")
        m.get_by_role("button", name="Save").click()
        page.wait_for_timeout(1500)
        if page.locator(".modal.show").count():
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(1000)
        n = len(wgp_api("GET", f"peer/by-user/{who}") or [])
        made = n
    shot(page, "vpn-user-devices")
    check("self-provisioning stops at 3 devices per person", made == 3, f"peers of {who} after 3 more tries: {made}")
    ctx.close()
    for p in wgp_api("GET", f"peer/by-user/{who}") or []:
        wgp_api("DELETE", f"peer/by-id/{urllib.parse.quote(p['Identifier'], safe='')}")


def llm_test_request():
    """One small chat request through the LLM gateway as the client platform-test (port-forward)."""
    import subprocess
    os.environ.setdefault("KUBECONFIG", str(DEPLOY / "kubeconfig"))
    pf = subprocess.Popen(["kubectl", "-n", "llm", "port-forward", "svc/llm", "18899:80"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(3)
        req = urllib.request.Request(
            "http://127.0.0.1:18899/v1/chat/completions", method="POST",
            data=json.dumps({"model": cfg["LLM_MODEL"], "max_tokens": 8,
                             "messages": [{"role": "user", "content": "Say ok."}]}).encode(),
            headers={"Authorization": "Bearer " + env["LLM_TEST_KEY"], "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status
    finally:
        pf.terminate()


def step_usage(b):
    """Grafana: tempdesk-admins only, and the dashboard shows the test tokens."""
    usage = f"https://usage.{DOMAIN}"
    status = llm_test_request()
    check("the LLM gateway answers the test client", status == 200, f"HTTP {status}")
    time.sleep(35)                          # VictoriaMetrics scrapes every 15 s
    ctx = b.new_context(viewport={"width": 1600, "height": 1100})
    page = ctx.new_page()
    page.goto(usage + "/", wait_until="load")
    login(page, "test-user", env["TEST_USER_PASSWORD"], env["TEST_USER_TOTP_SECRET"], start=page.url)
    page.wait_for_timeout(4000)
    shot(page, "usage-denied-test-user")
    denied = not page.url.startswith(usage) or page.locator("text=Permission denied").count() > 0 \
        or page.locator("text=denied").count() > 0
    check("Grafana refuses a normal user", denied and not page.url.startswith(usage + "/d/"), page.url.split("?")[0])
    ctx.close()

    ctx = b.new_context(viewport={"width": 1600, "height": 1100})
    page = ctx.new_page()
    page.goto(usage + "/d/llm-tokens", wait_until="load")
    login(page, "test-admin", env["TEST_ADMIN_PASSWORD"], env["TEST_ADMIN_TOTP_SECRET"], start=page.url)
    page.wait_for_url(re.compile(rf"{re.escape(usage)}/.*"), timeout=30000)
    page.goto(usage + "/d/llm-tokens?orgId=1&from=now-3h&to=now", wait_until="networkidle")
    page.wait_for_timeout(5000)
    shot(page, "usage-dashboard")
    me = page.request.get(usage + "/api/user").json()
    me["orgRole"] = ",".join(o["role"] for o in page.request.get(usage + "/api/user/orgs").json())
    q = page.request.post(usage + "/api/ds/query", data={
        "queries": [{"refId": "A", "datasource": {"uid": "vmsingle", "type": "prometheus"}, "instant": True,
                     "expr": 'sum by (tempdesk_user, gen_ai_token_type) (increase(gen_ai_client_token_usage_sum'
                             '{gen_ai_token_type=~"input|cached_input|output"}[3h]))'}],
        "from": "now-5m", "to": "now"}).json()
    rows = {}
    for fr in q["results"]["A"]["frames"]:
        lab = fr["schema"]["fields"][1].get("labels", {})
        rows[f"{lab.get('tempdesk_user')}/{lab.get('gen_ai_token_type')}"] = round(fr["data"]["values"][1][0])
    title = page.locator("text=LLM tokens per user per hour").count() > 0
    check("Grafana (test-admin, OIDC) shows the dashboard with the test tokens",
          me.get("login") == "test-admin" and me["orgRole"] == "Admin" and title and rows.get("platform-test/output", 0) > 0,
          f"login={me.get('login')} role={me.get('orgRole', '?')} tokens_3h={json.dumps(rows)}")
    ctx.close()


def main():
    steps = sys.argv[1:] or ["login", "invite", "desks", "vpn", "usage"]
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROMIUM, headless=True)
        for s in steps:
            try:
                globals()["step_" + s](b)
            except Exception as e:  # noqa: BLE001
                check(f"step {s}", False, f"{type(e).__name__}: {str(e)[:300]}")
        b.close()
    print(f"\n{sum(ok for _, ok, _ in results)}/{len(results)} passed")
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
