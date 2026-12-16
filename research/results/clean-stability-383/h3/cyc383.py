# SPDX-License-Identifier: MIT
"""#383 section 8: per-cycle restored spread of ESO 137-006 M0 from the
RANG_DIAG_CYCLES dumps (python cyc383.py ROOT OUT.json ARMS), ARMS "c1",
"c1,c3" or "smoke" (control (b) only, on ROOT/smoke/run-0).

ROOT holds arms c1 (-auto-threshold 1) and, if run, c3 (-auto-threshold 3);
each arm run-<seed>.cyc/cycle-<k>-{model,residual}.f64 and -mask.u8, and the
final run-<seed>-MFS-{model,residual,image}.fits and run-<seed>.log.
"""
import json
import re
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits
from scipy import ndimage
from scipy.signal import fftconvolve

ROOT, OUT, ARMS = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].split(",")
SEEDS = (0, 1, 5)
WORST = (2224, 2618)
TRANSFORMS = {
    "id": lambda a: a,
    "T": lambda a: a.T,
    "flipud": lambda a: a[::-1],
    "fliplr": lambda a: a[:, ::-1],
    "T-flipud": lambda a: a.T[::-1],
    "T-fliplr": lambda a: a.T[:, ::-1],
    "rot180": lambda a: a[::-1, ::-1],
    "T-rot180": lambda a: a.T[::-1, ::-1],
}


def fitsplane(p):
    with fits.open(p) as h:
        d = np.asarray(h[0].data, dtype=np.float64)
        return d.reshape(d.shape[-2:]), h[0].header


def dump(arm, seed, k, kind, n):
    p = ROOT / arm / f"run-{seed}.cyc" / f"cycle-{k}-{kind}"
    if kind == "mask.u8":
        return np.fromfile(p, dtype=np.uint8).reshape(n, n)
    return np.fromfile(p, dtype="<f8").reshape(n, n)


def ncycles(arm, seed):
    d = ROOT / arm / f"run-{seed}.cyc"
    return max(int(re.match(r"cycle-(\d+)-model", f.name).group(1)) for f in d.glob("cycle-*-model.f64"))


def log_thresholds(arm, seed):
    t = (ROOT / arm / f"run-{seed}.log").read_text()
    return [float(m) for m in re.findall(r"gemclean cycle \d+: peak \S+, threshold (\S+),", t)]


def log_counts(arm, seed):
    t = (ROOT / arm / f"run-{seed}.log").read_text()
    per = [int(m) for m in re.findall(r"gemclean cycle \d+: .*?, (\d+) components so far", t)]
    j = re.search(r"joined: (\d+) components", t)
    return per, int(j.group(1)) if j else None


def beam_kernel(h, sign, half=60):
    pix = abs(h["CDELT2"])
    f = 2 * np.sqrt(2 * np.log(2))
    sa, sb = h["BMAJ"] / pix / f, h["BMIN"] / pix / f
    pa = np.deg2rad(h["BPA"])
    ux, uy = sign * np.sin(pa), np.cos(pa)  # major axis in (x = column, y = row)
    y, x = np.mgrid[-half : half + 1, -half : half + 1].astype(float)
    a = x * ux + y * uy
    b = -x * uy + y * ux
    return np.exp(-0.5 * ((a / sa) ** 2 + (b / sb) ** 2))


def restore(m, r, k):
    return fftconvolve(m, k, mode="same") + r


