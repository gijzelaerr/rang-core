# SPDX-License-Identifier: MIT
"""differences.py: post hoc (2026-12-07), not part of the frozen rule of research/coarse-scales.md.

The rms and the largest absolute value of (arm - control) on the restored images of each set, and
of the f64 control less the f32 control (two runs of one setting that differ in precision), in Jy
and in units of the control's residual rms. Reads $CS_OUT/runs and score-<SET>.json; writes
$CS_OUT/differences.json.
"""

import json
import os
from pathlib import Path

import numpy as np
from astropy.io import fits

O = Path(os.environ.get("CS_OUT", "D:/rang/tmp/20261207-coarse-scales"))


def image(arm):
    with fits.open(O / "runs" / arm / "g-image.fits") as h:
        return np.asarray(h[0].data, dtype=np.float64).squeeze()


def main():
    pairs = [(f"{s}-{r}", f"{s}-c") for s in "PDA" for r in ("13", "6")]
    pairs.append(("D-c", "P-c"))
    out = {}
    for arm, control in pairs:
        score = json.loads((O / f"score-{control[0]}.json").read_text())
        sigma = score["arms"][control]["residual_rms"]
        d = image(arm) - image(control)
        rms, peak = float(np.sqrt(np.mean(d * d))), float(np.abs(d).max())
        out[f"{arm} minus {control}"] = {
            "rms_jy": rms,
            "max_abs_jy": peak,
            "control_residual_rms_jy": sigma,
            "rms_sigma": rms / sigma,
            "max_abs_sigma": peak / sigma,
        }
        print(
            f"{arm} minus {control}: rms {rms / sigma:.3f} sigma, max {peak / sigma:.2f} sigma"
        )
    (O / "differences.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
