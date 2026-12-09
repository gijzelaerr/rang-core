#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-2: GeMClean with Xg's argv (flux-gap-65 cross-imaging, R's final-image
# argv) on the run root's copy of O-ws's run MS, from this branch's venv; only
# the interpreter, -name and the MS change, plus the arm's extra flags.
# Run inside a heavy_lock hold (16 slots: Xg's -j 16).
#   gem_arm.sh NAME [EXTRA FLAGS ...]      e.g. gem_arm.sh g13 -padding 1.3
set -euo pipefail
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-flux-gap-2}
V=${VENV:-$HOME/Build/tmp/20261209-flux-gap-2/venv}
name=$1; shift
out=$R/arms/$name; mkdir -p "$out"
mapfile -t a < "$R/ref/Xg/argv.txt"
a[0]=$V/bin/python
for i in "${!a[@]}"; do [ "${a[$i]}" = -name ] && a[$((i + 1))]=$out/image; done
ms=${a[-1]}; unset 'a[-1]'
case $ms in */c1-Ows/run.ms) ;; *) echo "unexpected MS $ms" >&2; exit 2 ;; esac
a+=("$@" "$R/ows.ms")
printf '%s\n' "${a[@]}" > "$out/argv.txt"
cat "$V/BUILD_COMMIT" > "$out/build_commit.txt"
export OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 MKL_NUM_THREADS=16 RAYON_NUM_THREADS=16
/usr/bin/time -v -o "$out/time.txt" "${a[@]}" > "$out/gemclean.log" 2>&1
echo "$name done"
