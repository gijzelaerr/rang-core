// SPDX-License-Identifier: MIT
//! `snel._core.cal_delay_offset_solve`: the delay term K as QuartiCal's
//! `delay_and_offset` (`snelkat_core::cal::delay_offset`, task C2c,
//! `research/c2c-bandpass.md`), and `snel._core.cal_bandpass_fill_gaps`,
//! CASA's `fillgaps` for B tables (`snelkat_core::cal::bandpass`), for
//! `snel.cal_delay` and `snel.cal_bandpass`.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! Complex inputs are complex64 arrays viewed as float32 pairs; every array
//! must be C-contiguous with the stated length (a ValueError names it). A
//! solver error raises ValueError.

use crate::{Ro, Rw, c_slice, c_slice_mut, detach};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use snelkat_core::cal::bandpass::{self, Complex32};
use snelkat_core::cal::delay_offset::{self, Settings};
use snelkat_core::fused::Model;
use snelkat_core::solve::Problem;

fn exact<'a, T: numpy::Element>(a: &'a Ro<'_, T>, name: &str, len: usize) -> PyResult<&'a [T]> {
    let s = c_slice(a, name)?;
    if s.len() != len {
        return Err(PyValueError::new_err(format!(
            "{name} must hold {len} elements, not {}",
            s.len()
        )));
    }
    Ok(s)
}

fn exact_mut<'a, T: numpy::Element>(
    a: &'a mut Rw<'_, T>,
    name: &str,
    len: usize,
) -> PyResult<&'a mut [T]> {
    let s = c_slice_mut(a, name)?;
    if s.len() != len {
        return Err(PyValueError::new_err(format!(
            "{name} must hold {len} elements, not {}",
            s.len()
        )));
    }
    Ok(s)
}

/// Solve `delay_and_offset`. Arguments as `cal_delay_solve`, plus
/// `start_offsets` (snelkat's offset start; false is QuartiCal's zero start),
/// `offset_at_zero` (#535: without the initial estimate, the offsets at
/// zero delay)
/// and `offsets` (float64 radians, `nparam * 2`). `err` is the delay error
/// with the offset marginalised. Returns (iterations, converged fraction).
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn cal_delay_offset_solve(
    py: Python<'_>,
    nrow: usize,
    nchan: usize,
    ntime: usize,
    nfreq: usize,
    nant: usize,
    data: Ro<'_, f32>,
    weights: Ro<'_, f32>,
    model: Ro<'_, f32>,
    flag: Ro<'_, u8>,
    flag_row: Ro<'_, u8>,
    antenna1: Ro<'_, u32>,
    antenna2: Ro<'_, u32>,
    time_bin: Ro<'_, u32>,
    freq_bin: Ro<'_, u32>,
    chan_freq: Ro<'_, f64>,
    max_iterations: usize,
    stop_criterion: f64,
    stop_fraction: f64,
    refant: i64,
    estimate_antenna: i64,
    start_offsets: bool,
    offset_at_zero: bool,
    mut delays: Rw<'_, f64>,
    mut offsets: Rw<'_, f64>,
    mut flags: Rw<'_, i8>,
    mut err: Rw<'_, f64>,
    mut gain_flags: Rw<'_, i8>,
    mut gains: Rw<'_, f64>,
) -> PyResult<(usize, f64)> {
    let cells = nrow
        .checked_mul(nchan)
        .ok_or_else(|| PyValueError::new_err("nrow * nchan overflows"))?;
    let nparam = ntime
        .checked_mul(nfreq)
        .and_then(|x| x.checked_mul(nant))
        .ok_or_else(|| PyValueError::new_err("ntime * nfreq * nant overflows"))?;
    let ngain = ntime
        .checked_mul(nchan)
        .and_then(|x| x.checked_mul(nant))
        .ok_or_else(|| PyValueError::new_err("ntime * nchan * nant overflows"))?;
    let p = Problem {
        nrow,
        nchan,
        ntime_bins: ntime,
        nfreq_bins: nfreq,
        nant,
        data: exact(&data, "data", 8 * cells)?,
        weights: exact(&weights, "weights", 4 * cells)?,
        model: Model::Stored(exact(&model, "model", 8 * cells)?),
        flag: exact(&flag, "flag", 4 * cells)?,
        flag_row: exact(&flag_row, "flag_row", nrow)?,
        antenna1: exact(&antenna1, "antenna1", nrow)?,
        antenna2: exact(&antenna2, "antenna2", nrow)?,
        time_bin: exact(&time_bin, "time_bin", nrow)?,
        freq_bin: exact(&freq_bin, "freq_bin", nchan)?,
    };
    let freq = exact(&chan_freq, "chan_freq", nchan)?;
    let delays = exact_mut(&mut delays, "delays", 2 * nparam)?;
    let offsets = exact_mut(&mut offsets, "offsets", 2 * nparam)?;
    let flags = exact_mut(&mut flags, "flags", nparam)?;
    let err = exact_mut(&mut err, "err", 2 * nparam)?;
    let gain_flags = exact_mut(&mut gain_flags, "gain_flags", ngain)?;
    let gains = c_slice_mut(&mut gains, "gains")?;
    if !gains.is_empty() && gains.len() != 4 * ngain {
        return Err(PyValueError::new_err(format!(
            "gains must be empty or hold {} elements, not {}",
            4 * ngain,
            gains.len()
        )));
    }
    let settings = Settings {
        max_iterations,
        stop_criterion,
        stop_fraction,
        reference_antenna: usize::try_from(refant).ok(),
        estimate_antenna: usize::try_from(estimate_antenna).ok(),
        offset_start_at_zero: offset_at_zero,
    };
    let result = detach(py, || {
        let s = delay_offset::solve_with(&p, freq, &settings, start_offsets)?;
        let e = delay_offset::delay_errors(&p, freq, &s.delays, &s.offsets, &s.flags)?;
        Ok::<_, snelkat_core::cal::diag::Error>((s, e))
    });
    let (solution, e) = result.map_err(|e| PyValueError::new_err(format!("{e}")))?;
    for (i, d) in solution.delays.iter().enumerate() {
        delays[2 * i..2 * i + 2].copy_from_slice(d);
    }
    for (i, d) in solution.offsets.iter().enumerate() {
        offsets[2 * i..2 * i + 2].copy_from_slice(d);
    }
    for (i, d) in e.iter().enumerate() {
        err[2 * i..2 * i + 2].copy_from_slice(d);
    }
    flags.copy_from_slice(&solution.flags);
    gain_flags.copy_from_slice(&solution.gain_flags);
    if !gains.is_empty() {
        for (i, g) in solution.gains.iter().enumerate() {
            gains[4 * i..4 * i + 4].copy_from_slice(&[g[0].re, g[0].im, g[1].re, g[1].im]);
        }
    }
    Ok((solution.iterations, solution.converged_fraction))
}

