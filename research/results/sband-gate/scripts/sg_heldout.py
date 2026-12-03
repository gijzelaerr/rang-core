# SPDX-License-Identifier: MIT
"""The S-band gate's held-out rows (research/sband-gate.md 5.2 and amendment 1): the
development run's tables on each held-out primary scan, rang and CASA 6.7.6.14.
Adapted from E2-B's e2_transfer.py, e2_casa_xfer.py and the UHF leakage step.

    python sg_heldout.py STEP HMS R RH [SCAN CASE]      SG_BLOCK = S0 or S1

HMS is the held-out half's MS (its own copy; written to), R the development run's
result directory (R/rang-run-moved/calibrate, R/casa/tables), RH this row's own.
SCAN is the MS's SCAN_NUMBER.

    after-flag  FLAG after rang's flag stage saved as version `sg_after_flag`;
                every step below starts from it (FLAG in both arms)
    model       rang's set_model of the primary into MODEL_DATA (both arms)
    rang SCAN CASE, casa SCAN CASE
        flux      development K, G (ap), B pre-applied, a phase-only G (p, inf) solved on
                  the scan, all applied: Stokes I per channel (gated, amendment 1.1)
        flux0     the development K, G, B alone (reported: the row as first frozen)
        leak18p   development K, G, B, a phase-only G (p, 60 s, parang: the chain's Gpol
                  spec), development Kcross, Xf, Df, parang on; IQUV images (gated)
        leak18list  5.2's list alone (amendment 4): as leak18p without the development G
                  (K, B pre-applied; K, B, the scan's G, Kcross, Xf, Df applied); reported
        leak18ap  the scan's own ap G (inf) in place of the development G (reported)
    score       5.2's tolerances on every scan                      -> RH/heldout.json
"""

import json
import os
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sg

P, B, ug = sg.P, sg.B, sg.ug
FCAL, VERSION = B["fcal"], "sg_after_flag"
LEAK_RADIUS_DEG, LEAK_MAX, LEAK_RATIO = 0.2, 0.003, 1.2
TOL_MODEL, TOL_CASA = 0.02, 0.01
LIN, NEAR = "linear", "nearest"


def dev_config(r):
    return json.loads((ug.rang_run(r) / "config.resolved.json").read_text())


def dev_refant(r):
    s = json.loads((ug.rang_run(r) / "calibrate" / "summary.json").read_text())
    return list(s["refant_auto"]["names"])


def after_flag(hms, r, rh):
    from rang import core_writeback

    saved = core_writeback.backup_flags(
        hms, VERSION, "S-band gate: FLAG after rang's flag stage"
    )
    ug.write(Path(rh) / "after-flag.json", {"saved": bool(saved), "hash": P.flag_hash(hms)})
    return 0 if saved else 3


def model(hms, r, rh):
    from rang import calmodels, core_pipeline

    cfg = dev_config(r)
    spec = core_pipeline.model_spec(cfg["calibrate"]["model"], Path(os.environ["CONFIG"]))
    ug.write(Path(rh) / "model.json", calmodels.set_model(Path(hms), [FCAL], spec))
    return 0


def restore(hms):
    from rang import core_writeback

    return int(core_writeback.restore_flags(Path(hms), VERSION))


def terms(hms, r):
    """The chain's term specs on this MS: the development run's configuration with
    every role on the primary (the half has no other calibrator) and the refant
    list the development run resolved."""
    from rang import cal_refant, core_pipeline

    cfg = dev_config(r)
    cfg["fields"] = {k: ([FCAL] if v else v) for k, v in cfg["fields"].items()}
    for holder, key in cal_refant._refant_slots(cfg):
        if cal_refant.is_auto(holder[key]):
            holder[key] = dev_refant(r)
    info = core_pipeline.inspect_ms(hms)
    out = core_pipeline.chain_terms(cfg, info, Path(os.environ["CONFIG"]))
    return cfg, info, {t["name"]: t for t in out}


