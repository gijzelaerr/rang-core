#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# TS-P1 protocol 3 oracle input (research/ts-p1.md 16.2): an ext4 copy of a
# TS-P1 simulation with FLAG_ROW folded into FLAG, FLAG[r, :, :] |= FLAG_ROW[r]
# (FLAG_ROW itself unchanged), so that WSClean 3.7, which reads only FLAG,
# sees the rows the MS definition removes. Written by python-casacore inside
# rang-o-casa:6.7.6.14, no network, never by rang code. With `unit`,
# WEIGHT_SPECTRUM := 1 in every cell as well (arm U: the unit weights of
# `rang-core lightcurve`'s default, as tools/oracles/ts-p3/unit_copy.sh).
#
#   bash fold_flagrow.sh SRC_MS EXT4_DIR [unit]
#
# Prints and writes EXT4_DIR/fold.txt: copy seconds, the number of
# (row, channel, correlation) FLAG entries newly set ("folded_entries"), the
# FLAG_ROW row count and the fold seconds.
set -euo pipefail
src=$1; out=$(realpath -m "$2"); mode=${3:-ms}
mkdir -p "$out"
name=$(basename "$src")
start=$(date +%s)
cp -r "$src" "$out/$name"
echo "copy_s $(( $(date +%s) - start ))" > "$out/fold.txt"
cat > "$out/fold.py" <<'PY'
import sys, time
import numpy as np
from casacore.tables import table
t0 = time.time()
t = table(sys.argv[1], readonly=False, ack=False)
n = t.nrows()
step = 20000
new = rows = 0
for s in range(0, n, step):
    k = min(step, n - s)
    fr = t.getcol("FLAG_ROW", s, k).astype(bool)
    if fr.any():
        f = t.getcol("FLAG", s, k)
        new += int(np.count_nonzero(~f[fr]))
        rows += int(fr.sum())
        f[fr] = True
        t.putcol("FLAG", f, s, k)
    if sys.argv[2] == "unit":
        ws = t.getcol("WEIGHT_SPECTRUM", s, k)
        t.putcol("WEIGHT_SPECTRUM", np.ones_like(ws), s, k)
t.close()
print("folded_entries", new)
print("flag_row_rows", rows)
print("fold_s", time.time() - t0)
PY
docker run --rm --user "$(id -u):$(id -g)" --network none --tmpfs /tmp -e HOME=/tmp \
  -v "$out:$out" -w "$out" rang-o-casa:6.7.6.14 \
  python3 -I "$out/fold.py" "$out/$name" "$mode" >> "$out/fold.txt" 2>&1
cat "$out/fold.txt"
