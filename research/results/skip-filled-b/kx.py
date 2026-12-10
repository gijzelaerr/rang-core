#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""skip-filled-b (issue #92, research/skip-filled-b.md section 6): what
`skip_filled_b` on KCROSS (with Xf and Df on) changes on dev-cal against
the run with it off: the Kcross delays (ns), Xf (degrees, channels unflagged
in both) and Df (|D| change, cells unflagged in both); and whether every
on run's `B.filled.json` lists the channels its Xf and Df steps flagged.
Descriptive only: dev-cal has no CASA arm.

    python kx.py OFF_DIR ON_DIR   (dev_bench.py --out directories) -> JSON
"""

import json
import sys
from pathlib import Path

import numpy as np
from rang.formats import caltable


def stats(x):
    x = np.asarray(x, float).ravel()
    x = x[np.isfinite(x)]
    if not x.size:
        return {"n": 0}
    return {"n": int(x.size), "median": float(np.median(x)),
            "p95": float(np.percentile(x, 95)), "max": float(x.max())}  # fmt: skip


def main(off, on):
    off, on = Path(off) / "run/calibrate", Path(on) / "run/calibrate"
    out = {}
    ka, kb = caltable.read(off / "Kcross"), caltable.read(on / "Kcross")
    da, db = ka.params[:, 0, 0].real, kb.params[:, 0, 0].real
    out["kcross_delay_ns"] = {"off": sorted(set(np.round(da, 6).tolist())),
                              "on": sorted(set(np.round(db, 6).tolist())),
                              "abs_change_max": float(np.abs(da - db).max())}  # fmt: skip
    xa, xb = caltable.read(off / "Xf"), caltable.read(on / "Xf")
    ok = ~xa.flags & ~xb.flags
    out["xf_change_deg"] = stats(
        np.degrees(np.abs(np.angle(xa.params[ok] / xb.params[ok])))
    )
    fa, fb = caltable.read(off / "Df"), caltable.read(on / "Df")
    ok = ~fa.flags & ~fb.flags
    out["df_change_abs"] = stats(np.abs(fa.params[ok] - fb.params[ok]))
    filled = on / "B.filled.json"
    if filled.exists():
        chans = json.loads(filled.read_text())["channels"]
        out["b_filled_channels"] = len(chans)
        rec = {}
        for name in ("Xf", "Df"):
            t = caltable.read(on / name)
            rec[name] = bool(t.flags[:, chans].all())
        out["xf_df_flagged_in_all_mask_channels"] = rec
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
