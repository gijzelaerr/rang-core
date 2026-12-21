# SPDX-License-Identifier: MIT
"""LOFAR specifics behind the telescope boundary (gate L0, research/lofar-l0.md).

The sibling of `snel.meerkat`: LOFAR's tables and DP3 DDECal's parameter
semantics, mapped onto snelkat's existing direction-independent gain solve
(`snel.cal_gain.solve`, QuartiCal's kernel without CASA's rules). Nothing here
changes the core; the module reads a plain Measurement Set (one window, as DP3
writes after concatenating subbands and decompressing Dysco) with snelkat's own
reader and solves DDECal's `diagonal`, `diagonalphase` and `scalarphase` modes
with DDECal's `solint` (timeslots) and `nchan` (channels per solution).

Not here (V7, research/v7-lofar-scope.md): TEC, rotation, the station beam,
Dysco or multi-subband input, demixing, DDECal's smoothness constraint.
"""

from dataclasses import dataclass, field

import numpy as np

from . import cal_gain, core_ms
from .formats import h5parm

# LINC v5.2.1 `steps/ddecal.cwl` defaults (research/lofar-l0.md section 2).
LINC_DDECAL = {
    "solint": 1,
    "nchan": 1,
    "maxiter": 50,
    "stepsize": 0.2,
    "tolerance": 1e-3,
    "uvlambdamin": 300.0,
    "propagatesolutions": True,
    "smoothnessconstraint": 0.0,
}
# DDECal mode -> (snelkat calmode, scalar across hands)
MODES = {
    "diagonal": ("ap", False),
    "diagonalphase": ("p", False),
    "phaseonly": ("p", False),
    "scalarphase": ("p", True),
}


def is_lofar(ms):
    """True when the Measurement Set's OBSERVATION.TELESCOPE_NAME is LOFAR."""
    with core_ms.open_table(f"{ms}/OBSERVATION") as t:
        names = t.getcol("TELESCOPE_NAME")
    return len(names) > 0 and str(names[0]).upper().startswith("LOFAR")


def read(ms, data="DATA", model="MODEL_DATA", weight="WEIGHT_SPECTRUM"):
    """The columns a DI solve needs, read with snelkat's reader: a dict of
    arrays (rows, channels, 4 correlations for the visibility columns)."""
    out = {}
    with core_ms.open_table(ms) as t:
        for key, col in (
            ("data", data),
            ("model", model),
            ("weight", weight),
            ("flag", "FLAG"),
            ("flag_row", "FLAG_ROW"),
            ("antenna1", "ANTENNA1"),
            ("antenna2", "ANTENNA2"),
            ("time", "TIME"),
            ("uvw", "UVW"),
        ):
            out[key] = t.getcol(col)
    with core_ms.open_table(f"{ms}/ANTENNA") as t:
        out["antennas"] = [str(n) for n in t.getcol("NAME")]
        out["positions"] = t.getcol("POSITION")
    with core_ms.open_table(f"{ms}/SPECTRAL_WINDOW") as t:
        if t.nrows != 1:
            raise ValueError(f"{ms}: {t.nrows} spectral windows; L0 takes one")
        out["chan_freq"] = t.getcol("CHAN_FREQ")[0]
    with core_ms.open_table(f"{ms}/POLARIZATION") as t:
        corr = [int(c) for c in t.getcol("CORR_TYPE")[0]]
    if corr != [9, 10, 11, 12]:
        raise ValueError(
            f"{ms}: correlations {corr}, LOFAR's linear XX XY YX YY expected"
        )
    return out


def ddecal_bins(time, nchan, solint, chan_per_sol):
    """DDECal's solution grid: `solint` timeslots per interval, `nchan`
    channels per frequency bin. Returns (time_bin per row, freq_bin per
    channel, unique timeslots)."""
    slots = np.unique(time)
    slot = np.searchsorted(slots, time)
    time_bin = slot // int(solint)
    chan_per_sol = int(chan_per_sol) or nchan
    freq_bin = np.arange(nchan) // chan_per_sol
    return time_bin, freq_bin, slots


