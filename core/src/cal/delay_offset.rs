// SPDX-License-Identifier: MIT
//! The delay term K as QuartiCal 0.2.7's `delay_and_offset`: a delay and a
//! free phase per antenna and hand, with the FFT initial estimate of `delay`
//! (task C2c, `research/c2c-bandpass.md` part 1; the K model of the finish
//! plan, section 7 item 11).
//!
//! Portions are a Rust translation of
//! `quartical/gains/delay_and_offset/kernel.py`,
//! `quartical/gains/delay_and_offset/__init__.py`
//! (`DelayAndOffset.init_term`), `quartical/gains/general/flagging.py` and
//! `quartical/gains/general/inversion.py` (the generalised `invert`) from
//! QuartiCal 0.2.7, distributed under the MIT License:
//!
//! > MIT License
//! >
//! > Copyright (c) 2022 Jonathan Simon Kenyon
//! >
//! > Permission is hereby granted, free of charge, to any person obtaining a
//! > copy of this software and associated documentation files (the
//! > "Software"), to deal in the Software without restriction, including
//! > without limitation the rights to use, copy, modify, merge, publish,
//! > distribute, sublicense, and/or sell copies of the Software, and to permit
//! > persons to whom the Software is furnished to do so, subject to the
//! > following conditions:
//! >
//! > The above copyright notice and this permission notice shall be included
//! > in all copies or substantial portions of the Software.
//! >
//! > THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
//! > OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
//! > MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN
//! > NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
//! > DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
//! > OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE
//! > USE OR OTHER DEALINGS IN THE SOFTWARE.
//!
//! The translation and its integration are part of snelkat (MIT).
//!
//! Scope as `delay.rs` (whose private helpers are copied here, C1 section 4
//! rule 1, so that `delay.rs` stays as C2b measured it): one
//! direction-independent term, four correlations, parallel hands only, no
//! robust reweighting and no MAD flags.
//!
//! - Parameters per antenna `[phi_x, tau_x nu_mid, phi_y, tau_y nu_mid]`
//!   (QuartiCal's `phase_offset_XX, delay_XX, phase_offset_YY, delay_YY`),
//!   gains `exp(i (2 pi (nu / nu_mid - 1) p_1 + p_0))` per channel.
//! - `jhr = [u, c u]` and `jhj = [[t, c t], [c t, c^2 t]]` per hand; the
//!   update by conjugate gradients on the one 4x4 system (at most four steps,
//!   dot products over all four parameters), warm-started from the last
//!   halved update; every update halved; numbness 1e9.
//! - The initial estimate is `delay.rs`'s (`Delay.init_term` and
//!   `DelayAndOffset.init_term` share it), on the delays only.

use crate::cal::delay::{initial_estimate, mid_frequency};
use crate::cal::diag::{Error, Trace};
use crate::fused::Model;
use crate::jones::{self, C64, Jones};
use crate::solve::Problem;
use rayon::prelude::*;

/// Numbness of the kernel (`update_gain_flags(..., numbness=1e9)`).
const NUMBNESS: f64 = 1e9;
/// Trend above which `finalize_gain_flags` hard-flags a gain.
const TREND_LIMIT: f64 = 1e-6;
/// Conjugate-gradient stopping threshold on `r^T r` (generalised `invert`).
const CG_TOLERANCE: f64 = 1e-30;

pub use crate::cal::delay::Settings;

#[derive(Debug, Clone)]
pub struct Solution {
    /// `ntime_bins * nfreq_bins * nant` delays `[tau_x, tau_y]` in seconds.
    pub delays: Vec<[f64; 2]>,
    /// The phase offsets `[phi_x, phi_y]` (radians), per delay.
    pub offsets: Vec<[f64; 2]>,
    /// Parameter flags (1 flagged), per antenna of an interval.
    pub flags: Vec<i8>,
    /// `ntime_bins * nchan * nant` gains `[g_x, g_y]` per channel.
    pub gains: Vec<[C64; 2]>,
    /// Gain flags per channel.
    pub gain_flags: Vec<i8>,
    pub iterations: usize,
    pub converged_fraction: f64,
}

const ONE: C64 = C64 { re: 1., im: 0. };
const IDENTITY: Jones = [ONE, C64::ZERO, C64::ZERO, ONE];

/// Whether this CPU supports AVX2 runtime dispatch (issue #552; no FMA).
fn has_avx2() -> bool {
    static AVX2: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *AVX2.get_or_init(|| {
        #[cfg(target_arch = "x86_64")]
        {
            std::is_x86_feature_detected!("avx2")
        }
        #[cfg(not(target_arch = "x86_64"))]
        {
            false
        }
    })
}

/// The instruction-set level chosen at run time for receipts (issues #315, #552).
pub fn level_name() -> &'static str {
    if has_avx2() { "avx2" } else { "scalar" }
}

#[inline(always)]
fn real_scale(a: C64, w: f64) -> C64 {
    C64::new(a.re * w, a.im * w)
}

#[inline(always)]
fn diag(g: &[C64; 2]) -> Jones {
    [g[0], C64::ZERO, C64::ZERO, g[1]]
}

fn check(problem: &Problem, freq: &[f64], settings: &Settings) -> Result<(), Error> {
    let cells = problem.nrow * problem.nchan;
    if problem.data.len() != 8 * cells
        || problem.weights.len() != 4 * cells
        || problem.flag.len() != 4 * cells
        || problem.flag_row.len() != problem.nrow
        || problem.antenna1.len() != problem.nrow
        || problem.antenna2.len() != problem.nrow
        || problem.time_bin.len() != problem.nrow
        || problem.freq_bin.len() != problem.nchan
        || freq.len() != problem.nchan
    {
        return Err(Error::Shape("buffer length mismatch"));
    }
    match problem.model {
        Model::Stored(m) if m.len() != 8 * cells => return Err(Error::Shape("model length")),
        Model::Scalar(s) if s.len() != problem.nchan => {
            return Err(Error::Shape("scalar model length"));
        }
        _ => {}
    }
    if problem
        .antenna1
        .iter()
        .chain(problem.antenna2)
        .any(|&a| a as usize >= problem.nant)
        || problem
            .time_bin
            .iter()
            .any(|&t| t as usize >= problem.ntime_bins)
        || problem
            .freq_bin
            .iter()
            .any(|&f| f as usize >= problem.nfreq_bins)
    {
        return Err(Error::Shape("antenna or bin index out of range"));
    }
    if problem.time_bin.windows(2).any(|w| w[1] < w[0]) {
        return Err(Error::Order("rows must be sorted by time bin"));
    }
    if [settings.reference_antenna, settings.estimate_antenna]
        .iter()
        .flatten()
        .any(|&r| r >= problem.nant)
    {
        return Err(Error::Settings("reference antenna out of range"));
    }
    if !(settings.stop_criterion.is_finite() && settings.stop_fraction.is_finite()) {
        return Err(Error::Settings(
            "stop criterion and fraction must be finite",
        ));
    }
    if problem.nchan < 2 && settings.estimate_antenna.is_some() {
        return Err(Error::Settings("the initial estimate needs two channels"));
    }
    if freq.iter().any(|f| !f.is_finite()) {
        return Err(Error::Settings("channel frequencies must be finite"));
    }
    Ok(())
}

#[inline(always)]
fn model_at(problem: &Problem, cell: usize, chan: usize) -> Jones {
    match problem.model {
        Model::Stored(m) => jones::from_f32(&m[8 * cell..8 * cell + 8]),
        Model::Scalar(s) => jones::scalar(s[chan]),
    }
}

/// What the solver keeps per antenna of an interval.
#[derive(Clone, Copy)]
struct ParamState {
    /// `[phi_x, tau_x nu_mid, phi_y, tau_y nu_mid]` while solving.
    params: [f64; 4],
    flag: bool,
    jhj: [f64; 16],
    jhr: [f64; 4],
    update: [f64; 4],
}

/// What the solver keeps per gain (channel and antenna of an interval).
#[derive(Clone, Copy)]
struct GainState {
    gain: [C64; 2],
    km1_gain: [C64; 2],
    km1_abs2_diff: f64,
    trend: f64,
    flag: i8,
}

struct CellRef {
    cell: usize,
    p: u32,
    q: u32,
}

/// A row's share of an interval's `cells` (`cells[start..end]`, all one
/// baseline), and which of its sides an antenna takes from it.
#[derive(Clone, Copy)]
struct RowRef {
    start: usize,
    end: usize,
    /// `SIDE_P` (the antenna is `p`), `SIDE_Q`, or both (`p == q`: per cell
    /// the `p` side first, as the serial loop adds them).
    side: u8,
}

const SIDE_P: u8 = 1;
const SIDE_Q: u8 = 2;

struct Interval {
    channels: Vec<usize>,
    params: Vec<ParamState>,
    gains: Vec<GainState>,
    cells: Vec<CellRef>,
    /// Per antenna, its rows in `cells` order (`research/sd-parallel.md`):
    /// each antenna sums its own cells in the serial loop's order, so the
    /// parallel accumulation is bit-identical to it at any thread count.
    ant_rows: Vec<Vec<RowRef>>,
    /// [`inputs_bounded`] of the problem (#414).
    inputs_bounded: bool,
}

/// Whether every data, weight and model value is finite (a scalar model
/// within `f32`'s range): with [`gain_bounded`] gains, the precondition of
/// the parallel-hand kernels ([`cell_terms_par`], #414). Under it every
/// cross-hand value of the 2x2 products is finite, so each term the 2x2
/// arithmetic adds with a literal zero (`0 * x`) is a zero and each `1 * x`
/// is `x`: the parallel-hand kernels give the same values, and the sums the
/// same bits (a zero's sign can differ in a term, never in a sum that starts
/// at `+0`). Outside it the 2x2 kernels run, so a non-finite value spreads as
/// it always did.
fn inputs_bounded(problem: &Problem) -> bool {
    crate::solve::all_finite(problem.data)
        && crate::solve::all_finite(problem.weights)
        && match problem.model {
            Model::Stored(m) => crate::solve::all_finite(m),
            Model::Scalar(s) => s.iter().all(|x| x.abs() <= f64::from(f32::MAX)),
        }
}

/// A gain the parallel-hand kernels take (#414): both hands finite with
/// `1e-20 <= |g|^2 <= 1e20`, so no dropped cross-hand product overflows
/// (with `f32` inputs it stays below about `1e260`) and no dropped
/// `1/|g m|^2` is infinite. `delay_and_offset`'s gains are `exp(i phi)`.
fn gain_bounded(g: &[C64; 2]) -> bool {
    g.iter().all(|z| (1e-20..=1e20).contains(&z.norm2()))
}

/// The intervals in `(time bin, frequency bin)` order with `init_flags`.
fn intervals(problem: &Problem, flags_cell: &[bool]) -> Vec<Interval> {
    let na = problem.nant;
    let mut rows = Vec::with_capacity(problem.ntime_bins);
    let mut start = 0;
    for t in 0..problem.ntime_bins {
        let end = start
            + problem.time_bin[start..]
                .iter()
                .take_while(|&&b| b as usize == t)
                .count();
        rows.push(start..end);
        start = end;
    }
    let mut channels = vec![Vec::new(); problem.nfreq_bins];
    for (chan, &f) in problem.freq_bin.iter().enumerate() {
        channels[f as usize].push(chan);
    }
    let mut local = vec![0usize; problem.nchan];
    for list in &channels {
        for (i, &c) in list.iter().enumerate() {
            local[c] = i;
        }
    }
    let bounded = inputs_bounded(problem);
    (0..problem.ntime_bins * problem.nfreq_bins)
        .into_par_iter()
        .map(|i| {
            let (t, fb) = (i / problem.nfreq_bins, i % problem.nfreq_bins);
            let chans = channels[fb].clone();
            let mut params = vec![
                ParamState {
                    params: [0.; 4],
                    flag: true,
                    jhj: [0.; 16],
                    jhr: [0.; 4],
                    update: [0.; 4],
                };
                na
            ];
            let mut gains = vec![
                GainState {
                    gain: [ONE, ONE],
                    km1_gain: [ONE, ONE],
                    km1_abs2_diff: 0.,
                    trend: 0.,
                    flag: 1,
                };
                chans.len() * na
            ];
            let mut cells = Vec::new();
            let mut ant_rows = vec![Vec::new(); na];
            for row in rows[t].clone() {
                let (p, q) = (problem.antenna1[row], problem.antenna2[row]);
                let first = cells.len();
                for &chan in &chans {
                    let cell = row * problem.nchan + chan;
                    if !flags_cell[cell] {
                        cells.push(CellRef { cell, p, q });
                        params[p as usize].flag = false;
                        params[q as usize].flag = false;
                        gains[local[chan] * na + p as usize].flag = 0;
                        gains[local[chan] * na + q as usize].flag = 0;
                    }
                }
                if cells.len() > first {
                    let (start, end) = (first, cells.len());
                    if p == q {
                        let side = SIDE_P | SIDE_Q;
                        ant_rows[p as usize].push(RowRef { start, end, side });
                    } else {
                        let side = SIDE_P;
                        ant_rows[p as usize].push(RowRef { start, end, side });
                        let side = SIDE_Q;
                        ant_rows[q as usize].push(RowRef { start, end, side });
                    }
                }
            }
            Interval {
                channels: chans,
                params,
                gains,
                cells,
                ant_rows,
                inputs_bounded: bounded,
            }
        })
        .collect()
}

/// `iabsdivsq` on one value.
#[inline(always)]
fn absdivsq(v: C64) -> C64 {
    if v.re == 0. && v.im == 0. {
        C64::ZERO
    } else {
        C64::new(1. / (v.re * v.re + v.im * v.im), 0.)
    }
}

/// One side's `elem` terms of a cell, `[upd_00, upd_11, tmp_0, tmp_2]`:
/// what `elem` adds to `jhr` and `jhj`, before the channel's `coeff`.
type Terms = [f64; 4];

/// `compute_jhwj_jhwr_elem` of `delay_and_offset` (four correlations,
/// lop = I, so the X-Y coupling `jhwj_03` is zero): `elem_terms`, then
/// `elem_add`.
#[cfg(test)]
fn elem(
    rop: &Jones,
    w: &[f64; 4],
    gain: &[C64; 2],
    res: &Jones,
    coeff: f64,
    jhr: &mut [f64; 4],
    jhj: &mut [f64; 16],
) {
    elem_add(&elem_terms(rop, w, gain, res), coeff, jhr, jhj);
}

