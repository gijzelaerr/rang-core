"""#430 R0: break down the PyBDSF and aperture flux ratios of R, Q against K.

Usage: python -I fluxcause.py RUNS_DIR OUT.json
Reads the post/ catalogues and pair files and the three final MFS images (image,
residual, model, psf). Writes per-bin medians and the residual-beam (JvM) factors.
"""

import itertools
import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits

runs = Path(sys.argv[1])
out = Path(sys.argv[2])
P = runs / "post"
kdir = max((runs / "K/output/continuum").glob("image_*"), key=lambda p: int(p.name[6:]))
pre = {
    "K": str(next(kdir.glob("*-MFS-image.fits")))[: -len("-MFS-image.fits")],
    "Q": str(runs / "Q/out/img-3"),
    "R": str(next((runs / "R/selfcal/selfcal").glob("*/final/image-MFS-image.fits")))[
        : -len("-MFS-image.fits")
    ],
}


def img(path):
    with fits.open(path) as h:
        return np.asarray(h[0].data, float).squeeze(), h[0].header


res = {"prefixes": pre}
hd0 = img(pre["K"] + "-MFS-image.fits")[1]
cx, cy = hd0["CRPIX1"] - 1, hd0["CRPIX2"] - 1
pix = abs(hd0["CDELT2"])


# 1. Beams and the residual-beam factor: an unconvolved point source left in the
# residual contributes S * sum(PSF in aperture) / clean-beam area to an aperture flux,
# against S * sum(clean beam in aperture) / area for the same flux in the model.
def beam_ap(a):
    d = img(pre[a] + "-MFS-psf.fits")[0]
    bmaj, bmin = hd0["BMAJ"] / pix, hd0["BMIN"] / pix
    area = np.pi * bmaj * bmin / (4 * np.log(2))
    yi, xi = np.unravel_index(np.argmax(d), d.shape)
    r0 = int(np.ceil(4 * bmaj)) + 2
    sub = d[yi - r0 : yi + r0 + 1, xi - r0 : xi + r0 + 1]
    yy, xx = np.mgrid[-r0 : r0 + 1, -r0 : r0 + 1]
    rr = np.hypot(xx, yy)
    ap = rr <= 1.5 * bmaj
    ann = (rr >= 3 * bmaj) & (rr <= 4 * bmaj)
    bg = np.median(sub[ann])
    psf_ap = (sub[ap].sum() - bg * ap.sum()) / area
    # elliptical Gaussian clean beam, same aperture
    hb = img(pre[a] + "-MFS-image.fits")[1]
    sx = hb["BMAJ"] / pix / 2.3548
    sy = hb["BMIN"] / pix / 2.3548
    th = np.radians(hb["BPA"])
    u = xx * np.sin(th) + yy * np.cos(th)  # along the major axis (PA from north)
    v = xx * np.cos(th) - yy * np.sin(th)
    cb = np.exp(-0.5 * ((u / sx) ** 2 + (v / sy) ** 2))
    cb_bg = np.median(cb[ann])
    cb_ap = (cb[ap].sum() - cb_bg * ap.sum()) / area
    return {
        "bmaj_arcsec": hb["BMAJ"] * 3600,
        "bmin_arcsec": hb["BMIN"] * 3600,
        "bpa": hb["BPA"],
        "psf_peak": float(d.max()),
        "psf_in_aperture_over_area": float(psf_ap),
        "cleanbeam_in_aperture_over_area": float(cb_ap),
        "residual_flux_factor": float(psf_ap / cb_ap),
    }


res["beams"] = {a: beam_ap(a) for a in "KQR"}
res["model_sum_jy"] = {
    a: float(img(pre[a] + "-MFS-model.fits")[0].sum()) for a in "KQR"
}

# 2. Per-source PyBDSF and aperture fluxes; bins by K's flux and radius.
cats = {a: json.loads((P / f"cat-{a}.json").read_text()) for a in "KQR"}
src = json.loads((P / "sources.json").read_text())["sources"]
bmaj_deg = hd0["BMAJ"]


def match(c, ra, dec):
    d = np.hypot(((np.array([s["ra"] for s in c]) - ra + 180) % 360 - 180) * np.cos(np.radians(dec)),
                 np.array([s["dec"] for s in c]) - dec)  # fmt: skip
    k = int(np.argmin(d))
    return c[k]["total_flux"] if d[k] <= bmaj_deg else None


fk = {a: json.loads((P / f"flux-{a}-K.json").read_text()) for a in "QR"}
rows = []
for i, s in enumerate(src):
    ra, dec = s["ra_deg"], s["dec_deg"]
    f = {a: match(cats[a], ra, dec) for a in "KQR"}
    r_deg = np.hypot(
        ((ra - hd0["CRVAL1"] + 180) % 360 - 180) * np.cos(np.radians(dec)),
        dec - hd0["CRVAL2"],
    )
    rows.append(
        {
            "ra": ra,
            "dec": dec,
            "r_deg": float(r_deg),
            **{f"bdsf_{a}": f[a] for a in "KQR"},
        }
    )
