# SPDX-License-Identifier: MIT
"""Separate spectrum, resolution and the minor cycle in DD16's aperture scatter
against RACS (#66, research/racs-66.md, frozen before this script).

    python tools/oracles/racs66/racs66.py cells OUT        # gate G, crossed cells, S1, reference, sample C
    python tools/oracles/racs66/racs66.py draw OUT         # twin positions (seed 6601)
    python tools/oracles/racs66/racs66.py twins OUT ARM    # ARM in IP IZ
    python tools/oracles/racs66/racs66.py score OUT        # section 6

No MS is read, no gain is solved, nothing is written outside OUT.
"""

import importlib.util
import itertools
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
# RACS-high, SHA-256 in research/results/racs-66/QUERY.md
HIGH = REPO / "research" / "results" / "racs-66" / "racs-high.tsv"
SEED = 6601
NU = 1043.15
NU_L, NU_D, NU_H = 887.5, 1367.5, 1655.5
SIG_LN = {"L": 0.07, "D": 0.06, "H": 0.10}
ALPHA_RACS = -0.8
CLASSES = {
    "ext": [(1749, 1440), (1766, 1488), (1795, 1537)],
    "broad": [(1595, 1260), (1833, 1626)],
    "faint": [(1261, 2439), (2281, 1953), (1813, 2580)],
}
PIN1_ID = "RACS_1633-62A_8018"  # d1's pin component; ext is its RACS-low source
CELLS = list(itertools.product((0, 1), repeat=3))  # (S, R, E)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ddf = _load("ddflux", HERE.parent / "dd_flux_racs" / "ddflux.py")
dd16, dd14, dd11, dd4, dd3, dd2, cat4 = (
    ddf.dd16, ddf.dd14, ddf.dd11, ddf.dd4, ddf.dd3, ddf.dd2, ddf.cat4,
)  # fmt: skip
NX, NY, R16, REAL, AP = ddf.NX, ddf.NY, ddf.R16, ddf.REAL, ddf.AP
ap, ring, mad, render, num = ddf.ap, ddf.ring, ddf.mad, ddf.render, ddf.num
write_json = ddf.write_json
FW = 2 * math.sqrt(2 * math.log(2))
S25 = 25.0 / 3.0 / FW  # 25 arcsec FWHM in pixels (sigma)


def cell_name(c):
    return "".join(str(v) for v in c)


# -- catalogues --------------------------------------------------------------------------


def survey(path, suffix, key):
    rows = []
    for t, rs in cat4.tables(path).items():
        if not t.endswith(suffix):
            continue
        for r in rs:
            s = num(r["Ftot"])
            if not (s and s > 0):
                continue
            y, x, rho = ddf.pixel(float(r["RAJ2000"]), float(r["DEJ2000"]))
            rows.append({"y": y, "x": x, "rho": rho, key: s / 1e3, "noise": num(r["Noise"]),
                         "psfmaj": num(r["PSFMaj"]), "psfmin": num(r["PSFMin"]),
                         "ra": float(r["RAJ2000"]), "dec": float(r["DEJ2000"])})  # fmt: skip
    return rows


def assign(lows, others):
    """Section 5 S1: each other-band component to the nearest RACS-low component
    within max(30 arcsec, its deconvolved major axis)."""
    ly = np.array([c["y"] for c in lows])
    lx = np.array([c["x"] for c in lows])
    out = {}
    for k, o in enumerate(others):
        d = np.hypot(ly - o["y"], lx - o["x"]) * 3.0
        j = int(np.argmin(d))
        if d[j] <= max(30.0, lows[j]["maj"] or 0.0):
            out.setdefault(j, []).append(k)
    return out


def fit_alpha(bands):
    """Weighted least squares of ln S on ln nu; returns (alpha, ln A) or None."""
    if len(bands) < 2:
        return None
    nu = np.array([b[0] for b in bands])
    s = np.array([b[1] for b in bands])
    w = 1 / np.array([b[2] for b in bands]) ** 2
    x, y = np.log(nu), np.log(s)
    a = np.vstack([np.ones_like(x), x]).T
    coef = np.linalg.solve(a.T @ (a * w[:, None]), a.T @ (w * y))
    return float(coef[1]), float(coef[0])


