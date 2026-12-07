#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65 cross-imaging (research/flux-gap-65.md section 7, stage 4):
# Xg = GeMClean with R's final-image argv (from R's summary.json; only -name and
# the MS changed) on O-ws's run MS (QuartiCal round 2's CORRECTED_DATA, its flags);
# Xw = WSClean with oracle_arm.sh's image-3 argv on R's run MS (rang's round-2
# CORRECTED_DATA, its flags). Run inside a heavy_lock hold (16 slots).
set -euo pipefail
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261207-flux-gap-65}
B=${BUILD:-$HOME/Build/tmp/20261207-flux-gap-65}
CASA=$HOME/rang-data/oracle-images/rang-o-casa_6.7.6.14.sif
X=$R/cross; mkdir -p "$X/Xg" "$X/Xw"
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 RAYON_NUM_THREADS=16
if [ ! -f "$X/Xg/image-MFS-image.fits" ]; then
  mapfile -t argv < <("$B/venv/bin/python" - "$R" <<'PY'
import json, sys
from pathlib import Path
r = Path(sys.argv[1])
s = json.loads((r / "runs/c1-R/out/run/selfcal/summary.json").read_text())
a = list(s["fields"][0]["final_image"]["argv"])
a[a.index("-name") + 1] = str(r / "cross/Xg/image")
ms = str(r / "runs/c1-R/run.ms")
assert a[-1] == ms, a[-1]
a[-1] = str(r / "runs/c1-Ows/run.ms")
print("\n".join(a))
PY
)
  printf '%s\n' "${argv[@]}" > "$X/Xg/argv.txt"
  /usr/bin/time -v -o "$X/Xg/time.txt" "${argv[@]}" > "$X/Xg/gemclean.log" 2>&1
fi
if [ ! -f "$X/Xw/img-3-MFS-image.fits" ]; then
  ( cd "$X/Xw" && /usr/bin/time -v -o "$X/Xw/time.txt" apptainer exec "$CASA" wsclean \
      -name "$X/Xw/img-3" -field 3 -data-column CORRECTED_DATA -weight briggs 0 \
      -size 4096 4096 -padding 1.3 -scale 2asec -niter 1000000 -gain 0.1 -mgain 0.9 \
      -pol I -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask 6 \
      -fit-spectral-pol 2 -save-source-list -no-mfs-weighting -nwlayers-factor 3 \
      -j 16 -abs-mem 100 -parallel-gridding 1 "$R/runs/c1-R/run.ms" ) > "$X/Xw/wsclean.log" 2>&1
fi
echo "cross done"
