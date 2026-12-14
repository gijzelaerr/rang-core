#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #458 (README.md here): score each swap arm's Xf (CASA polcal on
H's J1331+3030 rows with the pre-applied tables mixed) against the gate's
stored CASA Xf and rang Xf.

Metric: skip-filled-b's score.py (the gate's 3b Xf row): |arg(x_a / x_b)|
in degrees, each table's first unflagged row, over channels unflagged in
both; on all channels and on the `skip_filled_b` kept set (any antenna, from
rang's stored B). "over2_853_913" counts kept channels over 2 deg with
853 MHz <= nu < 913 MHz (the issue's 853-912 MHz).

    python score458.py GATE_R MS RUN  -> JSON on stdout
"""

import json
import sys
from pathlib import Path

import numpy as np
from rang import cal_chain, core_ms
from rang.formats import caltable

ARMS = ("casa", "B", "Kcross", "par", "rang", "K", "G", "Gpol")
BANDS = [(571, 580), (580, 853), (853, 913), (913, 925), (962, 1050), (1050, 1088)]
TOL_VALID_MAX_DEG = 0.01  # frozen: arm "casa" against the stored CASA Xf


def first_unflagged(t):
    v, f = t.params[:, :, 0].astype(complex), t.flags[:, :, 0]
    return np.array([v[~f[:, j], j][0] if (~f[:, j]).any() else np.nan
                     for j in range(v.shape[1])])  # fmt: skip


def stats(x):
    x = np.asarray(x, float).ravel()
    x = x[np.isfinite(x)]
    if not x.size:
        return {"n": 0}
    return {"n": int(x.size), "median": float(np.median(x)),
            "p95": float(np.percentile(x, 95)), "max": float(x.max())}  # fmt: skip


def kept_mask(b, xr, nchan):
    tables = {"B": {"table": b, "type": "B"}}
    term = {"name": "Xf", "preapply": ["B"], "skip_filled_b": True}
    step = {}
    cal_chain._skip_filled_b(xr, term, tables, {}, step)
    m = np.ones(nchan, bool)
    m[step["skip_filled_b"]["channels"]] = False
    return m


def compare(xa, xb, nu, kept):
    with np.errstate(invalid="ignore"):
        d = np.degrees(np.angle(xa / xb))
    a = np.abs(d)
    k = np.where(kept, a, np.nan)
    band = (nu >= 853e6) & (nu < 913e6)
    out = {
        "all": stats(a),
        "kept": stats(k),
        "over2_kept": int((kept & (a > 2)).sum()),
        "over2_853_913": int((kept & band & (a > 2)).sum()),
        "by_band_kept": {},
    }
    for lo, hi in BANDS:
        m = kept & (nu >= lo * 1e6) & (nu < hi * 1e6) & np.isfinite(d)
        out["by_band_kept"][f"{lo}-{hi}"] = {
            **stats(a[m]),
            "signed_median": float(np.median(d[m])) if m.any() else None,
        }
    return out, d


def main(gate_r, ms, run):
    gate_r, run = Path(gate_r), Path(run)
    with core_ms.open_table(str(Path(ms) / "SPECTRAL_WINDOW")) as t:
        nu = np.asarray(t.getcol("CHAN_FREQ"))[0]
    rd, cd = gate_r / "rang-run" / "calibrate", gate_r / "casa" / "tables"
    xr_t, xc_t = caltable.read(rd / "Xf"), caltable.read(cd / "Xf")
    kept = kept_mask(caltable.read(rd / "B"), xr_t, nu.size)
    xr, xc = first_unflagged(xr_t), first_unflagged(xc_t)
    out = {"kept_channels": int(kept.sum())}
    out["stored_rang_vs_casa"], d_ref = compare(xr, xc, nu, kept)
    signed = {"nu_mhz": (nu / 1e6).round(4).tolist(), "kept": np.flatnonzero(kept).tolist(),
              "stored": d_ref.tolist()}  # fmt: skip
    arms = {}
    for arm in ARMS:
        p = run / "arms" / arm / "Xf"
        if not p.is_dir():
            continue
        xa = first_unflagged(caltable.read(p))
        vs_c, d_c = compare(xa, xc, nu, kept)
        vs_r, _ = compare(xa, xr, nu, kept)
        arms[arm] = {"vs_casa": vs_c, "vs_rang": vs_r,
                     "unflagged": int(np.isfinite(xa).sum())}  # fmt: skip
        signed[arm] = d_c.tolist()
    out["arms"] = arms
    if "casa" in arms:
        xa = first_unflagged(caltable.read(run / "arms" / "casa" / "Xf"))
        same_set = bool(np.array_equal(np.isfinite(xa), np.isfinite(xc)))
        mx = arms["casa"]["vs_casa"]["all"].get("max", np.inf)
        out["validity"] = {
            "same_unflagged_channels": same_set,
            "max_deg": mx,
            "tolerance_deg": TOL_VALID_MAX_DEG,
            "met": bool(same_set and mx <= TOL_VALID_MAX_DEG),
        }
    (run / "signed.json").write_text(json.dumps(signed).replace("NaN", "null") + "\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
