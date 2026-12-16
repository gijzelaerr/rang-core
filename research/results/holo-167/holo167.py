# SPDX-License-Identifier: MIT
"""Issue #167: half-power width of the MeerKAT L-band beam, holography against
katbeam and EveryBeam 0.9.1 (research/pb-alpha-167.md section 8).

    python holo167.py HOLO_DIR W_DIR OUT_JSON

HOLO_DIR holds the B1-0 product (array_average_native.npy, small.npz: de
Villiers 2023, DOI 10.48479/wdb0-h061, CC BY-NC 4.0); W_DIR is section 7's
WSClean + EveryBeam output (sSEED-A-NNNN-beam-0.fits). Writes widths, the
EveryBeam check and the alpha errors; no maps.

EveryBeam 0.9.1's MeerKAT beam is evaluated here from its documented
behaviour (circularsymmetric VoltagePattern::EvaluatePolynomial and
InterpolateRadii at tag v0.9.1, read, not copied): a power polynomial
P(x) = sum c_j x^(2j) in x = rho * sqrt(f_ref / 1 GHz), where rho = sin(r)
in arcmin times nu in GHz, tabulated on 10,000 samples up to rho = 71 and
looked up by truncation; voltage sqrt(P) (0 where P < 0), floored as
v (1 - 1e-4) + 1e-4, and 1e-4 beyond rho = 71. f_ref = 1.278 GHz in v0.9.1.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy.interpolate import RectBivariateSpline
from scipy.optimize import brentq

from rang import beam_compact, mosaic

# EveryBeam 0.9.1 (meerkatcoefficients.h, meerkatelementmodel.cc): L band
C091 = [1.0, -0.3514e-03, 0.5600e-07, -0.0474e-10, 0.00078e-13, 0.00019e-16]
# EveryBeam master 2164af9a (2026-10-22, untagged), MeerKATCoefficients (Dish path)
CMASTER = {
    800.0e6: [1.0, -0.3409306414e-03, 0.5002777932e-07, -0.0406048877e-10,
              0.0017837276e-13, -0.0000297565e-16],
    1.28e9: [1.0, -0.3469221475e-03, 0.5220555678e-07, -0.0442470922e-10,
             0.0020961527e-13, -0.0000402612e-16],
}  # fmt: skip
CMASTER[1.712e9] = CMASTER[1.28e9]

NU_SUB = [909.5e6 + 107e6 * k for k in range(8)]  # section 3's channel centres
EXTRA = [1284.0e6]
PA = np.arange(0, 180, 15)  # cut position angles, deg from +x towards +y
RADII = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7]
PA_ALPHA = np.arange(0, 360, 15)


def _vtable(coeffs, ref_hz, rmax=71.0, n=10000):
    rho = np.arange(n) * (rmax / (n - 1))
    x2 = (rho * np.sqrt(ref_hz / 1e9)) ** 2
    p = sum(c * x2**j for j, c in enumerate(coeffs))
    return np.where(p >= 0, np.sqrt(np.clip(p, 0, None)), 0.0)


def everybeam_power(r_deg, nu_hz, coeffs=C091, ref_hz=1.278e9, rmax=71.0):
    """Power beam (Stokes I of diag(v, v)) as EveryBeam evaluates it."""
    r = np.radians(np.asarray(r_deg, float))
    rho = np.sin(r) * (180 / np.pi) * 60 * nu_hz * 1e-9
    if isinstance(coeffs, dict):  # master's MeerKATCoefficients: voltage tables blended in nu
        nodes = sorted(coeffs)
        tabs = [_vtable(coeffs[f], ref_hz, rmax) for f in nodes]
        i = np.searchsorted(nodes, nu_hz)
        if i == 0:
            vt = tabs[0]
        elif i == len(nodes):
            vt = tabs[-1]
        else:
            w = (nu_hz - nodes[i - 1]) / (nodes[i] - nodes[i - 1])
            vt = tabs[i - 1] * (1 - w) + tabs[i] * w
    else:
        vt = _vtable(coeffs, ref_hz, rmax)
    idx = (rho * ((len(vt) - 1) / rmax)).astype(int)
    v = np.where(rho > rmax, 1e-4, vt[np.clip(idx, 0, len(vt) - 1)] * (1 - 1e-4) + 1e-4)
    return v**2


EB_ARMS = {
    "everybeam_0.9.1": dict(coeffs=C091, ref_hz=1.278e9, rmax=71.0),
    "everybeam_0.9.1_ref1GHz": dict(coeffs=C091, ref_hz=1.0e9, rmax=71.0),
    "everybeam_master_dish": dict(coeffs=CMASTER, ref_hz=1.0e9, rmax=100.0),
}


# --- width finders -----------------------------------------------------------


def _crossing(f, rmax=2.5, step=0.002):
    r = np.arange(0, rmax, step)
    v = f(r)
    below = np.nonzero(v < 0.5)[0]
    if len(below) == 0 or below[0] == 0:
        return float("nan")
    k = below[0]
    return float(brentq(lambda t: float(f(np.array([t]))[0]) - 0.5, r[k - 1], r[k], xtol=1e-7))


def widths(fxy):
    """fxy(x, y) -> power. Cut FWHMs at PA, half-widths, azimuthal FWHM."""
    cuts = []
    for pa in PA:
        c, s = np.cos(np.radians(pa)), np.sin(np.radians(pa))
        rp = _crossing(lambda r, c=c, s=s: fxy(r * c, r * s))
        rm = _crossing(lambda r, c=c, s=s: fxy(-r * c, -r * s))
        cuts.append({"pa": int(pa), "fwhm": rp + rm, "r_plus": rp, "r_minus": rm})
    phi = np.radians(np.arange(360))

    def prof(r):
        r = np.atleast_1d(r)
        x = r[:, None] * np.cos(phi)[None, :]
        y = r[:, None] * np.sin(phi)[None, :]
        return fxy(x.ravel(), y.ravel()).reshape(x.shape).mean(axis=1)

    f = np.array([c["fwhm"] for c in cuts])
    return {
        "azimuthal_fwhm": 2 * _crossing(prof),
        "cut_mean": float(f.mean()),
        "cut_min": float(f.min()),
        "cut_max": float(f.max()),
        "pa_min": int(PA[f.argmin()]),
        "pa_max": int(PA[f.argmax()]),
        "x_axis": cuts[0]["fwhm"],
        "y_axis": cuts[6]["fwhm"],
        "max_half_width_asym": float(max(abs(c["r_plus"] - c["r_minus"]) for c in cuts)),
        "cuts": cuts,
    }


def spline_fxy(margin, plane):
    sp = RectBivariateSpline(margin, margin, plane, kx=3, ky=3)  # (row = y, col = x)
    return lambda x, y: sp.ev(np.asarray(y, float), np.asarray(x, float))


def holo_planes(aa, k):
    j = np.asarray(aa[:, k], np.complex128)  # (4, n, n)
    c = 64
    out = {}
    i = 0.5 * (np.abs(j) ** 2).sum(axis=0)
    out["I"] = i / i[c, c]
    for name, p in (("HH", 0), ("VV", 3)):
        q = np.abs(j[p]) ** 2
        out[name] = q / q[c, c]
    return out


def kat_fxy(jim, nu_hz, pol):
    f = nu_hz / 1e6

    def fxy(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        if pol == "I":
            v = jim.I(x, y, f)
        else:
            v = np.abs(getattr(jim, pol)(x, y, f)) ** 2
        n = jim.I(np.zeros(1), np.zeros(1), f) if pol == "I" else np.abs(getattr(jim, pol)(np.zeros(1), np.zeros(1), f)) ** 2
        return np.asarray(v, float) / float(np.ravel(n)[0])

    return fxy


def eb_fxy(nu_hz, arm):
    return lambda x, y: everybeam_power(np.hypot(x, y), nu_hz, **EB_ARMS[arm])


# --- EveryBeam check against WSClean's beam-0 -----------------------------------


def eb_check(w_dir):
    rows = []
    for c in range(8):
        path = Path(w_dir) / f"s167-A-{c:04d}-beam-0.fits"
        h = fits.getheader(path)
        d = np.squeeze(fits.getdata(path)).astype(float)
        nu = float(h["CRVAL3"])
        ny, nx = d.shape
        l = (np.arange(nx) + 1 - h["CRPIX1"]) * np.radians(h["CDELT1"])
        m = (np.arange(ny) + 1 - h["CRPIX2"]) * np.radians(h["CDELT2"])
        ll, mm = np.meshgrid(l, m)
        r = np.degrees(np.arcsin(np.clip(np.hypot(ll, mm), 0, 1)))
        model = everybeam_power(r, nu, **EB_ARMS["everybeam_0.9.1"])
        inner = r < 1.2
        diff = np.abs(model - d)[inner]
        # half-power radius of the WSClean image itself (azimuthal, from pixels)
        rb = np.linspace(0.2, 0.9, 1401)
        order = np.argsort(r.ravel())
        prof = np.interp(rb, r.ravel()[order], d.ravel()[order])
        k = np.nonzero(prof < 0.5)[0][0]
        rows.append({
            "channel": c,
            "freq_hz": nu,
            "max_abs_diff_r_lt_1.2deg": float(diff.max()),
            "rms_diff": float(np.sqrt((diff**2).mean())),
            "beam0_half_power_radius_deg": float(rb[k]),
            "model_half_power_radius_deg": float(
                brentq(lambda t: everybeam_power(np.array([t]), nu)[0] - 0.5, 0.1, 1.0)
            ),
            "beam0_min_r_lt_1.2deg": float(d[inner].min()),
            "model_power_at_0.7deg": float(everybeam_power(np.array([0.7]), nu)[0]),
        })  # fmt: skip
    return rows


# --- alpha error -------------------------------------------------------------


def alpha_errors(holo_i, model_b, nu, nu0=1284e6, a=-0.7):
    """holo_i: list of fxy per channel; model_b: (channel, radius) -> B."""
    X = np.log(np.asarray(nu) / nu0)
    out = {}
    for r in RADII:
        vals = []
        for pa in PA_ALPHA:
            x, y = r * np.cos(np.radians(pa)), r * np.sin(np.radians(pa))
            bh = np.array([float(f(np.array([x]), np.array([y]))[0]) for f in holo_i])
            bm = np.array([model_b(k, r) for k in range(len(nu))])
            yv = -np.log(bm / bh)
            w = (bh * (np.asarray(nu) / nu0) ** a) ** 2
            xm = (w * X).sum() / w.sum()
            ym = (w * yv).sum() / w.sum()
            vals.append(float((w * (X - xm) * (yv - ym)).sum() / (w * (X - xm) ** 2).sum()))
        v = np.array(vals)
        out[f"{r:.1f}"] = {"median": float(np.median(v)), "min": float(v.min()), "max": float(v.max())}
    return out


def main():
    t0 = time.time()
    holo_dir, w_dir, out_json = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    small = np.load(holo_dir / "small.npz", allow_pickle=False)
    freq = np.asarray(small["freq_MHz"], float) * 1e6
    margin = np.asarray(small["margin_deg"], float)
    assert margin[64] == 0.0
    aa = np.load(holo_dir / "array_average_native.npy", mmap_mode="r")
    from katbeam import JimBeam

    jim = JimBeam("MKAT-AA-L-JIM-2020")
    xg, yg = np.meshgrid(margin, margin)
    res = {
        "inputs": {
            "holography": "de Villiers 2023, DOI 10.48479/wdb0-h061, array average (index 64), B1-0 product",
            "katbeam": "0.1 JimBeam MKAT-AA-L-JIM-2020",
            "everybeam": "0.9.1 dd80f46b, evaluated by this script; checked against WSClean beam-0",
            "katbeam_table_mhz": [float(jim.freqMHzlist[0]), float(jim.freqMHzlist[-1])],
        },
        "everybeam_check": eb_check(w_dir),
        "widths": {},
    }
    nus = NU_SUB + EXTRA + [freq[896]]
    for nu in sorted(set(nus)):
        k = int(np.argmin(np.abs(freq - nu)))
        planes = holo_planes(aa, k)
        row = {"holo_channel": k, "holo_freq_hz": float(freq[k])}
        for pol in ("I", "HH", "VV"):
            row[f"holo_{pol}"] = widths(spline_fxy(margin, planes[pol]))
            row[f"katbeam_{pol}"] = widths(kat_fxy(jim, freq[k], pol))
        # method floor: katbeam sampled on the holography grid, same code
        kg = kat_fxy(jim, freq[k], "I")(xg.ravel(), yg.ravel()).reshape(xg.shape)
        row["katbeam_I_on_grid"] = widths(spline_fxy(margin, kg))
        for arm in EB_ARMS:
            row[arm] = widths(eb_fxy(freq[k], arm))
        res["widths"][f"{freq[k] / 1e6:.4f}"] = row
        print(f"{freq[k] / 1e6:.1f} MHz done {time.time() - t0:.0f} s", flush=True)

    # smoothness of the holography above the paper's range
    sigma = beam_compact.channel_noise(beam_compact.load_average(holo_dir)[0], margin)
    smooth = []
    for k in list(range(860, 1024, 4)) + [960]:
        p = holo_planes(aa, k)["I"]
        w = widths(spline_fxy(margin, p))
        smooth.append({"channel": k, "freq_hz": float(freq[k]), "azimuthal_fwhm": w["azimuthal_fwhm"],
                       "fwhm_x_nu_deg_ghz": w["azimuthal_fwhm"] * freq[k] / 1e9,
                       "sigma_over_median_0_899": float(sigma[k] / np.median(sigma[:900]))})  # fmt: skip
    res["smoothness"] = sorted(smooth, key=lambda s: s["channel"])

    # alpha errors over section 3's eight channels
    ks = [int(np.argmin(np.abs(freq - nu))) for nu in NU_SUB]
    holo_i = [spline_fxy(margin, holo_planes(aa, k)["I"]) for k in ks]
    nu = [float(freq[k]) for k in ks]
    kat_sym = mosaic.beam_function("katbeam")
    models = {
        "katbeam_azimuthal (rang)": lambda c, r: float(np.ravel(kat_sym(np.array([r]), nu[c] / 1e6))[0]),
        "katbeam_2d": None,
    }
    for arm in EB_ARMS:
        models[arm] = lambda c, r, arm=arm: float(everybeam_power(np.array([r]), nu[c], **EB_ARMS[arm])[0])
    res["alpha_error"] = {}
    for name, fn in models.items():
        if fn is None:
            continue
        res["alpha_error"][name] = alpha_errors(holo_i, fn, nu)
    # floor: the holography's own azimuthal average as the model
    phi = np.radians(np.arange(360))

    def holo_avg(c, r):
        return float(holo_i[c](r * np.cos(phi), r * np.sin(phi)).mean())

    res["alpha_error"]["holography_azimuthal (floor)"] = alpha_errors(holo_i, holo_avg, nu)

    # what WSClean applied: its beam-0 (seed 167, arm A), mean over a 0.01 deg annulus
    b0 = []
    for c in range(8):
        path = Path(w_dir) / f"s167-A-{c:04d}-beam-0.fits"
        hd = fits.getheader(path)
        d = np.squeeze(fits.getdata(path)).astype(float)
        n = d.shape[0]
        l = (np.arange(n) + 1 - hd["CRPIX1"]) * np.radians(hd["CDELT1"])
        ll, mm = np.meshgrid(l, l)
        b0.append((np.degrees(np.arcsin(np.hypot(ll, mm))), d))

    def beam0(c, r):
        rr, d = b0[c]
        return float(d[np.abs(rr - r) < 0.005].mean())

    res["alpha_error"]["wsclean_beam0 (as applied in section 7)"] = alpha_errors(holo_i, beam0, nu)
    res["wall_s"] = time.time() - t0
    out_json.write_text(json.dumps(res, indent=1))
    print(f"done {res['wall_s']:.0f} s")


if __name__ == "__main__":
    main()
