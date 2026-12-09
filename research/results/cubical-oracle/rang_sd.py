# SPDX-License-Identifier: MIT
"""cubical-oracle (research/cubical-oracle.md): rang's Sd solve alone on an MS
snapshot, as `rang-core selfcal` calls it (rang.cal_selfcal.solve, CARACal's
gain clip, refant 0), DATA against MODEL_DATA. Nothing is written to the MS.

    python rang_sd.py MS OUT.npz SOLINT [WEIGHT_COLUMN]

Writes delays (ns), offsets (rad), gains (time bin, chan, ant, hand), flags,
gain_time, the channel frequencies and the solver's iteration counts.
"""

import json
import sys
import time

import numpy as np
from casacore import tables as pt

from rang import cal_selfcal


def main(ms, out, solint, weight="WEIGHT_SPECTRUM"):
    with pt.table(ms, ack=False) as t:
        field = np.unique(t.getcol("FIELD_ID"))
        if len(field) != 1:
            raise SystemExit(f"{ms}: expected one field, found {field}")
        rows = np.arange(t.nrows())
    term = {"type": "Sd", "name": "G", "solint": int(solint)}
    t0 = time.monotonic()
    sol = cal_selfcal.solve(
        ms, term, rows=rows, field_id=int(field[0]), input_column="DATA",
        model_column="MODEL_DATA", weight_column=weight, refant=0,
        gain_clip=(0.5, 2.0),
    )  # fmt: skip
    wall = time.monotonic() - t0
    with pt.table(f"{ms}/SPECTRAL_WINDOW", ack=False) as t:
        freq = t.getcol("CHAN_FREQ")[0]
    np.savez(
        out, delays_ns=sol.delays, offsets_rad=sol.offsets, gains=sol.gains,
        flags=sol.flags, gain_time=sol.gain_time, freq=freq,
    )  # fmt: skip
    info = {
        "ms": ms, "out": out, "solint": int(solint), "weight": weight,
        "wall_s": round(wall, 1), "gains_shape": list(sol.gains.shape),
        "iterations": int(sol.iterations), "converged_fraction": float(sol.converged_fraction),
        "clipped": int(sol.clipped),
        "settings": {k: v for k, v in sol.settings.items() if isinstance(v, (int, float, str, bool))},
    }  # fmt: skip
    print(json.dumps(info))


if __name__ == "__main__":
    main(*sys.argv[1:])
