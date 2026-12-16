# SPDX-License-Identifier: MIT
"""Issue #185, A1: why `transform_precision: complex64` leaves A1's 413 cells
(research/host-185-167.md section 1). Runs in the Tricolour oracle image with a
Linux rang wheel on PYTHONPATH:

    python a1probe.py MS SCAN A1 A2 STRATEGY OUT.json

On one baseline of one scan: rang's `flag_rows` with the strategy's first
four steps (the last is `residual_flag_initial`, uvcontsub) in both
precisions, then on rang's own window intensity and step-2 flags:
Tricolour 0.2.1's `uvcontsub_flagger`, and an instrumented copy of its loop
in which single parts can be swapped (the transform: NumPy or rang's
pocketfft port; the clip threshold: float32 as NumPy 2 computes
`sigma * mad`, or float64; the residual's modulus: NumPy's complex64
`np.abs` or `np.hypot` on float32, which is libm's `hypotf` as Rust's
`f32::hypot`). Each variant's step-3 flags are compared with
rang's and Tricolour's; per major cycle the cells near the threshold are
listed.
"""

import json
import sys
import warnings
from pathlib import Path

import numpy as np
from casacore.tables import table
from rang import core, core_flag
from tricolour.flagging import uvcontsub_flagger

warnings.simplefilter("ignore", RuntimeWarning)


def loop(vis, flags, kw, fft="numpy", thresh="float32", trace=None, absf="numpy"):
    ext = core.extension()
    nfreq = vis.shape[-1]
    result = flags.copy()
    sigma, deg = kw["sigma"], kw["taylor_degrees"]
    for mi in range(kw["major_cycles"]):
        scratch = vis.copy()
        if result.all():
            continue
        scratch[result] = np.nan
        avg = np.nanmean(scratch, axis=0)
        avg[np.isnan(avg)] = 0.0
        if fft == "numpy":
            f = np.fft.fft(avg)
            f[deg:] = 0
            smooth = np.fft.ifft(f)
        elif fft == "fp64":
            # stands for the port's exact float64 DFT (sumthreshold.rs
            # lowpass_fit): a complex128 round trip, rounded to complex64
            f = np.fft.fft(avg.astype(np.complex128))
            f[deg:] = 0
            smooth = np.fft.ifft(f).astype(np.complex64)
        else:
            f = avg.astype(np.complex128)
            ext.pocketfft_c64(f.view(np.float64), 1.0, True)
            f = f.astype(np.complex64)
            f[deg:] = 0
            ext.pocketfft_c32(f.view(np.float32), float(np.float32(1.0 / nfreq)), False)
            smooth = f
        z = vis - smooth[None, :]
        resid = np.abs(z).real if absf == "numpy" else np.hypot(z.real, z.imag)
        masked = resid.copy()
        masked[result] = np.nan
        diff = np.abs(np.abs(masked) - np.nanmedian(np.abs(masked)))
        mad = np.nanmedian(np.abs(diff))
        t = sigma * mad if thresh == "float32" else float(sigma) * float(mad)
        new = resid > t
        if trace is not None:
            near = np.argwhere(np.abs(resid / np.float64(t) - 1) < 2e-6)
            trace.append({"cycle": mi, "mad": float(mad), "threshold": float(t),
                          "threshold_dtype": str(np.asarray(t).dtype),
                          "near": [[int(a), int(b), float(resid[a, b] / np.float64(t) - 1)] for a, b in near]})  # fmt: skip
        result = (result | new) if mi >= kw["or_original_from_cycle"] else new
    return result


def main():
    ms, scan, a1, a2, strategy, out = sys.argv[1:7]
    scan, a1, a2 = int(scan), int(a1), int(a2)
    t = table(ms, ack=False)
    s = t.getcol("SCAN_NUMBER")
    rows = np.flatnonzero(
        (s == scan) & (t.getcol("ANTENNA1") == a1) & (t.getcol("ANTENNA2") == a2)
    )
    data = np.stack([t.getcell("DATA", int(r)) for r in rows]).astype(np.complex64)
    flag = np.stack([t.getcell("FLAG", int(r)) for r in rows])
    times = t.getcol("TIME")[rows]
    spw = table(ms + "::SPECTRAL_WINDOW", ack=False)
    meta = {
        "antenna_position": table(ms + "::ANTENNA", ack=False).getcol("POSITION"),
        "chan_freq": spw.getcol("CHAN_FREQ")[0], "chan_width": spw.getcol("CHAN_WIDTH")[0],
        "corr_type": table(ms + "::POLARIZATION", ack=False).getcol("CORR_TYPE")[0],
    }  # fmt: skip
    steps = core_flag.parse_strategy(Path(strategy).read_text())[:4]
    assert steps[3]["task"] == "uvcontsub_flagger"
    kw = {**core_flag.UVCONTSUB_DEFAULTS, **steps[3]["kwargs"]}
    res = {}
    for prec in ("float64", "complex64"):
        st = [dict(x, kwargs=dict(x.get("kwargs", {}))) for x in steps]
        st[3]["kwargs"]["transform_precision"] = prec
        r = core_flag.flag_rows(
            data, flag, np.full(len(rows), a1), np.full(len(rows), a2), times,
            meta["antenna_position"], meta["chan_freq"], meta["chan_width"],
            meta["corr_type"], st, time_grid=np.unique(times),
        )  # fmt: skip
        res[prec] = {k: np.asarray(v[0, 0]).copy() for k, v in r["stages"].items()}
        vis = np.asarray(r["intensity"][0, 0]).copy()
    names = list(res["float64"])
    before, step3 = res["float64"][names[2]], names[3]
    assert np.array_equal(before, res["complex64"][names[2]])
    tri = uvcontsub_flagger(vis[None, None].copy(), before[None, None].copy(),
                            major_cycles=kw["major_cycles"],
                            or_original_from_cycle=kw["or_original_from_cycle"],
                            taylor_degrees=kw["taylor_degrees"], sigma=kw["sigma"])[0, 0]  # fmt: skip
    report = {"rows": len(rows), "kwargs": kw, "numpy": np.__version__,
              "rang_float64_vs_tricolour": int((res["float64"][step3] != tri).sum()),
              "rang_complex64_vs_tricolour": int((res["complex64"][step3] != tri).sum()),
              "rang_float64_vs_complex64": int((res["float64"][step3] != res["complex64"][step3]).sum()),
              "variants": {}}  # fmt: skip
    for fft, thresh, absf in (("numpy", "float32", "numpy"), ("port", "float32", "numpy"),
                              ("port", "float64", "numpy"), ("port", "float32", "hypotf"),
                              ("numpy", "float32", "hypotf")):  # fmt: skip
        if True:
            trace = []
            v = loop(vis, before, kw, fft, thresh, trace, absf)
            report["variants"][f"{fft}-{thresh}-{absf}"] = {
                "vs_tricolour": int((v != tri).sum()),
                "vs_rang_complex64": int((v != res["complex64"][step3]).sum()),
                "vs_rang_float64": int((v != res["float64"][step3]).sum()),
                "trace": trace,
            }
    print(json.dumps({k: v for k, v in report.items() if k != "variants"}))
    for k, v in report["variants"].items():
        print(
            k,
            {x: y for x, y in v.items() if x != "trace"},
            [
                (c["cycle"], c["threshold_dtype"], c["near"])
                for c in v["trace"]
                if c["near"]
            ],
        )
    Path(out).write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
