# SPDX-License-Identifier: MIT
"""P5 check: the component predict by channel recurrence against the direct
sin/cos loop, on UHF gate run D's own rows, catalogue and channels.

    python p5_check.py MS ROWS.npy MODEL.npy LSM OUT.json [--threads N]

MS is read only (UVW of ROWS, the spectral window, the phase centre of the
rows' field); ROWS.npy and MODEL.npy are the gate's model-row sample (2,000
rows of 1934-638's first scan, and D's MODEL_DATA there, complex64). Both
methods run in f64 in memory on the same rows; the error is
max |V_rec - V_dir| / sum_s max_nu |S_s(nu)| (the tolerance 1e-9 of
core/src/predict.rs), and each is also compared with D's stored MODEL_DATA.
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
    for name in ("ms", "rows", "model", "lsm", "out"):
        p.add_argument(name)
    p.add_argument("--threads", type=int, default=0)
    a = p.parse_args()
    rows = np.load(a.rows)
    stored = np.load(a.model)
    with core_ms.open_table(a.ms) as t:
        uvw = np.stack(
            [np.asarray(t.getcol("UVW", int(x), 1), np.float64)[0] for x in rows]
        )
        fid = {int(np.asarray(t.getcol("FIELD_ID", int(x), 1))[0]) for x in rows}
    (fid,) = fid
    with core_ms.open_table(os.path.join(a.ms, "FIELD")) as t:
        centre = np.asarray(t.getcol("PHASE_DIR"), np.float64)[fid].reshape(-1)[:2]
    with core_ms.open_table(os.path.join(a.ms, "SPECTRAL_WINDOW")) as t:
        freq = np.asarray(t.getcol("CHAN_FREQ"), np.float64)[0]
    args = sky.components(sky.load_any(a.lsm), tuple(centre))
    out = {"ms": a.ms, "rows": len(rows), "channels": len(freq),
           "components": len(args["flux"]), "threads": a.threads,
           "host": platform.node()}  # fmt: skip
    vis = {}
    for method in ("direct", "recurrence"):
        os.environ["RANG_PREDICT_METHOD"] = method
        t0 = time.perf_counter()
        v, spec = core.predict_components(
            uvw, freq, **args, spectra=True, threads=a.threads
        )
        out[f"{method}_seconds"] = round(time.perf_counter() - t0, 2)
        vis[method] = v
        model = stored[..., 0].astype(np.complex128)
        out[f"{method}_vs_stored_max_abs_over_peak"] = float(
            np.abs(v - model).max() / np.abs(model).max()
        )
    scale = float(np.abs(spec).max(axis=1).sum())
    out["scale_sum_peak_flux_jy"] = scale
    out["max_abs_diff_jy"] = float(np.abs(vis["recurrence"] - vis["direct"]).max())
    out["scaled_error"] = out["max_abs_diff_jy"] / scale
    out["peak_abs_vis_jy"] = float(np.abs(vis["direct"]).max())
    out["error_over_peak_vis"] = out["max_abs_diff_jy"] / out["peak_abs_vis_jy"]
    out["tolerance"] = 1e-9
    out["met"] = out["scaled_error"] < 1e-9
    out["speed_up"] = round(out["direct_seconds"] / out["recurrence_seconds"], 2)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))
    return 0 if out["met"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
