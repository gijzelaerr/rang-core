# SPDX-License-Identifier: MIT
"""Issue #584: flagdata `clip` on FPARAM and SNR of calibration tables, as
CASA 6.7.6.14 (casatools FlagCalTableHandler.cc reads FPARAM and SNR as the
real part of a complex cube; FlagAgentBase.cc clips them on REAL, turning ABS
and the other complex operators into REAL)."""

import numpy as np
import pytest
from snel import core_ms, core_ms_write, tasks
from test_flagdata_578 import _make_k_table

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _flags(path):
    with core_ms.open_table(path) as t:
        return t.getcol("FLAG").astype(bool)


@pytest.mark.parametrize("correlation", ["", "ABS_ALL", "REAL_ALL"])
def test_clip_fparam_on_the_real_value(tmp_path, correlation):
    k = _make_k_table(tmp_path / "d.K")
    with core_ms.open_table(k) as t:
        fparam = t.getcol("FPARAM")
    tasks.flagdata(
        vis=str(k), mode="clip", datacolumn="FPARAM", clipminmax=[-5.0, 5.0],
        correlation=correlation, flagbackup=False,
    )  # fmt: skip
    # REAL, not ABS: -1.2 is kept, -30 and 25 flagged.
    assert np.array_equal(_flags(k), (fparam < -5.0) | (fparam > 5.0))
    assert _flags(k).sum() == 2


def test_clip_snr(tmp_path):
    k = _make_k_table(tmp_path / "d.K")
    with core_ms.open_table(k) as t:
        snr = t.getcol("SNR")
    snr = np.arange(snr.size, dtype=np.float32).reshape(snr.shape)
    with core_ms_write.open_table(k, readonly=False) as t:
        t.putcol("SNR", snr)
    tasks.flagdata(
        vis=str(k), mode="clip", datacolumn="SNR", clipminmax=[2.0, 1e9],
        flagbackup=False,
    )  # fmt: skip
    assert np.array_equal(_flags(k), snr < 2.0)


@pytest.mark.parametrize("mode", ["tfcrop", "manual"])
def test_other_modes_on_fparam_stay_refused(tmp_path, mode):
    k = _make_k_table(tmp_path / "d.K")
    with pytest.raises(tasks.Unsupported, match="clip|parity"):
        tasks.flagdata(vis=str(k), mode=mode, datacolumn="FPARAM", flagbackup=False)
