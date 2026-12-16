// SPDX-License-Identifier: MIT AND BSD-3-Clause
//! RFI flagging ported from Tricolour 0.2.1 (research/core-d-tricolour.md).
//!
//! A Rust translation of `tricolour/flagging.py`, `tricolour/stokes.py`,
//! `tricolour/mask.py`, `tricolour/packing.py` and
//! `tricolour/apps/tricolour/strat_executor.py` from Tricolour 0.2.1, whose
//! SumThreshold kernel derives from katsdpsigproc (`rfi/twodflag.py`, also
//! BSD-3-Clause, National Research Foundation (SARAO)). Tricolour is
//! distributed under this licence:
//!
//! > Copyright (c) 2019, National Research Foundation
//! > (South African Radio Astronomy Observatory)
//! > All rights reserved.
//! >
//! > Redistribution and use in source and binary forms, with or without
//! > modification, are permitted provided that the following conditions are
//! > met:
//! >
//! > 1. Redistributions of source code must retain the above copyright notice,
//! >    this list of conditions and the following disclaimer.
//! >
//! > 2. Redistributions in binary form must reproduce the above copyright
//! >    notice, this list of conditions and the following disclaimer in the
//! >    documentation and/or other materials provided with the distribution.
//! >
//! > 3. Neither the name of the copyright holder nor the names of its
//! >    contributors may be used to endorse or promote products derived from
//! >    this software without specific prior written permission.
//! >
//! > THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
//! > IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
//! > THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
//! > PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR
//! > CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
//! > EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
//! > PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
//! > PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
//! > LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
//! > NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
//! > SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
//!
//! The translation keeps Tricolour's arithmetic: single-precision data with
//! double-precision accumulators, Numba's promotion of a float32 value
//! combined with a float64 scalar to float64, medians of float32 values with
//! the midpoint sum rounded in float32, and the executor's accumulation
//! rules. The one known departure is the `uvcontsub_flagger` smooth fit,
//! which Tricolour obtains from a complex64 pocketfft round trip and this
//! module computes as the same truncated Fourier series in double precision
//! rounded to complex64. The whole of the archived MeerKAT controls is
//! reproduced through the protocol in `research/core-d-tricolour.md`.
//!
//! Layout: a *window* holds one correlation product per baseline as
//! `(baseline, time, channel)` row-major complex64 values stored as separate
//! real and imaginary float32 planes; flags are `bool` with the same shape.

use std::f64::consts::PI;

use rayon::prelude::*;

/// Ratio between the median absolute deviation and the standard deviation of
/// a Gaussian distribution (`tricolour.flagging.MAD_NORMAL`).
pub const MAD_NORMAL: f64 = 1.4826;

/// Boxcar passes of the approximate Gaussian filter.
const PASSES: usize = 4;

/// Parameters of `tricolour.flagging.sum_threshold_flagger`.
#[derive(Clone, Debug, PartialEq)]
pub struct SumThresholdParams {
    pub outlier_nsigma: f64,
    pub windows_time: Vec<i64>,
    pub windows_freq: Vec<i64>,
    pub background_reject: f64,
    pub background_iterations: i64,
    pub spike_width_time: f64,
    pub spike_width_freq: f64,
    pub time_extend: usize,
    pub freq_extend: usize,
    pub freq_chunks: usize,
    pub average_freq: usize,
    pub flag_all_time_frac: f64,
    pub flag_all_freq_frac: f64,
    pub rho: f64,
    pub num_major_iterations: usize,
    /// `input_flags: missing` (issue #181): samples flagged at the time of a
    /// SumThreshold pass are left out of each window's sum and count, as
    /// AOFlagger's masked kernel; false is Tricolour's rule (the flagged
    /// sample's value enters the window).
    pub input_flags_missing: bool,
}

/// One strategy step of `strat_executor.py`.
#[derive(Clone, Debug, PartialEq)]
pub enum Step {
    FlagNansZeros,
    /// `accumulation_mode` "or" (true) or "override" (false), and the
    /// `uvrange` bounds in metres (`casa_style_range`).
    StaticMask {
        or: bool,
        uv_low: f64,
        uv_high: f64,
    },
    SumThreshold(SumThresholdParams),
    UvContSub {
        major_cycles: usize,
        or_original_from_cycle: usize,
        taylor_degrees: usize,
        sigma: f64,
        /// `transform_precision: complex64` (issue #185): the smooth fit as
        /// Tricolour's NumPy computes it (`NumpyFit`); false is the port's
        /// double-precision truncated series.
        numpy_transform: bool,
    },
    FlagAutos,
    CombineWithInputFlags,
    Unflag,
    /// Issue #186: `antenna_outliers` (crate::antenna_outliers).
    AntennaOutliers(crate::antenna_outliers::AntennaOutlierParams),
}

/// Geometry and masks shared by every step of one dataset.
pub struct Context<'a> {
    /// `(antenna1, antenna2)` per window baseline.
    pub baselines: &'a [(usize, usize)],
    /// ECEF antenna positions, `nant * 3` metres.
    pub antenna_position: &'a [f64],
    pub chan_freq: &'a [f64],
    pub chan_width: &'a [f64],
    /// One list of masked channel centre frequencies (Hz) per static mask.
    pub masks: &'a [&'a [f64]],
}

/// A window of one correlation product per baseline.
#[derive(Clone, Debug)]
pub struct Window {
    pub nbl: usize,
    pub ntime: usize,
    pub nchan: usize,
    pub re: Vec<f32>,
    pub im: Vec<f32>,
}

impl Window {
    pub fn len(&self) -> usize {
        self.nbl * self.ntime * self.nchan
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }
}

/// Complex128 product as Numba lowers it (no fused multiply-add).
fn cmul(a: (f64, f64), b: (f64, f64)) -> (f64, f64) {
    (a.0 * b.0 - a.1 * b.1, a.0 * b.1 + a.1 * b.0)
}

/// One Stokes dependency: `(corr1, corr2, alpha, sign1, sign2)` with
/// casacore correlation codes, so that `stokes = alpha * (sign1 * corr1 +
/// sign2 * corr2)`.
type StokesDep = (i32, i32, (f64, f64), f64, f64);

/// The same with correlation indices into the data instead of codes.
pub type StokesTerm = (usize, usize, (f64, f64), f64, f64);

/// Stokes dependency table of `tricolour.stokes.stokes_deps`.
const STOKES_DEPS: [(&str, [StokesDep; 2]); 4] = [
    (
        "I",
        [(9, 12, (0.5, 0.0), 1.0, 1.0), (5, 8, (0.5, 0.0), 1.0, 1.0)],
    ),
    (
        "Q",
        [(9, 12, (0.5, 0.0), 1.0, -1.0), (6, 7, (0.5, 0.0), 1.0, 1.0)],
    ),
    (
        "U",
        [
            (10, 11, (0.5, 0.0), 1.0, 1.0),
            (6, 7, (0.0, -0.5), 1.0, -1.0),
        ],
    ),
    (
        "V",
        [
            (10, 11, (0.0, -0.5), 1.0, -1.0),
            (5, 8, (0.5, 0.0), 1.0, -1.0),
        ],
    ),
];

/// `stokes_corr_map` restricted to the polarised parameters Q, U, V, in that
/// order: `(c1, c2, alpha, s1, s2)` with correlation indices.
pub fn polarised_map(corr_type: &[i32]) -> Vec<StokesTerm> {
    let mut map = Vec::new();
    for (stokes, deps) in STOKES_DEPS.iter() {
        if *stokes == "I" {
            continue;
        }
        let mut found = None;
        for (c1, c2, alpha, s1, s2) in deps.iter() {
            let i1 = corr_type.iter().position(|c| c == c1);
            let i2 = corr_type.iter().position(|c| c == c2);
            if let (Some(i1), Some(i2)) = (i1, i2) {
                // Later dependencies overwrite earlier ones, as the dict does.
                found = Some((i1, i2, *alpha, *s1, *s2));
            }
        }
        if let Some(entry) = found {
            map.push(entry);
        }
    }
    map
}

/// `tricolour.stokes.polarised_intensity` for one visibility: the float64
/// sum of squared magnitudes, square-rooted and rounded to float32.
pub fn polarised_intensity(vis: &[(f32, f32)], stokes_pol: &[StokesTerm]) -> f32 {
    let mut pol = 0.0f64;
    for &(c1, c2, alpha, s1, s2) in stokes_pol {
        let v1 = (vis[c1].0 as f64, vis[c1].1 as f64);
        let v2 = (vis[c2].0 as f64, vis[c2].1 as f64);
        let t1 = cmul((s1, 0.0), v1);
        let t2 = cmul((s2, 0.0), v2);
        let value = cmul(alpha, (t1.0 + t2.0, t1.1 + t2.1));
        let magnitude = value.0.hypot(value.1);
        pol += magnitude * magnitude;
    }
    pol.sqrt() as f32
}

/// Median of float32 values as Numba's `np.median` and NumPy's `median`
/// return it: the middle element, or the float32 sum of the two middle
/// elements halved. `values` is reordered.
pub fn median_f32(values: &mut [f32]) -> f32 {
    let n = values.len();
    assert!(n > 0, "median of nothing");
    let (lower, &mut upper, _) = values.select_nth_unstable_by(n / 2, |a, b| a.total_cmp(b));
    if n % 2 == 1 {
        upper
    } else {
        let low = lower
            .iter()
            .copied()
            .max_by(|a, b| a.total_cmp(b))
            .expect("even length has a lower half");
        (low + upper) / 2.0
    }
}

/// `_time_median`: per channel, the median over unflagged times; zero and
/// flagged where nothing is unflagged.
fn time_median(data: &[f32], flags: &[bool], ntime: usize, nchan: usize) -> (Vec<f32>, Vec<bool>) {
    let mut out = vec![0f32; nchan];
    let mut out_flags = vec![false; nchan];
    let mut values = Vec::with_capacity(ntime);
    for f in 0..nchan {
        values.clear();
        for t in 0..ntime {
            if !flags[t * nchan + f] {
                values.push(data[t * nchan + f]);
            }
        }
        if values.is_empty() {
            out_flags[f] = true;
        } else {
            out[f] = median_f32(&mut values);
        }
    }
    (out, out_flags)
}

/// `_median_abs`: median of the absolute unflagged values, NaN if none.
fn median_abs(data: &[f32], flags: &[bool]) -> f64 {
    let mut values: Vec<f32> = data
        .iter()
        .zip(flags)
        .filter(|&(_, &flag)| !flag)
        .map(|(&v, _)| v.abs())
        .collect();
    if values.is_empty() {
        f64::NAN
    } else {
        median_f32(&mut values) as f64
    }
}

/// `_median_abs_axis0` on a `(rows, cols)` block: per column, the median of
/// the absolute unflagged values stored as float32, NaN if none.
fn median_abs_axis0(data: &[f32], flags: &[bool], rows: usize, cols: usize) -> Vec<f32> {
    let mut out = vec![f32::NAN; cols];
    let mut values = Vec::with_capacity(rows);
    for j in 0..cols {
        values.clear();
        for i in 0..rows {
            if !flags[i * cols + j] {
                values.push(data[i * cols + j].abs());
            }
        }
        if !values.is_empty() {
            out[j] = median_f32(&mut values);
        }
    }
    out
}

