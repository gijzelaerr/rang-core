# SPDX-License-Identifier: MIT
"""Issue #167 check (research/pb-alpha-167.md section 3): beam-corrected
spectral index on a simulated sky with known alpha across the beam.

    python sim167.py make SEED RUN/sSEED.ms      # MS + RUN/sSEED.truth.json
    python sim167.py image RUN/sSEED.ms RUN/sSEED-A A   # arm A or B
    python sim167.py read RUN/sSEED-A RUN/sSEED.truth.json OUT.json
    python sim167.py score OUT.json... SCORE.json

Run with the repo's `python/` on PYTHONPATH and an extension built from the
branch.
"""

import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np
from rang import core_ms_write as tables
from rang import mosaic

C = 299_792_458.0
NANT, NDUMP = 64, 24
DEC, RA = math.radians(-30.0), 0.0
FREQ = 856e6 + 107e6 * (np.arange(8) + 0.5)
NU0 = 1284e6
SIZE, SCALE_ASEC = 1200, 8.0
STEP = SCALE_ASEC * math.pi / (180 * 3600)
RADII = np.arange(14) * 0.1  # degrees
FLUX, NOISE = 0.5, 0.031
GATE_BEAM, P1_EACH, P1_MEDIAN, P2_RATIO = 0.1, 0.1, 0.05, 1.0 / 3.0
ARMS = {"A": [], "B": ["-fit-spectral-pol", "4"]}


def itrf():
    for parent in Path(__file__).resolve().parents:
        path = parent / "data" / "meerkat.itrf.txt"
        if path.exists():
            return np.loadtxt(path, usecols=(0, 1, 2))[:NANT]
    raise FileNotFoundError("data/meerkat.itrf.txt")


def track_uvw():
    """uvw (m), antennas and times for hour angles -3 to +3 h."""
    xyz = itrf()
    lon = math.atan2(xyz[:, 1].mean(), xyz[:, 0].mean())
    x = xyz[:, 0] * math.cos(lon) + xyz[:, 1] * math.sin(lon)
    y = -xyz[:, 0] * math.sin(lon) + xyz[:, 1] * math.cos(lon)
    z = xyz[:, 2]
    a1, a2 = np.triu_indices(NANT, 1)
    lx, ly, lz = x[a2] - x[a1], y[a2] - y[a1], z[a2] - z[a1]
    rows, ant1, ant2, times = [], [], [], []
    t0, dt = 5.0e9, 6 * 3600.0 / (NDUMP - 1)
    for k, h in enumerate(np.linspace(-math.pi / 4, math.pi / 4, NDUMP)):
        u = math.sin(h) * lx + math.cos(h) * ly
        v = -math.sin(DEC) * math.cos(h) * lx + math.sin(DEC) * math.sin(h) * ly
        v = v + math.cos(DEC) * lz
        w = math.cos(DEC) * math.cos(h) * lx - math.cos(DEC) * math.sin(h) * ly
        w = w + math.sin(DEC) * lz
        rows.append(np.stack([u, v, w], axis=1))
        ant1.append(a1)
        ant2.append(a2)
        times.append(np.full(len(a1), t0 + k * dt))
    return (
        np.concatenate(rows),
        np.concatenate(ant1).astype(np.int32),
        np.concatenate(ant2).astype(np.int32),
        np.concatenate(times),
        xyz,
        dt,
    )


def sky(seed):
    """Sources on pixel centres: (l, m) in direction cosines, radius and alpha."""
    rng = np.random.default_rng(seed)
    alpha = rng.uniform(-1.2, 0.2, len(RADII))
    out = []
    for k, r in enumerate(RADII):
        pa = 2 * math.pi * k / len(RADII)
        rad = math.radians(r)
        i = round(math.sin(rad) * math.sin(pa) / STEP)
        j = round(math.sin(rad) * math.cos(pa) / STEP)
        l, m = i * STEP, j * STEP
        out.append(
            {
                "l": l,
                "m": m,
                "di": i,
                "dj": j,
                "radius_deg": math.degrees(math.asin(math.hypot(l, m))),
                "alpha": float(alpha[k]),
            }
        )
    return out, rng


