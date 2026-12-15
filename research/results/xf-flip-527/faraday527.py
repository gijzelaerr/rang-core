# SPDX-License-Identifier: MIT
"""Issue #527: what puts the Xf branch flip where it is (tables only).

Reads the per-channel JSON of tables527.py (outside the repository), each block's Xf
FIELD/ANTENNA subtables (xcal direction, array position, Xf TIME) and the
reporter's polcheck*.txt (corrected-data chi of the xcal), and writes
faraday527.json:

1. observed flip: the minimum of the Xf SNR (8 MHz running median);
   straight lines through the unwrapped phase on each side (15-130 MHz from
   the flip), their offset at the flip, and the stored phase at the SNR
   minimum against the two lines (the quadrature residual);
2. chi(lambda^2) of the xcal from the corrected polcheck on the bins
   above the flip (the branch the reporter's V913 Sco test supports):
   chi = chi0 + RM lambda^2;
3. the parallactic angle q (rang.cal_pol.parallactic_angle, CASA frame) at
   the xcal scans, psi = q + receptor angle (-90 deg,
   calibrate.polcal.feed_angle_rotation);
4. the sign of CASA's Xf closed-form projection per channel,
   S(nu) = sum_scans w sin(2(chi_model - psi)) sin(2(chi_true(nu) - psi)),
   with chi_model the `nrao` model's constant angle (NRAO_XCAL, rotmeas 0)
   and chi_true from 2.; Xf lands on the other branch where S < 0. The
   predicted flip is S's zero crossing nearest the observed one.

Usage: python -I faraday527.py <bundle dir> <tables527-full.json> <out.json> [mirror]
"""

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from rang import cal_pol, calmodels
from rang.formats import caltable

C = 299792458.0
RECEPTOR_DEG = -90.0
MODEL = {
    "J1331+3030": math.degrees(calmodels.NRAO_XCAL["3C286"]["polangle"][0]),
    "J0521+1638": math.degrees(calmodels.NRAO_XCAL["3C138"]["polangle"][0]),
}
SCAN_S = 600.0  # Xf INTERVAL of the one-scan blocks is 591-596 s


def running_median(f, y, ok, w):
    out = np.full(len(f), np.nan)
    for i in range(len(f)):
        m = ok & (np.abs(f - f[i]) <= w / 2)
        if m.sum() >= 3:
            out[i] = np.median(y[m])
    return out


def side_fit(f, ph, ok, lo, hi):
    m = ok & (f >= lo) & (f < hi)
    ff, pp = f[m], np.unwrap(np.radians(ph[m]))
    a, b = np.polyfit(ff, pp, 1)
    resid = pp - (a * ff + b)
    return a, b, float(np.degrees(np.std(resid))), int(m.sum())


def flip_shape(v):
    f = np.array(v["freq_mhz"])
    ph = np.array(v["phase_deg"])
    snr = np.array(v["snr"])
    ok = np.array(v["ok"])
    sm = running_median(f, snr, ok, 8.0)
    band = ok & (f > 640) & (f < 900) & np.isfinite(sm)
    i0 = np.flatnonzero(band)[np.argmin(sm[band])]
    f0 = float(f[i0])
    lo = side_fit(f, ph, ok, f0 - 130, f0 - 15)
    hi = side_fit(f, ph, ok, f0 + 15, f0 + 130)
    at = lambda fit, x: fit[0] * x + fit[1]
    off = math.degrees(np.angle(np.exp(1j * (at(hi, f0) - at(lo, f0)))))
    z = np.exp(1j * np.radians(ph[i0]))
    q_lo = math.degrees(np.angle(z * np.exp(-1j * at(lo, f0))))
    q_hi = math.degrees(np.angle(z * np.exp(-1j * at(hi, f0))))
    # transition: channels within 20 MHz of f0 more than 30 deg from both lines
    near = ok & (np.abs(f - f0) < 20)
    zz = np.exp(1j * np.radians(ph[near]))
    d_lo = np.abs(np.degrees(np.angle(zz * np.exp(-1j * at(lo, f[near])))))
    d_hi = np.abs(np.degrees(np.angle(zz * np.exp(-1j * at(hi, f[near])))))
    tr = f[near][(d_lo > 30) & (d_hi > 30)]
    side_snr = lambda a, b: float(np.median(snr[ok & (f >= a) & (f < b)]))
    return {
        "flip_mhz": round(f0, 2),
        "snr_min_8mhz": round(float(sm[i0]), 1),
        "snr_median_lower_60_100": round(side_snr(f0 - 100, f0 - 60), 1),
        "snr_median_upper_60_100": round(side_snr(f0 + 60, f0 + 100), 1),
        "slope_deg_per_mhz": [round(math.degrees(lo[0]), 3), round(math.degrees(hi[0]), 3)],
        "fit_rms_deg": [round(lo[2], 1), round(hi[2], 1)],
        "offset_upper_minus_lower_deg": round(off, 1),
        "phase_at_flip_vs_lower_deg": round(q_lo, 1),
        "phase_at_flip_vs_upper_deg": round(q_hi, 1),
        "transition_mhz": [round(float(tr.min()), 2), round(float(tr.max()), 2)] if tr.size else None,
    }  # fmt: skip


