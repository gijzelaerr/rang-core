# SPDX-License-Identifier: MIT
"""pinpoint as the bright-source model of the facet DD solve at DD16's M12
(research/pinpoint-dd.md, frozen at cdc18ecf). Windows side, snelkat's venv;
the pinpoint, QuartiCal and WSClean steps run in WSL (step_pp.sh, pp_wsl.py).

    python tools/oracles/pinpoint_dd/ppdd.py setup ROOT     # reuse, regions, M12 FITS, WSL copies, GF, img.ms
    python tools/oracles/pinpoint_dd/ppdd.py k2 ROOT        # predictor conventions (in memory)
    python tools/oracles/pinpoint_dd/ppdd.py fit ROOT       # pinpoint fit of GeMClean's `fit` images
    python tools/oracles/pinpoint_dd/ppdd.py k3pre ROOT     # predict fit1 into img.ms PINPOINT_TEST
    python tools/oracles/pinpoint_dd/ppdd.py k3 ROOT        # refit GeMClean's `rt` images, compare
    python tools/oracles/pinpoint_dd/ppdd.py model ROOT     # mask M12, variants, predicts, export
    python tools/oracles/pinpoint_dd/ppdd.py arm ROOT ARM   # ARM in C P Ps Pk (snelkat)
    python tools/oracles/pinpoint_dd/ppdd.py oracle ROOT ARM  # ARM in O-C O-P
    python tools/oracles/pinpoint_dd/ppdd.py score ROOT     # sections 6 and 7
    python tools/oracles/pinpoint_dd/ppdd.py cleanwsl ROOT  # delete the WSL copies and img.ms

GeMClean runs between `setup` and `fit` (`fit`, section 3) and between
`k3pre` and `k3` (`rt`, K3); the commands are in section 10 of the note.
DD7's and DD16's roots are read only.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT0 = Path("D:/rang/outputs/20261205-pinpoint-dd")
DD16_ROOT = Path("D:/rang/outputs/20261129-dd16")
SCRATCH = "/home/gijsm/rang-scratch/20261205-pinpoint-dd"  # WSL ext4
PP_SRC = Path(
    "C:/Users/gijsm/Build/tmp/20261205-pinpoint/src/src"
)  # same commit, K2 only
PP_COMMIT = "ea38297c16ea2c8ae87731637388a0da485adcc5"
RADIUS_ARCSEC, NEIGHBOUR_JY, NEIGHBOUR_PX = 18.0, 0.10, 40.0  # section 3
REF_FREQ = 1043.15e6
TOL, HELDOUT_GUARD = 0.05, 1.01  # section 7
K2_DFT, K2_GRID = 1e-6, 1e-4  # section 5
GC_TOL, GR_TOL = 0.005, 0.02
FROZEN_REGIONS = {  # section 3, from the catalogue before freezing
    "RACS_1633-62A_8018": 1, "RACS_1633-62A_8326": 2, "RACS_1633-62A_7234": 3,
    "RACS_1633-62A_8021": 1, "RACS_1633-62A_8019": 1, "RACS_1633-62A_8020": 1,
}  # fmt: skip


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


dd16 = _load("dd16", HERE.parent / "dd16" / "dd16.py")
dd4, dd3, dd2, dd10, dd11, dd14 = (
    dd16.dd4,
    dd16.dd3,
    dd16.dd2,
    dd16.dd10,
    dd16.dd11,
    dd16.dd14,
)
REAL = dd16.REAL
M12 = DD16_ROOT / "loop" / "R-K12" / "cycle-11" / "next_model.npy"
write_json, _rd, sha_file = dd16.write_json, dd16._rd, dd16.sha_file


def log_time(root, what, seconds):
    with open(Path(root) / "times.log", "a") as f:
        f.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {what} {seconds:.1f}\n")


def run_wsl(*args):
    cmd = [
        "wsl",
        "-d",
        "Ubuntu",
        "--",
        "bash",
        dd3.to_wsl(HERE / "step_pp.sh"),
        *map(str, args),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(
            f"step_pp {args[:2]} failed: {r.stdout[-3000:]} {r.stderr[-3000:]}"
        )
    return r.stdout


def run_dd16_wsl(script, *args):
    return dd16.run_wsl(script, *args)


def w(p):
    return dd3.to_wsl(p)


# -- section 3: regions from the catalogue ------------------------------------------------


def selection():
    """Section 3's rule, checked against the frozen list."""
    st, idx, _ = dd14.geometry()
    sel = _rd(dd14.CATSEL)
    pins = {d["id"]: k for k, d in enumerate(sel["directions"]) if k > 0}
    out = []
    for cc in sel["model_components"]:
        x = dd4.NX / 2 - cc["l"] / dd2.DELTA
        y = cc["m"] / dd2.DELTA + dd4.NY / 2
        xi, yi = round(x), round(y)
        if not (0 <= xi < dd4.NX and 0 <= yi < dd4.NY) or idx[yi, xi] == 0:
            continue
        f = int(idx[yi, xi])
        py, px = st["pins"][f - 1]
        r = float(np.hypot(x - px, y - py))
        pin = pins.get(cc["id"]) == f
        if pin or (cc["s_app"] >= NEIGHBOUR_JY and r <= NEIGHBOUR_PX):
            out.append({"id": cc["id"], "facet": f, "pin": pin, "ra_deg": cc["ra_deg"],
                        "dec_deg": cc["dec_deg"], "s_app": cc["s_app"], "x": x, "y": y,
                        "r_pin_px": r})  # fmt: skip
    got = {o["id"]: o["facet"] for o in out}
    if got != FROZEN_REGIONS:
        raise SystemExit(f"section 3's selection changed: {got}")
    return out


