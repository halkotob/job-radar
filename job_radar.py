#!/usr/bin/env python3
"""
job_radar.py - pull public job feeds (Greenhouse, Lever, Ashby, Workable,
SmartRecruiters, Workday) for a list of target companies, keep only roles that
match your search terms, and write out the ones you haven't seen before.

Usage:
    python3 job_radar.py                  # normal daily run
    python3 job_radar.py --descriptions   # include trimmed job descriptions (for fit ranking)
    python3 job_radar.py --dry-run        # show what's new without marking it seen

Files:
    companies.json   which companies to check (edit this to add more)
    filters.json     which titles to keep / drop (edit this to tune)
    seen.json        every job ID already reported (created automatically)
    out/new_jobs_YYYY-MM-DD.md   today's digest, ready to paste into Claude

Standard library only - no pip installs needed.
"""
import argparse
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
FEEDS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "workable": "https://apply.workable.com/api/v1/widget/accounts/{slug}",
}
SR_LIST = "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset={offset}"
WORKABLE_JOB = "https://apply.workable.com/api/v2/accounts/{slug}/jobs/{id}"
WD_LIST = "https://{host}/wday/cxs/{tenant}/{site}/jobs"
WD_JOB = "https://{host}/wday/cxs/{tenant}/{site}{path}"
WD_PAGE = 20          # Workday's maximum page size
WD_MAX_JOBS = 3000    # safety cap per Workday site
GEM_LIST = "https://api.gem.com/job_board/v0/{slug}/job_posts/"
JIBE_LIST = "https://{host}/api/jobs?page={page}&limit=100"
ORACLE_LIST = ("https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true"
               "&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site},limit=200,offset={offset}")
AMAZON_LIST = "https://www.amazon.jobs/en/search.json?base_query={query}&country=USA&result_limit=100&offset={offset}"
PHENOM_LIST = "https://{host}/{locale}/search-results?from={offset}&s=1"
PHENOM_JOB = "https://{host}/{locale}/job/{seq}"
MAX_JOBS = 1500       # safety cap for the paged readers below
DESC_CHARS = 1500  # how much of each description to keep in the digest


# ---------- fetching ----------

def fetch_json(url, body=None):
    headers = {"User-Agent": "job-radar/1.0", "Accept": "application/json"}
    data = None
    if body is not None:  # Workday's job list is a POST with a JSON body
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_text(url):
    headers = {"User-Agent": "Mozilla/5.0 (compatible; job-radar/1.0)", "Accept": "text/html"}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def json_after(text, key, opener):
    """Pull the JSON array/object that follows `"key":` in a page's inline script."""
    i = text.find(f'"{key}":{opener}')
    if i < 0:
        return None
    return json.JSONDecoder().raw_decode(text, i + len(key) + 3)[0]


def fetch_paged_jibe(c):
    # Jibe career sites (e.g. McGraw Hill) answer /api/jobs with JSON
    items, page = [], 1
    while len(items) < MAX_JOBS:
        d = fetch_json(JIBE_LIST.format(host=c["host"], page=page))
        batch = d.get("jobs", [])
        items += batch
        if not batch or len(items) >= d.get("totalCount", 0):
            return items
        page += 1
    return items


def fetch_paged_oracle(c):
    # Oracle Recruiting Cloud's public candidate-experience API
    items, offset = [], 0
    while len(items) < MAX_JOBS:
        d = fetch_json(ORACLE_LIST.format(host=c["host"], site=c["site"], offset=offset))
        block = (d.get("items") or [{}])[0]
        batch = block.get("requisitionList", [])
        items += batch
        offset += len(batch)
        if not batch or offset >= block.get("TotalJobsCount", 0):
            return items
    return items


def fetch_paged_amazon(c):
    # amazon.jobs search feed; "match" (a case-sensitive regex) keeps only one brand's
    # roles, since most Audible/Ring/IMDb jobs are filed under Amazon's own company name
    items, offset = [], 0
    while offset < MAX_JOBS:
        d = fetch_json(AMAZON_LIST.format(query=urllib.parse.quote(c["query"]), offset=offset))
        batch = d.get("jobs", [])
        items += batch
        offset += len(batch)
        if not batch or offset >= d.get("hits", 0):
            break
    pat = c.get("match")
    if pat:
        items = [j for j in items if re.search(pat, " ".join(
            str(j.get(k) or "") for k in ("title", "company_name", "description")))]
    return items


