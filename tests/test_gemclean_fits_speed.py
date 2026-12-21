# SPDX-License-Identifier: MIT
"""Byte-identical verification for `gemclean-fits-speed` (`zero_autocorrelations`
sparse pre-read skipping `WriteBack` and 64 MiB cross-correlation reads when
autocorrelations are already zero, and matching chunk writes when some chunks
hold nonzero autocorrelations).
"""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms, core_ms_write, core_writeback, line_transfer

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "test_g6_model", ROOT / "tests" / "test_g6_model.py"
)
g6 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g6)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _reference_zero_autos(ms, field, column, stage, data_desc=0):
    with core_ms.open_table(ms) as t:
        rows = np.flatnonzero(
            (np.asarray(t.getcol("FIELD_ID")) == field)
            & (np.asarray(t.getcol("ANTENNA1")) == np.asarray(t.getcol("ANTENNA2")))
            & (np.asarray(t.getcol("DATA_DESC_ID")) == data_desc)
        )
    if rows.size == 0:
        return 0
    done = 0
    with core_writeback.WriteBack(ms, stage=stage) as w:
        for start, n in w.chunks():
            lo = np.searchsorted(rows, start)
            hi = np.searchsorted(rows, start + n)
            if lo == hi:
                continue
            values = np.array(w.read(column, start, n))
            if not np.any(values[rows[lo:hi] - start]):
                continue
            values[rows[lo:hi] - start] = 0
            w.write(column, start, values)
            done += hi - lo
    return done


def test_zero_autocorrelations_skips_writeback_when_clean_and_matches_dirty(
    tmp_path, monkeypatch
):
    import shutil

    ms = g6.make_ms(tmp_path / "clean.ms")
    with core_ms_write.open_table(ms, readonly=False) as t:
        a1 = t.getcol("ANTENNA1")
        autos_mask = np.arange(len(a1)) % 6 == 0
        t.putcol("ANTENNA2", np.where(autos_mask, a1, t.getcol("ANTENNA2")))
        shape = t.getcol("DATA").shape

    init_data = np.ones(shape, dtype=np.complex64)
    init_data[autos_mask] = 0
    with core_writeback.WriteBack(ms, stage="init") as w:
        w.ensure_column("MODEL_DATA", init=lambda s, n: init_data[s : s + n])

    # When all autocorrelations of field 0 are already zero, WriteBack is never opened.
    def _no_writeback(*args, **kwargs):
        raise AssertionError("WriteBack should not open when autocorrelations are zero")

    monkeypatch.setattr(core_writeback, "WriteBack", _no_writeback)
    assert line_transfer.zero_autocorrelations(ms, 0, "MODEL_DATA", "line") == 0
    monkeypatch.undo()

    # Partially dirty autocorrelations match reference count and bytes.
    dirty_ms = tmp_path / "dirty.ms"
    ref_ms = tmp_path / "ref.ms"
    dirty_vals = init_data.copy()
    auto_idx = np.flatnonzero(autos_mask)
    dirty_vals[auto_idx[::2]] = 2.5 + 0j
    shutil.copytree(ms, dirty_ms)
    with core_writeback.WriteBack(dirty_ms, stage="seed") as w:
        w.write("MODEL_DATA", 0, dirty_vals)
    shutil.copytree(dirty_ms, ref_ms)

    got_done = line_transfer.zero_autocorrelations(dirty_ms, 0, "MODEL_DATA", "line")
    want_done = _reference_zero_autos(ref_ms, 0, "MODEL_DATA", "line")
    assert got_done == want_done > 0
    with core_ms.open_table(dirty_ms) as a, core_ms.open_table(ref_ms) as b:
        assert a.getcol("MODEL_DATA").tobytes() == b.getcol("MODEL_DATA").tobytes()
