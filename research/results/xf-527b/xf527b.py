# SPDX-License-Identifier: MIT
"""Issue #527 on the reporter's visibilities (research/xf-527b.md).

    python -I xf527b.py ROOT [--out DIR] BLOCK [BLOCK ...]

ROOT holds `in/<block>/ms` (the reporter's raw avg32 MS, copied) and
`in/<block>/tables/{K,G,B,Gpol,Kcross,Df,Xf}`. Writes `ROOT/work/<block>/`
(per-channel npz, the arms' Xf tables) and `ROOT/work/<block>.json` (the
compact record); `--out DIR` writes to DIR instead of `ROOT/work`. Nothing
is written into `in/`.

Arms (all with the reporter's Xf settings: preapply K G B Gpol Kcross,
solint inf, combine scan, uvrange >150, receptor angle -90 deg, frame casa,
average_time, SIGMA weights):
  nrao        the `nrao` model (rang.calmodels.NRAO_XCAL), as the run
  nrao_calwt  the same with calwt (CASA's solve weights, xf_calwt)
  scan<N>     the `nrao` arm on one scan (the per-scan projection)
  rm          per-scan model: nrao I and p, chi0 + RM lambda^2 fitted to the
              data in the upper band only
  chi0        per-scan model: chi0 from the same fit, RM 0
"""

import copy
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np

from rang import cal_pol, calmodels
from rang.core_ms import open_table
from rang.formats import caltable

C = 299792458.0
BLOCKS = {
    # source, observed flip (xf-flip-527 table 1, MHz), lower window, interp
    "1674958555": ("3C286", 702.0, None, "linear"),
    "1697172839": ("3C138", 848.4, (760.0, 828.0), "linearvalid"),
    "1698562253": ("3C286", 731.2, None, "linearvalid"),
    "1700804152": ("3C286", 746.6, None, "linear"),
}
RECEPTOR = float(np.deg2rad(-90.0))
PRE = ["K", "G", "B", "Gpol", "Kcross"]


def wrap(a, period=360.0):
    return (np.asarray(a) + period / 2) % period - period / 2


def corr_types(ms):
    with open_table(Path(ms) / "POLARIZATION") as t:
        return [int(c) for c in t.getcol("CORR_TYPE")[0]]


def rows_meta(ms):
    with open_table(ms) as t:
        return {
            "SCAN_NUMBER": np.asarray(t.getcol("SCAN_NUMBER")),
            "TIME": np.asarray(t.getcol("TIME")),
            "FIELD_ID": np.asarray(t.getcol("FIELD_ID")),
        }


def freqs(ms):
    with open_table(Path(ms) / "SPECTRAL_WINDOW") as t:
        return np.asarray(t.getcol("CHAN_FREQ")[0], float)


def model_rows(stokes_by_row, ctypes):
    """(nrow, nchan, 4) complex64 correlations from (nrow or 1, nchan, 4) Stokes."""
    return np.ascontiguousarray(
        calmodels.correlations(stokes_by_row, ctypes), np.complex64
    )


def nrao_stokes(src, nu):
    return calmodels.caracal_xcal(src).stokes(nu)


def angle_stokes(src, nu, chi_rad):
    """nrao I and p, angle `chi_rad` (nchan,) instead of the model's."""
    s = nrao_stokes(src, nu).copy()
    p = np.hypot(s[:, 1], s[:, 2]) / s[:, 0]
    s[:, 1] = p * s[:, 0] * np.cos(2 * chi_rad)
    s[:, 2] = p * s[:, 0] * np.sin(2 * chi_rad)
    got = 0.5 * np.arctan2(s[:, 2], s[:, 1])
    assert np.max(np.abs(wrap(np.rad2deg(got - chi_rad), 180.0))) < 1e-6
    return s


def tables(root, b, names):
    return [caltable.read(root / "in" / b / "tables" / n) for n in names]


