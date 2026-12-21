# SPDX-License-Identifier: MIT
"""StandardStMan tables after casacore's `removecols` (issue #514).

`tests/data/msv2-removed-cols` holds small tables written by python-casacore
3.8.1 (`tools/oracles/msv2-removed-cols/fixture.py`), with casacore's cells
in `oracle.json`. After a `removecols` the manager's two blocks in
`table.dat` (column offsets, column index numbers) keep their old length:
the entries of the remaining columns are moved to the front and the tail is
stale. The reader and the table writer take the first entries, as casacore
does. `r0-base`, `r4-whole` and `r5-readd` have blocks of the columns'
length and were read before the change.
"""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms
from snel import core_ms_write as w

DATA = Path(__file__).resolve().parent / "data" / "msv2-removed-cols"
ORACLE = json.loads((DATA / "oracle.json").read_text(encoding="utf-8"))["tables"]
CASES = list(ORACLE)

pytestmark = pytest.mark.skipif(
    not core_ms.has_reader(), reason="core library built without the reader"
)


def _array(rec):
    dtype = object if rec["dtype"] == "str" else rec["dtype"]
    return np.asarray(rec["values"], dtype=dtype).reshape(rec["shape"])


def _same(got, want):
    got = np.asarray(got)
    if want.dtype == object:
        return got.shape == want.shape and got.tolist() == want.tolist()
    return (
        got.shape == want.shape
        and got.dtype == want.dtype
        and got.tobytes() == want.tobytes()
    )


def _check(path, columns, nrows):
    """Every column of `columns` (oracle records) equals what the reader gives,
    whole and row by row."""
    with core_ms.open_table(path) as t:
        assert t.nrows == nrows
        assert sorted(t.columns) == sorted(columns)
        for name, rec in columns.items():
            assert t.columns[name]["supported"], name
            if "cells" in rec:
                cells = [_array(c) for c in rec["cells"]]
            else:
                whole = _array(rec)
                assert _same(t.getcol(name), whole), name
                rows = [nrows - 1, 0, 17, 8, 29]
                assert _same(t.getcol_rows(name, rows), whole[rows]), name
                cells = list(whole)
            for row, want in enumerate(cells):
                got = t.getcol(name, row, 1)
                assert _same(got[0], np.asarray(want)), (name, row)


def _blocks(path):
    """The lengths of every `Block` in `table.dat` (a StandardStMan keeps two:
    column offsets and column index numbers)."""
    raw = (Path(path) / "table.dat").read_bytes()
    out, at = [], 0
    while (at := raw.find(b"\x00\x00\x00\x05Block", at)) >= 0:
        out.append(int.from_bytes(raw[at + 13 : at + 17], "big"))
        at += 17
    return out


@pytest.mark.parametrize("case", CASES)
def test_every_cell_equals_casacore(case):
    _check(DATA / case, ORACLE[case]["columns"], ORACLE[case]["nrows"])


def test_cases_have_stale_tails():
    """The fixtures are what the test is about: blocks longer than the
    columns bound to the manager, and one case with a dropped index."""
    longer = {
        case: _blocks(DATA / case)
        for case in CASES
        if _blocks(DATA / case)[0] > len(ORACLE[case]["dminfo"]["SSM"])
    }
    assert sorted(longer) == [
        "r1-mid",
        "r2-many",
        "r3-builder",
        "r5a-removed",
        "r6-first",
        "r7-index2",
        "r8-index-gone",
        "r9-strings",
    ]
    assert longer["r8-index-gone"] == [11, 11]
    assert ORACLE["r8-index-gone"]["dminfo"]["SSM"] == ["Z"]


@pytest.mark.skipif(not w.has_writer(), reason="core library built without the writer")
def test_put_keeps_the_blocks_and_the_other_columns(tmp_path):
    path = tmp_path / "t"
    shutil.copytree(DATA / "r2-many", path)
    columns = dict(ORACLE["r2-many"]["columns"])
    value = np.arange(40, dtype=np.float32) * -2.5
    table_dat = (path / "table.dat").read_bytes()
    with w.open_table(path, readonly=False) as t:
        t.putcol("X", value)
        t.putcell("I", 5, np.int32(-77))
    # A put does not rewrite the manager's record: the stale tail stays.
    assert _blocks(path) == [10, 10]
    assert (path / "table.dat").read_bytes()[-200:] == table_dat[-200:]
    columns["X"] = dict(columns["X"], values=value.tolist())
    i = list(columns["I"]["values"])
    i[5] = -77
    columns["I"] = dict(columns["I"], values=i)
    _check(path, columns, 40)


@pytest.mark.skipif(not w.has_writer(), reason="core library built without the writer")
@pytest.mark.parametrize("case", ["r2-many", "r8-index-gone", "r9-strings"])
def test_writer_cell_reads(case):
    """`read_cells` opens the manager through the table writer, read-only."""
    for name, rec in ORACLE[case]["columns"].items():
        cells = (
            [_array(c) for c in rec["cells"]] if "cells" in rec else list(_array(rec))
        )
        got = w.read_cells(DATA / case, name, 30, 10)
        for g, want in zip(got, cells[30:], strict=True):
            assert np.asarray(g).tolist() == np.asarray(want).tolist(), name


@pytest.mark.skipif(not w.has_writer(), reason="core library built without the writer")
def test_add_column_equals_casacore(tmp_path):
    """`r5-readd` is `r5a-removed` with a column added by casacore: the blocks
    shrink to the column count and the column takes freed space."""
    path = tmp_path / "t"
    shutil.copytree(DATA / "r5a-removed", path)
    assert _blocks(path) == [10, 10]
    with w.open_table(path, readonly=False) as t:
        t.addcols(w.makescacoldesc("N", 0, valuetype="int"))
        t.putcol("N", np.arange(40, dtype=np.int32) * 11)
    assert _blocks(path) == _blocks(DATA / "r5-readd") == [9, 9]
    _check(path, ORACLE["r5-readd"]["columns"], 40)
    for name in ("table.f0", "table.f0i"):
        assert (path / name).read_bytes() == (DATA / "r5-readd" / name).read_bytes()


@pytest.mark.skipif(not w.has_writer(), reason="core library built without the writer")
def test_add_rows_after_removal(tmp_path):
    path = tmp_path / "t"
    shutil.copytree(DATA / "r7-index2", path)
    columns = {
        k: v for k, v in ORACLE["r7-index2"]["columns"].items() if "cells" not in v
    }
    with w.open_table(path, readonly=False) as t:
        t.addrows(5)
        for name, rec in columns.items():
            t.putcol(name, _array(rec)[:5], startrow=40, nrow=5)
    with core_ms.open_table(path) as t:
        assert t.nrows == 45
        for name, rec in columns.items():
            whole = _array(rec)
            assert _same(t.getcol(name), np.concatenate([whole, whole[:5]])), name
