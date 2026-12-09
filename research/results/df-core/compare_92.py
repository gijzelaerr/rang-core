#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""df-core (issue #92): which Xf and Df solutions a `skip_filled_b` run
changes against a run without it, and whether those channels are exactly
B's interpolated ones (`rang.cal_bandpass.filled_channels`: a flagged
solution of a receptor that has an unflagged one, any antenna; fillgaps is
0 in run D's configuration). Per table of both runs' `run/calibrate`: the
channels where FLAG or CPARAM differ in any bit, the channels newly
flagged, and the tables with no difference at all. Prints JSON.

Usage: compare_92.py OFF_DIR ON_DIR (dev_bench.py --out directories)
"""

import json
import sys
from pathlib import Path

import numpy as np
from casacore.tables import table


def cols(path):
    with table(str(path), ack=False) as t:
        names = t.colnames()
        param = "CPARAM" if "CPARAM" in names else "FPARAM"
        return {
            "flag": np.asarray(t.getcol("FLAG"), bool),
            "param": np.asarray(t.getcol(param)),
            "other": {
                n: np.asarray(t.getcol(n))
                for n in ("TIME", "ANTENNA1", "ANTENNA2", "PARAMERR", "SNR")
                if n in names
            },
        }


def main(off, on):
    off, on = Path(off) / "run/calibrate", Path(on) / "run/calibrate"
    b = cols(on / "B")["flag"]  # (row, chan, par)
    live = ~b.all(axis=1, keepdims=True)
    interp = b & live
    mask_any = interp.any(axis=(0, 2))
    # every live receptor interpolated (for the record; not the rule)
    nlive = live.sum()
    mask_all = interp.sum(axis=(0, 2)) == nlive
    out = {
        "b_channels": int(b.shape[1]),
        "b_live_receptors": int(nlive),
        "mask_any": np.flatnonzero(mask_any).tolist(),
        "mask_any_count": int(mask_any.sum()),
        "mask_all_count": int(mask_all.sum()),
        "bridged_receptors_per_mask_channel": interp.sum(axis=(0, 2))[
            mask_any
        ].tolist(),
        "tables": {},
    }
    for path in sorted(p for p in off.iterdir() if p.is_dir()):
        name = path.name
        if not (on / name).is_dir() or not (path / "table.dat").exists():
            continue
        a, c = cols(path), cols(on / name)
        rec = {}
        if a["param"].shape != c["param"].shape:
            rec["shape"] = [list(a["param"].shape), list(c["param"].shape)]
        else:
            pa = a["param"].view(np.uint8).reshape(*a["param"].shape, -1)
            pc = c["param"].view(np.uint8).reshape(*c["param"].shape, -1)
            dparam = (pa != pc).any(axis=-1)
            dflag = a["flag"] != c["flag"]
            dother = {
                n: bool(
                    a["other"][n].tobytes() != c["other"][n].tobytes()
                )
                for n in a["other"]
            }
            per_chan = (dparam | dflag).any(axis=(0, 2))
            chans = np.flatnonzero(per_chan)
            rec = {
                "changed_channels": int(len(chans)),
                "newly_flagged": int((c["flag"] & ~a["flag"]).sum()),
                "unflagged": int((a["flag"] & ~c["flag"]).sum()),
                "param_changed_cells": int(dparam.sum()),
                "other_columns_differ": [n for n, d in dother.items() if d],
            }
            if per_chan.shape == mask_any.shape:
                rec["changed_within_mask"] = bool(not (per_chan & ~mask_any).any())
                newly = (c["flag"] & ~a["flag"]).any(axis=(0, 2))
                # every mask channel flagged in every row of the on run
                rec["on_flagged_all_of_mask"] = bool(c["flag"][:, mask_any].all())
                rec["newly_flagged_channels_subset_of_mask"] = bool(
                    not (newly & ~mask_any).any()
                )
                rec["changed_equals_mask"] = bool(
                    np.array_equal(per_chan, mask_any)
                )
        out["tables"][name] = rec
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