out = {"controls": {}, "arms": {}}
A0 = ARMS[0]
m0, _ = fitsplane(ROOT / A0 / "run-0-MFS-model.fits")
n = m0.shape[0]
if n <= max(WORST):  # a small synthetic test
    WORST = (n // 2, n // 2)
res0, _ = fitsplane(ROOT / A0 / "run-0-MFS-residual.fits")
img0, h0 = fitsplane(ROOT / A0 / "run-0-MFS-image.fits")
s = 1.4826 * np.median(np.abs(res0 - np.median(res0)))
out["sigma_jy"] = s
# (b) orientation from seed 0's last cycle, then model, residual, restored.
K0 = ncycles(A0, 0)
dm = dump(A0, 0, K0, "model.f64", n)
err = {name: float(np.max(np.abs(t(dm) - m0))) for name, t in TRANSFORMS.items()}
tname = min(err, key=err.get)
T = TRANSFORMS[tname]
out["controls"]["orientation"] = {"chosen": tname, "max_abs_model_diff": err, "model_max_abs": float(np.max(np.abs(m0)))}
kern = None
for sign in (-1.0, 1.0):
    kk = beam_kernel(h0, sign)
    e = float(np.max(np.abs(restore(T(dm), T(dump(A0, 0, K0, "residual.f64", n)), kk) - img0)))
    out["controls"].setdefault("restore_sign_max_abs_sigma", {})[str(sign)] = e / s
    if kern is None or e < kern[1]:
        kern = (kk, e)
kern = kern[0]
if ARMS == ["smoke"]:
    dr = T(dump(A0, 0, K0, "residual.f64", n))
    out["controls"]["smoke"] = {
        "cycles": K0,
        "model_rel": float(np.max(np.abs(T(dm) - m0)) / np.max(np.abs(m0))),
        "residual_rel": float(np.max(np.abs(dr - res0)) / np.max(np.abs(res0))),
        "mask_pixels_last": int((dump(A0, 0, K0, "mask.u8", n) & 2 > 0).sum()),
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    sys.exit(0)
# c*: the last cycle whose logged threshold is >= 3 sigma (seed 0, c1); when
# c3 ran, the last cycle with byte-identical dumps in both arms (wins).
thr = log_thresholds("c1", 0)
cut_log = max(k + 1 for k, v in enumerate(thr) if v >= 3 * s)
cut = cut_log
out["cut"] = {"from_log": cut_log, "c1_thresholds": thr}

region_S = ndimage.binary_dilation(np.nan_to_num(img0) > 5 * s, iterations=3)
region_B = img0 >= 100 * s
region_O = ~region_S
out["regions_pixels"] = {"B": int(region_B.sum()), "S": int(region_S.sum()), "O": int(region_O.sum())}


def rms(a, m):
    return float(np.sqrt(np.mean(a[m] ** 2)))


def corr(a, b, m):
    x, y = a[m], b[m]
    return float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else None


if "c3" in ARMS:
    first = {}
    for sd in SEEDS:
        k = 1
        while (ROOT / "c3" / f"run-{sd}.cyc" / f"cycle-{k}-model.f64").exists() and all(
            (ROOT / "c1" / f"run-{sd}.cyc" / f"cycle-{k}-{kind}").read_bytes()
            == (ROOT / "c3" / f"run-{sd}.cyc" / f"cycle-{k}-{kind}").read_bytes()
            for kind in ("model.f64", "residual.f64", "mask.u8")
        ):
            k += 1
        first[f"seed{sd}"] = k
    cut = min(first.values()) - 1
    out["cut"]["c3_first_differing_cycle"] = first
out["cut"]["used"] = cut

for arm in ARMS:
    A = {"controls": {}, "cycles": []}
    kmax = min(ncycles(arm, sd) for sd in SEEDS)
    for sd in SEEDS:
        per, total = log_counts(arm, sd)
        fm, _ = fitsplane(ROOT / arm / f"run-{sd}-MFS-model.fits")
        fr, _ = fitsplane(ROOT / arm / f"run-{sd}-MFS-residual.fits")
        fi, _ = fitsplane(ROOT / arm / f"run-{sd}-MFS-image.fits")
        kl = ncycles(arm, sd)
        M, R = T(dump(arm, sd, kl, "model.f64", n)), T(dump(arm, sd, kl, "residual.f64", n))
        A["controls"][f"seed{sd}"] = {
            "cycles": kl,
            "log_counts": per,
            "total": total,
            "model_rel": float(np.max(np.abs(M - fm)) / np.max(np.abs(fm))),
            "residual_rel": float(np.max(np.abs(R - fr)) / np.max(np.abs(fr))),
            "restored_max_abs_sigma": float(np.max(np.abs(restore(M, R, kern) - fi)) / s),
        }
    D, DM = {}, {}
    for k in range(1, kmax + 1):
        Rk, Mk = {}, {}
        for sd in SEEDS:
            Mk[sd] = T(dump(arm, sd, k, "model.f64", n))
            Rk[sd] = restore(Mk[sd], T(dump(arm, sd, k, "residual.f64", n)), kern)
        mask = T(dump(arm, 0, k, "mask.u8", n)) & 2 > 0
        st = np.std(np.array([Rk[sd] for sd in SEEDS]), axis=0)
        row = {
            "cycle": k,
            "std_p99_sigma": float(np.percentile(st, 99) / s),
            "std_p99_under5_sigma": float(np.percentile(st[img0 < 5 * s], 99) / s),
            "std_max_sigma": float(st.max() / s),
            "std_max_pixel": [int(v) for v in np.unravel_index(np.argmax(st), st.shape)],
            "mask_pixels": int(mask.sum()),
            "pairs": {},
        }
        for sd in (1, 5):
            d = Rk[sd] - Rk[0]
            dmod = Mk[sd] - Mk[0]
            D[(sd, k)] = d
            DM[(sd, k)] = dmod
            ad = np.abs(dmod)
            row["pairs"][str(sd)] = {
                "rms_B_sigma": rms(d, region_B) / s,
                "rms_S_sigma": rms(d, region_S) / s,
                "rms_O_sigma": rms(d, region_O) / s,
                "max_abs_sigma": float(np.max(np.abs(d)) / s),
                "worst_pixel_sigma": float(d[WORST] / s),
                "abs_dmodel_jy": {
                    "S_in_mask": float(ad[region_S & mask].sum()),
                    "mask_off_S": float(ad[mask & ~region_S].sum()),
                    "outside_mask": float(ad[~mask].sum()),
                    "S_outside_mask": float(ad[region_S & ~mask].sum()),
                },
            }
        A["cycles"].append(row)
        del Rk, Mk
    kl = kmax
    summ = {"last_cycle": kl}
    for sd in (1, 5):
        d7 = D[(sd, kl)]
        p = {}
        for k in range(1, kl + 1):
            p[f"rho_B_{k}"] = corr(D[(sd, k)], d7, region_B)
            p[f"rho_O_{k}"] = corr(D[(sd, k)], d7, region_O)
        if kl > cut:
            d5 = D[(sd, cut)]
            p["rho_B_cut"], p["rho_O_cut"] = p[f"rho_B_{cut}"], p[f"rho_O_{cut}"]
            p["a_B"] = rms(d5, region_B) / rms(d7, region_B)
            p["a_O"] = rms(d5, region_O) / rms(d7, region_O)
            for name, m in (("B", region_B), ("O", region_O), ("S", region_S)):
                p[f"f_{name}"] = float(1 - np.sum((d7 - d5)[m] ** 2) / np.sum(d7[m] ** 2))
            p["worst_ratio_cut_over_last"] = float(d5[WORST] / d7[WORST])
            inc = np.abs(DM[(sd, kl)] - DM[(sd, cut)])
            mask = T(dump(arm, 0, kl, "mask.u8", n)) & 2 > 0
            p["abs_dmodel_increment_cut_to_last_jy"] = {
                "S_in_mask": float(inc[region_S & mask].sum()),
                "mask_off_S": float(inc[mask & ~region_S].sum()),
                "outside_mask": float(inc[~mask].sum()),
            }
        summ[f"pair{sd}"] = p
    A["summary"] = summ
    A["_D_last"] = {sd: D[(sd, kl)] for sd in (1, 5)}
    out["arms"][arm] = A

if "c3" in out["arms"]:
    h = {}
    for sd in (1, 5):
        a1, a3 = out["arms"]["c1"]["_D_last"][sd], out["arms"]["c3"]["_D_last"][sd]
        h[f"pair{sd}"] = {
            "rms_B_ratio": rms(a3, region_B) / rms(a1, region_B),
            "rms_O_ratio": rms(a3, region_O) / rms(a1, region_O),
            "max_ratio": float(np.max(np.abs(a3)) / np.max(np.abs(a1))),
        }
    h["mean_rms_B_ratio"] = float(np.mean([h[f"pair{sd}"]["rms_B_ratio"] for sd in (1, 5)]))
    h["mean_rms_O_ratio"] = float(np.mean([h[f"pair{sd}"]["rms_O_ratio"] for sd in (1, 5)]))
    out["h3_arm"] = h
for A in out["arms"].values():
    A.pop("_D_last")
OUT.write_text(json.dumps(out, indent=1))
print(json.dumps({k: v for k, v in out.items() if k != "arms"}, indent=1))
for arm, A in out["arms"].items():
    print(arm, json.dumps(A["controls"]))
    for r in A["cycles"]:
        print(arm, r["cycle"], f"p99 {r['std_p99_sigma']:.3f} max {r['std_max_sigma']:.2f}",
              " ".join(f"s{sd}: B {q['rms_B_sigma']:.3f} O {q['rms_O_sigma']:.3f} max {q['max_abs_sigma']:.1f} w {q['worst_pixel_sigma']:.1f}"
                       for sd, q in r["pairs"].items()))
    print(arm, json.dumps(A["summary"]))
