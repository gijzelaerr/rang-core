#!/bin/bash
# SPDX-License-Identifier: MIT
# issue #498 on nash, under the heavy lock (8 slots, 16 GB), nice 19, ionice -c3.
# Arms: main (origin/main 88b2b688), branch (PSF_GRIDS_HELD = 1), held2 (throwaway: the branch with 2).
# 1. the held-planes unit test (release); 2. gemclean_memory, 3 interleaved runs, main and branch;
# 3. dev-smoke field 3 (#464's settings), -no-reorder Stokes I and -reorder IQUV joined, 2 interleaved
#    runs of main, branch, held2, FITS hashed against main-1, peak RSS and wall; 4. -memory-report,
#    2 interleaved runs of main and branch, both modes, the phases' peak heap.
set -u
R=/home/gijs/rang-data/outputs/20261211-gemclean-psf-mem-498
export CARGO_BUILD_JOBS=8 GEMCLEAN_MEMORY_KEEP=1
log=$R/run.log
declare -A WT=([main]=$R/wt-main [branch]=$R/wt-branch [held2]=$R/wt-held2)
F=core/src/gemclean/measure.rs
cd "$R/wt-held2" && sed -i 's/^pub const PSF_GRIDS_HELD: usize = 1;/pub const PSF_GRIDS_HELD: usize = 2;/' $F \
  && grep -q "PSF_GRIDS_HELD: usize = 2" $F || { echo "held2 sed failed" >> $log; echo DONE >> $log; exit 1; }
for arm in main branch held2; do
  (cd "${WT[$arm]}/core" && CARGO_TARGET_DIR=$R/target-$arm cargo build --release --bin gemclean) > "$R/build-$arm.log" 2>&1 \
    || { echo "build $arm failed" >> $log; echo DONE >> $log; exit 1; }
done
(cd "$R/wt-branch/core" && CARGO_TARGET_DIR=$R/target-branch cargo test --release --lib held_planes_keep_the_bits_of_the_group) > "$R/unit.log" 2>&1
echo "unit rc=$? $(grep -o 'test result: [a-z]*\. [0-9]* passed' $R/unit.log | head -1)" >> $log
mem() {
  arm=$1 rep=$2
  mkdir -p "$R/tmp-$arm-$rep"
  s=$(date +%s)
  (cd "${WT[$arm]}/core" && CARGO_TARGET_DIR=$R/target-$arm TMPDIR="$R/tmp-$arm-$rep" \
     cargo test --release --test gemclean_memory -- --nocapture --test-threads 1) > "$R/mem-$arm-$rep.log" 2>&1
  rc=$?
  echo "mem $arm-$rep rc=$rc wall=$(( $(date +%s)-s ))s $(grep -o 'test result: [a-z]*\. [0-9]* passed' $R/mem-$arm-$rep.log | head -1) $(grep -o 'peak heap [0-9]* bytes without -reorder, [0-9]* with' $R/mem-$arm-$rep.log | head -1)" >> $log
}
for rep in 1 2 3; do for arm in main branch; do mem $arm $rep; done; done
MS=$R/dev-smoke.ms
COMMON=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9 -auto-threshold 3
        -channels-out 2 -join-channels -data-column DATA -no-update-model-required -j 8 -field 3)
for rep in 1 2; do
for arm in main branch held2; do
  for mode in i iquv; do
    if [ $mode = iquv ]; then X=(-pol IQUV -join-polarizations -reorder); else X=(-pol I -no-reorder); fi
    out=$R/img/$mode-$arm-$rep; mkdir -p "$out/tmp"
    /usr/bin/time -v -o "$out/time.txt" "$R/target-$arm/release/gemclean" -name "$out/img" "${COMMON[@]}" "${X[@]}" -temp-dir "$out/tmp" "$MS" > "$out/gemclean.log" 2>&1; rc=$?
    (cd "$out" && sha256sum img*.fits > fits.sha256)
    s=$(python3 -c "import json;s=json.load(open('$out/img-report.json'))['seconds'];print('psf=%.2f wall=%.2f' % (s['psf_and_beams'], s['wall']))" 2>/dev/null)
    rss=$(awk -F': ' '/Maximum resident/{print $2}' "$out/time.txt")
    ref=$R/img/$mode-main-1/fits.sha256; same=$(cmp -s "$out/fits.sha256" "$ref" && echo equal || echo DIFFER)
    echo "img $mode-$arm-$rep rc=$rc $s rss_kB=$rss files=$(wc -l < $out/fits.sha256) vs main-1 $same" >> $log
  done
done
done
for rep in 1 2; do
for arm in main branch; do
  for mode in i iquv; do
    if [ $mode = iquv ]; then X=(-pol IQUV -join-polarizations -reorder); else X=(-pol I -no-reorder); fi
    out=$R/memrep/$mode-$arm-$rep; mkdir -p "$out/tmp"
    "$R/target-$arm/release/gemclean" -name "$out/img" "${COMMON[@]}" "${X[@]}" -memory-report -temp-dir "$out/tmp" "$MS" > "$out/gemclean.log" 2>&1; rc=$?
    ph=$(python3 - "$out/img-report.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
ps = r['memory']['phases']
top = max(ps, key=lambda p: int(p['heap_peak_bytes']))
psf = max((p for p in ps if 'psf and beam' in p['label']), key=lambda p: int(p['heap_peak_bytes']))
rest = max((p for p in ps if 'psf and beam' not in p['label']), key=lambda p: int(p['heap_peak_bytes']))
print(f"psf-phase peak={psf['heap_peak_bytes']} [{psf['label']}] | other peak={rest['heap_peak_bytes']} [{rest['label']}] | run peak [{top['label']}]")
PY
)
    echo "memrep $mode-$arm-$rep rc=$rc $ph" >> $log
  done
done
done
echo DONE >> $log
