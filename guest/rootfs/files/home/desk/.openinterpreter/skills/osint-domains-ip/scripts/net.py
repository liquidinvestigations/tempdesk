#!/usr/bin/env python3
"""Passive domain, IP and ASN research. Python 3 standard library only. JSON on stdout.

Sources and endpoints (all keyless):
  rdap     https://rdap.org/{domain|ip|autnum}/X   (bootstrap redirect to the registry's RDAP server)
  dns      https://cloudflare-dns.com/dns-query     (DNS-over-HTTPS JSON; fallback https://dns.google/resolve)
  mail     same DoH: MX, TXT (SPF), _dmarc TXT
  certs    https://crt.sh/?q=%.DOMAIN&output=json   (Certificate Transparency logs; slow, often 502)
           fallback https://api.certspotter.com/v1/issuances (unexpired certs only, ~10 keyless requests/hour)
  ip       https://stat.ripe.net/data/{network-info,as-overview,maxmind-geo-lite}/data.json + DoH PTR
           https://internetdb.shodan.io/IP  (open ports, hostnames, CVEs from Shodan's scans; keyless)
  asn      https://stat.ripe.net/data/{as-overview,announced-prefixes}/data.json
  history  https://web.archive.org/cdx/search/cdx   (first/last capture, capture count)
  urlscan  https://urlscan.io/api/v1/search/        (public scans other people submitted)
  headers  ACTIVE: one HEAD/GET request to the target itself.

Usage: python3 -I net.py <subcommand> ...   (see --help)
Optional env: URLSCAN_API_KEY (higher urlscan limits).
"""
import argparse
import datetime as dt
import ipaddress
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"
TIMEOUT = 60
DNS_TYPES = {"A": 1, "NS": 2, "CNAME": 5, "SOA": 6, "PTR": 12, "MX": 15, "TXT": 16, "AAAA": 28, "SRV": 33, "CAA": 257}
DNS_NAMES = {v: k for k, v in DNS_TYPES.items()}


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def fetch(url, headers=None, method="GET", tries=4):
    """GET a URL, retrying 429/5xx and network errors with backoff. Returns (final_url, status, headers, body)."""
    h = {"User-Agent": UA}
    h.update(headers or {})
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.geturl(), r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429 or e.code >= 500:
                time.sleep(3 * (i + 1))
                continue
            if e.code == 404:
                return e.geturl() if hasattr(e, "geturl") else url, 404, dict(e.headers or {}), e.read()
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


def get_json(url, headers=None):
    final, status, _, body = fetch(url, headers)
    if status == 404:
        return final, None
    return final, json.loads(body.decode("utf-8", "replace"))


def out(obj):
    obj = {"retrieved_at": now(), **obj}
    json.dump(obj, sys.stdout, indent=1, ensure_ascii=False)
    sys.stdout.write("\n")


# ---------------------------------------------------------------- DNS over HTTPS
def doh(name, rtype):
    q = urllib.parse.urlencode({"name": name, "type": rtype})
    errors = []
    for base in ("https://cloudflare-dns.com/dns-query", "https://dns.google/resolve"):
        url = f"{base}?{q}"
        try:
            _, data = get_json(url, {"Accept": "application/dns-json"})
            answers = [{"name": a.get("name"), "type": DNS_NAMES.get(a.get("type"), a.get("type")),
                        "ttl": a.get("TTL"), "data": a.get("data")}
                       for a in (data or {}).get("Answer", [])]
            status = {0: "NOERROR", 2: "SERVFAIL", 3: "NXDOMAIN", 5: "REFUSED"}.get(data.get("Status"), data.get("Status"))
            return {"name": name, "type": rtype, "status": status, "answers": answers, "source_url": url}
        except Exception as e:  # try the next resolver
            errors.append(f"{base}: {e}")
    return {"name": name, "type": rtype, "error": "; ".join(errors)}


def cmd_dns(a):
    types = [t.strip().upper() for t in a.type.split(",") if t.strip()]
    out({"query": a.name, "records": [doh(a.name, t) for t in types]})


