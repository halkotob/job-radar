#!/usr/bin/env python3
"""One-off catch-up sweep (test branch only): every radar company plus the
Workday sites, US title matches posted since SINCE. Marks nothing as seen."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import job_radar as jr

SINCE = "2026-11-28"
filters = json.loads(Path("filters.json").read_text())
companies = json.loads(Path("companies.json").read_text())["companies"]
companies += [
  {"name": "NetherRealm Studios", "ats": "workday", "host": "warnerbros.wd5.myworkdayjobs.com", "tenant": "warnerbros", "site": "global", "location_filter": "Chicago", "tier": "4-games"},
  {"name": "Raven Software", "ats": "workday", "host": "xboxgaming.wd1.myworkdayjobs.com", "tenant": "xboxgaming", "site": "External", "location_filter": "Madison|Middleton|Wisconsin", "tier": "4-games"},
  {"name": "Gentex / Klipsch", "ats": "workday", "host": "gentex.wd5.myworkdayjobs.com", "tenant": "gentex", "site": "Gentex", "tier": "4-iot"},
  {"name": "Sonos", "ats": "workday", "host": "sonos.wd1.myworkdayjobs.com", "tenant": "sonos", "site": "Sonos", "tier": "4-audio"},
  {"name": "Meow Wolf", "ats": "workday", "host": "meowwolf.wd1.myworkdayjobs.com", "tenant": "meowwolf", "site": "MeowWolf", "tier": "4-experiences"},
  {"name": "Pixar", "ats": "workday", "host": "pixar.wd5.myworkdayjobs.com", "tenant": "pixar", "site": "Pixar_External_Career_Site", "tier": "4-experiences"},
  {"name": "LEGO (US)", "ats": "workday", "host": "lego.wd103.myworkdayjobs.com", "tenant": "lego", "site": "LEGO_External", "tier": "4-experiences"},
  {"name": "Logitech", "ats": "workday", "host": "logitech.wd5.myworkdayjobs.com", "tenant": "logitech", "site": "Logitech", "tier": "4-iot"},
  {"name": "Topgolf", "ats": "workday", "host": "topgolf.wd501.myworkdayjobs.com", "tenant": "topgolf", "site": "TopgolfCareers", "tier": "4-experiences"},
  {"name": "Warner Music Group (US)", "ats": "workday", "host": "wmg.wd1.myworkdayjobs.com", "tenant": "wmg", "site": "WMGUS", "tier": "4-experiences"},
]

recent, older, errors, stats = [], [], [], []
for c in companies:
    where = c.get("slug") or f"{c.get('host')}/{c.get('site')}"
    try:
        jobs = jr.fetch_company(c)
    except Exception as e:
        errors.append(f"{c['name']} ({c['ats']}/{where}): {e}")
        continue
    jobs = [j for j in jobs if jr.location_ok(c, j) and jr.is_us_or_unclear(j["location"], filters)]
    hits = [j for j in jobs if jr.keep(j, filters)]
    stats.append(f"{c['name']}: {len(jobs)} US/unclear postings, {len(hits)} title matches")
    for j in hits:
        if c["ats"] in ("workday", "smartrecruiters", "workable"):
            jr.enrich(c, j)
            if not (jr.location_ok(c, j, final=True) and jr.is_us_or_unclear(j["location"], filters)):
                continue
        j["tier"] = c.get("tier", "")
        p = (j.get("posted") or "").replace("before ", "")
        (recent if (not p or p >= SINCE) else older).append(j)
    if c["ats"] == "workday":
        time.sleep(2)

L = [f"# Catch-up sweep - US title matches posted since {SINCE}", "",
     f"{len(recent)} recent matches, {len(older)} older still-open matches, {len(companies)} boards tried, {len(errors)} failed.", ""]
for j in sorted(recent, key=lambda x: (x["posted"] or "9999"), reverse=True):
    d = j.get("description", "")
    L += [f"## {j['title']} - {j['company']}", f"- Location: {j['location'] or 'n/a'}",
          f"- Posted: {j['posted'] or 'n/a'}  |  Tier: {j['tier']}", f"- Apply: {j['url']}",
          f"- Description: {d[:2500]}{'...' if len(d) > 2500 else ''}", ""]
L += ["# Older still-open matches (posted before the window)", ""]
L += [f"- {j['posted']} | {j['title']} - {j['company']} | {j['location']} | {j['url']}" for j in sorted(older, key=lambda x: x["company"])]
L += ["", "# Failed boards", ""] + [f"- {e}" for e in errors] + ["", "# Per-board counts", ""] + [f"- {s}" for s in stats]
Path("out-test").mkdir(exist_ok=True)
Path("out-test/sweep.md").write_text("\n".join(L) + "\n")
print("\n".join(L[:3]))
