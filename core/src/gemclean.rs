// SPDX-License-Identifier: GPL-3.0-or-later
//! gemclean: a reference CLEAN whose every minor step is a certified descent
//! step on the image-domain Gram model, with lazy exact corrections.
//! Research note: `research/gemclean.md`.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//!
//! The certified driver of [`crate::clean_certified`] bounds the error of a
//! truncated minor-cycle beam by the worst case `f Σ|c_j|` (Theorem 6 of
//! `research/clean-theory.md`) and therefore hands back to the major cycle
//! after one to four components. gemclean computes the error exactly at the
//! one pixel it is about to clean instead:
//!
//! 1. **Exact beam.** The PSF on the `2n × 2n` grid holds `b(Δ)` for every
//!    offset two image pixels can have, so subtracting it is the exact Gram
//!    matrix `B` of the gridded measurement without the w-term (the beam is
//!    the one at the phase centre). Its FFT is cached in a [`Convolver`].
//! 2. **Lazy exact Högbom minor cycle.** A working map `r̃` is updated with
//!    the beam within `±P` pixels only. The candidate is `p = argmax |r̃|`;
//!    its exact value is
//!    `r_p = r̃_p − Σ_{j: ‖x_p − x_j‖_∞ > P} c_j b(x_p − x_j)`
//!    over the components since the working map was last exact (one beam
//!    lookup per component, a gather). The component is `c = γ r_p / b(0)`,
//!    so the misfit falls by exactly `γ(2−γ)/2 · r_p² / b(0)` (Theorem 1,
//!    `Clean.misfit_step`). With `e = f b(0) Σ|c_j|` bounding the stale error
//!    anywhere in the map, the pick is `τ_k`-weak greedy with
//!    `τ_k = |r_p| / (max|r̃| + e)`. When the drift `|r_p − r̃_p|` exceeds a
//!    fraction of `|r̃_p|`, when `τ_k < τ_min`, or every `K` components, the
//!    working map is made exact again by one FFT pair on the `2n` grid,
//!    `r̃ = r_major − B (m − m_major)` (a *resync*; no visibilities are
//!    touched). The minor cycle ends on exact values only: when the exact
//!    `|r_p|` is below the threshold, it resyncs and goes on if a peak above
//!    the threshold reappears.
//! 3. **Major cycles** run the model through the measurement (degrid and
//!    grid) when the minor cycle has removed a fraction `φ` of the misfit, or
//!    at the end, and record the realised Gram gap (exact `ΔQ` minus the
//!    image-domain prediction): what the image-domain model cannot know, the
//!    w-term and the gridder's accuracy. [`CycleStop`] chooses when a minor
//!    cycle hands back; a long cycle against the phase-centre beam fits the
//!    beam's error at the source positions as false components (§5 of the
//!    note), so the default stops on the exact peak when it reaches the
//!    pointwise error the previous major cycle measured.
//!
//! "Exact" therefore means exact for the image-domain beam at the phase
//! centre; the per-step certificate is not a statement about the
//! visibility-space misfit, whose departure the major cycle measures.

pub mod cli;
pub mod doppler;
pub mod fits;
pub mod host;
pub mod input;
pub mod joined;
pub mod kernels;
pub mod mask;
pub mod measure;
pub mod memlimit;
pub mod memory;
pub mod multiscale;
pub(crate) mod narrow;
pub mod predict;
pub mod replay;
pub mod scratch;
pub mod sim;
pub mod spectral;
pub mod stale_bound;
pub mod stokes;

use crate::clean::{CleanStep, argmax_abs};
use crate::clean_certified::Measurement;
use crate::wgridder::{Lease, Pool, SyncPtr};
use kernels::Level;
use rayon::prelude::*;
use rustfft::num_complex::Complex;
use rustfft::{Fft, FftPlanner};
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Instant;

/// Per-major-cycle progress lines on stdout (issue #56). Off for library
/// callers; the `gemclean` command turns them on (`cli::main`).
static PROGRESS: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Turn the per-major-cycle progress lines on or off for this process.
pub fn set_progress(on: bool) {
    PROGRESS.store(on, std::sync::atomic::Ordering::Relaxed);
}

/// One progress line as a major cycle ends (when turned on): the cycle
/// number (from 1), the exact peak the cycle started from, its threshold,
/// the components so far and the wall seconds since the run started; flushed
/// at once. Reads only; changes nothing of the run.
pub(crate) fn progress(cycle: usize, peak: f64, threshold: f64, components: usize, start: Instant) {
    if !PROGRESS.load(std::sync::atomic::Ordering::Relaxed) {
        return;
    }
    use std::io::Write;
    let mut out = std::io::stdout().lock();
    let _ = writeln!(
        out,
        "gemclean cycle {}: peak {:.4e}, threshold {:.4e}, {} components so far, {:.1} s",
        cycle + 1,
        peak,
        threshold,
        components,
        start.elapsed().as_secs_f64()
    );
    let _ = out.flush();
}

type C64 = Complex<f64>;

const ZERO: C64 = Complex { re: 0.0, im: 0.0 };

/// A real factor spectrum ([`Convolver::real_spectrum`], `[kx][ky]`) that
/// multiplies a convolver's own: as computed, or, for a convolver with `f32`
/// transforms, each value rounded to `f32` once when it was stored. That is
/// the rounding the multiplication gives an `f64` value on such a convolver,
/// so both give the same bits there, at half the bytes held and read
/// (issue #157).
#[derive(Clone, Copy, Debug)]
pub(crate) enum Factor<'a> {
    Double(&'a [f64]),
    Single(&'a [f32]),
}

impl Factor<'_> {
    fn len(&self) -> usize {
        match self {
            Factor::Double(f) => f.len(),
            Factor::Single(f) => f.len(),
        }
    }
}

/// How a convolution's result `r` joins its output image
/// ([`Convolver::apply_combine_with`]).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Combine {
    /// `out = r`.
    Set,
    /// `out += r`.
    Add,
    /// `out −= r`.
    Sub,
}

/// The convolver with `f64` transforms: the default, and the values every
/// result before `-multiscale-single` had.
#[allow(clippy::unnecessary_cast, dead_code)]
mod conv64 {
    use super::*;
    type R = f64;
    include!("gemclean/convolver_body.rs");

    #[test]
    fn restoration_matches_full_gaussian_grid() {
        for (n, a, b, c, bounded) in [
            (256, 0.068, -0.025, 0.044, true),
            (129, 0.25, 0.25, 0.5, true),
            (128, 0.5, 0.0, 0.5, true),
            (65, 0.5, -0.75, 0.5, false),
            (64, 0.01, 0.0, 0.01, false),
        ] {
            let beam = RestoringBeam::from_quadratic(a, b, c, 0);
            let reach = beam.kernel_reach(n);
            assert_eq!(reach < n, bounded);
            let grid = beam.kernel_double(n);
            for (i, v) in grid.iter().enumerate() {
                let (x, y) = (i / (2 * n), i % (2 * n));
                if x.abs_diff(n) > reach || y.abs_diff(n) > reach {
                    assert_eq!(v.to_bits(), 0, "n={n}, ({x},{y})");
                }
            }
            let full = Convolver::new(n, &grid).unwrap();
            let direct = beam.convolver(n);
            assert_eq!(direct.grid(), 2 * n);
            assert_eq!(direct.spectrum.len(), full.spectrum.len());
            for (x, y) in direct.spectrum.iter().zip(&full.spectrum) {
                assert_eq!(x.re.to_bits(), y.re.to_bits());
                assert_eq!(x.im.to_bits(), y.im.to_bits());
            }
            let mut model = vec![0.0; n * n];
            model[0] = 0.125;
            model[n + n / 2] = -0.7;
            model[n * n - 1] = 0.42;
            let residual: Vec<f64> = (0..n * n).map(|i| (i % 23) as f64 * 1e-6).collect();
            let smooth = full.apply(&model);
            let got = direct.apply(&model);
            let restored = restore(n, &model, &residual, &beam);
            for i in 0..n * n {
                assert_eq!(got[i].to_bits(), smooth[i].to_bits());
                assert_eq!(restored[i].to_bits(), (smooth[i] + residual[i]).to_bits());
            }
        }
    }
}

/// The same code with `f32` transforms around `f64` images
/// (`-multiscale-single`; research/speed-research-2.md, N3).
#[allow(dead_code)]
mod conv32 {
    use super::*;
    type R = f32;
    include!("gemclean/convolver_body.rs");
}

// `repr(C)` of two `f32`.
unsafe impl scratch::Plain for Complex<f32> {}

/// The reusable work space of a [`Convolver`], for either precision. One can
/// serve several convolvers used one after another
/// ([`Convolver::apply_into_with`]).
#[derive(Default)]
pub(crate) struct ConvolverBuffers {
    double: conv64::ConvolverBuffers,
    single: conv32::ConvolverBuffers,
}

enum Precise {
    Double(conv64::Convolver),
    Single(conv32::Convolver),
}

/// Linear convolution of an `n × n` image with a kernel by one real FFT pair
/// (the body and its notes: `gemclean/convolver_body.rs`). The transforms are
/// `f64` unless the convolver was made with `single` set
/// ([`Convolver::with_band_in`], [`Convolver::compact_in`]): then they are
/// `f32`, the images stay `f64`, and a result differs from the `f64` one by
/// about 2e-7 of its peak.
pub struct Convolver(Precise);

macro_rules! either {
    ($self:expr, $c:ident => $e:expr) => {
        match &$self.0 {
            Precise::Double($c) => $e,
            Precise::Single($c) => $e,
        }
    };
}

impl Convolver {
    /// `kernel` is `2n × 2n`, centred on `(n, n)`.
    pub fn new(n: usize, kernel: &[f64]) -> Result<Convolver, String> {
        Convolver::with_band(n, kernel, n + 1)
    }

    /// [`Convolver::new`] with only the lowest `columns` of the `n + 1` columns
    /// of the half spectrum.
    pub fn with_band(n: usize, kernel: &[f64], columns: usize) -> Result<Convolver, String> {
        Convolver::with_band_in(n, kernel, columns, false)
    }

    /// [`Convolver::with_band`], with `f32` transforms when `single`.
    pub fn with_band_in(
        n: usize,
        kernel: &[f64],
        columns: usize,
        single: bool,
    ) -> Result<Convolver, String> {
        Ok(Convolver(if single {
            Precise::Single(conv32::Convolver::with_band(n, kernel, columns)?)
        } else {
            Precise::Double(conv64::Convolver::with_band(n, kernel, columns)?)
        }))
    }

    /// The linear convolution with a `side × side` kernel on its compact grid.
    pub fn compact(n: usize, side: usize, values: &[f64]) -> Result<Convolver, String> {
        Convolver::compact_in(n, side, values, false)
    }

    /// [`Convolver::compact`], with `f32` transforms when `single`.
    pub fn compact_in(
        n: usize,
        side: usize,
        values: &[f64],
        single: bool,
    ) -> Result<Convolver, String> {
        Ok(Convolver(if single {
            Precise::Single(conv32::Convolver::compact(n, side, values)?)
        } else {
            Precise::Double(conv64::Convolver::compact(n, side, values)?)
        }))
    }

    /// The grid side of [`Convolver::compact`].
    pub fn compact_side(n: usize, side: usize) -> usize {
        conv64::Convolver::compact_side(n, side)
    }

    /// `-minor-psf n` (issue #158): the `n × n` window of the `2n` PSF,
    /// circular on [`Convolver::window_side`]'s grid, with `f32` transforms
    /// when `single`.
    pub fn circular_window_in(n: usize, psf2n: &[f64], single: bool) -> Result<Convolver, String> {
        Ok(Convolver(if single {
            Precise::Single(conv32::Convolver::circular_window(n, psf2n)?)
        } else {
            Precise::Double(conv64::Convolver::circular_window(n, psf2n)?)
        }))
    }

    /// The grid side of [`Convolver::circular_window_in`].
    pub fn window_side(n: usize) -> usize {
        conv64::Convolver::window_side(n)
    }

    /// True with `f32` transforms.
    pub fn is_single(&self) -> bool {
        matches!(self.0, Precise::Single(_))
    }

    /// The grid side this convolver transforms on.
    pub fn grid(&self) -> usize {
        either!(self, c => c.grid())
    }

    /// Half-spectrum columns kept and their number without the band limit.
    pub fn columns(&self) -> (usize, usize) {
        either!(self, c => c.columns())
    }

    /// Move the spectrum to `file`; each convolution then reads it a column
    /// at a time, with the bits it was written with.
    pub fn park_spectrum(&mut self, file: &Arc<scratch::TempFile>) -> Result<(), String> {
        match &mut self.0 {
            Precise::Double(c) => c.park_spectrum(file),
            Precise::Single(c) => c.park_spectrum(file),
        }
    }

    /// Bytes of the spectrum in a temporary file.
    pub fn parked_bytes(&self) -> usize {
        either!(self, c => c.parked_bytes())
    }

    /// Bytes of the spectrum held, and of this convolver's own work space.
    pub(crate) fn held_bytes(&self) -> (usize, usize) {
        either!(self, c => c.held_bytes())
    }

    /// The rms over the `2n` grid of the part of the kernel left out.
    pub fn dropped_rms(&self) -> f64 {
        either!(self, c => c.dropped_rms())
    }

    pub fn side(&self) -> usize {
        either!(self, c => c.side())
    }

    /// The kernel convolved with `input` (`n × n`), on the `n × n` image.
    pub fn apply(&self, input: &[f64]) -> Vec<f64> {
        either!(self, c => c.apply(input))
    }

    /// [`Convolver::apply`] into `out`.
    pub fn apply_into(&self, input: &[f64], out: &mut [f64]) {
        either!(self, c => c.apply_into(input, out))
    }

    /// [`Convolver::apply_into`] with the caller's work space: the same values.
    pub(crate) fn apply_into_with(
        &self,
        input: &[f64],
        out: &mut [f64],
        buffers: &mut ConvolverBuffers,
    ) {
        match &self.0 {
            Precise::Double(c) => c.apply_into_with(input, out, &mut buffers.double),
            Precise::Single(c) => c.apply_into_with(input, out, &mut buffers.single),
        }
    }

    /// [`Convolver::apply_into_with`] for the output rows `y` with
    /// `needed[y]` only: a pair of rows neither of which is needed keeps what
    /// `out` held, and every other row has the full convolution's bits.
    #[cfg(test)]
    pub(crate) fn apply_rows_into_with(
        &self,
        input: &[f64],
        out: &mut [f64],
        buffers: &mut ConvolverBuffers,
        needed: &[bool],
    ) {
        match &self.0 {
            Precise::Double(c) => c.apply_rows_into_with(input, out, &mut buffers.double, needed),
            Precise::Single(c) => c.apply_rows_into_with(input, out, &mut buffers.single, needed),
        }
    }

    /// [`Convolver::apply_into`] with the kernel's spectrum times the real
    /// `factor` ([`Convolver::real_spectrum`]): both kernels in one FFT pair
    /// (research/p10-fourier-minor.md).
    pub fn apply_scaled_into(&self, input: &[f64], factor: &[f64], out: &mut [f64]) {
        either!(self, c => c.apply_scaled_into(input, factor, out))
    }

    /// The real part of the half spectrum, `[kx][ky]`, all `n + 1` columns,
    /// of a `side × side` kernel on the `2n` grid, and the largest magnitude
    /// of the imaginary part left out. Always from `f64` transforms.
    pub fn real_spectrum(n: usize, side: usize, values: &[f64]) -> Result<(Vec<f64>, f64), String> {
        conv64::Convolver::real_spectrum(n, side, values)
    }

    /// [`Convolver::real_spectrum`] on an `m × m` grid, all `m/2 + 1` columns.
    pub fn real_spectrum_on(
        n: usize,
        m: usize,
        side: usize,
        values: &[f64],
    ) -> Result<(Vec<f64>, f64), String> {
        conv64::Convolver::real_spectrum_on(n, m, side, values)
    }

    /// A convolution combined into `out` by `mode`
    /// (research/conv-channel-parallel.md).
    pub(crate) fn apply_combine_with(
        &self,
        input: &[f64],
        out: &mut [f64],
        buffers: &mut ConvolverBuffers,
        factor: Option<Factor<'_>>,
        mode: Combine,
    ) {
        match &self.0 {
            Precise::Double(c) => {
                assert!(
                    !matches!(factor, Some(Factor::Single(_))),
                    "an f32 factor needs f32 transforms"
                );
                c.apply_combine_with(input, out, &mut buffers.double, factor, mode)
            }
            Precise::Single(c) => {
                c.apply_combine_with(input, out, &mut buffers.single, factor, mode)
            }
        }
    }

    /// A convolution in place, in the caller's work space.
    pub(crate) fn apply_in_place_with(
        &self,
        buf: &mut [f64],
        buffers: &mut ConvolverBuffers,
        factor: Option<&[f64]>,
    ) {
        match &self.0 {
            Precise::Double(c) => c.apply_in_place_with(buf, &mut buffers.double, factor),
            Precise::Single(c) => c.apply_in_place_with(buf, &mut buffers.single, factor),
        }
    }

    /// The forward half of a convolution: the half spectrum of `input` on
    /// this grid (research/p10-fourier-minor.md). `f64` transforms only.
    pub fn spectrum_of(&self, input: &[f64]) -> Vec<C64> {
        match &self.0 {
            Precise::Double(c) => c.spectrum_of(input),
            Precise::Single(_) => panic!("spectrum_of: f64 transforms only"),
        }
    }

    /// The inverse half ([`Convolver::spectrum_of`]) times the real `factor`.
    /// `f64` transforms only.
    pub fn inverse_scaled(&self, spec: &[C64], factor: &[f64], out: &mut [f64]) {
        match &self.0 {
            Precise::Double(c) => c.inverse_scaled(spec, factor, out),
            Precise::Single(_) => panic!("inverse_scaled: f64 transforms only"),
        }
    }
}

/// The smallest `m >= at` with no prime factor above 7 (a fast FFT size).
fn smooth_at_least(at: usize) -> usize {
    let mut m = at.max(1);
    loop {
        let mut r = m;
        for p in [2, 3, 5, 7] {
            while r.is_multiple_of(p) {
                r /= p;
            }
        }
        if r == 1 {
            return m;
        }
        m += 1;
    }
}

/// The first implementation of [`Convolver`] on complex transforms of the
/// whole grid: the reference in tests and in the optimisation benchmark.
pub struct ReferenceConvolver {
    n: usize,
    /// The kernel spectrum, transposed (`[kx][ky]`).
    spectrum: Vec<C64>,
    forward: Arc<dyn Fft<f64>>,
    inverse: Arc<dyn Fft<f64>>,
}

/// `out[i][j] = src[j][i]` for `i < rows`, `j < m`; `src` is `m × m`.
fn transpose(src: &[C64], m: usize, rows: usize) -> Vec<C64> {
    const BLOCK: usize = 16;
    let mut out = vec![ZERO; rows * m];
    out.par_chunks_mut(BLOCK * m)
        .enumerate()
        .for_each(|(block, chunk)| {
            let i0 = block * BLOCK;
            let h = chunk.len() / m;
            for j in 0..m {
                let s = &src[j * m + i0..j * m + i0 + h];
                for (di, v) in s.iter().enumerate() {
                    chunk[di * m + j] = *v;
                }
            }
        });
    out
}

