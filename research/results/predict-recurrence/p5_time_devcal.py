# SPDX-License-Identifier: MIT
"""P5 timing on dev-cal: the calibrate stage's lsm predict (D's 1934-638
catalogue) on every row of the flux calibrator in the dev-cal fixture
(1,024 channels), by the direct loop and by the recurrence, alternating.

    python p5_time_devcal.py MS LSM OUT.json [--field NAME] [--threads N]
                             [--chunk ROWS] [--repeats K]

The MS is read only (UVW, FIELD_ID, the spectral window, the field's phase
centre). It times `core.predict_components` alone, in chunks of `--chunk`
rows as calibrate's `calmodels.set_model` calls it, not the column reads and
writes around it. Each repeat runs both methods in turn; the result is the
max |V_rec - V_dir| over all rows, scaled as in p5_check.py (tolerance 1e-9).
"""

import argparse
import json
import os
import platform
import time

import numpy as np
from rang import core, core_ms
from rang.formats import sky


def main():
    p = argparse.ArgumentParser()
    for name in ("ms", "lsm", "out"):
        p.add_argument(name)
    p.add_argument("--field", default="J1939-6342")
    p.add_argument("--threads", type=int, default=0)
    p.add_argument("--chunk", type=int, default=100_000)
    p.add_argument("--repeats", type=int, default=2)
    a = p.parse_args()
    with core_ms.open_table(os.path.join(a.ms, "FIELD")) as t:
        names = list(t.getcol("NAME"))
        fid = names.index(a.field)
        centre = np.asarray(t.getcol("PHASE_DIR"), np.float64)[fid].reshape(-1)[:2]
    with core_ms.open_table(os.path.join(a.ms, "SPECTRAL_WINDOW")) as t:
        freq = np.asarray(t.getcol("CHAN_FREQ"), np.float64)[0]
    t0 = time.perf_counter()
    with core_ms.open_table(a.ms) as t:
        field = np.asarray(t.getcol("FIELD_ID"))
        uvw = np.asarray(t.getcol("UVW"), np.float64)[field == fid]
    read_s = time.perf_counter() - t0
    args = sky.components(sky.load_any(a.lsm), tuple(centre))
    scale = None
    out = {
        "ms": a.ms, "field": a.field, "rows": len(uvw), "channels": len(freq),
        "components": len(args["flux"]), "threads": a.threads, "chunk": a.chunk,
        "host": platform.node(), "uvw_read_seconds": round(read_s, 2),
        "env": {k: v for k, v in os.environ.items() if k.startswith("RANG_")},
        "runs": [],
    }  # fmt: skip
    err = 0.0
    for r in range(a.repeats):
        vis = {}
        for method in ("direct", "recurrence"):
            os.environ["RANG_PREDICT_METHOD"] = method
            parts = []
            t0 = time.perf_counter()
            for s in range(0, len(uvw), a.chunk):
                v, spec = core.predict_components(
                    uvw[s : s + a.chunk], freq, **args, spectra=True,
                    threads=a.threads,
                )  # fmt: skip
                parts.append(v)
            secs = time.perf_counter() - t0
            out["runs"].append(
                {"repeat": r, "method": method, "seconds": round(secs, 2)}
            )
            print(f"repeat {r} {method}: {secs:.1f} s", flush=True)
            vis[method] = np.concatenate(parts)
            if scale is None:
                scale = float(np.abs(spec).max(axis=1).sum())
        err = max(err, float(np.abs(vis["recurrence"] - vis["direct"]).max()))
        del vis
    out["scale_sum_peak_flux_jy"] = scale
    out["max_abs_diff_jy"] = err
    out["scaled_error"] = err / scale
    out["tolerance"] = 1e-9
    out["met"] = out["scaled_error"] < 1e-9
    for m in ("direct", "recurrence"):
        out[f"{m}_seconds"] = [x["seconds"] for x in out["runs"] if x["method"] == m]
    out["speed_up"] = round(
        min(out["direct_seconds"]) / min(out["recurrence_seconds"]), 2
    )
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))
    return 0 if out["met"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
