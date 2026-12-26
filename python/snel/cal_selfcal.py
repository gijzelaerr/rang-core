# SPDX-License-Identifier: GPL-3.0-or-later
"""The self-calibration terms Sp, Sa and Sd (task C5, research/c5-selfcal.md;
C1's T12, research/c1-calibration-chain.md).

CARACal's selfcal worker solves one CubiCal term per round on the target's
1GC-corrected data against MODEL_DATA and writes the corrected data
(`calibrate_cubical`, `gain_matrix_type` and `gsols_timeslots` per round).
Here each term is solved by the QuartiCal kernels snelkat already has, without
CASA's rules (`casa_rules=False`, QuartiCal's referencing to the refant):

- `Sp`: a phase per antenna and hand (`GainDiagPhase`; QuartiCal `phase`,
  `snel.cal_gain`, calmode p);
- `Sa`: a complex gain per antenna and hand (`GainDiag`; QuartiCal
  `diag_complex`, calmode ap);
- `Sd`: a phase and a delay per antenna and hand over the band (`Fslope`;
  QuartiCal `delay_and_offset`, `snel.cal_delay`), applied as its
  per-channel gains, offsets included. It starts at zero delay, as CubiCal
  and QuartiCal's default do: the FFT initial estimate of K failed on a
  structured sky model (post hoc, research/c5-selfcal.md section 6).

Layers:

- `time_bins(...)`, `freq_bins(...)`: the solution intervals of a term. An
  integer `solint` is N integrations from each scan start (CARACal's
  timeslots, QuartiCal's `time_interval`), `int` one per integration, `inf`
  one per scan, and seconds (`'60s'`) CASA's bins (`cal_gain.solint_bins`).
  Intervals never cross a scan. `freqint` (Sp, Sa) is `inf` or N channels.
- `solve(...)`: one term on the rows of one field of a single-window MS,
  read and solved in chunks of whole intervals within a
  `core_chunks.ChainBudget` (task W3b), with CARACal's gain clip.
- `apply(...)`: the input column corrected by the solutions on their own
  bins into the output column of a `core_writeback.WriteBack` session, FLAG
  OR'd where a solution is invalid (`snel.cal_apply.apply_jones`).
  With `write_output=False` (P9's apply half, research/p9-selfcal-io.md
  section 6) only FLAG is written, with the kernel's flags; `write_row_gains`
  writes what the kernel takes, for GeMClean's `-apply-diagonal-gains`.
- `to_store(...)`: the solutions as a QuartiCal gain store (one partition
  per scan, diagonal 2x2 gains), with `read_store` to read them back.
"""

import math
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import cal_apply, cal_delay, cal_gain, core_ms, core_writeback
from .formats import quartical_store

TYPES = ("Sp", "Sa", "Sd")
QUARTICAL = {"Sp": "phase", "Sa": "diag_complex", "Sd": "delay_and_offset"}
CARACAL = {"Sp": "GainDiagPhase", "Sa": "GainDiag", "Sd": "Fslope"}

__all__ = [
    "SelfcalSolution",
    "apply",
    "freq_bins",
    "identity",
    "read_store",
    "solve",
    "time_bins",
    "to_store",
    "write_row_gains",
]


def _interval(solint):
    """('n', N) for N integrations (an int; 'int' is N = 1; 'inf' N = 0, the
    scan) or ('seconds', text) for CASA's seconds bins."""
    if isinstance(solint, bool):
        raise TypeError(f"solint {solint!r}")
    if isinstance(solint, (int, np.integer)):
        if solint < 1:
            raise ValueError("solint must be at least one integration")
        return "n", int(solint)
    text = str(solint).strip().lower()
    if text == "inf":
        return "n", 0
    if text == "int":
        return "n", 1
    if text.isdigit():
        return _interval(int(text))
    cal_gain.parse_solint(text)  # raises on nonsense
    return "seconds", text


def time_bins(time, scan, field_id, solint):
    """Solution intervals of rows (`time`, `scan`, `field_id` per row):
    `(time_bin per row, scan per bin, gain_time per bin)`, bins numbered in
    time order. `gain_time` is the mean of each bin's integration times
    (QuartiCal's grid, `core_pipeline.solution_grid`)."""
    time = np.asarray(time, np.float64)
    scan = np.asarray(scan)
    kind, value = _interval(solint)
    if kind == "seconds":
        fields = np.broadcast_to(np.asarray(field_id), time.shape)
        raw, _ = cal_gain.solint_bins(time, scan, fields, value, "")
        raw = np.asarray(raw, np.int64)
        first = np.array([time[raw == b].min() for b in range(raw.max() + 1)])
        order = np.argsort(first, kind="stable")
        renumber = np.empty_like(order)
        renumber[order] = np.arange(len(order))
        tb = renumber[raw]
    else:
        tb = np.empty(len(time), np.int64)
        offset = 0
        scans = sorted(np.unique(scan), key=lambda s: time[scan == s].min())
        for s in scans:
            rows = scan == s
            unique, inverse = np.unique(time[rows], return_inverse=True)
            step = len(unique) if value == 0 else value
            local = inverse.reshape(-1) // step
            tb[rows] = local + offset
            offset += int(local.max()) + 1
    nbin = int(tb.max()) + 1
    bin_scan = np.empty(nbin, np.int64)
    gain_time = np.empty(nbin)
    for b in range(nbin):
        rows = tb == b
        values = np.unique(scan[rows])
        if len(values) != 1:  # pragma: no cover - combine is not offered
            raise ValueError(f"solution interval {b} crosses scans {values.tolist()}")
        bin_scan[b] = values[0]
        gain_time[b] = np.unique(time[rows]).mean()
    return tb, bin_scan, gain_time


