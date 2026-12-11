"""Issue #455: does the MS writer's rename (table.dat, table.f<seq> header)
fail on Windows while a reader holds the file open? Readers: the Rust
MsTable (kept alive, columns read), and a Python open() handle."""

import os
import pathlib
import shutil
import sys

sys.path.insert(0, "C:/Users/gijsm/Worktrees/rang/cal-concurrent-win/tests")
import numpy as np
from rang import core_ms
from rang import core_writeback as wb
from test_c2e_calibrate import calibrator_ms

root = pathlib.Path(sys.argv[1])
src = calibrator_ms(root / "src.ms", seed=82)


def flip(ms):
    with wb.WriteBack(ms, stage="test") as w:
        f = w.read("FLAG", 0, 8)
        w.write_flags(0, ~f)


def files(ms):
    return sorted(
        p.name
        for p in ms.iterdir()
        if p.is_file() and (p.name == "table.dat" or p.name.startswith("table.f"))
    )


# 1. Rust readers alive across the write.
ms = shutil.copytree(src, root / "rust.ms")
with core_ms.known_rows(ms):
    t = core_ms.open_table(ms).__enter__()
    data = t.getcol("DATA")
    flag = t.getcol("FLAG")
    flip(ms)
    ok = np.array_equal(t.getcol("DATA"), data)
    print("rust reader alive across write: write ok; DATA re-read equal:", ok)
# 2. Python handles on every table.dat / table.f* across the write.
ms = shutil.copytree(src, root / "py.ms")
hs = [open(ms / n, "rb") for n in files(ms)]  # noqa: SIM115 - held on purpose
try:
    flip(ms)
    print("python handles on", files(ms), ": write ok")
except Exception as e:  # noqa: BLE001 - reported
    print(
        "python handles on",
        [h.name.split(os.sep)[-1] for h in hs],
        ": write FAILED:",
        type(e).__name__,
        e,
    )
finally:
    for h in hs:
        h.close()
