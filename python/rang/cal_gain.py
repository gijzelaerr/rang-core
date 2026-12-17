# SPDX-License-Identifier: GPL-3.0-or-later
# Follows CASA's C++ source in part (Copyright (C) Associated
# Universities, Inc. Washington DC, USA; (L)GPL version 2 or later):
# notices in THIRD-PARTY-NOTICES.txt.
"""The gain term G: diagonal complex (`calmode='ap'`) and phase-only (`'p'`)
solves in the Rust core, with CASA's intervals and rules (task C2a,
research/c2a-gain.md; C1 step 3, research/c1-calibration-chain.md).

Layers, each usable alone:

- `solint_bins(...)`: CASA's row-to-interval map for `solint` (`'inf'`,
  `'int'`, or seconds) and `combine`; `uvrange_keep(...)`: CASA's
  `uvrange` row selection (metres).
- `solve(...)`: one term on arrays. The kernel is `core/src/cal/diag.rs`
  (QuartiCal 0.2.7's `diag_complex` or `phase`). With `casa_rules=True`
  (the default) CASA's rules wrap it (`core/src/cal/reference.rs`):
  `minblperant` before the solve, `minsnr` after it, then the reference
  antenna (`refantmode` `flex` or `strict`) over all intervals; with
  `casa_rules=False` the kernel is QuartiCal's alone, referenced as
  QuartiCal references it (the class A configuration).
- `solve_dd(...)`: one direction-dependent `diag_complex` term on arrays,
  one model per facet direction (task DD1, research/dd1-facet-gains.md;
  `core/src/cal/diag_dd.rs`), QuartiCal's rules only.
- `gaincal(...)`: the Measurement Set route, as CASA `gaincal(gaintype='G')`:
  select the field, pre-apply earlier tables through `rang.cal_apply`
  (lower VisCal types correct DATA, equal or higher types corrupt the
  model, as `VisEquation::collapse2`), solve, and return a
  `formats.caltable.CalTable` that `caltable.write` writes as CASA does.

Not here: K and B (C2b, C2c), `fluxscale` (C2d), `solnorm`, `smodel`,
`preavg`, `append`, several windows or fields in one call, and frequency
parts of `solint` (CASA ignores them for G; C1 section 1.4).
"""

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import cal_apply, core_ms, core_profile, core_writeback
from .formats import caltable

# Kernel codes. `p_ls` is calmode p by the least-squares phase step (issue
# #533, research/sp-phase-from-ap-533.md section 7; selfcal Sp
# `solver_step: least_squares` only): QuartiCal's `phase` step shrinks with
# the visibilities' signal-to-noise.
KINDS = {"ap": 0, "p": 1, "p_ls": 2}
PARALLEL_HANDS = (0, 3)
DIRECTION_UPDATES = {
    "jacobi": 0,
    "gauss-seidel": 1,
    "joint_lm": 2,
}  # diag_dd::DirectionUpdate (DD10, DD17)
# VisCal::Type order (C1 section 1.1): lower types correct the data while G
# is solved, equal or higher types corrupt the model.
TYPE_ORDER = ("B", "K", "Kcross", "G", "J", "Df", "Xf", "C", "P", "E", "T", "F")


class NoSolutions(RuntimeError):
    """A solve flagged every solution, so it wrote no table (v0.3.0 review
    R-02): `rang-core run` reports it as the stage's failure, not a
    traceback."""


def parse_solint(solint):
    """`'inf'`, `'int'` or a duration in seconds (`'60s'`, `'2min'`, `60`)."""
    if isinstance(solint, (bool, np.bool_)) or solint is None:
        raise ValueError(f"unsupported solint {solint!r}: use 'inf', 'int' or seconds")
    if isinstance(solint, (int, float, np.number)):
        value = float(solint)
        if not np.isfinite(value) or value <= 0:
            raise ValueError("solint must be positive and finite")
        return value
    text = str(solint).strip().lower()
    if text in ("inf", "int"):
        return text
    for unit, scale in (("min", 60.0), ("s", 1.0), ("h", 3600.0)):
        if text.endswith(unit):
            text, factor = text[: -len(unit)].strip(), scale
            break
    else:
        factor = 1.0
    if text in ("inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"):
        raise ValueError(
            f"unsupported solint {solint!r}: use 'inf', 'int' or positive finite seconds"
        )
    try:
        value = float(text) * factor
    except ValueError:
        raise ValueError(
            f"unsupported solint {solint!r}: use 'inf', 'int' or seconds"
        ) from None
    if not np.isfinite(value) or value <= 0:
        raise ValueError("solint must be positive and finite")
    return value


def _monotonic_slots(t, width):
    """Interval slots for a non-empty, non-decreasing 1-D `float64` `t`."""
    n = len(t)
    if width == "inf":
        return np.zeros(n, dtype=np.int64)
    if width == "int":
        out = np.empty(n, dtype=np.int64)
        out[0] = 0
        if n > 1:
            np.cumsum(t[1:] != t[:-1], out=out[1:])
        return out
    return np.floor((t - t[0]) / width).astype(np.int64)


def solint_bins(time, scan, field_id, solint="inf", combine=""):
    """CASA's solution intervals: the interval index of every row (rows in
    their order) and the interval keys `(group, slot)`.

    Rows are grouped by field and, unless `combine` contains `scan`, by scan
    (CASA's iteration columns; one window and one observation are assumed).
    `'inf'` is one interval per group; `'int'` one per timestamp; seconds
    are CASA's `MSInterval` bins, `floor((t - t0) / solint)` with `t0` the
    first timestamp of the group. Interval indices ascend with the first
    time of the interval."""
    combine = {c.strip() for c in str(combine).lower().split(",") if c.strip()}
    unknown = combine - {"scan", "field", "spw", "obs"}
    if unknown:
        raise ValueError(f"unsupported combine {sorted(unknown)}")
    if "field" in combine or "spw" in combine:
        raise ValueError(
            "combine field or spw is not supported (one field, one window)"
        )
    width = parse_solint(solint)
    time = np.asarray(time, float)
    scan = np.asarray(scan, np.int64)
    field_id = np.asarray(field_id, np.int64)
    n = len(time)
    if n == 0:
        return np.zeros(0, dtype=np.int64), []

    use_scan = "scan" not in combine
    single_field = bool((field_id == field_id[0]).all())
    single_group = single_field and (not use_scan or bool((scan == scan[0]).all()))
    time_mono = n == 1 or bool((time[1:] >= time[:-1]).all())

    if single_group and time_mono:
        if width == "inf":
            return np.zeros(n, dtype=np.int64), [(0, 0)]
        if width == "int":
            slot = _monotonic_slots(time, "int")
            return slot, [(0, i) for i in range(int(slot[-1]) + 1)]
        raw_slot = _monotonic_slots(time, width)
        if n == 1:
            return np.zeros(1, dtype=np.int64), [(0, int(raw_slot[0]))]
        change = raw_slot[1:] != raw_slot[:-1]
        rank_out = np.empty(n, dtype=np.int64)
        rank_out[0] = 0
        np.cumsum(change, out=rank_out[1:])
        u_slots = np.r_[raw_slot[0], raw_slot[1:][change]]
        return rank_out, [(0, int(s)) for s in u_slots]

    if single_group:
        group = np.zeros(n, dtype=np.int64)
        n_groups = 1
    elif not use_scan:
        if n == 1 or bool((field_id[1:] >= field_id[:-1]).all()):
            g_change = field_id[1:] != field_id[:-1]
            group = np.empty(n, dtype=np.int64)
            group[0] = 0
            np.cumsum(g_change, out=group[1:])
            n_groups = int(group[-1]) + 1
        else:
            u_f, group = np.unique(field_id, return_inverse=True)
            group = group.ravel()
            n_groups = len(u_f)
    else:
        f_min, f_max = int(field_id.min()), int(field_id.max())
        s_min, s_max = int(scan.min()), int(scan.max())
        s_span = s_max - s_min + 1
        f_span = f_max - f_min + 1
        if f_span * s_span < (1 << 62):
            g_packed = (field_id - f_min) * s_span + (scan - s_min)
            if n == 1 or bool((g_packed[1:] >= g_packed[:-1]).all()):
                g_change = g_packed[1:] != g_packed[:-1]
                group = np.empty(n, dtype=np.int64)
                group[0] = 0
                np.cumsum(g_change, out=group[1:])
                n_groups = int(group[-1]) + 1
            else:
                u_g, group = np.unique(g_packed, return_inverse=True)
                group = group.ravel()
                n_groups = len(u_g)
        else:
            groups_2d, group = np.unique(
                np.stack([field_id, scan], 1), axis=0, return_inverse=True
            )
            group = group.ravel()
            n_groups = len(groups_2d)

    slot = np.zeros(n, dtype=np.int64)
    if width != "inf":
        group_mono = n_groups == 1 or bool((group[1:] >= group[:-1]).all())
        if group_mono:
            cuts = np.flatnonzero(group[1:] != group[:-1]) + 1
            bounds = np.r_[0, cuts, n]
            for g in range(n_groups):
                lo, hi = int(bounds[g]), int(bounds[g + 1])
                t = time[lo:hi]
                if len(t) == 1 or bool((t[1:] >= t[:-1]).all()):
                    slot[lo:hi] = _monotonic_slots(t, width)
                elif width == "int":
                    slot[lo:hi] = np.unique(t, return_inverse=True)[1].ravel()
                else:
                    slot[lo:hi] = np.floor((t - t.min()) / width).astype(np.int64)
        else:
            for g in range(n_groups):
                rows = group == g
                t = time[rows]
                if len(t) == 1 or bool((t[1:] >= t[:-1]).all()):
                    slot[rows] = _monotonic_slots(t, width)
                elif width == "int":
                    slot[rows] = np.unique(t, return_inverse=True)[1].ravel()
                else:
                    slot[rows] = np.floor((t - t.min()) / width).astype(np.int64)

    sl_min, sl_max = int(slot.min()), int(slot.max())
    sl_span = sl_max - sl_min + 1
    if n_groups * sl_span < (1 << 62):
        k_packed = group * sl_span + (slot - sl_min)
        if n == 1 or bool((k_packed[1:] >= k_packed[:-1]).all()):
            k_change = k_packed[1:] != k_packed[:-1]
            inverse = np.empty(n, dtype=np.int64)
            inverse[0] = 0
            np.cumsum(k_change, out=inverse[1:])
            u_k = np.r_[k_packed[0], k_packed[1:][k_change]]
        else:
            u_k, inverse = np.unique(k_packed, return_inverse=True)
            inverse = inverse.ravel()
        uniq_g = u_k // sl_span
        uniq_s = (u_k % sl_span) + sl_min
    else:
        uniq_2d, inverse = np.unique(
            np.stack([group, slot], 1), axis=0, return_inverse=True
        )
        inverse = inverse.ravel()
        uniq_g, uniq_s = uniq_2d[:, 0], uniq_2d[:, 1]

    first = np.full(len(uniq_g), np.inf, dtype=np.float64)
    np.minimum.at(first, inverse, time)
    order = np.argsort(first, kind="stable")
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    return rank[inverse], [(int(uniq_g[i]), int(uniq_s[i])) for i in order]


