#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# compact-subminor-633 step 1 on nash, after prep (step1.py build, stage; prep.log ends PREP-DONE):
# a plumbing smoke (shared hold, smoke cut), then after the cpu-430 chain R F, F R, R F, then W
# in ONE exclusive heavy_lock hold at nice 19 / ionice -c3, then score.
# Usage: nohup bash chain.sh >> T/chain.log 2>&1 < /dev/null &
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); lock=/home/gijs/Github/rang/tools/heavy_lock.py
T=/home/gijs/rang-data/outputs/20261223-compact-subminor-633
C=/home/gijs/rang-data/outputs/20261223-cpu-430/chain.log
until grep -q PREP-DONE "$T/prep.log"; do
  pgrep -f "[s]tep1.py (build|stage)" > /dev/null || pgrep -f "[h]eavy_lock.py run --slots (16|4) --mem (24|8) -- python3 .*step1.py" > /dev/null \
    || { grep -q PREP-DONE "$T/prep.log" || { echo "$(date -Is) PREP-FAILED"; exit 2; }; }
  sleep 120
done
[ -e "$T/smoke-F/result.json" ] || nice -n 19 ionice -c3 python3 "$lock" run --slots 16 --mem 40 -- \
  python3 "$here/step1.py" smoke > "$T/smoke.log" 2>&1 || { echo "$(date -Is) SMOKE-FAILED"; exit 4; }
echo "$(date -Is) SMOKE-OK"
until grep -q "CHAIN-DONE\|CHAIN-STOPPED" "$C"; do sleep 300; done
grep -q CHAIN-STOPPED "$C" && echo "$(date -Is) cpu-430 chain stopped; waiting for the coordinator" && exit 3
# Coordinator, 2026-12-23 (second order): step 1 straight after cpu-430; the WSClean 3.8 check
# waits for this marker, written when step 1 ends, pass or fail.
mkdir -p /home/gijs/rang-data/outputs/20261223-633s1
trap 'date -Is > /home/gijs/rang-data/outputs/20261223-633s1/DONE' EXIT
echo "$(date -Is) start"
nice -n 19 ionice -c3 python3 "$lock" run -- python3 "$here/step1.py" runs; rc=$?
echo "$(date -Is) runs rc=$rc"
nice -n 19 python3 "$here/step1.py" score; echo "$(date -Is) score rc=$? STEP1-DONE"
