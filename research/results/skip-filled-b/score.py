#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""skip-filled-b (issue #92, research/skip-filled-b.md sections 4-5): UHF gate
run D's (or H's) Xf and Df, `skip_filled_b` off and on, against CASA
6.7.6.14's, on the channels unflagged in both arms.

- off: rang's stored tables (R/rang-run/calibrate).
- on: the branch's `cal_chain._skip_filled_b` (the function the run calls
  after the Xf and Df solves) on the stored Xf and Df, with the stored B and
  `fillgaps` 0 (`b_filled` empty), the any-antenna rule.
- on-all (secondary): the all-antennas rule (a channel where every live
  receptor is interpolated), flagged with `cal_pol.flag_channels`.
- control: off, scored only on the channels the on arm keeps.

The metrics are the gate's (`e2_score3b.scores`, through `e2n_score3b`):
Xf |arg(x_rang / x_CASA)| per channel on each arm's first unflagged row;
Df |(d_p,i + conj d_q,j)_rang - (...)_CASA| over antenna pairs and hands.

    python score.py R MS LABEL   -> JSON on stdout
"""

import json
import sys
from pathlib import Path

import numpy as np

# The installed wheel's rang (with its extension), imported before
# e2avg_common puts the checkout's python/ first on the path.
from rang import cal_chain, cal_pol, core_ms

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "research" / "results" / "e2-average-time"))

import e2avg_common as C
from e2avg_luno import _first_unflagged

GATE = {  # uhf-gate.md, the 3b Xf rows as read
    "D": {"n": 3597, "median": 0.179, "p95": 10.7},
    "H": {"n": 3605, "median": 0.695, "p95": 5.33},
}
BANDS = [(544, 571), (571, 580), (580, 900), (900, 925), (925, 962),
         (962, 1050), (1050, 1088)]  # fmt: skip


def xf_deg(xr, xc):
    return np.degrees(np.abs(np.angle(_first_unflagged(xr) / _first_unflagged(xc))))


def df_stats(dr, dc):
    """e2_score3b's Df measure, verbatim."""
    pa, fa, pb, fb, _, _ = C.matched(dr, dc)
    diffs = []
    for p in range(pa.shape[0]):
        for q in range(pa.shape[0]):
            if p == q:
                continue
            for i, j in ((0, 1), (1, 0)):
                ok = ~fa[p, :, i] & ~fa[q, :, j] & ~fb[p, :, i] & ~fb[q, :, j]
                ga = pa[p, :, i] + np.conj(pa[q, :, j])
                gb = pb[p, :, i] + np.conj(pb[q, :, j])
                diffs.append(np.abs(ga - gb)[ok])
    return {
        "abs": C.stats(np.concatenate(diffs)),
        "flags_differ": int((fa != fb).sum()),
    }


def by_band(nu, xd):
    out = {}
    for lo, hi in BANDS:
        m = (nu >= lo * 1e6) & (nu < hi * 1e6)
        out[f"{lo}-{hi}"] = C.stats(xd[m])
    return out


def main(r, ms, label):
    r = Path(r)
    with core_ms.open_table(str(Path(ms) / "SPECTRAL_WINDOW")) as t:
        nu = np.asarray(t.getcol("CHAN_FREQ"))[0]
    rd, cd = r / "rang-run" / "calibrate", r / "casa" / "tables"
    b, xr, xc = C.table(rd / "B"), C.table(rd / "Xf"), C.table(cd / "Xf")
    dr, dc = C.table(rd / "Df"), C.table(cd / "Df")
    tables = {"B": {"table": b, "type": "B"}}

    def on(table, name):
        term = {"name": name, "preapply": ["B"], "skip_filled_b": True}
        step = {}
        return cal_chain._skip_filled_b(table, term, tables, {}, step), step

    xr_on, xstep = on(xr, "Xf")
    dr_on, dstep = on(dr, "Df")
    mask = np.zeros(nu.size, bool)
    mask[xstep["skip_filled_b"]["channels"]] = True
    flags = np.asarray(b.flags, bool)
    live = ~flags.all(axis=1, keepdims=True)
    interp = flags & live
    mask_all = interp.sum(axis=(0, 2)) == live.sum()
    xr_all, _ = cal_pol.flag_channels(xr, mask_all)
    dr_all, _ = cal_pol.flag_channels(dr, mask_all)

    off = xf_deg(xr, xc)
    on_ = xf_deg(xr_on, xc)
    on_all = xf_deg(xr_all, xc)
    kept = np.isfinite(on_)
    control = np.where(kept, off, np.nan)
    big = np.isfinite(off) & (off > 2)
    s = {k: C.stats(v) for k, v in
         (("off", off), ("on", on_), ("on_all", on_all), ("control", control))}  # fmt: skip
    g = GATE.get(label)
    valid = None
    if g:
        valid = bool(
            s["off"]["n"] == g["n"]
            and round(s["off"]["median"], 3) == g["median"]
            and float(f"{s['off']['p95']:.3g}") == g["p95"]
        )
    on_st = s["on"]
    if on_st["p95"] <= 1.0 and on_st["median"] <= 0.5:
        outcome = "A"
    elif on_st["p95"] <= 2.0 and on_st["median"] <= 0.5:
        outcome = "B"
    else:
        outcome = "C"
    frac = on_st["n"] / s["off"]["n"]
    out = {
        "label": label,
        "run": str(r),
        "nchan": int(nu.size),
        "mask_any": {
            "count": int(mask.sum()),
            "channels": np.flatnonzero(mask).tolist(),
        },
        "mask_all_count": int(mask_all.sum()),
        "xf": s,
        "xf_newly_flagged": xstep["skip_filled_b"]["newly_flagged"],
        "df_newly_flagged": dstep["skip_filled_b"]["newly_flagged"],
        "validity_off_reproduces_gate": valid,
        "control_equals_on": bool(np.array_equal(control, on_, equal_nan=True)),
        "outcome": outcome,
        "kept_fraction": frac,
        "by_excision": bool(frac < 0.75),
        "over_2deg_off": int(big.sum()),
        "over_2deg_removed": int((big & ~kept).sum()),
        "over_2deg_kept": int((big & kept).sum()),
        "over_2deg_kept_channels_mhz": [
            round(float(f) / 1e6, 3) for f in nu[big & kept]
        ],
        "removed_by_band": {
            f"{lo}-{hi}": int(
                (np.isfinite(off) & ~kept & (nu >= lo * 1e6) & (nu < hi * 1e6)).sum()
            )
            for lo, hi in BANDS
        },
        "xf_by_band_off": by_band(nu, off),
        "xf_by_band_on": by_band(nu, on_),
        "df": {
            "off": df_stats(dr, dc),
            "on": df_stats(dr_on, dc),
            "on_all": df_stats(dr_all, dc),
        },
    }
    for arm in ("off", "on", "on_all"):
        a = out["df"][arm]["abs"]
        out["df"][arm]["row_met"] = bool(a["median"] <= 1e-3 and a["p95"] <= 5e-3)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
