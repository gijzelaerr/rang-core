# SPDX-License-Identifier: MIT
"""Issue #539 check (research/grid-align-539.md section 3): nearest regrid
onto CARACal's common grid (A) against the grid at the mean factor (M), and a
linear regrid (L, reference), on the #226 simulation (ratio 1).

    python sim539.py case W FWHM RUN      # W 26123 or 3265 (Hz)
    python sim539.py score RUN/case-*.json OUT.json

Run with the repo's `python/` on PYTHONPATH and an extension built from the
branch.
"""

import importlib.util
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np
from rang import line_regrid

_path = Path(__file__).resolve().parents[1] / "gridder-doppler-226" / "sim226.py"
_spec = importlib.util.spec_from_file_location("sim226", _path)
s226 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s226)


def grid(ms, align):
    n, start, width = line_regrid.common_grid(str(ms), "BARY", None, align)
    return int(n), line_regrid._quantity(start)[0], line_regrid._quantity(width)[0]


def case(wkey, fwhm_ch, run):
    run = Path(run) / f"w{wkey}-f{fwhm_ch}"
    run.mkdir(parents=True, exist_ok=True)
    w = s226.WIDTHS[wkey]
    uvw, a1, a2, times, xyz, ra = s226.track()
    off = s226.OFFSET_PX * s226.STEP
    n_lm = math.sqrt(1 - 2 * off * off)
    geo = uvw[:, 0] * off + uvw[:, 1] * off + uvw[:, 2] * (n_lm - 1)
    nin = s226.NCHAN_IN
    freq0 = s226.F_NOMINAL + w * (np.arange(nin) - nin // 2)
    zeros = np.zeros((len(uvw), nin, 2))
    ms = s226.write_ms(run / "line.ms", uvw, a1, a2, times, xyz, ra, freq0, w, zeros)
    k = line_regrid.row_factors(str(ms), "BARY")
    freq = s226.F_NOMINAL / float(np.median(k)) + w * (np.arange(nin) - nin // 2)
    ms = s226.write_ms(run / "line.ms", uvw, a1, a2, times, xyz, ra, freq, w, zeros)
    grids = {a: grid(ms, a) for a in ("extreme", "mean", "rms")}
    n, start, width = grids["extreme"]
    centres = start + width * np.arange(n)
    f_line = float(centres[n // 2] + 0.3 * width)
    sigma = fwhm_ch * width / (2 * math.sqrt(2 * math.log(2)))
    lo = (freq[None, :] - w / 2) * k[:, None]
    hi = (freq[None, :] + w / 2) * k[:, None]
    vis = s226.gauss_box(lo, hi, f_line, sigma) * np.exp(
        2j * math.pi * geo[:, None] * freq[None, :] / s226.C
    )
    rng = np.random.default_rng(s226.NOISE_SEED)
    noise = rng.standard_normal((len(uvw), nin, 2)) + 1j * rng.standard_normal(
        (len(uvw), nin, 2)
    )
    sets = {"line": np.stack([vis, vis], axis=-1), "noise": noise}
    arms = {
        "A": ("extreme", "nearest"),
        "M": ("mean", "nearest"),
        "L": ("extreme", "linear"),
        # Post hoc (note section 5): the rms alignment.
        "R": ("rms", "nearest"),
    }
    out = {
        "width_in_hz": w,
        "fwhm_channels": fwhm_ch,
        "f_line_hz": f_line,
        "factor_min": float(k.min()),
        "factor_max": float(k.max()),
        "factor_mean": float(k.mean()),
        "grids": {
            a: dict(zip(("nchan", "start_hz", "width_hz"), g)) for a, g in grids.items()
        },
        "arms": {},
    }
    cubes = {}
    for kind, data in sets.items():
        ms = s226.write_ms(
            run / f"{kind}.ms", uvw, a1, a2, times, xyz, ra, freq, w, data
        )
        for arm, (align, interp) in arms.items():
            n, start, width = grids[align]
            rg = run / f"{kind}-{arm}.ms"
            s226.regrid(ms, rg, start, width, n, interp)
            prefix = run / f"{kind}-{arm}"
            s226.gem(prefix, rg, ["-channels-out", str(n)])
            shutil.rmtree(rg)
            cube = s226.dirty(prefix, n)
            info = out["arms"].setdefault(
                arm, {"align": align, "interpolation": interp}
            )
            if kind == "line":
                cubes[arm] = cube
            else:
                c0 = s226.SIZE // 2
                box = cube[:, c0 - 32 : c0 + 32, c0 - 32 : c0 + 32]
                rms = box.std(axis=(1, 2))
                flat = box.reshape(n, -1)
                flat = flat - flat.mean(axis=1, keepdims=True)
                corr = [
                    float(
                        (flat[j] * flat[j + 1]).sum()
                        / math.sqrt((flat[j] ** 2).sum() * (flat[j + 1] ** 2).sum())
                    )
                    for j in range(n - 1)
                ]
                info["noise_mean"] = float(rms.mean())
                info["noise_adjacent_corr"] = float(np.mean(corr))
            for p in run.glob(f"{kind}-{arm}-*.fits"):
                p.unlink()
        shutil.rmtree(ms)
    pix = np.unravel_index(np.argmax(cubes["A"].sum(0)), cubes["A"].shape[1:])
    out["pixel"] = [int(i) for i in pix]
    for arm, cube in cubes.items():
        n, start, width = grids[arms[arm][0]]
        c = start + width * np.arange(n)
        info = out["arms"][arm]
        info["spectrum"] = cube[:, pix[0], pix[1]].tolist()
        info["truth"] = s226.gauss_box(
            c - width / 2, c + width / 2, f_line, sigma
        ).tolist()
    shutil.rmtree(run / "line.ms", ignore_errors=True)
    (run.parent / f"case-{run.name}.json").write_text(json.dumps(out, indent=1))
    print(f"{run.name}: done")


def score(paths, out):
    cases = {}
    for p in paths:
        c = json.loads(Path(p).read_text())
        row = {}
        for arm, info in c["arms"].items():
            g = c["grids"][info["align"]]
            view = {
                "truth": info["truth"],
                "grid": {
                    "start_hz": g["start_hz"],
                    "width_hz": g["width_hz"],
                    "nchan": g["nchan"],
                },
                "f_line_hz": c["f_line_hz"],
            }
            row[arm] = s226.metrics(view, info["spectrum"]) | {
                "noise_mean": info["noise_mean"],
                "noise_adjacent_corr": info["noise_adjacent_corr"],
            }
        cases[Path(p).stem.removeprefix("case-")] = row
    wide = [n for n in cases if n.startswith("w26123")]

    def rule(x):
        c1 = all(cases[n][x]["centroid_err_kms"] <= 0.05 for n in wide)
        c2 = all(
            r[x]["centroid_err_kms"] <= r["A"]["centroid_err_kms"] + 0.01
            and r[x]["E_prof"] <= 1.1 * r["A"]["E_prof"]
            and abs(r[x]["noise_mean"] / r["A"]["noise_mean"] - 1) <= 0.02
            and r[x]["noise_adjacent_corr"] <= r["A"]["noise_adjacent_corr"] + 0.05
            for r in cases.values()
            if x in r
        )
        return {"criterion_1": c1, "criterion_2": c2, "pass_1_2": c1 and c2}

    result = {"cases": cases, "M": rule("M")}
    if all("R" in r for r in cases.values()):
        result["R_post_hoc"] = rule("R")
    Path(out).write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k != "cases"}))


if __name__ == "__main__":
    if sys.argv[1] == "case":
        case(sys.argv[2], int(sys.argv[3]), sys.argv[4])
    elif sys.argv[1] == "score":
        score(sys.argv[2:-1], sys.argv[-1])
    else:
        raise SystemExit(__doc__)
