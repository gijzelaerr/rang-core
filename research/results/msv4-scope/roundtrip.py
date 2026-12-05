# SPDX-License-Identifier: MIT
"""msv4-scope gates R1, R2, X1, X3, P1 and T1 (research/msv4-scope.md section 5).

Run on glacier with the worktree's venv:

    python roundtrip.py RUN_ROOT RUN_NAME

`RUN_ROOT/in` holds the source MSs (section 4), `RUN_ROOT/xradio/<case>.ps.zarr`
xradio 1.3.1's stores of them (written by xradio_side.py in WSL). Writes
`RUN_ROOT/<RUN_NAME>/` (stores, MSs, receipt.json).
"""

import json
import platform
import sys
import time
from pathlib import Path

import numpy as np
from rang import core_ms, core_tasks, msv4, msv4_convert

CASES = {
    "c1": "outer_scans/1672727931_sdp_l0_scan_1.ms",
    "c2": "outer_scans/1672727931_sdp_l0_scan_4.ms",
    "c3": "outer_scans/1672727931_sdp_l0_scan_5.ms",
    "c4": "outer_scans/1672727931_sdp_l0_scan_8.ms",
    "c5": "outer_scans/1672727931_sdp_l0_scan_9.ms",
    "c6x": "c6x.ms",
    "c8": "c8-scan9-gaps.ms",
    "c9": "c9.ms",
    "c10": "c10-flag-row.ms",
    "c11": "c11-corrected-model.ms",
    "c12": "c12-sigma-row.ms",
    "c13": "c13-no-spectrum-weights.ms",
    "c14": "c14-decreasing-freq.ms",
}
R1 = [
    "DATA",
    "FLAG",
    "WEIGHT",
    "WEIGHT_SPECTRUM",
    "UVW",
    "TIME",
    "ANTENNA1",
    "ANTENNA2",
]
R2 = [
    "SIGMA",
    "SIGMA_SPECTRUM",
    "FLAG_ROW",
    "INTERVAL",
    "EXPOSURE",
    "TIME_CENTROID",
    "SCAN_NUMBER",
    "FIELD_ID",
    "DATA_DESC_ID",
    "CORRECTED_DATA",
    "MODEL_DATA",
]
SUB_R1 = [("ANTENNA", "NAME"), ("ANTENNA", "POSITION")]
SUB_R2 = [
    ("SPECTRAL_WINDOW", "CHAN_FREQ"),
    ("SPECTRAL_WINDOW", "CHAN_WIDTH"),
    ("POLARIZATION", "CORR_TYPE"),
    ("FIELD", "NAME"),
    ("FIELD", "PHASE_DIR"),
]


def same(a, b):
    if a is None or b is None:
        return "absent in both" if a is None and b is None else "absent in one"
    a, b = np.asarray(a), np.asarray(b)
    if a.dtype != b.dtype:
        return f"dtype {a.dtype} vs {b.dtype}"
    if a.shape != b.shape:
        return f"shape {a.shape} vs {b.shape}"
    if a.dtype == object:
        return "match" if a.tolist() == b.tolist() else "mismatch"
    if a.tobytes() == b.tobytes():
        return "match"
    return f"mismatch ({int(np.sum(a != b))} values differ)"


def column(ms, name):
    """A whole main column in row order, per DATA_DESC_ID cell shape (a list
    of (rows, values) when the shapes differ), None when absent."""
    with core_ms.open_table(ms) as t:
        if name not in t.colnames():
            return None
        try:
            return t.getcol(name)
        except Exception:  # noqa: BLE001 - several cell shapes
            ddid = t.getcol("DATA_DESC_ID")
            out = []
            for d in np.unique(ddid):
                rows = np.flatnonzero(ddid == d)
                out.append((rows, t.getcol_rows(name, rows)))
            return out


def compare_column(src, dst, name):
    a, b = column(src, name), column(dst, name)
    if isinstance(a, list) or isinstance(b, list):
        if not (isinstance(a, list) and isinstance(b, list)) or len(a) != len(b):
            return "cell shapes differ"
        results = {same(x[0], y[0]) for x, y in zip(a, b)}
        results |= {same(x[1], y[1]) for x, y in zip(a, b)}
        return "match" if results == {"match"} else ", ".join(sorted(results))
    return same(a, b)


