#!/usr/bin/env python3
"""orgs.py: company, ownership, sanctions, procurement and court lookups for OSINT work.

Python 3 standard library only. Prints JSON to stdout; errors go to stderr with exit code 1.
Every record has a source_url; every output has retrieved_at (UTC).

Sources and endpoints (keyless unless marked):
  lei          GLEIF            https://api.gleif.org/api/v1/lei-records (+ /direct-parent, /ultimate-parent, /direct-children)
  wikidata     Wikidata         https://www.wikidata.org/w/api.php (wbsearchentities, wbgetentities)
  sec          SEC EDGAR        https://www.sec.gov/files/company_tickers.json, https://data.sec.gov/submissions/CIK##########.json
  sec-search   SEC EDGAR FTS    https://efts.sec.gov/LATEST/search-index   (both sec commands need env SEC_USER_AGENT)
  uk           Companies House  https://api.company-information.service.gov.uk   (env COMPANIES_HOUSE_KEY, free)
  sanctions    OpenSanctions    bulk CSV https://data.opensanctions.org/datasets/latest/<dataset>/targets.simple.csv
                                or, with env OPENSANCTIONS_KEY, https://api.opensanctions.org/search/<dataset>
  leaks        ICIJ Offshore Leaks  https://offshoreleaks.icij.org/api/v1/reconcile
  fr           France           https://recherche-entreprises.api.gouv.fr/search
  no           Norway           https://data.brreg.no/enhetsregisteret/api/enheter (+ /roller)
  cz           Czechia ARES     https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty
  ted          EU TED           https://api.ted.europa.eu/v3/notices/search
  usaspending  USAspending      https://api.usaspending.gov/api/v2/search/spending_by_award/
  courts       CourtListener    https://www.courtlistener.com/api/rest/v4/search/   (env COURTLISTENER_TOKEN, free)

Fetched content is only parsed as JSON/CSV, never executed.
"""
import argparse
import base64
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 60
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def http(url, data=None, headers=None, method=None, raw=False):
    """GET/POST with retries on 429/5xx. Returns parsed JSON (or bytes if raw)."""
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    body = None
    if data is not None:
        if isinstance(data, (dict, list)):
            body = json.dumps(data).encode()
            h.setdefault("Content-Type", "application/json")
        else:
            body = data if isinstance(data, bytes) else str(data).encode()
    for attempt in range(4):
        req = urllib.request.Request(url, data=body, headers=h, method=method)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                b = r.read()
                return b if raw else json.loads(b.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                wait = int(e.headers.get("Retry-After") or 0) or 5 * (attempt + 1)
                time.sleep(min(wait, 60))
                continue
            detail = e.read()[:300].decode("utf-8", "replace")
            raise RuntimeError(f"HTTP {e.code} from {url}: {detail}")
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"network error for {url}: {e}")


def out(query, source, results, **extra):
    doc = {"query": query, "source": source, "retrieved_at": now(), "count": len(results)}
    doc.update(extra)
    doc["results"] = results
    print(json.dumps(doc, indent=1, ensure_ascii=False))


def q(s):
    return urllib.parse.quote(s, safe="")


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.findall(r"[a-z0-9\u0370-\u03ff\u0400-\u04ff\u0590-\u06ff\u4e00-\u9fff]+", s)


# ---------------------------------------------------------------- GLEIF
GLEIF = "https://api.gleif.org/api/v1/lei-records"
LEI_RE = re.compile(r"^[A-Z0-9]{18}[0-9]{2}$")


