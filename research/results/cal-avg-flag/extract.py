# SPDX-License-Identifier: MIT
"""cal-avg-flag: copy the calibrator scans of UHF gate run D (or E2-N) into
this task's run root at their native channels, with the flags D's flag stage started from
(flag version rang_flag_20261127T155237Z, "flags before flag") in FLAG, and
the flags D's flag stage ended with (rang_calibrate_20261127T170456Z) kept
beside it as FLAG_D (the reference of the native rate).

    python extract.py OUT_ROOT [cal-native|e2n-native]
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
from casacore.tables import table, taql

SOURCES = {
    # UHF gate run D (MeerKAT UHF, capture block 1752418159, 4,096 channels)
    "cal-native": (
        Path("/home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms"),
        "flags.rang_flag_20261127T155237Z",
        "flags.rang_calibrate_20261127T170456Z",
        [1, 2, 3, 5, 10],
    ),
    # E2-N (MeerKAT L band, capture block 1735268787, raw L0, 1,024 channels)
    "e2n-native": (
        Path("/home/gijs/rang-data/outputs/e2n-20261116/e2n.ms"),
        "flags.rang_flag_20261117T015729Z",
        "flags.rang_calibrate_20261117T022650Z",
        [1, 2, 3, 4, 14],
    ),
}


def main(root, name="cal-native"):
    root = Path(root)
    D, before, after, SCANS = SOURCES[name]
    BEFORE = Path(str(D) + ".flagversions") / before
    AFTER = Path(str(D) + ".flagversions") / after
    out = root / f"{name}.ms"
    t0 = time.time()
    src = table(str(D), ack=False)
    cols = [c for c in src.colnames() if c not in ("WEIGHT_SPECTRUM", "FLAG_CATEGORY")]
    sel = taql(f"select {','.join(cols)} from $src where SCAN_NUMBER in {SCANS}")
    rows = np.asarray(src.query(f"SCAN_NUMBER in {SCANS}").rownumbers())
    sel.copy(str(out), deep=True, valuecopy=True)
    sel.close()
    t = table(str(out), readonly=False, ack=False)
    assert t.nrows() == len(rows)
    with table(str(BEFORE), ack=False) as fb, table(str(AFTER), ack=False) as fa:
        desc = t.getcoldesc("FLAG")
        desc["name"] = "FLAG_D"
        t.addcols(desc)
        block = 20000
        for s in range(0, len(rows), block):
            r = rows[s : s + block]
            # split at gaps between scans so each read is contiguous
            cuts = np.flatnonzero(np.diff(r) != 1) + 1
            o = s
            for part in np.split(r, cuts):
                n = len(part)
                t.putcol("FLAG", fb.getcol("FLAG", int(part[0]), n), o, n)
                t.putcol("FLAG_D", fa.getcol("FLAG", int(part[0]), n), o, n)
                o += n
    t.close()
    info = {
        "source": str(D),
        "scans": SCANS,
        "rows": len(rows),
        "rows_first_last": [int(rows[0]), int(rows[-1])],
        "flag": BEFORE.name,
        "flag_d": AFTER.name,
        "seconds": round(time.time() - t0, 1),
    }
    (root / f"{name}.json").write_text(json.dumps(info, indent=1))
    print(info)


if __name__ == "__main__":
    main(*sys.argv[1:])
