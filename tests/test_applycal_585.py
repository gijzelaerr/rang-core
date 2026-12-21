# SPDX-License-Identifier: MIT
"""Issue #585: `applycal(..., calwt=True)`, `core_writeback.WriteBack`, and
`formats.weightversions.save` treat an all-undefined `WEIGHT_SPECTRUM` or
`SIGMA_SPECTRUM` column as absent and refuse a partially populated one
(`#382`, CASA 6.7.6.14 `applycal` probes), and `applycal.field_map` follows
CASA `MSSelection`/`CTPatchedInterp` rules on digit, quoted, and duplicate
field names."""

import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest
from snel import applycal, core_ms, core_ms_write, core_writeback
from snel.formats import caltable, weightversions

ROOT = Path(__file__).resolve().parents[1]
_w1_spec = importlib.util.spec_from_file_location(
    "w1_for_585", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_w1_spec)
_w1_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _make_ms_and_gtable(tmp_path: Path, *, ws_mode: str = "unpopulated"):
    """Build a 2-field, 12-row MS with `WEIGHT_SPECTRUM` and `SIGMA_SPECTRUM`
    either `'unpopulated'` (0 cells defined) or `'partial'` (half rows defined),
    plus a `G` calibration table scaling weights by `|g|^-2 = 4.0`."""
    nrow, nchan, nant = 12, 8, 3
    ms = w1.make_ms(
        tmp_path / "cal585.ms", nrow, nchan, ncorr=4, flag="tiled", nant=nant
    )
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as ta:
        ta.addrows(nant)
        ta.putcol("NAME", ["m000", "m001", "m002"])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        tf.addrows(2)
        tf.putcol("NAME", ["CAL", "TARGET"])
        tf.putcol("PHASE_DIR", np.array([[[0.1, -0.5]], [[0.2, -0.5]]], np.float64))
    with core_ms_write.open_table(ms / "POLARIZATION", readonly=False) as tp:
        tp.putcell("CORR_TYPE", 0, np.array([9, 10, 11, 12], np.int32))
    with core_ms_write.open_table(ms, readonly=False) as tm:
        tm.putcol("ANTENNA1", np.tile([0, 0, 1], 4).astype(np.int32))
        tm.putcol("ANTENNA2", np.tile([1, 2, 2], 4).astype(np.int32))
        tm.putcol("TIME", np.repeat(5.0e9 + 8.0 * np.arange(4), 3))
        tm.putcol("FIELD_ID", np.array([0] * 6 + [1] * 6, np.int32))
        tm.putcol("DATA", np.ones((nrow, nchan, 4), np.complex64))
        tm.putcol("WEIGHT", np.ones((nrow, 4), np.float32))
        tm.putcol("SIGMA", np.full((nrow, 4), 0.5, np.float32))  # 1/sigma^2 = 4.0
        for col in ("WEIGHT_SPECTRUM", "SIGMA_SPECTRUM"):
            tm.addcols(
                core_ms_write.makearrcoldesc(
                    col,
                    0.0,
                    ndim=2,
                    valuetype="float",
                )
            )
        if ws_mode == "partial":
            for r in range(6):
                tm.putcell("WEIGHT_SPECTRUM", r, np.ones((nchan, 4), dtype=np.float32))

    sub = caltable.subtables_from_ms(ms, single_channel=True)
    # Gain 0.5 -> corrupt weight scale |0.5 * 0.5|^2? For G=0.5, updateWt2 multiplies 1/sigma^2 (4.0) by |g_p|^2 |g_q|^2 = 0.0625 -> 0.25
    gains = np.full((1, nant, 1, 2), 0.5 + 0j, np.complex64)
    gtab = caltable.from_gains(
        "G", np.array([5.0e9]), [0, 1, 2], gains, subtables=sub, field_id=0, refant=0
    )
    gpath = tmp_path / "cal.G"
    caltable.write(gtab, gpath)
    return ms, gpath


def test_applycal_calwt_treats_unpopulated_weight_and_sigma_spectrum_as_absent(
    tmp_path,
):
    ms, gpath = _make_ms_and_gtable(tmp_path, ws_mode="unpopulated")
    # Apply only to TARGET (rows 6..11) so _keep_old also runs on unselected CAL rows (0..5)!
    summary = applycal.applycal(
        ms, [gpath], gainfield=[""], calwt=[True], field=["TARGET"]
    )
    assert summary["weights_written"] is True
    assert weightversions.exists(ms, "snel_original")
    # Unpopulated spectrum columns are not in the saved weight version and stay undefined in MAIN.
    assert set(weightversions.columns(ms, "snel_original")) == {"WEIGHT", "SIGMA"}
    with core_ms.open_table(ms) as t:
        w = t.getcol("WEIGHT")
        with pytest.raises((OSError, ValueError)):
            t.getcol("WEIGHT_SPECTRUM", 0, 1)
    # Unselected CAL rows keep WEIGHT=1.0; selected TARGET rows get (1/0.5^2) * |0.5|^4 = 4.0 * 0.0625 = 0.25.
    assert np.allclose(w[:6], 1.0)
    assert np.allclose(w[6:], 0.25)
    # Restoring the saved weight version restores WEIGHT/SIGMA and leaves
    # unpopulated WEIGHT_SPECTRUM/SIGMA_SPECTRUM untouched rather than crashing.
    restored = core_writeback.restore_weights(ms, "snel_original")
    assert set(restored["columns"]) == {"WEIGHT", "SIGMA"}
    assert restored["spread"] == []
    with core_ms.open_table(ms) as t:
        assert np.allclose(t.getcol("WEIGHT"), 1.0)
        with pytest.raises((OSError, ValueError)):
            t.getcol("WEIGHT_SPECTRUM", 0, 1)


