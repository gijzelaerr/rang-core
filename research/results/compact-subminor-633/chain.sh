#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# compact-subminor-633 step 1 on nash, after prep (step1.py build, stage) and after the cpu-430
# chain: R F, F R, R F, then W in ONE exclusive heavy_lock hold at nice 19 / ionice -c3, then score.
# Usage: nohup bash chain.sh > T/chain.log 2>&1 < /dev/null &
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); lock=/home/gijs/Github/rang/tools/heavy_lock.py
T=/home/gijs/rang-data/outputs/20261223-compact-subminor-633
C=/home/gijs/rang-data/outputs/20261223-cpu-430/chain.log
until grep -q PREP-DONE "$T/prep.log" && grep -q "CHAIN-DONE\|CHAIN-STOPPED" "$C"; do sleep 300; done
grep -q CHAIN-STOPPED "$C" && echo "$(date -Is) cpu-430 chain stopped; waiting for the coordinator" && exit 3
echo "$(date -Is) start"
nice -n 19 ionice -c3 python3 "$lock" run -- python3 "$here/step1.py" runs; rc=$?
echo "$(date -Is) runs rc=$rc"; [ $rc -eq 0 ] || exit $rc
nice -n 19 python3 "$here/step1.py" score; echo "$(date -Is) score rc=$? STEP1-DONE"
