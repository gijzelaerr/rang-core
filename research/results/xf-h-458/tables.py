#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #458, phase 1 (tables only, no visibility): UHF gate run H's stored
Xf, Kcross and B from rang and CASA 6.7.6.14.

- dXf = arg(x_rang / x_CASA) per channel, signed (score.py's row choice:
  each table's first unflagged row), on all common channels and on the
  `skip_filled_b` kept set (cal_chain._skip_filled_b, any-antenna rule).
- Kcross: each tool's delays (ns) per antenna, and the X-Y phase slope a
  delay difference would put into Xf, against a straight-line fit of dXf.
- B: flagged antennas per channel in each tool's B, by band.

    python tables.py R MS  -> JSON on stdout
"""

import json
import sys
from pathlib import Path

import numpy as np
from rang import cal_chain, core_ms
from rang.formats import caltable

BANDS = [(544, 571), (571, 580), (580, 853), (853, 912), (912, 925),
         (925, 962), (962, 1050), (1050, 1088)]  # fmt: skip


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


def main(r, ms):
    r = Path(r)
    with core_ms.open_table(str(Path(ms) / "SPECTRAL_WINDOW")) as t:
        nu = np.asarray(t.getcol("CHAN_FREQ"))[0]
    rd, cd = r / "rang-run" / "calibrate", r / "casa" / "tables"
    T = {(s, n): caltable.read(d / n) for s, d in (("rang", rd), ("casa", cd))
         for n in ("B", "Kcross", "Xf")}  # fmt: skip
    xr, xc = first_unflagged(T["rang", "Xf"]), first_unflagged(T["casa", "Xf"])
    d = np.degrees(np.angle(xr / xc))
    kept = kept_mask(T["rang", "B"], T["rang", "Xf"], nu.size)
    out = {"nchan": int(nu.size), "kept_channels": int(kept.sum())}
    absd = np.abs(d)
    out["xf_all"] = stats(absd)
    out["xf_kept"] = stats(np.where(kept, absd, np.nan))
    sel = (nu >= 853e6) & (nu < 912e6)
    out["over2_kept_853_912"] = int((kept & sel & (absd > 2)).sum())
    out["over2_kept"] = int((kept & (absd > 2)).sum())
    bands = {}
    for lo, hi in BANDS:
        m = (nu >= lo * 1e6) & (nu < hi * 1e6) & kept & np.isfinite(d)
        bands[f"{lo}-{hi}"] = {
            "abs": stats(absd[m]),
            "signed_median": float(np.median(d[m])) if m.any() else None,
            "b_flagged_ants_rang_median": None,
        }
    # Kcross delays
    kx = {}
    for s in ("rang", "casa"):
        t = T[s, "Kcross"]
        p = np.asarray(t.params, float)
        f = np.asarray(t.flags, bool)
        kx[s] = {
            "shape": list(p.shape),
            "unflagged_values_ns": sorted({round(float(v), 6) for v in p[~f]}),
        }
    out["kcross"] = kx
    # straight line through dXf on kept channels (unwrapped, signed)
    m = kept & np.isfinite(d)
    a, b0 = np.polyfit((nu[m] - nu[m].mean()) / 1e6, d[m], 1)
    out["dxf_linear_fit"] = {
        "slope_deg_per_MHz": float(a),
        "equivalent_delay_ns": float(a / 360.0 / 1e6 * 1e9),
        "offset_deg_at_mean": float(b0),
        "mean_MHz": float(nu[m].mean() / 1e6),
        "residual_abs": stats(np.abs(d[m] - (a * (nu[m] - nu[m].mean()) / 1e6 + b0))),
    }
    # B: flagged antennas per channel (all slots, receptor 0 and 1)
    for s in ("rang", "casa"):
        t = T[s, "B"]
        f = np.asarray(t.flags, bool)  # (rows, chan, receptor)
        nrows = f.shape[0]
        per_chan = f.any(axis=2).sum(axis=0)  # rows flagged per channel
        for lo, hi in BANDS:
            mb = (nu >= lo * 1e6) & (nu < hi * 1e6)
            bands[f"{lo}-{hi}"][f"b_rows_flagged_{s}_median"] = (
                float(np.median(per_chan[mb])) if mb.any() else None
            )
        out[f"b_rows_{s}"] = nrows
    for v in bands.values():
        v.pop("b_flagged_ants_rang_median")
    out["bands"] = bands
    out["dxf_signed_853_912_by_2MHz"] = [
        [lo, float(np.median(d[(nu >= lo * 1e6) & (nu < (lo + 2) * 1e6) & m]))
         if ((nu >= lo * 1e6) & (nu < (lo + 2) * 1e6) & m).any() else None]
        for lo in range(845, 925, 2)
    ]  # fmt: skip
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
