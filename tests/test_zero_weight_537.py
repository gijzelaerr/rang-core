# SPDX-License-Identifier: MIT
"""Issue #537 (research/zero-weight-537.md): a correlation whose samples are
unflagged but weigh 0 (the archive's cross hands after split) stays
unflagged at weight 0 through time and frequency pre-averaging, as CASA
6.7.6's gaincal keeps it and as the unaveraged solve sees it; a cell is
flagged only when every sample is. Before, both averages flagged it, and
the solver's any-correlation cell flag (CASA's corrdepflags=False) then
flagged every G solution."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from snel import cal_chunks, cal_gain, core_ms_write

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "repro537", ROOT / "research/results/zero-weight-537/repro537.py"
)
repro = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(repro)


def test_time_average_flags_only_cells_without_an_unflagged_sample():
    # Two rows into one target; correlations: weight 1 unflagged, weight 0
    # unflagged, flagged, flagged in one row only.
    shape = (2, 1, 4)
    data = np.ones(shape, np.complex64)
    model = np.ones(shape, np.complex64)
    weights = np.array([[[1, 0, 1, 1]], [[1, 0, 1, 1]]], np.float32)
    flag = np.array([[[0, 0, 1, 1]], [[0, 0, 1, 0]]], bool)
    sw = np.zeros((1, 1, 4))
    swd = np.zeros((1, 1, 4), np.complex128)
    swm = np.zeros((1, 1, 4), np.complex128)
    seen = np.zeros((1, 1, 4), bool)
    here = np.array([0, 0])
    skip = np.array([False, False])
    cal_chunks.accumulate(sw, swd, swm, data, model, weights, flag, skip, here)
    cal_chunks.accumulate_seen(seen, flag, skip, here)
    out = cal_chunks._averaged(sw, swd, swm, None, None, np.arange(2), None, seen)
    assert out["flag"].tolist() == [[[False, False, True, False]]]
    assert out["weights"].tolist() == [[[2.0, 0.0, 0.0, 1.0]]]
    assert out["data"][0, 0, 1] == 0
    # A skipped row adds no sample.
    seen[:] = False
    cal_chunks.accumulate_seen(seen, flag, np.array([True, True]), here)
    assert not seen.any()


def test_frequency_average_flags_only_cells_flagged_in_every_channel():
    data = np.ones((1, 3, 4), np.complex64)
    weights = np.array([[[1, 0, 1, 1]] * 3], np.float32)
    flag = np.zeros((1, 3, 4), bool)
    flag[0, :, 2] = True
    flag[0, 0, 3] = True
    _, _, w, f = cal_gain.frequency_averaged(data, data, weights, flag)
    assert f.tolist() == [[[False, False, True, False]]]
    assert w.tolist() == [[[3.0, 0.0, 0.0, 2.0]]]


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
@pytest.mark.parametrize("average_time, average_freq", [(True, False), (False, True)])
def test_zero_weight_cross_hands_leave_g_solvable(tmp_path, average_time, average_freq):
    ms = tmp_path / "z.ms"
    repro.make(ms)
    kw = {"solint": repro.SOLINT, "refant": 0, "minblperant": 4, "minsnr": 0.0}
    table, _, _ = cal_gain.gaincal(
        str(ms), average_time=average_time, average_freq=average_freq, **kw
    )
    plain, _, _ = cal_gain.gaincal(str(ms), **kw)
    assert not np.asarray(table.flags).any()
    g, g0 = np.asarray(table.params), np.asarray(plain.params)
    assert np.abs(g / g0 - 1).max() < 2e-3
