"""The address filter: urlcheck in Python and the PAC script Brave evaluates."""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from tempdesk_browser import netfilter
from tempdesk_browser.urlcheck import UrlNotAllowed, check_tool_arguments, check_url

NODE = os.getenv("TEMPDESK_NODE") or shutil.which("node")


@pytest.fixture
def no_dns(monkeypatch):
    monkeypatch.setenv("TEMPDESK_SKIP_DNS_CHECK", "1")


@pytest.mark.parametrize("url", [
    "file:///etc/passwd", "chrome://settings", "javascript:alert(1)", "ftp://example.org/",
    "http://localhost:8080/", "http://127.0.0.1/", "http://10.1.2.3/", "http://192.168.1.1/",
    "http://169.254.169.254/latest/meta-data/", "http://metadata.google.internal/",
    "http://printer.local/", "http://app.localhost/", "http://[::1]/", "http://intranet/",
])
def test_check_url_refuses_non_public_targets(url):
    with pytest.raises(UrlNotAllowed):
        check_url(url)


@pytest.mark.parametrize("url", ["https://8.8.8.8/", "http://100.80.1.2/",
                                 "http://abcdefghijklmnop2345abcdefghijklmnop2345abcdefghijklmnop.onion/"])
def test_check_url_allows_public_cgnat_and_onion(url):
    check_url(url)


def test_check_tool_arguments(no_dns):
    check_tool_arguments("browser_snapshot", {})
    check_tool_arguments("browser_navigate", {"url": "https://example.org/"})
    check_tool_arguments("browser_tabs", {"action": "new", "url": "about:blank"})
    check_tool_arguments("browser_navigate", {"url": "about:blank"})
    with pytest.raises(UrlNotAllowed):
        check_tool_arguments("browser_navigate", {"url": "javascript:alert(1)"})
    with pytest.raises(UrlNotAllowed):
        check_tool_arguments("browser_navigate", {"url": "http://127.0.0.1:9222/json"})


def test_blocked_origins_cover_loopback_and_metadata():
    origins = netfilter.blocked_origins().split(";")
    assert "http://127.0.0.1:*" in origins and "https://localhost:*" in origins
    assert "http://169.254.169.254:*" in origins


@pytest.mark.skipif(not NODE, reason="node is not installed")
@pytest.mark.parametrize("host, resolved, expected", [
    ("example.org", "93.184.215.14", "DIRECT"),
    ("abc.onion", None, "DIRECT"),
    ("tor-mapped.example", "100.80.3.4", "DIRECT"),
    ("intranet", "10.0.0.5", "BLOCK"),
    ("router.local", "192.168.1.1", "BLOCK"),
    ("evil.example", "127.0.0.1", "BLOCK"),
    ("rebind.example", "169.254.169.254", "BLOCK"),
    ("10.9.8.7", None, "BLOCK"),
    ("unresolvable.example", None, "BLOCK"),
])
def test_pac_script(host, resolved, expected):
    shim = """
function dnsDomainIs(h, d) { return h.length >= d.length && h.slice(-d.length) === d; }
function isPlainHostName(h) { return h.indexOf('.') < 0; }
function dnsResolve(h) { return RESOLVED; }
function toInt(ip) { return ip.split('.').reduce((a, b) => a * 256 + Number(b), 0); }
function isInNet(ip, net, mask) { return (toInt(ip) & toInt(mask)) >>> 0 === (toInt(net) & toInt(mask)) >>> 0; }
"""
    script = (shim.replace("RESOLVED", json.dumps(resolved)) + netfilter.pac_script()
              + f"\nconsole.log(FindProxyForURL('http://{host}/', {json.dumps(host)}));")
    out = subprocess.run([NODE, "-e", script], check=True, capture_output=True, text=True).stdout.strip()
    assert out == ("DIRECT" if expected == "DIRECT" else f"PROXY {netfilter.DEAD_PROXY}")
