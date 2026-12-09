#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# cal-kernel-fast (research/cal-kernel-fast.md, #414): one arm on nash.
# Builds the arm's venv from WORKTREE (unless built), then dev-smoke and
# dev-cal through tools/dev_bench.py (8 threads; the branch arm with
# --expect against the base arm), then one selfcal round of #65's arm R on
# its cut under profile.py's timers (16 threads), with the SHA-256 of every
# selfcal output and of the applied MS. Every job is a shared heavy_lock
# hold, nice 19, ionice -c3.
# Usage: measure.sh WORKTREE TAG [BASE_TAG]
set -uo pipefail
wt=$1; tag=$2; base=${3:-}
R=$HOME/rang-data/outputs/20261209-cal-kernel-fast
H=$(dirname "$(realpath "$0")")
L="python3 $HOME/Github/rang/tools/heavy_lock.py run"
N="nice -n 19 ionice -c3"
V=$R/venv-$tag
log() { echo "$(date --iso-8601=seconds) $*" >> "$R/chain-$tag.log"; }
for _ in $(seq 240); do  # a build already running for this tag: wait up to 2 h
  [ -f "$V/BUILD_COMMIT" ] || ! pgrep -f "[b]uild.sh $wt $V" > /dev/null && break
  sleep 30
done
if [ ! -f "$V/BUILD_COMMIT" ]; then
  log build start
  $L --slots 8 --mem 16 -- $N bash "$wt/research/results/sd-parallel/build.sh" "$wt" "$V" > "$R/build-$tag.log" 2>&1
  log build rc=$?
fi
for fx in dev-smoke dev-cal; do
  out=$R/$fx-$tag
  [ -f "$out/bench.json" ] && continue
  exp=""; [ -n "$base" ] && [ -f "$R/$fx-$base/bench.json" ] && exp="--expect $R/$fx-$base/bench.json"
  log "$fx start"
  ( cd "$wt" && $L --slots 8 --mem 40 -- $N "$V/bin/python" tools/dev_bench.py "$fx" \
      --rang-core "$V/bin/rang-core" --threads 8 --out "$out" $exp ) > "$R/$fx-$tag.log" 2>&1
  log "$fx rc=$?"
done
run=$R/cut-$tag
if [ ! -f "$run/time.txt" ]; then
  log cut start
  mkdir -p "$run"
  [ -d "$run/run.ms" ] || $L --slots 1 --mem 4 -- $N "$V/bin/python" \
    "$wt/research/results/selfcal-caracal-65/prep.py" arm \
    "$HOME/rang-data/outputs/20261205-selfcal-caracal-65/base.ms" "$run/run.ms" > "$run/prep.out" 2>&1
  cp "$wt/research/results/selfcal-fastest/cut-1round.yaml" "$run/config.yaml"
  { date --iso-8601=seconds; cat "$V/BUILD_COMMIT"; uptime; } > "$run/provenance.txt"
  $L --slots 16 --mem 40 -- env RAYON_NUM_THREADS=16 OMP_NUM_THREADS=16 OPENBLAS_NUM_THREADS=16 \
    $N /usr/bin/time -v -o "$run/time.txt" \
    "$V/bin/python" "$R/profile.py" "$run/profile.json" -- \
    selfcal --run-dir "$run/run" "$run/config.yaml" "$run/run.ms" > "$run/selfcal.log" 2>&1
  log "cut rc=$?"
  uptime >> "$run/provenance.txt"
  ( cd "$run/run" && find . -type f | sort | xargs sha256sum ) > "$run/selfcal.sha"
  ( cd "$run/run.ms" && find . -type f | sort | xargs sha256sum ) > "$run/ms.sha"
  rm -rf "$run/run.ms"
fi
log done