fn rows_fft(data: &mut [C64], m: usize, rows: usize, fft: &Arc<dyn Fft<f64>>) {
    let scratch = fft.get_inplace_scratch_len();
    data.par_chunks_mut(m).take(rows).for_each_init(
        || vec![ZERO; scratch],
        |s, row| fft.process_with_scratch(row, s),
    );
}

impl ReferenceConvolver {
    /// `kernel` is `2n × 2n`, centred on `(n, n)`.
    pub fn new(n: usize, kernel: &[f64]) -> Result<ReferenceConvolver, String> {
        let m = 2 * n;
        if n == 0 || kernel.len() != m * m {
            return Err("the kernel must be 2n × 2n".into());
        }
        let mut planner = FftPlanner::new();
        let forward = planner.plan_fft_forward(m);
        let inverse = planner.plan_fft_inverse(m);
        // Shift the centre to index 0: a[r][c] = kernel[(r + n) % m][(c + n) % m].
        let mut a = vec![ZERO; m * m];
        a.par_chunks_mut(m).enumerate().for_each(|(r, row)| {
            let src = ((r + n) % m) * m;
            for (c, v) in row.iter_mut().enumerate() {
                *v = Complex::new(kernel[src + (c + n) % m], 0.0);
            }
        });
        rows_fft(&mut a, m, m, &forward);
        let mut t = transpose(&a, m, m);
        drop(a);
        rows_fft(&mut t, m, m, &forward);
        Ok(ReferenceConvolver {
            n,
            spectrum: t,
            forward,
            inverse,
        })
    }

    /// The kernel convolved with `input` (`n × n`), on the `n × n` image.
    pub fn apply(&self, input: &[f64]) -> Vec<f64> {
        let n = self.n;
        let m = 2 * n;
        assert_eq!(input.len(), n * n, "input must be n × n");
        let scratch = self
            .forward
            .get_inplace_scratch_len()
            .max(self.inverse.get_inplace_scratch_len());
        let mut a = vec![ZERO; m * m];
        // Rows n..2n of the padded input are zero and stay zero.
        a.par_chunks_mut(m).take(n).enumerate().for_each_init(
            || vec![ZERO; scratch],
            |s, (y, row)| {
                for (x, v) in row.iter_mut().take(n).enumerate() {
                    *v = Complex::new(input[y * n + x], 0.0);
                }
                self.forward.process_with_scratch(row, s);
            },
        );
        let mut t = transpose(&a, m, m);
        drop(a);
        let scale = 1.0 / (m * m) as f64;
        t.par_chunks_mut(m)
            .zip(self.spectrum.par_chunks(m))
            .for_each_init(
                || vec![ZERO; scratch],
                |s, (row, spec)| {
                    self.forward.process_with_scratch(row, s);
                    for (v, k) in row.iter_mut().zip(spec) {
                        *v *= k * scale;
                    }
                    self.inverse.process_with_scratch(row, s);
                },
            );
        // Only the first n rows of the result are needed.
        let mut b = transpose(&t, m, n);
        drop(t);
        let mut out = vec![0.0; n * n];
        b.par_chunks_mut(m)
            .zip(out.par_chunks_mut(n))
            .for_each_init(
                || vec![ZERO; scratch],
                |s, (row, o)| {
                    self.inverse.process_with_scratch(row, s);
                    for (x, v) in o.iter_mut().enumerate() {
                        *v = row[x].re;
                    }
                },
            );
        out
    }
}

// ---------------------------------------------------------------------------
// The beam.

/// The exact image-domain beam of gemclean: the patch `±P` subtracted every
/// step, the exterior (the beam outside the patch) for the exact
/// corrections, and the FFT of the whole beam for resyncs.
pub struct Beam {
    pub n: usize,
    /// `b(0)`.
    pub peak: f64,
    /// The patch half-width `P` (at most `n − 1`).
    pub patch: usize,
    patch_values: Vec<f64>,
    /// `ring[d]`: the largest `|b|` in the patch at `∞`-norm distance `≥ d`.
    ring: Vec<f64>,
    /// `(2n − 1)²` values, `[dy + n − 1][dx + n − 1]`, zero inside the patch;
    /// empty in a beam made only to convolve ([`Beam::convolving`]). Held as
    /// `f32` when the PSF's values are (the single-precision gridder's are):
    /// they widen to the same `f64` (research/iquv-mem2.md).
    exterior: narrow::Image,
    /// `max |b(Δ)| / b(0)` outside the patch (Theorem 6's `f`).
    pub f: f64,
    convolver: Convolver,
}

impl Beam {
    /// From a PSF image on the `2n × 2n` grid centred on `(n, n)` (row-major,
    /// rows the slow offset `dy`; [`crate::clean_certified::WgridMeasurement::psf_image`]
    /// with side `2n`).
    pub fn from_double(n: usize, psf2n: &[f64], patch: usize) -> Result<Beam, String> {
        Beam::from_double_band(n, psf2n, patch, n + 1)
    }

    /// [`Beam::from_double`] whose resyncs use only the lowest `columns` of
    /// the spectrum ([`Convolver::with_band`]). The steps keep the whole beam.
    pub fn from_double_band(
        n: usize,
        psf2n: &[f64],
        patch: usize,
        columns: usize,
    ) -> Result<Beam, String> {
        Beam::build(n, psf2n, patch, columns, true, false, false)
    }

    /// [`Beam::from_double_band`] without the exterior, four `n × n` images:
    /// the multiscale loop only convolves with the beam
    /// (research/multiscale-memlimit.md). Not for the Högbom loops or
    /// [`Beam::at`] outside the patch; everything else is the same.
    pub fn convolving(
        n: usize,
        psf2n: &[f64],
        patch: usize,
        columns: usize,
    ) -> Result<Beam, String> {
        Beam::build(n, psf2n, patch, columns, false, false, false)
    }

    /// [`Beam::convolving`] whose convolutions use `f32` transforms when
    /// `single` (`-multiscale-single`; [`Convolver::with_band_in`]).
    pub fn convolving_in(
        n: usize,
        psf2n: &[f64],
        patch: usize,
        columns: usize,
        single: bool,
    ) -> Result<Beam, String> {
        Beam::build(n, psf2n, patch, columns, false, single, false)
    }

    /// [`Beam::convolving_in`] whose convolutions use radler's image-size
    /// window of the PSF, circularly (`-minor-psf n`, issue #158,
    /// [`Convolver::circular_window_in`]): for the multiscale resync only.
    pub fn convolving_window_in(
        n: usize,
        psf2n: &[f64],
        patch: usize,
        single: bool,
    ) -> Result<Beam, String> {
        Beam::build(n, psf2n, patch, n + 1, false, single, true)
    }

    /// The grid side the beam's convolutions transform on: `2n`, or that of
    /// [`Beam::convolving_window_in`].
    pub fn grid(&self) -> usize {
        self.convolver.grid()
    }

    fn build(
        n: usize,
        psf2n: &[f64],
        patch: usize,
        columns: usize,
        keep_exterior: bool,
        single: bool,
        window: bool,
    ) -> Result<Beam, String> {
        let m = 2 * n;
        if n < 2 || psf2n.len() != m * m {
            return Err("the PSF must be 2n × 2n with n ≥ 2".into());
        }
        let patch = patch.min(n - 1);
        let at = |dx: isize, dy: isize| {
            psf2n[(n as isize + dy) as usize * m + (n as isize + dx) as usize]
        };
        let peak = at(0, 0);
        if !(peak > 0.0 && peak.is_finite()) {
            return Err(format!("the PSF peak must be positive, not {peak}"));
        }
        let w = 2 * n - 1;
        let off = (n - 1) as isize;
        let h = patch as isize;
        let exterior = narrow::Image::from_fn(
            if keep_exterior { w * w } else { 0 },
            keep_exterior && narrow::all_fit_f32(psf2n),
            |i| {
                let (dy, dx) = ((i / w) as isize - off, (i % w) as isize - off);
                if dx.abs() > h || dy.abs() > h {
                    at(dx, dy)
                } else {
                    0.0
                }
            },
        );
        let pw = 2 * patch + 1;
        let mut patch_values = vec![0.0; pw * pw];
        for dy in -h..=h {
            for dx in -h..=h {
                patch_values[(dy + h) as usize * pw + (dx + h) as usize] = at(dx, dy);
            }
        }
        // ring[d] = max |b| over offsets in the patch at ∞-norm distance ≥ d.
        let mut ring = vec![0.0_f64; patch + 1];
        for dy in -h..=h {
            for dx in -h..=h {
                let d = dx.abs().max(dy.abs()) as usize;
                ring[d] = ring[d].max(at(dx, dy).abs());
            }
        }
        for d in (0..patch).rev() {
            ring[d] = ring[d].max(ring[d + 1]);
        }
        // The largest |b| outside the patch (a maximum: the same in any order).
        let outside = (-off..=off)
            .into_par_iter()
            .map(|dy| {
                (-off..=off)
                    .filter(|dx| dx.abs() > h || dy.abs() > h)
                    .fold(0.0_f64, |a, dx| a.max(at(dx, dy).abs()))
            })
            .reduce(|| 0.0, f64::max);
        let f = outside / peak;
        // radler's window (`-minor-psf n`) keeps all its columns.
        let convolver = if window {
            Convolver::circular_window_in(n, psf2n, single)?
        } else {
            Convolver::with_band_in(n, psf2n, columns, single)?
        };
        Ok(Beam {
            n,
            peak,
            patch,
            patch_values,
            ring,
            exterior,
            f,
            convolver,
        })
    }

    /// Spectrum columns the resyncs transform, and their number without the band limit.
    pub fn columns(&self) -> (usize, usize) {
        self.convolver.columns()
    }

    /// Keep the spectrum in `file` from here on ([`Convolver::park_spectrum`]).
    pub fn park_spectrum(&mut self, file: &Arc<scratch::TempFile>) -> Result<(), String> {
        self.convolver.park_spectrum(file)
    }

    /// Move the exterior to `file`, as its bytes, until [`Beam::unpark_exterior`]
    /// (`-reorder`: the later entries' PSFs are gridded without the earlier
    /// beams' exteriors in memory; research/iquv-memory.md). Nothing reads the
    /// exterior in between: only the steps gather from it.
    pub fn park_exterior(&mut self, file: &Arc<scratch::TempFile>) -> Result<(), String> {
        self.exterior = std::mem::take(&mut self.exterior).filed(file)?;
        Ok(())
    }

    /// The exterior back in memory, with the bits it was parked with; a
    /// beam whose exterior was not parked is unchanged.
    pub fn unpark_exterior(&mut self) -> Result<(), String> {
        self.exterior = std::mem::take(&mut self.exterior).resident()?;
        Ok(())
    }

    /// Bytes held, by buffer (for the memory report).
    pub fn memory(&self) -> Vec<(&'static str, usize)> {
        use memory::bytes_of;
        let (spectrum, work) = self.convolver.held_bytes();
        vec![
            ("beam: exterior", self.exterior.bytes()),
            (
                "beam: patch and rings",
                bytes_of(&self.patch_values) + bytes_of(&self.ring),
            ),
            ("beam: spectrum", spectrum),
            (
                "beam: spectrum in the temporary file (not held)",
                self.convolver.parked_bytes(),
            ),
            ("beam: row spectra (resync work space)", work),
        ]
    }

    /// The rms of the part of the beam the resyncs leave out.
    pub fn dropped_rms(&self) -> f64 {
        self.convolver.dropped_rms()
    }

    /// The whole beam `b(dx, dy)`, `|dx|, |dy| ≤ n − 1`.
    pub fn at(&self, dx: isize, dy: isize) -> f64 {
        let h = self.patch as isize;
        if dx.abs() <= h && dy.abs() <= h {
            let pw = 2 * self.patch + 1;
            self.patch_values[(dy + h) as usize * pw + (dx + h) as usize]
        } else {
            let w = 2 * self.n - 1;
            let off = (self.n - 1) as isize;
            self.exterior
                .get((dy + off) as usize * w + (dx + off) as usize)
        }
    }

    /// `B x` for an `n × n` image (one FFT pair on the `2n` grid).
    pub fn convolve(&self, x: &[f64]) -> Vec<f64> {
        self.convolver.apply(x)
    }

    /// `B (S x)` for an `n × n` image `x` and a shape `S` given by its real
    /// `2n` half spectrum ([`Convolver::real_spectrum`]), in one FFT pair on
    /// the `2n` grid (research/p10-fourier-minor.md): `convolve` of the
    /// shape's linear convolution with `x`, up to rounding, when that lies
    /// inside the image.
    pub fn convolve_shaped_into(&self, x: &[f64], shape: &[f64], out: &mut [f64]) {
        self.convolver.apply_scaled_into(x, shape, out)
    }

    /// [`Beam::convolve`] into `out`.
    pub fn convolve_into(&self, x: &[f64], out: &mut [f64]) {
        self.convolver.apply_into(x, out)
    }

    /// `B buf` (with `shape`, `B (S buf)`, as [`Beam::convolve_shaped_into`])
    /// in place, in the caller's work space: the same values as
    /// [`Beam::convolve_into`], without this beam's lock, so channels that
    /// share a beam may convolve at once (research/conv-channel-parallel.md).
    pub(crate) fn convolve_in_place_with(
        &self,
        buf: &mut [f64],
        shape: Option<&[f64]>,
        buffers: &mut ConvolverBuffers,
    ) {
        self.convolver.apply_in_place_with(buf, buffers, shape)
    }

    /// True when the beam's convolutions use `f32` transforms.
    pub(crate) fn is_single(&self) -> bool {
        self.convolver.is_single()
    }

    /// `B x` (with `shape`, `B (S x)`) combined into `out` by `mode`, in the
    /// caller's work space ([`Convolver::apply_combine_with`]).
    pub(crate) fn convolve_combine_with(
        &self,
        x: &[f64],
        shape: Option<Factor<'_>>,
        out: &mut [f64],
        mode: Combine,
        buffers: &mut ConvolverBuffers,
    ) {
        self.convolver
            .apply_combine_with(x, out, buffers, shape, mode)
    }

    /// The gather key of pixel `q`: the exterior index of `b(x_p − x_q)` is
    /// `base(p) − key(q)`.
    fn key(&self, q: usize) -> i64 {
        let w = (2 * self.n - 1) as i64;
        (q % self.n) as i64 + w * (q / self.n) as i64
    }

    fn base(&self, p: usize) -> i64 {
        let w = (2 * self.n - 1) as i64;
        let off = (self.n - 1) as i64;
        (p % self.n) as i64 + off + w * ((p / self.n) as i64 + off)
    }
}

// ---------------------------------------------------------------------------
// The working map with cached tile maxima.

/// The working residual and, per tile, the first argmax of `|r̃|` or an upper
/// bound on it. With `lazy` a step only raises the bounds of the tiles its
/// patch touched, by `|c|` times the largest beam value that can reach them,
/// and a tile is rescanned only when its bound wins the argmax. The result is
/// the argmax of the eager rescan (the bound is rigorous, ties included), so
/// the picks do not change.
struct Working {
    n: usize,
    r: Vec<f64>,
    tile: usize,
    tiles: usize,
    /// Upper bound on `max |r̃|` per tile; exact where not `stale`.
    upper: Vec<f64>,
    /// The first pixel attaining the maximum, where not `stale`.
    pixel: Vec<usize>,
    stale: Vec<bool>,
    lazy: bool,
    level: Level,
    work: Work,
    /// The clean mask (task G4): the argmax only sees these pixels; a tile
    /// without any holds the bound 0 and the pixel `usize::MAX`.
    mask: Option<Vec<bool>>,
}

/// Deterministic work counts of a run (they do not depend on the host).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Work {
    /// Working-map pixels updated by patch subtractions.
    pub pixels_subtracted: u64,
    /// Working-map pixels read by tile rescans.
    pub pixels_rescanned: u64,
    /// Tile rescans (excluding full refreshes).
    pub tile_rescans: u64,
    /// Full scans of the working map.
    pub full_scans: u64,
}

impl Work {
    fn add(&mut self, o: &Work) {
        self.pixels_subtracted += o.pixels_subtracted;
        self.pixels_rescanned += o.pixels_rescanned;
        self.tile_rescans += o.tile_rescans;
        self.full_scans += o.full_scans;
    }
}

impl Working {
    fn new(r: Vec<f64>, n: usize, level: Level, tile: usize, lazy: bool) -> Working {
        let tile = tile.max(1);
        let tiles = n.div_ceil(tile);
        let mut w = Working {
            n,
            r,
            tile,
            tiles,
            upper: vec![0.0; tiles * tiles],
            pixel: vec![0; tiles * tiles],
            stale: vec![false; tiles * tiles],
            lazy,
            level,
            work: Work::default(),
            mask: None,
        };
        w.refresh_all();
        w
    }

    /// Restrict the argmax to `mask` (`None`: every pixel) and rescan.
    fn set_mask(&mut self, mask: Option<&[bool]>) {
        self.mask = mask.map(|m| m.to_vec());
        self.refresh_all();
    }

    /// `tile_best` inside the mask.
    fn tile_best_masked(
        r: &[f64],
        n: usize,
        tile: usize,
        tiles: usize,
        t: usize,
        mask: &[bool],
    ) -> (f64, usize) {
        let (ty, tx) = (t / tiles, t % tiles);
        let (y0, y1) = (ty * tile, ((ty + 1) * tile).min(n));
        let (x0, x1) = (tx * tile, ((tx + 1) * tile).min(n));
        let (mut best, mut pixel) = (0.0, usize::MAX);
        for y in y0..y1 {
            for k in y * n + x0..y * n + x1 {
                if mask[k] && (pixel == usize::MAX || r[k].abs() > best) {
                    best = r[k].abs();
                    pixel = k;
                }
            }
        }
        (best, pixel)
    }

    fn tile_best(
        r: &[f64],
        n: usize,
        tile: usize,
        tiles: usize,
        t: usize,
        level: Level,
    ) -> (f64, usize) {
        let (ty, tx) = (t / tiles, t % tiles);
        let (y0, y1) = (ty * tile, ((ty + 1) * tile).min(n));
        let (x0, x1) = (tx * tile, ((tx + 1) * tile).min(n));
        let (mut best, mut row) = (-1.0, y0);
        for y in y0..y1 {
            let v = kernels::max_abs_value(level, &r[y * n + x0..y * n + x1]);
            // Rows ascend, so a later equal value has a larger index.
            if v > best {
                best = v;
                row = y;
            }
        }
        // Locate the value once, in the first row that holds it.
        let segment = &r[row * n + x0..row * n + x1];
        let i = segment.iter().position(|v| v.abs() == best).unwrap_or(0);
        (best, row * n + x0 + i)
    }

    fn refresh_all(&mut self) {
        let (r, n, tile, tiles, level) = (&self.r, self.n, self.tile, self.tiles, self.level);
        let mask = self.mask.as_deref();
        self.upper
            .par_iter_mut()
            .zip(self.pixel.par_iter_mut())
            .enumerate()
            .for_each(|(t, (u, p))| {
                (*u, *p) = match mask {
                    None => Self::tile_best(r, n, tile, tiles, t, level),
                    Some(m) => Self::tile_best_masked(r, n, tile, tiles, t, m),
                };
            });
        self.stale.fill(false);
        self.work.full_scans += 1;
    }

