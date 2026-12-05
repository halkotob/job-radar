#!/usr/bin/env python3
"""Temporary probe 2 (test branch only): check Workday rate limits with polite
pacing, compare Workable API versions, and find the Greenhouse EU API host.
Uses the radar's normal user agent only."""
import json, socket, time, urllib.request, urllib.error
from pathlib import Path

out = []
def say(s=""): out.append(s); print(s, flush=True)

def call(url, body=None):
    h = {"User-Agent": "job-radar/1.0", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, json.loads(r.read().decode()), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:200].decode("utf-8", "replace"), dict(e.headers)
    except Exception as e:
        return None, str(e), {}

say("# Probe 2\n## Workday (one request per site, 10s apart)")
WD = [("warnerbros.wd5.myworkdayjobs.com", "warnerbros", "global"),
      ("xboxgaming.wd1.myworkdayjobs.com", "xboxgaming", "External"),
      ("gentex.wd5.myworkdayjobs.com", "gentex", "Gentex"),
      ("sonos.wd1.myworkdayjobs.com", "sonos", "Sonos"),
      ("pixar.wd5.myworkdayjobs.com", "pixar", "Pixar_External_Career_Site"),
      ("lego.wd103.myworkdayjobs.com", "lego", "LEGO_External"),
      ("logitech.wd5.myworkdayjobs.com", "logitech", "Logitech"),
      ("topgolf.wd501.myworkdayjobs.com", "topgolf", "TopgolfCareers"),
      ("wmg.wd1.myworkdayjobs.com", "wmg", "WMGGLOBAL"),
      ("meowwolf.wd1.myworkdayjobs.com", "meowwolf", "MeowWolf")]
body = {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}
failed = []
for host, t, site in WD:
    st, data, hdr = call(f"https://{host}/wday/cxs/{t}/{site}/jobs", body)
    info = f"total={data.get('total')} got={len(data.get('jobPostings', []))}" if isinstance(data, dict) else str(data)[:100].replace("\n", " ")
    say(f"- {host}/{site}: {st} {info} retry-after={hdr.get('Retry-After')} server={hdr.get('Server')}")
    if st == 429:
        failed.append((host, t, site))
    time.sleep(10)
if failed:
    say("\nRetrying the 429s once after a 60s pause:")
    time.sleep(60)
    for host, t, site in failed:
        st, data, hdr = call(f"https://{host}/wday/cxs/{t}/{site}/jobs", body)
        info = f"total={data.get('total')}" if isinstance(data, dict) else str(data)[:100].replace("\n", " ")
        say(f"- {host}/{site}: {st} {info}")
        time.sleep(10)

say("\n## Workable: widget v1 vs v3")
for slug in ["jackbox-games", "double-fine-production", "owlchemy-labs", "automattic", "high-voltage-software",
             "ghost", "bookshop-org", "balena", "foundry", "pxo", "encyclopaedia-britannica", "wowza", "wowzamedia"]:
    st1, d1, _ = call(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
    st3, d3, _ = call(f"https://apply.workable.com/api/v3/accounts/{slug}/jobs",
                      {"query": "", "location": [], "department": [], "worktype": [], "remote": []})
    n1 = len(d1.get("jobs", [])) if isinstance(d1, dict) else str(d1)[:60]
    n3 = (d3.get("total"), len(d3.get("results", []))) if isinstance(d3, dict) else str(d3)[:60]
    say(f"- {slug}: v1 {st1} jobs={n1} | v3 {st3} total/results={n3}")
    if isinstance(d3, dict) and d3.get("results"):
        say(f"    v3 sample: {json.dumps(d3['results'][0])[:500]}")
    time.sleep(1)

say("\n## Greenhouse EU")
for h in ["boards-api.eu.greenhouse.io", "api.eu.greenhouse.io", "job-boards.eu.greenhouse.io", "boards.eu.greenhouse.io"]:
    try: ip = socket.gethostbyname(h)
    except Exception as e: ip = f"no DNS ({e})"
    say(f"- {h}: {ip}")
for url in ["https://boards-api.greenhouse.io/v1/boards/dicefm-careers/jobs",
            "https://boards-api.greenhouse.io/v1/boards/disguisetechnologiesltd/jobs",
            "https://job-boards.eu.greenhouse.io/v1/boards/dicefm-careers/jobs",
            "https://api.eu.greenhouse.io/v1/boards/dicefm-careers/jobs"]:
    st, d, _ = call(url)
    say(f"- {url}: {st} {('jobs=' + str(len(d.get('jobs', [])))) if isinstance(d, dict) else str(d)[:120]}")

say("\n## SmartRecruiters totals")
for s in ["IngramContentGroup1", "Sportradar", "Versant3"]:
    st, d, _ = call(f"https://api.smartrecruiters.com/v1/companies/{s}/postings?limit=100&offset=0")
    say(f"- {s}: {st} totalFound={d.get('totalFound') if isinstance(d, dict) else d} content={len(d.get('content', [])) if isinstance(d, dict) else ''}")

Path("out-test").mkdir(exist_ok=True)
Path("out-test/probe2.md").write_text("\n".join(out) + "\n")
