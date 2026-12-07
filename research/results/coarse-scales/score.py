# SPDX-License-Identifier: MIT
"""score.py SET: rule 1 of research/coarse-scales.md (section 3) for one set of three arms.

    score.py P|D|A

Reads $CS_OUT/runs/<SET>-{c,13,6}/g-{image,model,residual}.fits and g-report.json, and the truth
(h4.json: 30 points and 31 circular Gaussians, pixel (x, y) is array index [y, x], as
research/results/g5-multiscale-scripts/score.py reads it). The truth convolved with the restoring
beam is analytic: a point of flux S is S times the beam (Jy/beam); a Gaussian of covariance C is
S sqrt(|B| / |B + C|) times a Gaussian of covariance B + C, B the beam's covariance (BMAJ, BMIN,
BPA of the control's header, north through east). Writes $CS_OUT/score-<SET>.json.

Rule 1, as frozen: summed model flux within 0.5 % of the control's; rms of (restored - truth
convolved with the beam) at most 1.05 times the control's. The rms is over the whole image.
Reported beside it, not gated: the same rms over the central 2N/3, inside the Gaussians'
apertures (discs of 2 FWHM) and outside them, the residual's rms, and rule 3's loops per scale.
"""

import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

O = Path(os.environ.get("CS_OUT", "D:/rang/tmp/20261207-coarse-scales"))
TRUTH = os.environ.get(
    "CS_TRUTH", "D:/rang/outputs/20261103-gemclean-heldout/sim/data/h4.json"
)
K = 2 * math.sqrt(2 * math.log(2))


def img(path):
    with fits.open(path) as h:
        return np.asarray(h[0].data, dtype=np.float64).squeeze(), h[0].header


def beam_covariance(header, east_sign):
    """The restoring beam's covariance in pixels, axes (x, y)."""
    pix = abs(float(header["CDELT1"]))
    a, b = float(header["BMAJ"]) / pix / K, float(header["BMIN"]) / pix / K
    pa = math.radians(float(header["BPA"]))
    # The major axis points from north (+y) towards east.
    u = np.array([east_sign * math.sin(pa), math.cos(pa)])
    v = np.array([-u[1], u[0]])
    return a * a * np.outer(u, u) + b * b * np.outer(v, v)


def truth_restored(components, n, scale_arcsec, cov_b):
    out = np.zeros((n, n))
    for c in components:
        cov = cov_b.copy()
        if c["kind"] == "gaussian":
            s = c["fwhm_arcsec"] / scale_arcsec / K
            cov = cov + s * s * np.eye(2)
        peak = c["flux"] * math.sqrt(np.linalg.det(cov_b) / np.linalg.det(cov))
        inv = np.linalg.inv(cov)
        r = int(math.ceil(8 * math.sqrt(max(cov[0, 0], cov[1, 1])))) + 1
        x0, y0 = int(round(c["x"])), int(round(c["y"]))
        xs = np.arange(max(0, x0 - r), min(n, x0 + r + 1))
        ys = np.arange(max(0, y0 - r), min(n, y0 + r + 1))
        dx, dy = np.meshgrid(xs - c["x"], ys - c["y"])
        q = inv[0, 0] * dx * dx + 2 * inv[0, 1] * dx * dy + inv[1, 1] * dy * dy
        out[ys[0] : ys[-1] + 1, xs[0] : xs[-1] + 1] += peak * np.exp(-0.5 * q)
    return out


def rms(x):
    return float(np.sqrt(np.mean(x * x)))


