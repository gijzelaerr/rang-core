# SPDX-License-Identifier: MIT
"""Issue #637: a put of 1 MiB or more into a tiled column writes each tile
once, without reading the tiles it fills (`TsmW::put_tiles`). Smaller puts
keep the cached path (`TsmW::put_cells`), so the same values written in one
put and in many small ones must give the same bytes in every data file."""

import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms, core_ms_write

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
LARGE = 1 << 20  # ms_write.rs PUT_TILES_BYTES
NCHAN, NCORR = 60, 4
VALUES = {"DATA": 0j, "FLAG": False, "WEIGHT_SPECTRUM": 0.0}
TYPES = {"DATA": "complex", "FLAG": "boolean", "WEIGHT_SPECTRUM": "float"}


def values(name, shape, seed):
    rng = np.random.default_rng(seed)
    if name == "FLAG":
        return rng.random(shape) < 0.4
    v = rng.standard_normal(shape, np.float32)
    return v if name == "WEIGHT_SPECTRUM" else (v + 1j * v[::-1]).astype(np.complex64)


def make(path, names, tile, nrow, *, kind="TiledColumnStMan", endian="little"):
    """A table of tiled columns `names`, all in one manager, filled by small puts."""
    fixed = {"shape": [NCHAN, NCORR]} if kind == "TiledColumnStMan" else {"ndim": 2}
    desc = core_ms_write.maketabdesc(
        [
            core_ms_write.makearrcoldesc(n, VALUES[n], valuetype=TYPES[n], **fixed)
            for n in names
        ]
    )
    info = {
        "*1": {
            "TYPE": kind,
            "NAME": "Tiled",
            "COLUMNS": list(names),
            "SPEC": {"DEFAULTTILESHAPE": list(tile)},
        }
    }
    core_ms_write.create_table(path, desc, nrow, info, endian=endian).close()
    return path


