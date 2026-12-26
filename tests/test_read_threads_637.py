# SPDX-License-Identifier: MIT
"""Issue #637: a read of 8 MiB or more of a tiled column is split over
rayon's threads (`Tsm::read_ascending`). Smaller reads stay on the calling
thread, so many small reads give what one large one must; and one thread
gives the errors that several must."""

import json
import os
import subprocess
import sys

import numpy as np
import pytest
from snel import core_ms, core_ms_write
from test_large_tables_270 import sparse  # noqa: F401
from test_put_tiles_637 import NCHAN, NCORR, TYPES, VALUES, make, small_puts, values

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
import json, re, sys
from pathlib import Path
from snel import core_ms

def memory(field):
    status = Path("/proc/self/status")
    if not status.exists():
        return 0
    return int(re.search(rf"{field}:\\s+(\\d+)", status.read_text())[1]) / 1024

out = []
cut = json.loads(sys.argv[1])
for path in sys.argv[2:]:
    with core_ms.open_table(path) as t:
        before = memory("VmRSS")
        if before:
            Path("/proc/self/clear_refs").write_text("5")
        try:
            v = t.getcol("DATA", chans=cut and slice(*cut))
            got = ["values", str(v.shape)]
        except Exception as e:
            got = [type(e).__name__, str(e)]
        got.append(memory("VmHWM") - before)
        out.append(got)
