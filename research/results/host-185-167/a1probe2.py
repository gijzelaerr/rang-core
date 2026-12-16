# SPDX-License-Identifier: MIT
"""Issue #185, A1: every `uvcontsub_flagger` step of every baseline where
rang and Tricolour differ (research/host-185-167.md section 1). In the
Tricolour oracle image with a Linux rang wheel on PYTHONPATH:

    python a1probe2.py MS STRATEGY OUT.json SCAN:A1-A2 [SCAN:A1-A2 ...]

For each baseline: Tricolour's executor and rang's `flag_rows` (float64 and
complex64) with every step kept (`sband185.py`). At each uvcontsub step
whose input flags are the same in rang complex64 and Tricolour, the step is
rerun in an instrumented copy of Tricolour's loop (`a1probe.loop`) with the
transform (NumPy pocketfft, rang's port, or an fp64 NumPy round trip that
stands for the port's exact float64 DFT) and the residual's modulus (NumPy's
complex64 `np.abs`, or `hypotf` as Rust's `f32::hypot`) swapped, and each
variant is compared with both flaggers' output of that step.
"""

import json
import sys
import warnings
from pathlib import Path

import numpy as np
from a1probe import loop
from casacore.tables import table
from rang import core_flag
from sband185 import run_rang, run_tricolour, with_precision
from tricolour.apps.tricolour.app import load_config
from tricolour.mask import collect_masks, load_mask

warnings.simplefilter("ignore", RuntimeWarning)
VARIANTS = [("numpy", "numpy"), ("port", "numpy"), ("fp64", "numpy"),
            ("port", "hypotf"), ("fp64", "hypotf")]  # fmt: skip


def main():
    ms, strategy, out, *keys = sys.argv[1:]
    t = table(ms, ack=False)
    scan, ant1, ant2, tim = (
        t.getcol(c) for c in ("SCAN_NUMBER", "ANTENNA1", "ANTENNA2", "TIME")
    )
    spw = table(ms + "::SPECTRAL_WINDOW", ack=False)
    rang64 = core_flag.parse_strategy(Path(strategy).read_text())
    rangc64 = with_precision(rang64, "complex64")
    tri_s = load_config(strategy)["strategies"]
    report = {"numpy": np.__version__, "baselines": {}}
    for key in keys:
        sc, bl = key.split(":")
        a1, a2 = map(int, bl.split("-"))
        sc = int(sc)
        rows = np.flatnonzero((scan == sc) & (ant1 == a1) & (ant2 == a2))
        meta = {
            "antenna_position": table(ms + "::ANTENNA", ack=False).getcol("POSITION"),
            "chan_freq": spw.getcol("CHAN_FREQ")[0], "chan_width": spw.getcol("CHAN_WIDTH")[0],
            "corr_type": table(ms + "::POLARIZATION", ack=False).getcol("CORR_TYPE")[0],
            "masks": [load_mask(fn, dilate=False) for fn in collect_masks()],
            "rang_masks": [core_flag.load_static_mask(p) for p in core_flag.static_mask_files()],
            "time_grid": np.unique(tim[scan == sc]),
        }  # fmt: skip
        data = np.stack([t.getcell("DATA", int(r)) for r in rows]).astype(np.complex64)
        flag = np.stack([t.getcell("FLAG", int(r)) for r in rows])
        args = (data, flag, ant1[rows], ant2[rows], tim[rows], meta)
        tri = run_tricolour(*args, tri_s, True)
        r64 = run_rang(*args, rang64, True)
        rc = run_rang(*args, rangc64, True)
        assert np.array_equal(rc["intensity"][0], tri["intensity"][0])
        vis = rc["intensity"][0]
        entry = {"rows": len(rows), "steps": {}}
        for k, s in enumerate(rang64):
            if s["task"] != "uvcontsub_flagger":
                continue
            kw = {**core_flag.UVCONTSUB_DEFAULTS, **s["kwargs"]}
            st = {"input_equal_c64_tri": bool(np.array_equal(rc["stages"][k - 1][0], tri["stages"][k - 1][0])),
                  "input_equal_f64_tri": bool(np.array_equal(r64["stages"][k - 1][0], tri["stages"][k - 1][0])),
                  "out_c64_vs_tri": int((rc["stages"][k][0] != tri["stages"][k][0]).sum()),
                  "out_f64_vs_tri": int((r64["stages"][k][0] != tri["stages"][k][0]).sum())}  # fmt: skip
            for name, ref in (("c64", rc), ("f64", r64)):
                inp = ref["stages"][k - 1][0]
                if not st[f"input_equal_{name}_tri"]:
                    continue
                for fft, absf in VARIANTS:
                    v = loop(
                        vis,
                        inp.copy(),
                        kw,
                        fft if fft != "fp64" else "fp64",
                        "float32",
                        None,
                        absf,
                    )
                    st[f"{name}-input {fft}+{absf}"] = {
                        "vs_tricolour": int((v != tri["stages"][k][0]).sum()),
                        "vs_rang_" + name: int((v != ref["stages"][k][0]).sum()),
                    }
            entry["steps"][f"{k:02d}"] = st
        report["baselines"][key] = entry
        print(key, json.dumps(entry), flush=True)
    Path(out).write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
