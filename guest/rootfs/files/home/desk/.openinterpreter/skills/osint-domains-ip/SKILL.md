---
name: osint-domains-ip
description: Use when researching a website, domain, IP address, ASN or hosting provider: WHOIS/RDAP registration, DNS, MX/SPF/DMARC, subdomains from certificate transparency, reverse DNS, open ports, site age, who hosts or registered it, links between domains. Passive by default.
---

# Domains, IPs and networks (passive)

Find who registered a domain, where it is hosted, which mail and SaaS providers it uses, what subdomains
exist, and how old it is, without contacting the target. One script, JSON output, Python standard library.

Script: `/home/desk/.openinterpreter/skills/osint-domains-ip/scripts/net.py`

## Quick start

```bash
NET="python3 -I /home/desk/.openinterpreter/skills/osint-domains-ip/scripts/net.py"
$NET rdap example.org            # registrar, created/expires, status, nameservers, contacts (domain, IP or AS13335)
$NET dns example.org             # A AAAA MX NS TXT CNAME SOA CAA via DNS-over-HTTPS
$NET dns example.org --type TXT  # one or more types, comma-separated
$NET mail example.org            # MX, SPF, DMARC policy, site-verification TXT tokens
$NET certs example.org --subdomains   # hostnames from Certificate Transparency (slow: up to 2 min)
$NET ip 203.0.113.5              # prefix, ASN holder, rough geolocation, reverse DNS, Shodan ports/CVEs
$NET asn AS13335                 # holder and announced prefixes
$NET history example.org         # first and last Wayback Machine capture (a lower bound on site age)
$NET urlscan example.org         # public urlscan.io scans: past IPs, titles, screenshots
$NET urlscan 'ip:203.0.113.5'    # any urlscan query: ip:, asn:, page.title:"...", hash:
$NET headers https://example.org # ACTIVE: contacts the target. Only when the user accepts that.
```

Save output for the record: `$NET rdap example.org > /home/desk/Desktop/case/rdap-example.org.json`.

## Workflow

1. `rdap` the domain: registrar, creation date, nameservers. Recently created domains matter.
2. `dns` and `mail`: hosting IPs, mail provider, SPF includes (marketing/CRM tools), verification tokens.
3. `ip` on each A record: ASN holder tells you the host or CDN; Shodan data lists other hostnames on the IP.
4. `certs --subdomains`: staging, mail, VPN, admin hosts. Check each with `dns` before reporting it as live.
5. `history`, then open the `view` URL in Firefox to see what the site used to say.
6. Pivot: the same Google Analytics/AdSense ID, verification token, nameserver pair, SPF `ip4:`
   or unusual registrar on two domains suggests one operator. Search the token with `urlscan` or a web search.

## Sources

| Source | Gives | Key | Touches target | Over Tor |
|---|---|---|---|---|
| rdap.org → registry RDAP | registration, contacts, dates | no | no | usually yes |
| cloudflare-dns.com / dns.google DoH | DNS records | no | no (asks resolvers) | yes |
| crt.sh | every certificate ever logged | no | no | yes, but slow and often HTTP 502 |
| api.certspotter.com (fallback) | unexpired certificates only | no (~10 req/hour) | no | yes |
| RIPEstat (stat.ripe.net) | prefix, ASN, MaxMind GeoLite location | no | no | yes |
| internetdb.shodan.io | open ports, hostnames, CVEs from Shodan's scans | no | no | **no** (403 to Tor, tested) |
| Wayback CDX (web.archive.org) | capture dates | no | no | yes, slow (80 s in testing) |
| urlscan.io search | past scans by others, IPs, screenshots | no (optional `URLSCAN_API_KEY`) | no | yes (tested) |
| `subfinder` (preinstalled) | subdomains from many passive sources at once | no | no | yes (tested) |
| `headers` subcommand | server, CMS, CDN headers | no | **YES** | yes |
| Shodan full, Censys, SecurityTrails, VirusTotal, DomainTools, RiskIQ/Defender TI | passive DNS history, full scans, reverse WHOIS | yes, paid or limited free | no | varies |

The script does not use the keyed services. If the user has an account, use the website in Firefox.
Passive DNS (which IPs a domain had in the past, which domains shared an IP) mostly needs those keyed
services; `urlscan` and `history` are the free partial substitutes.

## Pitfalls

- **CDNs hide the origin.** Cloudflare, Akamai, Fastly, AWS CloudFront IPs are shared by thousands of sites.
  The ASN holder of a CDN IP says nothing about the owner. Same for shared hosting.
- **WHOIS privacy.** Most registrant data is redacted (GDPR, privacy services). `redacted: true` is normal,
  not suspicious. Registrar, dates and nameservers remain useful.
- **ccTLDs.** Many (for example .de) have no public RDAP. `rdap` then says "not found": open the registry's
  web WHOIS in Firefox instead (DENIC for .de, nic.fr, ...). "Not found" can also mean unregistered.
- **IP geolocation is approximate**, often only the country is right. Never present it as a person's location.
- **Certificate names are not live hosts.** Confirm with `dns`. Wildcards (`*.example.org`) hide real names.
- **Dates are UTC.** RDAP `last changed` changes on renewals; do not read it as a change of owner.
- **Active vs passive.** Only `headers` touches the target. Opening the site in Firefox also does. On a
  normal desk the target sees the server's shared IP; on a private desk a Tor exit (and Tor exits are often
  blocked, which can change what you see).

## Verify and cite

- Every record has `source_url`; cite it with the `retrieved_at` time. RDAP and DNS change: archive the JSON.
- Confirm important findings with a second source (RDAP and registry web WHOIS; DoH and urlscan past IP).
- State inference as inference: "shares a Google site-verification token with X, which suggests a shared
  Google account" — not "is owned by".

Checked against the live services on 2026-12-19.

## Examples

- `/home/desk/.openinterpreter/skills/osint-domains-ip/examples/01-domain-status-and-history.md`: is a domain still live, since when (RDAP, DNS, certificates, Wayback, subfinder).
- `/home/desk/.openinterpreter/skills/osint-domains-ip/examples/02-who-hosts-web-and-mail.md`: who hosts a public body's website and mail (CDN, MX, IP owner, ASN).