def spectra(lows, mids, highs):
    """S0 and S1 apparent flux per RACS-low component, and the per-source record."""
    am, ah = assign(lows, mids), assign(lows, highs)
    src = {}
    for j, c in enumerate(lows):
        src.setdefault(c["src"], []).append(j)
    s1 = np.zeros(len(lows))
    rec = {}
    for sid, js in src.items():
        L = sum(lows[j]["s888"] for j in js)
        D = sum(mids[k]["s1367"] for j in js for k in am.get(j, []))
        H = sum(highs[k]["s1655"] for j in js for k in ah.get(j, []))
        bands = [(NU_L, L, SIG_LN["L"])]
        if D > 0:
            bands.append((NU_D, D, SIG_LN["D"]))
        if H > 0:
            bands.append((NU_H, H, SIG_LN["H"]))
        f = fit_alpha(bands)
        if f is None:
            alpha, s_nu = ALPHA_RACS, L * (NU / NU_L) ** ALPHA_RACS
        else:
            alpha, s_nu = f[0], math.exp(f[1] + f[0] * math.log(NU))
        for j in js:
            beam = lows[j]["s_app"] / lows[j]["s1043"]
            s1[j] = s_nu * lows[j]["s888"] / L * beam
        rec[sid] = {"L": L, "D": D, "H": H, "bands": "".join("LDH"[i] for i, b in
                    enumerate((L, D, H)) if b > 0), "alpha_s1": alpha,
                    "alpha_s0": [lows[j]["alpha"] for j in js], "s1043_s1": s_nu,
                    "s1043_s0": sum(lows[j]["s1043"] for j in js)}  # fmt: skip
    s0 = np.array([c["s_app"] for c in lows])
    return s0, s1, rec, am, ah


# -- measurement -------------------------------------------------------------------------


class Meas:
    """Section 5's R x E cells on one image pair (model, residual)."""

    def __init__(self, model, res, omega, omega_b, sig_b):
        self.m, self.r = model, res
        self.omega, self.omega_b = omega, omega_b
        sk = math.sqrt(max(S25**2 - sig_b**2, 0.0))
        self.mg = ndimage.gaussian_filter(model, S25)
        self.rg = ndimage.gaussian_filter(res, sk)
        self.sk = sk

    def flux(self, r, e, summer):
        m = self.mg if r else self.m
        if e:
            return summer(m) + summer(self.rg if r else self.r) / self.omega_b
        return summer(m) + summer(self.r) / self.omega


def disc_summer(a, r=AP):
    return lambda img: ap(img, a, r)


def mask_summer(mask):
    return lambda img: float(img[mask].sum())


def disc_mask(centres, r):
    m = np.zeros((NY, NX), bool)
    d = dd14.disc(r)
    for y, x in centres:
        y, x = round(y), round(x)
        y0, x0 = max(y - r, 0), max(x - r, 0)
        y1, x1 = min(y + r + 1, NY), min(x + r + 1, NX)
        m[y0:y1, x0:x1] |= d[y0 - (y - r) : y1 - (y - r), x0 - (x - r) : x1 - (x - r)]
    return m


def shapley(a):
    """a: {cell tuple: value}; returns {S,R,E: share} of a[000] - a[111]."""
    w = {0: 1 / 3, 1: 1 / 6, 2: 1 / 3}
    out = {}
    for k, name in enumerate("SRE"):
        tot = 0.0
        for c in CELLS:
            if c[k] == 1:
                continue
            c1 = list(c)
            c1[k] = 1
            others = sum(c[i] for i in range(3) if i != k)
            tot += w[others] * (a[c] - a[tuple(c1)])
        out[name] = tot
    return out


def reading(s):
    if s >= 0.5:
        return "accounts for it"
    if s >= 0.2:
        return "contributes"
    return "null" if s > -0.2 else "makes it worse"


# -- stage 3: cells ----------------------------------------------------------------------


