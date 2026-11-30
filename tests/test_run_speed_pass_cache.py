# SPDX-License-Identifier: MIT
"""run-speed P8 (research/run-speed.md): a replayed gain solve in several
chunks takes its second pass's arrays from the first pass
(`cal_chunks.PassCache`), and its gains, flags and row weights are bit for
bit those of reading every chunk twice; the scratch directory is removed."""

import numpy as np
import pytest
from rang import cal_chunks, cal_gain, cal_selfcal, core_ms, core_ms_write

from test_selfcal_memory import awkward_ms

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


class OneIntervalBudget:
    """A budget whose chunks hold one solution interval each."""

    limit_gb = None
    limit_text = None

    def __init__(self, cells):
        self.cells = cells

    def plan(self, held, nchan, ncorr, split):
        return self.cells, self.cells, held


class NoCache(cal_chunks.PassCache):
    """`PassCache` that keeps nothing: every pass reads its chunk."""

    def put(self, key, arrays):
        pass

    def get(self, key):
        return None


@pytest.mark.parametrize("average", [False, True])
def test_second_pass_from_the_first_is_bit_identical(tmp_path, monkeypatch, average):
    ms, rows = awkward_ms(tmp_path / "x.ms")
    with core_ms.open_table(ms / "ANTENNA") as t:
        nant = len(t.getcol("NAME"))
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        freq = np.asarray(t.getcol("CHAN_FREQ")[0], float)

    def field():
        return cal_gain._Field(
            ms, rows, data_column="DATA", model=None, model_column="MODEL_TRUE",
            weight_column="WEIGHT", sigma_column="SIGMA", tables=[], interp=[],
            nant=nant, field_id=0, solved="G", freq=freq, uvrange="",
        )  # fmt: skip

    fld = field()
    tb, _, _ = cal_selfcal.time_bins(
        fld.meta["TIME"], fld.meta["SCAN_NUMBER"], fld.meta["FIELD_ID"], 3
    )
    unit = int(np.bincount(tb).max()) * len(freq) * 4
    opts = {
        "nant": nant, "calmode": "ap", "refant": [0], "refantmode": "flex",
        "minsnr": 0.0, "minblperant": 0, "positions": None, "casa_rules": False,
        "max_iterations": 50, "stop_criterion": 1e-7, "stop_fraction": 0.99,
    }  # fmt: skip
    counts = {"put": 0, "hit": 0}
    real_put, real_get = cal_chunks.PassCache.put, cal_chunks.PassCache.get

    class Counted(cal_chunks.PassCache):
        def put(self, key, arrays):
            counts["put"] += 1
            real_put(self, key, arrays)

        def get(self, key):
            got = real_get(self, key)
            counts["hit"] += got is not None
            return got

    def run(cache):
        monkeypatch.setattr(cal_chunks, "PassCache", cache)
        return cal_gain._solve_gain_field(
            field(), tb, nchan=len(freq), per_channel=False,
            budget=OneIntervalBudget(unit), what="t", average=average, **opts,
        )  # fmt: skip

    ref, wref = run(NoCache)
    got, wgot = run(Counted)
    assert counts["put"] > 1 and counts["hit"] > 1
    assert np.array_equal(ref.gains, got.gains, equal_nan=True)
    assert np.array_equal(ref.flags, got.flags)
    assert np.array_equal(wref, wgot)
    assert ref.iterations == got.iterations
    assert not list(tmp_path.glob(".rang-pass-*"))
