# SPDX-License-Identifier: MIT
import numpy as np
from rang import msv4

OLD = "D:/rang/outputs/msv4-20261116"
NEXT = "D:/rang/outputs/msv4-next-20261125"
for arm in ("xradio", "xms-auto"):
    ps = msv4.open_processing_set(f"{OLD}/ps/{arm}/c11.ps.zarr")
    p = ps.names[0]
    d = ps.partition(p, "base").rows()["DATA"]
    m = ps.partition(p, "model").rows()["DATA"]
    c = ps.partition(p, "corrected").rows()["DATA"]
    print(
        arm,
        "c11 model==data",
        np.array_equal(m, d),
        "model unique",
        np.unique(m)[:4],
        "corr==data",
        np.array_equal(c, d),
    )
    ps = msv4.open_processing_set(f"{NEXT}/ps/{arm}/c6x-before.ps.zarr")
    parts = ps.partitions()
    print(
        arm,
        "c6x",
        [
            (
                q.name,
                sorted(set(q.field_name)),
                sorted(set(q.scan_name))[:3],
                len(q.frequency),
                q.polarization,
            )
            for q in parts
        ],
    )
    print("  fmap", msv4.field_map(parts))
    ps = msv4.open_processing_set(f"{NEXT}/ps/{arm}/c9-before.ps.zarr")
    print(arm, "c9", [(q.name, len(q.frequency)) for q in ps.partitions()])
