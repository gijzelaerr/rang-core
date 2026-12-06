#!/bin/bash
# prep, the selection check, the download and the verification, stopping at the first failure
set -eu
export PATH=/usr/bin:$PATH
D=/d/rang/data/sband-heldout-mvf; cd $D
V=/d/rang/tmp/20261203-sband-fetch-venv/Scripts/python.exe
R=C:/Users/gijsm/Worktrees/rang/sband-heldout-fetch/research/results/sband-gate/scripts/sg_refetch.py
step() { echo "$(date -u +%FT%TZ) $*" | tee -a logs/steps.log; }
trap 'rc=$?; step "job exit rc $rc"' EXIT
step "start"
bash prep.sh > logs/prep.log 2>&1
dumps() { $V -c "import json,sys;print(sum(s['dumps'] for s in json.load(open(sys.argv[1]))['scans']))" $1-receipts/selection.json | tr -d '\r'; }
[ "$(dumps 1747682474)" = 148 ] && [ "$(dumps 1680455600)" = 37 ] || { step "dump counts differ"; exit 6; }
step "selection checked"
for j in "1680455600 43" "1747682474 17 35"; do
  set -- $j
  step "fetch $j start"
  $V $R fetch . $j --links D:/rang/sarao-links-uhf-s.txt >> logs/fetch-$1.log 2>&1 || { rc=$?; step "fetch $1 rc $rc"; exit $rc; }
  step "fetch $1 rc 0"
  $V $R verify . $1 > logs/verify-$1.log 2>&1 || { rc=$?; step "verify $1 rc $rc"; exit $rc; }
  step "verify $1 rc 0"
done
