# SPDX-License-Identifier: MIT
"""Issue #491: the table writer reads back through data-file handles it keeps
open between reads, and a flush that leaves a tiled header's bytes as they
are does not write it again. Every read through the writer must still see
every write before it, whatever changed in between."""

import importlib.util
import os
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
NROW, NCHAN = 300, 16


@pytest.fixture(params=["ssm", "tiled"])
def ms(request, tmp_path):
    return w1.make_ms(tmp_path / "x.ms", NROW, NCHAN, flag=request.param)


def column(ms, name):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def test_reads_through_the_writer_see_every_write(ms):
    rng = np.random.default_rng(491)
    flag = column(ms, "FLAG")
    flag_row = column(ms, "FLAG_ROW")
    weight = column(ms, "WEIGHT")
    with core_ms_write.open_table(ms, readonly=False) as t:
        # Short reads and flushed puts, alternating, on every kind of
        # column the writer keeps a handle of (tiled, scalar, array).
        for _ in range(40):
            s = int(rng.integers(0, NROW - 4))
            n = int(rng.integers(1, 4))
            np.testing.assert_array_equal(t.getcol("FLAG", s, n), flag[s : s + n])
            flag[s : s + n] = rng.random((n, NCHAN, 4)) < 0.5
            t.putcol("FLAG", flag[s : s + n], s)
            t.flush()
            np.testing.assert_array_equal(t.getcol("FLAG", s, n), flag[s : s + n])
            flag_row[s : s + n] = ~flag_row[s : s + n]
            t.putcol("FLAG_ROW", flag_row[s : s + n], s)
            weight[s] = rng.random(4).astype(np.float32)
            t.putcol("WEIGHT", weight[s : s + 1], s)
            rows = np.sort(rng.choice(NROW, 5, replace=False))
            np.testing.assert_array_equal(
                t.getcol_rows("FLAG_ROW", rows), flag_row[rows]
            )
            np.testing.assert_array_equal(t.getcol_rows("WEIGHT", rows), weight[rows])
        # Rows added and written, then a column added and written.
        t.addrows(20)
        more = rng.random((20, NCHAN, 4)) < 0.5
        t.putcol("FLAG", more, NROW)
        flag = np.concatenate([flag, more])
        np.testing.assert_array_equal(t.getcol("FLAG", NROW - 2, 22), flag[NROW - 2 :])
        t.addcols(core_ms_write.makearrcoldesc("EXTRA", 0.0, shape=[4]))
        extra = rng.random((NROW + 20, 4))
        t.putcol("EXTRA", extra)
        np.testing.assert_array_equal(t.getcol("EXTRA", 5, 3), extra[5:8])
        np.testing.assert_array_equal(t.getcol("FLAG", 0, 0), flag)
        flag_rows = t.getcol("FLAG_ROW", 0, NROW)
    np.testing.assert_array_equal(flag_rows, flag_row)
    np.testing.assert_array_equal(column(ms, "FLAG"), flag)
    np.testing.assert_array_equal(column(ms, "FLAG_ROW")[:NROW], flag_row)
    np.testing.assert_array_equal(column(ms, "WEIGHT")[:NROW], weight)
    np.testing.assert_array_equal(column(ms, "EXTRA"), extra)


def test_a_put_into_existing_tiles_leaves_the_tiled_headers(tmp_path):
    ms = w1.make_ms(tmp_path / "x.ms", NROW, NCHAN, flag="tiled")
    headers = [
        p
        for p in ms.iterdir()
        if p.name.startswith("table.f") and (ms / f"{p.name}_TSM0").is_file()
    ]
    assert len(headers) == 2  # DATA and FLAG
    before = {p: p.read_bytes() for p in headers}
    old = 1_000_000_000
    for p in headers:
        os.utime(p, (old, old))
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", np.ones((3, NCHAN, 4), bool), 10)
        t.flush()
        assert [int(p.stat().st_mtime) for p in headers] == [old, old]
        assert {p: p.read_bytes() for p in headers} == before
        # A header that changes is written: more rows extend the cubes.
        t.addrows(5)
        t.flush()
        assert all(int(p.stat().st_mtime) != old for p in headers)
    np.testing.assert_array_equal(
        column(ms, "FLAG")[10:13], np.ones((3, NCHAN, 4), bool)
    )
