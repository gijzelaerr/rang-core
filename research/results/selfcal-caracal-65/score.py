# SPDX-License-Identifier: MIT
"""#65 scorer, the same code for every arm (research/selfcal-caracal-65.md section 5).

Runs in a venv with the rang wheel, python-casacore, astropy and numpy (public PyPI).

    python score.py gains ARM STORE SOLINT BASE_MS OUT.npz [--plant-phase DEG]
    python score.py c1 BASE_MS RUN_MS GAINS.npz OUT.json
    python score.py mask SCORE_MS GAINS.npz [GAINS.npz ...]
    python score.py resid SCORE_MS GAINS.npz|none
    python score.py rms FITS RADIUS_DEG
    python score.py final IMG_PREFIX_R IMG_PREFIX_O SOURCES.json OUT.json [--plant-flux F]
    python score.py report SCORE_DIR OUT.json

`gains` evaluates an arm's final-round gains on every channel of the base and
on the scorer's own time bins (index of the unique time in its scan // SOLINT, the
bins both tools use); `c1` is check C1; `mask` ORs the cells whose gain is invalid
in any arm into the score MS's FLAG (one common cell set); `resid` writes
SCORE_DATA = V / (g_p g_q*) - MODEL_DATA (XX, YY; cross hands 0) on the scored
channels, or V - MODEL_DATA with `none`; `rms` is the standard deviation and the
robust rms within a radius of a FITS image's centre; `final` gives Q2 and Q3 from
two arms' final MFS images; `report` collects the numbers into the decision rows.
"""

import json
import sys
from pathlib import Path

import numpy as np

SB_MOD = (4, 5)
A_MOD = (0, 1, 2, 7)
CHUNK = 20000
SEED = 65


def _pt():
    from casacore import tables as pt

    return pt


def time_bins(time, scan, solint):
    """Per row: the bin index (scan by scan, unique times // solint, in order)."""
    out = np.empty(len(time), np.int64)
    offset = 0
    for s in np.unique(scan):
        k = scan == s
        ut, inv = np.unique(time[k], return_inverse=True)
        b = np.arange(len(ut)) // int(solint)
        out[k] = offset + b[inv]
        offset += int(b.max()) + 1
    return out


def read_gains(store):
    """(gains (bin, chan, ant, hand), valid (bin, chan, ant), gain_time, gain_freq)
    of the single term in a QuartiCal-format gain store (rang's or QuartiCal's)."""
    from rang.formats import quartical_store

    terms = quartical_store.read(Path(store))
    if len(terms) != 1:
        raise SystemExit(f"{store}: expected one term, found {sorted(terms)}")
    (parts,) = terms.values()
    parts = sorted(parts, key=lambda p: float(np.asarray(p["gain_time"])[0]))
    g, v, t = [], [], []
    for p in parts:
        full = p.gains_2x2()[:, :, :, 0]  # (time, freq, ant, 2, 2)
        g.append(np.stack([full[..., 0, 0], full[..., 1, 1]], -1))
        fl = np.asarray(p["gain_flags"])[:, :, :, 0] != 0
        v.append(~fl & np.isfinite(g[-1]).all(-1))
        t.append(np.asarray(p["gain_time"], float))
    return (np.concatenate(g), np.concatenate(v), np.concatenate(t),
            np.asarray(parts[0]["gain_freq"], float))  # fmt: skip


def cmd_gains(arm, store, solint, base, out, *opts):
    pt = _pt()
    g, valid, gt, gf = read_gains(store)
    t = pt.table(str(base), ack=False)
    time, scan = t.getcol("TIME"), t.getcol("SCAN_NUMBER")
    t.close()
    freq = pt.table(str(Path(base) / "SPECTRAL_WINDOW"), ack=False).getcell(
        "CHAN_FREQ", 0
    )
    bins = time_bins(time, scan, solint)
    nb = int(bins.max()) + 1
    info = {"arm": arm, "store": str(store), "store_shape": list(g.shape),
            "bins": nb, "chan": len(freq)}  # fmt: skip
    if g.shape[0] != nb:
        raise SystemExit(f"{arm}: {g.shape[0]} gain bins, the scorer has {nb}")
    if g.shape[1] == len(freq):
        info["freq_match_hz"] = float(np.abs(gf - freq).max())
    else:
        raise SystemExit(
            f"{arm}: gains on {g.shape[1]} frequencies, the MS has {len(freq)}; "
            "evaluate the delay and offset (amendment needed)"
        )
    # Bin centres must fall inside the scorer's bins.
    centre = np.array([time[bins == b].mean() for b in range(nb)])
    info["bin_time_offset_s"] = float(np.abs(centre - gt).max())
    g, valid, info["delay_model"] = held_out_gains(g, valid, freq)
    if "--plant-phase" in opts:
        deg = float(opts[opts.index("--plant-phase") + 1])
        rng = np.random.default_rng(SEED)
        phi = np.deg2rad(rng.normal(0.0, deg, size=(g.shape[2], 2)))
        g = g * np.exp(1j * phi)[None, None]
        info["planted_phase_deg"] = deg
    np.savez(out, gains=g, valid=valid, bins=bins, freq=freq)
    print(json.dumps(info))


