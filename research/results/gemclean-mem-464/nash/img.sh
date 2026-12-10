#!/bin/bash
# SPDX-License-Identifier: MIT
# issue #464: dev-smoke field 3 images, main (head 564d0cc0) vs fix, FITS hashed; IQUV joined -reorder
# (reorder-par's ARGS) and Stokes I -no-reorder (read_ms in memory). Run under the heavy lock.
set -u
R=$HOME/rang-data/outputs/20261210-gemclean-mem-464
MS=$R/dev-smoke.ms
[ -d "$MS" ] || cp -a "$HOME/rang-data/dev-fixtures/dev-smoke/dev-smoke.ms" "$MS"
# fix binary: wt2 at head + patch, own target
cd "$R/wt2" && git checkout -q -- . && git apply "$R/fix.patch" || exit 1
(cd "$R/wt2/core" && CARGO_TARGET_DIR=$R/target3 CARGO_BUILD_JOBS=8 cargo build --release --bin gemclean) > "$R/build-fix.log" 2>&1 || { echo "build failed" >> $R/img.log; exit 1; }
git -C "$R/wt2" checkout -q -- .
declare -A BIN=([main]=$R/target/release/gemclean [fix]=$R/target3/release/gemclean)
COMMON=(-size 1536 1536 -scale 6asec -weight briggs -0.3 -niter 2000 -mgain 0.9 -auto-threshold 3
        -channels-out 2 -join-channels -data-column DATA -no-update-model-required -j 8 -field 3)
for rep in 1 2; do
for arm in main fix; do
  for mode in iquv i; do
    if [ $mode = iquv ]; then X=(-pol IQUV -join-polarizations -reorder); else X=(-pol I -no-reorder); fi
    out=$R/img/$mode-$arm-$rep; mkdir -p "$out/tmp"
    /usr/bin/time -v -o "$out/time.txt" "${BIN[$arm]}" -name "$out/img" "${COMMON[@]}" "${X[@]}" -temp-dir "$out/tmp" "$MS" > "$out/gemclean.log" 2>&1; rc=$?
    (cd "$out" && sha256sum img*.fits > fits.sha256)
    rd=$(python3 -c "import json;print(json.load(open('$out/img-report.json'))['seconds']['read'])" 2>/dev/null)
    wall=$(python3 -c "import json;print(json.load(open('$out/img-report.json'))['seconds']['wall'])" 2>/dev/null)
    rss=$(awk -F': ' '/Maximum resident/{print $2}' "$out/time.txt")
    ref=$R/img/$mode-main-1/fits.sha256; same=$(cmp -s "$out/fits.sha256" "$ref" && echo equal || echo DIFFER)
    echo "$mode-$arm-$rep rc=$rc read=$rd wall=$wall rss_kB=$rss files=$(wc -l < $out/fits.sha256) vs main-1 $same" >> $R/img.log
  done
done
done
echo DONE >> $R/img.log
