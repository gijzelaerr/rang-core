"""Issue #676: a value that finds no room in an IncrementalStMan's bucket is
refused before anything changes. A failed put used to leave an empty bucket
behind, which made the whole column unreadable."""

import random

import numpy as np
import pytest
from snel import core_ms_write


def _files(root):
    return {
        p.name: p.read_bytes()
        for p in sorted(root.iterdir())
        if p.is_file() and p.name != "table.lock"
    }


def _table(path, descs, nrow, bucket, fill=None):
    """A table whose columns share an IncrementalStMan. Rows never put follow
    the last one put, so every row is put, with `fill` or the value it has."""
    dminfo = {
        "*1": {
            "TYPE": "IncrementalStMan",
            "NAME": "ISM",
            "COLUMNS": [d["name"] for d in descs],
            "SPEC": {"BUCKETSIZE": bucket},
        }
    }
    with core_ms_write.create_table(path, descs, nrow=nrow, dminfo=dminfo) as t:
        for d in descs:
            t.putcol(d["name"], t.getcol(d["name"]) if fill is None else fill)


def _direct(name, value, shape, valuetype):
    # options 5: the values are kept in the bucket itself
    return core_ms_write.makearrcoldesc(
        name, value, shape=shape, valuetype=valuetype, options=5
    )


def _values(path, names):
    with core_ms_write.open_table(path) as t:
        return {n: np.asarray(t.getcol(n)) for n in names}


@pytest.mark.parametrize("row", [0, 1, 5, 9])
def test_a_refused_value_leaves_the_table_as_it_was(tmp_path, row):
    """512 channels of 4 correlations take 16,384 bytes: two do not fit the
    default 32,768-byte bucket."""
    path = tmp_path / "t"
    fill = np.full((10, 512, 4), 3 - 1j, np.complex64)
    _table(path, [_direct("MODEL_DATA", 0j, [512, 4], "complex")], 10, 32768, fill)
    before = _files(path)
    with (
        core_ms_write.open_table(path, readonly=False) as t,
        pytest.raises(OSError, match="does not fit its bucket"),
    ):
        t.putcell("MODEL_DATA", row, np.full((512, 4), 9j, np.complex64))
    values = _values(path, ["MODEL_DATA"])["MODEL_DATA"]
    assert values.shape == (10, 512, 4)
    assert _files(path) == before
    assert (values == np.complex64(3 - 1j)).all()


@pytest.mark.parametrize("seed", range(12))
def test_random_puts_change_their_rows_or_nothing(tmp_path, seed):
    rng = random.Random(seed)
    path = tmp_path / "t"
    n = rng.choice([5, 20, 60])
    k = rng.choice([1, 4, 30])
    descs = [
        _direct("A", 0j, [k], "complex"),
        core_ms_write.makearrcoldesc("B", 0.0, shape=[8], valuetype="double"),
        core_ms_write.makescacoldesc("S", 0),
        core_ms_write.makescacoldesc("T", ""),
    ]
    names = ["A", "B", "S", "T"]
    _table(path, descs, n, 8 * k + rng.choice([90, 160, 300]))
    want = _values(path, names)
    want["T"] = want["T"].astype(object)
    for _ in range(60):
        name, row, x = rng.choice("AABST"), rng.randrange(n), rng.randrange(5)
        value = {
            "A": np.full(k, x + 1j, np.complex64),
            "B": np.full(8, 1.5 * x),
            "S": np.int32(x),
            "T": "s" * x * rng.choice([1, 20]),
        }[name]
        before = _files(path)
        with core_ms_write.open_table(path, readonly=False) as t:
            try:
                t.putcell(name, row, value)
                want[name][row] = value
            except OSError:
                value = None
        if value is None:
            assert _files(path) == before
        got = _values(path, names)
        for c in names:
            assert np.array_equal(got[c], want[c]), c


def test_a_bucket_too_small_for_a_row_is_refused(tmp_path):
    """Creating the table panicked, and could end the process."""
    desc = _direct("A", 0j, [64], "complex")
    with pytest.raises(OSError, match="does not hold a row"):
        _table(tmp_path / "t", [desc], 5, 512)
    _table(tmp_path / "u", [desc], 5, 4 + 12 + 512)
    assert _values(tmp_path / "u", ["A"])["A"].shape == (5, 64)