def freq_bins(chan_freq, freqint):
    """`(freq_bin per channel, gain_freq per bin)` for `freqint` `inf` or N
    channels (the mean frequency of each chunk)."""
    chan_freq = np.asarray(chan_freq, np.float64).ravel()
    nchan = len(chan_freq)
    if nchan == 0:
        # Issue #105: was numpy's "zero-size array to reduction operation".
        raise ValueError("freq_bins: no channels selected (an empty spectral window?)")
    if isinstance(freqint, bool):  # issue #593: True is not one channel
        raise ValueError(  # noqa: TRY004 (callers catch ValueError)
            f"freqint must be 'inf', 'int' or a whole number, not {freqint!r}"
        )
    if freqint in ("inf", None, 0):
        step = nchan
    elif freqint == "int":
        step = 1
    else:
        try:
            step = int(freqint)
            if isinstance(freqint, float) and step != freqint:
                raise ValueError
        except (TypeError, ValueError, OverflowError):
            raise ValueError(
                f"freqint must be 'inf', 'int' or a whole number of channels, "
                f"not {freqint!r}"
            ) from None
        if step < 1:
            raise ValueError("freqint must be at least one channel")
    fb = np.arange(nchan) // step
    gain_freq = np.array([chan_freq[fb == b].mean() for b in range(fb.max() + 1)])
    return fb, gain_freq


@dataclass
class SelfcalSolution:
    """One self-calibration term on one field: diagonal gains `(time bin,
    freq bin, antenna, hand)` and their flags, the row and channel maps
    (`rows` are MS row numbers, `time_bin` per row, `freq_bin` per
    channel), the grid, and for Sd the delays (ns) and offsets (rad)."""

    name: str
    type: str
    gains: np.ndarray
    flags: np.ndarray
    rows: np.ndarray
    time_bin: np.ndarray
    freq_bin: np.ndarray
    bin_scan: np.ndarray
    gain_time: np.ndarray
    gain_freq: np.ndarray
    field_id: int
    iterations: int
    converged_fraction: float
    clipped: int
    delays: np.ndarray | None = None
    offsets: np.ndarray | None = None
    settings: dict = field(default_factory=dict)
    # selfcal.solver_flags (research/selfcal-madflags.md): `[(MS rows, (row,
    # chan) bool)]`, the cells the flag pass adds, for FLAG before the apply;
    # None when the pass is off.
    new_flags: list | None = None

    def valid(self):
        """(time bin, freq bin, antenna): both hands unflagged and finite."""
        return ~self.flags.any(-1) & np.isfinite(self.gains).all(-1)

    def gains_2x2(self):
        """`(time bin, freq bin, antenna, 2, 2)` diagonal gains; an invalid
        antenna gets the identity."""
        nt, nf, na, _ = self.gains.shape
        out = np.zeros((nt, nf, na, 2, 2), np.complex128)
        good = self.valid()
        g = np.where(good[..., None], self.gains, 1.0)
        out[..., 0, 0] = g[..., 0]
        out[..., 1, 1] = g[..., 1]
        return out

    def summary(self):
        """The scalar facts of the solve (for a stage summary)."""
        bins = {
            int(s): int((self.bin_scan == s).sum()) for s in np.unique(self.bin_scan)
        }
        return {
            "name": self.name,
            "type": self.type,
            "quartical_type": QUARTICAL[self.type],
            "caracal_type": CARACAL[self.type],
            "field_id": int(self.field_id),
            "rows": len(self.rows),
            "time_bins": int(self.gains.shape[0]),
            "time_bins_per_scan": bins,
            "freq_bins": int(self.gains.shape[1]),
            "iterations": int(self.iterations),
            "converged_fraction": float(self.converged_fraction),
            "flagged_fraction": float(self.flags.any(-1).mean()),
            "clipped": int(self.clipped),
            "settings": dict(self.settings),
        }


