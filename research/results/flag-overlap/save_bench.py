# SPDX-License-Identifier: MIT
"""save_bench.py <ms> <name>: time one flagversions.save of the MS's FLAG
(chunk_rows as the flag stage's session), with cProfile's top entries."""

import cProfile
import pstats
import sys
import time

from rang.formats import flagversions

ms, name = sys.argv[1], sys.argv[2]
rows = int(sys.argv[3]) if len(sys.argv) > 3 else 65536
prof = cProfile.Profile()
t0 = time.perf_counter()
prof.enable()
flagversions.save(ms, name, chunk_rows=rows)
prof.disable()
print(f"save {name}: {time.perf_counter() - t0:.2f} s")
pstats.Stats(prof).sort_stats("tottime").print_stats(8)
