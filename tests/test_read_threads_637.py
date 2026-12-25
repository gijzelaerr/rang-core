# SPDX-License-Identifier: MIT
"""Issue #637: a read of 8 MiB or more of a tiled column is split over
rayon's threads (`Tsm::read_ascending`). Smaller reads stay on the calling
thread, so many small reads give what one large one must; and one thread
gives the errors that several must."""

import json
import multiprocessing
import os
import subprocess
import sys

import numpy as np
import pytest
from snel import core_ms, core_ms_write
from test_put_tiles_637 import NCHAN, NCORR, VALUES, make, small_puts, values

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
LARGE = 8 << 20  # twice ms.rs READ_PIECE_BYTES
ROWS = {"DATA": 9000, "FLAG": 60000, "WEIGHT_SPECTRUM": 15000}


def filled(path, name, tile, nrow, seed=1, **kw):
    table = make(path, [name], tile, nrow, **kw)
    v = values(name, (nrow, NCHAN, NCORR), seed)
    with core_ms_write.open_table(table, readonly=False) as t:
        t.putcol(name, v)
    return table, v


@pytest.mark.parametrize("endian", ["little", "big"])
@pytest.mark.parametrize("name", sorted(VALUES))
@pytest.mark.parametrize("tile", [(NCORR, NCHAN, 64), (NCORR, 16, 37), (3, 7, 5)])
def test_a_large_read_gives_the_values(tmp_path, tile, name, endian):
    nrow = ROWS[name]
    table, v = filled(tmp_path / "x.tab", name, tile, nrow, endian=endian)
    keep = np.flatnonzero(np.random.default_rng(3).random(nrow) < 0.9)
    with core_ms.open_table(table) as t:
        whole = t.getcol(name)
        assert whole.nbytes >= LARGE
        np.testing.assert_array_equal(whole, v)
        np.testing.assert_array_equal(t.getcol(name, 101, nrow - 154), v[101:-53])
        np.testing.assert_array_equal(t.getcol_rows(name, keep), v[keep])
        cut = slice(5, 55)  # some channels: gaps in every tile
        np.testing.assert_array_equal(t.getcol(name, chans=cut), v[:, cut])
    # The writer lends its own file handles to its reads (#491).
    with core_ms_write.open_table(table, readonly=False) as t:
        t.putcol(name, v[:10], 20)
        v[20:30] = v[:10]
        np.testing.assert_array_equal(t.getcol(name), v)


def test_rows_of_two_hypercubes_interleaved(tmp_path):
    """One hypercube's rows in blocks between another's: a thread's rows
    start inside a tile that the thread before it reads too."""
    block, nrow = 1000, 14000
    table = make(
        tmp_path / "x.tab", ["DATA"], (NCORR, 16, 64), nrow, kind="TiledShapeStMan"
    )
    v = values("DATA", (nrow, NCHAN, NCORR), 1)
    half = NCHAN // 2
    with core_ms_write.open_table(table, readonly=False) as t:
        for start in range(0, nrow, block):
            nchan = half if start // block % 2 else NCHAN
            small_puts(t, "DATA", v[start : start + block, :nchan], start)
    full = np.flatnonzero(np.arange(nrow) // block % 2 == 0)
    with core_ms.open_table(table) as t:
        got = t.getcol_rows("DATA", full)
        assert got.nbytes >= LARGE
        np.testing.assert_array_equal(got, v[full])
        with pytest.raises(OSError, match="differ in shape"):
            t.getcol("DATA")


READER = """
import json, sys
from snel import core_ms
out = []
for path in sys.argv[1:]:
    try:
        with core_ms.open_table(path) as t:
            out.append(["values", str(t.getcol("DATA").shape)])
    except Exception as e:
        out.append([type(e).__name__, str(e)])
print(json.dumps(out))
"""


def read_with(threads, paths):
    env = {**os.environ, "RAYON_NUM_THREADS": str(threads)}
    run = subprocess.run(
        [sys.executable, "-c", READER, *map(str, paths)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return json.loads(run.stdout)


def test_damaged_tables_give_the_error_of_one_thread(tmp_path):
    """A failure on any thread fails the read, with the error of the first
    row that has one: no array comes back partly filled."""
    nrow, block = 9000, 3000
    paths = []

    def damaged(name):
        paths.append(make(tmp_path / name, ["DATA"], (NCORR, 16, 64), nrow))
        return paths[-1]

    def tiles(table):
        (path,) = table.glob("table.f*_TSM*")
        return path

    whole = filled(tmp_path / "whole.tab", "DATA", (NCORR, 16, 64), nrow)[0]
    for share in (0.0, 0.3, 0.6, 0.999):  # cut in one thread's part or more
        path = tiles(damaged(f"cut{share}.tab"))
        os.truncate(path, int(path.stat().st_size * share))
    tiles(damaged("nofile.tab")).unlink()
    # The last block's hypercube is in a file that is gone.
    two = make(
        tmp_path / "two.tab", ["DATA"], (NCORR, 16, 64), nrow, kind="TiledShapeStMan"
    )
    with core_ms_write.open_table(two, readonly=False) as t:
        for b, nchan in enumerate((NCHAN, NCHAN, NCHAN // 2)):
            small_puts(t, "DATA", values("DATA", (block, nchan, NCORR), b), b * block)
    paths.append(two)

    want = read_with(1, [whole, *paths])
    got = read_with(4, [whole, *paths])
    assert got == want
    assert want[0] == ["values", str((nrow, NCHAN, NCORR))]
    assert [kind for kind, _ in want[1:]] == ["OSError"] * len(paths)


def _read(path, queue):
    with core_ms.open_table(path) as t:
        queue.put(t.getcol("DATA"))


def _write(path, queue):
    with core_ms.open_table(path) as t:
        value = 2 * t.getcol("DATA", 0, 2000)
    with core_ms_write.open_table(path, readonly=False) as t:
        t.putcol("DATA", value)
    queue.put(value)


@pytest.mark.skipif(
    "fork" not in multiprocessing.get_all_start_methods(), reason="needs fork"
)
@pytest.mark.filterwarnings("ignore:.*fork.*:DeprecationWarning")
@pytest.mark.parametrize("work", [_read, _write])
def test_a_forked_child_does_not_wait_for_threads_it_lacks(tmp_path, work):
    """A fork copies rayon's pool without its threads."""
    table, v = filled(tmp_path / "x.tab", "DATA", (NCORR, 16, 64), 9000)
    with core_ms.open_table(table) as t:
        t.getcol("DATA")  # the pool runs in this process
    ctx = multiprocessing.get_context("fork")
    queue = ctx.SimpleQueue()
    child = ctx.Process(target=work, args=(table, queue))
    child.start()
    try:
        assert queue._reader.poll(60)
        got = queue.get()
        child.join(60)
        assert child.exitcode == 0
    finally:
        child.kill()
    if work is _write:
        v[:2000] *= 2
        np.testing.assert_array_equal(got, v[:2000])
        with core_ms.open_table(table) as t:
            np.testing.assert_array_equal(t.getcol("DATA"), v)
    else:
        np.testing.assert_array_equal(got, v)