def rang(hms, r, rh, scan, case):
    import e2_rows_a as A
    import e2_transfer as T
    from rang import cal_chain, core_chunks
    from rang.formats import caltable

    hms, r, rh, scan = Path(hms), Path(r), Path(rh), int(scan)
    restore(hms)
    cfg, info, spec_of = terms(hms, r)
    fid = ug.field_id(hms, FCAL)
    dev = ug.rang_run(r) / "calibrate"
    tabs = {n: caltable.read(dev / n) for n in ("K", "G", "B", "Kcross", "Xf", "Df")}
    entries = {n: {"table": t} for n, t in tabs.items()}
    cal = cfg["calibrate"]
    common = {"model_column": "MODEL_DATA", "weight_column": None, "scan": [scan],
              "average_time": True, "average_freq": True,
              "casa_phase_weights": bool(cal["casa_phase_weights"]),
              "budget": core_chunks.budget(cfg, info).chain()}  # fmt: skip
    rec = {"case": case, "scan": scan, "refant": dev_refant(r)}
    if case == "flux":
        spec = dict(spec_of["G"], fields=[fid], name="Gscan", calmode="p",
                    solint="inf", preapply=["K", "G", "B"], interp=[LIN] * 3)  # fmt: skip
        g, _sol, _info = cal_chain._solve_one(hms, spec, fid, entries, common)
    elif case == "leak18ap":
        spec = dict(spec_of["G"], fields=[fid], name="Gscan")
        g, _sol, _info = cal_chain._solve_one(hms, spec, fid, entries, common)
    elif case == "leak18p":
        spec = dict(spec_of["Gpol"], fields=[fid], name="Gscan")
        g, rec["solve"] = cal_chain._solve_pol(hms, spec, fid, entries, common)
    elif case == "leak18list":
        spec = dict(spec_of["Gpol"], fields=[fid], name="Gscan", preapply=["K", "B"],
                    interp=[LIN] * 2)  # fmt: skip
        g, rec["solve"] = cal_chain._solve_pol(hms, spec, fid, entries, common)
    elif case != "flux0":
        raise SystemExit(case)
    if case != "flux0":
        rec["spec"] = {k: v for k, v in spec.items() if k != "fields"}
        shutil.rmtree(rh / f"rang-{scan}-{case}-Gscan", ignore_errors=True)
        caltable.write(g, rh / f"rang-{scan}-{case}-Gscan")
        tabs["Gscan"] = g
    if case.startswith("flux"):
        from rang import core_ms

        with core_ms.open_table(hms) as t:
            m = {c: np.asarray(t.getcol(c)) for c in ("SCAN_NUMBER", "ANTENNA1", "ANTENNA2")}
        rows = np.flatnonzero((m["SCAN_NUMBER"] == scan) & (m["ANTENNA1"] != m["ANTENNA2"]))
        names = ["K", "G", "B"] + (["Gscan"] if case == "flux" else [])
        freq, s, n, total = A.stokes_i_per_channel(hms, rows, [tabs[x] for x in names], fid)
        np.savez(rh / f"rang-{scan}-{case}.npz", freq=freq, s=s, n=n, total=total)
    else:
        names = (["K", "G", "B", "Gscan"] if case == "leak18p" else ["K", "Gscan", "B"])
        if case == "leak18list":
            names = ["K", "B", "Gscan"]
        names += ["Kcross", "Xf", "Df"]
        T.CHAIN_INTERP["Gscan"] = LIN
        T.apply(hms, tabs, names, fid, scan, rec)
        rc = image(hms, rh, scan, f"rang-{scan}-{case}", "E2_XFER")
        if rc:
            return rc
    rec["tables"] = names
    ug.write(rh / f"rang-{scan}-{case}.json", rec)
    return 0