def axes(slots, chan_freq, solint, chan_per_sol):
    """Solution times (mean of each interval's timeslots) and frequencies
    (mean of each bin's channels), as DDECal writes them."""
    n = len(slots)
    times = np.array([slots[i : i + solint].mean() for i in range(0, n, solint)])
    nchan = len(chan_freq)
    chan_per_sol = int(chan_per_sol) or nchan
    freqs = np.array(
        [chan_freq[i : i + chan_per_sol].mean() for i in range(0, nchan, chan_per_sol)]
    )
    return times, freqs


def stack_hands(data, model, weight, flag, flag_row, antenna1, antenna2, time_bin):
    """One phase per station from both hands: XX and YY cells become rows
    of one problem, written into both parallel slots (off-diagonals zero
    with zero weight, flagged as the stacked hand), so the per-hand phase
    kernel solves the same problem twice."""
    rows = []
    for hand in (0, 3):
        d = np.zeros_like(data)
        m = np.zeros_like(model)
        w = np.zeros_like(weight)
        f = np.repeat(flag[..., hand : hand + 1], flag.shape[-1], axis=-1)
        for slot in (0, 3):
            d[..., slot] = data[..., hand]
            m[..., slot] = model[..., hand]
            w[..., slot] = weight[..., hand]
        rows.append((d, m, w, f))
    cat = lambda i: np.concatenate([r[i] for r in rows])
    twice = lambda x: np.concatenate([x, x])
    return (
        cat(0), cat(1), cat(2), cat(3),
        twice(flag_row), twice(antenna1), twice(antenna2), twice(time_bin),
    )  # fmt: skip


def normalised(weight, flag):
    """Weights divided by the median unflagged positive weight. The minimum
    is unchanged (the cost scales by one constant), but LOFAR's raw weights
    (about 2e-12 in the LINC CI HBA set) fall below the kernel's absolute
    limits (QuartiCal's `det(J^H J) < 1e-6` gives a zero update), so the
    solve would stop at unit gains (research/lofar-l0.md section 8)."""
    weight = np.asarray(weight, np.float32)
    good = weight[~np.broadcast_to(flag, weight.shape) & (weight > 0)]
    scale = np.median(good) if good.size else 1.0
    return weight / np.float32(scale)


def phase_statistic(data, model, weight, flag, freq_bin):
    """Phase-only inputs on which snelkat's phase kernel minimises DDECal's
    weighted least-squares cost (post hoc, research/lofar-l0.md section 8).

    For unit-amplitude gains, sum w abs(V - g_p M conj(g_q))^2 depends on
    the data only through X = sum_chan w V conj(M) per row, hand and
    frequency bin: it is a constant minus 2 Re(conj(X) g_p conj(g_q)).
    QuartiCal's phase kernel scales each visibility to the model's
    amplitude and normalises the residual by abs(J)^2, so on one
    visibility per row and bin with data X/abs(X), model 1 and weight
    abs(X) its cost is sum abs(X) (2 - 2 Re(exp(-i arg X) g_p conj(g_q))),
    the same function of the gains. Returns (data, model, weight, flag) of
    shape (rows, frequency bins, 4)."""
    nbin = int(np.max(freq_bin)) + 1
    good = ~np.broadcast_to(flag, data.shape) & np.isfinite(data) & np.isfinite(model)
    w = np.where(good, weight, 0.0)
    prod = np.where(good, w * np.nan_to_num(data) * np.conj(np.nan_to_num(model)), 0)
    x = np.zeros((data.shape[0], nbin, 4), np.complex128)
    for b in range(nbin):
        x[:, b] = prod[:, freq_bin == b].sum(axis=1)
    x[..., 1:3] = 0
    mag = np.abs(x)
    bad = mag == 0
    d = np.where(bad, 0, x / np.where(bad, 1, mag)).astype(np.complex64)
    m = np.zeros_like(d)
    m[..., 0] = m[..., 3] = 1
    pos = mag[..., [0, 3]][~bad[..., [0, 3]]]
    wn = (mag / (np.median(pos) if pos.size else 1.0)).astype(np.float32)
    f = np.zeros(d.shape, bool)
    f[..., 0], f[..., 3] = bad[..., 0], bad[..., 3]
    f[..., 1] = f[..., 2] = bad[..., 0] | bad[..., 3]
    return d, m, wn, f


