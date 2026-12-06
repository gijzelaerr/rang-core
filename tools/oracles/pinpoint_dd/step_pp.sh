#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# research/pinpoint-dd.md, WSL steps (DD16's QuartiCal 0.2.7 venv and WSClean
# 3.7 image through ../dd16/common16.sh; pinpoint's own scratch venv $PPV).
#   step_pp.sh pp ARGS...                  pp_wsl.py in pinpoint's venv
#   step_pp.sh pinpoint ARGS...            the pinpoint CLI in its venv
#   step_pp.sh route SCRATCH DIR NAME REG  the oracle's residual route (section 5b):
#       DATA - sum_f g_p,f MODEL_Df g_q,f^* on sub.ms with DIR/ig.npy and
#       DIR/../../block.npy, into sub4.ms CORRECTED_DATA as (XX, 0, 0, YY), then
#       WSClean's flat-gain facet image of it with DIR/NAME.h5 -> DIR/NAME-image-pb.fits
#   step_pp.sh copyms SCRATCH WINDIR       sub.ms (flags written) -> WINDIR/img.ms
source "$(dirname "$0")/../dd16/common16.sh"
PPV=${PPV:-$HOME/Build/tmp/20261205-pinpoint/venv}
here="$(cd "$(dirname "$0")" && pwd)"
cmd=$1; shift
case "$cmd" in
pp)
  NUMBA_NUM_THREADS=${NUMBA_NUM_THREADS:-4} "$PPV/bin/python" -I "$here/pp_wsl.py" "$@" ;;
pinpoint)
  NUMBA_NUM_THREADS=${NUMBA_NUM_THREADS:-4} "$PPV/bin/pinpoint" "$@" ;;
copyms)
  s=$1; w=$2; rm -rf "$w/img.ms"; cp -r "$s/sub.ms" "$w/img.ms"
  py - "$w/img.ms" <<'PY'
import sys, casacore.tables as pt
t = pt.table(sys.argv[1], readonly=False, ack=False)
t.removecols([c for c in t.colnames() if c.startswith("MODEL_")]); t.close()
PY
  ;;
route)
  s=$1; d=$2; name=$3; reg=$4; log="$d/$name-image.log"; : > "$log"
  py - "$s/sub.ms" "$s/sub4.ms" "$d/ig.npy" "$d/../../block.npy" "$d/route.json" <<'PY'
import sys, json, numpy as np, casacore.tables as pt
ms2, ms4, fig, fblock, out = sys.argv[1:6]
ig = np.load(fig); block = np.load(fblock)
t = pt.table(ms2, ack=False); t4 = pt.table(ms4, readonly=False, ack=False)
nrow, ndir = t.nrows(), ig.shape[3]
assert len(block) == nrow and t4.nrows() == nrow
a1 = t.getcol("ANTENNA1"); a2 = t.getcol("ANTENNA2")
step = 50000; peak = 0.0
for s0 in range(0, nrow, step):
    n = min(step, nrow - s0); b = block[s0:s0 + n]; p = a1[s0:s0 + n]; q = a2[s0:s0 + n]
    r = t.getcol("DATA", s0, n).astype(np.complex128)
    for f in range(ndir):
        m = t.getcol(f"MODEL_D{f}", s0, n)
        for k in (0, 1):
            r[..., k] -= ig[b, 0, p, f, k][:, None] * m[..., k] * np.conj(ig[b, 0, q, f, k])[:, None]
    o = np.zeros(r.shape[:2] + (4,), np.complex64)
    o[..., 0] = r[..., 0]; o[..., 3] = r[..., 1]
    t4.putcol("CORRECTED_DATA", o, s0, n); peak = max(peak, float(np.abs(r).max()))
t.close(); t4.close()
open(out, "w").write(json.dumps({"rows": int(nrow), "ndir": int(ndir), "max_abs_residual": peak}))
PY
  cp "$d/$name.h5" "$s/$name.h5"; cp "$reg" "$s/facets.reg"
  wsc "$s" "$log" -name "/w/$name" "${grid[@]}" -facet-regions /w/facets.reg \
    -apply-facet-solutions "/w/$name.h5" amplitude000,phase000 \
    -weight natural -niter 0 -feather-size 0 -no-update-model-required -data-column CORRECTED_DATA /w/sub4.ms
  cp "$s/$name-image-pb.fits" "$d/$name-image-pb.fits"
  rm -f "$s/$name"-*.fits ;;
*)
  echo "unknown step $cmd" >&2; exit 2 ;;
esac
