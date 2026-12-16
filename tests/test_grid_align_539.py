# SPDX-License-Identifier: MIT
"""Issue #539 (research/grid-align-539.md): `common_grid`'s alignment. The
default (`extreme`, CARACal's changrid auto) is unchanged; `mean` and `rms`
grids lie inside its span at the mean factor's channel width, `mean`'s
channels at the input channels times the mean factor, `rms` shifted from
it by at most half a channel."""

import numpy as np
import pytest
import test_line_regrid as t226
from rang import core_ms_write, line_regrid

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _grid(ms, align=None):
    args = () if align is None else (None, align)
    n, start, width = line_regrid.common_grid(str(ms), "BARY", *args)
    return int(n), line_regrid._quantity(start)[0], line_regrid._quantity(width)[0]


def test_alignments(tmp_path):
    ms, freq, _ = t226.make_ms(tmp_path / "a.ms", spectrum=False)
    k = line_regrid.row_factors(str(ms), "BARY")
    default = line_regrid.common_grid(str(ms), "BARY")
    assert default == line_regrid.common_grid(str(ms), "BARY", None, "extreme")
    n0, s0, w0 = _grid(ms)
    end0 = s0 + (n0 - 1) * w0
    for align in ("mean", "rms"):
        n, s, w = _grid(ms, align)
        assert w == pytest.approx(t226.WIDTH * k.mean(), abs=1e-3)
        assert s >= s0 - 1e-3 and s + (n - 1) * w <= end0 + 1e-3
        assert n >= n0 - 1
        # Channel positions relative to the input channels at the mean factor.
        phase = ((s - freq[0] * k.mean()) / w + 0.5) % 1 - 0.5
        if align == "mean":
            assert abs(phase) < 1e-3
        else:
            assert abs(phase) <= 0.5
    with pytest.raises(line_regrid.RegridError):
        line_regrid.common_grid(str(ms), "BARY", None, "middle")


def test_rms_phase_is_the_mean_for_a_small_drift_and_folds_a_large_one():
    step, f = 1.0e3, 1.4e9
    small = 1 + np.linspace(0, 0.2, 101) * step / f  # 0.2 channel drift
    assert line_regrid._rms_phase(small, f, small.mean(), step) == pytest.approx(
        0.0, abs=1e-3
    )
    # A drift of one channel dwelling at its ends (a sine track): the ends
    # fold together half a channel from the mean.
    track = 1 + 0.5 * (1 + np.sin(np.linspace(-np.pi / 2, np.pi / 2, 401))) * step / f
    phase = line_regrid._rms_phase(track, f, track.mean(), step)
    assert abs(abs(phase) - 0.5) < 0.02
