# SPDX-License-Identifier: MIT
"""Issue #578: `rang.tasks.flagdata` refuses `autocorr=True` outside
`mode='manual'` (the W4 rule) and refuses calibration tables without `CPARAM`
with `Unsupported` naming CASA's `FPARAM`/`SNR` columns."""

import hashlib
import importlib.util
import shutil
from pathlib import Path

import numpy as np
import pytest
from rang import core_ms, core_ms_write, tasks
from rang.formats import caltable

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "v8b_cases_578", ROOT / "tools" / "oracles" / "casa" / "v8b_cases.py"
)
cases = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cases)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


@pytest.fixture(scope="module")
def edges_ms(tmp_path_factory):
    out = tmp_path_factory.mktemp("fd578") / "syn-edges.ms"
    cases.build_edges(out)
    return out


def _flag_sha(ms):
    with core_ms.open_table(ms) as t:
        flag = np.asarray(t.getcol("FLAG"), bool)
        row = np.asarray(t.getcol("FLAG_ROW"), bool)
    return (
        hashlib.sha256(np.packbits(flag.reshape(-1)).tobytes()).hexdigest(),
        hashlib.sha256(np.packbits(row).tobytes()).hexdigest(),
    )


def _make_k_table(path: Path) -> Path:
    sub = {
        "ANTENNA": {"NAME": ["m000", "m001", "m002"]},
        "SPECTRAL_WINDOW": {"NAME": ["spw0"], "CHAN_FREQ": [np.array([1.4e9])]},
        "FIELD": {"NAME": ["CAL"]},
    }
    delays = np.array([[[0.0, 0.0]], [[1.5, -1.2]], [[25.0, -30.0]]], np.float32)[
        None, ...
    ]
    ktab = caltable.from_gains(
        "K",
        np.array([4.9e9]),
        [0, 1, 2],
        delays,
        subtables=sub,
        refant=0,
    )
    caltable.write(ktab, path)
    return path


@pytest.mark.parametrize(
    "mode", ["unflag", "summary", "clip", "quack", "shadow", "elevation", "extend"]
)
def test_autocorr_true_outside_manual_is_refused_before_any_write(
    edges_ms, tmp_path, mode
):
    ms = tmp_path / "e.ms"
    shutil.copytree(edges_ms, ms)
    before = _flag_sha(ms)
    with pytest.raises(tasks.Unsupported, match="autocorr"):
        tasks.flagdata(vis=str(ms), mode=mode, autocorr=True, flagbackup=False)
    assert _flag_sha(ms) == before
    assert not list(tmp_path.glob("*.rang-receipt.json"))
    if mode != "summary":
        with pytest.raises(tasks.Unsupported, match="autocorr"):
            tasks.flagdata_step(str(ms), mode=mode, autocorr=True)


@pytest.mark.parametrize("datacolumn", ["CPARAM", "FPARAM", "SNR", "DATA"])
def test_fparam_caltable_is_refused_with_unsupported_naming_fparam_and_snr(
    tmp_path, datacolumn
):
    k_path = _make_k_table(tmp_path / "delays.K")
    with core_ms.open_table(k_path) as t:
        assert "FPARAM" in t.columns and "CPARAM" not in t.columns
        flags_before = t.getcol("FLAG").tobytes()

    with pytest.raises(tasks.Unsupported, match="FPARAM.*SNR"):
        tasks.flagdata(
            vis=str(k_path),
            mode="clip",
            datacolumn=datacolumn,
            clipminmax=[-5.0, 5.0],
            flagbackup=False,
        )

    with core_ms.open_table(k_path) as t:
        assert t.getcol("FLAG").tobytes() == flags_before


def test_cparam_datacolumn_on_ms_is_refused_before_any_write(edges_ms, tmp_path):
    ms = tmp_path / "e.ms"
    shutil.copytree(edges_ms, ms)
    before = _flag_sha(ms)
    with pytest.raises(tasks.Unsupported, match="CPARAM"):
        tasks.flagdata(
            vis=str(ms),
            mode="clip",
            datacolumn="CPARAM",
            clipminmax=[0.0, 1.0],
            flagbackup=False,
        )
    assert _flag_sha(ms) == before