def make(seed, path):
    path = Path(path)
    uvw, ant1, ant2, times, xyz, dt = track_uvw()
    sources, rng = sky(seed)
    beam = mosaic.beam_function("katbeam")
    nrow, nchan = len(uvw), len(FREQ)
    vis = np.zeros((nrow, nchan), np.complex128)
    for s in sources:
        n = math.sqrt(1 - s["l"] ** 2 - s["m"] ** 2)
        geo = uvw[:, 0] * s["l"] + uvw[:, 1] * s["m"] + uvw[:, 2] * (n - 1)
        for c, nu in enumerate(FREQ):
            app = (
                FLUX * (nu / NU0) ** s["alpha"] * float(beam(s["radius_deg"], nu / 1e6))
            )
            s.setdefault("apparent", []).append(app)
            vis[:, c] += app * np.exp(2j * math.pi * geo * nu / C)
    data = np.zeros((nrow, nchan, 4), np.complex64)
    for corr in (0, 3):
        noise = rng.standard_normal((nrow, nchan)) + 1j * rng.standard_normal(
            (nrow, nchan)
        )
        data[:, :, corr] = vis + NOISE * noise
    desc = [
        tables.makearrcoldesc("DATA", 0j, shape=[nchan, 4], valuetype="complex"),
        tables.makearrcoldesc(
            "WEIGHT_SPECTRUM", 0.0, shape=[nchan, 4], valuetype="float"
        ),
        tables.makearrcoldesc("FLAG", False, shape=[nchan, 4]),
        tables.makearrcoldesc("WEIGHT", 0.0, shape=[4], valuetype="float"),
        tables.makearrcoldesc("SIGMA", 0.0, shape=[4], valuetype="float"),
    ]
    t = tables.default_ms(str(path), desc)
    t.addrows(nrow)
    t.putcol("UVW", uvw)
    t.putcol("ANTENNA1", ant1)
    t.putcol("ANTENNA2", ant2)
    t.putcol("TIME", times)
    t.putcol("TIME_CENTROID", times)
    t.putcol("INTERVAL", np.full(nrow, dt))
    t.putcol("EXPOSURE", np.full(nrow, dt))
    t.putcol("DATA", data)
    t.putcol("WEIGHT_SPECTRUM", np.ones((nrow, nchan, 4), np.float32))
    t.putcol("FLAG", np.zeros((nrow, nchan, 4), bool))
    t.putcol("WEIGHT", np.ones((nrow, 4), np.float32))
    t.putcol("SIGMA", np.ones((nrow, 4), np.float32))
    t.close()

    def sub(name, n):
        s = tables.table(str(path / name), readonly=False)
        if n:
            s.addrows(n)
        return s

    with sub("ANTENNA", NANT) as s:
        names = [f"m{i:03d}" for i in range(NANT)]
        s.putcol("NAME", np.array(names))
        s.putcol("STATION", np.array(names))
        s.putcol("TYPE", np.array(["GROUND-BASED"] * NANT))
        s.putcol("MOUNT", np.array(["ALT-AZ"] * NANT))
        s.putcol("POSITION", xyz)
        s.putcol("OFFSET", np.zeros((NANT, 3)))
        s.putcol("DISH_DIAMETER", np.full(NANT, 13.5))
    with sub("SPECTRAL_WINDOW", 1) as s:
        width = 107e6
        s.putcell("CHAN_FREQ", 0, FREQ)
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            s.putcell(col, 0, np.full(nchan, width))
        s.putcol("REF_FREQUENCY", np.array([FREQ[0]]))
        s.putcol("NUM_CHAN", np.array([nchan], np.int32))
        s.putcol("TOTAL_BANDWIDTH", np.array([width * nchan]))
        s.putcol("MEAS_FREQ_REF", np.array([5], np.int32))
        s.putcol("NAME", np.array(["L"]))
    with sub("POLARIZATION", 1) as s:
        s.putcol("NUM_CORR", np.array([4], np.int32))
        s.putcell("CORR_TYPE", 0, np.array([9, 10, 11, 12], np.int32))
        s.putcell(
            "CORR_PRODUCT", 0, np.array([[0, 0], [0, 1], [1, 0], [1, 1]], np.int32)
        )
    with sub("DATA_DESCRIPTION", 1) as s:
        s.putcol("SPECTRAL_WINDOW_ID", np.array([0], np.int32))
        s.putcol("POLARIZATION_ID", np.array([0], np.int32))
    with sub("FIELD", 1) as s:
        for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
            s.putcell(col, 0, np.array([[RA, DEC]]))
        s.putcol("NAME", np.array(["SIM167"]))
        s.putcol("TIME", np.array([times[0]]))
    with sub("OBSERVATION", 1) as s:
        s.putcol("TELESCOPE_NAME", np.array(["MeerKAT"]))
        s.putcell("TIME_RANGE", 0, np.array([times[0], times[-1] + dt]))
    with sub("FEED", NANT) as s:
        s.putcol("ANTENNA_ID", np.arange(NANT, dtype=np.int32))
        s.putcol("SPECTRAL_WINDOW_ID", np.full(NANT, -1, np.int32))
        s.putcol("NUM_RECEPTORS", np.full(NANT, 2, np.int32))
        s.putcol("BEAM_ID", np.full(NANT, -1, np.int32))
        for i in range(NANT):
            s.putcell("BEAM_OFFSET", i, np.zeros((2, 2)))
            s.putcell("POLARIZATION_TYPE", i, np.array(["X", "Y"]))
            s.putcell("POL_RESPONSE", i, np.eye(2, dtype=np.complex64))
            s.putcell("RECEPTOR_ANGLE", i, np.zeros(2))
    truth = {"seed": seed, "freq_hz": FREQ.tolist(), "nu0_hz": NU0, "sources": sources}
    Path(str(path).replace(".ms", ".truth.json")).write_text(
        json.dumps(truth, indent=1)
    )
    print(f"{path}: {nrow} rows, {len(sources)} sources")


