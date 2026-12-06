# SPDX-License-Identifier: MIT
"""Task TS-V (issue #62): score a Stokes V light-curve run against its oracles
(research/ts-v-62.md, sections 3 and 5).

Usage (worktree venv):
    python examples/ts_v_measure.py MS TRUTH_JSON LC_DIR OUT_JSON
        [--wsclean-band DIR] [--wsclean-groups DIR] [--teeth]

LC_DIR is a `rang-core lightcurve --stokes V --channels-out M --fits` output at
the truth's positions (in the truth's role order); its `--weights` names the
arm (ms or unit). Independently of the Rust binding, in float64 NumPy, from
the MS's residual (the run's column minus its model column), FLAG, FLAG_ROW
and the arm's weights, with V = -i (XY - YX)/2 and weight min(4 w_XY,
4 w_YX) formed here:

- the DFT per interval and position over the band (V2a) and per group (D1);
- the expected dirty value from the truth's V amplitudes and spectra (V3,
  V3b, D3) and the pulse recovery with sign (V3d);
- D4 (the group-weighted mean against the band flux), D5 (the empty group);
- V2b: the run's snapshot pixel against its band DFT;
- with `--wsclean-band`, WSClean's `-pol V -intervals-out` images
  (w-tNNNN-dirty.fits) against the run's FITS snapshots (V1) and its pixel
  at each RA/Dec against the band DFT (V2c);
- with `--wsclean-groups`, WSClean's w-tNNNN-GGGG-dirty.fits pixels against
  the group DFT (D2);
- with `--teeth`, the three teeth checks of section 5 (FLAG_ROW ignored,
  the opposite sign, the I weight rule), each reported with whether it shows
  the difference it is meant to show.

σ is the truth's σ_V of the run's arm.
"""

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from rang import core_ms

C = 299_792_458.0
V1_BOUND = 1e-5
BOUND = 1e-3
D4_BOUND = 1e-6
V3D_PEAK, V3D_SNR = 7.0, 4.0


def stokes_v(data, weights, flags, sign=1.0, rule="v"):
    """WSClean's -pol V from (row, chan, 4) correlations, in NumPy: V =
    -i (XY - YX)/2 (sign -1 gives +i (XY - YX)/2), weight min(4 w_XY, 4 w_YX),
    zero where a hand is flagged or not finite; `rule="i"` weighs by
    min(4 w_XX, 4 w_YY) with XX, YY flags (a teeth check only)."""
    xy = data[..., 1].astype(np.complex64)
    yx = data[..., 2].astype(np.complex64)
    half = ((xy - yx) * np.float32(0.5)).astype(np.complex64)
    vis = (half.imag - 1j * half.real).astype(np.complex64)
    if sign < 0:
        vis = (-vis).astype(np.complex64)
    finite = np.isfinite(vis.real) & np.isfinite(vis.imag)
    vis = np.where(finite, vis, 0).astype(np.complex64)
    a, b = (1, 2) if rule == "v" else (0, 3)
    wa = np.where(
        flags[..., a] | ~np.isfinite(data[..., a]), 0.0, 4.0 * weights[..., a]
    )
    wb = np.where(
        flags[..., b] | ~np.isfinite(data[..., b]), 0.0, 4.0 * weights[..., b]
    )
    return vis, np.minimum(wa, wb).astype(np.float32)


def phases(uvw, freq, lm):
    """(nsrc, row, chan) phi = 2 pi nu / c (u l + v m + w (n - 1))."""
    out = []
    for el, em in lm:
        n1 = math.sqrt(1.0 - el * el - em * em) - 1.0
        b = uvw[:, 0] * el + uvw[:, 1] * em + uvw[:, 2] * n1
        out.append(2 * math.pi / C * b[:, None] * freq[None, :])
    return np.array(out)


def read_interval(t, rows, settings, sign=1.0, rule="v", flag_row=True):
    names = t.colnames()
    data = t.getcol_rows(settings["column"], rows)
    if settings.get("model_column"):
        data = data - t.getcol_rows(settings["model_column"], rows)
    if settings.get("weights") == "unit":
        wt = np.ones(data.shape, np.float32)
    elif "WEIGHT_SPECTRUM" in names:
        wt = t.getcol_rows("WEIGHT_SPECTRUM", rows)
    else:
        wt = np.broadcast_to(t.getcol_rows("WEIGHT", rows)[:, None, :], data.shape)
    vis, weight = stokes_v(data, wt, t.getcol_rows("FLAG", rows), sign, rule)
    if flag_row:
        weight[t.getcol_rows("FLAG_ROW", rows).astype(bool)] = 0.0
    return np.asarray(t.getcol_rows("UVW", rows), np.float64), vis, weight


