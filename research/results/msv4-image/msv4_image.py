# SPDX-License-Identifier: MIT
"""M10, image on an MSv4 store (research/msv4-image.md).

    copy ROOT          inputs (M8's cases) into ROOT/inputs, counts and bytes checked
    controls ROOT      the control MSs: each MS with its rows in a store's order
    measure ROOT RUN   I0 to I4, I6, I7 and the reported measures;
                       receipt research/results/msv4-image/receipt-RUN.json
    i5 ROOT RUN BASE   I5: the MSv2 image stage with this branch against the
                       base tree BASE (python/ with its extension)
    bench ROOT STORE   reader P's read seconds on a bench store (section 5)

ROOT is `D:/rang/outputs/20261130-msv4-image`. Runs write fresh copies under
ROOT/run-RUN. Row mapping: M5's (`msv4_m3m2._pick`), through M9's
`mapping`.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "msv4-apply"))
sys.path.insert(0, str(HERE.parent / "msv4-calibrate"))
sys.path.insert(0, str(HERE.parent / "msv4-interop"))
import msv4_apply as m9
import msv4_calibrate as m8

ARMS = m8.ARMS
DECIDING = m8.DECIDING
REPORTED = ("c14",)
CHAIN_CASES = ("c5", "c6x", "c11")
CHUNK_CASES = ("c5", "c6x")
OPTION_CASES = ("c5", "c6x")
TEETH_GROUP = ("c5", "c11")
TEETH_WEIGHT = ("c11", "c12")
TOL = 3e-5
BEAM_TOL = 1e-6
SUM_TOL = 1e-12
EXCLUDED = re.compile(
    r"^\.argv|^\.ms$|seconds|^\.peak_memory_bytes$|"
    r"^\.memory_estimate\.(bytes|gib|inputs\.resident|inputs\.resident_peak|"
    r"phases\[\d+\]\.bytes)$"
)
CLEAN_KEYS = re.compile(r"components|stop|cycles|major")


def scale_of(case):
    return "10asec" if case == "c6x" else "20asec"


def image_block(case, extra=""):
    return (
        "image:\n  fields: [all]\n  size: [256, 256]\n"
        f"  scale: {scale_of(case)}\n  threads: 4\n  name: image\n{extra}"
    )


def image_text(case, data="", extra=""):
    return f"version: 1\n{data}run: {{stages: [image]}}\n" + image_block(case, extra)


def chain_text(case, data=""):
    text = m9.config_text(data=data).replace(
        "run: {stages: [calibrate, apply]}", "run: {stages: [calibrate, apply, image]}"
    )
    return text + image_block(case)


def option_arms(case):
    c6x = case == "c6x"
    return {
        "natural": ("", "  weight: natural\n"),
        "uniform": ("", "  weight: uniform\n"),
        "chan2join": ("", "  channels_out: 2\n  join_channels: true\n"),
        "avg2": ("", "  average_channels: 2\n"),
        "iquv": (
            "",
            "  pol: IQUV\n  join_polarizations: true\n  extra_args: [-reorder]\n",
        ),
        "multiscale": ("", "  multiscale: true\n"),
        "uvw": (
            "",
            "  minuvw_m: 300.0\n  maxuvw_m: 3000.0\n"
            if c6x
            else "  minuvw_m: 35.0\n  maxuvw_m: 65.0\n",
        ),
        "scans": (
            "data: {scans: [1, 2, 3, 4, 6, 8]}\n" if c6x else "data: {scans: [9]}\n",
            "",
        ),
        "unitw": ("data: {weights: uniform}\n", ""),
    }


# --- inputs and controls ------------------------------------------------------------


def paths(root):
    return m8.paths(root)


def control_path(root, arm, case):
    return Path(root) / "control" / arm / f"{case}.ms"


def rewrite_rows(ms, dst, order):
    """Copy `ms` to `dst` with its main-table rows in `order` (MS row per
    new row), every column, through rang's table writer."""
    import numpy as np
    from rang import core_ms_write as w

    shutil.copytree(ms, dst)
    t = w.open_table(dst, readonly=False)
    try:
        for name in t.colnames():
            if name == "FLAG_CATEGORY":
                continue
            t.putcol(name, np.ascontiguousarray(t.getcol(name)[order]))
    finally:
        t.close()


