# SPDX-License-Identifier: MIT
"""#682 step 1. Only tests publish SNEL_PENDING, directly on MAIN."""

import json
import shutil

import numpy as np
import pytest
from snel import (
    applycal,
    core,
    core_fieldcache,
    core_ms,
    core_ms_write,
    core_pipeline,
    core_writeback,
    lightcurve,
    line_stage,
)
from test_c4b_applycal import NROW, g_table, make_ms
from test_spectrum_columns_592 import w1


@pytest.fixture
def ms(tmp_path):
    return w1.make_ms(tmp_path / "tiny.ms", 32, 8, ncorr=4, seed=682)


def column(name="DATA", dtype=9, shape=(4, 8)):
    return {
        "name": name,
        "dtype": dtype,
        "shape": shape,
        # Only rows 2 and 5, channels 3 and 4, correlations 1 and 3.
        "runs": [{"rows": [2, 8], "bitmap": [9], "channels": [[3, 5, 10]]}],
    }


def record(*columns):
    return {
        "version": 1,
        "nrows": 32,
        "row_digest": "0" * 64,
        "attempts": [{"id": "A7", "operation": "apply", "columns": list(columns)}],
    }


def mark(ms, value):
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putkeyword(
            "SNEL_PENDING", json.dumps(value) if isinstance(value, dict) else value
        )


def same(a, b):
    assert a.shape == b.shape and a.dtype == b.dtype and a.tobytes() == b.tobytes()


@pytest.mark.parametrize("name,dtype", [("DATA", 9), ("FLAG", 0)])
def test_tiled_and_standard_reads(ms, name, dtype):
    with core_ms.open_table(ms) as t:
        clean = t.getcol(name)
        time = t.getcol("TIME")
    mark(ms, record(column(name, dtype)))
    other = shutil.copytree(ms, ms.with_name("copy.ms"))
    match = rf"copy.ms.*SNEL_PENDING.*apply to {name}.*row 2.*\[3,5\).*A7.*snel apply.*from DATA"
    for readonly in (True, False):
        with core_ms_write.open_table(other, readonly=readonly) as t:
            with pytest.raises(OSError, match=match):
                t.getcol(name)
            with pytest.raises(OSError, match=match):
                t.getcol_rows(name, [5, 7, 2, 2])
            with pytest.raises(OSError, match="row 5.*channels " + r"\[4,5\)"):
                t.getcol(name, 3, chans=slice(4, 6))
            with pytest.raises(OSError, match=match):
                core_ms.read_array(other, t.getcol, name, 2, 1, allow_undefined=True)
            if not readonly:
                with pytest.raises(OSError, match=match):
                    t.getcell(name, 2)
            same(t.getcol("TIME"), time)
            same(t.getcol(name, 3, 2), clean[3:5])
            same(t.getcol_rows(name, [8, 3, 3, 4]), clean[[8, 3, 3, 4]])
            same(t.getcol_rows(name, []), clean[:0])
            for cut in (
                slice(0, 3),
                slice(5, None),
                slice(-2, None),
                slice(0, 8, 6),
                slice(1, 1),
            ):
                same(t.getcol(name, chans=cut), clean[:, cut])
                same(t.getcol_rows(name, [5, 2], cut), clean[[5, 2], cut])
            assert t.iscelldefined(name, 3)
    with pytest.raises(OSError, match=match):
        core_ms_write.read_cells(other, name, 2)
    same(core_ms_write.read_cells(other, name, 3)[0], clean[3])


def test_extension_correlation_slices_and_to_end(ms):
    with core_ms.open_table(ms) as t:
        clean = t.getcol("DATA")
    mark(ms, record(column()))
    t = core.extension().MsTable(str(ms))
    for read in (
        lambda cut: t.read("DATA", 2, 1, cut),
        lambda cut: t.read_rows("DATA", np.array([2], np.uint64), cut),
    ):
        same(core_ms._decode(*read([(2, 1), (0, -1)])), clean[2:3, :, 2:3])
        with pytest.raises(OSError, match="A7"):
            read([(1, 1), (2, -1)])