/// `elem`'s per-cell arithmetic, without the sums.
#[inline(always)]
fn elem_terms(rop: &Jones, w: &[f64; 4], gain: &[C64; 2], res: &Jones) -> Terms {
    let res = [res[0], C64::ZERO, C64::ZERO, res[3]];
    let lr = jones::mul(&IDENTITY, rop);
    let normf: Jones = std::array::from_fn(|k| absdivsq(lr[k]));
    let res: Jones = std::array::from_fn(|k| res[k] * normf[k]);
    let res = jones::mul(&IDENTITY, &jones::mul(&res, rop));
    let (r_0, r_3) = (res[0], res[3]);
    let (gc_0, gc_3) = (gain[0].conj(), gain[1].conj());
    let minus_i = C64::new(-0., -1.);
    let upd_00 = (minus_i * gc_0 * r_0).re;
    let upd_11 = (minus_i * gc_3 * r_3).re;
    let w_0 = normf[0] * C64::new(w[0], 0.);
    let w_3 = normf[3] * C64::new(w[3], 0.);
    let (jh_00, jh_33) = (ONE * rop[0], ONE * rop[3]);
    let tmp_0 = (jh_00 * w_0 * jh_00.conj()).re;
    let tmp_2 = (jh_33 * w_3 * jh_33.conj()).re;
    [upd_00, upd_11, tmp_0, tmp_2]
}

/// [`elem_terms`] on the parallel hands (#414): `rop` and `res` are
/// correlations 0 and 3. The 2x2 products with `IDENTITY` and with the
/// zeroed cross-hands of `res` are dropped; every other operation is
/// `elem_terms`'s, in its order (no contraction), so under
/// [`inputs_bounded`] and [`gain_bounded`] the terms have its values.
#[inline(always)]
fn elem_terms_par(rop: [C64; 2], w: [f64; 2], gain: &[C64; 2], res: [C64; 2]) -> Terms {
    // normf = 1/|I rop|^2 per hand; res = I ((res normf) rop).
    let (normf_0, normf_3) = (absdivsq(rop[0]), absdivsq(rop[1]));
    let r_0 = (res[0] * normf_0) * rop[0];
    let r_3 = (res[1] * normf_3) * rop[1];
    let (gc_0, gc_3) = (gain[0].conj(), gain[1].conj());
    let minus_i = C64::new(-0., -1.);
    let upd_00 = (minus_i * gc_0 * r_0).re;
    let upd_11 = (minus_i * gc_3 * r_3).re;
    let w_0 = normf_0 * C64::new(w[0], 0.);
    let w_3 = normf_3 * C64::new(w[1], 0.);
    let (jh_00, jh_33) = (ONE * rop[0], ONE * rop[1]);
    let tmp_0 = (jh_00 * w_0 * jh_00.conj()).re;
    let tmp_2 = (jh_33 * w_3 * jh_33.conj()).re;
    [upd_00, upd_11, tmp_0, tmp_2]
}

/// `elem`'s sums of one side's terms, in `elem`'s order.
#[inline(always)]
fn elem_add(t: &Terms, coeff: f64, jhr: &mut [f64; 4], jhj: &mut [f64; 16]) {
    let [upd_00, upd_11, tmp_0, tmp_2] = *t;
    jhr[0] += upd_00;
    jhr[1] += coeff * upd_00;
    jhr[2] += upd_11;
    jhr[3] += coeff * upd_11;
    let coeffsq = coeff * coeff;
    // Row-major 4x4; the X-Y blocks stay zero (tmp_1 = 0 with lop = I).
    jhj[0] += tmp_0;
    jhj[1] += tmp_0 * coeff;
    jhj[4] = jhj[1];
    jhj[5] += tmp_0 * coeffsq;
    jhj[10] += tmp_2;
    jhj[11] += tmp_2 * coeff;
    jhj[14] = jhj[11];
    jhj[15] += tmp_2 * coeffsq;
}

/// The generalised `invert`: conjugate gradients on the real 4x4 system,
/// warm-started from `x`, at most four steps.
fn conjugate_gradient(a: &[f64; 16], b: &[f64; 4], x: &mut [f64; 4]) -> Result<(), Error> {
    let mat_vec = |v: &[f64; 4]| -> [f64; 4] {
        std::array::from_fn(|i| {
            let mut s = 0.;
            for j in 0..4 {
                s += a[4 * i + j] * v[j];
            }
            s
        })
    };
    let dot = |u: &[f64; 4], v: &[f64; 4]| {
        let mut s = 0.;
        for i in 0..4 {
            s += u[i] * v[i];
        }
        s
    };
    let ax = mat_vec(x);
    let mut r: [f64; 4] = std::array::from_fn(|i| b[i] - ax[i]);
    let mut p = r;
    let mut r_k = dot(&r, &r);
    if r_k == 0. {
        return Ok(());
    }
    for _ in 0..4 {
        let ap = mat_vec(&p);
        let denom = dot(&p, &ap);
        if denom == 0. {
            return Err(Error::ZeroDivision);
        }
        let alpha = r_k / denom;
        for i in 0..4 {
            x[i] += alpha * p[i];
            r[i] -= alpha * ap[i];
        }
        let r_next = dot(&r, &r);
        if r_next < CG_TOLERANCE {
            break;
        }
        let beta = r_next / r_k;
        for i in 0..4 {
            p[i] = p[i] * beta + r[i];
        }
        r_k = r_next;
    }
    Ok(())
}

/// `exp(1j * (coeff * p[1] + p[0]))` and `exp(1j * (coeff * p[3] + p[2]))`.
fn param_to_gain(p: &[f64; 4], coeff: f64) -> [C64; 2] {
    let a = coeff * p[1] + p[0];
    let b = coeff * p[3] + p[2];
    [C64::new(a.cos(), a.sin()), C64::new(b.cos(), b.sin())]
}

/// `update_gain_flags` for one gain.
fn flag_ladder(state: &mut GainState, loop_idx: usize, stop2: f64) -> (bool, bool) {
    if state.flag == 1 {
        return (false, true);
    }
    let mut km1_abs2 = 0.;
    let mut km0_abs2_diff = 0.;
    for k in 0..2 {
        let (old, new) = (state.km1_gain[k], state.gain[k]);
        let diff = old - new;
        km1_abs2 += old.re * old.re + old.im * old.im;
        km0_abs2_diff += diff.re * diff.re + diff.im * diff.im;
    }
    if km1_abs2 == 0. {
        state.flag = 1;
        state.gain = [ONE, ONE];
        return (false, true);
    }
    let km1_abs2_diff = state.km1_abs2_diff;
    state.km1_abs2_diff = km0_abs2_diff;
    if loop_idx < 2 {
        return (false, false);
    }
    let km1_trend = state.trend;
    let km0_trend = km1_trend + km0_abs2_diff - km1_abs2_diff;
    state.trend = km0_trend;
    let mut converged = false;
    if km0_abs2_diff / km1_abs2 < stop2 {
        state.flag = 0;
        converged = true;
    } else if km0_trend < km1_trend && km1_trend < NUMBNESS {
        state.flag = 0;
    } else if km0_trend > km1_trend && km1_trend > NUMBNESS {
        state.flag = if state.flag != 0 { 1 } else { -1 };
    }
    if state.flag == 1 {
        state.gain = [ONE, ONE];
        return (converged, true);
    }
    (converged, false)
}

/// One cell's residual and its `elem` terms, `[p side, q side]`, the
/// serial loop's arithmetic (`research/selfcal-fastest.md`: computed once
/// per cell, for both sides).
#[inline(always)]
fn cell_terms(problem: &Problem, local: &[usize], gains: &[GainState], c: &CellRef) -> [Terms; 2] {
    let na = problem.nant;
    let (p, q, cell) = (c.p as usize, c.q as usize, c.cell);
    let chan = cell % problem.nchan;
    let li = local[chan];
    let w: [f64; 4] = std::array::from_fn(|k| f64::from(problem.weights[4 * cell + k]));
    let data = jones::from_f32(&problem.data[8 * cell..8 * cell + 8]);
    let m = model_at(problem, cell, chan);
    let (gp, gq) = (gains[li * na + p].gain, gains[li * na + q].gain);
    let (dp, dq) = (diag(&gp), diag(&gq));
    let rop_pq = jones::mul(&dq, &jones::adjoint(&m));
    let v_pq = jones::mul(
        &jones::mul(&jones::adjoint(&IDENTITY), &dp),
        &jones::adjoint(&rop_pq),
    );
    let r: Jones = std::array::from_fn(|k| {
        let n = if data[k].re == 0. && data[k].im == 0. {
            C64::ZERO
        } else {
            C64::new((v_pq[k].norm2() / data[k].norm2()).sqrt(), 0.)
        };
        data[k] * n - v_pq[k]
    });
    let wr_pq: Jones = std::array::from_fn(|k| real_scale(r[k], w[k]));
    let rop_qp = jones::mul(&dp, &m);
    let wr_qp = jones::adjoint(&wr_pq);
    [
        elem_terms(&rop_pq, &w, &gp, &wr_pq),
        elem_terms(&rop_qp, &w, &gq, &wr_qp),
    ]
}

/// [`cell_terms`] on the parallel hands (#414): only correlations 0 and 3
/// of the data, weights, model, residual and operators reach the terms (the
/// cross-hand residuals are zeroed in `elem_terms`), so only they are
/// computed, each by `cell_terms`'s operations without the literal zeros
/// and ones of `diag` and `IDENTITY`: `rop_pq = g_q conj(M)`,
/// `v_pq = g_p conj(rop_pq)`, `rop_qp = g_p M` per hand. The same terms
/// under [`inputs_bounded`] and [`gain_bounded`].
#[inline(always)]
fn cell_terms_par(
    problem: &Problem,
    local: &[usize],
    gains: &[GainState],
    c: &CellRef,
) -> [Terms; 2] {
    let na = problem.nant;
    let (p, q, cell) = (c.p as usize, c.q as usize, c.cell);
    let chan = cell % problem.nchan;
    let li = local[chan];
    let wt = &problem.weights[4 * cell..4 * cell + 4];
    let w = [f64::from(wt[0]), f64::from(wt[3])];
    let d = &problem.data[8 * cell..8 * cell + 8];
    let data = [
        C64::new(f64::from(d[0]), f64::from(d[1])),
        C64::new(f64::from(d[6]), f64::from(d[7])),
    ];
    let m = match problem.model {
        Model::Stored(m) => {
            let m = &m[8 * cell..8 * cell + 8];
            [
                C64::new(f64::from(m[0]), f64::from(m[1])),
                C64::new(f64::from(m[6]), f64::from(m[7])),
            ]
        }
        Model::Scalar(s) => [C64::new(s[chan], 0.), C64::new(s[chan], 0.)],
    };
    let (gp, gq) = (gains[li * na + p].gain, gains[li * na + q].gain);
    let rop_pq = [gq[0] * m[0].conj(), gq[1] * m[1].conj()];
    let v_pq = [gp[0] * rop_pq[0].conj(), gp[1] * rop_pq[1].conj()];
    let r: [C64; 2] = std::array::from_fn(|k| {
        let n = if data[k].re == 0. && data[k].im == 0. {
            C64::ZERO
        } else {
            C64::new((v_pq[k].norm2() / data[k].norm2()).sqrt(), 0.)
        };
        data[k] * n - v_pq[k]
    });
    let wr_pq = [real_scale(r[0], w[0]), real_scale(r[1], w[1])];
    let rop_qp = [gp[0] * m[0], gp[1] * m[1]];
    let wr_qp = [wr_pq[0].conj(), wr_pq[1].conj()];
    [
        elem_terms_par(rop_pq, w, &gp, wr_pq),
        elem_terms_par(rop_qp, w, &gq, wr_qp),
    ]
}

/// Cells per block of the two-phase accumulation (the block's terms, 64
/// bytes a cell, stay in cache for the second phase), and per task of the
/// first phase.
const ACC_BLOCK: usize = 1 << 17;
const ACC_CHUNK: usize = 1 << 11;

#[inline(always)]
fn compute_cell_terms_chunk_body(
    problem: &Problem,
    local: &[usize],
    gains: &[GainState],
    par: bool,
    cells: &[CellRef],
    out: &mut [[Terms; 2]],
) {
    if par {
        for (t, c) in out.iter_mut().zip(cells) {
            *t = cell_terms_par(problem, local, gains, c);
        }
    } else {
        for (t, c) in out.iter_mut().zip(cells) {
            *t = cell_terms(problem, local, gains, c);
        }
    }
}

