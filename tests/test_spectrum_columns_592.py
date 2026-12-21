# SPDX-License-Identifier: MIT
"""Issue #592: gaincal, delay, bandpass, polcal and selfcal read an absent or
unwritten WEIGHT_SPECTRUM / SIGMA_SPECTRUM as WEIGHT / SIGMA (CASA 6.7.6.14,
probed for #585) and refuse a partly written one."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest
from snel import cal_bandpass, cal_delay, cal_gain, core_ms_write, core_writeback
from snel.formats import caltable

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "w1_for_592", ROOT / "examples" / "w1_writeback.py"
)
w1 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(w1)

pytestmark = pytest.mark.skipif(
    not core_ms_write.has_creator(), reason="extension built without the table writer"
)

NANT, NTIME, NCHAN = 5, 4, 8


def _ms(path, spectra):
    """A 1-field MS; `spectra` None (no spectrum columns), 'unwritten' or
    'partial' (WEIGHT_SPECTRUM written on half the rows)."""
    a1, a2 = np.triu_indices(NANT, 1)
    nbl = len(a1)
    nrow = nbl * NTIME
    ms = w1.make_ms(path, nrow, NCHAN, ncorr=4, flag="tiled", nant=NANT)
    with core_ms_write.open_table(ms / "ANTENNA", readonly=False) as t:
        t.addrows(NANT)
        t.putcol("NAME", [f"m{a:03d}" for a in range(NANT)])
    with core_ms_write.open_table(ms / "FIELD", readonly=False) as t:
        t.addrows(1)
        t.putcol("NAME", ["CAL"])
        t.putcol("PHASE_DIR", np.zeros((1, 1, 2), np.float64))
    rng = np.random.default_rng(592)
    g = (1 + 0.1 * rng.normal(size=(NANT, 2))) * np.exp(1j * rng.normal(size=(NANT, 2)))
    a1r, a2r = np.tile(a1, NTIME), np.tile(a2, NTIME)
    data = np.zeros((nrow, NCHAN, 4), np.complex64)
    data[..., 0] = (g[a1r, 0] * np.conj(g[a2r, 0]))[:, None]
    data[..., 3] = (g[a1r, 1] * np.conj(g[a2r, 1]))[:, None]
    data += 0.01 * (rng.normal(size=data.shape) + 1j * rng.normal(size=data.shape))
    with core_ms_write.open_table(ms, readonly=False) as t:
        t.putcol("ANTENNA1", a1r.astype(np.int32))
        t.putcol("ANTENNA2", a2r.astype(np.int32))
        t.putcol("TIME", np.repeat(5.0e9 + 8.0 * np.arange(NTIME), nbl))
        t.putcol("FIELD_ID", np.zeros(nrow, np.int32))
        t.putcol("DATA", data)
        t.putcol("FLAG", np.zeros((nrow, NCHAN, 4), bool))
        t.putcol("WEIGHT", np.full((nrow, 4), 2.0, np.float32))
        t.putcol("SIGMA", np.full((nrow, 4), 0.5, np.float32))
        if spectra:
            for col in ("WEIGHT_SPECTRUM", "SIGMA_SPECTRUM"):
                t.addcols(
                    core_ms_write.makearrcoldesc(col, 0.0, ndim=2, valuetype="float")
                )
        if spectra == "partial":
            for r in range(nrow // 2):
                t.putcell("WEIGHT_SPECTRUM", r, np.ones((NCHAN, 4), np.float32))
                t.putcell("SIGMA_SPECTRUM", r, np.ones((NCHAN, 4), np.float32))
    return ms


def _model(ms):
    with core_ms_write.open_table(ms) as t:
        nrow = t.nrows() if callable(t.nrows) else t.nrows
    m = np.zeros((nrow, NCHAN, 4), np.complex64)
    m[..., 0] = m[..., 3] = 1.0
    return m


def test_solve_column_rule(tmp_path):
    plain = _ms(tmp_path / "plain.ms", None)
    unwritten = _ms(tmp_path / "unwritten.ms", "unwritten")
    partial = _ms(tmp_path / "partial.ms", "partial")
    for ms in (plain, unwritten):
        assert core_writeback.solve_column(ms, "WEIGHT_SPECTRUM") == "WEIGHT"
        assert core_writeback.solve_column(ms, "SIGMA_SPECTRUM") == "SIGMA"
    assert core_writeback.solve_column(partial, None) is None
    assert core_writeback.solve_column(partial, "WEIGHT") == "WEIGHT"
    with pytest.raises(core_writeback.UnsupportedLayout, match="WEIGHT_SPECTRUM"):
        core_writeback.solve_column(partial, "WEIGHT_SPECTRUM")


def _gtable(ms, tmp_path):
    sub = caltable.subtables_from_ms(ms, single_channel=True)
    gains = np.full((1, NANT, 1, 2), 1.0 + 0j, np.complex64)
    tab = caltable.from_gains(
        "G", np.array([5.0e9]), list(range(NANT)), gains, subtables=sub,
        field_id=0, refant=0,
    )  # fmt: skip
    path = tmp_path / f"{ms.name}.G"
    caltable.write(tab, path)
    return path


@pytest.mark.parametrize("pre", [False, True])
@pytest.mark.parametrize(
    "solve",
    [
        lambda ms, **k: cal_gain.gaincal(ms, calmode="ap", **k)[1].gains,
        lambda ms, **k: cal_delay.gaincal(ms, **k)[1].delays,
        lambda ms, **k: cal_bandpass.bandpass(ms, **k)[1].gains,
    ],
    ids=["G", "K", "B"],
)
def test_unwritten_spectrum_equals_no_spectrum(tmp_path, solve, pre):
    plain = _ms(tmp_path / "plain.ms", None)
    unwritten = _ms(tmp_path / "unwritten.ms", "unwritten")
    partial = _ms(tmp_path / "partial.ms", "partial")
    got = []
    for ms in (plain, unwritten):
        kw = {"model": _model(ms)}
        if pre:
            kw["gaintable"] = [_gtable(ms, tmp_path)]
        got.append(np.asarray(solve(ms, **kw)))
    assert np.array_equal(got[0], got[1], equal_nan=True)
    kw = {"model": _model(partial)}
    if pre:
        kw["gaintable"] = [_gtable(partial, tmp_path)]
    with pytest.raises(core_writeback.UnsupportedLayout):
        solve(partial, **kw)