def sub_cells(ms, table, col):
    from rang import core_ms_write

    path = Path(ms) / table
    nrows, cols = core_ms_write.describe(path)
    if col not in cols:
        return None
    cells = core_ms_write.read_cells(path, col, 0, nrows)
    cells = [c.item() if np.ndim(c) == 0 else c for c in cells]
    try:
        return np.asarray(cells)
    except ValueError:
        return np.asarray([np.asarray(c).tolist() for c in cells], dtype=object)


def by_key(ps_rows):
    """{(frequency set, TIME, ant1 name, ant2 name): row dict} of a store."""
    out = {}
    for part in ps_rows:
        rows = part.rows()
        names = part.antenna_names
        fkey = tuple(part.frequency.tolist())
        for i in range(len(rows["TIME"])):
            key = (
                fkey,
                float(rows["TIME"][i]),
                names[rows["ANTENNA1"][i]],
                names[rows["ANTENNA2"][i]],
            )
            if key in out:
                raise ValueError(f"key {key[1:]} twice")
            out[key] = (part, rows, i)
    return out


def x1(rang_store, xradio_store):
    """X1: rang.msv4 reads both stores; rows by key, values bit for bit,
    channels compared in ascending frequency (both stores sort them)."""
    a = by_key(msv4.open_processing_set(rang_store).partitions())
    b = by_key(msv4.open_processing_set(xradio_store).partitions())
    out = {"rows_rang": len(a), "rows_xradio": len(b)}
    out["coverage"] = "match" if set(a) == set(b) else "mismatch"
    bad = {}
    for col in ("DATA", "FLAG", "WEIGHT_SPECTRUM", "UVW", "TIME"):
        diff = 0
        for key in set(a) & set(b):
            ra, rb = a[key][1], b[key][1]
            va, vb = ra[col][a[key][2]], rb[col][b[key][2]]
            if np.asarray(va).tobytes() != np.asarray(vb).tobytes():
                diff += 1
        bad[col] = "match" if diff == 0 else f"mismatch ({diff} rows)"
    out.update(bad)
    return out


def x3(src, back):
    """X3: an MSv2 rang wrote from xradio's store against the source, rows
    by (DATA_DESC_ID's frequencies, TIME, antenna names)."""

    def rows(ms):
        with core_ms.open_table(ms) as t:
            time_ = t.getcol("TIME")
            a1, a2 = t.getcol("ANTENNA1"), t.getcol("ANTENNA2")
            dd = t.getcol("DATA_DESC_ID")
        names = sub_cells(ms, "ANTENNA", "NAME").tolist()
        spw = sub_cells(ms, "DATA_DESCRIPTION", "SPECTRAL_WINDOW_ID")
        from rang import core_ms_write

        freqs = core_ms_write.read_cells(
            Path(ms) / "SPECTRAL_WINDOW",
            "CHAN_FREQ",
            0,
            core_ms_write.describe(Path(ms) / "SPECTRAL_WINDOW")[0],
        )
        keys = [
            (
                tuple(sorted(np.asarray(freqs[int(spw[d])]).tolist())),
                float(t_),
                names[x],
                names[y],
            )
            for t_, x, y, d in zip(time_, a1, a2, dd)
        ]
        return keys, dd, freqs, spw

    ka, dda, fa, sa = rows(src)
    kb, ddb, fb, sb = rows(back)
    ia = {k: i for i, k in enumerate(ka)}
    ib = {k: i for i, k in enumerate(kb)}
    out = {"coverage": "match" if set(ia) == set(ib) else "mismatch"}
    common = sorted(set(ia) & set(ib), key=lambda k: ia[k])
    for col in ("DATA", "FLAG", "UVW", "TIME", "WEIGHT_SPECTRUM"):
        diff = 0
        with core_ms.open_table(src) as ta, core_ms.open_table(back) as tb:
            if col not in ta.colnames():
                out[col] = "absent in the source"
                continue
            for k in common:
                i, j = ia[k], ib[k]
                va = ta.getcol(col, i, 1)[0]
                vb = tb.getcol(col, j, 1)[0]
                if va.ndim == 2:
                    # Channels: the source's order against rang's ascending.
                    fa_ = np.asarray(fa[int(sa[dda[i]])])
                    fb_ = np.asarray(fb[int(sb[ddb[j]])])
                    va = va[np.argsort(fa_, kind="stable")]
                    vb = vb[np.argsort(fb_, kind="stable")]
                if va.tobytes() != vb.tobytes():
                    diff += 1
        out[col] = "match" if diff == 0 else f"mismatch ({diff} rows)"
    return out