fn compute_cell_terms_chunk_scalar(
    problem: &Problem,
    local: &[usize],
    gains: &[GainState],
    par: bool,
    cells: &[CellRef],
    out: &mut [[Terms; 2]],
) {
    compute_cell_terms_chunk_body(problem, local, gains, par, cells, out);
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn compute_cell_terms_chunk_avx2(
    problem: &Problem,
    local: &[usize],
    gains: &[GainState],
    par: bool,
    cells: &[CellRef],
    out: &mut [[Terms; 2]],
) {
    compute_cell_terms_chunk_body(problem, local, gains, par, cells, out);
}

#[inline(always)]
#[allow(clippy::too_many_arguments)]
fn accumulate_antenna_block_body(
    rows: &[RowRef],
    cur: &mut usize,
    b0: usize,
    b1: usize,
    nchan: usize,
    cells: &[CellRef],
    coeff: &[f64],
    terms: &[[Terms; 2]],
    s: &mut ParamState,
) {
    while let Some(r) = rows.get(*cur) {
        if r.start >= b1 {
            break;
        }
        for i in r.start.max(b0)..r.end.min(b1) {
            let k = coeff[cells[i].cell % nchan];
            let t = &terms[i - b0];
            if r.side & SIDE_P != 0 {
                elem_add(&t[0], k, &mut s.jhr, &mut s.jhj);
            }
            if r.side & SIDE_Q != 0 {
                // `p == q`: after its `p` side.
                elem_add(&t[1], k, &mut s.jhr, &mut s.jhj);
            }
        }
        if r.end > b1 {
            break;
        }
        *cur += 1;
    }
}

#[allow(clippy::too_many_arguments)]
fn accumulate_antenna_block_scalar(
    rows: &[RowRef],
    cur: &mut usize,
    b0: usize,
    b1: usize,
    nchan: usize,
    cells: &[CellRef],
    coeff: &[f64],
    terms: &[[Terms; 2]],
    s: &mut ParamState,
) {
    accumulate_antenna_block_body(rows, cur, b0, b1, nchan, cells, coeff, terms, s);
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
#[allow(clippy::too_many_arguments)]
unsafe fn accumulate_antenna_block_avx2(
    rows: &[RowRef],
    cur: &mut usize,
    b0: usize,
    b1: usize,
    nchan: usize,
    cells: &[CellRef],
    coeff: &[f64],
    terms: &[[Terms; 2]],
    s: &mut ParamState,
) {
    accumulate_antenna_block_body(rows, cur, b0, b1, nchan, cells, coeff, terms, s);
}

#[inline(always)]
fn accumulate_serial_cells_body(
    problem: &Problem,
    coeff: &[f64],
    local: &[usize],
    gains: &[GainState],
    cells: &[CellRef],
    par: bool,
    params: &mut [ParamState],
) {
    let nchan = problem.nchan;
    for c in cells {
        let (p, q) = (c.p as usize, c.q as usize);
        let k = coeff[c.cell % nchan];
        let [tp, tq] = if par {
            cell_terms_par(problem, local, gains, c)
        } else {
            cell_terms(problem, local, gains, c)
        };
        let sp = &mut params[p];
        elem_add(&tp, k, &mut sp.jhr, &mut sp.jhj);
        let sq = &mut params[q];
        elem_add(&tq, k, &mut sq.jhr, &mut sq.jhj);
    }
}

fn accumulate_serial_cells_scalar(
    problem: &Problem,
    coeff: &[f64],
    local: &[usize],
    gains: &[GainState],
    cells: &[CellRef],
    par: bool,
    params: &mut [ParamState],
) {
    accumulate_serial_cells_body(problem, coeff, local, gains, cells, par, params);
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn accumulate_serial_cells_avx2(
    problem: &Problem,
    coeff: &[f64],
    local: &[usize],
    gains: &[GainState],
    cells: &[CellRef],
    par: bool,
    params: &mut [ParamState],
) {
    accumulate_serial_cells_body(problem, coeff, local, gains, cells, par, params);
}

impl Interval {
    /// `jhj` and `jhr` of every antenna. With more than one thread in the
    /// pool, per block of `ACC_BLOCK` cells: every cell's terms of both
    /// sides in parallel over the cells (each residual computed once), then
    /// one task per antenna adding its cells' terms in the serial loop's
    /// order (`research/selfcal-fastest.md`; `research/sd-parallel.md` had
    /// each antenna compute its own residuals, so twice per cell); with one
    /// thread, the serial loop. Both give the same bits.
    /// Whether this accumulation may take the parallel-hand kernels (#414).
    fn parallel_hands(&self) -> bool {
        self.inputs_bounded && self.gains.iter().all(|g| gain_bounded(&g.gain))
    }

    fn accumulate(&mut self, problem: &Problem, coeff: &[f64], local: &[usize]) {
        if rayon::current_num_threads() <= 1 {
            self.accumulate_serial(problem, coeff, local);
            return;
        }
        self.accumulate_blocked(problem, coeff, local, ACC_BLOCK, ACC_CHUNK);
    }

    /// `accumulate`'s parallel path with blocks of `block` cells and first
    /// phase tasks of `chunk` cells (any sizes give the same bits).
    fn accumulate_blocked(
        &mut self,
        problem: &Problem,
        coeff: &[f64],
        local: &[usize],
        block: usize,
        chunk: usize,
    ) {
        let (block_len, chunk) = (block.max(1), chunk.max(1));
        let par = self.parallel_hands();
        let Interval {
            params,
            gains,
            cells,
            ant_rows,
            ..
        } = self;
        let (gains, cells) = (&*gains, &*cells);
        for s in params.iter_mut() {
            s.jhj = [0.; 16];
            s.jhr = [0.; 4];
        }
        let nchan = problem.nchan;
        let mut terms = vec![[[0f64; 4]; 2]; block_len.min(cells.len())];
        // Per antenna, its first row not yet added in full.
        let mut cursor = vec![0usize; params.len()];
        for b0 in (0..cells.len()).step_by(block_len) {
            let block = &cells[b0..(b0 + block_len).min(cells.len())];
            let b1 = b0 + block.len();
            let terms = &mut terms[..block.len()];
            let use_avx2 = has_avx2();
            let _ = use_avx2;
            terms
                .par_chunks_mut(chunk)
                .zip(block.par_chunks(chunk))
                .for_each(|(t, c)| {
                    #[cfg(target_arch = "x86_64")]
                    if use_avx2 {
                        // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
                        unsafe { compute_cell_terms_chunk_avx2(problem, local, gains, par, c, t) };
                        return;
                    }
                    compute_cell_terms_chunk_scalar(problem, local, gains, par, c, t);
                });
            let terms = &*terms;
            params
                .par_iter_mut()
                .zip(ant_rows.par_iter())
                .zip(cursor.par_iter_mut())
                .with_max_len(1)
                .for_each(|((s, rows), cur)| {
                    #[cfg(target_arch = "x86_64")]
                    if use_avx2 {
                        // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
                        unsafe {
                            accumulate_antenna_block_avx2(
                                rows, cur, b0, b1, nchan, cells, coeff, terms, s,
                            )
                        };
                        return;
                    }
                    accumulate_antenna_block_scalar(
                        rows, cur, b0, b1, nchan, cells, coeff, terms, s,
                    );
                });
        }
    }

    /// The serial loop over the cells (main's `accumulate` up to 2026-12-07).
    fn accumulate_serial(&mut self, problem: &Problem, coeff: &[f64], local: &[usize]) {
        for s in self.params.iter_mut() {
            s.jhj = [0.; 16];
            s.jhr = [0.; 4];
        }
        let par = self.parallel_hands();
        #[cfg(target_arch = "x86_64")]
        if has_avx2() {
            // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
            unsafe {
                accumulate_serial_cells_avx2(
                    problem,
                    coeff,
                    local,
                    &self.gains,
                    &self.cells,
                    par,
                    &mut self.params,
                )
            };
            return;
        }
        accumulate_serial_cells_scalar(
            problem,
            coeff,
            local,
            &self.gains,
            &self.cells,
            par,
            &mut self.params,
        );
    }

    fn iterate(
        &mut self,
        problem: &Problem,
        coeff: &[f64],
        local: &[usize],
        loop_idx: usize,
        stop2: f64,
    ) -> Result<(usize, usize), Error> {
        let na = problem.nant;
        self.accumulate(problem, coeff, local);
        for s in self.params.iter_mut() {
            conjugate_gradient(&s.jhj, &s.jhr, &mut s.update)?;
        }
        for s in self.params.iter_mut() {
            for k in 0..4 {
                s.update[k] /= 2.;
                s.params[k] += s.update[k];
            }
        }
        for (li, &chan) in self.channels.iter().enumerate() {
            for a in 0..na {
                let g = &mut self.gains[li * na + a];
                g.gain = if g.flag == 1 {
                    [ONE, ONE]
                } else {
                    param_to_gain(&self.params[a].params, coeff[chan])
                };
            }
        }
        let (mut converged, mut flagged) = (0, 0);
        for g in self.gains.iter_mut() {
            let (c, x) = flag_ladder(g, loop_idx, stop2);
            converged += usize::from(c);
            flagged += usize::from(x);
            g.km1_gain = g.gain;
        }
        for (a, s) in self.params.iter_mut().enumerate() {
            s.flag = (0..self.channels.len()).all(|li| self.gains[li * na + a].flag == 1);
            if s.flag {
                s.params = [0.; 4];
            }
        }
        Ok((converged, flagged))
    }
}

/// snelkat's offset start (post hoc, `research/c2c-bandpass.md` section 6; not
/// QuartiCal's): per interval, frequency bin, antenna and hand, the phase of
/// the refant baselines' averaged `V conj(M)` (averaged as `Delay.init_term`
/// averages the data) derotated by the estimated delay about `nu_mid`,
/// `arg sum_c d_c exp(-2 pi i tau (nu_c - nu_mid))`, with the estimate's
/// sign convention (negated
/// where the antenna is the second of a row to the refant). `delays` is
/// `initial_estimate`'s output (seconds).
pub fn offset_estimate(
    problem: &Problem,
    freq: &[f64],
    flags_cell: &[bool],
    refant: usize,
    delays: &[[f64; 2]],
) -> Vec<[f64; 2]> {
    let (na, nchan, nfb) = (problem.nant, problem.nchan, problem.nfreq_bins);
    let mid = mid_frequency(freq);
    let two_pi = 2. * std::f64::consts::PI;
    let mut out = vec![[0f64; 2]; problem.ntime_bins * nfb * na];
    let mut channels = vec![Vec::new(); nfb];
    for (chan, &f) in problem.freq_bin.iter().enumerate() {
        channels[f as usize].push(chan);
    }
    let mut start = 0;
    for t in 0..problem.ntime_bins {
        let end = start
            + problem.time_bin[start..]
                .iter()
                .take_while(|&&b| b as usize == t)
                .count();
        let mut sum = vec![[C64::ZERO; 4]; na * nchan];
        let mut count = vec![0u64; na * nchan];
        // +1 where the antenna is first in a row to the refant, -1 second.
        let mut sign = vec![0f64; na];
        for row in start..end {
            let (p, q) = (
                problem.antenna1[row] as usize,
                problem.antenna2[row] as usize,
            );
            if p == q || (p != refant && q != refant) {
                continue;
            }
            let ant = if p == refant { q } else { p };
            sign[ant] = if p == refant { -1. } else { 1. };
            for chan in 0..nchan {
                let cell = row * nchan + chan;
                if flags_cell[cell] {
                    continue;
                }
                // Post hoc (section 6, third change): the datum times the
                // conjugate model, so that a model phase (a pre-applied G
                // corrupts the model) is not taken for an offset.
                let d = jones::from_f32(&problem.data[8 * cell..8 * cell + 8]);
                let m = model_at(problem, cell, chan);
                let s = &mut sum[ant * nchan + chan];
                for k in 0..4 {
                    s[k] = s[k] + d[k] * m[k].conj();
                }
                count[ant * nchan + chan] += 1;
            }
        }
        start = end;
        for (fb, chans) in channels.iter().enumerate() {
            let base = (t * nfb + fb) * na;
            for a in 0..na {
                if sign[a] == 0. {
                    continue;
                }
                for (h, corr) in [(0usize, 0usize), (1, 3)] {
                    let raw = sign[a] * delays[base + a][h];
                    let mut acc = C64::ZERO;
                    for &c in chans {
                        let n = count[a * nchan + c];
                        if n == 0 {
                            continue;
                        }
                        let v = sum[a * nchan + c][corr];
                        let v = C64::new(v.re / n as f64, v.im / n as f64);
                        let x = -two_pi * raw * (freq[c] - mid);
                        acc = acc + v * C64::new(x.cos(), x.sin());
                    }
                    if acc.re != 0. || acc.im != 0. {
                        out[base + a][h] = sign[a] * acc.im.atan2(acc.re);
                    }
                }
            }
        }
    }
    out
}

/// Solve `delay_and_offset` as QuartiCal 0.2.7 does, with the FFT initial
/// estimate when `estimate_antenna` is set and `reference_params` when
/// `reference_antenna` is set. `freq` holds the channel frequencies (Hz).
pub fn solve(problem: &Problem, freq: &[f64], settings: &Settings) -> Result<Solution, Error> {
    solve_with(problem, freq, settings, false)
}

/// `solve`, optionally with snelkat's offset start (`offset_estimate`): the
/// offsets start at the FFT peak's derotated phase instead of 0
/// (QuartiCal's start; `false` is `solve`). Post hoc, see
/// `offset_estimate`.
pub fn solve_with(
    problem: &Problem,
    freq: &[f64],
    settings: &Settings,
    start_offsets: bool,
) -> Result<Solution, Error> {
    solve_traced(problem, freq, settings, start_offsets, None, Kept::None)
}

/// `solve_with`, also returning the counts its global stop test sums per
/// iteration (`diag::Trace`, task W3b); recording changes no arithmetic.
pub fn solve_counted(
    problem: &Problem,
    freq: &[f64],
    settings: &Settings,
    start_offsets: bool,
) -> (Result<Solution, Error>, Trace) {
    let mut trace = Trace::default();
    let result = solve_traced(
        problem,
        freq,
        settings,
        start_offsets,
        Some(&mut trace),
        Kept::None,
    );
    (result, trace)
}

/// The global stop test's counts of the other chunks of a chunked solve
/// (`research/selfcal-fastest.md`): per iteration `(converged, flagged)`
/// summed over them (at least `max_iterations` entries), and their gains.
pub struct Prior<'a> {
    pub counts: &'a [(usize, usize)],
    pub ngains: usize,
}

/// What a traced solve keeps after each iteration `k`, enough to finish the
/// same chunk later at any iteration without iterating again
/// (`research/selfcal-fastest.md`): per interval and antenna the parameters
/// (`params[4 (k nparam + i)..]`) and flag, per gain the flag that the
/// finish would give it (`gain_flags[k ngain + (t nchan + chan) nant + a]`,
/// 1 where it is flagged or its trend is over `TREND_LIMIT`), and the
/// chunk's own converged fraction.
pub struct Snapshots<'a> {
    pub params: &'a mut [f64],
    pub param_flags: &'a mut [i8],
    pub gain_flags: &'a mut [i8],
    pub fractions: &'a mut [f64],
}

impl Snapshots<'_> {
    /// The iterations these buffers hold.
    pub fn iterations(&self) -> usize {
        self.fractions.len()
    }

    fn fits(&self, problem: &Problem) -> bool {
        let n = self.iterations();
        let nparam = problem.ntime_bins * problem.nfreq_bins * problem.nant;
        let ngain = problem.ntime_bins * problem.nchan * problem.nant;
        self.params.len() == 4 * n * nparam
            && self.param_flags.len() == n * nparam
            && self.gain_flags.len() == n * ngain
    }

    fn record(&mut self, ivs: &[Interval], problem: &Problem, k: usize, fraction: f64) {
        let (na, nchan) = (problem.nant, problem.nchan);
        let nparam = ivs.len() * na;
        let ngain = problem.ntime_bins * nchan * na;
        for (i, iv) in ivs.iter().enumerate() {
            let t = i / problem.nfreq_bins;
            for (a, st) in iv.params.iter().enumerate() {
                let j = k * nparam + i * na + a;
                self.params[4 * j..4 * j + 4].copy_from_slice(&st.params);
                self.param_flags[j] = i8::from(st.flag);
            }
            for (li, &chan) in iv.channels.iter().enumerate() {
                for a in 0..na {
                    let g = &iv.gains[li * na + a];
                    let finished = g.flag == 1 || g.trend > TREND_LIMIT;
                    self.gain_flags[k * ngain + (t * nchan + chan) * na + a] = i8::from(finished);
                }
            }
        }
        self.fractions[k] = fraction;
    }

    /// The intervals' state after iteration `k` as `finish` reads it: the
    /// parameters and flags, each gain's finished flag (trend 0), and its
    /// gain as `iterate` left it (`ONE` where flagged, else from the
    /// parameters).
    fn restore(&self, ivs: &mut [Interval], problem: &Problem, coeff: &[f64], k: usize) {
        let (na, nchan) = (problem.nant, problem.nchan);
        let nparam = ivs.len() * na;
        let ngain = problem.ntime_bins * nchan * na;
        for (i, iv) in ivs.iter_mut().enumerate() {
            let t = i / problem.nfreq_bins;
            for (a, st) in iv.params.iter_mut().enumerate() {
                let j = k * nparam + i * na + a;
                st.params.copy_from_slice(&self.params[4 * j..4 * j + 4]);
                st.flag = self.param_flags[j] != 0;
            }
            for (li, &chan) in iv.channels.iter().enumerate() {
                for a in 0..na {
                    let g = &mut iv.gains[li * na + a];
                    g.flag = self.gain_flags[k * ngain + (t * nchan + chan) * na + a];
                    g.trend = 0.;
                    g.gain = if g.flag == 1 {
                        [ONE, ONE]
                    } else {
                        param_to_gain(&iv.params[a].params, coeff[chan])
                    };
                }
            }
        }
    }
}