def casa(hms, r, rh, scan, case):
    hms, r, rh, scan = Path(hms), Path(r), Path(rh), int(scan)
    restore(hms)
    vis, label = f"/c/{hms.name}", f"casa-{scan}-{case}"
    t, x = "/d", f"/p/{label}-Gscan"
    shutil.rmtree(rh / f"{label}-Gscan", ignore_errors=True)
    common = {"vis": vis, "refant": ",".join(dev_refant(r)), "minsnr": 3.0, "minblperant": 4,
              "refantmode": "flex", "uvrange": ">150", "caltable": x, "field": FCAL,
              "scan": str(scan), "gaintype": "G", "combine": ""}  # fmt: skip
    kgb, pol = [f"{t}/K", f"{t}/G", f"{t}/B"], [f"{t}/Kcross", f"{t}/Xf", f"{t}/Df"]
    solve = {"flux": {"calmode": "p", "solint": "inf", "parang": False,
                      "gaintable": kgb, "interp": [LIN] * 3},
             "leak18p": {"calmode": "p", "solint": "60s", "parang": True,
                         "gaintable": kgb, "interp": [LIN] * 3},
             "leak18ap": {"calmode": "ap", "solint": "inf", "parang": False,
                          "gaintable": [f"{t}/K"], "interp": [LIN]},
             "leak18list": {"calmode": "p", "solint": "60s", "parang": True,
                            "gaintable": [kgb[0], kgb[2]], "interp": [LIN] * 2},
             "flux0": None}[case]  # fmt: skip
    tabs = {"flux": [*kgb, x], "flux0": kgb, "leak18p": [*kgb, x, *pol],
            "leak18list": [kgb[0], kgb[2], x, *pol],
            "leak18ap": [f"{t}/K", x, f"{t}/B", *pol]}[case]  # fmt: skip
    leak = case.startswith("leak")
    interp = [LIN] * (len(tabs) - (3 if leak else 0)) + [NEAR] * (3 if leak else 0)
    calls = [] if solve is None else [{"task": "gaincal", "args": {**common, **solve}}]
    calls.append({"task": "applycal", "args": {
        "vis": vis, "field": FCAL, "scan": str(scan), "gaintable": tabs, "interp": interp,
        "gainfield": [""] * len(tabs), "calwt": [False] * len(tabs), "parang": leak,
        "applymode": "calflag", "flagbackup": False}})  # fmt: skip
    P.write(rh / f"{label}-spec.json", calls)
    rc = P.docker(rh, P.CASA_IMAGE, [*P.inplace_mounts(hms, rh), (sg.ROOT / "examples", "/ex"),
                                     (r / "casa" / "tables", "/d")],
                  f"/opt/casa/bin/python -I /ex/oracle_pol.py tasks /p/{label}-spec.json "
                  f"/p/{label}-tasks.json", label, 2)  # fmt: skip
    done = json.loads((rh / f"{label}-tasks.json").read_text())
    errors = [(k["task"], k["error"]) for k in done if k["error"]]
    if rc or errors:
        print(rc, errors)
        return rc or 3
    if leak:
        rc = image(hms, rh, scan, label, "CORRECTED_DATA")
        if rc:
            return rc
    else:
        np.savez(rh / f"{label}.npz", **column_i(hms, scan))
    ug.write(rh / f"{label}.json", {"case": case, "scan": scan, "tables": tabs})
    return 0


def column_i(hms, scan, column="CORRECTED_DATA", block=2000):
    """e2_rows_a.stokes_i_per_channel's estimator on a corrected column."""
    from rang import core_ms

    freq = ug.freqs(hms)
    s, n, total = np.zeros(len(freq)), np.zeros(len(freq), np.int64), 0
    with core_ms.open_table(hms) as t:
        for r0 in range(0, t.nrows, block):
            k = min(block, t.nrows - r0)
            m = {c: np.asarray(t.getcol(c, r0, k))
                 for c in ("SCAN_NUMBER", "ANTENNA1", "ANTENNA2", "FLAG_ROW")}  # fmt: skip
            sel = (m["SCAN_NUMBER"] == scan) & (m["ANTENNA1"] != m["ANTENNA2"])
            if not sel.any():
                continue
            v = np.asarray(t.getcol(column, r0, k))[sel]
            f = np.asarray(t.getcol("FLAG", r0, k), bool)[sel]
            good = ~(f.any(-1) | np.asarray(m["FLAG_ROW"], bool)[sel][:, None])
            s += np.where(good, 0.5 * (v[..., 0].real + v[..., 3].real), 0).sum(0)
            n += good.sum(0)
            total += int(sel.sum())
    return {"freq": freq, "s": s, "n": n, "total": total}


HIDE_PY = r"""
import sys
import numpy as np
from casacore.tables import table
t = table(sys.argv[1], readonly=False, ack=False)
keep = int(sys.argv[2])
scan = t.getcol("SCAN_NUMBER")
for r0 in range(0, t.nrows(), 2000):
    k = min(2000, t.nrows() - r0)
    other = scan[r0 : r0 + k] != keep
    if other.any():
        f = t.getcol("FLAG", r0, k)
        f[other] = True
        t.putcol("FLAG", f, r0, k)
print("rows hidden", int((scan != keep).sum()))
t.close()
"""


