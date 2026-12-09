#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# selfcal-madflags (research/selfcal-madflags.md): copy this task's inputs into
# its own run root, so no step reads another task's directory live.
# #65's base (checked against its manifest), and from flux-gap-65 O-ws's run
# directory (run MS with its round-1 and round-2 mad flags, final images, gain
# stores), c1-R's output (gain stores, final images: the byte-identity
# reference) and the Rf and Xg images. Usage: stage.sh  (inside a 1-slot hold)
set -euo pipefail
H=$(dirname "$(realpath "$0")")
FG=$H/../flux-gap-65
R=${RUN_ROOT:-$HOME/rang-data/outputs/20261209-selfcal-madflags}
B=${BUILD:-$HOME/Build/tmp/20261209-selfcal-madflags}
SRC65=$HOME/rang-data/outputs/20261205-selfcal-caracal-65
SRCFG=$HOME/rang-data/outputs/20261207-flux-gap-65
mkdir -p "$R/runs/c1-Ows" "$R/ref/c1-R" "$R/cross"
log() { echo "$(date --iso-8601=seconds) $*"; }
if [ ! -f "$R/base.verified.json" ]; then
  log "base copy"
  [ -d "$R/base.ms" ] || cp -r "$SRC65/base.ms" "$R/base.ms"
  chmod -R u+w "$R/base.ms"
  cp "$SRC65/base.ms.manifest.json" "$R/"
  "$B/venv/bin/python" "$FG/verify_base.py" "$R/base.ms.manifest.json" "$R/base.ms" \
    "$SRC65/base.ms" > "$R/base.verify.out"
  mv "$R/base.verify.out" "$R/base.verified.json"
fi
if [ ! -f "$R/runs/c1-Ows/copied" ]; then
  log "O-ws copy"
  rsync -a "$SRCFG/runs/c1-Ows/" "$R/runs/c1-Ows/"
  chmod -R u+w "$R/runs/c1-Ows"
  touch "$R/runs/c1-Ows/copied"
fi
if [ ! -f "$R/ref/copied" ]; then
  log "c1-R, Rf, Xg copy"
  rsync -a "$SRCFG/runs/c1-R/out" "$SRCFG/runs/c1-R/measure.json" "$SRCFG/runs/c1-R/provenance.txt" "$R/ref/c1-R/"
  rsync -a "$SRCFG/cross/Rf" "$SRCFG/cross/Xg" "$R/cross/"
  touch "$R/ref/copied"
fi
log "stage done"