def polcheck(path, field):
    """(freq_mhz, chi_deg, p) of `field`'s CORRECTED_DATA section."""
    rows, on = [], False
    for line in Path(path).read_text().splitlines():
        if line.startswith("---"):
            on = field in line and "CORRECTED_DATA" in line
            continue
        if line.startswith("==="):
            on = False
            continue
        if on:
            parts = line.split()
            try:
                vals = [float(x) for x in parts]
            except ValueError:
                continue
            if len(vals) == 5:
                rows.append((vals[0], vals[3], vals[2]))
    return np.array(rows)


def perscan(path, field):
    """{scan: (mjd, rows of (freq_mhz, chi_deg, p))} from polcheck-perscan."""
    out, cur = {}, None
    for line in Path(path).read_text().splitlines():
        m = re.match(
            rf"=== {re.escape(field)} scan (\d+):.*flagged ([0-9.]+), MJD ([0-9.]+)",
            line,
        )
        if m:
            cur = int(m.group(1))
            out[cur] = {
                "mjd": float(m.group(3)),
                "flagged": float(m.group(2)),
                "rows": [],
            }
            continue
        if cur is None:
            continue
        parts = line.split()
        try:
            vals = [float(x) for x in parts]
        except ValueError:
            continue
        if len(vals) == 6 and all(np.isfinite(vals)):
            out[cur]["rows"].append((vals[0], vals[4], vals[3]))
    return out  # fmt: skip


def fit_rm(rows, fmin):
    rows = np.asarray(rows)
    m = rows[:, 0] >= fmin
    lam2 = (C / (rows[m, 0] * 1e6)) ** 2
    chi = np.degrees(np.unwrap(np.radians(rows[m, 1]) * 2) / 2)
    a, b = np.polyfit(lam2, chi, 1)
    res = chi - (a * lam2 + b)
    return {
        "chi0_deg": round(float(b), 2),
        "rm_rad_m2": round(math.radians(a), 3),
        "rms_deg": round(float(np.std(res)), 2),
        "bins_mhz": rows[m, 0].round(1).tolist(),
    }


def parang_deg(tab, t_s):
    xyz = np.asarray(tab.subtables["ANTENNA"]["POSITION"], float).mean(0)
    fid = int(tab.main["FIELD_ID"][0])
    ra, dec = np.asarray(tab.subtables["FIELD"]["PHASE_DIR"][fid], float).reshape(-1)[
        :2
    ]
    q = cal_pol.parallactic_angle(np.atleast_1d(np.asarray(t_s, float)), ra, dec, xyz)
    return np.degrees(q)


def predicted(freq, chi_model, scans):
    """S(nu) and its zero crossings; scans: [(w, psi_samples_deg, chi0, rm)]."""
    lam2 = (C / (freq * 1e6)) ** 2
    s = np.zeros(len(freq))
    for w, psis, chi0, rm in scans:
        chi_t = np.radians(chi0) + rm * lam2
        for p in np.radians(psis):
            s += (
                w
                / len(psis)
                * math.sin(2 * (math.radians(chi_model) - p))
                * np.sin(2 * (chi_t - p))
            )
    cross = [
        round(float((freq[i] + freq[i + 1]) / 2), 1)
        for i in np.flatnonzero(np.sign(s[1:]) != np.sign(s[:-1]))
    ]
    return s, cross  # fmt: skip


