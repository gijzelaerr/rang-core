# SPDX-License-Identifier: MIT
"""Step L6 (#204): `rang-core line regrid`, pre-gate L-0 of gate L-1
(research/l1-line-gate.md section 3): the frame factor against astropy's
SpectralCoord, nearest picks the input channel nearest in the row's frame
(a line fixed in BARY lands in one output channel on every row), linear
interpolation exact on a signal linear in frequency, the new spectral
window and the copied columns."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from rang import core_cli, core_ms, core_ms_write, line_fit, line_regrid
from rang import core_writeback as wb

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_writeback", ROOT / "examples/w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)
NANT, NCHAN = 4, 64
NTIME = 40  # 40 integrations over 8 hours
WIDTH = 26123.046875  # MeerKAT 32k L-band channel (Hz)
F0 = 1.4190e9
# MeerKAT's array centre (ITRF, m) and a COSMOS-like field.
CENTRE = np.array([5109224.29, 2006790.35, -3239100.86])
RA, DEC = 2.6227, 0.0386


def make_ms(path, spectrum=True):
    pairs = NANT * (NANT - 1) // 2
    nrow = pairs * NTIME
    ms = w1.make_ms(path, nrow, NCHAN, flag="tiled", nant=NANT)
    freq = F0 + WIDTH * np.arange(NCHAN)
    with core_ms_write.open_table(ms / "SPECTRAL_WINDOW", readonly=False) as s:
        s.putcell("CHAN_FREQ", 0, freq)
        for col in ("CHAN_WIDTH", "EFFECTIVE_BW", "RESOLUTION"):
            s.putcell(col, 0, np.full(NCHAN, WIDTH))
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as t:
        t.addrows(NANT)
        t.putcol("POSITION", CENTRE + 100.0 * np.arange(NANT)[:, None] * [1, 0.5, 0.2])
        t.putcol("NAME", [f"m{a:03d}" for a in range(NANT)])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcol("NAME", ["COSMOS"])
        t.putcol("PHASE_DIR", np.array([[[RA, DEC]]]))
    times = 5.06e9 + 720.0 * (np.arange(nrow) // pairs)
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("TIME", times)
        t.putcol("TIME_CENTROID", times)
        t.putcol("FLAG", np.zeros((nrow, NCHAN, 4), bool))
        t.putcol("FLAG_ROW", np.zeros(nrow, bool))
    if spectrum:
        rng = np.random.default_rng(3)
        ws = rng.uniform(0.5, 2, (nrow, NCHAN, 4)).astype(np.float32)
        with wb.WriteBack(ms, stage="test") as w:
            w.ensure_column("WEIGHT_SPECTRUM", init=lambda s, n: ws[s : s + n])
    return ms, freq, times


def column(ms, name):
    with core_ms.open_table(ms) as t:
        return t.getcol(name)


def test_frame_factor_agrees_with_spectral_coord():
    from astropy import units as u
    from astropy.coordinates import SkyCoord, SpectralCoord
    from astropy.time import Time
    from rang import measures

    times = 5.06e9 + 3600.0 * np.arange(8)
    for frame, target in (("BARY", "icrs"), ("LSRK", "lsrk")):
        got = line_regrid.frame_factors(times, RA, DEC, CENTRE, frame)
        loc = measures.location(CENTRE)
        for t, k in zip(times, got):
            when = Time(t / 86400.0, format="mjd", scale="utc")
            obs = loc.get_itrs(obstime=when)
            target_c = SkyCoord(RA * u.rad, DEC * u.rad, frame="icrs")
            sc = SpectralCoord(1.0 * u.GHz, observer=obs, target=target_c)
            if target == "icrs":
                moved = sc.with_observer_stationary_relative_to("icrs")
            else:
                from astropy.coordinates import LSRK

                moved = sc.with_observer_stationary_relative_to(LSRK())
            want = moved.to_value(u.GHz)
            # L-0: within 10 m/s, i.e. 10 / c of the factor.
            assert abs(k - want) * line_regrid.C_LIGHT <= 10.0, (frame, t)
    assert np.all(line_regrid.frame_factors(times, RA, DEC, CENTRE, "TOPO") == 1)


def test_output_grid_in_frequency_and_radio_velocity():
    c, w = line_regrid.output_grid(3, "1.42GHz", "26kHz")
    assert np.allclose(c, [1.42e9, 1.420026e9, 1.420052e9]) and np.all(w == 26e3)
    c, w = line_regrid.output_grid(2, "0km/s", "10km/s", 1.420405752e9)
    assert c[0] == pytest.approx(1.420405752e9)
    assert w[0] == pytest.approx(-1.420405752e9 * 1e4 / line_regrid.C_LIGHT)
    with pytest.raises(line_regrid.RegridError, match="both"):
        line_regrid.output_grid(2, "1GHz", "5km/s")


def test_nearest_moves_a_bary_line_into_one_output_channel(tmp_path):
    ms, freq, times = make_ms(tmp_path / "in.ms")
    k = line_regrid.row_factors(ms, "BARY")
    assert np.ptp(k) * line_regrid.C_LIGHT > 100  # the track moves > 100 m/s
    # DATA codes the input channel (real) and the row (imaginary); a line,
    # fixed in BARY at f_line, sits in each row's nearest TOPO channel.
    nrow = len(times)
    f_line = freq[30] * k.mean()
    chan = np.arange(NCHAN)
    data = (chan[None, :, None] + 1j * np.arange(nrow)[:, None, None]) * np.ones(
        (1, 1, 4)
    )
    topo_line = np.abs(freq[None, :] * k[:, None] - f_line).argmin(axis=1)
    data[np.arange(nrow), topo_line, :] += 1000
    flag = np.zeros((nrow, NCHAN, 4), bool)
    flag[::7, 11, 1] = True
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data.astype(np.complex64))
        t.putcol("FLAG", flag)
    nout, start = 48, freq[8] * k.mean()
    out = tmp_path / "out.ms"
    summary = line_regrid.regrid(
        ms, out, "BARY", nout, f"{start}Hz", f"{WIDTH}Hz", chunk_rows=50,
        weights="propagated",
    )  # fmt: skip
    assert summary["columns"] == {"DATA": "DATA"}  # no CORRECTED_DATA in the input
    centres = start + WIDTH * np.arange(nout)
    got = column(out, "DATA")
    # Each output channel holds the input channel nearest in the row's frame.
    want_pick = np.abs(
        freq[None, None, :] * k[:, None, None] - centres[None, :, None]
    ).argmin(axis=2)
    assert np.array_equal(got[:, :, 0].real % 1000, want_pick)
    assert np.array_equal(
        got[:, :, 0].imag, np.repeat(np.arange(nrow)[:, None], nout, 1)
    )
    # The BARY line is in one output channel on every row.
    line_chan = np.abs(centres - f_line).argmin()
    assert (got[:, line_chan, 0].real >= 1000).all()
    assert (np.delete(got[:, :, 0].real, line_chan, axis=1) < 1000).all()
    # FLAG and WEIGHT_SPECTRUM follow the same picks, exactly (weights
    # "propagated"; "casa" is test_casa_weight_rule).
    rows = np.arange(nrow)[:, None]
    assert np.array_equal(column(out, "FLAG"), flag[rows, want_pick])
    ws = column(ms, "WEIGHT_SPECTRUM")
    assert np.array_equal(column(out, "WEIGHT_SPECTRUM"), ws[rows, want_pick])
    # The spectral window is the new grid in BARY; the rest is copied.
    with core_ms.open_table(out / "SPECTRAL_WINDOW") as s:
        assert np.array_equal(s.getcol("CHAN_FREQ")[0], centres)
        assert int(s.getcol("MEAS_FREQ_REF")[0]) == 3
        assert int(s.getcol("NUM_CHAN")[0]) == nout
        assert np.all(s.getcol("CHAN_WIDTH")[0] == WIDTH)
    for name in ("TIME", "UVW", "ANTENNA1", "ANTENNA2", "WEIGHT", "SIGMA"):
        assert np.array_equal(column(out, name), column(ms, name)), name
    with core_ms.open_table(out / "FIELD") as f:
        assert list(f.getcol("NAME")) == ["COSMOS"]
    with core_ms.open_table(out / "ANTENNA") as a:
        assert a.nrows == NANT


def test_channels_outside_the_band_are_flagged_and_zero(tmp_path):
    ms, freq, _ = make_ms(tmp_path / "in.ms", spectrum=False)
    out = tmp_path / "out.ms"
    k = line_regrid.row_factors(ms, "LSRK")
    start = freq[0] * k.max() - 3 * WIDTH  # three channels below the band
    line_regrid.regrid(ms, out, "LSRK", 70, f"{start}Hz", f"{WIDTH}Hz")
    flag, data = column(out, "FLAG"), column(out, "DATA")
    assert flag[:, :2].all() and (data[:, :2] == 0).all()
    assert flag[:, -2:].all()
    assert "WEIGHT_SPECTRUM" not in core_ms.open_table(out).colnames()
    with core_ms.open_table(out / "SPECTRAL_WINDOW") as s:
        assert int(s.getcol("MEAS_FREQ_REF")[0]) == 1


def test_linear_is_exact_on_a_signal_linear_in_frequency(tmp_path):
    ms, freq, times = make_ms(tmp_path / "in.ms")
    k = line_regrid.row_factors(ms, "BARY")
    nrow = len(times)
    # A signal linear in the BARY frequency: interpolation reproduces it.
    alpha, beta = 2.0 - 1.0j, (0.5 + 0.25j) / WIDTH
    g = freq[None, :] * k[:, None]
    data = (alpha + beta * (g - F0))[:, :, None] * np.ones((1, 1, 4))
    flag = np.zeros((nrow, NCHAN, 4), bool)
    flag[:, 20, 0] = True
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data.astype(np.complex64))
        t.putcol("FLAG", flag)
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("CORRECTED_DATA")  # a copy of DATA
    nout, start = 50, freq[5] * k.max() + 0.37 * WIDTH
    out = tmp_path / "out.ms"
    line_regrid.regrid(
        ms, out, "BARY", nout, f"{start}Hz", f"{WIDTH}Hz", interpolation="linear",
        weights="propagated",
    )  # fmt: skip
    centres = start + WIDTH * np.arange(nout)
    want = alpha + beta * (centres - F0)
    got = column(out, "DATA")[:, :, 0].astype(np.complex128)
    assert np.abs(got - want[None, :]).max() <= 1e-5 * np.abs(want).max()
    # FLAG: the OR of the two inputs around each centre.
    fs = freq[None, None, :] * k[:, None, None]
    below = (fs <= centres[None, :, None]).sum(axis=2) - 1
    touched = (below == 20) | (below + 1 == 20)
    assert np.array_equal(column(out, "FLAG")[:, :, 0], touched)
    assert not column(out, "FLAG")[:, :, 1].any()
    # Weight: the propagated variance of the two-channel combination.
    a, b, t, _ = line_fit.linear_picks(freq, k, centres)
    ws = column(ms, "WEIGHT_SPECTRUM")
    rows = np.arange(nrow)[:, None]
    var = (1 - t) ** 2 / ws[rows, a, 1] + t**2 / ws[rows, b, 1]
    assert np.allclose(column(out, "WEIGHT_SPECTRUM")[:, :, 1], 1 / var, rtol=1e-6)


@pytest.mark.parametrize("interpolation", ["nearest", "linear"])
def test_casa_weight_rule(tmp_path, interpolation):
    """The default weights are CASA 6.7 mstransform's (read with CASA
    6.7.6.14 on synthetic MSs, gate L-1 note section 4): WEIGHT_SPECTRUM
    picked or interpolated as the data, times the output width over the
    input width in the frame at the first row; SIGMA_SPECTRUM 1/sqrt(w),
    -1 at weight 0; WEIGHT and SIGMA the means over unflagged channels."""
    ms, freq, times = make_ms(tmp_path / "in.ms")
    nrow = len(times)
    rng = np.random.default_rng(11)
    flag = rng.random((nrow, NCHAN, 4)) < 0.3
    flag[:5] = True  # rows with every channel flagged
    ws = column(ms, "WEIGHT_SPECTRUM")
    ws[rng.random(ws.shape) < 0.05] = 0
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FLAG", flag)
    with wb.WriteBack(ms, stage="test") as w:
        w.write("WEIGHT_SPECTRUM", 0, ws)
        w.ensure_column("SIGMA_SPECTRUM", init=lambda s, n: np.ones((n, NCHAN, 4)))
    k = line_regrid.row_factors(ms, "BARY")
    width = 1.02 * WIDTH
    nout, start = 50, freq[5] * k.max() + 0.37 * WIDTH
    out = tmp_path / "out.ms"
    s = line_regrid.regrid(
        ms, out, "BARY", nout, f"{start}Hz", f"{width}Hz", interpolation=interpolation
    )
    assert s["weights"] == "casa"
    centres = start + width * np.arange(nout)
    rows = np.arange(nrow)[:, None]
    ratio = width / (WIDTH * k[0])
    if interpolation == "nearest":
        picks, _ = line_fit.nearest_picks(freq, np.full(NCHAN, WIDTH), k, centres)
        want = ws[rows, picks].astype(float) * ratio
    else:
        a, b, t, _ = line_fit.linear_picks(freq, k, centres)
        t = t[:, :, None]
        want = ((1 - t) * ws[rows, a] + t * ws[rows, b]) * ratio
    got = column(out, "WEIGHT_SPECTRUM")
    assert np.allclose(got, want, rtol=1e-6, atol=0)
    sigma = column(out, "SIGMA_SPECTRUM")
    assert np.allclose(sigma[got > 0], 1 / np.sqrt(got[got > 0]), rtol=1e-6)
    assert (sigma[got <= 0] == -1).all()
    oflag = column(out, "FLAG")
    keep = ~oflag
    n = keep.sum(axis=1)
    mean_w = np.where(
        n > 0, (got * keep).sum(axis=1) / np.maximum(n, 1), got.mean(axis=1)
    )
    assert np.allclose(column(out, "WEIGHT"), mean_w, rtol=1e-5)
    mean_s = np.where(
        n > 0, (sigma * keep).sum(axis=1) / np.maximum(n, 1), sigma.mean(axis=1)
    )
    assert np.allclose(column(out, "SIGMA"), mean_s, rtol=1e-5)
    with pytest.raises(line_regrid.RegridError, match="casa or propagated"):
        line_regrid.regrid(ms, tmp_path / "x.ms", "BARY", weights="other")


def test_refusals_and_the_default_grid(tmp_path):
    ms, freq, _ = make_ms(tmp_path / "in.ms", spectrum=False)
    out = tmp_path / "out.ms"
    with pytest.raises(line_regrid.RegridError, match="together"):
        line_regrid.regrid(ms, out, "BARY", nchan=10)
    with pytest.raises(line_regrid.RegridError, match="averaged first"):
        line_regrid.regrid(ms, out, "BARY", 10, "1.42GHz", f"{3 * WIDTH}Hz")
    s = line_regrid.regrid(ms, out, "BARY")
    k0 = line_regrid.row_factors(ms, "BARY")[0]
    with core_ms.open_table(out / "SPECTRAL_WINDOW") as sw:
        assert np.allclose(sw.getcol("CHAN_FREQ")[0], freq * k0, rtol=0, atol=1e-3)
    assert s["nchan_out"] == NCHAN
    with pytest.raises(line_regrid.RegridError, match="exists"):
        line_regrid.regrid(ms, out, "BARY")
    # A BARY MS is not regridded to LSRK.
    with pytest.raises(line_regrid.RegridError, match="frame code 3"):
        line_regrid.regrid(out, tmp_path / "again.ms", "LSRK")


def test_command_line(tmp_path):
    ms, _, _ = make_ms(tmp_path / "in.ms", spectrum=False)
    out = tmp_path / "out.ms"
    core_cli.dispatch(
        ["line", "regrid", str(ms), str(out), "--nchan", "10",
         "--start=-5km/s", "--width", "5.5km/s"]
    )  # fmt: skip
    with core_ms.open_table(out / "SPECTRAL_WINDOW") as sw:
        got = sw.getcol("CHAN_FREQ")[0]
    rest = 1.420405752e9
    assert got[0] == pytest.approx(rest * (1 + 5e3 / line_regrid.C_LIGHT))
    assert np.all(np.diff(got) < 0)  # velocity up, frequency down


def test_the_chain_l5_l7_l6_recovers_a_bary_line(tmp_path):
    """Pre-gate L-0 end to end: DATA = continuum model + a polynomial
    residual continuum + a line fixed in BARY; subtract the model, fit the
    residual continuum on the TOPO channels away from the line, regrid to
    BARY: the line is left, in one output channel, on every row."""
    from rang import line

    ms, freq, times = make_ms(tmp_path / "in.ms", spectrum=False)
    nrow = len(times)
    k = line_regrid.row_factors(ms, "BARY")
    f_line = freq[32] * k.mean()
    topo_line = np.abs(freq[None, :] * k[:, None] - f_line).argmin(axis=1)
    rng = np.random.default_rng(5)
    model = (rng.standard_normal((nrow, 1, 4)) + 3) * np.ones((1, NCHAN, 1))
    x = (freq - freq.mean()) / WIDTH / NCHAN
    resid = (0.2 + 0.1j) + (0.05 - 0.02j) * x[None, :, None] * np.ones((nrow, 1, 4))
    data = model + resid
    data[np.arange(nrow), topo_line, :] += 0.5
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data.astype(np.complex64))
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("MODEL_DATA", init=lambda s, n: model[s : s + n])
    line.subtract_model(ms)
    lo, hi = int(topo_line.min()) - 2, int(topo_line.max()) + 2
    line.uv_contsub(ms, exclude=f"{lo}~{hi}")
    out = tmp_path / "line.ms"
    start = freq[4] * k.max()
    line_regrid.regrid(ms, out, "BARY", 50, f"{start}Hz", f"{WIDTH}Hz")
    got = column(out, "DATA")
    centres = start + WIDTH * np.arange(50)
    chan = np.abs(centres - f_line).argmin()
    assert np.allclose(got[:, chan], 0.5, atol=1e-5)
    others = np.delete(got, chan, axis=1)
    assert np.abs(others).max() <= 1e-5


def test_casa_weight_ratio_takes_each_fields_first_row(tmp_path):
    """Gate L-1 re-run (#204): with one field selected, CASA's width ratio
    carries that field's first-row factor; rang takes each row's field's
    first row, so a field's weights do not depend on the other field."""
    ms, freq, times = make_ms(tmp_path / "in.ms")
    nrow = len(times)
    field = (np.arange(nrow) >= nrow // 2).astype(np.int32)
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcol("NAME", ["COSMOS", "CAL"])
        t.putcol("PHASE_DIR", np.array([[[RA, DEC]], [[5.15, -1.11]]]))
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("FIELD_ID", field)
    k = line_regrid.row_factors(ms, "BARY")
    assert abs(k[field == 0][0] - k[field == 1][0]) > 1e-6
    out = tmp_path / "out.ms"
    width = 1.02 * WIDTH
    start = freq[5] * k.max() + 0.37 * WIDTH
    line_regrid.regrid(ms, out, "BARY", 50, f"{start}Hz", f"{width}Hz")
    centres = start + width * np.arange(50)
    picks, _ = line_fit.nearest_picks(freq, np.full(NCHAN, WIDTH), k, centres)
    ws = column(ms, "WEIGHT_SPECTRUM")
    first = np.where(field == 0, k[0], k[nrow // 2])
    want = (
        ws[np.arange(nrow)[:, None], picks] * (width / (WIDTH * first))[:, None, None]
    )
    assert np.allclose(column(out, "WEIGHT_SPECTRUM"), want, rtol=1e-7, atol=0)


def _chain_ms(path, spectrum):
    """An MS for the chain: DATA = model + continuum + noise, some flags,
    and rows with too few unflagged channels for the fit."""
    ms, freq, times = make_ms(path, spectrum=spectrum)
    nrow = len(times)
    rng = np.random.default_rng(11)
    model = (rng.standard_normal((nrow, 1, 4)) + 3) * np.ones((1, NCHAN, 1))
    noise = rng.standard_normal((nrow, NCHAN, 4)) + 1j * rng.standard_normal(
        (nrow, NCHAN, 4)
    )
    data = model + 0.1 * noise
    flag = rng.random((nrow, NCHAN, 4)) < 0.1
    flag[3, :62] = True  # two channels left: a first-order fit needs two
    flag[5, :63] = True  # one left: flagged on every channel by the fit
    flag_row = np.zeros(nrow, bool)
    flag_row[7] = True
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("DATA", data.astype(np.complex64))
        t.putcol("FLAG", flag)
        t.putcol("FLAG_ROW", flag_row)
    with wb.WriteBack(ms, stage="test") as w:
        w.ensure_column("MODEL_DATA", init=lambda s, n: model[s : s + n])
    return ms, freq


def _main_columns(ms):
    """Every column with values (FLAG_CATEGORY has no arrays here)."""
    out = {}
    with core_ms.open_table(ms) as t:
        for c in t.colnames():
            try:
                out[c] = np.asarray(t.getcol(c))
            except OSError:
                out[c] = None
    return out


def _same_ms(a, b):
    ca, cb = _main_columns(a), _main_columns(b)
    assert sorted(ca) == sorted(cb)
    for name in ca:
        if ca[name] is None or cb[name] is None:
            assert ca[name] is cb[name], name
            continue
        assert ca[name].dtype == cb[name].dtype, name
        assert ca[name].tobytes() == cb[name].tobytes(), name
    for sub in ("SPECTRAL_WINDOW",):
        sa, sb = _main_columns(a / sub), _main_columns(b / sub)
        for name in sa:
            assert np.array_equal(sa[name], sb[name]), (sub, name)


@pytest.mark.parametrize(
    ("spectrum", "interpolation"),
    [(True, "nearest"), (True, "linear"), (False, "nearest")],
)
def test_one_pass_writes_the_steps_output_ms(tmp_path, spectrum, interpolation):
    """Issue #221: L5 and L7 done as the regrid reads each chunk give the
    output MS the steps one by one write, bit for bit, every main-table
    column (flags the fit adds and FLAG_ROW included), and leave the input
    MS as it was."""
    import shutil

    from rang import line

    src, freq = _chain_ms(tmp_path / "src.ms", spectrum)
    steps, fused = tmp_path / "steps.ms", tmp_path / "fused.ms"
    shutil.copytree(src, steps)
    shutil.copytree(src, fused)
    grid = {"nchan": 50, "start": f"{freq[4] * 1.0001}Hz", "width": f"{WIDTH}Hz"}
    fit = {"fitspw": "0~20;40~63", "order": 1}
    line.subtract_model(steps, chunk_rows=50)
    line.uv_contsub(steps, fitspw=fit["fitspw"], order=1, chunk_rows=37)
    line_regrid.regrid(
        steps, tmp_path / "a.mst", "BARY", interpolation=interpolation, **grid
    )
    before = _main_columns(fused)
    prepare, done = line.one_pass(fused, subtract=True, uvlin=fit)
    assert done["subtract_model"]["one_pass"] and done["uvlin"]["one_pass"]
    line_regrid.regrid(
        fused,
        tmp_path / "b.mst",
        "BARY",
        interpolation=interpolation,
        chunk_rows=29,
        prepare=prepare,
        **grid,
    )
    _same_ms(tmp_path / "a.mst", tmp_path / "b.mst")
    after = _main_columns(fused)
    assert sorted(after) == sorted(before)
    for c in before:
        same = before[c] is None or after[c].tobytes() == before[c].tobytes()
        assert same and (after[c] is None) == (before[c] is None), c
    assert "CORRECTED_DATA" not in after


def test_one_pass_skips_recorded_steps_and_refuses(tmp_path):
    from rang import line

    src, freq = _chain_ms(tmp_path / "src.ms", True)
    grid = {"nchan": 50, "start": f"{freq[4] * 1.0001}Hz", "width": f"{WIDTH}Hz"}
    line.subtract_model(src)
    import shutil

    steps = tmp_path / "steps.ms"
    shutil.copytree(src, steps)
    line.uv_contsub(steps, order=0)
    line_regrid.regrid(steps, tmp_path / "a.mst", "BARY", **grid)
    prepare, done = line.one_pass(src, subtract=True, uvlin={"order": 0})
    assert done["subtract_model"] == {"skipped": "already subtracted"}
    assert done["uvlin"]["one_pass"]
    line_regrid.regrid(src, tmp_path / "b.mst", "BARY", prepare=prepare, **grid)
    _same_ms(tmp_path / "a.mst", tmp_path / "b.mst")
    # Both recorded: the regrid reads CORRECTED_DATA as it is.
    prepare, done = line.one_pass(steps, subtract=True, uvlin={"order": 0})
    assert done["uvlin"] == {"skipped": "already subtracted"}
    line_regrid.regrid(steps, tmp_path / "c.mst", "BARY", prepare=prepare, **grid)
    _same_ms(tmp_path / "a.mst", tmp_path / "c.mst")
    # No model column; a fit with too few channels; datacolumn all.
    bare, _, _ = make_ms(tmp_path / "bare.ms")
    with pytest.raises(line.LineError, match="no MODEL_DATA"):
        line.one_pass(bare)
    with pytest.raises(line.LineError, match="at least 3"):
        line.one_pass(bare, subtract=False, uvlin={"fitspw": "0~1", "order": 2})
    prepare, _ = line.one_pass(bare, subtract=False, uvlin=None)
    with pytest.raises(line_regrid.RegridError, match="one data column"):
        line_regrid.regrid(
            bare, tmp_path / "d.mst", "BARY", datacolumn="all", prepare=prepare
        )