@dataclass
class Solution:
    """DDECal-shaped gains (time, freq, antenna, hand) and their flags."""

    mode: str
    gains: np.ndarray
    flags: np.ndarray
    times: np.ndarray
    freqs: np.ndarray
    antennas: list
    iterations: int
    converged_fraction: float
    settings: dict = field(default_factory=dict)


def solve(
    cols,
    mode,
    solint=1,
    nchan=1,
    max_iterations=50,
    stop_criterion=1e-7,
    stop_fraction=0.99,
    ls_phase=True,
):
    """DDECal `mode` with its `solint` and `nchan` through snelkat's G kernel
    (`cal_gain.solve`, `casa_rules=False`). Weights are the weight column,
    zero where flagged; autocorrelations are not used. A 300-lambda cut is
    expected in FLAG already (research/lofar-l0.md section 3). With
    `ls_phase` (default) the phase-only modes get DDECal's least-squares
    objective through `phase_statistic`; False feeds the visibilities to
    the phase kernel as they are (QuartiCal's objective)."""
    if mode not in MODES:
        raise ValueError(f"DDECal mode {mode!r}: L0 maps {sorted(MODES)}")
    calmode, scalar = MODES[mode]
    nch = cols["data"].shape[1]
    time_bin, freq_bin, slots = ddecal_bins(cols["time"], nch, solint, nchan)
    args = (
        cols["data"], cols["model"], normalised(cols["weight"], cols["flag"]), cols["flag"],
        cols["flag_row"], cols["antenna1"], cols["antenna2"], time_bin,
    )  # fmt: skip
    if calmode == "p" and ls_phase:
        d, m, w, f = phase_statistic(*args[:4], freq_bin)
        args = (d, m, w, f, *args[4:])
        freq_bin = np.arange(d.shape[1])
    if scalar:
        args = stack_hands(*args)
    nant = len(cols["antennas"])
    sol = cal_gain.solve(
        *args,
        nant=nant,
        freq_bin=freq_bin,
        calmode=calmode,
        refant=0,
        casa_rules=False,
        max_iterations=max_iterations,
        stop_criterion=stop_criterion,
        stop_fraction=stop_fraction,
    )
    times, freqs = axes(slots, cols["chan_freq"], int(solint), nchan)
    return Solution(
        mode=mode,
        gains=sol.gains,
        flags=sol.flags,
        times=times,
        freqs=freqs,
        antennas=list(cols["antennas"]),
        iterations=sol.iterations,
        converged_fraction=sol.converged_fraction,
        settings={
            "solint": int(solint),
            "nchan": int(nchan),
            "ls_phase": bool(ls_phase) and calmode == "p",
            **sol.settings,
        },
    )


def write_h5parm(path, sol, positions=None):
    """`sol` as an H5parm solset `sol000` with amplitude000 and phase000
    (pol XX, YY; phase-only modes write unit amplitudes)."""
    g = sol.gains[:, :, :, None, :]
    w = (~sol.flags[:, :, :, None, :]).astype(float)
    ss = h5parm.diagonal_solset(
        np.where(w > 0, g, 1.0), sol.times, sol.freqs, sol.antennas,
        positions=positions, weights=w,
    )  # fmt: skip
    h5parm.write(path, {"sol000": ss})
