#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# drive.sh MAIN_COMMIT BRANCH_COMMIT: both builds, the extension check, then
# the dev-cal arms in turn (main and branch interleaved), then the
# element-wise comparisons.
set -uo pipefail
R=$HOME/rang-data/outputs/20261210-avg-determinism
cd "$R"
C=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 2 --mem 8 -- nice -n 19 ionice -c3)
./run.sh build main "$1" & p1=$!
./run.sh build branch "$2" & p2=$!
wait $p1 || { date -Is > drive.FAILED; exit 1; }
wait $p2 || { date -Is > drive.FAILED; exit 1; }
for t in main branch; do
  "$t/venv/bin/python" extcheck.py > "extcheck-$t.txt" 2>&1
done
grep -q "block-independent: False" extcheck-main.txt || { date -Is > drive.FAILED; exit 1; }
grep -q "block-independent: True" extcheck-branch.txt || { date -Is > drive.FAILED; exit 1; }
M=$R/bench/m1/bench.json
Bb=$R/bench/b1/bench.json
./run.sh arm m1 main 8 -- --keep
./run.sh arm b1 branch 8 -- --keep --expect "$M"
./run.sh arm m2 main 8 -- --expect "$M"
./run.sh arm b2 branch 8 -- --expect "$Bb"
./run.sh arm b24 branch 8 -- --expect "$Bb" --set data.memory_limit_gb=2.4
s=$(date +%s)
"${C[@]}" branch/venv/bin/python cmp.py bench/m1 bench/b1 cmp-m1-b1.json > cmp-m1-b1.out 2>&1
echo "cmp m1 b1 rc $? $(( $(date +%s) - s )) s" >> times.txt
branch/venv/bin/python sumdiff.py bench/b1/run/calibrate/summary.json \
  bench/b24/run/calibrate/summary.json sumdiff-b1-b24.json > sumdiff-b1-b24.out 2>&1
branch/venv/bin/python sumdiff.py bench/m1/run/calibrate/summary.json \
  bench/b1/run/calibrate/summary.json sumdiff-m1-b1.json > sumdiff-m1-b1.out 2>&1
date -Is > drive.DONE
