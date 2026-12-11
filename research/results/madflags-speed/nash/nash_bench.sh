#!/bin/bash
# M B M B M B on dev-smoke with one Sd selfcal round (solver_flags at its default, auto).
B=~/Build/tmp/20261210-madflags-speed
WB=~/Worktrees/rang/madflags-speed
WM=~/Worktrees/rang/madflags-speed-main
SD='selfcal.terms=[{"type": "Sd", "solint": 120}]'
for r in 1 2 3; do
  for arm in main branch; do
    if [ $arm = main ]; then W=$WM; PP=$WM/python; else W=$WB; PP=; fi
    exp=; [ $arm = branch ] && exp="--expect $B/main-1/bench.json"
    [ $arm = main ] && [ $r -gt 1 ] && exp="--expect $B/main-1/bench.json"
    start=$(date +%s)
    python3 ~/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 -- nice -n 19 ionice -c3 \
      env PYTHONPATH=$PP $WB/.venv/bin/python $W/tools/dev_bench.py dev-smoke \
      --rang-core $WB/.venv/bin/rang-core --threads 8 --out $B/$arm-$r --set "$SD" $exp \
      > $B/$arm-$r.log 2>&1
    echo "$arm-$r rc=$? wall=$(( $(date +%s) - start )) load=$(cut -d' ' -f1-3 /proc/loadavg)" >> $B/progress.txt
  done
done
echo BENCH-DONE >> $B/progress.txt
