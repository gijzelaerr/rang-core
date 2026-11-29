# SPDX-License-Identifier: MIT
"""Post hoc, reported checks after M8 and M9 run 01 (2026-11-30; no rule).

    shuffle ROOT OUT     (Windows) the MSv2 kernel on c5, c8, c6x with the
                         cross rows of each time in seeded random orders,
                         against the store's (time, antenna1, antenna2) order,
                         terms TA to TD: largest relative gain difference,
                         flags and iterations equal or not
    pads ROOT OUT        (Windows) M9's c8 stores: FLAG and the corrected
                         variable at pad cells equal the input store's
    schema ROOT OUT      (WSL, xradio 1.3.1) `check_datatree` and
                         `open_processing_set` on input stores and M9's chain
                         outputs (c5, c6x, c11, both writers)

ROOT is `D:/rang/outputs/20261129-msv4-stages` (or its /mnt/d path in WSL).
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = ("c5", "c8", "c6x")
SEEDS = (1, 2, 3)


def shuffle(root, out):
    import numpy as np

    sys.path.insert(0, str(HERE))
    import msv4_calibrate as m8
    from rang import core_config, core_ms, core_pipeline

    cfg = Path(root) / "runs-01" / "cal.yaml"
    config = core_config.validate_file(cfg, ["calibrate"])
    terms = config["calibrate"]["primary"]["terms"]
    result = {}
    for case in CASES:
        ms = m8.paths(root)[case][0]
        info = core_pipeline.inspect_ms(ms)
        r = info["rows"]
        cross = np.flatnonzero(r["ANTENNA1"] != r["ANTENNA2"])
        crec = {}
        with core_ms.open_table(ms) as t:
            for term in terms:
                for key, idx in core_pipeline._groups(r, cross).items():
                    order = idx[np.lexsort((r["ANTENNA2"][idx], r["ANTENNA1"][idx],
                                            r["TIME"][idx]))]  # fmt: skip
                    ref = core_pipeline.solve_partition(t, order, info, term, "as_is",
                                                        "unity", None)[0]  # fmt: skip
                    arms = {"ms_order": idx}
                    for seed in SEEDS:
                        rng = np.random.default_rng(seed)
                        perm = idx[rng.permutation(len(idx))]
                        perm = perm[np.argsort(r["TIME"][perm], kind="stable")]
                        arms[f"seed{seed}"] = perm
                    for name, rows in arms.items():
                        sol = core_pipeline.solve_partition(t, rows, info, term, "as_is",
                                                            "unity", None)[0]  # fmt: skip
                        k = f"{term['name']} {key} {name}"
                        crec[k] = {
                            "bit_identical": sol.gains.tobytes() == ref.gains.tobytes(),
                            "max_rel": m8.max_rel(sol.gains, ref.gains),
                            "flags_equal": bool(np.array_equal(sol.flags, ref.flags)),
                            "iterations": [int(sol.iterations), int(ref.iterations)],
                        }
        summary = {
            "solves": len(crec),
            "bit_identical": sum(v["bit_identical"] for v in crec.values()),
            "max_rel": max((v["max_rel"] or 0.0) for v in crec.values()),
            "flags_differ": sum(not v["flags_equal"] for v in crec.values()),
            "iterations_differ": sum(
                v["iterations"][0] != v["iterations"][1] for v in crec.values()
            ),
            "ms_order_bit_identical": all(
                v["bit_identical"] for k, v in crec.items() if k.endswith("ms_order")
            ),
        }
        result[case] = {"summary": summary, "solves": crec}
        print(case, summary, flush=True)
    Path(out).write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")


def pads(root, out):
    import numpy as np
    from rang import msv4

    result = {}
    for arm in ("xradio", "xms-auto"):
        before = msv4.open_processing_set(Path(root) / "inputs" / "ps" / arm / "c8.ps.zarr")
        after = msv4.open_processing_set(
            Path(root) / "apply-01" / "c8" / arm / "a0.ps.zarr"
        )
        rec = {}
        for name in before.names:
            b, a = before.partition(name), after.partition(name, "corrected")
            ti, bi = b.cells()
            pad = np.ones((len(b.time), b.nbaseline), bool)
            pad[ti, bi] = False
            vis_b = np.asarray(b.ds[b.variables["correlated_data"]].values)[pad]
            cor_a = np.asarray(a.ds[a.variables["correlated_data"]].values)[pad]
            fl_b = np.asarray(b.ds[b.variables["flag"]].values)[pad]
            fl_a = np.asarray(a.ds[a.variables["flag"]].values)[pad]
            rec[name] = {
                "pad_cells": int(pad.sum()),
                "corrected_at_pads_equals_base": vis_b.tobytes() == cor_a.tobytes(),
                "flag_at_pads_unchanged": fl_b.tobytes() == fl_a.tobytes(),
                "rows_flag_changed": bool(
                    (np.asarray(b.ds[b.variables["flag"]].values)[~pad]
                     != np.asarray(a.ds[a.variables["flag"]].values)[~pad]).any()
                ),  # fmt: skip
            }
        result[arm] = rec
        print(arm, rec, flush=True)
    Path(out).write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")


def schema(root, out):
    from importlib.metadata import version

    from xradio.measurement_set import open_processing_set
    from xradio.schema.check import check_datatree

    root = Path(root)
    result = {"versions": {n: version(n) for n in ("xradio", "xarray", "zarr")}}
    for case in ("c5", "c6x", "c11"):
        for arm in ("xradio", "xms-auto"):
            paths = {
                "input": root / "inputs" / "ps" / arm / f"{case}.ps.zarr",
                "chain": root / "apply-01" / case / arm / "chain.ps.zarr",
            }
            entry = {}
            for k, p in paths.items():
                try:
                    tree = open_processing_set(str(p))
                    groups = {
                        n: sorted(tree[n].attrs["data_groups"]) for n in tree.children
                    }
                    entry[k] = {"issues": str(check_datatree(tree)), "groups": groups}
                except Exception as exc:  # noqa: BLE001
                    entry[k] = {"error": f"{type(exc).__name__}: {exc}"}
            entry["issues_equal"] = entry["input"].get("issues") == entry["chain"].get(
                "issues"
            )
            result[f"{case}/{arm}"] = entry
            print(case, arm, entry["issues_equal"], entry["chain"].get("groups"),
                  entry["chain"].get("error", ""), flush=True)  # fmt: skip
    Path(out).write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    {"shuffle": shuffle, "pads": pads, "schema": schema}[sys.argv[1]](sys.argv[2], sys.argv[3])
