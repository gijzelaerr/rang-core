# SPDX-License-Identifier: MIT
"""Which cause makes DD16's aperture scatter against RACS (#66,
research/dd-flux-racs.md, frozen before this script).

    python tools/oracles/dd_flux_racs/ddflux.py arms OUT       # gate G, zero-solve arms, sample B
    python tools/oracles/dd_flux_racs/ddflux.py truth OUT ARM  # ARM in TP TF TR
    python tools/oracles/dd_flux_racs/ddflux.py score OUT      # section 6

No MS is read and no gain is solved. Every input root is read only.
"""

import importlib.util
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage, signal

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
R16 = Path("D:/rang/outputs/20261129-dd16")
R11 = Path("D:/rang/outputs/dd11-20261126")
REAL = Path("D:/rang/outputs/dd7-20261125/real")
CAL3 = Path("D:/rang/outputs/20261103-gemclean-heldout/real/run")
CATDIR = REPO / "research" / "results" / "dd4-eso137" / "catalogue"
T_INT = math.log(1043.15 / 887.5) / math.log(1367.5 / 887.5)
AP = 16
RADII = (8, 12, 16, 20, 24)
NCYC = 12


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dd16 = _load("dd16", HERE.parent / "dd16" / "dd16.py")
dd14, dd11, dd4, dd3, dd2 = dd16.dd14, dd16.dd11, dd16.dd4, dd16.dd3, dd16.dd2
cat4 = _load("catalogue4", HERE.parent / "dd4" / "catalogue.py")
NX, NY = dd4.NX, dd4.NY


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=1), encoding="utf-8")


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# -- catalogue (section 3) -------------------------------------------------------------


def pixel(ra_deg, dec_deg):
    l, m = cat4.lm(math.radians(ra_deg), math.radians(dec_deg))
    return (
        m / dd2.DELTA + NY / 2,
        NX / 2 - l / dd2.DELTA,
        math.degrees(math.hypot(l, m)),
    )


def catalogue():
    """RACS-low Gaussians (DD4's flux, with shapes) and RACS-mid Gaussians."""
    low = cat4.tables(CATDIR / "racs-low.tsv")
    mid = cat4.tables(CATDIR / "racs-mid.tsv")
    rows = {
        r["GID"]: r for t in low if t.endswith(("gausscut", "gaussreg")) for r in low[t]
    }
    lows = []
    for c in cat4.components(CATDIR):
        r = rows[c["id"]]
        y, x, rho = pixel(c["ra_deg"], c["dec_deg"])
        lows.append({**c, "y": y, "x": x, "rho": rho, "src": r["ID"], "mult": r["Mult"],
                     "maj": num(r["amaj0"]), "min": num(r["bmin0"]), "pa": num(r["PA0"]),
                     "err": (num(r["s_Fgauss"]) or 0.0) / 1e3})  # fmt: skip
    mids = []
    for t in mid:
        if not t.endswith("gcompsm"):
            continue
        for r in mid[t]:
            s = num(r["Ftot"])
            if not (s and s > 0):
                continue
            y, x, rho = pixel(float(r["RAJ2000"]), float(r["DEJ2000"]))
            mids.append({"y": y, "x": x, "rho": rho, "s1367": s / 1e3, "scode": r["SCode"],
                         "maj": num(r["DCMaj"]), "min": num(r["DCMin"]), "pa": num(r["DCPA"]),
                         "fscale": num(r["e_FluxScale"])})  # fmt: skip
    return lows, mids


def inside(c):
    return 0 <= round(c["y"]) < NY and 0 <= round(c["x"]) < NX


