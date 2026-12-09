# SPDX-License-Identifier: MIT
"""Issue #400: lightcurve snapshots at 2048 squared on the GPU and the CPU.

    python research/results/gpu-parity/pad_2048.py OUT.json [--repeats 3]

A synthetic MeerKAT snapshot (64 antennas of data/meerkat.itrf.txt, 8 dumps
of 8 s, 16 channels of 1.28-1.43 GHz, Dec -30 deg, five point sources and
Gaussian noise, seed 400), so a small cut that needs no Measurement Set.
`lightcurve.snapshot(gridder="wstack")` at 2048 squared and 2 arcsec pads to
2464 (`core_grid.gpu_padding`) on both devices; the check is max |GPU - CPU|
<= 1e-6 of the CPU peak (T5's bound, research/ts-p1.md 13.3). Reported, not
gated: the CPU image at WSClean's 2460 against the CPU image at 2464 (what
the padding change moves), and the median seconds per snapshot of each
device after one warm-up call.
"""

import argparse
import json
import math
import os
import platform
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "python"))

from rang import core_grid, lightcurve

C = 299_792_458.0
SIZE, SCALE = 2048, 2.0
SEED = 400


def meerkat_snapshot(seed=SEED):
    xyz = np.loadtxt(ROOT / "data" / "meerkat.itrf.txt", usecols=(0, 1, 2))[:64]
    lon = math.atan2(xyz[:, 1].mean(), xyz[:, 0].mean())
    x = xyz[:, 0] * math.cos(lon) + xyz[:, 1] * math.sin(lon)
    y = -xyz[:, 0] * math.sin(lon) + xyz[:, 1] * math.cos(lon)
    z = xyz[:, 2]
    a1, a2 = np.triu_indices(64, 1)
    lx, ly, lz = x[a2] - x[a1], y[a2] - y[a1], z[a2] - z[a1]
    dec = math.radians(-30.0)
    rows = []
    for dump in range(8):
        h = 2 * math.pi * (dump * 8.0) / 86164.0
        u = math.sin(h) * lx + math.cos(h) * ly
        v = -math.sin(dec) * math.cos(h) * lx + math.sin(dec) * math.sin(h) * ly
        v = v + math.cos(dec) * lz
        w = math.cos(dec) * math.cos(h) * lx - math.cos(dec) * math.sin(h) * ly
        w = w + math.sin(dec) * lz
        rows.append(np.stack([u, v, w], axis=1))
    uvw = np.concatenate(rows)
    freq = np.linspace(1.28e9, 1.43e9, 16)
    rng = np.random.default_rng(seed)
    step = SCALE * math.pi / (180 * 3600)
    sources = [(0, 0, 1.0), (300, -200, 0.5), (-700, 650, 0.3), (950, 40, 0.2)]
    sources.append((-990, -990, 0.4))  # near the corner: the w-stacking edge
    vis = np.zeros((len(uvw), len(freq)), np.complex128)
    for px, py, flux in sources:
        l, m = px * step, py * step
        n = math.sqrt(1 - l * l - m * m)
        lam = C / freq
        phase = (uvw[:, 0:1] * l + uvw[:, 1:2] * m + uvw[:, 2:3] * (n - 1)) / lam
        vis += flux * np.exp(2j * math.pi * phase)
    vis += 0.05 * (rng.standard_normal(vis.shape) + 1j * rng.standard_normal(vis.shape))
    weight = np.ones(vis.shape, np.float32)
    return uvw, freq, vis.astype(np.complex64), weight


def timed(fn, repeats):
    fn()  # warm-up: context, pipelines, caches
    seconds, image = [], None
    for _ in range(repeats):
        start = time.perf_counter()
        image = fn()
        seconds.append(time.perf_counter() - start)
    return image, float(np.median(seconds)), seconds


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    uvw, freq, vis, weight = meerkat_snapshot()
    snap = (uvw, freq, vis, weight, SIZE, SCALE)
    cpu, cpu_s, cpu_all = timed(
        lambda: lightcurve.snapshot(*snap, gridder="wstack", device="cpu"), args.repeats
    )
    gpu, gpu_s, gpu_all = timed(
        lambda: lightcurve.snapshot(*snap, gridder="wstack", device="gpu"), args.repeats
    )
    old = core_grid.invert(
        uvw,
        freq,
        vis,
        weight,
        np.ones(weight.shape, np.float32),
        width=SIZE,
        height=SIZE,
        scale_arcsec=SCALE,
        padding=1.2,
        gridder="wstack",
        device="cpu",
    )["dirty"]
    peak = float(np.abs(cpu).max())
    gpu_vs_cpu = float(np.abs(gpu - cpu).max()) / peak
    record = {
        "issue": 400,
        "cut": "synthetic MeerKAT snapshot, 64 antennas, 8 x 8 s, 16 channels, seed 400",
        "size": SIZE,
        "scale_arcsec": SCALE,
        "padded_wsclean": core_grid.padded_size(SIZE),
        "padded_gpu": core_grid.padded_size(SIZE, core_grid.gpu_padding(SIZE)),
        "padding": core_grid.gpu_padding(SIZE),
        "rows": len(uvw),
        "channels": len(freq),
        "gpu_vs_cpu_of_peak": gpu_vs_cpu,
        "bound": 1e-6,
        "pass": gpu_vs_cpu <= 1e-6,
        "cpu_2460_vs_2464_of_peak": float(np.abs(old - cpu).max()) / peak,
        "cpu_2460_vs_2464_inner_half_of_peak": float(
            np.abs(old - cpu)[
                SIZE // 4 : 3 * SIZE // 4, SIZE // 4 : 3 * SIZE // 4
            ].max()
        )
        / peak,
        "median_cpu_s": cpu_s,
        "median_gpu_s": gpu_s,
        "cpu_s": cpu_all,
        "gpu_s": gpu_all,
        "adapter": core_grid.gpu_available()[1],
        "host": platform.node(),
        "rayon_threads": os.environ.get("RAYON_NUM_THREADS"),
    }
    Path(args.out).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items() if k not in ("cpu_s", "gpu_s")}))
    return 0 if record["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
