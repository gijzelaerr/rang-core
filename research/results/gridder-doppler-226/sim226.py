# SPDX-License-Identifier: MIT
"""Issue #226 check (research/gridder-doppler-226.md section 3): a synthetic
8 h HI track imaged by the L6 regrid + gemclean path (arms A, A_lin) and by
gemclean's Doppler correction in the gridder (B: bin, C: split).

    python sim226.py p0 RUN                 # plumbing check P0
    python sim226.py case W FWHM RATIO RUN  # one case: W 26123 or 3265 (Hz)
    python sim226.py aligned W FWHM 2 RUN   # post hoc: ratio 2 on the grid
                                            # changrid auto gives the averaged MS
    python sim226.py score RUN/case-*.json OUT.json

Run with the repo's `python/` on PYTHONPATH and an extension built from the
branch.
"""

import json
import math
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from astropy import units as u
from astropy.coordinates import EarthLocation
from astropy.io import fits
from astropy.time import Time
from rang import core_cli, gemclean, line_regrid
from rang import core_ms_write as tables
from scipy.special import erf

C = 299_792_458.0
NANT = 16
DUMP = 60.0
NDUMP = 481  # -4 h to +4 h
DEC = math.radians(-30.0)
T_MID = 5.06e9  # MJD seconds (2019-05)
NCHAN_IN = 96
F_NOMINAL = 1.4204e9
SIZE, SCALE_ASEC = 128, 12.0
STEP = SCALE_ASEC * math.pi / (180 * 3600)
OFFSET_PX = 42  # source at (42, 42) px: 0.198 deg
WIDTHS = {"26123": 26123.046875, "3265": 3265.380859375}
NOISE_SEED = 226
IMAGE = [
    "-size", str(SIZE), str(SIZE), "-scale", f"{SCALE_ASEC}asec", "-niter", "0",
    "-weight", "natural", "-wgridder-accuracy", "1e-6",
    "-no-update-model-required", "-data-column", "DATA",
]  # fmt: skip


def itrf():
    for parent in Path(__file__).resolve().parents:
        path = parent / "data" / "meerkat.itrf.txt"
        if path.exists():
            return np.loadtxt(path, usecols=(0, 1, 2))[:NANT]
    raise FileNotFoundError("data/meerkat.itrf.txt")