def render(comps, flux):
    """Section 3's rendering: normalised elliptical Gaussians on the 3 arcsec grid."""
    img = np.zeros((NY, NX))
    fw = 2 * math.sqrt(2 * math.log(2)) * 3.0  # arcsec FWHM -> sigma in pixels
    for c, s in zip(comps, flux, strict=True):
        if not inside(c) or s == 0:
            continue
        if not c["maj"]:
            img[round(c["y"]), round(c["x"])] += s
            continue
        sa, sb = max(c["maj"] / fw, 0.5), max((c["min"] or 0.0) / fw, 0.5)
        pa = math.radians(c["pa"] or 0.0)
        h = math.ceil(5 * sa) + 2
        y0, x0 = round(c["y"]), round(c["x"])
        yy, xx = np.mgrid[y0 - h : y0 + h + 1, x0 - h : x0 + h + 1]
        dx, dy = xx - c["x"], yy - c["y"]
        u = -dx * math.sin(pa) + dy * math.cos(
            pa
        )  # along the major axis, east of north
        v = dx * math.cos(pa) + dy * math.sin(pa)
        g = np.exp(-0.5 * ((u / sa) ** 2 + (v / sb) ** 2))
        g *= s / g.sum()
        ok = (yy >= 0) & (yy < NY) & (xx >= 0) & (xx < NX)
        img[yy[ok], xx[ok]] += g[ok]
    return img


def katbeam(rho, freq_mhz=1043.15):
    import katbeam as kb

    b = kb.JimBeam("MKAT-AA-L-JIM-2020")
    th = np.linspace(0, 2 * np.pi, 72, endpoint=False)
    x, y = rho * np.cos(th), rho * np.sin(th)
    return float(np.mean(0.5 * (b.HH(x, y, freq_mhz) ** 2 + b.VV(x, y, freq_mhz) ** 2)))


# -- images ----------------------------------------------------------------------------


def psf_conv(img, psf):
    full = signal.fftconvolve(img, psf, mode="full")
    return full[NY : 2 * NY, NX : 2 * NX]


def cal3(name):
    from astropy.io import fits

    a = np.squeeze(fits.getdata(CAL3 / f"{name}.fits")).astype(float)
    off = (a.shape[0] - NY) // 2  # 4096 and 2880 share CRVAL; centre pixels 2048, 1440
    return a[off : off + NY, off : off + NX]


def ap(img, a, r=AP):
    return dd14.ap_sum(img, a["y"], a["x"], r)


def in_disc(c, a, r=AP):
    """DD16's rule: the component's nearest pixel lies in the disc."""
    return (round(c["y"]) - a["y"]) ** 2 + (round(c["x"]) - a["x"]) ** 2 <= r * r


def ring(img, a, r0, r1):
    yy, xx = np.ogrid[:NY, :NX]
    d = np.hypot(yy - a["y"], xx - a["x"])
    return img[(d >= r0) & (d <= r1)]


def pts(comps, flux, aps, r=AP):
    return np.array(
        [
            sum(s for c, s in zip(comps, flux, strict=True) if in_disc(c, a, r))
            for a in aps
        ]
    )


def mad(v):
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def sample_b(lows, mids, idx, interior, taken):
    """Section 4 B, the blind compact sample."""
    asec = 3.0
    d = dd14.disc(AP)
    ok_in = {
        f: ndimage.binary_erosion(interior & (idx == f), structure=d) for f in range(4)
    }
    out = []
    for c in lows:
        if (
            not inside(c)
            or c["mult"] != "S"
            or c["s_app"] < 0.005
            or not 0.15 <= c["rho"] <= 0.8
        ):
            continue
        if c["maj"] and c["maj"] > 15:
            continue
        near = [
            m for m in mids if math.hypot(m["y"] - c["y"], m["x"] - c["x"]) * asec <= 10
        ]
        near.sort(key=lambda m: math.hypot(m["y"] - c["y"], m["x"] - c["x"]))
        if not near or near[0]["scode"] != "S":
            continue
        if any(
            o is not c and math.hypot(o["y"] - c["y"], o["x"] - c["x"]) * asec <= 90
            for o in lows
        ):
            continue
        y, x = round(c["y"]), round(c["x"])
        f = int(idx[y, x])
        if not ok_in[f][y, x]:
            continue
        if any((y - a["y"]) ** 2 + (x - a["x"]) ** 2 < 33 * 33 for a in taken):
            continue
        out.append({"id": c["id"], "y": y, "x": x, "facet": f, "cat": c["s_app"], "rho": c["rho"],
                    "alpha": c["alpha"], "err": c["err"] / c["s888"]})  # fmt: skip
    return out