def identity(rows, field_id, nant, chan_freq, name="identity", kind="Sp"):
    """Unit gains, unflagged, on one time and one frequency bin for MS
    `rows` of one field (issue #502): what a skipped round applies when no
    round before it solved, the same output column as the old solve against
    an empty model gave (unit gains). Not a solve: no store is written."""
    rows = np.asarray(rows, np.int64)
    chan_freq = np.asarray(chan_freq, np.float64)
    return SelfcalSolution(
        name=str(name),
        type=kind,
        gains=np.ones((1, 1, int(nant), 2), np.complex128),
        flags=np.zeros((1, 1, int(nant), 2), bool),
        rows=rows,
        time_bin=np.zeros(len(rows), np.int64),
        freq_bin=np.zeros(len(chan_freq), np.int64),
        bin_scan=np.zeros(1, np.int64),
        gain_time=np.zeros(1),
        gain_freq=np.array([chan_freq.mean()]) if len(chan_freq) else np.zeros(1),
        field_id=int(field_id),
        iterations=0,
        converged_fraction=1.0,
        clipped=0,
        settings={"identity": True},
    )


def _clip(gains, flags, gain_clip):
    """CARACal's `g-clip-low`/`g-clip-high`: solutions whose amplitude lies
    outside `gain_clip` (low, high) are flagged; returns (flags, count)."""
    flags = np.array(flags, bool)
    if not gain_clip:
        return flags, 0
    lo, hi = _clip_bounds(gain_clip)
    amp = np.abs(gains)
    bad = ~flags & ((amp < lo) | (amp > hi) | ~np.isfinite(gains))
    return flags | bad, int(bad.sum())


def _clip_bounds(gain_clip):
    """(low, high) of `gain_clip`; refuses a reversed pair (which flagged
    every solution) and non-finite bounds (which clipped nothing), issue #593."""
    try:
        lo, hi = (float(v) for v in gain_clip)
    except (TypeError, ValueError):
        raise ValueError(f"gain_clip must be (low, high), not {gain_clip!r}") from None
    if not (math.isfinite(lo) and math.isfinite(hi) and lo <= hi):
        raise ValueError(
            f"gain_clip must be finite with low <= high, not {gain_clip!r}"
        )
    return lo, hi


def _refant_index(refant, names):
    """The antenna index of `refant` (a name or an index), issue #593."""
    if isinstance(refant, str):
        if refant not in names:
            raise ValueError(f"refant {refant!r} is not an antenna of the MS")
        return names.index(refant)
    if isinstance(refant, bool) or not isinstance(refant, (int, np.integer)):
        raise ValueError(  # noqa: TRY004 (callers catch ValueError)
            f"refant must be an antenna name or index, not {refant!r}"
        )
    if not 0 <= int(refant) < len(names):
        raise ValueError(f"refant {refant} out of range")
    return int(refant)


def _window(ms):
    with core_ms.open_table(Path(ms) / "SPECTRAL_WINDOW") as t:
        chan_freq = t.getcol("CHAN_FREQ")
    if len(chan_freq) != 1:
        raise ValueError("self-calibration needs a single-window MS (task W4)")
    return np.asarray(chan_freq[0], np.float64)


@contextmanager
def _sd_model_cache(model, tb, nchan, nant, budget, what, iterations, start):
    """Budget the predictions that Sd will ask for again (#631).

    Sp and Sa already replay prepared arrays from scratch. Sd instead
    reloads rows to finish earlier chunks from kept solver states. Without
    those states, or with a phase solve first, it revisits every chunk.
    """
    from . import cal_chunks, core_model

    if budget is None or not isinstance(model, core_model.ModelRows):
        yield None
        return
    plan = cal_chunks.plan(tb, nchan, 4, budget, per_channel=False, what=what)
    chunks, _ = plan
    states = sum(
        cal_delay.state_bytes(iterations, c.t1 - c.t0, 1, nchan, nant)
        for c in chunks[:-1]
    )
    keep = states <= cal_chunks.KEPT_STATE_BYTES
    replay = chunks[:-1] if keep and start != "phase" else chunks
    largest = max(len(c.pos) for c in chunks) * nchan * 4
    spare = budget.chunk_bytes - budget.solve_bytes(len(tb), largest, False)
    if keep:
        spare -= states
    with model.replay_cache((c.pos for c in replay), spare):
        yield plan