def small_puts(t, name, value, start):
    step = max(1, (LARGE - 1) // value[0].nbytes)
    for i in range(0, len(value), step):
        t.putcol(name, value[i : i + step], start + i)


def files(path):
    return {p.name: p.read_bytes() for p in sorted(path.glob("table.f*"))}


def compare(tmp_path, table, puts):
    """`puts` [(column, values, start)] in one put each and in small ones."""
    other = tmp_path / "small.tab"
    shutil.copytree(table, other)
    with core_ms_write.open_table(table, readonly=False) as t:
        for name, value, start in puts:
            assert value.nbytes >= LARGE
            t.putcol(name, value, start)
    with core_ms_write.open_table(other, readonly=False) as t:
        for name, value, start in puts:
            small_puts(t, name, value, start)
    got, want = files(table), files(other)
    assert got.keys() == want.keys()
    assert [n for n in got if got[n] != want[n]] == []
    with core_ms.open_table(table) as t:
        for name, value, start in puts:
            np.testing.assert_array_equal(t.getcol(name, start, len(value)), value)


@pytest.mark.parametrize("endian", ["little", "big"])
@pytest.mark.parametrize("name", sorted(VALUES))
@pytest.mark.parametrize(
    "tile",
    [
        (NCORR, NCHAN, 64),  # whole cells
        (NCORR, 16, 37),  # channels cut; the last tile of a cell is not full
        (3, 7, 5),  # nothing divides
    ],
)
def test_one_put_writes_the_bytes_of_many(tmp_path, tile, name, endian):
    nrow = 6000
    table = make(tmp_path / "x.tab", [name], tile, nrow, endian=endian)
    shape = (nrow, NCHAN, NCORR)
    with core_ms_write.open_table(table, readonly=False) as t:
        small_puts(t, name, values(name, shape, 1), 0)
    inner = values(name, (nrow - 154, NCHAN, NCORR), 2)
    whole = values(name, shape, 3)
    # From inside a tile to inside another, over what is there; then all rows.
    compare(tmp_path, table, [(name, inner, 101)])
    shutil.rmtree(tmp_path / "small.tab")
    compare(tmp_path, table, [(name, whole, 0)])


def test_columns_that_share_tiles_keep_each_other(tmp_path):
    names, nrow = ["DATA", "WEIGHT_SPECTRUM"], 3000
    table = make(tmp_path / "x.tab", names, (NCORR, NCHAN, 50), nrow)
    shape = (nrow, NCHAN, NCORR)
    puts = [(n, values(n, shape, i), 0) for i, n in enumerate(names)]
    compare(tmp_path, table, puts)


def test_rows_of_two_shapes_interleaved(tmp_path):
    """TiledShapeStMan: blocks of rows of one hypercube between blocks of
    another, so that a hypercube's tile holds rows far apart in the table."""
    nrow = 2400
    table = make(
        tmp_path / "x.tab", ["DATA"], (NCORR, 16, 9), nrow, kind="TiledShapeStMan"
    )
    block = 600
    with core_ms_write.open_table(table, readonly=False) as t:
        for b in range(4):
            nchan = NCHAN if b % 2 == 0 else NCHAN // 2
            v = values("DATA", (block, nchan, NCORR), b)
            small_puts(t, "DATA", v, b * block)
    v = values("DATA", (block, NCHAN, NCORR), 9)
    compare(tmp_path, table, [("DATA", v, 0), ("DATA", v[::-1].copy(), 2 * block)])


def test_small_puts_left_for_the_flush_come_first(tmp_path):
    nrow = 4000
    table = make(tmp_path / "x.tab", ["DATA"], (NCORR, 16, 64), nrow)
    shape = (nrow, NCHAN, NCORR)
    first, large, after = (values("DATA", shape, i) for i in range(3))
    with core_ms_write.open_table(table, readonly=False) as t:
        t.putcol("DATA", first[:90], 0)  # no flush in between
        t.putcol("DATA", large[50:], 50)
        t.putcol("DATA", after[60:70], 60)
    want = np.concatenate([first[:50], large[50:60], after[60:70], large[70:]])
    with core_ms.open_table(table) as t:
        np.testing.assert_array_equal(t.getcol("DATA"), want)


@pytest.mark.skipif(not Path("/proc/self/io").exists(), reason="needs /proc")
@pytest.mark.parametrize("tile", [(NCORR, NCHAN, 64), (NCORR, 20, 64)])
def test_full_tiles_are_not_read_first(tmp_path, tile):
    def read_so_far():
        lines = Path("/proc/self/io").read_text().splitlines()
        return int(dict(x.split(": ") for x in lines)["rchar"])

    nrow = 64 * 50
    table = make(tmp_path / "x.tab", ["DATA"], tile, nrow)
    v = values("DATA", (nrow, NCHAN, NCORR), 0)
    with core_ms_write.open_table(table, readonly=False) as t:
        before = read_so_far()
        t.putcol("DATA", v)
        t.flush()
        # Reading /proc/self/io counts too; one tile is 40,960 bytes or more.
        assert read_so_far() - before < 4096


def two_shapes(path, block, tile):
    """Blocks of `block` rows with NCHAN, NCHAN // 2 and NCHAN channels."""
    table = make(path, ["DATA"], tile, 3 * block, kind="TiledShapeStMan")
    with core_ms_write.open_table(table, readonly=False) as t:
        for b, nchan in enumerate((NCHAN, NCHAN // 2, NCHAN)):
            small_puts(t, "DATA", values("DATA", (block, nchan, NCORR), b), b * block)
    return table


@pytest.mark.parametrize("retry", [False, True])
@pytest.mark.parametrize("large", [False, True])
def test_a_failed_write_keeps_the_values_put_before_it(tmp_path, large, retry):
    """A write that fails (here on the process's file size limit) leaves the
    tiles of earlier puts pending: the next flush or the close writes them."""
    resource = pytest.importorskip("resource")
    block = 1200
    table = two_shapes(tmp_path / "x.tab", block, (NCORR, 16, 64))
    small = values("DATA", (5, NCHAN // 2, NCORR), 7)
    v = values("DATA", (block, NCHAN, NCORR), 8)
    limits = resource.getrlimit(resource.RLIMIT_FSIZE)
    with core_ms_write.open_table(table, readonly=False) as t:
        t.putcol("DATA", small, block + 3)
        try:
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, limits[1]))
            with pytest.raises(OSError, match="write of"):
                if large:
                    t.putcol("DATA", v, 0)
                else:
                    t.flush()
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, limits)
        if retry:
            t.putcol("DATA", v, 0)
            t.flush()
    with core_ms.open_table(table) as t:
        np.testing.assert_array_equal(t.getcol("DATA", block + 3, 5), small)
        if retry:
            np.testing.assert_array_equal(t.getcol("DATA", 0, block), v)


def test_rows_mapped_to_one_place_keep_their_neighbours(tmp_path):
    """A damaged row map: the second block of rows is given the first one's
    hypercube and places. A put over both gives half of the last tile twice,
    which is not the whole tile: the third block's rows there stay."""
    block = 608  # 9.5 tiles of 64 rows
    table = two_shapes(tmp_path / "x.tab", block, (NCORR, 16, 64))
    (header,) = (
        p for p in table.glob("table.f?") if (table / f"{p.name}_TSM1").exists()
    )
    raw = header.read_bytes()
    cubes, damaged = (np.array(c, ">u4").tobytes() for c in ([1, 2, 1], [1, 1, 1]))
    assert raw.count(cubes) == 1  # the row map's hypercubes, big-endian always
    header.write_bytes(raw.replace(cubes, damaged))
    with core_ms.open_table(table) as t:
        third = t.getcol("DATA", 2 * block, block)
    v = values("DATA", (2 * block, NCHAN, NCORR), 9)
    other = tmp_path / "small.tab"
    shutil.copytree(table, other)
    with core_ms_write.open_table(table, readonly=False) as t:
        t.putcol("DATA", v, 0)
    with core_ms_write.open_table(other, readonly=False) as t:
        small_puts(t, "DATA", v, 0)
    got, want = files(table), files(other)
    assert [n for n in want if got[n] != want[n]] == []
    with core_ms.open_table(table) as t:
        np.testing.assert_array_equal(t.getcol("DATA", 2 * block, block), third)


@pytest.mark.parametrize("block, width", [(4, NCHAN), (320, 20)])
def test_duplicate_tile_file_sequence_refuses_writes(tmp_path, block, width):
    """#653: a partial put into the second cube used to flush stale bytes
    over the first cube's last tile, even on the cached path."""
    table = tmp_path / "x.tab"
    w = core_ms_write
    desc = w.maketabdesc(
        [
            w.makearrcoldesc("DATA", 0j, shape=[NCHAN, NCORR], valuetype="complex"),
            w.makescacoldesc("ID", 0),
        ]
    )
    w.tabledefinehypercolumn(desc, "TDS", 3, ["DATA"], [], ["ID"])
    info = {
        "*1": {
            "TYPE": "TiledDataStMan",
            "NAME": "TDS",
            "SPEC": {},
            "COLUMNS": ["DATA", "ID"],
        }
    }
    with w.create_table(table, desc, nrow=2 * block, dminfo=info) as t:
        for i in (1, 2):
            t.addhypercube(
                "TDS", [NCORR, NCHAN, 0], [NCORR, width, 64], {"ID": np.int32(i)}
            )
            t.extendhypercube("TDS", block, {"ID": np.int32(i)})
        t.putcell("DATA", 0, np.ones((NCHAN, NCORR), np.complex64))
    length = (table / "table.f0_TSM1").stat().st_size
    header = table / "table.f0"
    raw = header.read_bytes()
    # Of a file entry: its version, sequence number and length.
    entry, damaged = (np.array([1, i, length], ">u4").tobytes() for i in (2, 1))
    assert raw.count(entry) == 1 and raw.count(damaged) == 1
    header.write_bytes(raw.replace(entry, damaged))
    # Read-only inspection still works and confirms the second cube aliases the first.
    assert np.all(w.read_cells(table, "DATA", block, 1)[0] == 1)
    before = files(table)
    v = values("DATA", (2 * block - 1, NCHAN, NCORR), 9)
    with (
        pytest.raises(OSError, match="DATA.*duplicate tile file sequence 1"),
        w.open_table(table, readonly=False) as t,
    ):
        t.putcol("DATA", v)
    assert files(table) == before


def test_a_truncated_tile_file_is_still_an_error(tmp_path):
    nrow = 4000
    table = make(tmp_path / "x.tab", ["DATA"], (NCORR, NCHAN, 64), nrow)
    (tiles,) = table.glob("table.f*_TSM*")
    size = tiles.stat().st_size
    with tiles.open("r+b") as f:
        f.truncate(size // 2)
    v = values("DATA", (nrow, NCHAN, NCORR), 0)
    with (
        pytest.raises(OSError, match="failed to fill whole buffer"),
        core_ms_write.open_table(table, readonly=False) as t,
    ):
        t.putcol("DATA", v)
