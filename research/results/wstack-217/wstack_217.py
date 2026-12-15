# SPDX-License-Identifier: MIT
"""Issue #217: rang's w-stacking floor against WSClean's on the same uvw.

    python wstack_217.py make-ms RUN/sim.ms
    python wstack_217.py rang RUN/sim.ms RUN/rang
    (WSClean 3.6 and 3.7 runs: run.sh, FITS in RUN/wsc36, RUN/wsc37)
    python wstack_217.py compare RUN OUT.json

The Measurement Set is a synthetic MeerKAT snapshot: 64 antennas of
data/meerkat.itrf.txt, Dec -60 deg, 8 dumps of 8 s, 4 channels at 1.2-1.3
GHz, natural weighting. Two data columns:

- DATA: a 20 Jy point source at pixel x = 0.4 W (200 pixels east of the
  centre on a 2000-pixel image at 2 arcsec) plus Gaussian noise of 1 Jy per
  correlation (seed 217);
- CENTRE_DATA: a 20 Jy point source at the phase centre, no noise.

rang reads UVW and the Stokes I sample (XX+YY)/2 back out of the MS, so both
tools grid the same uvw. Every difference is max |A - B| over the full image
and over the inner half (the central W/2 x W/2 box), as a fraction of the
reference wgridder peak.

Decision rule (fixed before any run, issue #217):

- Gate A: rang wstack (64 layers, kernel 7, padding 1.2) minus rang wgrid on
  DATA reproduces the cloud thread's floor (full image about 0.017-0.019).
  If not, the MS is not equivalent and nothing below is read.
- Gate B (control): rang wgrid minus WSClean wgridder (accuracy 1e-6) is at
  most 1e-5 of the peak, with the peak at the same pixel in all images. If
  not, the conventions differ and nothing below is read.
- Question: WSClean wstacking (-wstack-nwlayers 64, kernel 7, padding 1.2,
  -no-min-grid-resolution) minus WSClean wgridder. About the same floor as
  rang (within a factor 1.5) and rang wstack minus WSClean wstack at most
  1e-4 of the peak: the floor is inherent to w-stacking at these settings
  (fix: documentation or a refusal). WSClean's floor at most a third of
  rang's, or rang minus WSClean wstack above 1e-3: rang's path has a defect.
- Extra arm (256 layers, kernel 15, padding 2.0) in both tools: WSClean
  drops to about 1e-5 while rang stays at the floor means a defect in rang's
  non-default kernel or padding path; both staying at the floor and agreeing
  means the floor is inherent.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

C = 299_792_458.0
SIZE, SCALE = 2000, 2.0
NANT, NDUMP, DUMP = 64, 8, 8.0
FREQ = np.linspace(1.2e9, 1.3e9, 4)
DEC = math.radians(-60.0)
RA = 0.0
FLUX, NOISE, SEED = 20.0, 1.0, 217
ARCSEC = math.pi / (180 * 3600)
SOURCE_X = int(0.4 * SIZE)  # FITS pixel x of the DATA source; y = SIZE / 2
COLUMNS = ("DATA", "CENTRE_DATA")
# rang w-stacking arms: (name, w_layers, kernel_size, padding)
WSTACK_ARMS = (
    ("wstack-l16", 16, 7, 1.2),
    ("wstack-l31", 31, 7, 1.2),
    ("wstack", 64, 7, 1.2),
    ("wstack-l256", 256, 7, 1.2),
    ("wstack-l64-k15-p2", 64, 15, 2.0),
    ("wstack-l256-k15-p2", 256, 15, 2.0),
)
# WSClean arms, kept in step with run.sh
WSC_ARMS = ("wgrid", "wstack", "wstack-l256-k15-p2")


def itrf():
    here = Path(__file__).resolve()
    for parent in here.parents:
        path = parent / "data" / "meerkat.itrf.txt"
        if path.exists():
            return np.loadtxt(path, usecols=(0, 1, 2))[:NANT]
    raise FileNotFoundError("data/meerkat.itrf.txt")


def snapshot_uvw():
    """Per-row uvw in metres, antenna pairs and times; the projection of
    research/results/gpu-parity/pad_2048.py at Dec -60 deg."""
    xyz = itrf()
    lon = math.atan2(xyz[:, 1].mean(), xyz[:, 0].mean())
    x = xyz[:, 0] * math.cos(lon) + xyz[:, 1] * math.sin(lon)
    y = -xyz[:, 0] * math.sin(lon) + xyz[:, 1] * math.cos(lon)
    z = xyz[:, 2]
    a1, a2 = np.triu_indices(NANT, 1)
    lx, ly, lz = x[a2] - x[a1], y[a2] - y[a1], z[a2] - z[a1]
    rows, ant1, ant2, times = [], [], [], []
    t0 = 5.0e9  # MJD seconds, arbitrary
    for dump in range(NDUMP):
        h = 2 * math.pi * (dump * DUMP) / 86164.0
        u = math.sin(h) * lx + math.cos(h) * ly
        v = -math.sin(DEC) * math.cos(h) * lx + math.sin(DEC) * math.sin(h) * ly
        v = v + math.cos(DEC) * lz
        w = math.cos(DEC) * math.cos(h) * lx - math.cos(DEC) * math.sin(h) * ly
        w = w + math.sin(DEC) * lz
        rows.append(np.stack([u, v, w], axis=1))
        ant1.append(a1)
        ant2.append(a2)
        times.append(np.full(len(a1), t0 + dump * DUMP))
    return (
        np.concatenate(rows),
        np.concatenate(ant1).astype(np.int32),
        np.concatenate(ant2).astype(np.int32),
        np.concatenate(times),
        xyz,
    )


def point(uvw, l, m, flux):
    n = math.sqrt(1 - l * l - m * m)
    lam = C / FREQ
    phase = (uvw[:, 0:1] * l + uvw[:, 1:2] * m + uvw[:, 2:3] * (n - 1)) / lam
    return flux * np.exp(2j * math.pi * phase)


def make_ms(path):
    from casacore import tables

    uvw, ant1, ant2, times, xyz = snapshot_uvw()
    nrow, nchan = len(uvw), len(FREQ)
    # FITS pixel x = W/2 - l/step (lightcurve.pixel_of): x = 0.4 W is east.
    l_src = (SIZE / 2 - SOURCE_X) * SCALE * ARCSEC
    rng = np.random.default_rng(SEED)
    noise = NOISE * (
        rng.standard_normal((nrow, nchan, 2))
        + 1j * rng.standard_normal((nrow, nchan, 2))
    )
    off = point(uvw, l_src, 0.0, FLUX)
    centre = point(uvw, 0.0, 0.0, FLUX)

    def corr(stokes_i, xx_yy_noise=None):
        out = np.zeros((nrow, nchan, 4), np.complex64)
        out[:, :, 0] = stokes_i + (0 if xx_yy_noise is None else xx_yy_noise[:, :, 0])
        out[:, :, 3] = stokes_i + (0 if xx_yy_noise is None else xx_yy_noise[:, :, 1])
        return out

    desc = [
        tables.makearrcoldesc(c, 0j, shape=[nchan, 4], valuetype="complex")
        for c in COLUMNS
    ]
    desc += [
        tables.makearrcoldesc(
            "WEIGHT_SPECTRUM", 0.0, shape=[nchan, 4], valuetype="float"
        ),
        tables.makearrcoldesc("FLAG", False, shape=[nchan, 4]),
        tables.makearrcoldesc("WEIGHT", 0.0, shape=[4], valuetype="float"),
        tables.makearrcoldesc("SIGMA", 0.0, shape=[4], valuetype="float"),
    ]
    t = tables.default_ms(str(path), tables.maketabdesc(desc))
    t.addrows(nrow)
    t.putcol("UVW", uvw)
    t.putcol("ANTENNA1", ant1)
    t.putcol("ANTENNA2", ant2)
    t.putcol("TIME", times)
    t.putcol("TIME_CENTROID", times)
    t.putcol("INTERVAL", np.full(nrow, DUMP))
    t.putcol("EXPOSURE", np.full(nrow, DUMP))
    t.putcol("DATA", corr(off, noise))
    t.putcol("CENTRE_DATA", corr(centre))
    t.putcol("WEIGHT_SPECTRUM", np.ones((nrow, nchan, 4), np.float32))
    t.putcol("FLAG", np.zeros((nrow, nchan, 4), bool))
    t.putcol("WEIGHT", np.ones((nrow, 4), np.float32))
    t.putcol("SIGMA", np.ones((nrow, 4), np.float32))
    t.close()

    def sub(name, n):
        s = tables.table(f"{path}/{name}", readonly=False, ack=False)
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
        width = FREQ[1] - FREQ[0]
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
        s.putcol("NAME", np.array(["SIM"]))
        s.putcol("TIME", np.array([times[0]]))
    with sub("OBSERVATION", 1) as s:
        s.putcol("TELESCOPE_NAME", np.array(["MeerKAT"]))
        s.putcell("TIME_RANGE", 0, np.array([times[0], times[-1] + DUMP]))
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
    wl = np.abs(uvw[:, 2:3]) * FREQ / C
    info = {
        "rows": nrow,
        "channels": nchan,
        "max_abs_w_lambda": float(wl.max()),
        "max_baseline_lambda": float(
            np.hypot(uvw[:, 0], uvw[:, 1]).max() * FREQ.max() / C
        ),
    }
    Path(f"{path}.json").write_text(json.dumps(info, indent=2))
    print(json.dumps(info))


def read_ms(path, column):
    from casacore import tables

    with tables.table(str(path), ack=False) as t:
        uvw = t.getcol("UVW")
        data = t.getcol(column)
    vis = 0.5 * (data[:, :, 0] + data[:, :, 3])
    return uvw, vis.astype(np.complex64), np.ones(vis.shape, np.float32)


def run_rang(ms, out):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "python"))
    from rang import core_grid, lightcurve

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    timings = {}
    for column in COLUMNS:
        uvw, vis, weight = read_ms(ms, column)
        snap = (uvw, FREQ, vis, weight, SIZE, SCALE)
        t0 = time.perf_counter()
        img = lightcurve.snapshot(*snap, gridder="wgrid")
        timings[f"{column}/wgrid"] = time.perf_counter() - t0
        np.save(out / f"{column}-wgrid.npy", img)
        for name, layers, kernel, padding in WSTACK_ARMS:
            t0 = time.perf_counter()
            if name == "wstack":  # the lightcurve product path itself
                img = lightcurve.snapshot(*snap, gridder="wstack", device="cpu")
            else:
                img = core_grid.invert(
                    uvw,
                    FREQ,
                    vis,
                    weight,
                    np.ones(weight.shape, np.float32),
                    width=SIZE,
                    height=SIZE,
                    scale_arcsec=SCALE,
                    w_layers=layers,
                    kernel_size=kernel,
                    padding=padding,
                    gridder="wstack",
                    device="cpu",
                    precision="f64",
                )["dirty"]
            timings[f"{column}/{name}"] = time.perf_counter() - t0
            np.save(out / f"{column}-{name}.npy", np.asarray(img, np.float64))
            print(column, name, f"{timings[f'{column}/{name}']:.1f} s", flush=True)
    (out / "timings.json").write_text(json.dumps(timings, indent=2))


def fits_image(path):
    from astropy.io import fits

    with fits.open(path) as f:
        return np.asarray(f[0].data[0, 0], np.float64)


def diff(a, b, peak):
    d = np.abs(a - b)
    c, q = SIZE // 2, SIZE // 4
    inner = d[c - q : c + q, c - q : c + q]
    y, x = np.unravel_index(int(np.argmax(d)), d.shape)
    return {
        "full": float(d.max() / peak),
        "inner_half": float(inner.max() / peak),
        "argmax_xy": [int(x), int(y)],
    }


def compare(run, out):
    run = Path(run)
    images = {}
    for column in COLUMNS:
        for name in ("wgrid",) + tuple(a[0] for a in WSTACK_ARMS):
            images[("rang", column, name)] = np.load(
                run / "rang" / f"{column}-{name}.npy"
            )
        for version in ("wsc36", "wsc37"):
            for name in WSC_ARMS:
                path = run / version / f"{column}-{name}-dirty.fits"
                if path.exists():
                    images[(version, column, name)] = fits_image(path)
    tools = ("rang", "wsc36", "wsc37")
    record = {"ms": json.loads((run / "sim.ms.json").read_text()), "columns": {}}
    for column in COLUMNS:
        ref = images[("rang", column, "wgrid")]
        peak = float(np.abs(ref).max())
        y, x = np.unravel_index(int(np.argmax(np.abs(ref))), ref.shape)
        rows = {"peak": peak, "peak_xy": [int(x), int(y)], "peaks": {}, "pairs": {}}
        for key, img in images.items():
            if key[1] != column:
                continue
            py, px = np.unravel_index(int(np.argmax(np.abs(img))), img.shape)
            rows["peaks"][f"{key[0]}/{key[2]}"] = {
                "value": float(img[py, px]),
                "xy": [int(px), int(py)],
            }
        pairs = rows["pairs"]
        for tool in tools:
            own = images.get((tool, column, "wgrid"))
            if own is None:
                continue
            names = [a[0] for a in WSTACK_ARMS] if tool == "rang" else WSC_ARMS[1:]
            for name in names:
                img = images.get((tool, column, name))
                if img is not None:
                    pairs[f"{tool}/{name} - {tool}/wgrid"] = diff(img, own, peak)
        for version in ("wsc36", "wsc37"):
            for name in WSC_ARMS:
                other = images.get((version, column, name))
                if other is not None:
                    pairs[f"rang/{name} - {version}/{name}"] = diff(
                        images[("rang", column, name)], other, peak
                    )
        a, b = (
            images.get(("wsc36", column, "wstack")),
            images.get(("wsc37", column, "wstack")),
        )
        if a is not None and b is not None:
            pairs["wsc36/wstack - wsc37/wstack"] = diff(a, b, peak)
        record["columns"][column] = rows
    Path(out).write_text(json.dumps(record, indent=2) + "\n")
    for column, rows in record["columns"].items():
        print(column, "peak", rows["peak"], rows["peak_xy"])
        for k, v in rows["pairs"].items():
            print(f"  {k:45s} {v['full']:.3g} {v['inner_half']:.3g} {v['argmax_xy']}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("make-ms")
    p.add_argument("ms")
    p = sub.add_parser("rang")
    p.add_argument("ms")
    p.add_argument("out")
    p = sub.add_parser("compare")
    p.add_argument("run")
    p.add_argument("out")
    args = parser.parse_args()
    if args.cmd == "make-ms":
        make_ms(args.ms)
    elif args.cmd == "rang":
        run_rang(args.ms, args.out)
    else:
        compare(args.run, args.out)


if __name__ == "__main__":
    main()