def solve(ms, model, tabs, interp, **kw):
    t0 = time.perf_counter()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        table, sol, ld = cal_pol.xf(
            ms, field_id=0, solint="inf", combine="scan", uvrange=">150",
            gaintable=tabs, interp=interp, receptor_angle=RECEPTOR,
            frame="casa", model=model, weight_column=None, average_time=True,
            **kw,
        )  # fmt: skip
    jumps = [str(w.message) for w in caught if w.category is cal_pol.XfBranchJump]
    return table, sol, jumps, time.perf_counter() - t0


def flip_channel(nu_mhz, snr, ok, lo=640.0, hi=900.0, width=8.0):
    """The minimum of the running-median SNR (xf-flip-527's flip finder)."""
    sel = np.flatnonzero(ok & (nu_mhz >= lo) & (nu_mhz <= hi))
    med = np.array([
        np.median(snr[sel[np.abs(nu_mhz[sel] - nu_mhz[c]) <= width / 2]]) for c in sel
    ])  # fmt: skip
    k = int(np.argmin(med))
    return float(nu_mhz[sel[k]]), float(med[k])


def line_fit(nu_mhz, x, w, sel):
    """Phase a + b (nu - 800 MHz) (deg) maximising the weighted coherence of
    x over `sel`: a grid in b, then a fine step."""
    xs, ws, f = x[sel], w[sel], nu_mhz[sel] - 800.0
    best = None
    for grid in (np.arange(-3.0, 3.0, 0.01), None):
        if grid is None:
            grid = np.arange(best[1] - 0.01, best[1] + 0.01, 0.0002)
        z = np.array([np.sum(ws * xs * np.exp(-1j * np.deg2rad(b * f))) for b in grid])
        k = int(np.argmax(np.abs(z)))
        best = (np.abs(z[k]) / np.sum(ws * np.abs(xs)), grid[k], np.rad2deg(np.angle(z[k])))
    coh, b, a = best
    return {"a_deg": float(a), "b_deg_per_mhz": float(b), "coherence": float(coh)}


def line_at(fit, nu_mhz):
    return fit["a_deg"] + fit["b_deg_per_mhz"] * (nu_mhz - 800.0)


def off_branch(x, ok, line_deg, sel):
    d = np.abs(wrap(np.rad2deg(np.angle(x)) - line_deg))
    s = sel & ok
    return float(np.mean(d[s] > 90.0)) if s.any() else None, int(s.sum())


def xf_record(name, sol, jumps, wall, nu_mhz, line, lower, upper):
    x, ok = sol.x[0], sol.ok[0]
    snr = np.where(sol.err[0] > 0, 1.0 / np.where(sol.err[0] > 0, sol.err[0], 1), 0)
    frac, n = off_branch(x, ok, line_at(line, nu_mhz), lower)
    up, nu_up = off_branch(x, ok, line_at(line, nu_mhz), upper)
    moved, flipped = cal_pol.continuous_branch(sol.x, sol.ok, sol.err)
    cfrac, _ = off_branch(moved[0], ok, line_at(line, nu_mhz), lower)
    fmhz, fsnr = flip_channel(nu_mhz, snr, ok)
    return {
        "arm": name,
        "wall_s": round(wall, 1),
        "flagged_fraction": float(1 - ok.mean()),
        "lower_off_branch": frac,
        "lower_channels": n,
        "upper_off_branch": up,
        "snr_min_mhz": fmhz,
        "snr_min": round(fsnr, 2),
        "default_check_warnings": jumps,
        "continuous_moves": int(flipped.sum()),
        "continuous_lower_off_branch": cfrac,
    }


def basis(ctypes, nrow_angles):
    """Rotated (feed-frame) correlations of unit I, Q, U, V per row."""
    out = []
    for s in np.eye(4):
        e = model_rows(s[None, None, :], ctypes)  # (1, 1, 4)
        e = np.broadcast_to(e, (len(nrow_angles[0]), 1, 4))
        out.append(cal_pol.rotate(e, *nrow_angles)[:, 0, :].astype(np.complex128))
    return np.stack(out, axis=-1)  # (row, 4 corr, 4 stokes)


