#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# flux-gap-65-repeat (research/flux-gap-65-repeat.md section 3): copy this
# task's inputs into its own run root, so no step reads another task's
# directory live: #65's base (writable, checked against its manifest), and the
# reference images of section 6 (flux-gap-65's O-ws final MFS images,
# flux-gap-2's g13 final MFS images). Usage: stage.sh  (inside a 1-slot hold)
set -euo pipefail
H=$(dirname "$(realpath "$0")")
FG=$H/../flux-gap-65
R=${RUN_ROOT:?RUN_ROOT}
B=${BUILD:?BUILD}
SRC65=$HOME/rang-data/outputs/20261205-selfcal-caracal-65
SRCFG=$HOME/rang-data/outputs/20261207-flux-gap-65
SRC2=$HOME/rang-data/outputs/20261209-flux-gap-2
log() { echo "$(date --iso-8601=seconds) $*"; }
mkdir -p "$R/ref/Ows65" "$R/ref/g13"
if [ ! -f "$R/base.verified.json" ]; then
  log "base copy"
  [ -d "$R/base.ms" ] || cp -r "$SRC65/base.ms" "$R/base.ms"
  chmod -R u+w "$R/base.ms"
  cp "$SRC65/base.ms.manifest.json" "$R/"
  "$B/venv/bin/python" "$FG/verify_base.py" "$R/base.ms.manifest.json" "$R/base.ms" \
    "$SRC65/base.ms" > "$R/base.verify.out"
  mv "$R/base.verify.out" "$R/base.verified.json"
fi
if [ ! -f "$R/ref/copied" ]; then
  log "reference images"
  for k in image residual model; do
    cp "$SRCFG/runs/c1-Ows/out/img-3-MFS-$k.fits" "$R/ref/Ows65/img-3-MFS-$k.fits"
    cp "$SRC2/arms/g13/image-MFS-$k.fits" "$R/ref/g13/image-MFS-$k.fits"
  done
  chmod -R u+w "$R/ref"
  sha256sum "$R"/ref/*/*.fits > "$R/ref/sha256.txt"
  touch "$R/ref/copied"
fi
log "stage done"
