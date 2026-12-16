# SPDX-License-Identifier: MIT
"""Byte-identity and call-count tests for `line-regrid-dedup`: per-dump unique
Doppler `nearest_picks` / `linear_picks`, 1-D channel gathers on constant-factor
baseline runs, single-pass `row_factors` in `write_doppler_factors`, and single
table flush at the end of `line_regrid.regrid`."""

import numpy as np
import pytest
from rang import core_ms_write, line_fit, line_regrid
from rang import core_writeback as wb
from test_line_regrid import (
    F0,
    NANT,
    NCHAN,
    RA,
    WIDTH,
    _same_ms,
    make_ms,
)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)


def _ref_nearest_picks(freq_in_hz, width_in_hz, factor, freq_out_hz):
    fs, order = line_fit._ascending(freq_in_hz)
    half = np.abs(np.asarray(width_in_hz, float))[order] / 2
    k = np.asarray(factor, float)[:, None]
    p = np.asarray(freq_out_hz, float)[None, :] / k
    hi = np.clip(np.searchsorted(fs, p), 1, fs.size - 1) if fs.size > 1 else None
    if hi is None:
        idx = np.zeros(p.shape, int)
    else:
        lo = hi - 1
        idx = np.where(np.abs(fs[hi] - p) < np.abs(p - fs[lo]), hi, lo)
    inside = (p >= fs[0] - half[0]) & (p <= fs[-1] + half[-1])
    return order[idx], inside


def _ref_linear_picks(freq_in_hz, factor, freq_out_hz):
    fs, order = line_fit._ascending(freq_in_hz)
    k = np.asarray(factor, float)[:, None]
    p = np.asarray(freq_out_hz, float)[None, :] / k
    if fs.size < 2:
        raise ValueError("linear interpolation needs two input channels or more")
    hi = np.clip(np.searchsorted(fs, p, side="right"), 1, fs.size - 1)
    lo = hi - 1
    t = (p - fs[lo]) / (fs[hi] - fs[lo])
    inside = (p >= fs[0]) & (p <= fs[-1])
    t = np.where(inside, t, 0.0)
    return order[lo], order[hi], t, inside


def test_picks_and_take_channels_bit_identical_against_reference():
    rng = np.random.default_rng(20401)
    for freq_in in (
        F0 + WIDTH * np.arange(128),
        (F0 + WIDTH * np.arange(128))[::-1],
        np.array([F0]),
    ):
        width_in = np.full(freq_in.size, WIDTH)
        freq_out = F0 * 0.9999 + 1.03 * WIDTH * np.arange(96)
        for k in (
            np.full(300, 1.00008),  # single dump
            np.repeat(1.0 + 1e-4 * np.arange(5), 60),  # 5 dumps
            1.0 + 1e-4 * rng.normal(size=77),  # all distinct
            np.array([1.0001, np.nan, 1.0001, 0.0, -0.0]),  # special fallback
        ):
            with np.errstate(all="ignore"):
                gp, gi = line_fit.nearest_picks(freq_in, width_in, k, freq_out)
                wp, wi = _ref_nearest_picks(freq_in, width_in, k, freq_out)
            assert gp.tobytes() == wp.tobytes()
            assert gi.tobytes() == wi.tobytes()
            if freq_in.size >= 2:
                with np.errstate(all="ignore"):
                    ga, gb, gt, gl = line_fit.linear_picks(freq_in, k, freq_out)
                    wa, wb_arr, wt, wl = _ref_linear_picks(freq_in, k, freq_out)
                assert ga.tobytes() == wa.tobytes()
                assert gb.tobytes() == wb_arr.tobytes()
                assert gt.tobytes() == wt.tobytes()
                assert gl.tobytes() == wl.tobytes()

    vals = (
        rng.standard_normal((40, 32, 4)) + 1j * rng.standard_normal((40, 32, 4))
    ).astype(np.complex64)
    p_1d = rng.integers(0, 32, size=24)
    p_2d = np.broadcast_to(p_1d[None, :], (40, 24))
    want = np.take_along_axis(vals, p_2d[:, :, None], axis=1)
    assert line_fit.take_channels(vals, p_1d).tobytes() == want.tobytes()
    assert line_fit.take_channels(vals, p_1d[None, :]).tobytes() == want.tobytes()