def solve(
    ms,
    term,
    *,
    rows,
    field_id,
    input_column="CORRECTED_1GC",
    model_column="MODEL_DATA",
    weight_column="WEIGHT_SPECTRUM",
    refant=0,
    minuvw_m=0.0,
    gain_clip=(0.5, 2.0),
    budget=None,
    average_time=False,
    stream="auto",
    average_cache=None,
    model=None,
    solver_flags=None,
):
    """Solve self-calibration `term` (a dict with `type` Sp, Sa or Sd,
    `name`, `solint`, and for Sp and Sa `freqint`; `max_iterations`,
    `stop_criterion`, `stop_fraction`) on MS `rows` (one field), the
    `input_column` against `model_column`. `weight_column` None solves with
    unit weights (`data.weights: uniform`). `average_time` (task E2): Sp and
    Sa solve on rows averaged in time within each interval
    (`snel.cal_chunks.Average`); refused for Sd. `stream` (issue #34,
    research/selfcal-memory.md; Sp and Sa without `average_time`): `"auto"`
    solves an interval that does not fit `budget` streamed
    (`snel.cal_stream`, the same solution), True always, False never (the
    refusal). `average_cache` (a `cal_chunks.AverageCache`, issue
    #50, research/selfcal-io.md; Sp and Sa with `average_time`): the
    averaged rows read through it, kept for later solves of the same
    input; the solution is the same, and `settings["reads"]` counts the
    source rows read per column. `model` (P9, research/p9-selfcal-io.md): a
    callable of field-row positions giving the model cells
    (`snel.core_model.ModelRows`), used instead of `model_column`, which is
    then not read. `solver_flags` (`selfcal.solver_flags`,
    research/selfcal-madflags.md; Sd only): with `mode` quartical, one pass
    of QuartiCal's `mad_flags` rule on the residual after the solve
    (`snel.solver_flags.flag_pass`, guard 1, `min_cells` 0, no re-solve);
    the cells it adds are in the solution's `new_flags`, nothing is written.
    Returns a `SelfcalSolution`."""
    kind = term["type"]
    if kind not in TYPES:
        raise ValueError(f"self-calibration term type must be one of {TYPES}")
    solver_step = term.get("solver_step")
    if solver_step not in (None, "quartical", "least_squares") or (
        solver_step is not None and kind != "Sp"
    ):
        raise ValueError(
            "solver_step (quartical or least_squares) applies to Sp terms only"
        )
    start = term.get("start")
    if start not in (None, "zero", "offset", "phase") or (
        start is not None and kind != "Sd"
    ):
        raise ValueError("start (zero, offset or phase) applies to Sd terms only")
    # Issue #533 (research/sp-phase-from-ap-533.md section 7).
    calmode = {
        "Sa": "ap",
        "Sp": "p_ls" if solver_step == "least_squares" else "p",
    }.get(kind)
    ms = Path(ms)
    rows = np.asarray(rows, np.int64)
    if not len(rows):
        raise ValueError(f"no rows of field {field_id} to self-calibrate")
    with core_ms.open_table(ms / "ANTENNA") as t:
        names = [str(n) for n in t.getcol("NAME")]
    nant = len(names)
    refant = _refant_index(refant, names)
    if gain_clip:
        _clip_bounds(gain_clip)
    if minuvw_m is None:
        minuvw_m = 0.0
    if isinstance(minuvw_m, bool) or not (
        isinstance(minuvw_m, (int, float, np.integer, np.floating))
        and math.isfinite(minuvw_m)
        and minuvw_m >= 0
    ):
        raise ValueError(f"minuvw_m must be a finite length >= 0 m, not {minuvw_m!r}")
    freq = _window(ms)
    uvrange = f">{float(minuvw_m):g}" if minuvw_m > 0 else ""
    weight_column = core_writeback.solve_column(ms, weight_column)  # issue #592
    fld = cal_gain._Field(
        ms, rows, data_column=input_column, model=model, model_column=model_column,
        weight_column=weight_column, sigma_column="SIGMA", tables=[], interp=[],
        nant=nant, field_id=field_id, solved="G", freq=freq, uvrange=uvrange,
    )  # fmt: skip
    m = fld.meta
    tb, bin_scan, gain_time = time_bins(
        m["TIME"], m["SCAN_NUMBER"], m["FIELD_ID"], term["solint"]
    )
    solver = {
        "max_iterations": int(term.get("max_iterations", 50)),
        "stop_criterion": float(term.get("stop_criterion", 1e-7)),
        "stop_fraction": float(term.get("stop_fraction", 0.99)),
    }
    what = f"selfcal {term.get('name', kind)} field {field_id}"
    delays = offsets = None
    if average_time and kind not in ("Sp", "Sa"):
        raise ValueError("average_time applies to Sp and Sa only")
    extra = {"average": True} if average_time else {"stream": stream}
    reads_before = None
    if average_cache is not None:
        if not (average_time and kind in ("Sp", "Sa")):
            raise ValueError("average_cache applies to Sp and Sa with average_time")
        extra["average_cache"] = average_cache
        reads_before = dict(average_cache.reads)
    if kind in ("Sp", "Sa"):
        try:
            fb, gain_freq = freq_bins(freq, term.get("freqint", "inf"))
        except ValueError as exc:
            raise ValueError(f"{what}: {exc}") from None
        sol, _ = cal_gain._solve_gain_field(
            fld, tb, nchan=len(freq), per_channel=False, budget=budget, what=what,
            freq_bin=fb if fb.max() > 0 else None, nant=nant,
            calmode=calmode, refant=[refant], refantmode="flex",
            minsnr=0.0, minblperant=0, positions=None, casa_rules=False, **solver,
            **extra,
        )  # fmt: skip
        gains, flags = sol.gains, sol.flags
        iterations, fraction = sol.iterations, sol.converged_fraction
        streamed = sol.settings.get("streamed")
    else:
        fb, gain_freq = np.arange(len(freq)), freq.copy()
        if solver_flags is not None and solver_flags.get("mode", "off") != "off":
            fold = _Fold(fld, tb, solver_flags, gain_clip)
            extra = {"on_solved": fold}
        else:
            extra = {}
        with _sd_model_cache(
            model, tb, len(freq), nant, budget, what, solver["max_iterations"], start
        ) as plan:
            if start == "phase":
                # Issue #535 amendment 1 (research/sd-start-535.md section 6): the
                # start offsets from a phase-only least-squares solve over all
                # baselines, zero where it flags a solution.
                ps, _ = cal_gain._solve_gain_field(
                    fld, tb, nchan=len(freq), per_channel=False, budget=budget,
                    what=f"{what} (start phases)", freq_bin=None, nant=nant,
                    calmode="p_ls", refant=[refant], refantmode="flex", minsnr=0.0,
                    minblperant=0, positions=None, casa_rules=False, **solver,
                    stream=stream,
                )  # fmt: skip
                pg = np.asarray(ps.gains)[:, 0]  # (t, ant, 2)
                pf = np.broadcast_to(np.asarray(ps.flags), np.asarray(ps.gains).shape)[
                    :, 0
                ]
                extra["start_phases"] = np.where(pf, 0.0, np.angle(pg))
            sol, _ = cal_delay._solve_field(
                fld, tb, budget=budget, what=what, nant=nant, chan_freq=freq,
                refant=[refant], casa_rules=False, initial_estimate=False,
                return_gains=True, kind="delay_and_offset", offset_start=True, **solver,
                chunk_plan=plan, **extra,
                # Issue #535 (research/sd-start-535.md section 3).
                **({"offset_at_zero": True} if start == "offset" else {}),
            )  # fmt: skip
        gains = sol.gains
        flags = sol.gain_flags[..., None] | sol.flags  # (t, chan, ant, 2)
        flags = np.broadcast_to(flags, gains.shape).copy()
        delays, offsets = sol.delays, sol.offsets
        iterations, fraction = sol.iterations, sol.converged_fraction
        streamed = None
    flags, clipped = _clip(gains, flags, gain_clip)
    reads = None
    if reads_before is not None:
        reads = {
            n: int(v - reads_before.get(n, 0))
            for n, v in average_cache.reads.items()
            if v - reads_before.get(n, 0)
        }
        for n in fld.cells:
            reads.setdefault(n, 0)
    out = SelfcalSolution(
        name=str(term.get("name") or kind),
        type=kind,
        gains=np.asarray(gains, np.complex128),
        flags=flags,
        rows=rows,
        time_bin=tb,
        freq_bin=np.asarray(fb, np.int64),
        bin_scan=bin_scan,
        gain_time=gain_time,
        gain_freq=np.asarray(gain_freq, np.float64),
        field_id=int(field_id),
        iterations=int(iterations),
        converged_fraction=float(fraction),
        clipped=clipped,
        delays=delays,
        offsets=offsets,
        settings={
            "solint": term["solint"],
            "freqint": term.get("freqint", "inf") if kind != "Sd" else "per channel",
            "refant": refant,
            "refant_name": names[refant],
            "input_column": input_column,
            "model_column": model_column if model is None else None,
            **({} if model is None else {"model": "in memory"}),
            "weights": weight_column or "unit",
            "uvrange": uvrange,
            "gain_clip": list(gain_clip) if gain_clip else None,
            "casa_rules": False,
            **solver,
            **({"solver_step": solver_step} if solver_step else {}),
            **({"streamed": streamed} if streamed else {}),
            **({"reads": reads} if reads is not None else {}),
        },
    )
    if solver_flags is not None and solver_flags.get("mode", "off") != "off":
        if kind != "Sd":
            raise ValueError("selfcal solver_flags: Sd terms only")
        if fold.complete():
            fold.finish(out)
        else:  # pragma: no cover - every chunk of the Sd solve is folded
            _flag_pass(out, fld, tb, solver_flags)
    return out


