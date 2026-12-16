# SPDX-License-Identifier: MIT
"""Issue #572: `line_qa.ms_channel_sums` excludes autocorrelation rows and
filters to the imaged `field` when given (passed by `line_stage`), and both
`line_qa` and `line.uv_contsub` / `line.one_pass` fall back to `WEIGHT` when
`WEIGHT_SPECTRUM` is declared without written tiled arrays (#382).
"""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write, line, line_qa

fits = pytest.importorskip("astropy.io.fits")
pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)


def test_ms_channel_sums_excludes_autocorrelations_and_other_fields(tmp_path):
    ms = w1.make_ms(tmp_path / "x.ms", 30, 4, flag="tiled")
    with core_ms_write.open_table(ms, readonly=False) as t:
        # Rows 0..10: calibrator field 1; rows 10..15: autocorrelations on field 0;
        # rows 15..30: 15 cross-correlation rows on target field 0.
        fids = np.zeros(30, dtype=np.int32)
        fids[:10] = 1
        t.putcol("FIELD_ID", fids)
        a1 = t.getcol("ANTENNA1").copy()
        a2 = t.getcol("ANTENNA2").copy()
        a2[10:15] = a1[10:15]
        t.putcol("ANTENNA2", a2)
        t.putcol("FLAG", np.zeros((30, 4, 4), dtype=bool))
        t.putcol("FLAG_ROW", np.zeros(30, dtype=bool))
        t.putcol("WEIGHT", np.full((30, 4), 2.0, dtype=np.float32))

    _, wsum_f0, nflag_f0, ntot_f0 = line_qa.ms_channel_sums(ms, field=0)
    # 15 cross-correlation rows on field 0, w_I = 4 / (1/2 + 1/2) = 4.0, 2 parallel hands.
    assert np.allclose(wsum_f0, 15 * 4.0)
    assert np.allclose(nflag_f0, 0.0)
    assert np.allclose(ntot_f0, 15 * 2)

    # Without field filter, autocorrelations (rows 10..15) are still excluded (25 cross rows).
    _, wsum_all, _, ntot_all = line_qa.ms_channel_sums(ms)
    assert np.allclose(wsum_all, 25 * 4.0)
    assert np.allclose(ntot_all, 25 * 2)


def test_unwritten_weight_spectrum_falls_back_to_weight_in_qa_and_uvcontsub(tmp_path):
    ms = w1.make_ms(tmp_path / "ws.ms", 12, 6, flag="tiled")
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.addcols(
            core_ms_write.maketabdesc(
                [
                    core_ms_write.makearrcoldesc(
                        "WEIGHT_SPECTRUM", 0.0, valuetype="float", ndim=2
                    )
                ]
            )
        )
        t.putcol("FLAG", np.zeros((12, 6, 4), dtype=bool))
        t.putcol("FLAG_ROW", np.zeros(12, dtype=bool))
        t.putcol("WEIGHT", np.full((12, 4), 3.0, dtype=np.float32))
        t.putcol("DATA", np.ones((12, 6, 4), dtype=np.complex64))

    _, wsum, _, _ = line_qa.ms_channel_sums(ms)
    assert np.allclose(wsum, 12 * 6.0)

    prepare, steps = line.one_pass(ms, subtract=False, uvlin={"order": 1})
    assert steps["uvlin"]["one_pass"] is True
    with core_ms.open_table(ms) as t:
        chunk = prepare(t, 0, 12)
    assert np.allclose(chunk["data"], 0.0, atol=1e-6)

    rec = line.uv_contsub(ms, order=1)
    assert rec["rows"] == 12