def held_out_gains(g, valid, freq, tol=1e-6):
    """Amendment 1 (smoke): neither store holds usable gains at flagged
    channels (B), so each (interval, antenna, hand)'s phase offset and delay are
    rebuilt from the valid A channels (phase = c0 + c1 nu, unwrapped over the
    valid A channels in order) and evaluated on every B channel; amplitudes 1
    (both terms are phase only). The fit must reproduce the valid A phases to
    `tol` rad, else the interval is invalid on B. A channels keep the store's
    values and flags."""
    ch = np.arange(len(freq))
    a_set = np.isin(ch % 8, A_MOD)
    b_set = ~a_set
    amp_dev = float(np.abs(np.abs(g[:, a_set][valid[:, a_set]]) - 1).max())
    g = g.copy()
    valid = valid.copy()
    valid[:, b_set] = False
    worst, fitted, refused = 0.0, 0, 0
    for b in range(g.shape[0]):
        for a in range(g.shape[2]):
            k = a_set & valid[b, :, a]
            if k.sum() < 2:
                continue
            ok = True
            new = np.empty((b_set.sum(), 2), complex)
            for h in range(2):
                ph = np.unwrap(np.angle(g[b, k, a, h]))
                c = np.polyfit(freq[k], ph, 1)
                err = float(np.abs(np.polyval(c, freq[k]) - ph).max())
                worst = max(worst, err)
                ok &= err <= tol
                new[:, h] = np.exp(1j * np.polyval(c, freq[b_set]))
            if ok:
                g[b, b_set, a] = new
                valid[b, b_set, a] = True
                fitted += 1
            else:
                refused += 1
    return g, valid, {"intervals_fitted": fitted, "intervals_refused": refused,
                      "max_fit_residual_rad": worst,
                      "max_amplitude_deviation_on_a": amp_dev}  # fmt: skip


def _load(npz):
    z = np.load(npz)
    return z["gains"], z["valid"], z["bins"]


def correct(v, g, valid, bins, a1, a2, chans):
    """V / (g_p g_q*) on XX and YY for the rows' channels `chans`; invalid -> nan."""
    gs, vs = g[:, chans], valid[:, chans]  # (bin, chan, ant, hand), (bin, chan, ant)
    gp, gq = gs[bins, :, a1], gs[bins, :, a2]  # (row, chan, hand)
    ok = vs[bins, :, a1] & vs[bins, :, a2]
    out = v.astype(np.complex128)
    out[..., 0] = v[..., 0] / (gp[..., 0] * np.conj(gq[..., 0]))
    out[..., 3] = v[..., 3] / (gp[..., 1] * np.conj(gq[..., 1]))
    out[~ok] = np.nan
    return out


def cmd_c1(base, run, gains, out):
    pt = _pt()
    g, valid, bins = _load(gains)
    tb, tr = pt.table(str(base), ack=False), pt.table(str(run), ack=False)
    n = tb.nrows()
    nchan = g.shape[1]
    chans = np.flatnonzero(np.isin(np.arange(nchan) % 8, A_MOD))
    rel = []
    for start in np.linspace(0, n - 1000, 20).astype(int):
        a1 = tb.getcol("ANTENNA1", start, 1000)
        a2 = tb.getcol("ANTENNA2", start, 1000)
        v = tb.getcol("DATA", start, 1000)[:, chans]
        c = tr.getcol("CORRECTED_DATA", start, 1000)[:, chans]
        f = tr.getcol("FLAG", start, 1000)[:, chans]
        mine = correct(v, g, valid, bins[start : start + 1000], a1, a2, chans)
        for k in (0, 3):
            ok = ~f[..., k] & np.isfinite(mine[..., k]) & (np.abs(c[..., k]) > 0)
            rel.append(np.abs(mine[..., k][ok] - c[..., k][ok]) / np.abs(c[..., k][ok]))
    rel = np.concatenate(rel)
    res = {"cells": int(rel.size), "median_rel": float(np.median(rel)),
           "p99_rel": float(np.percentile(rel, 99)), "pass": bool(np.median(rel) <= 1e-4)}  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res))


def _scored(nchan):
    return np.flatnonzero(np.isin(np.arange(nchan) % 8, SB_MOD))


