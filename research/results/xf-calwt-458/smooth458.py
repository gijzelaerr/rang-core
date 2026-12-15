#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Issue #458, research/xf-calwt-458.md section 3: the smoothness read.

Each Xf table's first unflagged row (score458's convention), the channel to
channel phase step |arg(x[j+1] / x[j])| in degrees over pairs of adjacent
kept channels (skip_filled_b's kept set from H's stored rang B, as
score458). Reported per arm on the 873-877 MHz window and on the
reference band 580-853 MHz, with the frozen reading of section 3.

    python smooth458.py GATE_R RUN MS  -> JSON on stdout

GATE_R is H's gate root (rang-run/calibrate, casa/tables); RUN is the
xf-h-458 run root (rarms/<arm>/Xf); MS any MS with H's SPECTRAL_WINDOW
(the run's h3c286.ms copy was deleted after the arms).
"""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "xf-h-458"))

WINDOW = (873e6, 877e6)
REFERENCE = (580e6, 853e6)


def steps(x, nu, kept, band):
    """|arg(x[j+1]/x[j])| (deg) for adjacent channels both kept, finite and
    with nu[j] in band."""
    j = np.arange(x.size - 1)
    ok = kept[:-1] & kept[1:] & np.isfinite(x[:-1]) & np.isfinite(x[1:])
    ok &= (nu[:-1] >= band[0]) & (nu[:-1] < band[1])
    with np.errstate(invalid="ignore"):
        s = np.abs(np.degrees(np.angle(x[1:] / x[:-1])))
    return s[j[ok]]


def read(x, nu, kept):
    import score458

    w, r = steps(x, nu, kept, WINDOW), steps(x, nu, kept, REFERENCE)
    p99 = float(np.percentile(r, 99)) if r.size else float("nan")
    return {"window": score458.stats(w), "reference": score458.stats(r),
            "reference_p99": p99,
            "window_max_over_reference_p99": float(w.max() / p99)
            if w.size and p99 > 0 else None}  # fmt: skip


def main(gate_r, run, ms):
    import score458
    from rang import core_ms
    from rang.formats import caltable

    gate_r, run = Path(gate_r), Path(run)
    with core_ms.open_table(str(Path(ms) / "SPECTRAL_WINDOW")) as t:
        nu = np.asarray(t.getcol("CHAN_FREQ"))[0]
    rd, cd = gate_r / "rang-run" / "calibrate", gate_r / "casa" / "tables"
    xr_t = caltable.read(rd / "Xf")
    kept = score458.kept_mask(caltable.read(rd / "B"), xr_t, nu.size)
    tables = {"stored-rang": xr_t, "stored-casa": caltable.read(cd / "Xf")}
    for d in sorted((run / "rarms").glob("*-*")):
        tables[d.name] = caltable.read(d / "Xf")
    out = {"kept_channels": int(kept.sum()), "arms": {}}
    for name, t in tables.items():
        out["arms"][name] = read(score458.first_unflagged(t), nu, kept)
    # Frozen reading (section 3): S1 the calwt arm has no feature in the
    # window, S2 the off arm has one, S3 stored CASA has none.
    on, off = out["arms"].get("rang-calwt"), out["arms"].get("rang-gate")
    casa = out["arms"]["stored-casa"]
    ratio = "window_max_over_reference_p99"
    out["reading"] = {
        "S1_calwt_smooth": bool(on and on[ratio] is not None and on[ratio] <= 2),
        "S2_off_feature": bool(off and off[ratio] is not None and off[ratio] > 2),
        "S3_casa_smooth": bool(casa[ratio] is not None and casa[ratio] <= 2),
    }
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(*sys.argv[1:]))
