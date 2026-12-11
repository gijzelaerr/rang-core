#!/bin/bash
# SPDX-License-Identifier: MIT
# issue #498: -memory-report of the held2 arm (the chosen PSF_GRIDS_HELD = 2), both modes, 2 runs,
# and the final wgridder unit tests (wt-unit with the last test commit). Under the heavy lock after run.sh.
set -u
R=/home/gijs/rang-data/outputs/20261211-gemclean-psf-mem-498
log=$R/memrep2.log; MS=$R/dev-smoke.ms
COMMON=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9 -auto-threshold 3
        -channels-out 2 -join-channels -data-column DATA -no-update-model-required -j 8 -field 3)
for rep in 1 2; do for mode in i iquv; do
  if [ $mode = iquv ]; then X=(-pol IQUV -join-polarizations -reorder); else X=(-pol I -no-reorder); fi
  out=$R/memrep/$mode-held2-$rep; mkdir -p "$out/tmp"
  "$R/target-held2/release/gemclean" -name "$out/img" "${COMMON[@]}" "${X[@]}" -memory-report -temp-dir "$out/tmp" "$MS" > "$out/gemclean.log" 2>&1; rc=$?
  ph=$(python3 - "$out/img-report.json" <<'PY'
import json, sys
ps = json.load(open(sys.argv[1]))['memory']['phases']
top = max(ps, key=lambda p: int(p['heap_peak_bytes']))
psf = max((p for p in ps if 'psf and beam' in p['label']), key=lambda p: int(p['heap_peak_bytes']))
rest = max((p for p in ps if 'psf and beam' not in p['label']), key=lambda p: int(p['heap_peak_bytes']))
print(f"psf-phase peak={psf['heap_peak_bytes']} [{psf['label']}] | other peak={rest['heap_peak_bytes']} [{rest['label']}] | run peak [{top['label']}]")
PY
)
  echo "memrep $mode-held2-$rep rc=$rc $ph" >> $log
done; done
(cd $R/wt-unit/core && CARGO_BUILD_JOBS=8 CARGO_TARGET_DIR=$R/target-unit cargo test --release --lib wgridder::tests) > $R/unit3.log 2>&1
echo "unit3 rc=$? $(grep -o 'test result: [a-z]*\. [0-9]* passed; [0-9]* failed' $R/unit3.log | head -1)" >> $log
echo DONE >> $log