def arms(out):
    out = Path(out)
    t0 = time.perf_counter()
    _, idx, interior = dd14.geometry()
    aps4 = dd16.catalogue_apertures()
    flat = [{**a, "facet": f} for f in (1, 2, 3) for a in aps4[f]]
    use = [a for a in flat if not a["pin"]]
    m12 = np.load(dd16.model_path(R16, "M12"))
    m6 = np.load(R11 / "loop" / "R-Q6" / "cycle-5" / "next_model.npy")
    res = np.load(R16 / "points" / "M12" / "R" / "residual.npy").astype(float)
    psf = np.load(R16 / "psf" / "real-H.npy")
    omega = dd14.ap_sum(psf, NY, NX)
    # gate G
    ref = json.loads((R16 / "score-M12.json").read_text())["arms"]["R"]["flux"][
        "per_aperture"
    ]
    flux = dd16.aperture_flux(aps4, m12, res, omega)["per_aperture"]
    worst = max(abs(p[k] - q[k]) for f in ref for p, q in zip(ref[f], flux[f], strict=True)
                for k in ("cat", "model", "restored"))  # fmt: skip
    rec = {"note": "research/dd-flux-racs.md", "omega": omega,
           "gateG": {"max_abs_diff_jy": worst, "pass": worst <= 1e-9}}  # fmt: skip
    write_json(out / "gate.json", rec)
    if worst > 1e-9:
        raise SystemExit(f"gate G fails: {worst}")

    lows, mids = catalogue()
    fs = float(np.median([m["fscale"] for m in mids if m["fscale"] is not None]))
    big = [c for c in lows if c["s_app"] >= 0.005 and inside(c)]
    alls = [c for c in lows if inside(c)]
    midi = [m for m in mids if inside(m)]
    app = [c["s_app"] for c in big]
    cat0 = np.array([a["cat"] for a in use])
    omega_b = 2 * math.pi * dd4.restoring_beam(psf) ** 2
    ndisc = int(dd14.disc(AP).sum())
    mod = np.array([ap(m12, a) for a in use])
    sr = np.array([ap(res, a) for a in use])
    f0 = mod + sr / omega
    err2 = pts(big, [(c["err"] * c["s_app"] / c["s888"]) ** 2 for c in big], use)
    sig = np.array([mad(ring(res, a, 20, 40)) for a in use])
    u = np.sqrt(err2 / cat0**2 + fs**2 + (sig * math.sqrt(ndisc / omega_b) / cat0) ** 2)

    eps = {"base": f0 / cat0 - 1}
    # 1 spectrum
    r07 = (1043.15 / 887.5) ** -0.7
    beam4 = [c["s_app"] / c["s1043"] for c in big]
    eps["1a"] = (
        f0
        / pts(big, [c["s888"] * r07 * b for c, b in zip(big, beam4, strict=True)], use)
        - 1
    )
    bm = [cat4.beam(m["rho"]) for m in midi]
    d1 = pts(
        midi,
        [
            m["s1367"] * (1043.15 / 1367.5) ** -0.7 * b
            for m, b in zip(midi, bm, strict=True)
        ],
        use,
    )
    eps["1b"] = np.where(d1 > 0, f0 / np.where(d1 > 0, d1, 1) - 1, np.nan)
    lo = pts(big, [c["s888"] * b for c, b in zip(big, beam4, strict=True)], use)
    hi = pts(midi, [m["s1367"] * b for m, b in zip(midi, bm, strict=True)], use)
    ok = (lo > 0) & (hi > 0)
    ref1c = np.where(
        ok, np.where(ok, lo, 1) ** (1 - T_INT) * np.where(ok, hi, 1) ** T_INT, cat0
    )
    eps["1c"] = f0 / ref1c - 1
    aal = np.where(
        ok,
        np.log(np.where(ok, hi, 1) / np.where(ok, lo, 1)) / math.log(1367.5 / 887.5),
        np.nan,
    )
    # 2 resolution and uv coverage
    g25 = 25.0 / 3.0 / (2 * math.sqrt(2 * math.log(2)))
    ref_all = render(alls, [c["s_app"] for c in alls])
    rg, mg = ndimage.gaussian_filter(ref_all, g25), ndimage.gaussian_filter(m12, g25)
    eps["2a"] = (np.array([ap(mg, a) for a in use]) + sr / omega) / np.array(
        [ap(rg, a) for a in use]
    ) - 1
    diff = np.where(idx > 0, m12 - ref_all, 0.0)  # d0 is M12 on both sides
    dres = psf_conv(diff, psf) + res
    eps["2b"] = np.array([ap(dres, a) for a in use]) / omega / cat0
    # 3 minor cycle and residual
    back = np.array([float(ring(res, a, 20, 32).mean()) for a in use])
    sc = (sr - back * ndisc) / omega
    eps["3a"], eps["3b"], eps["3c"] = (
        mod / cat0 - 1,
        (mod + sr / omega_b) / cat0 - 1,
        (mod + sc) / cat0 - 1,
    )
    extra = {}
    for tag, mt, name in (("3d", "3f", "cal3-003-plain"), ("3e", "3g", "cal3-003-gem")):
        mi, ri, pi = (
            cal3(f"{name}-model"),
            cal3(f"{name}-residual"),
            cal3(f"{name}-psf"),
        )
        om = dd14.ap_sum(pi, NY // 2, NX // 2)
        mm = np.array([ap(mi, a) for a in use])
        ff = mm + np.array([ap(ri, a) for a in use]) / om
        eps[tag], eps[mt] = ff / cat0 - 1, mm / cat0 - 1
        extra[name] = {"omega": om, "psf_peak": float(pi.max()), "flux": ff.tolist(), "model": mm.tolist(),
                       "pins_model": [ap(mi, a) for a in flat if a["pin"]], "_img": (mi, ri, om)}  # fmt: skip
    # 4 beam
    kat = {id(c): katbeam(c["rho"]) for c in alls + midi}
    eps["4"] = f0 / pts(big, [c["s1043"] * kat[id(c)] for c in big], use) - 1
    # 5 aperture definition
    r5a = render(big, app)
    eps["5a"] = f0 / np.array([ap(r5a, a) for a in use]) - 1
    eps["5b"] = f0 / np.array([ap(ref_all, a) for a in use]) - 1
    lowr = render(alls, [c["s888"] for c in alls])
    midr = render(midi, [m["s1367"] for m in midi])
    up = (1367.5 / 887.5) ** -0.7
    sc5 = lambda A: np.array(
        [ap(midr, a) / max(ap(lowr, a) * up, 1e-12) - 1 for a in A]
    )
    eps5c = sc5(use)
    # all together (frozen choice): rendered, all components, 1c per disc, katbeam, 3c
    la = render(alls, [c["s888"] * kat[id(c)] for c in alls])
    ma = render(midi, [m["s1367"] * kat[id(m)] for m in midi])
    lo2, hi2 = np.array([ap(la, a) for a in use]), np.array([ap(ma, a) for a in use])
    ok2 = (lo2 > 0) & (hi2 > 0)
    ref2 = np.where(
        ok2,
        np.where(ok2, lo2, 1) ** (1 - T_INT) * np.where(ok2, hi2, 1) ** T_INT,
        lo2 * r07,
    )
    fall = mod + sc
    eps["all"] = fall / ref2 - 1
    # amendment A1 (post hoc): P1-P4
    ref_p1 = np.where(hi2 >= 0.05 * lo2, ref2, lo2 * r07)
    r5b = np.array([ap(ref_all, a) for a in use])
    wsm = np.array(extra["cal3-003-plain"]["model"])
    post = {
        "P1": fall / ref_p1 - 1,
        "P2": mod / r5b - 1,
        "P3": wsm / r5b - 1,
        "P4": wsm / ref_p1 - 1,
    }

    # reported diagnostics
    loop = {"M6": [ap(m6, a) for a in use]}
    for k in range(6, 12):
        p = R16 / "loop" / "R-K12" / f"cycle-{k}" / "next_model.npy"
        loop[f"cycle-{k}"] = [ap(np.load(p), a) for a in use]
    neg = np.minimum(m12, 0)
    diag = {"loop_model_flux": loop, "negative_model_flux": [ap(neg, a) for a in use],
            "radius": {str(r): {"model": [ap(m12, a, r) for a in use],
                                "omega": dd14.ap_sum(psf, NY, NX, r),
                                "res_sum": [ap(res, a, r) for a in use],
                                "cat_rendered": [ap(ref_all, a, r) for a in use]} for r in RADII},
            "aperture_alpha_1c": aal.tolist(), "background_mean_res": back.tolist(),
            "sigma_res": sig.tolist(), "omega_b": omega_b, "ndisc": ndisc, "flux_scale_err": fs,
            "components_in_disc": [[c["id"] for c in big if in_disc(c, a)] for a in use]}  # fmt: skip
    match = {}
    for c in lows:
        if c["matched"]:
            k = int(
                np.argmin(
                    [(m["y"] - c["y"]) ** 2 + (m["x"] - c["x"]) ** 2 for m in mids]
                )
            )
            match[k] = match.get(k, 0) + 1
    diag["matched_low"] = sum(match.values())
    diag["mid_shared_by_several_low"] = sum(1 for v in match.values() if v > 1)

    # sample B (blind)
    b = sample_b(lows, mids, idx, interior, flat)
    cb = np.array([a["cat"] for a in b])
    mb, rb = np.array([ap(m12, a) for a in b]), np.array([ap(res, a) for a in b])
    bb = np.array([float(ring(res, a, 20, 32).mean()) for a in b])
    best = {"base": (mb + rb / omega) / cb - 1, "3c": (mb + (rb - bb * ndisc) / omega) / cb - 1,
            "3a": mb / cb - 1}  # fmt: skip
    for tag, name in (("3d", "cal3-003-plain"), ("3e", "cal3-003-gem")):
        mi, ri, om = extra[name].pop("_img")
        best[tag] = (
            np.array([ap(mi, a) for a in b]) + np.array([ap(ri, a) for a in b]) / om
        ) / cb - 1
    best["5c"] = sc5(b)
    # amendment A2 (post hoc): the two imagers' models alone
    best["3f"] = np.array([ap(cal3("cal3-003-plain-model"), a) for a in b]) / cb - 1
    best["3g"] = np.array([ap(cal3("cal3-003-gem-model"), a) for a in b]) / cb - 1
    for k, v in eps.items():
        assert len(v) == len(use), k
    rec.update(
        apertures=[{**a, "cat": float(a["cat"]), "u": float(x)} for a, x in zip(use, u, strict=True)],
        eps={k: np.asarray(v).tolist() for k, v in eps.items()}, eps5c=eps5c.tolist(),
        eps_posthoc={k: v.tolist() for k, v in post.items()}, p1_flux_ref=[fall.tolist(), ref_p1.tolist()],
        all_flux=fall.tolist(), all_ref=ref2.tolist(), images=extra, diag=diag, sample_b=b,
        eps_b={k: v.tolist() for k, v in best.items()}, seconds=time.perf_counter() - t0,
    )  # fmt: skip
    write_json(out / "arms.json", rec)


def truth(out, name):
    out = Path(out)
    t0 = time.perf_counter()
    _, idx, _ = dd14.geometry()
    ctx = dd11.masks_ctx(REAL)
    clean, search = dd16.masks(ctx)
    lows, _ = catalogue()
    alls = [c for c in lows if inside(c)]
    sky = np.where(idx > 0, render(alls, [c["s_app"] for c in alls]), 0.0)
    psf = np.load(R16 / "psf" / "real.npy")
    omega = dd14.ap_sum(psf, NY, NX)
    aps4 = dd16.catalogue_apertures()
    use = [{**a, "facet": f} for f in (1, 2, 3) for a in aps4[f] if not a["pin"]]
    extra = 0.0
    if name == "TR":
        extra = np.load(R16 / "points" / "M12" / "R" / "residual.npy").astype(float)
    if name == "TF":
        model, search = np.zeros((NY, NX)), clean
    else:
        model = np.where(idx > 0, np.load(REAL / "model0.npy"), 0.0)
    hist = []
    for k in range(NCYC + 1):
        r = psf_conv(sky - model, psf) + extra
        f = [ap(model, a) + ap(r, a) / omega for a in use]
        hist.append({"cycle": k, "flux": f, "model": [ap(model, a) for a in use]})
        if k == NCYC:
            break
        comps, _, info = dd11.hogbom_fast(r, psf, clean, search)
        model = dd3.add_components(model, comps)
        hist[-1]["hogbom"] = info
        print(name, k, info, round(time.perf_counter() - t0), flush=True)
    t = np.array([ap(sky, a) for a in use])
    write_json(out / f"truth-{name}.json", {
        "arm": name, "omega": omega, "apertures": use, "truth": t.tolist(),
        "eps": (np.array(hist[-1]["flux"]) / t - 1).tolist(),
        "eps_model": (np.array(hist[-1]["model"]) / t - 1).tolist(),
        "history": hist, "seconds": time.perf_counter() - t0})  # fmt: skip


def reading(v):
    if v >= 0.5:
        return "accounts for the scatter"
    if v >= 0.2:
        return "contributes"
    return "null" if v > -0.2 else "makes it worse"


def score(out):
    out = Path(out)
    rec = json.loads((out / "arms.json").read_text())
    sel = np.array([a["facet"] in (1, 2) for a in rec["apertures"]])
    u = np.array([a["u"] for a in rec["apertures"]])[sel]
    e0 = np.array(rec["eps"]["base"])[sel]
    lim = np.maximum(0.10, 2 * u)
    a0 = float(np.abs(e0).mean())
    res = {"A0": a0, "eps0": e0.tolist(), "u": u.tolist(), "within_noise": int((np.abs(e0) <= 2 * u).sum()),
           "arms": {}}  # fmt: skip
    for t, v in {**rec["eps"], **rec["eps_posthoc"]}.items():
        e = np.array(v, float)[sel]
        if t == "base" or np.isnan(e).any():
            res["arms"][t] = {
                "eps": e.tolist(),
                "reading": "baseline" if t == "base" else "not readable",
            }
            continue
        vt = 1 - np.abs(e).mean() / a0
        loo = [
            1 - np.abs(np.delete(e, k)).mean() / np.abs(np.delete(e0, k)).mean()
            for k in range(len(e))
        ]
        cls = reading(vt)
        flip = [k for k, x in enumerate(loo) if reading(x) != cls]
        if np.abs(e - e0).max() < 0.05:
            cls = "excluded"
        elif flip:
            cls += f"; undecided, apertures {flip} decide"
        res["arms"][t] = {"eps": e.tolist(), "A": float(np.abs(e).mean()), "v": float(vt), "loo": loo, "reading": cls,
                          "explains": int(((np.abs(e0) > lim) & (np.abs(e) <= lim)).sum())}  # fmt: skip
    w = np.array(rec["eps"]["3d"])[sel]
    res["wsclean_agrees_within_0.10"] = int((np.abs(w - e0) <= 0.10).sum())
    c5 = np.array(rec["eps5c"])[sel]
    res["5c"] = {"eps": c5.tolist(), "median": float(np.median(c5)), "mad": mad(c5)}
    for name in ("TP", "TF", "TR"):
        p = out / f"truth-{name}.json"
        if p.exists():
            r = json.loads(p.read_text())
            e = np.array(r["eps"])[sel]
            res[name] = {"eps": e.tolist(), "mean_abs": float(np.abs(e).mean()),
                         "ratio_to_A0": float(np.abs(e).mean() / a0)}  # fmt: skip
    res["B"] = {k: {"n": len(v), "median": float(np.median(v)), "mad": mad(np.array(v))}
                for k, v in rec["eps_b"].items() if v}  # fmt: skip
    fa, ra = np.array(rec["all_flux"]), np.array(rec["all_ref"])
    fc = np.array([a["facet"] for a in rec["apertures"]])
    ef = {f"d{f}": float(fa[fc == f].sum() / ra[fc == f].sum() - 1) for f in (1, 2, 3)}
    ea = np.array(rec["eps"]["all"])[sel]
    b = res["B"].get("3c", {"n": 0, "median": 9.0, "mad": 9.0})
    good_b = b["n"] >= 8 and abs(b["median"]) <= 0.10 and b["mad"] <= 0.15
    claim = (abs(ef["d1"]) <= 0.10 and abs(ef["d2"]) <= 0.10 and bool((np.abs(ea) <= np.maximum(0.20, 2 * u)).all())
             and bool((u <= 0.15).all()) and good_b)  # fmt: skip
    res["all_together"] = {
        "eps_facet": ef,
        "B_compact_scale_good": good_b,
        "claim": claim,
    }
    write_json(out / "score.json", res)
    print(json.dumps(res, indent=1))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    {"arms": arms, "truth": truth, "score": score}[argv[0]](*argv[1:])


if __name__ == "__main__":
    main()