def test_weightversions_save_direct_handles_unpopulated_and_refuses_partial(tmp_path):
    ms_unpop, _ = _make_ms_and_gtable(tmp_path / "u", ws_mode="unpopulated")
    with core_ms.open_table(ms_unpop) as t:
        weightversions.save(
            ms_unpop,
            "v1",
            t.getcol,
            ["WEIGHT", "SIGMA", "WEIGHT_SPECTRUM", "SIGMA_SPECTRUM"],
            t.nrows,
        )
    assert set(weightversions.columns(ms_unpop, "v1")) == {"WEIGHT", "SIGMA"}

    ms_part, _ = _make_ms_and_gtable(tmp_path / "p", ws_mode="partial")
    with (
        core_ms.open_table(ms_part) as t,
        pytest.raises(ValueError, match="WEIGHT_SPECTRUM"),
    ):
        weightversions.save(
            ms_part,
            "v1",
            t.getcol,
            ["WEIGHT", "SIGMA", "WEIGHT_SPECTRUM"],
            t.nrows,
        )


def test_applycal_calwt_refuses_partially_populated_weight_spectrum(tmp_path):
    ms, gpath = _make_ms_and_gtable(tmp_path, ws_mode="partial")
    before = tmp_path / "before.ms"
    shutil.copytree(ms, before)
    with pytest.raises(applycal.ApplyError, match="WEIGHT_SPECTRUM"):
        applycal.applycal(ms, [gpath], gainfield=[""], calwt=[True], field=["TARGET"])
    assert not weightversions.exists(ms, "snel_original")


def test_ensure_column_populates_declared_unpopulated_weight_spectrum(tmp_path):
    ms, _ = _make_ms_and_gtable(tmp_path, ws_mode="unpopulated")
    with core_writeback.WriteBack(ms, stage="test") as w:
        w.ensure_column("WEIGHT_SPECTRUM")
    with core_ms.open_table(ms) as t:
        ws = t.getcol("WEIGHT_SPECTRUM")
        wt = t.getcol("WEIGHT")
    assert ws.shape == (12, 8, 4)
    assert np.array_equal(ws, np.repeat(wt[:, None, :], 8, axis=1))


def test_field_map_digit_id_fallback_to_name_quoted_name_and_duplicate_names():
    sub = {
        "ANTENNA": {"NAME": ["m000", "m001"]},
        "SPECTRAL_WINDOW": {"NAME": ["spw0"], "CHAN_FREQ": [np.array([1.4e9])]},
        "FIELD": {
            # Field 0 named "1", Field 1 named "1934", Fields 2 and 3 both named "DUP",
            # Field 4 named "NO_SOL"
            "NAME": ["1", "1934", "DUP", "DUP", "NO_SOL"],
            "PHASE_DIR": [np.zeros((1, 2)) for _ in range(5)],
        },
        "OBSERVATION": {"TELESCOPE_NAME": ["MeerKAT"]},
    }
    # Build a G table with solutions on FIELD_IDs 0, 1, and 3 (NOT 2, NOT 4!)
    g0 = caltable.from_gains(
        "G",
        np.array([5.0e9]),
        [0, 1],
        np.ones((1, 2, 1, 2), np.complex64),
        subtables=sub,
        field_id=0,
    )
    # Add rows for field 1, field 3 (and another test with solutions on BOTH 2 and 3)
    main_13 = {k: list(v) * 3 for k, v in g0.main.items()}
    main_13["FIELD_ID"] = [0, 0, 1, 1, 3, 3]
    tab_13 = caltable.CalTable(g0.vis_cal, main_13, g0.subtables, g0.keywords, g0.info)
    info = {"fields": ["MS_F0", "MS_F1"], "phase_dir": np.zeros((2, 2))}

    # 1. Unquoted '1' matches FIELD_ID 1 first (even though FIELD_ID 0 is named '1')
    assert applycal.field_map(tab_13, "1", info) == {0: 1, 1: 1}
    # 2. Quoted '"1"' always matches field NAME "1" -> FIELD_ID 0
    assert applycal.field_map(tab_13, '"1"', info) == {0: 0, 1: 0}
    # 3. Unquoted '1934' has no FIELD_ID 1934 (< 5), so falls back to NAME "1934" -> FIELD_ID 1
    assert applycal.field_map(tab_13, "1934", info) == {0: 1, 1: 1}
    # 4. Duplicate NAME "DUP" (ids 2 and 3), solutions only on 3 -> selects 3 instead of failing on id 2
    assert applycal.field_map(tab_13, "DUP", info) == {0: 3, 1: 3}

    # 5. Duplicate NAME "DUP" with solutions on BOTH 2 and 3 -> selects lowest id with solutions (2), not pooled
    main_23 = {k: list(v) * 2 for k, v in g0.main.items()}
    main_23["FIELD_ID"] = [2, 2, 3, 3]
    tab_23 = caltable.CalTable(g0.vis_cal, main_23, g0.subtables, g0.keywords, g0.info)
    assert applycal.field_map(tab_23, "DUP", info) == {0: 2, 1: 2}

    # 6. Duplicate/single field in table with NO solutions -> clear "no solutions" error
    with pytest.raises(applycal.ApplyError, match="no solutions"):
        applycal.field_map(tab_13, "NO_SOL", info)
    with pytest.raises(applycal.ApplyError, match="no solutions"):
        applycal.field_map(tab_23, '"1"', info)

    # 7. Non-existent digit or name -> "not a field of the table"
    with pytest.raises(applycal.ApplyError, match="not a field of the table"):
        applycal.field_map(tab_13, "9999", info)
    with pytest.raises(applycal.ApplyError, match="not a field of the table"):
        applycal.field_map(tab_13, "UNKNOWN", info)