/// How a solve relates to the other chunks of a chunked solve
/// (`research/selfcal-fastest.md`).
pub enum Kept<'a, 'b> {
    None,
    /// The stop test on these counts plus the solve's own (the last chunk).
    Prior(Prior<'a>),
    /// Keep every iteration's state (a traced chunk before the last).
    Record(&'b mut Snapshots<'a>),
}

/// `solve_counted` that also keeps every iteration's state in `snapshots`
/// (`research/selfcal-fastest.md`): with the stop test off, a later
/// `solve_from_snapshot` of the same chunk at iteration `k` equals
/// `solve_with` for `k` iterations with the stop test off, bit for bit.
pub fn solve_recorded(
    problem: &Problem,
    freq: &[f64],
    settings: &Settings,
    start_offsets: bool,
    snapshots: &mut Snapshots,
) -> (Result<Solution, Error>, Trace) {
    let mut trace = Trace::default();
    if !snapshots.fits(problem) || snapshots.iterations() < settings.max_iterations.max(1) {
        return (Err(Error::Shape("snapshot buffers")), trace);
    }
    let result = solve_traced(
        problem,
        freq,
        settings,
        start_offsets,
        Some(&mut trace),
        Kept::Record(snapshots),
    );
    (result, trace)
}

/// `solve_with` whose stop test also sums `prior`, the counts of the other
/// chunks of a chunked solve (`research/selfcal-fastest.md`): the one-call
/// solve's stop, found while this chunk iterates. `converged_fraction` is
/// the stop test's (all chunks').
pub fn solve_with_prior(
    problem: &Problem,
    freq: &[f64],
    settings: &Settings,
    start_offsets: bool,
    prior: Prior,
) -> Result<Solution, Error> {
    if prior.counts.len() < settings.max_iterations.max(1) {
        return Err(Error::Shape("prior counts"));
    }
    solve_traced(
        problem,
        freq,
        settings,
        start_offsets,
        None,
        Kept::Prior(prior),
    )
}

/// The solution of a chunk after `iterations` iterations from its
/// `solve_recorded` snapshots, without iterating
/// (`research/selfcal-fastest.md`); `settings` as that solve's.
pub fn solve_from_snapshot(
    problem: &Problem,
    freq: &[f64],
    settings: &Settings,
    snapshots: &Snapshots,
    iterations: usize,
) -> Result<Solution, Error> {
    check(problem, freq, settings)?;
    if !snapshots.fits(problem) || iterations == 0 || iterations > snapshots.iterations() {
        return Err(Error::Shape("snapshot buffers or iterations"));
    }
    let flags_cell = crate::solve::data_flags(problem);
    let mut ivs = intervals(problem, &flags_cell);
    let mid = mid_frequency(freq);
    let coeff: Vec<f64> = freq
        .iter()
        .map(|&nu| 2. * std::f64::consts::PI * (nu / mid - 1.))
        .collect();
    snapshots.restore(&mut ivs, problem, &coeff, iterations - 1);
    let fraction = snapshots.fractions[iterations - 1];
    Ok(finish(
        ivs, problem, settings, &coeff, mid, iterations, fraction,
    ))
}

fn solve_traced(
    problem: &Problem,
    freq: &[f64],
    settings: &Settings,
    start_offsets: bool,
    mut trace: Option<&mut Trace>,
    mut kept: Kept,
) -> Result<Solution, Error> {
    check(problem, freq, settings)?;
    let na = problem.nant;
    let nchan = problem.nchan;
    let flags_cell = crate::solve::data_flags(problem);
    let mut ivs = intervals(problem, &flags_cell);
    let mid = mid_frequency(freq);
    let mut local = vec![0usize; nchan];
    for iv in &ivs {
        for (i, &c) in iv.channels.iter().enumerate() {
            local[c] = i;
        }
    }
    if let Some(r) = settings.estimate_antenna {
        let est = initial_estimate(problem, freq, &flags_cell, r);
        let off = if start_offsets {
            offset_estimate(problem, freq, &flags_cell, r, &est)
        } else {
            vec![[0f64; 2]; est.len()]
        };
        for (i, iv) in ivs.iter_mut().enumerate() {
            for (a, s) in iv.params.iter_mut().enumerate() {
                let (e, o) = (est[i * na + a], off[i * na + a]);
                s.params = [o[0], e[0], o[1], e[1]];
            }
        }
    } else if let (true, Some(r)) = (settings.offset_start_at_zero, settings.reference_antenna) {
        // #535 (research/sd-start-535.md): the offsets of the refant
        // baselines at zero delay, so that no offset beyond +-90 degrees
        // turns the first delay steps away from the truth.
        let zero = vec![[0f64; 2]; problem.ntime_bins * problem.nfreq_bins * na];
        let off = offset_estimate(problem, freq, &flags_cell, r, &zero);
        for (i, iv) in ivs.iter_mut().enumerate() {
            for (a, s) in iv.params.iter_mut().enumerate() {
                let o = off[i * na + a];
                s.params = [o[0], 0., o[1], 0.];
            }
        }
    }
    // init_term: gains from the parameters by the unscaled formula
    // (`coeff = 2 pi (nu - mid)`), then the flags applied.
    let coeff0: Vec<f64> = freq
        .iter()
        .map(|&nu| 2. * std::f64::consts::PI * (nu / 1.0 - mid))
        .collect();
    for iv in ivs.iter_mut() {
        for (li, &chan) in iv.channels.iter().enumerate() {
            for a in 0..na {
                let g = &mut iv.gains[li * na + a];
                g.gain = if g.flag != 0 {
                    [ONE, ONE]
                } else {
                    param_to_gain(&iv.params[a].params, coeff0[chan])
                };
                g.km1_gain = g.gain;
            }
        }
        for s in iv.params.iter_mut() {
            if s.flag {
                s.params = [0.; 4];
            }
            // active_params[..., 1::2] *= mid_freq
            s.params[1] *= mid;
            s.params[3] *= mid;
        }
    }
    let coeff: Vec<f64> = freq
        .iter()
        .map(|&nu| 2. * std::f64::consts::PI * (nu / mid - 1.))
        .collect();
    let ngains = problem.ntime_bins * nchan * na;
    let stop2 = settings.stop_criterion * settings.stop_criterion;
    let iterations = settings.max_iterations.max(1);
    let mut done = 0;
    let mut fraction = 0.;
    for loop_idx in 0..iterations {
        let counts: Vec<(usize, usize)> = match ivs
            .par_iter_mut()
            .map(|iv| iv.iterate(problem, &coeff, &local, loop_idx, stop2))
            .collect::<Result<_, _>>()
        {
            Ok(counts) => counts,
            Err(error) => {
                if let Some(t) = trace.as_deref_mut() {
                    t.error_iteration = Some(loop_idx);
                }
                return Err(error);
            }
        };
        let (c, x) = counts.iter().fold((0, 0), |(c, x), r| (c + r.0, x + r.1));
        if let Some(t) = trace.as_deref_mut() {
            t.counts.push((c, x));
        }
        let own = |c: usize, x: usize, n: usize| {
            let solvable = n - x;
            if solvable > 0 {
                c as f64 / solvable as f64
            } else {
                0.
            }
        };
        fraction = match &mut kept {
            Kept::None => own(c, x, ngains),
            Kept::Record(s) => {
                let f = own(c, x, ngains);
                s.record(&ivs, problem, loop_idx, f);
                f
            }
            Kept::Prior(p) => {
                let (pc, px) = p.counts[loop_idx];
                own(pc + c, px + x, p.ngains + ngains)
            }
        };
        done = loop_idx + 1;
        if fraction >= settings.stop_fraction {
            break;
        }
    }
    Ok(finish(ivs, problem, settings, &coeff, mid, done, fraction))
}

/// The end of a solve after `done` iterations: `finalize_gain_flags`, the
/// referencing, and the `Solution`.
fn finish(
    mut ivs: Vec<Interval>,
    problem: &Problem,
    settings: &Settings,
    coeff: &[f64],
    mid: f64,
    done: usize,
    fraction: f64,
) -> Solution {
    let na = problem.nant;
    let nchan = problem.nchan;
    let ngains = problem.ntime_bins * nchan * na;
    for iv in ivs.iter_mut() {
        for g in iv.gains.iter_mut() {
            if g.trend > TREND_LIMIT {
                g.flag = 1;
                g.gain = [ONE, ONE];
            } else if g.flag == -1 {
                g.flag = 0;
            }
        }
        if let Some(r) = settings.reference_antenna {
            let rp = iv.params[r].params;
            for s in iv.params.iter_mut() {
                if !s.flag {
                    for (p, r) in s.params.iter_mut().zip(&rp) {
                        *p -= r;
                    }
                }
            }
            for (li, &chan) in iv.channels.iter().enumerate() {
                for a in 0..na {
                    iv.gains[li * na + a].gain = param_to_gain(&iv.params[a].params, coeff[chan]);
                }
            }
            for s in iv.params.iter_mut() {
                if s.flag {
                    s.params = [0.; 4];
                }
            }
            for g in iv.gains.iter_mut() {
                if g.flag != 0 {
                    g.gain = [ONE, ONE];
                }
            }
        }
    }
    let mut delays = Vec::with_capacity(ivs.len() * na);
    let mut offsets = Vec::with_capacity(ivs.len() * na);
    let mut flags = Vec::with_capacity(ivs.len() * na);
    for iv in &ivs {
        for s in &iv.params {
            delays.push([s.params[1] / mid, s.params[3] / mid]);
            offsets.push([s.params[0], s.params[2]]);
            flags.push(i8::from(s.flag));
        }
    }
    let mut gains = vec![[ONE, ONE]; ngains];
    let mut gain_flags = vec![1i8; ngains];
    for (i, iv) in ivs.iter().enumerate() {
        let t = i / problem.nfreq_bins;
        for (li, &chan) in iv.channels.iter().enumerate() {
            for a in 0..na {
                let g = &iv.gains[li * na + a];
                gains[(t * nchan + chan) * na + a] = g.gain;
                gain_flags[(t * nchan + chan) * na + a] = g.flag;
            }
        }
    }
    Solution {
        delays,
        offsets,
        flags,
        gains,
        gain_flags,
        iterations: done,
        converged_fraction: fraction,
    }
}

/// Cells per parallel task of `delay_errors`, and per serial fold.
const ERROR_CHUNK: usize = 1 << 14;
const ERROR_GROUP: usize = 1 << 20;

/// `delay_errors`' terms of one cell per hand: `None` where the serial loop
/// skips the hand (weight NaN or not positive), else `(w |scaled - v|^2,
/// w |v|^2)`; `None` for both where an antenna is flagged.
fn error_terms(
    problem: &Problem,
    freq: &[f64],
    mid: f64,
    d: &[[f64; 2]],
    o: &[[f64; 2]],
    f: &[i8],
    c: &CellRef,
) -> [Option<(f64, f64)>; 2] {
    let (p, q, cell) = (c.p as usize, c.q as usize, c.cell);
    let mut out = [None; 2];
    if f[p] != 0 || f[q] != 0 {
        return out;
    }
    let chan = cell % problem.nchan;
    let x = 2. * std::f64::consts::PI * (freq[chan] - mid);
    let data = jones::from_f32(&problem.data[8 * cell..8 * cell + 8]);
    let m = model_at(problem, cell, chan);
    for (h, k) in [(0usize, 0usize), (1, 3)] {
        let w = f64::from(problem.weights[4 * cell + k]);
        if w.is_nan() || w <= 0. {
            continue;
        }
        let phase = x * (d[p][h] - d[q][h]) + (o[p][h] - o[q][h]);
        let v = m[k] * C64::new(phase.cos(), phase.sin());
        // Post hoc (section 6): the residual of the kernel's
        // phase-only fit, the datum scaled to the model's
        // amplitude, so that an amplitude the term does not
        // carry (an unapplied G) does not enter chi2.
        let a = data[k].norm2();
        let scaled = if a > 0. {
            real_scale(data[k], (v.norm2() / a).sqrt())
        } else {
            data[k]
        };
        out[h] = Some((w * (scaled - v).norm2(), w * v.norm2()));
    }
    out
}

/// snelkat's delay error with the offset (`research/c2c-bandpass.md` section
/// 1, with section 6's post-hoc residual), in seconds: per interval `chi2`
/// of the phase-only residual (each datum scaled to the amplitude of the
/// model `g_p M g_q^*`, `g = exp(i (2 pi tau (nu - nu_mid) + phi))`) over
/// the unflagged parallel-hand cells with positive weight whose antennas are
/// unflagged, `k2 = chi2 / max(nWt - nPar, 1)` (one tangential component
/// per cell) with `nPar` two per unflagged antenna and hand; per antenna and hand
/// `S_k = sum w x^k |V|^2` (`x = 2 pi (nu - nu_mid)`) and `err = sqrt(k2 S0
/// / (S0 S2 - S1^2))`, the offset marginalised (0 where the determinant is
/// not positive or the antenna is flagged).
pub fn delay_errors(
    problem: &Problem,
    freq: &[f64],
    delays: &[[f64; 2]],
    offsets: &[[f64; 2]],
    flags: &[i8],
) -> Result<Vec<[f64; 2]>, Error> {
    let na = problem.nant;
    let nparam = problem.ntime_bins * problem.nfreq_bins * na;
    if delays.len() != nparam || offsets.len() != nparam || flags.len() != nparam {
        return Err(Error::Shape("delays, offsets or flags length"));
    }
    check(
        problem,
        freq,
        &Settings {
            reference_antenna: None,
            estimate_antenna: None,
            offset_start_at_zero: false,
            ..Settings::new()
        },
    )?;
    let flags_cell = crate::solve::data_flags(problem);
    let ivs = intervals(problem, &flags_cell);
    let mid = mid_frequency(freq);
    let two_pi = 2. * std::f64::consts::PI;
    let mut err = vec![[0f64; 2]; nparam];
    err.par_chunks_mut(na.max(1))
        .zip(ivs.par_iter())
        .enumerate()
        .for_each(|(i, (err, iv))| {
            let d = &delays[i * na..(i + 1) * na];
            let o = &offsets[i * na..(i + 1) * na];
            let f = &flags[i * na..(i + 1) * na];
            let mut s = vec![[[0f64; 3]; 2]; na];
            let (mut chi2, mut nwt) = (0f64, 0usize);
            // Per cell and hand `(w |r|^2, w |v|^2)` in parallel, then the
            // serial loop's sums over them in its order
            // (`research/sd-parallel.md`): the same bits at any thread count.
            let mut terms = Vec::new();
            for group in iv.cells.chunks(ERROR_GROUP) {
                group
                    .par_chunks(ERROR_CHUNK)
                    .map(|chunk| {
                        chunk
                            .iter()
                            .map(|c| error_terms(problem, freq, mid, d, o, f, c))
                            .collect::<Vec<_>>()
                    })
                    .collect_into_vec(&mut terms);
                for (c, t) in group.iter().zip(terms.iter().flatten()) {
                    let (p, q, cell) = (c.p as usize, c.q as usize, c.cell);
                    if f[p] != 0 || f[q] != 0 {
                        continue;
                    }
                    let x = two_pi * (freq[cell % problem.nchan] - mid);
                    for (h, t) in t.iter().enumerate() {
                        let Some((r2, a2)) = *t else {
                            continue;
                        };
                        chi2 += r2;
                        nwt += 1;
                        for ant in [p, q] {
                            s[ant][h][0] += a2;
                            s[ant][h][1] += a2 * x;
                            s[ant][h][2] += a2 * x * x;
                        }
                    }
                }
            }
            // One real (tangential) residual component per cell and hand.
            let npar = 4 * f.iter().filter(|&&x| x == 0).count();
            let ndof = nwt.saturating_sub(npar).max(1);
            let k2 = chi2 / ndof as f64;
            for a in 0..na {
                if f[a] != 0 {
                    continue;
                }
                for h in 0..2 {
                    let [s0, s1, s2] = s[a][h];
                    let det = s0 * s2 - s1 * s1;
                    if det > 0. && s0 > 0. {
                        err[a][h] = (k2 * s0 / det).sqrt();
                    }
                }
            }
        });
    Ok(err)
}

/// `delay_errors_sandwich`' terms of one cell per hand: `None` where
/// `error_terms` gives none, else `(x, w |v|^2, (w Im(conj(v) r))^2)`, `r`
/// the phase-only residual `error_terms` uses.
fn sandwich_terms(
    problem: &Problem,
    freq: &[f64],
    mid: f64,
    d: &[[f64; 2]],
    o: &[[f64; 2]],
    f: &[i8],
    c: &CellRef,
) -> [Option<(f64, f64, f64)>; 2] {
    let (p, q, cell) = (c.p as usize, c.q as usize, c.cell);
    let mut out = [None; 2];
    if f[p] != 0 || f[q] != 0 {
        return out;
    }
    let chan = cell % problem.nchan;
    let x = 2. * std::f64::consts::PI * (freq[chan] - mid);
    let data = jones::from_f32(&problem.data[8 * cell..8 * cell + 8]);
    let m = model_at(problem, cell, chan);
    for (h, k) in [(0usize, 0usize), (1, 3)] {
        let w = f64::from(problem.weights[4 * cell + k]);
        if w.is_nan() || w <= 0. {
            continue;
        }
        let phase = x * (d[p][h] - d[q][h]) + (o[p][h] - o[q][h]);
        let v = m[k] * C64::new(phase.cos(), phase.sin());
        let a = data[k].norm2();
        let scaled = if a > 0. {
            real_scale(data[k], (v.norm2() / a).sqrt())
        } else {
            data[k]
        };
        let r = scaled - v;
        // Im(conj(v) r): the residual along the phase direction, times |v|.
        let t = v.re * r.im - v.im * r.re;
        out[h] = Some((x, w * v.norm2(), (w * t) * (w * t)));
    }
    out
}

/// The inverse of the symmetric positive-definite `n x n` matrix `a` (row
/// major) by Gauss-Jordan elimination with partial pivoting, or None when a
/// pivot is not positive-definite-sized (singular).
fn invert(a: &[f64], n: usize) -> Option<Vec<f64>> {
    let mut m = a.to_vec();
    let mut inv = vec![0f64; n * n];
    for i in 0..n {
        inv[i * n + i] = 1.;
    }
    let scale = (0..n).map(|i| a[i * n + i].abs()).fold(0f64, f64::max);
    for col in 0..n {
        let piv =
            (col..n).max_by(|&i, &j| m[i * n + col].abs().total_cmp(&m[j * n + col].abs()))?;
        if m[piv * n + col].abs().partial_cmp(&(1e-13 * scale)) != Some(std::cmp::Ordering::Greater)
        {
            return None;
        }
        if piv != col {
            for k in 0..n {
                m.swap(piv * n + k, col * n + k);
                inv.swap(piv * n + k, col * n + k);
            }
        }
        let p = m[col * n + col];
        for k in 0..n {
            m[col * n + k] /= p;
            inv[col * n + k] /= p;
        }
        for i in 0..n {
            if i == col {
                continue;
            }
            let factor = m[i * n + col];
            if factor == 0. {
                continue;
            }
            for k in 0..n {
                m[i * n + k] -= factor * m[col * n + k];
                inv[i * n + k] -= factor * inv[col * n + k];
            }
        }
    }
    Some(inv)
}

/// Issue #101: the delay error from the whole interval's Gauss-Newton
/// Hessian `H` of the delays and offsets of every unflagged antenna (the
/// covariance between antennas kept, not the diagonal) and the sandwich
/// `H^-1 S H^-1`, `S` the sum over cells of the outer products of each
/// cell's score `w Im(conj(v) r) (x, 1)` (`+` for p, `-` for q), scaled by
/// `nWt / (nWt - nPar)`: the residuals measure the noise where it is, so
/// a band whose noise is not what the weights say (a pre-applied B with
/// the weights left as they were, `research/c2b-delay.md` section 7) gets
/// the scatter the delays have. Gauge: per interval (`refant`, one per
/// interval, time-major) the reference antenna is held fixed and gets
/// error 0, so the errors are those of the delays referenced to it; a
/// negative entry takes the first unflagged antenna whose delay and offset
/// are both 0 (the refant after `reference_params`). Where the reference
/// has no data, or `H` is singular, `delay_errors`' value stays.
/// In seconds, the same shape as `delay_errors`; the sums run in the
/// cells' order, so the bits do not depend on the thread count.
pub fn delay_errors_sandwich(
    problem: &Problem,
    freq: &[f64],
    delays: &[[f64; 2]],
    offsets: &[[f64; 2]],
    flags: &[i8],
    refant: &[i32],
) -> Result<Vec<[f64; 2]>, Error> {
    let mut err = delay_errors(problem, freq, delays, offsets, flags)?;
    let na = problem.nant;
    if refant.len() != problem.ntime_bins * problem.nfreq_bins {
        return Err(Error::Shape("refant length"));
    }
    let flags_cell = crate::solve::data_flags(problem);
    let ivs = intervals(problem, &flags_cell);
    let mid = mid_frequency(freq);
    // The delays in units of 1 / xs (xs the largest |2 pi (nu - nu_mid)|),
    // so that delay and offset entries of H are of one size.
    let xs = freq
        .iter()
        .map(|f| (2. * std::f64::consts::PI * (f - mid)).abs())
        .fold(0f64, f64::max)
        .max(f64::MIN_POSITIVE);
    err.par_chunks_mut(na.max(1))
        .zip(ivs.par_iter())
        .enumerate()
        .for_each(|(i, (err, iv))| {
            let d = &delays[i * na..(i + 1) * na];
            let o = &offsets[i * na..(i + 1) * na];
            let f = &flags[i * na..(i + 1) * na];
            // Per hand: H and S over (tau_a, phi_a) of every antenna, row
            // major 2na x 2na, and the cell count.
            let n2 = 2 * na;
            let mut hs = [
                [vec![0f64; n2 * n2], vec![0f64; n2 * n2]],
                [vec![0f64; n2 * n2], vec![0f64; n2 * n2]],
            ];
            let mut nwt = [0usize; 2];
            let mut terms = Vec::new();
            for group in iv.cells.chunks(ERROR_GROUP) {
                group
                    .par_chunks(ERROR_CHUNK)
                    .map(|chunk| {
                        chunk
                            .iter()
                            .map(|c| sandwich_terms(problem, freq, mid, d, o, f, c))
                            .collect::<Vec<_>>()
                    })
                    .collect_into_vec(&mut terms);
                for (c, t) in group.iter().zip(terms.iter().flatten()) {
                    let (p, q) = (c.p as usize, c.q as usize);
                    for (h, t) in t.iter().enumerate() {
                        let Some((x, hw, sw)) = *t else {
                            continue;
                        };
                        nwt[h] += 1;
                        let x = x / xs;
                        let block = [x * x, x, x, 1.];
                        for (which, value) in [(0usize, hw), (1, sw)] {
                            let m = &mut hs[h][which];
                            for (a, b, sign) in [(p, p, 1.), (q, q, 1.), (p, q, -1.), (q, p, -1.)] {
                                for (k, &blk) in block.iter().enumerate() {
                                    let (r, cc) = (2 * a + k / 2, 2 * b + k % 2);
                                    m[r * n2 + cc] += sign * value * blk;
                                }
                            }
                        }
                    }
                }
            }
            for h in 0..2 {
                let live: Vec<usize> = (0..na)
                    .filter(|&a| f[a] == 0 && hs[h][0][(2 * a) * n2 + 2 * a] > 0.)
                    .collect();
                // The gauge: the interval's reference antenna (the errors are
                // those of delays referenced to it), else the first live
                // antenna at zero delay and offset.
                let gauge = match usize::try_from(refant[i]) {
                    Ok(r) => live.iter().copied().find(|&a| a == r),
                    Err(_) => live
                        .iter()
                        .copied()
                        .find(|&a| d[a][h] == 0. && o[a][h] == 0.),
                };
                let Some(gauge) = gauge else {
                    continue;
                };
                let free: Vec<usize> = live.iter().copied().filter(|&a| a != gauge).collect();
                let n = 2 * free.len();
                if n == 0 {
                    continue;
                }
                let npar = n;
                if nwt[h] <= npar {
                    continue;
                }
                let idx: Vec<usize> = free.iter().flat_map(|&a| [2 * a, 2 * a + 1]).collect();
                let take = |m: &Vec<f64>| -> Vec<f64> {
                    let mut out = vec![0f64; n * n];
                    for (r, &ri) in idx.iter().enumerate() {
                        for (c, &ci) in idx.iter().enumerate() {
                            out[r * n + c] = m[ri * n2 + ci];
                        }
                    }
                    out
                };
                let (hr, sr) = (take(&hs[h][0]), take(&hs[h][1]));
                let Some(hi) = invert(&hr, n) else {
                    continue;
                };
                let dof = nwt[h] as f64 / (nwt[h] - npar) as f64;
                for (j, &a) in free.iter().enumerate() {
                    // (H^-1 S H^-1)[r][r] for r the delay of antenna a
                    let r = 2 * j;
                    let mut var = 0.;
                    for k in 0..n {
                        let hk = hi[r * n + k];
                        if hk == 0. {
                            continue;
                        }
                        let mut row = 0.;
                        for l in 0..n {
                            row += sr[k * n + l] * hi[l * n + r];
                        }
                        var += hk * row;
                    }
                    if var > 0. {
                        err[a][h] = (dof * var).sqrt() / xs;
                    }
                }
                err[gauge][h] = 0.;
            }
        });
    Ok(err)
}

#[cfg(test)]
#[allow(clippy::needless_range_loop)]
mod tests {
    use super::*;

