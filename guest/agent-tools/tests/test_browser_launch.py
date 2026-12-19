"""Browser launch arguments and profile setup, without starting a browser."""

from __future__ import annotations

import json

from tempdesk_browser import browser


def test_launch_args_merge_disable_features_and_keep_site_isolation():
    args = ["--a", "--disable-features=IsolateOrigins,site-per-process,Translate",
            "--b", "--disable-features=BackForwardCache,Translate"]
    out = browser.launch_args(args)
    assert out == ["--a", "--disable-features=Translate,BackForwardCache", "--b"]


def test_flags_follow_the_desk_launcher():
    for flag in ("--force-renderer-accessibility", "--disable-background-networking",
                 "--password-store=basic", "--class=TempdeskAgentBrowser"):
        assert flag in browser.BRAVE_FLAGS
    assert not any(f.startswith("--remote-debugging-address") for f in browser.BRAVE_FLAGS)


def test_no_command_line_extensions():
    """--load-extension keeps Brave 1.101 from opening its debugging port."""
    assert not any(f.startswith("--load-extension") for f in browser.BRAVE_FLAGS)


def test_profile_prefs_disable_webrtc_leaks(tmp_path):
    browser.write_profile_prefs(str(tmp_path))
    prefs = json.loads((tmp_path / "Default" / "Preferences").read_text())
    assert prefs["webrtc"]["ip_handling_policy"] == "disable_non_proxied_udp"


def test_a_fresh_browser_object_is_idle_and_starts_nothing():
    b = browser.AgentBrowser()
    assert not b.alive()
    info = b.describe()
    assert info["running"] is False