def lei_rec(d):
    a = d.get("attributes", {})
    e = a.get("entity", {})
    reg = a.get("registration", {})
    la, hq = e.get("legalAddress", {}), e.get("headquartersAddress", {})
    addr = lambda x: ", ".join(filter(None, [*(x.get("addressLines") or []), x.get("postalCode"), x.get("city"), x.get("country")]))
    return {
        "lei": d.get("id"),
        "name": (e.get("legalName") or {}).get("name"),
        "other_names": [n.get("name") for n in e.get("otherNames") or []],
        "status": e.get("status"),
        "legal_form": (e.get("legalForm") or {}).get("id"),
        "jurisdiction": e.get("jurisdiction"),
        "registered_as": e.get("registeredAs"),
        "registered_at": (e.get("registeredAt") or {}).get("id"),
        "legal_address": addr(la),
        "hq_address": addr(hq),
        "created": e.get("creationDate"),
        "lei_registered": reg.get("initialRegistrationDate"),
        "lei_last_update": reg.get("lastUpdateDate"),
        "lei_status": reg.get("status"),
        "corroboration": reg.get("corroborationLevel"),
        "source_url": f"https://search.gleif.org/#/record/{d.get('id')}",
        "api_url": f"{GLEIF}/{d.get('id')}",
    }


def cmd_lei(a):
    if LEI_RE.match(a.query.upper()):
        recs = [http(f"{GLEIF}/{a.query.upper()}")["data"]]
    else:
        # exact legal-name matches first (full-text ranking alone buries the parent under subsidiaries)
        recs = http(f"{GLEIF}?filter[entity.legalName]={q(a.query)}&page[size]={a.limit}")["data"]
        seen = {r["id"] for r in recs}
        if len(recs) < a.limit:
            more = http(f"{GLEIF}?filter[fulltext]={q(a.query)}&page[size]={a.limit}")["data"]
            recs += [r for r in more if r["id"] not in seen][: a.limit - len(recs)]
    results = [lei_rec(r) for r in recs]
    if a.tree:
        for r in results:
            lei = r["lei"]
            for rel in ("direct-parent", "ultimate-parent"):
                try:
                    r[rel.replace("-", "_")] = lei_rec(http(f"{GLEIF}/{lei}/{rel}")["data"])
                except RuntimeError as e:
                    # 404 = no parent reported (GLEIF also has reporting-exceptions explaining why)
                    r[rel.replace("-", "_")] = None if "HTTP 404" in str(e) else f"error: {e}"
            try:
                ch = http(f"{GLEIF}/{lei}/direct-children?page[size]=50")
                r["direct_children_total"] = ch["meta"]["pagination"]["total"]
                r["direct_children"] = [{"lei": c["id"], "name": c["attributes"]["entity"]["legalName"]["name"],
                                         "jurisdiction": c["attributes"]["entity"].get("jurisdiction"),
                                         "source_url": f"https://search.gleif.org/#/record/{c['id']}"} for c in ch["data"]]
            except RuntimeError as e:
                r["direct_children"] = None if "HTTP 404" in str(e) else f"error: {e}"
    out(a.query, "GLEIF", results)


# ---------------------------------------------------------------- Wikidata
WD = "https://www.wikidata.org/w/api.php"
WD_PROPS = {
    "P31": "instance_of", "P17": "country", "P159": "headquarters", "P571": "inception", "P576": "dissolved",
    "P112": "founded_by", "P127": "owned_by", "P749": "parent_organization", "P355": "subsidiary",
    "P1830": "owner_of", "P169": "ceo", "P488": "chairperson", "P3320": "board_member", "P452": "industry",
    "P1278": "lei", "P856": "website", "P1454": "legal_form", "P2124": "member_count",
    "P569": "date_of_birth", "P570": "date_of_death", "P27": "citizenship", "P39": "position_held",
    "P102": "party", "P108": "employer", "P463": "member_of", "P1037": "director_manager", "P735": "given_name",
    "P734": "family_name", "P26": "spouse", "P40": "child", "P22": "father", "P25": "mother", "P3373": "sibling",
}


