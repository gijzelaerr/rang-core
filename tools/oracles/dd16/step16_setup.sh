#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# DD16 set-up (sections 3-5): a copy of the real subset on WSL's ext4 with
# snelkat's FLAG (received flags, the 145 bad baselines and H) written in,
# MODEL_D0..MODEL_D{N-1} for QuartiCal, and DD4 A5's matched four-correlation
# copy sub4.ms with CORRECTED_DATA; gate G2 (flags) checked on both copies.
# Usage: step16_setup.sh SUBMS SCRATCH NDIR FLAG_NPY OUT_JSON
source "$(dirname "$0")/common16.sh"
sub=$1; s=$2; n=$3; fnpy=$4; out=$5
if [ -e "$s" ]; then echo "$s exists" >&2; exit 1; fi
mkdir -p "$s"; cp -r "$sub" "$s/sub.ms"
py - "$s/sub.ms" "$fnpy" "$n" <<'PY'
import sys, numpy as np, casacore.tables as pt
ms, fnpy, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
f = np.load(fnpy)
t = pt.table(ms, readonly=False, ack=False)
assert t.getcol("FLAG").shape == f.shape, (t.getcol("FLAG").shape, f.shape)
t.putcol("FLAG", f)
for name in [f"MODEL_D{d}" for d in range(n)]:
    desc = t.getcoldesc("DATA"); desc["name"] = name
    dm = t.getdminfo("DATA"); dm["NAME"] = "Tiled" + name; dm["COLUMNS"] = [name]
    dm["SPEC"].pop("HYPERCUBES", None)
    t.addcols(pt.maketabdesc([pt.makecoldesc(name, desc)]), dm)
t.close()
PY
cp -r "$s/sub.ms" "$s/sub4.ms"
py "$(dirname "$0")/../dd4/to_four_corr.py" "$s/sub4.ms" --matched
py - "$s/sub4.ms" CORRECTED_DATA <<'PY'
import sys, casacore.tables as pt
t = pt.table(sys.argv[1], readonly=False, ack=False)
# the copy's two-correlation model columns (amendment A1): WSClean makes its own
t.removecols([c for c in t.colnames() if c.startswith("MODEL_")])
desc = t.getcoldesc("DATA"); desc["name"] = sys.argv[2]
dm = t.getdminfo("DATA"); dm["NAME"] = "Tiled" + sys.argv[2]; dm["COLUMNS"] = [sys.argv[2]]
dm["SPEC"].pop("HYPERCUBES", None)
t.addcols(pt.maketabdesc([pt.makecoldesc(sys.argv[2], desc)]), dm)
t.close()
PY
py - "$s/sub.ms" "$s/sub4.ms" "$fnpy" "$out" <<'PY'
import sys, json, numpy as np, casacore.tables as pt
f = np.load(sys.argv[3])
t2 = pt.table(sys.argv[1], ack=False); f2 = t2.getcol("FLAG"); fr = t2.getcol("FLAG_ROW")
t4 = pt.table(sys.argv[2], ack=False); f4 = t4.getcol("FLAG")
either = f[..., 0] | f[..., 1] | fr[:, None]
rec = {"two_corr_equal": bool(np.array_equal(f2, f)),
       "matched_xx_equal": bool(np.array_equal(f4[..., 0], either)),
       "matched_yy_equal": bool(np.array_equal(f4[..., 3], either)),
       "flagged_share_two_corr": float(f2.mean()), "rows": int(f2.shape[0])}
rec["pass"] = rec["two_corr_equal"] and rec["matched_xx_equal"] and rec["matched_yy_equal"]
open(sys.argv[4], "w").write(json.dumps(rec, indent=1))
print(json.dumps(rec))
PY
docker run --rm --entrypoint "" "$image" cat /wsclean-commit.txt > "$s/wsclean-commit.txt"
"$venv/bin/python" -c "import quartical; print(quartical.__version__)" > "$s/quartical-version.txt" 2>&1 || true
