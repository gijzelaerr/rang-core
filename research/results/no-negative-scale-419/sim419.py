"""#419 stage 0 (research/no-negative-scale-419.md section 3): a synthetic MeerKAT-like field
cleaned by GeMClean's multiscale minor loop (`rang._core.multiscale_image`) with signed scales
(A0), `-no-negative` (A1) and `-no-negative-from-scale 4beams` (A2), plus 2 and 8 beams for
information, scored against the truth.

    python sim419.py OUT        # rang venv; writes OUT/score.json
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
from rang import _core
from scipy.optimize import curve_fit
from scipy.signal import fftconvolve

SEED = 419
N = 512
CELL = np.deg2rad(3.0 / 3600)  # 3" pixels
FREQ = 1.28e9
DEC = np.deg2rad(-60.0)
LAT = np.deg2rad(-30.7)
NOISE = 50e-6  # Jy/beam
BORDER = 8


def antennas(rng):
    """48 antennas inside 1 km and 16 from 1 to 3 km, at least 13.5 m apart (ENU, m)."""
    pos = []

    def place(rmin, rmax, count):
        while count:
            r = np.sqrt(rng.uniform(rmin**2, rmax**2))
            a = rng.uniform(0, 2 * np.pi)
            p = np.array([r * np.cos(a), r * np.sin(a), 0.0])
            if all(np.hypot(*(p - q)[:2]) >= 13.5 for q in pos):
                pos.append(p)
                count -= 1

    place(0.0, 1000.0, 48)
    place(1000.0, 3000.0, 16)
    return np.array(pos)


def uv_points(enu):
    """uv in wavelengths of an 8 h track (5-minute samples), both signs."""
    lam = 299792458.0 / FREQ
    i, j = np.triu_indices(len(enu), 1)
    b = enu[j] - enu[i]
    # ENU to equatorial XYZ at latitude LAT.
    x = -np.sin(LAT) * b[:, 1] + np.cos(LAT) * b[:, 2]
    y = b[:, 0]
    z = np.cos(LAT) * b[:, 1] + np.sin(LAT) * b[:, 2]
    us, vs = [], []
    for h in np.deg2rad(np.linspace(-60, 60, 97)):
        u = np.sin(h) * x + np.cos(h) * y
        v = -np.sin(DEC) * np.cos(h) * x + np.sin(DEC) * np.sin(h) * y + np.cos(DEC) * z
        us.append(u)
        vs.append(v)
    u = np.concatenate(us) / lam
    v = np.concatenate(vs) / lam
    return np.concatenate([u, -u]), np.concatenate([v, -v])


def sampling(u, v):
    """Natural-weight counts on the 2N x 2N grid of the PSF (cell 1 / (2N CELL))."""
    m = 2 * N
    du = 1.0 / (m * CELL)
    iu = np.round(u / du).astype(int) % m
    iv = np.round(v / du).astype(int) % m
    s = np.zeros((m, m))
    np.add.at(s, (iv, iu), 1.0)
    return s


def gauss2d(xy, amp, x0, y0, sx, sy, theta):
    x, y = xy
    c, s = np.cos(theta), np.sin(theta)
    a = (x - x0) * c + (y - y0) * s
    b = -(x - x0) * s + (y - y0) * c
    return amp * np.exp(-(a**2) / (2 * sx**2) - b**2 / (2 * sy**2))


def fit_beam(psf2n):
    """Elliptical Gaussian fitted to the PSF's main lobe (pixels above 0.35 near the centre)."""
    h = 12
    cut = psf2n[N - h : N + h + 1, N - h : N + h + 1]
    y, x = np.mgrid[-h : h + 1, -h : h + 1].astype(float)
    sel = cut > 0.35
    p, _ = curve_fit(
        gauss2d, (x[sel], y[sel]), cut[sel], p0=(1, 0, 0, 1.5, 1.5, 0.0), maxfev=20000
    )
    return abs(p[3]), abs(p[4]), p[5]


def kernel(sx, sy, theta, h=40):
    y, x = np.mgrid[-h : h + 1, -h : h + 1].astype(float)
    return gauss2d((x, y), 1.0, 0, 0, sx, sy, theta)


def gaussian_blob(flux, x0, y0, fwhm_maj, fwhm_min, pa_deg):
    y, x = np.mgrid[0:N, 0:N].astype(float)
    k = 2 * np.sqrt(2 * np.log(2))
    g = gauss2d((x, y), 1.0, x0, y0, fwhm_maj / k, fwhm_min / k, np.deg2rad(pa_deg))
    return g * flux / g.sum()


def sky(rng):
    c = N / 2
    arcmin = 20.0  # pixels per arcminute at 3"
    ext = np.zeros((N, N))
    ext += gaussian_blob(1.0, c + 3 * arcmin, c, 4 * arcmin, 2 * arcmin, 30)
    ext += gaussian_blob(
        0.6, c - 2.5 * arcmin, c + arcmin, 3 * arcmin, 1.5 * arcmin, -20
    )
    ext += gaussian_blob(0.15, c, c, 10 * arcmin, 10 * arcmin, 0)
    pts = np.zeros((N, N))
    pts[int(c), int(c)] += 0.3
    points = [(int(c), int(c))]
    fluxes = np.exp(rng.uniform(np.log(1e-3), np.log(50e-3), 40))
    while len(points) < 41:
        x, y = rng.integers(2 * BORDER, N - 2 * BORDER, 2)
        if all(abs(x - p[1]) + abs(y - p[0]) > 10 for p in points):
            pts[y, x] += fluxes[len(points) - 1]
            points.append((int(y), int(x)))
    return ext, pts, points