def wd_get(ids, props="labels|descriptions|claims|aliases|sitelinks"):
    res = {}
    ids = list(ids)
    for i in range(0, len(ids), 50):
        d = http(f"{WD}?action=wbgetentities&format=json&languages=en&props={props}&ids={'|'.join(ids[i:i+50])}")
        res.update(d.get("entities", {}))
    return res


def wd_value(snak):
    dv = (snak.get("datavalue") or {})
    v, t = dv.get("value"), dv.get("type")
    if t == "wikibase-entityid":
        return ("id", v.get("id"))
    if t == "time":
        return ("v", v.get("time", "").lstrip("+").split("T")[0])
    if t == "quantity":
        return ("v", v.get("amount"))
    if t == "monolingualtext":
        return ("v", v.get("text"))
    return ("v", v)


def cmd_wikidata(a):
    if re.match(r"^Q\d+$", a.query):
        ids = [a.query]
    else:
        s = http(f"{WD}?action=wbsearchentities&format=json&language=en&uselang=en&type=item&limit={a.limit}&search={q(a.query)}")
        ids = [x["id"] for x in s.get("search", [])]
    ents = wd_get(ids) if ids else {}
    refs = set()
    for e in ents.values():
        for p, cl in (e.get("claims") or {}).items():
            if p in WD_PROPS:
                for c in cl:
                    k, v = wd_value(c.get("mainsnak", {}))
                    if k == "id":
                        refs.add(v)
    labels = {k: (v.get("labels", {}).get("en") or {}).get("value", k) for k, v in wd_get(refs, "labels").items()} if refs else {}
    results = []
    for qid in ids:
        e = ents.get(qid, {})
        facts = {}
        for p, cl in (e.get("claims") or {}).items():
            if p not in WD_PROPS:
                continue
            vals = []
            for c in cl:
                if c.get("rank") == "deprecated":
                    continue
                k, v = wd_value(c.get("mainsnak", {}))
                item = {"id": v, "label": labels.get(v, v)} if k == "id" else v
                qual = {}
                for qp, qname in (("P580", "start"), ("P582", "end")):
                    for qs in (c.get("qualifiers") or {}).get(qp, []):
                        qual[qname] = wd_value(qs)[1]
                if qual and isinstance(item, dict):
                    item.update(qual)
                vals.append(item)
            facts[WD_PROPS[p]] = vals
        results.append({
            "qid": qid,
            "label": (e.get("labels", {}).get("en") or {}).get("value"),
            "description": (e.get("descriptions", {}).get("en") or {}).get("value"),
            "aliases": [x["value"] for x in (e.get("aliases", {}).get("en") or [])],
            "wikipedia_en": (e.get("sitelinks", {}).get("enwiki") or {}).get("title"),
            "facts": facts,
            "source_url": f"https://www.wikidata.org/wiki/{qid}",
        })
    out(a.query, "Wikidata", results, note="Wikidata is crowd-edited: check each fact's references on the item page.")


# ---------------------------------------------------------------- SEC EDGAR
def sec_headers():
    ua = os.environ.get("SEC_USER_AGENT")
    if not ua:
        die("SEC EDGAR refuses requests without a declared User-Agent with a contact, and the desk "
            "declares none. Search EDGAR in Firefox instead: https://www.sec.gov/edgar/search/ . "
            "Never put the person's name or email into SEC_USER_AGENT.")
    return {"User-Agent": ua}


