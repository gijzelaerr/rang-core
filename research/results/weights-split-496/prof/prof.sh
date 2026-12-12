#!/bin/bash
# weights-split-496 profile: build a timers-only gemclean for an arm, run dev-img-3k -niter 0.
# $1 arm label (worktree ~/Worktrees/rang/weights-split-496-$1, patch $R/$1-prof.patch), $2 run label
set -uo pipefail
R=$HOME/rang-data/outputs/20261211-weights-split-496
LOCK=(python3 "$HOME/Github/rang/tools/heavy_lock.py" run)
NICE=(nice -n 19 ionice -c3)
arm=$1; run=$2
W=$HOME/Worktrees/rang/weights-split-496-$arm
mkdir -p "$R/bin" "$R/prof"
if [ ! -e "$R/bin/$arm-prof" ]; then
  (cd "$W" && git checkout -q -- . && git apply "$R/$arm-prof.patch" && cd core && \
   CARGO_TARGET_DIR="$R/target-prof" "${LOCK[@]}" --slots 8 --mem 16 -- "${NICE[@]}" cargo build --release --bin gemclean -j 8 2>&1 | tail -2)
  cp "$R/target-prof/release/gemclean" "$R/bin/$arm-prof"
  (cd "$W" && git checkout -q -- .)
fi
d=$R/prof/$run; mkdir "$d" || exit 1
s=$(date +%s.%N)
"${LOCK[@]}" --slots 8 --mem 24 -- "${NICE[@]}" "$R/bin/$arm-prof" -name "$d/img" -size 3072 3072 -scale 3asec -weight briggs -0.3 -niter 0 \
  -channels-out 8 -join-channels -data-column CORRECTED_DATA -no-update-model-required -j 8 -field 3 \
  "$HOME/rang-data/dev-fixtures/dev-img-3k/dev-img-3k.ms" > "$d/out.txt" 2>&1
echo "rc $? $(python3 -c "print(round($(date +%s.%N)-$s,1))") s"
grep -E "PROF|s weights|wall|rror" "$d/out.txt"
