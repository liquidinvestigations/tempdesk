#!/usr/bin/env python3
"""Takes the screenshots of docs/user-manual.md and docs/admin-manual.md from a live installation.

    tmp/pw-venv/bin/python platform/test/screenshots.py [part ...]      parts: auth authadmin desks agent vpn usage

Same requirements as acceptance.py (TEST_USERS=1, on the tempdesk WireGuard). It uses the accounts
test-admin and test-user. It starts and ends desks (it needs the three slots free), and it creates and
deletes one invited account and the WireGuard peers it shows. The images are written to docs/images/.
"""
import re
import secrets
import sys
import urllib.error
import urllib.parse
from pathlib import Path

import acceptance as a
from playwright.sync_api import sync_playwright

OUT = a.ROOT / "docs/images"
VIEW = {"width": 1400, "height": 860}
DESKS = f"https://desks.{a.DOMAIN}"
USER = ("test-user", a.env["TEST_USER_PASSWORD"], a.env["TEST_USER_TOTP_SECRET"])
ADMIN = ("test-admin", a.env["TEST_ADMIN_PASSWORD"], a.env["TEST_ADMIN_TOTP_SECRET"])


def shot(page, name, wait=800):
    page.wait_for_timeout(wait)
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{name}.png"))
    print("saved", name, flush=True)


def ctx_page(b):
    ctx = b.new_context(viewport=VIEW, accept_downloads=True)
    page = ctx.new_page()
    page.on("dialog", lambda d: d.accept())
    return ctx, page


def desks_login(b, who):
    ctx, page = ctx_page(b)
    page.goto(DESKS + "/", wait_until="load")
    a.login(page, *who, start=page.url)
    page.wait_for_url(re.compile(rf"{re.escape(DESKS)}/.*"), timeout=30000)
    page.wait_for_selector("[data-board]", timeout=30000)
    return ctx, page


def start(page, kind):
    page.locator(f"button[data-start={kind}]").first.click()
    page.wait_for_timeout(1500)


def wait_ready(page, n):
    """Until n of this person's desks are running (their Open is a link)."""
    page.wait_for_function(
        "n => document.querySelectorAll('.room-slot--mine a.button--primary[href^=\"/d/\"]').length >= n",
        arg=n, timeout=120000)
    page.wait_for_timeout(1500)


def part_auth(b):
    # Login page.
    ctx, page = ctx_page(b)
    page.goto(a.AUTH + "/", wait_until="networkidle")
    page.fill("input[name=uidField]", "maria")
    shot(page, "user-login")
    ctx.close()

    # Enrollment from an invitation, the TOTP setup, the homepage.
    flow = a.api("GET", "flows/instances/?slug=tempdesk-enrollment")["results"][0]["pk"]
    username = "maria"
    for u in a.api("GET", f"core/users/?username={username}")["results"]:
        a.api("DELETE", f"core/users/{u['pk']}/")
    inv = a.api("POST", "stages/invitation/invitations/", {
        "name": f"{username}-{secrets.token_hex(2)}", "flow": flow, "single_use": True,
        "fixed_data": {"username": username}})
    ctx, page = ctx_page(b)
    config = {}

    def on_resp(r):
        if "/api/v3/flows/executor/" in r.url:
            try:
                j = r.json()
            except Exception:  # noqa: BLE001
                return
            if "config_url" in j:
                config["url"] = j["config_url"]

    page.on("response", on_resp)
    page.goto(f"{a.AUTH}/if/flow/tempdesk-enrollment/?itoken={inv['pk']}", wait_until="networkidle")
    page.fill("input[name=name]", "Maria Pop")
    pw = secrets.token_urlsafe(18)
    page.fill("input[name=password]", pw)
    page.fill("input[name=password_repeat]", pw)
    shot(page, "user-enroll")
    page.click("button[type=submit]")
    page.wait_for_selector("input[name=code]", timeout=20000)
    shot(page, "user-enroll-totp", 1500)
    secret = re.search(r"secret=([A-Z2-7]+)", config.get("url", "")).group(1)
    page.fill("input[name=code]", a.totp_code(secret))
    page.get_by_role("button", name="Continue").click()
    page.wait_for_url(re.compile(r".*/if/user/.*"), timeout=30000)
    shot(page, "user-home", 2500)
    ctx.close()
    for u in a.api("GET", f"core/users/?username={username}")["results"]:
        a.api("DELETE", f"core/users/{u['pk']}/")



