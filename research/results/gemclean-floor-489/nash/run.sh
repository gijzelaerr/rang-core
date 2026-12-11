#!/bin/bash
# SPDX-License-Identifier: MIT
# issue #489 on nash, under the heavy lock (8 slots, 16 GB), nice 19, ionice -c3.
# 1. gemclean_memory, 3 runs per arm interleaved: main, main with READ_FLOOR_WORKERS=1 (throwaway
#    target), branch. 2. dev-smoke field 3 images (#464's img.sh settings), main vs branch,
#    -no-reorder Stokes I and -reorder IQUV joined, 2 interleaved runs, FITS hashed.
set -u
R=/home/gijs/rang-data/outputs/20261211-gemclean-floor-489
export CARGO_BUILD_JOBS=8 GEMCLEAN_MEMORY_KEEP=1
F=core/src/gemclean/input.rs
log=$R/run.log
# floor1 worktree: main with the floor at 1
cd "$R/wt-floor1" && sed -i 's/^const READ_FLOOR_WORKERS: usize = 4;/const READ_FLOOR_WORKERS: usize = 1;/' $F \
  && grep -q "READ_FLOOR_WORKERS: usize = 1" $F || { echo "floor1 sed failed" >> $log; echo DONE >> $log; exit 1; }
declare -A WT=([main]=$R/wt-main [floor1]=$R/wt-floor1 [branch]=$R/wt-branch)
mem() {
  arm=$1 rep=$2
  mkdir -p "$R/tmp-$arm-$rep"
  s=$(date +%s)
  (cd "${WT[$arm]}/core" && CARGO_TARGET_DIR=$R/target-$arm TMPDIR="$R/tmp-$arm-$rep" \
     cargo test --release --test gemclean_memory -- --nocapture --test-threads 1) > "$R/mem-$arm-$rep.log" 2>&1
  rc=$?
  echo "mem $arm-$rep rc=$rc wall=$(( $(date +%s)-s ))s $(grep -o 'peak heap [0-9]* bytes without -reorder, [0-9]* with' $R/mem-$arm-$rep.log | head -1)" >> $log
}
for rep in 1 2 3; do for arm in main floor1 branch; do mem $arm $rep; done; done
MS=$R/dev-smoke.ms
[ -d "$MS" ] || cp -a /home/gijs/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms "$MS"
for arm in main branch; do
  (cd "${WT[$arm]}/core" && CARGO_TARGET_DIR=$R/target-$arm cargo build --release --bin gemclean) > "$R/build-$arm.log" 2>&1 \
    || { echo "build $arm failed" >> $log; echo DONE >> $log; exit 1; }
done
COMMON=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9 -auto-threshold 3
        -channels-out 2 -join-channels -data-column DATA -no-update-model-required -j 8 -field 3)
for rep in 1 2; do
for arm in main branch; do
  for mode in i iquv; do
    if [ $mode = iquv ]; then X=(-pol IQUV -join-polarizations -reorder); else X=(-pol I -no-reorder); fi
    out=$R/img/$mode-$arm-$rep; mkdir -p "$out/tmp"
    /usr/bin/time -v -o "$out/time.txt" "$R/target-$arm/release/gemclean" -name "$out/img" "${COMMON[@]}" "${X[@]}" -temp-dir "$out/tmp" "$MS" > "$out/gemclean.log" 2>&1; rc=$?
    (cd "$out" && sha256sum img*.fits > fits.sha256)
    rd=$(python3 -c "import json;print(json.load(open('$out/img-report.json'))['seconds']['read'])" 2>/dev/null)
    wall=$(python3 -c "import json;print(json.load(open('$out/img-report.json'))['seconds']['wall'])" 2>/dev/null)
    rss=$(awk -F': ' '/Maximum resident/{print $2}' "$out/time.txt")
    ref=$R/img/$mode-main-1/fits.sha256; same=$(cmp -s "$out/fits.sha256" "$ref" && echo equal || echo DIFFER)
    echo "img $mode-$arm-$rep rc=$rc read=$rd wall=$wall rss_kB=$rss files=$(wc -l < $out/fits.sha256) vs main-1 $same" >> $log
  done
done
done
echo DONE >> $log
