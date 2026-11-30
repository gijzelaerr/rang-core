#!/bin/bash
# SPDX-License-Identifier: MIT
# selfcal-strategy smoke (engineering, not a measurement): A0 and Ac on the
# first 10 minutes of each target scan of the cut, 512^2 images, then the scorer.
set -euo pipefail
B=$HOME/Build/tmp/20261130-selfcal-strategy
T=$HOME/Worktrees/rang/selfcal-strategy
S=$B/smoke
rm -rf "$S"; mkdir -p "$S"
"$B/venv-tools/bin/python" - <<'PY'
import os
from casacore import tables as ct
import numpy as np
cut = os.path.expanduser("~/rang-data/outputs/20261130-selfcal-strategy/cut/cut.ms")
out = os.path.expanduser("~/Build/tmp/20261130-selfcal-strategy/smoke/base.ms")
t = ct.table(cut, ack=False)
tm, sc = t.getcol("TIME"), t.getcol("SCAN_NUMBER")
keep = np.zeros(len(tm), bool)
for s in np.unique(sc):
    m = sc == s
    keep |= m & (tm < tm[m].min() + 600)
sel = t.selectrows(np.flatnonzero(keep))
sel.copy(out, deep=True, valuecopy=True)
print("smoke rows", int(keep.sum()))
PY
for a in A0 Ac; do
  mkdir -p "$S/$a"; cp -a "$S/base.ms" "$S/$a/cut.ms"
done
# Amendment 5: the arms' layout (DATA and CORRECTED_1GC linked to the base),
# the base's hashes before and after, and the growth of the run per arm.
"$B/venv-tools/bin/python" "$T/research/results/selfcal-strategy/share_inputs.py" link "$S/base.ms" "$S/A0/cut.ms" "$S/Ac/cut.ms"
"$B/venv-tools/bin/python" "$T/research/results/selfcal-strategy/share_inputs.py" hash "$S/base.ms" "$S/hash-before.json"
for a in A0 Ac; do du -sk "$S/$a" | cut -f1 > "$S/$a/du-before"; done
for a in A0 Ac; do
  sed -e 's/size: \[3072, 3072\]/size: [512, 512]/' "$T/research/results/selfcal-strategy/arm-$a.yaml" > "$S/$a/cfg.yaml"
  (cd "$S/$a" && "$B/venv-run/bin/rang-core" run cfg.yaml cut.ms > run.out 2>&1)
  du -sk "$S/$a" | cut -f1 > "$S/$a/du-after"
done
"$B/venv-tools/bin/python" "$T/research/results/selfcal-strategy/share_inputs.py" hash "$S/base.ms" "$S/hash-after.json"
"$B/venv-tools/bin/python" - "$S" <<'PY'
import json, sys
from pathlib import Path
s = Path(sys.argv[1])
a, b = (json.loads((s / f"hash-{k}.json").read_text()) for k in ("before", "after"))
for c in ("DATA", "CORRECTED_1GC"):
    assert a[c]["sha256"] == b[c]["sha256"], f"shared {c} changed in the smoke"
print("shared inputs unchanged")
PY
cd "$T"
"$B/venv-run/bin/python" research/results/selfcal-strategy/score.py sources "$S/A0/cut.ms.rang-run/selfcal/ILTJ153010/final" "$S/sources.json"
"$B/venv-run/bin/python" research/results/selfcal-strategy/score.py score "$S" "$S/score.json"   --d-final "$HOME/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms.rang-run/selfcal/ILTJ153010/final"   --wsclean "$HOME/rang-data/outputs/uhf-gate-20261126/D/R/ws3c/ILTJ153010-clean-MFS-image.fits"
