#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Section 10: a 512-pixel smoke of the 3.8 SIF with every flag set the timed runs use (WN+T4,
# WN+T4 -in-memory, WM+T4, -j 1 WM, and q-fair.sh's image line with -auto-mask-nmiter 12), on cal.ms, 100
# iterations, 4 threads, --cleanenv. Untimed and not read; it only shows that 3.8 runs them.
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd)
. "$H/env.sh"
S=$W/smoke38; rm -rf -- "/home/gijs/rang-data/outputs/20261223-wsc38/smoke38"; mkdir -p "$S"
c=(-size 512 512 -scale 3asec -weight briggs 0.5 -niter 100 -gain 0.1 -nmiter 1000
   -abs-threshold 0.003 -data-column DATA -field 0)
run() {  # NAME FLAGS...
  local n=$1; shift; mkdir -p "$S/$n/tmp"
  apptainer exec --cleanenv --env OMP_NUM_THREADS=4 --bind "$S:$S" --bind "$R/inputs:$R/inputs" "$SIF38" \
    wsclean "$@" -temp-dir "$S/$n/tmp" -name "$S/$n/w" "$R/inputs/cal.ms" > "$S/$n.log" 2>&1
  echo "smoke $n rc=$?"; tail -2 "$S/$n.log"
}
run WN -gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 -pol I -no-update-model-required "${c[@]}" -mgain 0.8 -j 4
run WNim -gridder wgridder -no-min-grid-resolution -wgridder-accuracy 1e-6 -pol I -no-update-model-required "${c[@]}" -mgain 0.8 -j 4 -in-memory
run WM -gridder wgridder -pol I -no-update-model-required "${c[@]}" -mgain 0.8 -j 4
run WMj1 -gridder wgridder -pol I -no-update-model-required "${c[@]}" -mgain 0.8 -j 1 -parallel-reordering 1
run Q -field 0 -data-column DATA -weight briggs 0 -size 512 512 -padding 1.3 -scale 2.0asec -niter 100 \
  -gain 0.1 -mgain 0.9 -pol I -channels-out 3 -join-channels -auto-threshold 0.5 -auto-mask 6 \
  -fit-spectral-pol 2 -save-source-list -no-mf-weighting -j 4 -abs-mem 100 -parallel-gridding 3 \
  -gridder wgridder -major-iteration-mode single -no-update-model-required -auto-mask-nmiter 12
apptainer exec "$SIF38" wsclean -version | head -3
rm -f "$S"/*/*.fits
