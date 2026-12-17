# SPDX-License-Identifier: GPL-3.0-or-later
"""Issue #581: `fluxscale` treats unflagged non-finite amplitudes as missing
without panicking in `casa_median`, and returns a clear `ValueError` when
fewer than `order + 1` windows have positive `fderr`."""

import numpy as np
import pytest
from rang import cal_fluxscale
from test_cal_fluxscale import amplitudes, make_table


@pytest.mark.parametrize("gainthreshold", [-1.0, 0.15])
def test_unflagged_nonfinite_cparam_is_treated_as_missing_without_panic(gainthreshold):
    rng = np.random.default_rng(581)
    nant = 6
    base = {w: amplitudes(rng, 4, nant) for w in (0, 1)}
    amps = {
        0: base,
        1: {w: base[w] * np.sqrt([4.0, 3.0][w]) for w in (0, 1)},
    }
    flags_ref = {
        (0, 0): np.zeros((4, nant, 2), bool),
        (1, 0): np.zeros((4, nant, 2), bool),
    }
    flags_ref[(0, 0)][0, 1, 0] = True
    flags_ref[(1, 0)][1, 2, 1] = True
    clean_table = make_table(amps, flags=flags_ref)
    _, want = cal_fluxscale.fluxscale(
        clean_table, reference="PRIMARY", gainthreshold=gainthreshold
    )

    nan_table = make_table(amps)
    field = nan_table.column("FIELD_ID")
    spw = nan_table.column("SPECTRAL_WINDOW_ID")
    ant = nan_table.column("ANTENNA1")
    r0 = int(np.flatnonzero((field == 0) & (spw == 0) & (ant == 1))[0])
    r1 = int(np.flatnonzero((field == 1) & (spw == 0) & (ant == 2))[1])
    c0 = np.array(nan_table.main["CPARAM"][r0], copy=True)
    c0[0, 0] = np.complex64(complex(np.nan, 1.0))
    nan_table.main["CPARAM"][r0] = c0
    c1 = np.array(nan_table.main["CPARAM"][r1], copy=True)
    c1[0, 1] = np.complex64(complex(np.inf, 0.0))
    nan_table.main["CPARAM"][r1] = c1

    _, got = cal_fluxscale.fluxscale(
        nan_table, reference="PRIMARY", gainthreshold=gainthreshold
    )
    for w in ("0", "1"):
        assert got["1"][w]["fluxd"][0] == pytest.approx(
            want["1"][w]["fluxd"][0], rel=1e-12
        )
        assert got["1"][w]["numSol"][0] == want["1"][w]["numSol"][0]
    assert got["1"]["fitFluxd"] == pytest.approx(want["1"]["fitFluxd"], rel=1e-12)


def test_underdetermined_spectral_fit_raises_clear_value_error():
    rng = np.random.default_rng(582)
    nant = 4
    base = {w: amplitudes(rng, 2, nant) for w in (0, 1)}
    amps = {
        0: base,
        1: {w: base[w] * np.sqrt([4.0, 3.0][w]) for w in (0, 1)},
    }
    # Flag all but 1 antenna-hand in spw 1 on SECONDARY -> nPA = 1 -> fderr = 0.0,
    # leaving 1 positive-error window for fitorder = 1 (needs 2).
    fl_spw1 = np.ones((2, nant, 2), bool)
    fl_spw1[:, 0, 0] = False
    table = make_table(amps, flags={(1, 1): fl_spw1})

    with pytest.raises(ValueError, match="positive-error.*GenericL2Fit"):
        cal_fluxscale.fluxscale(table, reference="PRIMARY", fitorder=1)

    # Note: nValid == 2 with fitorder > 1 stays order 0 (CASA SolvableVisCal.cc:7969-7983),
    # which needs only 1 positive-error window and still succeeds here.
    _, rec = cal_fluxscale.fluxscale(table, reference="PRIMARY", fitorder=2)
    assert rec["rang"]["fit_order"][1] == 0

    # Three valid windows with fitorder = 3 (needs 4 positive-error windows) also
    # raises the clear positive-error message.
    base3 = {w: amplitudes(rng, 2, nant) for w in (0, 1, 2)}
    amps3 = {0: base3, 1: {w: base3[w] * (1.5 + 0.2 * w) for w in (0, 1, 2)}}
    table3 = make_table(amps3, freqs=(1.0e9, 1.2e9, 1.4e9))
    with pytest.raises(ValueError, match="positive-error.*GenericL2Fit"):
        cal_fluxscale.fluxscale(table3, reference="PRIMARY", fitorder=3)
