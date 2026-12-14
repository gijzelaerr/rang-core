#!/bin/bash
# Issue #482 (phasor recurrence): Rust tests and clippy, branch build, timings, differences, the
# light-curve pytest files and docs/cli.md, each under its own shared hold.
# Usage: nohup run_all.sh
set -uo pipefail
. ~/.rang-env.sh
export UV_LINK_MODE=copy
R=$HOME/rang-data/outputs/20261214-lc-phasor-482
HOLD="python3 $HOME/Github/rang/tools/heavy_lock.py run --slots 10 --mem 24 -- nice -n 19 ionice -c3"
cd "$R"
$HOLD bash scripts/cargo_test.sh > logs/cargo_test.log 2>&1
echo "cargo_test: $(grep -c "rc=0" logs/cargo_test.log) of 4 steps rc=0" >> logs/run_all.txt
/usr/bin/time -v -o logs/build-branch.time $HOLD bash scripts/build_arm.sh "$R/wt-branch" > logs/build-branch.log 2>&1
echo "build rc=$?" >> logs/run_all.txt
/usr/bin/time -v -o logs/time_arms.time $HOLD bash scripts/time_arms.sh 10 > logs/time_arms.log 2>&1
echo "time_arms rc=$?" >> logs/run_all.txt
/usr/bin/time -v -o logs/measure.time $HOLD bash scripts/measure.sh 10 > logs/measure.log 2>&1
echo "measure rc=$?" >> logs/run_all.txt
( cd wt-branch && /usr/bin/time -v -o "$R/logs/pytest.time" $HOLD .venv/bin/python -m pytest -q -p no:cacheprovider \
    tests/test_ts_p1_lightcurve.py tests/test_ts_p2_dynspec.py tests/test_ts_v_lightcurve.py \
    tests/test_lightcurve_angles.py tests/test_output_hash_gate.py tests/test_w4_1_receipts.py > "$R/logs/pytest.log" 2>&1
  echo "pytest rc=$?" >> "$R/logs/run_all.txt"
  .venv/bin/python docs/gen_cli.py > "$R/logs/gen_cli.log" 2>&1; echo "gen_cli rc=$?" >> "$R/logs/run_all.txt" )
echo done >> logs/run_all.txt
