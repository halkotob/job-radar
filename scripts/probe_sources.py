#!/usr/bin/env python3
"""Temporary probe (test branch only): confirm boards for approved companies
that the radar couldn't read before, and dry-run the new fetchers on them."""
import json, re, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import job_radar as jr

filters = json.loads((Path(jr.HERE) / "filters.json").read_text())
out = []
def say(s=""): out.append(s); print(s, flush=True)

# 1) candidates whose board is already known (from claude/radar-expansion.md)
KNOWN = [
  {"name": "Jackbox Games", "ats": "workable", "slug": "jackbox-games", "tier": "4-games"},
  {"name": "High Voltage Software", "ats": "workable", "slug": "high-voltage-software", "tier": "4-games"},
  {"name": "Owlchemy Labs", "ats": "workable", "slug": "owlchemy-labs", "tier": "4-games"},
  {"name": "Double Fine", "ats": "workable", "slug": "double-fine-production", "tier": "4-games"},
  {"name": "Automattic", "ats": "workable", "slug": "automattic", "tier": "4-audio"},
  {"name": "Bookshop.org", "ats": "workable", "slug": "bookshop-org", "tier": "4-books"},
  {"name": "Ghost", "ats": "workable", "slug": "ghost", "tier": "4-books"},
  {"name": "Encyclopaedia Britannica", "ats": "workable", "slug": "britannica", "tier": "4-books"},
  {"name": "Encyclopaedia Britannica", "ats": "workable", "slug": "encyclopaedia-britannica", "tier": "4-books"},
  {"name": "Wowza", "ats": "workable", "slug": "wowza-media-systems", "tier": "4-video-live"},
  {"name": "Balena", "ats": "workable", "slug": "balena", "tier": "4-iot"},
  {"name": "Pixomondo", "ats": "workable", "slug": "pxo", "tier": "4-experiences"},
  {"name": "Foundry", "ats": "workable", "slug": "foundry", "tier": "4-experiences"},
  {"name": "Ingram Content Group", "ats": "smartrecruiters", "slug": "IngramContentGroup1", "tier": "4-books"},
  {"name": "Sportradar", "ats": "smartrecruiters", "slug": "Sportradar", "tier": "4-video-live"},
  {"name": "Fandango / Rotten Tomatoes (Versant)", "ats": "smartrecruiters", "slug": "Versant3", "tier": "4-experiences"},
  {"name": "DICE", "ats": "greenhouse_eu", "slug": "dicefm-careers", "tier": "4-video-live"},
  {"name": "Disguise", "ats": "greenhouse_eu", "slug": "disguisetechnologiesltd", "tier": "4-experiences"},
  {"name": "AXS (AEG)", "ats": "greenhouse", "slug": "aegworldwide", "tier": "4-video-live"},
  {"name": "Vivid Seats", "ats": "greenhouse", "slug": "vividseatsllc", "tier": "4-video-live"},
  {"name": "Vivid Seats", "ats": "greenhouse", "slug": "vividseats", "tier": "4-video-live"},
  {"name": "Runway", "ats": "greenhouse", "slug": "runwayml", "tier": "4-experiences"},
  {"name": "Runway", "ats": "ashby", "slug": "runway", "tier": "4-experiences"},
  {"name": "Super Evil Megacorp", "ats": "ashby", "slug": "superevilmegacorp", "tier": "4-games"},
  {"name": "NetherRealm Studios (Warner Bros. Games Chicago)", "ats": "workday", "host": "warnerbros.wd5.myworkdayjobs.com", "tenant": "warnerbros", "site": "global", "location_filter": "Chicago", "tier": "4-games"},
  {"name": "Raven Software", "ats": "workday", "host": "xboxgaming.wd1.myworkdayjobs.com", "tenant": "xboxgaming", "site": "External", "location_filter": "Madison|Middleton|Wisconsin", "tier": "4-games"},
  {"name": "Gentex / Klipsch", "ats": "workday", "host": "gentex.wd5.myworkdayjobs.com", "tenant": "gentex", "site": "Gentex", "tier": "4-iot"},
  {"name": "Sonos", "ats": "workday", "host": "sonos.wd1.myworkdayjobs.com", "tenant": "sonos", "site": "Sonos", "tier": "4-audio"},
  {"name": "Meow Wolf", "ats": "workday", "host": "meowwolf.wd1.myworkdayjobs.com", "tenant": "meowwolf", "site": "MeowWolf", "tier": "4-experiences"},
  {"name": "Pixar", "ats": "workday", "host": "pixar.wd5.myworkdayjobs.com", "tenant": "pixar", "site": "Pixar_External_Career_Site", "tier": "4-experiences"},
]