/// `_linearly_interpolate_nans1d`, in place.
fn interpolate_nans_1d(data: &mut [f32]) {
    let n = data.len();
    let mut p = 0;
    while p < n && data[p].is_nan() {
        p += 1;
    }
    if p == n {
        data.fill(0.0);
        return;
    }
    let first = data[p];
    data[..p].fill(first);
    p += 1;
    while p < n {
        if data[p].is_nan() {
            let mut q = p + 1;
            while q < n && data[q].is_nan() {
                q += 1;
            }
            if q == n {
                let last = data[p - 1];
                data[p..].fill(last);
            } else {
                let start = data[p - 1];
                // float32 difference, float64 gradient and interpolation.
                let grad = (data[q] - start) as f64 / (q - (p - 1)) as f64;
                for (i, value) in data.iter_mut().enumerate().take(q).skip(p) {
                    *value = (start as f64 + (i - (p - 1)) as f64 * grad) as f32;
                }
            }
            p = q;
        } else {
            p += 1;
        }
    }
}

/// Reusable buffers of the box filters, one set per worker (task P3,
/// `research/p3-sumthreshold.md`). Contents never carry over between calls:
/// every user clears and resizes what it takes.
#[derive(Default)]
struct Scratch {
    padded: Vec<f32>,
    acc: Vec<f64>,
    lanes: Vec<f32>,
    weight: Vec<f32>,
}

/// Rows of a block filtered together along its second axis: the rows become
/// the lanes of the column-wise kernels (`box_gaussian_filter`,
/// `sum_threshold`).
const LANE_GROUP: usize = 64;

/// `_box_gaussian_filter1d` along the first axis of a `(rows, cols)` block,
/// in place: `passes` boxcar sums of radius `r` in a double accumulator with
/// float32 storage between passes, then division by `(2r+1)^passes` in
/// float32 (Numba evaluates `float32 ** int` in float32).
#[cfg(test)]
fn box_filter_axis0(buf: &mut [f32], rows: usize, cols: usize, r: usize, passes: usize) {
    let (mut padded, mut acc) = (Vec::new(), Vec::new());
    box_filter_axis0_with(buf, rows, cols, r, passes, &mut padded, &mut acc);
}

/// `box_filter_axis0` with caller-owned buffers. Every column is an
/// independent lane with the same sequence of float operations as a
/// one-column call, so grouping columns (or transposed rows) into lanes does
/// not change any value; the lane loops are what the compiler vectorises.
fn box_filter_axis0_with(
    buf: &mut [f32],
    rows: usize,
    cols: usize,
    r: usize,
    passes: usize,
    padded: &mut Vec<f32>,
    s: &mut Vec<f64>,
) {
    if rows == 0 || passes == 0 {
        return;
    }
    // Narrow blocks (issue #448): a fixed lane count keeps the accumulator
    // in registers and drops the block/remainder split of the lane loops.
    macro_rules! fixed {
        ($($w:literal)*) => {
            match cols {
                $($w => return box_filter_axis0_fixed::<$w>(buf, rows, r, passes, padded),)*
                _ => {}
            }
        };
    }
    fixed!(1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16);
    box_filter_axis0_lanes(buf, rows, cols, r, passes, padded, s);
}

/// The general path of `box_filter_axis0_with`: lane blocks of `LANES`
/// columns and a scalar remainder per row.
fn box_filter_axis0_lanes(
    buf: &mut [f32],
    rows: usize,
    cols: usize,
    r: usize,
    passes: usize,
    padded: &mut Vec<f32>,
    s: &mut Vec<f64>,
) {
    if rows == 0 || passes == 0 {
        return;
    }
    let d = 2 * r + 1;
    let padding = r * passes;
    let prow = rows + padding;
    padded.clear();
    padded.resize(prow * cols, 0.0);
    padded[padding * cols..].copy_from_slice(&buf[..rows * cols]);
    let mut prev_start = padding as isize;
    s.clear();
    s.resize(cols, 0.0);
    for p in 1..=passes {
        s.fill(0.0);
        let mut start = padding as isize - 2 * (r * p) as isize;
        let mut stop = start + (rows + 2 * padding) as isize;
        start = start.max(0);
        stop = stop.min(prow as isize);
        let tail = stop.min(prow as isize - 2 * r as isize);
        let pre_end = (start + 2 * r as isize).min(prow as isize);
        for i in prev_start..pre_end {
            let row = &padded[i as usize * cols..(i as usize + 1) * cols];
            lanes_add(s, row);
        }
        for i in start..tail {
            let i = i as usize;
            let (head, right) = padded.split_at_mut((i + 2 * r) * cols);
            lanes_slide(s, &mut head[i * cols..(i + 1) * cols], &right[..cols]);
        }
        for i in tail.max(start)..stop {
            let i = i as usize;
            lanes_drain(s, &mut padded[i * cols..(i + 1) * cols]);
        }
        prev_start = start;
    }
    let scale = powi_f32(d as f32, passes);
    for (out, &v) in buf[..rows * cols].iter_mut().zip(&padded[..rows * cols]) {
        *out = v / scale;
    }
}

/// `box_filter_axis0_with` for exactly `W` columns: the same operations per
/// lane in the same order, with the running sums in a `[f64; W]` array and
/// the rows as `[f32; W]` values, so every lane loop has a constant trip
/// count and no remainder.
fn box_filter_axis0_fixed<const W: usize>(
    buf: &mut [f32],
    rows: usize,
    r: usize,
    passes: usize,
    padded: &mut Vec<f32>,
) {
    let d = 2 * r + 1;
    let padding = r * passes;
    let prow = rows + padding;
    padded.clear();
    padded.resize(prow * W, 0.0);
    padded[padding * W..].copy_from_slice(&buf[..rows * W]);
    let (prows, _) = padded.as_chunks_mut::<W>();
    let mut prev_start = padding;
    for p in 1..=passes {
        let mut s = [0f64; W];
        let mut start = padding as isize - 2 * (r * p) as isize;
        let mut stop = start + (rows + 2 * padding) as isize;
        start = start.max(0);
        stop = stop.min(prow as isize);
        let tail = stop.min(prow as isize - 2 * r as isize);
        let pre_end = (start + 2 * r as isize).min(prow as isize);
        let (start, stop) = (start as usize, stop.max(0) as usize);
        let tail = tail.max(start as isize) as usize;
        for row in &prows[prev_start..(pre_end as usize).max(prev_start)] {
            for k in 0..W {
                s[k] += row[k] as f64;
            }
        }
        for i in start..tail {
            // Row `i + 2r` is read before row `i` is written, as in the
            // split borrow of the general path.
            let x = prows[i + 2 * r];
            let c = &mut prows[i];
            for k in 0..W {
                s[k] += x[k] as f64;
                let prev = c[k];
                c[k] = s[k] as f32;
                s[k] -= prev as f64;
            }
        }
        for c in &mut prows[tail..stop.max(tail)] {
            for k in 0..W {
                let prev = c[k];
                c[k] = s[k] as f32;
                s[k] -= prev as f64;
            }
        }
        prev_start = start;
    }
    let scale = powi_f32(d as f32, passes);
    for (out, &v) in buf[..rows * W].iter_mut().zip(&padded[..rows * W]) {
        *out = v / scale;
    }
}

// The lane loops of the box filter. Blocks of `LANES` lanes are loaded into
// registers, updated and stored back, so the compiler emits vector
// instructions without having to prove that the reused buffers do not
// overlap; every lane performs the scalar loop's operations in its order.

/// Lanes per register block (two AVX2 registers of doubles).
const LANES: usize = 8;

/// `acc += row` in double precision.
#[inline(always)]
fn lanes_add(acc: &mut [f64], row: &[f32]) {
    let n = acc.len().min(row.len());
    let (acc, row) = (&mut acc[..n], &row[..n]);
    let (a_blocks, a_rest) = acc.as_chunks_mut::<LANES>();
    let (r_blocks, r_rest) = row.as_chunks::<LANES>();
    for (a, r) in a_blocks.iter_mut().zip(r_blocks) {
        let mut av: [f64; LANES] = *a;
        let rv: [f32; LANES] = *r;
        for k in 0..LANES {
            av[k] += rv[k] as f64;
        }
        a.copy_from_slice(&av);
    }
    for (a, &v) in a_rest.iter_mut().zip(r_rest) {
        *a += v as f64;
    }
}

/// One step of the running boxcar: take in `incoming`, store the sum in
/// `current` as float32, drop the value `current` held.
#[inline(always)]
fn lanes_slide(acc: &mut [f64], current: &mut [f32], incoming: &[f32]) {
    let n = acc.len().min(current.len()).min(incoming.len());
    let (acc, current, incoming) = (&mut acc[..n], &mut current[..n], &incoming[..n]);
    let (a_blocks, a_rest) = acc.as_chunks_mut::<LANES>();
    let (c_blocks, c_rest) = current.as_chunks_mut::<LANES>();
    let (x_blocks, x_rest) = incoming.as_chunks::<LANES>();
    for ((a, c), x) in a_blocks.iter_mut().zip(c_blocks).zip(x_blocks) {
        let mut av: [f64; LANES] = *a;
        let mut cv: [f32; LANES] = *c;
        let xv: [f32; LANES] = *x;
        for k in 0..LANES {
            av[k] += xv[k] as f64;
            let prev = cv[k];
            cv[k] = av[k] as f32;
            av[k] -= prev as f64;
        }
        a.copy_from_slice(&av);
        c.copy_from_slice(&cv);
    }
    for ((a, value), &x) in a_rest.iter_mut().zip(c_rest).zip(x_rest) {
        *a += x as f64;
        let prev = *value;
        *value = *a as f32;
        *a -= prev as f64;
    }
}

/// The boxcar's tail: store the sum, drop the value `current` held.
#[inline(always)]
fn lanes_drain(acc: &mut [f64], current: &mut [f32]) {
    let n = acc.len().min(current.len());
    let (acc, current) = (&mut acc[..n], &mut current[..n]);
    let (a_blocks, a_rest) = acc.as_chunks_mut::<LANES>();
    let (c_blocks, c_rest) = current.as_chunks_mut::<LANES>();
    for (a, c) in a_blocks.iter_mut().zip(c_blocks) {
        let mut av: [f64; LANES] = *a;
        let mut cv: [f32; LANES] = *c;
        for k in 0..LANES {
            let prev = cv[k];
            cv[k] = av[k] as f32;
            av[k] -= prev as f64;
        }
        a.copy_from_slice(&av);
        c.copy_from_slice(&cv);
    }
    for (a, value) in a_rest.iter_mut().zip(c_rest) {
        let prev = *value;
        *value = *a as f32;
        *a -= prev as f64;
    }
}

/// `float32 ** int` by squaring, as Numba's `int_power_impl` does.
fn powi_f32(base: f32, mut exponent: usize) -> f32 {
    let mut result = 1.0f32;
    let mut a = base;
    while exponent > 0 {
        if exponent & 1 == 1 {
            result *= a;
        }
        a *= a;
        exponent >>= 1;
    }
    result
}

/// Boxcar radius of `_box_gaussian_filter` for one axis.
fn box_radius(sigma: f64, passes: usize) -> usize {
    (0.5 * (12.0 * (sigma * sigma) / passes as f64 + 1.0).sqrt()) as i64 as usize
}

/// `out[j * rows + i] = src[i * cols + j]` for a `(rows, cols)` block.
fn transpose<T: Copy>(src: &[T], rows: usize, cols: usize, out: &mut [T]) {
    for (i, row) in src[..rows * cols].chunks_exact(cols).enumerate() {
        for (j, &v) in row.iter().enumerate() {
            out[j * rows + i] = v;
        }
    }
}

