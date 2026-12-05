# SPDX-License-Identifier: MIT
"""`rang.msv4_convert`, rang's own MSv2 <-> MSv4 converter
(research/msv4-scope.md).

`tests/data/msv4/m05.zip` holds the edge-case set's two-window MS and xradio
1.3.1's store of it: the round trip is checked bit for bit, rang's store
against xradio's (both read by `rang.msv4`), and xradio's store written back
as an MSv2. Everything skips without the `[msv4]` extra or the extension.
"""

import zipfile
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write, core_tasks, msv4, msv4_convert

pytestmark = [
    pytest.mark.skipif(not msv4.has_msv4(), reason="the [msv4] extra is absent"),
    pytest.mark.skipif(
        not (core_ms.has_reader() and core_ms_write.has_creator()),
        reason="the extension's table reader and writer are absent",
    ),
]

DATA = Path(__file__).resolve().parent / "data" / "msv4"
GATE = ["DATA", "FLAG", "WEIGHT", "UVW", "TIME", "ANTENNA1", "ANTENNA2"]
MORE = ["SIGMA", "FLAG_ROW", "INTERVAL", "EXPOSURE", "TIME_CENTROID", "SCAN_NUMBER"]
MORE += ["FIELD_ID", "DATA_DESC_ID"]


@pytest.fixture(scope="module")
def m05(tmp_path_factory):
    root = tmp_path_factory.mktemp("m05")
    with zipfile.ZipFile(DATA / "m05.zip") as z:
        z.extractall(root)
    return root / "m05.ms", root / "m05.ps.zarr"


def _by_ddid(ms, name):
    with core_ms.open_table(ms) as t:
        if name not in t.colnames():
            return None
        ddid = t.getcol("DATA_DESC_ID")
        return [t.getcol_rows(name, np.flatnonzero(ddid == d)) for d in np.unique(ddid)]


def _same(a, b):
    return a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes()


def _assert_columns_equal(src, dst, names):
    for name in names:
        a, b = _by_ddid(src, name), _by_ddid(dst, name)
        assert (a is None) == (b is None), name
        if a is None:
            continue
        assert len(a) == len(b), name
        for x, y in zip(a, b):
            assert _same(x, y), name


def test_round_trip_is_bit_identical(m05, tmp_path):
    ms, _ = m05
    store = tmp_path / "rang.ps.zarr"
    back = tmp_path / "back.ms"
    out = msv4_convert.ms_to_store(ms, store, time_rows=2)
    assert out["rows"] == 36 and len(out["partitions"]) == 2
    summary = msv4_convert.store_to_ms(store, back)
    assert summary["rows_from"] == "MSV2_ROW_ID"
    _assert_columns_equal(ms, back, GATE + MORE + ["WEIGHT_SPECTRUM"])
    for table, col in (("ANTENNA", "NAME"), ("ANTENNA", "POSITION")):
        a = core_ms_write.read_cells(ms / table, col, 0, 4)
        b = core_ms_write.read_cells(back / table, col, 0, 4)
        assert [np.asarray(x).tolist() for x in a] == [
            np.asarray(x).tolist() for x in b
        ]
        assert np.asarray(a).dtype == np.asarray(b).dtype


def test_rang_store_reads_as_xradio_store(m05, tmp_path):
    ms, xradio_store = m05
    store = tmp_path / "rang.ps.zarr"
    msv4_convert.ms_to_store(ms, store)
    ps = msv4.open_processing_set(store)
    assert not ps.refused
    for part in ps.partitions():
        assert part.node.attrs["creator"]["software_name"] == "rang-core"
        assert part.weight_variable == "WEIGHT"

    def rows(path):
        out = {}
        for part in msv4.open_processing_set(path).partitions():
            r = part.rows()
            for i in range(len(r["TIME"])):
                key = (
                    len(part.frequency),
                    float(r["TIME"][i]),
                    part.antenna_names[r["ANTENNA1"][i]],
                    part.antenna_names[r["ANTENNA2"][i]],
                )
                out[key] = {
                    c: r[c][i] for c in ("DATA", "FLAG", "WEIGHT_SPECTRUM", "UVW")
                }
        return out

    a, b = rows(store), rows(xradio_store)
    assert set(a) == set(b)
    for key in a:
        for col in a[key]:
            assert _same(a[key][col], b[key][col]), (key, col)
    fmap = msv4.field_map(ps.partitions())
    assert {v for v in fmap.values()} == {("F0", 0)}


def test_xradio_store_back_to_msv2(m05, tmp_path):
    ms, xradio_store = m05
    back = tmp_path / "from-xradio.ms"
    summary = msv4_convert.store_to_ms(xradio_store, back)
    assert summary["rows_from"] == "time, partition, baseline"
    with core_ms.open_table(ms) as a, core_ms.open_table(back) as b:
        key = lambda t: list(
            zip(
                t.getcol("TIME"),
                t.getcol("ANTENNA1"),
                t.getcol("ANTENNA2"),
                t.getcol("DATA_DESC_ID"),
            )
        )
        ka, kb = key(a), key(b)
        assert sorted(ka) == sorted(kb)
        ib = {k: i for i, k in enumerate(kb)}
        for i, k in enumerate(ka):
            j = ib[k]
            for col in ("DATA", "FLAG", "UVW", "WEIGHT_SPECTRUM"):
                assert _same(a.getcol(col, i, 1), b.getcol(col, j, 1)), (k, col)


def test_two_processes_give_the_same_bytes(m05, tmp_path):
    ms, _ = m05
    one, two = tmp_path / "one.ps.zarr", tmp_path / "two.ps.zarr"
    msv4_convert.ms_to_store(ms, one, time_rows=1)
    ex = core_tasks.Executor(processes=2)
    try:
        msv4_convert.ms_to_store(ms, two, time_rows=1, executor=ex)
        back = tmp_path / "two.ms"
        msv4_convert.store_to_ms(two, back, block_rows=5, executor=ex)
    finally:
        ex.close()
    for name in ("VISIBILITY", "FLAG", "WEIGHT", "UVW", "MSV2_ROW_ID"):
        for p in ("m05_0", "m05_1"):
            a = msv4.open_processing_set(one).tree[p].ds[name].values
            b = msv4.open_processing_set(two).tree[p].ds[name].values
            assert _same(np.asarray(a), np.asarray(b))
    _assert_columns_equal(ms, back, GATE)


def test_existing_outputs_are_refused(m05, tmp_path):
    ms, _ = m05
    store = tmp_path / "s.ps.zarr"
    store.mkdir()
    with pytest.raises(FileExistsError):
        msv4_convert.ms_to_store(ms, store)