def uvrange_keep(uvw, uvrange):
    """CASA's `uvrange` in metres on `sqrt(u^2 + v^2)`: `''` (all), `'>X'`,
    `'<X'`, `'X~Y'` (inclusive), optionally with an `m` suffix; several
    ranges joined by `,` are OR-ed."""
    uvw = np.asarray(uvw, float)
    uvdist = np.hypot(uvw[:, 0], uvw[:, 1])
    text = str(uvrange or "").strip()
    if not text:
        return np.ones(len(uvdist), bool)
    keep = np.zeros(len(uvdist), bool)
    for part in text.split(","):
        part = part.strip().lower()
        if part.endswith("lambda"):
            raise ValueError("uvrange in wavelengths is not supported; give metres")
        part = part.removesuffix("m").strip()
        if part.startswith(">"):
            keep |= uvdist > float(part[1:])
        elif part.startswith("<"):
            keep |= uvdist < float(part[1:])
        elif "~" in part:
            lo, hi = (float(x) for x in part.split("~"))
            keep |= (uvdist >= lo) & (uvdist <= hi)
        else:
            raise ValueError(f"unsupported uvrange {uvrange!r}")
    return keep


def _extension():
    from rang import core

    return core.extension()


def _floats(a, dtype=np.complex64):
    return np.ascontiguousarray(a, dtype).view(
        np.float32 if dtype == np.complex64 else np.float64
    )


@dataclass
class GainSolution:
    """One solved term: arrays over (interval, frequency bin, antenna, hand)."""

    gains: np.ndarray
    flags: np.ndarray
    snr: np.ndarray
    err: np.ndarray
    iterations: int
    converged_fraction: float
    refant_used: np.ndarray
    used_alternate_refant: bool
    blperant_ok: np.ndarray
    kernel_flags: np.ndarray
    settings: dict = field(default_factory=dict)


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
    freq_bin=None,
    calmode="ap",
    refant=0,
    refantmode="flex",
    minsnr=3.0,
    minblperant=4,
    positions=None,
    casa_rules=True,
    max_iterations=50,
    stop_criterion=1e-7,
    stop_fraction=0.99,
):
    """Solve one diagonal gain term on arrays (rows, chans, 4 correlations).

    `time_bin` maps rows to intervals (`solint_bins`), `freq_bin` channels to
    frequency bins (default one bin). `refant` is an index or a list
    (primary first). With `casa_rules`, CASA's `minblperant` (data of
    eliminated antennas flagged for the solve), `minsnr` (per hand) and
    reference antenna (`positions`, `(nant, 3)`, needed for `flex`
    alternates) are applied; otherwise QuartiCal's referencing to the
    primary refant. Autocorrelations are not used."""
    refants = _check(calmode, refantmode, refant, nant)
    raw = _kernel(
        data, model, weights, flag, flag_row, antenna1, antenna2, time_bin,
        nant=nant, freq_bin=freq_bin, calmode=calmode, refants=refants,
        minblperant=minblperant, casa_rules=casa_rules,
        max_iterations=max_iterations, stop_criterion=stop_criterion,
        stop_fraction=stop_fraction,
    )  # fmt: skip
    return _finish(
        raw, nant=nant, calmode=calmode, refants=refants, refantmode=refantmode,
        minsnr=minsnr, minblperant=minblperant, positions=positions,
        casa_rules=casa_rules, max_iterations=max_iterations,
        stop_criterion=stop_criterion, stop_fraction=stop_fraction,
    )  # fmt: skip


@dataclass
class DDSolution:
    """One direction-dependent term: gains (time bin, frequency bin, antenna,
    direction, hand) and their flags (1 hard-flagged)."""

    gains: np.ndarray
    flags: np.ndarray
    iterations: int
    converged_fraction: float
    # joint_lm only (else None): accepted steps per (time bin, frequency bin)
    accepted_steps: np.ndarray | None = None


@core_profile.timed("solve")
def solve_dd(
    data,
    models,
    weights,
    flag,
    flag_row,
    antenna1,
    antenna2,
    time_bin,
    *,
    nant,
    freq_bin=None,
    refant=0,
    pinned_directions=(),
    max_iterations=50,
    stop_criterion=1e-7,
    stop_fraction=0.99,
    calmode="ap",
    phase_last_direction_gain=True,
    direction_update="jacobi",
):
    """Solve one direction-dependent `diag_complex` term (task DD1,
    research/dd1-facet-gains.md): `models` is (rows, chans, directions, 4),
    one model per facet direction; the kernel is `core/src/cal/diag_dd.rs`
    (QuartiCal 0.2.7 with `G.direction_dependent=true`). `refant=None` leaves
    the gains unreferenced; `pinned_directions` as QuartiCal's
    `G.pinned_directions` (default here: none). No CASA rules.
    `calmode="p"` solves QuartiCal's `phase` term with the direction axis
    instead (DD3b, research/dd3b-flux-pin.md); `phase_last_direction_gain`
    keeps QuartiCal 0.2.7's use of the last direction's gain in every
    direction's `J^H r` (`False`: each direction's own).
    `direction_update="gauss-seidel"` updates the directions one after
    another, each from the residual after the ones before it (DD10,
    research/dd10-gs.md; `ap` only); `"joint_lm"` solves the directions
    jointly per antenna with Levenberg-Marquardt damping (DD17,
    research/dd17-joint-lm.md; `ap` only; `accepted_steps` then holds the
    accepted steps per time and frequency bin); the default `"jacobi"` is
    QuartiCal's update, unchanged."""
    if direction_update not in DIRECTION_UPDATES:
        raise ValueError(f"direction_update must be one of {sorted(DIRECTION_UPDATES)}")
    ext = _extension()
    data = np.asarray(data)
    nrow, nchan = data.shape[:2]
    models = np.asarray(models)
    if models.ndim != 4 or models.shape[:2] != (nrow, nchan) or models.shape[3] != 4:
        raise ValueError("models must be (rows, chans, directions, 4)")
    ndir = models.shape[2]
    time_bin = np.ascontiguousarray(time_bin, np.uint32)
    freq_bin = (
        np.zeros(nchan, np.uint32)
        if freq_bin is None
        else np.ascontiguousarray(freq_bin, np.uint32)
    )
    ntime = int(time_bin.max()) + 1 if nrow else 0
    nfreq = int(freq_bin.max()) + 1 if nchan else 0
    ngain = ntime * nfreq * nant * ndir
    gains = np.zeros(4 * ngain)
    flags = np.zeros(ngain, np.int8)
    accepted = np.zeros(ntime * nfreq, np.uint32)
    iterations, fraction = ext.cal_gain_solve_dd(
        nrow, nchan, ntime, nfreq, nant, ndir,
        _floats(data).ravel(),
        np.ascontiguousarray(weights, np.float32).ravel(),
        _floats(models).ravel(),
        np.ascontiguousarray(flag, np.uint8).ravel(),
        np.ascontiguousarray(flag_row, np.uint8).ravel(),
        np.ascontiguousarray(antenna1, np.uint32),
        np.ascontiguousarray(antenna2, np.uint32),
        time_bin, freq_bin, int(max_iterations), float(stop_criterion),
        float(stop_fraction), -1 if refant is None else int(refant),
        [int(d) for d in pinned_directions], gains, flags,
        KINDS[calmode], bool(phase_last_direction_gain),
        DIRECTION_UPDATES[direction_update],
        accepted,
    )  # fmt: skip
    return DDSolution(
        gains=gains.view(np.complex128).reshape(ntime, nfreq, nant, ndir, 2),
        flags=flags.reshape(ntime, nfreq, nant, ndir),
        iterations=int(iterations),
        converged_fraction=float(fraction),
        accepted_steps=(
            accepted.reshape(ntime, nfreq) if direction_update == "joint_lm" else None
        ),
    )


def _all_finite(data, model, weights):
    """Every value of the three arrays finite, by the core's parallel scan
    (`all_finite_f32`); None where the arrays are not C-contiguous
    complex64, complex64 and float32 (the caller then checks in NumPy)."""
    arrays = (data, model, weights)
    kinds = (np.complex64, np.complex64, np.float32)
    if not all(
        isinstance(a, np.ndarray) and a.dtype == k and a.flags.c_contiguous
        for a, k in zip(arrays, kinds, strict=True)
    ):
        return None
    from . import core

    ext = core.extension()
    return all(ext.all_finite_f32(a.reshape(-1).view(np.float32)) for a in arrays)


def finite_cells(data, model, weights, flag):
    """`(data, model, weights, flag)` with every non-finite data, model or
    weight cell flagged and zeroed. The diagonal and delay kernels have no
    non-finite guard: one NaN visibility made every solution NaN with its
    flag clear (research/correctness-audit-2026-11-13.md). solve.rs skips
    such cells, and this gives the same result as flagging them; finite
    inputs are returned unchanged (checked in parallel in the core first
    when the arrays are complex64, complex64 and float32;
    research/selfcal-fastest.md)."""
    return finite_cells_counted(data, model, weights, flag)[:4]


