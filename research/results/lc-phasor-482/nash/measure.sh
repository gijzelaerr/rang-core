#!/bin/bash
# Issue #482 (phasor recurrence): differences, after time_arms.sh.
# 1. the output-hash gate in both worktrees, its run directories kept;
# 2. the gate's lightcurve case and the dyn configuration of the cut at
#    kernel level (measure_diff.py, branch build);
# 3. compare.py over the gate's lightcurve directories and the timing runs.
# Usage: measure.sh <threads>   (under heavy_lock.py, nice 19)
set -uo pipefail
. ~/.rang-env.sh
R=$HOME/rang-data/outputs/20261214-lc-phasor-482
THREADS=$1
export RAYON_NUM_THREADS=$THREADS OMP_NUM_THREADS=$THREADS
unset RANG_LIGHTCURVE_METHOD
mkdir -p "$R/diff"
for arm in base branch; do
  ( cd "$R/wt-$arm" && /usr/bin/time -v -o "$R/logs/gate-$arm.time" \
      .venv/bin/python tools/output_hash_gate.py --keep "$R/gate-$arm" > "$R/diff/gate-$arm.txt" 2>&1
    echo "gate $arm rc=$?" >> "$R/diff/rc.txt" )
done
( cd "$R/wt-branch" && RANG_LIGHTCURVE_METHOD=direct .venv/bin/python - "$R" > "$R/diff/gate-hashes.json" <<'PY'
import json, sys
from pathlib import Path
sys.path.insert(0, "tools")
import output_hash_gate as g
root = Path(sys.argv[1])
out = {}
for arm in ("base", "branch"):
    d = next((root / f"gate-{arm}").rglob("lightcurve.json")).parent
    out[arm] = {"dir": str(d), "hashes": {n: g.digest(v) for n, v in g.lightcurve_items(d)}}
ref = g.load_reference()["platforms"][g.platform_key()]["hashes"][g.LC_CASE]
out["reference"] = ref
out["platform"] = g.platform_key()
print(json.dumps(out, indent=1))
PY
)
GB=$(dirname "$(find "$R/gate-base" -name lightcurve.json | head -1)")
GN=$(dirname "$(find "$R/gate-branch" -name lightcurve.json | head -1)")
PY=$R/wt-branch/.venv/bin/python
$PY "$R/scripts/compare.py" "$GB" "$GN" > "$R/diff/compare-gate.json" 2>&1
echo "compare gate rc=$?" >> "$R/diff/rc.txt"
GMS=$(find "$R/gate-branch" -maxdepth 3 -name '*.ms' | head -1)
echo "gate ms: $GMS" >> "$R/diff/rc.txt"
$PY "$R/scripts/measure_diff.py" "$R/diff/kernel-gate.json" -- --no-receipt lightcurve "$GMS" \
  --field SIM-TARGET --position centre=300.0,-36.0 --position east=300.05,-36.0 \
  --position south=300.0,-36.04 --position far=300.0,-35.6 --interval-steps 14 \
  --size 256 --scale 3asec --channels-out 4 --fits --out "$R/diff/kernel-gate-out" > "$R/diff/kernel-gate.txt" 2>&1
echo "kernel gate rc=$?" >> "$R/diff/rc.txt"
$PY "$R/scripts/measure_diff.py" "$R/diff/kernel-cut.json" -- --no-receipt lightcurve "$R/inputs/dev-img-3k.ms" \
  --positions "$R/inputs/positions.csv" --field 3 --no-model --channels-out 16 --no-images \
  --out "$R/diff/kernel-cut-out" > "$R/diff/kernel-cut.txt" 2>&1
echo "kernel cut rc=$?" >> "$R/diff/rc.txt"
for cfg in dyn img; do
  $PY "$R/scripts/compare.py" "$R/runs/$cfg-base-1" "$R/runs/$cfg-base-2" "$R/runs/$cfg-base-3" \
    "$R/runs/$cfg-direct-1" "$R/runs/$cfg-branch-1" "$R/runs/$cfg-branch-2" "$R/runs/$cfg-branch-3" \
    > "$R/diff/compare-$cfg.json" 2>&1
  echo "compare $cfg rc=$?" >> "$R/diff/rc.txt"
done
echo done >> "$R/diff/rc.txt"
