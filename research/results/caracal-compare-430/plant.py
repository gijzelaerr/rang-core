# SPDX-License-Identifier: MIT
"""caracal-compare-430 amendment 7: the planted-source test on R0 (research/caracal-compare-430.md).

    python plant.py positions CAT_K.json OUT.json          # the frozen set (seed 430)
    python plant.py inject SRC_MS DST_MS POSITIONS.json OUT.json [--threads 16]
    python plant.py signcheck DIRTY.fits POSITIONS.json OUT.json
    python plant.py measure PRE_PLANTED PRE_UNPLANTED CAT_PLANTED.json POSITIONS.json OUT.json
    python plant.py read MEASURE.json OUT.json             # the frozen rule, one route
    python plant.py discriminate DUAL.json SINGLE.json OUT.json

positions: 40 point sources on K's image grid of R0 (4,096 px of 2", SIN about the
phase centre), at whole-pixel offsets, inside 0.8 deg, at least 300" apart, at least
120" from every source of K's PyBDSF catalogue and 600" from every one of 50 mJy or
more; fluxes 1, 2, 4, 8, 16 mJy, eight each, assigned by the same generator.

inject: a deep copy of SRC_MS whose DATA is SRC's CORRECTED_DATA plus the planted
sources (flat spectrum, Stokes I: XX and YY += S, XY and YX unchanged; apparent flux,
no primary beam), by a direct Fourier sum with the MS sign convention of
rang.core_catalog.point_catalog_predict (phase +2 pi i (ul + vm + w(n-1)) nu / c).
FLAG, weights and every other column are copied unchanged; CORRECTED_DATA and
MODEL_DATA are then removed from the copy.

measure: per planted source, (A) PyBDSF total flux in the planted image matched within
one restoring-beam bmaj; (B) the aperture sum of (planted - unplanted) restored image
within 1.5 bmaj over the clean-beam area; (C) the same for the model; (P) the
difference image at the planted pixel. Each divided by the planted flux.
"""

import json
import sys
from pathlib import Path

import numpy as np

SEED = 430
CENTRE = (232.54570833333335, 29.015944444444447)  # R0's PHASE_DIR, deg
NPIX, CELL_AS = 4096, 2.0
LEVELS_JY = (0.001, 0.002, 0.004, 0.008, 0.016)
PER_LEVEL = 8
R_MAX_DEG = 0.8
MIN_SEP_AS, MIN_CAT_AS, MIN_BRIGHT_AS, BRIGHT_JY = 300.0, 120.0, 600.0, 0.050
C = 299792458.0
# The frozen rule (amendment 7).
RULE = {"min_matched": 38, "bdsf_tol": 0.03, "aperture_tol": 0.02, "discriminate": 0.02}


def _header():
    from astropy.io import fits

    h = fits.Header()
    h.update({"NAXIS": 2, "NAXIS1": NPIX, "NAXIS2": NPIX, "CTYPE1": "RA---SIN",
              "CTYPE2": "DEC--SIN", "CRVAL1": CENTRE[0], "CRVAL2": CENTRE[1],
              "CDELT1": -CELL_AS / 3600, "CDELT2": CELL_AS / 3600,
              "CRPIX1": NPIX / 2 + 1, "CRPIX2": NPIX / 2 + 1,
              "CUNIT1": "deg", "CUNIT2": "deg"})  # fmt: skip
    return h


def _sep_as(ra1, dec1, ra2, dec2):
    """Great-circle separation in arcsec (deg inputs, arrays broadcast)."""
    r1, d1, r2, d2 = map(np.radians, (ra1, dec1, ra2, dec2))
    c = np.sin(d1) * np.sin(d2) + np.cos(d1) * np.cos(d2) * np.cos(r1 - r2)
    return np.degrees(np.arccos(np.clip(c, -1, 1))) * 3600