    // main's `accumulate` and `delay_errors` as of b5577f32, verbatim: the
    // serial reference of the parallel paths (`research/sd-parallel.md`).
    impl Interval {
        fn accumulate_main(&mut self, problem: &Problem, coeff: &[f64], local: &[usize]) {
            let na = problem.nant;
            for s in self.params.iter_mut() {
                s.jhj = [0.; 16];
                s.jhr = [0.; 4];
            }
            for c in &self.cells {
                let (p, q, cell) = (c.p as usize, c.q as usize, c.cell);
                let chan = cell % problem.nchan;
                let li = local[chan];
                let w: [f64; 4] = std::array::from_fn(|k| f64::from(problem.weights[4 * cell + k]));
                let data = jones::from_f32(&problem.data[8 * cell..8 * cell + 8]);
                let m = model_at(problem, cell, chan);
                let (gp, gq) = (self.gains[li * na + p].gain, self.gains[li * na + q].gain);
                let (dp, dq) = (diag(&gp), diag(&gq));
                let rop_pq = jones::mul(&dq, &jones::adjoint(&m));
                let rop_qp = jones::mul(&dp, &m);
                let v_pq = jones::mul(
                    &jones::mul(&jones::adjoint(&IDENTITY), &dp),
                    &jones::adjoint(&rop_pq),
                );
                let r: Jones = std::array::from_fn(|k| {
                    let n = if data[k].re == 0. && data[k].im == 0. {
                        C64::ZERO
                    } else {
                        C64::new((v_pq[k].norm2() / data[k].norm2()).sqrt(), 0.)
                    };
                    data[k] * n - v_pq[k]
                });
                let wr_pq: Jones = std::array::from_fn(|k| real_scale(r[k], w[k]));
                let wr_qp = jones::adjoint(&wr_pq);
                let k = coeff[chan];
                let sp = &mut self.params[p];
                elem(&rop_pq, &w, &gp, &wr_pq, k, &mut sp.jhr, &mut sp.jhj);
                let sq = &mut self.params[q];
                elem(&rop_qp, &w, &gq, &wr_qp, k, &mut sq.jhr, &mut sq.jhj);
            }
        }
    }

    fn delay_errors_main(
        problem: &Problem,
        freq: &[f64],
        delays: &[[f64; 2]],
        offsets: &[[f64; 2]],
        flags: &[i8],
    ) -> Result<Vec<[f64; 2]>, Error> {
        let na = problem.nant;
        let nparam = problem.ntime_bins * problem.nfreq_bins * na;
        if delays.len() != nparam || offsets.len() != nparam || flags.len() != nparam {
            return Err(Error::Shape("delays, offsets or flags length"));
        }
        check(
            problem,
            freq,
            &Settings {
                reference_antenna: None,
                estimate_antenna: None,
                offset_start_at_zero: false,
                ..Settings::new()
            },
        )?;
        let flags_cell = crate::solve::data_flags(problem);
        let ivs = intervals(problem, &flags_cell);
        let mid = mid_frequency(freq);
        let two_pi = 2. * std::f64::consts::PI;
        let mut err = vec![[0f64; 2]; nparam];
        err.par_chunks_mut(na.max(1))
            .zip(ivs.par_iter())
            .enumerate()
            .for_each(|(i, (err, iv))| {
                let d = &delays[i * na..(i + 1) * na];
                let o = &offsets[i * na..(i + 1) * na];
                let f = &flags[i * na..(i + 1) * na];
                let mut s = vec![[[0f64; 3]; 2]; na];
                let (mut chi2, mut nwt) = (0f64, 0usize);
                for c in &iv.cells {
                    let (p, q, cell) = (c.p as usize, c.q as usize, c.cell);
                    if f[p] != 0 || f[q] != 0 {
                        continue;
                    }
                    let chan = cell % problem.nchan;
                    let x = two_pi * (freq[chan] - mid);
                    let data = jones::from_f32(&problem.data[8 * cell..8 * cell + 8]);
                    let m = model_at(problem, cell, chan);
                    for (h, k) in [(0usize, 0usize), (1, 3)] {
                        let w = f64::from(problem.weights[4 * cell + k]);
                        if w.is_nan() || w <= 0. {
                            continue;
                        }
                        let phase = x * (d[p][h] - d[q][h]) + (o[p][h] - o[q][h]);
                        let v = m[k] * C64::new(phase.cos(), phase.sin());
                        // Post hoc (section 6): the residual of the kernel's
                        // phase-only fit, the datum scaled to the model's
                        // amplitude, so that an amplitude the term does not
                        // carry (an unapplied G) does not enter chi2.
                        let a = data[k].norm2();
                        let scaled = if a > 0. {
                            real_scale(data[k], (v.norm2() / a).sqrt())
                        } else {
                            data[k]
                        };
                        chi2 += w * (scaled - v).norm2();
                        nwt += 1;
                        let a2 = w * v.norm2();
                        for ant in [p, q] {
                            s[ant][h][0] += a2;
                            s[ant][h][1] += a2 * x;
                            s[ant][h][2] += a2 * x * x;
                        }
                    }
                }
                // One real (tangential) residual component per cell and hand.
                let npar = 4 * f.iter().filter(|&&x| x == 0).count();
                let ndof = nwt.saturating_sub(npar).max(1);
                let k2 = chi2 / ndof as f64;
                for a in 0..na {
                    if f[a] != 0 {
                        continue;
                    }
                    for h in 0..2 {
                        let [s0, s1, s2] = s[a][h];
                        let det = s0 * s2 - s1 * s1;
                        if det > 0. && s0 > 0. {
                            err[a][h] = (k2 * s0 / det).sqrt();
                        }
                    }
                }
            });
        Ok(err)
    }

