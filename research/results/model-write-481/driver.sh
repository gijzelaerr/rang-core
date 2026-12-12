#!/bin/bash
# model-write-481 (#481), nash: the prepared state, the two tools/dev_bench.py
# arms with selfcal.write_model=true (shared, 8 slots), then selfcal alone,
# three interleaved runs per arm (exclusive: that hold was cancelled before it
# started, and the runs were made shared by driver2.sh and by hand; README
# section 4). Every job nice 19, ionice -c3.
set -u
RUN=$HOME/rang-data/outputs/20261212-model-write-481
WT=$RUN/wt
MAIN=53b7c9fb BRANCH=e841aa7f
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
NICE="nice -n 19 ionice -c3"
PY=$WT/.venv/bin/python
cd "$WT" || exit 1
bench() {  # <commit> <out> [dev_bench arguments]
  git -C "$WT" checkout -q --detach "$1" || return 1
  out=$2; shift 2
  $LOCK --slots 8 --mem 24 -- $NICE "$PY" tools/dev_bench.py dev-smoke \
    --rang-core "$WT/.venv/bin/rang-core" --threads 8 --out "$out" \
    --set selfcal.write_model=true "$@"
}
bench $MAIN "$RUN/prep" --stages flag calibrate apply image --keep > "$RUN/logs/prep.log" 2>&1
echo "prep rc $?" >> "$RUN/logs/driver.log"
$LOCK -- $NICE "$RUN/selfcal_alone.sh" "$RUN" $MAIN $BRANCH 3 > "$RUN/logs/alone.log" 2>&1
echo "alone rc $?" >> "$RUN/logs/driver.log"
bench $MAIN "$RUN/id-main" > "$RUN/logs/id-main.log" 2>&1
echo "id-main rc $?" >> "$RUN/logs/driver.log"
bench $BRANCH "$RUN/id-branch" --expect "$RUN/id-main/bench.json" > "$RUN/logs/id-branch.log" 2>&1
echo "id-branch rc $?" >> "$RUN/logs/driver.log"
git -C "$WT" checkout -q --detach $BRANCH
echo "done" >> "$RUN/logs/driver.log"