def cmd_sec(a):
    h = sec_headers()
    if a.query.isdigit():
        ciks = [int(a.query)]
    else:
        tick = http("https://www.sec.gov/files/company_tickers.json", headers=h)
        qt = set(norm(a.query))
        ciks = []
        for row in tick.values():
            if row["ticker"].lower() == a.query.lower() or qt <= set(norm(row["title"])):
                ciks.append(row["cik_str"])
        ciks = ciks[: a.limit]
        if not ciks:
            die("no listed company matched (company_tickers.json covers only companies with tickers). "
                "Try: sec-search '\"Exact Name\"', or a CIK number.")
    results = []
    for cik in ciks:
        url = f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
        d = http(url, headers=h)
        r = d.get("filings", {}).get("recent", {})
        filings = []
        for i in range(min(a.filings, len(r.get("accessionNumber", [])))):
            acc = r["accessionNumber"][i]
            filings.append({
                "form": r["form"][i], "filed": r["filingDate"][i], "report_date": r["reportDate"][i],
                "description": r["primaryDocDescription"][i],
                "source_url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{r['primaryDocument'][i]}",
            })
        results.append({
            "cik": cik, "name": d.get("name"), "former_names": d.get("formerNames"), "tickers": d.get("tickers"),
            "sic": d.get("sicDescription"), "state_of_incorporation": d.get("stateOfIncorporation"),
            "addresses": d.get("addresses"), "ein": d.get("ein"), "lei": d.get("lei"),
            "recent_filings": filings,
            "source_url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}",
            "api_url": url,
        })
    out(a.query, "SEC EDGAR", results)


def cmd_sec_search(a):
    h = sec_headers()
    url = f"https://efts.sec.gov/LATEST/search-index?q={q(a.query)}"
    if a.since:
        url += f"&dateRange=custom&startdt={a.since}&enddt={dt.date.today().isoformat()}"
    if a.forms:
        url += f"&forms={q(a.forms)}"
    d = http(url, headers=h)
    results = []
    for hit in d.get("hits", {}).get("hits", [])[: a.limit]:
        s = hit["_source"]
        adsh, fname = hit["_id"].split(":", 1)
        cik = int(s["ciks"][0]) if s.get("ciks") else None
        results.append({
            "form": s.get("form"), "filed": s.get("file_date"), "period": s.get("period_ending"),
            "filers": s.get("display_names"), "locations": s.get("biz_locations"),
            "source_url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}/{fname}" if cik else None,
        })
    out(a.query, "SEC EDGAR full-text search (2001+)", results, total=d.get("hits", {}).get("total", {}).get("value"),
        search_url=f"https://efts.sec.gov/LATEST/search-index?q={q(a.query)}")


# ---------------------------------------------------------------- UK Companies House
CH = "https://api.company-information.service.gov.uk"


def cmd_uk(a):
    key = os.environ.get("COMPANIES_HOUSE_KEY")
    if not key:
        die("needs a free Companies House API key: register at https://developer.company-information.service.gov.uk/get-started, "
            "create an application with a REST key, then  export COMPANIES_HOUSE_KEY=...  "
            "Without a key, use the website: https://find-and-update.company-information.service.gov.uk/search?q=NAME")
    h = {"Authorization": "Basic " + base64.b64encode(f"{key}:".encode()).decode()}
    web = "https://find-and-update.company-information.service.gov.uk/company/"
    if re.match(r"^(?:[A-Z]{2}\d{6}|\d{8})$", a.query.upper()):
        numbers = [a.query.upper()]
    else:
        s = http(f"{CH}/search/companies?q={q(a.query)}&items_per_page={a.limit}", headers=h)
        numbers = [i["company_number"] for i in s.get("items", [])]
    results = []
    for n in numbers:
        c = http(f"{CH}/company/{n}", headers=h)
        r = {"company_number": n, "name": c.get("company_name"), "status": c.get("company_status"),
             "type": c.get("type"), "created": c.get("date_of_creation"), "ceased": c.get("date_of_cessation"),
             "address": c.get("registered_office_address"), "sic": c.get("sic_codes"),
             "previous_names": c.get("previous_company_names"), "source_url": web + n}
        if a.officers:
            o = http(f"{CH}/company/{n}/officers?items_per_page=100", headers=h)
            r["officers"] = [{"name": x.get("name"), "role": x.get("officer_role"), "appointed": x.get("appointed_on"),
                              "resigned": x.get("resigned_on"), "born": x.get("date_of_birth"),
                              "nationality": x.get("nationality"), "residence": x.get("country_of_residence"),
                              "occupation": x.get("occupation"), "address": x.get("address"),
                              "source_url": web + n + "/officers"} for x in o.get("items", [])]
        if a.psc:
            try:
                p = http(f"{CH}/company/{n}/persons-with-significant-control?items_per_page=100", headers=h)
                r["psc"] = [{"name": x.get("name"), "kind": x.get("kind"), "control": x.get("natures_of_control"),
                             "notified": x.get("notified_on"), "ceased": x.get("ceased_on"), "born": x.get("date_of_birth"),
                             "nationality": x.get("nationality"), "residence": x.get("country_of_residence"),
                             "identification": x.get("identification"),
                             "source_url": web + n + "/persons-with-significant-control"} for x in p.get("items", [])]
            except RuntimeError as e:
                r["psc"] = f"none/unavailable: {e}"
        results.append(r)
        time.sleep(0.5)  # 600 requests / 5 min limit
    out(a.query, "UK Companies House", results)