def finite_cells_counted(data, model, weights, flag, rows_off=None):
    """`finite_cells` and the number of cells it flagged that the solve
    would have used (issue #507): elements (row, channel, correlation) not
    flagged before, outside the rows `rows_off` (bool per row: FLAG_ROW and
    autocorrelations, which the kernels skip; None: none). 0 when every
    value is finite, with the arrays returned unchanged."""
    if _all_finite(data, model, weights):
        return data, model, weights, flag, 0
    bad = ~(np.isfinite(data) & np.isfinite(model) & np.isfinite(weights))
    if not bad.any():
        return data, model, weights, flag, 0
    new = bad & (np.broadcast_to(flag, bad.shape) == 0)
    if rows_off is not None:
        new &= ~np.asarray(rows_off, bool).reshape((-1,) + (1,) * (bad.ndim - 1))
    return (
        np.where(bad, np.complex64(0), data).astype(np.complex64),
        np.where(bad, np.complex64(0), model).astype(np.complex64),
        np.where(bad, np.float32(0), weights).astype(np.float32),
        np.ascontiguousarray(flag | bad.astype(np.uint8), np.uint8),
        int(np.count_nonzero(new)),
    )


NONFINITE = "nonfinite_cells"  # issue #507: the key in settings and records


def nonfinite_message(n, what):
    """The calibrate warning for `n` cells of `what` (issue #507)."""
    return (
        f"{what}: {n} unflagged data, model or weight cells (row, channel, "
        "correlation) that are not finite were flagged for the solve (issue #507)"
    )


def _note_nonfinite(settings, n):
    """`settings[NONFINITE] = n` when `n` is above 0: a solve of finite
    inputs keeps its settings as they were."""
    if n:
        settings[NONFINITE] = int(n)


def _check(calmode, refantmode, refant, nant):
    if calmode not in KINDS:
        raise ValueError(f"calmode must be one of {sorted(KINDS)}")
    if refantmode not in ("flex", "strict"):
        raise ValueError("refantmode must be 'flex' or 'strict'")
    refants = [int(r) for r in np.atleast_1d(refant)]
    if not refants or any(r < 0 or r >= nant for r in refants):
        raise ValueError("refant out of range")
    return refants


@core_profile.timed("solve")
def _kernel(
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
    freq_bin,
    calmode,
    refants,
    minblperant,
    casa_rules,
    max_iterations,
    stop_criterion,
    stop_fraction,
    trace=False,
):
    """`solve`'s kernel part, per interval: CASA's `minblperant`, then the
    solve with CASA's statistics. Returns a dict of the per-interval arrays
    (`gains`, `kernel_flags`, `snr`, `err`, `ok`) and `iterations`,
    `fraction`; with `trace` (task W3b) instead `(counts, error, ngains)`
    of the counted kernel (`rang.cal_chunks.replayed`)."""
    data = np.ascontiguousarray(data, np.complex64)
    nrow, nchan = data.shape[:2]
    model = np.ascontiguousarray(np.broadcast_to(model, data.shape), np.complex64)
    weights = np.ascontiguousarray(np.broadcast_to(weights, data.shape), np.float32)
    flag = np.ascontiguousarray(np.broadcast_to(flag, data.shape), np.uint8)
    a1 = np.ascontiguousarray(antenna1, np.uint32)
    a2 = np.ascontiguousarray(antenna2, np.uint32)
    flag_row = np.asarray(flag_row, bool) | (a1 == a2)
    data, model, weights, flag, nonfinite = finite_cells_counted(
        data, model, weights, flag, flag_row if flag_row.shape == (nrow,) else None
    )
    time_bin = np.asarray(time_bin, np.int64)
    freq_bin = (
        np.zeros(nchan, np.int64)
        if freq_bin is None
        else np.asarray(freq_bin, np.int64)
    )
    if nrow == 0 or nchan == 0:
        raise ValueError(f"no data to solve: {nrow} rows of {nchan} channels")
    for label, x in (
        ("antenna1", a1),
        ("antenna2", a2),
        ("flag_row", flag_row),
        ("time_bin", time_bin),
    ):
        if x.shape != (nrow,):
            raise ValueError(
                f"{label} must have one value per row ({nrow}), not {x.shape}"
            )
    # Longer is allowed: a frequency-averaged chunk keeps the full map.
    if freq_bin.ndim != 1 or len(freq_bin) < nchan:
        raise ValueError(f"freq_bin must have one value per channel ({nchan})")
    if time_bin.min() < 0 or freq_bin.min() < 0:
        raise ValueError("time_bin and freq_bin must not be negative")
    ntime, nfreq = int(time_bin.max()) + 1, int(freq_bin.max()) + 1
    # The kernel wants rows grouped by interval.
    order = np.argsort(time_bin, kind="stable")
    sorted_rows = lambda x: np.ascontiguousarray(x[order])
    data, model, weights, flag = (sorted_rows(x) for x in (data, model, weights, flag))
    a1, a2, flag_row, tb = (sorted_rows(x) for x in (a1, a2, flag_row, time_bin))
    flag_row = flag_row.astype(np.uint8)
    tb = tb.astype(np.uint32)
    fb = np.ascontiguousarray(freq_bin, np.uint32)
    ext = _extension()
    common = (
        nrow,
        nchan,
        ntime,
        nfreq,
        int(nant),
        _floats(data),
        weights,
        _floats(model),
        flag,
        flag_row,
        a1,
        a2,
        tb,
        fb,
    )
    ok = np.ones((ntime, nfreq, nant), bool)
    if casa_rules:
        out = np.empty(ntime * nfreq * nant, np.uint8)
        ext.cal_gain_minblperant(*common, int(minblperant), out)
        ok = out.reshape(ntime, nfreq, nant).astype(bool)
        bad = (
            ~ok[tb[:, None], fb[None, :], a1[:, None]]
            | ~ok[tb[:, None], fb[None, :], a2[:, None]]
        )
        flag = np.ascontiguousarray(flag | bad[..., None].astype(np.uint8))
        common = common[:8] + (flag,) + common[9:]
    ngain = ntime * nfreq * nant
    if trace:
        counts = np.zeros(2 * max(int(max_iterations), 1), np.uint64)
        n, error = ext.cal_gain_trace(
            *common,
            KINDS[calmode],
            int(max_iterations),
            float(stop_criterion),
            float(stop_fraction),
            -1 if casa_rules else refants[0],
            counts,
        )
        return counts[: 2 * n].reshape(-1, 2), error, ngain
    g = np.zeros(4 * ngain, np.float64)
    gf = np.zeros(ngain, np.int8)
    snr = np.zeros(2 * ngain, np.float32)
    err = np.zeros(2 * ngain, np.float32)
    iterations, fraction = ext.cal_gain_solve(
        *common,
        KINDS[calmode],
        int(max_iterations),
        float(stop_criterion),
        float(stop_fraction),
        -1 if casa_rules else refants[0],
        g,
        gf,
        snr,
        err,
    )
    return {
        "gains": g.view(np.complex128).reshape(ntime, nfreq, nant, 2),
        "kernel_flags": gf.reshape(ntime, nfreq, nant) != 0,
        "snr": snr.reshape(ntime, nfreq, nant, 2),
        "err": err.reshape(ntime, nfreq, nant, 2),
        "ok": ok,
        "iterations": int(iterations),
        "fraction": float(fraction),
        NONFINITE: nonfinite,
    }


def _assemble(parts, ntime, nfreq):
    """One `_kernel` dict over every interval from the dicts of chunks
    `(chunk, dict)` (task W3b); `iterations` and `fraction` left to the
    caller."""
    first = parts[0][1]
    out = {}
    for key in ("gains", "kernel_flags", "snr", "err", "ok"):
        shape = (ntime, nfreq, *first[key].shape[2:])
        out[key] = np.empty(shape, first[key].dtype)
        for c, d in parts:
            out[key][c.t0 : c.t1, c.f0 : c.f1] = d[key]
    out[NONFINITE] = sum(d.get(NONFINITE, 0) for _, d in parts)
    return out


def _finish(
    raw,
    *,
    nant,
    calmode,
    refants,
    refantmode,
    minsnr,
    minblperant,
    positions,
    casa_rules,
    max_iterations,
    stop_criterion,
    stop_fraction,
):
    """`solve`'s steps over all intervals at once: `minsnr` and CASA's
    reference antenna; returns the `GainSolution`."""
    gains, kernel_flags = raw["gains"], raw["kernel_flags"]
    snr, err, ok = raw["snr"], raw["err"], raw["ok"]
    iterations, fraction = raw["iterations"], raw["fraction"]
    ntime, nfreq = gains.shape[:2]
    flags = np.repeat(kernel_flags[..., None], 2, axis=-1)
    used = np.full(ntime, refants[0], np.int32)
    alternate = False
    if casa_rules:
        good = ~flags
        good &= snr > np.float32(minsnr)
        flags = ~good
        if positions is None:
            if refantmode == "flex":
                raise ValueError("refantmode='flex' needs the antenna positions")
            positions = np.zeros((nant, 3))
        # applyRefAnt per window: (time, antenna, par, chan) with the
        # frequency bins as channels.
        sol = np.ascontiguousarray(gains.transpose(0, 2, 3, 1))
        fl = np.ascontiguousarray(flags.transpose(0, 2, 3, 1).astype(np.uint8))
        used = np.zeros(ntime, np.int32)
        alternate = _extension().cal_gain_apply_refant(
            ntime,
            int(nant),
            2,
            nfreq,
            sol.view(np.float64).reshape(-1),
            fl.reshape(-1),
            np.ascontiguousarray(positions, np.float64).reshape(-1),
            refants,
            refantmode == "strict",
            used,
        )
        gains = sol.transpose(0, 3, 1, 2).copy()
        flags = fl.transpose(0, 3, 1, 2).astype(bool)
    return GainSolution(
        gains=gains,
        flags=flags,
        snr=snr,
        err=err,
        iterations=int(iterations),
        converged_fraction=float(fraction),
        refant_used=used,
        used_alternate_refant=bool(alternate),
        blperant_ok=ok,
        kernel_flags=kernel_flags,
        settings={
            "calmode": calmode,
            "refant": refants,
            "refantmode": refantmode,
            "minsnr": float(minsnr),
            "minblperant": int(minblperant),
            "casa_rules": bool(casa_rules),
            "max_iterations": int(max_iterations),
            "stop_criterion": float(stop_criterion),
            "stop_fraction": float(stop_fraction),
            **({NONFINITE: int(raw[NONFINITE])} if raw.get(NONFINITE) else {}),
        },
    )