def sums(vis, weight, phi, groups):
    """(nsrc, groups) numerators and (groups,) weight sums, float64."""
    w = weight.astype(np.float64)
    re, im = vis.real.astype(np.float64), vis.imag.astype(np.float64)
    per = w.shape[1] // groups
    wg = w.reshape(len(w), groups, per).sum(axis=(0, 2))
    num = np.array(
        [(w * (re * np.cos(p) + im * np.sin(p))).reshape(len(w), groups, per)
         .sum(axis=(0, 2)) for p in phi]
    )  # fmt: skip
    return num, wg


def expected(weight, phi, amp_k, spec, groups):
    """(nsrc, groups) numerators of the expected dirty V: sum over sources Y
    of V_Y f_Y(c) w_c cos(phi_Y - phi_X)."""
    w = weight.astype(np.float64)
    per = w.shape[1] // groups
    n = len(phi)
    out = np.zeros((n, groups))
    for y in range(n):
        if amp_k[y] == 0.0:
            continue
        wy = w * (amp_k[y] * spec[y])[None, :]
        for x in range(n):
            c = np.cos(phi[y] - phi[x]) if x != y else 1.0
            out[x] += (wy * c).reshape(len(w), groups, per).sum(axis=(0, 2))
    return out


def _ratio(num, den):
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 0, num / np.where(den > 0, den, 1.0), np.nan)


def oracle(ms, truth, lc, groups, variants=()):
    """Per interval, the NumPy V oracle; `variants` adds the teeth readings
    (band and group DFT under another sign, weight rule or FLAG_ROW)."""
    s = lc["settings"]
    with core_ms.open_table(Path(ms) / "SPECTRAL_WINDOW") as sw:
        freq = np.asarray(sw.getcol("CHAN_FREQ", 0, 1)[0], np.float64)
    lm = [(p["l"], p["m"]) for p in lc["positions"]]
    amp = np.array(truth["v_amplitude_jy"], np.float64)
    spec = np.array(truth["spectrum"], np.float64)
    keys = ("dft", "dft_band", "exp", "exp_band", "wsum")
    out = {k: [] for k in keys}
    extra = {name: {"band": [], "groups": []} for name, _ in variants}
    with core_ms.open_table(ms) as t:
        times = t.getcol("TIME")
        keep = (t.getcol("FIELD_ID") == lc["field"]["id"]) & (
            t.getcol("ANTENNA1") != t.getcol("ANTENNA2")
        )
        for k, when in enumerate(truth["time_mjd_s"]):
            rows = np.flatnonzero(keep & (times == when))
            uvw, vis, weight = read_interval(t, rows, s)
            phi = phases(uvw, freq, lm)
            num, wg = sums(vis, weight, phi, groups)
            ex = expected(weight, phi, amp[k], spec, groups)
            out["dft"].append(_ratio(num, wg[None, :]))
            out["exp"].append(_ratio(ex, wg[None, :]))
            out["dft_band"].append(num.sum(axis=1) / wg.sum())
            out["exp_band"].append(ex.sum(axis=1) / wg.sum())
            out["wsum"].append(wg)
            for name, kw in variants:
                _, vv, ww = read_interval(t, rows, s, **kw)
                n2, w2 = sums(vv, ww, phi, groups)
                extra[name]["band"].append(n2.sum(axis=1) / w2.sum())
                extra[name]["groups"].append(_ratio(n2, w2[None, :]))
    res = {k: np.array(v) for k, v in out.items()}
    res["variants"] = {
        name: {k: np.array(v) for k, v in d.items()} for name, d in extra.items()
    }
    return res


def fits_image(path):
    from astropy.io import fits

    with fits.open(path) as h:
        return np.asarray(h[0].data[0, 0], np.float64), h[0].header.copy()


