# SPDX-License-Identifier: MIT
"""Section 8.1's MS map check (research/sband-gate.md): the development MS's main
table (SCAN_NUMBER, FIELD_ID, TIME) and its FIELD, SPECTRAL_WINDOW and FEED tables
against section 2's lists (the run log's table) and the conversion's ms-map.json.
Reads no DATA, FLAG or weight value.

    python sg_mapcheck.py S0|S1 MS MS_MAP_JSON         rc 0 when everything is equal
"""

import json
import sys
from pathlib import Path

import numpy as np

# (MS scan, field, dumps): the note's section 2, in scan order
WANT = {
    "S0": [(1, "J1939-6342", 74), (2, "J1331+3030", 74), (3, "J1311-2216", 15),
           (4, "A3528S", 224), (5, "J1311-2216", 14), (6, "A3528S", 224),
           (7, "J1311-2216", 14)],
    "S1": [(1, "3C138", 39), (2, "PKS0408-658", 37), (3, "J0825-5010", 18),
           (4, "NGC2997", 101), (5, "J0825-5010", 18), (6, "NGC2997", 101),
           (7, "J0825-5010", 19)],
}  # fmt: skip
ROWS = {"S0": 1_056_267, "S1": 531_468}
CHAN = {"S0": (1750.0, 2624.79), "S1": (1968.75, 2843.54)}


def main(block, ms, map_json):
    from rang import core_ms

    ms = Path(ms)
    with core_ms.open_table(ms / "FIELD") as t:
        names = [str(n) for n in t.getcol("NAME")]
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        f = np.asarray(t.getcol("CHAN_FREQ"), np.float64)[0] / 1e6
    with core_ms.open_table(ms / "FEED") as t:
        angle = np.unique(np.asarray(t.getcol("RECEPTOR_ANGLE"), np.float64))
    with core_ms.open_table(ms) as t:
        scan, fid, time = (np.asarray(t.getcol(c)) for c in ("SCAN_NUMBER", "FIELD_ID", "TIME"))
        columns = sorted(t.colnames())
    got = []
    for s in np.unique(scan):
        at = scan == s
        (field,) = np.unique(fid[at])
        got.append((int(s), names[field], len(np.unique(time[at]))))
    receipt = json.loads(Path(map_json).read_text())
    again = [(x["scan"], x["field"][0], x["dumps"]) for x in receipt["scans"]]
    checks = {
        "scans equal section 2": got == WANT[block],
        "scans equal the receipt": got == again,
        "rows": len(scan) == ROWS[block],
        "4096 channels": len(f) == 4096,
        "channel range": abs(f[0] - CHAN[block][0]) < 0.01 and abs(f[-1] - CHAN[block][1]) < 0.01,
        "RECEPTOR_ANGLE -pi/2": bool(np.allclose(angle, -np.pi / 2, atol=1e-6)),
        "columns equal the receipt": columns == sorted(receipt["columns"]),
        "conversion token check": receipt["token_check"]["hits"] == [],
    }
    print(got, f"{f[0]:.3f}-{f[-1]:.3f} MHz", len(scan), "rows")
    for k, v in checks.items():
        print("OK" if v else "FAILED", k)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
