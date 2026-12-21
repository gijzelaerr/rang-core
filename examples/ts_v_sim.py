# SPDX-License-Identifier: MIT
"""Task TS-V (issue #62): the Stokes V light-curve simulations
(research/ts-v-62.md, section 4).

Usage (worktree venv):
    python examples/ts_v_sim.py CASE OUTDIR [--ntime N --nant N --nchan N]

CASE is `tsv-dev` or `tsv-held`. As TS-P2's simulations
(examples/ts_p2_sim.py, research/ts-p2.md 4.1): 64 antennas, 64 channels over
856-1712 MHz, 450 x 8 s on SIM-TARGET, static sky in DATA and exactly in
MODEL_DATA, CORRECTED_DATA = sky + transients + noise, DATA =
CORRECTED_DATA x 2 e^{0.7i}, RESIDUAL_DATA = CORRECTED_DATA - MODEL_DATA for
the WSClean oracle only, the last 4 channels flagged in every row, positions
on pixel centres of the 2 arcsec grid within 0.25 deg. Changed (4):

- each transient carries V = p I (XX += I, YY += I, XY += iV, YX -= iV);
  p dev A +1.0, B -1.0, C +0.6, D -0.6, E 0, F none; held-out |p| uniform
  in [0.3, 1] with a random sign for A-D from the layout seed after TS-P2's
  draws, E 0;
- w_XY ~ g_X(a1) g_Y(a2), w_YX ~ g_Y(a1) g_X(a2) (unequal cross hands);
- cell flags 2 % XY only and 2 % YX only besides TS-P2's;
- FLAG_ROW on 2 % of rows, their cells left unflagged.

Writes OUTDIR/<case>.ms, <case>.truth.json (I and V amplitudes, spectra,
sigma_V per interval and per interval and group for the MS-weight arm "ms"
and the unit-weight arm "unit"), <case>.positions.csv and
<case>.provenance.json.
"""

