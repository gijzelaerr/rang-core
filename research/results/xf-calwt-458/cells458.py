#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #458, research/xf-calwt-458.md outcome 3: the calibrator's cells at
866-884 MHz, one line per channel, to tell whether 873-877 MHz is
interference (to flag) or a solver effect.

Per channel, over the Xf calibrator's cross-correlation rows (FIELD NAME):
the flagged fraction; for each correlation XX, XY, YX, YY the median |V| of
unflagged cells and their robust spread (1.4826 MAD / median). A window
with a raised spread or amplitude in all correlations, against the
neighbouring channels, reads as interference. Data only, no rule.

    python cells458.py MS FIELD [COLUMN]  -> JSON on stdout (COLUMN: DATA)
"""

import json
import sys
from pathlib import Path

import numpy as np
from rang import core_ms

LO, HI = 866e6, 884e6
BLOCK = 20000


def main(ms, field, column="DATA"):
    sw = core_ms.open_table(str(Path(ms) / "SPECTRAL_WINDOW"))
    nu = np.asarray(sw.getcol("CHAN_FREQ"))[0]
    chans = np.flatnonzero((nu >= LO) & (nu < HI))
    sl = slice(int(chans[0]), int(chans[-1]) + 1)
    names = list(core_ms.open_table(str(Path(ms) / "FIELD")).getcol("NAME"))
    fid = names.index(field)
    t = core_ms.open_table(str(ms))
    f_id, a1, a2 = (
        np.asarray(t.getcol(c)) for c in ("FIELD_ID", "ANTENNA1", "ANTENNA2")
    )
    rows = np.flatnonzero((f_id == fid) & (a1 != a2))
    amps, flags = [], []
    for s in range(0, rows.size, BLOCK):
        r = rows[s : s + BLOCK]
        amps.append(
            np.abs(np.asarray(t.getcol_rows(column, r, chans=sl))).astype(np.float32)
        )
        flags.append(np.asarray(t.getcol_rows("FLAG", r, chans=sl)))
    a, f = np.concatenate(amps), np.concatenate(flags)
    out = {"ms": str(ms), "field": field, "column": column, "rows": int(rows.size),
           "channels": []}  # fmt: skip
    for j in range(a.shape[1]):
        rec = {"nu_mhz": round(float(nu[sl][j]) / 1e6, 4),
               "flagged": float(f[:, j].mean())}  # fmt: skip
        for k, name in enumerate(("XX", "XY", "YX", "YY")):
            x = a[~f[:, j, k], j, k]
            med = float(np.median(x)) if x.size else None
            rec[name] = {"median": med,
                         "spread": float(1.4826 * np.median(np.abs(x - med)) / med)
                         if x.size and med else None}  # fmt: skip
        out["channels"].append(rec)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(*sys.argv[1:]))
