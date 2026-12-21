# SPDX-License-Identifier: GPL-3.0-or-later
# Follows CASA's C++ source in part (Copyright (C) Associated
# Universities, Inc. Washington DC, USA; (L)GPL version 2 or later):
# notices in THIRD-PARTY-NOTICES.txt.
"""The bandpass B: a diagonal complex gain per channel, with CASA's
`bandpass(bandtype='B')` rules (task C2c, research/c2c-bandpass.md part 2;
C1 step 5, research/c1-calibration-chain.md).

Layers, each usable alone:

- `solve(...)`: one term on arrays. The kernel is `core/src/cal/diag.rs`'s
  `diag_complex` with one frequency bin per channel (QuartiCal 0.2.7's
  `diag_complex` with `freq_interval=1`), through `snel.cal_gain.solve`.
  With `casa_rules=True` CASA's rules wrap it per channel, in CASA's order
  (`Calibrater::genericGatherAndSolve`, `BJones::globalPostSolveTinker`):
  `minblperant` per interval and channel, the solve, `minsnr` per channel,
  the reference antenna (flex or strict) over the channels, then
  `fillgaps` (`core/src/cal/bandpass.rs`, CASA's `fillChanGapArray` in
  float32), which fills and unflags short runs of flagged channels.
- `bandpass(...)`: the Measurement Set route, as CASA's `bandpass`: field,
  `solint` and `combine` (CASA's default `'scan'`) through
  `snel.cal_gain.solint_bins`, `uvrange`, earlier tables pre-applied through
  `snel.cal_gain._pre_apply(..., solved='B')` (B is CASA's lowest type, so
  every table corrupts the model), SIGMA weights when tables are
  pre-applied; returns a `formats.caltable.CalTable` (`B Jones`, the full
  window).

Not here: `solnorm` (CARACal passes False), `smodel`, BPOLY, several
windows or fields in one call, and CASA's time-averaging estimator (snelkat
solves the least-squares problem on the cells, as QuartiCal does).
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import cal_gain, core_ms, core_writeback
from .formats import caltable


@dataclass
class BandpassSolution:
    """One solved B over (interval, channel, antenna, hand): `gains`
    complex64 as written, `flags`, `snr`, `err`, and `filled` (the solutions
    `fillgaps` interpolated and unflagged)."""

    gains: np.ndarray
    flags: np.ndarray
    snr: np.ndarray
    err: np.ndarray
    filled: np.ndarray
    iterations: int
    converged_fraction: float
    refant_used: np.ndarray
    used_alternate_refant: bool
    kernel_flags: np.ndarray
    settings: dict = field(default_factory=dict)


def fill_gaps(gains, flags, maxgap):
    """CASA's `fillgaps` on `(ntime, nchan, nant, 2)` solutions and flags:
    returns new complex64 gains and flags. Rows (time, antenna) without an
    unflagged solution are left alone."""
    # Issue #105: named shape errors instead of numpy's transpose error or
    # the kernel's.
    shape, fshape = np.shape(gains), np.shape(flags)
    if len(shape) != 4:
        raise ValueError(
            f"bandpass fillgaps: gains must be (time, channel, antenna, hand), "
            f"not shape {shape}"
        )
    if fshape != shape:
        raise ValueError(
            f"bandpass fillgaps: flags have shape {fshape}, the gains {shape}"
        )
    if isinstance(maxgap, bool) or int(maxgap) != maxgap or maxgap < 0:
        raise ValueError(
            f"fillgaps must be a whole number of channels >= 0, not {maxgap!r}"
        )
    g = np.ascontiguousarray(np.asarray(gains, np.complex64).transpose(0, 2, 1, 3))
    f = np.ascontiguousarray(np.asarray(flags, bool).transpose(0, 2, 1, 3)).astype(
        np.uint8
    )
    ntime, nant, nchan, npar = g.shape
    if maxgap > 0:
        from snel import core

        core.extension().cal_bandpass_fill_gaps(
            ntime * nant, nchan, npar, int(maxgap), g.view(np.float32).reshape(-1),
            f.reshape(-1),
        )  # fmt: skip
    return g.transpose(0, 2, 1, 3).copy(), f.transpose(0, 2, 1, 3).astype(bool)


def filled_channels(table, filled=None):
    """Issue #92: the channels (bool, per channel) where a solve that
    pre-applies B `table` sees B interpolated, not solved: a flagged
    solution of a (slot, antenna, receptor) that has an unflagged one in
    some channel (`snel.cal_apply` bridges it in frequency, nearest beyond
    the end channels, as CASA's applycal), or one `fillgaps` filled
    (`filled`: `BandpassSolution.filled` reduced to channels, or None). A
    receptor flagged in every channel is not interpolated (the apply flags
    its data); any antenna counts."""
    flags = np.asarray(table.flags, bool)
    live = ~flags.all(axis=1, keepdims=True)
    mask = (flags & live).any(axis=(0, 2))
    if filled is not None:
        mask = mask | np.asarray(filled, bool)
    return mask


def solve(
    data,
    model,
    weights,
    flag,
    flag_row,
    antenna1,
    antenna2,
    time_bin,
    *,
    nant,
    refant=0,
    refantmode="flex",
    minsnr=3.0,
    minblperant=4,
    fillgaps=0,
    positions=None,
    casa_rules=True,
    max_iterations=50,
    stop_criterion=1e-7,
    stop_fraction=0.99,
):
    """Solve B on arrays (rows, chans, 4 correlations): one complex gain per
    interval, channel, antenna and hand. Arguments as
    `snel.cal_gain.solve`; `fillgaps` is CASA's (0: off), applied only with
    `casa_rules`."""
    nchan = np.asarray(data).shape[1]
    sol = cal_gain.solve(
        data, model, weights, flag, flag_row, antenna1, antenna2, time_bin,
        nant=nant, freq_bin=np.arange(nchan), calmode="ap", refant=refant,
        refantmode=refantmode, minsnr=minsnr, minblperant=minblperant,
        positions=positions, casa_rules=casa_rules, max_iterations=max_iterations,
        stop_criterion=stop_criterion, stop_fraction=stop_fraction,
    )  # fmt: skip
    return _finish(sol, fillgaps, casa_rules)


def _finish(sol, fillgaps, casa_rules):
    """B from the per-channel `GainSolution`: complex64 gains, `fillgaps`."""
    gains = sol.gains.astype(np.complex64)
    flags = sol.flags.copy()
    if casa_rules and fillgaps > 0:
        gains, flags = fill_gaps(gains, flags, fillgaps)
    filled = sol.flags & ~flags
    settings = dict(sol.settings, fillgaps=int(fillgaps), term="B")
    return BandpassSolution(
        gains=gains,
        flags=flags,
        snr=sol.snr,
        err=sol.err,
        filled=filled,
        iterations=sol.iterations,
        converged_fraction=sol.converged_fraction,
        refant_used=sol.refant_used,
        used_alternate_refant=sol.used_alternate_refant,
        kernel_flags=sol.kernel_flags,
        settings=settings,
    )


def bandpass(
    ms,
    *,
    field_id=0,
    solint="inf",
    combine="scan",
    refant=0,
    refantmode="flex",
    minsnr=3.0,
    minblperant=4,
    fillgaps=0,
    uvrange="",
    gaintable=(),
    interp="linear",
    data_column="DATA",
    model_column="MODEL_DATA",
    model=None,
    weight_column="WEIGHT_SPECTRUM",
    casa_rules=True,
    max_iterations=50,
    stop_criterion=1e-7,
    stop_fraction=0.99,
    scan=None,
    budget=None,
    average_time=False,
    model_divided=False,
    solver_flags=None,
):
    """`bandpass(bandtype='B')` on one field of a single-window MS: returns
    `(CalTable, BandpassSolution, info)`. Defaults are CASA 6.7.6.14's
    (`combine='scan'`, `minblperant=4`, `minsnr=3`, `fillgaps=0`, flex).
    `refant` an index or name (or a list); `gaintable` CalTables or paths;
    `model` an array `(row, chan, 4)` for the field's rows instead of
    `model_column`. Weights: `1/SIGMA^2` when tables are pre-applied (as
    `snel.cal_gain.gaincal`), `weight_column` otherwise. Raises when no
    solution is written. `weight_column=None` and `scan` as
    `snel.cal_gain.gaincal` (task C2e), and `budget` (task W3b): chunks of
    whole intervals, or of channels of one interval. `average_time` (task
    E2) as `snel.cal_gain.gaincal`. `model_divided` (task e2a-3b-diag,
    `calibrate.bandpass_model_divided`, research/e2a-3b-diag.md): the
    parallel hands are divided by the model after the pre-applies, with
    weight `w |M|^2` and model 1 (`snel.cal_gain.model_divided`, CASA's
    `divideCorrByModel`), before any time average. A K or G pre-applied in
    a B solve corrupts the model, so with `average_time` and gains that
    vary within the B interval, averaging data and model separately is a
    different estimator from CASA's, which divides first. On E2-A's subset
    the divided average equals the unaveraged B to 4e-7. On the 4-antenna
    test synthetic they differ (5e-3) because its flags differ between
    correlations: the unaveraged kernel drops a cell with any correlation
    flagged (QuartiCal's rule, `core/src/solve.rs` `data_flags`), the
    averages are per correlation, and the divided average is then the
    per-correlation least-squares minimum (research/e2a-3b-k.md step 5).
    With flags equal over correlations the two agree. Without `average_time` the
    solution is unchanged up to rounding."""
    ms = Path(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        names = [str(n) for n in t.getcol("NAME")]
        positions = t.getcol("POSITION")
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        chan_freq = t.getcol("CHAN_FREQ")
    if len(chan_freq) != 1:
        raise ValueError(
            "one spectral window only (several are refused by snelkat, task W4)"
        )
    freq = np.asarray(chan_freq[0], float)
    nant = len(names)
    refants = [
        names.index(r) if isinstance(r, str) else int(r) for r in np.atleast_1d(refant)
    ]
    with core_ms.open_table(ms) as t:
        fields = t.getcol("FIELD_ID")
    rows = np.flatnonzero(cal_gain._scan_keep(ms, scan, fields == field_id))
    if not len(rows):
        raise ValueError(f"no rows of field {field_id}")
    # Issue #592: an absent or unwritten spectrum column is read as WEIGHT
    # or SIGMA, as CASA does; only the column the solve reads is checked.
    if gaintable:
        sigma_column = core_writeback.solve_column(ms, "SIGMA_SPECTRUM")
    else:
        sigma_column = "SIGMA"
        weight_column = core_writeback.solve_column(ms, weight_column)
    tables = [
        t if isinstance(t, caltable.CalTable) else caltable.read(t) for t in gaintable
    ]
    fld = cal_gain._Field(
        ms, rows, data_column=data_column, model=model, model_column=model_column,
        weight_column=weight_column, sigma_column=sigma_column, tables=tables,
        interp=interp, nant=nant, field_id=field_id, solved="B", freq=freq,
        uvrange=uvrange,
    )  # fmt: skip
    fld.model_divided = bool(model_divided)
    m = fld.meta
    tb, keys = cal_gain.solint_bins(
        m["TIME"], m["SCAN_NUMBER"], m["FIELD_ID"], solint, combine
    )

    def solve_once():
        gsol, row_w = cal_gain._solve_gain_field(
            fld, tb, nchan=len(freq), per_channel=True, budget=budget,
            what=f"bandpass field {field_id}", nant=nant, calmode="ap", refant=refants,
            refantmode=refantmode, minsnr=minsnr, minblperant=minblperant,
            positions=positions, casa_rules=casa_rules, max_iterations=max_iterations,
            stop_criterion=stop_criterion, stop_fraction=stop_fraction,
            **({"average": True} if average_time else {}),
        )  # fmt: skip
        return _finish(gsol, fillgaps, casa_rules), row_w

    sol, row_w = solve_once()
    sf_record = None
    if solver_flags is not None:
        # Issue #58 (research/solver-flags.md 3.1): flag passes and re-solves.
        from . import solver_flags as _sf

        sol, row_w, sf_record = _sf.rounds(
            fld,
            tb,
            sol,
            solver_flags["cfg"],
            solver_flags["write"],
            solve_once,
            extra=row_w,
        )
    sol.settings.update(
        {"weights": sigma_column if tables else weight_column, "uvrange": uvrange,
         "solint": solint, "combine": combine}
    )  # fmt: skip
    if sol.flags.all():
        raise cal_gain.NoSolutions(
            f"bandpass wrote no solutions for field {field_id} (every solution flagged)"
        )
    times, span = fld.solution_times(tb, row_w, len(keys))
    scans = fld.scans(tb, len(keys))
    table = to_caltable(sol, times, span, scans, field_id=field_id, ms=ms)
    info = {"rows": len(rows), "intervals": keys, "time_bin": tb, "frequency": freq}
    if sf_record is not None:
        info["solver_flags"] = sf_record
    return table, sol, info


def to_caltable(sol, times, intervals, scans, *, field_id, ms, spw=0):
    """The CASA `B Jones` table of `sol`: one row per (interval, antenna),
    `CPARAM`, `PARAMERR`, `FLAG` and `SNR` `(nchan, 2)`, the full window,
    `ANTENNA2` the refant used."""
    ntime, _nchan, nant, _ = sol.gains.shape
    subtables = caltable.subtables_from_ms(ms, single_channel=False)
    n = ntime * nant
    t_idx = np.repeat(np.arange(ntime), nant)
    a_idx = np.tile(np.arange(nant), ntime)
    main = {
        "TIME": [float(times[t]) for t in t_idx],
        "FIELD_ID": [int(field_id)] * n,
        "SPECTRAL_WINDOW_ID": [int(spw)] * n,
        "ANTENNA1": [int(a) for a in a_idx],
        "ANTENNA2": [int(sol.refant_used[t]) for t in t_idx],
        "INTERVAL": [float(intervals[t]) for t in t_idx],
        "SCAN_NUMBER": [int(scans[t]) for t in t_idx],
        "OBSERVATION_ID": [0] * n,
        "CPARAM": [
            np.ascontiguousarray(sol.gains[t, :, a], np.complex64)
            for t, a in zip(t_idx, a_idx)
        ],
        "PARAMERR": [
            np.ascontiguousarray(sol.err[t, :, a], np.float32)
            for t, a in zip(t_idx, a_idx)
        ],
        "FLAG": [
            np.ascontiguousarray(sol.flags[t, :, a]) for t, a in zip(t_idx, a_idx)
        ],
        "SNR": [
            np.ascontiguousarray(sol.snr[t, :, a], np.float32)
            for t, a in zip(t_idx, a_idx)
        ],
        "WEIGHT": [None] * n,
    }
    keywords = {
        "ParType": "Complex",
        "MSName": str(Path(ms).name),
        "VisCal": "B Jones",
        "PolBasis": "unknown",
        "CASA_Version": "6.7.6-14",
    }
    return caltable.CalTable(
        "B Jones", main, subtables, keywords, ["Calibration", "B Jones", ""]
    )


def table_solutions(table, nant):
    """(time, chan, ant, 2) solutions, flags and SNR of a `B Jones` table,
    its solution times and per-time ANTENNA2."""
    times = np.unique(table.column("TIME"))
    params, flags = table.params, table.flags
    nchan = params.shape[1]
    g = np.ones((len(times), nchan, nant, 2), np.complex64)
    f = np.ones((len(times), nchan, nant, 2), bool)
    s = np.zeros((len(times), nchan, nant, 2), np.float32)
    snr = table.snr
    ref = np.full(len(times), -2)
    t_all, a1, a2 = (table.column(k) for k in ("TIME", "ANTENNA1", "ANTENNA2"))
    for row in range(table.nrows):
        t = int(np.searchsorted(times, t_all[row]))
        g[t, :, a1[row]] = params[row]
        f[t, :, a1[row]] = flags[row]
        if snr is not None:
            s[t, :, a1[row]] = snr[row]
        ref[t] = a2[row]
    return times, g, f, s, ref


__all__ = ["BandpassSolution", "bandpass", "fill_gaps", "filled_channels", "solve",
           "table_solutions", "to_caltable"]  # fmt: skip