def cmd_mask(score, *gainfiles):
    pt = _pt()
    loaded = [_load(f) for f in gainfiles]
    t = pt.table(str(score), readonly=False, ack=False)
    n = t.nrows()
    nchan = loaded[0][0].shape[1]
    chans = _scored(nchan)
    added = total = 0
    for start in range(0, n, CHUNK):
        k = min(CHUNK, n - start)
        a1 = t.getcol("ANTENNA1", start, k)
        a2 = t.getcol("ANTENNA2", start, k)
        f = t.getcol("FLAG", start, k)
        bad = np.zeros((k, len(chans)), bool)
        for _g, valid, bins in loaded:
            vs, b = valid[:, chans], bins[start : start + k]
            bad |= ~(vs[b, :, a1] & vs[b, :, a2])
        sub = f[:, chans]
        before = sub.all(-1)
        sub[bad] = True
        added += int((sub.all(-1) & ~before).sum())
        total += int((~before).sum())
        f[:, chans] = sub
        t.putcol("FLAG", f, start, k)
    t.close()
    print(json.dumps({"scored_cells_unflagged_before": total, "flagged_by_gains": added,
                      "fraction": added / max(total, 1)}))  # fmt: skip


def cmd_resid(score, gains):
    pt = _pt()
    t = pt.table(str(score), readonly=False, ack=False)
    if "SCORE_DATA" not in t.colnames():
        desc = t.getcoldesc("DATA")
        desc["name"] = "SCORE_DATA"
        dm = dict(t.getdminfo("DATA"))
        dm.pop("COLUMNS", None)
        dm["NAME"] = "score_data_dm"
        t.addcols(pt.maketabdesc([pt.makecoldesc("SCORE_DATA", desc)]), dm)
    n = t.nrows()
    nchan = t.getcell("DATA", 0).shape[0]
    chans = _scored(nchan)
    if gains != "none":
        g, valid, bins = _load(gains)
    for start in range(0, n, CHUNK):
        k = min(CHUNK, n - start)
        v = t.getcol("DATA", start, k)[:, chans]
        m = t.getcol("MODEL_DATA", start, k)[:, chans]
        if gains != "none":
            a1 = t.getcol("ANTENNA1", start, k)
            a2 = t.getcol("ANTENNA2", start, k)
            v = correct(v, g, valid, bins[start : start + k], a1, a2, chans)
        r = np.zeros((k, nchan, 4), np.complex64)
        res = v - m
        res[..., 1:3] = 0
        r[:, chans] = np.nan_to_num(res)
        t.putcol("SCORE_DATA", r, start, k)
    t.close()
    print(json.dumps({"score_ms": str(score), "gains": gains}))


def _image(path):
    from astropy.io import fits

    with fits.open(path) as h:
        hd = h[0].header
        d = np.asarray(h[0].data, float).squeeze()
    return d, hd


def _radius_mask(d, hd, radius_deg):
    ny, nx = d.shape
    y, x = np.mgrid[:ny, :nx]
    pix = abs(hd["CDELT1"])
    r = np.hypot(x - (hd["CRPIX1"] - 1), y - (hd["CRPIX2"] - 1)) * pix
    return r <= radius_deg


def rms(path, radius_deg):
    d, hd = _image(path)
    v = d[_radius_mask(d, hd, radius_deg) & np.isfinite(d)]
    mad = np.median(np.abs(v - np.median(v)))
    return {"std": float(v.std()), "robust": float(1.4826 * mad), "pixels": int(v.size)}


def cmd_rms(path, radius_deg):
    print(json.dumps(rms(path, float(radius_deg))))


def aperture_flux(d, hd, ra, dec):
    from astropy.wcs import WCS

    w = WCS(hd).celestial
    x, y = (float(c) for c in w.world_to_pixel_values(ra, dec))
    pix = abs(hd["CDELT1"])
    bmaj, bmin = hd["BMAJ"] / pix, hd["BMIN"] / pix
    area = np.pi / (4 * np.log(2)) * bmaj * bmin
    ny, nx = d.shape
    r0 = int(np.ceil(4 * bmaj)) + 2
    xi, yi = round(x), round(y)
    if not (r0 <= xi < nx - r0 and r0 <= yi < ny - r0):
        return None, None
    sub = d[yi - r0 : yi + r0 + 1, xi - r0 : xi + r0 + 1]
    yy, xx = np.mgrid[-r0 : r0 + 1, -r0 : r0 + 1]
    rr = np.hypot(xx + xi - x, yy + yi - y)
    ap = rr <= 1.5 * bmaj
    ann = (rr >= 3 * bmaj) & (rr <= 4 * bmaj)
    bg = np.median(sub[ann])
    flux = (sub[ap].sum() - bg * ap.sum()) / area
    peak = float(sub[rr <= 2].max())
    return float(flux), peak