import argparse
import importlib.util
import itertools
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from snel import core_ms_write as tables
from snel import simtruth as st
from snel import simtruth_ms


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(f"{name}.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


p1 = _load("ts_p1_sim")
p2 = _load("ts_p2_sim")

CASES = ("tsv-dev", "tsv-held")
NTIME, NCHAN, GROUPS = 450, 64, 16
ROLES = p1.ROLES
FLAG_ALL, FLAG_XX, FLAG_YY, FLAG_XY, FLAG_YX = 0.03, 0.02, 0.02, 0.02, 0.02
FLAG_CHANNEL, FLAG_ROWS = 10, 0.02
DEV_FRACTION = {"A": 1.0, "B": -1.0, "C": 0.6, "D": -0.6, "E": 0.0, "F": 0.0}
ARMS = ("ms", "unit")


def held_layout(d, ntime):
    """TS-P2's held-out rule (ts_p2_sim.held_layout, reproduced draw for
    draw on one generator), then the V fractions from the same generator."""
    rng = np.random.default_rng(d.seeds["layout"])
    step = p2.SCALE_ARCSEC * st.ARCSEC
    out = {}
    for role, radius in zip(ROLES, p2.RADII_DEG, strict=True):
        angle = rng.uniform(0.0, 2 * math.pi)
        r = radius * st.DEG / step
        out[role] = {"pixel": (round(r * math.cos(angle)), round(r * math.sin(angle)))}

    def amp(lo, hi):
        return float(math.exp(rng.uniform(math.log(lo), math.log(hi))))

    first_d = float(rng.integers(0, int(p1.PERIOD_D)))
    out["D"]["periodic"] = {"first_s": first_d, "amplitude": amp(7.0, 50.0)}
    out["E"]["variable"] = {"mean": amp(5.0, 20.0)}
    busy = set()
    for k in range(int(ntime * d.dt // p1.PERIOD_D) + 1):
        s0 = first_d + k * p1.PERIOD_D
        busy |= set(range(int(s0 // d.dt), int((s0 + p1.LENGTH_D) // d.dt) + 1))
    for role, lengths in (("A", (1, 1)), ("B", (2,)), ("C", (8,))):
        pulses = []
        for n in lengths:
            while True:
                start = int(rng.integers(10, ntime - 10 - n))
                span = set(range(start, start + n))
                if not span & busy:
                    break
            busy |= span
            pulses.append((start, n, amp(7.0, 50.0)))
        out[role]["pulses"] = pulses
    spectra = {
        "A": {"kind": "powerlaw", "alpha": float(rng.uniform(-2.0, 0.0))},
        "B": {
            "kind": "gaussian",
            "centre_hz": float(rng.uniform(1.0e9, 1.5e9)),
            "fwhm_hz": 200e6,
        },
        "C": {"kind": "scintillation", "phase": float(rng.uniform(0.0, 2 * math.pi))},
        "D": {"kind": "flat"},
        "E": {"kind": "powerlaw", "alpha": 1.0},
        "F": {"kind": "flat"},
    }
    fraction = {}
    for role in ("A", "B", "C", "D"):
        size = float(rng.uniform(0.3, 1.0))
        fraction[role] = size if rng.random() < 0.5 else -size
    fraction["E"] = 0.0
    fraction["F"] = 0.0
    return out, spectra, fraction


def sigma_v(wxy, wyx, flags, flag_row, arm):
    """(row, chan) V weights of an arm and the per-sample variance of V."""
    bad = flags[..., 1] | flags[..., 2] | flag_row[:, None]
    if arm == "ms":
        wv = np.minimum(4.0 * wxy, 4.0 * wyx)
    else:
        wv = np.full(wxy.shape, 4.0)
    wv = np.where(bad, 0.0, wv)
    var = (1.0 / wxy + 1.0 / wyx) / 4.0
    return wv, var


def generate(args):
    started = time.perf_counter()
    d = p1.design(args.case, args.nant, args.nchan, args.ntime)
    ntime = args.ntime
    out = Path(args.outdir)
    out.mkdir(parents=True, exist_ok=True)
    ms = out / f"{args.case}.ms"
    if ms.exists():
        raise SystemExit(f"{ms} exists; remove it first")
    unit = p1.sigma_snap(d)
    if args.case == "tsv-dev":
        layout, spectra, fraction = p2.DEV, p2.DEV_SPECTRA, DEV_FRACTION
    else:
        layout, spectra, fraction = held_layout(d, ntime)
    _, ra0, dec0, _, _ = st.FIELDS[p1.TARGET]
    srcs = p2.sources(layout, ra0, dec0)
    amp = p1.truth_flux(layout, d, ntime, unit)  # (ntime, nsrc) I a(t) in Jy
    frac = np.array([fraction[r] for r in ROLES])
    amp_v = amp * frac[None, :]
    spec = np.array([p2.spectrum(spectra[r], d.freq) for r in ROLES])
    xyz_all, diameter_all, names_all = st.antenna_table()
    names = [names_all[i] for i in d.antennas]
    xyz, diameter = xyz_all[d.antennas], diameter_all[d.antennas]
    t_start = st.schedule(st.design("small"))[0][0] - d.dt / 2
    times = t_start + d.dt * (np.arange(ntime) + 0.5)
    fields = np.full(ntime, p1.TARGET, np.int32)
    uvw_ant, _, _ = st.geometry(d, times, fields)
    comps = p1.static_sky(d)
    points = p1.unit_points(srcs)
    nant = len(names)
    a1i, a2i = np.triu_indices(nant, 1)
    nbl = len(a1i)
    nrow = nbl * ntime
    groups = args.groups if d.nchan % args.groups == 0 else 1
    per = d.nchan // groups
    p1.create_ms(ms, nrow, d.nchan, protocol2=True).close()
    rng_w = np.random.default_rng(d.seeds["weights"])
    ant_w = rng_w.uniform(0.5, 1.5, (nant, 2))
    k = np.arange(d.nchan)
    chan_w = 1.0 + 0.5 * np.cos(2 * math.pi * k / 64)
    rng_f = np.random.default_rng(d.seeds["flags"])
    sig_k = {a: np.full(ntime, np.nan) for a in ARMS}
    sig_kg = {a: np.full((ntime, groups), np.nan) for a in ARMS}
    flag_rows = 0
    unflagged_in_flag_rows = 0
    simtruth_ms.fill_subtables(ms, d, names, xyz, diameter, times, fields)
    with tables.table(str(ms / "OBSERVATION"), readonly=False) as t:
        t.putcol("PROJECT", np.array([f"rang-ts-v-{args.case}"]))
        t.putcol("OBSERVER", np.array(["snelkat TS-V simulated truth"]))
    tab = tables.table(str(ms), readonly=False)
    w = np.float32(1.0 / d.sigma**2)
    r0 = 0
    for c0 in range(0, ntime, p1.CHUNK_INTS):
        job = np.arange(c0, min(c0 + p1.CHUNK_INTS, ntime))
        rows = st.chunk_rows(job, a1i, a2i)
        uvw = uvw_ant[rows.tindex, rows.a1] - uvw_ant[rows.tindex, rows.a2]
        model = st.target_coherency(uvw, d.freq, comps)
        si = np.zeros(model.shape[:2], np.complex128)
        sv = np.zeros(model.shape[:2], np.complex128)
        for s, p in enumerate(points):
            a = amp[rows.tindex, s]
            if np.any(a):
                v = st._predict(uvw, d.freq, st._component_arrays([p]))
                si += v * a[:, None] * spec[s][None, :]
                sv += v * (a * frac[s])[:, None] * spec[s][None, :]
        v = model.copy()
        v[..., 0] += si
        v[..., 1] += 1j * sv
        v[..., 2] -= 1j * sv
        v[..., 3] += si
        n = len(rows.tindex)
        base = w * chan_w[None, :]
        wx = base * (ant_w[rows.a1, 0] * ant_w[rows.a2, 0])[:, None]
        wy = base * (ant_w[rows.a1, 1] * ant_w[rows.a2, 1])[:, None]
        wxy = base * (ant_w[rows.a1, 0] * ant_w[rows.a2, 1])[:, None]
        wyx = base * (ant_w[rows.a1, 1] * ant_w[rows.a2, 0])[:, None]
        wspec = np.stack([wx, wxy, wyx, wy], axis=-1)
        scale = np.sqrt(1.0 / wspec) / d.sigma
        u = rng_f.random((n, d.nchan))
        flags = np.zeros((n, d.nchan, 4), bool)
        edges = np.cumsum([FLAG_ALL, FLAG_XX, FLAG_YY, FLAG_XY, FLAG_YX])
        flags[u < edges[0]] = True
        for corr, (lo, hi) in zip((0, 3, 1, 2), itertools.pairwise(edges)):
            flags[(u >= lo) & (u < hi), corr] = True
        if d.nchan > FLAG_CHANNEL:
            flags[:, FLAG_CHANNEL, :] = True
        if d.nchan >= 2 * p2.EMPTY_CHANNELS:
            flags[:, d.nchan - p2.EMPTY_CHANNELS :, :] = True
        flag_row = rng_f.random(n) < FLAG_ROWS
        flag_rows += int(flag_row.sum())
        unflagged_in_flag_rows += int(np.count_nonzero(~flags[flag_row]))
        if not args.noiseless:
            noise = np.concatenate([st.noise_integration(d, t, nbl) for t in job])
            v = v + noise * scale
        data = v.astype(np.complex64)
        model = model.astype(np.complex64)
        tix = times[rows.tindex]
        tab.putcol("UVW", uvw, r0, n)
        tab.putcol("MODEL_DATA", model, r0, n)
        tab.putcol("RESIDUAL_DATA", data - model, r0, n)
        tab.putcol("FLAG", flags, r0, n)
        tab.putcol("CORRECTED_DATA", data, r0, n)
        tab.putcol("DATA", (data * p1.WRONG_COLUMN_GAIN).astype(np.complex64), r0, n)
        tab.putcol("WEIGHT_SPECTRUM", wspec.astype(np.float32), r0, n)
        tab.putcol("WEIGHT", wspec.mean(axis=1).astype(np.float32), r0, n)
        tab.putcol(
            "SIGMA", (1.0 / np.sqrt(wspec.mean(axis=1))).astype(np.float32), r0, n
        )
        # sigma_V from the weights as stored (float32), per arm
        wxy32 = wspec[..., 1].astype(np.float32).astype(np.float64)
        wyx32 = wspec[..., 2].astype(np.float32).astype(np.float64)
        for arm in ARMS:
            wv, var = sigma_v(wxy32, wyx32, flags, flag_row, arm)
            for t in job:
                sel = rows.tindex == t
                s_, vv = wv[sel], var[sel]
                tot = float(s_.sum())
                if tot > 0:
                    sig_k[arm][t] = math.sqrt(float(np.sum(s_**2 * vv))) / tot
                for g in range(groups):
                    sg = s_[:, g * per : (g + 1) * per]
                    vg = vv[:, g * per : (g + 1) * per]
                    tg = float(sg.sum())
                    if tg > 0:
                        sig_kg[arm][t, g] = math.sqrt(float(np.sum(sg**2 * vg))) / tg
        tab.putcol("TIME", tix, r0, n)
        tab.putcol("TIME_CENTROID", tix, r0, n)
        tab.putcol("ANTENNA1", rows.a1.astype(np.int32), r0, n)
        tab.putcol("ANTENNA2", rows.a2.astype(np.int32), r0, n)
        tab.putcol("INTERVAL", np.full(n, d.dt), r0, n)
        tab.putcol("EXPOSURE", np.full(n, d.dt), r0, n)
        tab.putcol("FLAG_ROW", flag_row, r0, n)
        for col, value in (
            ("FIELD_ID", p1.TARGET),
            ("STATE_ID", p1.TARGET),
            ("SCAN_NUMBER", 1),
            ("DATA_DESC_ID", 0),
            ("ARRAY_ID", 0),
            ("OBSERVATION_ID", 0),
            ("FEED1", 0),
            ("FEED2", 0),
            ("PROCESSOR_ID", -1),
        ):
            tab.putcol(col, np.full(n, value, np.int32), r0, n)
        r0 += n
    tab.close()

    def nulls(a):
        return [None if not np.isfinite(x) else float(x) for x in a]

    truth = {
        "case": args.case,
        "field_id": p1.TARGET,
        "scale_arcsec": p2.SCALE_ARCSEC,
        "sigma_jy": d.sigma,
        "sigma_snap_jy": unit,
        "sigma_v_interval_jy": {a: nulls(sig_k[a]) for a in ARMS},
        "groups": groups,
        "sigma_v_cell_jy": {a: [nulls(row) for row in sig_kg[a]] for a in ARMS},
        "flag_row_rows": flag_rows,
        "unflagged_cells_in_flag_rows": unflagged_in_flag_rows,
        "nbaseline": nbl,
        "nchan": d.nchan,
        "freq_hz": [float(f) for f in d.freq],
        "time_mjd_s": times.tolist(),
        "layout": layout,
        "spectra": spectra,
        "spectrum": spec.tolist(),
        "fraction": fraction,
        "sources": srcs,
        "amplitude_jy": amp.tolist(),
        "v_amplitude_jy": amp_v.tolist(),
        "frozen_design": (args.nant, args.nchan, args.ntime) == (None, NCHAN, NTIME),
    }
    st.write_json(out / f"{args.case}.truth.json", truth)
    with open(out / f"{args.case}.positions.csv", "w", encoding="utf-8") as f:
        f.write("name,ra_deg,dec_deg\n")
        for s in srcs:
            f.write(f"{s['name']},{s['ra_deg']!r},{s['dec_deg']!r}\n")
    files = sorted(p for p in ms.rglob("*") if p.is_file())
    prov = {
        "task": "TS-V simulated truth (research/ts-v-62.md, section 4)",
        "case": args.case,
        "ms": str(ms.resolve()),
        "noiseless": bool(args.noiseless),
        "argv": sys.argv,
        "design": d.as_json(),
        "nrow": nrow,
        "ms_bytes": sum(p.stat().st_size for p in files),
        "git": simtruth_ms.git_facts(),
        "versions": simtruth_ms.versions(),
        "seconds": time.perf_counter() - started,
    }
    st.write_json(out / f"{args.case}.provenance.json", prov)
    print(json.dumps({k: prov[k] for k in ("ms", "nrow", "ms_bytes", "seconds")}))
    return ms


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("case", choices=CASES)
    p.add_argument("outdir")
    p.add_argument("--noiseless", action="store_true")
    p.add_argument("--ntime", type=int, default=NTIME)
    p.add_argument("--nant", type=int)
    p.add_argument("--nchan", type=int, default=NCHAN)
    p.add_argument("--groups", type=int, default=GROUPS)
    return generate(p.parse_args(argv))


if __name__ == "__main__":
    main()