def image(ms, prefix, arm):
    argv = [
        sys.executable, "-m", "rang.gemclean", "-name", str(prefix),
        "-size", str(SIZE), str(SIZE), "-scale", f"{SCALE_ASEC}asec",
        "-taper-gaussian", "30asec", "-weight", "briggs", "0",
        "-channels-out", "8", "-join-channels", "-niter", "20000",
        "-mgain", "0.9", "-auto-threshold", "3", "-data-column", "DATA",
        *ARMS[arm], str(ms),
    ]  # fmt: skip
    subprocess.run(argv, check=True)
    mosaic.pb_images(prefix, "katbeam", 0.005)
    mosaic.alpha_pb(prefix, 0.005, 10.0)


def _peak_pixel(plane, row, col, radius=3):
    r0, c0 = max(row - radius, 0), max(col - radius, 0)
    box = plane[r0 : row + radius + 1, c0 : col + radius + 1]
    k = np.unravel_index(np.nanargmax(box), box.shape)
    return r0 + k[0], c0 + k[1]


def read(prefix, truth_path, out):
    prefix = Path(prefix)
    truth = json.loads(Path(truth_path).read_text())
    alpha = mosaic.read_image(prefix.with_name(prefix.name + "-alpha-pb.fits"))[0]
    images = mosaic._channel_paths(prefix, "image")
    planes = np.array([mosaic.read_image(p)[0] for p in images])
    nu = [mosaic.read_image(p)[3] for p in images]
    sigma = [
        mosaic._mad_rms(
            mosaic.read_image(p.with_name(p.name.replace("-image", "-residual")))[0]
        )
        for p in images
    ]
    beams = np.array(
        [
            mosaic.read_image(p.with_name(p.name.replace("-image", "-pb")))[0]
            for p in images
        ]
    )
    mfs, _, _, nu0 = mosaic.read_image(
        prefix.with_name(prefix.name + "-MFS-image.fits")
    )
    rows = []
    for s in truth["sources"]:
        # FITS pixel of (l, m): find the source near either sign of l (the
        # image's east is -x); the read is at the restored MFS peak.
        centre = SIZE // 2
        guess = [
            (centre + s["dj"], centre - s["di"]),
            (centre + s["dj"], centre + s["di"]),
        ]
        best = None
        for row, col in guess:
            pr, pc = _peak_pixel(mfs, row, col)
            if best is None or mfs[pr, pc] > mfs[best]:
                best = (pr, pc)
        pr, pc = best
        app = planes[:, pr, pc]
        mask = np.ones((1, 1), bool)
        unc = mosaic.spectral_index(
            app[:, None, None], app[:, None, None], sigma, nu, nu0, mask
        )[0][0, 0]
        cor_alt = mosaic.spectral_index(
            app[:, None, None],
            (app / beams[:, pr, pc])[:, None, None],
            sigma,
            nu,
            nu0,
            mask,
        )[0][0, 0]
        rows.append(
            {
                "radius_deg": s["radius_deg"],
                "alpha_true": s["alpha"],
                "beam_top": float(beams[-1, pr, pc]),
                "pixel": [int(pr), int(pc)],
                "offset_px": [int(pr - centre - s["dj"]), int(pc - centre)],
                "mfs_peak": float(mfs[pr, pc]),
                "alpha_pb": float(alpha[pr, pc]),
                "alpha_pb_recomputed": float(cor_alt),
                "alpha_apparent": float(unc),
            }
        )
    result = {"prefix": str(prefix), "sigma": sigma, "sources": rows}
    Path(out).write_text(json.dumps(result, indent=1))
    for r in rows:
        print(
            f"r {r['radius_deg']:.2f} B_top {r['beam_top']:.3f} true {r['alpha_true']:+.3f} "
            f"pb {r['alpha_pb']:+.3f} app {r['alpha_apparent']:+.3f}"
        )


