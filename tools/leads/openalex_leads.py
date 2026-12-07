#!/usr/bin/env python3
"""Find Chinese corresponding authors of recent papers (OpenAlex) and the email they published (PubMed)."""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

OPENALEX = "https://api.openalex.org"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

EUROPEAN_PUBLISHERS = {
    "P4310320990": "Elsevier",
    "P4310319965": "Springer Nature",
    "P4310320595": "Wiley",
    "P4310320527": "Frontiers",
    "P4310310987": "MDPI",
}

CSV_FIELDS = [
    "name", "surname", "greeting_zh", "email", "email_type", "wechat",
    "institution", "field", "topic", "paper_title", "paper_url", "venue",
    "publisher", "publication_date", "role", "source", "stage", "last_contact",
    "opted_out", "openalex_author_id", "doi", "pmid", "collected_at", "lead_source",
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
INSTITUTIONAL_SUFFIXES = (".edu.cn", ".ac.cn", ".cas.cn", ".org.cn", ".gov.cn")
PERSONAL_DOMAINS = {
    "163.com", "126.com", "qq.com", "foxmail.com", "sina.com", "sina.cn", "sohu.com",
    "yeah.net", "139.com", "aliyun.com", "gmail.com", "hotmail.com", "outlook.com",
    "yahoo.com", "icloud.com",
}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


class Http:
    """GET with polite pacing and retries on 429/5xx."""

    def __init__(self, min_interval, user_agent):
        self.min_interval = min_interval
        self.user_agent = user_agent
        self._last = 0.0
        self.requests = 0

    def get(self, url, params):
        full = f"{url}?{urllib.parse.urlencode(params, safe=':,|')}"
        for attempt in range(6):
            wait = self.min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            req = urllib.request.Request(full, headers={"User-Agent": self.user_agent})
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return resp.read()
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 5:
                    delay = 2 ** attempt
                    log(f"  HTTP {e.code}, retrying in {delay}s")
                    time.sleep(delay)
                    continue
                body = e.read()[:300].decode("utf-8", "replace")
                raise SystemExit(f"Request failed ({e.code}): {full}\n{body}")
            except urllib.error.URLError as e:
                if attempt < 5:
                    time.sleep(2 ** attempt)
                    continue
                raise SystemExit(f"Could not reach {url}: {e.reason}")
        raise SystemExit(f"Gave up after retries: {full}")


# ---------- pure helpers ----------

def short_id(openalex_url):
    return (openalex_url or "").rstrip("/").rsplit("/", 1)[-1]


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def email_type(email):
    domain = email.lower().rsplit("@", 1)[-1]
    if domain.endswith(INSTITUTIONAL_SUFFIXES):
        return "institutional"
    if domain in PERSONAL_DOMAINS:
        return "personal"
    return "other"


def extract_emails(text):
    found = []
    for m in EMAIL_RE.findall(text or ""):
        e = m.rstrip(".").lower()
        if e not in found:
            found.append(e)
    return found


def cn_institution(authorship):
    for inst in authorship.get("institutions") or []:
        if inst.get("country_code") == "CN":
            return inst.get("display_name") or ""
    return ""


def pick_lead_authors(authorships):
    """CN-affiliated corresponding authors; else the CN last author, marked as inferred."""
    cn = [a for a in authorships if cn_institution(a)]
    corresponding = [a for a in cn if a.get("is_corresponding")]
    if corresponding:
        return [(a, "corresponding") for a in corresponding]
    last = [a for a in cn if a.get("author_position") == "last"]
    return [(last[0], "last author (inferred)")] if last else []


def name_parts(display_name):
    parts = (display_name or "").replace(",", " ").split()
    return parts


def names_match(display_name, raw_name, last_name, fore_name):
    """Match an OpenAlex author to a PubMed author on surname plus given name, either order."""
    last, fore = norm(last_name), norm(fore_name)
    if not last or not fore:
        return False
    candidates = {norm(display_name), norm(raw_name)}
    parts = [norm(p) for p in name_parts(display_name)]
    if len(parts) >= 2:
        candidates.add("".join(parts[1:]) + parts[0])
        candidates.add(parts[-1] + "".join(parts[:-1]))
    candidates.discard("")
    return (fore + last) in candidates or (last + fore) in candidates


def guess_surname(display_name, pubmed_last=""):
    if pubmed_last:
        return pubmed_last
    parts = name_parts(display_name)
    return parts[-1] if parts else ""


def parse_pubmed(xml_bytes):
    """pmid -> list of {last, fore, emails}."""
    out = {}
    root = ET.fromstring(xml_bytes)
    for art in root.iter("PubmedArticle"):
        pmid = art.findtext("MedlineCitation/PMID") or ""
        authors = []
        for au in art.findall("MedlineCitation/Article/AuthorList/Author"):
            emails = []
            for aff in au.findall("AffiliationInfo/Affiliation"):
                for e in extract_emails(aff.text):
                    if e not in emails:
                        emails.append(e)
            authors.append({
                "last": au.findtext("LastName") or "",
                "fore": au.findtext("ForeName") or "",
                "emails": emails,
            })
        out[pmid] = authors
    return out


def find_email(lead_name, raw_name, pubmed_authors):
    for pa in pubmed_authors:
        if names_match(lead_name, raw_name, pa["last"], pa["fore"]):
            return (pa["emails"][0] if pa["emails"] else ""), pa["last"]
    return "", ""


def build_filter(args, since, until):
    f = [
        "authorships.institutions.country_code:CN",
        f"from_publication_date:{since}",
        f"to_publication_date:{until}",
        f"type:{args.type}",
    ]
    if args.type == "article" and args.publishers != "any":
        ids = EUROPEAN_PUBLISHERS if args.publishers == "european" else {p: p for p in args.publishers.split(",")}
        f.append("primary_location.source.publisher_lineage:" + "|".join(ids))
    if args.field:
        f.append("primary_topic.field.id:" + "|".join(f"fields/{x}" for x in args.field))
    if args.search:
        f.append("title_and_abstract.search:" + args.search.replace(",", " "))
    if not args.include_no_email:
        f.append("has_pmid:true")
    return ",".join(f)


# ---------- I/O ----------

def load_seen(path):
    authors, emails = set(), set()
    if path and os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                authors.add(row.get("openalex_author_id", ""))
                emails.add((row.get("email") or "").lower())
    authors.discard("")
    emails.discard("")
    return authors, emails


def load_suppression(path):
    """Any CSV or text file; every email address or OpenAlex author ID in it is suppressed."""
    blocked = set()
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        blocked.update(extract_emails(text))
        blocked.update(re.findall(r"\bA\d{6,}\b", text))
    return blocked


def fetch_works(http, args, flt, max_works):
    cursor = "*"
    fetched = 0
    select = "id,doi,title,publication_date,ids,authorships,primary_location,primary_topic"
    while cursor and fetched < max_works:
        params = {
            "filter": flt,
            "select": select,
            "per-page": 200,
            "cursor": cursor,
            "sort": "publication_date:desc",
            "mailto": args.mailto,
        }
        if args.api_key:
            params["api_key"] = args.api_key
        data = json.loads(http.get(f"{OPENALEX}/works", params))
        if fetched == 0:
            log(f"OpenAlex matches: {data['meta']['count']:,} works")
        results = data.get("results") or []
        if not results:
            return
        for w in results:
            fetched += 1
            yield w
            if fetched >= max_works:
                return
        cursor = data["meta"].get("next_cursor")


def fetch_pubmed(http, pmids, args):
    out = {}
    pmids = [p for p in pmids if p]
    for i in range(0, len(pmids), 200):
        params = {"db": "pubmed", "retmode": "xml", "id": ",".join(pmids[i:i + 200]),
                  "tool": "proofperfect-lead-finder", "email": args.mailto}
        if args.ncbi_key:
            params["api_key"] = args.ncbi_key
        out.update(parse_pubmed(http.get(EUTILS, params)))
    return out


def work_to_leads(w, pubmed, today):
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    topic = w.get("primary_topic") or {}
    pmid = short_id((w.get("ids") or {}).get("pmid", ""))
    leads = []
    for a, role in pick_lead_authors(w.get("authorships") or []):
        author = a.get("author") or {}
        name = author.get("display_name") or a.get("raw_author_name") or ""
        email, pm_last = find_email(name, a.get("raw_author_name", ""), pubmed.get(pmid, []))
        leads.append({
            "name": name,
            "surname": guess_surname(name, pm_last),
            "greeting_zh": f"{name} 老师您好，",
            "email": email,
            "email_type": email_type(email) if email else "",
            "wechat": "",
            "institution": cn_institution(a),
            "field": (topic.get("field") or {}).get("display_name", ""),
            "topic": topic.get("display_name", ""),
            "paper_title": (w.get("title") or "").strip(),
            "paper_url": w.get("doi") or loc.get("landing_page_url") or w.get("id", ""),
            "venue": src.get("display_name", ""),
            "publisher": src.get("host_organization_name", ""),
            "publication_date": w.get("publication_date", ""),
            "role": role,
            "source": "",
            "stage": "new",
            "last_contact": "",
            "opted_out": "no",
            "openalex_author_id": short_id(author.get("id", "")),
            "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
            "pmid": pmid,
            "collected_at": today,
            "lead_source": "OpenAlex + PubMed affiliation" if email else "OpenAlex",
        })
    return leads


def main(argv=None):
    p = argparse.ArgumentParser(description="Find Chinese corresponding authors of recent papers, with the email they published.")
    p.add_argument("--mailto", default=os.environ.get("LEAD_FINDER_EMAIL"),
                   help="Your contact email, sent to OpenAlex and NCBI as their usage policies ask (or set LEAD_FINDER_EMAIL)")
    p.add_argument("--since", help="Earliest publication date, YYYY-MM-DD (default: 60 days ago)")
    p.add_argument("--until", help="Latest publication date, YYYY-MM-DD (default: today)")
    p.add_argument("--type", choices=["article", "preprint"], default="article",
                   help="Published articles (default) or preprints")
    p.add_argument("--publishers", default="european",
                   help="'european' (Elsevier, Springer Nature, Wiley, Frontiers, MDPI), 'any', or comma-separated OpenAlex publisher IDs. Articles only.")
    p.add_argument("--field", action="append", metavar="ID",
                   help="OpenAlex field ID; repeat for several, e.g. --field 27 --field 25. See --list-fields")
    p.add_argument("--search", help="Words that must appear in the title or abstract")
    p.add_argument("--max", type=int, default=200, help="Stop after this many new leads (default 200)")
    p.add_argument("--max-works", type=int, default=3000, help="Stop after scanning this many papers (default 3000)")
    p.add_argument("--out", default="leads.csv", help="CSV to append to; people already in it are skipped (default leads.csv)")
    p.add_argument("--suppress", help="File of opted-out emails or OpenAlex author IDs to exclude")
    p.add_argument("--include-no-email", action="store_true",
                   help="Also keep leads without a published email, for manual lookup (also searches papers without a PubMed record)")
    p.add_argument("--api-key", default=os.environ.get("OPENALEX_API_KEY"), help="OpenAlex API key (or set OPENALEX_API_KEY)")
    p.add_argument("--ncbi-key", default=os.environ.get("NCBI_API_KEY"), help="NCBI API key for faster PubMed lookups (or set NCBI_API_KEY)")
    p.add_argument("--list-fields", action="store_true", help="Print OpenAlex field IDs and exit")
    p.add_argument("--dry-run", action="store_true", help="Show the OpenAlex filter and match count, then exit")
    args = p.parse_args(argv)

    if not args.mailto:
        p.error("--mailto is required (or set LEAD_FINDER_EMAIL): OpenAlex and NCBI ask callers to identify themselves")
    if args.type == "preprint" and not args.include_no_email:
        log("Note: preprints rarely have PubMed records; add --include-no-email to keep leads for manual lookup.")

    ua = f"ProofPerfect-lead-finder/1.0 (mailto:{args.mailto})"
    oa = Http(0.12, ua)
    ncbi = Http(0.11 if args.ncbi_key else 0.36, ua)

    if args.list_fields:
        data = json.loads(oa.get(f"{OPENALEX}/fields", {"per-page": 50, "select": "id,display_name", "mailto": args.mailto}))
        for r in sorted(data["results"], key=lambda r: int(short_id(r["id"]))):
            print(f"{short_id(r['id']):>3}  {r['display_name']}")
        return 0

    today = dt.date.today()
    since = args.since or (today - dt.timedelta(days=60)).isoformat()
    until = args.until or today.isoformat()
    flt = build_filter(args, since, until)
    log(f"Filter: {flt}")

    if args.dry_run:
        params = {"filter": flt, "per-page": 1, "select": "id", "mailto": args.mailto}
        if args.api_key:
            params["api_key"] = args.api_key
        data = json.loads(oa.get(f"{OPENALEX}/works", params))
        log(f"OpenAlex matches: {data['meta']['count']:,} works")
        return 0

    seen_authors, seen_emails = load_seen(args.out)
    blocked = load_suppression(args.suppress)
    stats = {"works": 0, "candidates": 0, "no_email": 0, "duplicate": 0, "suppressed": 0}
    new_rows = []

    batch = []

    def flush(batch):
        pubmed = fetch_pubmed(ncbi, [short_id((w.get("ids") or {}).get("pmid", "")) for w in batch], args)
        for w in batch:
            for lead in work_to_leads(w, pubmed, today.isoformat()):
                stats["candidates"] += 1
                aid, email = lead["openalex_author_id"], lead["email"]
                if aid in blocked or (email and email in blocked):
                    stats["suppressed"] += 1
                    continue
                if aid in seen_authors or (email and email in seen_emails):
                    stats["duplicate"] += 1
                    continue
                if not email and not args.include_no_email:
                    stats["no_email"] += 1
                    continue
                seen_authors.add(aid)
                if email:
                    seen_emails.add(email)
                new_rows.append(lead)
                if len(new_rows) >= args.max:
                    return True
        return False

    done = False
    for w in fetch_works(oa, args, flt, args.max_works):
        stats["works"] += 1
        batch.append(w)
        if len(batch) == 200:
            done = flush(batch)
            batch = []
            log(f"  scanned {stats['works']:,} papers, {len(new_rows)} new leads")
            if done:
                break
    if batch and not done:
        flush(batch)

    write_header = not os.path.exists(args.out) or os.path.getsize(args.out) == 0
    with open(args.out, "a", newline="", encoding="utf-8-sig" if write_header else "utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerows(new_rows[: args.max])

    with_email = sum(1 for r in new_rows if r["email"])
    log(
        f"Done. Scanned {stats['works']:,} papers, {stats['candidates']:,} candidate authors. "
        f"Added {len(new_rows[: args.max])} leads ({with_email} with email) to {args.out}. "
        f"Skipped: {stats['no_email']} without email, {stats['duplicate']} already listed, "
        f"{stats['suppressed']} suppressed. API calls: OpenAlex {oa.requests}, PubMed {ncbi.requests}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