def track():
    """uvw (m), antennas, times, ITRF positions and RA: the field transits
    at mid-track (RA = apparent LST at T_MID)."""
    xyz = itrf()
    centre = xyz.mean(axis=0)
    loc = EarthLocation.from_geocentric(*centre, unit=u.m)
    times = T_MID + DUMP * (np.arange(NDUMP) - NDUMP // 2)
    lst = (
        Time(times / 86400.0, format="mjd", scale="utc")
        .sidereal_time("apparent", longitude=loc.lon)
        .radian
    )
    ra = float(lst[NDUMP // 2])
    ha = np.angle(np.exp(1j * (lst - ra)))
    lon = math.atan2(centre[1], centre[0])
    x = xyz[:, 0] * math.cos(lon) + xyz[:, 1] * math.sin(lon)
    y = -xyz[:, 0] * math.sin(lon) + xyz[:, 1] * math.cos(lon)
    z = xyz[:, 2]
    a1, a2 = np.triu_indices(NANT, 1)
    lx, ly, lz = x[a2] - x[a1], y[a2] - y[a1], z[a2] - z[a1]
    rows, ant1, ant2, t = [], [], [], []
    for k, h in enumerate(ha):
        uu = math.sin(h) * lx + math.cos(h) * ly
        vv = -math.sin(DEC) * math.cos(h) * lx + math.sin(DEC) * math.sin(h) * ly
        vv = vv + math.cos(DEC) * lz
        ww = math.cos(DEC) * math.cos(h) * lx - math.cos(DEC) * math.sin(h) * ly
        ww = ww + math.sin(DEC) * lz
        rows.append(np.stack([uu, vv, ww], axis=1))
        ant1.append(a1)
        ant2.append(a2)
        t.append(np.full(len(a1), times[k]))
    return (
        np.concatenate(rows),
        np.concatenate(ant1).astype(np.int32),
        np.concatenate(ant2).astype(np.int32),
        np.concatenate(t),
        xyz,
        ra,
    )


def write_ms(path, uvw, ant1, ant2, times, xyz, ra, freq, width, data):
    """An MS with DATA (rows, nchan, 2) XX/YY, unit weights."""
    path = Path(path)
    if path.exists():
        shutil.rmtree(path)
    nrow, nchan = len(uvw), len(freq)
    desc = [
        tables.makearrcoldesc("DATA", 0j, shape=[nchan, 2], valuetype="complex"),
        tables.makearrcoldesc("FLAG", False, shape=[nchan, 2]),
        tables.makearrcoldesc("WEIGHT", 0.0, shape=[2], valuetype="float"),
        tables.makearrcoldesc("SIGMA", 0.0, shape=[2], valuetype="float"),
    ]
    t = tables.default_ms(str(path), desc)
    t.addrows(nrow)
    t.putcol("UVW", uvw)
    t.putcol("ANTENNA1", ant1)
    t.putcol("ANTENNA2", ant2)
    t.putcol("TIME", times)
    t.putcol("TIME_CENTROID", times)
    t.putcol("INTERVAL", np.full(nrow, DUMP))
    t.putcol("EXPOSURE", np.full(nrow, DUMP))
    t.putcol("DATA", data.astype(np.complex64))
    t.putcol("FLAG", np.zeros((nrow, nchan, 2), bool))
    t.putcol("WEIGHT", np.ones((nrow, 2), np.float32))
    t.putcol("SIGMA", np.ones((nrow, 2), np.float32))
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
        s.putcell("CHAN_FREQ", 0, freq)
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            s.putcell(col, 0, np.full(nchan, width))
        s.putcol("REF_FREQUENCY", np.array([freq[0]]))
        s.putcol("NUM_CHAN", np.array([nchan], np.int32))
        s.putcol("TOTAL_BANDWIDTH", np.array([width * nchan]))
        s.putcol("MEAS_FREQ_REF", np.array([5], np.int32))
        s.putcol("NAME", np.array(["L"]))
    with sub("POLARIZATION", 1) as s:
        s.putcol("NUM_CORR", np.array([2], np.int32))
        s.putcell("CORR_TYPE", 0, np.array([9, 12], np.int32))
        s.putcell("CORR_PRODUCT", 0, np.array([[0, 0], [1, 1]], np.int32))
    with sub("DATA_DESCRIPTION", 1) as s:
        s.putcol("SPECTRAL_WINDOW_ID", np.array([0], np.int32))
        s.putcol("POLARIZATION_ID", np.array([0], np.int32))
    with sub("FIELD", 1) as s:
        for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
            s.putcell(col, 0, np.array([[ra, DEC]]))
        s.putcol("NAME", np.array(["SIM226"]))
        s.putcol("TIME", np.array([times[0]]))
    with sub("OBSERVATION", 1) as s:
        s.putcol("TELESCOPE_NAME", np.array(["MeerKAT"]))
        s.putcell("TIME_RANGE", 0, np.array([times[0], times[-1] + DUMP]))
    return path


def gauss_box(a, b, f_line, sigma):
    """Mean of exp(-(f - f_line)^2 / 2 sigma^2) over [a, b] (elementwise)."""
    s2 = math.sqrt(2.0) * sigma
    return (sigma * math.sqrt(math.pi / 2) / (b - a)) * (
        erf((b - f_line) / s2) - erf((a - f_line) / s2)
    )


def gem(prefix, ms, extra):
    t = time.perf_counter()
    code = gemclean.main(["-name", str(prefix), *IMAGE, *extra, str(ms)])
    if code != 0:
        raise SystemExit(f"gemclean {prefix}: exit {code}")
    return time.perf_counter() - t


def regrid(ms, out, start, width, n, interpolation):
    t = time.perf_counter()
    code = core_cli.main(
        [
            "line",
            "regrid",
            str(ms),
            str(out),
            "--outframe",
            "BARY",
            "--nchan",
            str(n),
            "--start",
            f"{start}Hz",
            "--width",
            f"{width}Hz",
            "--interpolation",
            interpolation,
            "--datacolumn",
            "data",
            "--overwrite",
        ]
    )
    if code not in (0, None):
        raise SystemExit(f"regrid {out}: exit {code}")
    return time.perf_counter() - t


def dirty(prefix, n):
    return np.stack(
        [fits.getdata(f"{prefix}-{j:04d}-dirty.fits")[0, 0] for j in range(n)]
    ).astype(np.float64)


def bytes_of(path):
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def p0(run):
    """Factors 1, grid = input channels: bin and split against plain
    -channels-out N on the same MS."""
    run = Path(run)
    run.mkdir(parents=True, exist_ok=True)
    uvw, a1, a2, times, xyz, ra = track()
    w = WIDTHS["3265"]
    freq = F_NOMINAL + w * np.arange(NCHAN_IN)
    rng = np.random.default_rng(1)
    vis = rng.standard_normal((len(uvw), NCHAN_IN)) + 1j * rng.standard_normal(
        (len(uvw), NCHAN_IN)
    )
    data = np.stack([vis, vis], axis=-1)
    ms = write_ms(run / "p0.ms", uvw, a1, a2, times, xyz, ra, freq, w, data)
    side = run / "p0.factors"
    with open(side, "wb") as f:
        f.write(line_regrid.DOPPLER_MAGIC)
        f.write(np.uint64(len(uvw)).astype("<u8").tobytes())
        f.write(b"BARY    ")
        f.write(np.ones(len(uvw), "<f8").tobytes())
    gem(run / "p0-plain", ms, ["-channels-out", str(NCHAN_IN)])
    ref = dirty(run / "p0-plain", NCHAN_IN)
    out = {"peak": float(np.abs(ref).max())}
    for mode in ("bin", "split"):
        gem(
            run / f"p0-{mode}",
            ms,
            ["-doppler-factors", str(side), "-doppler-grid", repr(float(freq[0])), repr(float(w)),
             str(NCHAN_IN), "-doppler-mode", mode],
        )  # fmt: skip
        got = dirty(run / f"p0-{mode}", NCHAN_IN)
        out[mode] = float(np.abs(got - ref).max() / out["peak"])
    out["pass"] = all(out[m] <= 1e-6 for m in ("bin", "split"))
    (run / "p0.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


def case(wkey, fwhm_ch, ratio, run, aligned=False):
    run = Path(run) / f"w{wkey}-f{fwhm_ch}-r{ratio}{'-aligned' if aligned else ''}"
    run.mkdir(parents=True, exist_ok=True)
    w = WIDTHS[wkey]
    uvw, a1, a2, times, xyz, ra = track()
    l, m = OFFSET_PX * STEP, OFFSET_PX * STEP
    n_lm = math.sqrt(1 - l * l - m * m)
    geo = uvw[:, 0] * l + uvw[:, 1] * m + uvw[:, 2] * (n_lm - 1)
    # A first MS (zeros) to read the factors and the common grid.
    freq0 = F_NOMINAL + w * (np.arange(NCHAN_IN) - NCHAN_IN // 2)
    zeros = np.zeros((len(uvw), NCHAN_IN, 2))
    ms = write_ms(run / "line.ms", uvw, a1, a2, times, xyz, ra, freq0, w, zeros)
    k = line_regrid.row_factors(str(ms), "BARY")
    k_mid = float(np.median(k))
    # Centre the input band on the line's topocentric frequency.
    freq = F_NOMINAL / k_mid + w * (np.arange(NCHAN_IN) - NCHAN_IN // 2)
    ms = write_ms(run / "line.ms", uvw, a1, a2, times, xyz, ra, freq, w, zeros)
    summary = line_regrid.write_doppler_factors(str(ms), run / "k.bin", "BARY")
    grid = summary["grid"]
    width = w * ratio
    n = grid["nchan"] // ratio
    start = grid["start_hz"]
    if ratio == 2 and not aligned:
        # Room for the pair-averaged input's wider channels at each end.
        start += 0.5 * w
        n -= 1
    if aligned:
        # Post hoc (section 5): the grid `common_grid` gives the
        # pair-averaged MS, as CARACal's changrid auto after chanaverage.
        fpair = 0.5 * (freq[0::2] + freq[1::2])
        avg = write_ms(
            run / "avg0.ms", uvw, a1, a2, times, xyz, ra, fpair, 2 * w,
            np.zeros((len(uvw), len(fpair), 2)),
        )  # fmt: skip
        g = line_regrid.write_doppler_factors(str(avg), run / "k-avg.bin", "BARY")
        shutil.rmtree(avg)
        start, n = g["grid"]["start_hz"], g["grid"]["nchan"]
    centres = start + width * np.arange(n)
    f_line = float(centres[n // 2] + 0.3 * width)
    sigma = fwhm_ch * width / (2 * math.sqrt(2 * math.log(2)))
    # Line visibilities: the profile averaged over each input channel's
    # topocentric box, in the row's frame.
    lo = (freq[None, :] - w / 2) * k[:, None]
    hi = (freq[None, :] + w / 2) * k[:, None]
    amp = gauss_box(lo, hi, f_line, sigma)
    vis = amp * np.exp(2j * math.pi * geo[:, None] * freq[None, :] / C)
    rng = np.random.default_rng(NOISE_SEED)
    noise = rng.standard_normal((len(uvw), NCHAN_IN, 2)) + 1j * rng.standard_normal(
        (len(uvw), NCHAN_IN, 2)
    )
    sets = {
        "line": np.stack([vis, vis], axis=-1),
        "noise": noise,
    }
    truth = gauss_box(centres - width / 2, centres + width / 2, f_line, sigma)
    out = {
        "width_in_hz": w,
        "ratio": ratio,
        "fwhm_channels": fwhm_ch,
        "grid": {"start_hz": start, "width_hz": width, "nchan": n},
        "aligned": aligned,
        "f_line_hz": f_line,
        "factor_min": summary["factor_min"],
        "factor_max": summary["factor_max"],
        "truth": truth.tolist(),
        "arms": {},
    }
    arms = ["A", "B", "C"] + (["A_lin"] if ratio == 1 else [])
    if aligned:
        # Post hoc: regrid nearest at the input width first, then average
        # pairs of output channels (the other order of the two steps).
        arms.append("A_rg_avg")
    for kind, data in sets.items():
        ms = write_ms(run / f"{kind}.ms", uvw, a1, a2, times, xyz, ra, freq, w, data)
        src = ms
        if ratio == 2:
            pair = 0.5 * (data[:, 0::2] + data[:, 1::2])
            fpair = 0.5 * (freq[0::2] + freq[1::2])
            src = write_ms(
                run / f"{kind}-avg.ms", uvw, a1, a2, times, xyz, ra, fpair, 2 * w, pair
            )
        for arm in arms:
            prefix = run / f"{kind}-{arm}"
            info = out["arms"].setdefault(arm, {})
            if arm == "A_rg_avg":
                rg = run / f"{kind}-{arm}.ms"
                t_rg = regrid(ms, rg, start - 0.5 * w, w, 2 * n, "nearest")
                t_im = gem(prefix, rg, ["-channels-out", str(2 * n)])
                info[f"{kind}_seconds"] = t_rg + t_im
                info[f"{kind}_bytes_written"] = bytes_of(rg)
                shutil.rmtree(rg)
                fine = dirty(prefix, 2 * n)
                cube = 0.5 * (fine[0::2] + fine[1::2])
            elif arm.startswith("A"):
                interp = "linear" if arm == "A_lin" else "nearest"
                rg = run / f"{kind}-{arm}.ms"
                t_rg = regrid(src, rg, start, width, n, interp)
                t_im = gem(prefix, rg, ["-channels-out", str(n)])
                info[f"{kind}_seconds"] = t_rg + t_im
                info[f"{kind}_bytes_written"] = bytes_of(rg)
                shutil.rmtree(rg)
            else:
                mode = "bin" if arm == "B" else "split"
                info[f"{kind}_seconds"] = gem(
                    prefix,
                    ms,
                    ["-doppler-factors", str(run / "k.bin"), "-doppler-grid",
                     repr(float(start)), repr(float(width)), str(n), "-doppler-mode", mode],
                )  # fmt: skip
                info[f"{kind}_bytes_written"] = 0
            if arm != "A_rg_avg":
                cube = dirty(prefix, n)
            if kind == "line":
                info["cube_peak_pixel"] = [
                    int(i)
                    for i in np.unravel_index(np.argmax(cube.sum(0)), cube.shape[1:])
                ]
                info["spectrum"] = cube.tolist() if False else None
                info["_cube"] = cube
            else:
                c0 = SIZE // 2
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
                info["noise_rms"] = rms.tolist()
                info["noise_mean"] = float(rms.mean())
                info["noise_spread"] = float(rms.std() / rms.mean())
                info["noise_adjacent_corr"] = float(np.mean(corr))
            for p in run.glob(f"{kind}-{arm}-*.fits"):
                p.unlink()
        if ratio == 2:
            shutil.rmtree(src)
        shutil.rmtree(ms)
    # One source pixel for every arm: B's peak of the channel sum.
    pix = out["arms"]["B"]["cube_peak_pixel"]
    for info in out["arms"].values():
        cube = info.pop("_cube")
        info["spectrum"] = cube[:, pix[0], pix[1]].tolist()
    out["pixel"] = pix
    out["pixel_expected_offset_px"] = OFFSET_PX
    (run.parent / f"case-{run.name}.json").write_text(json.dumps(out, indent=1))
    shutil.rmtree(run / "line.ms", ignore_errors=True)
    print(f"{run.name}: done")


def metrics(c, spectrum):
    truth = np.asarray(c["truth"])
    s = np.asarray(spectrum)
    sel = truth > 0.01 * truth.max()
    width = c["grid"]["width_hz"]
    n = c["grid"]["nchan"]
    centres = c["grid"]["start_hz"] + width * np.arange(n)
    v = -C * (centres - c["f_line_hz"]) / c["f_line_hz"] / 1e3  # km/s

    def moments(y):
        y, vv = y[sel], v[sel]
        m1 = (vv * y).sum() / y.sum()
        m2 = math.sqrt(max(((vv - m1) ** 2 * y).sum() / y.sum(), 0.0))
        return m1, m2

    t1, t2 = moments(truth)
    s1, s2 = moments(s)
    return {
        "E_prof": float(np.sqrt(np.mean((s[sel] - truth[sel]) ** 2)) / truth.max()),
        "centroid_err_kms": abs(s1 - t1),
        "width_err_kms": abs(s2 - t2),
    }


def score(paths, out):
    cases = {}
    for p in paths:
        c = json.loads(Path(p).read_text())
        name = Path(p).stem.removeprefix("case-")
        row = {}
        for arm, info in c["arms"].items():
            row[arm] = metrics(c, info["spectrum"]) | {
                k: info[k]
                for k in (
                    "noise_mean",
                    "noise_spread",
                    "noise_adjacent_corr",
                    "line_seconds",
                    "line_bytes_written",
                )
            }
        cases[name] = row
    narrow = [n for n in cases if n.startswith("w3265")]
    verdict = {}
    for mode in ("B", "C"):
        a = {n: cases[n]["A"] for n in cases}
        x = {n: cases[n][mode] for n in cases}
        gain = any(x[n]["E_prof"] <= 0.5 * a[n]["E_prof"] for n in narrow)
        never_worse = all(x[n]["E_prof"] <= 1.1 * a[n]["E_prof"] for n in cases)
        noise_ok = all(
            x[n]["noise_mean"] <= 1.02 * a[n]["noise_mean"]
            and x[n]["noise_adjacent_corr"] <= a[n]["noise_adjacent_corr"] + 0.05
            for n in cases
        )
        parity = all(
            0.9 * a[n]["E_prof"] <= x[n]["E_prof"] <= 1.1 * a[n]["E_prof"]
            and abs(x[n]["noise_mean"] / a[n]["noise_mean"] - 1) <= 0.02
            for n in cases
        )
        verdict[mode] = {
            "gain_case": gain,
            "never_worse": never_worse,
            "noise_ok": noise_ok,
            "outcome_1": gain and never_worse and noise_ok,
            "parity": parity,
        }
    if any(v["outcome_1"] for v in verdict.values()):
        outcome = 1
    elif verdict["B"]["parity"]:
        outcome = 2
    else:
        outcome = 3
    result = {"cases": cases, "verdict": verdict, "outcome": outcome}
    Path(out).write_text(json.dumps(result, indent=1))
    print(json.dumps(verdict, indent=1), "outcome", outcome)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "p0":
        p0(sys.argv[2])
    elif cmd == "case":
        case(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5])
    elif cmd == "aligned":
        case(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], True)
    elif cmd == "score":
        score(sys.argv[2:-1], sys.argv[-1])
    else:
        raise SystemExit(__doc__)