def stokes_fit(ld, scans, scan_ids):
    """Per scan and channel I, Q, U, V (sky frame, rang's rotate) by weighted
    least squares over rows and correlations."""
    ctypes = corr_types(ld.ms)
    e = basis(ctypes, ld.angles)  # (row, corr, k)
    g = np.real(np.conj(e)[:, :, :, None] * e[:, :, None, :])  # (row, p, k, l)
    w = np.where(ld.flag | ld.flag_row[:, None, None], 0.0, ld.weights).astype(np.float64)
    out = np.full((len(scan_ids), ld.data.shape[1], 4), np.nan)
    for i, s in enumerate(scan_ids):
        r = np.flatnonzero(scans == s)
        n = np.einsum("rcp,rpkl->ckl", w[r], g[r], optimize=True)
        b = np.real(np.einsum("rcp,rpk->ck", w[r] * ld.data[r], np.conj(e[r]), optimize=True))
        good = np.linalg.det(n) > 0
        out[i, good] = np.linalg.solve(n[good], b[good][..., None])[..., 0]
    return out


def chi_fit(nu, stokes, sel, chi_ref_deg):
    """chi0 + RM lambda^2 over channels `sel` (8 MHz medians), chi unwrapped
    mod 180 around `chi_ref_deg`; returns the fit and its covariance."""
    lam2 = (C / nu) ** 2
    chi = np.rad2deg(0.5 * np.arctan2(stokes[:, 2], stokes[:, 1]))
    good = sel & np.isfinite(chi) & (stokes[:, 0] > 0)
    nu_mhz = nu / 1e6
    edges = np.arange(nu_mhz[good].min(), nu_mhz[good].max() + 8, 8.0)
    xs, ys = [], []
    for lo in edges:
        m = good & (nu_mhz >= lo) & (nu_mhz < lo + 8)
        if m.sum() < 4:
            continue
        xs.append(np.median(lam2[m]))
        # circular (mod 180) median about the reference
        ys.append(chi_ref_deg + np.median(wrap(chi[m] - chi_ref_deg, 180.0)))
    xs, ys = np.array(xs), np.array(ys)
    # unwrap along lambda^2 from the shortest wavelength
    order = np.argsort(xs)
    xs, ys = xs[order], ys[order]
    for k in range(1, len(ys)):
        ys[k] = ys[k - 1] + wrap(ys[k] - ys[k - 1], 180.0)
    a = np.vstack([np.ones_like(xs), xs]).T
    coef, *_ = np.linalg.lstsq(a, ys, rcond=None)
    res = ys - a @ coef
    dof = max(len(ys) - 2, 1)
    cov = np.linalg.inv(a.T @ a) * float(res @ res) / dof
    return {
        "chi0_deg": float(coef[0]),
        "rm_rad_m2": float(np.deg2rad(coef[1])),
        "rms_deg": float(np.sqrt(np.mean(res**2))),
        "bins": len(ys),
        "cov": cov.tolist(),
        "lam2_range": [float(xs.min()), float(xs.max())],
    }, chi


def predict(fit, nu):
    lam2 = (C / nu) ** 2
    pred = fit["chi0_deg"] + np.rad2deg(fit["rm_rad_m2"]) * lam2
    cov = np.array(fit["cov"])
    a = np.vstack([np.ones_like(lam2), lam2]).T
    sig = np.sqrt(np.einsum("ck,kl,cl->c", a, cov, a))
    return pred, sig


