# SPDX-License-Identifier: MIT
"""Issue #100: compare a rang K table with CASA's (FPARAM, FLAG, ANTENNA1,
TIME), row by row. python compare.py CASA_TABLE RANG_TABLE"""

import sys
from pathlib import Path

import numpy as np
from rang import core_ms


def read(path):
    with core_ms.open_table(Path(path)) as t:
        return [t.getcol(c) for c in ("FPARAM", "FLAG", "ANTENNA1", "TIME")]


casa, rang = read(sys.argv[1]), read(sys.argv[2])
assert casa[0].shape == rang[0].shape, (casa[0].shape, rang[0].shape)
ok = ~casa[1] & ~rang[1]
print(
    f"rows {len(casa[2])}; antennas equal {bool((casa[2] == rang[2]).all())}; "
    f"max |dTIME| {np.abs(casa[3] - rang[3]).max():.3g} s; "
    f"flags equal {bool((casa[1] == rang[1]).all())} (CASA {int(casa[1].sum())}, "
    f"rang {int(rang[1].sum())}); max |dtau| {np.abs(casa[0] - rang[0])[ok].max():.3g} ns"
)