def _flag_run(cfg):
    """The `snel.solver_flags` settings of `selfcal.solver_flags`
    (research/selfcal-madflags.md amendment 2: guard 1, `min_cells` 0)."""
    return {
        "mode": cfg["mode"],
        "sigma": float(cfg["sigma"]),
        "global_sigma": float(cfg["global_sigma"]),
        "persist": 3.0,  # the snelkat rule's only
        "guard": 1.0,
        "min_cells": 0,
    }


def _flag_record(run, rec, seconds, folded):
    return {
        **{k: run[k] for k in ("mode", "sigma", "global_sigma", "guard", "min_cells")},
        "cells": int(rec["cells"]),
        "input_flagged": int(rec["input_flagged"]),
        "added": int(rec["added"]),
        "intervals": len(rec["intervals"]),
        "intervals_flagged": sum(1 for i in rec["intervals"] if i["added"]),
        "seconds": seconds,
        "folded": folded,
    }


class _Fold:
    """`selfcal.solver_flags` folded into the Sd solve (issue #435): the
    `on_solved` of `cal_delay._solve_field`. After each chunk's final solve
    its data and model are still in memory; per solution interval of the
    chunk, the residual on the chunk's final gains (gain flags and the gain
    clip as `solve` makes them) and QuartiCal's `mad_flags` rule, the same
    calls as `_flag_pass`, which read the interval's data again and
    predicted its model a second time. The flags are the same cell for
    cell (tests/test_selfcal_madflags.py)."""

    def __init__(self, fld, tb, cfg, gain_clip):
        from . import solver_flags as _sf

        self.fld, self.tb = fld, np.asarray(tb, np.int64)
        self.run = _flag_run(cfg)
        self.s = _sf.settings(self.run)
        self.gain_clip = gain_clip
        # one gain per channel (Sd), as `solver_flags._freq_bins` gives
        nchan = len(fld.freq)
        self.fb = (
            np.zeros(1, np.uint32) if nchan == 1 else np.arange(nchan, dtype=np.uint32)
        )
        self.done = {}  # interval: (rows, new, counts)
        self.seconds = 0.0

    def __call__(self, chunk, arr, sol):
        import time

        from . import solver_flags as _sf

        if not chunk.whole or self.fld.model_divided:  # pragma: no cover
            return  # left to the pass
        started = time.perf_counter()
        gains = np.asarray(sol.gains, np.complex128)
        flags = sol.gain_flags[..., None] | sol.flags
        flags, _ = _clip(gains, np.broadcast_to(flags, gains.shape), self.gain_clip)
        local = self.tb[chunk.pos]
        shape = np.shape(arr["data"])
        full = {
            "data": np.asarray(arr["data"]),
            "model": np.broadcast_to(arr["model"], shape),
            "weights": np.broadcast_to(arr["weights"], shape),
            "flag": np.asarray(arr["flag"]),
        }
        for t in range(chunk.t0, chunk.t1):
            idx = np.flatnonzero(local == t)
            if not len(idx):
                continue
            pos = chunk.pos[idx]
            if idx[-1] - idx[0] + 1 == len(idx):  # the usual case: views
                idx = slice(int(idx[0]), int(idx[-1]) + 1)
            cells = {k: v[idx] for k, v in full.items()}
            k = t - chunk.t0
            res, excl = _sf.residual_cells(
                cells, self.fld, pos, gains[k : k + 1], flags[k : k + 1], self.fb
            )
            del cells
            new, counts = _sf.interval_flags(self.fld, pos, res, excl, self.s)
            del res, excl
            self.done[t] = (
                self.fld.rows[pos],
                new if counts["added"] else None,
                counts,
            )
        self.seconds += time.perf_counter() - started

    def complete(self):
        """Every interval with rows was folded."""
        return set(self.done) == {int(t) for t in np.unique(self.tb)}

    def finish(self, sol):
        """The added cells into `sol.new_flags`, the record into
        `sol.settings["solver_flags"]`, as `_flag_pass`."""
        pending, intervals = [], []
        totals = {"cells": 0, "input_flagged": 0, "added": 0}
        for t in sorted(self.done):
            rows, new, counts = self.done[t]
            if new is not None:
                keep = new.any(1)
                pending.append((np.asarray(rows)[keep], new[keep]))
            intervals.append({"interval": int(t), **counts})
            for key in totals:
                totals[key] += counts[key]
        sol.new_flags = pending
        sol.settings["solver_flags"] = _flag_record(
            self.run, {**totals, "intervals": intervals}, self.seconds, True
        )
        self.done = {}