    struct Sim {
        data: Vec<f32>,
        weights: Vec<f32>,
        model: Vec<f32>,
        flag: Vec<u8>,
        flag_row: Vec<u8>,
        a1: Vec<u32>,
        a2: Vec<u32>,
        tb: Vec<u32>,
        fb: Vec<u32>,
        freq: Vec<f64>,
        nrow: usize,
        nchan: usize,
        nant: usize,
        ntime: usize,
        nfb: usize,
        tau: Vec<[f64; 2]>,
        phi: Vec<[f64; 2]>,
    }

    fn lcg(state: &mut u64) -> f64 {
        *state = state
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        ((*state >> 11) as f64) / ((1u64 << 53) as f64)
    }

    /// `V = K_p M K_q^H (+ noise)`, `K = exp(i (2 pi tau (nu - mid) + phi))`.
    fn sim(nant: usize, ntime: usize, nchan: usize, noise: f64, scale: f64) -> Sim {
        sim_with(nant, ntime, nchan, noise, scale, false)
    }

    /// `sim`, with the autocorrelation rows as well when `auto`.
    fn sim_with(
        nant: usize,
        ntime: usize,
        nchan: usize,
        noise: f64,
        scale: f64,
        auto: bool,
    ) -> Sim {
        sim_seeded(nant, ntime, nchan, noise, scale, auto, 20261106, &|_| 1.)
    }

    /// `sim_with` from `seed`, the noise of channel `c` times `profile(c)`
    /// (issue #101: a bandpass-corrected band, noisier at the edges, its
    /// weights left at one).
    #[allow(clippy::too_many_arguments)]
    fn sim_seeded(
        nant: usize,
        ntime: usize,
        nchan: usize,
        noise: f64,
        scale: f64,
        auto: bool,
        seed: u64,
        profile: &dyn Fn(usize) -> f64,
    ) -> Sim {
        let mut s = seed;
        let freq: Vec<f64> = (0..nchan)
            .map(|c| 856e6 + 856e6 / nchan as f64 * (c as f64 + 0.5))
            .collect();
        let mid = mid_frequency(&freq);
        let mut tau = Vec::new();
        let mut phi = Vec::new();
        for _ in 0..ntime * nant {
            tau.push([
                scale * (2. * lcg(&mut s) - 1.),
                scale * (2. * lcg(&mut s) - 1.),
            ]);
            phi.push([2. * lcg(&mut s) - 1., 2. * lcg(&mut s) - 1.]);
        }
        let (mut a1, mut a2, mut tb) = (vec![], vec![], vec![]);
        for t in 0..ntime {
            for p in 0..nant {
                for q in if auto { p } else { p + 1 }..nant {
                    a1.push(p as u32);
                    a2.push(q as u32);
                    tb.push(t as u32);
                }
            }
        }
        let nrow = a1.len();
        let (mut data, mut model) = (vec![0f32; nrow * nchan * 8], vec![0f32; nrow * nchan * 8]);
        for row in 0..nrow {
            let (p, q, t) = (a1[row] as usize, a2[row] as usize, tb[row] as usize);
            for ch in 0..nchan {
                let cell = row * nchan + ch;
                let m: Jones = [
                    C64::new(10. + lcg(&mut s), 0.),
                    C64::new(0.1 * (lcg(&mut s) - 0.5), 0.1 * (lcg(&mut s) - 0.5)),
                    C64::new(0.1 * (lcg(&mut s) - 0.5), 0.1 * (lcg(&mut s) - 0.5)),
                    C64::new(9. + lcg(&mut s), 0.),
                ];
                let x = 2. * std::f64::consts::PI * (freq[ch] - mid);
                let g = |a: usize| -> [C64; 2] {
                    std::array::from_fn(|h| {
                        let v = tau[t * nant + a][h] * x + phi[t * nant + a][h];
                        C64::new(v.cos(), v.sin())
                    })
                };
                let v = jones::mul(&jones::mul(&diag(&g(p)), &m), &jones::adjoint(&diag(&g(q))));
                for k in 0..4 {
                    model[8 * cell + 2 * k] = m[k].re as f32;
                    model[8 * cell + 2 * k + 1] = m[k].im as f32;
                    let n = noise * profile(ch);
                    data[8 * cell + 2 * k] = (v[k].re + n * (lcg(&mut s) - 0.5)) as f32;
                    data[8 * cell + 2 * k + 1] = (v[k].im + n * (lcg(&mut s) - 0.5)) as f32;
                }
            }
        }
        Sim {
            weights: vec![1.; nrow * nchan * 4],
            flag: vec![0; nrow * nchan * 4],
            flag_row: vec![0; nrow],
            fb: vec![0; nchan],
            freq,
            data,
            model,
            a1,
            a2,
            tb,
            nrow,
            nchan,
            nant,
            ntime,
            nfb: 1,
            tau,
            phi,
        }
    }

    fn problem(s: &Sim) -> Problem<'_> {
        Problem {
            nrow: s.nrow,
            nchan: s.nchan,
            ntime_bins: s.ntime,
            nfreq_bins: s.nfb,
            nant: s.nant,
            data: &s.data,
            weights: &s.weights,
            model: Model::Stored(&s.model),
            flag: &s.flag,
            flag_row: &s.flag_row,
            antenna1: &s.a1,
            antenna2: &s.a2,
            time_bin: &s.tb,
            freq_bin: &s.fb,
        }
    }

    fn wrap(x: f64) -> f64 {
        let t = std::f64::consts::TAU;
        x - t * (x / t).round()
    }

    #[test]
    fn counted_solve_equals_solve() {
        // Task W3b: recording the stop test's counts changes nothing.
        let s = sim(5, 3, 64, 0.3, 15e-9);
        let settings = Settings::new();
        for start in [false, true] {
            let a = solve_with(&problem(&s), &s.freq, &settings, start).unwrap();
            let (b, trace) = solve_counted(&problem(&s), &s.freq, &settings, start);
            let b = b.unwrap();
            assert_eq!(a.delays, b.delays);
            assert_eq!(a.offsets, b.offsets);
            assert_eq!(a.flags, b.flags);
            assert_eq!(a.gains, b.gains);
            assert_eq!(a.iterations, b.iterations);
            assert_eq!(trace.counts.len(), a.iterations);
        }
    }

    #[test]
    fn noise_free_delays_and_offsets_are_recovered() {
        let s = sim(5, 3, 64, 0., 15e-9);
        let settings = Settings {
            max_iterations: 200,
            stop_fraction: 1.0,
            stop_criterion: 1e-12,
            ..Settings::new()
        };
        let sol = solve(&problem(&s), &s.freq, &settings).unwrap();
        assert!(sol.flags.iter().all(|&f| f == 0));
        for t in 0..s.ntime {
            assert_eq!(sol.delays[t * s.nant], [0., 0.]);
            assert_eq!(sol.offsets[t * s.nant], [0., 0.]);
            for a in 0..s.nant {
                for h in 0..2 {
                    let i = t * s.nant + a;
                    let want = s.tau[i][h] - s.tau[t * s.nant][h];
                    let got = sol.delays[i][h];
                    assert!((got - want).abs() < 1e-15, "{t} {a} {h} {got} {want}");
                    let want = s.phi[i][h] - s.phi[t * s.nant][h];
                    let got = sol.offsets[i][h];
                    // float32 data: offsets to about 1e-9 rad.
                    assert!(wrap(got - want).abs() < 1e-7, "{t} {a} {h} {got} {want}");
                }
            }
        }
    }

    #[test]
    fn the_offset_start_is_near_the_truth() {
        let s = sim(5, 2, 64, 0., 15e-9);
        let p = problem(&s);
        let flags = crate::solve::data_flags(&p);
        let est = initial_estimate(&p, &s.freq, &flags, 0);
        let off = offset_estimate(&p, &s.freq, &flags, 0, &est);
        for t in 0..s.ntime {
            for a in 1..s.nant {
                for h in 0..2 {
                    let i = t * s.nant + a;
                    let want = s.phi[i][h] - s.phi[t * s.nant][h];
                    assert!(wrap(off[i][h] - want).abs() < 0.2, "{t} {a} {h}");
                }
            }
        }
        // A phase in the model (a pre-applied G corrupts it) and the same in
        // the data is not an offset.
        let mut t = sim(5, 2, 64, 0., 15e-9);
        for row in 0..t.nrow {
            let ph = 0.7 * (row % 5) as f64 + 1.1;
            let (c, sn) = (ph.cos() as f32, ph.sin() as f32);
            for v in [&mut t.data, &mut t.model] {
                for k in 0..t.nchan * 4 {
                    let i = 8 * (row * t.nchan * 4 / 4) + 2 * k;
                    let (re, im) = (v[i], v[i + 1]);
                    v[i] = re * c - im * sn;
                    v[i + 1] = re * sn + im * c;
                }
            }
        }
        let pt = problem(&t);
        let flags = crate::solve::data_flags(&pt);
        let est = initial_estimate(&pt, &t.freq, &flags, 0);
        let off2 = offset_estimate(&pt, &t.freq, &flags, 0, &est);
        for (x, y) in off.iter().zip(&off2) {
            assert!(wrap(x[0] - y[0]).abs() < 1e-4 && wrap(x[1] - y[1]).abs() < 1e-4);
        }
        // With the start, the solution is the same minimum.
        let tight = Settings {
            max_iterations: 200,
            stop_fraction: 1.0,
            stop_criterion: 1e-12,
            ..Settings::new()
        };
        let a = solve(&p, &s.freq, &tight).unwrap();
        let b = solve_with(&p, &s.freq, &tight, true).unwrap();
        for (x, y) in a.delays.iter().zip(&b.delays) {
            assert!((x[0] - y[0]).abs() < 1e-15 && (x[1] - y[1]).abs() < 1e-15);
        }
    }

    #[test]
    fn the_four_by_four_solve_is_exact_on_a_block_system() {
        // A symmetric positive definite block-diagonal system: four CG steps
        // reach the solution.
        let a = [
            4., 1., 0., 0., 1., 3., 0., 0., 0., 0., 2., 0.5, 0., 0., 0.5, 5.,
        ];
        let want = [0.3, -1.2, 2.0, 0.7];
        let b: [f64; 4] = std::array::from_fn(|i| (0..4).map(|j| a[4 * i + j] * want[j]).sum());
        let mut x = [0.; 4];
        conjugate_gradient(&a, &b, &mut x).unwrap();
        for i in 0..4 {
            assert!((x[i] - want[i]).abs() < 1e-12, "{i}");
        }
    }

    /// 13 antennas (one dead), 3 time bins, 2 frequency bins, unflagged
    /// autocorrelations and scattered flagged cells: the shapes the
    /// parallel paths must keep the serial order on.
    fn rich() -> Sim {
        let mut s = sim_with(13, 3, 24, 0.4, 8e-9, true);
        s.nfb = 2;
        s.fb = (0..s.nchan).map(|c| (2 * c / s.nchan) as u32).collect();
        let mut st = 7u64;
        for row in 0..s.nrow {
            if s.a1[row] == 11 || s.a2[row] == 11 {
                s.flag_row[row] = 1;
            }
            for c in 0..s.nchan {
                if lcg(&mut st) < 0.1 {
                    for k in 0..4 {
                        s.flag[4 * (row * s.nchan + c) + k] = 1;
                    }
                }
                if lcg(&mut st) < 0.05 {
                    s.weights[4 * (row * s.nchan + c)] = 0.;
                }
            }
        }
        s
    }

    fn pool(threads: usize) -> rayon::ThreadPool {
        rayon::ThreadPoolBuilder::new()
            .num_threads(threads)
            .build()
            .unwrap()
    }

    fn solution_bits(sol: &Solution) -> Vec<u64> {
        let mut v: Vec<u64> = sol
            .delays
            .iter()
            .chain(&sol.offsets)
            .flat_map(|d| [d[0].to_bits(), d[1].to_bits()])
            .collect();
        v.extend(
            sol.gains
                .iter()
                .flat_map(|g| [g[0].re, g[0].im, g[1].re, g[1].im].map(f64::to_bits)),
        );
        v.extend(sol.flags.iter().chain(&sol.gain_flags).map(|&f| f as u64));
        v.push(sol.iterations as u64);
        v.push(sol.converged_fraction.to_bits());
        v
    }