/// Issue #101: the delay errors of a `delay_and_offset` solution from the
/// whole interval's Hessian and the residuals' sandwich
/// (`snelkat_core::cal::delay_offset::delay_errors_sandwich`). The problem
/// arguments as `cal_delay_offset_solve`; `delays`, `offsets` and `flags`
/// as it wrote them; `refant` (int32, one per interval, time-major; -1: the
/// antenna at zero delay and offset) the antenna the errors are referenced
/// to. Writes `err` (float64 seconds, `nparam * 2`).
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn cal_delay_offset_errors_sandwich(
    py: Python<'_>,
    nrow: usize,
    nchan: usize,
    ntime: usize,
    nfreq: usize,
    nant: usize,
    data: Ro<'_, f32>,
    weights: Ro<'_, f32>,
    model: Ro<'_, f32>,
    flag: Ro<'_, u8>,
    flag_row: Ro<'_, u8>,
    antenna1: Ro<'_, u32>,
    antenna2: Ro<'_, u32>,
    time_bin: Ro<'_, u32>,
    freq_bin: Ro<'_, u32>,
    chan_freq: Ro<'_, f64>,
    delays: Ro<'_, f64>,
    offsets: Ro<'_, f64>,
    flags: Ro<'_, i8>,
    refant: Ro<'_, i32>,
    mut err: Rw<'_, f64>,
) -> PyResult<()> {
    let cells = nrow
        .checked_mul(nchan)
        .ok_or_else(|| PyValueError::new_err("nrow * nchan overflows"))?;
    let nint = ntime
        .checked_mul(nfreq)
        .ok_or_else(|| PyValueError::new_err("ntime * nfreq overflows"))?;
    let nparam = nint
        .checked_mul(nant)
        .ok_or_else(|| PyValueError::new_err("ntime * nfreq * nant overflows"))?;
    let p = Problem {
        nrow,
        nchan,
        ntime_bins: ntime,
        nfreq_bins: nfreq,
        nant,
        data: exact(&data, "data", 8 * cells)?,
        weights: exact(&weights, "weights", 4 * cells)?,
        model: Model::Stored(exact(&model, "model", 8 * cells)?),
        flag: exact(&flag, "flag", 4 * cells)?,
        flag_row: exact(&flag_row, "flag_row", nrow)?,
        antenna1: exact(&antenna1, "antenna1", nrow)?,
        antenna2: exact(&antenna2, "antenna2", nrow)?,
        time_bin: exact(&time_bin, "time_bin", nrow)?,
        freq_bin: exact(&freq_bin, "freq_bin", nchan)?,
    };
    let freq = exact(&chan_freq, "chan_freq", nchan)?;
    let pairs = |a: &[f64]| -> Vec<[f64; 2]> { a.as_chunks::<2>().0.to_vec() };
    let delays = pairs(exact(&delays, "delays", 2 * nparam)?);
    let offsets = pairs(exact(&offsets, "offsets", 2 * nparam)?);
    let flags = exact(&flags, "flags", nparam)?;
    let refant = exact(&refant, "refant", nint)?;
    let err = exact_mut(&mut err, "err", 2 * nparam)?;
    let e = detach(py, || {
        delay_offset::delay_errors_sandwich(&p, freq, &delays, &offsets, flags, refant)
    })
    .map_err(|e| PyValueError::new_err(format!("{e}")))?;
    for (i, d) in e.iter().enumerate() {
        err[2 * i..2 * i + 2].copy_from_slice(d);
    }
    Ok(())
}