tasks = Path("/proc/self/task")
print(json.dumps([out, len(list(tasks.iterdir())) if tasks.exists() else 1]))
"""


def read_with(threads, paths, cut=None):
    """[kind, message or shape] of a read of each table in a new process,
    the MiB by which each raised its peak memory, and its threads (Linux)."""
    env = {**os.environ, "RAYON_NUM_THREADS": str(threads)}
    run = subprocess.run(
        [sys.executable, "-c", READER, json.dumps(cut), *map(str, paths)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    reads, tasks = json.loads(run.stdout.splitlines()[-1])
    return [r[:2] for r in reads], [r[2] for r in reads], tasks


def u4(*numbers):
    return np.array(numbers, ">u4").tobytes()  # as the header has them


def edit(table, *changes, times=1):
    """Replace bytes that occur `times` times in the tiled header."""
    (header,) = (
        p for p in table.glob("table.f?") if list(table.glob(f"{p.name}_TSM*"))
    )
    raw = header.read_bytes()
    for old, new in changes:
        assert raw.count(old) == times
        raw = raw.replace(old, new)
    header.write_bytes(raw)


BLOCK, TILE = 3000, (NCORR, 16, 64)


def three_blocks(path, nchans):
    """Three blocks of rows with `nchans` channels: a hypercube for each."""
    kind = "TiledShapeStMan"
    table = make(path, ["DATA"], TILE, 3 * BLOCK, kind=kind)
    with core_ms_write.open_table(table, readonly=False) as t:
        for b, n in enumerate(nchans):
            small_puts(t, "DATA", values("DATA", (BLOCK, n, NCORR), b), b * BLOCK)
    return table


def test_damaged_tables_give_the_error_of_one_thread(tmp_path):
    """A failure on any thread fails the read, with the error of the first
    row that has one: no array comes back partly filled."""
    nrow = 3 * BLOCK
    whole = filled(tmp_path / "whole.tab", "DATA", TILE, nrow)[0]
    paths, expect = [whole], ["9000"]

    def tiles(table):
        (path,) = table.glob("table.f*_TSM*")
        return path

    for share in (0.0, 0.3, 0.6, 0.999):  # cut in one thread's part or more
        paths.append(make(tmp_path / f"cut{share}.tab", ["DATA"], TILE, nrow))
        path = tiles(paths[-1])
        os.truncate(path, int(path.stat().st_size * share))
        expect.append("failed to fill whole buffer")
    paths.append(make(tmp_path / "nofile.tab", ["DATA"], TILE, nrow))
    tiles(paths[-1]).unlink()
    expect.append("No such file" if os.name == "posix" else "TSM")

    # The last block's hypercube, given the cells of the others.
    def last_block(name, *changes):
        table = three_blocks(tmp_path / name, (NCHAN, NCHAN, 20))
        edit(table, (u4(NCORR, 20, BLOCK), u4(NCORR, NCHAN, BLOCK)), *changes)
        paths.append(table)
        return max(table.glob("table.f*_TSM*"))

    os.truncate(last_block("short.tab"), 1 << 20)
    expect.append("TSM2: read of")
    last_block("lost.tab").unlink()
    expect.append("TSM2: ")

    # A shape mismatch in the second block comes before what is wrong with
    # the third: a tile of no rows, a hypercube that does not exist.
    table = three_blocks(tmp_path / "zero.tab", (NCHAN, 30, 20))
    header = next(p for p in table.glob("table.f?") if b"TiledSh" in p.read_bytes())
    raw = header.read_bytes()
    at = raw.rindex(u4(*TILE))
    header.write_bytes(raw[:at] + u4(NCORR, 16, 0) + raw[at + 12 :])
    paths.append(table)
    expect.append("differ in shape")
    paths.append(three_blocks(tmp_path / "cube.tab", (NCHAN, 30, 20)))
    edit(paths[-1], (u4(1, 2, 3), u4(1, 2, 9)))
    expect.append("differ in shape")

    want, _, _ = read_with(1, paths)
    got, _, _ = read_with(4, paths)
    assert got == want
    assert [kind for kind, _ in want] == ["values"] + ["OSError"] * (len(paths) - 1)
    for (_, text), part in zip(want, expect, strict=True):
        assert part in text


def claimed_tiles(path, length):
    """A table whose header claims tiles of 8 GiB, its tile file `length` long."""
    table = make(path, ["DATA"], TILE, 30000)
    # The hypercube's tile, and the default one.
    edit(table, (u4(*TILE), u4(NCORR, 1 << 22, 64)), times=2)
    (tiles,) = table.glob("table.f*_TSM*")
    os.truncate(tiles, 0)
    os.truncate(tiles, length)
    return table


# 9.2 MiB of output; 128 MiB of the claimed tile lie between two rows.
def most_memory(threads):
    return 9.2 + 4 * threads + 16


@pytest.mark.parametrize("threads", [1, 4])
def test_a_claimed_tile_size_is_not_allocated(tmp_path, threads):
    table = claimed_tiles(tmp_path / "x.tab", 0)
    ((kind, text),), (rise,), _ = read_with(threads, [table], [0, 10])
    assert kind == "OSError" and "failed to fill whole buffer" in text
    assert rise < most_memory(threads)


@pytest.mark.parametrize("threads", [1, 4])
def test_bytes_between_the_rows_are_not_kept(tmp_path, threads, sparse):  # noqa: F811
    """The same tiles in a file that has them: 3.75 TiB, all of it a hole."""
    path = tmp_path / "x.tab"
    try:
        table = claimed_tiles(path, (8 << 30) * 480)
    except OSError as e:
        pytest.skip(f"no file of that size here: {e}")
    (got,), (rise,), _ = read_with(threads, [table], [0, 10])
    assert got == ["values", str((30000, 10, NCORR))]
    assert rise < most_memory(threads)


def test_a_damaged_first_hypercube_is_an_error_before_the_output(tmp_path):
    """Cells of 32 GiB in tiles of no rows: allocating the output, here
    hundreds of TiB, would end the process."""
    table = make(tmp_path / "x.tab", ["DATA"], TILE, 9000)
    edit(table, (u4(*TILE), u4(NCORR, 16, 0)), times=2)
    edit(table, (u4(NCORR, NCHAN, 9000), u4(NCORR, 1 << 30, 9000)))
    for threads in (1, 4):
        ((kind, text),), _, _ = read_with(threads, [table], None)
        assert kind == "OSError" and "has no tiles" in text


@pytest.mark.skipif(not os.path.exists("/proc/self/task"), reason="needs /proc")
def test_a_small_read_starts_no_threads(tmp_path):
    small = filled(tmp_path / "small.tab", "DATA", TILE, 4000)[0]  # 7.3 MiB
    large = filled(tmp_path / "large.tab", "DATA", TILE, 9000)[0]
    (_, _, before), (_, _, after) = (read_with(4, [p]) for p in (small, large))
    assert after - before == 4


@pytest.mark.parametrize("name", sorted(VALUES))
def test_far_pieces_of_a_tile(tmp_path, name):
    """Few channels of tiles with more than 4 MiB between two rows."""
    nchan = {"DATA": 200_000, "WEIGHT_SPECTRUM": 400_000, "FLAG": 12_000_000}[name]
    nrow = 5
    w = core_ms_write
    desc = w.maketabdesc(
        [
            w.makearrcoldesc(
                name, VALUES[name], valuetype=TYPES[name], shape=[nchan, NCORR]
            )
        ]
    )
    info = {
        "*1": {
            "TYPE": "TiledColumnStMan",
            "NAME": "T",
            "COLUMNS": [name],
            "SPEC": {"DEFAULTTILESHAPE": [NCORR, nchan, 3]},
        }
    }
    v = values(name, (nrow, nchan, NCORR), 4)
    with w.create_table(tmp_path / "x.tab", desc, nrow, info) as t:
        t.putcol(name, v)
    with core_ms.open_table(tmp_path / "x.tab") as t:
        for cut in (slice(3, 14), slice(nchan - 9, nchan), slice(1, nchan)):
            np.testing.assert_array_equal(t.getcol(name, chans=cut), v[:, cut])
