"""What the agent browser itself may fetch: a PAC script.

:mod:`.urlcheck` only sees tool arguments. A loaded page can redirect, refresh or fetch
anywhere, so the browser is launched with a proxy auto-config script that Chromium consults
for every request, including each redirect hop. Local and private destinations are sent to a
proxy that does not exist (127.0.0.1:1), so the request fails at once.

Blocked: single-label names, .internal/.localhost/.local, and any address in a private,
loopback, link-local, CGNAT or "this network" range after resolution (the desk's LLM proxy
on 127.0.0.1, the desk network 10.200.0.0/16, Firecracker's MMDS on 169.254.169.254).
.onion names pass: on a private desk Tor resolves them itself. A name that does not resolve
is blocked (fail closed), except .onion.
"""

from __future__ import annotations

import base64
import os

DEAD_PROXY = os.getenv("TEMPDESK_DEAD_PROXY", "127.0.0.1:1")

_PRIVATE_RANGES = (
    ("10.0.0.0", "255.0.0.0"),
    ("172.16.0.0", "255.240.0.0"),
    ("192.168.0.0", "255.255.0.0"),
    ("127.0.0.0", "255.0.0.0"),
    ("169.254.0.0", "255.255.0.0"),
    ("0.0.0.0", "255.0.0.0"),
)


def pac_script() -> str:
    ranges = " ||\n      ".join(f'isInNet(ip, "{net}", "{mask}")' for net, mask in _PRIVATE_RANGES)
    return f"""function FindProxyForURL(url, host) {{
  var BLOCK = "PROXY {DEAD_PROXY}";
  host = ("" + host).toLowerCase();
  if (dnsDomainIs(host, ".onion")) return "DIRECT";
  if (isPlainHostName(host)) return BLOCK;
  if (dnsDomainIs(host, ".internal") || dnsDomainIs(host, ".localhost") || dnsDomainIs(host, ".local")) return BLOCK;
  var ip = /^[0-9.]+$/.test(host) ? host : dnsResolve(host);
  if (!ip) return BLOCK;
  // 100.64.0.0/10 (CGNAT) is not blocked: on a private desk Tor's DNS answers with
  // addresses from 100.80.0.0/12 for every name it maps, so blocking it would block the web.
  if ({ranges}) return BLOCK;
  return "DIRECT";
}}
"""


def pac_data_url() -> str:
    encoded = base64.b64encode(pac_script().encode("utf-8")).decode("ascii")
    return f"data:application/x-ns-proxy-autoconfig;base64,{encoded}"


def blocked_origins() -> str:
    """The sidecar's `--blocked-origins` (a second, weaker line)."""
    hosts = ["localhost", "127.0.0.1", "169.254.169.254"]
    return ";".join(f"{scheme}://{h}:*" for h in hosts for scheme in ("http", "https"))