/// The counts of `cal_delay_offset_solve`'s global stop test (task W3b,
/// `research/w3b-chainchunks.md`): arguments as `cal_delay_offset_solve`
/// without the outputs; writes per iteration the converged and flagged
/// gains summed over every interval into `counts` (uint64, `2 *
/// max(max_iterations, 1)`). Returns (iterations recorded, the iteration
/// and message of a solver error or None); nothing else is written.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn cal_delay_offset_trace(
    py: Python<'_>,
    nrow: usize,
    nchan: usize,
    ntime: usize,
    nfreq: usize,
    nant: usize,
    data: Ro<'_, f32>,
    weights: Ro<'_, f32>,
    model: Ro<'_, f32>,
    flag: Ro<'_, u8>,
    flag_row: Ro<'_, u8>,
    antenna1: Ro<'_, u32>,
    antenna2: Ro<'_, u32>,
    time_bin: Ro<'_, u32>,
    freq_bin: Ro<'_, u32>,
    chan_freq: Ro<'_, f64>,
    max_iterations: usize,
    stop_criterion: f64,
    stop_fraction: f64,
    refant: i64,
    estimate_antenna: i64,
    start_offsets: bool,
    offset_at_zero: bool,
    mut counts: Rw<'_, u64>,
) -> PyResult<(usize, Option<(usize, String)>)> {
    let cells = nrow
        .checked_mul(nchan)
        .ok_or_else(|| PyValueError::new_err("nrow * nchan overflows"))?;
    let p = Problem {
        nrow,
        nchan,
        ntime_bins: ntime,
        nfreq_bins: nfreq,
        nant,
        data: exact(&data, "data", 8 * cells)?,
        weights: exact(&weights, "weights", 4 * cells)?,
        model: Model::Stored(exact(&model, "model", 8 * cells)?),
        flag: exact(&flag, "flag", 4 * cells)?,
        flag_row: exact(&flag_row, "flag_row", nrow)?,
        antenna1: exact(&antenna1, "antenna1", nrow)?,
        antenna2: exact(&antenna2, "antenna2", nrow)?,
        time_bin: exact(&time_bin, "time_bin", nrow)?,
        freq_bin: exact(&freq_bin, "freq_bin", nchan)?,
    };
    let freq = exact(&chan_freq, "chan_freq", nchan)?;
    let counts = exact_mut(&mut counts, "counts", 2 * max_iterations.max(1))?;
    let settings = Settings {
        max_iterations,
        stop_criterion,
        stop_fraction,
        reference_antenna: usize::try_from(refant).ok(),
        estimate_antenna: usize::try_from(estimate_antenna).ok(),
        offset_start_at_zero: offset_at_zero,
    };
    let (result, trace) = detach(py, || {
        delay_offset::solve_counted(&p, freq, &settings, start_offsets)
    });
    crate::cal_gain::write_trace(result.map(|_| ()), &trace, counts)
}

