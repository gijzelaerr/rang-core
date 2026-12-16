# SPDX-License-Identifier: MIT
"""Issue #415: the post-P5 lsm predict of UHF gate run D's model step, at
full size (every 1934-638 row, 4,096 channels, D's 7,779-component
catalogue), in memory, without the MS reads and writes around it.

    python time_model_415.py prep MS LSM ROWS.npy OUT.npz [--field NAME]
    python time_model_415.py full IN.npz LSM OUT.json [--chunk ROWS]
                             [--repeats K] [--threads N]
    python time_model_415.py pair IN.npz LSM OUT.json [--threads N ...]

`prep` reads the field's UVW rows, CHAN_FREQ and phase centre once and saves
them (and the 2,000-row model-row sample's UVW, ROWS.npy) to OUT.npz, so the
timed runs read no MS. `full` times `core.predict_components` over all rows
in chunks of `--chunk` rows, as calibrate's `calmodels.set_model` calls it,
at the method of `RANG_PREDICT_METHOD` (unset: P5's recurrence), and records
per-chunk wall and process CPU seconds and a checksum of each chunk's
visibilities (sum of |V|; the output is not kept). `pair` times direct and
recurrence on the 2,000-row sample at each `--threads`, alternating, for a
same-session ratio against `p5-check-D-2000rows.json`.
"""

import argparse
import json
import os
import platform
import time

import numpy as np
from rang import core, core_ms
from rang.formats import sky


def prep(a):
    with core_ms.open_table(os.path.join(a.ms, "FIELD")) as t:
        names = list(t.getcol("NAME"))
        fid = names.index(a.field)
        centre = np.asarray(t.getcol("PHASE_DIR"), np.float64)[fid].reshape(-1)[:2]
    with core_ms.open_table(os.path.join(a.ms, "SPECTRAL_WINDOW")) as t:
        freq = np.asarray(t.getcol("CHAN_FREQ"), np.float64)[0]
    t0 = time.perf_counter()
    with core_ms.open_table(a.ms) as t:
        field = np.asarray(t.getcol("FIELD_ID"))
        sel = np.flatnonzero(field == fid)
        uvw_all = np.asarray(t.getcol("UVW"), np.float64)
    rows = np.load(a.rows)
    np.savez(
        a.out, uvw=uvw_all[sel], rows=sel, sample_rows=rows,
        sample_uvw=uvw_all[rows], freq=freq, centre=centre,
        field=a.field, ms=a.ms, nrows_ms=len(field),
    )  # fmt: skip
    print(f"{len(sel)} rows of {a.field} of {len(field)}, {len(freq)} channels, "
          f"read {time.perf_counter() - t0:.1f} s")  # fmt: skip


def _load(a):
    d = np.load(a.inp)
    args = sky.components(sky.load_any(a.lsm), tuple(d["centre"]))
    return d, args


def _head(a, d, args):
    return {
        "host": platform.node(), "lsm": a.lsm, "ms": str(d["ms"]),
        "field": str(d["field"]), "channels": len(d["freq"]),
        "components": len(args["flux"]),
        "env": {k: v for k, v in os.environ.items()
                if k.startswith(("RANG_", "RAYON_", "OMP_"))},
    }  # fmt: skip


def full(a):
    d, args = _load(a)
    uvw, freq = d["uvw"], d["freq"]
    out = _head(a, d, args)
    out.update(rows=len(uvw), chunk=a.chunk, threads=a.threads, runs=[])
    for r in range(a.repeats):
        chunks, sums = [], []
        w0, c0 = time.perf_counter(), time.process_time()
        for s in range(0, len(uvw), a.chunk):
            w1, c1 = time.perf_counter(), time.process_time()
            v = core.predict_components(
                uvw[s : s + a.chunk], freq, **args, threads=a.threads
            )
            chunks.append([round(time.perf_counter() - w1, 3),
                           round(time.process_time() - c1, 2)])  # fmt: skip
            sums.append(float(np.abs(v).sum()))
            del v
        wall, cpu = time.perf_counter() - w0, time.process_time() - c0
        out["runs"].append({
            "repeat": r, "seconds": round(wall, 2), "cpu_seconds": round(cpu, 1),
            "cores": round(cpu / wall, 2), "chunks_wall_cpu": chunks,
            "abs_sum": float(np.sum(sums)),
        })  # fmt: skip
        print(f"full repeat {r}: {wall:.1f} s wall, {cpu:.0f} s CPU, "
              f"{cpu / wall:.1f} cores", flush=True)  # fmt: skip
    secs = [x["seconds"] for x in out["runs"]]
    out["seconds"] = secs
    out["median_seconds"] = float(np.median(secs))
    out["identical_runs"] = len({x["abs_sum"] for x in out["runs"]}) == 1
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    return 0


def pair(a):
    d, args = _load(a)
    uvw, freq = d["sample_uvw"], d["freq"]
    out = _head(a, d, args)
    out.update(rows=len(uvw), runs=[])
    saved = os.environ.get("RANG_PREDICT_METHOD")
    for n in a.threads_list:
        vis = {}
        for method in ("direct", "recurrence"):
            os.environ["RANG_PREDICT_METHOD"] = method
            w0, c0 = time.perf_counter(), time.process_time()
            vis[method] = core.predict_components(uvw, freq, **args, threads=n)
            wall, cpu = time.perf_counter() - w0, time.process_time() - c0
            out["runs"].append({"threads": n, "method": method,
                                "seconds": round(wall, 2), "cpu_seconds": round(cpu, 1)})  # fmt: skip
            print(f"pair {n} threads {method}: {wall:.1f} s", flush=True)
        diff = float(np.abs(vis["recurrence"] - vis["direct"]).max())
        out["runs"][-1]["max_abs_diff_jy"] = diff
    if saved is None:
        os.environ.pop("RANG_PREDICT_METHOD", None)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    return 0


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("prep")
    for name in ("ms", "lsm", "rows", "out"):
        q.add_argument(name)
    q.add_argument("--field", default="J1939-6342")
    q = sub.add_parser("full")
    for name in ("inp", "lsm", "out"):
        q.add_argument(name)
    q.add_argument("--chunk", type=int, default=20_000)
    q.add_argument("--repeats", type=int, default=3)
    q.add_argument("--threads", type=int, default=0)
    q = sub.add_parser("pair")
    for name in ("inp", "lsm", "out"):
        q.add_argument(name)
    q.add_argument("--threads", dest="threads_list", type=int, nargs="+",
                   default=[8, 32])  # fmt: skip
    a = p.parse_args()
    return {"prep": prep, "full": full, "pair": pair}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