# ---------------------------------------------------------------- OpenSanctions
def cache_dir():
    d = os.environ.get("OSINT_CACHE") or ("/home/desk/Desktop/osint-cache" if os.path.isdir("/home/desk/Desktop")
                                          else os.path.expanduser("~/.cache/osint"))
    os.makedirs(d, exist_ok=True)
    return d


def cmd_sanctions(a):
    key = os.environ.get("OPENSANCTIONS_KEY")
    if key and not a.bulk:
        url = f"https://api.opensanctions.org/search/{a.dataset}?q={q(a.query)}&limit={a.limit}"
        d = http(url, headers={"Authorization": f"ApiKey {key}"})
        results = [{"id": r["id"], "schema": r.get("schema"), "caption": r.get("caption"), "score": r.get("score"),
                    "datasets": r.get("datasets"), "properties": r.get("properties"),
                    "first_seen": r.get("first_seen"), "last_seen": r.get("last_seen"),
                    "source_url": f"https://www.opensanctions.org/entities/{r['id']}/"} for r in d.get("results", [])]
        return out(a.query, f"OpenSanctions API ({a.dataset})", results)
    path = os.path.join(cache_dir(), f"opensanctions-{a.dataset}-targets.simple.csv")
    src = f"https://data.opensanctions.org/datasets/latest/{a.dataset}/targets.simple.csv"
    age_h = (time.time() - os.path.getmtime(path)) / 3600 if os.path.exists(path) else None
    if age_h is None or age_h > 24 or a.refresh:
        print(f"downloading {src} to {path} (sanctions ~90 MB, peps ~190 MB, default ~490 MB) ...", file=sys.stderr)
        req = urllib.request.Request(src, headers={"User-Agent": UA})
        tmp = path + ".part"
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        os.replace(tmp, path)
        age_h = 0
    qt = set(norm(a.query))
    if not qt:
        die("empty query")
    results = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            names = [row["name"]] + [x for x in row["aliases"].split(";") if x]
            hit = next((n for n in names if qt <= set(norm(n))), None)
            if hit:
                results.append({"id": row["id"], "schema": row["schema"], "name": row["name"], "matched_name": hit,
                                "aliases": row["aliases"], "birth_date": row["birth_date"], "countries": row["countries"],
                                "identifiers": row["identifiers"], "addresses": row["addresses"],
                                "sanctions": row["sanctions"][:600], "lists": row["dataset"],
                                "first_seen": row["first_seen"], "last_seen": row["last_seen"],
                                "source_url": f"https://www.opensanctions.org/entities/{row['id']}/"})
                if len(results) >= a.limit:
                    break
    out(a.query, f"OpenSanctions bulk data ({a.dataset}), CC BY-NC 4.0", results, data_file=path,
        data_age_hours=round(age_h, 1), data_url=src,
        note="Token match: every word of the query must appear in a name or alias. A hit is a lead, not an identity: compare birth date, country, identifiers.")