def world_pixels(header, positions):
    from astropy.wcs import WCS

    wcs = WCS(header).celestial
    out = []
    for p in positions:
        x, y = wcs.world_to_pixel_values(p["ra_deg"], p["dec_deg"])
        out.append((round(float(x)), round(float(y))))
    return out


def wsclean_band(directory, lc_dir, lc, n):
    """(V1 per interval, WSClean pixels (n, nsrc), pixel list, CRVAL4)."""
    v1, pix, pixels, stokes = [], [], None, None
    for k in range(n):
        image, header = fits_image(Path(directory) / f"w-t{k:04d}-dirty.fits")
        ours, _ = fits_image(
            Path(lc_dir) / "snapshots" / f"snapshot-t{k:04d}-dirty.fits"
        )
        v1.append(float(np.max(np.abs(ours - image)) / np.max(np.abs(image))))
        if pixels is None:
            pixels = world_pixels(header, lc["positions"])
            stokes = float(header["CRVAL4"])
        pix.append([image[y, x] for x, y in pixels])
    return np.array(v1), np.array(pix), pixels, stokes


def wsclean_groups(directory, lc, n, groups, freq_hz):
    out = np.full((n, len(lc["positions"]), groups), np.nan)
    worst, pixels = 0.0, None
    for k in range(n):
        for g in range(groups):
            image, header = fits_image(
                Path(directory) / f"w-t{k:04d}-{g:04d}-dirty.fits"
            )
            worst = max(worst, abs(float(header["CRVAL3"]) - freq_hz[g]))
            if pixels is None:
                pixels = world_pixels(header, lc["positions"])
            for s, (x, y) in enumerate(pixels):
                out[k, s, g] = image[y, x]
    return out, worst, pixels


def recovery(truth, flux, sig_k):
    """V3d: each pulse whose peak |V| truth is >= 7 median sigma_V; at each
    of its intervals with |V| >= 7 sigma, flux/sigma_V,k >= 4 with the
    truth's sign."""
    names = [s["name"] for s in truth["sources"]]
    amp = np.array(truth["v_amplitude_jy"], np.float64)
    sig = float(np.nanmedian(sig_k))
    pulses = []
    for s, name in enumerate(names):
        spec = truth["layout"][name]
        spans = [(a, a + k) for a, k, _ in spec.get("pulses", [])]
        if "periodic" in spec:
            on = np.flatnonzero(amp[:, s] != 0)
            if on.size:
                breaks = np.flatnonzero(np.diff(on) > 1)
                for chunk in np.split(on, breaks + 1):
                    spans.append((int(chunk[0]), int(chunk[-1]) + 1))
        for a, b in spans:
            b = min(b, len(amp))
            if a >= b:  # beyond a shortened simulation
                continue
            peak = float(np.abs(amp[a:b, s]).max())
            if peak < V3D_PEAK * sig:
                continue
            bright = [i for i in range(a, b) if abs(amp[i, s]) >= V3D_PEAK * sig]
            snr = [float(np.sign(amp[i, s]) * flux[i, s] / sig_k[i]) for i in bright]
            pulses.append(
                {
                    "source": name,
                    "start": a,
                    "end": b,
                    "peak_v_over_sigma": float(np.sign(amp[a:b, s].sum())) * peak / sig,
                    "signed_snr_meas": snr,
                    "pass": bool(all(x >= V3D_SNR for x in snr)),
                }
            )
    return {"pulses": pulses, "pass": bool(pulses) and all(p["pass"] for p in pulses)}


