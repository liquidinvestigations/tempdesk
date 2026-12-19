# Example 2: Who hosts a public body's website and mail?

Question: "Where are the website and the mail of the Greek National Intelligence Service (nis.gr) hosted?"

Plan: resolve the web name and the mail records, then look up the owner of each IP address and its
network (ASN). All passive: DNS resolvers and registries, not the target's servers.

```bash
N=/home/desk/.openinterpreter/skills/osint-domains-ip/scripts/net.py
python3 -I $N rdap nis.gr
python3 -I $N dns www.nis.gr --type A,CNAME
python3 -I $N mail nis.gr
python3 -I $N dns mail.nis.gr --type A
python3 -I $N ip 45.60.154.222
python3 -I $N ip 84.205.246.85
python3 -I $N asn AS35506 --limit 3
```

## Output (run 2026-12-19, trimmed)

`rdap nis.gr`:
```
error: RDAP: not found (https://rdap.org/domain/nis.gr). Either the domain is not registered, or its TLD
has no public RDAP (many ccTLDs, e.g. .de): then use the registry's web WHOIS in the browser.
```

`dns www.nis.gr`:
```
CNAME www.nis.gr -> xzuf74h.impervadns.net.     A xzuf74h.impervadns.net -> 45.60.154.222
```

`mail nis.gr`:
```
"mx": ["10 mail.nis.gr."], "spf": ["v=spf1 mx -all"],
"dmarc": ["v=DMARC1; p=none; rua=mailto:dmarc100@nis.gr; fo=1"],
"other_txt": ["globalsign-domain-verification=BD28DE57898CFB6988F21CA3C3C9D9ED"]
```

`dns mail.nis.gr`: `A 84.205.246.85`

`ip 45.60.154.222`: prefix `45.60.154.0/24`, AS19551 `INCAPSULA - Incapsula Inc`, geolocation `US` (country centroid).

`ip 84.205.246.85`: prefix `84.205.246.0/24`, AS35506 `SYZEFXIS INFORMATION SOCIETY S.A.`, geolocation
`GR, Thessaloniki`, reverse DNS `mail.nis.gr.`, Shodan InternetDB: port 25 only.

`asn AS35506`: holder `SYZEFXIS INFORMATION SOCIETY S.A.`, 61 announced prefixes.

## Interpretation

- The website sits behind Imperva (Incapsula), a CDN and web firewall. The IP belongs to Imperva, not to
  the service; it says nothing about where the real web server is.
- Mail is self-run on a host whose reverse DNS is `mail.nis.gr`, in a network of Syzefxis, the Greek
  public-sector network. The SPF record allows only that MX to send (`mx -all`).
- DMARC is `p=none`: failing mail is reported, not rejected. That is a configuration fact, not a finding
  of wrongdoing.
- The GlobalSign verification token shows a certificate was ordered from GlobalSign; the same token on
  another domain would link the two to one account.
- .gr has no public RDAP: registration data must be looked up in the browser at the .gr registry's
  WHOIS page.

## notes.md

```
2026-12-19 nis.gr web: www CNAME -> Imperva (AS19551), so the origin is hidden.
Mail: MX mail.nis.gr = 84.205.246.85, AS35506 Syzefxis (GR public-sector network), PTR matches, port 25 (InternetDB).
SPF mx -all; DMARC p=none. .gr: no RDAP, check registry WHOIS manually.
```

## report.md

```
The service's website is served through Imperva's network (www.nis.gr is an alias of an impervadns.net
host), while its mail server, mail.nis.gr, is in an address block of Syzefxis Information Society S.A.
(AS35506) ([DNS via Cloudflare DoH](https://cloudflare-dns.com/dns-query?name=www.nis.gr&type=CNAME);
[RIPEstat](https://stat.ripe.net/data/network-info/data.json?resource=84.205.246.85), retrieved 2026-12-19).
```

## Pitfalls met

- MaxMind's "US" for the Imperva address is the country centroid (37.751, -97.822), not a location.
- Do not run `headers` or port scans against a security service's hosts: `headers` contacts the target and
  the request would appear in its logs. Everything above was passive.