def test_field_cache_hit_and_fill(ms):
    rows = np.arange(32)
    with core_fieldcache.active(ms, rows, rows * 0, {"DATA"}) as cache:
        with core_ms.open_table(ms) as t:
            clean = t.getcol_rows("DATA", rows)
        assert cache.stats["hits"] == 1
        mark(ms, record(column()))
        for readonly in (True, False):
            with core_ms_write.open_table(ms, readonly=readonly) as t:
                with pytest.raises(OSError, match="A7"):
                    t.getcol("DATA", 2, 1)
                with pytest.raises(OSError, match="A7"):
                    t.getcol_rows("DATA", [5])
                same(t.getcol("DATA", 2, 1, slice(5, 8)), clean[2:3, 5:])
                assert not cache.prefill(t, ["DATA"], [0])
        assert cache.stats["hits"] == 1
    with (
        core_fieldcache.active(ms, rows, rows * 0, {"DATA"}),
        core_ms.open_table(ms) as t,
    ):
        same(t.getcol_rows("DATA", [3]), clean[[3]])


def test_missing_column_is_not_a_default(ms):
    mark(ms, record(column("CORRECTED_DATA"), column("WEIGHT_SPECTRUM", 7)))
    for readonly in (True, False):
        with core_ms_write.open_table(ms, readonly=readonly) as t:
            assert "CORRECTED_DATA" not in t.colnames()
            for name in ("CORRECTED_DATA", "WEIGHT_SPECTRUM"):
                with pytest.raises(OSError, match=f"{name}.*A7"):
                    t.getcol(name)
                with pytest.raises(OSError, match=f"{name}.*A7"):
                    t.iscelldefined(name, 2)
                if not readonly:
                    with pytest.raises(OSError, match=f"{name}.*A7"):
                        t.getcell(name, 2)
            assert t.getcol("DATA").shape == (32, 8, 4)
    with pytest.raises(OSError, match="CORRECTED_DATA.*A7"):
        core_ms_write.read_cells(ms, "CORRECTED_DATA", 2)
    with pytest.raises(OSError, match="CORRECTED_DATA.*A7"):
        line_stage._image_data_column(ms)
    with pytest.raises(OSError, match="CORRECTED_DATA.*A7"):
        lightcurve._columns(ms, None, None)
    with pytest.raises(OSError, match="WEIGHT_SPECTRUM.*A7"):
        core_writeback.solve_column(ms, "WEIGHT_SPECTRUM")
    with pytest.raises(OSError, match="WEIGHT_SPECTRUM.*A7"):
        core_pipeline.inspect_ms(ms)
    assert lightcurve._columns(ms, "DATA", None, "unit") == ("DATA", None, None)


def test_undefined_sample_cannot_authorise_weight_fallback(ms):
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.addcols(
            core_ms_write.makearrcoldesc(
                "WEIGHT_SPECTRUM", 0.0, ndim=2, valuetype="float"
            )
        )
    c = column("WEIGHT_SPECTRUM", 7)
    c["runs"] = [{"rows": [1, 2], "channels": [[0, 8, 15]]}]
    mark(ms, record(c))
    with core_ms.open_table(ms) as t:
        assert not t.iscelldefined("WEIGHT_SPECTRUM", 0)
        with pytest.raises(OSError, match="row 1.*A7"):
            core_pipeline._weight_spectrum_state(ms, t, np.zeros(32), (8, 4))
    with pytest.raises(OSError, match="row 1.*A7"):
        core_writeback.solve_column(ms, "WEIGHT_SPECTRUM")


def test_weighted_apply_checks_planned_spectrum_before_fallback(tmp_path):
    path = make_ms(tmp_path / "weighted.ms")
    gain = g_table(path)
    mark(path, record(column("SIGMA_SPECTRUM", 7)) | {"nrows": NROW})
    with pytest.raises(OSError, match="SIGMA_SPECTRUM.*A7"):
        applycal.applycal(path, [gain], calwt=[True])
    with core_ms.open_table(path) as t:
        assert "CORRECTED_DATA" not in t.colnames()