def image(hms, rh, scan, label, column):
    """ug.py's leakage call at 2,048^2 x 1", unit weights (c3-unit), on one scan:
    WSClean 3.7 has no scan selection, so the MS's other scans are flagged first
    (the next case restores FLAG from `sg_after_flag`)."""
    from astropy.io import fits

    out = rh / "images"
    (out / "tmp").mkdir(parents=True, exist_ok=True)
    (rh / "sg_hide.py").write_text(HIDE_PY, encoding="utf-8")
    rc = P.docker(rh, P.FORMATS_IMAGE, P.inplace_mounts(hms, rh),
                  f"{P.QC_PY} -I /p/sg_hide.py /c/{hms.name} {scan}", f"{label}-hide", 1)  # fmt: skip
    rc = rc or ug.c3_unit(hms, rh, "on")
    if rc:
        return rc
    try:
        rc = P.docker(
            out, P.WSCLEAN_IMAGE, [(hms.parent, "/m"), (out, "/o")],
            f"wsclean -name /o/{label} -size 2048 2048 -scale 1asec -weight briggs 0.0 "
            "-make-psf -channels-out 8 -join-channels -pol IQUV -join-polarizations "
            f"-data-column {column} -gridder wgridder -wgridder-accuracy 0.0001 -niter 0 "
            f"-no-update-model-required -j 8 -temp-dir /o/tmp -field {ug.field_id(hms, FCAL)} "
            f"/m/{hms.name}", f"{label}-wsclean", 8)  # fmt: skip
    finally:
        off = ug.c3_unit(hms, rh, "off")
    shutil.rmtree(out / "tmp", ignore_errors=True)
    if rc or off:
        return rc or off
    img = {p: np.asarray(fits.getdata(out / f"{label}-MFS-{p}-image.fits"), float).squeeze()
           for p in "IQUV"}  # fmt: skip
    h = fits.getheader(out / f"{label}-MFS-I-image.fits")
    inner = ug.scorer().radius_deg(h, img["I"].shape) <= LEAK_RADIUS_DEG
    peak = float(img["I"][inner].max())
    ug.write(rh / f"{label}-leakage.json", {
        "column": column, "scan": scan, "i_peak_jy": peak, "radius_deg": LEAK_RADIUS_DEG,
        **{f"{p}_over_I": float(np.abs(img[p][inner]).max()) / peak for p in "QUV"}})  # fmt: skip
    return 0


def flux_bins(npz):
    d = np.load(npz)
    model, out = sg.primary_flux(d["freq"]), []
    for lo, hi in zip(ug.EDGES[:-1], ug.EDGES[1:]):
        ch = (d["freq"] >= lo) & (d["freq"] < hi)
        frac = float(d["n"][ch].sum() / max(int(d["total"]) * int(ch.sum()), 1))
        use = ch & (d["n"] > 0)
        ratio = float(np.median(d["s"][use] / d["n"][use] / model[use])) if use.any() else None
        out.append({"lo_hz": lo, "hi_hz": hi, "unflagged_fraction": frac, "median_ratio": ratio})
    return out


def score(hms, r, rh):
    rh, res = Path(rh), {"scans": {}}
    scans = sorted({int(p.name.split("-")[1]) for p in rh.glob("rang-*-flux.npz")})
    for scan in scans:
        rec = {}
        for case in ("flux", "flux0"):
            a = flux_bins(rh / f"rang-{scan}-{case}.npz")
            c = flux_bins(rh / f"casa-{scan}-{case}.npz")
            bins = []
            for x, y in zip(a, c):
                b = {"lo_hz": x["lo_hz"], "rang": x, "casa": y,
                     "scored": min(x["unflagged_fraction"], y["unflagged_fraction"]) >= 0.1}  # fmt: skip
                if b["scored"]:
                    b["rang_over_model"] = x["median_ratio"] - 1
                    b["rang_over_casa"] = x["median_ratio"] / y["median_ratio"] - 1
                bins.append(b)
            sc = [b for b in bins if b["scored"]]
            rec[case] = {"gated": case == "flux", "bins": bins, "bins_scored": len(sc),
                         "against_model_met": bool(sc) and all(abs(b["rang_over_model"]) <= TOL_MODEL for b in sc),
                         "against_casa_met": bool(sc) and all(abs(b["rang_over_casa"]) <= TOL_CASA for b in sc)}  # fmt: skip
        for case in ("leak18p", "leak18ap", "leak18list"):
            a, c = (json.loads((rh / f"{arm}-{scan}-{case}-leakage.json").read_text())
                    for arm in ("rang", "casa"))  # fmt: skip
            row = {p: {"rang": a[f"{p}_over_I"], "casa": c[f"{p}_over_I"]} for p in "QUV"}
            ok = all(v["rang"] <= LEAK_MAX and v["casa"] <= LEAK_MAX
                     and v["rang"] <= LEAK_RATIO * v["casa"] for v in row.values())  # fmt: skip
            rec[case] = {"gated": case == "leak18p", **row, "met": bool(ok)}
        res["scans"][scan] = rec
    res["met"] = bool(scans) and all(
        v["flux"]["against_model_met"] and v["flux"]["against_casa_met"] and v["leak18p"]["met"]
        for v in res["scans"].values()
    )  # fmt: skip
    ug.write(rh / "heldout.json", res)
    return 0


STEPS = {"after-flag": after_flag, "model": model, "rang": rang, "casa": casa, "score": score}

if __name__ == "__main__":
    step, hms, r, rh, *rest = sys.argv[1:]
    P.log(rh, f"sg-heldout {sg.BLOCK} {step} {hms} {rest}")
    sys.exit(STEPS[step](hms, r, rh, *rest))