def decoded(store):
    """Every variable of every node, decoded, for the P1 comparison."""
    import xarray

    tree = xarray.open_datatree(str(store), engine="zarr", chunks=None)
    out = {}
    for node in tree.subtree:
        ds = node.to_dataset(inherit=False)
        for name in list(ds.coords) + list(ds.data_vars):
            out[f"{node.path}/{name}"] = np.asarray(ds[name].values)
    return out


def main():
    root, name = Path(sys.argv[1]), sys.argv[2]
    only = sys.argv[3].split(",") if len(sys.argv) > 3 else list(CASES)
    out_dir = root / name
    out_dir.mkdir(parents=True, exist_ok=True)
    receipt = {
        "run": name,
        "host": platform.node(),
        "python": platform.python_version(),
        "cases": {},
    }
    for case in only:
        src = root / "in" / CASES[case]
        rec = {"source": str(src)}
        store = out_dir / f"{case}.ps.zarr"
        back = out_dir / f"{case}.back.ms"
        try:
            t0 = time.perf_counter()
            rec["export"] = msv4_convert.ms_to_store(src, store, overwrite=True)
            rec["export_s"] = round(time.perf_counter() - t0, 3)
            t0 = time.perf_counter()
            rec["import"] = msv4_convert.store_to_ms(store, back, overwrite=True)
            rec["import_s"] = round(time.perf_counter() - t0, 3)
        except Exception as exc:  # noqa: BLE001 - recorded as refused
            rec["refused"] = f"{type(exc).__name__}: {exc}"
            receipt["cases"][case] = rec
            print(case, rec["refused"], flush=True)
            continue
        rec["R1"] = {c: compare_column(src, back, c) for c in R1}
        for table, col in SUB_R1:
            rec["R1"][f"{table}::{col}"] = same(
                sub_cells(src, table, col), sub_cells(back, table, col)
            )
        rec["R2"] = {c: compare_column(src, back, c) for c in R2}
        for table, col in SUB_R2:
            rec["R2"][f"{table}::{col}"] = same(
                sub_cells(src, table, col), sub_cells(back, table, col)
            )
        xr_store = root / "xradio" / f"{case}.ps.zarr"
        if xr_store.exists():
            rec["X1"] = x1(store, xr_store)
            xback = out_dir / f"{case}.xradio-back.ms"
            try:
                rec["X3_import"] = msv4_convert.store_to_ms(
                    xr_store, xback, overwrite=True
                )
                rec["X3"] = x3(src, xback)
            except Exception as exc:  # noqa: BLE001
                rec["X3"] = f"refused: {type(exc).__name__}: {exc}"
        else:
            rec["X1"] = rec["X3"] = "not measured (no xradio store)"
        if case in ("c5", "c6x"):
            p_store = out_dir / f"{case}.p2.ps.zarr"
            p_back = out_dir / f"{case}.p2.back.ms"
            ex = core_tasks.Executor(processes=2)
            try:
                t0 = time.perf_counter()
                msv4_convert.ms_to_store(
                    src, p_store, time_rows=3, executor=ex, overwrite=True
                )
                msv4_convert.store_to_ms(
                    p_store, p_back, block_rows=97, executor=ex, overwrite=True
                )
                rec["P1_s"] = round(time.perf_counter() - t0, 3)
            finally:
                ex.close()
            ms_cols = R1 + R2
            p1 = {c: compare_column(back, p_back, c) for c in ms_cols}
            a, b = decoded(store), decoded(p_store)
            skip = ("creation_date",)
            store_same = set(a) == set(b) and all(
                same(a[k], b[k]) == "match" for k in a if not k.endswith(skip)
            )
            p1["store values"] = "match" if store_same else "mismatch"
            rec["P1"] = p1
        receipt["cases"][case] = rec
        print(case, json.dumps({k: rec.get(k) for k in ("R1", "X1", "P1")}), flush=True)
    path = out_dir / "receipt.json"
    path.write_text(json.dumps(receipt, indent=1, default=str) + "\n", encoding="utf-8")
    print("receipt", path)


if __name__ == "__main__":
    main()