def write_regions(path, sel):
    lines = ["# Region file format: DS9 version 4.1", "fk5"]
    for s in sel:
        lines.append(f'circle({s["ra_deg"]:.9f},{s["dec_deg"]:.9f},{RADIUS_ARCSEC}") '
                     f'# text={{gauss col=MODEL_D{s["facet"]} name={s["id"]}}}')  # fmt: skip
    Path(path).write_text("\n".join(lines) + "\n")


# -- setup ---------------------------------------------------------------------------------


def setup(root):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    reuse = {str(p): sha_file(p) for p in (
        M12, DD16_ROOT / "points" / "M12" / "O" / "qc-gains.npz",
        DD16_ROOT / "points" / "M12" / "O" / "qc.json",
        DD16_ROOT / "points" / "M12" / "R" / "residual.npy",
        DD16_ROOT / "points" / "M12" / "O" / "residual.npy",
        DD16_ROOT / "psf" / "real.npy", DD16_ROOT / "gate" / "G0.json",
        REAL / "facets.reg", REAL / "header.json", dd14.CATSEL)}  # fmt: skip
    reuse["subms"] = str(REAL / "sub.ms")
    reuse["pinpoint_commit"] = PP_COMMIT
    write_json(root / "reuse.json", reuse)
    sel = selection()
    write_json(root / "selection.json", sel)
    write_regions(root / "regions.reg", sel)
    hdr = _rd(REAL / "header.json")
    (root / "model").mkdir(exist_ok=True)
    dd3.write_fits(root / "model" / "M12.fits", np.load(M12), hdr)
    ctx, ctxh, _, _ = dd16.contexts(root)
    np.save(root / "block.npy", ctx["block"].astype(np.int64))
    fnpy = root / "flags.npy"
    np.save(fnpy, np.ascontiguousarray(ctxh["c"]["FLAG"][..., [0, 3]]))
    (root / "gate").mkdir(exist_ok=True)
    out = run_dd16_wsl("step16_setup.sh", w(REAL / "sub.ms"), SCRATCH, 4, w(fnpy),
                       w(root / "gate" / "GF.json"))  # fmt: skip
    print(out[-1500:])
    fnpy.unlink()
    run_wsl("copyms", SCRATCH, w(root))
    log_time(root, "setup", time.perf_counter() - t0)
    if not _rd(root / "gate" / "GF.json")["pass"]:
        raise SystemExit("GF failed")


# -- K2: predictors (section 5) -------------------------------------------------------------


