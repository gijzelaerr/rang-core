# SPDX-License-Identifier: MIT
"""flux-gap-65 measures M0-M5 and the section 6 reading (research/flux-gap-65.md).

Runs in the task's venv (numpy, scipy, astropy; bdsf for M5 only).

    python flux.py pair PRE_R PRE_O SOURCES_65.json OUT.json [--radius 0.95]
    python flux.py bdsf PRE OUT.json                      # M5's catalogue of one image
    python flux.py bdsf-ratio PAIR.json CAT_R.json CAT_O.json OUT.json
    python flux.py selftest                               # stage 2's plant test (K1, K2)

PRE is an image prefix with `PRE-MFS-image.fits`, `-MFS-residual.fits` and
`-MFS-model.fits`. SOURCES_65.json is #65's `final-vs-Ows.json`; its rows with
`used: true` are the fixed set S23 (section 3). The first prefix plays R, the
second O* (for the cross-imaging pairs of section 7 as well).
"""

import json
import sys
from pathlib import Path

import numpy as np

SEED = 6566
NBLANK = 400
MAXTRY = 20000
NBOOT = 10000
NBOOT_B = 2000


def _image(path):
    from astropy.io import fits

    with fits.open(path) as h:
        hd = h[0].header
        d = np.asarray(h[0].data, float).squeeze()
    return d, hd


def load(pre):
    img, hd = _image(f"{pre}-MFS-image.fits")
    res, _ = _image(f"{pre}-MFS-residual.fits")
    mod, _ = _image(f"{pre}-MFS-model.fits")
    return {"img": img, "res": res, "mod": mod, "hd": hd}


def robust_rms(d, hd, radius_deg=1.0):
    """#65's Q2 robust rms (1.4826 MAD within a radius of the centre)."""
    ny, nx = d.shape
    y, x = np.mgrid[:ny, :nx]
    pix = abs(hd["CDELT1"])
    r = np.hypot(x - (hd["CRPIX1"] - 1), y - (hd["CRPIX2"] - 1)) * pix
    v = d[(r <= radius_deg) & np.isfinite(d)]
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def beam_pix(hd):
    pix = abs(hd["CDELT1"])
    bmaj, bmin = hd["BMAJ"] / pix, hd["BMIN"] / pix
    return bmaj, bmin, np.pi / (4 * np.log(2)) * bmaj * bmin


def to_pix(hd, ra, dec):
    from astropy.wcs import WCS

    x, y = WCS(hd).celestial.world_to_pixel_values(ra, dec)
    return float(x), float(y)


def terms(a, x, y):
    """M0's aperture-minus-annulus flux at pixel (x, y), in #65's geometry
    (score.py aperture_flux), split into t_C + t_R + t_B (M2), with M1 (model
    sum within 1.5 bmaj) and the negative model within 4 bmaj. None near an edge."""
    d, res, mod = a["img"], a["res"], a["mod"]
    bmaj, _, area = beam_pix(a["hd"])
    ny, nx = d.shape
    r0 = int(np.ceil(4 * bmaj)) + 2
    xi, yi = round(x), round(y)
    if not (r0 <= xi < nx - r0 and r0 <= yi < ny - r0):
        return None
    sl = (slice(yi - r0, yi + r0 + 1), slice(xi - r0, xi + r0 + 1))
    sub, sres, smod = d[sl], res[sl], mod[sl]
    yy, xx = np.mgrid[-r0 : r0 + 1, -r0 : r0 + 1]
    rr = np.hypot(xx + xi - x, yy + yi - y)
    ap = rr <= 1.5 * bmaj
    ann = (rr >= 3 * bmaj) & (rr <= 4 * bmaj)
    bg = np.median(sub[ann])
    n = int(ap.sum())
    f = (sub[ap].sum() - bg * n) / area
    t_c = (sub[ap] - sres[ap]).sum() / area
    t_r = sres[ap].sum() / area
    t_b = -bg * n / area
    m = smod[ap]
    negm = smod[(rr <= 4 * bmaj) & (smod < 0)]
    return {"F": float(f), "t_C": float(t_c), "t_R": float(t_r), "t_B": float(t_b),
            "M1": float(m.sum()), "M1_neg_4bmaj": float(negm.sum()),
            "n_neg_4bmaj": int(negm.size)}  # fmt: skip


def theil_sen(x, y):
    i, j = np.triu_indices(len(x), 1)
    dx = x[j] - x[i]
    k = dx != 0
    b = float(np.median((y[j] - y[i])[k] / dx[k]))
    return b, float(np.median(y - b * x))