# 2) approved "hand" companies: scan their careers pages for a board link
PAGES = {
  "Avid": "https://www.avid.com/careers", "Dolby": "https://careers.dolby.com/",
  "Bose": "https://careers.bose.com/", "Harman": "https://jobs.harman.com/",
  "Universal Music Group": "https://www.universalmusic.com/careers/",
  "Warner Music Group": "https://www.wmg.com/careers", "LEGO": "https://www.lego.com/en-us/careers",
  "Logitech": "https://careers.logitech.com/", "Mattel": "https://jobs.mattel.com/",
  "Garmin": "https://careers.garmin.com/", "Rivian": "https://careers.rivian.com/",
  "Topgolf": "https://topgolf.com/us/careers/", "Live Nation / Ticketmaster": "https://www.livenationentertainment.com/careers/",
  "Corsair / Elgato": "https://www.corsair.com/us/en/careers", "Tonal": "https://www.tonal.com/careers",
  "Wyze": "https://www.wyze.com/pages/careers", "MLB": "https://www.mlb.com/careers",
  "Kaltura": "https://corp.kaltura.com/company/careers/", "OverDrive": "https://company.overdrive.com/careers/",
  "McGraw Hill": "https://careers.mheducation.com/", "Penguin Random House": "https://careers.penguinrandomhouse.com/",
  "Macmillan": "https://us.macmillan.com/careers", "Webtoon": "https://careers.webtoon.com/",
  "Riverside.fm": "https://careers.riverside.com/", "Linktree": "https://linktr.ee/about/careers",
  "Particle": "https://www.particle.io/careers/", "Brightcove": "https://www.brightcove.com/en/company/careers/",
  "Maxon": "https://www.maxon.net/en/careers", "SideFX": "https://www.sidefx.com/company/careers/",
  "Universal Audio careers": "https://www.uaudio.com/careers", "Dolby jobs": "https://jobs.dolby.com/",
  "Tixr": "https://www.tixr.com/careers", "Agora": "https://www.agora.io/en/careers/",
  "Lux Machina": "https://www.nepgroup.com/careers", "Stardock": "https://www.stardock.com/careers",
  "Valve": "https://www.valvesoftware.com/en/jobs", "Disbelief": "https://disbelief.com/careers",
  "Hoopla / Midwest Tape": "https://careers.midwesttape.com/open-positions",
  "HarperCollins": "https://corporate.harpercollins.com/careers/", "Simon & Schuster": "https://www.simonandschuster.com/careers",
  "Audible": "https://www.audiblecareers.com/", "Funko": "https://funko.com/careers.html",
  "Roll20": "https://roll20.net/careers", "Ko-fi": "https://more.ko-fi.com/careers",
  "Plex": "https://www.plex.tv/careers/", "Daily": "https://www.daily.co/jobs/",
}
PATTERNS = [
  ("workday", r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)"),
  ("greenhouse", r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)"),
  ("greenhouse_eu", r"(?:boards|job-boards)\.eu\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_-]+)"),
  ("lever", r"jobs\.lever\.co/([A-Za-z0-9_-]+)"),
  ("ashby", r"jobs\.ashbyhq\.com/([A-Za-z0-9_.-]+)"),
  ("workable", r"apply\.workable\.com/([A-Za-z0-9_-]+)"),
  ("smartrecruiters", r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)"),
]
SKIP = {"embed", "api", "j", "jobs", "careers", "en-US", "login", "wday"}

def get_html(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (job-radar probe)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.geturl(), r.read().decode("utf-8", "replace")

found = []
say("# Source probe\n\n## Careers pages scanned for board links")
for name, url in PAGES.items():
    try:
        final, page = get_html(url)
        hay = final + " " + page
    except Exception as e:
        say(f"- {name}: page failed ({e})"); continue
    hits = set()
    for ats, pat in PATTERNS:
        for m in re.finditer(pat, hay):
            if ats == "workday":
                t, wd, site = m.groups()
                if site in SKIP: continue
                hits.add((ats, f"{t}.{wd}.myworkdayjobs.com", t, site))
            else:
                if m.group(1) in SKIP: continue
                hits.add((ats, m.group(1)))
    say(f"- {name}: {sorted(hits) if hits else 'no board link in page HTML'}")
    for h in hits:
        if h[0] == "workday":
            found.append({"name": name, "ats": "workday", "host": h[1], "tenant": h[2], "site": h[3], "tier": "4-probe"})
        else:
            found.append({"name": name, "ats": h[0], "slug": h[1], "tier": "4-probe"})

say("\n## Board checks (fetch + title filter)")
seen_keys = set()
for c in KNOWN + found:
    k = json.dumps({x: c.get(x) for x in ("ats", "slug", "host", "site")}, sort_keys=True)
    if k in seen_keys: continue
    seen_keys.add(k)
    where = c.get("slug") or f"{c.get('host')}/{c.get('site')}"
    try:
        jobs = jr.fetch_company(c)
    except Exception as e:
        say(f"- FAIL {c['name']} [{c['ats']} {where}]: {e}"); continue
    loc_ok = [j for j in jobs if jr.location_ok(c, j)]
    match = [j for j in loc_ok if jr.keep(j, filters)]
    say(f"- OK {c['name']} [{c['ats']} {where}]: {len(jobs)} postings, {len(loc_ok)} after location filter, {len(match)} title matches")
    for j in jobs[:2]:
        say(f"    - sample: {j['title']} | {j['location']} | {j['posted']} | {j['url']}")
    for j in match[:4]:
        jr.enrich(c, j)
        say(f"    - MATCH: {j['title']} | {j['location']} | {j['posted']} | {j['url']} | desc {len(j.get('description',''))} chars | final-loc-ok {jr.location_ok(c, j, final=True)}")

Path("out-test").mkdir(exist_ok=True)
Path("out-test/probe.md").write_text("\n".join(out) + "\n")