def k2(root):
    root = Path(root)
    sys.path.insert(0, str(PP_SRC))
    from pinpoint.predict import predict_stokes_i, prepare_components
    from pinpoint.skymodel import Component
    from pinpoint.spectral import Spectrum
    from snel import core, core_wgridder

    t0 = time.perf_counter()
    ctx = dd10.base_ctx(root, "real")
    c = ctx["c"]
    cross = np.nonzero(c["ANTENNA1"] != c["ANTENNA2"])[0]
    rows = cross[np.unique(np.linspace(0, len(cross) - 1, 2000).astype(int))]
    uvw, freq = c["UVW"][rows], c["freq"]
    ra0, dec0 = c["phase_dir"]
    sel = _rd(dd14.CATSEL)
    dirs = sel["directions"][1:]
    arc = np.deg2rad(1 / 3600)

    def pp(comps):
        ca = prepare_components(comps, ra0, dec0, freq)
        return predict_stokes_i(uvw, freq, ca, backend="numpy")

    def rg(l, m, kind=0, alpha=0.0, shape=(0.0, 0.0, 0.0)):
        return core.predict_components(uvw, freq, [[l, m]], [kind], [1.0], [[alpha]], [True],
                                       [REF_FREQ], [shape])  # fmt: skip

    from pinpoint.coords import radec_to_lmn

    def lm_of(d):  # amendment A1: both predictors get the same (l, m)
        lp, mp, _ = radec_to_lmn(
            np.deg2rad(d["ra_deg"]), np.deg2rad(d["dec_deg"]), ra0, dec0
        )
        mas = np.rad2deg(1) * 3.6e6
        lm_diff.append(
            {
                "dir": d["name"],
                "dl_mas": (d["l"] - lp) * mas,
                "dm_mas": (d["m"] - mp) * mas,
            }
        )
        return float(lp), float(mp)

    lm_diff = []
    cases = []
    for d in dirs:
        comp = Component(d["id"], "point", np.deg2rad(d["ra_deg"]), np.deg2rad(d["dec_deg"]),
                         Spectrum("logpol", REF_FREQ, [1.0]))  # fmt: skip
        cases.append((f"point {d['name']}", pp([comp]), rg(*lm_of(d))))
    d2 = dirs[1]
    comp = Component("a", "point", np.deg2rad(d2["ra_deg"]), np.deg2rad(d2["dec_deg"]),
                     Spectrum("logpol", REF_FREQ, [1.0, -0.7]))  # fmt: skip
    cases.append(("point alpha -0.7 d2", pp([comp]), rg(*lm_of(d2), alpha=-0.7)))
    d1 = dirs[0]
    for pa in (30.0, 120.0):
        comp = Component("g", "gauss", np.deg2rad(d1["ra_deg"]), np.deg2rad(d1["dec_deg"]),
                         Spectrum("logpol", REF_FREQ, [1.0]), maj=20 * arc, min=8 * arc,
                         pa=np.deg2rad(pa))  # fmt: skip
        cases.append((f"gauss 20x8 PA {pa:.0f} d1", pp([comp]),
                      rg(*lm_of(d1), 1, 0.0, (20 * arc, 8 * arc, np.deg2rad(pa)))))  # fmt: skip
    rec = {
        "rows": len(rows),
        "channels": len(freq),
        "dft": [],
        "grid": [],
        "lm_catalogue_minus_pinpoint": lm_diff,
    }
    for name, a, b in cases:
        peak = float(np.abs(b).max())
        rec["dft"].append({"case": name, "max_abs_over_peak": float(np.abs(a - b).max() / peak),
                           "mirrored_max_over_peak": float(np.abs(np.conj(a) - b).max() / peak)})  # fmt: skip
    # the loop's predict: one-pixel models at each pin pixel
    from astropy.wcs import WCS

    hdr = _rd(REAL / "header.json")
    wcs = WCS({k: v for k, v in hdr.items()}).celestial
    st, _, _ = dd14.geometry()
    for k, (y, x) in enumerate(st["pins"]):
        img = np.zeros((dd4.NY, dd4.NX))
        img[y, x] = 1.0
        vg = core_wgridder.dirty2vis(
            uvw=uvw, freq=freq, dirty=np.ascontiguousarray(img.T), pixsize_x=dd4.DELTA,
            pixsize_y=dd4.DELTA, epsilon=dd4.EPS, flip_v=True, flip_w=True,
        )  # fmt: skip
        ra, dec = wcs.all_pix2world([[x, y]], 0)[0]
        comp = Component("px", "point", np.deg2rad(ra), np.deg2rad(dec),
                         Spectrum("logpol", REF_FREQ, [1.0]))  # fmt: skip
        vp = pp([comp])
        peak = float(np.abs(vp).max())
        rec["grid"].append({"pin": f"d{k + 1}", "y": y, "x": x,
                            "max_abs_over_peak": float(np.abs(vg - vp).max() / peak),
                            "mirrored_max_over_peak": float(np.abs(np.conj(vg) - vp).max() / peak)})  # fmt: skip
    rec["pass"] = all(r["max_abs_over_peak"] <= K2_DFT for r in rec["dft"]) and all(
        r["max_abs_over_peak"] <= K2_GRID for r in rec["grid"]
    )
    rec["seconds"] = time.perf_counter() - t0
    write_json(root / "gate" / "K2.json", rec)
    print(json.dumps(rec, indent=1))
    if not rec["pass"]:
        raise SystemExit("K2 failed: conventions disagree, stop (section 5)")