def cmd_mail(a):
    d = a.domain
    mx = doh(d, "MX")
    txt = doh(d, "TXT")
    dmarc = doh(f"_dmarc.{d}", "TXT")
    unq = lambda s: (s or "").replace('" "', "").strip('"')
    spf = [unq(r["data"]) for r in txt.get("answers", []) if unq(r["data"]).lower().startswith("v=spf1")]
    dm = [unq(r["data"]) for r in dmarc.get("answers", []) if unq(r["data"]).lower().startswith("v=dmarc1")]
    other_txt = [unq(r["data"]) for r in txt.get("answers", []) if not unq(r["data"]).lower().startswith("v=spf1")]
    policy = None
    if dm:
        for part in dm[0].split(";"):
            k, _, v = part.strip().partition("=")
            if k.lower() == "p":
                policy = v
    out({"domain": d,
         "mx": [r["data"] for r in mx.get("answers", []) if r["type"] == "MX"],
         "spf": spf, "dmarc": dm, "dmarc_policy": policy,
         "spf_includes": [w.split(":", 1)[1] for s in spf for w in s.split() if w.startswith("include:")],
         "other_txt": other_txt,
         "note": "SPF includes and MX hosts name the mail/marketing providers the domain uses; "
                 "other TXT records often contain site-verification tokens (google-site-verification, MS=, facebook-domain-verification) that can link domains to one owner.",
         "source_urls": [mx.get("source_url"), txt.get("source_url"), dmarc.get("source_url")]})


# ---------------------------------------------------------------- RDAP
def vcard_summary(ent):
    v = {}
    arr = ent.get("vcardArray")
    if isinstance(arr, list) and len(arr) > 1:
        for item in arr[1]:
            if len(item) >= 4 and item[0] in ("fn", "org", "email", "tel", "adr"):
                val = item[3]
                if isinstance(val, list):
                    val = ", ".join(str(x) for x in val if x)
                if item[0] == "adr" and isinstance(item[1], dict) and item[1].get("label"):
                    val = item[1]["label"]
                if val:
                    v.setdefault(item[0], val)
    return v


def entities(ents, depth=0):
    res = []
    for e in ents or []:
        res.append({"roles": e.get("roles"), "handle": e.get("handle"), **vcard_summary(e)})
        if depth < 2:
            res.extend(entities(e.get("entities"), depth + 1))
    return res


def cmd_rdap(a):
    q = a.query.strip()
    if q.upper().startswith("AS") and q[2:].isdigit():
        kind, key = "autnum", q[2:]
    else:
        try:
            ipaddress.ip_network(q, strict=False)
            kind, key = "ip", q
        except ValueError:
            kind, key = "domain", q.lower().rstrip(".")
    url = f"https://rdap.org/{kind}/{key}"
    final, d = get_json(url, {"Accept": "application/rdap+json"})
    if d is None:
        raise RuntimeError(f"RDAP: not found ({url}). Either the domain is not registered, or its TLD has no public RDAP "
                           "(many ccTLDs, e.g. .de): then use the registry's web WHOIS in the browser.")
    events = {e.get("eventAction"): e.get("eventDate") for e in d.get("events", [])}
    ents = entities(d.get("entities"))
    redacted = bool(d.get("redacted")) or any(
        "redact" in json.dumps(e).lower() or "privacy" in json.dumps(e).lower() for e in ents)
    rec = {"kind": kind, "query": q, "handle": d.get("handle"), "name": d.get("ldhName") or d.get("name"),
           "status": d.get("status"), "events": events,
           "nameservers": [n.get("ldhName") for n in d.get("nameservers", [])],
           "entities": ents,
           "redacted": redacted,
           "remarks": [" ".join(r.get("description", []))[:300] for r in d.get("remarks", [])][:5],
           "source_url": final}
    if kind == "ip":
        rec.update({"range": [d.get("startAddress"), d.get("endAddress")], "country": d.get("country"),
                    "network_type": d.get("type"), "parent": d.get("parentHandle")})
    if redacted:
        rec["note"] = "Registrant data is redacted (GDPR/privacy service). Registrar, dates and nameservers remain usable pivots."
    out(rec)


# ---------------------------------------------------------------- RIPEstat
def ripestat(call, resource, extra=""):
    url = f"https://stat.ripe.net/data/{call}/data.json?resource={urllib.parse.quote(resource)}{extra}"
    _, d = get_json(url)
    return url, (d or {}).get("data", {})


