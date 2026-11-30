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
  sed -e 's/size: \[3072, 3072\]/size: [512, 512]/' "$T/research/results/selfcal-strategy/arm-$a.yaml" > "$S/$a/cfg.yaml"
  (cd "$S/$a" && "$B/venv-run/bin/rang-core" run cfg.yaml cut.ms > run.out 2>&1)
done
cd "$T"
"$B/venv-run/bin/python" research/results/selfcal-strategy/score.py sources "$S/A0/cut.ms.rang-run/selfcal/ILTJ153010/final" "$S/sources.json"
"$B/venv-run/bin/python" research/results/selfcal-strategy/score.py score "$S" "$S/score.json"