def solution_times(time, time_bin, weights, flag, ntime):
    """CASA-style solution times: per interval the mean of its rows' TIME
    weighted by their unflagged parallel-hand weight (the plain mean of the
    rows where nothing is unflagged), and the interval's time span."""
    return times_from_row_weights(time, time_bin, row_weights(weights, flag), ntime)


def sigma_weights(sigma, shape):
    """`1/sigma^2` as float32 of `shape` (rows, channels, correlations), 0
    where sigma is not positive: the weights of a solve with pre-applied
    tables (CASA resets them from SIGMA). A per-row SIGMA (rows,
    correlations) is computed once per row and then copied to every channel
    rather than computed per channel: each value is the same element-wise
    expression of the same sigma, so the bytes are the same
    (research/k-parallel.md section 4)."""
    return sigma_weights_rows(sigma, shape)[0]


def _sigma_per_row(sigma):
    """For a 2-D per-row `SIGMA`, `(None, w)` where `w` is `(rows, correlations)`
    float32 `1 / sigma^2` before copying over channels; for a 3-D
    `SIGMA_SPECTRUM`, `(weights, None)` of `sigma`'s shape."""
    sigma = np.asarray(sigma, np.float64)
    with np.errstate(divide="ignore"):
        w = np.where(sigma > 0, 1.0 / sigma**2, 0.0).astype(np.float32)
    if sigma.ndim == 2:
        return None, w
    return w, None


def sigma_weights_rows(sigma, shape):
    """`sigma_weights` and, for a per-row SIGMA, its `(rows, correlations)`
    float32 values before the copy over the channels (else None): what
    `row_weights` takes as `per_row` (issue #517)."""
    weights, per_row = _sigma_per_row(sigma)
    if weights is None:
        return over_channels(per_row, shape), per_row
    return weights, None


def _over_channels(values, shape):
    """`over_channels` as main wrote it (the reference of the tests)."""
    return np.broadcast_to(values[:, None, :], shape).copy()


def over_channels(values, shape):
    """A new array of `shape` (rows, channels, correlations) holding the
    per-row `values` (rows, correlations) in every channel
    (`_over_channels`). Issue #517: a row's four float32 (or two float64)
    values are 16 bytes, written as one element per channel through a
    16-byte view instead of a four-element inner loop per channel; a copy
    of the same bytes."""
    values = np.asarray(values)
    wide = _WIDE.get((values.dtype.str, values.shape[-1] if values.ndim == 2 else 0))
    if (
        wide is None
        or len(shape) != 3
        or values.shape != (shape[0], shape[2])
        or not values.flags.c_contiguous
        or 0 in shape
    ):
        return _over_channels(values, shape)
    out = np.empty(shape, values.dtype)
    out.reshape(shape[0], shape[1] * shape[2]).view(wide)[:] = values.view(wide)
    return out


# `over_channels`: (dtype, correlations) -> a 16-byte dtype whose copy moves
# the bytes untouched (a void).
_WIDE = {("<f4", 4): np.dtype("V16"), ("<f8", 2): np.dtype("V16")}

# The cells (row x chan) of one hand `_row_weights_blocked` and
# `model_divided` take at a time (issue #517), as `FREQUENCY_AVERAGE_CELLS`:
# the double-precision temporaries stay in the cache.
ROW_BLOCK_CELLS = 1 << 16


def row_weights(weights, flag, per_row=None, skip=None):
    """Per row the unflagged parallel-hand weight summed over its channels
    (`solution_times`; task W3b computes it per chunk of whole rows).

    Issue #517. `skip` (rows, bool): those rows count as wholly flagged, as
    if OR-ed into `flag`. `per_row` (rows, correlations; float32): `weights`
    is these values in every channel (`over_channels`); the sum of a row's
    hand is then its value times its unflagged channels
    (`_row_weights_counted`), the same float64 as the sum, without a pass
    over the weights. Else the sums are main's (`_row_weights`) in blocks
    of rows; a row's sum does not depend on the other rows."""
    if per_row is not None:
        got = _row_weights_counted(per_row, flag, skip)
        if got is not None:
            return got
    if skip is not None:
        flag = np.asarray(flag, bool) | np.asarray(skip, bool)[:, None, None]
    return _row_weights_blocked(weights, flag)


def _row_weights(weights, flag):
    """`row_weights` as main wrote it (the reference of the tests)."""
    # Per hand, not over all four correlations (research/selfcal-fastest.md):
    # the same values summed in the same order, without the float64 copy of
    # the cross hands.
    f, w = np.broadcast_arrays(np.asarray(flag, bool), np.asarray(weights))

    def hand(k):
        return np.where(f[..., k], 0.0, np.asarray(w[..., k], float)).sum(1)

    return hand(0) + hand(3)


