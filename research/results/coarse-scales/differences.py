# SPDX-License-Identifier: MIT
"""differences.py: post hoc (2026-12-07), not part of the frozen rule of research/coarse-scales.md.

The rms and the largest absolute value of (arm - control) on the restored images of each set, and
of the f64 control less the f32 control (two runs of one setting that differ in precision), in Jy
and in units of the control's residual rms: over the whole image, on source (discs of 2 FWHM on
the true Gaussians and of 6 pixels on the true points) and off source (the rest). Reads
$CS_OUT/runs and score-<SET>.json; writes $CS_OUT/differences.json.
"""

import json
import os
from pathlib import Path

import numpy as np
from astropy.io import fits

O = Path(os.environ.get("CS_OUT", "D:/rang/tmp/20261207-coarse-scales"))
TRUTH = os.environ.get(
    "CS_TRUTH", "D:/rang/outputs/20261103-gemclean-heldout/sim/data/h4.json"
)


def image(arm):
    with fits.open(O / "runs" / arm / "g-image.fits") as h:
        return np.asarray(h[0].data, dtype=np.float64).squeeze()


def on_source():
    truth = json.loads(Path(TRUTH).read_text())
    n, cell = truth["image"]["size"], truth["image"]["scale_arcsec"]
    yy, xx = np.mgrid[0:n, 0:n]
    m = np.zeros((n, n), dtype=bool)
    for c in truth["components"]:
        r = 2 * c["fwhm_arcsec"] / cell if c["kind"] == "gaussian" else 6.0
        m |= (xx - c["x"]) ** 2 + (yy - c["y"]) ** 2 <= r * r
    return m


def main():
    pairs = [(f"{s}-{r}", f"{s}-c") for s in "PDA" for r in ("13", "6")]
    pairs.append(("D-c", "P-c"))
    source = on_source()
    out = {"on_source_pixel_fraction": float(source.mean())}
    for arm, control in pairs:
        score = json.loads((O / f"score-{control[0]}.json").read_text())
        sigma = score["arms"][control]["residual_rms"]
        d = image(arm) - image(control)
        row = {"control_residual_rms_jy": sigma}
        for name, part in (("all", d), ("on", d[source]), ("off", d[~source])):
            rms, peak = float(np.sqrt(np.mean(part * part))), float(np.abs(part).max())
            row[name] = {
                "rms_jy": rms,
                "max_abs_jy": peak,
                "rms_sigma": rms / sigma,
                "max_abs_sigma": peak / sigma,
            }
        out[f"{arm} minus {control}"] = row
        print(
            f"| {arm} - {control} | "
            + " | ".join(
                f"{row[k]['rms_sigma']:.3f} | {row[k]['max_abs_sigma']:.2f}"
                for k in ("all", "off", "on")
            )
            + " |"
        )
    (O / "differences.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
