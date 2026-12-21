# SPDX-License-Identifier: MIT
"""0-ULP byte-identity tests for `snel.sdp_cal` boundary-row evaluation,
`snel.report.flag_breakdown` zero-3D-copy folding, and in-place MAD rms
(`03-qa-report-ingest-speed`)."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from snel import core_ms_write, qa, report, sdp_cal

ROOT = Path(__file__).resolve().parents[1]
_w1_spec = importlib.util.spec_from_file_location(
    "w1_speed_589", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_w1_spec)
_w1_spec.loader.exec_module(w1)


def test_categorical_at_rows_matches_dense_dump_expansion():
    rng = np.random.default_rng(5895)
    n_dumps, nchan = 80, 16
    channels = np.arange(2, 14)
    v0 = (rng.uniform(0.5, 1.5, nchan) * np.exp(1j * rng.uniform(-2, 2, nchan))).astype(
        np.complex64
    )
    v1 = np.array([1.25 - 0.3j], dtype=np.complex64)
    v2 = (rng.uniform(0.5, 1.5, nchan) * np.exp(1j * rng.uniform(-2, 2, nchan))).astype(
        np.complex64
    )
    segs = [(slice(0, 25), v0), (slice(25, 61), v1), (slice(61, n_dumps), v2)]
    sensor = SimpleNamespace(segments=lambda: segs)

    dense = np.empty((n_dumps, len(channels)), np.complex128)
    for seg, val in segs:
        v = np.atleast_1d(np.asarray(val, np.complex128))
        dense[seg.start : seg.stop] = v[channels] if len(v) > 1 else v[0]

    rows = np.array([0, 24, 25, 60, 61, 79], dtype=np.int64)
    got = sdp_cal._categorical_at_rows(sensor, rows, len(channels), channels)
    assert np.array_equal(got, dense[rows])


@pytest.mark.parametrize("shape", [(9, 11), (16, 20)])
def test_qa_and_report_inplace_mad_match_numpy_median_0ulp(shape):
    rng = np.random.default_rng(5897 + shape[0])
    arr = rng.standard_normal(shape, dtype=np.float64) * 2.3e-4
    arr[0, :3] = np.nan
    finite = arr[np.isfinite(arr)]
    expected = float(qa.MAD_TO_SIGMA * np.median(np.abs(finite - np.median(finite))))
    assert np.float64(qa.robust_rms(arr)).view(np.uint64) == np.float64(expected).view(
        np.uint64
    )
    assert np.float64(report._inplace_mad_sigma(arr)).view(np.uint64) == np.float64(
        expected
    ).view(np.uint64)
    assert qa.robust_rms(np.full(shape, np.nan)) is None
    assert report._inplace_mad_sigma(np.full(shape, np.nan)) is None


@pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
@pytest.mark.parametrize("all_flag_row", [False, True])
def test_flag_breakdown_matches_explicit_3d_or_across_flag_row_modes(
    tmp_path, all_flag_row
):
    rng = np.random.default_rng(5899)
    nrow, nchan = 48, 12
    ms = w1.make_ms(tmp_path / "fb.ms", nrow, nchan, ncorr=4, flag="tiled", nant=4)
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as ta:
        ta.addrows(4)
        ta.putcol("NAME", ["m000", "m001", "m002", "m003"])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as tf:
        tf.addrows(2)
        tf.putcol("NAME", ["CAL", "TGT"])
        tf.putcol("PHASE_DIR", np.zeros((2, 1, 2), np.float64))
    pairs = [(i, j) for i in range(4) for j in range(i, 4)]
    a1 = np.resize(np.array([p[0] for p in pairs], np.int32), nrow)
    a2 = np.resize(np.array([p[1] for p in pairs], np.int32), nrow)
    fl = rng.random((nrow, nchan, 4)) < 0.25
    fr = np.ones(nrow, bool) if all_flag_row else (rng.random(nrow) < 0.2)
    fid = (np.arange(nrow) % 2).astype(np.int32)
    uvw = rng.normal(0.0, 500.0, (nrow, 3))
    with core_ms_write.open_table(ms, readonly=False) as tm:
        tm.putcol("ANTENNA1", a1)
        tm.putcol("ANTENNA2", a2)
        tm.putcol("FLAG", fl)
        tm.putcol("FLAG_ROW", fr)
        tm.putcol("FIELD_ID", fid)
        tm.putcol("UVW", uvw)

    got = report.flag_breakdown(ms, chunk_rows=13)
    cross = a1 != a2
    eff = fl[cross] | fr[cross][:, None, None]
    assert got["cells"] == int(eff.size)
    assert got["flagged"] == pytest.approx(
        float(eff.sum()) / float(eff.size), rel=0, abs=0
    )
    expected_chan = (eff.sum(axis=(0, 2)) / max(eff.shape[0] * 4, 1)).tolist()
    assert got["channels"]["flagged"] == expected_chan