/// `_box_gaussian_filter` on a `(rows, cols)` block, in place.
fn box_gaussian_filter(
    buf: &mut [f32],
    rows: usize,
    cols: usize,
    sigma: [f64; 2],
    scratch: &mut Scratch,
) {
    let r0 = box_radius(sigma[0], PASSES);
    let r1 = box_radius(sigma[1], PASSES);
    let Scratch {
        padded, acc, lanes, ..
    } = scratch;
    if r0 > 0 {
        // Column chunks keep the padded working set in cache, as Tricolour's
        // `step = 256` does; columns are independent, so the result is the
        // same.
        const STEP: usize = 256;
        lanes.clear();
        lanes.resize(rows * STEP.min(cols), 0.0);
        for c0 in (0..cols).step_by(STEP) {
            let width = (cols - c0).min(STEP);
            for i in 0..rows {
                lanes[i * width..(i + 1) * width]
                    .copy_from_slice(&buf[i * cols + c0..i * cols + c0 + width]);
            }
            box_filter_axis0_with(
                &mut lanes[..rows * width],
                rows,
                width,
                r0,
                PASSES,
                padded,
                acc,
            );
            for i in 0..rows {
                buf[i * cols + c0..i * cols + c0 + width]
                    .copy_from_slice(&lanes[i * width..(i + 1) * width]);
            }
        }
    }
    if r1 > 0 {
        // Along the second axis: groups of rows transposed into lanes, so
        // that each row is filtered with the same operations as a
        // one-column call but the rows advance together (task P3).
        lanes.clear();
        lanes.resize(cols * LANE_GROUP.min(rows), 0.0);
        for i0 in (0..rows).step_by(LANE_GROUP) {
            let group = (rows - i0).min(LANE_GROUP);
            let block = &mut buf[i0 * cols..(i0 + group) * cols];
            transpose(block, group, cols, lanes);
            box_filter_axis0_with(
                &mut lanes[..cols * group],
                cols,
                group,
                r1,
                PASSES,
                padded,
                acc,
            );
            transpose(&lanes[..cols * group], cols, group, block);
        }
    }
}

/// `masked_gaussian_filter`: Gaussian-filtered data divided by the filtered
/// weights, NaN where no weight survives.
fn masked_gaussian_filter(
    data: &[f32],
    flags: &[bool],
    rows: usize,
    cols: usize,
    sigma: [f64; 2],
    out: &mut [f32],
    scratch: &mut Scratch,
) {
    let mut weight = std::mem::take(&mut scratch.weight);
    weight.clear();
    weight.resize(rows * cols, 0.0);
    for idx in 0..rows * cols {
        weight[idx] = if flags[idx] { 0.0 } else { 1.0 };
        out[idx] = if flags[idx] { 0.0 } else { data[idx] };
    }
    box_gaussian_filter(&mut weight, rows, cols, sigma, scratch);
    box_gaussian_filter(out, rows, cols, sigma, scratch);
    for idx in 0..rows * cols {
        if weight[idx] == 0.0 {
            out[idx] = f32::NAN;
        } else {
            out[idx] /= weight[idx];
        }
    }
    scratch.weight = weight;
}

/// `_get_background2d` on a `(rows, cols)` block.
#[allow(clippy::too_many_arguments)]
fn background_2d(
    data: &[f32],
    flags: &[bool],
    rows: usize,
    cols: usize,
    iterations: i64,
    spike_width: [f64; 2],
    reject_threshold: f64,
    chunk_ends: &[usize],
    scratch: &mut Scratch,
) -> Vec<f32> {
    let mut flags = flags.to_vec();
    let mut background = vec![0f32; rows * cols];
    let mut residual_values = Vec::new();
    let mut residual_flags = Vec::new();
    let mut extend_factor = iterations;
    while extend_factor > 0 {
        let sigma = [
            extend_factor as f64 * spike_width[0],
            extend_factor as f64 * spike_width[1],
        ];
        masked_gaussian_filter(data, &flags, rows, cols, sigma, &mut background, scratch);
        for c in 0..chunk_ends.len() - 1 {
            let (lo, hi) = (chunk_ends[c], chunk_ends[c + 1]);
            residual_values.clear();
            residual_flags.clear();
            for t in 0..rows {
                for f in lo..hi {
                    let idx = t * cols + f;
                    background[idx] = (data[idx] - background[idx]).abs();
                    residual_values.push(background[idx]);
                    residual_flags.push(flags[idx]);
                }
            }
            let mut threshold = median_abs(&residual_values, &residual_flags);
            threshold *= MAD_NORMAL * reject_threshold;
            for t in 0..rows {
                for f in lo..hi {
                    let idx = t * cols + f;
                    if background[idx] as f64 > threshold {
                        flags[idx] = true;
                    }
                }
            }
        }
        extend_factor -= 1;
    }
    masked_gaussian_filter(
        data,
        &flags,
        rows,
        cols,
        spike_width,
        &mut background,
        scratch,
    );
    for i in 0..rows {
        interpolate_nans_1d(&mut background[i * cols..(i + 1) * cols]);
    }
    background
}

/// `_convolve_flags`: threshold scaled values, smear by a box of `window`
/// and OR into `out_flags`; `in_values` is `(n_in, cols)`, `out_flags`
/// `(n_out, cols)` with `n_in = n_out - window + 1`.
#[allow(clippy::too_many_arguments)]
fn convolve_flags(
    in_values: &[f64],
    n_in: usize,
    cols: usize,
    scale: f32,
    threshold: &[f64],
    out_flags: &mut [bool],
    n_out: usize,
    window: usize,
) {
    if window == 0 || n_in == 0 || n_out == 0 || cols == 0 {
        return;
    }
    let cum_size = n_in + 2 * window - 1;
    let mut cum = vec![0u32; cum_size * cols];
    for i in 0..n_in {
        for j in 0..cols {
            let flag = in_values[i * cols + j] * scale as f64 > threshold[j];
            cum[(window + i) * cols + j] = cum[(window + i - 1) * cols + j] + flag as u32;
        }
    }
    let last = (cum_size - window) * cols;
    for i in cum_size - (window - 1)..cum_size {
        let (head, tail) = cum.split_at_mut(i * cols);
        tail[..cols].copy_from_slice(&head[last..last + cols]);
    }
    for i in 0..n_out {
        for j in 0..cols {
            out_flags[i * cols + j] |= cum[(i + window) * cols + j] != cum[i * cols + j];
        }
    }
}

/// `_sum_threshold1d` along the first axis of a `(n, cols)` block.
#[allow(clippy::too_many_arguments)]
fn sum_threshold_axis0(
    data: &[f32],
    flags: &[bool],
    out: &mut [bool],
    n: usize,
    cols: usize,
    windows: &[i64],
    outlier_nsigma: f64,
    rho: f64,
    chunks: &[usize],
    missing: bool,
) {
    let max_window = windows
        .iter()
        .copied()
        .filter(|&w| w >= 1 && (w as usize) <= n)
        .max()
        .unwrap_or(1) as usize;
    for ci in 0..chunks.len() - 1 {
        let (c0, c1) = (chunks[ci], chunks[ci + 1]);
        let rows = c1 - c0;
        let mut threshold = median_abs_axis0(
            &data[c0 * cols..c1 * cols],
            &flags[c0 * cols..c1 * cols],
            rows,
            cols,
        );
        let threshold_scale = outlier_nsigma * MAD_NORMAL;
        for value in threshold.iter_mut() {
            if value.is_nan() {
                *value = f32::INFINITY;
            } else {
                *value = (*value as f64 * threshold_scale) as f32;
            }
        }
        let p0 = c0.saturating_sub(max_window - 1);
        let p1 = (c1 + max_window - 1).min(n);
        let plen = p1 - p0;
        let padded = &data[p0 * cols..p1 * cols];
        let padded_flags = &flags[p0 * cols..p1 * cols];
        // `missing` (issue #181): the count of unflagged samples up to each
        // row, per column, for the windows' means.
        let mut count = Vec::new();
        if missing {
            count.resize((plen + 1) * cols, 0u32);
            for i in 0..plen {
                for j in 0..cols {
                    let idx = i * cols + j;
                    count[idx + cols] = count[idx] + (!padded_flags[idx]) as u32;
                }
            }
        }
        let mut pos = vec![false; plen * cols];
        let mut neg = vec![false; plen * cols];
        let mut cum = vec![0f64; (plen + 1) * cols];
        let mut avg = Vec::new();
        for &window in windows {
            if window < 1 || (window as usize) > plen {
                continue;
            }
            let w = window as usize;
            let tf = rho.powf((window as f64).log2());
            let this_threshold: Vec<f64> = threshold.iter().map(|&t| t as f64 / tf).collect();
            cum[..cols].fill(0.0);
            for i in 0..plen {
                for (j, &limit) in this_threshold.iter().enumerate() {
                    let idx = i * cols + j;
                    let mut clamped = padded[idx] as f64;
                    if missing && padded_flags[idx] {
                        clamped = 0.0;
                    } else if pos[idx] && clamped > limit {
                        clamped = limit;
                    } else if neg[idx] && clamped < -limit {
                        clamped = -limit;
                    }
                    cum[idx + cols] = cum[idx] + clamped;
                }
            }
            let n_avg = plen + 1 - w;
            avg.clear();
            avg.resize(n_avg * cols, 0.0);
            for i in 0..n_avg {
                for j in 0..cols {
                    let sum = cum[(i + w) * cols + j] - cum[i * cols + j];
                    avg[i * cols + j] = if missing {
                        // The window's mean over its unflagged samples, times
                        // the window (the scale below divides by it); a full
                        // window keeps the sum as it is.
                        let n = (count[(i + w) * cols + j] - count[i * cols + j]) as usize;
                        if n == w {
                            sum
                        } else if n == 0 {
                            0.0
                        } else {
                            sum * w as f64 / n as f64
                        }
                    } else {
                        sum
                    };
                }
            }
            let rolling_scale = (1.0 / window as f64) as f32;
            convolve_flags(
                &avg,
                n_avg,
                cols,
                rolling_scale,
                &this_threshold,
                &mut pos,
                plen,
                w,
            );
            convolve_flags(
                &avg,
                n_avg,
                cols,
                -rolling_scale,
                &this_threshold,
                &mut neg,
                plen,
                w,
            );
        }
        let rel = c0 - p0;
        for i in 0..rows {
            for j in 0..cols {
                out[(c0 + i) * cols + j] = pos[(rel + i) * cols + j] | neg[(rel + i) * cols + j];
            }
        }
    }
}

/// `_sum_threshold` on a `(n0, n1)` block along `axis` 0 or 1.
#[allow(clippy::too_many_arguments)]
fn sum_threshold(
    data: &[f32],
    flags: &[bool],
    n0: usize,
    n1: usize,
    axis: usize,
    windows: &[i64],
    outlier_nsigma: f64,
    rho: f64,
    chunks: Option<&[usize]>,
    missing: bool,
) -> Vec<bool> {
    let mut out = vec![false; n0 * n1];
    match axis {
        1 => {
            let default = [0, n1];
            let chunks = chunks.unwrap_or(&default);
            // Each row is an independent one-column problem; groups of rows
            // are transposed into the lanes of one axis-0 call, which keeps
            // every lane's operations as in a one-column call (task P3).
            let group_max = LANE_GROUP.min(n0);
            let mut lane_data = vec![0f32; n1 * group_max];
            let mut lane_flags = vec![false; n1 * group_max];
            let mut lane_out = vec![false; n1 * group_max];
            for i0 in (0..n0).step_by(LANE_GROUP) {
                let group = (n0 - i0).min(LANE_GROUP);
                let len = n1 * group;
                let rows = i0 * n1..(i0 + group) * n1;
                transpose(&data[rows.clone()], group, n1, &mut lane_data);
                transpose(&flags[rows.clone()], group, n1, &mut lane_flags);
                sum_threshold_axis0(
                    &lane_data[..len],
                    &lane_flags[..len],
                    &mut lane_out[..len],
                    n1,
                    group,
                    windows,
                    outlier_nsigma,
                    rho,
                    chunks,
                    missing,
                );
                transpose(&lane_out[..len], n1, group, &mut out[rows]);
            }
        }
        0 => {
            let default = [0, n0];
            let chunks = chunks.unwrap_or(&default);
            sum_threshold_axis0(
                data,
                flags,
                &mut out,
                n0,
                n1,
                windows,
                outlier_nsigma,
                rho,
                chunks,
                missing,
            );
        }
        _ => panic!("axis must be 0 or 1"),
    }
    out
}