def _row_weights_blocked(weights, flag):
    """`_row_weights` in blocks of rows of `ROW_BLOCK_CELLS` cells."""
    f, w = np.broadcast_arrays(np.asarray(flag, bool), np.asarray(weights))
    if f.ndim != 3:
        return _row_weights(weights, flag)
    step = max(1, ROW_BLOCK_CELLS // max(1, f.shape[1]))
    if f.shape[0] <= step:
        return _row_weights(w, f)
    return np.concatenate(
        [
            _row_weights(w[b : b + step], f[b : b + step])
            for b in range(0, f.shape[0], step)
        ]
    )


# `_row_weights_counted`: the most channels for which a count times a
# float32 is exact in float64 (24 + 29 bits of significand).
_COUNTED_CHANNELS = 1 << 29


def _row_weights_counted(per_row, flag, skip=None):
    """`row_weights` of weights that are `per_row` (rows, correlations) in
    every channel, from the unflagged channels counted per row and hand;
    None when that is not known to give the sum's bits.

    The sum adds, in some order, `n` copies of a float32 `v` and zeros (the
    flagged cells). Every partial sum is `k v` with `k <= n < 2^29`: at most
    53 significant bits, so exact in float64 in any order, and the result is
    `n v`, which the product gives exactly. Not taken (None): weights other
    than float32; a hand with a NaN, an infinity (the NaN's bits) or a
    negative zero (the zero's sign)."""
    v = np.asarray(per_row)
    f = np.asarray(flag)
    if (
        v.dtype != np.float32
        or f.dtype != np.bool_
        or v.ndim != 2
        or f.ndim != 3
        or v.shape[1] < 4
        or f.shape != (v.shape[0], f.shape[1], v.shape[1])
        or f.shape[1] >= _COUNTED_CHANNELS
    ):
        return None
    out = None
    for k in PARALLEL_HANDS:
        vk = v[:, k].astype(np.float64)
        if not np.isfinite(vk).all() or np.signbit(vk[vk == 0]).any():
            return None
        n = f.shape[1] - _count_true(f, k)
        if skip is not None:
            n = np.where(np.asarray(skip, bool), 0, n)
        # `n v`, and the sum's +0.0 where nothing is unflagged (0 times a
        # negative value is -0.0).
        hand = np.where(n > 0, n * vk, 0.0)
        out = hand if out is None else out + hand
    return out


def _count_true(flag, k):
    """Per row the number of True cells of correlation `k` of a bool
    `(rows, channels, correlations)` array."""
    return np.count_nonzero(flag[..., k], axis=1)


def times_from_row_weights(time, time_bin, row_w, ntime):
    """`solution_times` from the rows' weights (`row_weights`)."""
    time = np.asarray(time, float)
    centre = np.zeros(ntime)
    span = np.zeros(ntime)
    for t in range(ntime):
        rows = np.asarray(time_bin) == t
        if not rows.any():
            continue
        tw = row_w[rows]
        centre[t] = (
            np.average(time[rows], weights=tw) if tw.sum() > 0 else time[rows].mean()
        )
        span[t] = time[rows].max() - time[rows].min()
    return centre, span


def _ms_columns(ms, names, rows=None):
    """Columns `names` of `rows` (default all), reading only those rows
    (task W3, research/w3-chunking.md: equal to indexing whole columns)."""
    from . import core_chunks

    with core_ms.open_table(ms) as t:
        if rows is None:
            return {n: t.getcol(n) for n in names}
        return {n: core_chunks.read_rows(t, n, rows) for n in names}


def _scan_keep(ms, scan, keep):
    """`keep` AND the rows whose SCAN_NUMBER is in `scan` (CASA's `scan`
    selection as a list of numbers; None keeps `keep`; task C2e)."""
    if scan is None:
        return keep
    if hasattr(scan, "keep"):  # a term's scan/timerange (issue #74, rang.cal_select)
        return scan.keep(ms, keep)
    with core_ms.open_table(ms) as t:
        numbers = np.asarray(t.getcol("SCAN_NUMBER"))
    return keep & np.isin(numbers, [int(s) for s in np.atleast_1d(scan)])


def _weight_columns(weight_column):
    """The weight column to read: none for unit weights (task C2e)."""
    return [] if weight_column is None else [weight_column]


def _weights(c, weight_column, shape):
    """The solve weights read from `weight_column` (task C2e): None gives 1
    everywhere (rang-core's `data.weights: uniform`), a (row, corr) column
    such as WEIGHT is repeated over the channels, and a (row, chan, corr)
    column is returned as read."""
    return _weights_rows(c, weight_column, shape)[0]


def _weights_rows(c, weight_column, shape):
    """`_weights` and, when the weights are the same in every channel (unit
    weights, a (row, corr) column), their `(rows, correlations)` float32
    values (else None): `row_weights`'s `per_row` (issue #517)."""
    if weight_column is None:
        return np.ones(shape, np.float32), np.ones((shape[0], shape[2]), np.float32)
    w = c[weight_column]
    if np.ndim(w) == 2:
        rows = np.ascontiguousarray(w, np.float32)
        # The values cast to float32 and then copied: the bytes of the cast
        # of the copy (main's order).
        return over_channels(rows, shape), rows
    return w, None


def _pack_pre_apply(tables, interp, nant, field_id=0, solved="G"):
    """Pre-pack the lower (data-correcting) and upper (model-corrupting)
    `cal_apply` term arrays once for `(tables, interp, nant, field_id,
    solved)`: returns `(lower_packed, upper_packed)`, each a packed dict or
    `None` when that side has no table."""
    if not tables:
        return None, None
    lower = [
        i
        for i, t in enumerate(tables)
        if TYPE_ORDER.index(t.kind) < TYPE_ORDER.index(solved)
    ]
    upper = [i for i in range(len(tables)) if i not in lower]
    interp = cal_apply._interps(tables, interp)
    nant = int(nant)
    lower_packed = (
        cal_apply.pack(
            [tables[i] for i in lower],
            nant,
            field_id=field_id,
            interp=[interp[i] for i in lower],
        )
        if lower
        else None
    )
    upper_packed = (
        cal_apply.pack(
            [tables[i] for i in upper],
            nant,
            field_id=field_id,
            interp=[interp[i] for i in upper],
        )
        if upper
        else None
    )
    return lower_packed, upper_packed


def _apply_packed_terms(
    data,
    flag,
    time,
    a1,
    a2,
    freq_f64,
    nant,
    packed,
    *,
    direction="correct",
    channels=None,
):
    """Run `rang._core.cal_apply` on pre-packed table arrays, matching
    `cal_apply.apply` bit for bit on both whole-band and sliced `channels`."""
    if direction not in cal_apply.DIRECTIONS:
        raise ValueError(f"direction must be one of {sorted(cal_apply.DIRECTIONS)}")
    data = np.ascontiguousarray(data, np.complex64)
    if data.ndim != 3 or data.shape[2] != 4:
        raise ValueError("data must be (row, chan, 4)")
    flag = np.asarray(flag, bool)
    if flag.shape == data.shape and flag.flags.c_contiguous:
        flag = flag.view(np.uint8)
    else:
        flag = np.ascontiguousarray(np.broadcast_to(flag, data.shape), np.uint8)
    first = 0
    if channels is not None:
        first, stop, step = channels.indices(len(freq_f64))
        if step != 1 or stop - first != data.shape[1]:
            raise ValueError(
                "channels must be a unit-step slice of the data's channels"
            )
    out = np.empty_like(data)
    out_flag = np.empty(data.shape, bool)
    cal_apply.extension().cal_apply(
        data,
        flag,
        np.ascontiguousarray(time, np.float64),
        np.ascontiguousarray(a1, np.uint32),
        np.ascontiguousarray(a2, np.uint32),
        np.ascontiguousarray(freq_f64, np.float64),
        int(nant),
        packed["kind"],
        packed["time_interp"],
        packed["freq_interp"],
        packed["npar"],
        packed["k_ref_freq"],
        packed["slot_start"],
        packed["slot_offset"],
        packed["slot_time"],
        packed["param_offset"],
        packed["params"],
        packed["flag_offset"],
        packed["term_flags"],
        packed["freq_offset"],
        packed["sol_freq"],
        cal_apply.DIRECTIONS[direction],
        0,
        out,
        out_flag.view(np.uint8),
        int(first),
    )
    return out, out_flag


def _pre_apply_packed(
    data, model, flag, time, a1, a2, freq_f64, nant, pre_packed, *, channels=None
):
    """`_pre_apply` on `(lower_packed, upper_packed)` from `_pack_pre_apply`."""
    lower_packed, upper_packed = pre_packed
    if lower_packed is None and upper_packed is None:
        return data, model, flag
    time_f64 = np.ascontiguousarray(time, np.float64)
    a1_u32 = np.ascontiguousarray(a1, np.uint32)
    a2_u32 = np.ascontiguousarray(a2, np.uint32)
    if lower_packed is not None:
        data, flag = _apply_packed_terms(
            data,
            flag,
            time_f64,
            a1_u32,
            a2_u32,
            freq_f64,
            nant,
            lower_packed,
            channels=channels,
        )
    if upper_packed is not None:
        model, flag = _apply_packed_terms(
            model,
            flag,
            time_f64,
            a1_u32,
            a2_u32,
            freq_f64,
            nant,
            upper_packed,
            direction="corrupt",
            channels=channels,
        )
    return data, model, flag


def _pre_apply(
    data, model, flag, time, a1, a2, freq, tables, interp, nant, field_id=0, solved="G",
    channels=None,
):  # fmt: skip
    """Pre-apply `tables` as CASA does for a solve of type `solved` (G, or K
    for `rang.cal_delay`): lower types correct the data, the others corrupt
    the model. `channels` (a slice of `freq`, the whole band): the arrays
    hold only those channels (`rang.cal_apply.apply`)."""
    lower = [
        i
        for i, t in enumerate(tables)
        if TYPE_ORDER.index(t.kind) < TYPE_ORDER.index(solved)
    ]
    upper = [i for i in range(len(tables)) if i not in lower]
    interp = cal_apply._interps(tables, interp)
    if lower:
        data, f = cal_apply.apply(
            data,
            flag,
            time,
            a1,
            a2,
            freq,
            [tables[i] for i in lower],
            interp=[interp[i] for i in lower],
            nant=nant,
            field_id=field_id,
            channels=channels,
        )
        # `apply` returns the input flags OR the tables' (issue #517: no
        # second OR here).
        flag = f
    if upper:
        model, f = cal_apply.apply(
            model,
            flag,
            time,
            a1,
            a2,
            freq,
            [tables[i] for i in upper],
            interp=[interp[i] for i in upper],
            direction="corrupt",
            nant=nant,
            field_id=field_id,
            channels=channels,
        )
        flag = f
    return data, model, flag


def calwt_factor(tables, interp, solved, time, a1, a2, nant, field_id=0):
    """CASA's `calwt` factor of a solve of type `solved` (task
    calwt-terms, research/calwt-terms.md section 2): float64 `(row, 4)`
    from the pre-applied tables that correct the data (a lower VisCal type,
    as `_pre_apply`), by `rang.cal_apply.calwt_scale`."""
    lower = [
        i
        for i, t in enumerate(tables)
        if TYPE_ORDER.index(t.kind) < TYPE_ORDER.index(solved)
    ]
    if not lower:
        return np.ones((len(time), 4))
    interp = cal_apply._interps(tables, interp)
    return cal_apply.calwt_scale(
        time, a1, a2, [tables[i] for i in lower], nant=nant, field_id=field_id,
        interp=[interp[i] for i in lower],
    )  # fmt: skip


def _calwt_time_table(tables, interp, solved, ut, nant, field_id=0):
    """Per-(unique TIME `ut`, antenna, hand) `calcWtScale` products `(ut, scale)`
    for a field (issue #543): `scale` has shape `(len(ut), nant, 2)` float64,
    evaluated in one `calwt_factor` call against an unpopulated reference
    antenna `ref >= nant` (`wt_scale == 1.0`, so `sp[h] * 1.0 == sp[h]` bit
    for bit in IEEE-754)."""
    if not len(ut) or nant <= 0:
        return None
    ref = max(
        int(nant),
        max(
            (
                int(np.max(t.column("ANTENNA1"))) + 1
                for t in tables
                if len(t.column("ANTENNA1"))
            ),
            default=0,
        ),
    )
    tt = np.repeat(ut, nant)
    aa = np.tile(np.arange(nant, dtype=np.uint32), len(ut))
    rr = np.full(len(tt), ref, dtype=np.uint32)
    pair = calwt_factor(tables, interp, solved, tt, aa, rr, ref + 1, field_id)
    return np.ascontiguousarray(pair[:, (0, 2)].reshape(len(ut), nant, 2))


def _calwt_from_memo(memo, pos, a1, a2):
    """Row `(len(pos), 4)` float64 `calwt` factors from `(inv, scale)`."""
    inv, scale = memo
    if scale is None:
        return np.ones((len(pos), 4))
    tidx = inv[pos]
    sp = scale[tidx, np.asarray(a1)]
    sq = scale[tidx, np.asarray(a2)]
    out = np.empty((len(pos), 4), np.float64)
    out[:, 0] = sp[:, 0] * sq[:, 0]
    out[:, 1] = sp[:, 0] * sq[:, 1]
    out[:, 2] = sp[:, 1] * sq[:, 0]
    out[:, 3] = sp[:, 1] * sq[:, 1]
    return out


META_COLUMNS = (
    "TIME",
    "SCAN_NUMBER",
    "FIELD_ID",
    "ANTENNA1",
    "ANTENNA2",
    "UVW",
    "FLAG_ROW",
)


def _model_rows(model, pos, n):
    """The model of field rows `pos`: `model` an array over the field's `n`
    rows (or a broadcast view), or a callable of the positions (task W3b)."""
    if callable(model):
        return model(pos)
    model = np.asarray(model)
    if len(pos) == n and (n == 0 or (pos[0] == 0 and pos[-1] == n - 1)):
        return model
    return model[pos]


class _Field:
    """The rows of one solve on one field (task W3b,
    research/w3b-chainchunks.md): the row metadata read whole, the cell
    columns (data, flags, weights or SIGMA, model) read and pre-applied per
    chunk by `prepare`, which also gives each row's weight sum for the
    solution times (`row_weights`). `rang.cal_gain`, `rang.cal_delay` and
    `rang.cal_bandpass` read through it."""

    def __init__(
        self, ms, rows, *, data_column, model, model_column, weight_column,
        sigma_column, tables, interp, nant, field_id, solved, freq, uvrange,
        solve_calwt=False,
    ):  # fmt: skip
        self.ms, self.rows = ms, rows
        self.meta = _ms_columns(ms, META_COLUMNS, rows)
        self.flag_row = np.asarray(self.meta["FLAG_ROW"], bool) | ~uvrange_keep(
            self.meta["UVW"], uvrange
        )
        self.auto = self.meta["ANTENNA1"] == self.meta["ANTENNA2"]
        # Issue #477: with pre-applied tables the weights are SIGMA's
        # (`prepare`), so the weight column is not read at all.
        self.cells = ["FLAG", data_column]
        if not tables:
            self.cells += _weight_columns(weight_column)
        if model is None:
            self.cells.append(model_column)
        if tables:
            self.cells.append(sigma_column)
        self.data_column, self.model, self.model_column = (
            data_column,
            model,
            model_column,
        )
        self.weight_column, self.sigma_column = weight_column, sigma_column
        self.tables, self.interp, self.nant = tables, interp, nant
        self.field_id, self.solved, self.freq = field_id, solved, freq
        self._freq_f64 = np.ascontiguousarray(freq, np.float64)
        self._pre_packed = None
        # Task A3 (`calibrate.casa_phase_weights`): `prepare` divides the
        # parallel hands by the model (`model_divided`).
        self.model_divided = False
        # Task calwt-terms (`calibrate.k_calwt`, `g_calwt`, `gpol_calwt`):
        # `prepare` scales the weights by CASA's `calwt` factor, memoised once
        # per unique field TIME (issue #543).
        self.solve_calwt = bool(solve_calwt)
        self._calwt_memo = None

    def _pre_packed_terms(self):
        if self._pre_packed is None:
            self._pre_packed = _pack_pre_apply(
                self.tables, self.interp, self.nant, self.field_id, self.solved
            )
        return self._pre_packed

    def _solve_calwt_rows(self, pos):
        m = self.meta
        if self._calwt_memo is None:
            ut, inv = np.unique(np.asarray(m["TIME"], float), return_inverse=True)
            scale = _calwt_time_table(
                self.tables, self.interp, self.solved, ut, self.nant, self.field_id
            )
            self._calwt_memo = (inv, scale)
        return _calwt_from_memo(
            self._calwt_memo, pos, m["ANTENNA1"][pos], m["ANTENNA2"][pos]
        )

    def prepare(self, pos, c, chans=None):
        """The arrays of field rows `pos` from their cell columns `c`, as
        the one-call solve computes them. `chans` (a slice): the cell
        columns hold only those channels, and so do the arrays
        (research/sliced-read.md); `row_w` then covers those channels
        only."""
        m = self.meta
        data = c[self.data_column]
        if self.model is None:
            mdl = c[self.model_column]
        else:
            mdl = _model_rows(self.model, pos, len(self.rows))
            if chans is not None:
                mdl = np.asarray(mdl)[:, chans]
        flag = np.asarray(c["FLAG"], bool)
        if self.tables:
            data, mdl, flag = _pre_apply_packed(
                data,
                mdl,
                flag,
                m["TIME"][pos],
                m["ANTENNA1"][pos],
                m["ANTENNA2"][pos],
                self._freq_f64,
                self.nant,
                self._pre_packed_terms(),
                channels=chans,
            )
            weights, per_row = _sigma_per_row(c[self.sigma_column])
            if self.solve_calwt:
                # After the SIGMA reset, before the row weights (solution
                # times), the model division and any average; for a 2-D SIGMA,
                # scale `per_row` before copying over the channels once.
                f = self._solve_calwt_rows(pos).astype(np.float32)
                if per_row is not None:
                    per_row = per_row * f
                else:
                    weights = weights * f[:, None, :]
            if weights is None:
                weights = over_channels(per_row, data.shape)
        else:
            weights, per_row = _weights_rows(c, self.weight_column, data.shape)
        # Issue #517: the rows' own flags as `skip`, not OR-ed into a copy
        # of the cell flags, and weights known per row not summed per cell.
        row_w = row_weights(
            weights, flag, per_row=per_row, skip=self.flag_row[pos] | self.auto[pos]
        )
        if self.model_divided:
            # After the pre-applies and P, before any average; the row
            # weights (solution times) stay those of the undivided data.
            data, mdl, weights, flag = model_divided(data, mdl, weights, flag)
        return {
            "data": data,
            "model": mdl,
            "weights": weights,
            "flag": flag,
            "row_w": row_w,
        }

    def solution_times(self, time_bin, row_w, ntime):
        return times_from_row_weights(self.meta["TIME"], time_bin, row_w, ntime)

    def averaged(self, time_bin, psi=None):
        """The field's rows averaged within the intervals `time_bin` (task
        E2, `rang.cal_chunks.Average`). `psi` (task xf-avg-fix, rad per
        field row): P's angles of a P-rotated model; no average then holds
        two scans or more than `cal_chunks.PSI_TOL_DEG` of them."""
        from . import cal_chunks

        m = self.meta
        group = (
            None
            if psi is None
            else cal_chunks.psi_groups(time_bin, m["SCAN_NUMBER"], psi)
        )
        return cal_chunks.Average(
            time_bin, m["ANTENNA1"], m["ANTENNA2"], self.flag_row | self.auto, group
        )

    def scans(self, time_bin, ntime):
        return np.array(
            [self.meta["SCAN_NUMBER"][time_bin == t].min() for t in range(ntime)]
        )


# The cells (row x chan x corr) `frequency_averaged` takes at a time (issue
# #513): its double-precision temporaries (the masked weights and the
# weighted data and model, 8 + 16 + 16 bytes a cell) then stay in the cache
# instead of being three arrays of the chunk's size. The fastest of 2^12 to
# 2^22 on nash (research/results/df-rest-513/micro.log).
FREQUENCY_AVERAGE_CELLS = 1 << 14


def frequency_averaged(data, model, weights, flag):
    """CASA's frequency pre-averaging of a G-type solve (task E2,
    `calibrate.average_freq`): `(row, chan, corr)` data and model become one
    channel, the weighted means over each row's and correlation's unflagged
    channels (weights the solve's), the weight their sum; a cell with no
    unflagged weight has data and model 0, and is flagged only when every
    channel is (issue #537). Returns `(data, model, weights, flag)` of
    shape `(row, 1, corr)`.

    Issue #513: computed in blocks of rows of `FREQUENCY_AVERAGE_CELLS`
    cells. A row's sums do not depend on the other rows, so the result is
    that of the whole array at once (`_frequency_averaged`), bit for bit."""
    shape = np.shape(data)
    step = max(1, FREQUENCY_AVERAGE_CELLS // max(1, int(np.prod(shape[1:]))))
    if len(shape) != 3 or shape[0] <= step:
        return _frequency_averaged(data, model, weights, flag)
    data = np.asarray(data)
    model = np.broadcast_to(np.asarray(model), shape)
    weights = np.broadcast_to(np.asarray(weights), shape)
    flag = np.broadcast_to(np.asarray(flag, bool), shape)
    out = (shape[0], 1, shape[2])
    d = np.empty(out, np.complex64)
    mdl = np.empty(out, np.complex64)
    sw = np.empty(out, np.float32)
    fl = np.empty(out, bool)
    for b in range(0, shape[0], step):
        s = slice(b, b + step)
        d[s], mdl[s], sw[s], fl[s] = _frequency_averaged(
            data[s], model[s], weights[s], flag[s]
        )
    return d, mdl, sw, fl


def _frequency_averaged(data, model, weights, flag):
    """`frequency_averaged` of the whole arrays at once (the reference of
    the tests)."""
    flag = np.broadcast_to(np.asarray(flag, bool), np.shape(data))
    w = np.where(flag, 0.0, np.asarray(weights, np.float64))
    w = np.broadcast_to(w, np.shape(data))
    sw = w.sum(axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = np.where(sw > 0, (w * data).sum(axis=1, keepdims=True) / sw, 0)
        mdl = np.where(sw > 0, (w * model).sum(axis=1, keepdims=True) / sw, 0)
    # Issue #537: flagged only where every channel is; a cell whose
    # unflagged channels all weigh 0 stays unflagged at weight 0, as CASA's
    # G-type pre-averaging keeps it (and as the unaveraged solve sees it).
    return (
        d.astype(np.complex64),
        mdl.astype(np.complex64),
        sw.astype(np.float32),
        flag.all(axis=1, keepdims=True),
    )


def model_divided(data, model, weights, flag):
    """CASA's `VisEquation::divideCorrByModel` on the parallel hands (task
    A3, `calibrate.casa_phase_weights`, research/e2b-misses.md 9.26): where
    a cell is unflagged and its model non-zero, the data become `R / M`
    (in double precision, as CASA), the weight `w |M|^2` and the model 1;
    every other cell is flagged with weight 0 (CASA zeroes flagged weights).
    The cross
    hands are returned unchanged (the `phase` kernel does not use them, and
    a flagged cross hand would drop the whole cell). Returns new `(data,
    model, weights, flag)` arrays of the data's shape.

    Issue #569 (after #517): computed in place on the copied C-contiguous
    arrays by `rang._core.cal_model_divided`, matching `_model_divided` bit
    for bit at every thread count."""
    shape = np.shape(data)
    data = np.array(data, np.complex64, order="C", copy=True)
    model = np.array(np.broadcast_to(model, shape), np.complex64, order="C", copy=True)
    weights = np.array(
        np.broadcast_to(weights, shape), np.float32, order="C", copy=True
    )
    flag = np.array(np.broadcast_to(flag, shape), bool, order="C", copy=True)
    if not shape or shape[-1] != 4:
        _divide_hands(data, model, weights, flag)
        return data, model, weights, flag
    ncell = data.size // 4
    if ncell:
        _extension().cal_model_divided(
            ncell,
            data.view(np.float32).reshape(-1),
            model.view(np.float32).reshape(-1),
            weights.reshape(-1),
            flag.view(np.uint8).reshape(-1),
        )
    return data, model, weights, flag


def _model_divided(data, model, weights, flag):
    """`model_divided` of the whole arrays at once (the reference of the
    tests)."""
    shape = np.shape(data)
    data = np.array(data, np.complex64)
    model = np.array(np.broadcast_to(model, shape), np.complex64)
    weights = np.array(np.broadcast_to(weights, shape), np.float32)
    flag = np.array(np.broadcast_to(flag, shape), bool)
    _divide_hands(data, model, weights, flag)
    return data, model, weights, flag


def _divide_hands(data, model, weights, flag):
    """`model_divided` in place on arrays of its dtypes (main's loop)."""
    for c in PARALLEL_HANDS:
        m = model[..., c].astype(np.complex128)
        a2 = m.real**2 + m.imag**2
        ok = ~flag[..., c] & (a2 > 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            x = data[..., c].astype(np.complex128) / np.where(ok, m, 1)
        data[..., c] = np.where(ok, x, data[..., c])
        weights[..., c] = np.where(ok, weights[..., c] * a2.astype(np.float32), 0)
        flag[..., c] |= ~ok
        model[..., c] = np.where(ok, np.complex64(1), model[..., c])


# `casa_phase_weights` value of `calibrate.phase_least_squares` (issue #428).
LEAST_SQUARES = "least_squares"


def phase_only(data, model, weights, flag, power=2):
    """CASA's `SolveDataBuffer::enforceAPonData('P')` on the parallel hands
    of model-divided, averaged data (task A3): each unflagged datum of
    non-zero amplitude is divided by its amplitude and its weight
    multiplied by the amplitude squared; the model of an unflagged cell is
    set to exactly 1 (an average of ones). Cross hands unchanged. Returns
    new `(data, model, weights)`.

    `power=1` (issue #428, `calibrate.phase_least_squares`,
    research/phase-lsq-428.md): the weight is multiplied by the amplitude
    itself, so that the datum Y = X/W of weight W gets weight |X|, on which
    the phase kernel minimises the weighted least-squares cost (DDECal's
    phase-only objective, research/lofar-l0.md section 8)."""
    data = np.array(data, np.complex64)
    model = np.array(np.broadcast_to(model, np.shape(data)), np.complex64)
    weights = np.array(np.broadcast_to(weights, np.shape(data)), np.float32)
    flag = np.broadcast_to(np.asarray(flag, bool), np.shape(data))
    for c in PARALLEL_HANDS:
        x = data[..., c].astype(np.complex128)
        amp = np.abs(x)
        ok = ~flag[..., c] & (amp > 0)
        data[..., c] = np.where(ok, x / np.where(ok, amp, 1), x)
        scale = amp**2 if power == 2 else amp
        weights[..., c] = np.where(
            ok, weights[..., c] * scale.astype(np.float32), weights[..., c]
        )
        model[..., c] = np.where(~flag[..., c], np.complex64(1), model[..., c])
    return data, model, weights


def _solve_gain_field(
    fld, tb, *, nchan, per_channel, budget, what, freq_bin=None, average=False,
    average_freq=False, average_psi=None, casa_phase_weights=False, stream=False,
    average_cache=None, **opts,
):  # fmt: skip
    """`solve` on the rows of `fld` (`_Field`) with interval index `tb`, in
    chunks of whole intervals under `budget` (task W3b; None: one call),
    the stop test replayed (`rang.cal_chunks.replayed`). `per_channel`: one
    frequency bin per channel (B); otherwise `freq_bin` per channel (task
    C5: channel chunks of a self-calibration term, each chunk of the solve
    holding every channel) or one bin. `average` (task E2,
    `calibrate.average_time`): solve on the rows averaged in time within
    each interval (`rang.cal_chunks.Average`; `average_psi`, task
    xf-avg-fix: P's angles per row of a P-rotated model, `_Field.averaged`).
    `average_freq` (task E2,
    `calibrate.average_freq`): each chunk's data and model averaged over its
    channels first (`frequency_averaged`, CASA's estimator for G-type
    solves); one frequency bin only. `casa_phase_weights` (task A3,
    `calibrate.casa_phase_weights`, research/e2b-misses.md 9.26; needs
    `average_freq` and `fld.model_divided`, which `prepare` applies): after
    the averages, `phase_only`, CASA's estimator for calmode `p`.
    `stream` (issue #34, research/selfcal-memory.md; QuartiCal rules, no
    averages, one frequency bin per `freq_bin`): `"auto"` streams the solve
    (`rang.cal_stream`, the same solution, `snr` and `err` NaN) when one
    solution interval does not fit `budget`, True always, False never.
    `average_cache` (a
    `cal_chunks.AverageCache`, issue #50, research/selfcal-io.md; with
    `average`, no pre-applies): the averaged chunks read through it, the
    same arrays from fewer reads. Returns `(GainSolution, row weights)`."""
    import contextlib
    import dataclasses

    from . import cal_chunks, core_chunks

    nant = opts["nant"]
    refants = _check(opts["calmode"], opts["refantmode"], opts["refant"], nant)
    if average_freq and (per_channel or freq_bin is not None):
        raise ValueError("average_freq needs one frequency bin")
    if casa_phase_weights and not (average_freq and fld.model_divided):
        raise ValueError("casa_phase_weights needs average_freq and model-divided rows")
    if per_channel:
        freq_bin = np.arange(nchan)
    elif freq_bin is not None:
        freq_bin = np.asarray(freq_bin, np.int64)
    m = fld.meta
    avg = None
    if average:
        avg = fld.averaged(tb, average_psi)
        chunks, block = cal_chunks.plan(
            avg.time_bin, nchan, 4, budget, per_channel=per_channel, what=what,
            average=avg,
        )  # fmt: skip
        flag_row, ant1, ant2, bins = (
            avg.flag_row,
            avg.antenna1,
            avg.antenna2,
            avg.time_bin,
        )
        if average_cache is not None:
            if (
                fld.tables
                or fld.model_divided
                or not (fld.model is None or callable(fld.model))
            ):
                raise ValueError(
                    "average_cache: no pre-applies, a model column or callable"
                )
            average_cache.begin(
                fld.data_column,
                fld.model_column if fld.model is None else None,
                len(chunks),
            )
    elif average_cache is not None:
        raise ValueError("average_cache needs average")
    else:
        streamable = stream and not (
            per_channel
            or average_freq
            or casa_phase_weights
            or fld.model_divided
            or opts["casa_rules"]
        )
        if stream and not streamable:
            raise ValueError("stream: QuartiCal rules on unaveraged rows only")
        try:
            chunks, block = cal_chunks.plan(
                tb, nchan, 4, budget, per_channel=per_channel, what=what
            )
        except core_chunks.MemoryLimitError:
            if not streamable:
                raise
            chunks = None
        if streamable and (chunks is None or stream is True):
            return _stream_gain_field(
                fld, tb, nchan, freq_bin, budget, what, refants, opts
            )
        flag_row, ant1, ant2, bins = fld.flag_row, m["ANTENNA1"], m["ANTENNA2"], tb
    row_w = np.zeros(len(tb))
    # P8 (research/run-speed.md): a replay's second pass takes the arrays its
    # first pass loaded (an average cache already keeps them).
    passes = (
        cal_chunks.PassCache(fld.ms)
        if len(chunks) > 1 and average_cache is None
        else None
    )
    with core_ms.open_table(fld.ms) as reader, contextlib.ExitStack() as stack:
        if passes is not None:
            stack.callback(passes.close)

        def load(chunk, trace):
            """`(arrays, kept)`; `kept`: pass 1's arrays as `run` put them."""
            got = None if passes is None or trace else passes.get(id(chunk))
            if got is not None:
                return got, True
            if avg is None:
                got = cal_chunks.load(
                    reader, fld.rows, chunk, fld.cells, fld.prepare, block
                )
            else:
                got = cal_chunks.load_averaged(
                    reader, fld.rows, chunk, fld.cells, fld.prepare, block, avg,
                    cache=average_cache,
                )  # fmt: skip
            return got, False

        def run(chunk, max_iterations, stop_fraction, trace):
            pos = chunk.pos
            arr, kept = load(chunk, trace)
            if avg is None:
                if not trace:
                    row_w[pos] = arr.pop("row_w")
            elif not trace:
                row_w[arr["src"]] = arr["row_w"]
            fb = None if freq_bin is None else freq_bin[chunk.chans] - chunk.f0
            if average_freq and not kept:
                if not chunk.whole:
                    raise RuntimeError("average_freq: a chunk without every channel")
                arr["data"], arr["model"], arr["weights"], arr["flag"] = (
                    frequency_averaged(
                        arr["data"], arr["model"], arr["weights"], arr["flag"]
                    )
                )
            if passes is not None and trace and "row_w" in arr:
                # P8: pass 2 takes these arrays back. Issue #513: with
                # `average_freq` the ones averaged in frequency, one channel
                # in the scratch files and one averaging per chunk, not two.
                passes.put(id(chunk), arr)
            if casa_phase_weights:
                # Issue #428: "least_squares" weights by |X|, not |X|^2.
                arr["data"], arr["model"], arr["weights"] = phase_only(
                    arr["data"], arr["model"], arr["weights"], arr["flag"],
                    power=1 if casa_phase_weights == LEAST_SQUARES else 2,
                )  # fmt: skip
            return _kernel(
                arr["data"], arr["model"], arr["weights"], arr["flag"],
                flag_row[pos], ant1[pos], ant2[pos],
                bins[pos] - chunk.t0, nant=nant, freq_bin=fb, calmode=opts["calmode"],
                refants=refants, minblperant=opts["minblperant"],
                casa_rules=opts["casa_rules"], max_iterations=max_iterations,
                stop_criterion=opts["stop_criterion"], stop_fraction=stop_fraction,
                trace=trace,
            )  # fmt: skip

        results, replay = cal_chunks.replayed(
            chunks,
            run,
            max_iterations=opts["max_iterations"],
            stop_fraction=opts["stop_fraction"],
            row_w=row_w,
        )
    if replay is None:
        raw = results[0]
    else:
        ntime = int(np.max(tb)) + 1
        nfreq = nchan if per_channel else 1
        parts = list(zip(chunks, results))
        if not per_channel and freq_bin is not None:
            nfreq = int(freq_bin.max()) + 1
            parts = [(dataclasses.replace(c, f0=0, f1=nfreq), d) for c, d in parts]
        raw = _assemble(parts, ntime, nfreq)
        raw["iterations"], raw["fraction"] = replay
    sol = _finish(
        raw, nant=nant, calmode=opts["calmode"], refants=refants,
        refantmode=opts["refantmode"], minsnr=opts["minsnr"],
        minblperant=opts["minblperant"], positions=opts["positions"],
        casa_rules=opts["casa_rules"], max_iterations=opts["max_iterations"],
        stop_criterion=opts["stop_criterion"], stop_fraction=opts["stop_fraction"],
    )  # fmt: skip
    return sol, row_w


def _stream_gain_field(fld, tb, nchan, freq_bin, budget, what, refants, opts):
    """`_solve_gain_field` streamed (`rang.cal_stream`): `(GainSolution, row
    weights)`, the solution's `settings["streamed"]` a record of the
    stream."""
    from . import cal_stream

    raw, row_w, record = cal_stream.solve_field(
        fld, tb, nchan=nchan, freq_bin=freq_bin, budget=budget, what=what,
        nant=opts["nant"], calmode=opts["calmode"], refants=refants,
        max_iterations=opts["max_iterations"], stop_criterion=opts["stop_criterion"],
        stop_fraction=opts["stop_fraction"],
    )  # fmt: skip
    sol = _finish(
        raw, nant=opts["nant"], calmode=opts["calmode"], refants=refants,
        refantmode=opts["refantmode"], minsnr=opts["minsnr"],
        minblperant=opts["minblperant"], positions=opts["positions"],
        casa_rules=False, max_iterations=opts["max_iterations"],
        stop_criterion=opts["stop_criterion"], stop_fraction=opts["stop_fraction"],
    )  # fmt: skip
    sol.settings["streamed"] = record
    return sol, row_w


def gaincal(
    ms,
    *,
    field_id=0,
    solint="inf",
    combine="",
    calmode="ap",
    refant=0,
    refantmode="flex",
    minsnr=3.0,
    minblperant=4,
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
    spw=None,
    scan=None,
    budget=None,
    average_time=False,
    average_freq=False,
    average_psi=None,
    casa_phase_weights=False,
    solve_calwt=False,
    solver_flags=None,
):
    """`gaincal(gaintype='G')` on one field of one spectral window: returns
    `(CalTable, GainSolution, info)`. `refant` is an antenna index or name
    (or a list); `gaintable` CalTables or paths; `model` an array
    `(row, chan, 4)` for the field's rows (of that window) instead of
    `model_column`. Raises when no solution is written. `spw` (task C2d)
    selects one window of a multi-window MS, as CASA solves each window
    apart; tables are pre-applied only on a single-window MS.

    Weights (post hoc after run -03, research/c2a-gain.md section 6): with
    tables to pre-apply, CASA was measured to solve with weights from SIGMA
    (where it resets them was not found), so the solve uses
    `1/SIGMA_SPECTRUM^2` (or `1/SIGMA^2` per channel; 0 where sigma is 0);
    without, `weight_column` (not compared with CASA). Task C2e:
    `weight_column=None` solves with unit weights where `weight_column`
    would be read, and WEIGHT is repeated over channels; `scan` (a list of
    SCAN_NUMBERs, CASA's `scan`) restricts the rows. Task W3b: `budget` (a
    `core_chunks.ChainBudget`) reads and solves the field in chunks of whole
    solution intervals within it, with the same result; `model` may also be
    a callable of the field-row positions. Task E2: `average_time` solves
    on the data and model averaged in time within each solution interval
    (CASA's pre-averaging, `rang.cal_chunks.load_averaged`), after the
    pre-apply; the solution times are those of the unaveraged rows. Task E2:
    `average_freq` solves on the data and model averaged over the window's
    channels (`frequency_averaged`), as CASA's G-type solves do. Task
    xf-avg-fix: `average_psi` (rad per field row, `rang.cal_pol.gpol`), P's
    angles of a P-rotated model: no average holds two scans or more than
    `rang.cal_chunks.PSI_TOL_DEG` of them (research/xf-avg-fix.md). Task
    A3: `casa_phase_weights` (needs `average_freq`; acts on calmode `p`
    only, other calmodes are unchanged) solves on CASA's phase-only datum:
    the pre-applied data divided by the model per channel with weight
    `w |M|^2` (`model_divided`), averaged in time and frequency, then
    normalised to unit amplitude with weight times the amplitude squared
    (`phase_only`); research/e2b-misses.md 9.26. Task calwt-terms:
    `solve_calwt` (`calibrate.g_calwt`, `gpol_calwt`) scales the weights
    by CASA's `calwt` factor of the pre-applied tables that correct the
    data (`calwt_factor`), after the SIGMA reset and before anything else.
    Issue #58: `solver_flags` (`{"cfg": calibrate.solver_flags, "write":
    rang.solver_flags.or_writer(...)}`) runs flag passes on the residual and
    re-solves (`rang.solver_flags.rounds`); `info["solver_flags"]` is the
    record."""
    if casa_phase_weights and not average_freq:
        raise ValueError("casa_phase_weights needs average_freq (CASA averages first)")
    ms = Path(ms)
    with core_ms.open_table(ms / "ANTENNA") as t:
        names = [str(n) for n in t.getcol("NAME")]
        positions = t.getcol("POSITION")
    with core_ms.open_table(ms / "SPECTRAL_WINDOW") as t:
        chan_freq = t.getcol("CHAN_FREQ")
    if spw is None:
        if len(chan_freq) != 1:
            raise ValueError("several spectral windows: give spw")
        spw = 0
    spw = int(spw)
    if not 0 <= spw < len(chan_freq):
        raise ValueError(f"no spectral window {spw}")
    if len(chan_freq) != 1 and gaintable:
        raise ValueError(
            "tables are pre-applied on a single-window MS only (research/c2d-fluxscale.md)"
        )
    freq = np.asarray(chan_freq[spw], float)
    nant = len(names)
    refants = [
        names.index(r) if isinstance(r, str) else int(r) for r in np.atleast_1d(refant)
    ]
    with core_ms.open_table(ms / "DATA_DESCRIPTION") as t:
        dd_spw = np.asarray(t.getcol("SPECTRAL_WINDOW_ID"))
    with core_ms.open_table(ms) as t:
        fields = t.getcol("FIELD_ID")
        ddid = t.getcol("DATA_DESC_ID")
    rows = np.flatnonzero(
        _scan_keep(ms, scan, (fields == field_id) & (dd_spw[ddid] == spw))
    )
    if not len(rows):
        raise ValueError(f"no rows of field {field_id} in spectral window {spw}")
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
    fld = _Field(
        ms, rows, data_column=data_column, model=model, model_column=model_column,
        weight_column=weight_column, sigma_column=sigma_column, tables=tables,
        interp=interp, nant=nant, field_id=field_id, solved="G", freq=freq,
        uvrange=uvrange, solve_calwt=solve_calwt,
    )  # fmt: skip
    divide = bool(casa_phase_weights) and calmode == "p"
    fld.model_divided = divide
    m = fld.meta
    tb, keys = solint_bins(m["TIME"], m["SCAN_NUMBER"], m["FIELD_ID"], solint, combine)

    def solve_once():
        return _solve_gain_field(
            fld, tb, nchan=len(freq), per_channel=False, budget=budget,
            what=f"gaincal field {field_id}", nant=nant, calmode=calmode, refant=refants,
            refantmode=refantmode, minsnr=minsnr, minblperant=minblperant,
            positions=positions, casa_rules=casa_rules, max_iterations=max_iterations,
            stop_criterion=stop_criterion, stop_fraction=stop_fraction,
            **({"average": True} if average_time else {}),
            **({"average_psi": average_psi} if average_time else {}),
            **({"average_freq": True} if average_freq else {}),
            **({"casa_phase_weights": casa_phase_weights} if divide else {}),
        )  # fmt: skip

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
    if sol.flags.all():
        raise NoSolutions(
            f"gaincal wrote no solutions for field {field_id} (every solution flagged)"
        )
    times, span = fld.solution_times(tb, row_w, len(keys))
    scans = fld.scans(tb, len(keys))
    table = to_caltable(
        sol, times, span, scans, field_id=field_id, ms=ms, chan_freq=freq, spw=spw
    )
    info = {
        "rows": len(rows),
        "row_index": rows,
        "intervals": keys,
        "time_bin": tb,
        "frequency": freq,
        "spw": spw,
        **({"calwt": True} if solve_calwt else {}),
        **({"solver_flags": sf_record} if sf_record is not None else {}),
    }
    return table, sol, info


def to_caltable(sol, times, intervals, scans, *, field_id, ms, chan_freq, spw=0):
    """The CASA `G Jones` table of `sol` (one frequency bin): one row per
    (interval, antenna), ANTENNA2 the refant used, PARAMERR and SNR from the
    solve, FLAG per hand."""
    if sol.gains.shape[1] != 1:
        raise ValueError(
            "a G table has one frequency bin; frequency chunks are not CASA's"
        )
    ntime, _, nant, _ = sol.gains.shape
    subtables = caltable.subtables_from_ms(ms, single_channel=True)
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
            sol.gains[t, 0, a].astype(np.complex64).reshape(1, 2)
            for t, a in zip(t_idx, a_idx)
        ],
        "PARAMERR": [
            sol.err[t, 0, a].astype(np.float32).reshape(1, 2)
            for t, a in zip(t_idx, a_idx)
        ],
        "FLAG": [sol.flags[t, 0, a].reshape(1, 2) for t, a in zip(t_idx, a_idx)],
        "SNR": [
            sol.snr[t, 0, a].astype(np.float32).reshape(1, 2)
            for t, a in zip(t_idx, a_idx)
        ],
        "WEIGHT": [None] * n,
    }
    keywords = {
        "ParType": "Complex",
        "MSName": str(Path(ms).name),
        "VisCal": "G Jones",
        "PolBasis": "unknown",
        "CASA_Version": "6.7.6-14",
    }
    return caltable.CalTable(
        "G Jones", main, subtables, keywords, ["Calibration", "G Jones", ""]
    )


def baseline_products(gains, flags, pairs=None):
    """Parallel-hand products `g_p,h conj(g_q,h)` over antenna pairs
    `p < q` (all, or `pairs`), shape `(interval, freq bin, pair, hand)`, and
    their validity (both unflagged and finite)."""
    nant = gains.shape[2]
    if pairs is None:
        pairs = [(p, q) for p in range(nant) for q in range(p + 1, nant)]
    p, q = np.array(pairs).T
    prod = gains[:, :, p, :] * np.conj(gains[:, :, q, :])
    ok = ~flags[:, :, p, :] & ~flags[:, :, q, :] & np.isfinite(prod)
    return prod, ok, pairs


__all__ = [
    "GainSolution",
    "baseline_products",
    "gaincal",
    "parse_solint",
    "solint_bins",
    "solution_times",
    "solve",
    "to_caltable",
    "uvrange_keep",
]
