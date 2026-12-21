# SPDX-License-Identifier: MIT
"""Issue #590: listobs reads spectral windows with different NUM_CHAN,
refuses undefined FIELD/PHASE_DIR cells and DATA_DESC_IDs without a row by
name, and gives WGS84 heights on the polar axis (x = y = 0)."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from snel import core_ms_write, listobs

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_for_590", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

needs_writer = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _ms(path):
    ms = w1.make_ms(path, 6, 8, ncorr=4, flag="tiled", nant=3)
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcol("NAME", ["F0"])
        t.putcol("PHASE_DIR", np.zeros((1, 1, 2), np.float64))
    return ms


@needs_writer
def test_spectral_windows_with_different_num_chan(tmp_path):
    ms = _ms(tmp_path / "a.ms")
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as t:
        n = t.nrows()
        t.addrows(1)
        t.putcell("NUM_CHAN", n, 4)
        t.putcell("CHAN_FREQ", n, np.linspace(1.0e9, 1.1e9, 4))
        t.putcell("CHAN_WIDTH", n, np.full(4, 1.0e6))
        t.putcell("REF_FREQUENCY", n, 1.0e9)
    spws = listobs.summary(ms)["spectral_windows"]
    assert [s["nchan"] for s in spws] == [8, 4]
    assert spws[1]["chan_freq_hz"] == np.linspace(1.0e9, 1.1e9, 4).tolist()


@needs_writer
def test_undefined_phase_dir_is_refused_by_name(tmp_path):
    ms = _ms(tmp_path / "b.ms")
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcell("NAME", 1, "X")
    with core_ms_write.open_table(ms, readonly=False) as t:
        f = t.getcol("FIELD_ID")
        f[:] = 1
        t.putcol("FIELD_ID", f)
    with pytest.raises(listobs.ListobsError, match="field 1: PHASE_DIR of row 1"):
        listobs.summary(ms)


@needs_writer
def test_data_desc_id_without_row_is_refused(tmp_path):
    ms = _ms(tmp_path / "c.ms")
    with core_ms_write.open_table(ms, readonly=False) as t:
        d = t.getcol("DATA_DESC_ID")
        d[0] = 7
        t.putcol("DATA_DESC_ID", d)
    with pytest.raises(listobs.ListobsError, match="DATA_DESC_ID"):
        listobs.summary(ms)


def test_wgs84_on_the_polar_axis():
    b = listobs.WGS84_A * (1.0 - listobs.WGS84_F)
    xyz = np.array([[0.0, 0.0, b + 10.0], [1e-9, 0.0, b + 10.0], [0.0, 0.0, -b - 10.0]])
    with np.errstate(all="raise"):
        _, lat, h = listobs.wgs84(xyz)
    assert np.allclose(np.abs(lat), np.pi / 2, rtol=0, atol=1e-15)
    assert np.allclose(h, 10.0, rtol=0, atol=1e-6)