def _flag_pass(sol, fld, tb, cfg):
    """`selfcal.solver_flags` (research/selfcal-madflags.md section 2 and
    amendment 2): one pass of QuartiCal 0.2.7's `mad_flags` rule per
    solution interval on `sol`'s residual, guard 1 and `min_cells` 0 as
    #58's reproduction of QuartiCal; the added cells into `sol.new_flags`
    (rows with any), the record into `sol.settings["solver_flags"]`. The
    reference for `_Fold`, and its fallback: it reads every interval again."""
    import time

    from . import solver_flags as _sf

    started = time.perf_counter()
    pending = []

    def collect(rows, new):
        keep = new.any(1)
        pending.append((np.asarray(rows)[keep], new[keep]))

    run = _flag_run(cfg)
    rec = _sf.flag_pass(fld, tb, sol, run, collect)
    sol.new_flags = pending
    sol.settings["solver_flags"] = _flag_record(
        run, rec, time.perf_counter() - started, False
    )


def bad_solutions(sol, threads=0):
    """`(time bin, freq bin, antenna)`: where `cal_apply.apply_jones` takes
    the side as bad (gain invalid, singular or not finite) and flags the
    cell. Asked of the kernel itself, on one cell per solution (a row with
    the antenna on both sides, one channel per frequency bin), so the rule
    is the kernel's, not a copy of it."""
    gains = sol.gains_2x2()
    valid = sol.valid()
    nt, nf, na = valid.shape
    tb = np.repeat(np.arange(nt), na)
    ant = np.tile(np.arange(na), nt)
    data = np.zeros((nt * na, nf, 4), np.complex64)
    _, flag = cal_apply.apply_jones(
        data, False, ant, ant, gains, valid, tb, np.arange(nf), threads=threads
    )
    return flag[..., 0].reshape(nt, na, nf).transpose(0, 2, 1)