/// The kept-state calls of a chunked `delay_and_offset` solve
/// (`research/selfcal-fastest.md`): the problem from the arguments that
/// `cal_delay_offset_solve` takes first.
#[allow(clippy::too_many_arguments)]
fn kept_problem<'a>(
    nrow: usize,
    nchan: usize,
    ntime: usize,
    nfreq: usize,
    nant: usize,
    data: &'a Ro<'_, f32>,
    weights: &'a Ro<'_, f32>,
    model: &'a Ro<'_, f32>,
    flag: &'a Ro<'_, u8>,
    flag_row: &'a Ro<'_, u8>,
    antenna1: &'a Ro<'_, u32>,
    antenna2: &'a Ro<'_, u32>,
    time_bin: &'a Ro<'_, u32>,
    freq_bin: &'a Ro<'_, u32>,
) -> PyResult<Problem<'a>> {
    let cells = nrow
        .checked_mul(nchan)
        .ok_or_else(|| PyValueError::new_err("nrow * nchan overflows"))?;
    ntime
        .checked_mul(nfreq)
        .and_then(|x| x.checked_mul(nant))
        .ok_or_else(|| PyValueError::new_err("ntime * nfreq * nant overflows"))?;
    ntime
        .checked_mul(nchan)
        .and_then(|x| x.checked_mul(nant))
        .ok_or_else(|| PyValueError::new_err("ntime * nchan * nant overflows"))?;
    Ok(Problem {
        nrow,
        nchan,
        ntime_bins: ntime,
        nfreq_bins: nfreq,
        nant,
        data: exact(data, "data", 8 * cells)?,
        weights: exact(weights, "weights", 4 * cells)?,
        model: Model::Stored(exact(model, "model", 8 * cells)?),
        flag: exact(flag, "flag", 4 * cells)?,
        flag_row: exact(flag_row, "flag_row", nrow)?,
        antenna1: exact(antenna1, "antenna1", nrow)?,
        antenna2: exact(antenna2, "antenna2", nrow)?,
        time_bin: exact(time_bin, "time_bin", nrow)?,
        freq_bin: exact(freq_bin, "freq_bin", nchan)?,
    })
}

/// `cal_delay_offset_trace` that also keeps every iteration's state
/// (`research/selfcal-fastest.md`, `delay_offset::solve_recorded`) in
/// `s_params` (float64, `4 * nparam * max_iterations`), `s_param_flags`
/// (int8, `nparam * max_iterations`), `s_gain_flags` (int8, `ngain *
/// max_iterations`) and `s_fractions` (float64, `max_iterations`), for a
/// later `cal_delay_offset_solve_kept` with `from_iteration`.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn cal_delay_offset_trace_kept(
    py: Python<'_>,
    nrow: usize,
    nchan: usize,
    ntime: usize,
    nfreq: usize,
    nant: usize,
    data: Ro<'_, f32>,
    weights: Ro<'_, f32>,
    model: Ro<'_, f32>,
    flag: Ro<'_, u8>,
    flag_row: Ro<'_, u8>,
    antenna1: Ro<'_, u32>,
    antenna2: Ro<'_, u32>,
    time_bin: Ro<'_, u32>,
    freq_bin: Ro<'_, u32>,
    chan_freq: Ro<'_, f64>,
    max_iterations: usize,
    stop_criterion: f64,
    stop_fraction: f64,
    refant: i64,
    estimate_antenna: i64,
    start_offsets: bool,
    offset_at_zero: bool,
    mut counts: Rw<'_, u64>,
    mut s_params: Rw<'_, f64>,
    mut s_param_flags: Rw<'_, i8>,
    mut s_gain_flags: Rw<'_, i8>,
    mut s_fractions: Rw<'_, f64>,
) -> PyResult<(usize, Option<(usize, String)>)> {
    let p = kept_problem(
        nrow, nchan, ntime, nfreq, nant, &data, &weights, &model, &flag, &flag_row, &antenna1,
        &antenna2, &time_bin, &freq_bin,
    )?;
    let freq = exact(&chan_freq, "chan_freq", nchan)?;
    let counts = exact_mut(&mut counts, "counts", 2 * max_iterations.max(1))?;
    let settings = Settings {
        max_iterations,
        stop_criterion,
        stop_fraction,
        reference_antenna: usize::try_from(refant).ok(),
        estimate_antenna: usize::try_from(estimate_antenna).ok(),
        offset_start_at_zero: offset_at_zero,
    };
    let mut snapshots = delay_offset::Snapshots {
        params: c_slice_mut(&mut s_params, "s_params")?,
        param_flags: c_slice_mut(&mut s_param_flags, "s_param_flags")?,
        gain_flags: c_slice_mut(&mut s_gain_flags, "s_gain_flags")?,
        fractions: c_slice_mut(&mut s_fractions, "s_fractions")?,
    };
    let (result, trace) = detach(py, || {
        delay_offset::solve_recorded(&p, freq, &settings, start_offsets, &mut snapshots)
    });
    crate::cal_gain::write_trace(result.map(|_| ()), &trace, counts)
}