def controls(root):
    import numpy as np

    out = {}
    for case in DECIDING:
        ms, stores = paths(root)[case]
        for arm in ARMS:
            s2m, chan, fails = m9.mapping(ms, stores[arm])
            rec = {"fails": fails[:5], "unmapped": int((s2m < 0).sum())}
            nms = _nrows(ms)
            perm = (
                rec["unmapped"] == 0
                and len(s2m) == nms
                and np.array_equal(np.sort(s2m), np.arange(nms))
            )
            rec["permutation"] = bool(perm)
            rec["moved"] = int((s2m != np.arange(len(s2m))).sum()) if perm else None
            # Section 4, I2: rows of each field in the same order in the MS
            # and the store (c6x: the store is field-major, the MS time-major).
            rec["field_order_same"] = bool(perm) and _field_order_same(ms, s2m)
            rec["channels_identity"] = bool(np.array_equal(chan, np.arange(len(chan))))
            dst = control_path(root, arm, case)
            if perm and not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                rewrite_rows(ms, dst, s2m)
            out[f"{arm}/{case}"] = rec
            print(arm, case, rec, flush=True)
    (Path(root) / "controls.json").write_text(json.dumps(out, indent=1))


def _field_order_same(ms, s2m):
    import numpy as np
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        field = np.asarray(t.getcol("FIELD_ID"))
    rows = field[s2m]
    return all(np.all(np.diff(s2m[rows == f]) > 0) for f in np.unique(field))


def _nrows(ms):
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        return int(t.nrows)


# --- running ---------------------------------------------------------------------------


def run_cli(env, *argv):
    """(exit code, seconds, stderr tail) of `rang-core ARGV` in a subprocess."""
    t = time.perf_counter()
    p = subprocess.run(
        [sys.executable, "-m", "rang.core_cli", *map(str, argv)],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    return p.returncode, time.perf_counter() - t, (p.stderr or "")[-600:]


def tree_hash(path):
    return m8.tree_hash(path)


def fresh(src, dst):
    if Path(dst).exists():
        shutil.rmtree(dst)
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst)
    return Path(dst)


def image_dir(target):
    return Path(str(target) + ".rang-run") / "image"


# --- comparisons -----------------------------------------------------------------------


def flat(d, p=""):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(flat(v, f"{p}.{k}"))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            out.update(flat(v, f"{p}[{i}]"))
    else:
        out[p] = d
    return out


def report_items(path):
    return {
        k: v
        for k, v in flat(json.loads(Path(path).read_text(encoding="utf-8"))).items()
        if not EXCLUDED.search(k)
    }


def field_dirs(target):
    root = image_dir(target)
    return sorted(p.name for p in root.iterdir() if p.is_dir()) if root.is_dir() else []


def exact(a, b):
    """I1's rule between two image stage outputs `a`, `b` (targets)."""
    rec = {"fields": {}, "holds": True}
    fa, fb = field_dirs(a), field_dirs(b)
    if fa != fb or not fa:
        return {"holds": False, "error": f"fields {fa} against {fb}"}
    for f in fa:
        da, db = image_dir(a) / f, image_dir(b) / f
        fits = sorted(p.name for p in da.glob("*.fits"))
        if fits != sorted(p.name for p in db.glob("*.fits")) or not fits:
            rec["fields"][f] = {"holds": False, "error": "FITS names differ"}
            rec["holds"] = False
            continue
        differ = [n for n in fits if (da / n).read_bytes() != (db / n).read_bytes()]
        reports = sorted(p.name for p in da.glob("*-report.json"))
        rdiff = {}
        for r in reports:
            ra, rb = report_items(da / r), report_items(db / r)
            keys = sorted(k for k in set(ra) | set(rb) if ra.get(k) != rb.get(k))
            if keys:
                rdiff[r] = keys[:20]
        ok = not differ and not rdiff and bool(reports)
        rec["fields"][f] = {
            "fits": len(fits),
            "fits_differ": differ,
            "report_keys": rdiff,
        }
        rec["holds"] &= ok
    return rec


def _header_problems(ha, hb):
    out = []
    for k in sorted(set(ha) | set(hb)):
        va, vb = ha.get(k), hb.get(k)
        if va == vb:
            continue
        if k in ("BMAJ", "BMIN", "BPA") or k == "WSCIMGWG":
            tol = SUM_TOL if k == "WSCIMGWG" else BEAM_TOL
            try:
                if abs(float(va) - float(vb)) <= tol * max(abs(float(va)), 1e-300):
                    continue
            except (TypeError, ValueError):
                pass
        out.append(k)
    return out