def cells(out):
    out = Path(out)
    t0 = time.perf_counter()
    st, idx, interior = dd14.geometry()
    aps4 = dd16.catalogue_apertures()
    flat = [{**a, "facet": f} for f in (1, 2, 3) for a in aps4[f]]
    use = [a for a in flat if not a["pin"]]
    m12 = np.load(dd16.model_path(R16, "M12"))
    res = np.load(R16 / "points" / "M12" / "R" / "residual.npy").astype(float)
    psf = np.load(R16 / "psf" / "real-H.npy")
    omega = dd14.ap_sum(psf, NY, NX)
    sig_b = dd4.restoring_beam(psf)
    omega_b = 2 * math.pi * sig_b**2
    ndisc = int(dd14.disc(AP).sum())
    lows, mids = ddf.catalogue()
    highs = survey(HIGH, "gcompsh", "s1655")
    mids_full = survey(ddf.CATDIR / "racs-mid.tsv", "gcompsm", "s1367")
    s0, s1, srcrec, am, ah = spectra(lows, mids_full, highs)
    byid = {c["id"]: j for j, c in enumerate(lows)}
    sel = json.loads(dd14.CATSEL.read_text())["model_components"]
    pts = []
    for cc in sel:
        x = round(NX / 2 - cc["l"] / dd2.DELTA)
        y = round(cc["m"] / dd2.DELTA + NY / 2)
        if 0 <= x < NX and 0 <= y < NY:
            pts.append((cc["id"], y, x, float(cc["s_app"])))
    missing = [p[0] for p in pts if p[0] not in byid]
    alls = [j for j, c in enumerate(lows) if ddf.inside(c)]
    rend = {
        s: ndimage.gaussian_filter(
            render([lows[j] for j in alls], [flux[j] for j in alls]), S25
        )
        for s, flux in ((0, s0), (1, s1))
    }
    meas = Meas(m12, res, omega, omega_b, sig_b)

    def ref(s, r, a):
        if r:
            return ap(rend[s], a)
        tot = 0.0
        for pid, y, x, sapp in pts:
            if (y - a["y"]) ** 2 + (x - a["x"]) ** 2 <= AP * AP:
                tot += sapp if s == 0 else s1[byid[pid]]
        return tot

    # gate G
    sc = json.loads((R16 / "score-M12.json").read_text())["arms"]["R"]["flux"][
        "per_aperture"
    ]
    base_prev = json.loads(
        (REPO / "research/results/dd-flux-racs/arms.json").read_text()
    )
    rows = [r for f in ("d1", "d2", "d3") for r in sc[f] if not r["pin"]]
    g_flux = max(
        abs(meas.flux(0, 0, disc_summer(a)) - r["restored"])
        for a, r in zip(use, rows, strict=True)
    )
    g_cat = max(abs(ref(0, 0, a) - r["cat"]) for a, r in zip(use, rows, strict=True))
    e000 = [meas.flux(0, 0, disc_summer(a)) / ref(0, 0, a) - 1 for a in use]
    g_eps = max(abs(x - y) for x, y in zip(e000, base_prev["eps"]["base"], strict=True))
    gate = {"flux_jy": g_flux, "cat_jy": g_cat, "eps": g_eps, "missing_ids": missing,
            "pass": g_flux <= 1e-9 and g_cat <= 1e-9 and g_eps <= 1e-12 and not missing}  # fmt: skip
    write_json(out / "gate.json", gate)
    if not gate["pass"]:
        raise SystemExit(f"gate G fails: {gate}")

    u = {(a["y"], a["x"]): a["u"] for a in base_prev["apertures"]}
    sigref = {}
    rows_a = []
    for a in use:
        sr = mad(ring(res, a, 20, 40)) * math.sqrt(ndisc / omega_b)
        sigref[(a["y"], a["x"])] = sr
        row = {"y": a["y"], "x": a["x"], "facet": a["facet"], "u": u[(a["y"], a["x"])],
               "sigma_ref": sr, "cells": {}}  # fmt: skip
        for c in CELLS:
            f = meas.flux(c[1], c[2], disc_summer(a))
            rf = ref(c[0], c[1], a)
            row["cells"][cell_name(c)] = {"flux": f, "ref": rf, "readable": bool(rf >= 3 * sr),
                                          "eps": f / rf - 1 if rf >= 3 * sr else None}  # fmt: skip
        rows_a.append(row)

    # WSClean cal3-003-plain (reported, S1 reference)
    wm, wr, wp = (ddf.cal3(f"cal3-003-plain-{k}") for k in ("model", "residual", "psf"))
    w_om = dd14.ap_sum(wp, NY // 2, NX // 2)
    w_sb = dd4.restoring_beam(np.pad(wp, ((NY // 2, NY // 2), (NX // 2, NX // 2))))
    wmeas = Meas(wm, wr, w_om, 2 * math.pi * w_sb**2, w_sb)
    for row, a in zip(rows_a, use, strict=True):
        row["wsclean"] = {}
        for r, e in itertools.product((0, 1), repeat=2):
            rf = ref(1, r, a)
            f = wmeas.flux(r, e, disc_summer(a))
            row["wsclean"][f"1{r}{e}"] = (
                f / rf - 1 if rf >= 3 * row["sigma_ref"] else None
            )

    # source level, ext
    ext_src = next(c["src"] for c in lows if c["id"] == PIN1_ID)
    ext_c = [c for c in lows if c["src"] == ext_src and ddf.inside(c)]
    pin1 = st["pins"][0]
    fp = disc_mask([(c["y"], c["x"]) for c in ext_c], 24) & ~disc_mask([pin1], AP)
    src_lvl = {}
    for c in CELLS:
        f = meas.flux(c[1], c[2], mask_summer(fp))
        if c[1]:
            rf = float(rend[c[0]][fp].sum())
        else:
            rf = sum(
                (sapp if c[0] == 0 else s1[byid[pid]])
                for pid, y, x, sapp in pts
                if fp[y, x]
            )
        src_lvl[cell_name(c)] = {"flux": f, "ref": rf, "eps": f / rf - 1}

    # reference reading (every RACS-low component in an A disc)
    refread = []
    for a in use:
        for j, c in enumerate(lows):
            if not ddf.inside(c) or not ddf.in_disc(c, a):
                continue
            item = {"aperture": [a["y"], a["x"]], "id": c["id"], "s_app": c["s_app"],
                    "maj": c["maj"], "min": c["min"], "mid": len(am.get(j, [])),
                    "high": len(ah.get(j, [])), "ratio": {}}  # fmt: skip
            for name, rows_s, nu, key in (
                ("mid", mids_full, NU_D, "mid"),
                ("high", highs, NU_H, "high"),
            ):
                if item[key]:
                    continue
                d = [math.hypot(o["y"] - c["y"], o["x"] - c["x"]) for o in rows_s]
                near = rows_s[int(np.argmin(d))]
                noise = [o["noise"] for o, dd in zip(rows_s, d, strict=True)
                         if dd * 3.0 / 3600 <= 0.3 and o["noise"]]  # fmt: skip
                pm, pn = near["psfmaj"], near["psfmin"]
                sm, sn = c["maj"] or 0.0, c["min"] or 0.0
                peak = (
                    c["s888"]
                    * (nu / NU_L) ** ALPHA_RACS
                    * pm
                    * pn
                    / (math.hypot(sm, pm) * math.hypot(sn, pn))
                )
                item["ratio"][name] = peak * 1e3 / (5 * float(np.median(noise)))
            r = item["ratio"]
            if len(r) == 2:
                item["reading"] = (
                    "not confirmed"
                    if min(r.values()) >= 2
                    else "not testable from catalogues"
                    if max(r.values()) < 1
                    else "undecided"
                )
            else:
                item["reading"] = (
                    "confirmed in "
                    + ("mid" if item["mid"] else "")
                    + (" and " if item["mid"] and item["high"] else "")
                    + ("high" if item["high"] else "")
                )
            refread.append(item)

    # sample C (blind)
    b = ddf.sample_b(lows, mids, idx, interior, flat)
    avoid = (
        [(a["y"], a["x"]) for a in use]
        + [(a["y"], a["x"]) for a in b]
        + [tuple(p) for p in st["pins"]]
    )
    src = {}
    for c in lows:
        src.setdefault(c["src"], []).append(c)
    csrc = []
    for sid, cs in src.items():
        if not all(ddf.inside(c) for c in cs) or sum(c["s_app"] for c in cs) < 0.010:
            continue
        rho = math.degrees(
            math.hypot(np.mean([c["l"] for c in cs]), np.mean([c["m"] for c in cs]))
        )
        if not 0.10 <= rho <= 0.80:
            continue
        m = disc_mask([(c["y"], c["x"]) for c in cs], AP)
        fs = set(np.unique(idx[m]).tolist())
        if len(fs) != 1 or not interior[m].all():
            continue
        ys, xs = np.nonzero(m)
        if any(np.min((ys - y) ** 2 + (xs - x) ** 2) < 33 * 33 for y, x in avoid):
            continue
        grow = ndimage.binary_dilation(m, structure=dd14.disc(AP))
        if any(
            grow[round(o["y"]), round(o["x"])]
            for o in lows
            if o["src"] != sid and ddf.inside(o)
        ):
            continue
        compact = len(cs) == 1 and (not cs[0]["maj"] or cs[0]["maj"] <= 15)
        ids = {c["id"] for c in cs}
        item = {"src": sid, "facet": fs.pop(), "n": len(cs), "compact": compact,
                "s_app": sum(c["s_app"] for c in cs), "cells": {}}  # fmt: skip
        sr = mad(res[grow & ~m]) * math.sqrt(m.sum() / omega_b)
        for c in CELLS:
            f = meas.flux(c[1], c[2], mask_summer(m))
            if c[1]:
                rf = float(rend[c[0]][m].sum())
            else:
                rf = sum((sapp if c[0] == 0 else s1[byid[pid]]) for pid, y, x, sapp in pts
                         if pid in ids)  # fmt: skip
            item["cells"][cell_name(c)] = {
                "flux": f,
                "ref": rf,
                "eps": f / rf - 1 if rf >= 3 * sr else None,
            }
        item["sigma_ref"] = sr
        csrc.append(item)

    write_json(out / "cells.json", {
        "note": "research/racs-66.md", "gate": gate, "omega": omega, "omega_b": omega_b,
        "sigma_b_px": sig_b, "sigma_k_px": meas.sk, "wsclean_omega": w_om, "wsclean_sigma_b": w_sb,
        "apertures": rows_a, "source_level_ext": src_lvl, "ext_source": ext_src, "ext_components": [c["id"] for c in ext_c],
        "reference": refread, "sources": {k: v for k, v in srcrec.items()
                                          if any(lows[j]["src"] == k and any(ddf.in_disc(lows[j], a) for a in use)
                                                 for j in range(len(lows)))},
        "sample_C": csrc, "n_high": len(highs), "n_mid": len(mids_full),
        "seconds": time.perf_counter() - t0})  # fmt: skip


# -- stage 4: twins ----------------------------------------------------------------------


def twin_content(lows, a):
    return [
        c
        for c in lows
        if ddf.inside(c)
        and (round(c["y"]) - a[0]) ** 2 + (round(c["x"]) - a[1]) ** 2 <= 32 * 32
    ]


def draw(out):
    out = Path(out)
    st, idx, interior = dd14.geometry()
    lows, _ = ddf.catalogue()
    bright = np.array(
        [(c["y"], c["x"]) for c in lows if c["s_app"] >= 0.002 and ddf.inside(c)]
    )
    pins = np.array(st["pins"], float)
    rng = np.random.default_rng(SEED)
    d48 = dd14.disc(48)
    twins = []
    for cls, aps in CLASSES.items():
        for a in aps:
            f = int(idx[a[0], a[1]])
            ok = ndimage.binary_erosion(interior & (idx == f), structure=d48)
            ys, xs = np.nonzero(ok)
            got, tries = 0, 0
            while got < 3 and tries < 10000:
                tries += 1
                k = int(rng.integers(len(ys)))
                y, x = int(ys[k]), int(xs[k])
                if np.min(np.hypot(bright[:, 0] - y, bright[:, 1] - x)) < 96:
                    continue
                if np.min(np.hypot(pins[:, 0] - y, pins[:, 1] - x)) < 96:
                    continue
                if any(math.hypot(t["y"] - y, t["x"] - x) < 96 for t in twins):
                    continue
                twins.append({"class": cls, "of": list(a), "facet": f, "y": y, "x": x})
                got += 1
            print(cls, a, "twins", got, "tries", tries, flush=True)
    write_json(out / "twins.json", {"seed": SEED, "twins": twins})


def twin_sky(lows, twins):
    comps, flux, pts = [], [], []
    for t in twins:
        dy, dx = t["y"] - t["of"][0], t["x"] - t["of"][1]
        for c in twin_content(lows, t["of"]):
            cc = {**c, "y": c["y"] + dy, "x": c["x"] + dx}
            comps.append(cc)
            flux.append(c["s_app"])
            pts.append(cc)
    return render(comps, flux), pts


def twins(out, arm):
    out = Path(out)
    t0 = time.perf_counter()
    tw = json.loads((out / "twins.json").read_text())["twins"]
    lows, _ = ddf.catalogue()
    ctx = dd11.masks_ctx(REAL)
    clean, search = dd16.masks(ctx)
    sky, pts = twin_sky(lows, tw)
    psf = np.load(R16 / "psf" / "real.npy")
    m12 = np.load(dd16.model_path(R16, "M12"))
    rreal = np.load(R16 / "points" / "M12" / "R" / "residual.npy").astype(float)
    start = np.zeros((NY, NX))
    if arm == "IP":
        for c in pts:
            start[round(c["y"]), round(c["x"])] += c["s_app"]
    model = m12 + start
    hist = []
    for k in range(ddf.NCYC + 1):
        r = ddf.psf_conv(sky - (model - m12), psf) + rreal
        if k == ddf.NCYC:
            break
        comps, _, info = dd11.hogbom_fast(r, psf, clean, search)
        model = dd3.add_components(model, comps)
        hist.append(info)
        print(arm, k, info, round(time.perf_counter() - t0), flush=True)
    np.save(out / f"twins-{arm}-model.npy", model.astype(np.float32))
    np.save(out / f"twins-{arm}-residual.npy", r.astype(np.float32))
    # scoring
    psfh = np.load(R16 / "psf" / "real-H.npy")
    omega = dd14.ap_sum(psfh, NY, NX)
    sig_b = dd4.restoring_beam(psfh)
    meas = Meas(model, r, omega, 2 * math.pi * sig_b**2, sig_b)
    skyg = ndimage.gaussian_filter(sky, S25)
    rows = []
    for t in tw:
        a = {"y": t["y"], "x": t["x"]}
        dy, dx = t["y"] - t["of"][0], t["x"] - t["of"][1]
        r0 = sum(c["s_app"] for c in twin_content(lows, t["of"]) if c["s_app"] >= 0.005
                 and (round(c["y"] + dy) - t["y"]) ** 2 + (round(c["x"] + dx) - t["x"]) ** 2 <= AP * AP)  # fmt: skip
        refs = {0: r0, 1: ap(skyg, a)}
        row = {**t, "ref": refs, "cells": {}}
        for rr, e in itertools.product((0, 1), repeat=2):
            f = meas.flux(rr, e, disc_summer(a))
            row["cells"][f"{rr}{e}"] = {
                "flux": f,
                "eps": f / refs[rr] - 1 if refs[rr] > 0 else None,
            }
        row["model_only_r1"] = ap(meas.mg, a) / refs[1] - 1 if refs[1] > 0 else None
        rows.append(row)
    write_json(out / f"twins-{arm}.json", {"arm": arm, "rows": rows, "hogbom": hist,
                                           "seconds": time.perf_counter() - t0})  # fmt: skip


# -- stage 5: score ----------------------------------------------------------------------


def class_read(rows):
    """Section 6 on one class: rows with cells {name: {eps}}."""
    keep = [
        r
        for r in rows
        if all(r["cells"][cell_name(c)]["eps"] is not None for c in CELLS)
    ]
    unread = [
        [r.get("y"), r.get("x")] if "y" in r else r.get("src")
        for r in rows
        if r not in keep
    ]
    if len(keep) < 2:
        return {"undecided": "fewer than two readable", "unreadable": unread}
    A = {
        c: float(np.mean([abs(r["cells"][cell_name(c)]["eps"]) for r in keep]))
        for c in CELLS
    }
    phi = shapley(A)
    res = {"n": len(keep), "unreadable": unread, "A": {cell_name(c): v for c, v in A.items()},
           "phi": phi, "s": {}, "reading": {}}  # fmt: skip
    for k, name in enumerate("SRE"):
        s = phi[name] / A[(0, 0, 0)]
        per = []
        for r in keep:
            a = {c: abs(r["cells"][cell_name(c)]["eps"]) for c in CELLS}
            per.append(shapley(a)[name] / a[(0, 0, 0)] if a[(0, 0, 0)] > 0 else 0.0)
        dmax = max(abs(r["cells"][cell_name(c)]["eps"] - r["cells"][cell_name(c[:k] + (1,) + c[k + 1:])]["eps"])
                   for r in keep for c in CELLS if c[k] == 0)  # fmt: skip
        cls = reading(s)
        if dmax < 0.05:
            cls = "excluded"
        elif max(per) >= 0.2 and min(per) <= -0.2:
            cls = "undecided"
        res["s"][name] = s
        res["reading"][name] = cls
        res.setdefault("per_aperture_s", {})[name] = per
        res.setdefault("max_delta", {})[name] = dmax
    return res


def score(out):
    out = Path(out)
    rec = json.loads((out / "cells.json").read_text())
    tw = {arm: json.loads((out / f"twins-{arm}.json").read_text()) for arm in ("IP", "IZ")
          if (out / f"twins-{arm}.json").exists()}  # fmt: skip
    res = {"classes": {}}
    for cls, aps in CLASSES.items():
        rows = [r for r in rec["apertures"] if (r["y"], r["x"]) in aps]
        cr = class_read(rows)
        cr["eps"] = {
            cell_name(c): [r["cells"][cell_name(c)]["eps"] for r in rows] for c in CELLS
        }
        cr["within_noise_000"] = sum(1 for r in rows if r["cells"]["000"]["eps"] is not None
                                     and abs(r["cells"]["000"]["eps"]) <= 2 * r["u"])  # fmt: skip
        cr["wsclean"] = {k: [r["wsclean"][k] for r in rows] for k in rows[0]["wsclean"]}
        if "A" in cr:
            rem = cr["A"]["111"]
            for arm, t in tw.items():
                e = {k: [abs(x["cells"][k]["eps"]) for x in t["rows"] if x["class"] == cls
                         and x["cells"][k]["eps"] is not None] for k in ("00", "01", "10", "11")}  # fmt: skip
                ai = {k: float(np.mean(v)) if v else None for k, v in e.items()}
                cr.setdefault("twins", {})[arm] = {"A_inj": ai, "n": len(e["11"]),
                    "eps_11": [x["cells"]["11"]["eps"] for x in t["rows"] if x["class"] == cls],
                    "model_only_r1": [x["model_only_r1"] for x in t["rows"] if x["class"] == cls]}  # fmt: skip
            if rem <= 0.10:
                m = "not needed"
            elif "IP" in tw and cr["twins"]["IP"]["A_inj"]["11"] is not None:
                ai = cr["twins"]["IP"]["A_inj"]["11"]
                m = (
                    "can account for the remainder"
                    if ai >= 0.5 * rem
                    else "is not the remainder"
                    if ai <= 0.2 * rem
                    else "contributes"
                )
            else:
                m = "undecided (no twin reading)"
            cr["reading"]["M"] = m
        res["classes"][cls] = cr
    e = rec["source_level_ext"]
    aext = res["classes"]["ext"].get("A", {}).get("111")
    es = e["111"]["eps"]
    res["ext_source_level"] = {
        "eps": {k: v["eps"] for k, v in e.items()},
        "reading": ("redistribution inside the source" if abs(es) <= 0.15 and aext is not None and aext >= 0.30
                    else "flux deficit or excess of the whole source" if abs(es) > 0.15 else "neither clause"),
    }  # fmt: skip
    res["reference"] = [{k: r[k] for k in ("aperture", "id", "s_app", "maj", "min", "mid", "high", "ratio",
                                           "reading")} for r in rec["reference"]]  # fmt: skip
    c = rec["sample_C"]
    conf = {}
    for split, against in (("compact", "faint"), ("ext", "ext")):
        rows = [s for s in c if s["compact"] == (split == "compact")]
        if len(rows) < 5:
            conf[split] = {"n": len(rows), "reading": "not read (fewer than 5)"}
            continue
        cr = class_read(rows)
        cr["n_all"] = len(rows)
        if "reading" in cr:
            a_read = res["classes"][against].get("reading", {})
            norm = lambda x: "null" if x == "excluded" else x
            cr["confirms"] = {k: ("confirmed" if norm(cr["reading"][k]) == norm(a_read.get(k, "")) else "A only")
                              for k in "SRE"}  # fmt: skip
        conf[split] = cr
    res["sample_C"] = conf
    write_json(out / "score.json", res)
    print(json.dumps({k: {"reading": v.get("reading"), "A": v.get("A")} for k, v in res["classes"].items()},
                     indent=1))  # fmt: skip
    print(json.dumps(res["ext_source_level"], indent=1))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    {"cells": cells, "draw": draw, "twins": twins, "score": score}[argv[0]](*argv[1:])


if __name__ == "__main__":
    main()