def score(paths, out):
    by_arm = {}
    for p in paths:
        arm = Path(p).stem.split("-")[-1]
        for r in json.loads(Path(p).read_text())["sources"]:
            by_arm.setdefault(arm, []).append(r)
    report = {}
    for arm, rows in sorted(by_arm.items()):
        gated = [r for r in rows if r["beam_top"] >= GATE_BEAM]
        d_pb = np.array([abs(r["alpha_pb"] - r["alpha_true"]) for r in gated])
        d_app = np.array([abs(r["alpha_apparent"] - r["alpha_true"]) for r in gated])
        d_pb = np.where(np.isfinite(d_pb), d_pb, np.inf)
        p1 = bool(d_pb.max() <= P1_EACH and np.median(d_pb) <= P1_MEDIAN)
        p2 = bool(np.median(d_pb) <= P2_RATIO * np.median(d_app))
        outer = [r for r in rows if r["beam_top"] < GATE_BEAM]
        report[arm] = {
            "gated": len(gated),
            "pb_max": float(d_pb.max()),
            "pb_median": float(np.median(d_pb)),
            "apparent_median": float(np.median(d_app)),
            "apparent_max": float(d_app.max()),
            "P1": p1,
            "P2": p2,
            "pass": p1 and p2,
            "outer": [
                {
                    "radius_deg": r["radius_deg"],
                    "beam_top": r["beam_top"],
                    "d_pb": r["alpha_pb"] - r["alpha_true"],
                    "d_apparent": r["alpha_apparent"] - r["alpha_true"],
                }
                for r in outer
            ],
        }
    report["pass"] = all(v["pass"] for v in report.values() if isinstance(v, dict))
    Path(out).write_text(json.dumps(report, indent=1))
    print(
        json.dumps(
            {
                k: (
                    v
                    if not isinstance(v, dict)
                    else {x: v[x] for x in v if x != "outer"}
                )
                for k, v in report.items()
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    verb = sys.argv[1]
    if verb == "make":
        make(int(sys.argv[2]), sys.argv[3])
    elif verb == "image":
        image(sys.argv[2], sys.argv[3], sys.argv[4])
    elif verb == "read":
        read(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        score(sys.argv[2:-1], sys.argv[-1])
