# Example: dates, title and canonical URL of a report page

Question: "When did Citizen Lab publish its report on Cytrox's Predator spyware, and has it changed since?"

## Plan

1. `page.py fetch` the report URL: status, final URL, meta tags, JSON-LD.
2. Compare the published and modified dates; note the canonical URL for citation.
3. If the content may have changed, compare with an early archived copy (osint-archives).

## Commands

```bash
P=/home/desk/.openinterpreter/skills/osint-web-pages/scripts/page.py
python3 -I $P fetch https://citizenlab.ca/2021/12/pegasus-vs-predator-dissidents-doubly-infected-iphone-reveals-cytrox-mercenary-spyware/ \
  --save $OSINT_CASE/sources/citizenlab-predator.html > $OSINT_CASE/sources/citizenlab-predator-fetch.json
```

Output (trimmed; real run 2026-12-19):

```json
{
 "final_url": "https://citizenlab.ca/research/pegasus-vs-predator-dissidents-doubly-infected-iphone-reveals-cytrox-mercenary-spyware/",
 "status": 200,
 "title": "The Citizen Lab",
 "canonical": "https://citizenlab.ca/research/pegasus-vs-predator-dissidents-doubly-infected-iphone-reveals-cytrox-mercenary-spyware/",
 "meta": [
  {"key": "og:type", "content": "article"},
  {"key": "og:title", "content": "Pegasus vs. Predator: Dissident's Doubly-Infected iPhone Reveals Cytrox Mercenary Spyware - The Citizen Lab"},
  {"key": "article:modified_time", "content": "2026-07-16T16:36:23+00:00"},
  {"key": "og:image", "content": "https://citizenlab.ca/wp-content/uploads/2021/12/Feat-image.jpeg"}
 ],
 "json_ld": [{"@graph": [{"@type": "WebPage",
   "datePublished": "2021-12-16T20:00:20+00:00",
   "dateModified": "2026-07-16T16:36:23+00:00", "inLanguage": "en-CA"}]}],
 "counts": {"links": 235, "external_links": 106, "scripts": 19,
   "external_scripts": ["cdnjs.cloudflare.com", "citizenlab.ca", "www.googletagmanager.com"]}
}
```

## Interpretation

- Published 2021-12-16 20:00 UTC (JSON-LD `datePublished`). The `og:image` path `/2021/12/` agrees.
- `dateModified` 2026-07-16 is the site's last edit of the page. On WordPress sites this often follows
  a site migration (the URL moved from `/2021/12/...` to `/research/...`), not a change of the findings.
  It does not tell you what changed. To know, compare the text with a 2021 Wayback capture.
- The HTML `<title>` is only "The Citizen Lab"; the real title is in `og:title`. Cite the article title
  from `og:title` or the page heading.
- Cite the canonical URL, and mention the old URL if other documents link to it.

## notes.md and report.md

```
- F: Citizen Lab report "Pegasus vs. Predator" published 2021-12-16 (JSON-LD datePublished), page modified 2026-07-16; URL moved to /research/ (sources/citizenlab-predator-fetch.json)
```

```
[2] Citizen Lab, "Pegasus vs. Predator: Dissident's Doubly-Infected iPhone Reveals Cytrox Mercenary
    Spyware", 16 December 2021, https://citizenlab.ca/research/pegasus-vs-predator-dissidents-doubly-infected-iphone-reveals-cytrox-mercenary-spyware/ (retrieved 2026-12-19)
```

## Pitfalls met

- Redirects: the URL you were given is not the one you cite. Always read `final_url` and `canonical`.
- `<title>` is unreliable on many CMSs; `og:title`, `json_ld` and the visible H1 are better.
