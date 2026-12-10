# SPDX-License-Identifier: MIT
"""cubical-oracle: a CubiCal f-slope solution (cubical_export.py's npz) as
#65's scorer gains file (score.py `gains` output: gains (bin, chan, ant, hand)
on every channel of the base, valid (bin, chan, ant), bins per base row, freq).

    python cubical_npz.py EXPORT.npz SOLINT BASE_MS OUT.npz

The f-slope is evaluated at every channel from its parameters (phase, delay;
x normalised over the chunk's channels, which is the whole window here), so
the held-out channels get the same model the solve fitted.
"""

import json
import sys
from pathlib import Path

import numpy as np
from casacore import tables as pt

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "selfcal-caracal-65"))
from compare import load_cubical
from score import time_bins


def main(export, solint, base, out):
    with pt.table(base, ack=False) as t:
        time, scan = t.getcol("TIME"), t.getcol("SCAN_NUMBER")
    with pt.table(f"{base}/SPECTRAL_WINDOW", ack=False) as t:
        freq = t.getcol("CHAN_FREQ")[0]
    bins = time_bins(time, scan, solint)
    g, valid, _tau = load_cubical(export, freq)
    nb = int(bins.max()) + 1
    if g.shape[0] != nb:
        raise SystemExit(f"{g.shape[0]} CubiCal intervals, the scorer has {nb}")
    np.savez(out, gains=g, valid=valid, bins=bins, freq=freq)
    print(json.dumps({"export": export, "bins": nb, "shape": list(g.shape),
                      "valid_fraction": float(valid.mean())}))  # fmt: skip


if __name__ == "__main__":
    main(*sys.argv[1:])
