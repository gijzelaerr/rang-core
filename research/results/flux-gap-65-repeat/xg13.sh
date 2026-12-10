#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65-repeat amendment 1 (research/flux-gap-65-repeat.md): Xg13 =
# GeMClean with R+'s final-image argv (from R+'s summary.json; only -name and
# the MS changed; it carries -padding 1.3) on O*'s run MS (QuartiCal round 2's
# CORRECTED_DATA and its flags), as flux-gap-65's cross.sh made Xg. GeMClean
# does not write the MS (-no-update-model-required). Run inside a heavy_lock
# hold (16 slots), with RUN_ROOT and BUILD exported.
set -euo pipefail
R=${RUN_ROOT:?RUN_ROOT}
B=${BUILD:?BUILD}
X=$R/cross/Xg13; mkdir -p "$X"
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 RAYON_NUM_THREADS=16
mapfile -t argv < <("$B/venv/bin/python" - "$R" <<'PY'
import json, sys
from pathlib import Path
r = Path(sys.argv[1])
s = json.loads((r / "runs/c1-Rp/out/run/selfcal/summary.json").read_text())
a = list(s["fields"][0]["final_image"]["argv"])
a[a.index("-name") + 1] = str(r / "cross/Xg13/image")
ms = str(r / "runs/c1-Rp/run.ms")
assert a[-1] == ms, a[-1]
assert "-padding" in a, a
a[-1] = str(r / "runs/c1-Ows/run.ms")
print("\n".join(a))
PY
)
printf '%s\n' "${argv[@]}" > "$X/argv.txt"
/usr/bin/time -v -o "$X/time.txt" "${argv[@]}" > "$X/gemclean.log" 2>&1
echo "Xg13 done"