def tolerant(ms_target, store_target):
    """I2's rule: the store's images against the MSv2 stage's (MS order)."""
    import numpy as np
    from astropy.io import fits

    rec = {"fields": {}, "holds": True, "clean_path_differs": False, "worst": 0.0}
    fa, fb = field_dirs(ms_target), field_dirs(store_target)
    if fa != fb or not fa:
        return {"holds": False, "error": f"fields {fa} against {fb}"}
    for f in fa:
        da, db = image_dir(ms_target) / f, image_dir(store_target) / f
        names = sorted(p.name for p in da.glob("*.fits"))
        frec = {"fits": {}, "report": {}}
        ok = names == sorted(p.name for p in db.glob("*.fits")) and bool(names)
        for n in names:
            a = fits.getdata(da / n).astype(np.float64)
            b = fits.getdata(db / n).astype(np.float64)
            m = float(np.abs(a).max())
            d = float(np.abs(a - b).max()) / m if m else float(np.abs(b).max())
            cards = _header_problems(fits.getheader(da / n), fits.getheader(db / n))
            support = bool(np.array_equal(a != 0, b != 0)) if "-model" in n else True
            frec["fits"][n] = {"max_rel": d, "cards": cards, "support_equal": support}
            rec["worst"] = max(rec["worst"], d)
            ok &= d <= TOL and not cards and support
        for r in sorted(p.name for p in da.glob("*-report.json")):
            ra, rb = report_items(da / r), report_items(db / r)
            misses, floats, clean = [], {}, False
            for k in sorted(set(ra) | set(rb)):
                va, vb = ra.get(k), rb.get(k)
                if va == vb:
                    continue
                if isinstance(va, float) and isinstance(vb, float):
                    rel = abs(va - vb) / max(abs(va), 1e-300)
                    if k.endswith("weight_sum"):
                        if rel > SUM_TOL:
                            misses.append(k)
                    elif re.search(r"(bmaj_deg|bmin_deg|bpa_deg)$", k):
                        if rel > BEAM_TOL:
                            misses.append(k)
                    else:
                        floats[k] = rel
                    continue
                misses.append(k)
                clean |= bool(CLEAN_KEYS.search(k))
            frec["report"][r] = {
                "misses": misses[:20],
                "clean_path_differs": clean,
                "largest_other_float_rel": max(floats.values()) if floats else 0.0,
            }
            ok &= not misses
            rec["clean_path_differs"] |= clean
        rec["fields"][f] = frec
        rec["holds"] &= ok
    return rec


def inputs_equal(store, control, column, fields, source=None):
    """I0: GeMClean's input read from the store and from the control MS."""
    from rang import _core, msv4

    rec = {"holds": True, "fields": {}}
    for f in fields:
        src = source or msv4.ImageSource(store)
        a = _core.gemclean_inputs(str(store), column, int(f), source=src)
        b = _core.gemclean_inputs(str(control), column, int(f))
        differ = [k for k in a if k != "weight_spectrum" and a[k] != b[k]]
        rec["fields"][str(f)] = {
            "differ": differ,
            "rows": len(a["flag_row"]),
            "weight_spectrum": [a["weight_spectrum"], b["weight_spectrum"]],
        }
        rec["holds"] &= not differ and len(a["flag_row"]) > 0
    return rec


def gemclean_store(argv, source):
    """Run the extension's GeMClean on `source` with `argv` (in process)."""
    from rang import _core

    return _core.gemclean_main_source([str(a) for a in argv], source)


def stage_argv(target, field):
    summary = json.loads((image_dir(target) / "summary.json").read_text())
    for img in summary["images"]:
        if img["field"] == field:
            return img["argv"]
    raise KeyError(field)


def _bytes_of(target):
    return {
        f"{f}/{p.name}": p.read_bytes()
        for f in field_dirs(target)
        for p in sorted((image_dir(target) / f).glob("*.fits"))
    }


# --- measure ---------------------------------------------------------------------------


