# Example 1: Is a company's domain still in use, and since when did it exist?

Question: "Is intellexa.com (the vendor in the Predator spyware case) still online? Who registered it and
how long has it existed?"

Plan: registration (RDAP), live DNS, certificate history, archive history, passive subdomains. All passive:
nothing here contacts intellexa.com's own servers.

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py init "intellexa domain"
export OSINT_CASE=/home/desk/Desktop/intellexa-domain
N=/home/desk/.openinterpreter/skills/osint-domains-ip/scripts/net.py
python3 -I $N rdap intellexa.com          > $OSINT_CASE/sources/rdap.json
python3 -I $N dns intellexa.com --type A,MX,NS,TXT
python3 -I $N certs intellexa.com --subdomains > $OSINT_CASE/sources/certs.json
python3 -I $N history intellexa.com
subfinder -silent -d intellexa.com
```

## Output (run 2026-12-19, trimmed)

`rdap`:
```
"status": ["client transfer prohibited", "pending delete"],
"events": {"registration": "2016-10-19T04:03:12Z", "expiration": "2026-10-19T04:03:12Z",
           "last changed": "2026-12-19T09:43:00Z"},
"nameservers": ["COCO.BUNNY.NET", "KIKI.BUNNY.NET"],
"entities": [{"roles": ["registrar"], "fn": "NETIM SAS"}, {"roles": ["abuse"], "email": "abuse@netim.net"}],
"source_url": "https://rdap.verisign.com/com/v1/domain/intellexa.com"
```

`dns`: every type answers `"status": "NXDOMAIN"`.

`certs` (163 certificates):
```
{"name": "intellexa.com",     "first_seen": "2019-03-11", "last_seen": "2026-08-08", "cert_count": 110,
 "issuers": ["CLOUDFLARE, INC.", "GoDaddy.com, Inc.", "Google Trust Services", "Let's Encrypt"]}
{"name": "www.intellexa.com", "first_seen": "2019-03-11", "last_seen": "2026-09-10", "cert_count": 90}
{"name": "*.intellexa.com",   "first_seen": "2024-06-23", "last_seen": "2025-03-29", "cert_count": 13}
```

`history`:
```
"first_capture": {"timestamp": "20040407125428", "url": "http://intellexa.com:80/", "status": "200"},
"last_capture":  {"timestamp": "20260818034223", "url": "https://intellexa.com/", "status": "404"}
```

`subfinder`: `exchange.intellexa.com`, `office.intellexa.com`, `www.intellexa.com`.

## Interpretation

- The domain expired on 2026-10-19 and is in "pending delete": the registration was not renewed. It no
  longer resolves (NXDOMAIN), so the website and any mail on it are offline.
- The current registration dates from 2016-10-19, through the French registrar NETIM. The registrant is
  not shown (no contact entity in the answer), which is normal for .com since GDPR.
- Certificates were issued from March 2019 until September 2026, so a site was served over HTTPS in that
  period. The last Wayback capture (2026-08-18) already returned 404.
- The first Wayback capture (2004) is older than the 2016 registration. The name was registered before
  by someone else: do not attribute pre-2016 content to the company without checking it.
- `exchange.` and `office.` suggest self-hosted or Microsoft mail at some point. They are names from
  passive sources, not proof that the hosts existed recently.

Not shown: who owns the company, or where the servers were. For hosting history use `ip` on old A
records found in archived pages, or keyed passive-DNS services.

## notes.md

```
2026-12-19 intellexa.com: RDAP pending delete, expired 2026-10-19, registered 2016-10-19 (NETIM). NXDOMAIN now.
Certs 2019-03 .. 2026-09 (163). Wayback first 2004 (earlier owner?), last 2026-08-18 = 404.
Lead: exchange./office. subdomains (subfinder, passive). Not checked further.
```

## report.md

```
The domain intellexa.com was registered on 19 October 2016 and expired on 19 October 2026; on
19 December 2026 the registry listed it as "pending delete" and it no longer resolved
([RDAP, Verisign](https://rdap.verisign.com/com/v1/domain/intellexa.com), retrieved 2026-12-19).
```

## Pitfalls met

- crt.sh sometimes answers an empty list or HTTP 502; `certs` then falls back to Cert Spotter, which lists
  only unexpired certificates. Read `notes` in the output before saying "no certificates".
- Wayback age is not registration age. Compare with the RDAP `registration` date.
