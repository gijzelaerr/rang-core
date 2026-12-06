# SPDX-License-Identifier: MIT
"""calinterp-edge (research/calinterp-edge.md section 3): rang's side and the
score of arms O1, O2 and R. The CASA side is `ci_casa.py` (imports no rang).

    python ci_oracle.py prep RUN     # base.ms (copy of C6's prepared.ms), T.G, Tdel.G
    python ci_oracle.py rang RUN     # rang-O1.ms (T linear), rang-O2.ms (T linearvalid),
                                     # rang-R-linear/-valid exports
    python ci_oracle.py score RUN    # RUN/score.json

RUN on glacier: D:/rang/tmp/20261205-calinterp-edge/oracle (CASA mounts it from WSL).
"""

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

from rang import applycal, core_ms
from rang.formats import caltable

SEED = 20261205
SRC = Path("D:/rang/outputs/c6w-20261106-01/prepared.ms")
GCAL, TARGET = 2, 3
COLS = ("CORRECTED_DATA", "FLAG", "FLAG_ROW")


def _flags_design(scans, nslot_scan):
    """Whole-slot flags of section 3, (slot, antenna)."""
    # slot index of (gcal scan, dump)
    idx = {}
    k = 0
    for s in scans:
        for d in range(nslot_scan[s]):
            idx[(s, d)] = k
            k += 1
    nslot = k
    fl = np.zeros((nslot, 16), bool)
    last = {s: nslot_scan[s] - 1 for s in scans}
    fl[idx[(3, last[3])], 1] = True
    fl[idx[(5, last[5])], 2] = True
    fl[idx[(9, last[9])], 3] = True
    fl[idx[(11, last[11])], 4] = True
    fl[idx[(5, 0)], 5] = True
    fl[idx[(13, 0)], 6] = True
    fl[idx[(17, last[17])], 7] = True
    fl[idx[(19, 0)], 7] = True
    for d in range(nslot_scan[15]):
        fl[idx[(15, d)], 8] = True
    fl[0, 9] = True
    fl[:, 10] = True
    return fl


def prep(run):
    run = Path(run)
    run.mkdir(parents=True, exist_ok=True)
    base = run / "base.ms"
    if base.exists():
        shutil.rmtree(base)
    shutil.copytree(SRC, base)
    with core_ms.open_table(base) as t:
        fid, scan, tm = t.getcol("FIELD_ID"), t.getcol("SCAN_NUMBER"), t.getcol("TIME")
    with core_ms.open_table(base / "ANTENNA") as t:
        nant = t.nrows
    gscans = sorted(int(s) for s in np.unique(scan[fid == GCAL]))
    slots, nslot_scan = [], {}
    for s in gscans:
        u = np.unique(tm[(fid == GCAL) & (scan == s)])
        nslot_scan[s] = len(u)
        slots += [float(x) for x in u]
    rng = np.random.default_rng(SEED)
    g = (1 + 0.2 * rng.standard_normal((len(slots), nant, 1, 2))) * np.exp(
        1j * rng.uniform(-np.pi, np.pi, (len(slots), nant, 1, 2))
    )
    fl = np.repeat(_flags_design(gscans, nslot_scan)[:, :, None, None], 2, axis=3)
    single = caltable.subtables_from_ms(base, single_channel=True)
    common = dict(
        subtables=single, field_id=GCAL, refant=0, interval=8.0, ms_name="base.ms"
    )
    t_full = caltable.from_gains("G", slots, list(range(nant)), g, fl, **common)
    caltable.write(t_full, run / "T.G")
    keep = [not np.asarray(f).all() for f in t_full.main["FLAG"]]
    main = {k: [v for v, ok in zip(col, keep) if ok] for k, col in t_full.main.items()}
    t_del = caltable.CalTable(
        t_full.vis_cal, main, t_full.subtables, t_full.keywords, t_full.info
    )
    caltable.write(t_del, run / "Tdel.G")
    rec = {
        "src": str(SRC),
        "seed": SEED,
        "gcal_scans": gscans,
        "slots": len(slots),
        "rows_T": len(keep),
        "rows_Tdel": int(sum(keep)),
        "flag_design": "research/calinterp-edge.md section 3",
    }
    (run / "prep.json").write_text(json.dumps(rec, indent=1))
    print(json.dumps(rec))


def export(ms, out):
    with core_ms.open_table(ms) as t:
        arr = {c: np.asarray(t.getcol(c)) for c in COLS}
        for c in ("FIELD_ID", "ANTENNA1", "ANTENNA2", "TIME"):
            arr[c] = np.asarray(t.getcol(c))
    np.savez_compressed(out, **arr)