    fn rescan(&mut self, t: usize) {
        (self.upper[t], self.pixel[t]) = match self.mask.as_deref() {
            None => Self::tile_best(&self.r, self.n, self.tile, self.tiles, t, self.level),
            Some(m) => Self::tile_best_masked(&self.r, self.n, self.tile, self.tiles, t, m),
        };
        self.stale[t] = false;
        self.work.tile_rescans += 1;
        self.work.pixels_rescanned += (self.tile * self.tile) as u64;
    }

    /// The first pixel of the largest `|r̃|` and its value.
    fn argmax(&mut self) -> (usize, f64) {
        loop {
            let top = kernels::max_abs_value(self.level, &self.upper);
            // Among the tiles at the top: any stale one first, then the
            // lowest pixel, as a raster scan would find it.
            let mut stale = None;
            let mut first = usize::MAX;
            for (t, &u) in self.upper.iter().enumerate() {
                if u == top {
                    if self.stale[t] {
                        stale = Some(t);
                        break;
                    }
                    first = first.min(self.pixel[t]);
                }
            }
            match stale {
                Some(t) => self.rescan(t),
                // An empty mask: no pixel, value zero.
                None if first == usize::MAX => return (first, 0.0),
                None => return (first, self.r[first]),
            }
        }
    }

    /// `r̃ −= c b(· − x_p)` within the patch.
    fn subtract_patch(&mut self, beam: &Beam, p: usize, c: f64) {
        let n = self.n;
        let h = beam.patch;
        let (px, py) = (p % n, p / n);
        let (y0, y1) = (py.saturating_sub(h), (py + h).min(n - 1));
        let (x0, x1) = (px.saturating_sub(h), (px + h).min(n - 1));
        let pw = 2 * h + 1;
        let len = x1 - x0 + 1;
        for y in y0..=y1 {
            let b0 = (y + h - py) * pw + (x0 + h - px);
            kernels::sub_scaled(
                self.level,
                &mut self.r[y * n + x0..y * n + x0 + len],
                &beam.patch_values[b0..b0 + len],
                c,
            );
        }
        self.work.pixels_subtracted += ((y1 - y0 + 1) * len) as u64;
        self.touch_tiles(beam, p, c);
    }

    /// [`Working::subtract_patch`] of every entry of one joined step, `r̃ −=
    /// Σ_k c_k b_k(· − x_p)` (issue #487): each pixel takes the entries'
    /// subtractions in entry order, as the `cs.len()` calls would, but the
    /// map is streamed once, by row bands over the threads when the patches
    /// hold at least `par_min` pixels. The tile bounds are then raised entry
    /// by entry in the same order, so the map, the bounds and the work
    /// counts are those of the calls, bit for bit. Eager tiles (a rescan
    /// after every entry) keep the calls.
    fn subtract_patches(&mut self, beams: &[&Beam], p: usize, cs: &[f64], par_min: usize) {
        if !self.lazy {
            for (beam, &c) in beams.iter().zip(cs) {
                self.subtract_patch(beam, p, c);
            }
            return;
        }
        let pixels = subtract_patch_rows(self.level, &mut self.r, self.n, beams, p, cs, par_min);
        self.work.pixels_subtracted += pixels;
        for (beam, &c) in beams.iter().zip(cs) {
            self.touch_tiles(beam, p, c);
        }
    }

    /// The tiles a step's patch reached: their bounds raised (lazy) or
    /// rescanned (eager).
    fn touch_tiles(&mut self, beam: &Beam, p: usize, c: f64) {
        let n = self.n;
        let h = beam.patch;
        let (px, py) = (p % n, p / n);
        let (y0, y1) = (py.saturating_sub(h), (py + h).min(n - 1));
        let (x0, x1) = (px.saturating_sub(h), (px + h).min(n - 1));
        let tile = self.tile;
        for ty in y0 / tile..=y1 / tile {
            for tx in x0 / tile..=x1 / tile {
                let t = ty * self.tiles + tx;
                if self.lazy {
                    // The nearest pixel of the tile to p, in the ∞-norm.
                    let dy = (ty * tile)
                        .saturating_sub(py)
                        .max(py.saturating_sub((ty + 1) * tile - 1));
                    let dx = (tx * tile)
                        .saturating_sub(px)
                        .max(px.saturating_sub((tx + 1) * tile - 1));
                    let reach = c.abs() * beam.ring[dx.max(dy)];
                    // Inflated past rounding, so the bound stays rigorous.
                    self.upper[t] = (self.upper[t] + reach) * (1.0 + 1e-15);
                    self.stale[t] = true;
                } else {
                    self.rescan(t);
                }
            }
        }
    }
}

/// Below this many patch pixels per step, the joined subtraction stays on
/// one thread (issue #487): the default ±64 patch is 16,641 pixels.
const PATCH_PAR_MIN: usize = 1 << 15;

/// `r −= Σ_k c_k b_k(· − x_p)` within each patch on an `n × n` map, every
/// pixel taking the entries' subtractions in entry order with
/// [`kernels::sub_scaled`]: the bits of one `sub_scaled` row pass per entry
/// in turn. The rows the patches cover are split into one band per thread
/// when they hold at least `par_min` pixels in all. Returns the pixels
/// subtracted (summed over the entries).
fn subtract_patch_rows(
    level: Level,
    r: &mut [f64],
    n: usize,
    beams: &[&Beam],
    p: usize,
    cs: &[f64],
    par_min: usize,
) -> u64 {
    // Per entry: (h, y0, y1, x0, len).
    let (px, py) = (p % n, p / n);
    let rects: Vec<(usize, usize, usize, usize, usize)> = beams
        .iter()
        .map(|b| {
            let h = b.patch;
            let (y0, y1) = (py.saturating_sub(h), (py + h).min(n - 1));
            let (x0, x1) = (px.saturating_sub(h), (px + h).min(n - 1));
            (h, y0, y1, x0, x1 - x0 + 1)
        })
        .collect();
    let Some(ylo) = rects.iter().map(|r| r.1).min() else {
        return 0;
    };
    let yhi = rects.iter().map(|r| r.2).max().unwrap_or(ylo);
    let pixels: usize = rects
        .iter()
        .map(|&(_, y0, y1, _, len)| (y1 - y0 + 1) * len)
        .sum();
    let rows = yhi - ylo + 1;
    let threads = rayon::current_num_threads().max(1);
    let band = if pixels >= par_min && threads > 1 {
        rows.div_ceil(threads)
    } else {
        rows
    };
    let one_band = |b: usize, chunk: &mut [f64]| {
        for (i, row) in chunk.chunks_mut(n).enumerate() {
            let y = ylo + b * band + i;
            for ((beam, &c), &(h, y0, y1, x0, len)) in beams.iter().zip(cs).zip(&rects) {
                if y < y0 || y > y1 {
                    continue;
                }
                let b0 = (y + h - py) * (2 * h + 1) + (x0 + h - px);
                kernels::sub_scaled(
                    level,
                    &mut row[x0..x0 + len],
                    &beam.patch_values[b0..b0 + len],
                    c,
                );
            }
        }
    };
    let region = &mut r[ylo * n..(yhi + 1) * n];
    if band == rows {
        one_band(0, region);
    } else {
        region
            .par_chunks_mut(band * n)
            .enumerate()
            .for_each(|(b, chunk)| one_band(b, chunk));
    }
    pixels as u64
}

/// The components since the working map was last exact, aggregated per
/// pixel, as gather keys and fluxes.
#[derive(Default)]
struct Since {
    index: HashMap<usize, usize>,
    keys: Vec<i64>,
    flux: Vec<f64>,
    /// `Σ |c|` per pixel, beside `flux` (an upper bound on its magnitude).
    abs_flux: Vec<f64>,
    /// `Σ |c_j|` over the steps (an upper bound on the aggregated sum).
    abs_sum: f64,
    steps: usize,
}

impl Since {
    fn add(&mut self, p: usize, key: i64, c: f64) {
        match self.index.get(&p) {
            Some(&j) => {
                self.flux[j] += c;
                self.abs_flux[j] += c.abs();
            }
            None => {
                self.index.insert(p, self.keys.len());
                self.keys.push(key);
                self.flux.push(c);
                self.abs_flux.push(c.abs());
            }
        }
        self.abs_sum += c.abs();
        self.steps += 1;
    }

    fn clear(&mut self) {
        self.index.clear();
        self.keys.clear();
        self.flux.clear();
        self.abs_flux.clear();
        self.abs_sum = 0.0;
        self.steps = 0;
    }
}

// ---------------------------------------------------------------------------
// The driver.

/// When a minor cycle hands back to the major cycle. Every rule takes the
/// first step of a cycle, and the threshold ends a cycle under all of them.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum CycleStop {
    /// WSClean's `-mgain`: end the cycle once the exact peak falls below
    /// `(1 − g)` times the cycle's first peak.
    PeakFraction(f64),
    /// End the cycle once a fraction `φ` of the reducible misfit has been
    /// predicted removed, with the forcing rule on `φ`. Not WSClean's `-mgain`.
    MisfitFraction,
    /// The measured ℓ∞ rule. A major cycle measures the largest difference
    /// between the image-domain prediction and the exact residual per unit of
    /// flux cleaned, `δ = ‖r − r̃‖_∞ / Σ|c|`. Later cycles end once the exact
    /// peak falls to `ρ δ Σ|c|`, where the prediction can no longer be told
    /// from the peak. The first cycle, before any measurement, uses
    /// `PeakFraction(g)`. A later cycle also ends at `floor` times its first
    /// peak: a batch that cleaned only the phase centre measures `δ` near
    /// zero, and without a floor the next cycle has no stop.
    MeasuredStale { rho: f64, g: f64, floor: f64 },
    /// The certified rule of `research/stop-rule-theorem.md`: end the cycle once
    /// `κ |r_p|` falls to the bound on the beam error at the pick, from a
    /// [`stale_bound::StopBound`]. Needs [`run_with_bound`].
    Certified { kappa: f64 },
    /// No hand-back: the minor cycle runs to the threshold.
    Threshold,
}

/// Settings of a gemclean run.
#[derive(Clone, Copy, Debug)]
pub struct Settings {
    /// The loop gain `γ` (`0 < γ < 2`).
    pub gain: f64,
    /// When a minor cycle hands back to the major cycle.
    pub cycle_stop: CycleStop,
    /// The initial fraction `φ` of [`CycleStop::MisfitFraction`].
    pub major_fraction: f64,
    /// Absolute threshold on the exact peak (Jy/beam).
    pub threshold: f64,
    /// Threshold in units of the residual's robust σ (`1.4826 MAD`),
    /// re-estimated every major cycle; the larger of the two applies.
    pub auto_threshold: Option<f64>,
    pub max_components: usize,
    pub max_major: usize,
    /// The forcing parameter `θ` (`0 ≤ θ < 1`): halve `φ` when the realised
    /// gap exceeds `(1 − θ)` of the predicted decrease, otherwise move `φ`
    /// towards one.
    pub theta: f64,
    /// Resync when `|r_p − r̃_p| > drift · |r̃_p|`.
    pub drift: f64,
    /// Resync when the weak-greedy certificate `τ_k` falls below this.
    pub tau_min: f64,
    /// Resync after this many components without one.
    pub resync_every: usize,
    /// Recompute every `r_p` by brute force (the full beam over the model
    /// change since the major cycle) and record the largest difference.
    pub audit: bool,
    /// The SIMD level (`None`: [`kernels::level`]).
    pub level: Option<Level>,
    /// Tile side of the argmax, pixels.
    pub tile: usize,
    /// Rescan a tile only when its upper bound wins the argmax. The picks are
    /// those of rescanning every touched tile.
    pub lazy_bounds: bool,
    /// The close-to-threshold stop `ε ≥ 0` (`research/gemclean-stop28.md`):
    /// the run also ends when the exact peak at the top of a major cycle is
    /// below `(1 + ε)` times the threshold. 0: off, the exact stop. Only the
    /// run's acceptance changes; the minor cycle still cleans to the threshold.
    pub stop_tolerance: f64,
    /// radler's sub-minor candidate set (`-fast-subminor`, issue #541): each
    /// Högbom minor loop picks only among the pixels whose |r| was at least
    /// its first threshold, `max(threshold, (1 − g)·|start peak|)`, when it
    /// started ([`subminor_set`]). Off: every pixel (WSClean's
    /// `-no-fast-subminor`).
    pub subminor_set: bool,
    /// `-radler-residual` (issue #541, research/dual-gap-541.md): the `dual`
    /// mode's continued loop starts from radler's approximate residual
    /// ([`radler_convolve`]) instead of the exact one, as WSClean 3.7 does.
    /// For comparisons; off by default.
    pub radler_residual: bool,
}

impl Default for Settings {
    fn default() -> Settings {
        Settings {
            gain: 0.1,
            cycle_stop: CycleStop::MeasuredStale {
                rho: 1.0,
                g: 0.95,
                floor: 0.01,
            },
            major_fraction: 0.8,
            threshold: 0.0,
            auto_threshold: None,
            max_components: 100_000,
            max_major: 20,
            theta: 0.5,
            drift: 0.1,
            tau_min: 0.5,
            resync_every: 2000,
            audit: false,
            level: None,
            tile: 64,
            lazy_bounds: true,
            stop_tolerance: 0.0,
            subminor_set: false,
            radler_residual: false,
        }
    }
}

/// radler's sub-minor candidate set (`SubMinorLoop::findPeakPositions`,
/// issue #541): the pixels of `base` (every pixel when `None`) whose `|r|`
/// is at least the loop's first threshold.
pub(crate) fn subminor_set(r: &[f64], base: Option<&[bool]>, level: f64) -> Vec<bool> {
    match base {
        None => r.par_iter().map(|v| v.abs() >= level).collect(),
        Some(m) => r
            .par_iter()
            .zip(m.par_iter())
            .map(|(v, &k)| k && v.abs() >= level)
            .collect(),
    }
}

/// radler's sub-minor loop (`SubMinorLoop::Run`, `-fast-subminor`, issue
/// #541): the residual of every map on the candidate set S, updated after
/// each component with the beam inside radler's PSF window (the image's
/// size, centred), so that every pick is the argmax of the (weighted)
/// residual over S, as radler's is. The lazy working map is kept beside it,
/// exact, for the resyncs and the end of the cycle.
pub(crate) struct SubMinor {
    n: usize,
    px: Vec<usize>,
    /// `r[k][slot]`: map `k` at `px[slot]`.
    r: Vec<Vec<f64>>,
}

impl SubMinor {
    /// S from `set` (row-major, radler's order), values from `maps`, which
    /// must be exact.
    pub(crate) fn new(set: &[bool], maps: &[&[f64]], n: usize) -> SubMinor {
        let px: Vec<usize> = (0..set.len()).filter(|&i| set[i]).collect();
        let r = maps
            .iter()
            .map(|m| px.iter().map(|&i| m[i]).collect())
            .collect();
        SubMinor { n, px, r }
    }

    /// The first pixel of largest `|Σ a_k r_k|` over S, that value, and the
    /// slot; `usize::MAX` when S is empty.
    pub(crate) fn argmax(&self, a: &[f64]) -> (usize, f64, usize) {
        let mut best: (usize, f64, usize) = (usize::MAX, 0.0, usize::MAX);
        for (slot, &p) in self.px.iter().enumerate() {
            let v: f64 = self.r.iter().zip(a).map(|(rk, w)| w * rk[slot]).sum();
            if best.0 == usize::MAX || v.abs() > best.1.abs() {
                best = (p, v, slot);
            }
        }
        best
    }

    /// Map `k` at `slot`.
    pub(crate) fn value(&self, k: usize, slot: usize) -> f64 {
        self.r[k][slot]
    }

    /// Subtract component `values[k]` at pixel `p` with `beams[k]` from
    /// every map on S.
    pub(crate) fn subtract(&mut self, p: usize, beams: &[&Beam], values: &[f64]) {
        let n = self.n;
        let (px_, py_) = ((p % n) as isize, (p / n) as isize);
        let pixels = &self.px;
        for ((rk, beam), &c) in self.r.iter_mut().zip(beams).zip(values) {
            if c == 0.0 {
                continue;
            }
            // radler's PSF is the image's size, centred at n/2: offsets in
            // [-n/2, n - n/2) only (the major cycle corrects the rest).
            let (lo, hi) = (-((n / 2) as isize), (n - n / 2) as isize);
            rk.par_iter_mut()
                .zip(pixels.par_iter())
                .for_each(|(v, &j)| {
                    let (jx, jy) = ((j % n) as isize, (j / n) as isize);
                    let (dx, dy) = (jx - px_, jy - py_);
                    if dx < lo || dx >= hi || dy < lo || dy >= hi {
                        return;
                    }
                    *v -= c * beam.at(dx, dy);
                });
        }
    }
}

/// radler's first threshold of a minor loop (`GenericClean::
/// ExecuteMajorIteration`): `max(threshold, (1 − g)·|start peak|)` under the
/// peak-fraction rule `g`, the threshold under `-minor-to-threshold`.
pub(crate) fn subminor_level(threshold: f64, rule: CycleStop, start_peak: f64) -> f64 {
    match rule {
        CycleStop::PeakFraction(g) => threshold.max((1.0 - g) * start_peak.abs()),
        _ => threshold,
    }
}

/// Why a minor cycle ended.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MinorStop {
    /// The exact image-domain peak is below the threshold.
    Threshold,
    /// The fraction `φ` of the reducible misfit was removed.
    MajorFraction,
    /// The peak fell to the peak fraction or the measured stale level.
    PeakRule,
    /// The component budget is spent.
    Budget,
    /// The multiscale peak crossed the divergence limit.
    Diverged,
}

/// Why the run ended.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StopReason {
    /// The loop's threshold rule ended the run (see also multiscale's end).
    Threshold,
    /// The component limit (`-niter`).
    Components,
    /// The major iteration limit (`-nmiter`).
    MajorCycles,
    /// The post-mask major cycles or final multiscale sub-minor loops ran out.
    CycleBudget,
    /// The multiscale minor loop detected divergence.
    Diverged,
}

/// Resyncs by cause.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Resyncs {
    pub drift: usize,
    pub tau: usize,
    pub every: usize,
    /// Before deciding that the exact peak is below the threshold.
    pub threshold: usize,
}

impl Resyncs {
    pub fn total(&self) -> usize {
        self.drift + self.tau + self.every + self.threshold
    }
}

/// Wall time by phase, in seconds.
#[derive(Clone, Copy, Debug, Default)]
pub struct Timings {
    /// The first residual (the dirty image).
    pub initial: f64,
    /// Minor-cycle work: argmax, patch subtraction, corrections.
    pub minor: f64,
    /// The exact corrections alone (part of `minor`).
    pub correction: f64,
    pub resync: f64,
    pub major: f64,
    pub total: f64,
}

/// One major cycle's record.
#[derive(Clone, Debug)]
pub struct Cycle {
    pub index: usize,
    pub components: usize,
    pub resyncs: Resyncs,
    pub stop: MinorStop,
    /// Exact peak at the start of the cycle and the threshold used.
    pub peak_start: f64,
    pub threshold: f64,
    /// The fraction `φ` in force.
    pub fraction: f64,
    pub q_before: f64,
    pub q_after: f64,
    /// From the model visibilities.
    pub dq_exact: f64,
    /// `−Σ γ(2−γ)/2 · r_p² / b(0)`, exact for the image-domain beam.
    pub dq_predicted: f64,
    pub gap: f64,
    /// `gap / q_before`.
    pub gap_relative: f64,
    /// The exact misfit rose over the cycle.
    pub ascending: bool,
    /// `Σ |c_j|` of the cycle.
    pub abs_flux: f64,
    /// `‖r_exact − r̃‖_∞` at the end of the cycle: what the image-domain model
    /// got wrong anywhere in the map.
    pub stale_linf: f64,
    /// The level at which the cycle's stale rule would stop, when it has one.
    pub stale_per_flux_used: f64,
    /// The certified rule's bound on `‖r_exact − r̃‖_∞` at the end of the cycle
    /// (zero under the other rules).
    pub bound_linf: f64,
    /// Pixels where the measured `|r_exact − r̃|` exceeded the bound there
    /// (certified rule only; a sampled bound is checked here at every pixel).
    pub bound_violations: usize,
    pub tau_min: f64,
    pub timings: Timings,
}

