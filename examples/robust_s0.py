# SPDX-License-Identifier: MIT
"""Robust-solve headroom test, stage 0 (research/robust-solve-s0.md).

Arms N, T, R, TR, O (section 3): flags from snel's Tricolour port and F2's
shared wrapper, solves by upstream QuartiCal 0.2.7 with `solver.robust` off
or on. Four steps, two environments (both WSL):

  prep-sim  RUN OBS_DIR      snelkat venv: f2sim-v calibrator scans' flags and
                             snelkat's reference and N gains (harness check c)
  prep-luno RUN 1934|1830    snelkat venv: the uninjected scan, the reference
                             flags N0, T0 and F2's twelve injections with
                             their N, T, O flags
  qc        RUN SET          QuartiCal venv: one MS per scan or set on
                             WSL's ext4, every job's gains to RUN/SET/gains
  score     RUN OUT.json     any venv: Q per arm, pooled, and the frozen
                             decision (sections 4-6)

RUN is the run root (ext4). F2's own Q3 reproduction (check a) is
`examples/f2_measure.py` run unchanged.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

EXAMPLES = Path(__file__).resolve().parent
MORPHOLOGIES = ("narrowband", "time-burst", "antenna-local", "single-baseline")
SEEDS = (19, 20, 21)
GRID = (2, 32)
QC_VENV = Path(
    os.environ.get("QC_VENV", "~/Build/tmp/20261123-dd15/venv-qc027")
).expanduser()
LUNO_SETS = {"1934": "luno-1934", "1830": "luno-1830"}


def pack(flags):
    return {"shape": np.array(flags.shape), "bits": np.packbits(flags, axis=None)}


def unpack(npz, name):
    shape = tuple(npz[f"{name}_shape"])
    return (
        np.unpackbits(npz[f"{name}_bits"], count=int(np.prod(shape)))
        .reshape(shape)
        .astype(bool)
    )


def save_flags(path, **flags):
    out = {}
    for k, v in flags.items():
        p = pack(v)
        out[f"{k}_shape"], out[f"{k}_bits"] = p["shape"], p["bits"]
    np.savez(path, **out)


def write_meta(path, scan, extra=None):
    meta = {
        "nant": int(scan["nant"]),
        "nrow": len(scan["times"]),
        "nchan": len(scan["chan_freq"]),
    }
    meta.update(extra or {})
    np.savez(
        path / "geometry.npz",
        antenna1=scan["antenna1"],
        antenna2=scan["antenna2"],
        times=scan["times"],
        antenna_position=np.asarray(scan["antenna_position"], np.float64),
        chan_freq=np.asarray(scan["chan_freq"], np.float64),
        chan_width=np.asarray(scan["chan_width"], np.float64),
        corr_type=np.asarray(scan["corr_type"], np.int32),
    )
    (path / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


# -- prep (snelkat venv) -------------------------------------------------------------


def prep_sim(args):
    sys.path.insert(0, str(EXAMPLES))
    import f2_measure as fm
    from snel import f2flag as ff
    from snel import f2flag_sim as fs

    root = Path(args.run) / "sim"
    shared_steps = ff.shared_strategy("calibrator")
    t_steps = ff.strategy(ff.STRATEGIES["calibrator"])
    for s in fs.scans_of(args.obs, "calibrator"):
        out = root / f"scan{s.meta['scan']}"
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        scan = fm.load_scan(s)
        shared, _ = ff.run_strategy(scan, shared_steps)
        tflags, _ = ff.run_strategy(scan, t_steps)
        oflags = shared | (scan["amp"] > 0)
        save_flags(out / "flags.npz", N=shared, T=tflags, O=oflags)
        clean = (scan["data"] - scan["rfi"]).astype(np.complex64)
        ref, _, _ = ff.solve(scan, shared, data=clean)
        sol_n, _, _ = ff.solve(scan, shared)
        np.savez(
            out / "rang.npz",
            ref_gains=ref.gains,
            ref_valid=ref.flags == 0,
            n_gains=sol_n.gains,
            n_valid=sol_n.flags == 0,
        )
        write_meta(
            out,
            scan,
            {
                "source": str(s.path),
                "sigma": float(scan["sigma"]),
                "flagged": {
                    "N": float(shared.mean()),
                    "T": float(tflags.mean()),
                    "O": float(oflags.mean()),
                },
                "prep_seconds": time.perf_counter() - t0,
            },
        )
        print(out, time.perf_counter() - t0, flush=True)


def prep_luno(args):
    sys.path.insert(0, str(EXAMPLES))
    import f2_real as fr

    root = Path(args.run) / LUNO_SETS[args.set]
    (root / "cases").mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    steps = fr.steps_for("calibrator")
    scan = fr.load(args.set)
    elig = scan["eligible"]
    n0 = fr.arm_flags(scan, "shared", steps, {})
    t0f = fr.arm_flags(scan, "T", steps, {})
    save_flags(root / "flags_ref.npz", N0=n0, T0=t0f)
    np.save(root / "data.npy", scan["data"])
    write_meta(
        root,
        scan,
        {
            "set": args.set,
            "field": scan["field"],
            "input_flagged": float(scan["input_flags"].any(-1).mean()),
            "eligible": int(elig.sum()),
            "flagged": {"N0": float(n0.mean()), "T0": float(t0f.mean())},
        },
    )
    model, weights = _luno_model_weights(args.set)
    np.save(root / "model.npy", model)
    np.save(root / "weights.npy", weights)
    del model
    state = {
        "data": scan["data"],
        "train": elig,
        "validation": np.zeros_like(elig),
        "test": np.zeros_like(elig),
        "original_flags": scan["input_flags"],
        "original_rows": scan["input_flags"].all(axis=(1, 2)),
        "antenna1": scan["antenna1"],
        "antenna2": scan["antenna2"],
        "times": scan["times"],
        "weights": weights,
        "window": np.ones(elig.shape[1], bool),
    }
    sigma = fr.per_baseline_noise(
        scan["data"], elig, scan["antenna1"], scan["antenna2"]
    )
    for morphology in MORPHOLOGIES:
        for seed in SEEDS:
            t = time.perf_counter()
            rows, chans, phasor = fr.inject(scan, state, morphology, seed)
            values = (fr.STRENGTH * sigma[rows] * phasor).astype(np.complex64)
            data = scan["data"].copy()
            data[rows, chans, :] += values[:, None]
            nf = fr.arm_flags(scan, "shared", steps, {}, data)
            tf = fr.arm_flags(scan, "T", steps, {}, data)
            mask = np.zeros_like(nf)
            mask[rows, chans] = True
            of = nf | mask
            name = f"{morphology}-{seed}"
            save_flags(root / "cases" / f"{name}-flags.npz", N=nf, T=tf, O=of)
            np.savez(
                root / "cases" / f"{name}-inject.npz",
                rows=rows,
                chans=chans,
                values=values,
            )
            info = {
                "case": name,
                "cells": len(rows),
                "under_shared": int(nf[rows, chans].sum()),
                "t_recall": float(tf[rows, chans].mean()) if len(rows) else None,
                "seconds": time.perf_counter() - t,
            }
            (root / "cases" / f"{name}.json").write_text(json.dumps(info))
            print(json.dumps(info), flush=True)
    print("prep", args.set, time.perf_counter() - t0, flush=True)


def _luno_model_weights(which):
    """MODEL_DATA and WEIGHT_SPECTRUM in `f2_real.load`'s row order."""
    import f2_real as fr
    from snel import core_campaign_1830 as l2
    from snel import core_campaign_array as array

    if which == "1934":
        arrays, _, _ = array.decode_inputs(None, roots=fr.ROOTS_1934)
    else:
        roots = (fr.FETCH_1830 / "objects", *fr.ROOTS_1934)
        arrays, _, _ = l2.decode_inputs(l2.GROUP, roots)
    return (
        np.ascontiguousarray(arrays["MODEL_DATA"], np.complex64),
        np.ascontiguousarray(arrays["WEIGHT_SPECTRUM"], np.float32),
    )