    #[test]
    fn parallel_accumulate_is_main_bit_for_bit() {
        // Every antenna's jhj and jhr from the per-antenna tasks against
        // main's serial loop, with non-trivial gains, at 1, 2, 4 and 8 threads.
        let s = rich();
        let p = problem(&s);
        let flags_cell = crate::solve::data_flags(&p);
        let mid = mid_frequency(&s.freq);
        let coeff: Vec<f64> = s
            .freq
            .iter()
            .map(|&nu| 2. * std::f64::consts::PI * (nu / mid - 1.))
            .collect();
        let mut ivs = intervals(&p, &flags_cell);
        let mut local = vec![0usize; s.nchan];
        let mut st = 99u64;
        for iv in ivs.iter_mut() {
            for (i, &c) in iv.channels.iter().enumerate() {
                local[c] = i;
            }
            for g in iv.gains.iter_mut() {
                let a = 2. * lcg(&mut st) - 1.;
                let b = 2. * lcg(&mut st) - 1.;
                g.gain = [C64::new(a.cos(), a.sin()), C64::new(b.cos(), b.sin())];
            }
        }
        // The dead antenna has no rows; antenna 0's autocorrelation is one.
        assert!(ivs[0].ant_rows[11].is_empty());
        assert!(ivs[0].ant_rows[0].iter().any(|r| r.side == SIDE_P | SIDE_Q));
        let bits = |iv: &Interval| -> Vec<u64> {
            iv.params
                .iter()
                .flat_map(|s| s.jhj.iter().chain(&s.jhr).map(|x| x.to_bits()))
                .collect()
        };
        for iv in ivs.iter_mut() {
            iv.accumulate_main(&p, &coeff, &local);
            let want = bits(iv);
            assert!(want.iter().any(|&b| b != 0));
            for threads in [1, 2, 4, 8] {
                pool(threads).install(|| iv.accumulate(&p, &coeff, &local));
                assert_eq!(bits(iv), want, "{threads} threads");
            }
            iv.accumulate_serial(&p, &coeff, &local);
            assert_eq!(bits(iv), want, "serial path");
            // Blocks and first-phase tasks of every size, rows across block
            // boundaries included (`research/selfcal-fastest.md`).
            assert!(iv.cells.len() > 40, "{} cells", iv.cells.len());
            for (block, chunk) in [(1, 1), (7, 3), (13, 5), (40, 64), (1 << 20, 1 << 11)] {
                for threads in [2, 8] {
                    pool(threads)
                        .install(|| iv.accumulate_blocked(&p, &coeff, &local, block, chunk));
                    assert_eq!(
                        bits(iv),
                        want,
                        "block {block}, chunk {chunk}, {threads} threads"
                    );
                }
            }
        }
    }

    /// `rich()` with the values the parallel-hand kernels must take as the
    /// 2x2 ones do (#414): exact and negative zeros, subnormal and large
    /// `f32` values in every correlation, zero cross-hand models.
    fn awkward() -> Sim {
        let mut s = rich();
        let mut st = 414u64;
        for i in 0..s.data.len() {
            let u = lcg(&mut st);
            let x = if u < 0.03 {
                -0.
            } else if u < 0.06 {
                0.
            } else if u < 0.08 {
                f32::MIN_POSITIVE / 8.
            } else if u < 0.09 {
                -3e37
            } else {
                continue;
            };
            if lcg(&mut st) < 0.5 {
                s.data[i] = x;
            } else {
                s.model[i] = x;
            }
        }
        for cell in 0..s.nrow * s.nchan {
            if lcg(&mut st) < 0.2 {
                for k in [2, 3, 4, 5] {
                    s.model[8 * cell + k] = 0.;
                }
            }
            if lcg(&mut st) < 0.05 {
                s.weights[4 * cell + 3] = -0.;
            }
        }
        s
    }

    fn accumulate_bits(iv: &Interval) -> Vec<u64> {
        iv.params
            .iter()
            .flat_map(|s| s.jhj.iter().chain(&s.jhr).map(|x| x.to_bits()))
            .collect()
    }

    /// One interval list with random gains (`amp`: amplitudes as well as
    /// phases) and `local`.
    fn gained(p: &Problem, amp: bool, seed: u64) -> (Vec<Interval>, Vec<usize>) {
        let flags_cell = crate::solve::data_flags(p);
        let mut ivs = intervals(p, &flags_cell);
        let mut local = vec![0usize; p.nchan];
        let mut st = seed;
        for iv in ivs.iter_mut() {
            for (i, &c) in iv.channels.iter().enumerate() {
                local[c] = i;
            }
            for g in iv.gains.iter_mut() {
                g.gain = std::array::from_fn(|_| {
                    let a = 6. * lcg(&mut st) - 3.;
                    let r = if amp {
                        (8. * lcg(&mut st) - 4.).exp()
                    } else {
                        1.
                    };
                    C64::new(r * a.cos(), r * a.sin())
                });
            }
        }
        (ivs, local)
    }

    #[test]
    fn parallel_hand_kernels_are_the_two_by_two_ones() {
        // #414: the parallel-hand kernels against main's 2x2 serial loop
        // (`accumulate_main`, verbatim), bit for bit in every jhj and jhr,
        // on stored and scalar models, with awkward values and with gains
        // of any amplitude, on every path and at 1 and 8 threads.
        let s = awkward();
        let scalar: Vec<f64> = (0..s.nchan).map(|c| 3. + c as f64 * 0.25).collect();
        let stored = problem(&s);
        let mut scaled = problem(&s);
        scaled.model = Model::Scalar(&scalar);
        let freq_coeff: Vec<f64> = {
            let mid = mid_frequency(&s.freq);
            s.freq
                .iter()
                .map(|&nu| 2. * std::f64::consts::PI * (nu / mid - 1.))
                .collect()
        };
        let mut checked = 0;
        for (p, amp, seed) in [
            (&stored, false, 1),
            (&stored, true, 2),
            (&scaled, false, 3),
            (&scaled, true, 4),
        ] {
            assert!(inputs_bounded(p));
            let (mut ivs, local) = gained(p, amp, seed);
            for iv in ivs.iter_mut() {
                assert!(iv.parallel_hands());
                iv.accumulate_main(p, &freq_coeff, &local);
                let want = accumulate_bits(iv);
                assert!(want.iter().any(|&b| b != 0));
                iv.accumulate_serial(p, &freq_coeff, &local);
                assert_eq!(accumulate_bits(iv), want, "serial, seed {seed}");
                for threads in [1, 8] {
                    pool(threads).install(|| iv.accumulate(p, &freq_coeff, &local));
                    assert_eq!(accumulate_bits(iv), want, "{threads} threads, seed {seed}");
                }
                pool(4).install(|| iv.accumulate_blocked(p, &freq_coeff, &local, 7, 3));
                assert_eq!(accumulate_bits(iv), want, "blocks, seed {seed}");
                checked += 1;
            }
        }
        assert_eq!(checked, 4 * 6);
    }

    #[test]
    fn unbounded_values_take_the_two_by_two_kernels() {
        // #414: a non-finite input or a gain out of `gain_bounded`'s range
        // turns the parallel-hand kernels off, and the sums are main's,
        // NaNs where main has them.
        let mut s = rich();
        let (mut ivs, local) = gained(&problem(&s), true, 5);
        let mid = mid_frequency(&s.freq);
        let coeff: Vec<f64> = s
            .freq
            .iter()
            .map(|&nu| 2. * std::f64::consts::PI * (nu / mid - 1.))
            .collect();
        let p = problem(&s);
        let iv = &mut ivs[0];
        for bad in [f64::NAN, f64::INFINITY, 1e11, 1e-11] {
            let keep = iv.gains[3].gain;
            iv.gains[3].gain[1] = C64::new(bad, 0.);
            assert!(!iv.parallel_hands());
            iv.accumulate_main(&p, &coeff, &local);
            let want = accumulate_bits(iv);
            pool(8).install(|| iv.accumulate(&p, &coeff, &local));
            assert_eq!(accumulate_bits(iv), want, "gain {bad}");
            iv.gains[3].gain = keep;
        }
        assert!(iv.parallel_hands());
        // A cross-hand model NaN of a cell the solve uses: main spreads it.
        let cell = iv.cells[0].cell;
        s.model[8 * cell + 2] = f32::NAN;
        let p = problem(&s);
        assert!(!inputs_bounded(&p));
        let (mut ivs, local) = gained(&p, false, 6);
        let iv = &mut ivs[0];
        assert!(!iv.parallel_hands());
        iv.accumulate_main(&p, &coeff, &local);
        let want = accumulate_bits(iv);
        assert!(want.iter().any(|&b| f64::from_bits(b).is_nan()));
        pool(8).install(|| iv.accumulate(&p, &coeff, &local));
        assert_eq!(accumulate_bits(iv), want);
        s.model[8 * cell + 2] = 0.;
        let mut scalar = vec![1f64; s.nchan];
        scalar[0] = 1e39;
        let mut p = problem(&s);
        assert!(inputs_bounded(&p));
        p.model = Model::Scalar(&scalar);
        assert!(!inputs_bounded(&p));
    }

    #[test]
    #[ignore = "timing: cargo test --release -- --ignored time_parallel_hands --nocapture"]
    fn time_parallel_hands() {
        // #414: seconds per accumulation of one interval of 64 antennas
        // (2,016 baselines) and 256 channels, the 2x2 kernels against the
        // parallel-hand ones, serial and at 8 threads; the sums compared.
        let s = sim(64, 1, 256, 0.3, 15e-9);
        let p = problem(&s);
        let (mut ivs, local) = gained(&p, false, 7);
        let mid = mid_frequency(&s.freq);
        let coeff: Vec<f64> = s
            .freq
            .iter()
            .map(|&nu| 2. * std::f64::consts::PI * (nu / mid - 1.))
            .collect();
        let iv = &mut ivs[0];
        println!("{} cells", iv.cells.len());
        for threads in [1, 8] {
            let mut bits = Vec::new();
            for bounded in [false, true] {
                iv.inputs_bounded = bounded;
                let reps = if threads == 1 { 20 } else { 50 };
                pool(threads).install(|| iv.accumulate(&p, &coeff, &local));
                let t0 = std::time::Instant::now();
                for _ in 0..reps {
                    pool(threads).install(|| iv.accumulate(&p, &coeff, &local));
                }
                let dt = t0.elapsed().as_secs_f64() / reps as f64;
                println!("threads {threads} parallel_hands {bounded}: {dt:.4} s");
                bits.push(accumulate_bits(iv));
            }
            assert_eq!(bits[0], bits[1]);
        }
    }

    #[test]
    fn parallel_delay_errors_are_main_bit_for_bit() {
        let s = rich();
        let p = problem(&s);
        let sol = solve_with(&p, &s.freq, &Settings::new(), true).unwrap();
        assert!(sol.flags.contains(&1));
        let want = delay_errors_main(&p, &s.freq, &sol.delays, &sol.offsets, &sol.flags).unwrap();
        assert!(want.iter().any(|e| e[0] > 0.));
        for threads in [1, 2, 4, 8] {
            let got = pool(threads)
                .install(|| delay_errors(&p, &s.freq, &sol.delays, &sol.offsets, &sol.flags))
                .unwrap();
            let b = |e: &[[f64; 2]]| -> Vec<u64> {
                e.iter()
                    .flat_map(|x| [x[0].to_bits(), x[1].to_bits()])
                    .collect()
            };
            assert_eq!(b(&got), b(&want), "{threads} threads");
        }
    }

    #[test]
    fn whole_solutions_do_not_depend_on_threads() {
        // Delays, offsets, gains, both flag sets, iterations and the stop
        // fraction, with and without the offset start and the estimate.
        let s = rich();
        let p = problem(&s);
        for (start, estimate) in [(false, Some(0)), (true, Some(0)), (true, None)] {
            let settings = Settings {
                estimate_antenna: estimate,
                offset_start_at_zero: false,
                ..Settings::new()
            };
            let runs: Vec<Vec<u64>> = [1, 2, 4, 8]
                .iter()
                .map(|&t| {
                    let sol = pool(t)
                        .install(|| solve_with(&p, &s.freq, &settings, start))
                        .unwrap();
                    solution_bits(&sol)
                })
                .collect();
            for r in &runs[1..] {
                assert_eq!(r, &runs[0], "start {start} estimate {estimate:?}");
            }
        }
    }

    /// Owned buffers of `Snapshots` for `iterations` iterations of `p`.
    struct Snap {
        params: Vec<f64>,
        param_flags: Vec<i8>,
        gain_flags: Vec<i8>,
        fractions: Vec<f64>,
    }

    impl Snap {
        fn new(p: &Problem, iterations: usize) -> Self {
            let nparam = p.ntime_bins * p.nfreq_bins * p.nant;
            let ngain = p.ntime_bins * p.nchan * p.nant;
            Snap {
                params: vec![0.; 4 * iterations * nparam],
                param_flags: vec![0; iterations * nparam],
                gain_flags: vec![0; iterations * ngain],
                fractions: vec![0.; iterations],
            }
        }

