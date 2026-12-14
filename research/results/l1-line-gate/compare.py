# SPDX-License-Identifier: MIT
"""Scores of the local oracle rows of gate L-1 (research/l1-line-gate.md
section 4; run plan in README.md here), run in R/venv-rang (rang,
python-casacore, astropy). Each verb writes one JSON receipt.

  compare.py l5 CUT L5MS OUT                   CORRECTED_DATA against NumPy CORRECTED - MODEL
  compare.py l7 RANGMS CASAMS OUT              rang CORRECTED_DATA against uvcontsub's DATA
  compare.py l6 INMS RANGMS CASAMS INTERP OUT [FIELD]
                                               regridded DATA/FLAG/WEIGHT_SPECTRUM/CHAN_FREQ; with
                                               FIELD, the rerun rules of 2026-12-14 (post hoc, #192
                                               comment 7709510890): rang's and the input's rows of
                                               FIELD against all of CASA's (field-selected) rows,
                                               matched on TIME, ANTENNA1, ANTENNA2, DATA_DESC_ID;
                                               WEIGHT_SPECTRUM within 1e-6 (nearest) or 1e-4
                                               (linear) relative
  compare.py frame MS OUT                      per-row TOPO->BARY factor, rang against casacore
  compare.py l4 MS FIELD OUT                   MODEL_DATA (rang) against MODEL_WSCLEAN
  compare.py l8 RANGPREFIX WSPREFIX NCHAN OUT  per-channel dirty and PSF
  compare.py l12 RANGLINE CONTSUBLINE OUT      line cubes
  compare.py l1apply MS FIELD                  rang's L1 rule (line_flag.overlap_channels) on FIELD's rows
  compare.py l1 CUT RANGMS CASAMS OUT          FLAG of the two L1 arms
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
from casacore.tables import table

C = 299792458.0
KEYS = ("TIME", "ANTENNA1", "ANTENNA2", "FIELD_ID", "DATA_DESC_ID")


def write(out, rec):
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(rec, indent=1, default=float) + "\n")
    print(json.dumps({k: rec[k] for k in rec if k in ("row", "pass", "seconds")}))


def order(ms):
    """Row permutation sorting `ms` by KEYS (TIME last-significant first)."""
    with table(ms, ack=False) as t:
        cols = [t.getcol(k) for k in KEYS]
    keys = np.rec.fromarrays(cols, names=KEYS)
    return np.lexsort([cols[i] for i in range(len(KEYS) - 1, -1, -1)]), keys


def matched(a, b):
    """Permutations pa, pb with a[pa] and b[pb] the same rows (asserted)."""
    pa, ka = order(a)
    pb, kb = order(b)
    if len(pa) != len(pb):
        raise SystemExit(f"row counts differ: {a} {len(pa)}, {b} {len(pb)}")
    for k in KEYS:
        if not np.array_equal(ka[k][pa], kb[k][pb]):
            raise SystemExit(f"rows do not match on {k}")
    return pa, pb


SEL_KEYS = ("TIME", "ANTENNA1", "ANTENNA2", "DATA_DESC_ID")


def order_sel(ms, field):
    """Row permutation of `ms` (only FIELD_ID == field when field is not None),
    sorted by SEL_KEYS."""
    with table(ms, ack=False) as t:
        cols = {k: t.getcol(k) for k in SEL_KEYS}
        rows = (
            np.arange(t.nrows())
            if field is None
            else np.flatnonzero(t.getcol("FIELD_ID") == int(field))
        )
    p = rows[np.lexsort([cols[k][rows] for k in reversed(SEL_KEYS)])]
    return p, cols


def matched_sel(a, fa, b, fb):
    pa, ka = order_sel(a, fa)
    pb, kb = order_sel(b, fb)
    if len(pa) != len(pb):
        raise SystemExit(f"row counts differ: {a} {len(pa)}, {b} {len(pb)}")
    for k in SEL_KEYS:
        if not np.array_equal(ka[k][pa], kb[k][pb]):
            raise SystemExit(f"rows do not match on {k}")
    return pa, pb


def relerr(a, b):
    a = a.astype(np.float64)
    b = b.astype(np.float64)
    d = np.abs(a - b)
    return np.where(
        b == 0, np.where(d == 0, 0.0, np.inf), d / np.abs(np.where(b == 0, 1, b))
    )


def col(ms, name, perm=None):
    with table(ms, ack=False) as t:
        v = t.getcol(name)
    return v if perm is None else v[perm]


def bits(v):
    v = np.ascontiguousarray(v)
    if v.dtype == np.complex64:
        return v.view(np.uint64)
    if v.dtype == np.float32:
        return v.view(np.uint32)
    if v.dtype == np.complex128:
        return v.view(np.float64).view(np.uint64)
    return v


def spw(ms):
    with table(str(Path(ms) / "SPECTRAL_WINDOW"), ack=False) as t:
        return (
            np.asarray(t.getcol("CHAN_FREQ")[0], float),
            np.asarray(t.getcol("CHAN_WIDTH")[0], float),
            int(t.getcol("MEAS_FREQ_REF")[0]),
        )


# -- L5 -----------------------------------------------------------------------------------


def l5(cut, l5ms, out):
    t0 = time.perf_counter()
    pa, pb = matched(cut, l5ms)
    truth = col(cut, "CORRECTED_DATA", pa) - col(cut, "MODEL_DATA", pa)
    got = col(l5ms, "CORRECTED_DATA", pb)
    assert truth.dtype == np.complex64 and got.dtype == np.complex64
    diff = int((bits(truth) != bits(got)).sum())
    with table(l5ms, ack=False) as t:
        kw = {
            k: t.getcolkeywords("CORRECTED_DATA").get(k)
            for k in t.getcolkeywords("CORRECTED_DATA")
        }
    write(
        out,
        {
            "row": "L5",
            "rule": "bit-identical to NumPy CORRECTED - MODEL (complex64)",
            "cells": int(truth.size),
            "differing_cells": diff,
            "pass": diff == 0,
            "column_keywords": {k: str(v) for k, v in kw.items()},
            "seconds": round(time.perf_counter() - t0, 1),
        },
    )


# -- L7 -----------------------------------------------------------------------------------


def l7(rang_ms, casa_ms, out):
    t0 = time.perf_counter()
    pa, pb = matched(rang_ms, casa_ms)
    fr = col(rang_ms, "FLAG", pa)
    fc = col(casa_ms, "FLAG", pb)
    ok = ~fr & ~fc
    r = col(rang_ms, "CORRECTED_DATA", pa)
    c = col(casa_ms, "DATA", pb)
    nchan = r.shape[1]
    rows = []
    worst = 0.0
    passed = True
    for ch in range(nchan):
        m = ok[:, ch, :]
        n = int(m.sum())
        if n == 0:
            rows.append({"channel": ch, "cells": 0})
            continue
        cv = c[:, ch, :][m]
        rms = float(np.sqrt(np.mean(np.abs(cv.astype(np.complex128)) ** 2)))
        d = float(np.abs(r[:, ch, :][m].astype(np.complex128) - cv).max())
        ratio = d / rms if rms > 0 else float("inf")
        worst = max(worst, ratio)
        passed &= ratio <= 1e-4
        rows.append(
            {"channel": ch, "cells": n, "rms": rms, "max_abs_diff": d, "ratio": ratio}
        )
    write(
        out,
        {
            "row": "L7",
            "rule": "max |rang - uvcontsub| <= 1e-4 x per-channel rms "
            "(rms of uvcontsub's DATA; cells unflagged in both)",
            "flag_differences": int((fr != fc).sum()),
            "flag_cells": int(fr.size),
            "rang_flagged": int(fr.sum()),
            "casa_flagged": int(fc.sum()),
            "worst_ratio": worst,
            "pass": bool(passed),
            "channels": rows,
            "seconds": round(time.perf_counter() - t0, 1),
        },
    )


# -- L6 -----------------------------------------------------------------------------------


def picks(out_data, in_data, chunk=4000):
    """Input channel whose four correlations equal the output cell bit for bit:
    k >= 0 unique, -1 none, -2 more than one."""
    ob, ib = bits(out_data), bits(in_data)
    n, nout, _ = ob.shape
    res = np.full((n, nout), -1, np.int32)
    for s in range(0, n, chunk):
        o = ob[s : s + chunk]
        i = ib[s : s + chunk]
        eq = (o[:, :, None, :] == i[:, None, :, :]).all(axis=3)  # (n, out, in)
        cnt = eq.sum(axis=2)
        k = eq.argmax(axis=2)
        r = np.where(cnt == 1, k, np.where(cnt == 0, -1, -2))
        res[s : s + chunk] = r
    return res


def l6(in_ms, rang_ms, casa_ms, interp, out, field=None):
    t0 = time.perf_counter()
    wtol = None if field is None else (1e-6 if interp == "nearest" else 1e-4)
    fr_r, _, ref_r = spw(rang_ms)
    fr_c, _, ref_c = spw(casa_ms)
    rec = {
        "row": f"L6 {interp}",
        "chan_freq": {
            "rang_nchan": len(fr_r),
            "casa_nchan": len(fr_c),
            "rang_ref": ref_r,
            "casa_ref": ref_c,
        },
    }
    if len(fr_r) != len(fr_c):
        rec.update({"pass": False, "reason": "channel counts differ"})
        write(out, rec)
        return
    dfreq = float(np.abs(fr_r - fr_c).max())
    rec["chan_freq"].update(
        {
            "max_abs_diff_hz": dfreq,
            "pass": dfreq <= 1.0,
            "first_hz": [fr_r[0], fr_c[0]],
            "last_hz": [fr_r[-1], fr_c[-1]],
        }
    )
    if field is None:
        pa, pb = matched(rang_ms, casa_ms)
    else:
        pa, pb = matched_sel(rang_ms, field, casa_ms, None)
        rec.update({"field": int(field), "rows": len(pa), "weight_rel_tol": wtol})
    dr, dc = col(rang_ms, "DATA", pa), col(casa_ms, "DATA", pb)
    fr, fc = col(rang_ms, "FLAG", pa), col(casa_ms, "FLAG", pb)
    wr, wc = col(rang_ms, "WEIGHT_SPECTRUM", pa), col(casa_ms, "WEIGHT_SPECTRUM", pb)
    cells = fr.shape[0] * fr.shape[1]
    if interp == "nearest":
        # the input rows in the same (sorted) order as rang's rows
        if field is None:
            pin, prr = matched(in_ms, rang_ms)
        else:
            pin, prr = matched_sel(in_ms, field, rang_ms, field)
        assert np.array_equal(prr, pa)
        din = col(in_ms, "CORRECTED_DATA", pin)
        kr, kc = picks(dr, din), picks(dc, din)
        del din
        both = (kr >= 0) & (kc >= 0)
        same = both & (kr == kc)
        differ = both & (kr != kc)
        one = (kr >= 0) ^ (kc >= 0)
        anyp = (kr >= 0) | (kc >= 0)
        s3 = np.repeat(same[:, :, None], dr.shape[2], axis=2)
        data_bad = int((bits(dr) != bits(dc))[s3].sum())
        flag_bad = int((fr != fc)[s3].sum())
        if wtol is None:
            w_bad = int((bits(wr) != bits(wc))[s3].sum())
        else:
            wrel = relerr(wr[s3], wc[s3])
            w_bad = int((wrel > wtol).sum())
            rec["same_pick_weight_max_rel"] = float(wrel.max()) if wrel.size else 0.0
        frac = (int(differ.sum()) + int(one.sum())) / max(1, int(anyp.sum()))
        rec.update(
            {
                "rule": "CHAN_FREQ within 1 Hz; DATA, FLAG exact, WEIGHT_SPECTRUM "
                + ("exact" if wtol is None else f"within {wtol:g} relative")
                + " where both pick the same input channel; differing picks (incl. one arm "
                "without a pick) <= 5 % of cells where either picks",
                "cells": cells,
                "same_pick": int(same.sum()),
                "differing_pick": int(differ.sum()),
                "one_arm_no_pick": int(one.sum()),
                "neither_pick": int(((kr < 0) & (kc < 0)).sum()),
                "rang_ambiguous": int((kr == -2).sum()),
                "casa_ambiguous": int((kc == -2).sum()),
                "rang_none": int((kr == -1).sum()),
                "casa_none": int((kc == -1).sum()),
                "differing_fraction": frac,
                "same_pick_data_bad_values": data_bad,
                "same_pick_flag_bad": flag_bad,
                "same_pick_weight_bad": w_bad,
                "pick_offset_histogram": {
                    str(int(v)): int(n)
                    for v, n in zip(*np.unique((kr - kc)[both], return_counts=True))
                },
            }
        )
        ok = (
            dfreq <= 1.0
            and data_bad == 0
            and flag_bad == 0
            and w_bad == 0
            and frac <= 0.05
        )
    else:
        okc = ~fr & ~fc
        worst, rows, passed = 0.0, [], True
        for ch in range(dr.shape[1]):
            m = okc[:, ch, :]
            if not m.any():
                rows.append({"channel": ch, "cells": 0})
                continue
            cv = dc[:, ch, :][m].astype(np.complex128)
            rms = float(np.sqrt(np.mean(np.abs(cv) ** 2)))
            d = float(np.abs(dr[:, ch, :][m] - cv).max())
            ratio = d / rms if rms > 0 else float("inf")
            worst = max(worst, ratio)
            passed &= ratio <= 0.05
            rows.append(
                {
                    "channel": ch,
                    "cells": int(m.sum()),
                    "rms": rms,
                    "max_abs_diff": d,
                    "ratio": ratio,
                }
            )
        flag_bad = int((fr != fc).sum())
        both = okc
        wratio = wr[both].astype(float) / np.where(wc[both] == 0, np.nan, wc[both])
        if wtol is not None:
            wrel = relerr(wr[both], wc[both])
            w_bad = int((wrel > wtol).sum())
            rec["weight_spectrum"] = {
                "rule": f"within {wtol:g} relative, cells unflagged in both",
                "bad_cells": w_bad,
                "max_rel": float(wrel.max()) if wrel.size else 0.0,
            }
            passed &= w_bad == 0
        rec.update(
            {
                "rule": "CHAN_FREQ within 1 Hz; DATA within 0.05 x channel rms (rms of CASA's "
                "DATA, cells unflagged in both); FLAG exact"
                + (
                    ""
                    if wtol is None
                    else f"; WEIGHT_SPECTRUM within {wtol:g} relative"
                ),
                "cells": cells,
                "worst_ratio": worst,
                "flag_differences": int(flag_bad),
                "flag_cells": int(fr.size),
                "rang_flagged": int(fr.sum()),
                "casa_flagged": int(fc.sum()),
                "channels": rows,
                "weight_spectrum_not_gated": {
                    "rang_over_casa_median": float(np.nanmedian(wratio)),
                    "rang_over_casa_p01_p99": [
                        float(np.nanpercentile(wratio, 1)),
                        float(np.nanpercentile(wratio, 99)),
                    ],
                    "casa_median": float(np.median(wc[both])),
                    "rang_median": float(np.median(wr[both])),
                },
            }
        )
        ok = dfreq <= 1.0 and passed and flag_bad == 0
    rec["pass"] = bool(ok)
    rec["seconds"] = round(time.perf_counter() - t0, 1)
    write(out, rec)


# -- L6 frame ------------------------------------------------------------------------------


def frame(ms, out):
    from casacore.measures import measures
    from rang import line_regrid

    t0 = time.perf_counter()
    fac = line_regrid.row_factors(ms, "BARY")
    with table(ms, ack=False) as t:
        tm, fid = t.getcol("TIME"), t.getcol("FIELD_ID")
    dirs = line_regrid._field_dirs(ms)
    centre = np.asarray(line_regrid._array_centre(ms), float)
    pairs, idx = np.unique(
        np.stack([tm, fid.astype(float)], 1), axis=0, return_index=True
    )
    dm = measures()
    pos = dm.position("itrf", *[f"{x}m" for x in centre])
    obs = dm.observatory("MeerKAT")
    f0 = 1.4e9
    out_rows = []
    worst = worst_obs = 0.0
    for (t_s, f), i in zip(pairs, idx):
        ra, dec = dirs[int(f)]
        res = []
        for p in (pos, obs):
            dm.do_frame(p)
            dm.do_frame(dm.epoch("utc", f"{t_s}s"))
            dm.do_frame(dm.direction("j2000", f"{ra}rad", f"{dec}rad"))
            m = dm.measure(dm.frequency("topo", f"{f0}Hz"), "bary")
            res.append(m["m0"]["value"] / f0)
        dv = C * abs(fac[i] - res[0])
        dvo = C * abs(fac[i] - res[1])
        worst, worst_obs = max(worst, dv), max(worst_obs, dvo)
        out_rows.append([float(t_s), int(f), float(fac[i]), res[0], res[1], dv, dvo])
    write(
        out,
        {
            "row": "L6 frame",
            "rule": "per-row TOPO->BARY factor, rang (astropy) against "
            "casacore measures, within 100 m/s; position: rang's array centre in both "
            "(gated); casacore's MeerKAT observatory position (recorded)",
            "unique_time_field": len(out_rows),
            "rows": len(tm),
            "max_dv_ms": worst,
            "max_dv_ms_observatory": worst_obs,
            "array_centre_itrf_m": centre.tolist(),
            "pass": bool(worst <= 100.0),
            "table_columns": [
                "time_s",
                "field",
                "rang",
                "casacore_centre",
                "casacore_observatory",
                "dv_ms",
                "dv_ms_observatory",
            ],
            "table": out_rows,
            "seconds": round(time.perf_counter() - t0, 1),
        },
    )


# -- L4 -----------------------------------------------------------------------------------


def l4(ms, field, out):
    t0 = time.perf_counter()
    with table(ms, ack=False) as t:
        rows = np.flatnonzero(t.getcol("FIELD_ID") == int(field))
        g = t.getcol("MODEL_DATA")[rows]
        w = t.getcol("MODEL_WSCLEAN")[rows]
    d = g.astype(np.complex128) - w
    rel = float(np.linalg.norm(d) / np.linalg.norm(w))
    mx = float(np.abs(d).max() / np.abs(w).max())
    write(
        out,
        {
            "row": "L4",
            "rule": "rel L2 <= 1e-5 and max |dV| <= 1e-4 max |V| (G6)",
            "rows": len(rows),
            "cells": int(g.size),
            "rel_l2": rel,
            "max_rel": mx,
            "max_abs_wsclean": float(np.abs(w).max()),
            "rows_nonzero_rang": int((np.abs(g).max(axis=(1, 2)) > 0).sum()),
            "rows_nonzero_wsclean": int((np.abs(w).max(axis=(1, 2)) > 0).sum()),
            "pass": bool(rel <= 1e-5 and mx <= 1e-4),
            "seconds": round(time.perf_counter() - t0, 1),
        },
    )


# -- L8 -----------------------------------------------------------------------------------


def fits(path):
    from astropy.io import fits as f

    with f.open(path, memmap=False) as h:
        return np.asarray(h[0].data, float).squeeze(), h[0].header


def l8(gprefix, wprefix, nchan, out):
    t0 = time.perf_counter()
    rows, worst, passed, skipped = [], {"dirty": 0.0, "psf": 0.0}, True, 0
    for ch in range(int(nchan)):
        row = {"channel": ch}
        for kind in ("dirty", "psf"):
            a, ha = fits(f"{gprefix}-{ch:04d}-{kind}.fits")
            b, hb = fits(f"{wprefix}-{ch:04d}-{kind}.fits")
            scale = float(np.nanmax(np.abs(b))) if np.isfinite(b).any() else 0.0
            if scale == 0.0 or not np.isfinite(scale):
                row[kind] = None
                row[f"{kind}_rang_max"] = (
                    float(np.nanmax(np.abs(a))) if np.isfinite(a).any() else None
                )
                skipped += kind == "dirty"
                continue
            dd = float(np.nanmax(np.abs(a - b))) / scale
            row[kind] = dd
            worst[kind] = max(worst[kind], dd)
            passed &= dd <= 3e-7
        row["crval3"] = [
            float(ha.get("CRVAL3", np.nan)),
            float(hb.get("CRVAL3", np.nan)),
        ]
        rows.append(row)
    write(
        out,
        {
            "row": "L8 dirty, PSF",
            "rule": "per channel max |rang - WSClean| / max |WSClean| "
            "<= 3e-7 (G3 class B), dirty and PSF",
            "channels": int(nchan),
            "empty_channels_skipped": skipped,
            "worst": worst,
            "pass": bool(passed),
            "per_channel": rows,
            "seconds": round(time.perf_counter() - t0, 1),
        },
    )


# -- L12 ----------------------------------------------------------------------------------


def l12(rline, cline, out):
    t0 = time.perf_counter()
    a, _ = fits(rline)
    b, _ = fits(cline)
    fin = np.isfinite(a) & np.isfinite(b)
    rms = float(np.sqrt(np.mean(b[fin] ** 2)))
    d = float(np.abs(a[fin] - b[fin]).max())
    write(
        out,
        {
            "row": "L12",
            "rule": "max |rang - contsub| <= 1e-3 x rms (rms of contsub's line "
            "cube over voxels finite in both)",
            "shape": list(a.shape),
            "finite_voxels": int(fin.sum()),
            "nan_mismatch": int((np.isfinite(a) != np.isfinite(b)).sum()),
            "rms": rms,
            "max_abs_diff": d,
            "ratio": d / rms,
            "pass": bool(d <= 1e-3 * rms),
            "seconds": round(time.perf_counter() - t0, 1),
        },
    )


# -- L1 -----------------------------------------------------------------------------------


def l1apply(ms, field):
    from rang import line_flag

    freq, width, _ = spw(ms)
    chans = line_flag.overlap_channels(freq, width, *line_flag.GALACTIC_HI_HZ)
    with table(ms, ack=False, readonly=False) as t:
        rows = np.flatnonzero(t.getcol("FIELD_ID") == int(field))
        flag = t.getcol("FLAG")
        before = int(flag[rows].sum())
        sub = flag[rows]
        sub[:, chans] = True
        flag[rows] = sub
        t.putcol("FLAG", flag)
    print(
        json.dumps(
            {
                "l1apply": ms,
                "field": int(field),
                "channels": np.flatnonzero(chans).tolist(),
                "added": int(sub.sum()) - before,
            }
        )
    )


def l1(cut, rang_ms, casa_ms, out):
    t0 = time.perf_counter()
    pa, pb = matched(rang_ms, casa_ms)
    p0, _ = matched(cut, rang_ms)
    f0 = col(cut, "FLAG", p0)
    fr, fc = col(rang_ms, "FLAG", pa), col(casa_ms, "FLAG", pb)
    freq, width, _ = spw(cut)
    added_r = (fr & ~f0).any(axis=(0, 2))
    added_c = (fc & ~f0).any(axis=(0, 2))
    diff = int((fr != fc).sum())
    write(
        out,
        {
            "row": "L1 (CASA flagdata)",
            "rule": "FLAG exact (section 3's L-0 tolerance, "
            "applied to the CASA oracle; no section-4 row)",
            "cells": int(fr.size),
            "flag_differences": diff,
            "rang_added_cells": int((fr & ~f0).sum()),
            "casa_added_cells": int((fc & ~f0).sum()),
            "rang_channels": np.flatnonzero(added_r).tolist(),
            "casa_channels": np.flatnonzero(added_c).tolist(),
            "channel_edges_mhz": {
                str(int(c)): [
                    (freq[c] - abs(width[c]) / 2) / 1e6,
                    (freq[c] + abs(width[c]) / 2) / 1e6,
                ]
                for c in np.flatnonzero(added_r | added_c)
            },
            "pass": diff == 0,
            "seconds": round(time.perf_counter() - t0, 1),
        },
    )


if __name__ == "__main__":
    verb, args = sys.argv[1], sys.argv[2:]
    {
        "l5": l5,
        "l7": l7,
        "l6": l6,
        "frame": frame,
        "l4": l4,
        "l8": l8,
        "l12": l12,
        "l1apply": l1apply,
        "l1": l1,
    }[verb](*args)