def test_only_public_main_keyword_counts(ms):
    with core_ms.open_table(ms) as t:
        before = t.getcol("DATA")
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcolkeyword("DATA", "SNEL_PENDING", "{")
        t.putkeyword("UNRELATED", {"SNEL_PENDING": "not a mark"})
    with core_ms.open_table(ms) as t:
        same(t.getcol("DATA"), before)


def test_multifile_cell_reader_and_sliced_retry(tmp_path):
    path = tmp_path / "container.ms"
    data = (
        np.arange(32 * 8 * 4, dtype=np.float32).astype(np.complex64).reshape(32, 8, 4)
    )
    desc = core_ms_write.makearrcoldesc("DATA", 0j, ndim=2, valuetype="complex")
    with core_ms_write.create_table(path, [desc], nrow=32, multifile=True) as t:
        t.putcol("DATA", data)
    mark(path, record(column()))
    with pytest.raises(OSError, match="container.ms.*A7"):
        core_ms_write.read_cells(path, "DATA", 2)
    with core_ms_write.open_table(path, readonly=False) as t:
        with pytest.raises(OSError, match="container.ms.*A7"):
            t.getcol("DATA")
        same(t.getcol("DATA", 2, 2, slice(0, 2)), data[2:4, :2])


def test_row_and_scalar_masks(ms):
    weight, flag = column("WEIGHT", 7, [4]), column("FLAG_ROW", 0, [])
    for c, bits in ((weight, 2), (flag, 1)):
        c["runs"][0]["channels"] = [[0, 1, bits]]
    mark(ms, record(weight, flag))
    with core_ms.open_table(ms) as t:
        for name in ("WEIGHT", "FLAG_ROW"):
            with pytest.raises(OSError, match="A7"):
                t.getcol(name)
            assert len(t.getcol(name, 3, 1)) == 1
        assert t.getcol("WEIGHT", chans=slice(2, 4)).shape == (32, 2)


@pytest.mark.parametrize(
    "value,why",
    [
        (123, "string"),
        ("{", "SNEL_PENDING"),
        ({"version": 99}, "unknown version"),
        (record(column()) | {"nrows": 31}, "row count"),
        (record(column()) | {"row_digest": ""}, "row_digest"),
        (record(column(dtype=7)), "type"),
        (record(column(shape=[4, 9])), "shape"),
        (record(column(), column()), "duplicate"),
        (" " * (1 << 20), "1 MiB"),
    ],
)
def test_invalid_keyword_fails_closed(ms, value, why):
    mark(ms, value)
    with pytest.raises(OSError, match=why):
        core_ms.open_table(ms)
    with pytest.raises(OSError, match=why):
        core_ms_write.read_cells(ms, "TIME")


@pytest.mark.parametrize(
    "rows,channels,bitmap",
    [
        ([[0, 33]], [[0, 1, 1]], []),
        ([[3, 3]], [[0, 1, 1]], []),
        ([[1, 4], [2, 5]], [[0, 1, 1]], []),
        ([[2, 3], [0, 1]], [[0, 1, 1]], []),
        ([[0, 1]], [[2, 9, 1]], []),
        ([[0, 1]], [[0, 2, 1], [1, 4, 2]], []),
        ([[0, 1]], [[0, 1, 16]], []),
        ([[0, 1]], [[0, 1, 0]], []),
        ([[0, 9]], [[0, 1, 1]], [1]),
        ([[0, 2]], [[0, 1, 1]], [4]),
        ([[0, 2]], [[0, 1, 1]], [0]),
    ],
)
def test_inconsistent_coverage(ms, rows, channels, bitmap):
    c = column()
    c["runs"] = [{"rows": r, "channels": channels, "bitmap": bitmap} for r in rows]
    mark(ms, record(c))
    with pytest.raises(OSError, match="SNEL_PENDING"):
        core_ms.open_table(ms)