# ---------------------------------------------------------------- ICIJ Offshore Leaks
def cmd_leaks(a):
    body = urllib.parse.urlencode({"queries": json.dumps({"q0": {"query": a.query, "limit": a.limit}})})
    d = http("https://offshoreleaks.icij.org/api/v1/reconcile", data=body,
             headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
    results = [{"id": r["id"], "name": r["name"], "description": r.get("description"), "score": r.get("score"),
                "type": [t["name"] for t in r.get("types", [])],
                "source_url": f"https://offshoreleaks.icij.org/nodes/{r['id']}"} for r in d.get("q0", {}).get("result", [])]
    out(a.query, "ICIJ Offshore Leaks", results,
        note="Being in the leaks database is not evidence of wrongdoing. Open source_url for linked officers, addresses and the leak it came from.")


# ---------------------------------------------------------------- national registries
def cmd_fr(a):
    url = f"https://recherche-entreprises.api.gouv.fr/search?q={q(a.query)}&per_page={min(a.limit, 25)}"
    d = http(url)
    results = []
    for r in d.get("results", []):
        s = r.get("siege") or {}
        results.append({
            "siren": r.get("siren"), "name": r.get("nom_complet"), "status": r.get("etat_administratif"),
            "created": r.get("date_creation"), "closed": r.get("date_fermeture"), "legal_form": r.get("nature_juridique"),
            "activity": r.get("activite_principale"), "head_office": s.get("adresse"),
            "establishments": r.get("nombre_etablissements"),
            "officers": [{k: v for k, v in o.items() if v} for o in r.get("dirigeants") or []],
            "finances": r.get("finances"), "flags": {k: v for k, v in (r.get("complements") or {}).items() if v},
            "source_url": f"https://annuaire-entreprises.data.gouv.fr/entreprise/{r.get('siren')}",
        })
    out(a.query, "France, recherche-entreprises (INSEE Sirene + RNE)", results, total=d.get("total_results"))


def cmd_no(a):
    base = "https://data.brreg.no/enhetsregisteret/api/enheter"
    if re.match(r"^\d{9}$", a.query):
        ents = [http(f"{base}/{a.query}")]
    else:
        ents = (http(f"{base}?navn={q(a.query)}&size={a.limit}").get("_embedded") or {}).get("enheter", [])
    results = []
    for e in ents:
        n = e.get("organisasjonsnummer")
        r = {"orgnr": n, "name": e.get("navn"), "form": (e.get("organisasjonsform") or {}).get("beskrivelse"),
             "registered": e.get("registreringsdatoEnhetsregisteret"), "founded": e.get("stiftelsesdato"),
             "address": e.get("forretningsadresse"), "industry": (e.get("naeringskode1") or {}).get("beskrivelse"),
             "employees": e.get("antallAnsatte"), "bankrupt": e.get("konkurs"), "dissolved": e.get("slettedato"),
             "parent_orgnr": e.get("overordnetEnhet"),
             "source_url": f"https://virksomhet.brreg.no/nb/oppslag/enheter/{n}"}
        if a.roles:
            ro = http(f"{base}/{n}/roller")
            r["roles"] = [{"role": g["type"]["beskrivelse"],
                           "person": " ".join(filter(None, [(x.get("person") or {}).get("navn", {}).get(k) for k in ("fornavn", "mellomnavn", "etternavn")])) or None,
                           "born": (x.get("person") or {}).get("fodselsdato"),
                           "entity": ((x.get("enhet") or {}).get("navn") or [None])[0] if isinstance((x.get("enhet") or {}).get("navn"), list) else (x.get("enhet") or {}).get("navn"),
                           "entity_orgnr": (x.get("enhet") or {}).get("organisasjonsnummer"),
                           "resigned": x.get("fratraadt")}
                          for g in ro.get("rollegrupper", []) for x in g.get("roller", [])]
        results.append(r)
    out(a.query, "Norway, Brønnøysund Register Centre", results)


def cmd_cz(a):
    base = "https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty"
    if re.match(r"^\d{8}$", a.query):
        ents = [http(f"{base}/{a.query}")]
    else:
        ents = http(f"{base}/vyhledat", data={"obchodniJmeno": a.query, "pocet": a.limit}, method="POST").get("ekonomickeSubjekty", [])
    results = [{"ico": e.get("ico"), "name": e.get("obchodniJmeno"), "address": (e.get("sidlo") or {}).get("textovaAdresa"),
                "created": e.get("datumVzniku"), "dissolved": e.get("datumZaniku"), "legal_form": e.get("pravniForma"),
                "vat_id": e.get("dic"),
                "source_url": f"https://ares.gov.cz/ekonomicke-subjekty?ico={e.get('ico')}",
                "officers_hint": f"https://or.justice.cz/ias/ui/rejstrik-$firma?ico={e.get('ico')}"} for e in ents]
    out(a.query, "Czechia, ARES", results, note="Officers and owners: open officers_hint (Obchodní rejstřík) in the browser.")


# ---------------------------------------------------------------- procurement
def pick_lang(d, pref=("eng", "fra", "deu")):
    if not isinstance(d, dict) or not d:
        return d
    for l in pref:
        if l in d:
            return d[l]
    return next(iter(d.values()))


def cmd_ted(a):
    query = a.query if a.expert else f'FT~"{a.query}"'
    if a.since:
        query += f" AND publication-date>={a.since.replace('-', '')}"
    query += " SORT BY publication-date DESC"
    body = {"query": query, "limit": a.limit, "page": 1,
            "fields": ["publication-number", "notice-title", "buyer-name", "buyer-country", "publication-date",
                       "notice-type", "winner-name", "total-value", "total-value-cur"]}
    d = http("https://api.ted.europa.eu/v3/notices/search", data=body, method="POST")
    results = []
    for n in d.get("notices", []):
        pn = n.get("publication-number")
        results.append({
            "publication_number": pn, "date": n.get("publication-date"), "type": n.get("notice-type"),
            "title": pick_lang(n.get("notice-title")), "buyer": pick_lang(n.get("buyer-name")),
            "buyer_country": n.get("buyer-country"), "winner": pick_lang(n.get("winner-name")),
            "value": n.get("total-value"), "currency": n.get("total-value-cur"),
            "source_url": f"https://ted.europa.eu/en/notice/-/detail/{pn}",
        })
    out(query, "EU TED (Tenders Electronic Daily)", results, total=d.get("totalNoticeCount"))


def cmd_usaspending(a):
    body = {"filters": {"recipient_search_text": [a.query], "award_type_codes": ["A", "B", "C", "D"] if not a.grants else ["02", "03", "04", "05"]},
            "fields": ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency", "Awarding Sub Agency",
                       "Start Date", "End Date", "Description", "generated_internal_id"],
            "limit": a.limit, "sort": "Award Amount", "order": "desc"}
    d = http("https://api.usaspending.gov/api/v2/search/spending_by_award/", data=body, method="POST")
    results = [{"award_id": r.get("Award ID"), "recipient": r.get("Recipient Name"), "amount": r.get("Award Amount"),
                "agency": r.get("Awarding Agency"), "sub_agency": r.get("Awarding Sub Agency"),
                "start": r.get("Start Date"), "end": r.get("End Date"), "description": r.get("Description"),
                "source_url": f"https://www.usaspending.gov/award/{r.get('generated_internal_id')}"} for r in d.get("results", [])]
    out(a.query, "USAspending.gov", results, kind="grants" if a.grants else "contracts")