def part_authadmin(b):
    """authentik's admin interface: invitations, the new-invitation form, users, a user's page."""
    ctx, page = ctx_page(b)
    a.login(page, *ADMIN)
    page.wait_for_url(re.compile(r".*/if/user/.*"), timeout=30000)
    page.goto(a.AUTH + "/if/admin/flow/stages/invitations", wait_until="networkidle")
    shot(page, "admin-invitations", 2500)
    page.get_by_role("button", name=re.compile(r"^(Create|New)")).first.click()
    shot(page, "admin-invitation-new", 2000)
    page.keyboard.press("Escape")
    page.goto(a.AUTH + "/if/admin/identity/users", wait_until="networkidle")
    shot(page, "admin-users", 2500)
    pk = a.api("GET", "core/users/?username=test-user")["results"][0]["pk"]
    page.goto(a.AUTH + f"/if/admin/identity/users/{pk}", wait_until="networkidle")
    shot(page, "admin-user", 2500)
    ctx.close()


def set_idle(page, minutes):
    """Sets the idle time in the desks app's settings and returns the previous value."""
    page.goto(DESKS + "/settings", wait_until="load")
    field = page.locator("input[name=idle]")
    old = field.input_value()
    field.fill(str(minutes))
    page.locator("form.settings button[type=submit]").click()
    page.wait_for_load_state("load")
    return old


def part_desks(b):
    actx, apage = desks_login(b, ADMIN)
    idle_before = set_idle(apage, 15)             # the default, for the pictures; restored at the end
    apage.goto(DESKS + "/", wait_until="load")
    apage.wait_for_selector("[data-board]")
    start(apage, "normal")
    wait_ready(apage, 1)

    uctx, upage = desks_login(b, USER)
    shot(upage, "user-board", 1500)
    start(upage, "normal")
    wait_ready(upage, 1)
    shot(upage, "user-board-running")
    href = upage.locator(".room-slot--mine a.button--primary[href^='/d/']").first.get_attribute("href")
    upage.goto(DESKS + href, wait_until="load")
    shot(upage, "user-session", 9000)
    upage.goto(DESKS + "/", wait_until="load")
    upage.wait_for_selector("[data-board]")
    start(upage, "private")
    wait_ready(upage, 2)
    shot(upage, "user-board-full")
    upage.locator("[data-menu]").click()
    shot(upage, "user-menu", 500)
    upage.keyboard.press("Escape")
    upage.mouse.click(5, 300)

    # The admin sees everyone's desks and can end them, after a confirmation.
    apage.reload(wait_until="load")
    apage.wait_for_selector("[data-board]")
    shot(apage, "admin-board", 1500)
    apage.locator("button[data-end][data-confirm]").first.click()
    shot(apage, "admin-confirm", 500)
    apage.locator("[data-confirm-end]").click()
    apage.wait_for_timeout(3000)
    apage.goto(DESKS + "/settings", wait_until="load")
    shot(apage, "admin-settings")

    # The person whose desk the admin ended sees why.
    upage.goto(DESKS + href, wait_until="load")
    shot(upage, "user-ended", 1500)

    # Sign out ends the rest.
    for page in (upage, apage):
        page.goto(DESKS + "/", wait_until="load")
        page.locator("[data-menu]").click()
        page.locator("[data-signout] button").click()
        page.wait_for_timeout(3000)
    uctx.close()
    actx.close()
    actx, apage = desks_login(b, ADMIN)
    set_idle(apage, idle_before)
    actx.close()


def drop_peers(who):
    try:
        peers = a.wgp_api("GET", f"peer/by-user/{who}") or []
    except urllib.error.HTTPError:          # the user has no wg-portal account yet
        return
    for p in peers:
        a.wgp_api("DELETE", f"peer/by-id/{urllib.parse.quote(p['Identifier'], safe='')}")