# -- QuartiCal (QuartiCal venv) ---------------------------------------------------


def create_ms(path, geo, meta, columns):
    from casacore.tables import default_ms, makearrcoldesc, maketabdesc, table

    nrow, nchan, nant = meta["nrow"], meta["nchan"], meta["nant"]
    descs = [
        makearrcoldesc(c, 0j, shape=[nchan, 4], valuetype="complex") for c in columns
    ]
    descs += [
        makearrcoldesc("WEIGHT_SPECTRUM", 0.0, shape=[nchan, 4], valuetype="float"),
        makearrcoldesc("FLAG", False, shape=[nchan, 4]),
        makearrcoldesc("WEIGHT", 0.0, shape=[4], valuetype="float"),
        makearrcoldesc("SIGMA", 0.0, shape=[4], valuetype="float"),
    ]
    rows_per_tile = max(1, 32768 // (nchan * 4))
    dminfo = {}
    for i, c in enumerate([*columns, "WEIGHT_SPECTRUM", "FLAG"]):
        dminfo[f"*{i + 1}"] = {
            "TYPE": "TiledColumnStMan",
            "NAME": f"Tiled{c}",
            "COLUMNS": [c],
            "SPEC": {"DEFAULTTILESHAPE": [4, nchan, rows_per_tile]},
        }
    t = default_ms(str(path), maketabdesc(descs), dminfo)
    t.addrows(nrow)
    times = geo["times"]
    utimes = np.unique(times)
    dt = float(np.median(np.diff(utimes))) if len(utimes) > 1 else 8.0
    t.putcol("TIME", times)
    t.putcol("TIME_CENTROID", times)
    t.putcol("INTERVAL", np.full(nrow, dt))
    t.putcol("EXPOSURE", np.full(nrow, dt))
    t.putcol("ANTENNA1", geo["antenna1"].astype(np.int32))
    t.putcol("ANTENNA2", geo["antenna2"].astype(np.int32))
    t.putcol("UVW", np.zeros((nrow, 3)))
    for c in ("SCAN_NUMBER",):
        t.putcol(c, np.ones(nrow, np.int32))
    for c in (
        "FIELD_ID",
        "DATA_DESC_ID",
        "ARRAY_ID",
        "OBSERVATION_ID",
        "PROCESSOR_ID",
        "STATE_ID",
        "FEED1",
        "FEED2",
    ):
        t.putcol(c, np.zeros(nrow, np.int32))
    t.putcol("FLAG_ROW", np.zeros(nrow, bool))
    t.putcol("WEIGHT", np.ones((nrow, 4), np.float32))
    t.putcol("SIGMA", np.ones((nrow, 4), np.float32))
    t.close()

    def sub(name, n):
        s = table(f"{path}/{name}", readonly=False, ack=False)
        s.addrows(n)
        return s

    s = sub("ANTENNA", nant)
    pos = geo["antenna_position"]
    s.putcol("NAME", np.array([f"m{i:03d}" for i in range(nant)]))
    s.putcol("STATION", np.array([f"m{i:03d}" for i in range(nant)]))
    s.putcol("TYPE", np.array(["GROUND-BASED"] * nant))
    s.putcol("MOUNT", np.array(["ALT-AZ"] * nant))
    s.putcol("POSITION", pos[:nant])
    s.putcol("OFFSET", np.zeros((nant, 3)))
    s.putcol("DISH_DIAMETER", np.full(nant, 13.5))
    s.putcol("FLAG_ROW", np.zeros(nant, bool))
    s.close()
    s = sub("FEED", nant)
    s.putcol("ANTENNA_ID", np.arange(nant, dtype=np.int32))
    s.putcol("FEED_ID", np.zeros(nant, np.int32))
    s.putcol("SPECTRAL_WINDOW_ID", np.full(nant, -1, np.int32))
    s.putcol("TIME", np.full(nant, float(times.mean())))
    s.putcol("INTERVAL", np.full(nant, float(times.max() - times.min() + dt)))
    s.putcol("NUM_RECEPTORS", np.full(nant, 2, np.int32))
    s.putcol("BEAM_ID", np.full(nant, -1, np.int32))
    for i in range(nant):
        s.putcell("BEAM_OFFSET", i, np.zeros((2, 2)))
        s.putcell("POLARIZATION_TYPE", i, np.array(["X", "Y"]))
        s.putcell("POL_RESPONSE", i, np.eye(2, dtype=np.complex64))
        s.putcell("RECEPTOR_ANGLE", i, np.array([-np.pi / 2, -np.pi / 2]))
    s.putcol("POSITION", np.zeros((nant, 3)))
    s.close()
    freq, width = geo["chan_freq"], geo["chan_width"]
    s = sub("SPECTRAL_WINDOW", 1)
    s.putcell("CHAN_FREQ", 0, freq)
    s.putcell("CHAN_WIDTH", 0, width)
    s.putcell("EFFECTIVE_BW", 0, width)
    s.putcell("RESOLUTION", 0, width)
    s.putcol("REF_FREQUENCY", np.array([freq[0]]))
    s.putcol("NUM_CHAN", np.array([nchan], np.int32))
    s.putcol("TOTAL_BANDWIDTH", np.array([float(width.sum())]))
    s.putcol("MEAS_FREQ_REF", np.array([5], np.int32))
    s.putcol("NAME", np.array(["L"]))
    s.putcol("NET_SIDEBAND", np.array([1], np.int32))
    s.putcol("FLAG_ROW", np.array([False]))
    s.close()
    s = sub("POLARIZATION", 1)
    s.putcol("NUM_CORR", np.array([4], np.int32))
    s.putcell("CORR_TYPE", 0, np.asarray(geo["corr_type"], np.int32))
    s.putcell("CORR_PRODUCT", 0, np.array([[0, 0], [0, 1], [1, 0], [1, 1]], np.int32))
    s.putcol("FLAG_ROW", np.array([False]))
    s.close()
    s = sub("DATA_DESCRIPTION", 1)
    s.putcol("SPECTRAL_WINDOW_ID", np.array([0], np.int32))
    s.putcol("POLARIZATION_ID", np.array([0], np.int32))
    s.putcol("FLAG_ROW", np.array([False]))
    s.close()
    s = sub("FIELD", 1)
    direction = np.array([[0.0, -0.6]])
    for col in ("DELAY_DIR", "PHASE_DIR", "REFERENCE_DIR"):
        s.putcell(col, 0, direction)
    s.putcol("NAME", np.array(["CAL"]))
    s.putcol("NUM_POLY", np.zeros(1, np.int32))
    s.putcol("TIME", np.array([float(times[0])]))
    s.putcol("FLAG_ROW", np.zeros(1, bool))
    s.close()
    s = sub("OBSERVATION", 1)
    s.putcol("TELESCOPE_NAME", np.array(["MeerKAT"]))
    s.putcell("TIME_RANGE", 0, np.array([times.min(), times.max()]))
    s.close()


def run_qc(ms, column, robust, gaindir, logdir, threads):
    cmd = [
        str(QC_VENV / "bin/goquartical"),
        f"input_ms.path={ms}",
        f"input_ms.data_column={column}",
        "input_ms.weight_column=WEIGHT_SPECTRUM",
        "input_ms.time_chunk=0",
        "input_ms.freq_chunk=256",
        "input_model.recipe=MODEL_DATA",
        "solver.terms=[G]",
        "solver.iter_recipe=[50,50,50]",
        "solver.convergence_criteria=1e-7",
        "solver.convergence_fraction=0.99",
        "solver.reference_antenna=0",
        f"solver.robust={'true' if robust else 'false'}",
        "solver.threads=1",
        "mad_flags.enable=false",
        "output.flags=false",
        "output.overwrite=true",
        f"output.gain_directory={gaindir}",
        f"output.log_directory={logdir}",
        f"dask.threads={threads}",
        "G.type=complex",
        f"G.time_interval={GRID[0]}",
        f"G.freq_interval={GRID[1]}",
    ]
    t = time.perf_counter()
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    wall = time.perf_counter() - t
    return res, wall


def read_gains(gaindir):
    from daskms.experimental.zarr import xds_from_zarr

    xdss = xds_from_zarr(f"{gaindir}::G")
    xdss = sorted(xdss, key=lambda x: float(x.gain_freq.values[0]))
    gains = np.concatenate([x.gains.values for x in xdss], axis=1)
    flags = np.concatenate([x.gain_flags.values for x in xdss], axis=1)
    nt, nf, na = gains.shape[:3]
    g = gains[:, :, :, 0, :].reshape(nt, nf, na, 2, 2)
    return g, flags[:, :, :, 0] == 0, len(xdss)


def qc(args):
    from casacore.tables import table

    run = Path(args.run)
    set_dir = run / args.set
    scratch = Path(args.scratch or (run / "ms"))
    scratch.mkdir(parents=True, exist_ok=True)
    jobs_done = []
    if args.set == "sim":
        units = sorted(p for p in set_dir.glob("scan*") if p.is_dir())
    else:
        units = [set_dir]
    for unit in units:
        meta = json.loads((unit / "meta.json").read_text())
        geo = dict(np.load(unit / "geometry.npz"))
        order = np.lexsort((geo["antenna2"], geo["antenna1"], geo["times"]))
        geo_s = {
            k: (v[order] if k in ("antenna1", "antenna2", "times") else v)
            for k, v in geo.items()
        }
        ms = scratch / f"{args.set}-{unit.name}.ms"
        gdir = unit / "gains"
        gdir.mkdir(exist_ok=True)
        if ms.exists():
            shutil.rmtree(ms)
        t0 = time.perf_counter()
        if args.set == "sim":
            src = Path(meta["source"])
            data = np.load(src / "data.npy", mmap_mode="r")
            rfi = np.load(src / "rfi.npy", mmap_mode="r")
            create_ms(ms, geo_s, meta, ["DATA", "CLEAN_DATA", "MODEL_DATA"])
            tb = table(str(ms), readonly=False, ack=False)
            tb.putcol("DATA", np.ascontiguousarray(data[order]))
            tb.putcol(
                "CLEAN_DATA",
                np.ascontiguousarray((data[order] - rfi[order]).astype(np.complex64)),
            )
            tb.putcol(
                "MODEL_DATA", np.ascontiguousarray(np.load(src / "model.npy")[order])
            )
            w = np.float32(1.0 / meta["sigma"] ** 2)
            tb.putcol("WEIGHT_SPECTRUM", np.full((meta["nrow"], meta["nchan"], 4), w))
            fl = np.load(unit / "flags.npz")
            flagsets = {k: unpack(fl, k)[order] for k in ("N", "T", "O")}
            jobs = [
                ("ref", "CLEAN_DATA", "N", False),
                ("N", "DATA", "N", False),
                ("T", "DATA", "T", False),
                ("R", "DATA", "N", True),
                ("TR", "DATA", "T", True),
                ("O", "DATA", "O", False),
            ]
            runs = [(None, jobs)]
        else:
            create_ms(ms, geo_s, meta, ["DATA", "DATA_INJ", "MODEL_DATA"])
            tb = table(str(ms), readonly=False, ack=False)
            base = np.load(unit / "data.npy")[order]
            tb.putcol("DATA", base)
            tb.putcol("MODEL_DATA", np.load(unit / "model.npy")[order])
            tb.putcol("WEIGHT_SPECTRUM", np.load(unit / "weights.npy")[order])
            fr = np.load(unit / "flags_ref.npz")
            flagsets = {k: unpack(fr, k)[order] for k in ("N0", "T0")}
            refs = [
                ("N0", "DATA", "N0", False),
                ("T0", "DATA", "T0", False),
                ("R0", "DATA", "N0", True),
                ("TR0", "DATA", "T0", True),
            ]
            runs = [(None, refs)]
            inv = np.empty_like(order)
            inv[order] = np.arange(len(order))
            for morphology in MORPHOLOGIES:
                for seed in SEEDS:
                    runs.append((f"{morphology}-{seed}", None))
        tb.flush()
        print(unit.name, "ms written", time.perf_counter() - t0, flush=True)
        for case, jobs in runs:
            if case is not None:
                inj = np.load(unit / "cases" / f"{case}-inject.npz")
                cf = np.load(unit / "cases" / f"{case}-flags.npz")
                flagsets = {k: unpack(cf, k)[order] for k in ("N", "T", "O")}
                d = base.copy()
                d[inv[inj["rows"]], inj["chans"], :] += inj["values"][:, None]
                tb.putcol("DATA_INJ", d)
                del d
                jobs = [
                    (f"{case}-N", "DATA_INJ", "N", False),
                    (f"{case}-T", "DATA_INJ", "T", False),
                    (f"{case}-R", "DATA_INJ", "N", True),
                    (f"{case}-TR", "DATA_INJ", "T", True),
                    (f"{case}-O", "DATA_INJ", "O", False),
                ]
            for name, column, flagname, robust in jobs:
                out = gdir / f"{name}.npz"
                if out.exists() and not args.force:
                    continue
                f = flagsets[flagname]
                tb.putcol(
                    "FLAG",
                    np.ascontiguousarray(np.broadcast_to(f[..., None], f.shape + (4,))),
                )
                tb.flush()
                gd = scratch / f"gains-{name}"
                ld = scratch / f"logs-{name}"
                # QuartiCal waits on our write lock: close the table while it runs.
                tb.close()
                res, wall = run_qc(ms, column, robust, gd, ld, args.threads)
                tb = table(str(ms), readonly=False, ack=False)
                (gdir / f"{name}.log").write_text(res.stdout + res.stderr)
                if res.returncode != 0:
                    print(name, "FAILED rc", res.returncode, flush=True)
                    print(res.stderr[-3000:], flush=True)
                    raise SystemExit(1)
                g, valid, nds = read_gains(gd)
                np.savez(
                    out, gains=g, valid=valid, wall=wall, robust=robust,
                    flags=flagname, column=column, datasets=nds,
                )  # fmt: skip
                shutil.rmtree(gd, ignore_errors=True)
                shutil.rmtree(ld, ignore_errors=True)
                jobs_done.append(name)
                print(name, f"{wall:.1f} s", g.shape, float(valid.mean()), flush=True)
        tb.close()
        if not args.keep_ms:
            shutil.rmtree(ms)
    print("done", len(jobs_done), flush=True)


# -- score ------------------------------------------------------------------------


def baselines(geo):
    a1, a2 = geo["antenna1"], geo["antenna2"]
    keep = a1 != a2
    pairs = np.unique(np.stack([a1[keep], a2[keep]], 1), axis=0)
    return pairs[:, 0], pairs[:, 1]


def products(gains, valid, p, q):
    gp, gq = gains[:, :, p], gains[:, :, q]
    prod = np.einsum("tfbij,tfbkj->tfbik", gp, np.conj(gq))
    return prod, valid[:, :, p] & valid[:, :, q]


def load_job(unit, name, p, q):
    z = np.load(unit / "gains" / f"{name}.npz")
    prod, ok = products(z["gains"], z["valid"], p, q)
    return prod, ok, float(z["wall"])


def sums(prod, ref, ok):
    d = (np.abs(prod - ref) ** 2).sum(axis=(-1, -2))
    r = (np.abs(ref) ** 2).sum(axis=(-1, -2))
    num, den = float(d[ok].sum()), float(r[ok].sum())
    return num, den, np.sqrt(d[ok] / r[ok])


def summarize(acc):
    out = {}
    for arm, v in acc.items():
        cells = np.concatenate(v["cells"]) if v["cells"] else np.array([np.nan])
        out[arm] = {
            "Q": float(np.sqrt(v["num"] / v["den"])) if v["den"] else None,
            "median": float(np.median(cells)),
            "p95": float(np.percentile(cells, 95)),
            "num": v["num"],
            "den": v["den"],
        }
    return out


def add(acc, arm, num, den, cells):
    a = acc.setdefault(arm, {"num": 0.0, "den": 0.0, "cells": []})
    a["num"] += num
    a["den"] += den
    a["cells"].append(cells)


def decide(q):
    o, n = q["O"]["Q"], q["N"]["Q"]
    t, r, tr = q["T"]["Q"], q["R"]["Q"], q["TR"]["Q"]
    if o > 0.90 * n:
        return {"outcome": "stop: no signal", "O/N": o / n}
    best = min(t, r, tr)
    rob = min(r, tr)
    if best <= 1.10 * o:
        if rob <= 1.10 * o and rob <= 0.90 * t:
            what = "stop: no headroom; QuartiCal's robust mode takes the gain"
        else:
            what = "stop: no headroom; Tricolour already takes it"
        return {"outcome": what, "O/N": o / n, "best/O": best / o, "robust/T": rob / t}
    return {"outcome": "go", "O/N": o / n, "best/O": best / o, "robust/T": rob / t}


def score(args):
    run = Path(args.run)
    result = {"note": "research/robust-solve-s0.md"}
    # S: f2sim-v, F2's reference (QuartiCal robust off on DATA - RFI).
    sim = run / "sim"
    if sim.exists():
        acc, harness, walls = {}, {}, {}
        rang_acc = {"num": 0.0, "den": 0.0, "dnum": 0.0, "dden": 0.0}
        lost = {}
        for unit in sorted(p for p in sim.glob("scan*") if p.is_dir()):
            geo = dict(np.load(unit / "geometry.npz"))
            p, q = baselines(geo)
            ref, ok_ref, _ = load_job(unit, "ref", p, q)
            jobs = {a: load_job(unit, a, p, q) for a in ("N", "T", "R", "TR", "O")}
            ok = ok_ref.copy()
            for _, okj, _ in jobs.values():
                ok &= okj
            walls[unit.name] = {}
            lost[unit.name] = {"common_valid": int(ok.sum()), "total": int(ok.size)}
            for a, (prod, _, wall) in jobs.items():
                num, den, cells = sums(prod, ref, ok)
                add(acc, a, num, den, cells)
                walls[unit.name][a] = wall
            # harness (c): QuartiCal N against snelkat N on the same cells.
            rz = np.load(unit / "rang.npz")
            rref, rok0 = products(rz["ref_gains"], rz["ref_valid"], p, q)
            rn, rokn = products(rz["n_gains"], rz["n_valid"], p, q)
            if rn.shape != jobs["N"][0].shape:
                raise SystemExit(f"grid mismatch {rn.shape} {jobs['N'][0].shape}")
            okc = ok & rok0 & rokn
            rang_acc["num"] += float((np.abs(rn - rref) ** 2)[okc].sum())
            rang_acc["den"] += float((np.abs(rref) ** 2)[okc].sum())
            rang_acc["dnum"] += float((np.abs(jobs["N"][0] - rn) ** 2)[okc].sum())
            rang_acc["dden"] += float((np.abs(rn) ** 2)[okc].sum())
        qs = summarize(acc)
        rang_n = np.sqrt(rang_acc["num"] / rang_acc["den"])
        diff = np.sqrt(rang_acc["dnum"] / rang_acc["dden"])
        harness = {
            "rang_N_Q_same_cells": float(rang_n),
            "qc_vs_rang_N_rms": float(diff),
            "c_ratio": float(diff / rang_n),
            "c_pass": bool(diff <= 0.25 * rang_n),
        }
        if args.f2_measure:
            f2 = json.loads(Path(args.f2_measure).read_text())["q3"]
            frozen = {"T": 0.0318, "N": 0.0232, "O": 0.0038}
            harness["a"] = {
                k: [f2[k], v, abs(f2[k] / v - 1)] for k, v in frozen.items()
            }
            harness["a_pass"] = all(
                abs(f2[k] / v - 1) <= 0.02 for k, v in frozen.items()
            )
            harness["b"] = {k: [qs[k]["Q"], f2[k], qs[k]["Q"] / f2[k]] for k in frozen}
            harness["b_pass"] = (
                all(abs(qs[k]["Q"] / f2[k] - 1) <= 0.15 for k in frozen)
                and qs["O"]["Q"] < qs["N"]["Q"] < qs["T"]["Q"]
            )
        result["sim"] = {
            "arms": qs,
            "support": lost,
            "harness": harness,
            "reading": decide(qs),
            "qc_wall_s": walls,
        }
    # L1, L2: matched references; common reference reported.
    pooled, pooled_common, sets = {}, {}, {}
    for name in LUNO_SETS.values():
        unit = run / name
        if not (unit / "gains").exists():
            continue
        geo = dict(np.load(unit / "geometry.npz"))
        p, q = baselines(geo)
        refs = {a: load_job(unit, a, p, q) for a in ("N0", "T0", "R0", "TR0")}
        matched = {"N": "N0", "O": "N0", "T": "T0", "R": "R0", "TR": "TR0"}
        controls = {}
        okr = np.ones_like(refs["N0"][1])
        for v in refs.values():
            okr &= v[1]
        for a in ("T0", "R0", "TR0"):
            num, den, _ = sums(refs[a][0], refs["N0"][0], okr)
            controls[f"{a} vs N0"] = float(np.sqrt(num / den))
        acc, accc, cases = {}, {}, []
        for morphology in MORPHOLOGIES:
            for seed in SEEDS:
                case = f"{morphology}-{seed}"
                jobs = {
                    a: load_job(unit, f"{case}-{a}", p, q)
                    for a in ("N", "T", "R", "TR", "O")
                }
                ok = okr.copy()
                for v in jobs.values():
                    ok &= v[1]
                info = json.loads((unit / "cases" / f"{case}.json").read_text())
                rec = {"case": case, "cells": info["cells"],
                       "under_shared": info["under_shared"],
                       "common_valid": int(ok.sum()), "total": int(ok.size)}  # fmt: skip
                for a, (prod, _, wall) in jobs.items():
                    num, den, cells = sums(prod, refs[matched[a]][0], ok)
                    add(acc, a, num, den, cells)
                    add(pooled, a, num, den, cells)
                    rec[a] = float(np.sqrt(num / den)) if den else None
                    cnum, cden, ccells = sums(prod, refs["N0"][0], ok)
                    add(accc, a, cnum, cden, ccells)
                    add(pooled_common, a, cnum, cden, ccells)
                    rec[f"{a}_common"] = float(np.sqrt(cnum / cden)) if cden else None
                    rec[f"{a}_wall"] = wall
                cases.append(rec)
        sets[name] = {
            "matched": summarize(acc),
            "common": summarize(accc),
            "controls_uninjected": controls,
            "ref_walls": {a: v[2] for a, v in refs.items()},
            "cases": cases,
            "reading": decide(summarize(acc)),
        }
    if sets:
        qs = summarize(pooled)
        result["luno"] = {
            "sets": sets,
            "pooled_matched": qs,
            "pooled_common": summarize(pooled_common),
            "decision": decide(qs),
            "reading_common_reference": decide(summarize(pooled_common)),
        }
    Path(args.out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    brief = {
        k: v
        for k, v in {
            "sim": result.get("sim", {}).get("arms"),
            "harness": result.get("sim", {}).get("harness"),
            "luno": result.get("luno", {}).get("pooled_matched"),
            "decision": result.get("luno", {}).get("decision"),
        }.items()
        if v is not None
    }
    print(json.dumps(brief, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prep-sim")
    a.add_argument("run")
    a.add_argument("obs", type=Path)
    a = sub.add_parser("prep-luno")
    a.add_argument("run")
    a.add_argument("set", choices=sorted(LUNO_SETS))
    a = sub.add_parser("qc")
    a.add_argument("run")
    a.add_argument("set")
    a.add_argument("--scratch")
    a.add_argument("--threads", type=int, default=4)
    a.add_argument("--force", action="store_true")
    a.add_argument("--keep-ms", action="store_true")
    a = sub.add_parser("score")
    a.add_argument("run")
    a.add_argument("out")
    a.add_argument("--f2-measure", help="examples/f2_measure.py's JSON (check a)")
    args = ap.parse_args()
    {"prep-sim": prep_sim, "prep-luno": prep_luno, "qc": qc, "score": score}[args.cmd](
        args
    )


if __name__ == "__main__":
    main()