/// `_combine_flags`: OR the spectral, time and frequency flags and smear in
/// time with a box of `time_extend`.
fn combine_flags(
    spec_flags: &[bool],
    time_flags: &[bool],
    freq_flags: &[bool],
    ntime: usize,
    nchan: usize,
    time_extend: usize,
    out: &mut [bool],
) {
    let mut flag_sum = vec![0u32; (ntime + 1) * nchan];
    for t in 0..ntime {
        for f in 0..nchan {
            let flag = spec_flags[f] || time_flags[t * nchan + f] || freq_flags[t * nchan + f];
            flag_sum[(t + 1) * nchan + f] = flag_sum[t * nchan + f] + flag as u32;
        }
    }
    let lo = -((time_extend / 2) as isize);
    let hi = lo + time_extend as isize;
    for t in 0..ntime {
        let t0 = (t as isize + lo).max(0) as usize;
        let t1 = (t as isize + hi).min(ntime as isize) as usize;
        for f in 0..nchan {
            out[t * nchan + f] = flag_sum[t0 * nchan + f] != flag_sum[t1 * nchan + f];
        }
    }
}

/// Visibility magnitudes `|V| = hypot(re, im)` of `window`, computed once per
/// window instead of on every major iteration (issue #544, cause A). When
/// `im == 0.0` (`rang_core_flag_rows` stores polarised intensity in `re` with
/// `im = 0`) and `re` is not NaN, `re.abs()` has the exact IEEE-754 bits of
/// `re.hypot(0.0)` without calling libm `hypotf`.
fn window_magnitudes(window: &Window) -> Vec<f32> {
    let len = window.len();
    window.re[..len]
        .par_iter()
        .zip(&window.im[..len])
        .map(|(&r, &i)| {
            if i == 0.0 && !r.is_nan() {
                r.abs()
            } else {
                r.hypot(i)
            }
        })
        .collect()
}

/// `_average_freq` for one correlation product from precomputed magnitudes
/// `|V|`: magnitudes averaged over `factor` channels, flagged where nothing
/// valid contributes.
fn average_freq_mag(
    mag: &[f32],
    flags: &[bool],
    ntime: usize,
    nchan: usize,
    factor: usize,
) -> (Vec<f32>, Vec<bool>) {
    if factor == 1 {
        let len = ntime * nchan;
        let mut avg = vec![0f32; len];
        let mut out_flags = vec![false; len];
        for idx in 0..len {
            let value = mag[idx];
            if !flags[idx] && !value.is_nan() {
                avg[idx] = value;
            } else {
                out_flags[idx] = true;
            }
        }
        return (avg, out_flags);
    }
    let a_freq = nchan.div_ceil(factor);
    let mut avg = vec![0f32; ntime * a_freq];
    let mut weight = vec![0u32; ntime * a_freq];
    for t in 0..ntime {
        for f in 0..nchan {
            let idx = t * nchan + f;
            let value = mag[idx];
            if !flags[idx] && !value.is_nan() {
                avg[t * a_freq + f / factor] += value;
                weight[t * a_freq + f / factor] += 1;
            }
        }
    }
    let mut out_flags = vec![false; ntime * a_freq];
    for idx in 0..ntime * a_freq {
        if weight[idx] == 0 {
            avg[idx] = 0.0;
            out_flags[idx] = true;
        } else {
            avg[idx] /= weight[idx] as f32;
        }
    }
    (avg, out_flags)
}

/// `_average_freq` from `(re, im)` directly: the pre-#544 path kept as the
/// reference of the bit-identity tests.
#[cfg(test)]
fn average_freq(
    re: &[f32],
    im: &[f32],
    flags: &[bool],
    ntime: usize,
    nchan: usize,
    factor: usize,
) -> (Vec<f32>, Vec<bool>) {
    let a_freq = nchan.div_ceil(factor);
    let mut avg = vec![0f32; ntime * a_freq];
    let mut weight = vec![0u32; ntime * a_freq];
    for t in 0..ntime {
        for f in 0..nchan {
            let idx = t * nchan + f;
            let value = re[idx].hypot(im[idx]);
            if !flags[idx] && !value.is_nan() {
                avg[t * a_freq + f / factor] += value;
                weight[t * a_freq + f / factor] += 1;
            }
        }
    }
    let mut out_flags = vec![false; ntime * a_freq];
    for idx in 0..ntime * a_freq {
        if weight[idx] == 0 {
            avg[idx] = 0.0;
            out_flags[idx] = true;
        } else {
            avg[idx] /= weight[idx] as f32;
        }
    }
    (avg, out_flags)
}

/// `_unaverage_freq`: replicate averaged flags, smear in frequency and apply
/// the row and column fraction cuts.
#[allow(clippy::too_many_arguments)]
fn unaverage_freq(
    flags: &[bool],
    ntime: usize,
    a_freq: usize,
    freq_extend: usize,
    average_freq: usize,
    flag_all_time_frac: f64,
    flag_all_freq_frac: f64,
    out: &mut [bool],
    nchan: usize,
) {
    let average_freq = average_freq.max(1);
    let mut flag_sum = vec![0i32; nchan + 1];
    let mut flag_sum_time = vec![0i32; nchan];
    let lo = -((freq_extend / 2) as isize);
    let hi = lo + freq_extend as isize;
    for t in 0..ntime {
        flag_sum[0] = 0;
        for f in 0..nchan {
            flag_sum[f + 1] = flag_sum[f] + flags[t * a_freq + f / average_freq] as i32;
        }
        let mut tot = 0i64;
        for f in 0..nchan {
            let f0 = (f as isize + lo).max(0) as usize;
            let f1 = (f as isize + hi).min(nchan as isize) as usize;
            let flag = flag_sum[f1] != flag_sum[f0];
            out[t * nchan + f] = flag;
            tot += flag as i64;
            flag_sum_time[f] += flag as i32;
        }
        if tot as f64 > flag_all_freq_frac * nchan as f64 {
            out[t * nchan..(t + 1) * nchan].fill(true);
        }
    }
    for f in 0..nchan {
        if flag_sum_time[f] as f64 > ntime as f64 * flag_all_time_frac {
            for t in 0..ntime {
                out[t * nchan + f] = true;
            }
        }
    }
}

/// `_get_baseline_flags` for one correlation product after averaging.
#[allow(clippy::too_many_arguments)]
fn baseline_flags(
    data: &mut [f32],
    flags: &mut [bool],
    ntime: usize,
    a_freq: usize,
    out: &mut [bool],
    nchan: usize,
    p: &SumThresholdParams,
    windows_time: &[i64],
    windows_freq: &[i64],
    chunk_ends: &[usize],
    scratch: &mut Scratch,
) {
    let (mut spec_data, spec_flags) = time_median(data, flags, ntime, a_freq);
    let spec_background = background_2d(
        &spec_data,
        &spec_flags,
        1,
        a_freq,
        p.background_iterations,
        [0.0, p.spike_width_freq],
        p.background_reject,
        chunk_ends,
        scratch,
    );
    for (v, b) in spec_data.iter_mut().zip(&spec_background) {
        *v -= *b;
    }
    let spec_flags = sum_threshold(
        &spec_data,
        &spec_flags,
        1,
        a_freq,
        1,
        windows_freq,
        p.outlier_nsigma,
        p.rho,
        Some(chunk_ends),
        p.input_flags_missing,
    );
    for t in 0..ntime {
        for f in 0..a_freq {
            flags[t * a_freq + f] |= spec_flags[f];
        }
    }
    let background = background_2d(
        data,
        flags,
        ntime,
        a_freq,
        p.background_iterations,
        [p.spike_width_time, p.spike_width_freq],
        p.background_reject,
        chunk_ends,
        scratch,
    );
    for (v, b) in data.iter_mut().zip(&background) {
        *v -= *b;
    }
    let time_flags = sum_threshold(
        data,
        flags,
        ntime,
        a_freq,
        0,
        windows_time,
        p.outlier_nsigma,
        p.rho,
        None,
        p.input_flags_missing,
    );
    for (f, t) in flags.iter_mut().zip(&time_flags) {
        *f |= *t;
    }
    let freq_flags = sum_threshold(
        data,
        flags,
        ntime,
        a_freq,
        1,
        windows_freq,
        p.outlier_nsigma,
        p.rho,
        Some(chunk_ends),
        p.input_flags_missing,
    );
    combine_flags(
        &spec_flags,
        &time_flags,
        &freq_flags,
        ntime,
        a_freq,
        p.time_extend,
        flags,
    );
    unaverage_freq(
        flags,
        ntime,
        a_freq,
        p.freq_extend,
        p.average_freq.max(1),
        p.flag_all_time_frac,
        p.flag_all_freq_frac,
        out,
        nchan,
    );
}

/// `np.linspace(0, stop, num + 1).astype(int)`.
fn linspace_int(stop: usize, num: usize) -> Vec<usize> {
    let step = stop as f64 / num as f64;
    let mut ends: Vec<usize> = (0..=num)
        .map(|i| (i as f64 * step) as i64 as usize)
        .collect();
    ends[num] = stop;
    ends
}

/// `sum_threshold_flagger`: returns the flags of the last major iteration
/// only, as Tricolour does; the executor ORs them with the running flags.
pub fn sum_threshold_flagger(window: &Window, flags: &[bool], p: &SumThresholdParams) -> Vec<bool> {
    let plane = window.ntime * window.nchan;
    if plane == 0 || p.num_major_iterations == 0 {
        return vec![false; window.nbl * plane];
    }
    let magnitudes = window_magnitudes(window);
    sum_threshold_flagger_with_mag(window, &magnitudes, flags, p)
}

fn sum_threshold_flagger_with_mag(
    window: &Window,
    magnitudes: &[f32],
    flags: &[bool],
    p: &SumThresholdParams,
) -> Vec<bool> {
    let (nbl, ntime, nchan) = (window.nbl, window.ntime, window.nchan);
    let factor = p.average_freq.max(1);
    let mut windows_freq: Vec<i64> = p
        .windows_freq
        .iter()
        .map(|&w| ((w as f32).ceil() / factor as f32) as i64)
        .collect();
    windows_freq.sort_unstable();
    windows_freq.dedup();
    let a_freq = nchan.div_ceil(factor);
    let chunk_ends = linspace_int(a_freq, p.freq_chunks);
    let windows_time: Vec<i64> = p
        .windows_time
        .iter()
        .copied()
        .filter(|&w| (1..=ntime as i64).contains(&w))
        .collect();
    let windows_freq: Vec<i64> = windows_freq
        .into_iter()
        .filter(|&w| (1..=a_freq as i64).contains(&w))
        .collect();
    let plane = ntime * nchan;
    let mut out = vec![false; nbl * plane];
    if plane == 0 {
        return out;
    }
    // Baselines are independent: a major iteration reads and writes only the
    // baseline's own plane, so each baseline runs all its major iterations
    // on one worker, with the operations of the serial loop (task P3).
    let mut iter_flags = flags[..nbl * plane].to_vec();
    out.par_chunks_mut(plane)
        .zip(iter_flags.par_chunks_mut(plane))
        .enumerate()
        .for_each_init(Scratch::default, |scratch, (b, (out_b, iter_b))| {
            let re = &window.re[b * plane..(b + 1) * plane];
            let im = &window.im[b * plane..(b + 1) * plane];
            let mag = &magnitudes[b * plane..(b + 1) * plane];
            for _ in 0..p.num_major_iterations {
                let (mut data, mut a_flags) = average_freq_mag(mag, iter_b, ntime, nchan, factor);
                baseline_flags(
                    &mut data,
                    &mut a_flags,
                    ntime,
                    a_freq,
                    out_b,
                    nchan,
                    p,
                    &windows_time,
                    &windows_freq,
                    &chunk_ends,
                    scratch,
                );
                for idx in 0..plane {
                    out_b[idx] = out_b[idx] || re[idx].is_nan() || im[idx].is_nan();
                }
                for (i, o) in iter_b.iter_mut().zip(out_b.iter()) {
                    *i |= *o;
                }
            }
        });
    out
}

