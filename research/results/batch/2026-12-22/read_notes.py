# SPDX-License-Identifier: MIT
"""The options' own readings of the batch run of 2026-12-22 (nash, eso137-l),
each by its note's frozen rule, on the arms' final images
(README.md in this folder gives the rules and the outcome).

    python read_notes.py ROOT > notes.json

ROOT is the run root (ROOT/eso137-l/<arm>/). Per arm: the robust rms
(1.4826 x MAD) of the whole final residual (MFS), the image_terms record
at defaults' compact sources, the flagged fraction from arm.json, and for
`defaults` and `on-vdiff-reweight` the robust rms of a Stokes V dirty image
when ROOT/eso137-l/<arm>/v-dirty-image.fits exists (made by vimage.sh).

Needs numpy and astropy; imports tools/image_terms.py from the checkout.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "tools"))
import image_terms  # noqa: E402

PREFIX = "eso137-lband-B.ms.snel-run/selfcal/ESO137-001/final/image"


def robust(a):
    a = a[np.isfinite(a)]
    return float(1.4826 * np.median(abs(a - np.median(a))))


def main(root):
    entry = Path(root) / "eso137-l"
    arms = sorted(p.name for p in entry.iterdir() if (p / "arm.json").exists())
    base, off = image_terms.measure(entry / "defaults" / PREFIX)
    spots = [tuple(p) for p in base["spots"]]
    out = {}
    for arm in arms:
        folder = entry / arm
        record = json.loads((folder / "arm.json").read_text(encoding="utf-8"))
        row = {
            "failed": record.get("failed"),
            "flagged": (record.get("flagged") or {}).get("all"),
            "seconds": {k: v["seconds"] for k, v in record["stages"].items()},
        }
        if not record.get("failed"):
            _, residual, _ = image_terms.products(folder / PREFIX)
            row["residual_robust_rms_ujy"] = robust(image_terms.load(residual)) * 1e6
            terms, _ = image_terms.measure(folder / PREFIX, spots=spots, off=off)
            row["spot_values_jy"] = terms["spot_values_jy"]
        vdirty = folder / "v-dirty-image.fits"
        if vdirty.exists():
            row["v_robust_rms_ujy"] = robust(image_terms.load(vdirty)) * 1e6
        out[arm] = row
    ref = out["defaults"]

    def rel(arm, key, against="defaults"):
        a, b = out.get(arm, {}).get(key), out.get(against, {}).get(key)
        return None if a is None or b is None else a / b - 1

    def flux_median(arm, against="defaults"):
        a = out.get(arm, {}).get("spot_values_jy")
        b = out[against].get("spot_values_jy")
        if not a or not b:
            return None
        return float(np.median([abs(x / y - 1) for x, y in zip(a, b, strict=True)]))

    def three_way(change, better, worse):
        if change is None:
            return "not read (arm missing or failed)"
        return "better" if change <= better else "worse" if change > worse else "null"

    readings = {}
    # phase-lsq-428.md section 4: against average_freq alone; one field.
    c = rel("on-phase-lsq", "residual_robust_rms_ujy", "on-phase-lsq-base")
    readings["phase-lsq"] = {
        "rms_change": c,
        "reading": three_way(c, -0.01, 0.01),
        "rule": "phase-lsq-428.md s4 vs on-phase-lsq-base",
    }
    # sp-phase-from-ap-533.md section 4: residual robust rms and selfcal time.
    c = rel("on-sp-phase-least-squares", "residual_robust_rms_ujy")
    sp_t = out.get("on-sp-phase-least-squares", {}).get("seconds", {}).get("selfcal")
    readings["sp-phase-least-squares"] = {
        "rms_change": c,
        "selfcal_seconds": sp_t,
        "selfcal_seconds_defaults": ref["seconds"].get("selfcal"),
        "reading": three_way(c, -0.01, 0.01),
        "rule": "sp-phase-from-ap-533.md s4 vs defaults",
    }
    # antenna-outliers-186.md section 4: rms 1 % lower at <= 2 % more flagged.
    c = rel("on-antenna-outliers", "residual_robust_rms_ujy")
    fa = out.get("on-antenna-outliers", {}).get("flagged")
    extra = None if fa is None or ref["flagged"] is None else fa - ref["flagged"]
    readings["antenna-outliers"] = {
        "rms_change": c,
        "extra_flagged_fraction": extra,
        "reading": "not read"
        if c is None or extra is None
        else "better"
        if c <= -0.01 and extra <= 0.02
        else "null",
        "rule": "antenna-outliers-186.md s4 vs defaults",
    }
    # vdiff-reweight-417.md section 4: V noise -2 % and median compact flux <= 1 %.
    # The pipeline images with unit weights on this entry (data.weights:
    # uniform), so the option's weights reach no pipeline image: V noise and
    # compact flux are read on dirty V and I images made from each arm's MS
    # with its own weights (vimage.sh, iimage.sh), I at defaults' compact
    # peaks of its dirty I image.
    c = rel("on-vdiff-reweight", "v_robust_rms_ujy")
    f = None
    base_i = entry / "defaults" / "i-dirty-image.fits"
    arm_i = entry / "on-vdiff-reweight" / "i-dirty-image.fits"
    if base_i.exists() and arm_i.exists():
        bi, ai = image_terms.load(base_i), image_terms.load(arm_i)
        peaks = image_terms.compact_peaks(bi, robust(bi))
        f = float(
            np.median([abs(ai[y, x] / bi[y, x] - 1) for y, x in peaks])
        )
        out["on-vdiff-reweight"]["i_dirty_compact"] = {
            "peaks": [[int(y), int(x)] for y, x in peaks],
            "defaults_jy": [float(bi[y, x]) for y, x in peaks],
            "arm_jy": [float(ai[y, x]) for y, x in peaks],
        }
    readings["vdiff-reweight"] = {
        "v_rms_change": c,
        "median_compact_flux_change": f,
        "reading": "not read"
        if c is None or f is None
        else "better"
        if c <= -0.02 and f <= 0.01
        else "null",
        "rule": "vdiff-reweight-417.md s4 vs defaults",
    }
    c = rel("on-galactic-hi-cal", "residual_robust_rms_ujy")
    readings["galactic-hi-cal"] = {
        "rms_change": c,
        "reading": "no frozen batch rule in research/l1-line-gate.md",
    }
    json.dump({"arms": out, "readings": readings}, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main(sys.argv[1])
