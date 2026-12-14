#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# caracal-compare-430: the shaping of a selfcal-only row's cut (native-oracles.md 8),
# the script k.sh runs before phase C. Usage: fixms.sh CORR_MS TARGET DATAID
#   1. fixms.py: FIELD and SOURCE keep only TARGET, renumbered to 0;
#   2. CORR_MS's summary JSON with CARACal's own msutils image (what transform__2 writes);
#   3. msdir/DATAID.ms -> CORR_MS and its summary, since obsconf reads getdata's MS.
set -euo pipefail
source "$(dirname "$(realpath "$0")")/common.sh"
ms=$(realpath "$1"); target=$2; id=$3; d=$(dirname "$ms")
"$PY" "$H/fixms.py" "$ms" "$target"
img=$(ls "$CARACAL_IMAGES"/stimela_msutils_*.sif | sort -V | tail -1)
apptainer exec --containall --env HOME=/tmp --pwd /tmp --bind "$d:$d" "$img" python3 -c \
  "from MSUtils import msutils; msutils.summary('$ms', outfile='${ms%.ms}-summary.json', display=False)"
ln -sfn "$(basename "$ms")" "$d/$id.ms"
cp "${ms%.ms}-summary.json" "$d/$id-summary.json"
echo "shaped $ms (summary: $img)"