def positions(cat_k, out):
    from astropy.wcs import WCS

    w = WCS(_header())
    cat = json.loads(Path(cat_k).read_text())
    cra = np.array([s["ra"] for s in cat])
    cdec = np.array([s["dec"] for s in cat])
    bright = np.array([s["total_flux"] >= BRIGHT_JY for s in cat])
    rng = np.random.default_rng(SEED)
    rpix = R_MAX_DEG * 3600 / CELL_AS
    c0 = NPIX // 2  # 0-based pixel of CRPIX
    pts, tries = [], 0
    while len(pts) < len(LEVELS_JY) * PER_LEVEL:
        tries += 1
        if tries > 200000:
            raise SystemExit("positions: no room")
        dx, dy = (int(v) for v in rng.integers(-int(rpix), int(rpix) + 1, 2))
        if np.hypot(dx, dy) > rpix:
            continue
        ra, dec = (float(v) for v in w.pixel_to_world_values(c0 + dx, c0 + dy))
        ra %= 360.0
        d = _sep_as(ra, dec, cra, cdec)
        if d.min() < MIN_CAT_AS or (bright.any() and d[bright].min() < MIN_BRIGHT_AS):
            continue
        if any(_sep_as(ra, dec, p["ra"], p["dec"]) < MIN_SEP_AS for p in pts):
            continue
        pts.append({"dx": dx, "dy": dy, "ra": ra, "dec": dec})
    flux = rng.permutation(np.repeat(LEVELS_JY, PER_LEVEL))
    for i, (p, f) in enumerate(zip(pts, flux)):
        p["id"], p["flux_jy"] = i, float(f)
        p["r_deg"] = float(_sep_as(p["ra"], p["dec"], *CENTRE) / 3600)
    res = {"seed": SEED, "centre_deg": CENTRE, "npix": NPIX, "cell_arcsec": CELL_AS,
           "levels_jy": LEVELS_JY, "per_level": PER_LEVEL, "r_max_deg": R_MAX_DEG,
           "min_sep_arcsec": MIN_SEP_AS, "min_cat_arcsec": MIN_CAT_AS,
           "min_bright_arcsec": MIN_BRIGHT_AS, "bright_jy": BRIGHT_JY,
           "catalogue": str(cat_k), "catalogue_n": len(cat), "tries": tries,
           "sources": pts}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps({"n": len(pts), "tries": tries}))


def _lmn(pos, ra0, dec0):
    ra = np.radians([p["ra"] for p in pos["sources"]])
    dec = np.radians([p["dec"] for p in pos["sources"]])
    d = ra - ra0
    l = np.cos(dec) * np.sin(d)
    m = np.sin(dec) * np.cos(dec0) - np.cos(dec) * np.sin(dec0) * np.cos(d)
    return l, m, np.sqrt(1 - l * l - m * m) - 1


def _plant(uvw, freq, lmn, flux):
    """Sum over sources of S exp(+2 pi i (ul + vm + w(n-1)) nu / c), shape (rows, chans)."""
    dist = uvw @ np.stack(lmn)  # (rows, sources), metres
    out = np.zeros((uvw.shape[0], freq.size), np.complex128)
    for k, s in enumerate(flux):
        cyc = dist[:, k, None] * (freq[None] / C)
        cyc -= np.floor(cyc)
        out += s * np.exp(2j * np.pi * cyc)
    return out


