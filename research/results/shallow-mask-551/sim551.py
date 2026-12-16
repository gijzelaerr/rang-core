# SPDX-License-Identifier: MIT
"""#551 cut field (research/shallow-mask-551.md, amendment 1): 200 points at
3-300 sigma, one 30 px Gaussian holding 30 % of the flux, then a constant
phase error with |g - 1| = 2 % on 8 antennas. Usage: sim551.py SEED OUT.ms"""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from rang import core_ms_write as tables

ROOT = Path(__file__).resolve().parents[3]
SIGMA = 20e-6
SIZE = 1024


def main(seed, out):
    rng = np.random.default_rng(seed)
    half, third = SIZE / 3.0, SIZE / 6.0
    flux = np.exp(rng.uniform(math.log(3 * SIGMA), math.log(300 * SIGMA), 200))
    pos = rng.uniform(-half, half, (200, 2))
    comps = [
        {"dx": float(x), "dy": float(y), "flux": float(f), "kind": "point"}
        for (x, y), f in zip(pos, flux, strict=True)
    ]
    gx, gy = rng.uniform(-third, third, 2)
    gflux = 0.3 / 0.7 * float(flux.sum())
    comps.append(
        {
            "dx": float(gx),
            "dy": float(gy),
            "flux": gflux,
            "kind": "gaussian",
            "fwhm_arcsec": 45.0,
        }
    )
    sky = Path(out).with_suffix(".sky.json")
    sky.write_text(json.dumps(comps), encoding="utf-8", newline="\n")
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "examples/gemclean_bench_simulate.py"),
            str(out),
            "--sky",
            "none",
            "--sky-override",
            str(sky),
            "--size",
            str(SIZE),
            "--dec",
            "-45",
            "--noise-seed",
            str(seed + 1000),
            "--catalogue",
            str(Path(out).with_suffix(".meta.json")),
        ],
        check=True,
    )
    grng = np.random.default_rng(seed + 2000)
    ants = np.sort(grng.choice(np.arange(1, 64), 8, replace=False))
    phi = np.zeros(64)
    phi[ants] = 2 * math.asin(0.01) * grng.choice([-1.0, 1.0], 8)
    g = np.exp(1j * phi)
    t = tables.table(str(out), readonly=False)
    step = 200_000
    for r0 in range(0, t.nrows(), step):
        n = min(step, t.nrows() - r0)
        a1 = t.getcol("ANTENNA1", r0, n)
        a2 = t.getcol("ANTENNA2", r0, n)
        d = t.getcol("DATA", r0, n)
        d *= (g[a1] * np.conj(g[a2])).astype(np.complex64)[:, None, None]
        t.putcol("DATA", d, r0, n)
    t.close()
    truth = {
        "seed": seed,
        "sigma_jy": SIGMA,
        "size": SIZE,
        "scale_arcsec": 1.5,
        "points": [[c["dx"], c["dy"], c["flux"]] for c in comps[:-1]],
        "gaussian": {"dx": gx, "dy": gy, "flux": gflux, "fwhm_px": 30.0},
        "gain_antennas": ants.tolist(),
        "gain_phase_rad": phi[ants].tolist(),
    }
    Path(out).with_suffix(".truth.json").write_text(
        json.dumps(truth, indent=1), encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
