#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# V5 on nash, the whole chain after the builds (research/v5-obit.md section 11): inputs and
# checks (untimed, shared slots), then the timed plans s1, p16, p1 (shared slots, one ticket
# per run). Each step is skipped when its output exists, so the chain can be restarted.
#   setsid nohup pipeline.sh > logs/pipeline.out 2>&1 &
set -uo pipefail
W=$HOME/Worktrees/rang/v5-obit
R=$HOME/rang-data/outputs/20261206-v5-obit
D=$W/research/results/v5-obit-scripts/nash/v5_nash.py
VPY=$W/.venv/bin/python
export RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
N="nice -n 19 ionice -c3"
step() { echo "## $(date -Is) $*"; }
fail() { echo "FAILED: $*"; exit 1; }
cd "$R"

until [ -f data/s1-sha256.txt ]; do sleep 60; done  # the simulation runs as its own job
grep table.f0_TSM0 data/s1-sha256.txt
until [ -f data/cal.ms.copied ]; do sleep 60; done  # set by the copy from glacier

if [ ! -s uv/S1.uvtab ]; then step convert S1; $L --slots 1 --mem 4 -- $N python3 $D convert S1 || fail convert S1; fi
if [ ! -s select/check-a-S1.json ]; then step check-a S1; $L --slots 1 --mem 8 -- $N python3 $D check-a S1 || fail check-a S1; fi
for a in W O G; do
  [ -f runs/$a-S1-j8-r1-niter0/timing.json ] && continue
  step $a S1 niter0; $L --slots 8 --mem 8 -- $N python3 $D one $a S1 8 1 niter0 || fail $a niter0
done
O1=$(ls runs/O-S1-j8-r1-niter0/*.fits 2>/dev/null | grep -i "i.fits$" | head -1)
[ -s select/check-bc-S1.json ] || $VPY $W/research/results/v5-obit-scripts/check_dirty.py "$O1" $W/research/results/v5-obit-sources.json > select/check-bc-S1.json
if [ ! -s uv/P.uvtab ]; then step convert P; $L --slots 1 --mem 8 -- $N python3 $D convert P || fail convert P; fi
if [ ! -s select/check-a-P.json ]; then step check-a P; $L --slots 1 --mem 16 -- $N python3 $D check-a P || fail check-a P; fi
if [ ! -f select/WM-j16-r1/w-image.fits ]; then step wm; $L --slots 16 --mem 48 -- $N python3 $D wm || fail wm; fi
if [ ! -s select/v5-obit-sources-remade.json ]; then
  step select; V5_S1_GRID=$R/runs/W-S1-j8-r1-niter0/w-MFS-image.fits $N $VPY $D select > select/select.out 2>&1 || fail select
  cat select/select.out
fi
for p in s1 p16 p1; do step plan $p; python3 $D plan $p || fail plan $p; done
step DONE
