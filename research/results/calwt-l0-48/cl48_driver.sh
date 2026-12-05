#!/bin/bash
# SPDX-License-Identifier: MIT
# calwt-l0-48 (#48), research/calwt-l0-48.md: one block's arms A then W on nash,
# shards with done-markers (rerun to resume).
#   bash cl48_driver.sh e2n
#   bash cl48_driver.sh uhf
set -euo pipefail
BLOCK=$1
WT=$HOME/Worktrees/rang/calwt-l0-48
PY=$WT/.venv/bin/python
S=$WT/research/results/calwt-l0-48
ROOT=$HOME/rang-data/outputs/20261205-calwt-l0-48
R=$ROOT/$BLOCK
source "$HOME/.rang-env.sh"
LOCK="python3 $HOME/Github/rang/tools/heavy_lock.py run"
NICE="nice -n 19 ionice -c3"
THREADS=8
mkdir -p "$R/logs" "$R/cfg" "$R/score" "$R/state" "$R/img"
log() { echo "$(date -Is) $*" >> "$R/logs/driver.log"; }
shard() { [ -e "$R/done.$1" ]; }
mark() { touch "$R/done.$1"; log "$1 done"; }
timed() { # name slots mem cmd...
  local name=$1 slots=$2 mem=$3; shift 3
  log "$name start"
  $LOCK --slots "$slots" --mem "$mem" -- $NICE /usr/bin/time -v -o "$R/logs/$name.time" "$@" \
    > "$R/logs/$name.log" 2>&1
}

case $BLOCK in
  e2n)
    SRC=$HOME/rang-data/outputs/e2n-20261116
    MS=$R/e2n.ms
    FLAGVER=rang_calibrate_20261117T022650Z
    FIELDS=(ASKAPJ1745 J1744-5144)
    TARGET=ASKAPJ1745
    SCALE=3asec
    ;;
  uhf)
    D=$HOME/rang-data/outputs/uhf-gate-20261126/D
    MS=$R/uhf.ms
    FLAGVER=""  # the cut is built with D's rang_calibrate_20261127T170456Z flags
    FIELDS=(ILTJ153010 J1609+2641)
    TARGET=ILTJ153010
    SCALE=4asec
    ;;
  *) echo "block e2n or uhf"; exit 2 ;;
esac

# --- input -----------------------------------------------------------------
if ! shard input; then
  if [ "$BLOCK" = e2n ]; then
    rm -rf "$MS" "$MS.flagversions"
    timed copy 1 2 cp -a "$SRC/e2n.ms" "$SRC/e2n.ms.flagversions" "$R/"
  else
    rm -rf "$MS"
    timed cut 2 8 "$PY" -I "$S/cl48_uhfcut.py" "$D/1752418159.ms" "$MS" "$R/state/cut-manifest.json"
  fi
  mark input
fi
restore() { # name
  # E2N: the flag stage's output of the E2-N run. UHF: the cut's FLAG as built,
  # saved as flag version cl48_start by restore0.
  timed "$1" 1 4 "$PY" "$WT/research/results/dl0-profile/scripts/dl0_restore.py" "$MS"     "${FLAGVER:-cl48_start}" "$R/state/$1.json"
}
if ! shard restore0; then
  if [ "$BLOCK" = e2n ]; then
    restore restore0
  else
    timed backup0 1 4 "$PY" -c "from rang import core_writeback as w; print(w.backup_flags('$MS', 'cl48_start'))"
  fi
  mark restore0
fi
if ! shard state0; then
  timed state0 1 4 "$PY" -I "$S/cl48_state.py" "$MS" "$R/state/state0.json" \
    DATA FLAG WEIGHT SIGMA WEIGHT_SPECTRUM
  mark state0
