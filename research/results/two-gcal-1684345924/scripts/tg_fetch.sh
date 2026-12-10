#!/usr/bin/env bash
# two-gcal-1684345924: fetch the selection of README.md section 2 on nash.
# Run from the run root after the owner has placed sarao-link.txt (mode 600,
# one line "1684345924 L <url>"). The URL is read only inside tg_scans.py and uhfs_fetch.py.
#   cp tg_scans.py, tg_fetch.sh and uhf-s-fetch/scripts/uhfs_fetch.py to $R/scripts/, then
#   nohup bash scripts/tg_fetch.sh > fetch.out 2>&1 &
# Step 1 lists the block's scans (no chunk fetched); step 2 fetches the
# selected scans. Writes fetch.DONE (rc 0) or fetch.FAILED.
set -uo pipefail
R=/home/gijs/rang-data/outputs/20261210-two-gcal-1684345924
PY=/home/gijs/rang-data/uhf-s/venv/bin/python
LOCK=/home/gijs/Github/rang/tools/heavy_lock.py
cd "$R"
[ "$(stat -c %a sarao-link.txt)" = 600 ] || { echo "link file not mode 600"; exit 2; }
quota -s > quota-before-fetch.txt 2>&1
# Scan list: katdal scan index, state, target, start, dumps (no token printed).
"$PY" -I scripts/tg_scans.py sarao-link.txt 1684345924 scans.json || { touch fetch.FAILED; exit 1; }
SCANS=$("$PY" -I -c 'import json;print(" ".join(map(str,json.load(open("scans.json"))["selected"])))')
echo "selected katdal scans: $SCANS"
/usr/bin/time -v -o fetch.time \
  python3 "$LOCK" run --slots 4 --mem 8 -- \
  nice -n 19 ionice -c3 "$PY" -I scripts/uhfs_fetch.py sarao-link.txt mvf \
    --cbid 1684345924 --scans $SCANS --workers 8 --max-mbps 40
rc=$?
grep -l -E 'token=[A-Za-z0-9]|eyJ[A-Za-z0-9._-]{20,}' fetch.out mvf/*-receipts/* 2>/dev/null && rc=9
if [ $rc -eq 0 ]; then date -u +%FT%TZ > fetch.DONE; else echo "rc=$rc" > fetch.FAILED; fi
exit $rc
