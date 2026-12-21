# SPDX-License-Identifier: MIT
"""DD16: the facet DD solve on the real ESO137 subset against QuartiCal 0.2.7
and WSClean 3.7 (research/dd16-real.md, frozen at 7f70c567).

    python tools/oracles/dd16/dd16.py setup ROOT            # reuse, H, G0 (PSFs), G1 (loop)
    python tools/oracles/dd16/dd16.py wslsetup ROOT         # MS copies on WSL ext4, G2 (flags)
    python tools/oracles/dd16/dd16.py gates ROOT            # G3 (predict), G4 (imaging), G5
    python tools/oracles/dd16/dd16.py arm ROOT P ARM        # P in M6 M12; ARM in R Rj DI Rx
    python tools/oracles/dd16/dd16.py opredict ROOT P       # O step 1: WSClean facet predicts
    python tools/oracles/dd16/dd16.py oqc ROOT P [ITERS]    # O step 2: QuartiCal (500; 2000 = O2000)
    python tools/oracles/dd16/dd16.py oimage ROOT P NAME    # NAME in O O2000 RW: WSClean residual
    python tools/oracles/dd16/dd16.py loop ROOT             # R-K12 cycles 6-11
    python tools/oracles/dd16/dd16.py score ROOT P          # sections 6 and 7
    python tools/oracles/dd16/dd16.py cleanwsl ROOT         # delete the WSL copies

DD7's, DD11's and DD13's roots are read only.
"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
ROOT0 = Path("D:/rang/outputs/20261129-dd16")
SCRATCH = "/home/gijsm/rang-scratch/20261129-dd16"  # WSL ext4 (section 9)
SEED_H, N_GOOD, N_H = 1601, 1685, 168  # section 3
N = 12
TOL, CAT_TOL, ORACLE_CONV = 0.05, 0.10, 0.90  # section 7
DI_HELPS, DI_WORSE = 0.90, 1.05


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dd15 = _load("dd15", HERE.parent / "dd15" / "dd15.py")
dd14 = dd15.dd14
dd13, dd11, dd10 = dd15.dd13, dd15.dd11, dd15.dd10
dd4, dd3, dd2 = dd15.dd4, dd15.dd3, dd15.dd2
DD7_ROOT, DD11_ROOT, DD13_ROOT = dd15.DD7_ROOT, dd15.DD11_ROOT, dd15.DD13_ROOT
RQ6 = DD11_ROOT / "loop" / "R-Q6"
REAL = DD7_ROOT / "real"


def write_json(path, rec):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(rec, indent=1, default=float))


def _rd(p):
    return json.loads(Path(p).read_text())


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def log_time(root, what, seconds):
    with open(Path(root) / "times.log", "a") as f:
        f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {what} {seconds:.1f}\n")


def model_path(root, point):
    if point == "M6":
        return RQ6 / "cycle-5" / "next_model.npy"
    if point == "M12":
        return Path(root) / "loop" / "R-K12" / "cycle-11" / "next_model.npy"
    raise SystemExit(f"unknown point {point}")


# -- held-out baselines and contexts (section 3) -----------------------------------------


def heldout_pairs(a1, a2, bad_rows):
    """Section 3's H: 168 of the 1,685 non-bad antenna pairs, seed 1601."""
    pairs = np.unique(np.stack([a1, a2], 1), axis=0)
    badp = np.unique(np.stack([a1[bad_rows], a2[bad_rows]], 1), axis=0)
    bset = {tuple(p) for p in badp.tolist()}
    good = np.array([p for p in pairs.tolist() if tuple(p) not in bset])
    if len(good) != N_GOOD:
        raise SystemExit(f"setup: {len(good)} non-bad pairs, not {N_GOOD}")
    pick = np.random.default_rng(SEED_H).choice(N_GOOD, N_H, replace=False)
    return good[np.sort(pick)]


def rows_of(a1, a2, pairs):
    key = a1.astype(np.int64) * 1000 + a2
    return np.isin(key, pairs[:, 0].astype(np.int64) * 1000 + pairs[:, 1])


def contexts(root):
    """(ctx with the 145 flagged, ctxH with the 145 and H flagged, H rows)."""
    ctx = dd10.base_ctx(root, "real")
    c = ctx["c"]
    bad = dd10.dd7.baseline_mask(c["ANTENNA1"], c["ANTENNA2"], dd10.dd7.bad_pairs())
    pairs = heldout_pairs(c["ANTENNA1"], c["ANTENNA2"], bad)
    h = rows_of(c["ANTENNA1"], c["ANTENNA2"], pairs)
    ch = dict(c)
    ch["FLAG"] = c["FLAG"].copy()
    ch["FLAG"][h] = True
    ch["w_I"] = np.where(h[:, None], 0.0, c["w_I"])
    return ctx, dict(ctx, c=ch), h, pairs