/// The outcome of [`run`].
#[derive(Clone, Debug)]
pub struct Outcome {
    /// The residual of the empty model.
    pub dirty: Vec<f64>,
    pub model: Vec<f64>,
    /// The exact residual of the final model (from the measurement).
    pub residual: Vec<f64>,
    pub q0: f64,
    pub q_final: f64,
    /// Pixel and exact `r_p` of every component.
    pub steps: Vec<CleanStep>,
    /// The weak-greedy certificate of every component.
    pub taus: Vec<f64>,
    pub cycles: Vec<Cycle>,
    pub stop: StopReason,
    /// The CLEAN target at the stop, distinct from the mask-building level.
    pub target_threshold: f64,
    pub f: f64,
    pub patch: usize,
    pub resyncs: Resyncs,
    pub timings: Timings,
    /// Gathered beam terms over all corrections.
    pub correction_terms: u64,
    pub work: Work,
    /// Largest `|r_p(lazy) − r_p(brute force)|` (audit only).
    pub audit_max_error: Option<f64>,
    pub level: Level,
}

impl Outcome {
    /// Whole-image absolute peak of the final measurement residual (integrated
    /// for joined runs). This can differ from the masked or scale-biased peak.
    pub fn residual_peak_abs(&self) -> f64 {
        self.residual.iter().fold(0.0_f64, |a, r| a.max(r.abs()))
    }

    /// `(min, 1 %, 10 %, median)` of the `τ_k`.
    pub fn tau_quantiles(&self) -> Option<(f64, f64, f64, f64)> {
        if self.taus.is_empty() {
            return None;
        }
        let mut t = self.taus.clone();
        t.sort_by(|a, b| a.total_cmp(b));
        let q = |f: f64| t[((t.len() - 1) as f64 * f).round() as usize];
        Some((t[0], q(0.01), q(0.1), q(0.5)))
    }
}

/// Minimal JSON helpers for the reports (hand-written, as the examples do).
pub mod json {
    pub fn num(x: f64) -> String {
        if x.is_finite() {
            format!("{x:e}")
        } else {
            "null".into()
        }
    }

    pub fn opt(x: Option<f64>) -> String {
        x.map_or("null".into(), num)
    }

    pub fn text(s: &str) -> String {
        let mut out = String::from("\"");
        for ch in s.chars() {
            match ch {
                '"' => out.push_str("\\\""),
                '\\' => out.push_str("\\\\"),
                c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
                c => out.push(c),
            }
        }
        out.push('"');
        out
    }

    pub fn obj(fields: &[(&str, String)]) -> String {
        let inner: Vec<String> = fields
            .iter()
            .map(|(k, v)| format!("{}: {v}", text(k)))
            .collect();
        format!("{{{}}}", inner.join(", "))
    }

    pub fn arr(items: &[String]) -> String {
        format!("[{}]", items.join(", "))
    }
}

fn timings_json(t: &Timings) -> String {
    use json::*;
    obj(&[
        ("initial_dirty", num(t.initial)),
        ("minor", num(t.minor)),
        ("correction", num(t.correction)),
        ("resync", num(t.resync)),
        ("major", num(t.major)),
        ("total", num(t.total)),
    ])
}

fn resyncs_json(r: &Resyncs) -> String {
    use json::*;
    obj(&[
        ("drift", r.drift.to_string()),
        ("tau", r.tau.to_string()),
        ("every", r.every.to_string()),
        ("threshold", r.threshold.to_string()),
        ("total", r.total().to_string()),
    ])
}

impl Outcome {
    /// The run as a JSON object: summary, `τ` statistics, timings and one
    /// record per major cycle; `q_floor` adds `(Q − Q_∞)/(Q_0 − Q_∞)`.
    pub fn to_json(&self, q_floor: Option<f64>) -> String {
        use json::*;
        let reducible = |q: f64| q_floor.map(|f| (q - f) / (self.q0 - f));
        let cycles: Vec<String> = self
            .cycles
            .iter()
            .map(|c| {
                obj(&[
                    ("index", c.index.to_string()),
                    ("components", c.components.to_string()),
                    ("stop", text(&format!("{:?}", c.stop))),
                    ("resyncs", resyncs_json(&c.resyncs)),
                    ("peak_start", num(c.peak_start)),
                    ("threshold", num(c.threshold)),
                    ("fraction", num(c.fraction)),
                    ("q_before", num(c.q_before)),
                    ("q_after", num(c.q_after)),
                    ("dq_exact", num(c.dq_exact)),
                    ("dq_predicted", num(c.dq_predicted)),
                    ("gap", num(c.gap)),
                    ("gap_relative", num(c.gap_relative)),
                    ("ascending", c.ascending.to_string()),
                    ("abs_flux", num(c.abs_flux)),
                    ("stale_linf", num(c.stale_linf)),
                    ("stale_per_flux_used", num(c.stale_per_flux_used)),
                    ("bound_linf", num(c.bound_linf)),
                    ("bound_violations", c.bound_violations.to_string()),
                    ("tau_min", num(c.tau_min)),
                    ("reducible_after", opt(reducible(c.q_after))),
                    ("seconds", timings_json(&c.timings)),
                ])
            })
            .collect();
        let tau = self.tau_quantiles();
        let tau_mean = if self.taus.is_empty() {
            None
        } else {
            Some(self.taus.iter().sum::<f64>() / self.taus.len() as f64)
        };
        let corr_per_step = if self.steps.is_empty() {
            None
        } else {
            Some(self.timings.correction / self.steps.len() as f64)
        };
        let mut fields = vec![
            ("components", self.steps.len().to_string()),
            (
                "model_pixels",
                self.model.iter().filter(|&&c| c != 0.0).count().to_string(),
            ),
            ("model_flux", num(self.model.iter().sum())),
            ("major_cycles", self.cycles.len().to_string()),
            ("stop", text(&format!("{:?}", self.stop))),
            ("patch", self.patch.to_string()),
            ("f_outside_patch", num(self.f)),
            ("q0", num(self.q0)),
            ("q_final", num(self.q_final)),
            ("q_final_over_q0", num(self.q_final / self.q0)),
            ("q_floor", opt(q_floor)),
            ("reducible_final", opt(reducible(self.q_final))),
            ("residual_peak_abs", num(self.residual_peak_abs())),
            ("residual_mad_sigma", num(mad_sigma(&self.residual))),
            (
                "ascending_major_cycles",
                self.cycles
                    .iter()
                    .filter(|c| c.ascending)
                    .count()
                    .to_string(),
            ),
            (
                "max_abs_gap_relative",
                num(self
                    .cycles
                    .iter()
                    .fold(0.0_f64, |a, c| a.max(c.gap_relative.abs()))),
            ),
            ("resyncs", resyncs_json(&self.resyncs)),
            (
                "tau",
                obj(&[
                    ("min", opt(tau.map(|t| t.0))),
                    ("p01", opt(tau.map(|t| t.1))),
                    ("p10", opt(tau.map(|t| t.2))),
                    ("median", opt(tau.map(|t| t.3))),
                    ("mean", opt(tau_mean)),
                ]),
            ),
            ("correction_terms", self.correction_terms.to_string()),
            (
                "work",
                obj(&[
                    ("pixels_subtracted", self.work.pixels_subtracted.to_string()),
                    ("pixels_rescanned", self.work.pixels_rescanned.to_string()),
                    ("tile_rescans", self.work.tile_rescans.to_string()),
                    ("full_scans", self.work.full_scans.to_string()),
                ]),
            ),
            ("correction_seconds_per_step", opt(corr_per_step)),
            ("audit_max_error", opt(self.audit_max_error)),
            ("simd", text(self.level.name())),
            ("seconds", timings_json(&self.timings)),
            ("cycles", arr(&cycles)),
        ];
        if self.stop != StopReason::Threshold {
            fields.push(("target_threshold", num(self.target_threshold)));
        }
        obj(&fields)
    }
}

/// `1.4826 · median |x − median x|`: a robust noise estimate.
pub fn mad_sigma(x: &[f64]) -> f64 {
    if x.is_empty() {
        return 0.0;
    }
    let median = |v: &mut Vec<f64>| {
        let mid = v.len() / 2;
        let (_, m, _) = v.select_nth_unstable_by(mid, |a, b| a.total_cmp(b));
        *m
    };
    let mut v = x.to_vec();
    let med = median(&mut v);
    let mut dev: Vec<f64> = x.iter().map(|a| (a - med).abs()).collect();
    1.4826 * median(&mut dev)
}

fn effective_threshold(residual: &[f64], s: &Settings) -> f64 {
    let mut t = s.threshold;
    if let Some(k) = s.auto_threshold {
        t = t.max(k * mad_sigma(residual));
    }
    t
}

/// Make the working map exact: `r̃ = r_major − B (m − m_major)`.
/// radler 0.0.x `SubMinorLoop::CorrectResidualDirty` (WSClean 3.7): the
/// residual at the cycle's start minus the minor loop's model convolved with
/// the image-sized `n × n` PSF (offsets `-n/2 ..= n/2 - 1`), circularly on a
/// `ceil(1.1 n)` (even) grid, model and PSF placed in its centre, then trimmed.
fn radler_corrected_residual(
    r_major: &[f64],
    model: &[f64],
    model_major: &[f64],
    beam: &Beam,
) -> Vec<f64> {
    let delta: Vec<f64> = model.iter().zip(model_major).map(|(a, b)| a - b).collect();
    let conv = radler_convolve(&delta, beam);
    r_major.iter().zip(&conv).map(|(r, c)| r - c).collect()
}

/// `delta` (`n × n`) convolved as radler's `CorrectResidualDirty` does it.
pub(crate) fn radler_convolve(delta: &[f64], beam: &Beam) -> Vec<f64> {
    let n = beam.n;
    let mut p = (1.1 * n as f64).ceil() as usize;
    if !p.is_multiple_of(2) {
        p += 1;
    }
    let off = (p - n) / 2;
    let half = (n / 2) as isize;
    let pi = p as isize;
    let mut kernel = vec![Complex::new(0.0f64, 0.0); p * p];
    for dy in -half..half {
        for dx in -half..half {
            let (ky, kx) = (dy.rem_euclid(pi) as usize, dx.rem_euclid(pi) as usize);
            kernel[ky * p + kx] = Complex::new(beam.at(dx, dy), 0.0);
        }
    }
    let mut img = vec![Complex::new(0.0f64, 0.0); p * p];
    for y in 0..n {
        for x in 0..n {
            img[(y + off) * p + x + off] = Complex::new(delta[y * n + x], 0.0);
        }
    }
    let mut planner = FftPlanner::<f64>::new();
    let fwd = planner.plan_fft_forward(p);
    let inv = planner.plan_fft_inverse(p);
    let fft2 = |a: &mut Vec<Complex<f64>>, f: &Arc<dyn Fft<f64>>| {
        for row in a.chunks_exact_mut(p) {
            f.process(row);
        }
        let mut col = vec![Complex::new(0.0, 0.0); p];
        for x in 0..p {
            for y in 0..p {
                col[y] = a[y * p + x];
            }
            f.process(&mut col);
            for y in 0..p {
                a[y * p + x] = col[y];
            }
        }
    };
    fft2(&mut kernel, &fwd);
    fft2(&mut img, &fwd);
    for (a, k) in img.iter_mut().zip(&kernel) {
        *a *= *k;
    }
    fft2(&mut img, &inv);
    let scale = 1.0 / (p * p) as f64;
    let mut out = vec![0.0; n * n];
    for y in 0..n {
        for x in 0..n {
            out[y * n + x] = img[(y + off) * p + x + off].re * scale;
        }
    }
    out
}

fn resync(
    work: &mut Working,
    since: &mut Since,
    beam: &Beam,
    model: &[f64],
    model_major: &[f64],
    r_major: &[f64],
    buffers: &mut [Vec<f64>; 2],
) {
    let [delta, conv] = buffers;
    delta.resize(model.len(), 0.0);
    conv.resize(model.len(), 0.0);
    delta
        .par_iter_mut()
        .zip(model)
        .zip(model_major)
        .for_each(|((d, a), b)| *d = a - b);
    beam.convolver.apply_into(delta, conv);
    work.r
        .par_iter_mut()
        .zip(r_major)
        .zip(conv.par_iter())
        .for_each(|((w, r), c)| *w = r - c);
    work.refresh_all();
    since.clear();
}

/// gemclean on `measurement` with `beam` (from the measurement's `2n` PSF);
/// `q_floor`, an estimate of `Q_∞`, makes `φ` a fraction of `Q − Q_∞`.
pub fn run<M: Measurement>(
    measurement: &M,
    beam: &Beam,
    settings: &Settings,
    q_floor: Option<f64>,
) -> Result<Outcome, String> {
    run_with_bound(measurement, beam, settings, q_floor, None)
}

/// [`run`] with the bound that [`CycleStop::Certified`] reads.
pub fn run_with_bound<M: Measurement>(
    measurement: &M,
    beam: &Beam,
    settings: &Settings,
    q_floor: Option<f64>,
    bound: Option<&stale_bound::StopBound>,
) -> Result<Outcome, String> {
    run_masked(measurement, beam, settings, q_floor, bound, None).map(|r| r.0)
}

/// The `-mgain` of a cycle rule under the automatic mask (task G4): `-mgain`
/// itself, or 1 for `-minor-to-threshold`; other rules are refused.
pub fn auto_mask_mgain(rule: CycleStop) -> Result<f64, String> {
    match rule {
        CycleStop::PeakFraction(g) => Ok(g),
        CycleStop::Threshold => Ok(1.0),
        _ => Err(
            "-auto-mask and -abs-auto-mask take -mgain or -minor-to-threshold: radler's \
             mask stages are defined on the peak fraction (research/g4-masks.md)"
                .into(),
        ),
    }
}