def blanks(ar, ao, src_xy, radius_deg, rng):
    """M3: blank positions, ΔF = F_R - F_O* there."""
    from scipy.ndimage import distance_transform_edt

    hd = ao["hd"]
    bmaj = max(beam_pix(ar["hd"])[0], beam_pix(ao["hd"])[0])
    bright = (np.abs(ar["img"]) > 5 * robust_rms(ar["res"], ar["hd"])) | (
        np.abs(ao["img"]) > 5 * robust_rms(ao["res"], ao["hd"])
    )
    near_bright = distance_transform_edt(~bright) <= 4 * bmaj
    pix = abs(hd["CDELT1"])
    cx, cy = hd["CRPIX1"] - 1, hd["CRPIX2"] - 1
    out, tries = [], 0
    while len(out) < NBLANK and tries < MAXTRY:
        tries += 1
        r = radius_deg / pix * np.sqrt(rng.uniform())
        th = rng.uniform(0, 2 * np.pi)
        x, y = cx + r * np.cos(th), cy + r * np.sin(th)
        xi, yi = round(x), round(y)
        if not (0 <= xi < near_bright.shape[1] and 0 <= yi < near_bright.shape[0]):
            continue
        if near_bright[yi, xi]:
            continue
        if any(np.hypot(x - sx, y - sy) < 8 * bmaj for sx, sy in src_xy):
            continue
        tr, to = terms(ar, x, y), terms(ao, x, y)
        if tr is None or to is None:
            continue
        out.append({"x": x, "y": y, "dF": tr["F"] - to["F"]})
    return out, tries


def read(rows, blank_df, rng_null, rng_b, n_blank):
    """Section 6 on S23 rows (each with F_R, F_O, M1_R, M1_O, terms)."""
    f_o = np.array([r["O"]["F"] for r in rows])
    df = np.array([r["R"]["F"] - r["O"]["F"] for r in rows])
    m1 = np.array([r["R"]["M1"] / r["O"]["M1"] for r in rows])
    b, a = theil_sen(f_o, df)
    bs = []
    for _ in range(NBOOT_B):
        k = rng_b.integers(0, len(rows), len(rows))
        if len(np.unique(f_o[k])) > 1:
            bs.append(theil_sen(f_o[k], df[k])[0])
    b_lo, b_hi = (float(v) for v in np.percentile(bs, [2.5, 97.5]))
    bd = np.asarray(blank_df)
    meds = np.median(bd[rng_null.integers(0, bd.size, (NBOOT, len(rows)))], axis=1)
    i_lo, i_hi = (float(v) for v in np.percentile(meds, [2.5, 97.5]))
    med_df = float(np.median(df))
    m1_med = float(np.median(m1))
    dterm = {t: float(np.median([r["R"][t] - r["O"][t] for r in rows]))
             for t in ("t_C", "t_R", "t_B")}  # fmt: skip
    out = {"n": len(rows), "theil_sen_b": b, "theil_sen_a_jy": a,
           "b_boot95": [b_lo, b_hi], "median_dF_jy": med_df,
           "I_null_jy": [i_lo, i_hi], "blank_n": n_blank,
           "blank_dF_median_jy": float(np.median(bd)),
           "blank_dF_robust_sd_jy": float(1.4826 * np.median(np.abs(bd - np.median(bd)))),
           "M0_median_ratio": float(np.median((f_o + df) / f_o)),
           "M1_median_ratio": m1_med, "median_dterm_jy": dterm}  # fmt: skip
    scale = (b_lo > 0.02 or b_hi < -0.02) or abs(m1_med - 1) > 0.02
    additive = not (i_lo <= med_df <= i_hi)
    if n_blank < 200:
        out["outcome"] = "not read (fewer than 200 blank positions)"
    elif scale:
        model_side = abs(m1_med - 1) > 0.02
        out["outcome"] = "H2-scale (" + ("model" if model_side else "restoring") + ")"
    elif additive:
        out["outcome"] = (
            "H2-additive (term " + max(dterm, key=lambda t: abs(dterm[t])) + ")"
        )
    else:
        out["outcome"] = "H1"
    return out