def fetch_paged_phenom(c):
    # Phenom career sites (e.g. Bose) embed 10 results per page as JSON. Their paging
    # isn't stable (pages repeat some jobs and skip others), so read the list in three
    # orders (newest first, oldest first, default) and merge: that catches most
    # postings, not all. Keep such companies in the hand-check rotation too.
    found = {}
    for order in ("&sortBy=postedDate&sortOrder=desc", "&sortBy=postedDate&sortOrder=asc", ""):
        offset = 0
        while offset < MAX_JOBS:
            page = fetch_text(PHENOM_LIST.format(host=c["host"], locale=c["locale"], offset=offset) + order)
            block = json_after(page, "eagerLoadRefineSearch", "{")
            if block is None:
                raise ValueError("no job data in page")
            batch = (block.get("data") or {}).get("jobs", [])
            for j in batch:
                found.setdefault(j.get("jobId") or j.get("jobSeqNo"), j)
            offset += 10
            if not batch or offset >= block.get("totalHits", 0):
                break
            time.sleep(0.2)
    return list(found.values())


def fetch_paged_smartrecruiters(slug):
    items, offset = [], 0
    while True:
        page = fetch_json(SR_LIST.format(slug=urllib.parse.quote(slug), offset=offset))
        content = page.get("content", [])
        items += content
        offset += len(content)
        if not content or offset >= page.get("totalFound", 0):
            return items


def fetch_paged_workday(c):
    # Many Workday sites sit behind bot protection that answers 429 to cloud
    # servers like GitHub's. That's a refusal, not a hiccup: report it and move on.
    url = WD_LIST.format(host=c["host"], tenant=c["tenant"], site=c["site"])
    items, offset, total = [], 0, None
    while offset < WD_MAX_JOBS:
        page = fetch_json(url, {"appliedFacets": {}, "limit": WD_PAGE, "offset": offset, "searchText": ""})
        posts = page.get("jobPostings", [])
        if total is None:
            total = page.get("total", 0)  # only the first page reports the real total
        items += posts
        offset += WD_PAGE
        if not posts or offset >= total:
            break
        time.sleep(0.2)  # be polite to one host
    return items


def workday_posted(text):
    # "Posted Today" / "Posted Yesterday" / "Posted 3 Days Ago" / "Posted 30+ Days Ago"
    t = (text or "").lower()
    today = dt.date.today()
    if "today" in t:
        return today.isoformat()
    if "yesterday" in t:
        return (today - dt.timedelta(days=1)).isoformat()
    m = re.search(r"(\d+)\+?\s*day", t)
    if m:
        d = (today - dt.timedelta(days=int(m.group(1)))).isoformat()
        return ("before " + d) if "+" in t else d
    return ""


def fetch_company(c):
    """Fetch one company's postings and return them in the common shape."""
    ats = c["ats"]
    if ats == "smartrecruiters":
        return normalize(ats, c, fetch_paged_smartrecruiters(c["slug"]))
    if ats == "workday":
        return normalize(ats, c, fetch_paged_workday(c))
    if ats == "gem":
        return normalize(ats, c, fetch_json(GEM_LIST.format(slug=c["slug"])))
    if ats in ("jibe", "oracle", "amazon", "phenom"):
        return normalize(ats, c, globals()[f"fetch_paged_{ats}"](c))
    return normalize(ats, c, fetch_json(FEEDS[ats].format(slug=c["slug"])))


def enrich(c, job):
    """Fill in description (and Workday's real date and location) for one job.
    Only called for new matching jobs, so it costs a handful of requests a day."""
    ats = c["ats"]
    try:
        if ats == "workday":
            info = fetch_json(WD_JOB.format(host=c["host"], tenant=c["tenant"], site=c["site"],
                                            path=job["path"])).get("jobPostingInfo", {})
            job["description"] = strip_html(info.get("jobDescription", ""))
            if info.get("startDate"):
                job["posted"] = info["startDate"][:10]
            locs = [info.get("location", "")] + list(info.get("additionalLocations") or [])
            locs = [l for l in locs if l]
            if locs:
                job["location"] = "; ".join(locs)
        elif ats == "smartrecruiters":
            d = fetch_json(job["detail"])
            secs = (d.get("jobAd") or {}).get("sections") or {}
            job["description"] = strip_html(" ".join(
                (secs.get(k) or {}).get("text", "") for k in ("jobDescription", "qualifications", "additionalInformation")))
            job["url"] = d.get("postingUrl") or job["url"]
        elif ats == "workable":
            d = fetch_json(WORKABLE_JOB.format(slug=c["slug"], id=job["id"]))
            job["description"] = strip_html(" ".join(d.get(k, "") or "" for k in ("description", "requirements")))
        elif ats == "phenom":
            detail = json_after(fetch_text(job["url"]), "jobDetail", "{") or {}
            desc = ((detail.get("data") or {}).get("job") or {}).get("description", "")
            if desc:
                job["description"] = strip_html(desc)
    except Exception:
        pass  # keep the job; the ranker fetches the full posting anyway