/// DFT twiddles `(cos(2 pi m / n), sin(2 pi m / n))` for `m in 0..n`, built
/// once per `uvcontsub_flagger` call instead of per `(baseline, cycle)`
/// (issue #544, cause B).
fn lowpass_twiddles(n: usize) -> Vec<(f64, f64)> {
    (0..n)
        .map(|m| {
            let angle = 2.0 * PI * m as f64 / n as f64;
            (angle.cos(), angle.sin())
        })
        .collect()
}

/// The truncated Fourier series of `uvcontsub_flagger`: the first `keep`
/// bins of the forward transform, inverse-transformed, in double precision,
/// using caller-built `twiddle` factors.
fn lowpass_fit_with_twiddles(
    re: &[f32],
    im: &[f32],
    keep: usize,
    twiddle: &[(f64, f64)],
) -> (Vec<f32>, Vec<f32>) {
    let n = re.len();
    let keep = keep.min(n);
    let mut spectrum = Vec::with_capacity(keep);
    for k in 0..keep {
        let (mut sr, mut si) = (0.0f64, 0.0f64);
        let mut index = 0usize;
        for (&xr, &xi) in re.iter().zip(im) {
            let (c, s) = twiddle[index];
            // x * exp(-i angle)
            sr += xr as f64 * c + xi as f64 * s;
            si += xi as f64 * c - xr as f64 * s;
            index += k;
            if index >= n {
                index -= n;
            }
        }
        spectrum.push((sr, si));
    }
    let mut out_re = vec![0f32; n];
    let mut out_im = vec![0f32; n];
    for j in 0..n {
        let (mut sr, mut si) = (0.0f64, 0.0f64);
        let mut index = 0usize;
        for &(xr, xi) in &spectrum {
            let (c, s) = twiddle[index];
            // X * exp(+i angle)
            sr += xr * c - xi * s;
            si += xi * c + xr * s;
            index += j;
            if index >= n {
                index -= n;
            }
        }
        out_re[j] = (sr / n as f64) as f32;
        out_im[j] = (si / n as f64) as f32;
    }
    (out_re, out_im)
}

#[cfg(test)]
fn lowpass_fit(re: &[f32], im: &[f32], keep: usize) -> (Vec<f32>, Vec<f32>) {
    let twiddle = lowpass_twiddles(re.len());
    lowpass_fit_with_twiddles(re, im, keep, &twiddle)
}

/// The smooth fit of `uvcontsub_flagger` exactly as Tricolour 0.2.1 gets it
/// under NumPy 2.0 (issue #185, research/tricolour-exact-185.md):
/// `np.fft.fft` of the complex64 mean runs pocketfft in double precision
/// (its scale factor is a Python `1`) and rounds to complex64; the bins from
/// `taylor_degrees` up are zeroed; `np.fft.ifft` runs pocketfft in single
/// precision with the scale factor `float32(1 / n)`.
pub struct NumpyFit {
    forward: crate::pocketfft_c::Plan<f64>,
    backward: crate::pocketfft_c::Plan<f32>,
}

impl NumpyFit {
    /// `None` when `nchan` has a prime factor other than 2, 3 and 5.
    pub fn new(nchan: usize) -> Option<Self> {
        Some(NumpyFit {
            forward: crate::pocketfft_c::Plan::new(nchan)?,
            backward: crate::pocketfft_c::Plan::new(nchan)?,
        })
    }

    pub fn lowpass(&self, re: &[f32], im: &[f32], keep: usize) -> (Vec<f32>, Vec<f32>) {
        use crate::pocketfft_c::C;
        let n = re.len();
        let mut x: Vec<C<f64>> = re
            .iter()
            .zip(im)
            .map(|(&r, &i)| C::new(r as f64, i as f64))
            .collect();
        self.forward.exec(&mut x, 1.0, true);
        let mut y: Vec<C<f32>> = x
            .iter()
            .enumerate()
            .map(|(k, v)| {
                if k < keep {
                    C::new(v.r as f32, v.i as f32)
                } else {
                    C::new(0.0, 0.0)
                }
            })
            .collect();
        self.backward
            .exec(&mut y, (1.0f64 / n as f64) as f32, false);
        (
            y.iter().map(|v| v.r).collect(),
            y.iter().map(|v| v.i).collect(),
        )
    }
}

/// NumPy `nanmedian` of float32 values, NaN when nothing remains.
fn nanmedian_f32(values: &[f32]) -> f32 {
    let mut kept: Vec<f32> = values.iter().copied().filter(|v| !v.is_nan()).collect();
    if kept.is_empty() {
        f32::NAN
    } else {
        median_f32(&mut kept)
    }
}

/// `uvcontsub_flagger`: returns the new running flags (the executor replaces
/// the running flags with them).
pub fn uvcontsub_flagger(
    window: &Window,
    flags: &[bool],
    major_cycles: usize,
    or_original_from_cycle: usize,
    taylor_degrees: usize,
    sigma: f64,
) -> Vec<bool> {
    uvcontsub_flagger_with(
        window,
        flags,
        major_cycles,
        or_original_from_cycle,
        taylor_degrees,
        sigma,
        false,
    )
}

enum UvContSubFit {
    Twiddles(Vec<(f64, f64)>),
    Numpy(NumpyFit),
}

/// `uvcontsub_flagger`, with `numpy_transform` (issue #185) the smooth fit
/// of `NumpyFit`. Panics when `numpy_transform` is set and the channel
/// count has a prime factor other than 2, 3 and 5 (`rang.core_flag`
/// refuses that before calling the core).
#[allow(clippy::too_many_arguments)]
pub fn uvcontsub_flagger_with(
    window: &Window,
    flags: &[bool],
    major_cycles: usize,
    or_original_from_cycle: usize,
    taylor_degrees: usize,
    sigma: f64,
    numpy_transform: bool,
) -> Vec<bool> {
    let (nbl, ntime, nchan) = (window.nbl, window.ntime, window.nchan);
    let plane = ntime * nchan;
    let mut result = flags[..nbl * plane].to_vec();
    if plane == 0 {
        return result;
    }
    let fit = if numpy_transform {
        UvContSubFit::Numpy(NumpyFit::new(nchan).expect(
            "transform_precision complex64 needs a channel count whose prime factors are 2, 3 and 5",
        ))
    } else if major_cycles > 0 {
        UvContSubFit::Twiddles(lowpass_twiddles(nchan))
    } else {
        UvContSubFit::Twiddles(Vec::new())
    };
    let sigma32 = sigma as f32;
    // No coupling between baselines in this flagger: a cycle reads and
    // writes only the baseline's own plane, so each baseline runs all its
    // cycles on one worker, in the serial loop's order (task P3).
    let buffers = || {
        (
            vec![0f32; nchan],
            vec![0f32; nchan],
            vec![0f32; plane],
            vec![0f32; plane],
        )
    };
    result.par_chunks_mut(plane).enumerate().for_each_init(
        buffers,
        |(avg_re, avg_im, residual, scratch), (b, current)| {
            let re = &window.re[b * plane..(b + 1) * plane];
            let im = &window.im[b * plane..(b + 1) * plane];
            for cycle in 0..major_cycles {
                uvcontsub_cycle(
                    re,
                    im,
                    current,
                    ntime,
                    nchan,
                    cycle >= or_original_from_cycle,
                    taylor_degrees,
                    &fit,
                    sigma32,
                    (
                        &mut avg_re[..],
                        &mut avg_im[..],
                        &mut residual[..],
                        &mut scratch[..],
                    ),
                );
            }
        },
    );
    result
}

/// One cycle of `uvcontsub_flagger` on one baseline's plane, in place.
#[allow(clippy::too_many_arguments)]
fn uvcontsub_cycle(
    re: &[f32],
    im: &[f32],
    current: &mut [bool],
    ntime: usize,
    nchan: usize,
    or_original: bool,
    taylor_degrees: usize,
    fit: &UvContSubFit,
    sigma32: f32,
    (avg_re, avg_im, residual, scratch): (&mut [f32], &mut [f32], &mut [f32], &mut [f32]),
) {
    let plane = ntime * nchan;
    if current.iter().all(|&f| f) {
        return;
    }
    // nanmean over time of the complex64 values with flagged samples
    // set to NaN: a sequential float32 sum of the non-NaN samples,
    // divided in double precision as NumPy's complex128 loop does
    // (multiplication by the reciprocal), rounded to complex64.
    for f in 0..nchan {
        let (mut tr, mut ti, mut count) = (0.0f32, 0.0f32, 0usize);
        for t in 0..ntime {
            let idx = t * nchan + f;
            let nan = current[idx] || re[idx].is_nan() || im[idx].is_nan();
            if !nan {
                tr += re[idx];
                ti += im[idx];
                count += 1;
            }
        }
        if count == 0 {
            avg_re[f] = 0.0;
            avg_im[f] = 0.0;
        } else {
            let scl = 1.0 / count as f64;
            avg_re[f] = (tr as f64 * scl) as f32;
            avg_im[f] = (ti as f64 * scl) as f32;
        }
    }
    let (fit_re, fit_im) = match fit {
        UvContSubFit::Numpy(fit) => fit.lowpass(avg_re, avg_im, taylor_degrees),
        UvContSubFit::Twiddles(twiddle) => {
            lowpass_fit_with_twiddles(avg_re, avg_im, taylor_degrees, twiddle)
        }
    };
    for t in 0..ntime {
        for f in 0..nchan {
            let idx = t * nchan + f;
            residual[idx] = (re[idx] - fit_re[f]).hypot(im[idx] - fit_im[f]);
        }
    }
    for idx in 0..plane {
        scratch[idx] = if current[idx] {
            f32::NAN
        } else {
            residual[idx]
        };
    }
    let median = nanmedian_f32(scratch);
    for value in scratch.iter_mut() {
        *value = (value.abs() - median).abs();
    }
    let mad = nanmedian_f32(scratch);
    let threshold = sigma32 * mad;
    for idx in 0..plane {
        let new = residual[idx] > threshold;
        if or_original {
            current[idx] |= new;
        } else {
            current[idx] = new;
        }
    }
}

/// `flag_nans_and_zeros`: "value is zero or NaN", which the executor ORs
/// into the running flags (the kernel itself ORs its input flags in).
pub fn flag_nans_zeros(window: &Window) -> Vec<bool> {
    window
        .re
        .par_iter()
        .zip(&window.im)
        .map(|(&r, &i)| (r == 0.0 && i == 0.0) || r.is_nan() || i.is_nan())
        .collect()
}