fi
if ! shard cfg; then
  if [ "$BLOCK" = e2n ]; then
    cp "$WT/research/results/e2n-scripts/e2n.yaml" \
       "$WT/research/results/e2n-scripts/mk_rfi_flagging_calibrator_fields_firstpass.yaml" "$R/cfg/"
    mv "$R/cfg/e2n.yaml" "$R/cfg/A.yaml"
    sed -i 's/^  stages: \[flag, calibrate, apply, image, selfcal\]$/  stages: [calibrate, apply]/' "$R/cfg/A.yaml"
  else
    cp "$D/cfg/uhf-dev.yaml" "$D/cfg/firstpass_UHF.yaml" "$R/cfg/"
    mv "$R/cfg/uhf-dev.yaml" "$R/cfg/A.yaml"
    sed -i 's/^  stages: \[flag, calibrate, apply, image, selfcal\]$/  stages: [calibrate, apply]/' "$R/cfg/A.yaml"
  fi
  grep -q '^  stages: \[calibrate, apply\]$' "$R/cfg/A.yaml"
  grep -q '^  weights: uniform$' "$R/cfg/A.yaml"
  grep -q '^  calwt: false$' "$R/cfg/A.yaml"
  ! grep -q 'write_weights' "$R/cfg/A.yaml"
  sed 's/^  weights: uniform$/  weights: uniform\n  write_weights: true/' "$R/cfg/A.yaml" > "$R/cfg/W.yaml"
  grep -q '^  write_weights: true$' "$R/cfg/W.yaml"
  "$PY" -m rang.core_cli config check "$R/cfg/A.yaml" > "$R/logs/check-A.log" 2>&1
  "$PY" -m rang.core_cli config check "$R/cfg/W.yaml" > "$R/logs/check-W.log" 2>&1
  (cd "$R/cfg" && sha256sum ./*) > "$R/done.cfg"
fi
# Target field id for gemclean.
FID=$("$PY" -c "
from rang import core_ms
with core_ms.open_table('$MS/FIELD') as t:
    names = [str(n) for n in t.getcol('NAME')]
print(names.index('$TARGET'))")

image() { # arm
  for w in nat b05; do
    if [ $w = nat ]; then WARGS=(-weight natural); else WARGS=(-weight briggs -0.5); fi
    timed "img-$1-$w" "$THREADS" 48 "$PY" -m rang.gemclean -name "$R/img/$1-$w" -size 4096 4096 \
      -scale "$SCALE" -pol V -niter 0 -data-column CORRECTED_DATA -field "$FID" \
      -no-update-model-required -j "$THREADS" "${WARGS[@]}" "$MS"
  done
}
tables() { # arm
  (cd "$MS.rang-run" && find calibrate -type f -not -name '*.json' -not -name '*.log' | sort \
    | xargs sha256sum) > "$R/state/tables-$1.sha256"
  rm -rf "$R/rang-run-$1"; cp -r "$MS.rang-run" "$R/rang-run-$1"
}

# --- arm A -----------------------------------------------------------------
if ! shard runA; then
  timed runA "$THREADS" 16 env RAYON_NUM_THREADS=$THREADS "$PY" -m rang.core_cli run "$R/cfg/A.yaml" "$MS"
  tables A
  mark runA
fi
if ! shard stateA; then
  timed stateA 1 4 "$PY" -I "$S/cl48_state.py" "$MS" "$R/state/stateA.json" \
    CORRECTED_DATA FLAG WEIGHT SIGMA WEIGHT_SPECTRUM
  mark stateA
fi
if ! shard scoreA; then
  timed scoreA 2 24 "$PY" -I "$S/cl48_score.py" "$MS" F "$R/score/A.json" --fields "${FIELDS[@]}"
  mark scoreA
fi
if ! shard imgA; then image A; mark imgA; fi

# --- back to A's starting flags, arm W ---------------------------------------
if ! shard restore1; then restore restore1; mark restore1; fi
if ! shard runW; then
  # A1: the changed data section makes run refuse the finished stages; force them.
  timed runW "$THREADS" 16 env RAYON_NUM_THREADS=$THREADS "$PY" -m rang.core_cli run --force all "$R/cfg/W.yaml" "$MS"
  tables W
  mark runW
fi
if ! shard stateW; then
  timed stateW 1 4 "$PY" -I "$S/cl48_state.py" "$MS" "$R/state/stateW.json" \
    DATA CORRECTED_DATA FLAG WEIGHT SIGMA WEIGHT_SPECTRUM
  mark stateW
fi
if ! shard scoreW; then
  timed scoreW 2 24 "$PY" -I "$S/cl48_score.py" "$MS" W "$R/score/W.json" --fields "${FIELDS[@]}"
  mark scoreW
fi
if ! shard imgW; then image W; mark imgW; fi
if ! shard imstats; then
  "$PY" -I "$S/cl48_imstats.py" "$R/score/img.json" "$R"/img/*-dirty.fits > "$R/logs/imstats.log" 2>&1
  mark imstats
fi
log "all done"
