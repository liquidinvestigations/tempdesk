#!/usr/bin/env python3
"""Scholarly literature lookups for research and for vetting experts and claims. Python 3 stdlib only; JSON out.

Sources and endpoints (checked 2026-12-19):
  OpenAlex          api.openalex.org/works, /authors (keyless shares a small daily budget per IP;
                    set OPENALEX_API_KEY, free at openalex.org/settings/api, for your own budget)
  Crossref          api.crossref.org/works/<doi>, /works?query= (retractions/corrections in `updated-by`,
                    includes Retraction Watch data).
  Semantic Scholar  api.semanticscholar.org/graph/v1/paper/DOI:<doi> (keyless, shared rate limit;
                    optional S2_API_KEY)
  arXiv             export.arxiv.org/api/query (Atom; max 1 request per 3 s)
  PubMed            eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi + esummary.fcgi (3 req/s keyless;
                    optional NCBI_API_KEY)

Usage: python3 -I scholar.py <subcommand> ... (see --help)
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fetch(url, headers=None, raw=False, soft=False):
    h = {"User-Agent": UA}
    h.update(headers or {})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=60) as r:
                body = r.read().decode("utf-8", "replace")
            return body if raw else json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(int(e.headers.get("Retry-After") or 0) or 5 * (attempt + 1))
                continue
            msg = f"HTTP {e.code} from {url}: {e.read()[:300].decode('utf-8', 'replace')}"
            if soft:
                return {"_error": msg}
            raise SystemExit(msg)
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            if soft:
                return {"_error": f"network error for {url}: {e}"}
            raise SystemExit(f"network error for {url}: {e}")


def q(d):
    return urllib.parse.urlencode({k: v for k, v in d.items() if v is not None})


def out(source, records, **extra):
    print(json.dumps({"retrieved_at": now(), "source": source, **extra, "count": len(records),
                      "results": records}, indent=1, ensure_ascii=False))


def clean_doi(doi):
    doi = doi.strip()
    for p in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        if doi.lower().startswith(p):
            doi = doi[len(p):]
    return doi


# ---------------------------------------------------------------- OpenAlex
def oa(path, params, soft=False):
    params = dict(params)
    if os.environ.get("OPENALEX_API_KEY"):
        params["api_key"] = os.environ["OPENALEX_API_KEY"]
    return fetch("https://api.openalex.org/" + path + ("?" + q(params) if params else ""), soft=soft)


def abstract(inv):
    if not inv:
        return None
    pos = sorted((i, w) for w, idx in inv.items() for i in idx)
    return " ".join(w for _, w in pos)


def oa_work(w, with_abstract=False):
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    rec = {"title": w.get("display_name"), "year": w.get("publication_year"), "date": w.get("publication_date"),
           "type": w.get("type"), "doi": (w.get("doi") or "").replace("https://doi.org/", "") or None,
           "venue": src.get("display_name"), "venue_type": src.get("type"),
           "authors": [{"name": (a.get("author") or {}).get("display_name"), "orcid": (a.get("author") or {}).get("orcid"),
                        "institutions": [i.get("display_name") for i in a.get("institutions", [])]}
                       for a in w.get("authorships", [])[:15]],
           "cited_by_count": w.get("cited_by_count"), "is_retracted": w.get("is_retracted"),
           "open_access_url": (w.get("open_access") or {}).get("oa_url"),
           "openalex_id": w.get("id"),
           "source_url": w.get("doi") or w.get("id")}
    if with_abstract:
        rec["abstract"] = abstract(w.get("abstract_inverted_index"))
    return rec


def cmd_works(a):
    f = []
    if a.from_year or a.to_year:
        f.append(f"publication_year:{a.from_year or ''}-{a.to_year or ''}")
    if a.type:
        f.append(f"type:{a.type}")
    if a.oa:
        f.append("is_oa:true")
    d = oa("works", {"search": a.query, "filter": ",".join(f) or None, "per-page": a.limit,
                     "sort": "cited_by_count:desc" if a.most_cited else None})
    out("openalex", [oa_work(w, a.abstracts) for w in d.get("results", [])], total=d.get("meta", {}).get("count"))


def cmd_author(a):
    d = oa("authors", {"search": a.name, "per-page": a.limit})
    recs = []
    for x in d.get("results", []):
        recs.append({"name": x.get("display_name"), "orcid": x.get("orcid"), "works_count": x.get("works_count"),
                     "cited_by_count": x.get("cited_by_count"),
                     "h_index": (x.get("summary_stats") or {}).get("h_index"),
                     "last_known_institutions": [i.get("display_name") for i in x.get("last_known_institutions") or []],
                     "affiliation_history": [{"institution": (af.get("institution") or {}).get("display_name"),
                                              "years": af.get("years")} for af in x.get("affiliations", [])[:10]],
                     "topics": [t.get("display_name") for t in (x.get("topics") or [])[:5]],
                     "openalex_id": x.get("id"), "works_api": x.get("works_api_url"),
                     "source_url": x.get("orcid") or x.get("id")})
    out("openalex", recs, note="Several records can be the same person (or one record can mix people): compare ORCID, institutions, topics.")


def cmd_author_works(a):
    aid = a.author_id.rsplit("/", 1)[-1]
    d = oa("works", {"filter": f"author.id:{aid}", "sort": "publication_date:desc", "per-page": a.limit})
    out("openalex", [oa_work(w) for w in d.get("results", [])], total=d.get("meta", {}).get("count"))


# ---------------------------------------------------------------- DOI: Crossref + OpenAlex + Semantic Scholar
def crossref(path, params=None):
    params = dict(params or {})
    return fetch("https://api.crossref.org/" + path + ("?" + q(params) if params else ""), soft=True)


def cmd_doi(a):
    doi = clean_doi(a.doi)
    qd = urllib.parse.quote(doi, safe="/()")
    rec = {"doi": doi, "source_url": f"https://doi.org/{doi}"}
    cr = crossref(f"works/{qd}")
    if "_error" in cr:
        rec["crossref_error"] = cr["_error"]
    else:
        m = cr["message"]
        rec["crossref"] = {"title": (m.get("title") or [None])[0], "type": m.get("type"),
                           "container": (m.get("container-title") or [None])[0], "publisher": m.get("publisher"),
                           "issued": "-".join(str(x) for x in (m.get("issued", {}).get("date-parts") or [[]])[0]),
                           "authors": [" ".join(filter(None, [p.get("given"), p.get("family")])) + (f" ({p['ORCID']})" if p.get("ORCID") else "")
                                       for p in m.get("author", [])[:20]],
                           "cited_by_count": m.get("is-referenced-by-count"), "issn": m.get("ISSN"),
                           "api_url": f"https://api.crossref.org/works/{qd}"}
        rec["updates"] = [{"type": u.get("type"), "notice_doi": u.get("DOI"), "date": (u.get("updated") or {}).get("date-time"),
                           "data_source": u.get("source"), "source_url": f"https://doi.org/{u.get('DOI')}"}
                          for u in m.get("updated-by", [])]
    w = oa(f"works/doi:{qd}", {}, soft=True)
    rec["openalex"] = oa_work(w, with_abstract=True) if w and "id" in w else None
    s2h = {"x-api-key": os.environ["S2_API_KEY"]} if os.environ.get("S2_API_KEY") else {}
    s2 = fetch(f"https://api.semanticscholar.org/graph/v1/paper/DOI:{qd}?fields=title,citationCount,influentialCitationCount,venue,publicationTypes,externalIds,url",
               s2h, soft=True)
    rec["semantic_scholar"] = s2
    retracted = any(u["type"] == "retraction" for u in rec.get("updates", [])) or bool((rec["openalex"] or {}).get("is_retracted"))
    rec["retracted"] = retracted if ("crossref" in rec or rec["openalex"]) else "unknown: DOI not found"
    out("crossref+openalex+semanticscholar", [rec])


def cmd_crossref(a):
    d = crossref("works", {"query": a.query, "rows": a.limit,
                           "filter": f"from-pub-date:{a.from_year}" if a.from_year else None})
    if "_error" in d:
        raise SystemExit(d["_error"])
    recs = [{"title": (m.get("title") or [None])[0], "doi": m.get("DOI"), "type": m.get("type"),
             "container": (m.get("container-title") or [None])[0], "publisher": m.get("publisher"),
             "issued": "-".join(str(x) for x in (m.get("issued", {}).get("date-parts") or [[]])[0]),
             "authors": [" ".join(filter(None, [p.get("given"), p.get("family")])) for p in m.get("author", [])[:10]],
             "updated_by": [u.get("type") for u in m.get("updated-by", [])],
             "source_url": f"https://doi.org/{m.get('DOI')}"} for m in d["message"]["items"]]
    out("crossref", recs, total=d["message"].get("total-results"))


def cmd_cites(a):
    doi = clean_doi(a.doi)
    w = oa(f"works/doi:{urllib.parse.quote(doi, safe='/()')}", {})
    wid = w["id"].rsplit("/", 1)[-1]
    d = oa("works", {"filter": f"cites:{wid}", "sort": "publication_date:desc", "per-page": a.limit})
    out("openalex", [oa_work(x) for x in d.get("results", [])], cited_work=w.get("display_name"),
        total=d.get("meta", {}).get("count"))


# ---------------------------------------------------------------- arXiv
def cmd_arxiv(a):
    url = "https://export.arxiv.org/api/query?" + q({"search_query": a.query if ":" in a.query else " AND ".join(f"all:{w}" for w in a.query.split()),
                                                     "max_results": a.limit, "sortBy": a.sort, "sortOrder": "descending"})
    ns = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(fetch(url, raw=True))
    recs = []
    for e in root.findall("a:entry", ns):
        t = lambda tag: (e.findtext(tag, default="", namespaces=ns) or "").strip()
        doi = e.find("arxiv:doi", ns)
        recs.append({"title": " ".join(t("a:title").split()), "published": t("a:published"), "updated": t("a:updated"),
                     "authors": [x.findtext("a:name", namespaces=ns) for x in e.findall("a:author", ns)],
                     "summary": " ".join(t("a:summary").split()),
                     "primary_category": (e.find("arxiv:primary_category", ns).get("term") if e.find("arxiv:primary_category", ns) is not None else None),
                     "journal_doi": doi.text if doi is not None else None,
                     "peer_reviewed": "unknown (preprint)" if doi is None else "published version has a DOI",
                     "source_url": t("a:id")})
    out("arxiv", recs)


# ---------------------------------------------------------------- PubMed
def cmd_pubmed(a):
    key = {"api_key": os.environ["NCBI_API_KEY"]} if os.environ.get("NCBI_API_KEY") else {}
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    s = fetch(base + "esearch.fcgi?" + q({"db": "pubmed", "term": a.query, "retmode": "json", "retmax": a.limit,
                                          "sort": "pub_date" if a.by_date else "relevance", **key}))
    ids = s["esearchresult"]["idlist"]
    recs = []
    if ids:
        time.sleep(0.4)
        d = fetch(base + "esummary.fcgi?" + q({"db": "pubmed", "id": ",".join(ids), "retmode": "json", **key}))["result"]
        for i in ids:
            x = d.get(i, {})
            recs.append({"pmid": i, "title": x.get("title"), "pubdate": x.get("pubdate"), "journal": x.get("fulljournalname") or x.get("source"),
                         "authors": [au.get("name") for au in x.get("authors", [])[:15]], "pubtype": x.get("pubtype"),
                         "doi": next((aid["value"] for aid in x.get("articleids", []) if aid.get("idtype") == "doi"), None),
                         "source_url": f"https://pubmed.ncbi.nlm.nih.gov/{i}/"})
    out("pubmed", recs, total=int(s["esearchresult"].get("count", 0)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)

    def sub(name, fn, help_):
        x = s.add_parser(name, help=help_)
        x.set_defaults(fn=fn)
        return x

    x = sub("works", cmd_works, "search papers (OpenAlex)"); x.add_argument("query")
    x.add_argument("--from-year", type=int); x.add_argument("--to-year", type=int)
    x.add_argument("--type", help="article, preprint, book, book-chapter, dataset, review ...")
    x.add_argument("--oa", action="store_true", help="open access only"); x.add_argument("--most-cited", action="store_true")
    x.add_argument("--abstracts", action="store_true"); x.add_argument("--limit", type=int, default=25)
    x = sub("author", cmd_author, "find researchers by name (OpenAlex): ORCID, affiliations, h-index"); x.add_argument("name")
    x.add_argument("--limit", type=int, default=10)
    x = sub("author-works", cmd_author_works, "latest works of an OpenAlex author id (A123...)"); x.add_argument("author_id")
    x.add_argument("--limit", type=int, default=50)
    x = sub("doi", cmd_doi, "everything about one DOI incl. retractions/corrections"); x.add_argument("doi")
    x = sub("crossref", cmd_crossref, "search Crossref metadata"); x.add_argument("query")
    x.add_argument("--from-year"); x.add_argument("--limit", type=int, default=20)
    x = sub("cites", cmd_cites, "works citing a DOI, newest first (OpenAlex)"); x.add_argument("doi")
    x.add_argument("--limit", type=int, default=50)
    x = sub("arxiv", cmd_arxiv, "search arXiv preprints (field syntax ok: au:name, ti:word)"); x.add_argument("query")
    x.add_argument("--limit", type=int, default=20)
    x.add_argument("--sort", choices=["relevance", "submittedDate", "lastUpdatedDate"], default="relevance")
    x = sub("pubmed", cmd_pubmed, "search PubMed (biomedical)"); x.add_argument("query")
    x.add_argument("--limit", type=int, default=20); x.add_argument("--by-date", action="store_true")
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