/// `apply_static_mask`: channels within half a width of a masked frequency,
/// on baselines selected by `uvrange`.
pub fn static_mask(ctx: &Context, window: &Window, uv_low: f64, uv_high: f64) -> Vec<bool> {
    let nchan = window.nchan;
    let mut channel_mask = vec![false; nchan];
    for mask in ctx.masks {
        let mut sorted: Vec<f64> = mask.iter().copied().filter(|v| !v.is_nan()).collect();
        sorted.sort_by(|a, b| a.total_cmp(b));
        for (f, masked) in channel_mask.iter_mut().enumerate() {
            let lb = ctx.chan_freq[f] - ctx.chan_width[f] * 0.5;
            let ub = ctx.chan_freq[f] + ctx.chan_width[f] * 0.5;
            // A masked frequency in [lb, ub): the first value >= lb is < ub.
            let first = sorted.partition_point(|&v| v < lb);
            if first < sorted.len() && sorted[first] < ub {
                *masked = true;
            }
        }
    }
    let plane = window.ntime * nchan;
    let mut out = vec![false; window.nbl * plane];
    if plane == 0 {
        return out;
    }
    out.par_chunks_mut(plane)
        .zip(ctx.baselines.par_iter())
        .for_each(|(out_b, &(a1, a2))| {
            let mut d2 = 0.0f64;
            for k in 0..3 {
                let delta = ctx.antenna_position[a1 * 3 + k] - ctx.antenna_position[a2 * 3 + k];
                d2 += delta * delta;
            }
            d2 *= 0.5;
            let low = uv_low.min(uv_high);
            let high = uv_low.max(uv_high);
            if d2 >= low * low && d2 <= high * high {
                for row in out_b.chunks_exact_mut(nchan) {
                    row.copy_from_slice(&channel_mask);
                }
            }
        });
    out
}

