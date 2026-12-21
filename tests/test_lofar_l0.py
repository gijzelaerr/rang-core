# SPDX-License-Identifier: MIT
"""Gate L0 (research/lofar-l0.md): `snel.lofar` maps DDECal's solint and
nchan onto snelkat's G kernel and solves `diagonal`, `diagonalphase` and
`scalarphase` on noise-free simulated visibilities to the true gains (up to
the phase gauge); the H5parm it writes reads back."""

import numpy as np
import pytest
from snel import lofar
from snel.formats import h5parm


def simulated(scalar=False, nant=7, nslot=4, nchan=6, seed=11):
    rng = np.random.default_rng(seed)
    a1, a2 = np.triu_indices(nant)  # autocorrelations included, as in LOFAR MSs
    nbl = a1.size
    time = np.repeat(np.arange(nslot) * 1.0 + 100.0, nbl)
    a1, a2 = np.tile(a1, nslot), np.tile(a2, nslot)
    nrow = time.size
    # gains per (time slot pair, freq bin of 3 channels, antenna, hand)
    amp = 1 + 0.1 * rng.standard_normal((nslot // 2, nchan // 3, nant, 2))
    ph = rng.uniform(-np.pi, np.pi, amp.shape)
    if scalar:
        amp[:] = 1.0
        ph[..., 1] = ph[..., 0]
    g = amp * np.exp(1j * ph)
    model = np.zeros((nrow, nchan, 4), np.complex64)
    model[..., 0] = model[..., 3] = 5.0 + rng.standard_normal((nrow, nchan)) * 0.5
    tb = (np.searchsorted(np.unique(time), time) // 2)[:, None]
    fb = (np.arange(nchan) // 3)[None, :]
    data = np.zeros_like(model)
    for h, c in ((0, 0), (1, 3)):
        gp = g[tb, fb, a1[:, None], h]
        gq = g[tb, fb, a2[:, None], h]
        data[..., c] = gp * model[..., c] * np.conj(gq)
    cols = {
        "data": data,
        "model": model,
        "weight": np.ones(data.shape, np.float32),
        "flag": np.zeros(data.shape, bool),
        "flag_row": np.zeros(nrow, bool),
        "antenna1": a1.astype(np.int32),
        "antenna2": a2.astype(np.int32),
        "time": time,
        "antennas": [f"CS{i:03d}HBA0" for i in range(nant)],
        "positions": np.zeros((nant, 3)),
        "chan_freq": 120e6 + 12207.03125 * np.arange(nchan),
    }
    return cols, g


def gauge_free(a, b):
    """Max phase difference after aligning one phase per cell and hand, and
    max amplitude difference."""
    r = a / b
    phi = np.angle(r.sum(axis=2, keepdims=True))
    return np.abs(np.angle(r * np.exp(-1j * phi))).max(), np.abs(np.abs(r) - 1).max()


def test_bins_and_axes():
    time = np.repeat([1.0, 2.0, 3.0], 2)
    tb, fb, slots = lofar.ddecal_bins(time, 5, 2, 2)
    assert tb.tolist() == [0, 0, 0, 0, 1, 1]
    assert fb.tolist() == [0, 0, 1, 1, 2]
    times, freqs = lofar.axes(slots, np.arange(5.0), 2, 2)
    assert times.tolist() == [1.5, 3.0] and freqs.tolist() == [0.5, 2.5, 4.0]
    assert lofar.ddecal_bins(time, 5, 1, 0)[1].tolist() == [0] * 5


@pytest.mark.parametrize("mode", ["diagonal", "diagonalphase", "scalarphase"])
def test_recovers_gains(mode, tmp_path):
    cols, g = simulated(scalar=mode != "diagonal")
    sol = lofar.solve(
        cols, mode, solint=2, nchan=3, max_iterations=500, stop_criterion=1e-9,
        stop_fraction=1.0,
    )  # fmt: skip
    assert sol.gains.shape == g.shape and not sol.flags.any()
    dph, damp = gauge_free(sol.gains, g)
    assert dph < 1e-4
    if mode == "diagonal":
        assert damp < 1e-4
    else:
        assert np.allclose(np.abs(sol.gains), 1, atol=1e-5)
    if mode == "scalarphase":
        assert np.allclose(sol.gains[..., 0], sol.gains[..., 1], atol=1e-5)
    path = tmp_path / "s.h5"
    lofar.write_h5parm(path, sol)
    back = h5parm.diagonal_gains(h5parm.read(path)["sol000"])[:, :, :, 0]
    assert np.allclose(back, sol.gains, atol=1e-6)


def test_refuses_unknown_mode():
    cols, _ = simulated()
    with pytest.raises(ValueError, match="DDECal mode"):
        lofar.solve(cols, "tec")


def coordinate_descent(x, p, q, g, nant, sweeps=3000):
    """The weighted least-squares unit-gain phases for the statistic X per
    baseline: maximise sum Re(conj(X) g_p conj(g_q)), one station at a time."""
    g = g.copy()
    for _ in range(sweeps):
        for k in range(nant):
            z = (x[p == k] * g[q[p == k]]).sum() + (
                np.conj(x[q == k]) * g[p[q == k]]
            ).sum()
            g[k] = z / abs(z)
    return g


@pytest.mark.parametrize("mode", ["diagonalphase", "scalarphase"])
def test_phase_modes_are_least_squares(mode):
    """With noise, the phase-only modes reach DDECal's least-squares minimum
    (not QuartiCal's amplitude-normalised one) through `phase_statistic`."""
    nant = 9
    cols, _ = simulated(scalar=True, nant=nant, nslot=2, nchan=3, seed=3)
    rng = np.random.default_rng(1)
    noise = rng.standard_normal(cols["data"].shape[:2] + (2,)) @ np.array([5.0, 5.0j])
    for k in (0, 3):
        cols["data"][..., k] += noise.astype(np.complex64)
    sol = lofar.solve(
        cols, mode, solint=2, nchan=3, max_iterations=500, stop_criterion=1e-9,
        stop_fraction=1.0,
    )  # fmt: skip
    a1, a2 = cols["antenna1"], cols["antenna2"]
    cross = a1 != a2
    hands = [0, 3] if mode == "diagonalphase" else [[0, 3]]
    for h, c in enumerate(hands):
        x = (cols["data"][cross][..., c] * np.conj(cols["model"][cross][..., c])).sum(
            axis=1
        )
        x = x.sum(axis=-1) if np.ndim(c) else x
        g = sol.gains[0, 0, :, h]
        best = coordinate_descent(x, a1[cross], a2[cross], g, nant)
        r = g / best
        r *= np.exp(-1j * np.angle(r.sum()))
        assert np.degrees(np.abs(np.angle(r))).max() < 1e-4
    raw = lofar.solve(cols, mode, solint=2, nchan=3, ls_phase=False, max_iterations=500)
    r = raw.gains[0, 0, :, len(hands) - 1] / best
    r *= np.exp(-1j * np.angle(r.sum()))
    assert np.degrees(np.abs(np.angle(r))).max() > 0.05  # QuartiCal's objective differs