def measure(root, run):
    from rang import msv4

    root = Path(root)
    work = root / f"run-{run}"
    work.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    cfg_dir = work / "configs"
    cfg_dir.mkdir(exist_ok=True)
    controls_rec = json.loads((root / "controls.json").read_text())
    result = {"run": run, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    timings = {}

    def cfg(name, text):
        p = cfg_dir / f"{name}.yaml"
        p.write_text(text, encoding="utf-8")
        return p

    def timed(label, *argv):
        rc, sec, err = run_cli(env, *argv)
        timings[label] = round(sec, 2)
        return rc, err

    i0, i1, i2, i7 = {}, {}, {}, {}
    ms_targets = {}
    for case in DECIDING + REPORTED:
        ms, stores = paths(root)[case]
        image_cfg = cfg(f"image-{case}", image_text(case))
        ms_t = fresh(ms, work / "ms" / f"{case}.ms")
        rc, err = timed(f"ms/{case}", "image", image_cfg, ms_t)
        ms_targets[case] = ms_t
        for arm in ARMS:
            key = f"{arm}/{case}"
            st = fresh(stores[arm], work / arm / f"{case}.ps.zarr")
            before = tree_hash(st)
            rcs, errs = timed(f"store/{key}", "image", image_cfg, st)
            i7[key] = {
                "rc": rcs,
                "unchanged": tree_hash(st) == before,
                "stderr": errs[-200:],
            }
            if rc or rcs:
                result.setdefault("errors", {})[key] = [
                    rc,
                    err[-300:],
                    rcs,
                    errs[-300:],
                ]
                continue
            i2[key] = tolerant(ms_t, st)
            if case in REPORTED:
                continue
            ctl = control_path(root, arm, case)
            ct = fresh(ctl, work / "control" / arm / f"{case}.ms")
            rcc, errc = timed(f"control/{key}", "image", image_cfg, ct)
            if rcc:
                result.setdefault("errors", {})[f"control/{key}"] = errc[-300:]
                continue
            i1[key] = exact(ct, st)
            if controls_rec[key]["field_order_same"]:
                i2[key]["no_row_moves"] = True
                i2[key]["exact"] = exact(ms_t, st)
                i2[key]["holds"] = i2[key]["exact"]["holds"]
            info = msv4.image_info(st, {"data": {"weights": "as_is"}})
            i0[key] = inputs_equal(st, ct, "DATA", info["field_ids_in_use"])
            print(
                key,
                "I0",
                i0[key]["holds"],
                "I1",
                i1[key]["holds"],
                "I2",
                i2[key]["holds"],
                "I7",
                i7[key]["unchanged"],
                flush=True,
            )
    result.update({"I0": i0, "I1": i1, "I2": i2, "I7_unchanged": i7})

    # I3: the chain, chunks and processes; I0 on CORRECTED_DATA; I6a.
    i3, i6 = {}, {"group": {}, "weight": {}}
    for case in CHAIN_CASES:
        ms, stores = paths(root)[case]
        chain_cfg = cfg(f"chain-{case}", chain_text(case))
        for arm in ARMS:
            key = f"{arm}/{case}"
            st = fresh(stores[arm], work / "chain" / arm / f"{case}.ps.zarr")
            ct = fresh(
                control_path(root, arm, case), work / "chain" / arm / f"{case}.ms"
            )
            rcs, errs = timed(f"chain/store/{key}", "run", chain_cfg, st)
            rcc, errc = timed(f"chain/control/{key}", "run", chain_cfg, ct)
            if rcs or rcc:
                i3[key] = {"holds": False, "error": [errs[-300:], errc[-300:]]}
                continue
            rec = {"chain": exact(ct, st)}
            info = msv4.image_info(st, {"data": {"weights": "as_is"}})
            rec["I0_corrected"] = inputs_equal(
                st, ct, "CORRECTED_DATA", info["field_ids_in_use"]
            )
            if case in CHUNK_CASES:
                base = _bytes_of(st)
                for label, data in (
                    ("chunk_rows_7", "data: {chunk_rows: 7}\n"),
                    ("processes_2", "data: {processes: 2, threads: 2}\n"),
                ):
                    c2 = cfg(f"chain-{case}-{label}", chain_text(case, data=data))
                    s2 = fresh(
                        stores[arm], work / "chain" / arm / f"{case}-{label}.ps.zarr"
                    )
                    rc2, err2 = timed(f"chain/{label}/{key}", "run", c2, s2)
                    rec[label] = {
                        "rc": rc2,
                        "bit_identical": rc2 == 0 and _bytes_of(s2) == base,
                        "stderr": err2[-200:] if rc2 else "",
                    }
            rec["holds"] = (
                rec["chain"]["holds"]
                and rec["I0_corrected"]["holds"]
                and all(
                    rec[k]["bit_identical"]
                    for k in ("chunk_rows_7", "processes_2")
                    if k in rec
                )
            )
            i3[key] = rec
            print(key, "I3", rec["holds"], flush=True)
            if case in TEETH_GROUP:
                i6["group"][key] = teeth_group(st, ct, work / "teeth" / arm / case)
    result["I3"] = i3

    # I6b: the base group's own weight on xradio c11, c12.
    for case in TEETH_WEIGHT:
        arm = "xradio"
        st = work / arm / f"{case}.ps.zarr"
        i6["weight"][f"{arm}/{case}"] = teeth_weight(st, work / "teeth-w" / case)
    result["I6"] = i6

    # I4: options on c5 and c6x.
    i4 = {}
    for case in OPTION_CASES:
        ms, stores = paths(root)[case]
        for name, (data, extra) in option_arms(case).items():
            c = cfg(f"opt-{case}-{name}", image_text(case, data=data, extra=extra))
            ms_t = fresh(ms, work / "opt" / name / "ms" / f"{case}.ms")
            rcm, errm = timed(f"opt/{name}/ms/{case}", "image", c, ms_t)
            for arm in ARMS:
                key = f"{arm}/{case}/{name}"
                st = fresh(stores[arm], work / "opt" / name / arm / f"{case}.ps.zarr")
                ct = fresh(
                    control_path(root, arm, case),
                    work / "opt" / name / arm / f"{case}.ms",
                )
                rcs, errs = timed(f"opt/{name}/store/{arm}/{case}", "image", c, st)
                rcc, errc = timed(f"opt/{name}/control/{arm}/{case}", "image", c, ct)
                if rcm or rcs or rcc:
                    i4[key] = {
                        "holds": False,
                        "error": [errm[-200:], errs[-200:], errc[-200:]],
                    }
                    continue
                e = exact(ct, st)
                t = (
                    exact(ms_t, st)
                    if controls_rec[f"{arm}/{case}"]["field_order_same"]
                    else tolerant(ms_t, st)
                )
                i4[key] = {"exact": e, "msv2": t, "holds": e["holds"] and t["holds"]}
                print(key, "I4", e["holds"], t["holds"], flush=True)
    result["I4"] = i4

    result["I7_refusals"] = refusals(root, work, env, cfg, timed)
    result["timings"] = timings
    result["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    result["outcome"] = outcome(result)
    out = HERE / f"receipt-{run}.json"
    out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result["outcome"], indent=1))