# -- section 3 fit and K3 -------------------------------------------------------------------


def fit(root):
    root = Path(root)
    t0 = time.perf_counter()
    print(
        run_wsl(
            "pp",
            "fit",
            w(root / "img" / "fit"),
            w(root / "regions.reg"),
            w(root / "fit"),
        )
    )
    log_time(root, "pinpoint fit", time.perf_counter() - t0)


def k3pre(root):
    root = Path(root)
    t0 = time.perf_counter()
    out = run_wsl("pinpoint", "predict", "--model", w(root / "fit" / "fit.yaml"), "--ms",
                  w(root / "img.ms"), "--column", "PINPOINT_TEST", "--no-freq-smearing",
                  "--no-time-smearing")  # fmt: skip
    (root / "fit" / "k3-predict.txt").write_text(out)
    print(out)
    log_time(root, "pinpoint predict K3", time.perf_counter() - t0)


def k3(root):
    root = Path(root)
    t0 = time.perf_counter()
    print(run_wsl("pp", "fit", w(root / "img" / "rt"), w(root / "regions.reg"), w(root / "fit2"),
                  w(root / "fit" / "types.json")))  # fmt: skip
    print(run_wsl("pp", "compare", w(root / "fit" / "fit.yaml"), w(root / "fit2" / "fit.yaml"),
                  dd2.SCALE_ARCSEC, w(root / "gate" / "K3-rows.json")))  # fmt: skip
    rows = _rd(root / "gate" / "K3-rows.json")
    off = max(max(abs(r["dRA_px"]), abs(r["dDec_px"])) for r in rows)
    flux = max(abs(r["flux_ratio"] - 1) for r in rows)
    pa = max((abs(r["dPA_deg"]) for r in rows if "dPA_deg" in r), default=0.0)
    rec = {"max_offset_px": off, "max_flux_ratio_dev": flux, "max_dpa_deg": pa,
           "bar_met": off < 0.01 and flux <= 1e-3 and pa <= 1.0,
           "stop": off > 0.5 or flux > 0.05, "rows": rows}  # fmt: skip
    write_json(root / "gate" / "K3.json", rec)
    log_time(root, "K3 refit", time.perf_counter() - t0)
    print(json.dumps({k: v for k, v in rec.items() if k != "rows"}))
    if rec["stop"]:
        raise SystemExit("K3: conventions disagree, stop (section 5)")


def k3a(root):
    """Amendment A3: K3 per source (its own test column and image, a region
    holding the component, cleaned to the threshold, matched by name)."""
    root = Path(root)
    t0 = time.perf_counter()
    d = root / "k3a"
    print(run_wsl("pp", "split", w(root / "fit" / "fit.yaml"), w(d)))
    rows = []
    for s in _rd(d / "split.json"):
        i = s["i"]
        col = f"PPT_{i}"
        run_wsl("pinpoint", "predict", "--model", w(d / f"src{i}.yaml"), "--ms", w(root / "img.ms"),
                "--column", col, "--no-freq-smearing", "--no-time-smearing")  # fmt: skip
        gem = Path(sys.executable).parent / "gemclean.exe"
        args = [str(gem), "-name", str(d / f"rt{i}"), "-data-column", col,
                "-no-update-model-required", "-size", "2880", "2880", "-scale", "3asec",
                "-weight", "briggs", "0", "-channels-out", "4", "-join-channels",
                "-fit-spectral-pol", "2", "-niter", "1000000", "-mgain", "0.8",
                "-auto-threshold", "1", "-multiscale", "-nmiter", "20", "-memory-limit", "16",
                "-j", os.environ.get("RAYON_NUM_THREADS", "8"), str(root / "img.ms")]  # fmt: skip
        with open(d / f"rt{i}.log", "w") as fh:
            subprocess.run(args, stdout=fh, stderr=subprocess.STDOUT, check=True)
        types = {s["name"]: s["type"]}
        (d / f"types{i}.json").write_text(json.dumps(types))
        run_wsl("pp", "fit", w(d / f"rt{i}"), w(d / f"src{i}.reg"), w(d / f"fit{i}"),
                w(d / f"types{i}.json"))  # fmt: skip
        run_wsl("pp", "compare", w(d / f"src{i}.yaml"), w(d / f"fit{i}" / "fit.yaml"),
                dd2.SCALE_ARCSEC, w(d / f"cmp{i}.json"))  # fmt: skip
        r = _rd(d / f"cmp{i}.json")[0]
        r.update(name=s["name"], radius_arcsec=s["radius_arcsec"],
                 stop_line=(d / f"rt{i}.log").read_text().splitlines()[-3:])  # fmt: skip
        rows.append(r)
        for fits in d.glob(f"rt{i}-*.fits"):
            if "-MFS-" in fits.name or "-dirty" in fits.name or "-psf" in fits.name:
                fits.unlink()
    off = max(max(abs(r["dRA_px"]), abs(r["dDec_px"])) for r in rows)
    flux = max(abs(r["flux_ratio"] - 1) for r in rows)
    pa = max((abs(r["dPA_deg"]) for r in rows if "dPA_deg" in r), default=0.0)
    rec = {"amendment": "A3", "max_offset_px": off, "max_flux_ratio_dev": flux, "max_dpa_deg": pa,
           "bar_met": off < 0.01 and flux <= 1e-3 and pa <= 1.0,
           "stop": off > 0.5 or flux > 0.05, "rows": rows,
           "seconds": time.perf_counter() - t0}  # fmt: skip
    write_json(root / "gate" / "K3a.json", rec)
    log_time(root, "K3a", rec["seconds"])
    print(json.dumps({k: v for k, v in rec.items() if k != "rows"}))
    if rec["stop"]:
        raise SystemExit("K3a: stop (amendment A3)")


