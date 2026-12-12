#!/bin/bash
# model-write-481 (#481): `rang-core selfcal` alone on a prepared dev-smoke
# state (flag, calibrate, apply, image run once by tools/dev_bench.py --keep
# with selfcal.write_model=true), main and branch interleaved. A run
# directory belongs to its MS path, so every run is at the prepared path:
# the pristine state is copied there, selfcal runs, and the result is moved
# aside. The arms are two commits of one worktree with one extension build
# (the diff is Python only). The moved copies are left for the caller.
# Usage: selfcal_alone.sh <run root> <main commit> <branch commit> <runs> [output name]
set -eu
RUN=$1 MAIN=$2 BRANCH=$3 N=$4
WT=$RUN/wt PREP=$RUN/prep OUT=$RUN/${5:-alone2} KEEP=$RUN/pristine
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8
mkdir -p "$OUT"
if [ ! -d "$KEEP" ]; then
  mkdir "$KEEP"
  mv "$PREP/dev-smoke.ms" "$PREP/dev-smoke.ms.flagversions" "$PREP/run" "$KEEP/"
fi
for i in $(seq 1 "$N"); do
  for arm in main branch; do
    commit=$MAIN; [ "$arm" = branch ] && commit=$BRANCH
    git -C "$WT" checkout -q --detach "$commit"
    d=$OUT/$i-$arm
    mkdir "$d"
    cp -a "$KEEP/dev-smoke.ms" "$KEEP/dev-smoke.ms.flagversions" "$KEEP/run" "$PREP/"
    /usr/bin/time -v -o "$d/selfcal.time" "$WT/.venv/bin/rang-core" selfcal \
      "$PREP/dev-smoke.yaml" "$PREP/dev-smoke.ms" --run-dir "$PREP/run" > "$d/selfcal.log" 2>&1
    mv "$PREP/dev-smoke.ms" "$PREP/dev-smoke.ms.flagversions" "$PREP/run" "$d/"
    "$WT/.venv/bin/python" "$RUN/collect.py" "$d" "$arm" "$commit" >> "$OUT/results.jsonl"
  done
done
