# Example: is this Bluesky account really the organisation, and since when?

Run on 2026-12-19 from the repo copy of `social.py`. Outputs are real, trimmed.

## Question

"Posts attributed to The Citizen Lab circulate from the Bluesky account `citizenlab.ca`. Is the account
controlled by the organisation, since when, and what did it post about its latest report?"

## Plan

1. Profile: DID, creation date, counts.
2. Handle history from the PLC directory: earlier handles and hosting servers.
3. Domain proof: a domain handle is valid only if the domain publishes the DID (DNS TXT `_atproto`).
4. Latest posts, saved with their `at://` URIs.

## Commands

```bash
S=/home/desk/.openinterpreter/skills/osint-social-media/scripts/social.py
N=/home/desk/.openinterpreter/skills/osint-domains-ip/scripts/net.py
python3 -I $S bsky-profile citizenlab.ca          > $OSINT_CASE/sources/bsky-profile.json
python3 -I $S bsky-history citizenlab.ca          > $OSINT_CASE/sources/bsky-history.json
python3 -I $N dns _atproto.citizenlab.ca --type TXT > $OSINT_CASE/sources/atproto-txt.json
python3 -I $S bsky-posts citizenlab.ca --limit 20 > $OSINT_CASE/sources/bsky-posts.json
```

## Output (trimmed)

`bsky-profile`:

```json
"did": "did:plc:owxuxxmxr7st5iwhfwgjhknq", "handle": "citizenlab.ca", "displayName": "The Citizen Lab",
"description": "We are an academic research unit at the University of Toronto ...",
"createdAt": "2023-06-13T15:55:35.861Z", "followersCount": 13519, "postsCount": 295
```

`bsky-history` (4 operations):

```
2023-06-13T15:55:35Z  handles ["citizenlab.bsky.social"]  pds https://bsky.social
2023-06-14T01:39:14Z  handles ["citizenlab.ca"]           pds https://bsky.social
2023-11-13T01:18:58Z  handles ["citizenlab.ca"]           pds https://amanita.us-east.host.bsky.network
2026-12-18T03:07:17Z  handles ["citizenlab.ca"]           ...
```

`dns _atproto.citizenlab.ca TXT`:

```json
"data": "\"did=did:plc:owxuxxmxr7st5iwhfwgjhknq\"", "source_url": "https://cloudflare-dns.com/dns-query?name=_atproto.citizenlab.ca&type=TXT"
```

`bsky-posts` (newest first; the first item is a repost by another account):

```
2026-12-18T15:34  rondeibert.bsky.social  "I wrote this @theglobeandmail.com oped 24 years ago next month ..."
2026-12-17T14:57  citizenlab.ca  "4/ We urge all users to install the latest updates for WeChat. ..."
2026-12-17T14:57  citizenlab.ca  "3/ The implementation of the exploit may have been assisted by AI, ..."
```

## Interpretation

- The DNS record of citizenlab.ca names the same DID as the account, so whoever controls the citizenlab.ca
  domain set this handle. That is the organisation's own proof, stronger than a display name or avatar.
- The account was created 2023-06-13 as `citizenlab.bsky.social` and switched to the domain handle the
  next day. No earlier unrelated handles: it was not a repurposed account.
- Author feeds include reposts. The top item was written by `rondeibert.bsky.social`, not by the
  organisation. Check the `author` field before attributing a post.

## notes.md

```
2026-12-19 bsky citizenlab.ca = did:plc:owxuxxmxr7st5iwhfwgjhknq, created 2023-06-13, domain handle since
  2023-06-14, _atproto TXT on citizenlab.ca matches the DID. Posts 2026-12-17: WeChat exploit thread.
```

## report.md

```
The Bluesky account citizenlab.ca is controlled by the holder of the citizenlab.ca domain: the domain's
DNS record names the account's identifier (did:plc:owxuxxmxr7st5iwhfwgjhknq; DNS lookup 2026-12-19). On
17 December 2026 it posted that a WeChat exploit chain had been fixed server-side by 10 October 2026
(https://bsky.app/profile/citizenlab.ca, retrieved 2026-12-19).
```

## Pitfalls met

- Reposts appear in author feeds. Always read `author`.
- A `.bsky.social` handle proves nothing about identity. Only a domain handle with a matching `_atproto`
  record (or `https://DOMAIN/.well-known/atproto-did`) ties the account to a domain. Here the well-known
  file returned the site's 404 page, and the DNS record was the proof.