# -- section 3: the model -------------------------------------------------------------------


def model(root):
    """Mask M12, make the variants, predict P, Ps, Pk into the WSL copy and
    export them for snelkat's arms."""
    root = Path(root)
    t0 = time.perf_counter()
    print(run_wsl("pp", "mask", w(root / "model" / "M12.fits"), w(root / "regions.reg"),
                  w(root / "model" / "M12-masked.fits"), w(root / "model" / "mask.json")))  # fmt: skip
    sel = _rd(
        root / "selection.json"
    )  # amendment A2: Pc masks d2's and d3's regions only
    write_regions(root / "regions-c.reg", [x for x in sel if x["facet"] != 1])
    print(run_wsl("pp", "mask", w(root / "model" / "M12.fits"), w(root / "regions-c.reg"),
                  w(root / "model" / "M12-masked-c.fits"), w(root / "model" / "mask-c.json")))  # fmt: skip
    mc = dd2.read_fits(root / "model" / "M12-masked-c.fits")
    np.save(root / "model" / "M12-masked-c.npy", np.where(mc == 0, 0.0, np.load(M12)))
    masked = dd2.read_fits(root / "model" / "M12-masked.fits")
    m12 = np.load(M12)
    keep = masked != 0
    if not np.array_equal(
        masked[keep], m12[keep].astype(np.float32).astype(masked.dtype)
    ):
        raise SystemExit("the masked FITS does not reproduce M12 outside the regions")
    np.save(root / "model" / "M12-masked.npy", np.where(masked == 0, 0.0, m12))
    print(run_wsl("pp", "variants", w(root / "fit" / "fit.yaml"), w(root / "img" / "fit-0000-image.fits"),
                  w(dd14.CATSEL), w(root / "model")))  # fmt: skip
    mrec = _rd(root / "model" / "mask.json")
    fitrec = _rd(root / "fit" / "fit.json")
    net = {}
    for reg in fitrec["regions"]:
        f = reg["column"]
        net.setdefault(f, {"removed": 0.0, "added": 0.0})
        net[f]["removed"] += mrec[reg["name"]]["flux_removed"]
        net[f]["added"] += sum(c["flux_ref"] for c in reg["components"])
    write_json(root / "model" / "net-flux.json", net)
    print(json.dumps(net))
    rep = {}
    for v in ("P", "Ps", "Pk", "Pc", "Pcs"):
        t1 = time.perf_counter()
        rep[v] = run_wsl("pinpoint", "predict", "--model", w(root / "model" / f"{v}-cols.yaml"),
                         "--ms", f"{SCRATCH}/sub.ms", "--no-freq-smearing", "--no-time-smearing")  # fmt: skip
        rep[v + "_seconds"] = time.perf_counter() - t1
    (root / "model" / "predict.json").write_text(json.dumps(rep, indent=1))
    cols = [f"PP{v.upper()}_D{f}" for v in ("P", "Ps", "Pk") for f in (1, 2, 3)]
    cols += ["PPPC_D2", "PPPC_D3", "PPPCS_D2", "PPPCS_D3"]
    print(run_wsl("pp", "export", f"{SCRATCH}/sub.ms", w(root / "vis"), *cols))
    ctx = dd10.base_ctx(root, "real")
    uvw = np.load(root / "vis" / "uvw.npy")
    same = bool(np.array_equal(uvw, ctx["c"]["UVW"]))
    write_json(root / "model" / "rows.json", {"uvw_equal": same})
    log_time(root, "model (mask, variants, predicts, export)", time.perf_counter() - t0)
    if not same:
        raise SystemExit("row order of the WSL copy differs from snel's")


