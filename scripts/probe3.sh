#!/bin/sh
# end-to-end dry run: full radar with the new sources, nothing marked seen
mkdir -p out-test
python3 job_radar.py --descriptions --dry-run > out-test/run.log 2>&1 || true
cp out/new_jobs_*.md out-test/ 2>/dev/null || true