ROW_GAINS_MAGIC = b"RANGDGN1"


def write_row_gains(sol, path, nrows):
    """Write what `apply` passes to the kernel, for GeMClean's
    `-apply-diagonal-gains` (P9's apply half, research/p9-selfcal-io.md
    section 6): the magic, little-endian uint64 rows, channels, time bins,
    frequency bins and antennas, int32 time bin of each of the MS's `nrows`
    rows (-1 outside `sol.rows`), uint32 frequency bin per channel, float64
    interleaved `gains_2x2()` and uint8 `valid()`. Returns the path."""
    path = Path(path)
    row_bin = np.full(int(nrows), -1, np.int32)
    row_bin[sol.rows] = sol.time_bin
    gains = np.ascontiguousarray(sol.gains_2x2(), "<c16")
    valid = np.ascontiguousarray(sol.valid(), np.uint8)
    nt, nf, na = valid.shape
    fb = np.ascontiguousarray(sol.freq_bin, "<u4")
    head = np.array([nrows, len(fb), nt, nf, na], "<u8")
    with path.open("wb") as f:
        f.write(ROW_GAINS_MAGIC)
        f.write(head.tobytes())
        f.write(row_bin.astype("<i4").tobytes())
        f.write(fb.tobytes())
        f.write(gains.tobytes())
        f.write(valid.tobytes())
    return path


def apply(
    w, sol, *, input_column, output_column, chunk_rows=None, threads=0, copy_to=None,
    on_copied=None, write_output=True,
):  # fmt: skip
    """Correct `input_column` of the solution's rows by `sol` on its own
    bins into `output_column` of WriteBack session `w`
    (`S_p^-1 V S_q^-H`), FLAG OR'd where a gain is invalid (all four
    correlations, `snel.cal_apply.apply_jones`). Other rows keep their
    values. Returns counts of cells and flags.

    `copy_to` (issue #49, research/selfcal-io.md): every row of
    `input_column` is also written to that column (added if missing), each
    chunk before its output, and `on_copied(rows)` is called after each
    chunk's copy with the number of leading rows copied. `output_column`
    may then be `input_column`, which it overwrites.

    `write_output=False` (P9's apply half): `output_column` is neither read
    nor written (it is still added if missing); FLAG gets the same flags,
    computed from FLAG and the gains alone (`bad_solutions`), and the input
    column is read only for `copy_to`."""
    if copy_to is None and output_column == input_column:
        raise ValueError("the output column is the input column")
    # research/selfcal-fastest.md: an output column added now is not first
    # filled with a copy of DATA and then overwritten; each chunk writes
    # DATA's values in the rows outside the solution and the corrected ones
    # in its rows, the same column as the copy and the apply gave.
    if write_output:
        fresh = w.ensure_column(output_column, init="deferred")
    else:
        fresh = False
        w.ensure_column(output_column, init="data")
    if write_output:
        scans = np.unique(w.read("SCAN_NUMBER", 0, w.nrows)[sol.rows])
        w.start_column(
            output_column, [sol.field_id], scans, in_place=output_column == input_column
        )
    if copy_to is not None:
        w.ensure_column(copy_to, init=None)
        w.start_column(copy_to)
    nrows = w.layout["nrows"]
    row_bin = np.full(nrows, -1, np.int64)
    row_bin[sol.rows] = sol.time_bin
    gains = sol.gains_2x2()
    valid = sol.valid()
    fb = sol.freq_bin
    bad = None if write_output else bad_solutions(sol, threads)
    flagged_before = flagged_after = cells = 0
    for start, n in w.chunks(chunk_rows):
        rb = row_bin[start : start + n]
        sel = np.flatnonzero(rb >= 0)
        data = None
        if copy_to is not None:
            data = w.read(input_column, start, n)
            w.write(copy_to, start, np.asarray(data, np.complex64))
            if on_copied is not None:
                on_copied(start + n)
        if not len(sel):
            if fresh:
                w.write(
                    output_column, start, _data_init(w, input_column, data, start, n)
                )
            continue
        # Issue #567: views instead of fancy-index copies when the chunk's rows
        # are all selected (every target chunk of a single-target MS).
        all_rows = len(sel) == n
        rows = slice(None) if all_rows else sel
        if not write_output:
            flag = np.asarray(w.read("FLAG", start, n), bool)
            a1 = np.asarray(w.read("ANTENNA1", start, n), np.int64)[rows]
            a2 = np.asarray(w.read("ANTENNA2", start, n), np.int64)[rows]
            t = rb[rows]
            flag_rows = flag[rows]
            # (row, channel): the kernel's flag rule (any correlation, or
            # either side bad), for all four correlations
            if bad.shape[1] == 1 and (not len(fb) or (fb == 0).all()):
                bad_rows = (bad[t, 0, a1] | bad[t, 0, a2])[:, None]
            else:
                bad_rows = (
                    bad[t[:, None], fb[None, :], a1[:, None]]
                    | bad[t[:, None], fb[None, :], a2[:, None]]
                )
            cell = flag_rows.any(-1) | bad_rows
            if all_rows:
                new = flag_rows | cell[..., None]
            else:
                new = flag.copy()
                new[sel] = flag_rows | cell[..., None]
            flagged_before += int(flag_rows.sum())
            flagged_after += int(new[rows].sum())
            cells += int(np.prod(new[rows].shape))
            w.write_flags(start, new)
            continue
        if data is None:
            data = w.read(input_column, start, n)
        flag = np.asarray(w.read("FLAG", start, n), bool)
        a1 = w.read("ANTENNA1", start, n)
        a2 = w.read("ANTENNA2", start, n)
        flag_rows = flag[rows]
        got, gflag = cal_apply.apply_jones(
            data[rows], flag_rows, a1[rows], a2[rows], gains, valid, rb[rows], fb,
            threads=threads,
        )  # fmt: skip
        if all_rows:
            out = got  # every row of the chunk is overwritten: nothing to read
            new = gflag | flag_rows
        else:
            if output_column == input_column:
                out = np.array(data)
            elif fresh:
                out = _data_init(w, input_column, data, start, n)
            else:
                out = np.array(w.read(output_column, start, n))
            out[sel] = got
            new = flag.copy()
            new[sel] = gflag | flag_rows
        flagged_before += int(flag_rows.sum())
        flagged_after += int(new[rows].sum())
        cells += int(np.prod(got.shape))
        w.write(output_column, start, out)
        w.write_flags(start, new)
    if fresh:
        w.initialised(output_column)
    if copy_to is not None:
        w.finish_column(copy_to)
    if write_output:
        w.finish_column(output_column)
    extra = {} if write_output else {"output_written": False}
    return {
        "input_column": input_column,
        "output_column": output_column,
        **extra,
        "rows": len(sol.rows),
        "cells": cells,
        "cells_flagged_before": flagged_before,
        "cells_flagged_after": flagged_after,
    }


