# SPDX-License-Identifier: MIT
"""calwt-48 (#48), research/calwt-48.md: the CASA side; imports no `rang`.

CASA 6.7.6.14 (`rang-o-casa:6.7.6.14`, `/opt/casa/bin/python -I`):

    c48_casa.py prep SRC.ms OUT_DIR       # S1, S2, S3 from A1 small (section 4)
    c48_casa.py initweights MS            # initweights(wtmode='ones', dowtsp=True)
    c48_casa.py export MS OUT.npz         # weight, sigma, flag columns + DATA digest

`prep` writes katdal-shaped weights (seed 20261204) into a copy of SRC:
WEIGHT_SPECTRUM a per-row, per-channel positive shape with a band-edge
roll-off, WEIGHT its channel median, SIGMA = 1.3 / sqrt(WEIGHT); S1 adds
SIGMA_SPECTRUM = 1 / sqrt(WEIGHT_SPECTRUM), S2 has no SIGMA_SPECTRUM, S3 has
no WEIGHT_SPECTRUM (nor SIGMA_SPECTRUM). Both sides then start from copies of
these three MSs.
"""

import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np

SEED = 20261204
COLUMNS = ("WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM", "FLAG", "FLAG_ROW")


def _table():
    from casatools import table

    return table()


def prep(src, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    base = out / "S0.ms"
    if base.exists():
        shutil.rmtree(base)
    shutil.copytree(src, base)
    tb = _table()
    tb.open(str(base), nomodify=False)
    ncorr, nchan, nrow = tb.getcol("DATA", 0, 1).shape[0], tb.getcol("DATA", 0, 1).shape[1], tb.nrows()
    x = np.linspace(-1.0, 1.0, nchan)
    edge = 0.15 + 0.85 / (1.0 + np.exp((np.abs(x) - 0.85) / 0.03))  # band-edge roll-off
    ripple = 1.0 + 0.3 * np.sin(2 * np.pi * 3.0 * (x + 1.0))
    scale = rng.lognormal(0.0, 0.5, size=(ncorr, 1, nrow))  # per row and correlation
    jitter = rng.lognormal(0.0, 0.2, size=(ncorr, nchan, nrow))  # per cell
    ws = (40.0 * scale * (edge * ripple)[None, :, None] * jitter).astype(np.float32)
    w = np.median(ws, axis=1).astype(np.float32)
    sigma = (1.3 / np.sqrt(w)).astype(np.float32)
    if "WEIGHT_SPECTRUM" not in tb.colnames():
        raise SystemExit("SRC has no WEIGHT_SPECTRUM")
    tb.putcol("WEIGHT_SPECTRUM", ws)
    tb.putcol("WEIGHT", w)
    tb.putcol("SIGMA", sigma)
    tb.close()
    made = {}
    for name in ("S1", "S2", "S3"):
        ms = out / f"{name}.ms"
        if ms.exists():
            shutil.rmtree(ms)
        shutil.copytree(base, ms)
        tb.open(str(ms), nomodify=False)
        if name == "S1":
            desc = tb.getcoldesc("WEIGHT_SPECTRUM")
            desc["comment"] = "Sigma for each channel"
            desc["dataManagerType"] = "TiledShapeStMan"
            desc["dataManagerGroup"] = "SigmaSpectrumDM"
            dminfo = {
                "TYPE": "TiledShapeStMan",
                "NAME": "SigmaSpectrumDM",
                "SPEC": {"DEFAULTTILESHAPE": [ncorr, nchan, 64]},
            }
            tb.addcols({"SIGMA_SPECTRUM": desc}, dminfo)
            tb.putcol("SIGMA_SPECTRUM", (1.0 / np.sqrt(ws)).astype(np.float32))
        if name == "S3":
            tb.removecols(["WEIGHT_SPECTRUM"])
        made[name] = sorted(c for c in tb.colnames() if "WEIGHT" in c or "SIGMA" in c)
        tb.close()
    shutil.rmtree(base)
    print(json.dumps({"seed": SEED, "nrow": nrow, "nchan": nchan, "columns": made}))


def initweights(ms):
    from casatasks import initweights as iw

    iw(vis=str(ms), wtmode="ones", dowtsp=True)


def export(ms, out):
    tb = _table()
    tb.open(str(ms))
    values, present = {}, {}
    for c in COLUMNS:
        present[c] = c in tb.colnames()
        if present[c]:
            v = tb.getcol(c)
            values[c] = np.ascontiguousarray(v.T)  # (row, chan, corr) as rang reads
    data = tb.getcol("DATA")
    tb.close()
    values["DATA_sha256"] = np.array(hashlib.sha256(np.ascontiguousarray(data).tobytes()).hexdigest())
    values["present"] = np.array(json.dumps(present))
    np.savez(out, **values)


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "prep" and len(argv) == 4:
        prep(argv[2], argv[3])
    elif cmd == "initweights" and len(argv) == 3:
        initweights(argv[2])
    elif cmd == "export" and len(argv) == 4:
        export(argv[2], argv[3])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