def main(root, tables_json, out, hand=1.0):
    root = Path(root)
    tj = json.loads(Path(tables_json).read_text())
    res = {}
    freq = np.arange(560.0, 1060.0, 0.5)
    for b, v in tj.items():
        tab = caltable.read(root / b / "Xf")
        field = v["field"]
        shape = flip_shape(v)
        f0 = shape["flip_mhz"]
        pc = polcheck(root / b / "polcheck.txt", field)
        upper = fit_rm(pc, f0 + 40)
        t, span = v["time"], v["interval_s"]
        one_scan = span < 2 * SCAN_S
        r = {"field": field, "chi_model_deg": round(MODEL[field], 2), "flip": shape,
             "one_scan": one_scan, "polcheck_upper_fit": upper,
             "polcheck_bins_mhz": pc[:, 0].tolist()}  # fmt: skip
        if one_scan:
            ts = [t + d for d in np.linspace(-span / 2, span / 2, 5)]
            scan_times = [ts]
            weights = [1.0]
        else:
            ps_path = next(iter(sorted((root / b).glob("polcheck*perscan.txt"))), None)
            per = perscan(ps_path, field) if ps_path else {}
            per = {k: s for k, s in per.items() if len(s["rows"]) >= 4}
            if per:
                scan_times = [
                    [
                        s["mjd"] * 86400 + d
                        for d in np.linspace(-SCAN_S / 2, SCAN_S / 2, 5)
                    ]
                    for s in per.values()
                ]
                weights = [1 - s["flagged"] for s in per.values()]
                r["perscan_fits"] = {
                    k: dict(fit_rm(s["rows"], f0 + 40), mjd=s["mjd"])
                    for k, s in per.items()
                }
            else:  # two scans assumed at the ends of the Xf interval
                lo_t, hi_t = t - span / 2, t + span / 2
                scan_times = [
                    [lo_t + d for d in np.linspace(0, SCAN_S, 5)],
                    [hi_t - d for d in np.linspace(0, SCAN_S, 5)],
                ]
                weights = [1.0, 1.0]
                r["scan_times_assumed"] = "first and last 600 s of the Xf interval"  # fmt: skip
        psis = [hand * parang_deg(tab, ts) + RECEPTOR_DEG for ts in scan_times]
        r["parang_deg"] = [
            np.round(hand * (p - RECEPTOR_DEG), 2).tolist() for p in psis
        ]
        r["scan_mjd"] = [round(float(np.mean(ts)) / 86400, 5) for ts in scan_times]
        if "perscan_fits" in r:
            fits = list(r["perscan_fits"].values())
            scans = [
                (w, p, f["chi0_deg"], f["rm_rad_m2"])
                for w, p, f in zip(weights, psis, fits)
            ]
        else:
            scans = [
                (w, p, upper["chi0_deg"], upper["rm_rad_m2"])
                for w, p in zip(weights, psis)
            ]
        s, cross = predicted(freq, MODEL[field], scans)
        r["predicted_crossings_mhz"] = cross
        r["predicted_nearest_mhz"] = (
            min(cross, key=lambda c: abs(c - f0)) if cross else None
        )
        hi_side = freq > f0 + 40
        lo_side = (freq < f0 - 40) & (freq > 570)
        # The constant angle offset (deg, added to chi_true of every scan)
        # that puts S's zero at the observed flip: the angle miss of 4.
        f_obs = np.array([f0])
        best = None
        for d in np.arange(-45.0, 45.01, 0.1):
            sd, _ = predicted(
                f_obs, MODEL[field], [(w, p, c0 + d, rm) for w, p, c0, rm in scans]
            )

            if best is None or abs(sd[0]) < best[1]:
                best = (round(float(d), 1), abs(sd[0]))
        r["angle_miss_deg"] = best[0]
        r["predicted_sign_upper"] = float(np.sign(np.median(s[hi_side])))
        r["predicted_sign_lower"] = float(np.sign(np.median(s[lo_side])))
        r["predicted_abs_s"] = [
            [float(x), round(float(y), 4)] for x, y in zip(freq[::20], s[::20])
        ]
        res[b] = r
        print(
            f"== {b} {field} one_scan={one_scan} flip {f0} MHz; offset {shape['offset_upper_minus_lower_deg']} "
            f"transition {shape['transition_mhz']} snr min {shape['snr_min_8mhz']} vs {shape['snr_median_lower_60_100']}/{shape['snr_median_upper_60_100']}"
        )
        print(
            f"   slopes {shape['slope_deg_per_mhz']} rms {shape['fit_rms_deg']}; at flip vs lower {shape['phase_at_flip_vs_lower_deg']} vs upper {shape['phase_at_flip_vs_upper_deg']}"
        )
        print(
            f"   upper fit {upper['chi0_deg']} deg + {upper['rm_rad_m2']} rad/m2 lam2 (rms {upper['rms_deg']}) model {MODEL[field]:.1f}"
        )
        if "perscan_fits" in r:
            for k, fsc in r["perscan_fits"].items():
                print(
                    f"   scan {k}: {fsc['chi0_deg']} + {fsc['rm_rad_m2']} lam2 (rms {fsc['rms_deg']})"
                )
        print(
            f"   parang {[(round(min(p), 1), round(max(p), 1)) for p in r['parang_deg']]} mjd {r['scan_mjd']}"
        )
        print(f"   angle miss {r['angle_miss_deg']} deg")
        print(f"   predicted crossings {cross}; sign upper {r['predicted_sign_upper']} lower {r['predicted_sign_lower']}")  # fmt: skip
    Path(out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    # A 4th argument "mirror" uses -q (the control: the other handedness).
    main(*sys.argv[1:4], hand=-1.0 if sys.argv[4:] == ["mirror"] else 1.0)