def teeth_group(store, control, out):
    """I6a: the store's image read from the base group instead of corrected."""
    from rang import msv4

    out.mkdir(parents=True, exist_ok=True)
    rec = {}
    for f in field_dirs(control):
        argv = list(stage_argv(store, f))[3:]  # drop python -m rang.gemclean
        i = argv.index("-name")
        argv[i + 1] = str(out / f / "image")
        (out / f).mkdir(parents=True, exist_ok=True)
        src = msv4.ImageSource(store, data_groups={"CORRECTED_DATA": "base"})
        rc = gemclean_store(argv, src)
        got = {p.name: p.read_bytes() for p in sorted((out / f).glob("*.fits"))}
        want = {
            p.name: p.read_bytes()
            for p in sorted((image_dir(control) / f).glob("*.fits"))
        }
        rec[f] = {"rc": rc, "differs": rc == 0 and got != want and bool(got)}
    return {
        "fields": rec,
        "holds": all(v["differs"] for v in rec.values()) and bool(rec),
    }


def teeth_weight(store, out):
    """I6b: the store read with the base group's own weight variable."""
    import xarray as xr
    from rang import msv4

    tree = xr.open_datatree(str(store), engine="zarr", chunks=None)
    names = [n for n in tree.children if "data_groups" in tree[n].attrs]
    own = tree[names[0]].attrs["data_groups"]["base"]["weight"]
    rec = {"own_weight": own}
    fields = {}
    for f in field_dirs(store):
        argv = list(stage_argv(store, f))[3:]
        i = argv.index("-name")
        argv[i + 1] = str(out / f / "image")
        (out / f).mkdir(parents=True, exist_ok=True)
        rc = gemclean_store(argv, msv4.ImageSource(store, weight_variable=own))
        got = {p.name: p.read_bytes() for p in sorted((out / f).glob("*.fits"))}
        want = {
            p.name: p.read_bytes()
            for p in sorted((image_dir(store) / f).glob("*.fits"))
        }
        fields[f] = {"rc": rc, "differs": rc == 0 and got != want and bool(got)}
    rec["fields"] = fields
    rec["holds"] = all(v["differs"] for v in fields.values()) and bool(fields)
    return rec