@pytest.mark.parametrize("interpolation", ["nearest", "linear"])
@pytest.mark.parametrize("weights", ["casa", "propagated"])
def test_regrid_ms_byte_identical_across_single_multi_and_unbundled_chunks(
    tmp_path, interpolation, weights, monkeypatch
):
    """Regridding a two-field MS with 15 baselines per dump (6 antennas) is
    byte-identical across single-dump chunks (`chunk_rows=10`), multi-dump
    chunks (`chunk_rows=45`), and the ungrouped chunk-wide path."""
    nant = 6
    pairs = nant * (nant - 1) // 2  # 15 rows per dump (>= 4 -> uses per-dump 1-D specs)
    ntime = 8
    nrow = pairs * ntime
    ms, freq, _ = make_ms(tmp_path / f"in_{interpolation}_{weights}.ms")
    # Rebuild with 6 antennas so each dump has 15 baselines.
    from test_line_regrid import CENTRE, DEC, w1

    ms = w1.make_ms(
        tmp_path / f"big_{interpolation}_{weights}.ms",
        nrow,
        NCHAN,
        flag="tiled",
        nant=nant,
    )
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as s:
        s.putcell("CHAN_FREQ", 0, freq)
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            s.putcell(col, 0, np.full(NCHAN, WIDTH))
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as t:
        t.addrows(nant)
        t.putcol("POSITION", CENTRE + 100.0 * np.arange(nant)[:, None] * [1, 0.5, 0.2])
        t.putcol("NAME", [f"m{a:03d}" for a in range(nant)])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(2)
        t.putcol("NAME", ["COSMOS", "CAL"])
        t.putcol("PHASE_DIR", np.array([[[RA, DEC]], [[5.15, -1.11]]]))
    rng = np.random.default_rng(77)
    times = 5.06e9 + 600.0 * (np.arange(nrow) // pairs)
    field = ((np.arange(nrow) // (pairs * 4)) % 2).astype(np.int32)
    data = (
        rng.standard_normal((nrow, NCHAN, 4))
        + 1j * rng.standard_normal((nrow, NCHAN, 4))
    ).astype(np.complex64)
    flag = rng.random((nrow, NCHAN, 4)) < 0.2
    ws = rng.uniform(0.0, 2.0, (nrow, NCHAN, 4)).astype(np.float32)
    ws[rng.random(ws.shape) < 0.05] = 0.0
    ss = np.where(ws > 0, 1.0 / np.sqrt(np.where(ws > 0, ws, 1.0)), 0.0).astype(
        np.float32
    )
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("TIME", times)
        t.putcol("TIME_CENTROID", times)
        t.putcol("FIELD_ID", field)
        t.putcol("DATA", data)
        t.putcol("FLAG", flag)
        t.putcol("FLAG_ROW", np.zeros(nrow, bool))
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("CORRECTED_DATA", init=lambda s, n: 1.5 * data[s : s + n])
        w.ensure_column("MODEL_DATA", init=lambda s, n: 0.5 * data[s : s + n])
        w.ensure_column("WEIGHT_SPECTRUM", init=lambda s, n: ws[s : s + n])
        w.ensure_column("SIGMA_SPECTRUM", init=lambda s, n: ss[s : s + n])

    k = line_regrid.row_factors(ms, "BARY")
    start = freq[3] * k.max() - 2 * WIDTH
    kw = {
        "frame": "BARY",
        "nchan": 54,
        "start": f"{start}Hz",
        "width": f"{1.02 * WIDTH}Hz",
        "interpolation": interpolation,
        "datacolumn": "all",
        "weights": weights,
    }
    out_single = tmp_path / "single.mst"
    out_multi = tmp_path / "multi.mst"
    out_ref = tmp_path / "ref.mst"

    line_regrid.regrid(ms, out_single, chunk_rows=10, **kw)
    line_regrid.regrid(ms, out_multi, chunk_rows=45, **kw)

    # Force the ungrouped full-chunk reference path with pre-dedup picks.
    with monkeypatch.context() as mp:
        mp.setattr(line_fit, "nearest_picks", _ref_nearest_picks)
        mp.setattr(line_fit, "linear_picks", _ref_linear_picks)
        mp.setattr(
            line_regrid,
            "_factor_runs",
            lambda kk, kr: [(i, i + 1) for i in range(len(kk))],
        )
        line_regrid.regrid(ms, out_ref, chunk_rows=nrow, **kw)

    _same_ms(out_single, out_ref)
    _same_ms(out_multi, out_ref)
    assert NANT == 4  # silence unused import check


def test_write_doppler_factors_evaluates_frame_factors_once_per_field(
    tmp_path, monkeypatch
):
    ms, _, _ = make_ms(tmp_path / "in.ms", spectrum=False)
    calls = []
    real_ff = line_regrid.frame_factors

    def counted(*args, **kwargs):
        calls.append(len(args[0]))
        return real_ff(*args, **kwargs)

    monkeypatch.setattr(line_regrid, "frame_factors", counted)
    sidecar = tmp_path / "factors.bin"
    got = line_regrid.write_doppler_factors(ms, sidecar, frame="BARY", fields=[0])
    assert len(calls) == 1

    # Compare sidecar bytes and summary against direct row_factors + common_grid.
    want_grid = line_regrid.common_grid(ms, "BARY", [0])
    assert got["grid"]["nchan"] == int(want_grid[0])
    raw = sidecar.read_bytes()
    assert raw[:8] == line_regrid.DOPPLER_MAGIC
    want_f = np.asarray(line_regrid.row_factors(ms, "BARY"), "<f8")
    assert raw[24:] == want_f.tobytes()