def clean(dirty, psf2n, beam_px, threshold, allow_negative=True, bound=None):
    mask = np.zeros((N, N), np.uint8)
    mask[BORDER:-BORDER, BORDER:-BORDER] = 1
    model = np.zeros((N, N))
    residual = np.zeros((N, N))
    t = time.perf_counter()
    rec = _core.multiscale_image(
        N, np.ascontiguousarray(dirty), np.ascontiguousarray(psf2n), mask, threshold,
        0.1, 200_000, 25, [], 0, 0.6, 0.2, beam_px, 16, model, residual,
        allow_negative=allow_negative, no_negative_from_scale=bound,
    )  # fmt: skip
    rec["wall_s"] = time.perf_counter() - t
    return model, residual, rec


def main(out):
    rng = np.random.default_rng(SEED)
    u, v = uv_points(antennas(rng))
    s = sampling(u, v)
    psf2n = np.fft.fftshift(np.real(np.fft.ifft2(s)))
    psf2n /= psf2n[N, N]
    sx, sy, th = fit_beam(psf2n)
    fwhm_px = 2 * np.sqrt(2 * np.log(2)) * np.sqrt(sx * sy)
    g = kernel(sx, sy, th)
    beam_area = g.sum()
    ext, pts, points = sky(rng)
    truth = ext + pts
    dirty = fftconvolve(truth, psf2n, mode="full")[N : 2 * N, N : 2 * N]
    noise_vis = (
        rng.standard_normal(s.shape) + 1j * rng.standard_normal(s.shape)
    ) * np.sqrt(s)
    noise = np.real(np.fft.ifft2(noise_vis))
    noise = np.fft.fftshift(noise)[N // 2 : N // 2 + N, N // 2 : N // 2 + N]
    noise *= NOISE / noise.std()
    dirty = dirty + noise

    def restore(x):
        return fftconvolve(x, g, mode="same")

    rtruth = restore(truth)
    rext = restore(ext)
    inner = np.zeros((N, N), bool)
    inner[BORDER:-BORDER, BORDER:-BORDER] = True
    # Pixels more than 3 beams from any source above 5 sigma in the restored truth.
    near = rtruth > 5 * NOISE
    r = int(np.ceil(3 * fwhm_px))
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
    disc = (xx**2 + yy**2 <= r * r).astype(float)
    near = fftconvolve(near.astype(float), disc, mode="same") > 0.5
    far = inner & ~near
    ext_region = rext > 0.01 * rext.max()

    arms = {
        "A0": {"allow_negative": True, "bound": None},
        "A1": {"allow_negative": False, "bound": None},
        "A2": {"allow_negative": True, "bound": "4beams"},
        "A2_2beams": {"allow_negative": True, "bound": "2beams"},
        "A2_8beams": {"allow_negative": True, "bound": "8beams"},
    }
    res = {}
    for name, arm in arms.items():
        model, residual, rec = clean(dirty, psf2n, fwhm_px, NOISE, **arm)
        rmodel = restore(model)
        restored = rmodel + residual
        err = rmodel - rtruth
        res[name] = {
            "residual_rms": float(residual[inner].std()),
            "negative_model_Jy": float(model[model < 0].sum()),
            "deepest_far_negative_Jy_beam": float(restored[far].min()),
            "error_rms_Jy_beam": float(err[inner].std()),
            "extended_flux_Jy": float(rmodel[ext_region].sum() / beam_area),
            "point_peaks": [float(restored[p]) for p in points],
            "model_flux_Jy": float(model.sum()),
            "components": rec["components"],
            "major_cycles": rec["major_cycles"],
            "end": rec["end"],
            "stop": rec["stop"],
            "wall_s": rec["wall_s"],
            "scales": [[sc[0], sc[5], sc[6]] for sc in rec["scales"]],
        }
        print(
            name,
            {k: v for k, v in res[name].items() if k not in ("point_peaks", "scales")},
        )

    a0 = res["A0"]
    truth_flux = float(truth.sum())

    def verdict(x):
        peaks = max(abs(p / q - 1) for p, q in zip(x["point_peaks"], a0["point_peaks"]))
        terms = {
            "1_residual_rms": x["residual_rms"] <= 1.05 * a0["residual_rms"],
            "2_negative_model": abs(x["negative_model_Jy"])
            <= 0.5 * abs(a0["negative_model_Jy"]),
            "3_deepest_negative": abs(x["deepest_far_negative_Jy_beam"])
            <= 0.75 * abs(a0["deepest_far_negative_Jy_beam"]),
            "4_error_rms": x["error_rms_Jy_beam"] <= 1.02 * a0["error_rms_Jy_beam"],
            "5_point_peaks": peaks <= 0.01,
            "6_ends": x["end"] in ("normal", "stalled")
            and abs(x["model_flux_Jy"] / truth_flux - 1) <= 0.10,
        }
        if all(terms.values()):
            v = "pass"
        elif (
            not terms["1_residual_rms"]
            or not terms["4_error_rms"]
            or x["end"] == "diverged"
        ):
            v = "fail"
        else:
            v = "no difference that matters"
        return {"terms": terms, "point_peak_max_rel_diff": peaks, "verdict": v}

    score = {
        "note": "research/no-negative-scale-419.md section 3",
        "seed": SEED,
        "n": N,
        "cell_arcsec": 3.0,
        "beam_fwhm_px": fwhm_px,
        "noise_Jy_beam": NOISE,
        "truth_flux_Jy": truth_flux,
        "uv_points": len(u),
        "arms": res,
        "verdicts": {k: verdict(v) for k, v in res.items() if k != "A0"},
    }
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "score.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(score, f, indent=1)
        f.write("\n")
    for k, v in score["verdicts"].items():
        print(k, v["verdict"], v["terms"], round(v["point_peak_max_rel_diff"], 5))


if __name__ == "__main__":
    main(sys.argv[1])