/// `cal_delay_offset_solve` for the chunks of a chunked solve
/// (`research/selfcal-fastest.md`): arguments and outputs as it, then
/// `prior_counts` (uint64, per iteration converged and flagged gains of the
/// other chunks, at least `2 * max_iterations`, or empty) with
/// `prior_ngains`, their gains: the stop test sums them
/// (`delay_offset::solve_with_prior`, the last chunk); or `from_iteration`
/// above 0 with the `s_*` buffers of a `cal_delay_offset_trace_kept` of
/// this chunk with the same settings: the solution after that many
/// iterations, not iterated again (`delay_offset::solve_from_snapshot`).
/// The delay errors are computed on the data in both. Returns (iterations,
/// converged fraction: the stop test's with `prior_counts`).
#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn cal_delay_offset_solve_kept(
    py: Python<'_>,
    nrow: usize,
    nchan: usize,
    ntime: usize,
    nfreq: usize,
    nant: usize,
    data: Ro<'_, f32>,
    weights: Ro<'_, f32>,
    model: Ro<'_, f32>,
    flag: Ro<'_, u8>,
    flag_row: Ro<'_, u8>,
    antenna1: Ro<'_, u32>,
    antenna2: Ro<'_, u32>,
    time_bin: Ro<'_, u32>,
    freq_bin: Ro<'_, u32>,
    chan_freq: Ro<'_, f64>,
    max_iterations: usize,
    stop_criterion: f64,
    stop_fraction: f64,
    refant: i64,
    estimate_antenna: i64,
    start_offsets: bool,
    offset_at_zero: bool,
    mut delays: Rw<'_, f64>,
    mut offsets: Rw<'_, f64>,
    mut flags: Rw<'_, i8>,
    mut err: Rw<'_, f64>,
    mut gain_flags: Rw<'_, i8>,
    mut gains: Rw<'_, f64>,
    prior_counts: Ro<'_, u64>,
    prior_ngains: usize,
    from_iteration: usize,
    mut s_params: Rw<'_, f64>,
    mut s_param_flags: Rw<'_, i8>,
    mut s_gain_flags: Rw<'_, i8>,
    mut s_fractions: Rw<'_, f64>,
) -> PyResult<(usize, f64)> {
    let p = kept_problem(
        nrow, nchan, ntime, nfreq, nant, &data, &weights, &model, &flag, &flag_row, &antenna1,
        &antenna2, &time_bin, &freq_bin,
    )?;
    let nparam = ntime * nfreq * nant;
    let ngain = ntime * nchan * nant;
    let freq = exact(&chan_freq, "chan_freq", nchan)?;
    let delays = exact_mut(&mut delays, "delays", 2 * nparam)?;
    let offsets = exact_mut(&mut offsets, "offsets", 2 * nparam)?;
    let flags = exact_mut(&mut flags, "flags", nparam)?;
    let err = exact_mut(&mut err, "err", 2 * nparam)?;
    let gain_flags = exact_mut(&mut gain_flags, "gain_flags", ngain)?;
    let gains = c_slice_mut(&mut gains, "gains")?;
    if !gains.is_empty() && gains.len() != 4 * ngain {
        return Err(PyValueError::new_err(format!(
            "gains must be empty or hold {} elements, not {}",
            4 * ngain,
            gains.len()
        )));
    }
    let prior: Vec<(usize, usize)> = c_slice(&prior_counts, "prior_counts")?
        .as_chunks::<2>()
        .0
        .iter()
        .map(|c| (c[0] as usize, c[1] as usize))
        .collect();
    if from_iteration > 0 && !prior.is_empty() {
        return Err(PyValueError::new_err(
            "give prior_counts or from_iteration, not both",
        ));
    }
    let settings = Settings {
        max_iterations,
        stop_criterion,
        stop_fraction,
        reference_antenna: usize::try_from(refant).ok(),
        estimate_antenna: usize::try_from(estimate_antenna).ok(),
        offset_start_at_zero: offset_at_zero,
    };
    let snapshots = delay_offset::Snapshots {
        params: c_slice_mut(&mut s_params, "s_params")?,
        param_flags: c_slice_mut(&mut s_param_flags, "s_param_flags")?,
        gain_flags: c_slice_mut(&mut s_gain_flags, "s_gain_flags")?,
        fractions: c_slice_mut(&mut s_fractions, "s_fractions")?,
    };
    let result = detach(py, || {
        let s = if from_iteration > 0 {
            delay_offset::solve_from_snapshot(&p, freq, &settings, &snapshots, from_iteration)?
        } else if !prior.is_empty() {
            let prior = delay_offset::Prior {
                counts: &prior,
                ngains: prior_ngains,
            };
            delay_offset::solve_with_prior(&p, freq, &settings, start_offsets, prior)?
        } else {
            delay_offset::solve_with(&p, freq, &settings, start_offsets)?
        };
        let e = delay_offset::delay_errors(&p, freq, &s.delays, &s.offsets, &s.flags)?;
        Ok::<_, snelkat_core::cal::diag::Error>((s, e))
    });
    let (solution, e) = result.map_err(|e| PyValueError::new_err(format!("{e}")))?;
    for (i, d) in solution.delays.iter().enumerate() {
        delays[2 * i..2 * i + 2].copy_from_slice(d);
    }
    for (i, d) in solution.offsets.iter().enumerate() {
        offsets[2 * i..2 * i + 2].copy_from_slice(d);
    }
    for (i, d) in e.iter().enumerate() {
        err[2 * i..2 * i + 2].copy_from_slice(d);
    }
    flags.copy_from_slice(&solution.flags);
    gain_flags.copy_from_slice(&solution.gain_flags);
    if !gains.is_empty() {
        for (i, g) in solution.gains.iter().enumerate() {
            gains[4 * i..4 * i + 4].copy_from_slice(&[g[0].re, g[0].im, g[1].re, g[1].im]);
        }
    }
    Ok((solution.iterations, solution.converged_fraction))
}