        fn view(&mut self) -> Snapshots<'_> {
            Snapshots {
                params: &mut self.params,
                param_flags: &mut self.param_flags,
                gain_flags: &mut self.gain_flags,
                fractions: &mut self.fractions,
            }
        }
    }

    /// `cal_chunks.STOP_OFF`: no fraction reaches it.
    const STOP_OFF: f64 = 2.0;

    #[test]
    fn snapshots_finish_every_iteration_bit_for_bit() {
        // research/selfcal-fastest.md: a recorded solve with the stop test
        // off, finished at iteration k from its snapshots, equals a solve of
        // k iterations with the stop test off, bit for bit.
        let s = rich();
        let p = problem(&s);
        let max = 14;
        for (refant, estimate, start) in [
            (None, Some(0), true),
            (Some(0), Some(0), true),
            (Some(2), None, false),
        ] {
            let settings = |n: usize| Settings {
                max_iterations: n,
                stop_fraction: STOP_OFF,
                reference_antenna: refant,
                estimate_antenna: estimate,
                offset_start_at_zero: false,
                ..Settings::new()
            };
            for threads in [1, 4] {
                let mut snap = Snap::new(&p, max);
                let (sol, trace) = pool(threads).install(|| {
                    solve_recorded(&p, &s.freq, &settings(max), start, &mut snap.view())
                });
                let sol = sol.unwrap();
                assert_eq!(trace.counts.len(), max);
                assert_eq!(sol.iterations, max);
                let view = snap.view();
                let mut flagged = false;
                for k in 1..=max {
                    let want = solve_with(&p, &s.freq, &settings(k), start).unwrap();
                    let got = pool(threads)
                        .install(|| solve_from_snapshot(&p, &s.freq, &settings(k), &view, k))
                        .unwrap();
                    assert_eq!(
                        solution_bits(&got),
                        solution_bits(&want),
                        "k {k} refant {refant:?}"
                    );
                    flagged |= want.gain_flags.iter().any(|&f| f != 0);
                }
                assert!(flagged);
                assert!(solve_from_snapshot(&p, &s.freq, &settings(max), &view, max + 1).is_err());
                assert!(solve_from_snapshot(&p, &s.freq, &settings(max), &view, 0).is_err());
            }
        }
    }

    #[test]
    fn a_chunked_solve_with_kept_states_is_the_one_call_bit_for_bit() {
        // research/selfcal-fastest.md: chunk A (time bin 0) recorded with the
        // stop test off, chunk B (bins 1, 2) solved with A's counts in its
        // stop test, A finished from its snapshots at B's iterations: the
        // one call's solution, iterations and fraction, bit for bit.
        let s = rich();
        let p = problem(&s);
        let nrow_a = s.tb.iter().take_while(|&&t| t == 0).count();
        let (ca, cb) = (nrow_a * s.nchan, (s.nrow - nrow_a) * s.nchan);
        let tb_b: Vec<u32> = s.tb[nrow_a..].iter().map(|&t| t - 1).collect();
        let pa = Problem {
            nrow: nrow_a,
            ntime_bins: 1,
            data: &s.data[..8 * ca],
            weights: &s.weights[..4 * ca],
            model: Model::Stored(&s.model[..8 * ca]),
            flag: &s.flag[..4 * ca],
            flag_row: &s.flag_row[..nrow_a],
            antenna1: &s.a1[..nrow_a],
            antenna2: &s.a2[..nrow_a],
            time_bin: &s.tb[..nrow_a],
            ..problem(&s)
        };
        let pb = Problem {
            nrow: s.nrow - nrow_a,
            ntime_bins: s.ntime - 1,
            data: &s.data[8 * ca..8 * (ca + cb)],
            weights: &s.weights[4 * ca..4 * (ca + cb)],
            model: Model::Stored(&s.model[8 * ca..8 * (ca + cb)]),
            flag: &s.flag[4 * ca..4 * (ca + cb)],
            flag_row: &s.flag_row[nrow_a..],
            antenna1: &s.a1[nrow_a..],
            antenna2: &s.a2[nrow_a..],
            time_bin: &tb_b,
            ..problem(&s)
        };
        let max = 40;
        for (stop_fraction, refant) in [(0.6, Some(0)), (0.9, None), (0.999999, Some(0))] {
            let settings = Settings {
                max_iterations: max,
                stop_fraction,
                stop_criterion: 1e-5,
                reference_antenna: refant,
                ..Settings::new()
            };
            let off = Settings {
                stop_fraction: STOP_OFF,
                ..settings
            };
            for threads in [1, 4] {
                pool(threads).install(|| {
                    let one = solve_with(&p, &s.freq, &settings, true).unwrap();
                    let mut snap = Snap::new(&pa, max);
                    let (a, trace) = solve_recorded(&pa, &s.freq, &off, true, &mut snap.view());
                    a.unwrap();
                    let ngains_a = pa.ntime_bins * pa.nchan * pa.nant;
                    let prior = Prior {
                        counts: &trace.counts,
                        ngains: ngains_a,
                    };
                    let b = solve_with_prior(&pb, &s.freq, &settings, true, prior).unwrap();
                    assert_eq!(b.iterations, one.iterations, "stop {stop_fraction}");
                    assert_eq!(
                        b.converged_fraction.to_bits(),
                        one.converged_fraction.to_bits()
                    );
                    let a = solve_from_snapshot(&pa, &s.freq, &off, &snap.view(), b.iterations)
                        .unwrap();
                    let cat = |x: &Solution, y: &Solution| Solution {
                        delays: [x.delays.clone(), y.delays.clone()].concat(),
                        offsets: [x.offsets.clone(), y.offsets.clone()].concat(),
                        flags: [x.flags.clone(), y.flags.clone()].concat(),
                        gains: [x.gains.clone(), y.gains.clone()].concat(),
                        gain_flags: [x.gain_flags.clone(), y.gain_flags.clone()].concat(),
                        iterations: y.iterations,
                        converged_fraction: y.converged_fraction,
                    };
                    assert_eq!(solution_bits(&cat(&a, &b)), solution_bits(&one));
                    if stop_fraction < 0.99 {
                        assert!(one.iterations < max, "stop {stop_fraction}: no early stop");
                    }
                });
            }
        }
    }

    #[test]
    fn threads_are_bit_identical() {
        let s = sim(6, 4, 16, 0.5, 5e-9);
        let mut results = Vec::new();
        for threads in [1, 2, 4] {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .unwrap();
            let sol = pool.install(|| solve(&problem(&s), &s.freq, &Settings::new()).unwrap());
            let bits: Vec<u64> = sol
                .delays
                .iter()
                .chain(&sol.offsets)
                .flat_map(|d| [d[0].to_bits(), d[1].to_bits()])
                .collect();
            results.push((bits, sol.iterations, sol.gain_flags.clone()));
        }
        for r in &results[1..] {
            assert_eq!(&results[0], r);
        }
    }

    #[test]
    fn antennas_without_data_are_flagged() {
        let mut s = sim(4, 2, 8, 0., 5e-9);
        for row in 0..s.nrow {
            if s.a1[row] == 3 || s.a2[row] == 3 {
                s.flag_row[row] = 1;
            }
        }
        let sol = solve(&problem(&s), &s.freq, &Settings::new()).unwrap();
        for t in 0..2 {
            assert_eq!(sol.flags[t * 4 + 3], 1);
            assert_eq!(sol.delays[t * 4 + 3], [0., 0.]);
            assert_eq!(sol.offsets[t * 4 + 3], [0., 0.]);
            assert_eq!(sol.flags[t * 4 + 1], 0);
        }
    }

    #[test]
    fn errors_scale_with_noise() {
        let quiet = sim(5, 1, 32, 0.01, 5e-9);
        let loud = sim(5, 1, 32, 0.1, 5e-9);
        let mut out = Vec::new();
        for s in [&quiet, &loud] {
            let sol = solve(&problem(s), &s.freq, &Settings::new()).unwrap();
            let e =
                delay_errors(&problem(s), &s.freq, &sol.delays, &sol.offsets, &sol.flags).unwrap();
            out.push(e.iter().map(|x| x[0] + x[1]).sum::<f64>());
        }
        let ratio = out[1] / out[0];
        assert!(ratio > 7. && ratio < 13., "{ratio}");
    }

    /// Issue #101: `delay_errors` and `delay_errors_sandwich` against the
    /// scatter of the referenced delays over `nseed` seeds, flat noise and
    /// noise rising to 16x at the band edges (a bandpass falling to 0.25,
    /// its correction applied, the weights left at one): the RMS error over
    /// the scatter, per antenna other than the refant.
    fn error_over_scatter(nseed: u64, profile: &dyn Fn(usize) -> f64) -> [Vec<f64>; 2] {
        let (nant, nchan) = (8usize, 64usize);
        let mut dev = vec![vec![]; nant];
        let mut errs = [vec![vec![]; nant], vec![vec![]; nant]];
        for seed in 0..nseed {
            let s = sim_seeded(nant, 1, nchan, 0.5, 2e-9, false, 1000 + seed, profile);
            let p = problem(&s);
            let settings = Settings {
                reference_antenna: Some(0),
                ..Settings::new()
            };
            let sol = solve(&p, &s.freq, &settings).unwrap();
            let refs = [if seed % 2 == 0 { 0 } else { -1 }];
            let e0 = delay_errors(&p, &s.freq, &sol.delays, &sol.offsets, &sol.flags).unwrap();
            let e1 =
                delay_errors_sandwich(&p, &s.freq, &sol.delays, &sol.offsets, &sol.flags, &refs)
                    .unwrap();
            assert_eq!(e1[0], [0., 0.]);
            for a in 1..nant {
                dev[a].push(sol.delays[a][0] - (s.tau[a][0] - s.tau[0][0]));
                errs[0][a].push(e0[a][0]);
                errs[1][a].push(e1[a][0]);
            }
        }
        let sd = |v: &[f64]| {
            let m = v.iter().sum::<f64>() / v.len() as f64;
            (v.iter().map(|x| (x - m).powi(2)).sum::<f64>() / (v.len() - 1) as f64).sqrt()
        };
        let rms = |v: &[f64]| (v.iter().map(|x| x * x).sum::<f64>() / v.len() as f64).sqrt();
        std::array::from_fn(|k| (1..nant).map(|a| rms(&errs[k][a]) / sd(&dev[a])).collect())
    }

    fn edge_profile(c: usize) -> f64 {
        let u = (c as f64 + 0.5) / 64. * 2. - 1.;
        let b = 1. - 0.75 * u.powi(8);
        1. / (b * b)
    }

    #[test]
    fn sandwich_errors_match_the_scatter_over_seeds() {
        // Issue #101's validation, at the kernel: 50 seeds, error over
        // scatter within 0.9-1.1 on average over the antennas (each
        // antenna's own ratio within 0.8-1.25: 50 seeds give the scatter
        // to about 10 %).
        for (name, profile) in [
            ("flat", &(|_: usize| 1.) as &dyn Fn(usize) -> f64),
            ("edge", &edge_profile),
        ] {
            let [old, new] = error_over_scatter(50, profile);
            let mean = new.iter().sum::<f64>() / new.len() as f64;
            assert!((0.9..=1.1).contains(&mean), "{name}: {new:?} (old {old:?})");
            assert!(
                new.iter().all(|r| (0.8..=1.25).contains(r)),
                "{name}: {new:?}"
            );
            println!("{name}: old {old:.2?} new {new:.2?}");
        }
    }

    #[test]
    fn sandwich_errors_are_the_same_bits_at_any_thread_count() {
        let s = rich();
        let p = problem(&s);
        let sol = solve_with(&p, &s.freq, &Settings::new(), true).unwrap();
        let refs = vec![-1; p.ntime_bins * p.nfreq_bins];
        let bits = |threads| -> Vec<u64> {
            pool(threads)
                .install(|| {
                    delay_errors_sandwich(&p, &s.freq, &sol.delays, &sol.offsets, &sol.flags, &refs)
                })
                .unwrap()
                .iter()
                .flat_map(|x| [x[0].to_bits(), x[1].to_bits()])
                .collect()
        };
        let one = bits(1);
        for threads in [2, 4, 8] {
            assert_eq!(bits(threads), one, "{threads} threads");
        }
    }

    #[test]
    fn sse2_and_avx2_give_identical_bits() {
        assert!(matches!(level_name(), "avx2" | "scalar"));
        let mut s = rich();
        s.data[24..32].fill(0.0);
        let scalar_m: Vec<f64> = (0..s.freq.len()).map(|c| 0.9 + 0.02 * c as f64).collect();
        let nu_mid = mid_frequency(&s.freq);
        let coeff: Vec<f64> = s
            .freq
            .iter()
            .map(|&nu| std::f64::consts::TAU * (nu / nu_mid - 1.0))
            .collect();
        let param_bits = |ps: &[ParamState]| -> Vec<([u64; 16], [u64; 4])> {
            ps.iter()
                .map(|p| {
                    (
                        std::array::from_fn(|i| p.jhj[i].to_bits()),
                        std::array::from_fn(|i| p.jhr[i].to_bits()),
                    )
                })
                .collect()
        };
        let term_bits = |ts: &[[Terms; 2]]| -> Vec<[[u64; 4]; 2]> {
            ts.iter()
                .map(|pair| {
                    [
                        std::array::from_fn(|i| pair[0][i].to_bits()),
                        std::array::from_fn(|i| pair[1][i].to_bits()),
                    ]
                })
                .collect()
        };

        for use_scalar_model in [false, true] {
            let mut p = problem(&s);
            if use_scalar_model {
                p.model = Model::Scalar(&scalar_m);
            }
            let flags_cell: Vec<bool> = (0..p.nrow * p.nchan)
                .map(|cell| {
                    p.flag_row[cell / p.nchan] != 0
                        || p.flag[4 * cell..4 * cell + 4].iter().any(|&f| f != 0)
                })
                .collect();
            let mut local = vec![0usize; p.nchan];
            let mut by_fb = vec![Vec::new(); p.nfreq_bins];
            for (c, &f) in p.freq_bin.iter().enumerate() {
                by_fb[f as usize].push(c);
            }
            for list in &by_fb {
                for (i, &c) in list.iter().enumerate() {
                    local[c] = i;
                }
            }
            let mut ivs = intervals(&p, &flags_cell);
            let iv = &mut ivs[0];
            // Non-trivial gains so operators and residuals exercise general complex arithmetic.
            for (i, g) in iv.gains.iter_mut().enumerate() {
                let ph = 0.37 * (i as f64) - 1.1;
                g.gain = [
                    C64::new(ph.cos(), ph.sin()),
                    C64::new((-0.6 * ph).cos(), (-0.6 * ph).sin()),
                ];
            }

            for par in [false, true] {
                let mut t_sc = vec![[[0.0; 4]; 2]; iv.cells.len()];
                compute_cell_terms_chunk_scalar(&p, &local, &iv.gains, par, &iv.cells, &mut t_sc);

                let mut ps_serial_sc = iv.params.clone();
                for st in &mut ps_serial_sc {
                    st.jhj = [0.0; 16];
                    st.jhr = [0.0; 4];
                }
                accumulate_serial_cells_scalar(
                    &p,
                    &coeff,
                    &local,
                    &iv.gains,
                    &iv.cells,
                    par,
                    &mut ps_serial_sc,
                );

                #[cfg(target_arch = "x86_64")]
                if std::is_x86_feature_detected!("avx2") {
                    let mut t_av = vec![[[0.0; 4]; 2]; iv.cells.len()];
                    unsafe {
                        compute_cell_terms_chunk_avx2(
                            &p, &local, &iv.gains, par, &iv.cells, &mut t_av,
                        )
                    };
                    assert_eq!(term_bits(&t_sc), term_bits(&t_av));

                    let mut ps_serial_av = iv.params.clone();
                    for st in &mut ps_serial_av {
                        st.jhj = [0.0; 16];
                        st.jhr = [0.0; 4];
                    }
                    unsafe {
                        accumulate_serial_cells_avx2(
                            &p,
                            &coeff,
                            &local,
                            &iv.gains,
                            &iv.cells,
                            par,
                            &mut ps_serial_av,
                        )
                    };
                    assert_eq!(param_bits(&ps_serial_sc), param_bits(&ps_serial_av));

                    // Multi-block antenna sweep bit-identity (block = 19 splits rows across blocks).
                    let (mut ps_blk_sc, mut ps_blk_av) = (iv.params.clone(), iv.params.clone());
                    for st in ps_blk_sc.iter_mut().chain(ps_blk_av.iter_mut()) {
                        st.jhj = [0.0; 16];
                        st.jhr = [0.0; 4];
                    }
                    let (mut cur_sc, mut cur_av) = (vec![0usize; p.nant], vec![0usize; p.nant]);
                    let blk = 19usize;
                    for b0 in (0..iv.cells.len()).step_by(blk) {
                        let b1 = (b0 + blk).min(iv.cells.len());
                        let slice = &t_sc[b0..b1];
                        for a in 0..p.nant {
                            accumulate_antenna_block_scalar(
                                &iv.ant_rows[a],
                                &mut cur_sc[a],
                                b0,
                                b1,
                                p.nchan,
                                &iv.cells,
                                &coeff,
                                slice,
                                &mut ps_blk_sc[a],
                            );
                            unsafe {
                                accumulate_antenna_block_avx2(
                                    &iv.ant_rows[a],
                                    &mut cur_av[a],
                                    b0,
                                    b1,
                                    p.nchan,
                                    &iv.cells,
                                    &coeff,
                                    slice,
                                    &mut ps_blk_av[a],
                                )
                            };
                        }
                    }
                    assert_eq!(cur_sc, cur_av);
                    assert_eq!(param_bits(&ps_blk_sc), param_bits(&ps_blk_av));
                    assert_eq!(param_bits(&ps_blk_sc), param_bits(&ps_serial_sc));
                }
            }
        }
    }
}
