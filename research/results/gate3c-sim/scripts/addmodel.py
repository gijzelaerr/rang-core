# SPDX-License-Identifier: MIT
"""DATA += MODEL_DATA in chunks (research/gate3c-attrib.md section 11: the sky
MS S is the noise twin N plus the predicted truth). Runs in the 3c SIF's
python-casacore. Also checks DATA - MODEL_DATA equals the twin's DATA.

    python3 addmodel.py S.ms N.ms
"""

import sys

import casacore.tables as T
import numpy as np

s = T.table(sys.argv[1], readonly=False, ack=False)
n = T.table(sys.argv[2], ack=False)
assert s.nrows() == n.nrows()
step, maxdiff, maxmod = 100_000, 0.0, 0.0
for r in range(0, s.nrows(), step):
    k = min(step, s.nrows() - r)
    d, m = s.getcol("DATA", r, k), s.getcol("MODEL_DATA", r, k)
    nd = n.getcol("DATA", r, k)
    maxdiff = max(maxdiff, float(np.abs(d - nd).max()))
    maxmod = max(maxmod, float(np.abs(m).max()))
    s.putcol("DATA", d + m, r, k)
s.close()
print(f"rows {n.nrows()} pre-add |S-N| max {maxdiff:.3e} |MODEL| max {maxmod:.3e}")