def pair(pre_r, pre_o, sources, out, *opts):
    radius = float(opts[opts.index("--radius") + 1]) if "--radius" in opts else 0.95
    ar, ao = load(pre_r), load(pre_o)
    src = json.loads(Path(sources).read_text())
    s23 = [s for s in src["sources"] if s["used"]]
    sys.path.insert(
        0, str(Path(__file__).resolve().parent.parent / "selfcal-caracal-65")
    )
    from score import aperture_flux  # #65's M0, for check K1

    rows, k1 = [], 0.0
    for s in s23:
        row = {"ra": s["ra"], "dec": s["dec"]}
        for arm, a in (("R", ar), ("O", ao)):
            x, y = to_pix(a["hd"], s["ra"], s["dec"])
            t = terms(a, x, y)
            f65, _ = aperture_flux(a["img"], a["hd"], s["ra"], s["dec"])
            k1 = max(k1, abs(t["t_C"] + t["t_R"] + t["t_B"] - f65) / abs(f65),
                     abs(t["F"] - f65) / abs(f65))  # fmt: skip
            row[arm] = t
        rows.append(row)
    src_xy = [to_pix(ao["hd"], r["ra"], r["dec"]) for r in rows]
    bl, tries = blanks(ar, ao, src_xy, radius, np.random.default_rng(SEED))
    res = read(rows, [b["dF"] for b in bl], np.random.default_rng(SEED),
               np.random.default_rng(SEED + 1), len(bl))  # fmt: skip
    res["K1_max_rel"] = k1
    if k1 > 1e-9:
        res["outcome"] = "not read (K1 failed)"
    res.update({"pre_R": pre_r, "pre_O": pre_o, "blank_tries": tries,
                "rms_R": robust_rms(ar["res"], ar["hd"]),
                "rms_O": robust_rms(ao["res"], ao["hd"]),
                "rows": rows, "blanks": bl})  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k not in ("rows", "blanks")}))
    return res


def bdsf_cat(pre, out):
    """M5: PyBDSF on one MFS image, section 4's settings."""
    import bdsf

    img = bdsf.process_image(f"{pre}-MFS-image.fits", thresh_isl=3.0, thresh_pix=5.0,
                             rms_box=(150, 50), adaptive_rms_box=False, quiet=True)  # fmt: skip
    cat = [{"ra": float(s.posn_sky_centroid[0]) % 360.0, "dec": float(s.posn_sky_centroid[1]),
            "total_flux": float(s.total_flux)} for s in img.sources]  # fmt: skip
    Path(out).write_text(json.dumps(cat))
    print(json.dumps({"pre": pre, "sources": len(cat)}))


def bdsf_ratio(pair_json, cat_r, cat_o, out):
    p = json.loads(Path(pair_json).read_text())
    cats = {
        "R": json.loads(Path(cat_r).read_text()),
        "O": json.loads(Path(cat_o).read_text()),
    }
    bmaj_deg = {}
    for arm, pre in (("R", p["pre_R"]), ("O", p["pre_O"])):
        bmaj_deg[arm] = _image(f"{pre}-MFS-image.fits")[1]["BMAJ"]
    ratios = []
    for r in p["rows"]:
        f = {}
        for arm in ("R", "O"):
            c = cats[arm]
            dec0 = np.radians(r["dec"])
            sep = [
                np.hypot(
                    ((s["ra"] - r["ra"] + 180.0) % 360.0 - 180.0) * np.cos(dec0),
                    s["dec"] - r["dec"],
                )
                for s in c
            ]
            k = int(np.argmin(sep)) if sep else None
            if k is not None and sep[k] <= bmaj_deg[arm]:
                f[arm] = c[k]["total_flux"]
        if len(f) == 2:
            ratios.append(f["R"] / f["O"])
    res = {"found_both": len(ratios),
           "median_ratio": float(np.median(ratios)) if ratios else None,
           "ratios": ratios}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "ratios"}))


# ---- stage 2's plant test (section 7): synthetic image = model (x) beam + residual


def _synthetic(tmp, name, model, beam, resid, hdr):
    from astropy.io import fits

    img = np.real(np.fft.ifft2(np.fft.fft2(model) * beam)) + resid
    for kind, d in (("image", img), ("residual", resid), ("model", model)):
        fits.PrimaryHDU(d.astype(np.float32)[None, None], hdr).writeto(
            f"{tmp}/{name}-MFS-{kind}.fits", overwrite=True)  # fmt: skip
    return f"{tmp}/{name}"