def csv_empty_groups(lc_dir, empty):
    bad = 0
    with open(Path(lc_dir) / "dynspec.csv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if int(row["group"]) in empty and row["flux_jy"] != "nan":
                bad += 1
    return bad


def _nan(a):
    return np.array(
        [[math.nan if v is None else v for v in row] for row in a], np.float64
    )


def score(ms, truth_path, lc_dir, band_dir=None, group_dir=None, teeth=False):
    started = time.perf_counter()
    truth = json.loads(Path(truth_path).read_text(encoding="utf-8"))
    lc = json.loads((Path(lc_dir) / "lightcurve.json").read_text(encoding="utf-8"))
    s = lc["settings"]
    if s.get("polarization") != "V":
        raise SystemExit("the run is not --stokes V")
    names = [x["name"] for x in truth["sources"]]
    if [p["name"] for p in lc["positions"]] != names:
        raise SystemExit("light curve positions are not the truth's, in order")
    groups = s["channels_out"]
    if not groups or groups != truth["groups"]:
        raise SystemExit("the run's --channels-out is not the truth's groups")
    n = lc["intervals"]
    if not np.array_equal(np.array(lc["time_mjd_s"]), np.array(truth["time_mjd_s"])):
        raise SystemExit("interval times differ from the truth's")
    arm = s.get("weights", "ms")
    variants = []
    if teeth:
        variants = [
            ("flag_row_ignored", {"flag_row": False}),
            ("opposite_sign", {"sign": -1.0}),
        ]
        if arm == "ms":
            variants.append(("i_weight_rule", {"rule": "i"}))
    o = oracle(ms, truth, lc, groups, variants)
    sig_k = np.array(
        [math.nan if v is None else v for v in truth["sigma_v_interval_jy"][arm]]
    )
    sig_cell = _nan(truth["sigma_v_cell_jy"][arm])
    sc = sig_cell[:, None, :]
    sk = sig_k[:, None]
    band = np.array(lc["flux_jy"], np.float64)
    dyn = np.array(
        [[[math.nan if v is None else v for v in g] for g in k]
         for k in lc["dynspec_flux_jy"]], np.float64)  # fmt: skip
    wsum = np.array(lc["dynspec_weight_sum"], np.float64)
    res = {"case": truth.get("case"), "arm": arm, "intervals": n, "groups": groups}
    # V2a, V2b
    v2a = np.abs(band - o["dft_band"]) / sk
    res["V2a"] = {"max_over_sigma": float(v2a.max()), "pass": bool(v2a.max() <= BOUND)}
    snap = _nan(lc["flux_snapshot_jy"])
    v2b = np.abs(snap - band) / sk
    res["V2b"] = {
        "max_over_sigma": float(np.nanmax(v2b)),
        "pass": bool(np.nanmax(v2b) <= BOUND),
    }
    # D1
    finite = np.isfinite(o["dft"])
    d1 = np.abs(dyn - o["dft"]) / sc
    res["D1"] = {
        "max_over_sigma": float(np.nanmax(d1)),
        "finite_cells_equal": bool(np.array_equal(np.isfinite(dyn), finite)),
        "weight_sum_max_rel": float(
            np.nanmax(np.abs(wsum - o["wsum"]) / np.where(o["wsum"] > 0, o["wsum"], 1))
        ),
    }
    res["D1"]["pass"] = bool(
        res["D1"]["max_over_sigma"] <= BOUND and res["D1"]["finite_cells_equal"]
    )
    # D4
    with np.errstate(invalid="ignore"):
        wmean = np.nansum(dyn * wsum[:, None, :], axis=2) / wsum.sum(axis=1)[:, None]
    d4 = np.abs(wmean - band) / sk
    res["D4"] = {"max_over_sigma": float(d4.max()), "pass": bool(d4.max() <= D4_BOUND)}
    # D5
    empty = sorted(int(g) for g in np.flatnonzero(~finite.any(axis=(0, 1))))
    js = [g for g in empty if any(lc["dynspec_flux_jy"][k][x][g] is not None
                                  for k in range(n) for x in range(len(names)))]  # fmt: skip
    bad_csv = csv_empty_groups(lc_dir, set(empty)) if empty else 0
    res["D5"] = {
        "empty_groups": empty,
        "json_not_null": js,
        "csv_not_nan_rows": bad_csv,
        "pass": bool(empty and not js and bad_csv == 0),
    }
    # V3, V3b (band), D3 (cells)
    zb = (band - o["exp_band"]) / sk
    bound = 3.0 / math.sqrt(n)
    chi_lo, chi_hi = 1 - 3 * math.sqrt(2.0 / n), 1 + 3 * math.sqrt(2.0 / n)
    v3 = {nm: float(zb[:, x].mean()) for x, nm in enumerate(names)}
    v3b = {nm: float(np.mean(zb[:, x] ** 2)) for x, nm in enumerate(names)}
    res["V3"] = {"per_source": v3, "bound": bound,
                 "pass": all(abs(v) <= bound for v in v3.values())}  # fmt: skip
    res["V3b"] = {"per_source": v3b, "range": [chi_lo, chi_hi],
                  "pass": all(chi_lo <= v <= chi_hi for v in v3b.values())}  # fmt: skip
    z = (dyn - o["exp"]) / sc
    d3, d3b = {}, {}
    for x, nm in enumerate(names):
        zs = z[:, x, :][np.isfinite(z[:, x, :])]
        d3[nm] = {"bias_over_sigma": float(zs.mean()), "bound": 3.0 / math.sqrt(zs.size),
                  "cells": int(zs.size)}  # fmt: skip
        d3b[nm] = float(np.mean(zs**2))
    res["D3"] = {"per_source": d3,
                 "pass": all(abs(v["bias_over_sigma"]) <= v["bound"] for v in d3.values())}  # fmt: skip
    res["D3b_reported"] = d3b
    res["V3d"] = recovery(truth, band, sig_k)
    if band_dir:
        v1, pix, pixels, stokes = wsclean_band(band_dir, lc_dir, lc, n)
        v2c = np.abs(pix - band) / sk
        res["V1"] = {
            "max_relative": float(v1.max()),
            "median_relative": float(np.median(v1)),
            "worst_interval": int(np.argmax(v1)),
            "wsclean_crval4": stokes,
            "pass": bool(v1.max() <= V1_BOUND and stokes == 4.0),
        }
        res["V2c"] = {
            "max_over_sigma": float(v2c.max()),
            "pixels": pixels,
            "pixels_equal_rang": [
                list(p["pixel"] or []) == list(q)
                for p, q in zip(lc["positions"], pixels, strict=True)
            ],
            "pass": bool(v2c.max() <= BOUND),
        }
        if teeth:
            fr = np.abs(pix - o["variants"]["flag_row_ignored"]["band"]) / sk
            res["teeth_flag_row"] = {
                "max_over_sigma": float(fr.max()),
                "bound": BOUND,
                "shows_difference": bool(fr.max() > BOUND),
            }
    if group_dir:
        freq_hz = [g["freq_hz"] for g in lc["dynspec_groups"]]
        gpix, worst, gpixels = wsclean_groups(group_dir, lc, n, groups, freq_hz)
        d2 = np.abs(gpix - dyn) / sc
        res["D2"] = {
            "max_over_sigma": float(np.nanmax(d2)),
            "crval3_max_offset_hz": worst,
            "pixels": gpixels,
            "pass": bool(np.nanmax(d2) <= BOUND),
        }
        if teeth:
            sg = np.abs(gpix - o["variants"]["opposite_sign"]["groups"]) / sc
            res["teeth_sign"] = {
                "max_over_sigma": float(np.nanmax(sg)),
                "bound": BOUND,
                "shows_difference": bool(np.nanmax(sg) > BOUND),
            }
    if teeth and arm == "ms":
        iw = np.abs(o["variants"]["i_weight_rule"]["band"] - o["dft_band"]) / sk
        res["teeth_weights"] = {
            "max_over_sigma": float(iw.max()),
            "bound": BOUND,
            "shows_difference": bool(iw.max() > BOUND),
        }
    gates = ["V2a", "V2b", "D1", "D4", "D5", "V3", "V3b", "D3", "V3d"]
    gates += ["V1", "V2c"] if band_dir else []
    gates += ["D2"] if group_dir else []
    res["gates"] = {g: res[g]["pass"] for g in gates}
    res["all_pass"] = all(res["gates"].values())
    res["sigma_v_median_jy"] = float(np.nanmedian(sig_k))
    res["seconds"] = time.perf_counter() - started
    return res


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("ms")
    p.add_argument("truth")
    p.add_argument("lc_dir")
    p.add_argument("out")
    p.add_argument("--wsclean-band", help="WSClean's w-tNNNN-dirty.fits directory")
    p.add_argument(
        "--wsclean-groups", help="WSClean's w-tNNNN-GGGG-dirty.fits directory"
    )
    p.add_argument("--teeth", action="store_true")
    a = p.parse_args(argv)
    res = score(a.ms, a.truth, a.lc_dir, a.wsclean_band, a.wsclean_groups, a.teeth)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"gates": res["gates"], "all_pass": res["all_pass"]}))
    return 0 if res["all_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