def refusals(root, work, env, cfg, timed):
    """I7's refusals on a fresh copy of c5's xradio store (c9 its own)."""
    out = {}
    _, stores = paths(root)["c5"]
    cases = {
        "write_model": ("image", image_text("c5", extra="  write_model: true\n")),
        "gemclean_binary": (
            "image",
            image_text("c5", extra=f"  gemclean: {Path(sys.executable).as_posix()}\n"),
        ),
        "column_model": ("image", image_text("c5", extra="  column: MODEL_DATA\n")),
        "selfcal": (
            "run",
            image_text("c5").replace(
                "run: {stages: [image]}", "run: {stages: [image, selfcal]}"
            ),
        ),
    }
    for arm in ARMS:
        for label, (cmd, text) in cases.items():
            st = fresh(stores[arm], work / "refuse" / arm / label / "c5.ps.zarr")
            before = tree_hash(st)
            rc, err = timed(
                f"refuse/{arm}/{label}", cmd, cfg(f"refuse-{label}", text), st
            )
            state = Path(str(st) + ".rang-run") / "state.json"
            image_state = state.is_file() and "image" in json.loads(
                state.read_text()
            ).get("stages", {})
            out[f"{arm}/{label}"] = {
                "rc": rc,
                "unchanged": tree_hash(st) == before,
                "no_image_state": not image_state,
                "stderr": err[-240:],
            }
        c9 = fresh(
            paths(root)["c9"][1][arm], work / "refuse" / arm / "c9" / "c9.ps.zarr"
        )
        before = tree_hash(c9)
        rc, err = timed(
            f"refuse/{arm}/c9", "image", cfg("refuse-c9", image_text("c5")), c9
        )
        out[f"{arm}/c9"] = {
            "rc": rc,
            "unchanged": tree_hash(c9) == before,
            "no_image_state": True,
            "stderr": err[-240:],
        }
        st = fresh(stores[arm], work / "refuse" / arm / "predict" / "c5.ps.zarr")
        before = tree_hash(st)
        p = subprocess.run(
            [
                sys.executable,
                "-m",
                "rang.gemclean",
                "-predict",
                "-size",
                "256",
                "256",
                "-scale",
                "20asec",
                "-name",
                str(work / "refuse" / arm / "predict" / "x"),
                str(st),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        out[f"{arm}/predict"] = {
            "rc": p.returncode,
            "unchanged": tree_hash(st) == before,
            "no_image_state": True,
            "stderr": p.stderr[-240:],
        }
        st = fresh(stores[arm], work / "refuse" / arm / "check" / "c5.ps.zarr")
        rc, err = timed(
            f"check/{arm}", "config", "check", cfg("check", image_text("c5")), st
        )
        out[f"{arm}/config_check"] = {"rc": rc, "stderr": err[-240:]}
    return out


def outcome(r):
    """Section 6's rule per arm."""
    out = {}
    for arm in ARMS:

        def held(table, keys=None, arm=arm):
            items = {k: v for k, v in table.items() if k.startswith(arm + "/")}
            if keys is not None:
                items = {k: v for k, v in items.items() if k.split("/")[1] in keys}
            return bool(items) and all(v.get("holds") for v in items.values()), items

        i0, _ = held(r["I0"], DECIDING)
        i1, _ = held(r["I1"], DECIDING)
        i2, i2items = held(r["I2"], DECIDING)
        i3, _ = held(r["I3"])
        i4, i4items = held(r["I4"])
        i7 = all(
            v["unchanged"] and v["rc"] == 0
            for k, v in r["I7_unchanged"].items()
            if k.startswith(arm + "/") and k.split("/")[1] in DECIDING
        ) and all(
            (v["rc"] == 0)
            if k.endswith("config_check")
            else (v["rc"] == 2 and v["unchanged"] and v["no_image_state"])
            for k, v in r["I7_refusals"].items()
            if k.startswith(arm + "/")
        )
        if arm == "xradio":
            i6 = all(v["holds"] for v in r["I6"]["group"].values() if True) and all(
                v["holds"] for v in r["I6"]["weight"].values()
            )
        else:
            i6 = all(
                v["holds"] for k, v in r["I6"]["group"].items() if k.startswith(arm)
            )
        clean = any(v.get("clean_path_differs") for v in i2items.values()) or any(
            v.get("msv2", {}).get("clean_path_differs") for v in i4items.values()
        )
        base = {"I0": i0, "I1": i1, "I2": i2, "I3": i3, "I4": i4, "I6": i6, "I7": i7}
        if all(base.values()):
            verdict = "pass" if arm == "xradio" else "met"
        elif i0 and i1 and i3 and i6 and i7 and clean:
            verdict = "CLEAN path differs"
        else:
            verdict = "fail" if arm == "xradio" else "not met"
        out[arm] = {**base, "outcome": verdict, "note": "I5 is read by `i5`"}
    return out


# --- I5 --------------------------------------------------------------------------------


def i5(root, run, base_tree):
    root = Path(root)
    work = root / f"i5-{run}"
    branch_env = dict(os.environ)
    base_env = dict(os.environ, PYTHONPATH=str(Path(base_tree) / "python"))
    out = {}
    for case in ("c5", "c6x"):
        ms, _ = paths(root)[case]
        arms = {
            "default": ("", ""),
            **{
                k: v for k, v in option_arms(case).items() if k in ("iquv", "chan2join")
            },
        }
        for name, (data, extra) in arms.items():
            c = work / f"{case}-{name}.yaml"
            c.parent.mkdir(parents=True, exist_ok=True)
            c.write_text(image_text(case, data=data, extra=extra), encoding="utf-8")
            a = fresh(ms, work / "branch" / name / f"{case}.ms")
            b = fresh(ms, work / "base" / name / f"{case}.ms")
            ra = run_cli(branch_env, "image", c, a)
            rb = run_cli(base_env, "image", c, b)
            rec = {"rc": [ra[0], rb[0]], "seconds": [round(ra[1], 2), round(rb[1], 2)]}
            rec.update(exact(b, a) if not (ra[0] or rb[0]) else {"holds": False})
            out[f"{case}/{name}"] = rec
            print(case, name, rec["holds"], flush=True)
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            "import rang, rang._core as c; print(rang.__file__, c.__file__)",
        ],
        capture_output=True,
        text=True,
        env=base_env,
        check=False,
    ).stdout.strip()
    result = {
        "run": run,
        "base_tree": str(base_tree),
        "base_import": probe,
        "cases": out,
        "holds": all(v["holds"] for v in out.values()),
    }
    (HERE / f"i5-{run}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("I5", result["holds"])


# --- bench (reader P) ------------------------------------------------------------------


def bench(root, store, label, size=1024):
    """Reader P's read seconds (the image stage's gemclean log line) and the
    stage's wall on a bench store; prints a JSON line."""
    root = Path(root)
    work = root / "bench" / "runs" / label
    st = fresh(store, work / Path(store).name)
    c = work / "image.yaml"
    c.write_text(
        "version: 1\nrun: {stages: [image]}\nimage:\n  fields: [all]\n"
        f"  size: [{size}, {size}]\n  scale: 20asec\n  threads: 4\n  name: image\n",
        encoding="utf-8",
    )
    rc, sec, _ = run_cli(dict(os.environ), "image", c, st)
    log = next(image_dir(st).glob("*/gemclean.log")).read_text()
    line = [x for x in log.splitlines() if x.startswith("store reads:")]
    rep = json.loads(next(image_dir(st).glob("*/image-report.json")).read_text())
    print(
        json.dumps(
            {
                "label": label,
                "rc": rc,
                "stage_seconds": round(sec, 2),
                "store_reads": line[-1] if line else None,
                "gemclean_read_seconds": rep["seconds"]["read"],
                "gemclean_wall": rep["seconds"]["wall"],
                "peak_memory_bytes": rep.get("peak_memory_bytes"),
            }
        )
    )
    shutil.rmtree(work)


def main(argv):
    cmd = argv[0]
    if cmd == "copy":
        m8.copy(argv[1])
    elif cmd == "controls":
        controls(argv[1])
    elif cmd == "measure":
        measure(argv[1], argv[2])
    elif cmd == "i5":
        i5(argv[1], argv[2], argv[3])
    elif cmd == "bench":
        bench(argv[1], argv[2], argv[3])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