def run(root, b, outdir):
    src, flip, lower_win, interp1 = BLOCKS[b]
    ms = root / "in" / b / "ms"
    work = outdir / b
    work.mkdir(parents=True, exist_ok=True)
    nu = freqs(ms)
    nu_mhz = nu / 1e6
    ctypes = corr_types(ms)
    meta = rows_meta(ms)
    scans = meta["SCAN_NUMBER"]
    scan_ids = sorted(int(s) for s in np.unique(scans))
    nrow = len(scans)
    interp = [interp1] * 4 + ["nearest"]
    tabs = tables(root, b, PRE)
    rec = {"block": b, "source": src, "flip_tables_mhz": flip, "scans": scan_ids,
           "rows": nrow, "corr_types": ctypes}  # fmt: skip

    stored = caltable.read(root / "in" / b / "tables" / "Xf")
    sp = np.asarray(stored.main["CPARAM"][0])[:, 0]
    sflag = np.asarray(stored.main["FLAG"][0])[:, 0]
    serr = np.asarray(stored.main["PARAMERR"][0])[:, 0]

    m_nrao = np.broadcast_to(model_rows(nrao_stokes(src, nu)[None], ctypes), (nrow, len(nu), 4))
    arms = {}
    table, sol, jumps, wall = solve(ms, m_nrao, tabs, interp)
    arms["nrao"] = (table, sol, jumps, wall)
    lower = (
        (nu_mhz >= lower_win[0]) & (nu_mhz <= lower_win[1])
        if lower_win
        else (nu_mhz >= flip - 100) & (nu_mhz <= flip - 20)
    )
    upper = nu_mhz >= flip + 40
    x0, ok0 = sol.x[0], sol.ok[0]
    snr0 = np.where(sol.err[0] > 0, 1 / np.where(sol.err[0] > 0, sol.err[0], 1), 0)
    line = line_fit(nu_mhz, x0, snr0**2, upper & ok0)
    rec["upper_line"] = line

    # step 0: the anchor against the stored table
    s_snr = np.where(serr > 0, 1 / np.where(serr > 0, serr, 1), 0)
    s_flip = flip_channel(nu_mhz, s_snr, ~sflag)
    n_flip = flip_channel(nu_mhz, snr0, ok0)
    both = ok0 & ~sflag
    dphi = wrap(np.rad2deg(np.angle(x0 * np.conj(sp))))
    rec["anchor"] = {
        "stored_flip_mhz": s_flip[0], "new_flip_mhz": n_flip[0],
        "flip_shift_mhz": round(n_flip[0] - s_flip[0], 3),
        "median_abs_dphase_vs_stored_deg": float(np.median(np.abs(dphi[both]))),
        "frac_vs_stored_gt90": float(np.mean(np.abs(dphi[both]) > 90)),
        "stored_lower_off_branch": off_branch(sp, ~sflag, line_at(line, nu_mhz), lower)[0],
    }  # fmt: skip

    table, sol_c, jumps, wall = solve(ms, m_nrao, tabs, interp, calwt=True)
    arms["nrao_calwt"] = (table, sol_c, jumps, wall)

    # step 2: per-scan projection (the nrao arm on one scan)
    per_scan = {}
    for s in scan_ids:
        m_s = np.broadcast_to(m_nrao[:1], (int((scans == s).sum()), len(nu), 4))
        _, ssol, sj, sw = solve(ms, m_s, tabs, interp, scan=[s])
        x, ok = ssol.x[0], ssol.ok[0]
        snr = np.where(ssol.err[0] > 0, 1 / np.where(ssol.err[0] > 0, ssol.err[0], 1), 0)
        rot = x * np.exp(-1j * np.deg2rad(line_at(line, nu_mhz)))
        proj = snr * rot  # S up to a positive scale: Re > 0 on the upper branch
        per_scan[s] = proj
        frac, _ = off_branch(x, ok, line_at(line, nu_mhz), lower)
        # where Re(S) changes sign, scanning down from the upper band
        sign = np.sign(proj.real)
        cross = [
            float(nu_mhz[c]) for c in range(len(nu) - 1)
            if ok[c] and ok[c + 1] and sign[c] != sign[c + 1] and 600 <= nu_mhz[c] <= 950
        ]  # fmt: skip
        arms[f"scan{s}"] = (None, ssol, sj, sw)
        rec.setdefault("per_scan", {})[str(s)] = {
            "lower_off_branch": frac,
            "re_s_sign_changes_mhz_600_950": cross[:20],
            "n_sign_changes": len(cross),
        }

    # step 3: the angle from the data, with the upper-band line as Xf
    xline = copy.deepcopy(arms["nrao"][0])
    lv = np.exp(1j * np.deg2rad(line_at(line, nu_mhz))).astype(np.complex64)
    for r in range(len(xline.main["CPARAM"])):
        xline.main["CPARAM"][r] = np.asarray(lv[:, None], np.complex64)
        xline.main["FLAG"][r] = np.zeros((len(nu), 1), bool)
    dtabs = tables(root, b, ["K", "G", "B", "Gpol", "Kcross", "Df"]) + [xline]
    dinterp = [interp1] * 4 + ["nearest", "nearest", "nearest"]
    t0 = time.perf_counter()
    ld = cal_pol.load(
        ms, field_id=0, solved="F", solint="inf", combine="scan", uvrange=">150",
        gaintable=dtabs, interp=dinterp, receptor_angle=RECEPTOR, frame="casa",
        model=m_nrao, weight_column=None,
    )  # fmt: skip
    st = stokes_fit(ld, scans[ld.rows], scan_ids)
    rec["stokes_fit_wall_s"] = round(time.perf_counter() - t0, 1)
    del ld
    chi_ref = 33.0 if src == "3C286" else -9.6
    fits, rows_chi = {}, {}
    lower_all = nu_mhz <= flip - 20
    for i, s in enumerate(scan_ids):
        fit, chi = chi_fit(nu, st[i], upper, chi_ref)
        pred, sig = predict(fit, nu)
        meas = pred + wrap(chi - pred, 180.0)
        good = np.isfinite(chi) & (st[i, :, 0] > 0)
        lw = good & lower
        la = good & lower_all
        # 8 MHz medians for the lower-band comparison (RFI-robust)
        def binned(sel):
            out = []
            for lo in np.arange(nu_mhz[sel].min(), nu_mhz[sel].max() + 8, 8.0):
                m = sel & (nu_mhz >= lo) & (nu_mhz < lo + 8)
                if m.sum() >= 4:
                    out.append((float(np.median(nu_mhz[m])),
                                float(np.median(wrap(chi[m] - pred[m], 180.0))),
                                float(np.median(sig[m]))))  # fmt: skip
            return out
        bw, ba = binned(lw), binned(la)
        p = np.hypot(st[i, :, 1], st[i, :, 2]) / st[i, :, 0]
        fit.update({
            "lower_window_resid_rms_deg": float(np.sqrt(np.mean([d**2 for _, d, _ in bw]))),
            "lower_window_pred_sigma_deg": float(np.median([s_ for _, _, s_ in bw])),
            "lower_band_resid_rms_deg": float(np.sqrt(np.mean([d**2 for _, d, _ in ba]))),
            "lower_band_bins": [[round(f, 1), round(d, 2), round(s_, 2)] for f, d, s_ in ba],
            "p_upper_median": float(np.nanmedian(p[good & upper])),
            "p_lower_median": float(np.nanmedian(p[lw])),
            "v_over_i_median": float(np.nanmedian(st[i, good, 3] / st[i, good, 0])),
        })  # fmt: skip
        fits[s] = fit
        rows_chi[s] = meas
    rec["chi_fit"] = {str(s): f for s, f in fits.items()}

    # step 4: per-scan model arms
    for name, use_rm in (("rm", True), ("chi0", False)):
        m = np.empty((nrow, len(nu), 4), np.complex64)
        lam2 = (C / nu) ** 2
        for s in scan_ids:
            f = fits[s]
            chi = np.deg2rad(f["chi0_deg"]) + (f["rm_rad_m2"] * lam2 if use_rm else 0.0)
            m[scans == s] = model_rows(angle_stokes(src, nu, chi)[None], ctypes)[0]
        table, sol_a, jumps, wall = solve(ms, m, tabs, interp)
        arms[name] = (table, sol_a, jumps, wall)
        del m

    # post hoc (2026-12-16, after the frozen arms above were read): the angle
    # fitted over the whole band (rm_full), and the measured angle itself,
    # 8 MHz running median (chi_data). Both use the lower band, so they test
    # consistency, not prediction.
    full = ~np.zeros(len(nu), bool)
    for name in ("rm_full", "chi_data"):
        m = np.empty((nrow, len(nu), 4), np.complex64)
        lam2 = (C / nu) ** 2
        for i, s in enumerate(scan_ids):
            if name == "rm_full":
                f, _ = chi_fit(nu, st[i], full, chi_ref)
                rec.setdefault("chi_fit_full", {})[str(s)] = {
                    k: f[k] for k in ("chi0_deg", "rm_rad_m2", "rms_deg", "bins")
                }
                chi = np.deg2rad(f["chi0_deg"]) + f["rm_rad_m2"] * lam2
            else:
                meas = rows_chi[s]
                fin = np.isfinite(meas)
                sm = np.array([
                    np.median(meas[fin & (np.abs(nu_mhz - c) <= 4)])
                    if np.any(fin & (np.abs(nu_mhz - c) <= 4)) else np.nan
                    for c in nu_mhz
                ])  # fmt: skip
                pred, _ = predict(fits[s], nu)
                chi = np.deg2rad(np.where(np.isfinite(sm), sm, pred))
            m[scans == s] = model_rows(angle_stokes(src, nu, chi)[None], ctypes)[0]
        table, sol_a, jumps, wall = solve(ms, m, tabs, interp)
        arms[name] = (table, sol_a, jumps, wall)
        del m

    rec["arms"] = {
        k: xf_record(k, v[1], v[2], v[3], nu_mhz, line, lower, upper)
        for k, v in arms.items()
    }
    # task 3: the transition in the nrao arm and the check's rule
    x, ok = arms["nrao"][1].x[0], arms["nrao"][1].ok[0]
    ph = np.rad2deg(np.angle(x))
    dev = wrap(ph - line_at(line, nu_mhz))
    near = ok & (np.abs(nu_mhz - n_flip[0]) <= 40)
    idx = np.flatnonzero(near)
    steps = np.abs(wrap(np.diff(ph[idx])))
    mid = ok & (np.abs(dev) > 30) & (np.abs(dev) < 150) & (np.abs(nu_mhz - n_flip[0]) <= 40)
    snr = np.where(arms["nrao"][1].err[0] > 0, 1 / np.where(arms["nrao"][1].err[0] > 0, arms["nrao"][1].err[0], 1), 0)
    proj = snr * x * np.exp(-1j * np.deg2rad(line_at(line, nu_mhz)))
    pts = []
    for f0 in np.arange(n_flip[0] - 30, n_flip[0] + 31, 5.0):
        m = ok & (np.abs(nu_mhz - f0) <= 2.5)
        if m.any():
            pts.append([round(float(f0), 1), round(float(np.median(proj.real[m])), 1),
                        round(float(np.median(proj.imag[m])), 1)])  # fmt: skip
    rec["transition"] = {
        "channels_30_150_deg_off_line": int(mid.sum()),
        "width_mhz": float(nu_mhz[mid].max() - nu_mhz[mid].min()) if mid.any() else 0.0,
        "max_adjacent_step_deg": float(steps.max()) if steps.size else None,
        "steps_over_90": int((steps > 90).sum()),
        "re_im_s_5mhz": pts,
    }
    np.savez_compressed(
        work / "xf527b.npz", nu_mhz=nu_mhz, stored=sp, stored_flag=sflag, stored_err=serr,
        stokes=st, chi=np.array([rows_chi[s] for s in scan_ids]),
        **{f"x_{k}": v[1].x[0] for k, v in arms.items()},
        **{f"ok_{k}": v[1].ok[0] for k, v in arms.items()},
        **{f"err_{k}": v[1].err[0] for k, v in arms.items()},
        **{f"s_scan{s}": per_scan[s] for s in scan_ids},
    )  # fmt: skip
    for k in ("nrao", "nrao_calwt", "rm", "chi0"):
        caltable.write(arms[k][0], work / f"Xf_{k}")
    return rec


def main(argv):
    root = Path(argv[0])
    rest = list(argv[1:])
    outdir = root / "work"
    if rest[:1] == ["--out"]:
        outdir = Path(rest[1])
        rest = rest[2:]
    for b in rest:
        t0 = time.perf_counter()
        rec = run(root, b, outdir)
        rec["wall_s"] = round(time.perf_counter() - t0, 1)
        out = outdir / f"{b}.json"
        out.write_text(json.dumps(rec, indent=1), encoding="utf-8")
        print(b, "done", rec["wall_s"], "s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
