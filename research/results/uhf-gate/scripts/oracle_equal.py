# SPDX-License-Identifier: MIT
"""uhf-gate amendment 4.3: the oracle branch's outputs against the serial chain's,
data for data (not file hashes: FITS headers and table keywords carry dates and
paths). Compares, for every item present in both result dirs:
- g3a.json, g3b.json, casa-applycal-result.json, target-applycal-result.json:
  every field, recursively, except strings holding paths and timing fields;
- casa/tables/*: every column of every CASA calibration table, exact;
- rows-casa.npy: exact (NaN equal to NaN);
- leakage/casa-*.fits and oracle-c3/*.fits: pixel arrays, exact.
Items missing on either side are listed as "pending", never as equal.
    python oracle_equal.py SERIAL_R BRANCH_R OUT.json [--only 3a|3b|rows|leak|target]
Exit 0 when every item was compared and is equal, 3 on any difference, 4 when
something is pending or nothing was compared (never read as equal)."""

import json
import math
import sys
from pathlib import Path

import numpy as np

SKIP_KEYS = {"seconds", "wall", "elapsed", "started", "finished", "time", "date"}


def _strip(x):
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if k not in SKIP_KEYS}
    if isinstance(x, list):
        return [_strip(v) for v in x]
    if isinstance(x, str) and "/" in x:
        return "<path>"
    if isinstance(x, float) and math.isnan(x):
        return "<nan>"
    return x


def _diff(a, b, at=""):
    if type(a) is not type(b):
        return [f"{at}: type {type(a).__name__} != {type(b).__name__}"]
    if isinstance(a, dict):
        out = [f"{at}.{k}: only one side" for k in sorted(set(a) ^ set(b))]
        for k in sorted(set(a) & set(b)):
            out += _diff(a[k], b[k], f"{at}.{k}")
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            return [f"{at}: length {len(a)} != {len(b)}"]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diff(x, y, f"{at}[{i}]")
        return out
    return [] if a == b else [f"{at}: {a!r} != {b!r}"]


def _arr_equal(a, b):
    a, b = np.asarray(a), np.asarray(b)
    if a.shape != b.shape or a.dtype != b.dtype:
        return False, f"shape/dtype {a.shape} {a.dtype} != {b.shape} {b.dtype}"
    if a.dtype.kind in "fc":
        ok = np.array_equal(a, b, equal_nan=True)
    else:
        ok = np.array_equal(a, b)
    if ok:
        return True, ""
    d = np.abs(a.astype(np.complex128) - b.astype(np.complex128))
    return False, f"max |diff| {np.nanmax(d):.3e}, cells differ {int(np.sum(d > 0))}"


def cmp_json(s, b, name, rec):
    pa, pb = s / name, b / name
    if not (pa.is_file() and pb.is_file()):
        rec["pending"].append(name)
        return
    d = _diff(_strip(json.loads(pa.read_text())), _strip(json.loads(pb.read_text())))
    rec["items"][name] = {"equal": not d, "diff": d[:20]}


def cmp_npy(s, b, name, rec):
    pa, pb = s / name, b / name
    if not (pa.is_file() and pb.is_file()):
        rec["pending"].append(name)
        return
    # rows-snap writes a pickled dict of arrays (our own file, so allow_pickle)
    diffs = _deep(np.load(pa, allow_pickle=True), np.load(pb, allow_pickle=True))
    rec["items"][name] = {"equal": not diffs, "diff": diffs[:20]}


def _deep(a, b, at=""):
    """Exact equality through dicts, sequences and (object) arrays."""
    if isinstance(a, np.ndarray) and a.dtype == object:
        if a.shape == ():
            return _deep(a.item(), b.item() if isinstance(b, np.ndarray) else b, at)
        a = list(a)
    if isinstance(b, np.ndarray) and b.dtype == object:
        b = list(b) if b.shape else b.item()
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{at}.{k}: only one side" for k in sorted(set(a) ^ set(b), key=str)]
        for k in sorted(set(a) & set(b), key=str):
            out += _deep(a[k], b[k], f"{at}.{k}")
        return out
    if isinstance(a, str) and isinstance(b, str) and "/" in a and "/" in b:
        return []  # paths (the two MS copies)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            return [f"{at}: length {len(a)} != {len(b)}"]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _deep(x, y, f"{at}[{i}]")
        return out
    arrays = (np.ndarray, np.generic)
    if isinstance(a, arrays) or isinstance(b, arrays):
        ok, why = _arr_equal(a, b)
        return [] if ok else [f"{at}: {why}"]
    both_nan = isinstance(a, float) and isinstance(b, float) and a != a and b != b
    if both_nan:
        return []
    return [] if a == b else [f"{at}: {a!r} != {b!r}"]