/// [`run_with_bound`] with clean masks (task G4, `research/g4-masks.md`):
/// the FITS mask confines every pick and the threshold checks; the automatic
/// mask follows radler's stages ([`mask::AutoState`]), whose record is
/// returned beside the outcome.
pub fn run_masked<M: Measurement>(
    measurement: &M,
    beam: &Beam,
    settings: &Settings,
    q_floor: Option<f64>,
    bound: Option<&stale_bound::StopBound>,
    masking: Option<&mask::Masking>,
) -> Result<(Outcome, Option<mask::AutoState>), String> {
    let start = Instant::now();
    let s = settings;
    let n = measurement.side();
    if beam.n != n {
        return Err("the beam must match the image side".into());
    }
    if !(s.gain > 0.0 && s.gain < 2.0) {
        return Err("the gain must be in (0, 2)".into());
    }
    if matches!(s.cycle_stop, CycleStop::Certified { .. }) && bound.is_none() {
        return Err("the certified rule needs a bound".into());
    }
    if !(s.stop_tolerance >= 0.0 && s.stop_tolerance.is_finite()) {
        return Err("the stop tolerance must be a finite number of at least 0".into());
    }
    if s.stop_tolerance > 0.0 && masking.and_then(|m| m.auto).is_some() {
        return Err(
            "the stop tolerance does not apply with the automatic mask (research/gemclean-stop28.md)"
                .into(),
        );
    }
    let level = s.level.unwrap_or_else(kernels::level);
    let mut timings = Timings::default();
    let mut model = vec![0.0; n * n];
    let t = Instant::now();
    let (mut residual, q0) = measurement.residual(&model)?;
    timings.initial = t.elapsed().as_secs_f64();
    let dirty = residual.clone();
    let mut q = q0;
    let mut fraction = s.major_fraction;
    let mut stale_per_flux = 0.0_f64;
    let mut steps: Vec<CleanStep> = Vec::new();
    let mut taus = Vec::new();
    let mut cycles: Vec<Cycle> = Vec::new();
    let mut resyncs_all = Resyncs::default();
    let mut correction_terms = 0u64;
    let mut work_all = Work::default();
    let mut resync_buffers = [Vec::new(), Vec::new()];
    let mut audit_max: Option<f64> = s.audit.then_some(0.0);
    let fits_mask = masking.and_then(|m| m.fits.clone());
    // #551: phase 1 unmasked, phase 2 inside the automatic mask OR the FITS mask.
    let after_auto = masking.is_some_and(|m| m.fits_after_auto && m.auto.is_some());
    let mut auto = match masking.and_then(|m| m.auto) {
        Some(a) => Some(mask::AutoState::new(
            a,
            s.auto_threshold,
            s.threshold,
            auto_mask_mgain(s.cycle_stop)?,
        )),
        None => None,
    };
    // radler's Högbom mask: the model's nonzero pixels when first used,
    // with the mask of an earlier run when this one continues it.
    let seed = match masking {
        Some(m) if m.auto.is_some() => m.plain_seed()?,
        _ => None,
    };
    let mut auto_pixels: Option<Vec<bool>> = None;
    let mut target_threshold;
    let stop = loop {
        let mut auto_stop = None;
        let index = cycles.len() + 1;
        let mut gain = s.gain;
        let (mut threshold, stage_mask) = match auto.as_mut() {
            None => (effective_threshold(&residual, s), fits_mask.clone()),
            Some(a) => {
                let c = a.begin(index, &residual);
                if c.gain_doubled {
                    gain = (2.0 * s.gain).min(1.0);
                }
                if c.use_auto {
                    if auto_pixels.is_none() {
                        let found = mask::seeded(mask::from_models(&[&model]), seed);
                        auto_pixels = Some(match (&fits_mask, after_auto) {
                            (Some(f), true) => mask::union(&found, f),
                            _ => found,
                        });
                    }
                    (c.threshold, auto_pixels.clone())
                } else if after_auto {
                    (c.threshold, None)
                } else {
                    (c.threshold, fits_mask.clone())
                }
            }
        };
        let decrease = gain * (2.0 - gain) / 2.0;
        target_threshold = auto.as_ref().map_or(threshold, |a| a.final_threshold);
        let peak = match &stage_mask {
            None => argmax_abs(&residual).1,
            Some(m) => mask::masked_peak(&residual, Some(m)).map_or(0.0, |p| p.1),
        };
        if auto.is_none() && peak.abs() < threshold {
            break StopReason::Threshold;
        }
        // The close-to-threshold stop (research/gemclean-stop28.md): a separate
        // test, so that ε = 0 runs the exact comparison above untouched.
        if auto.is_none()
            && s.stop_tolerance > 0.0
            && peak.abs() < (1.0 + s.stop_tolerance) * threshold
        {
            break StopReason::Threshold;
        }
        if steps.len() >= s.max_components {
            break StopReason::Components;
        }
        if cycles.len() >= s.max_major {
            break StopReason::MajorCycles;
        }
        let mut ct = Timings::default();
        let model_major = model.clone();
        let mut work = Working::new(residual.clone(), n, level, s.tile, s.lazy_bounds);
        if stage_mask.is_some() {
            work.set_mask(stage_mask.as_deref());
        }
        let mut since = Since::default();
        let mut delta: HashMap<usize, f64> = HashMap::new();
        let mut predicted = 0.0;
        let mut resyncs = Resyncs::default();
        let mut tau_min = f64::INFINITY;
        let mut abs_flux = 0.0_f64;
        let goal = fraction * (q - q_floor.unwrap_or(0.0)).max(0.0);
        let mut first_peak = peak.abs();
        let stale_used = stale_per_flux;
        let mut taken_before = steps.len();
        let cycle_taken = taken_before;
        let mut stop_rule = s.cycle_stop;
        // The clean mask in force (the record of picks reads it, not the
        // sub-minor set).
        let mut in_force = stage_mask.clone();
        let mut sub: Option<SubMinor> = None;
        if s.subminor_set {
            let level = subminor_level(threshold, stop_rule, first_peak);
            let set = subminor_set(&work.r, in_force.as_deref(), level);
            sub = Some(SubMinor::new(&set, &[&work.r], n));
            work.set_mask(Some(&set));
        }
        let mut stage = 0;
        let mut last_r: f64;
        // The bound's map as of the last resync, and the steps it holds.
        let mut bound_map: Vec<f64> = Vec::new();
        let mut bound_steps = 0_usize;
        let minor_start = Instant::now();
        let minor_stop = 'stages: loop {
            let stage_stop = loop {
                // With the sub-minor set, the pick and its value are radler's.
                let (p, rt) = match &sub {
                    Some(t) => {
                        let (p, v, _) = t.argmax(&[1.0]);
                        (p, v)
                    }
                    None => work.argmax(),
                };
                if p == usize::MAX {
                    // An empty mask: nothing to clean.
                    last_r = 0.0;
                    break MinorStop::Threshold;
                }
                let tc = Instant::now();
                // A patch covering every offset leaves no exterior to correct.
                let corr = if sub.is_some() || since.keys.is_empty() || beam.f == 0.0 {
                    0.0
                } else {
                    correction_terms += since.keys.len() as u64;
                    kernels::gather_sum_table(
                        level,
                        beam.exterior.table(),
                        beam.base(p),
                        &since.keys,
                        &since.flux,
                    )
                };
                ct.correction += tc.elapsed().as_secs_f64();
                let r = rt - corr;
                last_r = r;
                if let Some(worst) = audit_max.as_mut() {
                    let (px, py) = ((p % n) as isize, (p / n) as isize);
                    let mut brute = residual[p];
                    for (&j, &c) in &delta {
                        let (jx, jy) = ((j % n) as isize, (j / n) as isize);
                        brute -= c * beam.at(px - jx, py - jy);
                    }
                    *worst = worst.max((r - brute).abs());
                }
                if r.abs() < threshold || r == 0.0 {
                    if since.steps == 0 {
                        break MinorStop::Threshold;
                    }
                    let tr = Instant::now();
                    resync(
                        &mut work,
                        &mut since,
                        beam,
                        &model,
                        &model_major,
                        &residual,
                        &mut resync_buffers,
                    );
                    ct.resync += tr.elapsed().as_secs_f64();
                    resyncs.threshold += 1;
                    continue;
                }
                let e = if sub.is_some() {
                    0.0
                } else {
                    beam.f * beam.peak * since.abs_sum
                };
                let tau = r.abs() / (rt.abs() + e);
                if tau < s.tau_min {
                    let tr = Instant::now();
                    resync(
                        &mut work,
                        &mut since,
                        beam,
                        &model,
                        &model_major,
                        &residual,
                        &mut resync_buffers,
                    );
                    ct.resync += tr.elapsed().as_secs_f64();
                    resyncs.tau += 1;
                    continue;
                }
                if steps.len() >= s.max_components {
                    break MinorStop::Budget;
                }
                // The ℓ∞ rules read the exact value, and take a cycle's first step.
                if steps.len() > taken_before {
                    let stop_here = match stop_rule {
                        CycleStop::PeakFraction(g) => r.abs() < (1.0 - g) * first_peak,
                        CycleStop::MeasuredStale { rho, g, floor } => {
                            if cycles.is_empty() {
                                r.abs() < (1.0 - g) * first_peak
                            } else {
                                r.abs() <= (rho * stale_used * abs_flux).max(floor * first_peak)
                            }
                        }
                        CycleStop::Certified { kappa } => {
                            let b = bound.expect("checked on entry");
                            if since.steps == 0 && bound_steps != steps.len() - taken_before {
                                bound_map = b.map_of(&model, &model_major);
                                bound_steps = steps.len() - taken_before;
                            }
                            kappa * r.abs() <= b.at_pick(level, beam, p, &bound_map, &since)
                        }
                        CycleStop::MisfitFraction | CycleStop::Threshold => false,
                    };
                    if stop_here {
                        break MinorStop::PeakRule;
                    }
                }
                let c = gain * r / beam.peak;
                abs_flux += c.abs();
                model[p] += c;
                predicted -= decrease * r * r / beam.peak;
                work.subtract_patch(beam, p, c);
                if let Some(t) = sub.as_mut() {
                    t.subtract(p, &[beam], &[c]);
                }
                since.add(p, beam.key(p), c);
                if s.audit {
                    *delta.entry(p).or_insert(0.0) += c;
                }
                steps.push(CleanStep { pixel: p, peak: r });
                if let Some(a) = auto.as_mut() {
                    a.record_pick(in_force.as_deref(), p);
                }
                taus.push(tau);
                tau_min = tau_min.min(tau);
                if s.cycle_stop == CycleStop::MisfitFraction && goal > 0.0 && -predicted >= goal {
                    break MinorStop::MajorFraction;
                }
                let drifted = (r - rt).abs() > s.drift * rt.abs();
                if drifted || since.steps >= s.resync_every {
                    let tr = Instant::now();
                    resync(
                        &mut work,
                        &mut since,
                        beam,
                        &model,
                        &model_major,
                        &residual,
                        &mut resync_buffers,
                    );
                    ct.resync += tr.elapsed().as_secs_f64();
                    if drifted {
                        resyncs.drift += 1;
                    } else {
                        resyncs.every += 1;
                    }
                }
            };
            // The automatic mask (task G4): radler's decision after the first
            // minor loop, and the continued, masked one of the `dual` mode.
            if let Some(a) = auto.as_mut().filter(|_| stage == 0) {
                stage = 1;
                let did_work = steps.len() > taken_before;
                let end = mask::StageEnd::hogbom(stage_stop, did_work, first_peak, last_r);
                let (reason, cont) = a.end_stage(
                    index,
                    end,
                    index < s.max_major,
                    steps.len() < s.max_components,
                );
                auto_stop = reason;
                if let Some(k) = cont {
                    if since.steps > 0 {
                        let tr = Instant::now();
                        resync(
                            &mut work,
                            &mut since,
                            beam,
                            &model,
                            &model_major,
                            &residual,
                            &mut resync_buffers,
                        );
                        ct.resync += tr.elapsed().as_secs_f64();
                    }
                    if s.radler_residual {
                        // `-radler-residual`: radler's CorrectResidualDirty.
                        work.r = radler_corrected_residual(&residual, &model, &model_major, beam);
                        work.refresh_all();
                        since.clear();
                    }
                    if auto_pixels.is_none() {
                        let found = mask::seeded(mask::from_models(&[&model]), seed);
                        auto_pixels = Some(match (&fits_mask, after_auto) {
                            (Some(f), true) => mask::union(&found, f),
                            _ => found,
                        });
                    }
                    work.set_mask(auto_pixels.as_deref());
                    in_force.clone_from(&auto_pixels);
                    let (p, rt) = work.argmax();
                    first_peak = if p == usize::MAX { 0.0 } else { rt.abs() };
                    threshold = k.threshold;
                    stop_rule = CycleStop::PeakFraction(k.gain);
                    if s.subminor_set {
                        let level = subminor_level(threshold, stop_rule, first_peak);
                        let set = subminor_set(&work.r, in_force.as_deref(), level);
                        sub = Some(SubMinor::new(&set, &[&work.r], n));
                        work.set_mask(Some(&set));
                    }
                    taken_before = steps.len();
                    continue 'stages;
                }
            }
            break stage_stop;
        };
        // The prediction at the end of the cycle, exact for the image-domain
        // beam, to measure what the major cycle corrects.
        if since.steps > 0 {
            let tr = Instant::now();
            resync(
                &mut work,
                &mut since,
                beam,
                &model,
                &model_major,
                &residual,
                &mut resync_buffers,
            );
            ct.resync += tr.elapsed().as_secs_f64();
        }
        ct.minor = minor_start.elapsed().as_secs_f64() - ct.resync;
        work_all.add(&work.work);
        memory::mark(&format!("cycle {}: minor", cycles.len() + 1));
        let tm = Instant::now();
        let (next, q_next) = measurement.residual(&model)?;
        ct.major = tm.elapsed().as_secs_f64();
        let stale_linf = next
            .par_iter()
            .zip(work.r.par_iter())
            .map(|(a, b)| (a - b).abs())
            .reduce(|| 0.0, f64::max);
        if abs_flux > 0.0 {
            stale_per_flux = stale_linf / abs_flux;
        }
        let (bound_linf, bound_violations) = match (s.cycle_stop, bound) {
            (CycleStop::Certified { .. }, Some(b)) => {
                let map = b.map_of(&model, &model_major);
                let worst = map.par_iter().copied().reduce(|| 0.0, f64::max);
                let over = next
                    .par_iter()
                    .zip(work.r.par_iter())
                    .zip(map.par_iter())
                    .filter(|&((a, w), e)| (a - w).abs() > *e)
                    .count();
                (worst, over)
            }
            _ => (0.0, 0),
        };
        let dq_exact = q_next - q;
        let gap = dq_exact - predicted;
        progress(cycles.len(), peak.abs(), threshold, steps.len(), start);
        cycles.push(Cycle {
            index: cycles.len(),
            components: steps.len() - cycle_taken,
            resyncs,
            stop: minor_stop,
            peak_start: peak.abs(),
            threshold,
            fraction,
            q_before: q,
            q_after: q_next,
            dq_exact,
            dq_predicted: predicted,
            gap,
            gap_relative: gap / q,
            ascending: dq_exact > 0.0,
            abs_flux,
            stale_linf,
            stale_per_flux_used: stale_used,
            bound_linf,
            bound_violations,
            tau_min,
            timings: ct,
        });
        timings.minor += ct.minor;
        timings.correction += ct.correction;
        timings.resync += ct.resync;
        timings.major += ct.major;
        resyncs_all.drift += resyncs.drift;
        resyncs_all.tau += resyncs.tau;
        resyncs_all.every += resyncs.every;
        resyncs_all.threshold += resyncs.threshold;
        if predicted < 0.0 {
            // The forcing rule: halve φ when the realised gap exceeds the
            // allowance `(1 − θ) |predicted|`, otherwise return towards the
            // initial value. The gap is a misfit: it does not see a small
            // pointwise error, so φ must not grow past its initial value
            // (research/gemclean.md, §5).
            if gap.abs() > (1.0 - s.theta) * predicted.abs() {
                fraction *= 0.5;
            } else {
                fraction = (fraction * 2.0).min(s.major_fraction);
            }
        }
        residual = next;
        q = q_next;
        if let Some(reason) = auto_stop {
            break reason;
        }
    };
    timings.total = start.elapsed().as_secs_f64();
    let outcome = Outcome {
        dirty,
        model,
        residual,
        q0,
        q_final: q,
        steps,
        taus,
        cycles,
        stop,
        target_threshold,
        f: beam.f,
        patch: beam.patch,
        resyncs: resyncs_all,
        timings,
        correction_terms,
        work: work_all,
        audit_max_error: audit_max,
        level,
    };
    Ok((outcome, auto))
}

// ---------------------------------------------------------------------------
// Restoring.

/// An elliptical Gaussian `exp(−(a X² + b X Y + c Y²))` in pixels of the FITS
/// frame (`X` along FITS axis 1, the gridder's slow index; `Y` along axis 2,
/// the fast index), with its FWHM axes and position angle.
#[derive(Clone, Copy, Debug)]
pub struct RestoringBeam {
    pub a: f64,
    pub b: f64,
    pub c: f64,
    /// FWHM in pixels.
    pub major: f64,
    pub minor: f64,
    /// Position angle of the major axis, radians from +Y (north) towards −X
    /// (east, as `CDELT1 < 0`), in `(−π/2, π/2]`.
    pub pa: f64,
    /// PSF pixels in the fit (WSClean's quadrant of its box).
    pub pixels: usize,
}

impl RestoringBeam {
    fn from_quadratic(a: f64, b: f64, c: f64, pixels: usize) -> RestoringBeam {
        let mean = 0.5 * (a + c);
        let radius = (0.25 * (a - c) * (a - c) + 0.25 * b * b).sqrt();
        let (lmin, lmax) = (mean - radius, mean + radius);
        let fwhm = |l: f64| 2.0 * (std::f64::consts::LN_2 / l).sqrt();
        // The quadratic form is largest along ½ atan2(b, a − c): the minor axis.
        let minor_dir = 0.5 * b.atan2(a - c);
        let major_dir = minor_dir + std::f64::consts::FRAC_PI_2;
        let (x, y) = (major_dir.cos(), major_dir.sin());
        let mut pa = (-x).atan2(y);
        while pa > std::f64::consts::FRAC_PI_2 {
            pa -= std::f64::consts::PI;
        }
        while pa <= -std::f64::consts::FRAC_PI_2 {
            pa += std::f64::consts::PI;
        }
        RestoringBeam {
            a,
            b,
            c,
            major: fwhm(lmin),
            minor: fwhm(lmax),
            pa,
            pixels,
        }
    }

    /// A circular beam of the given FWHM in pixels.
    pub fn circular(fwhm: f64) -> RestoringBeam {
        let a = 4.0 * std::f64::consts::LN_2 / (fwhm * fwhm);
        RestoringBeam::from_quadratic(a, 0.0, a, 0)
    }

    pub fn value(&self, x: f64, y: f64) -> f64 {
        (-(self.a * x * x + self.b * x * y + self.c * y * y)).exp()
    }

    /// Outside this square the Gaussian rounds to +0. With d = min(a, c)
    /// and |b| ≤ d, 2|xy| ≤ x² + y² gives Q ≥ d (x² + y²) / 2.
    /// Leave a wide rounding margin (exp(-1024) is far below half the
    /// smallest f64 subnormal). Fall back to the full grid if the bound
    /// does not apply or the products could overflow.
    fn kernel_reach(&self, n: usize) -> usize {
        let d = self.a.min(self.c);
        let limit = f64::MAX / (4.0 * n as f64 * n as f64);
        if d > 0.0 && self.b.abs() <= d && self.a <= limit && self.c <= limit {
            n.min((2048.0 / d).sqrt().ceil() as usize)
        } else {
            n
        }
    }

    /// Give the FFT the same centre shift as `Convolver::new`, evaluating
    /// the beam directly in its row pairs on the original 2n grid.
    fn convolver(&self, n: usize) -> conv64::Convolver {
        let reach = self.kernel_reach(n);
        let offset = |i: usize| {
            if i < n {
                i as f64
            } else {
                i as f64 - (2 * n) as f64
            }
        };
        let kernel = |r: usize, col: usize| {
            let (x, y) = (offset(r), offset(col));
            if x.abs().max(y.abs()) > reach as f64 {
                0.0
            } else {
                self.value(x, y)
            }
        };
        conv64::Convolver::on_grid(n, 2 * n, kernel, reach, n + 1).expect("valid kernel size")
    }

    /// The Gaussian on the `2n × 2n` grid centred on `(n, n)`, gridder layout
    /// (row = `X`, column = `Y`), for a [`Convolver`].
    pub fn kernel_double(&self, n: usize) -> Vec<f64> {
        let m = 2 * n;
        let mut k = vec![0.0; m * m];
        k.par_chunks_mut(m).enumerate().for_each(|(r, row)| {
            let x = r as f64 - n as f64;
            for (col, v) in row.iter_mut().enumerate() {
                *v = self.value(x, col as f64 - n as f64);
            }
        });
        k
    }
}

/// WSClean 3.7's fitting box, in theoretic beams (`beamFittingBoxSize`).
const BEAM_FITTING_BOX: f64 = 10.0;

/// The beam estimate WSClean starts its PSF fit from, in pixels
/// (`WSClean::processFullPSF`, `DetermineBeamSize`): the theoretic beam
/// (radians, `None` without visibilities), at least one pixel, raised to the
/// Gaussian taper (`gaussianTaperBeamSize`, radians, 0 for none) if wider.
pub fn beam_fit_estimate(theoretic: Option<f64>, pixel: f64, taper: f64) -> f64 {
    let b = theoretic.unwrap_or(0.0).max(pixel);
    let b = if taper != 0.0 && taper > b { taper } else { b };
    b * 2.0 / (pixel + pixel)
}

/// Fit the restoring beam as WSClean 3.7 does (`math/imageoperations.cpp`
/// `FitBeamSize`; schaapcommon `Fit2DGaussianCentred` with WSClean's defaults:
/// elliptical, negatives included, a box of `10 × estimate` pixels made even,
/// regrown to `10 × major` up to five times while `0.8 × 10 × major` does not
/// fit in it, the whole image when the box would not be smaller). Least
/// squares of a unit-peak Gaussian centred on the PSF peak against the PSF in
/// linear space. As in WSClean's binary, only the box pixels with `X ≥ 0` and
/// `Y ≥ 0` from the centre enter: schaapcommon computes `xi − x_mid` with an
/// unsigned `xi`, so every negative offset wraps to about 1.8e19, where the
/// model is zero and the residual a constant (research/g7-defaults.md,
/// section 2). `psf2n` is the `2n × 2n` PSF in gridder layout centred on
/// `(n, n)`; `estimate` from [`beam_fit_estimate`]. A failed fit gives the
/// circular estimate.
pub fn fit_restoring_beam(n: usize, psf2n: &[f64], estimate: f64) -> RestoringBeam {
    let even = |v: f64| {
        let s = (BEAM_FITTING_BOX.ceil() as usize).max(v.ceil() as usize);
        s + s % 2
    };
    let mut estimate = estimate;
    let mut preferred = even(estimate * BEAM_FITTING_BOX);
    let mut fit = None;
    if preferred < n {
        for _ in 0..5 {
            let side = preferred.min(n);
            let f = fit_quadrant(n, psf2n, side / 2, estimate);
            let major = f.map_or(f64::NAN, |f| f.major);
            fit = f;
            let large_enough = major * BEAM_FITTING_BOX * 0.8 < side as f64 || side >= n;
            if large_enough || !major.is_finite() {
                break;
            }
            preferred = even(major * BEAM_FITTING_BOX);
            estimate = estimate.max(major);
        }
    } else {
        fit = fit_quadrant(n, psf2n, n / 2, estimate);
    }
    fit.unwrap_or_else(|| RestoringBeam::circular(estimate))
}

