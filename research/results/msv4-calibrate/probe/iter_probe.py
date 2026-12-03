# SPDX-License-Identifier: MIT
"""Pre-freeze probe (2026-11-29): MSv2 side only. Fields, partitions, and the
iteration counts of candidate complex terms on the MSv2 path (no store solve)."""

import numpy as np
from rang import core_pipeline as pipe, msv4

OLD = "D:/rang/outputs/msv4-20261116"
NEXT = "D:/rang/outputs/msv4-next-20261125"
scans = {"c1": 1, "c2": 4, "c3": 5, "c4": 8, "c5": 9}
cases = {
    c: f"{OLD}/fixture/outer_scans/1672727931_sdp_l0_scan_{s}.ms"
    for c, s in scans.items()
}
cases.update(
    c8=f"{OLD}/ms/c8-scan9-gaps.ms",
    c11=f"{OLD}/ms/c11-corrected-model.ms",
    c12=f"{OLD}/ms/c12-sigma-row.ms",
    c13=f"{OLD}/ms/c13-no-spectrum-weights.ms",
    c6x=f"{NEXT}/ms-src/c6x.ms",
    c9=f"{NEXT}/ms-src/c9.ms",
)
stores = {c: f"{OLD}/ps/xradio/{c}.ps.zarr" for c in cases}
stores["c6x"] = f"{NEXT}/ps/xradio/c6x-before.ps.zarr"
stores["c9"] = f"{NEXT}/ps/xradio/c9-before.ps.zarr"
terms = {
    "A": dict(
        solint="int",
        freqint=256,
        max_iterations=50,
        stop_criterion=1e-7,
        stop_fraction=0.99,
    ),
    "B": dict(
        solint="inf",
        freqint=64,
        max_iterations=100,
        stop_criterion=1e-6,
        stop_fraction=0.9,
    ),
    "C": dict(
        solint=2,
        freqint=16,
        max_iterations=200,
        stop_criterion=1e-5,
        stop_fraction=0.95,
    ),
    "D": dict(
        solint="int",
        freqint="inf",
        max_iterations=100,
        stop_criterion=1e-6,
        stop_fraction=0.99,
    ),
}
for c, ms in cases.items():
    info = pipe.inspect_ms(ms)
    ps = msv4.open_processing_set(stores[c])
    print(
        c,
        "rows",
        info["nrows"],
        "cell",
        info["cell"],
        "fields",
        info["fields"],
        "in use",
        info["field_ids_in_use"],
        "scans",
        info["scans"],
        "ddids",
        info["ddids"],
        "ants",
        len(info["antennas"]),
        "ws",
        info["weight_spectrum"],
        "| store parts",
        ps.names,
        "refused",
        ps.refused,
    )
    if len(info["ddids"]) > 1:
        continue
    r = info["rows"]
    cross = np.flatnonzero(r["ANTENNA1"] != r["ANTENNA2"])
    from rang import core_ms

    with core_ms.open_table(ms) as t:
        for k, term in terms.items():
            out = []
            for key, idx in pipe._groups(r, cross).items():
                sol = pipe.solve_partition(t, idx, info, term, "as_is", "unity", None)[
                    0
                ]
                out.append((key, sol.iterations, round(sol.converged_fraction, 4)))
            print("   term", k, out)