# aperture decomposition from flux.py's pair files (same source order by position)
ap = {}
for a in "QR":
    for r in fk[a]["rows"]:
        ap.setdefault((round(r["ra"], 6), round(r["dec"], 6)), {})[a] = r["R"]
        ap[(round(r["ra"], 6), round(r["dec"], 6))]["K"] = r["O"]
for r in rows:
    t = ap.get((round(r["ra"], 6), round(r["dec"], 6)))
    if t:
        for a, v in t.items():
            r[f"F_{a}"], r[f"tC_{a}"], r[f"tR_{a}"] = v["F"], v["t_C"], v["t_R"]


def med_ratio(sel, a, b, key="bdsf"):
    x = [r[f"{key}_{a}"] / r[f"{key}_{b}"] for r in sel
         if r.get(f"{key}_{a}") and r.get(f"{key}_{b}")]  # fmt: skip
    return {"n": len(x), "median": float(np.median(x)) if x else None}


def med_diff(sel, a, b, key):
    x = [
        r[f"{key}_{a}"] - r[f"{key}_{b}"]
        for r in sel
        if f"{key}_{a}" in r and f"{key}_{b}" in r
    ]
    return float(np.median(x) * 1e6) if x else None


fK = np.array([r["bdsf_K"] or np.nan for r in rows])
edges = np.nanpercentile(fK, [0, 25, 50, 75, 90, 100])
bins = []
for lo, hi in itertools.pairwise(edges):
    sel = [r for r in rows if r["bdsf_K"] and lo <= r["bdsf_K"] <= hi]
    bins.append({"K_flux_mjy": [lo * 1e3, hi * 1e3],
                 "R/K": med_ratio(sel, "R", "K"), "Q/K": med_ratio(sel, "Q", "K"),
                 "R/Q": med_ratio(sel, "R", "Q"),
                 "ap R/K": med_ratio(sel, "R", "K", "F"),
                 "dF_RK_ujy": med_diff(sel, "R", "K", "F"),
                 "dtC_RK_ujy": med_diff(sel, "R", "K", "tC"),
                 "dtR_RK_ujy": med_diff(sel, "R", "K", "tR")})  # fmt: skip
res["by_K_flux"] = bins
rb = []
for lo, hi in ((0, 0.25), (0.25, 0.5), (0.5, 0.75), (0.75, 0.95)):
    sel = [r for r in rows if lo <= r["r_deg"] < hi]
    rb.append(
        {
            "r_deg": [lo, hi],
            "R/K": med_ratio(sel, "R", "K"),
            "Q/K": med_ratio(sel, "Q", "K"),
        }
    )
res["by_radius"] = rb
# dominance: median with the brightest 10 % or faintest 25 % removed
order = sorted(
    [r for r in rows if r["bdsf_K"] and r["bdsf_R"]], key=lambda r: r["bdsf_K"]
)
n = len(order)
res["robustness"] = {
    "all": med_ratio(order, "R", "K"),
    "drop_brightest_10pc": med_ratio(order[: int(0.9 * n)], "R", "K"),
    "drop_faintest_25pc": med_ratio(order[int(0.25 * n) :], "R", "K"),
    "flux_weighted_sum_ratio": float(
        sum(r["bdsf_R"] for r in order) / sum(r["bdsf_K"] for r in order)
    ),
}
# additive model: dF = a + b F_K over the aperture fluxes
x = np.array([r["F_K"] for r in rows if "F_R" in r and "F_K" in r])
y = np.array([r["F_R"] - r["F_K"] for r in rows if "F_R" in r and "F_K" in r])
dtc = np.array([r["tC_R"] - r["tC_K"] for r in rows if "F_R" in r and "F_K" in r])
dtr = np.array([r["tR_R"] - r["tR_K"] for r in rows if "F_R" in r and "F_K" in r])
res["aperture_R_minus_K"] = {
    "n": int(x.size),
    "median_dF_ujy": float(np.median(y) * 1e6),
    "median_dtC_ujy": float(np.median(dtc) * 1e6),
    "median_dtR_ujy": float(np.median(dtr) * 1e6),
    "slope_dF_on_dtR": float(np.polyfit(dtr, y, 1)[0]),
    "corr_dF_dtR": float(np.corrcoef(dtr, y)[0, 1]),
}
out.write_text(json.dumps(res, indent=1))
print(json.dumps({k: v for k, v in res.items() if k != "prefixes"}, indent=1))
