#!/bin/bash
# prep, the selection check, the download and the verification, stopping at the first failure
set -eu
export PATH=/usr/bin:$PATH
D=/d/rang/data/sband-heldout-mvf; cd $D
V=/d/rang/tmp/20261203-sband-fetch-venv/Scripts/python.exe
R=C:/Users/gijsm/Worktrees/rang/sband-heldout-fetch/research/results/sband-gate/scripts/sg_refetch.py
step() { echo "$(date -u +%FT%TZ) $*" | tee -a logs/steps.log; }
trap 'rc=$?; step "job exit rc $rc"' EXIT
step "restart without a lock slot, cap 8 MB/s"
for j in "1680455600 43" "1747682474 17 35"; do
  set -- $j
  step "fetch $j start"
  nice -n 19 $V $R fetch . $j --max-mbps 8 --links D:/rang/sarao-links-uhf-s.txt >> logs/fetch-$1.log 2>&1 || { rc=$?; step "fetch $1 rc $rc"; exit $rc; }
  step "fetch $1 rc 0"
done
