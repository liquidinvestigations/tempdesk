# Example 3: do the automatable part, then write the steps only the person can take

Question: what can be found about the phone number +44 20 7219 3000 (the UK Parliament switchboard, a public
number)? Phone research is the "Phone Number Research" section of the catalogue; no osint-* skill covers it.
Run on a normal desk on 2026-12-21. Outputs are real, trimmed.

## 1. The section

```bash
K=/home/desk/.openinterpreter/skills/osint-catalogue/scripts/catalogue.py
python3 -I $K section "phone number"
```

As id, kind, normal reach, private reach, access, name:

```
ao0526 tool-repo  script      script      install                     PhoneInfoga
ao0527 website    script      unreachable browse                      Reverse Phone Lookup
ao0533 website    script      bot-check   api,browse,paid             Twilio
ao0532 website    script      script      browse                      Truecaller
ao0522 website    bot-check   bot-check   browse                      FreeCarrierLookup
```

and, from the Telegram section, bots such as ao0389 (`kind` telegram-bot, `access` person).

## 2. The part the desk does: PhoneInfoga from a release binary

```
"repo": {"stacks": ["go", "docker"], "releases": 53, "stars": 19052, "license": "GPL-3.0"},
"how": "download the linux-amd64 asset of the latest release ... check its checksum ... chmod +x; run --help"
```

```bash
cd $OSINT_CASE && mkdir -p tools/phoneinfoga && cd tools/phoneinfoga
curl -sL https://api.github.com/repos/sundowndev/phoneinfoga/releases/latest | python3 -c '...print tag and asset URLs...'
B=https://github.com/sundowndev/phoneinfoga/releases/download/v2.11.0
curl -sLO $B/phoneinfoga_Linux_x86_64.tar.gz && curl -sLO $B/phoneinfoga_checksums.txt
grep Linux_x86_64.tar.gz phoneinfoga_checksums.txt | sha256sum -c -      # phoneinfoga_Linux_x86_64.tar.gz: OK
tar xzf phoneinfoga_Linux_x86_64.tar.gz phoneinfoga && ./phoneinfoga version   # PhoneInfoga 2.11.0-5f6156f
cd $OSINT_CASE && tools/phoneinfoga/phoneinfoga scan -n '+44 20 7219 3000' > sources/phoneinfoga-uk-parliament.txt
```

```
Results for local
Local: 020 7219 3000
E164: +442072193000
International: 442072193000
Country: GB

Results for ovh
Found: false

Results for googlesearch
Social media:
	URL: https://www.google.com/search?q=site%3Afacebook.com+intext%3A%22442072193000%22+%7C+...
Disposable providers:
	URL: https://www.google.com/search?q=site%3Areceive-sms-now.com+intext%3A%22442072193000%22+...

3 scanner(s) succeeded
```

`googlesearch` only writes search URLs; it does not search. Run their queries with `web_search` (Google refuses
plain requests from desks). `phoneinfoga scanners` also lists `numverify` and `googlecse`, which need API keys.

## 3. The report section

The agent does not stop for these. It writes them into `report.md` and repeats them in the closing message:

```markdown
## Next steps for you

1. **Carrier and line type (Numverify, free plan, needs a key).** PhoneInfoga can ask Numverify for the carrier and
   whether the line is mobile or fixed. Create a free account at https://numverify.com/ in Firefox ESR on the
   desk, copy the API key from the dashboard, and paste it in the chat. I will run the scan again with it for
   this task only and keep the key out of the case files.
2. **Twilio Lookup (an account, paid per lookup).** https://www.twilio.com/docs/lookup/v2-api gives the carrier and
   caller name where available. Twilio refused this private desk's Tor address in the trial; from a normal desk
   the page loads. https://www.twilio.com/en-us/lookup/pricing listed $0.0015 to $0.008 per request on
   2026-12-21. Only worth it if step 1 does not answer the carrier.
3. **Caller-ID apps (your phone).** Truecaller and Sync.ME show the name other users saved for a number. Look
   the number up in the app on your phone and send a screenshot of what it shows.
4. **Telegram lookup bots (your Telegram account).** The catalogue lists phone lookup bots, for example
   https://t.me/Getcontact123qwerty_bot (ao0389). Open it in your Telegram (web.telegram.org works in Firefox
   ESR), send `+442072193000`, and paste the answer back. The list describes it as "Name/phone/email search +
   vehicle data".
5. **Reverse Phone Lookup (normal desk).** https://www.reversephonelookup.com/ answered a Cloudflare check to
   this private desk. A normal desk reached it in the trial.
```

## What makes a step useful

- One concrete action, the address, what it would answer, and what to send back.
- Facts from the record (`normal`, `private`, `access`, `next_steps`) and from the page (pricing, free tier),
  not guesses.
- Ordered by cost to the person: free and quick first.
