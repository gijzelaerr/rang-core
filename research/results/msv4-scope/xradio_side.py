# SPDX-License-Identifier: MIT
"""msv4-scope, the xradio side (research/msv4-scope.md section 5), in WSL with
xradio 1.3.1 and no rang:

    python xradio_side.py convert RUN_ROOT       # xradio's stores of the cases
    python xradio_side.py x2 RUN_ROOT RUN_NAME TAG  # gate X2 on rang's stores

`convert` writes `RUN_ROOT/xradio/<case>.ps.zarr` with
`convert_msv2_to_processing_set(in, out, persistence_mode="w")`, all else
default. `x2` runs xradio's `check_datatree` and `open_processing_set` on
`RUN_ROOT/RUN_NAME/<case>.ps.zarr` and compares VISIBILITY, FLAG, WEIGHT and
UVW with xradio's store cell by cell at equal (time, antenna names, frequency,
polarization); writes `RUN_ROOT/RUN_NAME/x2-<TAG>.json`.
"""

import importlib.metadata as md
import json
import sys
import time
from pathlib import Path

import numpy as np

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
VERSIONS = ["xradio", "arcae", "zarr", "xarray", "numcodecs", "python-casacore"]


def versions():
    return {p: md.version(p) for p in VERSIONS}


def convert(root):
    from xradio.measurement_set import convert_msv2_to_processing_set

    out = {"versions": versions(), "cases": {}}
    (root / "xradio").mkdir(exist_ok=True)
    for case, rel in CASES.items():
        t0 = time.perf_counter()
        try:
            convert_msv2_to_processing_set(
                str(root / "in" / rel),
                str(root / "xradio" / f"{case}.ps.zarr"),
                persistence_mode="w",
            )
            out["cases"][case] = {"seconds": round(time.perf_counter() - t0, 3)}
        except Exception as exc:  # noqa: BLE001 - recorded as writer fails
            out["cases"][case] = {"writer fails": f"{type(exc).__name__}: {exc}"}
        print(case, out["cases"][case], flush=True)
    (root / "xradio" / "convert.json").write_text(json.dumps(out, indent=1) + "\n")


def cells(tree):
    """{(time, a1, a2, frequency, polarization): (VIS, FLAG, WEIGHT)} and
    {(time, a1, a2): UVW} of a store's non-pad cells (base data group)."""
    vis_cells, uvw_cells = {}, {}
    for name, node in tree.children.items():
        if node.attrs.get("type") != "visibility":
            continue
        ds = node.ds
        group = node.attrs["data_groups"]["base"]
        vis = np.asarray(ds[group["correlated_data"]].values)
        flag = np.asarray(ds[group["flag"]].values)
        weight = np.asarray(ds[group["weight"]].values)
        uvw = np.asarray(ds[group.get("uvw", "UVW")].values)
        times = np.asarray(ds["time"].values)
        a1 = [str(a) for a in ds["baseline_antenna1_name"].values]
        a2 = [str(a) for a in ds["baseline_antenna2_name"].values]
        freq = np.asarray(ds["frequency"].values)
        pol = [str(p) for p in ds["polarization"].values]
        pad = np.isnan(uvw).all(axis=2) & np.isnan(vis).all(axis=(2, 3))
        for t, b in zip(*np.nonzero(~pad)):
            # The window (its lowest frequency and size) keeps two windows
            # cells at one time apart.
            key = (float(times[t]), a1[b], a2[b], float(freq.min()), len(freq))
            if key in uvw_cells:
                raise ValueError(f"{name}: cell {key} twice")
            uvw_cells[key] = uvw[t, b].tobytes()
            for f in range(len(freq)):
                for p in range(len(pol)):
                    vis_cells[key[:3] + (float(freq[f]), pol[p])] = (
                        vis[t, b, f, p].tobytes(),
                        bool(flag[t, b, f, p]),
                        weight[t, b, f, p].tobytes(),
                    )
    return vis_cells, uvw_cells


def x2(root, run, tag):
    import xarray as xr
    import xradio.measurement_set.schema  # noqa: F401 - registers the types
    from xradio.measurement_set import open_processing_set
    from xradio.schema.check import check_datatree

    out = {"versions": versions(), "cases": {}}
    for case in CASES:
        store = root / run / f"{case}.ps.zarr"
        ref = root / "xradio" / f"{case}.ps.zarr"
        rec = {}
        if not store.exists():
            rec["X2"] = "not measured (no rang store)"
            out["cases"][case] = rec
            continue
        tree = xr.open_datatree(str(store), engine="zarr")
        issues = check_datatree(tree)
        rec["schema_issues"] = repr(issues)
        rec["schema_ok"] = "No schema issues found" in repr(issues)
        try:
            ps = open_processing_set(str(store))
            rec["open_processing_set"] = f"ok, {len(ps)} partitions"
            rec["xradio_summary_rows"] = len(ps.xr_ps.summary())
        except Exception as exc:  # noqa: BLE001
            rec["open_processing_set"] = f"fails: {type(exc).__name__}: {exc}"
        if ref.exists():
            va, ua = cells(xr.open_datatree(str(store), engine="zarr", chunks=None))
            vb, ub = cells(xr.open_datatree(str(ref), engine="zarr", chunks=None))
            rec["cells_rang"], rec["cells_xradio"] = len(va), len(vb)
            rec["coverage"] = (
                "match" if set(va) == set(vb) and set(ua) == set(ub) else "mismatch"
            )
            common = set(va) & set(vb)
            names = ("VISIBILITY", "FLAG", "WEIGHT")
            for i, n in enumerate(names):
                diff = sum(1 for k in common if va[k][i] != vb[k][i])
                rec[n] = "match" if diff == 0 else f"mismatch ({diff} cells)"
            diff = sum(1 for k in set(ua) & set(ub) if ua[k] != ub[k])
            rec["UVW"] = "match" if diff == 0 else f"mismatch ({diff} cells)"
        else:
            rec["X2 values"] = "not measured (no xradio store)"
        out["cases"][case] = rec
        print(case, {k: v for k, v in rec.items() if k != "schema_issues"}, flush=True)
    (root / run / f"x2-{tag}.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    action, root = sys.argv[1], Path(sys.argv[2])
    if action == "convert":
        convert(root)
    else:
        x2(root, sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else "01")