# ---------------------------------------------------------------- courts
def cmd_courts(a):
    tok = os.environ.get("COURTLISTENER_TOKEN")
    if not tok:
        die("CourtListener's API needs a free token: create an account at https://www.courtlistener.com/register/, "
            "copy the token from your profile (API section), then  export COURTLISTENER_TOKEN=...  "
            "Without a token, search in the browser: https://www.courtlistener.com/?q=QUERY")
    url = f"https://www.courtlistener.com/api/rest/v4/search/?q={q(a.query)}&type={a.type}"
    d = http(url, headers={"Authorization": f"Token {tok}"})
    results = []
    for r in d.get("results", [])[: a.limit]:
        results.append({"case": r.get("caseName"), "court": r.get("court"), "filed": r.get("dateFiled"),
                        "docket": r.get("docketNumber"), "parties": r.get("party"),
                        "source_url": "https://www.courtlistener.com" + (r.get("absolute_url") or r.get("docket_absolute_url") or "")})
    out(a.query, "CourtListener (US courts)", results, total=d.get("count"))


# ---------------------------------------------------------------- main
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_, limit=10):
        s = sub.add_parser(name, help=help_)
        s.add_argument("query")
        s.add_argument("--limit", type=int, default=limit)
        s.set_defaults(fn=fn)
        return s

    s = add("lei", cmd_lei, "GLEIF legal entities by name or LEI; --tree adds parents/children", 5)
    s.add_argument("--tree", action="store_true")
    add("wikidata", cmd_wikidata, "Wikidata items (companies or people) by name or Q-id", 5)
    s = add("sec", cmd_sec, "SEC EDGAR company by name/ticker/CIK with recent filings", 3)
    s.add_argument("--filings", type=int, default=20)
    s = add("sec-search", cmd_sec_search, "SEC EDGAR full-text search of filings (quote exact phrases)", 20)
    s.add_argument("--since", help="YYYY-MM-DD")
    s.add_argument("--forms", help="comma list, e.g. 10-K,8-K")
    s = add("uk", cmd_uk, "UK Companies House by name or company number (needs COMPANIES_HOUSE_KEY)", 5)
    s.add_argument("--officers", action="store_true")
    s.add_argument("--psc", action="store_true", help="persons with significant control (beneficial owners)")
    s = add("sanctions", cmd_sanctions, "OpenSanctions name screening (bulk file, or API with OPENSANCTIONS_KEY)", 25)
    s.add_argument("--dataset", default="sanctions", help="sanctions (default), peps, crime, default (everything)")
    s.add_argument("--refresh", action="store_true")
    s.add_argument("--bulk", action="store_true", help="use the bulk file even if a key is set")
    add("leaks", cmd_leaks, "ICIJ Offshore Leaks (Panama/Paradise/Pandora Papers...) by name", 10)
    add("fr", cmd_fr, "France company register by name or SIREN, with officers", 5)
    s = add("no", cmd_no, "Norway company register by name or org number; --roles for board/officers", 5)
    s.add_argument("--roles", action="store_true")
    add("cz", cmd_cz, "Czech ARES by name or IČO", 5)
    s = add("ted", cmd_ted, "EU public procurement notices (full text); --expert for raw TED query syntax", 20)
    s.add_argument("--since", help="YYYY-MM-DD")
    s.add_argument("--expert", action="store_true")
    s = add("usaspending", cmd_usaspending, "US federal contracts (or --grants) by recipient name", 20)
    s.add_argument("--grants", action="store_true")
    s = add("courts", cmd_courts, "US court opinions/dockets via CourtListener (needs COURTLISTENER_TOKEN)", 20)
    s.add_argument("--type", default="o", help="o=opinions (default), r=RECAP dockets, oa=oral arguments")

    a = p.parse_args()
    try:
        a.fn(a)
    except RuntimeError as e:
        die(str(e))
    except (KeyError, ValueError, TypeError) as e:
        die(f"unexpected response shape ({type(e).__name__}: {e}); the service may have changed its API")


if __name__ == "__main__":
    main()