def arm_models(root, ctx, name):
    """Facet models of an arm: M12 (C), or masked M12 plus a pinpoint variant."""
    root = Path(root)
    if name in ("C", "O-C"):
        return dd4.facet_models(ctx, np.load(M12))
    v = {
        "P": "P",
        "O-P": "P",
        "Ps": "Ps",
        "Pk": "Pk",
        "Pc": "Pc",
        "Pcs": "Pcs",
        "O-Pc": "Pc",
    }[name]
    mfile = "M12-masked-c.npy" if v in ("Pc", "Pcs") else "M12-masked.npy"
    models = dd4.facet_models(ctx, np.load(root / "model" / mfile))
    for f in (2, 3) if v in ("Pc", "Pcs") else (1, 2, 3):
        pv = np.load(root / "vis" / f"PP{v.upper()}_D{f}.npy")
        models[:, :, f, 0] += pv
        models[:, :, f, 3] += pv
    return models


def model_image(root, name):
    """The arm's model on the grid for the aperture sums (m3): pinpoint's
    components at their nearest pixel, at 1043.15 MHz."""
    root = Path(root)
    if name in ("C", "O-C"):
        return np.load(M12)
    v = {
        "P": "P",
        "O-P": "P",
        "Ps": "Ps",
        "Pk": "Pk",
        "Pc": "Pc",
        "Pcs": "Pcs",
        "O-Pc": "Pc",
    }[name]
    mfile = "M12-masked-c.npy" if v in ("Pc", "Pcs") else "M12-masked.npy"
    img = np.load(root / "model" / mfile).copy()
    fitrec = _rd(root / "fit" / "fit.json")
    scale = _rd(root / "model" / "variants.json")["pins_kept"]
    from astropy.wcs import WCS

    wcs = WCS(_rd(REAL / "header.json")).celestial
    for reg in fitrec["regions"]:
        if v in ("Pc", "Pcs") and reg["column"] == "MODEL_D1":
            continue
        k = scale.get(reg["name"], {}).get("scale", 1.0) if v == "Pk" else 1.0
        for c in reg["components"]:
            x, y = wcs.all_world2pix([[c["ra_deg"], c["dec_deg"]]], 0)[0]
            img[round(y), round(x)] += k * c["flux_ref"]
    return img


# -- the snelkat arms ----------------------------------------------------------------------------


def arm(root, name):
    root = Path(root)
    d = root / "arms" / name
    if (d / "info.json").exists():
        print(f"{name}: kept")
        return
    d.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    ctx, ctxh, h, _ = dd16.contexts(root)
    models = arm_models(root, ctx, name)
    info = {"arm": name, "seconds_predict": time.perf_counter() - t0,
            "threads": os.environ.get("RAYON_NUM_THREADS")}  # fmt: skip
    res = dd11.solve_cycle(ctxh, models, "gs", second=True)
    info["solve"] = dd16.solve_record(res["sol"], res["sol2"], 4)
    g, f = np.asarray(res["sol"].gains), np.asarray(res["sol"].flags)
    info["seconds_solve"] = res["seconds_solve"]
    info["seconds_second"] = res.get("seconds_second")
    del res
    from snel import dd_facets

    info["plan"] = dd_facets.LowBeamPlan(dd16._bnom()).record()
    dd16.finish_arm(root, d, ctx, ctxh, h, models, g, f, info, ctxh, models)
    info["seconds"] = time.perf_counter() - t0
    write_json(d / "info.json", info)
    log_time(root, f"arm {name} (solve {info['seconds_solve']:.0f})", info["seconds"])


# -- the oracle arms (section 5b) -------------------------------------------------------------