def main():
    kind = sys.argv[1]
    truth = json.loads(Path(TRUTH).read_text())
    comps = truth["components"]
    n, cell = truth["image"]["size"], truth["image"]["scale_arcsec"]
    yy, xx = np.mgrid[0:n, 0:n]
    aperture = np.zeros((n, n), dtype=bool)
    for c in comps:
        if c["kind"] == "gaussian":
            r = 2 * c["fwhm_arcsec"] / cell
            aperture |= (xx - c["x"]) ** 2 + (yy - c["y"]) ** 2 <= r * r
    centre = np.zeros((n, n), dtype=bool)
    centre[n // 6 : 5 * n // 6, n // 6 : 5 * n // 6] = True
    walls = {}
    for line in (O / "runs.tsv").read_text().splitlines():
        name, rc, wall, stamp, _ = line.split("\t")
        walls[name] = {"rc": int(rc), "wall_s": float(wall), "ended": stamp}
    arms, beams = {}, {}
    reference = None
    for lattice in ("c", "13", "6"):
        arm = f"{kind}-{lattice}"
        d = O / "runs" / arm
        restored, head = img(d / "g-image.fits")
        model, _ = img(d / "g-model.fits")
        residual, _ = img(d / "g-residual.fits")
        beams[arm] = [float(head[k]) for k in ("BMAJ", "BMIN", "BPA")]
        east = -1.0 if float(head["CDELT1"]) < 0 else 1.0
        if reference is None:
            cov_b = beam_covariance(head, east)
            reference = truth_restored(comps, n, cell, cov_b)
            # The other handedness of BPA must fit worse (a check of the convention).
            other = truth_restored(comps, n, cell, beam_covariance(head, -east))
            flipped = rms(restored - other)
        diff = restored - reference
        rep = json.loads((d / "g-report.json").read_text())
        ms = rep["multiscale"]
        arms[arm] = {
            "model_flux_jy": float(model.sum()),
            "rms_restored_minus_truth": rms(diff),
            "rms_central": rms(diff[centre]),
            "rms_in_apertures": rms(diff[aperture]),
            "rms_outside_apertures": rms(diff[~aperture]),
            "max_abs_restored_minus_truth": float(np.abs(diff).max()),
            "residual_rms": rms(residual),
            "end": ms["end"],
            "stop": rep["run"]["stop"],
            "major_cycles": rep["run"]["major_cycles"],
            "components": rep["run"]["components"],
            "sub_minor_loops": ms["sub_minor_loops"],
            "single": bool(ms.get("single", False)),
            "lattice_rule": ms.get("lattice_rule"),
            "scales": [
                {
                    "scale_px": s["scale_pixels"],
                    "lattice_step": s.get("lattice_step", 1),
                    "components": s["components"],
                    "flux_jy": s["flux"],
                    "sub_minor_loops": s["sub_minor_loops"],
                }
                for s in ms["scales"]
            ],
            "seconds_reported": rep["seconds"],
            **walls.get(arm, {}),
        }
    control = arms[f"{kind}-c"]
    verdicts = {}
    for lattice in ("13", "6"):
        a = arms[f"{kind}-{lattice}"]
        flux = a["model_flux_jy"] / control["model_flux_jy"] - 1
        ratio = a["rms_restored_minus_truth"] / control["rms_restored_minus_truth"]
        loops = []
        for s, c in zip(a["scales"], control["scales"]):
            rise = (
                s["sub_minor_loops"] / c["sub_minor_loops"] - 1
                if c["sub_minor_loops"]
                else None
            )
            loops.append(
                {
                    "scale_px": s["scale_px"],
                    "control": c["sub_minor_loops"],
                    "arm": s["sub_minor_loops"],
                    "rise": rise,
                    "over_20_percent": (rise is not None and rise > 0.2)
                    or (rise is None and s["sub_minor_loops"] > 0),
                }
            )
        verdicts[lattice] = {
            "flux_relative_to_control": flux,
            "flux_pass": abs(flux) <= 0.005,
            "rms_ratio_to_control": ratio,
            "rms_pass": ratio <= 1.05,
            "rule_1_pass": abs(flux) <= 0.005 and ratio <= 1.05,
            "rms_ratio_central": a["rms_central"] / control["rms_central"],
            "rms_ratio_in_apertures": a["rms_in_apertures"]
            / control["rms_in_apertures"],
            "rms_ratio_outside_apertures": a["rms_outside_apertures"]
            / control["rms_outside_apertures"],
            "loops_rule_3": loops,
        }
    lattice_used = sum(
        s["components"]
        for s, t in zip(control["scales"], arms[f"{kind}-6"]["scales"])
        if t["lattice_step"] > 1
    )
    out = {
        "set": kind,
        "truth_flux_jy": sum(c["flux"] for c in comps),
        "beams_bmaj_bmin_bpa_deg": beams,
        "beams_equal": len({tuple(b) for b in beams.values()}) == 1,
        "bpa_check": {
            "rms_control": control["rms_restored_minus_truth"],
            "rms_control_other_handedness": flipped,
            "ok": flipped > control["rms_restored_minus_truth"],
        },
        "control_components_at_scales_the_s6_lattice_restricts": lattice_used,
        "arms": arms,
        "verdicts": verdicts,
    }
    (O / f"score-{kind}.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"beams_equal": out["beams_equal"], "bpa": out["bpa_check"]}))
    for arm, a in arms.items():
        print(
            arm,
            f"model {a['model_flux_jy']:.5f} Jy, rms {a['rms_restored_minus_truth']:.4e},"
            f" central {a['rms_central']:.4e}, loops {a['sub_minor_loops']},"
            f" components {a['components']}, end {a['end']}, wall {a.get('wall_s')}",
        )
        print(
            "  ",
            [
                (
                    round(s["scale_px"]),
                    s["lattice_step"],
                    s["components"],
                    s["sub_minor_loops"],
                )
                for s in a["scales"]
            ],
        )
    for lattice, v in verdicts.items():
        print(
            lattice,
            f"flux {v['flux_relative_to_control']:+.4%} ({v['flux_pass']}),"
            f" rms x{v['rms_ratio_to_control']:.4f} ({v['rms_pass']}),"
            f" rule 1 {'PASS' if v['rule_1_pass'] else 'FAIL'}",
        )


if __name__ == "__main__":
    main()
