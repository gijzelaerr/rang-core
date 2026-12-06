#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# #65 cut runs (research/selfcal-caracal-65.md 4.2, 4.3): two rounds of R, Owg,
# Ows (QuartiCal layout L1, amendment 1), each run in its own hold; a round is
# scored after it ends and its MS copies are then removed (disk). Tier 2 by
# default (shared hold, 16 slots); TIER=1 takes exclusive holds.
# Usage: cut_chain.sh [ROUNDS]   (default 2)
set -uo pipefail
H=$(dirname "$(realpath "$0")")
R=$HOME/rang-data/outputs/20261205-selfcal-caracal-65
rounds=${1:-2}
lock() {
  if [ "${TIER:-2}" = 1 ]; then
    env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
      RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
      python3 "$HOME/Github/rang/tools/heavy_lock.py" run -- "$@"
  else
    env -u RANG_HEAVY_LOCK_HELD RANG_HEAVY_LOCK=/home/gijs/rang-data/locks/heavy \
      RANG_HEAVY_SLOTS=44 RANG_HEAVY_MEM_GB=320 \
      python3 "$HOME/Github/rang/tools/heavy_lock.py" run --slots 16 --mem 96 -- "$@"
  fi
}
for k in $(seq 1 "$rounds"); do
  for arm in R Owg Ows; do
    tag=c$k-$arm
    [ -f "$R/runs/$tag/measure.json" ] && continue
    echo "$(date --iso-8601=seconds) start $tag"
    rc=0; lock "$H/run_one.sh" "$arm" cut "$tag" L1 || rc=$?
    echo "$(date --iso-8601=seconds) end $tag rc=$rc"
    if [ "$tag" = c1-R ] && [ "$rc" = 0 ]; then
      CENSOR_S=$(python3 -c "import json;print(int(3*json.load(open('$R/runs/c1-R/measure.json'))['wall_s']))")
      export CENSOR_S
      echo "censor at $CENSOR_S s"
    fi
  done
  rc=0; lock nice -n 19 ionice -c3 "$H/score_all.sh" "cut$k" cut "c$k-R" "c$k-Owg" "c$k-Ows" || rc=$?
  echo "$(date --iso-8601=seconds) scored round $k rc=$rc"
  if [ "$k" = 1 ]; then  # amendment 1: Q1's planted-phase check on the cut
    rc=0; lock nice -n 19 ionice -c3 "$H/score_all.sh" cut1-plant cut c1-R c1-Owg \
      -- --plant-phase 10 --plant-flux 1.05 || rc=$?
    echo "$(date --iso-8601=seconds) planted check rc=$rc"
    rm -rf "$R/score/cut1-plant/score.ms"
  fi
  for arm in R Owg Ows; do
    d=$R/runs/c$k-$arm
    [ -d "$d/run.ms" ] && chmod -R u+w "$d/run.ms" && rm -rf "$d/run.ms"
  done
  rm -rf "$R/score/cut$k/score.ms"
done
echo "$(date --iso-8601=seconds) cut chain done"