def masks(ctx):
    return ctx["interior"] & (ctx["idx"] > 0), ctx["search"] & (ctx["idx"] > 0)


# -- setup: reuse, H, G0, G1 -------------------------------------------------------------


def setup(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    reuse = {
        str(p): sha_file(p)
        for p in (
            RQ6 / "cycle-4" / "next_model.npy",
            RQ6 / "cycle-5" / "gains.npz",
            RQ6 / "cycle-5" / "next_model.npy",
            RQ6 / "cycle-5" / "info.json",
            RQ6 / "cycle-6" / "gains.npz",
            RQ6 / "cycle-6" / "info.json",
            DD13_ROOT / "psf" / "real.json",
            DD7_ROOT / "models" / "RM.npy",
            REAL / "facets.reg",
            REAL / "header.json",
            REAL / "setup.json",
            dd14.CATSEL,
        )
    }
    reuse["subms"] = str(REAL / "sub.ms")
    write_json(root / "reuse.json", reuse)
    dd10.psf(root, "real")  # G0's loop PSF first: it loads its own context
    ctx, ctxh, h, pairs = contexts(root)
    write_json(root / "heldout.json", {"seed": SEED_H, "pairs": pairs.tolist(),
                                       "rows": int(h.sum()), "rule": "section 3"})  # fmt: skip
    # G0: the loop PSF (145 flagged) and the PSF for Omega (145 + H)
    from snel import core_wgridder

    peak = _rd(root / "psf" / "real.json")["peak"]
    ref = _rd(DD13_ROOT / "psf" / "real.json")["peak"]
    c = ctxh["c"]
    psf_h = core_wgridder.fits_image(
        c["UVW"], c["freq"], np.ones(c["w_I"].shape, complex), c["w_I"], 2 * dd4.NX, 2 * dd4.NY,
        dd2.SCALE_ARCSEC, epsilon=dd4.EPS,
    )["psf"]  # fmt: skip
    np.save(root / "psf" / "real-H.npy", psf_h)
    g0 = {"peak": peak, "dd13_peak": ref, "pass": abs(peak - ref) <= 1e-9 * abs(ref),
          "omega": dd14.ap_sum(psf_h, dd4.NY, dd4.NX), "peak_H": float(psf_h.max())}  # fmt: skip
    write_json(root / "gate" / "G0.json", g0)
    # G1: R-Q6's M6 from its M5 and cycle-5 gains under dd_facets' rule Q
    from snel import dd_facets

    psf = np.load(root / "psf" / "real.npy")
    clean, search = masks(ctx)
    m5 = np.load(RQ6 / "cycle-4" / "next_model.npy")
    z = np.load(RQ6 / "cycle-5" / "gains.npz")
    models = dd4.facet_models(ctx, m5)
    ig, _ = dd_facets.pinned_image_gains(z["gains"], z["flags"], 5)
    resid = dd10.residual_image(ctx, models, ig, ctx["c"]["w_I"])
    del models
    comps, _, hinfo = dd11.hogbom_fast(resid, psf, clean, search)
    m6 = dd3.add_components(m5, comps)
    ref6 = np.load(RQ6 / "cycle-5" / "next_model.npy")
    g1 = {"bitwise": bool(np.array_equal(m6, ref6)), "components": len(comps),
          "max_abs_diff": float(np.abs(m6 - ref6).max()), "hogbom": hinfo}  # fmt: skip
    g1["pass"] = g1["bitwise"]
    write_json(root / "gate" / "G1.json", g1)
    log_time(root, "setup", time.perf_counter() - t0)
    print(json.dumps({"G0": g0, "G1": g1}, default=float))
    if not (g0["pass"] and g1["pass"]):
        raise SystemExit("setup: G0 or G1 failed")


# -- WSL ----------------------------------------------------------------------------------


def run_wsl(script, *args):
    env = dict(os.environ)
    if "DD4_J" in env:
        env["WSLENV"] = ":".join(x for x in (env.get("WSLENV"), "DD4_J/u") if x)
    cmd = [
        "wsl",
        "-d",
        "Ubuntu",
        "--",
        "bash",
        dd3.to_wsl(HERE / script),
        *map(str, args),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, check=False, env=env)
    if r.returncode != 0:
        raise RuntimeError(f"{script} failed: {r.stdout[-3000:]} {r.stderr[-3000:]}")
    return r.stdout


def wslsetup(root):
    root = Path(root)
    t0 = time.perf_counter()
    _, ctxh, _, _ = contexts(root)
    (root / "wsl").mkdir(exist_ok=True)
    fnpy = root / "wsl" / "flags.npy"
    np.save(fnpy, np.ascontiguousarray(ctxh["c"]["FLAG"][..., [0, 3]]))
    out = run_wsl("step16_setup.sh", dd3.to_wsl(REAL / "sub.ms"), SCRATCH, 4,
                  dd3.to_wsl(fnpy), dd3.to_wsl(root / "gate" / "G2.json"))  # fmt: skip
    print(out[-2000:])
    fnpy.unlink()
    log_time(root, "wslsetup", time.perf_counter() - t0)
    if not _rd(root / "gate" / "G2.json")["pass"]:
        raise SystemExit("G2 failed")


def write_models(d, model, ctx):
    hdr = _rd(REAL / "header.json")
    d.mkdir(parents=True, exist_ok=True)
    for f in range(4):
        dd3.write_fits(
            d / f"facet{f}-model.fits", np.where(ctx["idx"] == f, model, 0.0), hdr
        )
    dd3.write_fits(d / "full-model.fits", model, hdr)


def write_h5(path, gains, ctx):
    c = ctx["c"]
    Path(path).unlink(missing_ok=True)  # a resumed step rewrites its h5
    return dd2.write_h5(path, gains, None, c, ctx["centres_t"], ctx["centres"])


# -- measures (section 6) -----------------------------------------------------------------


def mad(v):
    return float(1.4826 * np.median(np.abs(v - np.median(v))))


def annulus(ctx, f):
    y, x = ctx["st"]["pins"][f - 1]
    yy, xx = np.ogrid[: dd4.NY, : dd4.NX]
    r = np.hypot(yy - y, xx - x)
    return (r >= dd4.ANNULUS[0]) & (r <= dd4.ANNULUS[1]) & ctx["interior"]


def offaxis_rms(ctx, res):
    return [mad(res[annulus(ctx, f)]) for f in (1, 2, 3)]


def field(ctx, res, model, psf):
    from scipy.ndimage import gaussian_filter

    far = np.ones(res.shape, bool)
    e = dd4.FIELD_EXCLUDE_PX
    for y, x in zip(*np.nonzero(model >= dd4.FIELD_MIN_JY), strict=True):
        far[max(y - e, 0) : y + e + 1, max(x - e, 0) : x + e + 1] = False
    rms = mad(res[far & ctx["interior"]])
    sigma = dd4.restoring_beam(psf)
    restored = gaussian_filter(model, sigma) * (2 * np.pi * sigma * sigma) + res
    return {"field_rms": rms, "peak": float(restored.max()),
            "dynamic_range": float(restored.max() / rms)}  # fmt: skip


def catalogue_apertures():
    st, idx, interior = dd14.geometry()
    sel = _rd(dd14.CATSEL)
    comps = []
    for cc in sel["model_components"]:
        x = round(dd4.NX / 2 - cc["l"] / dd2.DELTA)
        y = round(cc["m"] / dd2.DELTA + dd4.NY / 2)
        if 0 <= x < dd4.NX and 0 <= y < dd4.NY:
            comps.append({"id": cc["id"], "y": y, "x": x, "S": float(cc["s_app"])})
    return dd14.real_apertures(comps, idx, interior, st["pins"])


def aperture_flux(aps, model, res, omega):
    """m3 (restored, with residual) and m4 (model only), per facet, non-pin."""
    out = {"eps_restored": [], "eps_model": [], "per_aperture": {}}
    for f in (1, 2, 3):
        rows = []
        for a in aps[f]:
            fm = dd14.ap_sum(model, a["y"], a["x"])
            fr = dd14.ap_sum(res, a["y"], a["x"]) / omega
            rows.append({"y": a["y"], "x": a["x"], "pin": a["pin"], "cat": a["cat"],
                         "model": fm, "restored": fm + fr})  # fmt: skip
        out["per_aperture"][f"d{f}"] = rows
        np_ = [r for r in rows if not r["pin"]]
        cat = sum(r["cat"] for r in np_)
        out["eps_restored"].append(
            sum(r["restored"] for r in np_) / cat - 1 if np_ else None
        )
        out["eps_model"].append(sum(r["model"] for r in np_) / cat - 1 if np_ else None)
    return out


def heldout_score(ctx, h, models, gains):
    """m5: weighted mean |r|^2 per hand on H's cells unflagged in ctx (145 only)."""
    c, block = ctx["c"], ctx["block"]
    rows = np.nonzero(h)[0]
    a1, a2, b = c["ANTENNA1"][rows], c["ANTENNA2"][rows], block[rows]
    r = c["DATA"][rows].astype(np.complex128)
    for f in range(models.shape[2]):
        gp, gq = gains[b, 0, a1, f], gains[b, 0, a2, f]
        r[..., 0] -= gp[:, None, 0] * models[rows, :, f, 0] * np.conj(gq[:, None, 0])
        r[..., 3] -= gp[:, None, 1] * models[rows, :, f, 3] * np.conj(gq[:, None, 1])
    flag = (
        c["FLAG"][rows].astype(bool) | c["FLAG_ROW"][rows].astype(bool)[:, None, None]
    )
    w = c["WEIGHT_SPECTRUM"][rows].astype(np.float64)
    num = den = 0.0
    for k in (0, 3):
        wk = np.where(flag[..., k], 0.0, w[..., k])
        num += float((wk * np.abs(r[..., k]) ** 2).sum())
        den += float(wk.sum())
    return num / den


def solve_record(sol, sol2, ndir):
    g, f = np.asarray(sol.gains), np.asarray(sol.flags)
    rec = {"iterations": sol.iterations, "global_fraction": sol.converged_fraction,
           "flagged": [int((f[..., d] != 0).sum()) for d in range(ndir)]}  # fmt: skip
    if sol2 is not None:
        rec["perdir_converged"] = dd4.per_direction_converged(
            g, np.asarray(sol2.gains), f, np.asarray(sol2.flags)
        )
    return rec


def finish_arm(
    root, d, ctx, ctxh, h, models, gains, flags, info, img_ctx=None, img_models=None
):
    """Clip (section 4's scored gains), image with snelkat, save, m5."""
    from snel import dd_facets

    ig, bad = dd_facets.pinned_image_gains(gains, flags, 99)
    info["untrusted_share"] = [float(bad[..., k].mean()) for k in range(bad.shape[-1])]
    if gains.shape[3] == 4:
        info["d3_amp"] = dd10.dd9.amp_tail(gains[:, 0, :, 3], flags[:, 0, :, 3])
    np.savez_compressed(d / "gains.npz", gains=gains, flags=flags, clipped=ig)
    info["heldout"] = heldout_score(
        ctx, h, img_models if img_models is not None else models, ig
    )
    if img_ctx is not None:
        t1 = time.perf_counter()
        res = dd10.residual_image(img_ctx, img_models, ig, ctxh["c"]["w_I"])
        info["seconds_image"] = time.perf_counter() - t1
        np.save(d / "residual.npy", res.astype(np.float32))
    write_json(d / "info.json", info)
    print(json.dumps(info, default=float)[:2000], flush=True)


def arm(root, point, name):
    """The snelkat arms R, Rj, DI, Rx at a point (section 4)."""
    from snel import dd_facets

    root = Path(root)
    d = root / "points" / point / name
    if (d / "info.json").exists():
        print(f"{point} {name}: kept")
        return
    if name == "Rx" and point != "M12":
        raise SystemExit("Rx runs at M12 only")
    d.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    ctx, ctxh, h, _ = contexts(root)
    mp = model_path(root, point)
    model = np.load(mp)
    models = dd4.facet_models(ctx, model)
    info = {"arm": name, "point": point, "model": str(mp), "model_sha256": sha_file(mp),
            "seconds_predict": time.perf_counter() - t0}  # fmt: skip
    img_ctx, img_models = ctxh, models
    if name == "R":
        res = dd11.solve_cycle(ctxh, models, "gs", second=True)
        rec = solve_record(res["sol"], res["sol2"], 4)
        g, f = np.asarray(res["sol"].gains), np.asarray(res["sol"].flags)
    elif name == "Rj":
        res = dd10.solve(ctxh, models, "jacobi", second=True)
        rec = solve_record(res["sol"], res["sol2"], 4)
        g, f = np.asarray(res["sol"].gains), np.asarray(res["sol"].flags)
    elif name == "DI":
        m1 = models.sum(axis=2, keepdims=True)
        del models
        res = dd11.solve_cycle(ctxh, m1, "gs", second=True)
        rec = solve_record(res["sol"], res["sol2"], 1)
        g, f = np.asarray(res["sol"].gains), np.asarray(res["sol"].flags)
        img_ctx = dict(ctxh, ndir=1, idx=np.zeros_like(ctx["idx"]))
        img_models = models = m1
    elif name == "Rx":
        plan = dd_facets.LowBeamPlan(_bnom(), policy="exclude")
        m3 = plan.solve_models(models)
        res = dd11.solve_cycle(ctxh, m3, "gs", second=True)
        rec = solve_record(res["sol"], res["sol2"], 3)
        del m3
        g, f = plan.full_gains(
            np.asarray(res["sol"].gains), np.asarray(res["sol"].flags)
        )
        info["plan"] = plan.record()
    else:
        raise SystemExit(f"unknown arm {name}")
    info["solve"] = rec
    info["seconds_solve"] = res["seconds_solve"]
    info["seconds_second"] = res.get("seconds_second")
    del res
    if name != "DI":
        info["plan"] = info.get("plan") or dd_facets.LowBeamPlan(_bnom()).record()
    finish_arm(root, d, ctx, ctxh, h, models, g, f, info, img_ctx, img_models)
    info["seconds"] = time.perf_counter() - t0
    write_json(d / "info.json", info)
    log_time(
        root, f"arm {point} {name} (solve {info['seconds_solve']:.0f})", info["seconds"]
    )


def _bnom():
    """B_nom per direction (d0 1) from DD4's catalogue selection (section 2)."""
    from snel import dd_facets

    sel = _rd(dd14.CATSEL)
    rho = [dd["rho_deg"] for dd in sel["directions"][1:]]
    return np.concatenate([[1.0], dd_facets.mauch_power_beam(rho, 1043.15e6)])


# -- the oracle (section 4) ---------------------------------------------------------------


def opredict(root, point):
    root = Path(root)
    d = root / "points" / point / "O"
    t0 = time.perf_counter()
    ctx = dd10.base_ctx(root, "real")
    write_models(d, np.load(model_path(root, point)), ctx)
    run_wsl("step16_predict.sh", SCRATCH, dd3.to_wsl(d), 4, 0)
    write_json(d / "predict.json", {"model_sha256": sha_file(model_path(root, point)),
                                    "seconds": time.perf_counter() - t0})  # fmt: skip
    log_time(root, f"opredict {point}", time.perf_counter() - t0)


def oqc(root, point, iters=500):
    root = Path(root)
    name = "O" if int(iters) == 500 else f"O{int(iters)}"
    d = root / "points" / point / name
    d.mkdir(parents=True, exist_ok=True)
    pred = _rd(root / "points" / point / "O" / "predict.json")
    if pred["model_sha256"] != sha_file(model_path(root, point)):
        raise SystemExit("the WSL MODEL_D columns are not this point's")
    t0 = time.perf_counter()
    run_wsl("step16_qc.sh", SCRATCH, dd3.to_wsl(d), 4, int(iters))
    g, f, q = dd3.qc_gains(d / "gains")
    secs = time.perf_counter() - t0
    write_json(d / "qc.json", {**q, "iters": int(iters), "seconds": secs,
                               "time": (d / "qc-time.txt").read_text().strip()})  # fmt: skip
    np.savez_compressed(d / "qc-gains.npz", gains=g, flags=f)
    log_time(root, f"oqc {point} {name}", secs)


def oimage(root, point, name):
    """O, O2000 (QuartiCal's gains) or RW (R's gains) through WSClean's facet
    predict and residual image; m5 with snelkat's predict."""
    root = Path(root)
    from snel import dd_facets

    p = root / "points" / point
    d = p / name
    d.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    ctx, _ctxh, h, _ = contexts(root)
    model = np.load(model_path(root, point))
    if name == "RW":
        z = np.load(p / "R" / "gains.npz")
        g, f = z["gains"], z["flags"]
        info = {"arm": name, "point": point, "gains_from": str(p / "R" / "gains.npz")}
    else:
        z = np.load(d / "qc-gains.npz")
        g, f = np.asarray(z["gains"], np.complex128), z["flags"]
        info = {"arm": name, "point": point, "qc": _rd(d / "qc.json")}
    if g.shape[:2] != (int(ctx["block"].max()) + 1, 1) or g.shape[3] != 4:
        raise SystemExit(f"gain shape {g.shape}")
    ig, bad = dd_facets.pinned_image_gains(g, f, 99)
    info["untrusted_share"] = [float(bad[..., k].mean()) for k in range(4)]
    info["d3_amp"] = dd10.dd9.amp_tail(g[:, 0, :, 3], f[:, 0, :, 3])
    write_models(d, model, ctx)
    info["h5_roundtrip"] = write_h5(d / f"{name}.h5", ig, ctx)
    t1 = time.perf_counter()
    run_wsl(
        "step16_image.sh",
        SCRATCH,
        dd3.to_wsl(d),
        dd3.to_wsl(REAL / "facets.reg"),
        name,
        "resid",
    )
    info["seconds_wsclean"] = time.perf_counter() - t1
    res = dd2.read_fits(d / f"{name}-image-pb.fits")
    np.save(d / "residual.npy", np.asarray(res, np.float32))
    models = dd4.facet_models(ctx, model)
    info["heldout"] = heldout_score(ctx, h, models, ig)
    if name != "RW":
        np.savez_compressed(d / "gains.npz", gains=g, flags=f, clipped=ig)
    info["seconds"] = time.perf_counter() - t0
    write_json(d / "info.json", info)
    log_time(root, f"oimage {point} {name}", info["seconds"])
    for fits in d.glob("*model.fits"):
        fits.unlink()


# -- gates G3-G5 (section 5) -------------------------------------------------------------


def gates(root):
    from snel import dd_facets

    root = Path(root)
    t0 = time.perf_counter()
    ctx, ctxh, _h, _ = contexts(root)
    m6 = np.load(model_path(root, "M6"))
    models = dd4.facet_models(ctx, m6)
    # G3: WSClean's per-facet predicts against snelkat's
    d3_ = root / "gate" / "G3"
    write_models(d3_, m6, ctx)
    run_wsl("step16_predict.sh", SCRATCH, dd3.to_wsl(d3_), 4, 1)
    fl = (
        ctxh["c"]["FLAG"][..., [0, 3]]
        | ctxh["c"]["FLAG_ROW"].astype(bool)[:, None, None]
    )
    g3 = {"rel": []}
    for f in range(4):
        vw = np.load(d3_ / f"wsc-model-d{f}.npy")
        vr = models[:, :, f][..., [0, 3]]
        ok = ~fl
        num = float(np.sqrt((np.abs(vw - vr)[ok] ** 2).sum()))
        den = float(np.sqrt((np.abs(vr)[ok] ** 2).sum()))
        g3["rel"].append(num / den)
        (d3_ / f"wsc-model-d{f}.npy").unlink()
    for fits in d3_.glob("*.fits"):
        fits.unlink()
    g3["pass"] = all(r <= 1e-3 for r in g3["rel"])
    write_json(root / "gate" / "G3.json", g3)
    # G4: WSClean's facet image of DATA and its residual, R-Q6's cycle-6 gains
    z = np.load(RQ6 / "cycle-6" / "gains.npz")
    ig, _ = dd_facets.pinned_image_gains(z["gains"], z["flags"], 99)
    d4_ = root / "gate" / "G4"
    write_models(d4_, m6, ctx)
    ok5 = []
    for name, mode in (("G4a", "data"), ("G4b", "resid")):
        ok5.append(write_h5(d4_ / f"{name}.h5", ig, ctx))
        run_wsl(
            "step16_image.sh",
            SCRATCH,
            dd3.to_wsl(d4_),
            dd3.to_wsl(REAL / "facets.reg"),
            name,
            mode,
        )
    w = ctxh["c"]["w_I"]
    mine_a = dd10.facet_image(ctxh, ctxh["c"]["DATA"].astype(np.complex128), ig, w)
    theirs_a = dd2.read_fits(d4_ / "G4a-image-pb.fits")
    rel_a = float(
        np.abs(mine_a - theirs_a)[ctx["interior"]].max() / np.abs(theirs_a).max()
    )
    del mine_a
    mine_b = dd10.residual_image(ctxh, models, ig, w)
    theirs_b = dd2.read_fits(d4_ / "G4b-image-pb.fits")
    diff = theirs_b - mine_b
    ann = []
    for f in (1, 2, 3):
        a = annulus(ctx, f)
        ann.append({"rms_diff": mad(diff[a]), "rms_rang": mad(mine_b[a]),
                    "ratio": mad(diff[a]) / mad(mine_b[a])})  # fmt: skip
    g4 = {"a_rel_peak": rel_a, "a_pass": rel_a <= 1e-3, "b_annuli": ann,
          "b_pass": all(x["ratio"] <= 0.10 for x in ann)}  # fmt: skip
    g4["pass"] = g4["a_pass"]  # the residual clause is not blocking (section 5)
    np.save(d4_ / "G4b-rang.npy", mine_b.astype(np.float32))
    for fits in d4_.glob("*model.fits"):
        fits.unlink()
    write_json(root / "gate" / "G4.json", g4)
    g5 = {"roundtrip": ok5, "pass": all(ok5)}
    write_json(root / "gate" / "G5.json", g5)
    log_time(root, "gates G3-G5", time.perf_counter() - t0)
    print(json.dumps({"G3": g3, "G4": g4, "G5": g5}, default=float))
    if not (g3["pass"] and g4["pass"] and g5["pass"]):
        raise SystemExit("gates: G3, G4 (image) or G5 failed")


# -- the loop R-K12 (section 4) -----------------------------------------------------------


def loop(root):
    from snel import dd_facets

    root = Path(root)
    for g in ("G0", "G1"):
        if not _rd(root / "gate" / f"{g}.json")["pass"]:
            raise SystemExit(f"{g} not passed")
    ctx = dd10.base_ctx(root, "real")
    c = ctx["c"]
    psf = np.load(root / "psf" / "real.npy")
    clean, search = masks(ctx)
    model = np.load(RQ6 / "cycle-5" / "next_model.npy")
    out = root / "loop" / "R-K12"
    write_json(out / "prefix.json", {"cycles_0_5": str(RQ6), "cycle_6_solve": str(RQ6 / "cycle-6" / "gains.npz"),
                                     "M6_sha256": sha_file(RQ6 / "cycle-5" / "next_model.npy")})  # fmt: skip
    for cyc in range(6, N):
        d = out / f"cycle-{cyc}"
        if (d / "info.json").exists():
            model = np.load(d / "next_model.npy")
            print(f"R-K12 cycle {cyc}: kept", flush=True)
            continue
        d.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        models = dd4.facet_models(ctx, model)
        info = {
            "arm": "R-K12",
            "cycle": cyc,
            "seconds_predict": time.perf_counter() - t0,
        }
        if cyc == 6:
            z = np.load(RQ6 / "cycle-6" / "gains.npz")
            g, f = z["gains"], z["flags"]
            info["solve"] = _rd(RQ6 / "cycle-6" / "info.json")["solve"]
            info["solve_reused_from"] = str(RQ6 / "cycle-6" / "gains.npz")
        else:
            res = dd11.solve_cycle(ctx, models, "gs", second=False)
            g, f = np.asarray(res["sol"].gains), np.asarray(res["sol"].flags)
            info["solve"] = {"iterations": res["sol"].iterations,
                             "global_fraction": res["sol"].converged_fraction}  # fmt: skip
            info["seconds_solve"] = res["seconds_solve"]
            del res
        np.savez_compressed(d / "gains.npz", gains=g, flags=f)
        t1 = time.perf_counter()
        ig, bad = dd_facets.pinned_image_gains(g, f, cyc)
        info["untrusted_gain_share"] = [float(bad[..., k].mean()) for k in range(4)]
        resid = dd10.residual_image(ctx, models, ig, c["w_I"])
        del models
        info["seconds_image"] = time.perf_counter() - t1
        info["residual_sigma_d1_d3"] = dd10.mad_sigma(resid, clean)
        t2 = time.perf_counter()
        comps, _, hinfo = dd11.hogbom_fast(resid, psf, clean, search)
        info["hogbom"] = hinfo
        info["components_flux"] = float(sum(comps.values()))
        info["seconds_hogbom"] = time.perf_counter() - t2
        model = dd3.add_components(model, comps)
        np.save(d / "next_model.npy", model)
        np.save(d / "residual.npy", resid.astype(np.float32))
        del resid
        info["seconds"] = time.perf_counter() - t0
        write_json(d / "info.json", info)
        log_time(root, f"loop R-K12 cycle {cyc}", info["seconds"])
        print(
            f"R-K12 cycle {cyc}: {json.dumps(info, default=float)[:1200]}", flush=True
        )


# -- score and readings (sections 6 and 7) ----------------------------------------------


def pair_reading(a, b):
    """Section 7: A against B on rms_f, f = d1, d2."""
    rho = [a[k] / b[k] for k in (0, 1)]
    if all(0.95 <= r <= 1.05 for r in rho):
        lab = "parity"
    elif all(r <= 1.05 for r in rho) and any(r <= 0.95 for r in rho):
        lab = "better"
    elif all(r >= 0.95 for r in rho) and any(r >= 1.05 for r in rho):
        lab = "worse"
    else:
        lab = "mixed"
    return {"rho_d1_d2": rho, "reading": lab}


def di_reading(r, di):
    q = float(np.median([r[0] / di[0], r[1] / di[1]]))
    lab = "DD helps" if q <= DI_HELPS else ("DD worse" if q >= DI_WORSE else "null")
    return {"q": q, "reading": lab}


def outcome(rw_o, oracle_converged, setup_failed=False):
    if setup_failed:
        return "Setup"
    if not oracle_converged:
        return "Oracle does not converge"
    lab = rw_o["reading"]
    return {"worse": "Below the oracle", "parity": "At oracle level",
            "better": "At oracle level", "mixed": "Mixed"}[lab]  # fmt: skip


def score(root, point):
    root = Path(root)
    p = root / "points" / point
    ctx = dd10.base_ctx(root, "real")
    psf = np.load(root / "psf" / "real.npy")
    omega = _rd(root / "gate" / "G0.json")["omega"]
    model = np.load(model_path(root, point))
    aps = catalogue_apertures()
    rm = np.load(DD7_ROOT / "models" / "RM.npy")
    rm_check = aperture_flux(aps, rm, np.zeros_like(rm), omega)["eps_model"]
    rec = {"point": point, "note": "research/dd16-real.md sections 6-7", "arms": {},
           "omega": omega, "RM_code_check": rm_check, "low_beam": "d3 uncalibrated: B_nom 0.361 < 0.5"}  # fmt: skip
    oracle = "O"
    if (p / "O2000" / "info.json").exists():
        oracle = "O2000"
    for name in ("R", "Rj", "DI", "Rx", "O", "O2000", "RW"):
        f = p / name / "info.json"
        if not f.exists() or not (p / name / "residual.npy").exists():
            continue
        info = _rd(f)
        res = np.load(p / name / "residual.npy").astype(np.float64)
        a = {"rms": offaxis_rms(ctx, res), **field(ctx, res, model, psf),
             "flux": aperture_flux(aps, model, res, omega), "heldout": info.get("heldout"),
             "untrusted_share": info.get("untrusted_share"), "d3_amp": info.get("d3_amp"),
             "solve": info.get("solve"), "qc": info.get("qc")}  # fmt: skip
        rec["arms"][name] = a
    arms = rec["arms"]
    if "DI" in arms:
        for name, a in arms.items():
            if a.get("heldout") is not None and arms["DI"].get("heldout"):
                a["heldout_over_DI"] = a["heldout"] / arms["DI"]["heldout"]
    rd = {}
    if "RW" in arms and oracle in arms:
        rd["RW_vs_oracle"] = pair_reading(arms["RW"]["rms"], arms[oracle]["rms"])
    if "R" in arms and oracle in arms:
        rd["R_vs_oracle"] = pair_reading(arms["R"]["rms"], arms[oracle]["rms"])
    if "R" in arms and "RW" in arms:
        rd["R_vs_RW"] = pair_reading(arms["R"]["rms"], arms["RW"]["rms"])
    if "Rj" in arms and oracle in arms:
        rd["Rj_vs_oracle"] = pair_reading(arms["Rj"]["rms"], arms[oracle]["rms"])
    if "Rj" in arms and "R" in arms:
        rd["Rj_vs_R"] = pair_reading(arms["Rj"]["rms"], arms["R"]["rms"])
    if "R" in arms and "DI" in arms:
        rd["DD_vs_DI"] = di_reading(arms["R"]["rms"], arms["DI"]["rms"])
    if "R" in arms:
        e = arms["R"]["flux"]["eps_restored"]
        rd["catalogue"] = {f"d{f}": {"eps": e[f - 1], "agrees": abs(e[f - 1]) <= CAT_TOL}
                           for f in (1, 2) if e[f - 1] is not None}  # fmt: skip
        rd["catalogue_d3_reported"] = e[2]
        if oracle in arms:
            eo = arms[oracle]["flux"]["eps_restored"]
            rd["flux_R_minus_oracle"] = [None if x is None or y is None else x - y
                                         for x, y in zip(e, eo, strict=True)]  # fmt: skip
    conv = None
    if oracle in arms and arms[oracle].get("qc"):
        conv = arms[oracle]["qc"]["fraction"] >= ORACLE_CONV
        rd["oracle"] = {"name": oracle, "conv_perc": arms[oracle]["qc"]["fraction"],
                        "converged": bool(conv)}  # fmt: skip
    gates_ok = all(
        _rd(root / "gate" / f"{g}.json")["pass"]
        for g in ("G0", "G1", "G2", "G3", "G4", "G5")
    )
    rd["gates_pass"] = gates_ok
    rd["G4_residual_clause"] = _rd(root / "gate" / "G4.json")["b_pass"]
    if "RW_vs_oracle" in rd and conv is not None:
        rd["outcome"] = outcome(rd["RW_vs_oracle"], conv, not gates_ok)
        if point == "M12" and not conv and oracle == "O":
            rd["O2000_called"] = True
    rec["readings"] = rd
    write_json(root / f"score-{point}.json", rec)
    print(json.dumps(rd, indent=1, default=float))


def cleanwsl(root):
    run = ["wsl", "-d", "Ubuntu", "--", "bash", "-lc", f"rm -rf {SCRATCH}"]
    subprocess.run(run, check=True)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else ""
    one = {"setup": setup, "wslsetup": wslsetup, "gates": gates, "loop": loop,
           "cleanwsl": cleanwsl}  # fmt: skip
    if cmd in one:
        one[cmd](argv[1])
    elif cmd == "arm":
        arm(argv[1], argv[2], argv[3])
    elif cmd == "opredict":
        opredict(argv[1], argv[2])
    elif cmd == "oqc":
        oqc(argv[1], argv[2], int(argv[3]) if len(argv) > 3 else 500)
    elif cmd == "oimage":
        oimage(argv[1], argv[2], argv[3])
    elif cmd == "score":
        score(argv[1], argv[2])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