def strip_html(text):
    text = html.unescape(text or "")          # Greenhouse double-escapes its HTML
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


# ---------- normalizing: every ATS -> one shape ----------

def normalize(ats, c, data):
    """Return a list of dicts: id, company, title, location, url, posted, description."""
    company = c["name"]
    jobs = []
    if ats == "greenhouse":
        for j in data.get("jobs", []):
            jobs.append({
                "id": str(j["id"]),
                "title": j.get("title", ""),
                "location": (j.get("location") or {}).get("name", ""),
                "url": j.get("absolute_url", ""),
                "posted": (j.get("first_published") or j.get("updated_at") or "")[:10],
                "description": strip_html(j.get("content", "")),
            })
    elif ats == "lever":
        for j in data:
            created = j.get("createdAt")
            cats = j.get("categories") or {}
            jobs.append({
                "id": str(j["id"]),
                "title": j.get("text", ""),
                "location": cats.get("location", "") or ", ".join(cats.get("allLocations", []) or []),
                "url": j.get("hostedUrl", ""),
                "posted": dt.datetime.fromtimestamp(created / 1000, dt.timezone.utc).strftime("%Y-%m-%d") if created else "",
                "description": (j.get("descriptionPlain") or strip_html(j.get("description", ""))).strip(),
            })
    elif ats == "ashby":
        for j in data.get("jobs", []):
            if j.get("isListed") is False:
                continue
            jobs.append({
                "id": str(j["id"]),
                "title": j.get("title", ""),
                "location": j.get("location", "") + (" (remote ok)" if j.get("isRemote") else ""),
                "url": j.get("jobUrl", ""),
                "posted": (j.get("publishedAt") or "")[:10],
                "description": (j.get("descriptionPlain") or strip_html(j.get("descriptionHtml", ""))).strip(),
            })
    elif ats == "workable":
        for j in data.get("jobs", []):
            locs = j.get("locations") or [{"city": j.get("city"), "region": j.get("state"), "country": j.get("country")}]
            where = "; ".join(", ".join(x for x in (l.get("city"), l.get("region"), l.get("country")) if x)
                              for l in locs if not l.get("hidden"))
            jobs.append({
                "id": str(j.get("shortcode") or j.get("code") or j.get("id")),
                "title": j.get("title", ""),
                "location": where + (" (remote ok)" if j.get("telecommuting") else ""),
                "url": j.get("url") or j.get("shortlink") or f"https://apply.workable.com/{c['slug']}/j/{j.get('shortcode')}/",
                "posted": (j.get("published_on") or j.get("created_at") or "")[:10],
                "description": strip_html(j.get("description", "")),
            })
    elif ats == "smartrecruiters":
        for j in data:
            loc = j.get("location") or {}
            where = ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x) or loc.get("fullLocation", "")
            jobs.append({
                "id": str(j["id"]),
                "title": j.get("name", ""),
                "location": where + (" (remote ok)" if loc.get("remote") else ""),
                "url": f"https://jobs.smartrecruiters.com/{c['slug']}/{j['id']}",
                "posted": (j.get("releasedDate") or "")[:10],
                "description": "",
                "detail": j.get("ref", ""),
            })
    elif ats == "workday":
        for j in data:
            path = j.get("externalPath", "")
            if not path:
                continue
            jobs.append({
                "id": path.rsplit("_", 1)[-1] if "_" in path else path,
                "title": j.get("title", ""),
                "location": j.get("locationsText", ""),
                "url": f"https://{c['host']}/{c['site']}{path}",
                "posted": workday_posted(j.get("postedOn")),
                "description": "",
                "path": path,
            })
    elif ats == "gem":
        for j in data:
            jobs.append({
                "id": str(j["id"]),
                "title": j.get("title", ""),
                "location": (j.get("location") or {}).get("name", ""),
                "url": j.get("absolute_url", ""),
                "posted": (j.get("first_published_at") or j.get("updated_at") or "")[:10],
                "description": strip_html(j.get("content", "")),
            })
    elif ats == "jibe":
        for j in data:
            d = j.get("data") or {}
            jobs.append({
                "id": str(d.get("req_id") or d.get("slug")),
                "title": d.get("title", ""),
                "location": d.get("full_location") or ", ".join(
                    x for x in (d.get("city"), d.get("state"), d.get("country")) if x),
                "url": f"https://{c['host']}/jobs/{d.get('req_id')}",
                "posted": (d.get("posted_date") or "")[:10],
                "description": strip_html(d.get("description", "")),
            })
    elif ats == "oracle":
        for j in data:
            locs = [j.get("PrimaryLocation", "")] + [l.get("Name", "") for l in j.get("secondaryLocations") or []]
            jobs.append({
                "id": str(j["Id"]),
                "title": j.get("Title", ""),
                "location": "; ".join(l for l in locs if l),
                "url": f"https://{c['host']}/hcmUI/CandidateExperience/en/sites/{c['site']}/job/{j['Id']}",
                "posted": (j.get("PostedDate") or "")[:10],
                "description": strip_html(j.get("ShortDescriptionStr", "")),
            })
    elif ats == "amazon":
        for j in data:
            try:
                posted = dt.datetime.strptime(j.get("posted_date", ""), "%B %d, %Y").date().isoformat()
            except ValueError:
                posted = ""
            jobs.append({
                "id": str(j.get("id_icims") or j.get("id")),
                "title": j.get("title", ""),
                "location": j.get("normalized_location") or j.get("location", ""),
                "url": "https://www.amazon.jobs" + j.get("job_path", ""),
                "posted": posted,
                "description": strip_html(" ".join(j.get(k) or "" for k in (
                    "description", "basic_qualifications", "preferred_qualifications"))),
            })
    elif ats == "phenom":
        for j in data:
            jobs.append({
                "id": str(j.get("jobId") or j.get("jobSeqNo")),
                "title": j.get("title", ""),
                "location": j.get("cityStateCountry") or j.get("location", ""),
                "url": PHENOM_JOB.format(host=c["host"], locale=c["locale"], seq=j.get("jobSeqNo", "")),
                "posted": (j.get("postedDate") or j.get("dateCreated") or "")[:10],
                "description": j.get("descriptionTeaser", ""),
            })
    else:
        raise ValueError(f"unknown ats: {ats}")
    for j in jobs:
        j["company"] = company
        j["key"] = f"{ats}:{company}:{j['id']}"
    return jobs


