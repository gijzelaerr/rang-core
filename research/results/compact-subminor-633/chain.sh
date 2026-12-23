#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# compact-subminor-633 step 1: build (shared hold), stage, then R F W in one exclusive hold, score.
# Usage: nohup nice -n 19 ionice -c3 bash chain.sh SRC > T/chain.log 2>&1 &   (SRC: a main checkout)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); lock=/home/gijs/Github/rang/tools/heavy_lock.py
nice -n 19 ionice -c3 python3 "$lock" run --slots 16 --mem 24 -- python3 "$here/step1.py" build "$1"
nice -n 19 ionice -c3 python3 "$lock" run --slots 4 --mem 8 -- python3 "$here/step1.py" stage
nice -n 19 ionice -c3 python3 "$lock" run -- python3 "$here/step1.py" runs
python3 "$here/step1.py" score
echo "$(date -Is) STEP1-DONE"
