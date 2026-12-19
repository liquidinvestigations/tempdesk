"""Checks and DNS records that must run from inside the root VM, where the platform runs (Python stdlib only).

platform/install.sh runs it in a short-lived pod, with the secrets as environment variables:

  cloudflare   CLOUDFLARE_API_TOKEN can read the zone of DOMAIN and edit its DNS records (it creates and
               deletes a TXT record _tempdesk-check.DOMAIN)
  dns ADDR     A records DOMAIN and *.DOMAIN -> ADDR (a private address: the names resolve publicly but
               connect only over the tempdesk WireGuard); refuses if other record types exist for them
  llm          LLM_UPSTREAM_URL/v1/models answers with LLM_UPSTREAM_KEY and lists LLM_MODEL

Prints one line per check, never a secret. Exit status 1 on the first failure.
"""
import ipaddress
import json
import os
import sys
import urllib.error
import urllib.request

CF = "https://api.cloudflare.com/client/v4"


def fail(msg):
    print("FAIL", msg)
    sys.exit(1)


def call(method, url, token, body=None):
    req = urllib.request.Request(url, method=method, data=None if body is None else json.dumps(body).encode())
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, OSError) as e:
        fail(f"{url}: {e}")


def cf_errors(resp):
    return "; ".join(f"{e.get('code')}: {e.get('message')}" for e in resp.get("errors", [])) or "no detail"


def zone(domain, token):
    """The Cloudflare zone that holds domain: the longest suffix of it the token can see."""
    labels = domain.split(".")
    for i in range(len(labels) - 1):
        name = ".".join(labels[i:])
        st, r = call("GET", f"{CF}/zones?name={name}", token)
        if st != 200:
            fail(f"Cloudflare refused the token ({st}: {cf_errors(r)}). If it is limited to client IPs, "
                 "allow the root VM's outgoing address")
        if r.get("result"):
            return r["result"][0]["id"], name
    fail(f"the token sees no Cloudflare zone for {domain} (it needs Zone:Read on it)")


def cloudflare(domain, token):
    zid, zname = zone(domain, token)
    print(f"ok   Cloudflare zone {zname} is visible to the token")
    name = f"_tempdesk-check.{domain}"
    st, r = call("POST", f"{CF}/zones/{zid}/dns_records", token,
                 {"type": "TXT", "name": name, "content": "tempdesk install check", "ttl": 60})
    if not r.get("success"):
        fail(f"the token can't create DNS records in {zname} ({st}: {cf_errors(r)}); it needs DNS:Edit")
    st, d = call("DELETE", f"{CF}/zones/{zid}/dns_records/{r['result']['id']}", token)
    if not d.get("success"):
        fail(f"the token created {name} but can't delete it ({st}: {cf_errors(d)}); remove it by hand")
    print(f"ok   the token can edit DNS records in {zname}")


def dns(domain, token, addr):
    if not ipaddress.ip_address(addr).is_private:
        fail(f"{addr} is not a private address")
    zid, _ = zone(domain, token)
    for name in (domain, f"*.{domain}"):
        _, cur = call("GET", f"{CF}/zones/{zid}/dns_records?name={name}", token)
        recs = cur.get("result", [])
        other = sorted({x["type"] for x in recs if x["type"] != "A"})
        if other:
            fail(f"{name} has other records ({', '.join(other)}); remove them first")
        body = {"type": "A", "name": name, "content": addr, "ttl": 300, "proxied": False,
                "comment": "tempdesk (private WireGuard address)"}
        if not recs:
            st, r = call("POST", f"{CF}/zones/{zid}/dns_records", token, body)
            what = "created"
        elif len(recs) == 1:
            if recs[0]["content"] == addr and not recs[0]["proxied"]:
                print(f"ok   {name} A {addr}")
                continue
            st, r = call("PUT", f"{CF}/zones/{zid}/dns_records/{recs[0]['id']}", token, body)
            what = f"updated from {recs[0]['content']}"
        else:
            fail(f"{name} has {len(recs)} A records; leave one")
        if not r.get("success"):
            fail(f"{name}: {cf_errors(r)}")
        print(f"ok   {name} A {addr} ({what})")


def llm(url, key, model):
    st, r = call("GET", url.rstrip("/") + "/v1/models", key)
    if st != 200:
        fail(f"{url}/v1/models answered {st} with LLM_UPSTREAM_KEY")
    ids = [m.get("id") for m in r.get("data", [])]
    if model not in ids:
        fail(f"model {model!r} is not served by {url} (it lists: {', '.join(map(str, ids)) or 'none'})")
    print(f"ok   {url} serves {model}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    e = os.environ
    if cmd == "cloudflare":
        cloudflare(e["DOMAIN"], e["CLOUDFLARE_API_TOKEN"])
    elif cmd == "dns" and len(sys.argv) == 3:
        dns(e["DOMAIN"], e["CLOUDFLARE_API_TOKEN"], sys.argv[2])
    elif cmd == "llm":
        llm(e["LLM_UPSTREAM_URL"], e["LLM_UPSTREAM_KEY"], e["LLM_MODEL"])
    else:
        fail("usage: preflight.py cloudflare | dns ADDR | llm")


if __name__ == "__main__":
    main()