# ---------- filtering ----------

def word_match(term, text):
    # whole-word, case-insensitive; "SRE" must not match "measure"
    return re.search(r"(?<![a-z0-9])" + re.escape(term.lower()) + r"(?![a-z0-9])", text) is not None


US_NAMES = [
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware",
    "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa", "Kansas",
    "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi",
    "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York",
    "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Rhode Island", "South Carolina",
    "South Dakota", "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington", "West Virginia",
    "Wisconsin", "Wyoming",
]
US_ABBR = ("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ "
           "NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC").split()


def _word(term, text):
    return re.search(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", text, re.I) is not None


def is_us_or_unclear(loc, filters):
    """True unless the location is clearly outside the US.
    A posting listing any US place is kept; so is anything vague ("Remote",
    "Hybrid", blank, "3 Locations"), so the ranker can decide."""
    loc = (loc or "").strip()
    if not loc:
        return True
    us_terms = ["United States", "USA", "U.S.", "US", "Americas"] + US_NAMES + filters.get("us_terms", [])
    if any(_word(t, loc) for t in us_terms):
        return True
    # two-letter state codes only count in capitals after a comma, dash or space ("Austin, TX", "Remote-TX")
    if re.search(r"(?:^|[,\-\s(])(" + "|".join(US_ABBR) + r")(?![A-Za-z])", loc):
        return True
    return not any(_word(t, loc) for t in filters.get("non_us_terms", []))


def location_ok(c, job, final=False):
    """Optional per-company "location_filter" regex, for big shared career sites
    (e.g. Warner Bros. Games -> only NetherRealm's Chicago roles). Workday shows
    "3 Locations" in the list, so that case waits for the job's detail page."""
    pat = c.get("location_filter")
    if not pat:
        return True
    loc = job.get("location", "")
    if not final and re.fullmatch(r"\d+ Locations?", loc.strip()):
        return True
    return re.search(pat, loc, re.I) is not None


def keep(job, filters):
    title = job["title"].lower()
    if any(word_match(t, title) for t in filters["exclude_title"]):
        return False
    return any(word_match(t, title) for t in filters["include_title"])


# ---------- main ----------

def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--descriptions", action="store_true", help="include trimmed descriptions")
    ap.add_argument("--dry-run", action="store_true", help="don't update seen.json")
    args = ap.parse_args()

    companies = load(HERE / "companies.json", {})["companies"]
    filters = load(HERE / "filters.json", {})
    seen_path = HERE / "seen.json"
    seen = set(load(seen_path, []))

    new, errors, checked, outside_us = [], [], 0, 0
    for c in companies:
        try:
            jobs = fetch_company(c)
        except Exception as e:  # one bad feed shouldn't stop the run
            where = c.get("slug") or f"{c.get('host')}/{c.get('site')}"
            errors.append(f"{c['name']} ({c['ats']}/{where}): {e}")
            continue
        jobs = [j for j in jobs if location_ok(c, j)]
        checked += len(jobs)
        if filters.get("us_only"):
            kept = [j for j in jobs if is_us_or_unclear(j["location"], filters)]
            outside_us += len(jobs) - len(kept)
            jobs = kept
        for j in jobs:
            if j["key"] not in seen and keep(j, filters):
                if c["ats"] in ("workday", "smartrecruiters", "workable", "phenom") and (
                        c["ats"] == "workday" or args.descriptions):
                    enrich(c, j)  # Workday's list has no real date or description
                    if not location_ok(c, j, final=True):
                        continue
                    if filters.get("us_only") and not is_us_or_unclear(j["location"], filters):
                        continue  # Workday's real location only shows on the detail page
                j["tier"] = c.get("tier", "")
                new.append(j)

    today = dt.date.today().isoformat()
    out_dir = HERE / "out"
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / f"new_jobs_{today}.md"

    lines = [f"# New matching jobs - {today}",
             f"{len(new)} new matches from {checked} postings across {len(companies)} companies"
             + (f" ({outside_us} postings outside the US skipped)." if filters.get("us_only") else "."), ""]
    for j in sorted(new, key=lambda x: (x["tier"], x["company"], x["title"])):
        lines.append(f"## {j['title']} - {j['company']}")
        lines.append(f"- Location: {j['location'] or 'n/a'}")
        lines.append(f"- Posted: {j['posted'] or 'n/a'}  |  Tier: {j['tier']}")
        lines.append(f"- Apply: {j['url']}")
        if args.descriptions and j["description"]:
            d = j["description"]
            lines.append(f"- Description: {d[:DESC_CHARS]}{'...' if len(d) > DESC_CHARS else ''}")
        lines.append("")
    if errors:
        lines += ["## Feeds that failed (check the slug)"] + [f"- {e}" for e in errors] + [""]
    if out_file.exists():
        # A second run on the same day (backup schedule or manual rerun) must never
        # wipe out the earlier digest. Add only what's new, under its own heading.
        if new or errors:
            stamp = dt.datetime.now(dt.timezone.utc).strftime("%H:%M UTC")
            extra = [f"# Later run ({stamp}) - {len(new)} more new matches", ""] + lines[3:]
            with open(out_file, "a") as f:
                f.write("\n" + "\n".join(extra))
    else:
        out_file.write_text("\n".join(lines))

    if not args.dry_run:
        seen.update(j["key"] for j in new)
        seen_path.write_text(json.dumps(sorted(seen), indent=0))

    print(f"{len(new)} new matches -> {out_file}")
    gh_out = __import__("os").environ.get("GITHUB_OUTPUT")
    if gh_out:  # lets the GitHub Actions workflow decide whether to open an issue
        with open(gh_out, "a") as f:
            f.write(f"new_count={len(new)}\nout_file={out_file.relative_to(HERE)}\n")
    for e in errors:
        print("FEED ERROR:", e, file=sys.stderr)


if __name__ == "__main__":
    main()
