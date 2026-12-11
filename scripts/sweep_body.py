import sys, json
import os; sys.path.insert(0, os.getcwd())
import job_radar as jr
filters = json.load(open("filters.json"))
NEW = [
    {"name": "Wyze", "ats": "gem", "slug": "wyzecam-com", "tier": "4-iot"},
    {"name": "McGraw Hill", "ats": "jibe", "host": "careers.mheducation.com", "tier": "4-books"},
    {"name": "Corsair / Elgato", "ats": "oracle", "host": "edix.fa.us2.oraclecloud.com", "site": "CX_1", "tier": "4-iot"},
    {"name": "Audible", "ats": "amazon", "query": "audible", "match": r"\bAudible\b", "tier": "4-books"},
    {"name": "Ring", "ats": "amazon", "query": "ring", "match": r"\bRing\b", "tier": "4-iot"},
    {"name": "IMDb", "ats": "amazon", "query": "imdb", "match": r"\bIMDb\b", "tier": "4-experiences"},
    {"name": "Bose", "ats": "phenom", "host": "careers.bose.com", "locale": "us/en", "tier": "4-audio"},
]
for c in NEW:
    try:
        jobs = jr.fetch_company(c)
    except Exception as e:
        print(f"{c['name']}: ERROR {e!r}"); continue
    us = [j for j in jobs if jr.is_us_or_unclear(j["location"], filters)]
    kept = [j for j in us if jr.keep(j, filters)]
    print(f"{c['name']}: {len(jobs)} postings, {len(us)} US/unclear, {len(kept)} title matches")
    for j in kept[:4]:
        if c["ats"] == "phenom": jr.enrich(c, j)
        print("   ", j["title"], "|", j["location"], "|", j["posted"], "|", j["url"], "| desc", len(j["description"]))
    bad = [j for j in jobs if not (j["title"] and j["url"] and j["id"])]
    if bad: print("   MISSING FIELDS:", len(bad))