def _data_init(w, input_column, data, start, n):
    """Rows `start` to `start + n - 1` of an output column as
    `WriteBack.ensure_column(init="data")` fills it: DATA as complex64
    (`data`, already read, when it is DATA)."""
    if input_column == "DATA" and data is not None:
        return np.array(data, np.complex64)
    return w.read("DATA", start, n).astype(np.complex64, copy=False)


def to_store(sol, path, antennas, field_name="", ddid=0):
    """Write `sol` as a QuartiCal gain store at `path` (term `sol.name`, one
    `complex`-type partition per scan holding the diagonal 2x2 gains on its
    bins, attribute `snel_selfcal_type` the snelkat type); for Sd also
    `<path>.delays.npz` (delays in ns and offsets in rad per bin, antenna,
    hand). Returns the path."""
    path = Path(path)
    gains = sol.gains_2x2()
    raw = np.zeros_like(gains)
    raw[..., 0, 0] = sol.gains[..., 0]
    raw[..., 1, 1] = sol.gains[..., 1]
    parts = []
    for scan in np.unique(sol.bin_scan):
        k = np.flatnonzero(sol.bin_scan == scan)
        part = quartical_store.complex_partition(
            raw[k][:, :, :, None],
            sol.flags[k].any(-1)[:, :, :, None].astype(np.int8),
            sol.gain_time[k],
            sol.gain_freq,
            antennas,
            name=sol.name,
            field_id=sol.field_id,
            field_name=field_name,
            scan=int(scan),
            ddid=ddid,
        )
        part.attrs["snel_selfcal_type"] = sol.type
        parts.append(part)
    quartical_store.write({sol.name: parts}, path)
    if sol.delays is not None:
        np.savez(
            path.with_name(path.name + ".delays.npz"),
            delays_ns=sol.delays,
            offsets_rad=sol.offsets,
            gain_time=sol.gain_time,
            bin_scan=sol.bin_scan,
        )
    return path


def read_store(path, name):
    """The gains of term `name` in a store written by `to_store`: `(gains
    (time, freq, antenna, hand), flags (time, freq, antenna), gain_time,
    gain_freq, scan per bin)`, bins in time order."""
    parts = quartical_store.read_term(Path(path), name)
    parts.sort(key=lambda p: float(np.asarray(p["gain_time"])[0]))
    g, f, t, s = [], [], [], []
    for p in parts:
        full = p.gains_2x2()[:, :, :, 0]
        g.append(np.stack([full[..., 0, 0], full[..., 1, 1]], -1))
        f.append(np.asarray(p["gain_flags"])[:, :, :, 0] != 0)
        times = np.asarray(p["gain_time"], float)
        t.append(times)
        s.append(np.full(len(times), int(p.attrs["SCAN_NUMBER"])))
    gain_freq = np.asarray(parts[0]["gain_freq"], float)
    return (
        np.concatenate(g),
        np.concatenate(f),
        np.concatenate(t),
        gain_freq,
        np.concatenate(s),
    )