/// One centred fit (schaapcommon `SingleFit2DGaussianCentred`) on the
/// pixels `0 ≤ X, Y < half` from the PSF peak: WSClean's parameters
/// `(σx, σy, β)` of `exp(−X²/2σx² + βXY/σxσy − Y²/2σy²)` from
/// `σ = estimate / (2 √(2 ln 2))`, `β = 0`, by Levenberg-Marquardt to
/// convergence (the minimum GSL's `lmsder` reaches).
fn fit_quadrant(n: usize, psf2n: &[f64], half: usize, estimate: f64) -> Option<RestoringBeam> {
    let m = 2 * n;
    let peak = psf2n[n * m + n];
    let mut px = Vec::with_capacity(half * half);
    for x in 0..half {
        for y in 0..half {
            px.push((x as f64, y as f64, psf2n[(n + x) * m + n + y] / peak));
        }
    }
    let cost_jac = |p: &[f64; 3], jac: bool| {
        let (sx, sy, b) = (p[0], p[1], p[2]);
        let mut cost = 0.0;
        let mut jtj = [0.0; 9];
        let mut jtr = [0.0; 3];
        for &(x, y, v) in &px {
            let g =
                (-x * x / (2.0 * sx * sx) + b * x * y / (sx * sy) - y * y / (2.0 * sy * sy)).exp();
            let r = g - v;
            cost += r * r;
            if jac {
                let d = [
                    (x * x / (sx * sx * sx) - b * x * y / (sx * sx * sy)) * g,
                    (y * y / (sy * sy * sy) - b * x * y / (sx * sy * sy)) * g,
                    x * y / (sx * sy) * g,
                ];
                for i in 0..3 {
                    jtr[i] += d[i] * r;
                    for j in 0..3 {
                        jtj[3 * i + j] += d[i] * d[j];
                    }
                }
            }
        }
        (cost, jtj, jtr)
    };
    let valid = |p: &[f64; 3]| {
        p[0] > 0.0 && p[1] > 0.0 && p[2].abs() < 1.0 && p.iter().all(|v| v.is_finite())
    };
    let s0 = estimate / (2.0 * (2.0 * std::f64::consts::LN_2).sqrt());
    let mut p = [s0, s0, 0.0];
    let (mut cost, mut jtj, mut jtr) = cost_jac(&p, true);
    let mut lambda = 1e-3 * (0..3).map(|i| jtj[4 * i]).fold(0.0, f64::max);
    for _ in 0..1000 {
        let mut a = jtj;
        for i in 0..3 {
            a[4 * i] += lambda * jtj[4 * i].max(1e-300);
        }
        let rhs = [-jtr[0], -jtr[1], -jtr[2]];
        let step = crate::clean::solve_dense(&a, &rhs)?;
        let trial = [p[0] + step[0], p[1] + step[1], p[2] + step[2]];
        let small = (0..3).all(|i| step[i].abs() <= 1e-13 * (p[i].abs() + 1e-13));
        if valid(&trial) {
            let (c, _, _) = cost_jac(&trial, false);
            if c <= cost {
                p = trial;
                (cost, jtj, jtr) = cost_jac(&p, true);
                lambda = (lambda / 3.0).max(1e-300);
                if small {
                    break;
                }
                continue;
            }
        }
        if small || lambda > 1e300 {
            break;
        }
        lambda *= 4.0;
    }
    let (sx, sy, b) = (p[0], p[1], p[2]);
    let fit = RestoringBeam::from_quadratic(
        1.0 / (2.0 * sx * sx),
        -b / (sx * sy),
        1.0 / (2.0 * sy * sy),
        px.len(),
    );
    (valid(&p) && fit.major.is_finite() && fit.minor.is_finite()).then_some(fit)
}

/// The restored image `residual + model ⊛ G` with the Gaussian at unit peak.
pub fn restore(n: usize, model: &[f64], residual: &[f64], beam: &RestoringBeam) -> Vec<f64> {
    let conv = beam.convolver(n);
    let smooth = conv.apply(model);
    smooth.iter().zip(residual).map(|(s, r)| s + r).collect()
}

/// The peak resident set size (Linux `VmHWM`, Windows the peak working
/// set), when the platform reports it.
pub fn peak_memory_bytes() -> Option<u64> {
    #[cfg(windows)]
    {
        memory::windows_memory().map(|m| m.peak_working_set)
    }
    #[cfg(not(windows))]
    {
        let status = std::fs::read_to_string("/proc/self/status").ok()?;
        let line = status.lines().find(|l| l.starts_with("VmHWM:"))?;
        let kb: u64 = line.split_whitespace().nth(1)?.parse().ok()?;
        Some(kb * 1024)
    }
}

// ---------------------------------------------------------------------------
// Kernel micro-benchmark.

/// Nanoseconds per pixel (patch subtraction, argmax) and per term (gather)
/// of one SIMD level.
#[derive(Clone, Copy, Debug)]
pub struct KernelTiming {
    pub level: Level,
    pub patch_ns_per_pixel: f64,
    /// The same patch loop on an `f32` map, compiled for the build's baseline
    /// (the evidence for or against an `f32` working map).
    pub patch_f32_ns_per_pixel: f64,
    pub argmax_ns_per_pixel: f64,
    pub gather_ns_per_term: f64,
}

/// Time the three kernels at every level the CPU has, on a synthetic
/// `n × n` map, `±patch` beam patches and `terms` gathered components; the
/// fastest of `rounds` passes per kernel.
pub fn kernel_benchmark(
    n: usize,
    patch: usize,
    terms: usize,
    reps: usize,
    rounds: usize,
) -> Vec<KernelTiming> {
    let mut state = 0x9e37_79b9_7f4a_7c15u64;
    let mut next = || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
    };
    let map: Vec<f64> = (0..n * n).map(|_| next()).collect();
    let pw = 2 * patch + 1;
    let beam: Vec<f64> = (0..pw).map(|_| next()).collect();
    let w = 2 * n - 1;
    let table: Vec<f64> = (0..w * w).map(|_| next()).collect();
    let base = (w * w - 1) as i64;
    let keys: Vec<i64> = (0..terms)
        .map(|_| ((next() + 0.5) * (w * w - 1) as f64) as i64)
        .collect();
    let flux: Vec<f64> = (0..terms).map(|_| next()).collect();
    let mut out = Vec::new();
    for level in [Level::Scalar, Level::Avx2, Level::Avx512] {
        if level > kernels::detected() {
            continue;
        }
        let mut work = map.clone();
        let tiles = n.div_ceil(32);
        let (mut patch_ns, mut patch_f32_ns, mut argmax_ns, mut gather_ns) =
            (f64::INFINITY, f64::INFINITY, f64::INFINITY, f64::INFINITY);
        let mut work32: Vec<f32> = map.iter().map(|&v| v as f32).collect();
        let beam32: Vec<f32> = beam.iter().map(|&v| v as f32).collect();
        for _ in 0..rounds.max(1) {
            let t = Instant::now();
            for rep in 0..reps {
                for row in 0..pw.min(n) {
                    let r = &mut work[row * n..row * n + pw.min(n)];
                    kernels::sub_scaled(level, r, &beam, 1e-3 * rep as f64);
                }
            }
            let per = t.elapsed().as_secs_f64() * 1e9 / (reps * pw.min(n) * pw.min(n)) as f64;
            patch_ns = patch_ns.min(per);
            let t = Instant::now();
            for rep in 0..reps {
                let c = 1e-3 * rep as f32;
                for row in 0..pw.min(n) {
                    let r = &mut work32[row * n..row * n + pw.min(n)];
                    for (v, b) in r.iter_mut().zip(&beam32) {
                        *v -= c * b;
                    }
                }
            }
            let per = t.elapsed().as_secs_f64() * 1e9 / (reps * pw.min(n) * pw.min(n)) as f64;
            patch_f32_ns = patch_f32_ns.min(per);
            let t = Instant::now();
            let mut sink = 0usize;
            for _ in 0..reps.div_ceil(20) {
                for tile in 0..tiles * tiles {
                    sink =
                        sink.wrapping_add(Working::tile_best(&work, n, 32, tiles, tile, level).1);
                }
            }
            let per = t.elapsed().as_secs_f64() * 1e9 / (reps.div_ceil(20) * n * n) as f64;
            argmax_ns = argmax_ns.min(per);
            let t = Instant::now();
            let mut total = 0.0;
            for _ in 0..reps {
                total += kernels::gather_sum(level, &table, base, &keys, &flux);
            }
            let per = t.elapsed().as_secs_f64() * 1e9 / (reps * terms.max(1)) as f64;
            gather_ns = gather_ns.min(per);
            std::hint::black_box((sink, total));
        }
        out.push(KernelTiming {
            level,
            patch_ns_per_pixel: patch_ns,
            patch_f32_ns_per_pixel: patch_f32_ns,
            argmax_ns_per_pixel: argmax_ns,
            gather_ns_per_term: gather_ns,
        });
    }
    out
}

#[cfg(test)]
mod tests {
    /// #158 `-minor-psf n`: the window beam's convolution, with and without
    /// a shape's spectrum on its grid, is the direct sum over the PSF window,
    /// wrapped on the grid of [`Convolver::window_side`].
    #[test]
    fn the_window_beam_is_the_windowed_circular_sum() {
        let n = 20;
        let psf: Vec<f64> = (0..4 * n * n)
            .map(|i| {
                let (x, y) = (
                    (i % (2 * n)) as f64 - n as f64,
                    (i / (2 * n)) as f64 - n as f64,
                );
                1.0 / (1.0 + 0.3 * x * x + 0.2 * y * y + 0.1 * x * y)
            })
            .collect();
        let p = Convolver::window_side(n) as isize;
        assert_eq!(
            p, 24,
            "ceil(1.1 * 20) = 22 = 2 · 11; the next even 7-smooth size"
        );
        let beam = Beam::convolving_window_in(n, &psf, 3, false).unwrap();
        assert_eq!(beam.grid(), p as usize);
        let mut delta = vec![0.0; n * n];
        delta[17 * n + 18] = 1.5; // near a corner: its sidelobes wrap
        delta[2 * n + 5] = -0.4;
        delta[10 * n + 10] = 0.7;
        let side = 5;
        // Even, as radler's shapes are: its spectrum is real.
        let shape: Vec<f64> = (0..side * side)
            .map(|i| {
                let (x, y) = ((i % side) as f64 - 2.0, (i / side) as f64 - 2.0);
                1.0 / (1.0 + x * x + 0.5 * y * y)
            })
            .collect();
        let (factor, im) = Convolver::real_spectrum_on(n, p as usize, side, &shape).unwrap();
        assert!(im < 1e-12, "{im}");
        let half = (n / 2) as isize;
        let h = (side / 2) as isize;
        let wrap = |d: isize| {
            let r = d.rem_euclid(p);
            if r >= p / 2 { r - p } else { r }
        };
        let window = |dx: isize, dy: isize| {
            let (dx, dy) = (wrap(dx), wrap(dy));
            if (-half..half).contains(&dx) && (-half..half).contains(&dy) {
                psf[(n as isize + dy) as usize * 2 * n + (n as isize + dx) as usize]
            } else {
                0.0
            }
        };
        let mut work = ConvolverBuffers::default();
        for shaped in [false, true] {
            let mut got = vec![0.0; n * n];
            let f = shaped.then_some(Factor::Double(&factor[..]));
            beam.convolve_combine_with(&delta, f, &mut got, Combine::Set, &mut work);
            let mut wrapped = false;
            for qy in 0..n as isize {
                for qx in 0..n as isize {
                    let mut want = 0.0;
                    for (i, &m) in delta.iter().enumerate() {
                        if m == 0.0 {
                            continue;
                        }
                        let (px, py) = ((i % n) as isize, (i / n) as isize);
                        if !shaped {
                            let (dx, dy) = (qx - px, qy - py);
                            if (dx.abs() >= half || dy.abs() >= half) && window(dx, dy) != 0.0 {
                                wrapped = true;
                            }
                            want += m * window(dx, dy);
                            continue;
                        }
                        for sy in -h..=h {
                            for sx in -h..=h {
                                let sv = shape[((sy + h) * side as isize + sx + h) as usize];
                                want += m * sv * window(qx - px - sx, qy - py - sy);
                            }
                        }
                    }
                    let g = got[qy as usize * n + qx as usize];
                    assert!(
                        (g - want).abs() < 1e-10 * (1.0 + want.abs()),
                        "{shaped} {qx},{qy}: {g} {want}"
                    );
                }
            }
            assert!(shaped || wrapped, "the test reaches a wrapped offset");
        }
    }

    /// #541 dual-gap diagnostic: radler's convolution is the `n × n` PSF window
    /// taken circularly on a `ceil(1.1 n)` (even) grid.
    #[test]
    fn radler_convolve_is_the_windowed_circular_sum() {
        let n = 20;
        let psf: Vec<f64> = (0..4 * n * n)
            .map(|i| {
                let (x, y) = (
                    (i % (2 * n)) as f64 - n as f64,
                    (i / (2 * n)) as f64 - n as f64,
                );
                1.0 / (1.0 + 0.3 * x * x + 0.2 * y * y + 0.1 * x * y)
            })
            .collect();
        let beam = Beam::from_double(n, &psf, 3).unwrap();
        let mut delta = vec![0.0; n * n];
        delta[17 * n + 18] = 1.5; // near a corner: its sidelobes wrap
        delta[2 * n + 5] = -0.4;
        delta[10 * n + 10] = 0.7;
        let got = radler_convolve(&delta, &beam);
        let p = 22isize; // ceil(1.1 * 20) = 22
        let half = (n / 2) as isize;
        let wrap = |d: isize| {
            let r = d.rem_euclid(p);
            if r >= p / 2 { r - p } else { r }
        };
        let mut wrapped = false;
        for qy in 0..n as isize {
            for qx in 0..n as isize {
                let mut want = 0.0;
                for (i, &m) in delta.iter().enumerate() {
                    if m == 0.0 {
                        continue;
                    }
                    let (px, py) = ((i % n) as isize, (i / n) as isize);
                    let (dx, dy) = (wrap(qx - px), wrap(qy - py));
                    if (-half..half).contains(&dx) && (-half..half).contains(&dy) {
                        want += m * beam.at(dx, dy);
                        wrapped |= dx != qx - px || dy != qy - py;
                    }
                }
                let g = got[qy as usize * n + qx as usize];
                assert!((g - want).abs() < 1e-12, "{qx} {qy}: {g} against {want}");
            }
        }
        assert!(wrapped, "the case has wrapped terms");
    }

    use super::*;
    use crate::clean::{self, Grid, Psf, Sampling, Vis};
    use crate::clean_certified::DftMeasurement;

    struct Rng(u64);

