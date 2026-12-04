#!/bin/bash
# SPDX-License-Identifier: MIT
# calwt-48 (#48), research/calwt-48.md section 5 on glacier (Git Bash): arms A, U,
# Wf, Wt on copies of the LUNO cut, shards with done-markers.
#   bash c48_luno.sh
set -euo pipefail
WT=/c/Users/gijsm/Worktrees/rang/calwt-48
PY=$WT/.venv/Scripts/python.exe
S=$WT/research/results/calwt-48
R=/d/rang/tmp/20261204-calwt-48/L
LOCK="/c/Users/gijsm/Github/rang/.venv/Scripts/python.exe /c/Users/gijsm/Github/rang/tools/heavy_lock.py run"
export RAYON_NUM_THREADS=4
mkdir -p "$R/cfg" "$R/logs"
log() { echo "$(date -Is) $*" >> "$R/logs/driver.log"; }
shard() { [ -e "$R/done.$1" ]; }
mark() { touch "$R/done.$1"; log "$1 done"; }

if ! shard cfg; then
  cp "$S/luno-A.yaml" "$R/cfg/A.yaml"
  sed 's/^  weights: as_is$/  weights: uniform/' "$S/luno-A.yaml" > "$R/cfg/U.yaml"
  sed 's/^  write_weights: false$/  write_weights: true/' "$R/cfg/U.yaml" > "$R/cfg/Wf.yaml"
  sed 's/^  calwt: false$/  calwt: true/' "$R/cfg/Wf.yaml" > "$R/cfg/Wt.yaml"
  grep -q '^  weights: uniform$' "$R/cfg/U.yaml"
  grep -q '^  write_weights: true$' "$R/cfg/Wf.yaml"
  grep -q '^  calwt: true$' "$R/cfg/Wt.yaml"
  sha256sum "$R/cfg/"*.yaml > "$R/done.cfg"
fi
for arm in A U Wf; do
  if ! shard copy-$arm; then
    rm -rf "$R/$arm.ms" "$R/$arm.ms.flagversions" "$R/$arm.ms.rang-run"
    cp -r "$R/luno-cut.ms" "$R/$arm.ms"
    mark copy-$arm
  fi
  if ! shard run-$arm; then
    log "run-$arm start"
    ( time $LOCK --slots 4 --mem 14 -- "$PY" -m rang.core_cli run "$R/cfg/$arm.yaml" "$R/$arm.ms" ) \
      > "$R/logs/run-$arm.log" 2>&1
    cp -r "$R/$arm.ms.rang-run/apply" "$R/apply-$arm"
    mark run-$arm
  fi
done
