# SPDX-License-Identifier: MIT
"""Issue #637: a fork copies rayon's pool without its threads, so work given
to the pool in the child is never done. Table reads and writes in a child
forked after the pool started must not wait for it."""

import multiprocessing
import sys

import numpy as np
import pytest
from snel import core_ms, core_ms_write
from test_put_tiles_637 import LARGE, NCHAN, NCORR, make, values

pytestmark = [
    pytest.mark.skipif(
        not core_ms_write.has_creator(),
        reason="extension built without the table writer",
    ),
    pytest.mark.skipif(
        sys.platform == "darwin"
        or "fork" not in multiprocessing.get_all_start_methods(),
        reason="needs a fork that is safe once threads have started",
    ),
    pytest.mark.filterwarnings("ignore:.*fork.*:DeprecationWarning"),
]
NROW = 9000  # DATA 16.5 MiB, FLAG 2.1 MiB


def _child(path, name, value, pipe):
    with core_ms_write.open_table(path, readonly=False) as t:
        t.putcol(name, value)
    with core_ms.open_table(path) as t:
        pipe.send(bool(np.array_equal(t.getcol(name), value)))


@pytest.mark.parametrize("name", ["DATA", "FLAG"])
def test_table_io_in_a_forked_child(tmp_path, name):
    # Channels cut into tiles: a large put assembles them on the pool.
    table = make(tmp_path / "x.tab", [name], (NCORR, 16, 64), NROW)
    first, second = (values(name, (NROW, NCHAN, NCORR), i) for i in (1, 2))
    assert first.nbytes >= LARGE
    with core_ms_write.open_table(table, readonly=False) as t:
        t.putcol(name, first)  # the pool runs in this process
    with core_ms.open_table(table) as t:
        np.testing.assert_array_equal(t.getcol(name), first)
    ctx = multiprocessing.get_context("fork")
    here, there = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_child, args=(table, name, second, there))
    child.start()
    there.close()
    try:
        assert here.poll(60), "the forked child hangs"
        assert here.recv()
        child.join(60)
        assert child.exitcode == 0
    finally:
        child.kill()
        child.join()
    with core_ms.open_table(table) as t:
        np.testing.assert_array_equal(t.getcol(name), second)
