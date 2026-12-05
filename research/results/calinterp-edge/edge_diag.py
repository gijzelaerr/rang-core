# SPDX-License-Identifier: MIT
"""calinterp-edge (research/calinterp-edge.md section 2): why the ESO 137-006
showcase's attempt A lost antennas on the target, from its saved flag
versions alone (the averaged MS itself was deleted after the showcase).

Row metadata (TIME, ANTENNA1/2, UVW) comes from the three zarr groups the
MS was built from, in build order (`examples/eso137_showcase.py build-avg`:
scan 9, scan 10, scan 11); FLAG from the MS's flag versions:

- `rang_flag_20261205T102332Z`: before attempt A's flag stage (received);
- `rang_calibrate_20261205T103042Z`: after it (known RFI + Tricolour);
- `rang_apply_20261205T103426Z`: after calibrate (adds A0's flags): what
  K1 and G1 were solved on.

Per calibrator scan and 60 s interval (rang's `solint_bins`), per antenna:
the number of baselines with uv > 150 m (`calibrate.uvrange`) holding at
least one unflagged parallel-hand cell, the input of CASA's
`minblperant = 4`. Also the flag fractions per stage and scan (section 4).

    python edge_diag.py OUT.json
"""

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

from rang import core_ms
from rang.cal_gain import solint_bins

REPO = Path("C:/Users/gijsm/Github/rang")
SHOW = Path("D:/rang/outputs/20261205-eso137-showcase/lband")
GROUPS = [
    ("D:/rang/data/e2-a/ESO137/ms1_primary.zarr:MAIN_4", 9),
    ("D:/rang/data/e2-a/ESO137/ms1_target.zarr:MAIN_4", 10),
    ("D:/rang/data/e2-a/ESO137/ms1_primary.zarr:MAIN_5", 11),
]
VERSIONS = {
    "received": "rang_flag_20261205T102332Z",
    "after_flag": "rang_calibrate_20261205T103042Z",
    "after_calibrate": "rang_apply_20261205T103426Z",
    "final_after_flag": "rang_calibrate_20261205T125709Z",
}
NANT = 64


def _e2():
    spec = importlib.util.spec_from_file_location(
        "e2_convert", REPO / "research/results/e2-acceptance-scripts/e2_convert.py"
    )
    e2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(e2)
    return e2


def meta():
    e2 = _e2()
    cols = {k: [] for k in ("TIME", "ANTENNA1", "ANTENNA2", "UVW", "SCAN")}
    for spec, scan in GROUPS:
        g = e2.Group(spec)
        for c in ("TIME", "ANTENNA1", "ANTENNA2", "UVW"):
            cols[c].append(np.asarray(g.rowcol(c)))
        cols["SCAN"].append(np.full(g.nrow, scan))
    return {k: np.concatenate(v) for k, v in cols.items()}


def flags(version, rows):
    path = SHOW / "eso137-lband.ms.flagversions" / f"flags.{version}"
    with core_ms.open_table(path) as t:
        lo, hi = int(rows.min()), int(rows.max()) + 1
        out = []
        for s in range(lo, hi, 20000):
            n = min(20000, hi - s)
            out.append(np.asarray(t.getcol("FLAG", s, n)))
        f = np.concatenate(out)
    return f[rows - lo]


def main(out):
    m = meta()
    nrow = len(m["TIME"])
    cross = m["ANTENNA1"] != m["ANTENNA2"]
    uv = np.hypot(m["UVW"][:, 0], m["UVW"][:, 1])
    res = {"nrow": int(nrow), "scans": {}, "versions": VERSIONS}
    for scan in (9, 10, 11):
        rows = np.flatnonzero(m["SCAN"] == scan)
        t = m["TIME"][rows]
        u = np.unique(t)
        rec = {
            "rows": int(len(rows)),
            "dumps": int(len(u)),
            "span_s": float(u[-1] - u[0]),
        }
        frac = {}
        for name, ver in VERSIONS.items():
            if scan != 10 and name == "final_after_flag":
                pass
            f = flags(ver, rows)  # (row, chan, corr)
            frac[name] = float(f[cross[rows]].mean())
            per_chan = f[cross[rows]].mean(axis=(0, 2))
            per_time = np.array([f[(t == x) & cross[rows]].mean() for x in u])
            frac[name + "_chan_all_flagged"] = int((per_chan >= 0.999).sum())
            frac[name + "_time_all_flagged"] = int((per_time >= 0.999).sum())
            frac[name + "_per_time"] = [round(float(v), 4) for v in per_time]
            if scan != 10 and name == "after_calibrate":
                rec["intervals"] = intervals(m, rows, f, cross, uv)
                rec["inf"] = intervals(m, rows, f, cross, uv, solint="inf")
            if scan != 10 and name == "after_flag":
                rec["intervals_after_flag"] = intervals(m, rows, f, cross, uv)
        rec["flag_fraction"] = frac
        res["scans"][str(scan)] = rec
    Path(out).write_text(json.dumps(res, indent=1))
    for s, rec in res["scans"].items():
        print(
            s,
            {
                k: v
                for k, v in rec["flag_fraction"].items()
                if not k.endswith("per_time")
            },
        )
        for key in ("intervals", "intervals_after_flag", "inf"):
            if key in rec:
                print(" ", key, rec[key]["summary"])


def intervals(m, rows, f, cross, uv, solint=60.0):
    """Per interval and antenna: baselines (uv > 150 m) with an unflagged
    parallel-hand cell; antennas below minblperant 4."""
    t = m["TIME"][rows]
    tb, keys = solint_bins(t, np.zeros(len(t), int), np.zeros(len(t), int), solint)
    a1, a2 = m["ANTENNA1"][rows], m["ANTENNA2"][rows]
    ok = cross[rows] & (uv[rows] > 150.0)
    good = ~(f[:, :, 0] & f[:, :, 3]).all(axis=1) & ok  # any unflagged XX or YY cell
    good_x = ~f[:, :, 0].all(axis=1) & ok
    good_y = ~f[:, :, 3].all(axis=1) & ok
    nint = len(keys)
    out = {"n": nint, "dumps": [], "below4": [], "below4_x": [], "below4_y": []}
    for i in range(nint):
        sel = tb == i
        out["dumps"].append(int(len(np.unique(t[sel]))))
        for key, g in (("below4", good), ("below4_x", good_x), ("below4_y", good_y)):
            bl = set()
            cnt = np.zeros(NANT, int)
            for p, q in zip(a1[sel & g], a2[sel & g]):
                if (p, q) not in bl:
                    bl.add((p, q))
                    cnt[p] += 1
                    cnt[q] += 1
            present = np.union1d(a1[sel], a2[sel])
            out[key].append([int(a) for a in present if cnt[a] < 4])
    bad = [set(out["below4_x"][i]) | set(out["below4_y"][i]) for i in range(nint)]
    out["summary"] = {
        "dumps": out["dumps"],
        "antennas_below4_any_hand_per_interval": [len(b) for b in bad],
        "edge_first": sorted(bad[0]),
        "edge_last": sorted(bad[-1]),
    }
    return out


if __name__ == "__main__":
    main(sys.argv[1])
