#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65 amendment 1 diagnostic Rf: R's run MS with O-ws's FLAG OR-ed in,
# imaged by GeMClean with R's final-image argv; flux.py pairs Rf-Xg and Rf-R.
# Run inside a heavy_lock hold (16 slots).
set -euo pipefail
H=$(dirname "$(realpath "$0")")
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261207-flux-gap-65}
B=${BUILD:-$HOME/Build/tmp/20261207-flux-gap-65}
PY=$B/venv/bin/python
X=$R/cross; mkdir -p "$X/Rf"
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 RAYON_NUM_THREADS=16
[ -d "$X/Rf.ms" ] || cp -r "$R/runs/c1-R/run.ms" "$X/Rf.ms"
$PY - "$X/Rf.ms" "$R/runs/c1-Ows/run.ms" <<'PY' | tee "$X/Rf/flags.json"
import json, sys
import numpy as np
from casacore import tables as pt
rf, o = sys.argv[1:3]
t, u = pt.table(rf, readonly=False, ack=False), pt.table(o, ack=False)
n, before, after = t.nrows(), 0, 0
for r in range(0, n, 40000):
    k = min(40000, n - r)
    f = t.getcol("FLAG", r, k)
    before += int(f.sum())
    f |= u.getcol("FLAG", r, k)
    after += int(f.sum())
    t.putcol("FLAG", f, r, k)
t.close(); u.close()
print(json.dumps({"flagged_before": before, "flagged_after": after}))
PY
mapfile -t argv < <($PY - "$R" <<'PY'
import json, sys
from pathlib import Path
r = Path(sys.argv[1])
a = list(json.loads((r / "runs/c1-R/out/run/selfcal/summary.json").read_text())["fields"][0]["final_image"]["argv"])
a[a.index("-name") + 1] = str(r / "cross/Rf/image")
assert a[-1] == str(r / "runs/c1-R/run.ms")
a[-1] = str(r / "cross/Rf.ms")
print("\n".join(a))
PY
)
printf '%s\n' "${argv[@]}" > "$X/Rf/argv.txt"
[ -f "$X/Rf/image-MFS-image.fits" ] || /usr/bin/time -v -o "$X/Rf/time.txt" "${argv[@]}" > "$X/Rf/gemclean.log" 2>&1
SRC=$H/../selfcal-caracal-65/runs/score/cut1/final-vs-Ows.json
r=$(echo "$R"/runs/c1-R/out/run/selfcal/*/final)/image
$PY "$H/flux.py" pair "$X/Rf/image" "$X/Xg/image" "$SRC" "$R/flux/Rf-Xg.json"
$PY "$H/flux.py" pair "$X/Rf/image" "$r" "$SRC" "$R/flux/Rf-R.json"
echo "rf done"