def oracle(root, name):
    from snel import dd_facets

    root = Path(root)
    d = root / "arms" / name
    if (d / "info.json").exists():
        print(f"{name}: kept")
        return
    d.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    ctx, _, h, _ = dd16.contexts(root)
    info = {"arm": name}
    src = {"O-C": M12, "O-P": root / "model" / "M12-masked.npy",
           "O-Pc": root / "model" / "M12-masked-c.npy"}[name]  # fmt: skip
    dd16.write_models(d, np.load(src), ctx)
    run_dd16_wsl("step16_predict.sh", SCRATCH, w(d), 4, 0)
    info["seconds_wsclean_predict"] = time.perf_counter() - t0
    if name in ("O-P", "O-Pc"):
        t1 = time.perf_counter()
        yml = "P.yaml" if name == "O-P" else "Pc.yaml"
        info["pinpoint_add"] = run_wsl(
            "pinpoint", "predict", "--model", w(root / "model" / yml), "--ms",
            f"{SCRATCH}/sub.ms", "--mode", "add", "--no-freq-smearing", "--no-time-smearing",
        )  # fmt: skip
        info["seconds_pinpoint_add"] = time.perf_counter() - t1
        t1 = time.perf_counter()
        run_dd16_wsl("step16_qc.sh", SCRATCH, w(d), 4, 500)
        g, f, q = dd3.qc_gains(d / "gains")
        info["qc"] = {**q, "iters": 500, "seconds": time.perf_counter() - t1,
                      "time": (d / "qc-time.txt").read_text().strip()}  # fmt: skip
        log_time(root, f"QuartiCal {name}", info["qc"]["seconds"])
    else:
        z = np.load(DD16_ROOT / "points" / "M12" / "O" / "qc-gains.npz")
        g, f = z["gains"], z["flags"]
        info["qc"] = {**_rd(DD16_ROOT / "points" / "M12" / "O" / "qc.json"),
                      "gains_from": "DD16 points/M12/O"}  # fmt: skip
    g = np.asarray(g, np.complex128)
    if g.shape[:2] != (int(ctx["block"].max()) + 1, 1) or g.shape[3] != 4:
        raise SystemExit(f"gain shape {g.shape}")
    ig, bad = dd_facets.pinned_image_gains(g, f, 99)
    info["untrusted_share"] = [float(bad[..., k].mean()) for k in range(4)]
    info["d3_amp"] = dd10.dd9.amp_tail(g[:, 0, :, 3], f[:, 0, :, 3])
    np.save(d / "ig.npy", ig)
    info["h5_roundtrip"] = dd16.write_h5(d / f"{name}.h5", ig, ctx)
    t1 = time.perf_counter()
    run_wsl("route", SCRATCH, w(d), name, w(REAL / "facets.reg"))
    info["seconds_route_image"] = time.perf_counter() - t1
    info["route"] = _rd(d / "route.json")
    res = dd2.read_fits(d / f"{name}-image-pb.fits")
    np.save(d / "residual.npy", np.asarray(res, np.float32))
    models = arm_models(root, ctx, name)
    info["heldout"] = dd16.heldout_score(ctx, h, models, ig)
    np.savez_compressed(d / "gains.npz", gains=g, flags=f, clipped=ig)
    (d / "ig.npy").unlink()
    for fits in d.glob("*model.fits"):
        fits.unlink()
    info["seconds"] = time.perf_counter() - t0
    write_json(d / "info.json", info)
    log_time(root, f"oracle {name}", info["seconds"])


# -- score (sections 6 and 7) -----------------------------------------------------------------


