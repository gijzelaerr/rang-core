# SPDX-License-Identifier: MIT
"""B1 and B2 of research/tile-cache-242.md: tile reads and time of a whole
and a channel-sliced read of a table with 128 channel tiles per row band.

    python b1.py DIR OUT.json     # with the repo's python/ on PYTHONPATH
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
from rang import core, core_ms, core_ms_write

NROW, NCHAN, NCORR = 64, 4096, 4
TILE = [4, 32, 8]  # casacore order (corr, chan, row): 128 tiles a row band
NTILES = (NCHAN // 32) * (NROW // 8)


def make(path):
    rng = np.random.default_rng(242)
    shape = (NROW, NCHAN, NCORR)
    data = (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)).astype(
        np.complex64
    )
    cols = [
        core_ms_write.makearrcoldesc(
            "DATA", 0j, shape=[NCHAN, NCORR], valuetype="complex"
        )
    ]
    dminfo = {"*1": {"TYPE": "TiledColumnStMan", "NAME": "TD",
                     "SPEC": {"DEFAULTTILESHAPE": TILE}, "COLUMNS": ["DATA"]}}  # fmt: skip
    t = core_ms_write.create_table(path, cols, nrow=NROW, dminfo=dminfo)
    t.putcol("DATA", data)
    t.close()
    return data


def main(directory, out):
    ext = core.extension()
    path = Path(directory) / "b1.tab"
    data = make(path)
    result = {"tiles": NTILES}
    reverse = np.arange(NROW)[::-1].copy()
    cases = (
        ("whole", None, None),
        ("chan100-3999", slice(100, 4000), None),
        ("reversed-whole", None, reverse),
        ("reversed-chan100-3999", slice(100, 4000), reverse),
    )
    for label, chans, rows in cases:
        times, reads = [], []
        for _ in range(5):
            with core_ms.open_table(path) as t:
                before = ext.tile_reads()
                start = time.perf_counter()
                if rows is not None:
                    got = t.getcol_rows("DATA", rows, chans=chans)
                elif chans is None:
                    got = t.getcol("DATA")
                else:
                    got = t.getcol("DATA", chans=chans)
                times.append(time.perf_counter() - start)
                reads.append(ext.tile_reads() - before)
            want = data if rows is None else data[rows]
            want = want if chans is None else want[:, chans]
            assert got.tobytes() == want.tobytes(), label
        result[label] = {"tile_reads": reads[0], "median_s": float(np.median(times))}
    Path(out).write_text(
        json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
