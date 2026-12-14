#!/bin/bash
# model-write-481 (#481), nash, second form of the change (5dff4efc): selfcal
# alone, three interleaved runs per arm, then the step probe and the branch's
# tools/dev_bench.py arm against id-main; all shared, 8 slots, nice 19, ionice -c3.
set -u
RUN=$HOME/rang-data/outputs/20261212-model-write-481
WT=$RUN/wt
MAIN=53b7c9fb BRANCH=5dff4efc
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 8 --mem 24 --"
NICE="nice -n 19 ionice -c3"
cd "$WT" || exit 1
git -C $HOME/Github/rang fetch -q origin model-write-481
$LOCK $NICE "$RUN/selfcal_alone.sh" "$RUN" $MAIN $BRANCH 3 alone3 > "$RUN/logs/alone3.log" 2>&1
echo "alone3 rc $?" >> "$RUN/logs/driver.log"
git -C "$WT" checkout -q --detach $BRANCH
cp -a "$RUN/pristine/dev-smoke.ms" "$RUN/pristine/dev-smoke.ms.flagversions" "$RUN/prep/"
RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 $LOCK $NICE "$WT/.venv/bin/python" "$RUN/probe.py" "$RUN/prep/dev-smoke.ms" \
  "$RUN/alone3/1-branch/run/selfcal/ILTJ153010/round-1/image" 120102 > "$RUN/logs/probe.log" 2>&1
echo "probe rc $?" >> "$RUN/logs/driver.log"
mkdir "$RUN/probe" && mv "$RUN/prep/dev-smoke.ms" "$RUN/prep/dev-smoke.ms.flagversions" "$RUN/probe/"
$LOCK $NICE "$WT/.venv/bin/python" tools/dev_bench.py dev-smoke --rang-core "$WT/.venv/bin/rang-core" \
  --threads 8 --out "$RUN/id-branch2" --set selfcal.write_model=true --expect "$RUN/id-main/bench.json" > "$RUN/logs/id-branch2.log" 2>&1
echo "id-branch2 rc $?" >> "$RUN/logs/driver.log"
echo done2 >> "$RUN/logs/driver.log"
