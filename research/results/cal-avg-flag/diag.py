# SPDX-License-Identifier: MIT
"""cal-avg-flag, diagnosis on the pilot scan (report only, before the frozen
note): why Tricolour flags most of an 8x-averaged calibrator scan.

    python diag.py SCAN OUT.json [ARM ...]

Arms (rang's Tricolour port, D's strategy firstpass_UHF.yaml unless stated):
  N        native 4,096 channels (D's own flag stage, rerun; checked against FLAG_D)
  A8       8x averaged, the strategy as it is
  A8w      8x averaged, frequency widths divided by 8 (the showcase's scaling)
  A8noise  8x averaged plus complex Gaussian noise that restores the native
           per-channel noise (sigma_add = sqrt(7) sigma_A8 per baseline and
           correlation): the S/N test
  A8frac   8x averaged, flag_all_time_frac and flag_all_freq_frac set to 1
           (the whole-row and whole-column cascade off)
  A8nsig   8x averaged, every sum_threshold outlier_nsigma times sqrt(8)
  A8modelM 8x averaged, the smooth model of width M MHz subtracted first
  A8wmodelM  A8w and A8modelM together (also A8wsmodelM, A8fracmodelM)
  A8ws     8x averaged, the showcase's own width edit ([1, 2, 4, 8] kept)
"""

import copy
import os
import sys
import time

import calflag as cf
import numpy as np

K = int(os.environ.get("CALFLAG_K", "8"))


def noise_sigma(scan, bl, nbl):
    """Per baseline and correlation, the complex-component noise from
    consecutive-channel differences (scaled MAD / sqrt 2)."""
    d, f = scan["data"], scan["flag"]
    diff = d[:, 1:] - d[:, :-1]
    ok = ~(f[:, 1:] | f[:, :-1])
    sig = np.zeros((nbl, d.shape[2]))
    order = np.argsort(bl, kind="stable")
    edges = np.searchsorted(bl[order], np.arange(nbl + 1))
    for b in range(nbl):
        rows = order[edges[b] : edges[b + 1]]
        for c in range(d.shape[2]):
            v = diff[rows, :, c][ok[rows, :, c]]
            if v.size < 10:
                continue
            x = np.concatenate([v.real, v.imag])
            sig[b, c] = 1.4826 * np.median(np.abs(x - np.median(x))) / np.sqrt(2)
    return sig


def leak(scan):
    """Median over unflagged cross cells of |pol| / |I| (linear feeds)."""
    d, f = scan["data"], scan["flag"]
    c = cf.cross(scan)
    xx, xy, yx, yy = (d[c, :, i] for i in range(4))
    ok = ~f[c].any(axis=2)
    i = np.abs(0.5 * (xx + yy))
    q = 0.5 * (xx - yy)
    u = 0.5 * (xy + yx)
    v = -0.5j * (xy - yx)
    p = np.sqrt(np.abs(q) ** 2 + np.abs(u) ** 2 + np.abs(v) ** 2)
    return {
        "median_I": float(np.median(i[ok])),
        "median_pol": float(np.median(p[ok])),
        "median_pol_over_I": float(np.median((p / np.maximum(i, 1e-12))[ok])),
        "median_absQ_over_I": float(np.median((np.abs(q) / np.maximum(i, 1e-12))[ok])),
    }