def inject(src, dst, posf, out, *opts):
    import hashlib
    from concurrent.futures import ThreadPoolExecutor

    import casacore.tables as T

    threads = int(opts[opts.index("--threads") + 1]) if "--threads" in opts else 16
    if Path(dst).exists():
        raise SystemExit(f"inject: {dst} exists")
    pos = json.loads(Path(posf).read_text())
    f = T.table(f"{src}/FIELD", ack=False)
    pd = f.getcol("PHASE_DIR")
    if f.nrows() != 1:
        raise SystemExit("inject: one field expected")
    ra0, dec0 = (float(v) for v in pd[0, 0])
    if (
        abs(np.degrees(ra0) % 360 - CENTRE[0]) > 1e-7
        or abs(np.degrees(dec0) - CENTRE[1]) > 1e-7
    ):
        raise SystemExit(f"inject: phase centre {np.degrees(pd[0, 0])} is not R0's")
    pol = T.table(f"{src}/POLARIZATION", ack=False).getcol("CORR_TYPE")[0].tolist()
    if pol != [9, 10, 11, 12]:
        raise SystemExit(f"inject: CORR_TYPE {pol}, XX XY YX YY expected")
    freq = T.table(f"{src}/SPECTRAL_WINDOW", ack=False).getcol("CHAN_FREQ")
    if freq.shape[0] != 1:
        raise SystemExit("inject: one spectral window expected")
    freq = freq[0]
    T.table(src, ack=False).copy(dst, deep=True, valuecopy=True)
    t = T.table(dst, readonly=False, ack=False)
    if len(set(t.getcol("DATA_DESC_ID"))) != 1 or len(set(t.getcol("FIELD_ID"))) != 1:
        raise SystemExit("inject: one DATA_DESC_ID and FIELD_ID expected")
    lmn = _lmn(pos, ra0, dec0)
    flux = np.array([p["flux_jy"] for p in pos["sources"]])
    n, step = t.nrows(), 8192
    dmax = 0.0

    # casacore tables are read and written on this thread only; the threads do the sums.
    with ThreadPoolExecutor(threads) as ex:
        for lo in range(0, n, step * threads):
            hi = min(lo + step * threads, n)
            uvw = t.getcol("UVW", lo, hi - lo)
            starts = list(range(lo, hi, step))
            blocks = [uvw[a - lo : min(a + step, hi) - lo] for a in starts]
            parts = ex.map(
                _plant, blocks, *([x] * len(blocks) for x in (freq, lmn, flux))
            )
            for a, p in zip(starts, parts):
                cd = t.getcol("CORRECTED_DATA", a, p.shape[0])
                new = cd.astype(np.complex128)
                new[:, :, 0] += p
                new[:, :, 3] += p
                new = new.astype(np.complex64)
                t.putcol("DATA", new, a, p.shape[0])
                back = t.getcol("DATA", a, p.shape[0])
                dmax = max(dmax, float(np.abs(back - new).max()))
    drop = [c for c in ("CORRECTED_DATA", "MODEL_DATA") if c in t.colnames()]
    t.removecols(drop)
    t.close()
    res = {"src": src, "dst": dst, "rows": n, "channels": int(freq.size),
           "positions_sha256": hashlib.sha256(Path(posf).read_bytes()).hexdigest(),
           "planted_jy_total": float(flux.sum()), "readback_max_abs": dmax,
           "removed": drop}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


def _load(path):
    from astropy.io import fits

    with fits.open(path) as h:
        return np.asarray(h[0].data, float).squeeze(), h[0].header


def _pix(hd, pos):
    from astropy.wcs import WCS

    w = WCS(hd).celestial
    x, y = w.world_to_pixel_values(
        [p["ra"] for p in pos["sources"]], [p["dec"] for p in pos["sources"]]
    )
    return np.asarray(x), np.asarray(y)


def signcheck(dirty, posf, out):
    """The planted sources stand at their positions, not at the mirrored ones."""
    pos = json.loads(Path(posf).read_text())
    d, hd = _load(dirty)
    x, y = _pix(hd, pos)
    cx, cy = hd["CRPIX1"] - 1, hd["CRPIX2"] - 1
    rows = []
    for p, xi, yi in zip(pos["sources"], x, y):
        if p["flux_jy"] < 0.008:
            continue
        xi, yi = int(np.rint(xi)), int(np.rint(yi))
        xm, ym = int(np.rint(2 * cx - xi)), int(np.rint(2 * cy - yi))
        rows.append(
            {
                "id": p["id"],
                "true": d[yi, xi] / p["flux_jy"],
                "mirror": d[ym, xm] / p["flux_jy"],
            }
        )
    t = float(np.median([r["true"] for r in rows]))
    m = float(np.median([abs(r["mirror"]) for r in rows]))
    res = {"n": len(rows), "median_true": t, "median_abs_mirror": m,
           "pass": bool(t > 0.5 and t > 5 * m), "rows": rows}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}))
    return 0 if res["pass"] else 1