    impl Rng {
        fn next(&mut self) -> f64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            (self.0 >> 11) as f64 / (1u64 << 53) as f64
        }
    }

    fn sampling(count: usize, seed: u64) -> Sampling {
        let mut rng = Rng(seed);
        let mut s = Sampling::default();
        for _ in 0..count {
            s.u.push((rng.next() - 0.5) * 10000.0);
            s.v.push((rng.next() - 0.5) * 10000.0);
            s.w.push(0.5 + rng.next());
        }
        s.normalise();
        s
    }

    const GRID: Grid = Grid {
        n: 16,
        cell: 1.0e-4,
    };

    #[test]
    fn a_band_limited_kernel_drops_its_empty_columns() {
        // Harmonics of the 2n grid up to |kx| = 8: nothing beyond column 8.
        let (n, m) = (32_usize, 64_usize);
        let mut kernel = vec![0.0; m * m];
        for (y, row) in kernel.chunks_mut(m).enumerate() {
            for (x, v) in row.iter_mut().enumerate() {
                let (dx, dy) = (x as f64 - n as f64, y as f64 - n as f64);
                for (kx, ky, a) in [(0.0, 0.0, 0.5), (8.0, 3.0, 0.3), (5.0, -7.0, 0.2)] {
                    *v += a * (2.0 * std::f64::consts::PI * (kx * dx + ky * dy) / m as f64).cos();
                }
            }
        }
        let mut rng = Rng(7);
        let input: Vec<f64> = (0..n * n).map(|_| rng.next() - 0.5).collect();
        let whole = Convolver::new(n, &kernel).unwrap();
        let band = Convolver::with_band(n, &kernel, 9).unwrap();
        assert_eq!(whole.columns(), (n + 1, n + 1));
        assert_eq!(whole.dropped_rms(), 0.0);
        assert_eq!(band.columns(), (9, n + 1));
        assert!(band.dropped_rms() < 1e-12);
        let (a, b) = (whole.apply(&input), band.apply(&input));
        for (x, y) in a.iter().zip(&b) {
            assert!((x - y).abs() < 1e-9, "{x} {y}");
        }
        // Too few columns drop a real part of the kernel, and it says so: the
        // two harmonics of amplitude 0.3 and 0.2 have rms 0.3 / √2 and 0.2 / √2.
        let cut = Convolver::with_band(n, &kernel, 5).unwrap();
        let expected = (0.3_f64.powi(2) / 2.0 + 0.2_f64.powi(2) / 2.0).sqrt();
        assert!(
            (cut.dropped_rms() - expected).abs() < 1e-9,
            "{}",
            cut.dropped_rms()
        );
    }

    fn data(s: &Sampling, seed: u64) -> Vec<Vis> {
        let mut rng = Rng(seed ^ 0x9e37_79b9_7f4a_7c15);
        let mut truth = vec![0.0; GRID.pixels()];
        truth[GRID.index(4, 5)] = 1.0;
        truth[GRID.index(11, 9)] = -0.6;
        truth[GRID.index(1 + (seed as usize % 13), 13)] = 0.4;
        truth[GRID.index(15, 0)] = 0.3;
        let mut vis = clean::predict(s, &GRID, &truth);
        for v in &mut vis {
            v.0 += 0.05 * (rng.next() - 0.5);
            v.1 += 0.05 * (rng.next() - 0.5);
        }
        vis
    }

    /// The `2n × 2n` PSF image of a direct-sum beam (row and column 0, the
    /// offset −n, are never used and stay zero).
    fn double(psf: &Psf) -> Vec<f64> {
        let n = psf.n;
        let m = 2 * n;
        let mut out = vec![0.0; m * m];
        for r in 1..m {
            for c in 1..m {
                out[r * m + c] = psf.at(c as isize - n as isize, r as isize - n as isize);
            }
        }
        out
    }

    #[test]
    fn convolver_equals_direct_subtraction() {
        let s = sampling(150, 4);
        let psf = clean::psf(&s, &GRID);
        let conv = Convolver::new(GRID.n, &double(&psf)).unwrap();
        let mut rng = Rng(8);
        let mut model = vec![0.0; GRID.pixels()];
        for p in [
            GRID.index(0, 0),
            GRID.index(15, 2),
            GRID.index(3, 15),
            77,
            200,
        ] {
            model[p] = rng.next() - 0.3;
        }
        let fast = conv.apply(&model);
        let direct = clean::convolve(&psf, &model);
        for (a, b) in fast.iter().zip(&direct) {
            assert!((a - b).abs() < 1e-12, "{a} against {b}");
        }
        // A second call reuses the buffers; the reference agrees.
        let again = conv.apply(&model);
        assert_eq!(fast, again);
        // A dense input in between leaves nothing behind for a sparse one's
        // zero rows, which are not stored.
        let dense: Vec<f64> = (0..GRID.pixels()).map(|_| rng.next() - 0.5).collect();
        let _ = conv.apply(&dense);
        assert_eq!(fast, conv.apply(&model));
        let reference = ReferenceConvolver::new(GRID.n, &double(&psf)).unwrap();
        for (a, b) in fast.iter().zip(&reference.apply(&model)) {
            assert!((a - b).abs() < 1e-12, "{a} against {b}");
        }
    }

    #[test]
    fn parked_spectrum_convolves_to_the_same_bits() {
        let s = sampling(150, 4);
        let psf = clean::psf(&s, &GRID);
        let own = Convolver::new(GRID.n, &double(&psf)).unwrap();
        let mut parked = Convolver::new(GRID.n, &double(&psf)).unwrap();
        let path = std::env::temp_dir().join(format!("snel-parked-{}.tmp", std::process::id()));
        let file = Arc::new(scratch::TempFile::create(path.clone()).unwrap());
        parked.park_spectrum(&file).unwrap();
        assert!(parked.held_bytes().0 == 0 && parked.parked_bytes() > 0);
        let mut rng = Rng(11);
        let bits = |v: &[f64]| v.iter().map(|x| x.to_bits()).collect::<Vec<_>>();
        for round in 0..3 {
            let model: Vec<f64> = (0..GRID.pixels())
                .map(|i| {
                    if i % 7 == round {
                        rng.next() - 0.5
                    } else {
                        0.0
                    }
                })
                .collect();
            let want = bits(&own.apply(&model));
            assert_eq!(want, bits(&parked.apply(&model)));
            assert_eq!(want, bits(&parked.apply(&model)));
        }
        drop(parked);
        drop(file);
        let _ = std::fs::remove_file(path);
    }

    /// Timing only (research/iquv-mem2.md): convolutions of a sparse image
    /// of 2048² with the spectrum on the heap and in a temporary file.
    #[test]
    #[ignore = "timing; run by hand"]
    fn parked_spectrum_timing() {
        let n = 2048usize;
        let mut rng = Rng(5);
        let kernel: Vec<f64> = (0..4 * n * n).map(|_| rng.next() - 0.5).collect();
        let own = Convolver::new(n, &kernel).unwrap();
        let mut parked = Convolver::new(n, &kernel).unwrap();
        drop(kernel);
        let path = std::env::temp_dir().join(format!("snel-timing-{}.tmp", std::process::id()));
        let file = Arc::new(scratch::TempFile::create(path.clone()).unwrap());
        parked.park_spectrum(&file).unwrap();
        let mut model = vec![0.0; n * n];
        for _ in 0..200 {
            let p = (rng.next() * (n * n) as f64) as usize % (n * n);
            model[p] = rng.next() - 0.5;
        }
        let mut out = vec![0.0; n * n];
        let mut buffers = ConvolverBuffers::default();
        let reps = 20;
        let mut time = |c: &Convolver, label: &str| {
            c.apply_into_with(&model, &mut out, &mut buffers);
            let t = std::time::Instant::now();
            for _ in 0..reps {
                c.apply_into_with(&model, &mut out, &mut buffers);
            }
            println!(
                "{label}: {:.1} ms per convolution",
                t.elapsed().as_secs_f64() * 1e3 / reps as f64
            );
        };
        time(&own, "heap");
        time(&parked, "parked");
        time(&own, "heap");
        time(&parked, "parked");
        drop(parked);
        drop(file);
        let _ = std::fs::remove_file(path);
    }

    #[test]
    fn convolver_handles_odd_sides_and_empty_rows() {
        for n in [7usize, 9, 16] {
            let g = Grid { n, cell: 1.0e-4 };
            let s = sampling(90, 40 + n as u64);
            let psf = clean::psf(&s, &g);
            let conv = Convolver::new(n, &double(&psf)).unwrap();
            let mut model = vec![0.0; n * n];
            model[n - 1] = 0.7; // first row only, then an empty stretch
            model[n * n - 1] = -0.4; // last row of an odd side has no partner
            let direct = clean::convolve(&psf, &model);
            for (a, b) in conv.apply(&model).iter().zip(&direct) {
                assert!((a - b).abs() < 1e-12, "side {n}: {a} against {b}");
            }
        }
    }

    /// Issue #157: on a convolver with `f32` transforms, a factor stored as
    /// `f32` gives the bits of the same factor in `f64`, in every mode.
    #[test]
    fn an_f32_factor_gives_the_f64_factors_bits_on_f32_transforms() {
        for n in [9usize, 16] {
            let g = Grid { n, cell: 1.0e-4 };
            let s = sampling(90, 11 + n as u64);
            let psf = clean::psf(&s, &g);
            let wide = Convolver::with_band_in(n, &double(&psf), n + 1, true).unwrap();
            let shape: Vec<f64> = (0..25).map(|i| 1.0 + (i % 7) as f64 / 3.0).collect();
            let (factor, _) = Convolver::real_spectrum(n, 5, &shape).unwrap();
            let single: Vec<f32> = factor.iter().map(|&v| v as f32).collect();
            let x: Vec<f64> = (0..n * n).map(|i| ((i * 37) % 11) as f64 - 5.0).collect();
            let base: Vec<f64> = (0..n * n).map(|i| (i % 5) as f64 * 0.3).collect();
            let mut work = ConvolverBuffers::default();
            for mode in [Combine::Set, Combine::Add, Combine::Sub] {
                let mut want = base.clone();
                wide.apply_combine_with(
                    &x,
                    &mut want,
                    &mut work,
                    Some(Factor::Double(&factor)),
                    mode,
                );
                let mut got = base.clone();
                wide.apply_combine_with(
                    &x,
                    &mut got,
                    &mut work,
                    Some(Factor::Single(&single)),
                    mode,
                );
                assert!(
                    got.iter()
                        .zip(&want)
                        .all(|(a, b)| a.to_bits() == b.to_bits()),
                    "{mode:?}"
                );
            }
        }
    }

    /// research/conv-channel-parallel.md: the in-place and combined forms
    /// give the bits of `apply` followed by the update, with one work space
    /// shared by convolvers of different grids, with and without a factor.
    #[test]
    fn in_place_and_combined_convolutions_are_apply_bit_for_bit() {
        for n in [9usize, 16] {
            let g = Grid { n, cell: 1.0e-4 };
            let s = sampling(90, 7 + n as u64);
            let psf = clean::psf(&s, &g);
            let wide = Convolver::new(n, &double(&psf)).unwrap();
            let shape: Vec<f64> = (0..25).map(|i| 1.0 + (i % 7) as f64).collect();
            let narrow = Convolver::compact(n, 5, &shape).unwrap();
            let (factor, _) = Convolver::real_spectrum(n, 5, &shape).unwrap();
            let x: Vec<f64> = (0..n * n).map(|i| ((i * 37) % 11) as f64 - 5.0).collect();
            let base: Vec<f64> = (0..n * n).map(|i| (i % 5) as f64 * 0.3).collect();
            let mut work = ConvolverBuffers::default();
            for (c, f) in [(&narrow, None), (&wide, None), (&wide, Some(&factor[..]))] {
                let r = match f {
                    None => c.apply(&x),
                    Some(f) => {
                        let mut r = vec![0.0; n * n];
                        c.apply_scaled_into(&x, f, &mut r);
                        r
                    }
                };
                let mut inplace = x.clone();
                c.apply_in_place_with(&mut inplace, &mut work, f);
                assert!(
                    inplace
                        .iter()
                        .zip(&r)
                        .all(|(a, b)| a.to_bits() == b.to_bits())
                );
                for mode in [Combine::Set, Combine::Add, Combine::Sub] {
                    let mut out = base.clone();
                    c.apply_combine_with(&x, &mut out, &mut work, f.map(Factor::Double), mode);
                    for i in 0..n * n {
                        let want = match mode {
                            Combine::Set => r[i],
                            Combine::Add => base[i] + r[i],
                            Combine::Sub => base[i] - r[i],
                        };
                        assert_eq!(out[i].to_bits(), want.to_bits(), "{mode:?} at {i}");
                    }
                }
            }
        }
    }

    /// Issue #412: the needed rows of a row-limited convolution have the
    /// bits of the full one, in both precisions and for odd and even sides;
    /// a pair of rows neither of which is needed keeps what `out` held.
    #[test]
    fn needed_rows_have_the_full_convolutions_bits() {
        for n in [9usize, 16, 17] {
            let shape: Vec<f64> = (0..25).map(|i| 1.0 + (i % 7) as f64).collect();
            let x: Vec<f64> = (0..n * n).map(|i| ((i * 37) % 11) as f64 - 5.0).collect();
            // Row 1 alone, rows 6 and 7, the last row (alone in its pair when
            // n is odd).
            let needed: Vec<bool> = (0..n)
                .map(|y| y == 1 || y == 6 || y == 7 || y == n - 1)
                .collect();
            for single in [false, true] {
                let c = Convolver::compact_in(n, 5, &shape, single).unwrap();
                let full = c.apply(&x);
                let mut work = ConvolverBuffers::default();
                let sentinel = -12345.5;
                let mut out = vec![sentinel; n * n];
                c.apply_rows_into_with(&x, &mut out, &mut work, &needed);
                let mut skipped = 0;
                for y in 0..n {
                    let p = y - y % 2;
                    let written = needed[p..(p + 2).min(n)].iter().any(|&v| v);
                    skipped += !written as usize;
                    for i in y * n..(y + 1) * n {
                        if written {
                            assert_eq!(out[i].to_bits(), full[i].to_bits(), "n {n} {single} {y}");
                        } else {
                            assert_eq!(out[i], sentinel, "n {n} {single} {y}");
                        }
                    }
                }
                assert!(skipped > 0);
            }
        }
    }

    #[test]
    fn tiled_argmax_follows_the_raster_argmax() {
        let mut rng = Rng(21);
        for n in [5, 32, 33, 70] {
            let r: Vec<f64> = (0..n * n).map(|_| rng.next() - 0.5).collect();
            let mut w = Working::new(r.clone(), n, kernels::level(), 32, false);
            assert_eq!(w.argmax().0, clean::argmax_abs(&r).0);
            // A tie across tiles resolves to the lower index.
            let v = 2.0;
            w.r[n * n - 1] = -v;
            w.r[n + 1] = v;
            w.refresh_all();
            assert_eq!(w.argmax().0, n + 1);
        }
    }

    #[test]
    fn exact_steps_audit_and_gap_on_the_direct_measurement() {
        for (seed, patch) in [(3u64, 2usize), (5, 4), (9, 1), (12, 15)] {
            let s = sampling(160, seed);
            let vis = data(&s, seed);
            let m = DftMeasurement {
                sampling: &s,
                grid: GRID,
                vis: &vis,
            };
            let psf = clean::psf(&s, &GRID);
            let beam = Beam::from_double(GRID.n, &double(&psf), patch).unwrap();
            let settings = Settings {
                gain: 0.2,
                threshold: 1e-3,
                max_components: 600,
                max_major: 6,
                audit: true,
                resync_every: 50,
                ..Settings::default()
            };
            let out = run(&m, &beam, &settings, None).unwrap();
            assert!(out.steps.len() > 20, "seed {seed}: {}", out.steps.len());
            let audit = out.audit_max_error.unwrap();
            assert!(audit < 1e-12, "seed {seed}, patch {patch}: audit {audit}");
            for c in &out.cycles {
                assert!(
                    c.gap.abs() <= 1e-11 * c.q_before,
                    "seed {seed}, cycle {}: gap {}",
                    c.index,
                    c.gap
                );
                assert!(c.dq_exact < 0.0 && !c.ascending);
            }
            for t in &out.taus {
                assert!(*t >= settings.tau_min && *t <= 1.0 + 1e-12);
            }
            if patch == GRID.n - 1 {
                assert_eq!(out.f, 0.0);
                assert_eq!(out.correction_terms, 0);
            } else {
                assert!(out.f > 0.0 && out.correction_terms > 0);
            }
        }
    }

    /// The fixture of `long_minor_cycles_do_not_fit_the_beam_error`.
    fn strong_w_field(
        sources: &[(usize, usize, f64)],
    ) -> (
        crate::clean_certified::WgridMeasurement,
        Vec<f64>,
        Vec<f64>,
        Vec<f64>,
    ) {
        use crate::clean_certified::WgridMeasurement;
        use crate::wgridder::Options;
        let mut rng = Rng(2026);
        let (n, cell) = (128usize, 3.0e-4);
        let nvis = 8000;
        let mut uvw = Vec::with_capacity(3 * nvis);
        for _ in 0..nvis {
            uvw.push((rng.next() - 0.5) * 6000.0);
            uvw.push((rng.next() - 0.5) * 6000.0);
            uvw.push((rng.next() - 0.5) * 6000.0);
        }
        let opts = Options {
            flip_v: true,
            flip_w: true,
            ..Options::default()
        };
        let freq = vec![299_792_458.0];
        let wgt = vec![1.0; nvis];
        let empty = vec![Complex::new(0.0, 0.0); nvis];
        let mut truth = vec![0.0; n * n];
        for &(i, j, f) in sources {
            truth[i * n + j] = f;
        }
        let mut m = WgridMeasurement::new(
            uvw.clone(),
            freq.clone(),
            empty,
            wgt.clone(),
            n,
            cell,
            1e-9,
            opts,
        )
        .unwrap();
        m.vis = m.predict(&truth).unwrap();
        for v in &mut m.vis {
            v.re += 0.02 * (rng.next() - 0.5);
            v.im += 0.02 * (rng.next() - 0.5);
        }
        let normalised = vec![1.0 / nvis as f64; nvis];
        (m, uvw, freq, normalised)
    }

    fn strong_w_bound(
        m: &crate::clean_certified::WgridMeasurement,
        uvw: &[f64],
        freq: &[f64],
        wgt: &[f64],
    ) -> (Beam, Vec<f64>, stale_bound::StaleBound) {
        use crate::wgridder::Options;
        let (n, cell) = (128usize, 3.0e-4);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let opts = Options {
            flip_v: true,
            flip_w: true,
            do_wgridding: true,
            ..Options::default()
        };
        let table =
            stale_bound::StaleBound::compute(n, cell, &opts, uvw, freq, wgt, &psf2n, 1e-9, 0)
                .unwrap();
        (beam, psf2n, table)
    }

    /// The table is an upper bound on the true Gram matrix: exact columns from
    /// the gridder, minus the shifted PSF, on a strong w-term. The centre
    /// column vanishes, the diagonal vanishes.
    #[test]
    fn stale_bound_holds_for_exact_columns() {
        let n = 128usize;
        let (m, uvw, freq, wgt) = strong_w_field(&[(14, 20, 1.0)]);
        let (beam, _, table) = strong_w_bound(&m, &uvw, &freq, &wgt);
        assert!(table.delta() > 1e-3, "delta {}", table.delta());
        let w = 2 * n;
        for &(px, py) in &[
            (64, 64),
            (70, 64),
            (10, 12),
            (120, 8),
            (3, 125),
            (127, 127),
            (30, 100),
        ] {
            let j = py * n + px;
            let mut unit = vec![0.0; n * n];
            unit[j] = 1.0;
            let g = m.gram_apply(&unit).unwrap();
            let mut worst = 0.0_f64;
            for qy in 0..n {
                for qx in 0..n {
                    let (dx, dy) = (qx as isize - px as isize, qy as isize - py as isize);
                    let e = (g[qy * n + qx] - beam.at(dx, dy)).abs();
                    worst = worst.max(e);
                    let env =
                        table.envelope[(n as isize + dy) as usize * w + (n as isize + dx) as usize];
                    if dx != 0 || dy != 0 {
                        assert!(e <= env + 1e-7, "({px},{py}) -> ({qx},{qy}): {e} > {env}");
                    } else {
                        assert!(e < 1e-7, "diagonal {e}");
                    }
                }
            }
            if (px, py) == (64, 64) {
                assert!(worst < 1e-7, "centre column {worst}");
            }
            assert!(
                worst <= table.at_pixel(j) + 1e-7,
                "({px},{py}): {worst} > {}",
                table.at_pixel(j)
            );
        }
    }

    /// The certified rule on a strong w-term: the bound holds at every pixel at
    /// the end of every cycle, each cycle descends, and the sky stays within
    /// five thresholds of the default's false flux.
    #[test]
    fn certified_rule_holds_on_a_strong_w_term() {
        let n = 128usize;
        let sources = [
            (14usize, 20usize, 1.0),
            (110, 30, 0.7),
            (25, 105, 0.5),
            (100, 100, 0.3),
            (64, 20, 0.2),
        ];
        let (m, uvw, freq, wgt) = strong_w_field(&sources);
        let (beam, _, table) = strong_w_bound(&m, &uvw, &freq, &wgt);
        let settings = Settings {
            threshold: 2e-3,
            max_components: 40_000,
            max_major: 400,
            ..Settings::default()
        };
        let false_flux = |o: &Outcome| {
            let mut total = 0.0;
            for (p, &c) in o.model.iter().enumerate() {
                let (i, j) = ((p / n) as i64, (p % n) as i64);
                let near = sources
                    .iter()
                    .any(|&(a, b, _)| (i - a as i64).abs() <= 2 && (j - b as i64).abs() <= 2);
                if !near {
                    total += c.abs();
                }
            }
            total
        };
        let base = run(&m, &beam, &settings, None).unwrap();
        for kind in [
            stale_bound::BoundKind::Envelope,
            stale_bound::BoundKind::Radial,
        ] {
            let bound = stale_bound::StopBound::new(&table, kind).unwrap();
            let out = run_with_bound(
                &m,
                &beam,
                &Settings {
                    cycle_stop: CycleStop::Certified { kappa: 0.5 },
                    ..settings
                },
                None,
                Some(&bound),
            )
            .unwrap();
            assert_eq!(out.stop, StopReason::Threshold, "{kind:?}");
            for c in &out.cycles {
                assert_eq!(c.bound_violations, 0, "{kind:?}, cycle {}", c.index);
                assert!(
                    c.stale_linf <= c.bound_linf + 1e-9,
                    "{kind:?}, cycle {}",
                    c.index
                );
                assert!(c.dq_exact < 0.0, "{kind:?}, cycle {}", c.index);
            }
            assert!(
                false_flux(&out) <= false_flux(&base) + 5.0 * settings.threshold,
                "{kind:?}: {} against {}",
                false_flux(&out),
                false_flux(&base)
            );
        }
    }

    /// The counterexample to the measured rule: a batch at the phase centre
    /// measures a stale error of about nothing, because the centre column of
    /// the error is zero, so the next cycle has no stop and runs to the
    /// threshold, where the off-centre sources make the error real. The default's
    /// floor stops it, and the certified rule does not depend on what the last
    /// batch happened to measure.
    #[test]
    fn a_centre_batch_measures_nothing_about_the_next_cycle() {
        let sources = [
            (64usize, 64usize, 100.0),
            (14, 20, 1.0),
            (110, 30, 0.7),
            (25, 105, 0.5),
        ];
        let (m, uvw, freq, wgt) = strong_w_field(&sources);
        let (beam, _, table) = strong_w_bound(&m, &uvw, &freq, &wgt);
        let settings = Settings {
            threshold: 2e-3,
            max_components: 40_000,
            max_major: 400,
            ..Settings::default()
        };
        let no_floor = Settings {
            cycle_stop: CycleStop::MeasuredStale {
                rho: 1.0,
                g: 0.95,
                floor: 0.0,
            },
            ..settings
        };
        let out = run(&m, &beam, &no_floor, None).unwrap();
        let first = &out.cycles[0];
        let second = &out.cycles[1];
        let measured = first.stale_linf / first.abs_flux;
        assert!(measured < 1e-7, "first batch measures {measured}");
        let next = second.stale_linf / second.abs_flux;
        assert!(next > 100.0 * measured, "{next} against {measured}");
        assert_ne!(second.stop, MinorStop::PeakRule);
        // The default's floor gives that cycle a stop.
        let floored = run(&m, &beam, &settings, None).unwrap();
        assert_eq!(floored.cycles[1].stop, MinorStop::PeakRule);
        // The rule that uses the bound stops long before the threshold.
        let bound = stale_bound::StopBound::new(&table, stale_bound::BoundKind::Envelope).unwrap();
        let certified = run_with_bound(
            &m,
            &beam,
            &Settings {
                cycle_stop: CycleStop::Certified { kappa: 0.5 },
                ..settings
            },
            None,
            Some(&bound),
        )
        .unwrap();
        for c in &certified.cycles {
            assert_eq!(c.bound_violations, 0, "cycle {}", c.index);
        }
        assert!(
            certified.cycles[1].stop == MinorStop::PeakRule
                || certified.cycles[0].stop == MinorStop::PeakRule
        );
    }

    /// The close-to-threshold stop (research/gemclean-stop28.md) cuts the
    /// default run after the first major cycle whose exact peak is below
    /// `(1 + ε) T`: the cycles before it, and the model, are the default's.
    #[test]
    fn subminor_set_level_and_window() {
        // radler's findPeakPositions (>= the level, inside the mask),
        // firstThreshold, first-max picks and the image-sized PSF window.
        let r = [0.5, -2.0, 1.0, 2.0];
        assert_eq!(subminor_set(&r, None, 1.0), vec![false, true, true, true]);
        let m = [true, true, false, true];
        assert_eq!(
            subminor_set(&r, Some(&m), 1.0),
            vec![false, true, false, true]
        );
        assert_eq!(
            subminor_level(0.1, CycleStop::PeakFraction(0.75), -2.0),
            0.5
        );
        assert_eq!(subminor_level(0.5, CycleStop::PeakFraction(0.8), 2.0), 0.5);
        assert_eq!(subminor_level(0.1, CycleStop::Threshold, 2.0), 0.1);
        let n = 8;
        let psf: Vec<f64> = (0..4 * n * n)
            .map(|i| {
                let (x, y) = (
                    (i % (2 * n)) as f64 - n as f64,
                    (i / (2 * n)) as f64 - n as f64,
                );
                1.0 / (1.0 + x * x + y * y)
            })
            .collect();
        let beam = Beam::from_double(n, &psf, 2).unwrap();
        let set = vec![true; n * n];
        let mut img = vec![0.0; n * n];
        img[3] = -2.0;
        img[5] = 2.0;
        let mut t = SubMinor::new(&set, &[&img], n);
        // equal |values|: the first in row-major order, with its sign
        let (p, v, _) = t.argmax(&[1.0]);
        assert_eq!((p, v), (3, -2.0));
        // every offset inside [-n/2, n/2) is subtracted,
        // the others are left for the major cycle
        t.subtract(0, &[&beam], &[1.0]);
        for (slot, &j) in t.px.iter().enumerate() {
            let (dx, dy) = ((j % n) as isize, (j / n) as isize);
            let inside = dx < (n / 2) as isize && dy < (n / 2) as isize;
            let expect = img[j] - if inside { beam.at(dx, dy) } else { 0.0 };
            assert_eq!(t.value(0, slot), expect, "{dx} {dy}");
        }
    }

    #[test]
    fn stop_tolerance_cuts_the_default_run() {
        let sources = [(40usize, 70usize, 1.0), (90, 30, 0.6), (20, 100, 0.3)];
        let (m, uvw, freq, wgt) = strong_w_field(&sources);
        let (beam, _, _) = strong_w_bound(&m, &uvw, &freq, &wgt);
        let t = 2e-3;
        let settings = Settings {
            threshold: t,
            max_components: 40_000,
            max_major: 400,
            ..Settings::default()
        };
        let exact = run(&m, &beam, &settings, None).unwrap();
        assert_eq!(exact.stop, StopReason::Threshold);
        let k = exact.cycles.len() - 1;
        assert!(k >= 1, "the default needs at least two cycles here");
        let last = exact.cycles[k].peak_start;
        assert!(exact.cycles[..k].iter().all(|c| c.peak_start > last));
        // ε = 0 is the exact stop.
        let zero = run(
            &m,
            &beam,
            &Settings {
                stop_tolerance: 0.0,
                ..settings
            },
            None,
        )
        .unwrap();
        assert_eq!(zero.model, exact.model);
        assert_eq!(zero.cycles.len(), exact.cycles.len());
        // Just above the last cycle's starting peak: that cycle is not run.
        let eps = last / t - 1.0 + 1e-9;
        let cut = run(
            &m,
            &beam,
            &Settings {
                stop_tolerance: eps,
                ..settings
            },
            None,
        )
        .unwrap();
        assert_eq!(cut.stop, StopReason::Threshold);
        assert_eq!(cut.cycles.len(), k);
        let taken: usize = exact.cycles[..k].iter().map(|c| c.components).sum();
        assert_eq!(cut.steps.len(), taken);
        for (a, b) in cut.steps.iter().zip(&exact.steps) {
            assert_eq!((a.pixel, a.peak), (b.pixel, b.peak));
        }
        let peak = cut.residual.iter().fold(0.0_f64, |p, v| p.max(v.abs()));
        assert!(peak >= t && peak < (1.0 + eps) * t, "{peak}");
        // Just below it: the run is the default's.
        let below = last / t - 1.0 - 1e-9;
        let same = run(
            &m,
            &beam,
            &Settings {
                stop_tolerance: below,
                ..settings
            },
            None,
        )
        .unwrap();
        assert_eq!(same.model, exact.model);
        // A negative tolerance is refused.
        assert!(
            run(
                &m,
                &beam,
                &Settings {
                    stop_tolerance: -0.1,
                    ..settings
                },
                None
            )
            .is_err()
        );
    }

    /// The regression test of the long minor cycle (found on the benchmark's
    /// S1 at `0d804e4`): the phase-centre beam is not the Gram matrix off
    /// centre when the w-term matters, a cycle run down to the threshold fits
    /// that error with false components, and the misfit gap does not show it.
    /// The default hands back on the exact peak, stays close to the many-cycle
    /// reference and spends no cycle's budget.
    #[test]
    fn long_minor_cycles_do_not_fit_the_beam_error() {
        use crate::clean_certified::WgridMeasurement;
        use crate::wgridder::Options;
        let mut rng = Rng(2026);
        let (n, cell) = (128usize, 3.0e-4);
        let nvis = 8000;
        let mut uvw = Vec::with_capacity(3 * nvis);
        for _ in 0..nvis {
            uvw.push((rng.next() - 0.5) * 6000.0);
            uvw.push((rng.next() - 0.5) * 6000.0);
            uvw.push((rng.next() - 0.5) * 6000.0);
        }
        let opts = Options {
            flip_v: true,
            flip_w: true,
            ..Options::default()
        };
        let freq = vec![299_792_458.0];
        let wgt = vec![1.0; nvis];
        let empty = vec![Complex::new(0.0, 0.0); nvis];
        let mut truth = vec![0.0; n * n];
        let sources = [
            (14usize, 20usize, 1.0),
            (110, 30, 0.7),
            (25, 105, 0.5),
            (100, 100, 0.3),
            (64, 20, 0.2),
        ];
        for &(i, j, f) in &sources {
            truth[i * n + j] = f;
        }
        let mut m = WgridMeasurement::new(uvw, freq, empty, wgt, n, cell, 1e-9, opts).unwrap();
        m.vis = m.predict(&truth).unwrap();
        for v in &mut m.vis {
            v.re += 0.02 * (rng.next() - 0.5);
            v.im += 0.02 * (rng.next() - 0.5);
        }
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 16).unwrap();
        let false_flux = |o: &Outcome| {
            let mut total = 0.0;
            for (p, &c) in o.model.iter().enumerate() {
                let (i, j) = ((p / n) as i64, (p % n) as i64);
                let near = sources
                    .iter()
                    .any(|&(a, b, _)| (i - a as i64).abs() <= 2 && (j - b as i64).abs() <= 2);
                if !near {
                    total += c.abs();
                }
            }
            total
        };
        let settings = Settings {
            threshold: 2e-3,
            max_components: 40_000,
            max_major: 400,
            ..Settings::default()
        };
        let run_with = |cycle_stop: CycleStop| {
            run(
                &m,
                &beam,
                &Settings {
                    cycle_stop,
                    ..settings
                },
                None,
            )
            .unwrap()
        };
        let reference = run_with(CycleStop::PeakFraction(0.3));
        let default = run(&m, &beam, &settings, None).unwrap();
        let long = run_with(CycleStop::Threshold);
        let (r, d, l) = (
            false_flux(&reference),
            false_flux(&default),
            false_flux(&long),
        );
        assert_eq!(default.stop, StopReason::Threshold);
        // Within five thresholds of the many-cycle reference, whose few pixels
        // of false flux here round to nothing.
        assert!(
            d <= 2.0 * r + 5.0 * settings.threshold,
            "default {d} against the reference {r}"
        );
        assert!(
            l > 2.0 * d,
            "the long cycle {l} against the default {d}: not vacuous"
        );
        assert!(default.cycles.len() >= 3);
        // A floor that binds ends later cycles early, so it takes more of them.
        let floored = run_with(CycleStop::MeasuredStale {
            rho: 1.0,
            g: 0.95,
            floor: 0.5,
        });
        assert_eq!(floored.stop, StopReason::Threshold);
        assert!(floored.cycles.len() > default.cycles.len());
    }

    /// A parked exterior holds no bytes and comes back with every value's
    /// bits, stored wide or narrow (research/iquv-memory.md).
    #[test]
    fn parked_exterior_comes_back_with_its_bits() {
        let s = sampling(160, 17);
        let wide = double(&clean::psf(&s, &GRID));
        let narrow: Vec<f64> = wide.iter().map(|&x| x as f32 as f64).collect();
        let path = scratch::temp_path(Some(&std::env::temp_dir()), "exterior-test", "beam");
        let file = Arc::new(scratch::TempFile::create(path).unwrap());
        let n = GRID.n as isize;
        for psf in [&wide, &narrow] {
            let mut beam = Beam::from_double(GRID.n, psf, 5).unwrap();
            let bits = |b: &Beam| -> Vec<u64> {
                let mut v = Vec::new();
                for dy in 1 - n..n {
                    for dx in 1 - n..n {
                        v.push(b.at(dx, dy).to_bits());
                    }
                }
                v
            };
            let (want, held) = (bits(&beam), beam.exterior.bytes());
            assert!(held > 0);
            beam.park_exterior(&file).unwrap();
            assert_eq!(beam.exterior.bytes(), 0);
            beam.unpark_exterior().unwrap();
            assert_eq!(beam.exterior.bytes(), held);
            assert_eq!(bits(&beam), want);
        }
    }

    /// The bounds only postpone rescans: the picks and values of the lazy
    /// tile maxima are those of the eager rescans, whatever the tile size.
    #[test]
    fn lazy_bounds_keep_the_picks_bit_identical() {
        let s = sampling(160, 17);
        let vis = data(&s, 17);
        let m = DftMeasurement {
            sampling: &s,
            grid: GRID,
            vis: &vis,
        };
        let psf = clean::psf(&s, &GRID);
        let beam = Beam::from_double(GRID.n, &double(&psf), 5).unwrap();
        let base = Settings {
            threshold: 1e-3,
            max_components: 500,
            cycle_stop: CycleStop::Threshold,
            ..Settings::default()
        };
        let reference = run(
            &m,
            &beam,
            &Settings {
                lazy_bounds: false,
                tile: 4,
                ..base
            },
            None,
        )
        .unwrap();
        assert!(reference.steps.len() > 50);
        for (lazy_bounds, tile) in [(true, 2), (true, 4), (true, 16), (false, 8)] {
            let out = run(
                &m,
                &beam,
                &Settings {
                    lazy_bounds,
                    tile,
                    ..base
                },
                None,
            )
            .unwrap();
            assert_eq!(out.steps.len(), reference.steps.len());
            for (a, b) in out.steps.iter().zip(&reference.steps) {
                assert_eq!(a.pixel, b.pixel);
                assert_eq!(a.peak.to_bits(), b.peak.to_bits());
            }
            assert_eq!(out.model, reference.model);
        }
    }

    /// Issue #56: the progress lines only read; a run with them on is bit-identical.
    #[test]
    fn progress_lines_change_nothing() {
        let s = sampling(160, 23);
        let vis = data(&s, 23);
        let m = DftMeasurement {
            sampling: &s,
            grid: GRID,
            vis: &vis,
        };
        let psf = clean::psf(&s, &GRID);
        let beam = Beam::from_double(GRID.n, &double(&psf), 5).unwrap();
        let settings = Settings {
            threshold: 1e-3,
            max_components: 400,
            ..Settings::default()
        };
        let off = run(&m, &beam, &settings, None).unwrap();
        set_progress(true);
        let on = run(&m, &beam, &settings, None);
        set_progress(false);
        let on = on.unwrap();
        assert_eq!(on.steps.len(), off.steps.len());
        assert_eq!(on.cycles.len(), off.cycles.len());
        for (a, b) in on.steps.iter().zip(&off.steps) {
            assert_eq!(a.pixel, b.pixel);
            assert_eq!(a.peak.to_bits(), b.peak.to_bits());
        }
        assert_eq!(on.model, off.model);
    }

    #[test]
    fn simd_and_scalar_runs_agree() {
        let s = sampling(160, 31);
        let vis = data(&s, 31);
        let m = DftMeasurement {
            sampling: &s,
            grid: GRID,
            vis: &vis,
        };
        let psf = clean::psf(&s, &GRID);
        let beam = Beam::from_double(GRID.n, &double(&psf), 3).unwrap();
        let mut settings = Settings {
            threshold: 1e-3,
            max_components: 300,
            ..Settings::default()
        };
        settings.level = Some(Level::Scalar);
        let a = run(&m, &beam, &settings, None).unwrap();
        settings.level = Some(kernels::detected());
        let b = run(&m, &beam, &settings, None).unwrap();
        assert_eq!(a.steps.len(), b.steps.len());
        for (x, y) in a.steps.iter().zip(&b.steps) {
            assert_eq!(x.pixel, y.pixel);
            assert!((x.peak - y.peak).abs() <= 1e-12 * x.peak.abs().max(1e-3));
        }
    }

    #[test]
    fn gaussian_fit_recovers_a_rotated_beam() {
        let n = 40;
        let truth = RestoringBeam::from_quadratic(0.05, 0.03, 0.012, 0);
        let mut psf = truth.kernel_double(n);
        let fit = fit_restoring_beam(n, &psf, truth.minor);
        assert!((fit.a - truth.a).abs() < 1e-10);
        assert!((fit.b - truth.b).abs() < 1e-10);
        assert!((fit.c - truth.c).abs() < 1e-10);
        assert!((fit.major - truth.major).abs() < 1e-8 && fit.major > fit.minor);
        assert!((fit.pa - truth.pa).abs() < 1e-8);
        // A beam elongated along +Y (north) has PA 0; along X, ±90°.
        let north = RestoringBeam::from_quadratic(0.1, 0.0, 0.01, 0);
        assert!(north.pa.abs() < 1e-12);
        let east = RestoringBeam::from_quadratic(0.01, 0.0, 0.1, 0);
        assert!((east.pa.abs() - std::f64::consts::FRAC_PI_2).abs() < 1e-12);
        // Elongated towards −X when going +Y (north-east): positive PA.
        let ne = RestoringBeam::from_quadratic(0.05, 0.08, 0.05, 0);
        assert!(
            (ne.pa - std::f64::consts::FRAC_PI_4).abs() < 1e-12,
            "{}",
            ne.pa
        );
        // As WSClean's binary, only X ≥ 0 and Y ≥ 0 from the peak enter the fit.
        for r in 0..2 * n {
            for c in 0..2 * n {
                if r < n || c < n {
                    psf[r * 2 * n + c] *= 0.5;
                }
            }
        }
        let same = fit_restoring_beam(n, &psf, truth.minor);
        assert!((same.a - fit.a).abs() < 1e-12 && (same.b - fit.b).abs() < 1e-12);
        // A small estimate: the box (10 estimates, even) is regrown to 10
        // fitted majors and the beam still comes out.
        let n2 = 256;
        let wide = RestoringBeam::from_quadratic(0.02, -0.01, 0.006, 0);
        let fit2 = fit_restoring_beam(n2, &wide.kernel_double(n2), 1.0);
        assert!(
            (fit2.major / wide.major - 1.0).abs() < 1e-9,
            "{} {}",
            fit2.major,
            wide.major
        );
        assert!((fit2.minor / wide.minor - 1.0).abs() < 1e-9);
        assert!((fit2.pa - wide.pa).abs() < 1e-9);
        assert_eq!(beam_fit_estimate(None, 2.0, 0.0), 1.0);
        assert_eq!(beam_fit_estimate(Some(5.0), 2.0, 0.0), 2.5);
        assert_eq!(beam_fit_estimate(Some(5.0), 2.0, 8.0), 4.0);
        // Restoring a point gives the flux at its pixel.
        let mut model = vec![0.0; n * n];
        model[7 * n + 30] = 2.5;
        let restored = restore(n, &model, &vec![0.0; n * n], &fit);
        assert!((restored[7 * n + 30] - 2.5).abs() < 1e-10);
    }

    /// A source east and north of the phase centre, with visibilities of the
    /// MS's positive Fourier phase `exp(+2πi (u l + v m + w (n − 1)))` (as
    /// `predict.rs` states), lands where the FITS WCS puts it: `CDELT1 < 0`
    /// means east is towards smaller FITS `x`.
    #[test]
    fn flips_put_a_source_where_the_wcs_says() {
        use crate::clean_certified::WgridMeasurement;
        use crate::wgridder::Options;
        let mut rng = Rng(99);
        let (n, cell) = (64usize, 1.0e-4);
        let (dx, dy) = (10.0, 5.0);
        let (l, m) = (dx * cell, dy * cell);
        let nn = (1.0f64 - l * l - m * m).sqrt();
        let mut uvw = Vec::new();
        let mut vis = Vec::new();
        for _ in 0..4000 {
            let (u, v, w) = (
                (rng.next() - 0.5) * 8000.0,
                (rng.next() - 0.5) * 8000.0,
                (rng.next() - 0.5) * 2000.0,
            );
            uvw.extend_from_slice(&[u, v, w]);
            let phase = 2.0 * std::f64::consts::PI * (u * l + v * m + w * (nn - 1.0));
            vis.push(Complex::new(phase.cos(), phase.sin()));
        }
        let opts = Options {
            flip_v: true,
            flip_w: true,
            ..Options::default()
        };
        let wgt = vec![1.0; 4000];
        let meas =
            WgridMeasurement::new(uvw, vec![299_792_458.0], vis, wgt, n, cell, 1e-9, opts).unwrap();
        let (dirty, _) = meas.residual(&vec![0.0; n * n]).unwrap();
        let fits_image = fits::gridder_to_fits(n, &dirty);
        let (p, value) = clean::argmax_abs(&fits_image);
        let (x, y) = (p % n, p / n);
        assert!(value > 0.9, "peak {value}");
        assert_eq!((x, y), (n / 2 - 10, n / 2 + 5));
    }

    #[test]
    fn mad_sigma_of_a_known_sample() {
        let x: Vec<f64> = (0..101).map(|i| i as f64).collect();
        // median 50, deviations 0..50 with median 25.
        assert!((mad_sigma(&x) - 1.4826 * 25.0).abs() < 1e-12);
    }
}