def part_agent(b):
    """A computer-use task typed into the agent app of a fresh desk, through the stream."""
    actx, apage = desks_login(b, ADMIN)
    idle_before = set_idle(apage, 15)
    ctx, page = desks_login(b, USER)
    start(page, "normal")
    wait_ready(page, 1)
    href = page.locator(".room-slot--mine a.button--primary[href^='/d/']").first.get_attribute("href")
    page.goto(DESKS + href, wait_until="load")
    page.wait_for_timeout(9000)
    page.mouse.click(700, 410)                 # the agent's prompt box ("How can I help?")
    page.wait_for_timeout(500)
    page.keyboard.type("Open duckduckgo.com in Brave, search for Firecracker microVM, and tell me the title "
                       "of the first result.", delay=15)
    page.keyboard.press("Enter")
    page.wait_for_timeout(240000)
    shot(page, "user-agent")
    page.goto(DESKS + "/", wait_until="load")
    page.locator("[data-menu]").click()
    page.locator("[data-signout] button").click()
    page.wait_for_timeout(3000)
    ctx.close()
    set_idle(apage, idle_before)
    actx.close()


def part_vpn(b):
    who = "test-user"
    drop_peers(who)
    ctx, page = a.vpn_login(b, *ADMIN)
    page.set_viewport_size(VIEW)
    page.goto(a.VPN + "/app/#/users", wait_until="networkidle")
    page.wait_for_timeout(1000)
    page.locator("a[title='Add User']").click()
    m = page.locator(".modal.show")
    m.get_by_placeholder("The unique user identifier").fill("maria")
    m.get_by_placeholder("Firstname").fill("Maria")
    m.get_by_placeholder("A super secret password").fill(secrets.token_urlsafe(24))
    shot(page, "admin-wg-user")
    page.keyboard.press("Escape")
    page.goto(a.VPN + "/app/#/interfaces", wait_until="networkidle")
    page.wait_for_timeout(1500)
    page.locator("a[title='Add Peer']").first.click()
    m = page.locator(".modal.show")
    a.wait_prefilled(page)
    m.get_by_placeholder("The descriptive name for the peer").fill(f"{who}-laptop")
    m.get_by_placeholder("The user account which owns this peer").fill(who)
    shot(page, "admin-wg-peer")
    m.get_by_role("button", name="Save").click()
    page.wait_for_timeout(2000)
    page.locator("tr", has_text=f"{who}-laptop").locator("a[title='Show Peer']").click()
    shot(page, "admin-wg-download", 1200)
    ctx.close()

    ctx, page = a.vpn_login(b, *USER)
    page.set_viewport_size(VIEW)
    page.goto(a.VPN + "/app/#/profile", wait_until="networkidle")
    shot(page, "user-devices", 1500)
    page.locator("a[title='Add Peer'], button[title='Add Peer']").first.click()
    a.wait_prefilled(page)
    page.locator(".modal.show").get_by_placeholder("The descriptive name for the peer").fill(f"{who}-phone")
    shot(page, "user-device-new")
    ctx.close()
    drop_peers(who)


def part_usage(b):
    usage = f"https://usage.{a.DOMAIN}"
    ctx = b.new_context(viewport={"width": 1400, "height": 900})
    page = ctx.new_page()
    page.goto(usage + "/d/llm-tokens", wait_until="load")
    a.login(page, *ADMIN, start=page.url)
    page.wait_for_url(re.compile(rf"{re.escape(usage)}/.*"), timeout=30000)
    page.goto(usage + "/d/llm-tokens?orgId=1&from=now-24h&to=now&kiosk", wait_until="networkidle")
    shot(page, "admin-usage", 5000)
    ctx.close()


def main():
    parts = sys.argv[1:] or ["auth", "authadmin", "desks", "agent", "vpn", "usage"]
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=a.CHROMIUM, headless=True)
        for part in parts:
            globals()["part_" + part](b)
        b.close()


if __name__ == "__main__":
    main()