def measure(pre_p, pre_u, cat_p, posf, out):
    pos = json.loads(Path(posf).read_text())
    ip, hd = _load(f"{pre_p}-MFS-image.fits")
    iu, hu = _load(f"{pre_u}-MFS-image.fits")
    mp, _ = _load(f"{pre_p}-MFS-model.fits")
    mu, _ = _load(f"{pre_u}-MFS-model.fits")
    if ip.shape != iu.shape or any(
        hd[k] != hu[k] for k in ("CRVAL1", "CRVAL2", "CDELT1", "CRPIX1")
    ):
        raise SystemExit("measure: planted and unplanted grids differ")
    pix = abs(hd["CDELT1"])
    bmaj, bmin = hd["BMAJ"] / pix, hd["BMIN"] / pix
    area = np.pi / (4 * np.log(2)) * bmaj * bmin
    rad = 1.5 * bmaj
    x, y = _pix(hd, pos)
    D, M = ip - iu, mp - mu
    cat = json.loads(Path(cat_p).read_text())
    cra = np.array([s["ra"] for s in cat])
    cdec = np.array([s["dec"] for s in cat])
    yy, xx = np.ogrid[: ip.shape[0], : ip.shape[1]]
    rows = []
    for p, xi, yi in zip(pos["sources"], x, y):
        xi, yi = int(np.rint(xi)), int(np.rint(yi))
        sl = (
            slice(yi - int(rad) - 2, yi + int(rad) + 3),
            slice(xi - int(rad) - 2, xi + int(rad) + 3),
        )
        ap = np.hypot(xx[:, sl[1]] - xi, yy[sl[0]] - yi) <= rad
        s = p["flux_jy"]
        r = {"id": p["id"], "flux_jy": s,
             "aperture": float(D[sl][ap].sum() / area / s),
             "model": float(M[sl][ap].sum() / s),
             "peak": float(D[yi, xi] / s)}  # fmt: skip
        if cat:
            d = _sep_as(p["ra"], p["dec"], cra, cdec)
            k = int(np.argmin(d))
            if d[k] <= hd["BMAJ"] * 3600:
                r["bdsf"] = float(cat[k]["total_flux"] / s)
                r["bdsf_sep_arcsec"] = float(d[k])
        rows.append(r)

    def med(key, lv=None):
        v = [r[key] for r in rows if key in r and (lv is None or r["flux_jy"] == lv)]
        return float(np.median(v)) if v else None

    summ = {k: med(k) for k in ("bdsf", "aperture", "model", "peak")}
    lev = {f"{lv * 1e3:g}mJy": {k: med(k, lv) for k in ("bdsf", "aperture", "model", "peak")}
           for lv in pos["levels_jy"]}  # fmt: skip
    res = {"pre_planted": pre_p, "pre_unplanted": pre_u, "n": len(rows),
           "matched": sum("bdsf" in r for r in rows), "bmaj_arcsec": hd["BMAJ"] * 3600,
           "median": summ, "by_level": lev, "rows": rows}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}))


def read(mfile, out):
    m = json.loads(Path(mfile).read_text())
    checks = {
        "matched": m["matched"] >= RULE["min_matched"],
        "bdsf": m["median"]["bdsf"] is not None
        and abs(m["median"]["bdsf"] - 1) <= RULE["bdsf_tol"],
        "aperture": abs(m["median"]["aperture"] - 1) <= RULE["aperture_tol"],
    }
    res = {"rule": RULE, "matched": m["matched"], "median": m["median"],
           "checks": checks, "recovers": all(checks.values())}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


def discriminate(dual, single, out):
    """Does the test tell the two major-iteration modes apart (1 and 2 mJy, aperture)?"""
    a = json.loads(Path(dual).read_text())
    b = json.loads(Path(single).read_text())

    def faint(m):
        return float(
            np.median([r["aperture"] for r in m["rows"] if r["flux_jy"] <= 0.002])
        )

    fd, fs = faint(a), faint(b)
    res = {"faint_aperture_dual": fd, "faint_aperture_single": fs, "difference": fd - fs,
           "bound": RULE["discriminate"],
           "discriminates": abs(fd - fs) >= RULE["discriminate"]}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


if __name__ == "__main__":
    verb, *args = sys.argv[1:]
    fn = {"positions": positions, "inject": inject, "signcheck": signcheck,
          "measure": measure, "read": read, "discriminate": discriminate}[verb]  # fmt: skip
    rc = fn(*args)
    sys.exit(rc or 0)
