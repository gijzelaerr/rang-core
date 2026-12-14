#!/bin/bash
# SPDX-License-Identifier: MIT
# source.sh: nash, research/dev-img-eso.md amendment A1: the 8x averaged MS of
# scans 9, 10, 11 (build-avg of research/eso137-showcase.md), then arm B of
# research/selfcal-warm-start.md (arm.sh of 20261206-imager-next, this
# branch's build). Ends with eso137-lband-B.ms holding CORRECTED_DATA after
# the last selfcal round.
set -u
source ~/.rang-env.sh
R=~/rang-data/outputs/20261212-dev-img-eso
W=~/Worktrees/rang/dev-img-eso
E=/home/gijs/rang-data/e2-a/ESO137
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
cd $R || exit 1
if [ ! -f logs/avg.done ]; then
  date -Is > logs/avg.start
  (cd $W && nice -n 19 ionice -c3 $LOCK --slots 4 --mem 16 -- \
    /usr/bin/time -v -o $R/logs/avg.time .venv/bin/python examples/eso137_showcase.py build-avg \
    $R/eso137-lband.ms 8 $E/ms1_primary.zarr:MAIN_4 $E/ms1_target.zarr:MAIN_4 \
    $E/ms1_primary.zarr:MAIN_5) > logs/avg.log 2>&1
  echo "exit $? $(date -Is)" > logs/avg.done
fi
grep -q "^exit 0 " logs/avg.done || exit 1
# the MS must be the one of eso137-lband.ms.convert.json (2026-12-05)
$W/.venv-fx/bin/python - > logs/avg.check 2>&1 <<'PY' || exit 1
from casacore.tables import table
t = table("eso137-lband.ms", ack=False)
scan = t.getcol("SCAN_NUMBER")
got = (t.nrows(), t.getcell("DATA", 0).shape, int((scan == 10).sum()))
print(got)
assert got == (1047614, (512, 4), 850950), got
PY
if [ ! -f logs/run-B.done ]; then
  nice -n 19 ionice -c3 find eso137-lband.ms -type f -exec cat {} + > /dev/null
  date -Is > logs/run-B.start
  nice -n 19 ionice -c3 $LOCK --slots 8 --mem 48 -- \
    /usr/bin/time -v -o logs/run-B.time $W/.venv/bin/rang-core run config-B.yaml eso137-lband.ms \
    --run-dir run-B > logs/run-B.log 2>&1
  echo "exit $? $(date -Is)" > logs/run-B.done
fi
grep -q "^exit 0 " logs/run-B.done || exit 1
[ -d eso137-lband-B.ms ] || mv eso137-lband.ms eso137-lband-B.ms
date -Is > logs/source.done