def cmp_tables(s, b, rec):
    from rang import core_ms

    ta, tb = s / "casa" / "tables", b / "casa" / "tables"
    if not (ta.is_dir() and tb.is_dir()):
        rec["pending"].append("casa/tables")
        return
    for t in sorted(p.name for p in ta.iterdir() if p.is_dir()):
        name = f"casa/tables/{t}"
        if not (tb / t).is_dir():
            rec["pending"].append(name)
            continue
        diffs = []
        with core_ms.open_table(ta / t) as x, core_ms.open_table(tb / t) as y:
            ca, cb = list(x.colnames()), list(y.colnames())
            if ca != cb:
                diffs.append(f"columns {ca} != {cb}")
            elif x.nrows != y.nrows:
                diffs.append(f"rows {x.nrows} != {y.nrows}")
            else:
                for c in ca:
                    try:
                        va = x.getcol(c)
                    except OSError as e:  # an unfilled column (CASA's WEIGHT)
                        va = f"unreadable: {e}"
                    try:
                        vb = y.getcol(c)
                    except OSError as e:
                        vb = f"unreadable: {e}"
                    if isinstance(va, str) or isinstance(vb, str):
                        if va != vb:
                            diffs.append(f"{c}: {va} | {vb}")
                        continue
                    ok, why = _arr_equal(va, vb)
                    if not ok:
                        diffs.append(f"{c}: {why}")
        rec["items"][name] = {"equal": not diffs, "diff": diffs}


def cmp_fits(s, b, sub, pattern, rec):
    from astropy.io import fits

    da, db = s / sub, b / sub
    files = sorted(da.glob(pattern)) if da.is_dir() else []
    if not files:
        rec["pending"].append(f"{sub}/{pattern}")
        return
    for fa in files:
        name = f"{sub}/{fa.name}"
        fb = db / fa.name
        if not fb.is_file():
            rec["pending"].append(name)
            continue
        xa, xb = fits.getdata(fa), fits.getdata(fb)
        ok, why = _arr_equal(xa, xb)
        item = {"equal": ok, "diff": [why] if why else []}
        if not ok and xa.shape == xb.shape:
            # WSClean is not bit-reproducible run to run (measured on A1 on
            # 2026-11-30: 1.5e-7 of the peak between two runs of one call), so
            # an image difference is reported against the peak, not hidden
            peak = float(np.nanmax(np.abs(xa)))
            diff = float(np.nanmax(np.abs(xa.astype(float) - xb.astype(float))))
            item["max_diff_over_peak"] = diff / peak if peak else None
        rec["items"][name] = item
    rels = [v.get("max_diff_over_peak") for k, v in rec["items"].items()
            if k.startswith(f"{sub}/") and v.get("max_diff_over_peak") is not None]  # fmt: skip
    if rels:
        rec.setdefault("fits_max_diff_over_peak", {})[sub] = max(rels)


def main(argv):
    s, b, out = Path(argv[1]), Path(argv[2]), Path(argv[3])
    only = argv[argv.index("--only") + 1] if "--only" in argv else None
    rec = {"serial": str(s), "branch": str(b), "items": {}, "pending": []}
    groups = {
        "3a": lambda: cmp_json(s, b, "g3a.json", rec),
        "3b": lambda: (cmp_json(s, b, "g3b.json", rec), cmp_tables(s, b, rec)),
        "rows": lambda: (
            cmp_json(s, b, "casa-applycal-result.json", rec),
            cmp_npy(s, b, "rows-casa.npy", rec),
        ),
        "leak": lambda: cmp_fits(s, b, "leakage", "casa-*.fits", rec),
        "target": lambda: (
            cmp_json(s, b, "target-applycal-result.json", rec),
            cmp_fits(s, b, "oracle-c3", "*.fits", rec),
        ),
    }
    for g, f in groups.items():
        if only in (None, g):
            f()
    rec["compared"] = len(rec["items"])
    rec["differ"] = sorted(k for k, v in rec["items"].items() if not v["equal"])
    rec["equal"] = rec["compared"] > 0 and not rec["differ"]
    out.write_text(json.dumps(rec, indent=1) + "\n")
    keys = ("compared", "differ", "pending", "equal", "fits_max_diff_over_peak")
    print(json.dumps({k: rec[k] for k in keys if k in rec}))
    if rec["differ"]:
        return 3
    return 0 if rec["equal"] and not rec["pending"] else 4


if __name__ == "__main__":
    sys.exit(main(sys.argv))