def selftest():
    import tempfile

    from astropy.io import fits

    rng = np.random.default_rng(SEED)
    n, pix = 2048, 2.0 / 3600
    bmaj, bmin = 14.8, 5.7
    hdr = fits.Header()
    hdr.update({"NAXIS": 4, "NAXIS1": n, "NAXIS2": n, "NAXIS3": 1, "NAXIS4": 1,
                "CTYPE1": "RA---SIN", "CTYPE2": "DEC--SIN", "CRVAL1": 232.546,
                "CRVAL2": 29.016, "CDELT1": -pix, "CDELT2": pix, "CRPIX1": n / 2 + 1,
                "CRPIX2": n / 2 + 1, "CUNIT1": "deg", "CUNIT2": "deg",
                "CTYPE3": "FREQ", "CRVAL3": 8.16e8, "CDELT3": 1e6, "CRPIX3": 1,
                "CTYPE4": "STOKES", "CRVAL4": 1, "CDELT4": 1, "CRPIX4": 1,
                "BMAJ": bmaj * pix, "BMIN": bmin * pix, "BPA": 0.0})  # fmt: skip
    # Beam transfer function (peak 1 Jy/beam per Jy), FWHM bmaj along y, bmin along x.
    fy, fx = np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n), indexing="ij")
    sy, sx = bmaj / 2.3548, bmin / 2.3548
    beam = (
        np.exp(-2 * np.pi**2 * ((fy * sy) ** 2 + (fx * sx) ** 2)) * 2 * np.pi * sy * sx
    )
    # 23 points, 0.7-40 mJy, at least 300 px apart, inside the inner 1600 px.
    pts = []
    while len(pts) < 23:
        p = rng.uniform(224, n - 224, 2)
        if all(np.hypot(*(p - q)) > 300 for q in pts):
            pts.append(p)
    flux = np.exp(rng.uniform(np.log(7e-4), np.log(4e-2), 23))
    model = np.zeros((n, n))
    for (x, y), f in zip(pts, flux):
        model[int(y), int(x)] = f

    def noise(rms):
        g = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal((n, n))) * beam))
        return g * rms / g.std()

    common, own_r, own_o = noise(8e-5), noise(3e-6), noise(3e-6)
    from astropy.wcs import WCS

    w = WCS(hdr).celestial
    ra, dec = w.pixel_to_world_values(
        [int(p[0]) for p in pts], [int(p[1]) for p in pts]
    )
    used = {
        "sources": [
            {"ra": float(a), "dec": float(b), "used": True} for a, b in zip(ra, dec)
        ]
    }
    yy, xx = np.mgrid[:n, :n]
    in_ap = np.zeros((n, n), bool)
    for x, y in pts:
        in_ap |= np.hypot(xx - int(x), yy - int(y)) <= 1.5 * bmaj
    checks = {}
    with tempfile.TemporaryDirectory() as tmp:
        src = f"{tmp}/s.json"
        Path(src).write_text(json.dumps(used))
        o = _synthetic(tmp, "O", model, beam, common + own_o, hdr)
        cases = {
            "identity": _synthetic(tmp, "R0", model, beam, common + own_o, hdr),
            "scale": _synthetic(tmp, "R1", 1.05 * model, beam, common + own_r, hdr),
            "ap_offset": _synthetic(
                tmp, "R2", model, beam, common + own_r + 2e-6 * in_ap, hdr
            ),
            "all_offset": _synthetic(
                tmp, "R3", model, beam, common + own_r + 2e-6, hdr
            ),
        }
        res = {
            k: pair(v, o, src, f"{tmp}/{k}.json", "--radius", "0.5")
            for k, v in cases.items()
        }
    m1_err = max(
        abs(r["O"]["M1"] - f) / f for r, f in zip(res["identity"]["rows"], flux)
    )
    checks["K2_M1_recovers_planted"] = bool(m1_err <= 1e-6)
    checks["K1_closes"] = bool(all(r["K1_max_rel"] <= 1e-9 for r in res.values()))
    checks["identity_ratio_1"] = bool(res["identity"]["M0_median_ratio"] == 1.0)
    checks["scale_M1_5pc"] = bool(abs(res["scale"]["M1_median_ratio"] - 1.05) <= 0.005)
    checks["scale_b_5pc"] = bool(abs(res["scale"]["theil_sen_b"] - 0.05) <= 0.005)
    checks["scale_outcome"] = bool(res["scale"]["outcome"].startswith("H2-scale"))
    checks["ap_offset_outcome_3"] = bool(
        res["ap_offset"]["outcome"].startswith("H2-additive")
    )
    checks["all_offset_outcome_4"] = bool(res["all_offset"]["outcome"] == "H1")
    summary = {"checks": checks, "M1_max_rel_err": m1_err,
               "outcomes": {k: r["outcome"] for k, r in res.items()},
               "scale_b": res["scale"]["theil_sen_b"],
               "ap_offset_median_dF": res["ap_offset"]["median_dF_jy"],
               "ap_offset_I_null": res["ap_offset"]["I_null_jy"],
               "all_offset_median_dF": res["all_offset"]["median_dF_jy"],
               "all_offset_I_null": res["all_offset"]["I_null_jy"]}  # fmt: skip
    print(json.dumps(summary, indent=1))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    verb, *args = sys.argv[1:]
    if verb == "selftest":
        sys.exit(selftest())
    {"pair": pair, "bdsf": bdsf_cat, "bdsf-ratio": bdsf_ratio}[verb](*args)