def score(root):
    root = Path(root)
    ctx = dd10.base_ctx(root, "real")
    psf = np.load(DD16_ROOT / "psf" / "real.npy")
    omega = _rd(DD16_ROOT / "gate" / "G0.json")["omega"]
    aps = dd16.catalogue_apertures()
    m12 = np.load(M12)
    rec = {"note": "research/pinpoint-dd.md sections 5-7", "arms": {}, "gates": {}}
    for name in ("C", "P", "Ps", "Pk", "Pc", "Pcs", "O-C", "O-P", "O-Pc"):
        dd_ = root / "arms" / name
        if not (dd_ / "info.json").exists():
            continue
        info = _rd(dd_ / "info.json")
        res = np.load(dd_ / "residual.npy").astype(np.float64)
        mimg = model_image(root, name)
        rec["arms"][name] = {
            "rms": dd16.offaxis_rms(ctx, res), **dd16.field(ctx, res, m12, psf),
            "flux": dd16.aperture_flux(aps, mimg, res, omega), "heldout": info.get("heldout"),
            "untrusted_share": info.get("untrusted_share"), "d3_amp": info.get("d3_amp"),
            "solve": info.get("solve"), "qc": info.get("qc"),
        }  # fmt: skip
    a = rec["arms"]
    # gates GC, GR
    r16 = np.load(DD16_ROOT / "points" / "M12" / "R" / "residual.npy").astype(
        np.float64
    )
    o16 = np.load(DD16_ROOT / "points" / "M12" / "O" / "residual.npy").astype(
        np.float64
    )
    if "C" in a:
        ref = dd16.offaxis_rms(ctx, r16)
        dev = [abs(x / y - 1) for x, y in zip(a["C"]["rms"], ref, strict=True)]
        rec["gates"]["GC"] = {
            "dd16_R_rms": ref,
            "rel_dev": dev,
            "pass": max(dev) <= GC_TOL,
        }
    if "O-C" in a:
        oc = np.load(root / "arms" / "O-C" / "residual.npy").astype(np.float64)
        ann = []
        for f in (1, 2, 3):
            m = dd16.annulus(ctx, f)
            ann.append(
                {"rms_diff": dd16.mad(oc[m] - o16[m]), "rms_dd16_O": dd16.mad(o16[m])}
            )
            ann[-1]["ratio"] = ann[-1]["rms_diff"] / ann[-1]["rms_dd16_O"]
        rec["gates"]["GR"] = {
            "annuli": ann,
            "pass": all(x["ratio"] <= GR_TOL for x in ann),
        }
    for g in ("K2", "K3", "K3a", "GF"):
        p = root / "gate" / f"{g}.json"
        if p.exists():
            x = _rd(p)
            rec["gates"][g] = {k: v for k, v in x.items() if k != "rows"}
    rd = {}

    def pair(x, y):
        if x in a and y in a:
            rd[f"{x}_vs_{y}"] = dd16.pair_reading(a[x]["rms"], a[y]["rms"])
            rd[f"{x}_vs_{y}"]["rho_d3"] = a[x]["rms"][2] / a[y]["rms"][2]

    for x, y in (("P", "C"), ("O-P", "O-C"), ("P", "O-P"), ("C", "O-C"), ("Ps", "P"),
                 ("Pk", "P"), ("Ps", "C"), ("Pk", "C"), ("Pc", "C"), ("Pcs", "Pc"), ("O-Pc", "O-C"), ("Pc", "O-Pc")):  # fmt: skip
        pair(x, y)
    if "P" in a and "C" in a:
        rd["heldout_P_over_C"] = a["P"]["heldout"] / a["C"]["heldout"]
    if "O-P" in a and "O-C" in a:
        rd["heldout_OP_over_OC"] = a["O-P"]["heldout"] / a["O-C"]["heldout"]
    if "P" in a and "O-P" in a:
        rd["flux_P_minus_OP"] = [
            None if x is None or y is None else x - y
            for x, y in zip(a["P"]["flux"]["eps_restored"], a["O-P"]["flux"]["eps_restored"], strict=True)
        ]  # fmt: skip
    gates_ok = all(
        rec["gates"].get(g, {}).get("pass") for g in ("K2", "GF", "GC", "GR")
    ) and not rec["gates"].get("K3", {}).get("stop", True)
    rd["gates_pass"] = gates_ok
    if all(k in rd for k in ("P_vs_C", "O-P_vs_O-C", "heldout_P_over_C")):
        pc, oo = rd["P_vs_C"]["reading"], rd["O-P_vs_O-C"]["reading"]
        guard = rd["heldout_P_over_C"] <= HELDOUT_GUARD
        if not gates_ok:
            out = "Setup / stop"
        elif pc == "better" and oo == "better" and guard:
            out = "Gain"
        elif pc == "better" and oo != "better":
            out = "snelkat only"
        elif pc == "better":
            out = "Mixed (held-out)"
        elif pc == "parity":
            out = "Null"
        elif pc == "worse":
            out = "Worse"
        else:
            out = "Mixed"
        rd["heldout_guard_met"] = guard
        rd["outcome"] = out
    rec["readings"] = rd
    write_json(root / "score.json", rec)
    print(
        json.dumps({"gates": rec["gates"], "readings": rd}, indent=1, default=float)[
            :6000
        ]
    )


def cleanwsl(root):
    subprocess.run(
        ["wsl", "-d", "Ubuntu", "--", "bash", "-lc", f"rm -rf {SCRATCH}"], check=True
    )
    shutil.rmtree(Path(root) / "img.ms", ignore_errors=True)


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    one = {"setup": setup, "k2": k2, "fit": fit, "k3pre": k3pre, "k3": k3, "k3a": k3a, "model": model,
           "score": score, "cleanwsl": cleanwsl}  # fmt: skip
    if a and a[0] in one:
        one[a[0]](a[1])
    elif a and a[0] == "arm":
        arm(a[1], a[2])
    elif a and a[0] == "oracle":
        oracle(a[1], a[2])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