def edit_widths(steps):
    steps = copy.deepcopy(steps)
    for s in steps:
        if s["task"] != "sum_threshold":
            continue
        kw = s["kwargs"]
        kw["windows_freq"] = [
            max(1, int(w) // K) for w in kw.get("windows_freq", [1, 2, 4, 8])
        ]
        kw["spike_width_freq"] = kw.get("spike_width_freq", 10.0) / K
        kw["freq_extend"] = max(1, int(kw.get("freq_extend", 3)) // K)
    return steps


def edit_widths_showcase(steps):
    """The showcase's firstpass-avg8.yaml (eso137-showcase.md 2): only
    windows_freq [32, 48, 64, 128] -> [4, 6, 8, 16], spike_width_freq
    10 -> 1.25 and 64 -> 8, freq_extend 3 -> 1; [1, 2, 4, 8] kept."""
    steps = copy.deepcopy(steps)
    for s in steps:
        if s["task"] != "sum_threshold":
            continue
        kw = s["kwargs"]
        wf = list(kw.get("windows_freq", [1, 2, 4, 8]))
        if min(wf) >= 32:
            kw["windows_freq"] = [int(w) // K for w in wf]
        kw["spike_width_freq"] = kw.get("spike_width_freq", 10.0) / K
        kw["freq_extend"] = max(1, int(kw.get("freq_extend", 3)) // K)
    return steps


def edit_frac(steps):
    steps = copy.deepcopy(steps)
    for s in steps:
        if s["task"] == "sum_threshold":
            s["kwargs"]["flag_all_time_frac"] = 1.0
            s["kwargs"]["flag_all_freq_frac"] = 1.0
    return steps


def edit_nsig(steps):
    steps = copy.deepcopy(steps)
    for s in steps:
        if s["task"] == "sum_threshold":
            s["kwargs"]["outlier_nsigma"] = s["kwargs"].get(
                "outlier_nsigma", 4.5
            ) * np.sqrt(K)
    return steps


def one(res, name, scan, steps, data=None):
    t0 = time.perf_counter()
    r = cf.tricolour(scan, steps, data=data)
    fl = r["flags"]
    out = {
        "seconds": round(time.perf_counter() - t0, 1),
        "final": cf.fraction(fl, scan),
        "input": cf.fraction(scan["flag"], scan),
        "stages": cf.stage_fractions(r),
        "survival": cf.survival(fl, scan),
    }
    c = cf.cross(scan)
    pc = fl[c, :, 0].mean(axis=0)
    out["channels_over_90pct"] = int((pc >= 0.9).sum())
    out["nchan"] = len(pc)
    res[name] = out
    print(
        name,
        out["final"],
        out["stages"],
        out["survival"]["fail_any_interval"],
        flush=True,
    )
    return fl


def main(scan_no, path, arms):
    res = {"scan": int(scan_no), "set": cf.SET, "k": K, "strategy": str(cf.STRATEGY)}
    eso = cf.SET == "eso"
    base = cf.strategy()
    if eso and "N" not in arms:
        native = None
    else:
        native = cf.load_eso(scan_no, 1) if eso else cf.load_scan(scan_no)
        res["field"] = native["field"]
        res["rows"] = len(native["a1"])
        res["leak_native"] = leak(native)
    if "N" in arms and eso:
        one(res, "N", native, base)
        res["N"]["received_cross"] = native["received_cross"]
    elif "N" in arms:
        fl = one(res, "N", native, base)
        d = native["flag_d"]
        c = cf.cross(native)
        res["N"]["flag_d_fraction"] = float(d[c, :, 0].mean())
        res["N"]["flag_d_differ_cells"] = int((fl != d).sum())
        res["N"]["survival_flag_d"] = cf.survival(d, native)
    if eso:
        del native
        a8 = cf.load_eso(scan_no, K)
        res["received_cross_a8"] = a8["received_cross"]
    else:
        a8 = cf.average(native, K)
        del native
    res["leak_a8"] = leak(a8)
    res["A8_input"] = cf.fraction(a8["flag"], a8)
    if "A8" in arms:
        one(res, "A8", a8, base)
    if "A8w" in arms:
        one(res, "A8w", a8, edit_widths(base))
    if "A8ws" in arms:
        one(res, "A8ws", a8, edit_widths_showcase(base))
    if "A8frac" in arms:
        one(res, "A8frac", a8, edit_frac(base))
    if "A8nsig" in arms:
        one(res, "A8nsig", a8, edit_nsig(base))
    if "A8noise" in arms:
        bl, _, nbl, _ = cf.cube_index(a8)
        sig = noise_sigma(a8, bl, nbl)
        res["sigma_a8_median"] = float(np.median(sig[sig > 0]))
        rng = np.random.default_rng(20261206)
        s = (np.sqrt(K - 1) * sig[bl])[:, None, :]
        noise = (
            rng.standard_normal(a8["data"].shape)
            + 1j * rng.standard_normal(a8["data"].shape)
        ) * s
        # exact zeros (cells the averaging left empty) stay zero, so that
        # flag_nans_zeros sees the same cells as in A8
        noisy = np.where(a8["data"] != 0, a8["data"] + noise, 0)
        one(res, "A8noise", a8, base, data=noisy.astype(np.complex64))
    for arm in arms:
        if arm.endswith("fill"):
            # empty (exact-zero) cells filled with the smooth model, every
            # other cell unchanged: the holes alone (diagnosis)
            steps = {"A8": base, "A8ws": edit_widths_showcase(base)}[
                arm[: -len("fill")]
            ]
            model, _ = cf.smooth_model(a8, 16e6)
            empty = (a8["data"] == 0) & np.isfinite(model)
            filled = np.where(empty, model, a8["data"]).astype(np.complex64)
            one(res, arm, a8, steps, data=filled)
            res[arm]["filled_cells"] = int(empty.sum())
        if "model" in arm:
            prefix, _, tail = arm.partition("model")
            mhz = float(tail or 16)
            steps = {
                "A8": base,
                "A8w": edit_widths(base),
                "A8ws": edit_widths_showcase(base),
                "A8frac": edit_frac(base),
            }[prefix]
            t0 = time.perf_counter()
            data, w = cf.subtract_model(a8, mhz * 1e6)
            one(res, arm, a8, steps, data=data)
            res[arm]["model_channels"] = w
            res[arm]["model_seconds"] = round(time.perf_counter() - t0, 1)
    cf.dump(res, path)


if __name__ == "__main__":
    main(
        sys.argv[1],
        sys.argv[2],
        sys.argv[3:] or ["N", "A8", "A8w", "A8frac", "A8nsig", "A8noise"],
    )
