# SPDX-License-Identifier: MIT
"""asec-521: does `core_flag.flag_rows` use the threads it has?

`micro521.py MS STRATEGY [N [FIELD]]`: the first N (default 4) scans of
field FIELD (default 1). Each scan's DATA and FLAG are read, then flagged (a)
one call after the other and (b) all N calls at once on N Python threads
(the core releases the GIL). Prints wall and process CPU seconds
(`os.times`, user + sys) of each, and whether (b)'s flags equal (a)'s.
Uncorrected DATA: the cost of the passes, not Asec's flags. The thread
count is the process's (`RAYON_NUM_THREADS`)."""

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from rang import core_flag, core_ms

ms, strategy = sys.argv[1], sys.argv[2]
count = int(sys.argv[3]) if len(sys.argv) > 3 else 4
field = int(sys.argv[4]) if len(sys.argv) > 4 else 1
strategies = core_flag.parse_strategy(Path(strategy).read_text())
masks = [core_flag.load_static_mask(p) for p in core_flag.static_mask_files()]
with core_ms.open_table(ms + "/ANTENNA") as t:
    positions = np.asarray(t.getcol("POSITION"), np.float64)
with core_ms.open_table(ms + "/SPECTRAL_WINDOW") as t:
    chan_freq = np.asarray(t.getcol("CHAN_FREQ", 0, 1)[0], np.float64)
    chan_width = np.asarray(t.getcol("CHAN_WIDTH", 0, 1)[0], np.float64)
with core_ms.open_table(ms + "/POLARIZATION") as t:
    corr = np.asarray(t.getcol("CORR_TYPE", 0, 1)[0], np.int32)
groups = []
with core_ms.open_table(ms) as t:
    meta = {
        k: t.getcol(k)
        for k in ("FIELD_ID", "SCAN_NUMBER", "ANTENNA1", "ANTENNA2", "TIME")
    }
    scans = np.unique(meta["SCAN_NUMBER"][meta["FIELD_ID"] == field])[:count]
    for scan in scans:
        rows = np.flatnonzero(
            (meta["FIELD_ID"] == field) & (meta["SCAN_NUMBER"] == scan)
        )
        groups.append(
            (
                t.getcol_rows("DATA", rows),
                np.asarray(t.getcol_rows("FLAG", rows), bool),
                meta["ANTENNA1"][rows],
                meta["ANTENNA2"][rows],
                meta["TIME"][rows],
            )
        )
print(
    f"field {field} scans {[int(s) for s in scans]} rows {[len(g[0]) for g in groups]} "
    f"RAYON_NUM_THREADS {os.environ.get('RAYON_NUM_THREADS')}"
)


def one(g):
    return core_flag.flag_rows(
        g[0], g[1], g[2], g[3], g[4], positions, chan_freq, chan_width, corr,
        strategies, masks=masks, want_intensity=False, want_stages=False,
    )["flags"]  # fmt: skip


def cpu():
    t = os.times()
    return t.user + t.system


for rep in range(2):
    c0, t0 = cpu(), time.perf_counter()
    serial = [one(g) for g in groups]
    wall, used = time.perf_counter() - t0, cpu() - c0
    print(
        f"rep {rep} serial   wall {wall:7.2f} s  cpu {used:7.2f} s  cpu/wall {used / wall:5.2f}"
    )
    c0, t0 = cpu(), time.perf_counter()
    with ThreadPoolExecutor(len(groups)) as pool:
        par = list(pool.map(one, groups))
    wall, used = time.perf_counter() - t0, cpu() - c0
    same = all(np.array_equal(a, b) for a, b in zip(serial, par))
    print(
        f"rep {rep} parallel wall {wall:7.2f} s  cpu {used:7.2f} s  cpu/wall {used / wall:5.2f}  equal {same}"
    )