def rang_side(run):
    run = Path(run)
    table = caltable.read(run / "T.G")
    timing = {}
    for arm, mode in (("O1", "linear"), ("O2", "linearvalid")):
        ms = run / f"rang-{arm}.ms"
        if ms.exists():
            shutil.rmtree(ms)
        shutil.copytree(run / "base.ms", ms)
        t0 = time.perf_counter()
        applycal.applycal(ms, [table], gainfield=[""], interp=[mode], calwt=[False])
        timing[arm] = round(time.perf_counter() - t0, 2)
        export(ms, run / f"rang-{arm}.npz")
        shutil.rmtree(ms)
        fv = Path(str(ms) + ".flagversions")
        if fv.exists():
            shutil.rmtree(fv)
    (run / "rang-timing.json").write_text(json.dumps(timing))
    print(timing)


def _class_c(r, c):
    """C4b's class C per correlation: |r - c| <= 1e-6 |c| or <= 11 eps32 max_k |c_k|."""
    r, c = r.astype(np.complex128), c.astype(np.complex128)
    err = np.abs(r - c)
    scale = np.abs(c).max(axis=-1, keepdims=True)
    ok = (err <= 1e-6 * np.abs(c)) | (err <= 11 * np.finfo(np.float32).eps * scale)
    rel = err / np.where(scale > 0, scale, 1)
    return int((~ok).sum()), float(rel.max() / np.finfo(np.float32).eps)


def score(run):
    run = Path(run)
    out = {}
    for arm in ("O1", "O2"):
        r = np.load(run / f"rang-{arm}.npz")
        c = np.load(run / f"casa-{arm}.npz")
        for k in ("FIELD_ID", "ANTENNA1", "ANTENNA2", "TIME"):
            assert np.array_equal(r[k], c[k]), k
        fail, worst = _class_c(r["CORRECTED_DATA"], c["CORRECTED_DATA"])
        unflagged = ~r["FLAG"] & ~c["FLAG"]
        out[arm] = {
            "cells": int(r["FLAG"].size),
            "class_c_failing": fail,
            "worst_eps_of_cell_max": round(worst, 3),
            "flag_equal": bool(np.array_equal(r["FLAG"], c["FLAG"])),
            "flag_differ": int((r["FLAG"] != c["FLAG"]).sum()),
            "flag_row_equal": bool(np.array_equal(r["FLAG_ROW"], c["FLAG_ROW"])),
            "bit_identical_fraction_unflagged": float(
                np.mean(
                    r["CORRECTED_DATA"][unflagged] == c["CORRECTED_DATA"][unflagged]
                )
            ),
            "flagged_fraction": float(c["FLAG"].mean()),
        }
        out[arm]["pass"] = (
            fail == 0 and out[arm]["flag_equal"] and out[arm]["flag_row_equal"]
        )
    # R: per antenna, the fraction of SIM-TARGET cells the apply flags beyond the input.
    base = (
        np.load(run / "base-input.npz") if (run / "base-input.npz").exists() else None
    )
    if base is None:
        with core_ms.open_table(run / "base.ms") as t:
            np.savez_compressed(run / "base-input.npz", FLAG=t.getcol("FLAG"))
        base = np.load(run / "base-input.npz")
    r_lin, r_val = np.load(run / "rang-O1.npz"), np.load(run / "rang-O2.npz")
    tgt = r_lin["FIELD_ID"] == TARGET
    a1, a2 = r_lin["ANTENNA1"], r_lin["ANTENNA2"]
    rec = {}
    for name, arr in (("linear", r_lin), ("linearvalid", r_val)):
        new = arr["FLAG"] & ~base["FLAG"]
        per = {}
        for a in range(16):
            rows = tgt & ((a1 == a) | (a2 == a))
            per[a] = round(float(new[rows].mean()), 4)
        rec[name] = {
            "added_target_flag_fraction_per_antenna": per,
            "antennas_with_added_flags": [a for a, v in per.items() if v > 0],
            "antennas_all_target_flagged": [
                a for a in range(16) if arr["FLAG"][tgt & ((a1 == a) | (a2 == a))].all()
            ],
        }
    out["R"] = rec
    (run / "score.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    cmd, run = sys.argv[1], sys.argv[2]
    {"prep": prep, "rang": rang_side, "score": score}[cmd](run)
