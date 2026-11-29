#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# DD16 arm O, step 1: per-facet WSClean 3.7 predicts of the scored model into
# MODEL_D0..MODEL_D{N-1} of the two-correlation copy (DD4's step4_o1.sh, first
# half). With DUMP=1 each column is also saved as DIR/wsc-model-d{f}.npy (G3).
# Usage: step16_predict.sh SCRATCH DIR NDIR [DUMP]
source "$(dirname "$0")/common16.sh"
s=$1; d=$2; n=$3; dump=${4:-0}; log="$d/predict.log"; : > "$log"
for f in $(seq 0 $((n - 1))); do
  cp "$d/facet$f-model.fits" "$s/pf$f-model.fits"
  wsc "$s" "$log" -predict -name "/w/pf$f" "${grid[@]}" /w/sub.ms
  py - "$s/sub.ms" "MODEL_D$f" "$dump" "$d/wsc-model-d$f.npy" <<'PY'
import sys, numpy as np, casacore.tables as pt
t = pt.table(sys.argv[1], readonly=False, ack=False)
m = t.getcol("MODEL_DATA"); t.putcol(sys.argv[2], m); t.close()
if sys.argv[3] == "1":
    np.save(sys.argv[4], m.astype(np.complex64))
PY
done