/// Whether every value of `a` (float32; complex64 viewed as pairs) is
/// finite, scanned in parallel (`snel.cal_gain.finite_cells`,
/// `research/selfcal-fastest.md`).
#[pyfunction]
pub fn all_finite_f32(py: Python<'_>, a: Ro<'_, f32>) -> PyResult<bool> {
    let s = c_slice(&a, "a")?;
    Ok(detach(py, || snelkat_core::solve::all_finite(s)))
}

/// CASA's `fillgaps` in place on a B table's solutions: `sol` complex64 as
/// float32 pairs and `flag` (uint8, 1 flagged), both `(nrow, nchan, npar)`.
#[pyfunction]
pub fn cal_bandpass_fill_gaps(
    py: Python<'_>,
    nrow: usize,
    nchan: usize,
    npar: usize,
    maxgap: usize,
    mut sol: Rw<'_, f32>,
    mut flag: Rw<'_, u8>,
) -> PyResult<()> {
    let n = nrow
        .checked_mul(nchan)
        .and_then(|x| x.checked_mul(npar))
        .ok_or_else(|| PyValueError::new_err("nrow * nchan * npar overflows"))?;
    let sol = exact_mut(&mut sol, "sol", 2 * n)?;
    let flag = exact_mut(&mut flag, "flag", n)?;
    let mut s: Vec<Complex32> = sol
        .as_chunks::<2>()
        .0
        .iter()
        .map(|c| Complex32::new(c[0], c[1]))
        .collect();
    let mut f: Vec<bool> = flag.iter().map(|&x| x != 0).collect();
    detach(py, || {
        bandpass::fill_gaps(&mut s, &mut f, nrow, nchan, npar, maxgap)
    })
    .map_err(PyValueError::new_err)?;
    for (o, v) in sol.as_chunks_mut::<2>().0.iter_mut().zip(&s) {
        o[0] = v.re;
        o[1] = v.im;
    }
    for (o, v) in flag.iter_mut().zip(&f) {
        *o = u8::from(*v);
    }
    Ok(())
}
