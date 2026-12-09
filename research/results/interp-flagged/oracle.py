# SPDX-License-Identifier: MIT
"""Issue #446: rang's side of the flagged-solution interpolation oracle and
the score. The CASA side is `casa_side.py` (imports no rang); `run.sh` runs
it in `rang-o-casa:6.7.6.14`.

    bash run.sh RUN build             # CASA: RUN/base.ms
    python oracle.py tables RUN       # rang: RUN/T.G, RUN/T.B (the flag design below)
    bash run.sh RUN apply             # CASA: RUN/casa-<arm>.npz
    python oracle.py rang RUN         # rang: RUN/rang-<arm>.npz
    python oracle.py score RUN        # RUN/score.json
    python oracle.py preapply RUN     # RUN/preapply.json: a G solve on the target
                                      # pre-applying T.G, linear against linearvalid

Tolerance (C4b's class C, written before the measurement): per correlation
of every cell, |r - c| <= 1e-6 |c| or <= 11 eps32 max_k |c_k|; FLAG exact
on every cell; FLAG_ROW equal.
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np

SEED = 446
NANT, NCHAN, CAL = 6, 4, 0

# (antenna, interval, receptor or None for both, channels or None for all)
G_FLAGS = [
    (1, 1, None, None),  # a middle interval
    (2, 0, None, None),  # the first and the last interval
    (2, 3, None, None),
    (3, 3, None, None),  # the last interval
    (4, 1, None, None),  # two adjacent middle intervals
    (4, 2, None, None),
    (5, 0, None, None),  # every interval: stays flagged
    (5, 1, None, None),
    (5, 2, None, None),
    (5, 3, None, None),
    (0, 2, 1, None),  # one receptor only
]
B_FLAGS = [
    (1, 1, None, [0]),  # one channel, a middle interval
    (2, 0, 0, [1, 2]),  # receptor X, two channels, the first interval
    (3, 3, None, None),  # the last interval, every channel
    (3, 0, 1, [3]),
    (4, 1, None, [2]),
    (4, 2, None, [2]),
    (5, 0, None, [0]),  # channel 0 flagged at every interval
    (5, 1, None, [0]),
    (5, 2, None, [0]),
    (5, 3, None, [0]),
]
ARMS = {
    "G-linear": (["T.G"], ["linear"]),
    "G-nearest": (["T.G"], ["nearest"]),
    "B-linear": (["T.B"], ["linear"]),
    "B-nearest": (["T.B"], ["nearest,linear"]),
    "GB-linear": (["T.G", "T.B"], ["linear", "linear"]),
}
COLS = ("CORRECTED_DATA", "FLAG", "FLAG_ROW")
META = ("FIELD_ID", "ANTENNA1", "ANTENNA2", "TIME")


def slots(ms):
    """Mean time of each calibrator scan: solint inf, combine ''."""
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        fid, scan, tm = t.getcol("FIELD_ID"), t.getcol("SCAN_NUMBER"), t.getcol("TIME")
    cal = fid == CAL
    return [float(np.mean(np.unique(tm[cal & (scan == s)]))) for s in np.unique(scan[cal])]


def design(shape, flags):
    fl = np.zeros(shape, bool)
    for a, k, rcp, chans in flags:
        fl[
            k,
            a,
            slice(None) if chans is None else chans,
            slice(None) if rcp is None else rcp,
        ] = True
    return fl


def tables(run):
    from rang.formats import caltable

    run = Path(run)
    ms = run / "base.ms"
    t = slots(ms)
    assert len(t) == 4, t
    rng = np.random.default_rng(SEED)
    rec = {"slots": t}
    for name, kind, nchan, flags in (
        ("T.G", "G", 1, G_FLAGS),
        ("T.B", "B", NCHAN, B_FLAGS),
    ):
        shape = (4, NANT, nchan, 2)
        g = (1 + 0.2 * rng.standard_normal(shape)) * np.exp(
            1j * rng.uniform(-np.pi, np.pi, shape)
        )
        fl = design(shape, flags)
        sub = caltable.subtables_from_ms(ms, single_channel=nchan == 1)
        tab = caltable.from_gains(
            kind, t, list(range(NANT)), g, fl, subtables=sub, field_id=CAL,
            refant=0, interval=16.0, ms_name="base.ms",
        )
        out = run / name
        if out.exists():
            shutil.rmtree(out)
        caltable.write(tab, out)
        rec[name] = {"flagged_cells": int(fl.sum()), "cells": int(fl.size)}
    (run / "tables.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def export(ms, out):
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        arr = {c: np.asarray(t.getcol(c)) for c in COLS + META}
    np.savez_compressed(out, **arr)


def rang_side(run):
    from rang import applycal

    run = Path(run)
    for arm, (tabs, interp) in ARMS.items():
        ms = run / f"rang-{arm}.ms"
        if ms.exists():
            shutil.rmtree(ms)
        shutil.copytree(run / "base.ms", ms)
        applycal.applycal(
            ms,
            [str(run / t) for t in tabs],
            gainfield=[""] * len(tabs),
            interp=interp,
            calwt=[False] * len(tabs),
        )
        export(ms, run / f"rang-{arm}.npz")
        shutil.rmtree(ms)
        fv = Path(str(ms) + ".flagversions")
        if fv.exists():
            shutil.rmtree(fv)
        print(arm, "done")


def class_c(r, c):
    """C4b's class C per correlation; returns (failing cells, worst in eps32
    of the cell max)."""
    r, c = r.astype(np.complex128), c.astype(np.complex128)
    err = np.abs(r - c)
    scale = np.abs(c).max(axis=-1, keepdims=True)
    eps = np.finfo(np.float32).eps
    ok = (err <= 1e-6 * np.abs(c)) | (err <= 11 * eps * scale)
    rel = err / np.where(scale > 0, scale, 1)
    return int((~ok).sum()), float(rel.max() / eps)


def score_arm(r, c):
    for k in META:
        assert np.array_equal(r[k], c[k]), k
    fail, worst = class_c(r["CORRECTED_DATA"], c["CORRECTED_DATA"])
    a1, a2 = c["ANTENNA1"], c["ANTENNA2"]
    per_ant = {
        a: [
            round(float(x["FLAG"][(a1 == a) | (a2 == a)].mean()), 4)
            for x in (r, c)
        ]
        for a in range(NANT)
    }
    out = {
        "cells": int(c["FLAG"].size),
        "class_c_failing": fail,
        "worst_eps_of_cell_max": round(worst, 3),
        "flag_differ": int((r["FLAG"] != c["FLAG"]).sum()),
        "flag_row_equal": bool(np.array_equal(r["FLAG_ROW"], c["FLAG_ROW"])),
        "flagged_fraction_rang": round(float(r["FLAG"].mean()), 4),
        "flagged_fraction_casa": round(float(c["FLAG"].mean()), 4),
        "flagged_fraction_per_antenna_rang_casa": per_ant,
    }
    out["pass"] = fail == 0 and out["flag_differ"] == 0 and out["flag_row_equal"]
    return out


def score(run):
    run = Path(run)
    out = {
        arm: score_arm(np.load(run / f"rang-{arm}.npz"), np.load(run / f"casa-{arm}.npz"))
        for arm in ARMS
    }
    (run / "score.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


def preapply(run):
    """The report's path (a later term pre-applying an earlier one): a G solve
    per target scan (field 1, solint inf) pre-applying T.G, per antenna the
    number of unflagged solutions under `linear` and `linearvalid`."""
    from rang import cal_gain, core_ms

    run = Path(run)
    ms = run / "base.ms"
    with core_ms.open_table(ms) as t:
        nrow = int((t.getcol("FIELD_ID") == 1).sum())
    model = np.zeros((nrow, NCHAN, 4), np.complex64)
    model[..., 0] = model[..., 3] = 1
    out = {}
    for mode in ("linear", "linearvalid"):
        table, _, _ = cal_gain.gaincal(
            ms, field_id=1, solint="inf", minsnr=0, minblperant=2, model=model,
            gaintable=[str(run / "T.G")], interp=[mode], weight_column="WEIGHT",
        )
        ant = np.asarray(table.column("ANTENNA1"))
        fl = np.array([np.asarray(f).all() for f in table.column("FLAG")])
        out[mode] = {
            int(a): f"{int((~fl[ant == a]).sum())}/{int((ant == a).sum())}"
            for a in range(NANT)
        }
    (run / "preapply.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    {"tables": tables, "rang": rang_side, "score": score, "preapply": preapply}[sys.argv[1]](sys.argv[2])