def cmd_final(pre_r, pre_o, sources, out, *opts):
    plant = (
        float(opts[opts.index("--plant-flux") + 1]) if "--plant-flux" in opts else 1.0
    )
    res = {}
    imgs = {}
    for arm, pre in (("R", pre_r), ("O", pre_o)):
        q2 = rms(f"{pre}-MFS-residual.fits", 1.0)
        d, hd = _image(f"{pre}-MFS-image.fits")
        if arm == "R":
            d = d * plant
        m = _radius_mask(d, hd, 1.0)
        res[arm] = {"q2_robust_rms": q2["robust"], "q2_std": q2["std"],
                    "peak": float(np.nanmax(d[m])),
                    "beam_arcsec": [hd["BMAJ"] * 3600, hd["BMIN"] * 3600]}  # fmt: skip
        res[arm]["dynamic_range"] = res[arm]["peak"] / q2["robust"]
        imgs[arm] = (d, hd)
    src = json.loads(Path(sources).read_text())
    src = src["sources"] if isinstance(src, dict) else src
    rows = []
    for s in src:
        ra, dec = s["ra_deg"], s["dec_deg"]
        fo, po = aperture_flux(*imgs["O"], ra, dec)
        fr, _ = aperture_flux(*imgs["R"], ra, dec)
        if fo is None or fr is None:
            continue
        used = po >= 10 * res["O"]["q2_robust_rms"]
        rows.append({"ra": ra, "dec": dec, "flux_O": fo, "flux_R": fr, "peak_O": po,
                     "used": bool(used), "ratio": fr / fo if fo else None,
                     "peak_D": s.get("d_peak_jy")})  # fmt: skip
    used = [r for r in rows if r["used"] and r["ratio"] is not None]
    ratios = np.array([r["ratio"] for r in used])
    res["q2_ratio"] = res["R"]["q2_robust_rms"] / res["O"]["q2_robust_rms"]
    res["dr_ratio"] = res["R"]["dynamic_range"] / res["O"]["dynamic_range"]
    res["q3_used"] = len(used)
    if len(used) >= 10:
        med = float(np.median(ratios))
        res["q3_median_ratio"] = med
        res["q3_robust_scatter"] = float(1.4826 * np.median(np.abs(ratios - med)))
    else:
        res["q3_median_ratio"] = None
        res["q3"] = "not checked (fewer than 10 sources used)"
    res["sources"] = rows
    res["plant_flux"] = plant
    Path(out).write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "sources"}))


def cmd_expand(pre, out, n, base):
    """Amendment 1: the final model's three planes (WSClean/GeMClean
    `-fit-spectral-pol 2`, so linear in frequency per pixel) are fitted per pixel
    and evaluated at the mean frequency of each of `n` equal channel groups (as
    WSClean's -channels-out n divides the MS's channels); written as
    `<out>-NNNN-model.fits` for `wsclean -predict -channels-out n`."""
    from astropy.io import fits

    pt = _pt()
    n = int(n)
    freq = pt.table(str(Path(base) / "SPECTRAL_WINDOW"), ack=False).getcell(
        "CHAN_FREQ", 0
    )
    planes, nu, heads = [], [], []
    for k in range(3):
        with fits.open(f"{pre}-{k:04d}-model.fits") as h:
            planes.append(np.asarray(h[0].data, np.float64))
            nu.append(float(h[0].header["CRVAL3"]))
            heads.append(h[0].header.copy())
    p = np.stack(planes)
    nu = np.array(nu)
    x = (nu - nu.mean()).reshape((3,) + (1,) * (p.ndim - 1))
    slope = (p * x).sum(0) / (x**2).sum()
    mean = p.mean(0)
    linear_residual = float(np.abs(p - (mean + slope * x)).max())
    for j, g in enumerate(np.array_split(np.arange(len(freq)), n)):
        f = float(freq[g].mean())
        img = (mean + slope * (f - nu.mean())).astype(np.float32)
        hd = heads[1].copy()
        hd["CRVAL3"] = f
        hd["CDELT3"] = float(freq[g[-1]] - freq[g[0]] + (freq[1] - freq[0]))
        fits.writeto(f"{out}-{j:04d}-model.fits", img, hd, overwrite=True)
    print(json.dumps({"planes_freq_hz": nu.tolist(), "groups": n,
                      "max_linear_fit_residual_jy": linear_residual,
                      "model_sum_jy": [float(q.sum()) for q in planes]}))  # fmt: skip


def word(ratio, lo=0.80, hi=1.20):
    """E3's words for a measure where lower is better (ratio R / O)."""
    if ratio is None:
        return "not checked"
    if ratio < lo:
        return "better"
    if ratio <= hi:
        return "comparable"
    return "worse"


if __name__ == "__main__":
    verb, *args = sys.argv[1:]
    cmds = {"gains": cmd_gains, "c1": cmd_c1, "mask": cmd_mask, "resid": cmd_resid,
            "rms": cmd_rms, "final": cmd_final, "expand": cmd_expand}  # fmt: skip
    cmds[verb](*args)
