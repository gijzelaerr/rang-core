# SPDX-License-Identifier: MIT
"""Time `flagversions._create` alone (#457): `python createbench.py <dir>
<nrow> <nchan> <repeats>`; ran under py-spy --native, outside the lock."""

import shutil
import sys
import time
from pathlib import Path

from rang.formats import flagversions as fv

out = Path(sys.argv[1])
nrow, nchan = int(sys.argv[2]), int(sys.argv[3])
for i in range(int(sys.argv[4])):
    p = out / f"c{i}"
    t0 = time.perf_counter()
    t = fv._create(p, "x", nrow, nchan, 4)
    t1 = time.perf_counter()
    t.close()
    t2 = time.perf_counter()
    print(f"create {t1 - t0:.3f} close {t2 - t1:.3f}", flush=True)
    shutil.rmtree(p)
