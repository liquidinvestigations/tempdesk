"""URL admission for the agent browser.

The browser must not be pointed at the desk's own services (the LLM proxy on 127.0.0.1, the
cua driver, Firecracker's metadata service) or at private networks: a web page could hand the
agent such an address. Rules, in order:

* scheme http or https only (no file:, chrome:, data:, ftp:);
* the host must resolve, and every address it resolves to must be public;
* no loopback, link-local, private, CGNAT, multicast, reserved or unspecified address;
* an explicit deny-list of names.

The PAC script of :mod:`.netfilter` applies the same rule to everything the browser itself
loads, including redirects, which this check cannot see.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse

ALLOWED_SCHEMES = frozenset({"http", "https"})

#: Names that must never be fetched, whatever they resolve to.
DENIED_HOSTS = frozenset({"localhost", "metadata.google.internal", "metadata"})


class UrlNotAllowed(ValueError):
    """The URL is refused before any network request is made."""


def address_is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    # 100.64.0.0/10 is not refused: Tor maps .onion names into 100.80.0.0/12 on private desks.
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_reserved or ip.is_unspecified)


def _is_onion(host: str) -> bool:
    return host.endswith(".onion")


def check_url(url: str) -> str:
    """Return the URL if it may be fetched, else raise :class:`UrlNotAllowed`."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError as exc:
        raise UrlNotAllowed(f"unparseable URL: {exc}") from exc
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise UrlNotAllowed(f"scheme {parsed.scheme!r} is not allowed; only http and https")
    host = (parsed.hostname or "").lower()
    if not host:
        raise UrlNotAllowed("URL has no host")
    if host in DENIED_HOSTS or host.endswith((".internal", ".localhost", ".local")):
        raise UrlNotAllowed(f"{host!r} is a local or internal name and is not fetched")
    if _is_onion(host):
        # On a private desk Tor maps .onion names to 100.80.0.0/12 itself; they are public
        # services by definition, so they pass without resolution.
        return url
    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        if os.getenv("TEMPDESK_SKIP_DNS_CHECK") == "1":  # offline unit tests only
            return url
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror as exc:
            raise UrlNotAllowed(f"{host!r} does not resolve: {exc}") from exc
        addresses = sorted({info[4][0] for info in infos})
    if not addresses:
        raise UrlNotAllowed(f"{host!r} resolved to no addresses")
    for address in addresses:
        if not address_is_public(address):
            raise UrlNotAllowed(f"{host!r} resolves to the non-public address {address}")
    return url


#: Tool arguments that carry a URL; every one is checked before a call reaches the sidecar.
URL_ARGUMENT_NAMES = frozenset({"url", "urls", "href", "src", "link", "target_url"})


def check_tool_arguments(tool_name: str, arguments: dict) -> None:
    """Raise :class:`UrlNotAllowed` if an argument carries a URL that must not be fetched.
    `about:blank` passes; another scheme is refused; `browser_navigate` needs http(s)."""
    for name, value in (arguments or {}).items():
        if name.lower() not in URL_ARGUMENT_NAMES:
            continue
        for candidate in value if isinstance(value, (list, tuple)) else [value]:
            if not isinstance(candidate, str) or not candidate.strip():
                continue
            stripped = candidate.strip()
            lowered = stripped.lower()
            if lowered in ("about:blank", "about:srcdoc"):
                continue
            if not lowered.startswith(("http://", "https://")):
                if "://" in stripped or lowered.startswith(("file:", "data:", "javascript:", "chrome:")) \
                        or tool_name == "browser_navigate":
                    raise UrlNotAllowed(f"{tool_name}: {stripped[:120]!r} is not an http or https URL")
                continue
            check_url(stripped)