/// `strat_executor.StrategyExecutor.apply_strategies`.
pub fn apply_strategies(
    ctx: &Context,
    window: &Window,
    input_flags: &[bool],
    steps: &[Step],
    mut stage: impl FnMut(usize, &[bool]),
) -> Vec<bool> {
    let plane = window.ntime * window.nchan;
    let mut flags = input_flags.to_vec();
    let mut magnitudes: Option<Vec<f32>> = None;
    for (index, step) in steps.iter().enumerate() {
        match step {
            Step::FlagNansZeros => {
                for (f, n) in flags.iter_mut().zip(flag_nans_zeros(window)) {
                    *f |= n;
                }
            }
            Step::StaticMask {
                or,
                uv_low,
                uv_high,
            } => {
                let new = static_mask(ctx, window, *uv_low, *uv_high);
                if *or {
                    for (f, n) in flags.iter_mut().zip(&new) {
                        *f |= *n;
                    }
                } else {
                    flags = new;
                }
            }
            Step::SumThreshold(p) => {
                let new = if plane == 0 || p.num_major_iterations == 0 {
                    vec![false; window.nbl * plane]
                } else {
                    let mag = magnitudes.get_or_insert_with(|| window_magnitudes(window));
                    sum_threshold_flagger_with_mag(window, mag, &flags, p)
                };
                for (f, n) in flags.iter_mut().zip(&new) {
                    *f |= *n;
                }
            }
            Step::UvContSub {
                major_cycles,
                or_original_from_cycle,
                taylor_degrees,
                sigma,
                numpy_transform,
            } => {
                flags = uvcontsub_flagger_with(
                    window,
                    &flags,
                    *major_cycles,
                    *or_original_from_cycle,
                    *taylor_degrees,
                    *sigma,
                    *numpy_transform,
                );
            }
            Step::FlagAutos => {
                for (b, &(a1, a2)) in ctx.baselines.iter().enumerate() {
                    if a1 == a2 {
                        flags[b * plane..(b + 1) * plane].fill(true);
                    }
                }
            }
            Step::CombineWithInputFlags => {
                for (f, o) in flags.iter_mut().zip(input_flags) {
                    *f |= *o;
                }
            }
            Step::Unflag => flags.fill(false),
            Step::AntennaOutliers(p) => {
                let new =
                    crate::antenna_outliers::antenna_outliers(window, &flags, ctx.baselines, p);
                for (f, n) in flags.iter_mut().zip(&new) {
                    *f |= *n;
                }
            }
        }
        stage(index, &flags);
    }
    flags
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn median_rounds_the_midpoint_sum_in_float32() {
        let mut odd = [3.0f32, 1.0, 2.0];
        assert_eq!(median_f32(&mut odd), 2.0);
        let a = 16777216.0f32;
        let b = 16777219.0f32;
        let mut even = [b, a];
        // (a + b) rounds to 16777236 in float32 before halving.
        assert_eq!(median_f32(&mut even), (a + b) / 2.0);
    }

    #[test]
    fn box_filter_matches_a_direct_boxcar_for_one_pass() {
        let data = [1.0f32, 2.0, 3.0, 4.0, 5.0];
        let mut buf = data;
        box_filter_axis0(&mut buf, 5, 1, 1, 1);
        let expected = [3.0 / 3.0, 6.0 / 3.0, 9.0 / 3.0, 12.0 / 3.0, 9.0 / 3.0];
        assert_eq!(buf, expected);
    }

    #[test]
    fn box_radius_truncates() {
        assert_eq!(box_radius(10.0, 4), 8);
        assert_eq!(box_radius(12.5, 4), 10);
        assert_eq!(box_radius(64.0, 4), 55);
        assert_eq!(box_radius(0.0, 4), 0);
    }

    #[test]
    fn linspace_matches_numpy_truncation() {
        assert_eq!(
            linspace_int(4096, 10),
            [0, 409, 819, 1228, 1638, 2048, 2457, 2867, 3276, 3686, 4096]
        );
    }

    #[test]
    fn convolve_flags_smears_by_the_window() {
        let values = [0.0f64, 0.0, 10.0, 0.0, 0.0];
        let threshold = [1.0];
        let mut out = vec![false; 6];
        convolve_flags(&values, 5, 1, 1.0, &threshold, &mut out, 6, 2);
        assert_eq!(out, [false, false, true, true, false, false]);
    }

    #[test]
    fn lowpass_keeping_everything_is_the_identity() {
        let re = [1.0f32, -2.0, 0.5, 3.0, 0.25, -1.0, 2.0, 0.0];
        let im = [0.0f32; 8];
        let (fr, fi) = lowpass_fit(&re, &im, 8);
        for i in 0..8 {
            assert!((fr[i] - re[i]).abs() < 1e-6, "{i}");
            assert!(fi[i].abs() < 1e-6, "{i}");
        }
    }

    #[test]
    fn polarised_intensity_of_pure_stokes_i_is_zero() {
        let map = polarised_map(&[9, 10, 11, 12]);
        assert_eq!(map.len(), 3);
        let vis = [(2.0f32, 0.0), (0.0, 0.0), (0.0, 0.0), (2.0, 0.0)];
        assert_eq!(polarised_intensity(&vis, &map), 0.0);
        let vis = [(2.0f32, 0.0), (0.0, 0.0), (0.0, 0.0), (0.0, 0.0)];
        assert_eq!(polarised_intensity(&vis, &map), 1.0);
    }

    /// Deterministic xorshift noise with sparse bright spikes and flags.
    fn noise(n: usize, seed: u64) -> (Vec<f32>, Vec<bool>) {
        let mut state = seed | 1;
        let mut next = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64
        };
        let mut data = Vec::with_capacity(n);
        let mut flags = Vec::with_capacity(n);
        for _ in 0..n {
            let mut v = (0..4).map(|_| next()).sum::<f64>() - 2.0;
            if next() < 0.01 {
                v += 40.0 * next();
            }
            data.push(v as f32);
            flags.push(next() < 0.05);
        }
        (data, flags)
    }

    /// `_box_gaussian_filter` in Tricolour's per-row form: the time axis in
    /// one call over all columns, the frequency axis one row at a time with
    /// one column per call (task D's arrangement before task P3).
    fn box_gaussian_filter_reference(buf: &mut [f32], rows: usize, cols: usize, sigma: [f64; 2]) {
        let r0 = box_radius(sigma[0], PASSES);
        let r1 = box_radius(sigma[1], PASSES);
        if r0 > 0 {
            box_filter_axis0(buf, rows, cols, r0, PASSES);
        }
        if r1 > 0 {
            for i in 0..rows {
                box_filter_axis0(&mut buf[i * cols..(i + 1) * cols], cols, 1, r1, PASSES);
            }
        }
    }

    fn bits(values: &[f32]) -> Vec<u32> {
        values.iter().map(|v| v.to_bits()).collect()
    }

    /// Issue #448: the fixed-width dispatch of `box_filter_axis0_with` gives
    /// the bits of the general lane path for every width, radius and pass
    /// count, on noise and on the weight and zeroed-data arrays that
    /// `masked_gaussian_filter` builds from flags, with buffers reused
    /// across shapes.
    #[test]
    fn fixed_width_box_filter_equals_lane_path() {
        let (mut padded, mut acc) = (Vec::new(), Vec::new());
        let (mut padded_ref, mut acc_ref) = (Vec::new(), Vec::new());
        let widths = (1..=64).chain([65, 255, 256, 257]);
        let mut cases = 0;
        for cols in widths {
            for &rows in &[1usize, 2, 3, 7, 30, 256, 301] {
                for &(r, passes) in &[(1usize, PASSES), (5, PASSES), (40, PASSES), (3, 1), (2, 5)] {
                    let seed = (cols * 1009 + rows * 31 + r * 7 + passes) as u64;
                    let (data, flags) = noise(rows * cols, seed);
                    let weight: Vec<f32> =
                        flags.iter().map(|&f| if f { 0.0 } else { 1.0 }).collect();
                    let zeroed: Vec<f32> = data
                        .iter()
                        .zip(&flags)
                        .map(|(&v, &f)| if f { 0.0 } else { v })
                        .collect();
                    for input in [&data, &weight, &zeroed] {
                        let mut expected = input.clone();
                        box_filter_axis0_lanes(
                            &mut expected,
                            rows,
                            cols,
                            r,
                            passes,
                            &mut padded_ref,
                            &mut acc_ref,
                        );
                        let mut got = input.clone();
                        box_filter_axis0_with(
                            &mut got,
                            rows,
                            cols,
                            r,
                            passes,
                            &mut padded,
                            &mut acc,
                        );
                        assert_eq!(
                            bits(&got),
                            bits(&expected),
                            "rows {rows} cols {cols} r {r} passes {passes}"
                        );
                        cases += 1;
                    }
                }
            }
        }
        assert_eq!(cases, 68 * 7 * 5 * 3);
    }

    #[test]
    fn lane_grouped_box_filter_equals_per_row_calls() {
        let mut scratch = Scratch::default();
        for &(rows, cols, sigma) in &[
            (1usize, 4096usize, [0.0, 10.0]),
            (14, 4096, [12.5, 10.0]),
            (70, 301, [2.0, 3.7]),
            (129, 37, [0.0, 1.5]),
            (5, 3, [6.0, 9.0]),
        ] {
            let (data, _) = noise(rows * cols, (rows * 31 + cols) as u64);
            let mut expected = data.clone();
            box_gaussian_filter_reference(&mut expected, rows, cols, sigma);
            let mut got = data.clone();
            box_gaussian_filter(&mut got, rows, cols, sigma, &mut scratch);
            assert_eq!(bits(&got), bits(&expected), "{rows}x{cols} {sigma:?}");
        }
    }

    #[test]
    fn lane_grouped_sum_threshold_equals_per_row_calls() {
        let windows = [1i64, 2, 4, 8, 16];
        for &(n0, n1, nchunks) in &[(1usize, 4096usize, 10usize), (70, 257, 3), (14, 409, 1)] {
            let (data, flags) = noise(n0 * n1, (n0 * 7 + n1) as u64);
            let chunks = linspace_int(n1, nchunks);
            let mut expected = vec![false; n0 * n1];
            for i in 0..n0 {
                sum_threshold_axis0(
                    &data[i * n1..(i + 1) * n1],
                    &flags[i * n1..(i + 1) * n1],
                    &mut expected[i * n1..(i + 1) * n1],
                    n1,
                    1,
                    &windows,
                    4.5,
                    1.3,
                    &chunks,
                    false,
                );
            }
            let got = sum_threshold(
                &data,
                &flags,
                n0,
                n1,
                1,
                &windows,
                4.5,
                1.3,
                Some(&chunks),
                false,
            );
            assert!(
                expected.iter().any(|&f| f),
                "the test data must flag something"
            );
            assert_eq!(got, expected, "{n0}x{n1}");
        }
    }

    /// Issue #181: with `missing`, a flagged run whose stored values sit far
    /// below the background is not detected again (its new flags are what
    /// `time_extend`, `freq_extend` and later iterations grow); with
    /// Tricolour's rule it is. An unflagged excursion is found by both.
    #[test]
    fn missing_leaves_flagged_samples_out_of_the_windows() {
        let (n0, n1) = (64, 3);
        let mut data = vec![0f32; n0 * n1];
        let mut flags = vec![false; n0 * n1];
        for i in 0..n0 {
            for j in 0..n1 {
                data[i * n1 + j] = (((i * 7 + j * 3) % 11) as f32 - 5.0) * 0.1;
            }
        }
        for i in 20..24 {
            data[i * n1] = -100.0;
            flags[i * n1] = true;
        }
        data[40 * n1 + 1] = 50.0;
        let windows = [1, 2, 4, 8];
        let values = sum_threshold(&data, &flags, n0, n1, 0, &windows, 4.5, 1.3, None, false);
        let missing = sum_threshold(&data, &flags, n0, n1, 0, &windows, 4.5, 1.3, None, true);
        assert!(
            (20..24).all(|i| values[i * n1]),
            "Tricolour's rule detects the run again"
        );
        for i in 0..n0 {
            assert!(!missing[i * n1], "row {i}: missing must not flag column 0");
        }
        assert!(values[40 * n1 + 1] && missing[40 * n1 + 1]);
        // With no flags the two rules agree exactly.
        let none = vec![false; n0 * n1];
        let a = sum_threshold(&data, &none, n0, n1, 0, &windows, 4.5, 1.3, None, false);
        let b = sum_threshold(&data, &none, n0, n1, 0, &windows, 4.5, 1.3, None, true);
        assert_eq!(a, b);
    }

    fn default_params() -> SumThresholdParams {
        SumThresholdParams {
            outlier_nsigma: 4.5,
            windows_time: vec![1, 2, 4, 8],
            windows_freq: vec![1, 2, 4, 8],
            background_reject: 2.0,
            background_iterations: 1,
            spike_width_time: 12.5,
            spike_width_freq: 10.0,
            time_extend: 3,
            freq_extend: 3,
            freq_chunks: 10,
            average_freq: 1,
            flag_all_time_frac: 0.6,
            flag_all_freq_frac: 0.8,
            rho: 1.3,
            num_major_iterations: 5,
            input_flags_missing: false,
        }
    }

    #[test]
    fn flaggers_are_identical_across_thread_counts() {
        let (nbl, ntime, nchan) = (7, 20, 300);
        let (re, flags) = noise(nbl * ntime * nchan, 11);
        let (im, _) = noise(nbl * ntime * nchan, 12);
        let mut flags = flags;
        // One fully flagged baseline exercises the uvcontsub early exit.
        flags[2 * ntime * nchan..3 * ntime * nchan].fill(true);
        let window = Window {
            nbl,
            ntime,
            nchan,
            re,
            im,
        };
        let p = default_params();
        let mut reference = None;
        for threads in [1, 3, 8] {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .expect("thread pool");
            let result = pool.install(|| {
                (
                    sum_threshold_flagger(&window, &flags, &p),
                    uvcontsub_flagger(&window, &flags, 5, 1, 20, 5.0),
                    flag_nans_zeros(&window),
                )
            });
            match &reference {
                None => {
                    assert!(result.0.iter().any(|&f| f) && !result.0.iter().all(|&f| f));
                    reference = Some(result);
                }
                Some(expected) => assert_eq!(&result, expected, "{threads} threads"),
            }
        }
    }

    #[test]
    fn executor_combines_input_flags_and_autos() {
        let window = Window {
            nbl: 2,
            ntime: 1,
            nchan: 2,
            re: vec![1.0, 0.0, 1.0, 1.0],
            im: vec![0.0; 4],
        };
        let positions = [0.0, 0.0, 0.0, 10.0, 0.0, 0.0];
        let ctx = Context {
            baselines: &[(0, 0), (0, 1)],
            antenna_position: &positions,
            chan_freq: &[1.0e9, 1.1e9],
            chan_width: &[1.0e8, 1.0e8],
            masks: &[],
        };
        let input = [false, false, false, true];
        let steps = [
            Step::FlagNansZeros,
            Step::FlagAutos,
            Step::CombineWithInputFlags,
        ];
        let mut seen = 0;
        let out = apply_strategies(&ctx, &window, &input, &steps, |index, flags| {
            seen += 1;
            if index == 0 {
                // The zero at (0, 1) and the input flag at (1, 1) are both kept.
                assert_eq!(flags, [false, true, false, true]);
            }
        });
        assert_eq!(seen, 3);
        assert_eq!(out, [true, true, false, true]);
    }

    /// Pre-#544 `sum_threshold_flagger`: recomputes `re.hypot(im)` on every
    /// major iteration via `average_freq`.
    fn sum_threshold_flagger_reference(
        window: &Window,
        flags: &[bool],
        p: &SumThresholdParams,
    ) -> Vec<bool> {
        let (nbl, ntime, nchan) = (window.nbl, window.ntime, window.nchan);
        let factor = p.average_freq.max(1);
        let mut windows_freq: Vec<i64> = p
            .windows_freq
            .iter()
            .map(|&w| ((w as f32).ceil() / factor as f32) as i64)
            .collect();
        windows_freq.sort_unstable();
        windows_freq.dedup();
        let a_freq = nchan.div_ceil(factor);
        let chunk_ends = linspace_int(a_freq, p.freq_chunks);
        let windows_time: Vec<i64> = p
            .windows_time
            .iter()
            .copied()
            .filter(|&w| w <= ntime as i64)
            .collect();
        let windows_freq: Vec<i64> = windows_freq
            .into_iter()
            .filter(|&w| w <= a_freq as i64)
            .collect();
        let plane = ntime * nchan;
        let mut out = vec![false; nbl * plane];
        if plane == 0 {
            return out;
        }
        let mut iter_flags = flags[..nbl * plane].to_vec();
        let mut scratch = Scratch::default();
        for b in 0..nbl {
            let re = &window.re[b * plane..(b + 1) * plane];
            let im = &window.im[b * plane..(b + 1) * plane];
            let out_b = &mut out[b * plane..(b + 1) * plane];
            let iter_b = &mut iter_flags[b * plane..(b + 1) * plane];
            for _ in 0..p.num_major_iterations {
                let (mut data, mut a_flags) = average_freq(re, im, iter_b, ntime, nchan, factor);
                baseline_flags(
                    &mut data,
                    &mut a_flags,
                    ntime,
                    a_freq,
                    out_b,
                    nchan,
                    p,
                    &windows_time,
                    &windows_freq,
                    &chunk_ends,
                    &mut scratch,
                );
                for idx in 0..plane {
                    out_b[idx] = out_b[idx] || re[idx].is_nan() || im[idx].is_nan();
                }
                for (i, o) in iter_b.iter_mut().zip(out_b.iter()) {
                    *i |= *o;
                }
            }
        }
        out
    }

    /// Pre-#544 `uvcontsub_flagger_with`: recomputes `lowpass_fit` twiddles on
    /// every `(baseline, cycle)`.
    fn uvcontsub_flagger_reference(
        window: &Window,
        flags: &[bool],
        major_cycles: usize,
        or_original_from_cycle: usize,
        taylor_degrees: usize,
        sigma: f64,
        numpy_transform: bool,
    ) -> Vec<bool> {
        let (nbl, ntime, nchan) = (window.nbl, window.ntime, window.nchan);
        let plane = ntime * nchan;
        let mut result = flags[..nbl * plane].to_vec();
        if plane == 0 {
            return result;
        }
        let numpy =
            numpy_transform.then(|| NumpyFit::new(nchan).expect("2-3-5 smooth channel count"));
        let sigma32 = sigma as f32;
        let mut avg_re = vec![0f32; nchan];
        let mut avg_im = vec![0f32; nchan];
        let mut residual = vec![0f32; plane];
        let mut scratch = vec![0f32; plane];
        for b in 0..nbl {
            let re = &window.re[b * plane..(b + 1) * plane];
            let im = &window.im[b * plane..(b + 1) * plane];
            let current = &mut result[b * plane..(b + 1) * plane];
            for cycle in 0..major_cycles {
                if current.iter().all(|&f| f) {
                    continue;
                }
                for f in 0..nchan {
                    let (mut tr, mut ti, mut count) = (0.0f32, 0.0f32, 0usize);
                    for t in 0..ntime {
                        let idx = t * nchan + f;
                        let nan = current[idx] || re[idx].is_nan() || im[idx].is_nan();
                        if !nan {
                            tr += re[idx];
                            ti += im[idx];
                            count += 1;
                        }
                    }
                    if count == 0 {
                        avg_re[f] = 0.0;
                        avg_im[f] = 0.0;
                    } else {
                        let scl = 1.0 / count as f64;
                        avg_re[f] = (tr as f64 * scl) as f32;
                        avg_im[f] = (ti as f64 * scl) as f32;
                    }
                }
                let (fit_re, fit_im) = match &numpy {
                    Some(fit) => fit.lowpass(&avg_re, &avg_im, taylor_degrees),
                    None => lowpass_fit(&avg_re, &avg_im, taylor_degrees),
                };
                for t in 0..ntime {
                    for f in 0..nchan {
                        let idx = t * nchan + f;
                        residual[idx] = (re[idx] - fit_re[f]).hypot(im[idx] - fit_im[f]);
                    }
                }
                for idx in 0..plane {
                    scratch[idx] = if current[idx] {
                        f32::NAN
                    } else {
                        residual[idx]
                    };
                }
                let median = nanmedian_f32(&scratch);
                for value in scratch.iter_mut() {
                    *value = (value.abs() - median).abs();
                }
                let mad = nanmedian_f32(&scratch);
                let threshold = sigma32 * mad;
                let or_original = cycle >= or_original_from_cycle;
                for idx in 0..plane {
                    let new = residual[idx] > threshold;
                    if or_original {
                        current[idx] |= new;
                    } else {
                        current[idx] = new;
                    }
                }
            }
        }
        result
    }

    #[test]
    fn window_magnitudes_matches_hypot_bit_for_bit() {
        let specials = [
            0.0f32,
            -0.0,
            f32::from_bits(1),
            f32::from_bits(0x8000_0001),
            f32::MIN_POSITIVE,
            -f32::MIN_POSITIVE,
            1.0,
            -1.0,
            123.456,
            -789.012,
            f32::MAX,
            f32::MIN,
            f32::INFINITY,
            f32::NEG_INFINITY,
            f32::NAN,
            f32::from_bits(0x7fc0_1234),
            f32::from_bits(0xffc0_5678),
        ];
        let mut re = Vec::new();
        let mut im = Vec::new();
        for &r in &specials {
            for &i in &specials {
                re.push(r);
                im.push(i);
            }
        }
        let (rnd_re, _) = noise(512, 91);
        let (rnd_im, _) = noise(512, 92);
        for (&r, &i) in rnd_re.iter().zip(&rnd_im) {
            re.push(r);
            im.push(0.0);
            re.push(r);
            im.push(-0.0);
            re.push(r);
            im.push(i);
        }
        let window = Window {
            nbl: 1,
            ntime: 1,
            nchan: re.len(),
            re,
            im,
        };
        let got = window_magnitudes(&window);
        for idx in 0..window.len() {
            let want = window.re[idx].hypot(window.im[idx]);
            assert_eq!(
                got[idx].to_bits(),
                want.to_bits(),
                "idx {idx}: ({:?}, {:?})",
                window.re[idx],
                window.im[idx]
            );
        }
    }

    #[test]
    fn hoisted_magnitudes_and_twiddles_equal_reference_across_windows_and_settings() {
        let shapes = [
            (1usize, 1usize, 16usize),
            (5, 14, 129),
            (6, 18, 256),
            (4, 15, 300),
        ];
        for &(nbl, ntime, nchan) in &shapes {
            let len = nbl * ntime * nchan;
            let (mut re, mut flags) = noise(len, (nbl * 97 + ntime * 13 + nchan) as u64);
            let (mut im, _) = noise(len, (nbl * 131 + ntime * 17 + nchan) as u64);
            // Inject NaNs and zeros, and test both complex visibilities and
            // `rang_core_flag_rows`'s polarised-intensity layout (`im = 0`).
            if len > 17 {
                re[5] = f32::NAN;
                im[11] = f32::NAN;
                re[17] = 0.0;
                im[17] = 0.0;
            }
            if nbl >= 3 {
                flags[ntime * nchan..2 * ntime * nchan].fill(true);
            }
            let polarised = Window {
                nbl,
                ntime,
                nchan,
                re: re.iter().map(|v| v.abs()).collect(),
                im: vec![0.0; len],
            };
            let complex = Window {
                nbl,
                ntime,
                nchan,
                re,
                im,
            };
            for (w_idx, window) in [&polarised, &complex].into_iter().enumerate() {
                for &factor in &[1usize, 2, 4, 7] {
                    for &major in &[0usize, 1, 4] {
                        for &missing in &[false, true] {
                            let mut p = default_params();
                            p.average_freq = factor;
                            let f64_step = factor as i64;
                            p.windows_freq =
                                vec![f64_step, 2 * f64_step, 4 * f64_step, 8 * f64_step];
                            p.num_major_iterations = major;
                            p.background_iterations = if major == 4 { 3 } else { 1 };
                            p.input_flags_missing = missing;
                            let want = sum_threshold_flagger_reference(window, &flags, &p);
                            let got = sum_threshold_flagger(window, &flags, &p);
                            assert_eq!(
                                got, want,
                                "st shape {nbl}x{ntime}x{nchan} w {w_idx} factor {factor} major {major} missing {missing}"
                            );
                        }
                    }
                }
                let smooth_235 = {
                    let mut m = nchan;
                    for d in [2, 3, 5] {
                        while m % d == 0 {
                            m /= d;
                        }
                    }
                    m == 1
                };
                for &(cycles, or_from, deg, np_tf) in &[
                    (0usize, 1usize, 5usize, false),
                    (1, 0, 7, false),
                    (5, 1, 20, false),
                    (4, 2, 12, true),
                ] {
                    if np_tf && !smooth_235 {
                        continue;
                    }
                    let want = uvcontsub_flagger_reference(
                        window, &flags, cycles, or_from, deg, 4.5, np_tf,
                    );
                    let got =
                        uvcontsub_flagger_with(window, &flags, cycles, or_from, deg, 4.5, np_tf);
                    assert_eq!(
                        got, want,
                        "uv shape {nbl}x{ntime}x{nchan} w {w_idx} cycles {cycles} or {or_from} deg {deg} np {np_tf}"
                    );
                }
            }

            // Multi-step strategy sharing `window_magnitudes` across several
            // `Step::SumThreshold` passes of differing `average_freq` and
            // windows, interleaved with `Step::UvContSub`.
            let mut p1 = default_params();
            p1.num_major_iterations = 3;
            p1.background_iterations = 2;
            let mut p2 = default_params();
            p2.windows_freq = vec![8, 16, 32];
            p2.spike_width_freq = 16.0;
            p2.average_freq = 2;
            p2.num_major_iterations = 3;
            p2.input_flags_missing = true;
            let steps = [
                Step::FlagNansZeros,
                Step::SumThreshold(p1.clone()),
                Step::UvContSub {
                    major_cycles: 4,
                    or_original_from_cycle: 1,
                    taylor_degrees: 10,
                    sigma: 4.5,
                    numpy_transform: false,
                },
                Step::SumThreshold(p2.clone()),
                Step::CombineWithInputFlags,
            ];
            let baselines: Vec<(usize, usize)> = (0..nbl).map(|b| (0, b + 1)).collect();
            let positions = vec![0.0f64; (nbl + 2) * 3];
            let chan_freq: Vec<f64> = (0..nchan).map(|c| 1.0e9 + c as f64 * 1.0e6).collect();
            let chan_width = vec![1.0e6f64; nchan];
            let ctx = Context {
                baselines: &baselines,
                antenna_position: &positions,
                chan_freq: &chan_freq,
                chan_width: &chan_width,
                masks: &[],
            };
            let mut stages_got = Vec::new();
            let final_got = apply_strategies(&ctx, &complex, &flags, &steps, |idx, st| {
                stages_got.push((idx, st.to_vec()));
            });
            // Step-by-step reference using the unhoisted pre-#544 kernels.
            let mut ref_flags = flags.clone();
            let mut stages_want = Vec::new();
            for (idx, step) in steps.iter().enumerate() {
                match step {
                    Step::FlagNansZeros => {
                        for (f, n) in ref_flags.iter_mut().zip(flag_nans_zeros(&complex)) {
                            *f |= n;
                        }
                    }
                    Step::SumThreshold(p) => {
                        let new = sum_threshold_flagger_reference(&complex, &ref_flags, p);
                        for (f, n) in ref_flags.iter_mut().zip(&new) {
                            *f |= *n;
                        }
                    }
                    Step::UvContSub {
                        major_cycles,
                        or_original_from_cycle,
                        taylor_degrees,
                        sigma,
                        numpy_transform,
                    } => {
                        ref_flags = uvcontsub_flagger_reference(
                            &complex,
                            &ref_flags,
                            *major_cycles,
                            *or_original_from_cycle,
                            *taylor_degrees,
                            *sigma,
                            *numpy_transform,
                        );
                    }
                    Step::CombineWithInputFlags => {
                        for (f, o) in ref_flags.iter_mut().zip(&flags) {
                            *f |= *o;
                        }
                    }
                    _ => unreachable!(),
                }
                stages_want.push((idx, ref_flags.clone()));
            }
            assert_eq!(stages_got, stages_want, "stages {nbl}x{ntime}x{nchan}");
            assert_eq!(final_got, ref_flags, "final {nbl}x{ntime}x{nchan}");
        }
    }

    #[test]
    fn average_freq_above_frequency_window_drops_sub_bin_windows_without_underflow() {
        // Issue #549: direct Rust callers passing `w < average_freq` (or
        // non-positive / oversized windows) must never underflow `usize` in
        // `convolve_flags` or `sum_threshold_axis0`; sub-bin windows (`0`
        // averaged bins) are dropped, matching the valid `>= average_freq`
        // windows bit-for-bit, and default parameters stay byte-identical.
        let (nbl, ntime, nchan) = (2usize, 12usize, 32usize);
        let len = nbl * ntime * nchan;
        let mut s = 0x0549_2026_1216_u64;
        let mut next = || -> f32 {
            s = s.wrapping_mul(6364136223846793005).wrapping_add(1);
            ((s >> 40) as f32 / (1u32 << 24) as f32) - 0.5
        };
        let mut re = Vec::with_capacity(len);
        let mut im = Vec::with_capacity(len);
        let mut flags = Vec::with_capacity(len);
        for k in 0..len {
            let spike = if k % 71 == 5 { 25.0 } else { 0.0 };
            re.push(next() + spike);
            im.push(next());
            flags.push(k % 29 == 0);
        }
        let win = Window {
            nbl,
            ntime,
            nchan,
            re,
            im,
        };

        // 1. Default parameters stay byte-identical to pre-#544 reference.
        let def = default_params();
        assert_eq!(
            sum_threshold_flagger(&win, &flags, &def),
            sum_threshold_flagger_reference(&win, &flags, &def)
        );

        // 2. Mixed sub-bin + valid frequency windows (`[1, 2, 4, 8]` at
        // `average_freq = 4`) drops `[1, 2]` (`0` bins) and matches `[4, 8]`.
        let mixed = SumThresholdParams {
            average_freq: 4,
            windows_freq: vec![1, 2, 4, 8],
            ..default_params()
        };
        let valid_only = SumThresholdParams {
            average_freq: 4,
            windows_freq: vec![4, 8],
            ..default_params()
        };
        assert_eq!(
            sum_threshold_flagger(&win, &flags, &mixed),
            sum_threshold_flagger(&win, &flags, &valid_only)
        );
        assert_eq!(
            sum_threshold_flagger(&win, &flags, &valid_only),
            sum_threshold_flagger_reference(&win, &flags, &valid_only)
        );

        // 3. All frequency windows `< average_freq` (and `average_freq = 0` or
        // non-positive `windows_time`) never panics and matches empty `windows_freq`.
        let all_sub_bin = SumThresholdParams {
            average_freq: 8,
            windows_freq: vec![-2, 0, 1, 2, 4],
            windows_time: vec![-1, 0, 1, 2, 4, 999],
            ..default_params()
        };
        let time_only = SumThresholdParams {
            average_freq: 8,
            windows_freq: vec![],
            windows_time: vec![1, 2, 4],
            ..default_params()
        };
        assert_eq!(
            sum_threshold_flagger(&win, &flags, &all_sub_bin),
            sum_threshold_flagger(&win, &flags, &time_only)
        );
        let zero_avg = SumThresholdParams {
            average_freq: 0,
            ..default_params()
        };
        assert_eq!(
            sum_threshold_flagger(&win, &flags, &zero_avg),
            sum_threshold_flagger(&win, &flags, &def)
        );

        // 4. Direct `sum_threshold` (both axes) and `convolve_flags` guard
        // non-positive and oversized windows without panicking.
        let plane = ntime * nchan;
        let data_2d = &win.re[..plane];
        let flags_2d = &flags[..plane];
        let chunks = [0usize, nchan / 2, nchan];
        for (axis, ch) in [(0usize, None), (1usize, Some(&chunks[..]))] {
            let out_guarded = sum_threshold(
                data_2d,
                flags_2d,
                ntime,
                nchan,
                axis,
                &[-3, 0, 1, 2, 999],
                4.5,
                1.3,
                ch,
                false,
            );
            let out_clean = sum_threshold(
                data_2d,
                flags_2d,
                ntime,
                nchan,
                axis,
                &[1, 2],
                4.5,
                1.3,
                ch,
                false,
            );
            assert_eq!(out_guarded, out_clean, "axis {axis}");
        }
        let mut cf_out = vec![false; 4];
        convolve_flags(
            &[1.0, 2.0, 3.0, 4.0],
            2,
            2,
            1.0,
            &[0.5, 0.5],
            &mut cf_out,
            2,
            0,
        );
        assert_eq!(cf_out, vec![false; 4]);
    }
}
