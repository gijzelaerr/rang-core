# SPDX-License-Identifier: MIT
"""Issue #242: the tile cache holds a whole row band of the read region, so
rows in any order read each tile once (research/tile-cache-242.md)."""

import numpy as np
import pytest
from rang import core, core_ms, core_ms_write

NROW, NCHAN, NCORR = 16, 2048, 4
TILE = [4, 16, 4]  # casacore order (corr, chan, row): 128 tiles a row band


@pytest.fixture(scope="module")
def table(tmp_path_factory):
    path = tmp_path_factory.mktemp("tiles") / "t.tab"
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
    dminfo = {
        "*1": {
            "TYPE": "TiledColumnStMan",
            "NAME": "TD",
            "SPEC": {"DEFAULTTILESHAPE": TILE},
            "COLUMNS": ["DATA"],
        }
    }
    t = core_ms_write.create_table(path, cols, nrow=NROW, dminfo=dminfo)
    t.putcol("DATA", data)
    t.close()
    return path, data


@pytest.mark.parametrize("chans", [None, slice(100, 2000)])
def test_rows_out_of_order_read_each_tile_once(table, chans):
    path, data = table
    ext = core.extension()
    rows = np.array([15, 14, 13, 12, 3, 2, 1, 0, 11, 10, 9, 8, 7, 6, 5, 4])
    with core_ms.open_table(path) as t:
        before = ext.tile_reads()
        got = t.getcol_rows("DATA", rows, chans=chans)
        reads = ext.tile_reads() - before
    want = data[rows] if chans is None else data[rows][:, chans]
    assert got.tobytes() == want.tobytes()
    band_tiles = 128 if chans is None else (1999 // 16 - 100 // 16 + 1)
    assert reads == band_tiles * NROW // 4