def cmd_ip(a):
    ip = str(ipaddress.ip_address(a.ip))
    u1, ni = ripestat("network-info", ip)
    asns = ni.get("asns", [])
    ases = []
    for asn in asns:
        u2, ov = ripestat("as-overview", f"AS{asn}")
        ases.append({"asn": asn, "holder": ov.get("holder"), "source_url": u2})
    u3, geo = ripestat("maxmind-geo-lite", ip)
    locs = []
    for res in geo.get("located_resources", []):
        for l in res.get("locations", []):
            if l.get("country") in (None, "", "?") and not l.get("latitude"):
                continue  # MaxMind has no location for this range
            locs.append({k: l.get(k) for k in ("country", "city", "latitude", "longitude", "covered_percentage")})
    idb_url = f"https://internetdb.shodan.io/{ip}"
    try:
        _, idb = get_json(idb_url)
    except Exception as e:
        idb = {"error": str(e)}
    ptr_name = ipaddress.ip_address(ip).reverse_pointer
    ptr = doh(ptr_name, "PTR")
    out({"ip": ip, "prefix": ni.get("prefix"), "asns": ases,
         "geolocation_maxmind_lite": locs,
         "geolocation_note": "City-level IP geolocation is approximate and often wrong; it shows where the network is registered/routed, not where a person is.",
         "reverse_dns": [r["data"] for r in ptr.get("answers", []) if r["type"] == "PTR"],
         "shodan_internetdb": idb or {"note": "no Shodan scan data for this IP"},
         "shodan_note": "Ports/hostnames/CVEs from Shodan's past scans (updated about weekly); this lookup does not touch the IP.",
         "source_urls": [u1, u3, ptr.get("source_url"), idb_url]})


def cmd_asn(a):
    asn = a.asn.upper()
    asn = asn if asn.startswith("AS") else f"AS{asn}"
    u1, ov = ripestat("as-overview", asn)
    u2, pf = ripestat("announced-prefixes", asn)
    prefixes = [p.get("prefix") for p in pf.get("prefixes", [])]
    out({"asn": asn, "holder": ov.get("holder"),
         "prefix_count": len(prefixes), "prefixes": prefixes[: a.limit],
         "truncated": len(prefixes) > a.limit, "source_urls": [u1, u2]})


# ---------------------------------------------------------------- crt.sh
def add_name(names, n, not_before, issuer):
    n = n.strip().lower()
    if not n:
        return
    e = names.setdefault(n, {"name": n, "first_seen": not_before, "last_seen": not_before, "cert_count": 0, "issuers": set()})
    e["cert_count"] += 1
    if not_before and not_before < (e["first_seen"] or "9"):
        e["first_seen"] = not_before
    if not_before and not_before > (e["last_seen"] or ""):
        e["last_seen"] = not_before
    if issuer:
        e["issuers"].add(issuer)


def certs_crtsh(d, subdomains, names):
    url = "https://crt.sh/?" + urllib.parse.urlencode({"q": f"%.{d}" if subdomains else d, "output": "json"})
    final, data = get_json(url)
    for c in data or []:
        org = re.search(r'(?:^|, )O=("[^"]*"|[^,]*)', c.get("issuer_name") or "")
        for n in (c.get("name_value") or "").split("\n"):
            add_name(names, n, c.get("not_before"), org.group(1).strip('"') if org else None)
    return final, len(data or [])


def certs_certspotter(d, subdomains, names):
    base = "https://api.certspotter.com/v1/issuances?"
    params = [("domain", d), ("expand", "dns_names"), ("expand", "issuer")]
    if subdomains:
        params.append(("include_subdomains", "true"))
    first = base + urllib.parse.urlencode(params)
    url, count = first, 0
    for _ in range(5):  # keyless limit is ~10 requests/hour: stay well under it
        _, data = get_json(url)
        if not data:
            break
        for c in data:
            count += 1
            for n in c.get("dns_names", []):
                add_name(names, n, c.get("not_before"), (c.get("issuer") or {}).get("friendly_name"))
        url = base + urllib.parse.urlencode(params + [("after", data[-1]["id"])])
    return first, count


def cmd_certs(a):
    d = a.domain.lower().strip(".")
    names, notes = {}, ["Names come from certificates ever issued; many are dead hosts. Confirm with `dns` before using."]
    try:
        src, count = certs_crtsh(d, a.subdomains, names)
        if count == 0:  # crt.sh sometimes answers an empty list when it is overloaded: double-check
            raise RuntimeError("empty answer, possibly overloaded")
    except Exception as e:
        notes.append(f"crt.sh failed ({e}); fell back to Cert Spotter, which lists only certificates that have not expired yet.")
        src, count = certs_certspotter(d, a.subdomains, names)
    rows = sorted(names.values(), key=lambda e: e["name"])
    for r in rows:
        r["issuers"] = sorted(r["issuers"])
    out({"domain": d, "include_subdomains": a.subdomains, "certificates": count, "names": rows,
         "notes": notes, "source_url": src})


# ---------------------------------------------------------------- Wayback
def cmd_history(a):
    d = a.domain.lower().strip(".")
    base = "https://web.archive.org/cdx/search/cdx?"
    first_url = base + urllib.parse.urlencode({"url": d, "output": "json", "limit": "1", "fl": "timestamp,original,statuscode"})
    last_url = base + urllib.parse.urlencode({"url": d, "output": "json", "limit": "-1", "fl": "timestamp,original,statuscode"})
    count_url = base + urllib.parse.urlencode({"url": d, "showNumPages": "true", "matchType": "domain"})
    _, first = get_json(first_url)
    _, last = get_json(last_url)
    pages = None
    try:
        _, _, _, body = fetch(count_url)
        pages = int(body.decode().strip())
    except Exception:
        pass

    def row(r):
        if not r or len(r) < 2:
            return None
        ts, orig, sc = r[1]
        return {"timestamp": ts, "url": orig, "status": sc, "view": f"https://web.archive.org/web/{ts}/{orig}"}
    out({"domain": d, "first_capture": row(first), "last_capture": row(last),
         "cdx_index_pages_for_whole_domain": pages,
         "note": "First capture is a lower bound on the site's age. Index pages (~ thousands of captures each) are a rough size signal only.",
         "source_urls": [first_url, last_url, count_url]})


# ---------------------------------------------------------------- urlscan
def cmd_urlscan(a):
    q = a.query if ":" in a.query else f"domain:{a.query}"
    url = "https://urlscan.io/api/v1/search/?" + urllib.parse.urlencode({"q": q, "size": str(a.size)})
    h = {}
    if os.environ.get("URLSCAN_API_KEY"):
        h["API-Key"] = os.environ["URLSCAN_API_KEY"]
    _, d = get_json(url, h)
    res = []
    for r in (d or {}).get("results", []):
        t, p = r.get("task", {}), r.get("page", {})
        res.append({"time": t.get("time"), "url": t.get("url") or p.get("url"), "domain": p.get("domain"),
                    "ip": p.get("ip"), "asn": p.get("asn"), "asnname": p.get("asnname"), "country": p.get("country"),
                    "server": p.get("server"), "title": p.get("title"), "status": p.get("status"),
                    "screenshot": r.get("screenshot"), "source_url": r.get("result")})
    out({"query": q, "total": (d or {}).get("total"), "results": res,
         "note": "Public scans submitted by others; dates show when the page looked like that, not now.",
         "source_url": url})


# ---------------------------------------------------------------- headers (active)
def cmd_headers(a):
    url = a.url if "://" in a.url else f"https://{a.url}"
    final, status, headers, body = fetch(url, tries=2)
    keep = ("server", "x-powered-by", "via", "content-type", "last-modified", "set-cookie", "location",
            "strict-transport-security", "content-security-policy", "x-generator", "cf-ray", "x-cache", "x-served-by")
    out({"WARNING": "ACTIVE: this request reached the target server, which can log this desk's IP (a Tor exit on a private desk).",
         "url": url, "final_url": final, "status": status,
         "headers": {k: v for k, v in headers.items() if k.lower() in keep or a.all},
         "body_bytes": len(body), "source_url": final})


def main():
    p = argparse.ArgumentParser(description="Passive domain/IP/ASN research (JSON output).")
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("rdap", help="registration data for a domain, IP/CIDR or ASN (AS13335)")
    x.add_argument("query"); x.set_defaults(f=cmd_rdap)
    x = s.add_parser("dns", help="DNS records via DNS-over-HTTPS")
    x.add_argument("name"); x.add_argument("--type", default="A,AAAA,MX,NS,TXT,CNAME,SOA,CAA"); x.set_defaults(f=cmd_dns)
    x = s.add_parser("mail", help="MX, SPF, DMARC and verification TXT records")
    x.add_argument("domain"); x.set_defaults(f=cmd_mail)
    x = s.add_parser("certs", help="hostnames from Certificate Transparency (crt.sh)")
    x.add_argument("domain"); x.add_argument("--subdomains", action="store_true", help="include *.domain"); x.set_defaults(f=cmd_certs)
    x = s.add_parser("ip", help="network, ASN, rough geolocation and reverse DNS of an IP")
    x.add_argument("ip"); x.set_defaults(f=cmd_ip)
    x = s.add_parser("asn", help="holder and announced prefixes of an ASN")
    x.add_argument("asn"); x.add_argument("--limit", type=int, default=200); x.set_defaults(f=cmd_asn)
    x = s.add_parser("history", help="first/last Wayback Machine capture of a domain")
    x.add_argument("domain"); x.set_defaults(f=cmd_history)
    x = s.add_parser("urlscan", help="public urlscan.io scans (domain or urlscan query like ip:1.2.3.4)")
    x.add_argument("query"); x.add_argument("--size", type=int, default=20); x.set_defaults(f=cmd_urlscan)
    x = s.add_parser("headers", help="ACTIVE: fetch HTTP headers from the target itself")
    x.add_argument("url"); x.add_argument("--all", action="store_true"); x.set_defaults(f=cmd_headers)
    a = p.parse_args()
    try:
        a.f(a)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
