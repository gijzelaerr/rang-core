// SPDX-License-Identifier: GPL-3.0-or-later AND LGPL-3.0-only
//! Multiscale CLEAN for gemclean: WSClean 3.7's `-multiscale`, radler's
//! `MultiScaleAlgorithm` with its sub-minor loop (`research/g5-multiscale.md`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//! Parts follow radler 76fe4474 (LGPL-3.0-only, `// SPDX-License-Identifier:
//! LGPL-3.0-only` in each file read), conveyed under the GPL, version 3, as
//! LGPL-3.0 section 2(b) allows: notice in THIRD-PARTY-NOTICES.txt.
//!
//! What follows radler (`cpp/algorithms/multiscale_algorithm.cc`,
//! `subminor_loop.cc`, `multiscale/multiscale_transforms.h`, WSClean `v3.7`,
//! radler `76fe447`):
//!
//! - **Scales.** Without a list: 0, then `4b, 8b, …` below half the image side,
//!   `b` the theoretic beam (`1 / max |uvw|/λ`) in pixels, at most
//!   `max_scales` of them (`InitializeScales`). A list is sorted, duplicates kept.
//! - **Shapes.** The tapered quadratic (a Hann-windowed `1 − r²/s²` on
//!   `2⌈s/2⌉ + 1` pixels) or a Gaussian of `σ = 3s/16` on a 12σ box capped at the
//!   image side, both normalised to unit sum (`MakeShapeFunction`).
//! - **Bias and gain.** `bias = scale_bias^(−log2(s / 2b))` (1 for scale 0 or a
//!   single scale); the component gain is `gain / psf_peak(s)`, the peak of the
//!   integrated PSF convolved with the shape (`ConvolvePsfs`).
//! - **The minor loop** (`ExecuteMajorIteration`): every scale active at the
//!   start of a major cycle; the scale with the largest `|peak · bias|` of the
//!   scale-convolved integrated residual (border `⌈s/2⌉`) is chosen; a sub-minor
//!   loop at that scale runs on the pixels whose convolved integrated value is at
//!   least `max(peak·bias·(1 − sub_minor_gain), level) / bias`, with the
//!   twice-convolved `n × n` PSF and the component values `gain_s ·` each
//!   channel's convolved residual at the pick (spectrally fitted when asked);
//!   then the scale-convolved components join the model, scales are activated
//!   or deactivated (`ActivateScales`) and the peaks found again. The countdown
//!   of `max(8, 3·scales/2)` sub-minor loops near the level, and radler's
//!   divergence limit (4), are kept.
//!
//! What is gemclean's, not radler's:
//!
//! - **The residual after each sub-minor loop is exact for the image-domain
//!   beam**: `r̃ = r_major − B (m − m_major)` with each channel's `2n` beam (one
//!   FFT pair per channel), where radler subtracts the components convolved with
//!   the `n × n` PSF on a padded grid (`CorrectResidualDirty`). The predicted
//!   misfit change of a cycle is `−½ Σ a_k ⟨Δ_k, r_k + r̃_k⟩`, exact for that beam.
//! - **Convolutions with a shape are linear** (zero outside the image), where
//!   radler's `MultiScaleTransforms::Transform` is circular on the `n × n` image.
//!   The model is the shape-convolved components cut at the image edge, and the
//!   residual is updated with exactly that model.
//! - **The level at which a cycle hands back** is gemclean's [`CycleStop`] rule
//!   applied to the biased peak: `PeakFraction(g)` is WSClean's `-mgain`;
//!   `MeasuredStale` ends a later cycle at `max(ρ δ Σ|c|, floor · first peak)`,
//!   with `δ` measured by the previous major cycle as in [`super::run`]. The
//!   level is read at the start of every sub-minor loop.
//! - A major cycle starts only while the largest biased peak over all scales
//!   is at least the threshold; a cycle that cleans nothing ends the run.
//! - Arithmetic is `f64` throughout (radler's is `f32`).

use super::joined::Joined;
use super::spectral::PolynomialFit;
use super::{
    Beam, Combine, Convolver, ConvolverBuffers, Cycle, CycleStop, Factor, MinorStop, Outcome,
    Resyncs, Settings, StopReason, Timings, Work, effective_threshold, kernels, memory,
};
use crate::clean::CleanStep;
use crate::clean_certified::Measurement;
use rayon::prelude::*;
use std::time::Instant;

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

/// The shape function of the scales (`-multiscale-shape`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Shape {
    /// radler's default: `tapered-quadratic`.
    TaperedQuadratic,
    Gaussian,
}

impl Shape {
    pub fn name(&self) -> &'static str {
        match self {
            Shape::TaperedQuadratic => "tapered-quadratic",
            Shape::Gaussian => "gaussian",
        }
    }
}

/// How the minor loop's resync runs (research/p10-fourier-minor.md): per loop
/// in two convolutions, or as one Fourier product per channel. The same image
/// up to rounding.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum FourierResync {
    /// The default: the Fourier resync where it is exact, else the per-loop
    /// resync with a logged line.
    #[default]
    Auto,
    /// `-multiscale-fourier-resync`: an error where it is not exact.
    On,
    /// `-no-multiscale-fourier-resync`.
    Off,
}

/// WSClean's multiscale options, with its defaults.
/// The smallest scale `-no-negative-from-scale` makes positive (issue #419).
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum ScaleBound {
    /// In pixels, as `-multiscale-scales`.
    Pixels(f64),
    /// In beams: multiples of the theoretic beam size in pixels that the
    /// automatic scales are built from (`4beams`).
    Beams(f64),
}

impl ScaleBound {
    /// Parses `S` (pixels) or `Sbeams`.
    pub fn parse(text: &str) -> Result<ScaleBound, String> {
        let (number, beams) = match text.strip_suffix("beams") {
            Some(t) => (t, true),
            None => (text, false),
        };
        let v: f64 = number
            .parse()
            .map_err(|_| format!("-no-negative-from-scale: not a scale: {text}"))?;
        let b = if beams {
            ScaleBound::Beams(v)
        } else {
            ScaleBound::Pixels(v)
        };
        if !b.valid() {
            return Err("-no-negative-from-scale must be positive".into());
        }
        Ok(b)
    }

    fn valid(self) -> bool {
        let v = match self {
            ScaleBound::Pixels(v) | ScaleBound::Beams(v) => v,
        };
        v > 0.0 && v.is_finite()
    }

    /// The bound in pixels, for a beam of `beam` pixels.
    pub fn pixels(self, beam: f64) -> f64 {
        match self {
            ScaleBound::Pixels(v) => v,
            ScaleBound::Beams(v) => v * beam,
        }
    }

    /// As given on the command line.
    pub fn text(self) -> String {
        match self {
            ScaleBound::Pixels(v) => format!("{v}"),
            ScaleBound::Beams(v) => format!("{v}beams"),
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct MultiscaleSettings {
    /// `-multiscale-scales` in pixels; empty: the automatic scales.
    pub scales: Vec<f64>,
    /// `-multiscale-max-scales` (0: as many as fit).
    pub max_scales: usize,
    /// `-multiscale-scale-bias` (0.6).
    pub scale_bias: f64,
    /// `-multiscale-shape`.
    pub shape: Shape,
    /// `-multiscale-gain`: how far a sub-minor loop takes its scale's peak
    /// down, as a fraction (0.2). Not the component gain.
    pub sub_minor_gain: f64,
    /// radler's `divergence_limit` (4; 0: off).
    pub divergence_limit: f64,
    /// `false` with `-no-negative`: radler's `allow_negative_components =
    /// false` (signed peaks, positions at or above the threshold, the signed
    /// sub-minor maximum).
    pub allow_negative: bool,
    /// `-no-negative-from-scale` (issue #419, research/no-negative-scale-419.md):
    /// scales at least this large work as under `-no-negative`, the smaller
    /// ones and scale 0 stay signed. None: every scale as `allow_negative`
    /// says (the default).
    pub positive_from: Option<ScaleBound>,
    /// Bytes the shape convolvers and the twice-convolved PSFs may hold
    /// together, half each (`-multiscale-cache-gb`, or set from the memory
    /// left by `gemclean`, research/run-speed.md); None: [`CACHE_BYTES`]
    /// each. A rebuilt convolver or PSF has the same bits, so this changes
    /// no image, only how often they are rebuilt.
    pub cache: Option<usize>,
    /// `-multiscale-fourier-resync` (GeMClean's, research/p10-fourier-minor.md):
    /// the resync as one `2n` FFT pair per channel with the beam's and the
    /// shape's spectra, the model built once per major cycle. The same image
    /// up to rounding; on by default where it is exact.
    pub fourier_resync: FourierResync,
    /// `-multiscale-trace`: a line of JSON per sub-minor loop in this file
    /// (research/speed-research-2.md, section 8). The images are the same;
    /// the run takes longer, so its timings are not those of a plain run.
    pub trace: Option<std::path::PathBuf>,
    /// `-multiscale-single`: the shape convolvers (and the beams the caller
    /// made, [`Beam::convolving_in`]) transform in `f32` and the
    /// twice-convolved PSFs are held in `f32`; every image, the sub-minor
    /// loop's arithmetic and the major cycles stay `f64`
    /// (research/speed-research-2.md, N3). Not the same bytes.
    pub single: bool,
    /// `-fits-mask-scales`: with a FITS mask, a scale's components are placed
    /// only where its whole shape lies inside the mask (the mask eroded by
    /// the shape's half-width), so the model has no flux outside the mask.
    /// Without it the mask confines the centres only (radler's rule).
    pub mask_bounds_scales: bool,
    /// Bytes the caches and the loop's working images may hold together:
    /// what `-memory-limit` leaves above the resident memory when the loop
    /// starts, the loop's images ([`loop_bytes`]) and the major cycle's work
    /// space (research/gemclean-memlimit.md, section 8). The channels run at
    /// once only as far as their lanes fit beside the caches
    /// ([`channels_at_once`]); fewer at once change no value. None: all at once.
    pub budget: Option<usize>,
    /// `-minor-psf n` (issue #158, research/minor-psf-158.md): the caller
    /// made the beams from radler's image-size window of the PSF
    /// ([`Beam::convolving_window_in`]), so the Fourier resync updates the
    /// maps as radler's `CorrectResidualDirty` does, not exactly. Opt-in; the
    /// major cycles stay exact.
    pub minor_psf_n: bool,
}

impl Default for MultiscaleSettings {
    fn default() -> MultiscaleSettings {
        MultiscaleSettings {
            scales: Vec::new(),
            max_scales: 0,
            scale_bias: 0.6,
            shape: Shape::TaperedQuadratic,
            sub_minor_gain: 0.2,
            divergence_limit: 4.0,
            allow_negative: true,
            positive_from: None,
            cache: None,
            fourier_resync: FourierResync::Auto,
            trace: None,
            single: false,
            mask_bounds_scales: false,
            budget: None,
            minor_psf_n: false,
        }
    }
}

impl MultiscaleSettings {
    /// Whether the run uses the Fourier resync as far as the settings say: not
    /// with a Gaussian shape, whose box is wider than its scale's border. The
    /// caches are sized on this where the scales are not known; a kernel wider
    /// than its border is seen by [`resolve_fourier`], which the loop and the
    /// memory estimate ask.
    pub fn uses_fourier(&self) -> bool {
        match self.fourier_resync {
            FourierResync::Auto => self.shape == Shape::TaperedQuadratic,
            FourierResync::On => true,
            FourierResync::Off => false,
        }
    }

    /// The settings with the resync decided ([`resolve_fourier`]).
    pub fn with_fourier(&self, fourier: bool) -> MultiscaleSettings {
        MultiscaleSettings {
            fourier_resync: if fourier {
                FourierResync::On
            } else {
                FourierResync::Off
            },
            ..self.clone()
        }
    }
}

/// Whether this run uses the Fourier resync, given its `scales` (the scale and
/// its kernel's side, in pixels): a component's shape must stay inside the image,
/// so a kernel's half-width may not pass its scale's border
/// (research/p10-fourier-minor.md, section 2). Where it does, the default keeps
/// the per-loop resync and gives the line to log; the explicit option is an
/// error.
pub fn resolve_fourier(
    ms: &MultiscaleSettings,
    scales: impl IntoIterator<Item = (f64, usize)>,
) -> Result<(bool, Option<String>), String> {
    if ms.fourier_resync == FourierResync::Off {
        return Ok((false, None));
    }
    let reason = if ms.shape != Shape::TaperedQuadratic {
        Some(
            "it needs the tapered-quadratic shape (a Gaussian's box is wider than its scale's border)"
                .to_string(),
        )
    } else {
        scales
            .into_iter()
            .find(|&(scale, side)| side / 2 > (scale * 0.5).ceil() as usize)
            .map(|(scale, side)| {
                format!("the scale {scale} has a kernel of {side} pixels, wider than its border")
            })
    };
    match reason {
        None => Ok((true, None)),
        Some(r) if ms.fourier_resync == FourierResync::On => Err(format!(
            "-multiscale-fourier-resync: {r} (research/p10-fourier-minor.md)"
        )),
        Some(r) => Ok((
            false,
            Some(format!(
                "multiscale: the Fourier resync does not apply, the per-loop resync is used: {r}"
            )),
        )),
    }
}

/// radler's shape function for `scale` pixels: the side `k` (odd) and the
/// `k × k` values, normalised to unit sum (`MakeShapeFunction`); `max_side`
/// caps a Gaussian's box (the image side).
///
/// The arithmetic is radler's `float` (`f32`) where radler's is, the sum
/// accumulated in order, so that the kernel has radler's values (post hoc,
/// research/g5-multiscale.md: an `f64` kernel moved the PSF peak of the
/// 922-pixel scale by 3e-4, the size of radler's `f32` sum error).
pub fn shape_function(scale: f64, max_side: usize, shape: Shape) -> (usize, Vec<f64>) {
    // radler passes the scale as `float`.
    let scale = f64::from(scale as f32);
    match shape {
        Shape::TaperedQuadratic => {
            let k = ((scale * 0.5).ceil() * 2.0) as usize + 1;
            if scale == 0.0 {
                let mut v = vec![0.0; k * k];
                v[0] = 1.0;
                return (k, v);
            }
            let mut v = vec![0.0_f32; k * k];
            let mut sum = 0.0_f32;
            let hann = |r: f32| -> f32 {
                if f64::from(r) * 2.0 <= (k + 1) as f64 {
                    (0.5 * (1.0
                        + (2.0 * std::f64::consts::PI * f64::from(r) / (k + 1) as f64).cos()))
                        as f32
                } else {
                    0.0
                }
            };
            let quadratic = |q: f32| -> f32 {
                if q < 1.0 {
                    (1.0 - f64::from(q) * f64::from(q)) as f32
                } else {
                    0.0
                }
            };
            for y in 0..k {
                let dy = (y as f64 - 0.5 * (k as f64 - 1.0)) as f32;
                let dydy = dy * dy;
                for x in 0..k {
                    let dx = (x as f64 - 0.5 * (k as f64 - 1.0)) as f32;
                    let r = (dx * dx + dydy).sqrt();
                    let value = hann(r) * quadratic((f64::from(r) / scale) as f32);
                    v[y * k + x] = value;
                    sum += value;
                }
            }
            let norm = (1.0 / f64::from(sum)) as f32;
            (k, v.iter().map(|&x| f64::from(x * norm)).collect())
        }
        Shape::Gaussian => {
            let mut sigma = (scale * (3.0 / 16.0)) as f32;
            let mut k = ((f64::from(sigma) * 12.0 / 2.0).ceil() as usize) * 2 + 1;
            if k > max_side {
                k = max_side;
                if k.is_multiple_of(2) && k > 0 {
                    k -= 1;
                }
            }
            if k < 1 {
                k = 1;
            }
            if sigma == 0.0 {
                sigma = 1.0;
                k = 1;
            }
            let mu = (k / 2) as f32;
            let two_s2 = (2.0 * f64::from(sigma) * f64::from(sigma)) as f32;
            let g: Vec<f32> = (0..k)
                .map(|i| {
                    let d = i as f32 - mu;
                    (-d * d / two_s2).exp()
                })
                .collect();
            let mut v = vec![0.0_f32; k * k];
            let mut sum = 0.0_f32;
            for y in 0..k {
                for x in 0..k {
                    v[y * k + x] = g[x] * g[y];
                    sum += v[y * k + x];
                }
            }
            let norm = (1.0 / f64::from(sum)) as f32;
            (k, v.iter().map(|&x| f64::from(x * norm)).collect())
        }
    }
}

/// The largest squared distance from a shape's centre to a nonzero element
/// of its kernel: `-fits-mask-scales` keeps a centre this far from every
/// pixel outside the mask.
fn support_radius_squared(sc: &Scale) -> f64 {
    let (side, c) = (sc.kernel_side, (sc.kernel_side / 2) as isize);
    let mut r2 = 0isize;
    for (i, &v) in sc.kernel.iter().enumerate() {
        if v != 0.0 {
            let (dy, dx) = ((i / side) as isize - c, (i % side) as isize - c);
            r2 = r2.max(dy * dy + dx * dx);
        }
    }
    r2 as f64
}

/// The scales in pixels, as radler's `InitializeScales` chooses them for a
/// theoretic beam of `beam` pixels on an `n × n` image.
pub fn scale_list(beam: f64, n: usize, settings: &MultiscaleSettings) -> Vec<f64> {
    if !settings.scales.is_empty() {
        let mut s = settings.scales.clone();
        s.sort_by(|a, b| a.total_cmp(b));
        return s;
    }
    let mut out = Vec::new();
    let mut scale = beam * 2.0;
    let mut index = 0usize;
    loop {
        out.push(if index == 0 { 0.0 } else { scale });
        scale *= 2.0;
        index += 1;
        if !(scale < n as f64 * 0.5 && (settings.max_scales == 0 || index < settings.max_scales)) {
            break;
        }
    }
    out
}

/// radler's scale bias factor: `scale_bias^(−log2(s / 2b))`.
pub fn bias_factor(scale: f64, beam: f64, count: usize, scale_bias: f64) -> f64 {
    let exponent = if scale == 0.0 || count < 2 {
        0.0
    } else {
        (scale / (beam * 2.0)).log2()
    };
    scale_bias.powf(-exponent)
}

/// WSClean's theoretic beam in radians, `1 / max |uvw|/λ` (`MsGridder::
/// CalculateOverallMetaData`, `CalculateMsLimits`): over the visibilities with
/// nonzero imaging weight whose `(u, v)` falls inside the `n × n`-pixel grid.
/// WSClean 3.5-3.7 tested `u` on both axes (#208); this follows the fix in
/// !1068 (commit ca23d835, squashed into master as 53e25d59; not yet
/// released), `y = v * pixel_size_y * image_height`, so it differs from 3.7
/// only when the grid cuts `v` differently from `u`. `uvw` in metres, row-major
/// `[u, v, w]`; `weights` row-major by channel. `None` without such a visibility.
pub fn theoretic_beam(
    uvw: &[f64],
    freq: &[f64],
    weights: &[f64],
    n: usize,
    pixel: f64,
) -> Option<f64> {
    const C: f64 = 299_792_458.0;
    let nchan = freq.len();
    let half = 0.5 * n as f64;
    let rows = uvw.len() / 3;
    let best = (0..rows)
        .into_par_iter()
        .map(|row| {
            let (u, v, w) = (uvw[3 * row], uvw[3 * row + 1], uvw[3 * row + 2]);
            let length = (u * u + v * v + w * w).sqrt();
            let mut best = 0.0_f64;
            for (c, &f) in freq.iter().enumerate() {
                if weights[row * nchan + c] == 0.0 {
                    continue;
                }
                let wavelength = C / f;
                let x = u / wavelength * pixel * n as f64;
                let y = v / wavelength * pixel * n as f64;
                if x.floor() > -half && x.ceil() < half && y.floor() > -half && y.ceil() < half {
                    best = best.max(length / wavelength);
                }
            }
            best
        })
        .reduce(|| 0.0, f64::max);
    (best > 0.0).then(|| 1.0 / best)
}

/// One scale: its shape and radler's per-scale numbers.
struct Scale {
    scale: f64,
    kernel_side: usize,
    kernel: Vec<f64>,
    kernel_peak: f64,
    bias: f64,
    psf_peak: f64,
    gain: f64,
    active: bool,
    /// Signed peaks and components on this scale (radler's
    /// `allow_negative_components`): false under `-no-negative`, or at or
    /// above `-no-negative-from-scale`.
    negative: bool,
    /// Signed peak of the convolved integrated residual, and its pixel.
    value: f64,
    pixel: usize,
    components: usize,
    flux: f64,
}

/// Bytes the shapes' convolvers may hold together, and as many again the
/// twice-convolved PSFs. What does not fit is rebuilt when needed; a rebuilt
/// convolver or PSF has the same bits, so the budget changes no image.
pub const CACHE_BYTES: usize = 2_000_000_000;

/// The bytes each of the two caches may hold under `ms`.
pub fn cache_each(ms: &MultiscaleSettings) -> usize {
    ms.cache.map_or(CACHE_BYTES, |total| total / 2)
}

/// One cached convolver's bytes: the half spectrum of a `side × side` shape on
/// its compact grid, complex (the work space is the lane's).
pub fn convolver_bytes(n: usize, side: usize) -> usize {
    let m = Convolver::compact_side(n, side);
    m * (m / 2 + 1) * 16
}

/// How many items of `bytes` a cache of `each` bytes holds, of the `count`
/// there are: at least one, the one in use.
fn cache_items(each: usize, bytes: usize, count: usize) -> usize {
    (each / bytes.max(1)).max(1).min(count)
}

/// One scale's real `2n` half spectrum (`-multiscale-fourier-resync`):
/// `f32` values with `f32` transforms ([`ShapeSpectrum`]).
fn shape2n_bytes(n: usize, single: bool) -> usize {
    2 * n * (n + 1) * if single { 4 } else { 8 }
}

/// A scale's real `2n` half spectrum for the Fourier resync, in the precision
/// the beams' transforms multiply it in: with `f32` transforms each value
/// rounded to `f32` once, which is what the multiplication did to the `f64`
/// value, so the products keep their bits at half the bytes (issue #157).
enum ShapeSpectrum {
    Double(Vec<f64>),
    Single(Vec<f32>),
}

impl ShapeSpectrum {
    fn new(spectrum: Vec<f64>, single: bool) -> ShapeSpectrum {
        if single {
            ShapeSpectrum::Single(spectrum.iter().map(|&v| v as f32).collect())
        } else {
            ShapeSpectrum::Double(spectrum)
        }
    }

    fn factor(&self) -> Factor<'_> {
        match self {
            ShapeSpectrum::Double(v) => Factor::Double(v),
            ShapeSpectrum::Single(v) => Factor::Single(v),
        }
    }
}

/// The bytes one channel's lane holds while the channels run at once
/// (research/conv-channel-parallel.md): its `n × n` image (f64) and the FFT
/// rows of its widest convolution, the beam on the `2n` grid, `n` rows of at
/// most `n + 1` complex values. An upper bound: a band-limited beam keeps
/// fewer columns.
pub fn lane_bytes(n: usize) -> usize {
    8 * n * n + 16 * n * (n + 1)
}

/// The images the loop holds for the whole of a cycle beside the lanes and
/// the caches: per channel the model, the model at the major cycle, the
/// residual, the dirty image, the map and one more (the convolved maps in the
/// minor loop, the next residual in the major cycle); once, the integrated
/// images and the masks. Keep the original seven-image allowance including
/// the former peak map so #155 does not change lane or cache decisions
/// (research/gemclean-memlimit.md, section 8).
pub fn loop_bytes(n: usize, kc: usize) -> usize {
    (6 * kc + 7) * 8 * n * n
}

/// One scale's twice-convolved PSFs, every channel: `f64`, or `f32` with
/// `-multiscale-single`.
fn twice_bytes(ms: &MultiscaleSettings, n: usize, kc: usize) -> usize {
    kc * n * n * if ms.single { 4 } else { 8 }
}

/// A scale's twice-convolved PSFs as the cache holds them.
enum TwiceSet {
    Double(Vec<Vec<f64>>),
    Single(Vec<Vec<f32>>),
}

/// The items the three caches hold under `ms`: convolvers, twice-convolved
/// PSFs and (with the Fourier resync) `2n` shape spectra. Each has its share
/// ([`cache_each`]); what the convolvers and the spectra leave of theirs goes
/// to the twice-convolved PSFs, the largest items and the ones rebuilt most
/// (research/speed-research-2.md, stage 0). At least one of each, the one in
/// use; a rebuilt item has the same bits, so this changes no image.
pub fn cache_capacities(
    ms: &MultiscaleSettings,
    n: usize,
    kc: usize,
    count: usize,
    conv: usize,
) -> (usize, usize, usize) {
    let each = cache_each(ms);
    let twice = twice_bytes(ms, n, kc).max(1);
    let convolvers = cache_items(each, conv, count);
    let (shares, spectra) = if ms.uses_fourier() {
        (3, cache_items(each, shape2n_bytes(n, ms.single), count))
    } else {
        (2, 0)
    };
    let used = convolvers * conv + spectra * shape2n_bytes(n, ms.single);
    let pooled = (shares * each).saturating_sub(used) / twice;
    let twices = pooled.max(cache_items(each, twice, count)).min(count);
    (convolvers, twices, spectra)
}

/// The most the caches of a run with `count` scales and `kc` channels hold
/// under `ms`, a convolver being `conv` bytes ([`cache_capacities`]).
pub fn cache_hold(
    ms: &MultiscaleSettings,
    n: usize,
    kc: usize,
    count: usize,
    conv: usize,
) -> usize {
    let (convolvers, twices, spectra) = cache_capacities(ms, n, kc, count, conv);
    convolvers * conv + twices * twice_bytes(ms, n, kc) + spectra * shape2n_bytes(n, ms.single)
}

/// How many of the `kc` channels run at once in the multiscale loop: all
/// without a budget; else as many lanes ([`lane_bytes`]) as fit in the
/// budget beside the caches ([`cache_hold`]), at least one
/// (research/gemclean-memlimit.md, section 8). Each channel's convolutions
/// are the same in any grouping, so this changes no value, only the time.
pub fn channels_at_once(budget: Option<usize>, n: usize, kc: usize, hold: usize) -> usize {
    match budget {
        None => kc.max(1),
        Some(b) => (b.saturating_sub(hold) / lane_bytes(n)).clamp(1, kc.max(1)),
    }
}

/// How many shaped scales `find_maxima` convolves at once under a budget:
/// what it leaves beside the caches and the channels' `width` lanes, each
/// scale's FFT work space counted as a lane, at least one. These are dropped
/// after each call. None without a budget: the convolver cache's capacity.
pub fn maxima_at_once(budget: Option<usize>, n: usize, hold: usize, width: usize) -> Option<usize> {
    budget.map(|b| (b.saturating_sub(hold + width * lane_bytes(n)) / lane_bytes(n)).max(1))
}

/// `f(k, item, lane)` for every channel `k`, `lanes.len()` channels at once:
/// the channels in groups, each group's channels concurrently, each in its
/// own lane.
fn by_lanes<T, F>(items: &mut [T], lanes: &mut [Lane], f: F)
where
    T: Send,
    F: Fn(usize, &mut T, &mut Lane) + Sync + Send,
{
    let w = lanes.len();
    for (g, group) in items.chunks_mut(w).enumerate() {
        group
            .par_iter_mut()
            .zip(lanes.par_iter_mut())
            .enumerate()
            .for_each(|(i, (t, lane))| f(g * w + i, t, lane));
    }
}

/// `f(item, lane)` for every channel, collected in channel order,
/// `lanes.len()` channels at once ([`by_lanes`]).
fn map_by_lanes<T, R, F>(items: &[T], lanes: &mut [Lane], f: F) -> Vec<R>
where
    T: Sync,
    R: Send,
    F: Fn(&T, &mut Lane) -> R + Sync + Send,
{
    let w = lanes.len();
    let mut out = Vec::with_capacity(items.len());
    for group in items.chunks(w) {
        let part: Vec<R> = group
            .par_iter()
            .zip(lanes.par_iter_mut())
            .map(|(t, lane)| f(t, lane))
            .collect();
        out.extend(part);
    }
    out
}

/// A least-recently-used cache of per-scale values.
struct Cache<T> {
    items: Vec<Option<T>>,
    order: Vec<usize>,
    capacity: usize,
    built: u64,
}

impl<T> Cache<T> {
    fn new(len: usize, capacity: usize) -> Cache<T> {
        Cache {
            items: (0..len).map(|_| None).collect(),
            order: Vec::new(),
            capacity: capacity.max(1),
            built: 0,
        }
    }

    /// Make room for item `i` and mark it used; true when it must be made.
    fn reserve(&mut self, i: usize) -> bool {
        self.order.retain(|&j| j != i);
        let missing = self.items[i].is_none();
        if missing {
            while self.order.len() >= self.capacity {
                let old = self.order.remove(0);
                self.items[old] = None;
            }
        }
        self.order.push(i);
        missing
    }
}

/// Images set aside for the run's end: in `f32` where every value survives it,
/// as the single-precision gridder's images do; the same bits come back
/// (research/multiscale-memlimit.md).
enum Aside {
    Single(Vec<Vec<f32>>),
    Double(Vec<Vec<f64>>),
}

impl Aside {
    fn of(images: &[Vec<f64>]) -> Aside {
        let exact = images.iter().all(|img| {
            img.par_iter()
                .all(|&v| f64::from(v as f32).to_bits() == v.to_bits())
        });
        if exact {
            let narrow = |img: &Vec<f64>| img.par_iter().map(|&v| v as f32).collect();
            Aside::Single(images.iter().map(narrow).collect())
        } else {
            Aside::Double(images.to_vec())
        }
    }

    fn back(self) -> Vec<Vec<f64>> {
        match self {
            Aside::Single(images) => images
                .into_iter()
                .map(|img| img.par_iter().map(|&v| f64::from(v)).collect())
                .collect(),
            Aside::Double(images) => images,
        }
    }
}

/// What a scale did, for the report.
#[derive(Clone, Debug)]
pub struct ScaleReport {
    pub scale: f64,
    pub kernel_side: usize,
    pub kernel_peak: f64,
    pub bias: f64,
    pub psf_peak: f64,
    pub gain: f64,
    pub components: usize,
    pub flux: f64,
    pub work: ScaleWork,
}

/// What a scale cost (research/speed-research-2.md, section 8): counts, and
/// wall seconds that add up over the scales to the same parts of [`Split`],
/// but for `maxima_seconds`: the scales of a group run at once
/// (research/find-maxima-parallel.md), so theirs overlap and add up to more
/// than [`Split::find_maxima`]. Scales on one grid include the common
/// transform through the column inverses in each wall time.
#[derive(Clone, Debug, Default)]
pub struct ScaleWork {
    /// Sub-minor loops that selected the scale.
    pub loops: usize,
    /// Pixels those loops selected.
    pub positions: usize,
    /// Times `find_maxima` convolved the integrated map with the scale.
    pub maxima: usize,
    pub maxima_seconds: f64,
    pub map_convolutions: f64,
    pub positions_seconds: f64,
    pub components: f64,
    /// The resync after the scale's loops (shape and beam).
    pub resync: f64,
    pub twice_builds: usize,
    pub twice_builds_seconds: f64,
}

/// Why the multiscale run ended, beyond [`StopReason`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MultiscaleEnd {
    /// As [`Outcome::stop`] says.
    Normal,
    /// A minor cycle cleaned nothing above the threshold (no pixel selected).
    Stalled,
    /// radler's divergence limit was passed.
    Diverged,
}

/// The outcome of [`run_multiscale`].
#[derive(Clone, Debug)]
pub struct Multiscale {
    /// Per channel and integrated, as [`super::joined::run_joined`] gives them;
    /// one channel of weight one is the plain run.
    pub joined: Joined,
    /// The per-scale automatic masks at the end (empty without `-auto-mask`).
    pub auto_masks: Vec<Vec<bool>>,
    pub beam_pixels: f64,
    pub scales: Vec<ScaleReport>,
    /// Per step of the integrated outcome's `steps`, the index in `scales` of
    /// the scale that placed it.
    pub step_scales: Vec<u32>,
    pub end: MultiscaleEnd,
    /// Sub-minor loops run.
    pub sub_minor_loops: usize,
    /// Convolutions with a shape, and the beam convolutions after the
    /// sub-minor loops.
    pub convolutions: u64,
    /// Shape convolvers and twice-convolved PSF sets built (the cache).
    pub convolvers_built: u64,
    pub twice_built: u64,
    /// Scales dropped because the PSF convolved with them has no positive
    /// peak (issue #54): (scale in pixels, that peak).
    pub dropped: Vec<(f64, f64)>,
    /// Whether the resync was the Fourier one ([`resolve_fourier`]).
    pub fourier_resync: bool,
    /// Where the minor loop and the resync spent their time.
    pub split: Split,
    /// Channels run at once in the loop ([`channels_at_once`]).
    pub channels_at_once: usize,
}

/// Seconds by part of the minor loop and the resync (research/run-speed.md,
/// speed-research P0). `convolver_builds` and `twice_builds` are also inside
/// the parts that asked for them; the rest do not overlap.
#[derive(Clone, Debug, Default)]
pub struct Split {
    /// Shape convolvers built (a forward FFT of the kernel on the 2n grid).
    pub convolver_builds: f64,
    /// Twice-convolved PSF sets built (two shape convolutions per channel).
    pub twice_builds: f64,
    /// The channel maps convolved with the selected scale (all channels at
    /// once since research/conv-channel-parallel.md: wall time).
    pub map_convolutions: f64,
    /// The selected-position scan.
    pub positions: f64,
    /// The components: subtractions and maxima (and the twice-PSF set).
    pub components: f64,
    /// The resync's shape convolutions of the new components, with the model
    /// update they make (all channels at once, wall time;
    /// research/conv-channel-parallel.md; before it, the convolutions only).
    pub resync_shape: f64,
    /// The resync's beam convolutions, with the map update (and on the
    /// default path the model-change pass) they make (all channels at once,
    /// wall time; research/conv-channel-parallel.md; before it, the
    /// convolutions only).
    pub resync_beam: f64,
    /// `find_maxima` after each sub-minor loop and at each cycle start.
    pub find_maxima: f64,
}

impl Split {
    fn to_json(&self) -> String {
        use super::json::*;
        obj(&[
            ("convolver_builds", num(self.convolver_builds)),
            ("twice_builds", num(self.twice_builds)),
            ("map_convolutions", num(self.map_convolutions)),
            ("positions", num(self.positions)),
            ("components", num(self.components)),
            ("resync_shape", num(self.resync_shape)),
            ("resync_beam", num(self.resync_beam)),
            ("find_maxima", num(self.find_maxima)),
        ])
    }
}

#[cfg(test)]
fn embed_kernel(n: usize, side: usize, values: &[f64]) -> Vec<f64> {
    let m = 2 * n;
    let h = (side / 2) as isize;
    let mut k = vec![0.0; m * m];
    for y in 0..side {
        for x in 0..side {
            let (dy, dx) = (y as isize - h, x as isize - h);
            k[(n as isize + dy) as usize * m + (n as isize + dx) as usize] = values[y * side + x];
        }
    }
    k
}

#[inline(always)]
fn peak_row_body(x: &[f64], base: usize, lo: usize, hi: usize, negative: bool) -> (f64, usize) {
    let mut best = (f64::NEG_INFINITY, usize::MAX);
    for col in lo..hi {
        let p = base + col;
        let v = if negative { x[p].abs() } else { x[p] };
        if v > best.0 {
            best = (v, p);
        }
    }
    best
}

fn peak_row_scalar(x: &[f64], base: usize, lo: usize, hi: usize, negative: bool) -> (f64, usize) {
    peak_row_body(x, base, lo, hi, negative)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn peak_row_avx2(
    x: &[f64],
    base: usize,
    lo: usize,
    hi: usize,
    negative: bool,
) -> (f64, usize) {
    peak_row_body(x, base, lo, hi, negative)
}

/// The signed value of the largest `|x|` inside the border, and its pixel;
/// the first in raster order on ties.
fn peak(x: &[f64], n: usize, border: usize, negative: bool) -> Option<(f64, usize)> {
    if 2 * border >= n {
        return None;
    }
    let (lo, hi) = (border, n - border);
    let use_avx2 = has_avx2();
    let _ = use_avx2;
    let (_, p) = (lo..hi)
        .into_par_iter()
        .map(|row| {
            #[cfg(target_arch = "x86_64")]
            if use_avx2 {
                // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
                return unsafe { peak_row_avx2(x, row * n, lo, hi, negative) };
            }
            peak_row_scalar(x, row * n, lo, hi, negative)
        })
        .reduce(
            || (f64::NEG_INFINITY, usize::MAX),
            |a, b| {
                if b.0 > a.0 || (b.0 == a.0 && b.1 < a.1) {
                    b
                } else {
                    a
                }
            },
        );
    (p != usize::MAX).then(|| (x[p], p))
}

/// The border of a scale's peak search: no peak within it of the image's edge.
fn scale_border(scale: f64) -> usize {
    (scale * 0.5).ceil() as usize
}

/// `rows[y]`: [`peak_masked`] with this `border` reads a pixel of row `y`
/// (row and column inside the border, the mask set there). `rows` is resized
/// to `n`.
fn searched_rows(mask: &[bool], n: usize, border: usize, rows: &mut Vec<bool>) {
    rows.resize(n, false);
    let (lo, hi) = (border, n.saturating_sub(border));
    rows.par_iter_mut().enumerate().for_each(|(y, r)| {
        *r = lo < hi && (lo..hi).contains(&y) && mask[y * n + lo..y * n + hi].contains(&true);
    });
}

#[inline(always)]
fn peak_masked_row_body(
    x: &[f64],
    mask: &[bool],
    base: usize,
    lo: usize,
    hi: usize,
    negative: bool,
) -> (f64, usize) {
    let mut best = (f64::NEG_INFINITY, usize::MAX);
    for col in lo..hi {
        let p = base + col;
        let v = if negative { x[p].abs() } else { x[p] };
        if mask[p] && v > best.0 {
            best = (v, p);
        }
    }
    best
}

fn peak_masked_row_scalar(
    x: &[f64],
    mask: &[bool],
    base: usize,
    lo: usize,
    hi: usize,
    negative: bool,
) -> (f64, usize) {
    peak_masked_row_body(x, mask, base, lo, hi, negative)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn peak_masked_row_avx2(
    x: &[f64],
    mask: &[bool],
    base: usize,
    lo: usize,
    hi: usize,
    negative: bool,
) -> (f64, usize) {
    peak_masked_row_body(x, mask, base, lo, hi, negative)
}

/// [`peak`] inside `mask` (radler's `FindWithMask`); `None` when the mask
/// has no pixel inside the border.
fn peak_masked(
    x: &[f64],
    n: usize,
    border: usize,
    mask: &[bool],
    negative: bool,
) -> Option<(f64, usize)> {
    if 2 * border >= n {
        return None;
    }
    let (lo, hi) = (border, n - border);
    let use_avx2 = has_avx2();
    let _ = use_avx2;
    // Rows in parallel, the first in raster order on ties, as the serial scan
    // (research/run-speed.md).
    let (_, p) = (lo..hi)
        .into_par_iter()
        .map(|row| {
            #[cfg(target_arch = "x86_64")]
            if use_avx2 {
                // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
                return unsafe { peak_masked_row_avx2(x, mask, row * n, lo, hi, negative) };
            }
            peak_masked_row_scalar(x, mask, row * n, lo, hi, negative)
        })
        .reduce(|| (f64::NEG_INFINITY, usize::MAX), first_largest);
    (p != usize::MAX).then(|| (x[p], p))
}

/// Pixels per chunk of [`ordered_dot`]: fixed, so the sum's order does not
/// depend on the thread count or on rayon's work split.
const DOT_CHUNK: usize = 4096;

#[inline(always)]
fn ordered_dot_chunk_body(m: &[f64], b: &[f64], r: &[f64], w: &[f64]) -> f64 {
    let n = m.len();
    let (b, r, w) = (&b[..n], &r[..n], &w[..n]);
    let mut s = 0.0;
    for i in 0..n {
        s += (m[i] - b[i]) * (r[i] + w[i]);
    }
    s
}

fn ordered_dot_chunk_scalar(m: &[f64], b: &[f64], r: &[f64], w: &[f64]) -> f64 {
    ordered_dot_chunk_body(m, b, r, w)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn ordered_dot_chunk_avx2(m: &[f64], b: &[f64], r: &[f64], w: &[f64]) -> f64 {
    ordered_dot_chunk_body(m, b, r, w)
}

/// `Σ (m − b)(r + w)` in a fixed order: each chunk of [`DOT_CHUNK`] pixels
/// summed serially (in parallel over chunks), the chunk sums added in index
/// order. rayon's `sum` follows its work split, so the reported predicted
/// misfit change varied between identical runs (research/msv4-image.md, the
/// report-determinism finding).
fn ordered_dot(m: &[f64], b: &[f64], r: &[f64], w: &[f64]) -> f64 {
    let use_avx2 = has_avx2();
    let _ = use_avx2;
    let parts: Vec<f64> = (0..m.len().div_ceil(DOT_CHUNK))
        .into_par_iter()
        .map(|c| {
            let (lo, hi) = (c * DOT_CHUNK, ((c + 1) * DOT_CHUNK).min(m.len()));
            #[cfg(target_arch = "x86_64")]
            if use_avx2 {
                // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
                return unsafe {
                    ordered_dot_chunk_avx2(&m[lo..hi], &b[lo..hi], &r[lo..hi], &w[lo..hi])
                };
            }
            ordered_dot_chunk_scalar(&m[lo..hi], &b[lo..hi], &r[lo..hi], &w[lo..hi])
        })
        .collect();
    parts.iter().sum()
}

/// `Σ_d k(d) psf(c − d)` at the centre `c = (n/2, n/2)`, the PSF periodic on
/// the `n × n` image (radler's circular convolution, at one pixel).
fn circular_peak(psf: &[f64], n: usize, kernel: &[f64], side: usize) -> f64 {
    let h = (side / 2) as isize;
    let c = (n / 2) as isize;
    let m = n as isize;
    let rows: Vec<f64> = (0..side)
        .into_par_iter()
        .map(|ky| {
            let row = (c - (ky as isize - h)).rem_euclid(m) as usize;
            let mut s = 0.0;
            for kx in 0..side {
                let col = (c - (kx as isize - h)).rem_euclid(m) as usize;
                s += kernel[ky * side + kx] * psf[row * n + col];
            }
            s
        })
        .collect();
    rows.iter().sum()
}

const INTEGRATE_CHUNK: usize = 1024;

#[inline(always)]
fn integrate_chunk_body(images: &[Vec<f64>], a: &[f64], base: usize, out: &mut [f64]) {
    out.fill(0.0);
    for (img, &ak) in images.iter().zip(a) {
        let slice = &img[base..base + out.len()];
        for (o, &v) in out.iter_mut().zip(slice) {
            *o += ak * v;
        }
    }
}

fn integrate_chunk_scalar(images: &[Vec<f64>], a: &[f64], base: usize, out: &mut [f64]) {
    integrate_chunk_body(images, a, base, out);
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn integrate_chunk_avx2(images: &[Vec<f64>], a: &[f64], base: usize, out: &mut [f64]) {
    integrate_chunk_body(images, a, base, out);
}

fn integrate(images: &[Vec<f64>], a: &[f64]) -> Vec<f64> {
    let mut out = vec![0.0; images[0].len()];
    let use_avx2 = has_avx2();
    let _ = use_avx2;
    out.par_chunks_mut(INTEGRATE_CHUNK)
        .enumerate()
        .for_each(|(c, chunk)| {
            let base = c * INTEGRATE_CHUNK;
            #[cfg(target_arch = "x86_64")]
            if use_avx2 {
                // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
                unsafe { integrate_chunk_avx2(images, a, base, chunk) };
                return;
            }
            integrate_chunk_scalar(images, a, base, chunk);
        });
    out
}

struct Run<'a> {
    n: usize,
    beams: Vec<&'a Beam>,
    psfs: Vec<&'a [f64]>,
    scales: Vec<Scale>,
    convolvers: Cache<Convolver>,
    twice: Cache<TwiceSet>,
    single: bool,
    /// The convolved maps of the last sub-minor loop, for the next one
    /// ([`Run::recycle`]); empty between minor cycles.
    spare: Vec<Vec<f64>>,
    convolutions: u64,
    /// The FITS mask (task G4); ignored while the scale masks are used.
    clean: Option<Vec<bool>>,
    /// `-fits-mask-scales`: the FITS mask eroded per scale; else empty.
    clean_scales: Vec<Vec<bool>>,
    /// radler's per-scale automatic masks: the component centres cleaned at
    /// each scale while tracking (empty without `-auto-mask`).
    masks: Vec<Vec<bool>>,
    track: bool,
    use_masks: bool,
    /// `-fits-mask-after-auto` (#551): phase 1 without the FITS mask, phase
    /// 2 inside `deep`, each scale's automatic mask OR its FITS mask.
    after_auto: bool,
    deep: Vec<Vec<bool>>,
    /// The `masks_generation` `deep` was made from.
    deep_generation: Option<u64>,
    split: Split,
    /// Per scale ([`ScaleWork`]).
    work: Vec<ScaleWork>,
    /// The shapes' real half spectra on the `2n` grid
    /// (`-multiscale-fourier-resync`, research/p10-fourier-minor.md).
    shape2n: Cache<ShapeSpectrum>,
    /// One per channel: the work space of its shape and beam convolutions,
    /// which run for all channels at once (research/conv-channel-parallel.md).
    lanes: Vec<Lane>,
    /// One per scale of a group convolved at once in [`Run::find_maxima`]
    /// (research/find-maxima-parallel.md).
    maxima_lanes: Vec<ConvolverBuffers>,
    /// Per scale: the rows its masked peak scan reads ([`searched_rows`]),
    /// with the [`MaskKey`] of the mask they were found from (issue #412).
    mask_rows: Vec<Option<(MaskKey, Vec<bool>)>>,
    /// Bumped on every write to `masks`, so `mask_rows` sees the change.
    masks_generation: u64,
    /// The most scales of a group at once, from the budget
    /// ([`maxima_at_once`]); None: as many as the convolver cache holds, and
    /// the FFT buffers are kept for the run.
    maxima_width: Option<usize>,
}

#[cfg(test)]
thread_local! {
    /// Tests only: [`Run::find_maxima`] takes the serial reference loop.
    static SERIAL_MAXIMA: std::cell::Cell<bool> = const { std::cell::Cell::new(false) };
    /// Tests only: row pairs whose inverse transform [`Run::find_maxima`]
    /// skipped under a mask (issue #412).
    static SKIPPED_PAIRS: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
    /// Tests only: scale convolutions [`Run::find_maxima`] skipped whole, the
    /// scale's mask having no pixel inside its border (issue #432).
    static SKIPPED_SCALES: std::cell::Cell<usize> = const { std::cell::Cell::new(0) };
}

/// A signed map value and its raster index. Compare by magnitude only
/// when negative components are allowed, keeping the original sign.
type Peak = Option<(f64, usize)>;

struct SearchWindow<'a> {
    n: usize,
    border: usize,
    negative: bool,
    mask: Option<&'a [bool]>,
    rows: Option<&'a [bool]>,
}

impl SearchWindow<'_> {
    #[inline]
    fn score(&self, v: f64) -> f64 {
        if self.negative { v.abs() } else { v }
    }

    fn better(&self, a: Peak, b: Peak) -> Peak {
        match (a, b) {
            (None, _) => b,
            (_, None) => a,
            (Some((v, i)), Some((w, j))) => {
                let (x, y) = (self.score(v), self.score(w));
                if y > x || (y == x && j < i) { b } else { a }
            }
        }
    }

    /// Read one real row, either directly or from an inverse pair.
    /// Only the winning block needs a second look for the first index.
    #[inline(always)]
    fn row(&self, y: usize, at: impl Fn(usize) -> f64) -> Peak {
        let mut i = self.border;
        let hi = self.n.saturating_sub(i);
        if !(i..hi).contains(&y) || self.rows.is_some_and(|rows| !rows[y]) {
            return None;
        }
        let base = y * self.n;
        let mut best = f64::NEG_INFINITY;
        let mut p = usize::MAX;
        if let Some(mask) = self.mask {
            // Sparse masks: skip empty runs without loading the image.
            let line = &mask[base..base + self.n];
            while i + 32 <= hi {
                if line[i..i + 32] != [false; 32] {
                    for (j, &on) in line[i..i + 32].iter().enumerate() {
                        if on {
                            let v = self.score(at(i + j));
                            if v > best {
                                best = v;
                                p = i + j;
                            }
                        }
                    }
                }
                i += 32;
            }
        } else {
            // Independent maxima let the compiler vectorize the comparisons.
            // Strict comparisons ignore NaNs just like peak_row_body.
            const BLOCK: usize = 128;
            while i + BLOCK <= hi {
                let mut lanes = [f64::NEG_INFINITY; 8];
                for j in (i..i + BLOCK).step_by(8) {
                    for (k, lane) in lanes.iter_mut().enumerate() {
                        let v = self.score(at(j + k));
                        if v > *lane {
                            *lane = v;
                        }
                    }
                }
                let value = lanes.into_iter().fold(f64::NEG_INFINITY, f64::max);
                if value > best {
                    best = value;
                    p = i;
                }
                i += BLOCK;
            }
            if p != usize::MAX {
                p = (p..p + BLOCK)
                    .find(|&x| self.score(at(x)) == best)
                    .expect("the maximum came from this block");
            }
        }
        for x in i..hi {
            if self.mask.is_none_or(|m| m[base + x]) {
                let v = self.score(at(x));
                if v > best {
                    best = v;
                    p = x;
                }
            }
        }
        (p != usize::MAX).then(|| (at(p), base + p))
    }
}

struct ScaleSearch<'a> {
    conv: Option<&'a Convolver>,
    buf: &'a mut ConvolverBuffers,
    window: SearchWindow<'a>,
    found: &'a mut (Peak, f64),
}

/// The scales in a cache group are sorted by size. Adjacent compact
/// convolvers with equal sides share a forward transform. Keep scale zero
/// alongside them as a direct scan, with no transform.
fn search_scales(input: &[f64], jobs: &mut [ScaleSearch<'_>]) {
    use super::Precise;
    jobs.par_chunk_by_mut(|a, b| a.conv.map(Convolver::grid) == b.conv.map(Convolver::grid))
        .for_each(|group| {
            let start = Instant::now();
            let Some(first) = group[0].conv else {
                for job in group {
                    let w = &job.window;
                    let peak = input
                        .par_chunks(w.n)
                        .enumerate()
                        .map(|(y, row)| w.row(y, |x| row[x]))
                        .reduce(|| None, |a, b| w.better(a, b));
                    *job.found = (peak, start.elapsed().as_secs_f64());
                }
                return;
            };
            // All scales use the run's precision. Dispatch once per grid
            // so both the saved columns and inverse pairs stay in that type.
            macro_rules! search {
                ($variant:ident,$module:ident,$field:ident) => {{
                    let (mut passes, outputs): (Vec<_>, Vec<_>) = group
                        .iter_mut()
                        .map(|job| {
                            let Precise::$variant(c) = &job.conv.expect("shaped scale").0 else {
                                unreachable!("mixed transform precisions");
                            };
                            ((c, &mut job.buf.$field), (&job.window, &mut *job.found))
                        })
                        .unzip();
                    super::$module::Convolver::compact_pass(input, &mut passes);
                    passes
                        .into_par_iter()
                        .zip(outputs)
                        .for_each(|((c, buf), (w, out))| {
                            let peak = c
                                .inverse_pairs(buf, w.rows, |y, z| {
                                    let a = w.row(y, |x| f64::from(z[x].re));
                                    let b = w.row(y + 1, |x| f64::from(z[x].im));
                                    w.better(a, b)
                                })
                                .reduce(|| None, |a, b| w.better(a, b));
                            *out = (peak, start.elapsed().as_secs_f64());
                        });
                }};
            }
            match &first.0 {
                Precise::Single(_) => search!(Single, conv32, single),
                Precise::Double(_) => search!(Double, conv64, double),
            }
        });
}

/// Which mask [`Run::mask_of`] gives, and for the automatic masks, which
/// state of them: [`Run::mask_rows`] is found again when it changes.
#[derive(Clone, Copy, PartialEq, Eq)]
enum MaskKey {
    Auto(u64),
    FitsScale,
    Fits,
}

/// A channel's own convolution work space: the FFT rows and an `n × n`
/// image, all zero between uses, that is the input and the output of its
/// in-place convolutions (made on first use).
#[derive(Default)]
struct Lane {
    work: ConvolverBuffers,
    buf: Vec<f64>,
}

impl Lane {
    /// The zeroed `n × n` image, made on first use.
    fn buf(&mut self, n: usize) -> &mut [f64] {
        if self.buf.len() != n * n {
            self.buf = vec![0.0; n * n];
        }
        &mut self.buf
    }
}

impl Run<'_> {
    /// The shape of scale `s` convolved with `x` (linear; scale 0: `x`).
    #[cfg(test)]
    fn convolve(&mut self, s: usize, x: &[f64]) -> Result<Vec<f64>, String> {
        if !self.ensure_convolver(s)? {
            return Ok(x.to_vec());
        }
        self.convolutions += 1;
        // In the first lane's work space, not the convolver's own, so the
        // cached convolvers hold their spectra only
        // (research/multiscale-memlimit.md).
        let mut out = vec![0.0; self.n * self.n];
        self.convolvers.items[s]
            .as_ref()
            .expect("made above")
            .apply_into_with(x, &mut out, &mut self.lanes[0].work);
        Ok(out)
    }

    /// Make scale `s`'s shape convolver (and mark it used); false for scale 0,
    /// which has none. Counts no convolution.
    fn ensure_convolver(&mut self, s: usize) -> Result<bool, String> {
        if self.scales[s].scale == 0.0 {
            return Ok(false);
        }
        if self.convolvers.reserve(s) {
            let t = Instant::now();
            let sc = &self.scales[s];
            // P2 (research/run-speed.md): the scale's own grid, not 2n.
            self.convolvers.items[s] = Some(Convolver::compact_in(
                self.n,
                sc.kernel_side,
                &sc.kernel,
                self.single,
            )?);
            self.convolvers.built += 1;
            self.split.convolver_builds += t.elapsed().as_secs_f64();
        }
        Ok(true)
    }

    /// Every channel's map convolved with the shape of scale `s` (scale 0: a
    /// copy), the channels at once, each in its own work space: the values
    /// of [`Run::convolve`] per map.
    fn convolve_maps(&mut self, s: usize, maps: &[Vec<f64>]) -> Result<Vec<Vec<f64>>, String> {
        let shaped = self.ensure_convolver(s)?;
        let conv = if shaped {
            self.convolvers.items[s].as_ref()
        } else {
            None
        };
        let n = self.n;
        // The images of the loop before, when the caller gave them back
        // ([`Run::recycle`]): every value is rewritten, so the result is that
        // of fresh images without their allocation and first touch.
        let mut out = std::mem::take(&mut self.spare);
        out.truncate(maps.len());
        out.retain(|o| o.len() == n * n);
        out.resize_with(maps.len(), || vec![0.0; n * n]);
        let w = self.lanes.len();
        for (group, outs) in maps.chunks(w).zip(out.chunks_mut(w)) {
            group
                .par_iter()
                .zip(outs.par_iter_mut())
                .zip(self.lanes.par_iter_mut())
                .for_each(|((map, o), lane)| match conv {
                    None => o.copy_from_slice(map),
                    Some(c) => c.apply_into_with(map, o, &mut lane.work),
                });
        }
        if shaped {
            self.convolutions += maps.len() as u64;
        }
        Ok(out)
    }

    /// `-fits-mask-after-auto` (#551): make `deep` from the automatic masks
    /// as they stand, once per `masks_generation`.
    fn refresh_deep(&mut self) {
        if !self.after_auto || self.deep_generation == Some(self.masks_generation) {
            return;
        }
        self.deep = (0..self.masks.len())
            .map(|s| {
                let fits = if self.clean_scales.is_empty() {
                    self.clean.as_deref()
                } else {
                    Some(&self.clean_scales[s][..])
                };
                match fits {
                    Some(f) => super::mask::union(&self.masks[s], f),
                    None => self.masks[s].clone(),
                }
            })
            .collect();
        self.deep_generation = Some(self.masks_generation);
    }

    /// Give [`Run::convolve_maps`]' images back for the next loop.
    fn recycle(&mut self, images: Vec<Vec<f64>>) {
        self.spare = images;
    }

    /// The mask scale `s` may clean in (task G4): its own automatic mask when
    /// those are used, else the FITS mask, else none.
    fn mask_of(&self, s: usize) -> Option<&[bool]> {
        if self.use_masks && self.after_auto {
            Some(&self.deep[s])
        } else if self.use_masks {
            Some(&self.masks[s])
        } else if self.after_auto {
            None
        } else if !self.clean_scales.is_empty() {
            Some(&self.clean_scales[s])
        } else {
            self.clean.as_deref()
        }
    }

    /// The [`MaskKey`] of [`Run::mask_of`]`(s)`'s mask.
    fn mask_key(&self) -> Option<MaskKey> {
        if self.use_masks {
            Some(MaskKey::Auto(self.masks_generation))
        } else if self.after_auto {
            None
        } else if !self.clean_scales.is_empty() {
            Some(MaskKey::FitsScale)
        } else {
            self.clean.as_ref().map(|_| MaskKey::Fits)
        }
    }

    /// Scale `s`'s searched rows under its mask, found again when the mask
    /// changed ([`Run::mask_rows`]); None without a mask.
    fn refresh_mask_rows(&mut self, s: usize) {
        let Some(key) = self.mask_key() else {
            return;
        };
        if matches!(&self.mask_rows[s], Some((k, _)) if *k == key) {
            return;
        }
        let mut rows = self.mask_rows[s].take().map(|(_, r)| r).unwrap_or_default();
        let mask = self.mask_of(s).expect("a key has a mask");
        searched_rows(mask, self.n, scale_border(self.scales[s].scale), &mut rows);
        self.mask_rows[s] = Some((key, rows));
    }

    /// Scale `s`'s peak of its convolved map `conv`: inside the scale's
    /// border and the mask in force ([`Run::mask_of`]). Every search for a
    /// scale in the trace and serial reference uses this full-map scan.
    fn scale_peak(&self, s: usize, conv: &[f64]) -> Option<(f64, usize)> {
        let border = scale_border(self.scales[s].scale);
        let mask = self.mask_of(s);
        match mask {
            None => peak(conv, self.n, border, self.scales[s].negative),
            Some(m) => peak_masked(conv, self.n, border, m, self.scales[s].negative),
        }
    }

    /// `FindActiveScaleConvolvedMaxima` on the integrated working map.
    fn find_maxima(&mut self, integrated: &[f64]) -> Result<(), String> {
        let t = Instant::now();
        let found = self.find_maxima_inner(integrated);
        self.split.find_maxima += t.elapsed().as_secs_f64();
        found
    }

    /// The active scales in groups of at most the convolver cache's capacity
    /// of shaped scales: a group's convolvers made (and marked used) one
    /// scale after another in scale order, as the serial loop does, then its
    /// convolutions and peak scans run at once, each scale in its own work
    /// space (research/find-maxima-parallel.md). The cache sees the same
    /// reservations in the same order, and no convolver of a group is evicted
    /// before the group has used it (a reservation evicts the least recently
    /// used one, and a group fits). Within a group, share equal grids and
    /// scan the inverse pairs in scratch (issue #155).
    fn find_maxima_inner(&mut self, integrated: &[f64]) -> Result<(), String> {
        #[cfg(test)]
        if SERIAL_MAXIMA.with(|c| c.get()) {
            return self.find_maxima_serial(integrated);
        }
        let n = self.n;
        let active: Vec<usize> = (0..self.scales.len())
            .filter(|&s| self.scales[s].active)
            .collect();
        let group = self
            .convolvers
            .capacity
            .min(self.maxima_width.unwrap_or(usize::MAX));
        let mut start = 0;
        while start < active.len() {
            let mut end = start;
            let mut shaped = 0;
            while end < active.len() {
                let is_shaped = self.scales[active[end]].scale != 0.0;
                if is_shaped && shaped == group {
                    break;
                }
                shaped += is_shaped as usize;
                end += 1;
            }
            let members = &active[start..end];
            for &s in members {
                if self.ensure_convolver(s)? {
                    self.convolutions += 1;
                    self.refresh_mask_rows(s);
                }
            }
            // Taken out for the group, so `mask_of` can borrow the run.
            let mut lanes = std::mem::take(&mut self.maxima_lanes);
            if lanes.len() < members.len() {
                lanes.resize_with(members.len(), ConvolverBuffers::default);
            }
            let mut found = vec![(None, 0.0); members.len()];
            let mut jobs: Vec<_> = members
                .iter()
                .zip(&mut lanes)
                .zip(&mut found)
                .filter_map(|((&s, buf), out)| {
                    let sc = &self.scales[s];
                    let rows = self
                        .mask_key()
                        .and(self.mask_rows[s].as_ref())
                        .map(|(_, rows)| rows.as_slice());
                    // As before, count and reserve even a scale that has no
                    // eligible pixels. It can be left out of the FFT group.
                    if sc.scale != 0.0 && rows.is_some_and(|r| !r.contains(&true)) {
                        return None;
                    }
                    let conv = (sc.scale != 0.0).then(|| {
                        self.convolvers.items[s]
                            .as_ref()
                            .expect("made for the group")
                    });
                    Some(ScaleSearch {
                        conv,
                        buf,
                        window: SearchWindow {
                            n,
                            border: scale_border(sc.scale),
                            negative: sc.negative,
                            mask: self.mask_of(s),
                            rows,
                        },
                        found: out,
                    })
                })
                .collect();
            search_scales(integrated, &mut jobs);
            #[cfg(test)]
            for &s in members {
                if self.scales[s].scale != 0.0
                    && let Some(key) = self.mask_key()
                {
                    let (k, rows) = self.mask_rows[s].as_ref().expect("refreshed");
                    assert!(*k == key, "the searched rows are of the mask in force");
                    let skipped = rows
                        .chunks(2)
                        .filter(|pair| !pair.iter().any(|&v| v))
                        .count();
                    SKIPPED_PAIRS.with(|c| c.set(c.get() + skipped));
                    if !rows.contains(&true) {
                        assert!(
                            self.scale_peak(s, &vec![0.0; n * n]).is_none(),
                            "a scale without searched rows has no peak"
                        );
                        SKIPPED_SCALES.with(|c| c.set(c.get() + 1));
                    }
                }
            }
            self.maxima_lanes = lanes;
            for (&s, (f, seconds)) in members.iter().zip(found) {
                let (value, pixel) = f.unwrap_or((0.0, 0));
                self.scales[s].value = value;
                self.scales[s].pixel = pixel;
                self.work[s].maxima += 1;
                self.work[s].maxima_seconds += seconds;
            }
            start = end;
        }
        if self.maxima_width.is_some() {
            self.maxima_lanes = Vec::new();
        }
        Ok(())
    }

    /// The serial loop the concurrent one replaced, kept as the reference
    /// its bits are tested against.
    #[cfg(test)]
    fn find_maxima_serial(&mut self, integrated: &[f64]) -> Result<(), String> {
        for s in 0..self.scales.len() {
            if !self.scales[s].active {
                continue;
            }
            let t = Instant::now();
            let conv = self.convolve(s, integrated)?;
            let (value, pixel) = self.scale_peak(s, &conv).unwrap_or((0.0, 0));
            self.scales[s].value = value;
            self.scales[s].pixel = pixel;
            self.work[s].maxima += 1;
            self.work[s].maxima_seconds += t.elapsed().as_secs_f64();
        }
        Ok(())
    }

    /// `SelectMaximumScale`: the active scale of largest `|value · bias|`, the
    /// lowest on ties.
    fn select(&self) -> Option<usize> {
        let mut best: Option<(f64, usize)> = None;
        for (i, s) in self.scales.iter().enumerate() {
            if s.active {
                let v = (s.value * s.bias).abs();
                if best.is_none_or(|(b, _)| v > b) {
                    best = Some((v, i));
                }
            }
        }
        best.map(|b| b.1)
    }

    /// `ActivateScales` with the values found before the sub-minor loop.
    fn activate(&mut self, last: usize, minor_gain: f64) {
        let reference =
            (self.scales[last].value).abs() * (1.0 - minor_gain) * self.scales[last].bias;
        for i in 0..self.scales.len() {
            let on = i == last || self.scales[i].value.abs() * self.scales[i].bias > reference;
            self.scales[i].active = on;
        }
    }

    /// The twice-convolved `n × n` PSF of every channel at scale `s` (scale 0:
    /// the PSF), taken out of the cache; [`Run::put_twice`] returns it.
    fn take_twice(&mut self, s: usize) -> Result<TwiceSet, String> {
        if self.twice.reserve(s) {
            let t = Instant::now();
            // Both convolutions of each channel's PSF, the channels at once
            // (research/conv-channel-parallel.md).
            let shaped = self.ensure_convolver(s)?;
            let conv = if shaped {
                self.convolvers.items[s].as_ref()
            } else {
                None
            };
            let n = self.n;
            let out: Vec<Vec<f64>> =
                map_by_lanes(&self.psfs, &mut self.lanes, |p, lane| match conv {
                    None => p.to_vec(),
                    Some(c) => {
                        let mut once = vec![0.0; n * n];
                        c.apply_into_with(p, &mut once, &mut lane.work);
                        c.apply_in_place_with(&mut once, &mut lane.work, None);
                        once
                    }
                });
            if shaped {
                self.convolutions += 2 * out.len() as u64;
            }
            let out = if self.single {
                TwiceSet::Single(
                    out.into_par_iter()
                        .map(|v| v.iter().map(|&x| x as f32).collect())
                        .collect(),
                )
            } else {
                TwiceSet::Double(out)
            };
            self.twice.built += 1;
            let seconds = t.elapsed().as_secs_f64();
            self.split.twice_builds += seconds;
            self.work[s].twice_builds += 1;
            self.work[s].twice_builds_seconds += seconds;
            return Ok(out);
        }
        Ok(self.twice.items[s].take().expect("held"))
    }

    fn put_twice(&mut self, s: usize, t: TwiceSet) {
        self.twice.items[s] = Some(t);
    }

    /// Make scale `s`'s real `2n` half spectrum (`-multiscale-fourier-resync`);
    /// a rebuilt spectrum has the same bits. Its time counts as a convolver build.
    fn ensure_shape2n(&mut self, s: usize) -> Result<(), String> {
        if self.shape2n.reserve(s) {
            let t = Instant::now();
            let sc = &self.scales[s];
            // On the beams' grid: `2n`, or radler's window grid with
            // `-minor-psf n` (issue #158).
            let grid = self.beams.first().map_or(2 * self.n, |b| b.grid());
            let (spectrum, _) =
                Convolver::real_spectrum_on(self.n, grid, sc.kernel_side, &sc.kernel)?;
            // In the precision of the beams it multiplies (the run's own
            // with the command line's beams).
            let single = self.beams.iter().all(|b| b.is_single());
            self.shape2n.items[s] = Some(ShapeSpectrum::new(spectrum, single));
            self.shape2n.built += 1;
            self.split.convolver_builds += t.elapsed().as_secs_f64();
        }
        Ok(())
    }
}

#[inline(always)]
fn sub_max_body(
    values: &[Vec<f64>],
    a: &[f64],
    scratch: &mut [f64],
    negative: bool,
) -> (usize, f64) {
    scratch.fill(0.0);
    for (v, &ak) in values.iter().zip(a) {
        let slice = &v[..scratch.len()];
        for (s, &vi) in scratch.iter_mut().zip(slice) {
            *s += ak * vi;
        }
    }
    let mut best = 0usize;
    let mut max = scratch[0];
    for (i, &v) in scratch.iter().enumerate() {
        let v = if negative { v.abs() } else { v };
        if v > max {
            best = i;
            max = v;
        }
    }
    (best, scratch[best])
}

fn sub_max_scalar(
    values: &[Vec<f64>],
    a: &[f64],
    scratch: &mut [f64],
    negative: bool,
) -> (usize, f64) {
    sub_max_body(values, a, scratch, negative)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn sub_max_avx2(
    values: &[Vec<f64>],
    a: &[f64],
    scratch: &mut [f64],
    negative: bool,
) -> (usize, f64) {
    sub_max_body(values, a, scratch, negative)
}

/// `argmax |Σ a_k v_k[i]|` over the selected pixels with radler's
/// `GetMaxComponent` order (`argmax Σ a_k v_k[i]` without negative
/// components); the signed integrated value.
fn sub_max(values: &[Vec<f64>], a: &[f64], scratch: &mut [f64], negative: bool) -> (usize, f64) {
    #[cfg(target_arch = "x86_64")]
    if has_avx2() {
        // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
        return unsafe { sub_max_avx2(values, a, scratch, negative) };
    }
    sub_max_scalar(values, a, scratch, negative)
}

/// Positions per task of [`subtract_and_max`]; the result does not depend
/// on it (each value is updated alone, and the maximum is the first of the
/// largest), so neither on the thread count.
/// 2,048 since 2026-12-06: the deep point-source loops of a 4800² image hold
/// 20-30 thousand positions for tens of thousands of components, which
/// 8,192 split over three tasks (research/speed-research-2.md, 4c).
const SUB_CHUNK: usize = 2048;

/// How many positions ahead [`subtract_and_max`] asks the cache for the
/// kernel value it will read (issue #512). The kernel of a large image is
/// as large as the last-level cache and every component reads it at a new
/// offset, one value per position, so the loop waits on memory. Chosen on
/// glacier (Ryzen 7 7700X), the only CPU measured: 64 is the best of 4 to
/// 256 at 4 and at 8 threads, 32 and 128 are close, 4 gains nothing
/// (`research/results/ms-prefetch-512/README.md`).
const PREFETCH_AHEAD: usize = 64;

/// A pointer shared by the tasks of [`subtract_and_max`], each of which
/// writes its own range of positions only.
#[derive(Clone, Copy)]
struct Shared(*mut f64);
// SAFETY: the tasks write disjoint ranges (see `subtract_and_max`).
unsafe impl Send for Shared {}
unsafe impl Sync for Shared {}

#[inline(always)]
#[allow(clippy::too_many_arguments)]
fn subtract_and_max_chunk_body<S, E>(
    ptrs: &[Shared],
    twice: &[S],
    pos_xy: &[(isize, isize)],
    centre: (isize, isize),
    n: usize,
    values: &[f64],
    a: &[f64],
    lo: usize,
    out: &mut [f64],
    negative: bool,
) -> (f64, usize)
where
    S: AsRef<[E]>,
    E: Copy + Into<f64>,
{
    let half = (n / 2) as isize;
    let (mx, my) = centre;
    let hi = lo + out.len();
    for (k, ptr) in ptrs.iter().enumerate() {
        // SAFETY: the caller guarantees disjoint `lo..hi` ranges across tasks
        // and `vals[k].len() >= hi`.
        let v = unsafe { std::slice::from_raw_parts_mut(ptr.0.add(lo), hi - lo) };
        let t = twice[k].as_ref();
        let ck = values[k];
        let xy = &pos_xy[lo..hi];
        for (j, (val, &(x, y))) in v.iter_mut().zip(xy).enumerate() {
            if let Some(&(fx, fy)) = xy.get(j + PREFETCH_AHEAD) {
                // The address may lie outside the kernel (a position
                // the clip below skips): it is never dereferenced.
                let at = (fy - my + half) * n as isize + (fx - mx + half);
                prefetch(t.as_ptr().wrapping_offset(at));
            }
            let (px, py) = (x - mx + half, y - my + half);
            if px >= 0 && px < n as isize && py >= 0 && py < n as isize {
                *val -= t[py as usize * n + px as usize].into() * ck;
            }
        }
    }
    out.fill(0.0);
    for (ptr, &ak) in ptrs.iter().zip(a) {
        // SAFETY: as above; positions `lo..hi` belong exclusively to this task.
        let v = unsafe { std::slice::from_raw_parts(ptr.0.add(lo), hi - lo) };
        for (s, &vi) in out.iter_mut().zip(v) {
            *s += ak * vi;
        }
    }
    let mut best = (f64::NEG_INFINITY, usize::MAX);
    for (j, &t) in out.iter().enumerate() {
        let v = if negative { t.abs() } else { t };
        if v > best.0 {
            best = (v, lo + j);
        }
    }
    best
}

#[allow(clippy::too_many_arguments)]
unsafe fn subtract_and_max_chunk_scalar<S, E>(
    ptrs: &[Shared],
    twice: &[S],
    pos_xy: &[(isize, isize)],
    centre: (isize, isize),
    n: usize,
    values: &[f64],
    a: &[f64],
    lo: usize,
    out: &mut [f64],
    negative: bool,
) -> (f64, usize)
where
    S: AsRef<[E]>,
    E: Copy + Into<f64>,
{
    subtract_and_max_chunk_body(ptrs, twice, pos_xy, centre, n, values, a, lo, out, negative)
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
#[allow(clippy::too_many_arguments)]
unsafe fn subtract_and_max_chunk_avx2<S, E>(
    ptrs: &[Shared],
    twice: &[S],
    pos_xy: &[(isize, isize)],
    centre: (isize, isize),
    n: usize,
    values: &[f64],
    a: &[f64],
    lo: usize,
    out: &mut [f64],
    negative: bool,
) -> (f64, usize)
where
    S: AsRef<[E]>,
    E: Copy + Into<f64>,
{
    subtract_and_max_chunk_body(ptrs, twice, pos_xy, centre, n, values, a, lo, out, negative)
}

/// One component's subtraction from every channel's selected values
/// (`v_k[i] -= twice_k[p_i - c + half] * values_k`, as the per-channel loop
/// did) fused with [`sub_max`] on the result: positions in tasks of
/// [`SUB_CHUNK`], every channel per task, then the first of the largest.
/// Bit for bit the per-channel loop and [`sub_max`] (research/run-speed.md):
/// `sub_max` starts from position 0's signed value, which is at most its
/// compared value, so its scan ends on the first of the largest unless
/// position 0 is NaN.
#[allow(clippy::too_many_arguments)]
fn subtract_and_max<S, E>(
    vals: &mut [Vec<f64>],
    twice: &[S],
    pos_xy: &[(isize, isize)],
    centre: (isize, isize),
    n: usize,
    values: &[f64],
    a: &[f64],
    scratch: &mut [f64],
    negative: bool,
) -> (usize, f64)
where
    S: AsRef<[E]> + Sync,
    E: Copy + Into<f64> + Sync,
{
    let np = pos_xy.len();
    assert!(vals.iter().all(|v| v.len() >= np) && scratch.len() >= np);
    let ptrs: Vec<Shared> = vals.iter_mut().map(|v| Shared(v.as_mut_ptr())).collect();
    let ptrs = &ptrs;
    let use_avx2 = has_avx2();
    let _ = use_avx2;
    let task = |c: usize, out: &mut [f64]| -> (f64, usize) {
        let lo = c * SUB_CHUNK;
        #[cfg(target_arch = "x86_64")]
        if use_avx2 {
            // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`,
            // and `lo..lo + out.len()` is disjoint across tasks and `<= np`.
            return unsafe {
                subtract_and_max_chunk_avx2(
                    ptrs, twice, pos_xy, centre, n, values, a, lo, out, negative,
                )
            };
        }
        // SAFETY: `lo..lo + out.len()` is disjoint across tasks and `<= np`.
        unsafe {
            subtract_and_max_chunk_scalar(
                ptrs, twice, pos_xy, centre, n, values, a, lo, out, negative,
            )
        }
    };
    let scratch = &mut scratch[..np];
    let (_, found) = if np <= 2 * SUB_CHUNK {
        scratch
            .chunks_mut(SUB_CHUNK)
            .enumerate()
            .map(|(c, out)| task(c, out))
            .fold((f64::NEG_INFINITY, usize::MAX), first_largest)
    } else {
        scratch
            .par_chunks_mut(SUB_CHUNK)
            .enumerate()
            .map(|(c, out)| task(c, out))
            .reduce(|| (f64::NEG_INFINITY, usize::MAX), first_largest)
    };
    if scratch[0].is_nan() || found == usize::MAX {
        return (0, scratch[0]);
    }
    (found, scratch[found])
}

/// Asks the cache for the line at `p` ahead of its use. No memory is read
/// and no result can change; `p` need not be a valid address.
#[inline(always)]
fn prefetch<E>(p: *const E) {
    #[cfg(target_arch = "x86_64")]
    // SAFETY: a prefetch is a hint that faults on no address.
    unsafe {
        std::arch::x86_64::_mm_prefetch(p as *const i8, std::arch::x86_64::_MM_HINT_T0)
    };
    #[cfg(not(target_arch = "x86_64"))]
    let _ = p;
}

/// The larger of two (value, index) maxima, the lower index on ties.
fn first_largest(a: (f64, usize), b: (f64, usize)) -> (f64, usize) {
    if b.0 > a.0 || (b.0 == a.0 && b.1 < a.1) {
        b
    } else {
        a
    }
}

/// Multiscale deconvolution of `channels` (a measurement, the beam from its
/// `2n` PSF and the `n × n` PSF crop each), joined with channel weights
/// `weights` (one channel of weight one: a plain run), the polynomial `fit`
/// applied to every component's channel values when given. `beam_pixels` is
/// the theoretic beam in pixels (at most 0 or not finite: one pixel, as radler).
pub fn run_multiscale<M: Measurement>(
    channels: &[(&M, &Beam, &[f64])],
    weights: &[f64],
    fit: Option<&PolynomialFit>,
    settings: &Settings,
    ms: &MultiscaleSettings,
    beam_pixels: f64,
) -> Result<Multiscale, String> {
    run_multiscale_masked(channels, weights, fit, settings, ms, beam_pixels, None)
}

/// [`run_multiscale`] with clean masks (task G4, `research/g4-masks.md`):
/// the FITS mask confines the scale peaks and the sub-minor loops' pixels;
/// the automatic mask follows radler's stages with one mask per scale.
pub fn run_multiscale_masked<M: Measurement>(
    channels: &[(&M, &Beam, &[f64])],
    weights: &[f64],
    fit: Option<&PolynomialFit>,
    settings: &Settings,
    ms: &MultiscaleSettings,
    beam_pixels: f64,
    masking: Option<&super::mask::Masking>,
) -> Result<Multiscale, String> {
    use super::mask;
    let start = Instant::now();
    let s = settings;
    let kc = channels.len();
    if kc == 0 || weights.len() != kc {
        return Err("one weight per channel is needed".into());
    }
    if weights.iter().any(|&w| !(w > 0.0 && w.is_finite())) {
        return Err("every channel needs a positive weight".into());
    }
    if fit.is_some_and(|f| f.frequencies.len() != kc) {
        return Err("the fit needs one frequency per channel".into());
    }
    let n = channels[0].0.side();
    if channels
        .iter()
        .any(|(m, b, p)| m.side() != n || b.n != n || p.len() != n * n)
    {
        return Err("every channel's measurement, beam and PSF must have the image side".into());
    }
    if !(s.gain > 0.0 && s.gain < 2.0) {
        return Err("the gain must be in (0, 2)".into());
    }
    if !(ms.sub_minor_gain > 0.0 && ms.sub_minor_gain <= 1.0) {
        return Err("-multiscale-gain must be in (0, 1]".into());
    }
    if !(ms.scale_bias > 0.0 && ms.scale_bias.is_finite()) {
        return Err("-multiscale-scale-bias must be positive".into());
    }
    if ms.scales.iter().any(|&v| !(v >= 0.0 && v.is_finite())) {
        return Err("-multiscale-scales must be non-negative".into());
    }
    if ms.positive_from.is_some_and(|b| !b.valid()) {
        return Err("-no-negative-from-scale must be positive".into());
    }
    match s.cycle_stop {
        CycleStop::PeakFraction(_) | CycleStop::MeasuredStale { .. } | CycleStop::Threshold => {}
        _ => {
            return Err(
                "-multiscale takes -mgain, the measured rule or -minor-to-threshold \
                 (research/g5-multiscale.md)"
                    .into(),
            );
        }
    }
    if s.audit {
        return Err("-multiscale does not take -audit".into());
    }
    let beam = if beam_pixels > 0.0 && beam_pixels.is_finite() {
        beam_pixels
    } else {
        1.0
    };
    let wsum: f64 = weights.iter().sum();
    let a: Vec<f64> = weights.iter().map(|w| w / wsum).collect();
    let level = s.level.unwrap_or_else(kernels::level);
    let positive_from = ms.positive_from.map(|b| b.pixels(beam));
    // The scales, their shapes and radler's numbers on the integrated PSF.
    let values = scale_list(beam, n, ms);
    let psf_int = integrate(
        &channels.iter().map(|c| c.2.to_vec()).collect::<Vec<_>>(),
        &a,
    );
    let mut scales = Vec::with_capacity(values.len());
    for (i, &v) in values.iter().enumerate() {
        let (side, kernel) = shape_function(v, n, ms.shape);
        if side > 2 * n - 1 {
            return Err(format!("the scale {v} needs a shape wider than the image"));
        }
        // radler logs the automatic scale 0's kernel peak at 2b.
        let logged = if ms.scales.is_empty() && i == 0 {
            beam * 2.0
        } else {
            v
        };
        let (ks, kv) = shape_function(logged, n, ms.shape);
        scales.push(Scale {
            scale: v,
            kernel_side: side,
            kernel,
            kernel_peak: kv[ks / 2 + (ks / 2) * ks],
            bias: 1.0,
            psf_peak: 0.0,
            gain: 0.0,
            active: true,
            negative: ms.allow_negative && !positive_from.is_some_and(|b| v >= b),
            value: 0.0,
            pixel: 0,
            components: 0,
            flux: 0.0,
        });
    }
    // radler's `Transform` is circular on the n × n PSF: the shape summed
    // with the PSF wrapped around its edges, at the centre. Post hoc
    // (research/g5-multiscale.md): the linear sum missed radler's by 3e-4
    // at the 922-pixel scale of S2. Issue #54 (research/gemclean-54.md): a
    // scale whose convolved PSF has no positive peak (the largest automatic
    // scale on sparse coverage, about n / 2.5 pixels) is dropped with a
    // warning; radler keeps it with gain `g / peak`. Scale 0, or no scale
    // left, is still an error. A run that drops nothing is unchanged.
    let mut dropped = Vec::new();
    let mut kept_values = Vec::with_capacity(values.len());
    let mut kept = Vec::with_capacity(scales.len());
    for (mut sc, &v) in scales.into_iter().zip(&values) {
        let psf_peak = circular_peak(&psf_int, n, &sc.kernel, sc.kernel_side);
        if psf_peak > 0.0 && psf_peak.is_finite() {
            sc.psf_peak = psf_peak;
            kept.push(sc);
            kept_values.push(v);
        } else if v == 0.0 {
            return Err(format!(
                "the PSF convolved with scale {v} has no positive peak"
            ));
        } else {
            dropped.push((v, psf_peak));
        }
    }
    if kept.is_empty() {
        return Err("no multiscale scale has a PSF with a positive peak".into());
    }
    let scales = kept;
    let values = kept_values;
    // The resync this run uses; from here `ms` says it (the caches hold a third
    // one only with the Fourier resync).
    let (fourier, line) = resolve_fourier(ms, scales.iter().map(|sc| (sc.scale, sc.kernel_side)))?;
    if let Some(line) = line {
        println!("{line}");
    }
    // `-minor-psf n` (issue #158): the beams are radler's window, which only
    // the Fourier resync's update uses.
    if !fourier && channels.iter().any(|c| c.1.grid() != 2 * c.1.n) {
        return Err(
            "-minor-psf n needs the multiscale Fourier resync, which this run does not use \
             (research/minor-psf-158.md)"
                .into(),
        );
    }
    let ms = &ms.with_fourier(fourier);
    // Every convolver is counted as the widest; a twice-convolved PSF is
    // n × n per channel.
    let widest = scales.iter().map(|sc| sc.kernel_side).max().unwrap_or(1);
    let convolver_bytes = convolver_bytes(n, widest);
    let count = scales.len();
    // The channels at once that the budget holds beside the caches
    // (research/gemclean-memlimit.md, section 8).
    let hold = cache_hold(ms, n, kc, count, convolver_bytes);
    let capacities = cache_capacities(ms, n, kc, count, convolver_bytes);
    let width = channels_at_once(ms.budget, n, kc, hold);
    let maxima_width = maxima_at_once(ms.budget, n, hold, width);
    if let Some(b) = ms.budget {
        let gib = |x: usize| x as f64 / (1u64 << 30) as f64;
        println!(
            "multiscale memory: {width} of {kc} channels at once (lane {:.2} GiB each; caches up to {:.2} GiB; budget {:.2} GiB)",
            gib(lane_bytes(n)),
            gib(hold),
            gib(b)
        );
        if hold + lane_bytes(n) > b {
            println!(
                "multiscale memory: the caches and one lane need {:.2} GiB, above the budget; -memory-limit is not checked on this path",
                gib(hold + lane_bytes(n))
            );
        }
    }
    let mut run = Run {
        n,
        beams: channels.iter().map(|c| c.1).collect(),
        psfs: channels.iter().map(|c| c.2).collect(),
        scales,
        convolvers: Cache::new(count, capacities.0),
        twice: Cache::new(count, capacities.1),
        single: ms.single,
        spare: Vec::new(),
        convolutions: 0,
        clean: masking.and_then(|m| m.fits.clone()),
        clean_scales: Vec::new(),
        masks: Vec::new(),
        track: false,
        use_masks: false,
        after_auto: masking.is_some_and(|m| m.fits_after_auto && m.auto.is_some()),
        deep: Vec::new(),
        deep_generation: None,
        split: Split::default(),
        work: vec![ScaleWork::default(); count],
        shape2n: Cache::new(count, capacities.2),
        lanes: (0..width).map(|_| Lane::default()).collect(),
        maxima_lanes: Vec::new(),
        mask_rows: vec![None; count],
        masks_generation: 0,
        maxima_width,
    };
    if ms.mask_bounds_scales
        && let Some(fits) = run.clean.as_ref()
    {
        let distance = mask::distance_squared_to_outside(fits, n);
        run.clean_scales = run
            .scales
            .iter()
            .map(|sc| mask::eroded(fits, &distance, support_radius_squared(sc)))
            .collect();
        for (sc, m) in run.scales.iter().zip(&run.clean_scales) {
            println!(
                "multiscale: scale {:.0} px may centre on {} of the mask's {} pixels",
                sc.scale,
                m.iter().filter(|&&v| v).count(),
                fits.iter().filter(|&&v| v).count()
            );
        }
    }
    let mut auto = match masking.and_then(|m| m.auto) {
        Some(am) => Some(mask::AutoState::new(
            am,
            s.auto_threshold,
            s.threshold,
            super::auto_mask_mgain(s.cycle_stop)?,
        )),
        None => None,
    };
    let auto_mgain = match auto.as_ref() {
        Some(am) => am.mgain,
        None => 0.0,
    };
    if auto.is_some() {
        // The masks of an earlier run are continued (`-start-model` with its
        // masks file): phase 1 tracks into them, phase 2 cleans inside them.
        run.masks = match masking.and_then(|m| m.seed.as_ref()) {
            Some(seed) => {
                let scales: Vec<f64> = run.scales.iter().map(|sc| sc.scale).collect();
                seed.check(&scales)?;
                if seed.planes.iter().any(|p| p.len() != n * n) {
                    return Err("the start masks are not of this image's size".into());
                }
                seed.planes.clone()
            }
            None => vec![vec![false; n * n]; count],
        };
        run.masks_generation += 1;
    }
    for sc in run.scales.iter_mut() {
        sc.gain = s.gain / sc.psf_peak;
    }
    let mut tracer = match &ms.trace {
        Some(path) => Some(Tracer::new(path, &run)?),
        None => None,
    };
    for (sc, &v) in run.scales.iter_mut().zip(&values) {
        sc.bias = bias_factor(v, beam, values.len(), ms.scale_bias);
    }
    drop(psf_int);
    memory::mark("multiscale: scales");
    let mut timings = Timings::default();
    let mut models = vec![vec![0.0; n * n]; kc];
    let t = Instant::now();
    let mut residuals = Vec::with_capacity(kc);
    let mut qs = Vec::with_capacity(kc);
    for (k, (m, _, _)) in channels.iter().enumerate() {
        let (r, q) = m.residual(&models[k])?;
        residuals.push(r);
        qs.push(q);
    }
    timings.initial = t.elapsed().as_secs_f64();
    let dirty = Aside::of(&residuals);
    let mut residual_int = integrate(&residuals, &a);
    let dirty_int = residual_int.clone();
    let weighted = |q: &[f64]| q.iter().zip(&a).map(|(q, a)| a * q).sum::<f64>();
    let q0 = weighted(&qs);
    let mut q = q0;
    let mut stale_per_flux = 0.0_f64;
    let mut steps: Vec<CleanStep> = Vec::new();
    let mut step_scales: Vec<u32> = Vec::new();
    let mut cycles: Vec<Cycle> = Vec::new();
    let mut end = MultiscaleEnd::Normal;
    let mut sub_minor_loops = 0usize;
    let mut values_ch = vec![0.0; kc];
    // Per scale the cycle's components (pixels, then per pixel one value per
    // channel) for the Fourier resync's model at the cycle's end.
    let mut pending: Vec<(Vec<usize>, Vec<f64>)> = vec![(Vec::new(), Vec::new()); count];
    let mut target_threshold;
    let stop = loop {
        let mut auto_stop = None;
        let index = cycles.len() + 1;
        let mut gain = s.gain;
        let mut threshold = match auto.as_mut() {
            None => effective_threshold(&residual_int, s),
            Some(am) => {
                let c = am.begin(index, &residual_int);
                if c.gain_doubled {
                    gain = (2.0 * s.gain).min(1.0);
                }
                // Phase 1 tracks the scale masks, phase 2 cleans inside them.
                run.use_masks = c.use_auto;
                run.track = !c.use_auto;
                if run.use_masks {
                    run.refresh_deep();
                }
                for sc in &mut run.scales {
                    sc.gain = gain / sc.psf_peak;
                }
                c.threshold
            }
        };
        target_threshold = auto.as_ref().map_or(threshold, |a| a.final_threshold);
        for sc in &mut run.scales {
            sc.active = true;
        }
        run.find_maxima(&residual_int)?;
        if let Some(tr) = tracer.as_mut() {
            tr.sub_minor_loop(&run, &residual_int, &[("cycle", index.to_string())])?;
        }
        let Some(mut sel) = run.select() else {
            end = MultiscaleEnd::Stalled;
            break StopReason::Threshold;
        };
        let mut first_peak = (run.scales[sel].value * run.scales[sel].bias).abs();
        if auto.is_none() && (first_peak < threshold || first_peak == 0.0) {
            break StopReason::Threshold;
        }
        if steps.len() >= s.max_components {
            break StopReason::Components;
        }
        if cycles.len() >= s.max_major {
            break StopReason::MajorCycles;
        }
        let mut ct = Timings::default();
        // The Fourier resync leaves the models alone until the cycle's end and
        // reads their start only after it, so it copies them there.
        let mut models_major = if fourier { Vec::new() } else { models.clone() };
        let mut maps = residuals.clone();
        let mut work_int = residual_int.clone();
        let taken_before = steps.len();
        let stale_used = stale_per_flux;
        let mut abs_flux = 0.0_f64;
        let first_cycle = cycles.is_empty();
        let mut stop_rule = s.cycle_stop;
        let cycle_level = |abs_flux: f64, first_peak: f64, rule: CycleStop| -> f64 {
            match rule {
                CycleStop::PeakFraction(g) => (1.0 - g) * first_peak,
                CycleStop::MeasuredStale { rho, g, floor } => {
                    if first_cycle {
                        (1.0 - g) * first_peak
                    } else {
                        (rho * stale_used * abs_flux).max(floor * first_peak)
                    }
                }
                _ => 0.0,
            }
        };
        // radler's `isFinalThreshold`: when the threshold is the cycle's level
        // from the start, the run ends with this cycle (post hoc, research/
        // g5-multiscale.md: on S2 the exact checks after it added 17 cycles of
        // a few components each just above the threshold).
        let is_final = s.cycle_stop != CycleStop::Threshold
            && threshold > cycle_level(0.0, first_peak, stop_rule);
        let mut countdown = 8usize.max(run.scales.len() * 3 / 2);
        let mut diverging = false;
        let mut minor_stop = MinorStop::PeakRule;
        let mut budget_stop = None;
        let minor_start = Instant::now();
        let mut stage = 0;
        'stages: loop {
            loop {
                let level_now = cycle_level(abs_flux, first_peak, stop_rule).max(threshold);
                let sc_peak = (run.scales[sel].value * run.scales[sel].bias).abs();
                if steps.len() >= s.max_components {
                    minor_stop = MinorStop::Budget;
                    // The last pick may itself have reached the threshold.
                    if sc_peak > threshold {
                        budget_stop = Some(StopReason::Components);
                    }
                    break;
                }
                let below = sc_peak <= level_now;
                if below || countdown == 0 || diverging {
                    if !below && countdown == 0 && !diverging {
                        budget_stop = Some(StopReason::CycleBudget);
                    }
                    minor_stop = if below && level_now <= threshold {
                        MinorStop::Threshold
                    } else {
                        MinorStop::PeakRule
                    };
                    break;
                }
                // The convolved channel residuals at this scale, and its twice-
                // convolved PSFs.
                let t_maps = Instant::now();
                // Scale 0's convolved maps are the maps: read in place.
                let mut made = if run.scales[sel].scale == 0.0 {
                    None
                } else {
                    Some(run.convolve_maps(sel, &maps)?)
                };
                let conv: &[Vec<f64>] = made.as_deref().unwrap_or(&maps);
                let seconds = t_maps.elapsed().as_secs_f64();
                run.split.map_convolutions += seconds;
                run.work[sel].map_convolutions += seconds;
                let loop_peak = sc_peak;
                let flux_before = abs_flux;
                let steps_before = steps.len();
                let t_positions = Instant::now();
                let bias = run.scales[sel].bias;
                let gain_s = run.scales[sel].gain;
                let sub_gain_level = sc_peak * (1.0 - ms.sub_minor_gain);
                let mut first_sub = sub_gain_level;
                if level_now > first_sub {
                    first_sub = level_now;
                    countdown -= 1;
                }
                let thr = first_sub / bias;
                let border = (run.scales[sel].scale * 0.5).ceil() as usize;
                // The selected pixels (`findPeakPositions`).
                let lo = border;
                let hi = n.saturating_sub(border).max(lo);
                // Rows in parallel, joined in raster order (research/run-speed.md).
                let mask = run.mask_of(sel);
                let negative = run.scales[sel].negative;
                let aw = &a[..];
                let positions: Vec<usize> = (lo..hi)
                    .into_par_iter()
                    .flat_map_iter(|row| {
                        (lo..hi).filter_map(move |col| {
                            let p = row * n + col;
                            let mut v = 0.0;
                            for k in 0..kc {
                                v += aw[k] * conv[k][p];
                            }
                            let v = if negative { v.abs() } else { v };
                            (v >= thr && mask.is_none_or(|m| m[p])).then_some(p)
                        })
                    })
                    .collect();
                if positions.is_empty() {
                    end = MultiscaleEnd::Stalled;
                    minor_stop = MinorStop::PeakRule;
                    break;
                }
                sub_minor_loops += 1;
                let seconds = t_positions.elapsed().as_secs_f64();
                run.split.positions += seconds;
                let t_components = Instant::now();
                let np = positions.len();
                run.work[sel].positions_seconds += seconds;
                run.work[sel].loops += 1;
                run.work[sel].positions += np;
                let mut vals: Vec<Vec<f64>> = (0..kc)
                    .map(|k| positions.iter().map(|&p| conv[k][p]).collect())
                    .collect();
                if let Some(images) = made.take() {
                    run.recycle(images);
                }
                let mut sub_model: Vec<Vec<f64>> = vec![vec![0.0; np]; kc];
                let mut scratch = vec![0.0; np];
                let (mut mc, mut maxv) = sub_max(&vals, &a, &mut scratch, negative);
                let start_value = maxv.abs();
                // Scale 0's twice-convolved PSFs are the PSFs: read in place,
                // no copy and no place in the cache.
                let psfs = run.psfs.clone();
                let twice = if run.scales[sel].scale == 0.0 {
                    None
                } else {
                    Some(run.take_twice(sel)?)
                };
                let pos_xy: Vec<(isize, isize)> = positions
                    .iter()
                    .map(|&p| ((p % n) as isize, (p / n) as isize))
                    .collect();
                while maxv.abs() > thr && steps.len() < s.max_components && !diverging {
                    for k in 0..kc {
                        values_ch[k] = vals[k][mc] * gain_s;
                    }
                    if let Some(f) = fit {
                        f.fit_and_evaluate(&mut values_ch);
                    }
                    let (mx, my) = pos_xy[mc];
                    for k in 0..kc {
                        let c = values_ch[k];
                        sub_model[k][mc] += c;
                        abs_flux += a[k] * c.abs();
                    }
                    let mut integrated = 0.0;
                    for k in 0..kc {
                        integrated += a[k] * values_ch[k];
                    }
                    run.scales[sel].flux += integrated;
                    run.scales[sel].components += 1;
                    steps.push(CleanStep {
                        pixel: positions[mc],
                        peak: maxv,
                    });
                    step_scales.push(sel as u32);
                    if let Some(am) = auto.as_mut() {
                        am.record_pick(run.mask_of(sel), positions[mc]);
                    }
                    (mc, maxv) = match &twice {
                        Some(TwiceSet::Double(t)) => subtract_and_max(
                            &mut vals,
                            t,
                            &pos_xy,
                            (mx, my),
                            n,
                            &values_ch,
                            &a,
                            &mut scratch,
                            negative,
                        ),
                        Some(TwiceSet::Single(t)) => subtract_and_max(
                            &mut vals,
                            t,
                            &pos_xy,
                            (mx, my),
                            n,
                            &values_ch,
                            &a,
                            &mut scratch,
                            negative,
                        ),
                        None => subtract_and_max(
                            &mut vals,
                            &psfs,
                            &pos_xy,
                            (mx, my),
                            n,
                            &values_ch,
                            &a,
                            &mut scratch,
                            negative,
                        ),
                    };
                    if ms.divergence_limit != 0.0 {
                        diverging = maxv.abs() > start_value * ms.divergence_limit;
                    }
                }
                if let Some(t) = twice {
                    run.put_twice(sel, t);
                }
                let seconds = t_components.elapsed().as_secs_f64();
                run.split.components += seconds;
                run.work[sel].components += seconds;
                if run.track {
                    for (i, &p) in positions.iter().enumerate() {
                        if sub_model.iter().any(|m| m[i] != 0.0) {
                            run.masks[sel][p] = true;
                        }
                    }
                    run.masks_generation += 1;
                }
                if ms.divergence_limit != 0.0 && maxv.abs() > first_peak * ms.divergence_limit {
                    diverging = true;
                }
                if diverging {
                    end = MultiscaleEnd::Diverged;
                }
                // The components, convolved with the shape, join the model; the
                // working maps are made exact for each channel's beam.
                let tr = Instant::now();
                if fourier {
                    // research/p10-fourier-minor.md: map −= B (S C) in one FFT
                    // pair per channel; the model waits for the cycle's end.
                    // `conv_buf` is zero outside each channel's scatter.
                    let shaped = run.scales[sel].scale != 0.0;
                    if shaped {
                        run.ensure_shape2n(sel)?;
                    }
                    let (pix, vals_p) = &mut pending[sel];
                    for (i, &p) in positions.iter().enumerate() {
                        if sub_model.iter().any(|m| m[i] != 0.0) {
                            pix.push(p);
                            vals_p.extend(sub_model.iter().map(|m| m[i]));
                        }
                    }
                    // The channels at once, each in its own lane, whose
                    // image is zero outside the scatter
                    // (research/conv-channel-parallel.md).
                    let t_beam = Instant::now();
                    let spectrum = if shaped {
                        Some(
                            run.shape2n.items[sel]
                                .as_ref()
                                .expect("made above")
                                .factor(),
                        )
                    } else {
                        None
                    };
                    let (beams, positions, sub_model) = (&run.beams, &positions, &sub_model);
                    by_lanes(&mut maps, &mut run.lanes, |k, map, lane| {
                        let buf = lane.buf(n);
                        for (i, &p) in positions.iter().enumerate() {
                            buf[p] = sub_model[k][i];
                        }
                        // map −= B (S C), the subtraction inside the
                        // convolution's last pass.
                        beams[k].convolve_combine_with(
                            &lane.buf,
                            spectrum,
                            map,
                            Combine::Sub,
                            &mut lane.work,
                        );
                        for &p in positions {
                            lane.buf[p] = 0.0;
                        }
                    });
                    run.split.resync_beam += t_beam.elapsed().as_secs_f64();
                    run.convolutions += kc as u64;
                } else {
                    // Two passes over the channels, each with the channels at
                    // once in their own lanes (research/conv-channel-parallel.md):
                    // the components convolved with the shape join the model;
                    // then the map is the residual less the beam convolved with
                    // the cycle's model change. Each lane's image is zero
                    // before and after.
                    let t_shape = Instant::now();
                    let shaped = run.ensure_convolver(sel)?;
                    let conv = if shaped {
                        run.convolvers.items[sel].as_ref()
                    } else {
                        None
                    };
                    let (positions, sub_model) = (&positions, &sub_model);
                    by_lanes(&mut models, &mut run.lanes, |k, model, lane| {
                        let buf = lane.buf(n);
                        for (i, &p) in positions.iter().enumerate() {
                            buf[p] = sub_model[k][i];
                        }
                        // model += S C (scale 0: C); the beam pass
                        // below rewrites the whole lane image.
                        match conv {
                            Some(c) => c.apply_combine_with(
                                &lane.buf,
                                model,
                                &mut lane.work,
                                None,
                                Combine::Add,
                            ),
                            None => model
                                .par_iter_mut()
                                .zip(lane.buf.par_iter())
                                .for_each(|(m, d)| *m += d),
                        }
                    });
                    run.split.resync_shape += t_shape.elapsed().as_secs_f64();
                    if shaped {
                        run.convolutions += kc as u64;
                    }
                    let t_beam = Instant::now();
                    let (beams, models, models_major, residuals) =
                        (&run.beams, &models, &models_major, &residuals);
                    by_lanes(&mut maps, &mut run.lanes, |k, map, lane| {
                        lane.buf
                            .par_iter_mut()
                            .zip(models[k].par_iter())
                            .zip(models_major[k].par_iter())
                            .for_each(|((d, m), b)| *d = m - b);
                        beams[k].convolve_in_place_with(&mut lane.buf, None, &mut lane.work);
                        map.par_iter_mut()
                            .zip(residuals[k].par_iter())
                            .zip(lane.buf.par_iter_mut())
                            .for_each(|((w, r), b)| {
                                *w = r - *b;
                                *b = 0.0;
                            });
                    });
                    run.split.resync_beam += t_beam.elapsed().as_secs_f64();
                    run.convolutions += kc as u64;
                }
                work_int = integrate(&maps, &a);
                let seconds = tr.elapsed().as_secs_f64();
                ct.resync += seconds;
                run.work[sel].resync += seconds;
                run.activate(sel, gain);
                run.find_maxima(&work_int)?;
                if let Some(tr) = tracer.as_mut() {
                    tr.sub_minor_loop(
                        &run,
                        &work_int,
                        &[
                            ("cycle", index.to_string()),
                            ("stage", stage.to_string()),
                            ("loop", sub_minor_loops.to_string()),
                            ("scale", sel.to_string()),
                            ("positions", np.to_string()),
                            ("components", (steps.len() - steps_before).to_string()),
                            ("abs_flux", super::json::num(abs_flux - flux_before)),
                            ("peak", super::json::num(loop_peak)),
                            ("level", super::json::num(level_now)),
                            ("end_value", super::json::num(maxv.abs() * bias)),
                        ],
                    )?;
                }
                match run.select() {
                    Some(next) => sel = next,
                    None => {
                        end = MultiscaleEnd::Stalled;
                        break;
                    }
                }
                if diverging {
                    break;
                }
            }
            // The automatic mask (task G4): radler's decision after the first
            // minor loop and the continued one, inside the scale masks.
            if let Some(am) = auto.as_mut().filter(|_| stage == 0) {
                stage = 1;
                let radler_final = threshold > (1.0 - auto_mgain) * first_peak;
                let end_peak = (run.scales[sel].value * run.scales[sel].bias).abs();
                let hand_back = !radler_final
                    && !diverging
                    && end != MultiscaleEnd::Stalled
                    && steps.len() < s.max_components;
                let stage_end = mask::StageEnd {
                    stop: (!hand_back).then_some(budget_stop.unwrap_or(StopReason::Threshold)),
                    start_peak: first_peak,
                    end_peak,
                };
                let (reason, cont) = am.end_stage(
                    index,
                    stage_end,
                    index < s.max_major,
                    steps.len() < s.max_components,
                );
                auto_stop = reason;
                if let Some(k) = cont {
                    run.use_masks = true;
                    run.track = false;
                    run.refresh_deep();
                    for sc in &mut run.scales {
                        sc.active = true;
                    }
                    run.find_maxima(&work_int)?;
                    if let Some(tr) = tracer.as_mut() {
                        tr.sub_minor_loop(
                            &run,
                            &work_int,
                            &[("cycle", index.to_string()), ("stage", "1".to_string())],
                        )?;
                    }
                    if let Some(next) = run.select() {
                        sel = next;
                        first_peak = (run.scales[sel].value * run.scales[sel].bias).abs();
                        threshold = k.threshold;
                        stop_rule = CycleStop::PeakFraction(k.gain);
                        countdown = 8usize.max(run.scales.len() * 3 / 2);
                        continue 'stages;
                    }
                }
            }
            break;
        }
        if fourier {
            // The cycle's components, convolved with their shapes once per
            // scale and channel, join the model (research/p10-fourier-minor.md).
            let tr = Instant::now();
            models_major = models.clone();
            for (sc, (pix, vals_p)) in pending.iter_mut().enumerate() {
                if pix.is_empty() {
                    continue;
                }
                if !run.ensure_convolver(sc)? {
                    for (k, model) in models.iter_mut().enumerate() {
                        for (j, &p) in pix.iter().enumerate() {
                            model[p] += vals_p[j * kc + k];
                        }
                    }
                } else {
                    // The channels at once, each in its own lane
                    // (research/conv-channel-parallel.md).
                    let t_shape = Instant::now();
                    let conv = run.convolvers.items[sc].as_ref().expect("made above");
                    let (pix, vals_p) = (&*pix, &*vals_p);
                    by_lanes(&mut models, &mut run.lanes, |k, model, lane| {
                        let buf = lane.buf(n);
                        for (j, &p) in pix.iter().enumerate() {
                            buf[p] += vals_p[j * kc + k];
                        }
                        conv.apply_combine_with(
                            &lane.buf,
                            model,
                            &mut lane.work,
                            None,
                            Combine::Add,
                        );
                        for &p in pix {
                            lane.buf[p] = 0.0;
                        }
                    });
                    run.split.resync_shape += t_shape.elapsed().as_secs_f64();
                    run.convolutions += kc as u64;
                }
                pix.clear();
                vals_p.clear();
            }
            ct.resync += tr.elapsed().as_secs_f64();
        }
        // Not held through the major cycle.
        run.spare = Vec::new();
        ct.minor = minor_start.elapsed().as_secs_f64() - ct.resync;
        memory::mark(&format!("cycle {}: minor", cycles.len() + 1));
        // The predicted misfit change, exact for the image-domain beams, as
        // an ordered sum (`ordered_dot`). Reported only; CLEAN does not use it.
        let mut predicted = 0.0;
        for k in 0..kc {
            let dot = ordered_dot(&models[k], &models_major[k], &residuals[k], &maps[k]);
            predicted -= 0.5 * a[k] * dot;
        }
        // Not read again: the major cycle does without them
        // (research/multiscale-memlimit.md).
        drop(models_major);
        drop(maps);
        let tm = Instant::now();
        let mut next = Vec::with_capacity(kc);
        for (k, (m, _, _)) in channels.iter().enumerate() {
            let (r, qk) = m.residual(&models[k])?;
            next.push(r);
            qs[k] = qk;
        }
        ct.major = tm.elapsed().as_secs_f64();
        let next_int = integrate(&next, &a);
        let q_next = weighted(&qs);
        let stale_linf = next_int
            .par_iter()
            .zip(work_int.par_iter())
            .map(|(x, y)| (x - y).abs())
            .reduce(|| 0.0, f64::max);
        if abs_flux > 0.0 {
            stale_per_flux = stale_linf / abs_flux;
        }
        let components = steps.len() - taken_before;
        let dq_exact = q_next - q;
        let gap = dq_exact - predicted;
        // A continued mask stage can set its own minor stop. Report the
        // multiscale end after both stages and the usual major residual.
        if end == MultiscaleEnd::Diverged {
            minor_stop = MinorStop::Diverged;
        }
        super::progress(cycles.len(), first_peak, threshold, steps.len(), start);
        cycles.push(Cycle {
            index: cycles.len(),
            components,
            resyncs: Resyncs::default(),
            stop: minor_stop,
            peak_start: first_peak,
            threshold,
            fraction: 0.0,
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
            bound_linf: 0.0,
            bound_violations: 0,
            tau_min: f64::NAN,
            timings: ct,
        });
        timings.minor += ct.minor;
        timings.resync += ct.resync;
        timings.major += ct.major;
        residuals = next;
        residual_int = next_int;
        q = q_next;
        if minor_stop == MinorStop::Diverged {
            break StopReason::Diverged;
        }
        if auto.is_some() {
            if let Some(reason) = auto_stop {
                break reason;
            }
            continue;
        }
        if components == 0 {
            end = MultiscaleEnd::Stalled;
            break StopReason::Threshold;
        }
        if is_final {
            // Planning a final cycle does not mean its minor loop got there.
            break budget_stop.unwrap_or(StopReason::Threshold);
        }
    };
    timings.total = start.elapsed().as_secs_f64();
    let model_int = integrate(&models, &a);
    let f = channels.iter().map(|c| c.1.f).fold(0.0, f64::max);
    let scales = run
        .scales
        .iter()
        .zip(&run.work)
        .map(|(sc, w)| ScaleReport {
            scale: sc.scale,
            kernel_side: sc.kernel_side,
            kernel_peak: sc.kernel_peak,
            bias: sc.bias,
            psf_peak: sc.psf_peak,
            gain: sc.gain,
            components: sc.components,
            flux: sc.flux,
            work: w.clone(),
        })
        .collect();
    Ok(Multiscale {
        joined: Joined {
            integrated: Outcome {
                dirty: dirty_int,
                model: model_int,
                residual: residual_int,
                q0,
                q_final: q,
                steps,
                taus: Vec::new(),
                cycles,
                stop,
                target_threshold,
                f,
                patch: channels[0].1.patch,
                resyncs: Resyncs::default(),
                timings,
                correction_terms: 0,
                work: Work::default(),
                audit_max_error: None,
                level,
            },
            dirty: dirty.back(),
            model: models,
            residual: residuals,
            q_final: qs,
            auto,
            // Multiscale keeps one mask per scale (task G4).
            auto_mask: None,
        },
        auto_masks: std::mem::take(&mut run.masks),
        beam_pixels: beam,
        scales,
        step_scales,
        end,
        sub_minor_loops,
        convolutions: run.convolutions,
        convolvers_built: run.convolvers.built,
        twice_built: run.twice.built,
        dropped,
        fourier_resync: fourier,
        split: run.split.clone(),
        channels_at_once: run.lanes.len(),
    })
}

/// `-multiscale-trace` (research/speed-research-2.md, section 8): what every
/// scale's search would have found after each sub-minor loop, with convolvers
/// and work space of its own so the run's caches, counts and values are those
/// of a run without it.
struct Tracer {
    out: std::io::BufWriter<std::fs::File>,
    convolvers: Vec<Option<Convolver>>,
    work: ConvolverBuffers,
}

impl Tracer {
    /// Opens the file and writes the head line: the scales, their biases and
    /// `kappa[s][j]`, the largest over the channels of
    /// `max |PSF * shape_s * shape_j|`, which bounds the change of scale `j`'s
    /// convolved integrated map per unit of `abs_flux` cleaned at scale `s`.
    fn new(path: &std::path::Path, run: &Run) -> Result<Tracer, String> {
        use super::json::*;
        use std::io::Write;
        let n = run.n;
        let count = run.scales.len();
        let mut convolvers = Vec::with_capacity(count);
        for sc in &run.scales {
            convolvers.push(if sc.scale == 0.0 {
                None
            } else {
                Some(Convolver::compact(n, sc.kernel_side, &sc.kernel)?)
            });
        }
        let mut work = ConvolverBuffers::default();
        let mut kappa = vec![vec![0.0_f64; count]; count];
        let mut once = vec![0.0; n * n];
        let mut both = vec![0.0; n * n];
        for psf in &run.psfs {
            for s in 0..count {
                match &convolvers[s] {
                    None => once.copy_from_slice(psf),
                    Some(c) => c.apply_into_with(psf, &mut once, &mut work),
                }
                for j in s..count {
                    match &convolvers[j] {
                        None => both.copy_from_slice(&once),
                        Some(c) => c.apply_into_with(&once, &mut both, &mut work),
                    }
                    let m = both.par_iter().map(|v| v.abs()).reduce(|| 0.0, f64::max);
                    kappa[s][j] = kappa[s][j].max(m);
                    kappa[j][s] = kappa[s][j];
                }
            }
        }
        let file = std::fs::File::create(path)
            .map_err(|e| format!("-multiscale-trace {}: {e}", path.display()))?;
        let mut out = std::io::BufWriter::new(file);
        let nums = |v: &mut dyn Iterator<Item = f64>| arr(&v.map(num).collect::<Vec<_>>());
        let head = obj(&[
            ("n", n.to_string()),
            ("channels", run.psfs.len().to_string()),
            ("scales", nums(&mut run.scales.iter().map(|s| s.scale))),
            ("bias", nums(&mut run.scales.iter().map(|s| s.bias))),
            ("psf_peak", nums(&mut run.scales.iter().map(|s| s.psf_peak))),
            (
                "kappa",
                arr(&kappa
                    .iter()
                    .map(|row| nums(&mut row.iter().copied()))
                    .collect::<Vec<_>>()),
            ),
        ]);
        writeln!(out, "{head}").map_err(|e| format!("-multiscale-trace: {e}"))?;
        Ok(Tracer {
            out,
            convolvers,
            work,
        })
    }

    /// One line: `fields`, then per scale the search's stored value and
    /// whether it is active (as [`Run::find_maxima`] left them), the value a
    /// search of `integrated` now gives (`exact`, the search's mask and
    /// border) and the same without a mask (`free`); all signed and unbiased.
    fn sub_minor_loop(
        &mut self,
        run: &Run,
        integrated: &[f64],
        fields: &[(&str, String)],
    ) -> Result<(), String> {
        use super::json::*;
        use std::io::Write;
        let n = run.n;
        let mut exact = Vec::with_capacity(run.scales.len());
        let mut free = Vec::with_capacity(run.scales.len());
        let mut conv = vec![0.0; n * n];
        for (s, sc) in run.scales.iter().enumerate() {
            let x: &[f64] = match &self.convolvers[s] {
                None => integrated,
                Some(c) => {
                    c.apply_into_with(integrated, &mut conv, &mut self.work);
                    &conv
                }
            };
            let border = (sc.scale * 0.5).ceil() as usize;
            let open = peak(x, n, border, sc.negative).map_or(0.0, |f| f.0);
            free.push(open);
            exact.push(if run.mask_of(s).is_none() {
                open
            } else {
                run.scale_peak(s, x).map_or(0.0, |f| f.0)
            });
        }
        let nums = |v: &mut dyn Iterator<Item = f64>| arr(&v.map(num).collect::<Vec<_>>());
        let mut all: Vec<(&str, String)> = fields.to_vec();
        all.push(("masked", run.mask_of(0).is_some().to_string()));
        all.push(("stored", nums(&mut run.scales.iter().map(|s| s.value))));
        all.push((
            "active",
            arr(&run
                .scales
                .iter()
                .map(|s| s.active.to_string())
                .collect::<Vec<_>>()),
        ));
        all.push(("exact", nums(&mut exact.into_iter())));
        all.push(("free", nums(&mut free.into_iter())));
        writeln!(self.out, "{}", obj(&all)).map_err(|e| format!("-multiscale-trace: {e}"))
    }
}

impl Multiscale {
    /// The multiscale part of the report.
    pub fn to_json(&self, settings: &MultiscaleSettings, beam_rad: Option<f64>) -> String {
        use super::json::*;
        let scales: Vec<String> = self
            .scales
            .iter()
            .map(|s| {
                obj(&[
                    ("scale_pixels", num(s.scale)),
                    ("kernel_side", s.kernel_side.to_string()),
                    ("kernel_peak", num(s.kernel_peak)),
                    ("bias_factor", num(s.bias)),
                    ("psf_peak", num(s.psf_peak)),
                    ("gain", num(s.gain)),
                    ("components", s.components.to_string()),
                    ("flux", num(s.flux)),
                    ("sub_minor_loops", s.work.loops.to_string()),
                    ("positions", s.work.positions.to_string()),
                    ("maxima", s.work.maxima.to_string()),
                    ("twice_builds", s.work.twice_builds.to_string()),
                    (
                        "seconds",
                        obj(&[
                            ("find_maxima", num(s.work.maxima_seconds)),
                            ("map_convolutions", num(s.work.map_convolutions)),
                            ("positions", num(s.work.positions_seconds)),
                            ("components", num(s.work.components)),
                            ("resync", num(s.work.resync)),
                            ("twice_builds", num(s.work.twice_builds_seconds)),
                        ]),
                    ),
                ])
            })
            .collect();
        // Options only when set (the default report is unchanged).
        let mut extra: Vec<(&str, String)> = Vec::new();
        if !settings.allow_negative {
            extra.push(("allow_negative", "false".to_string()));
        }
        if let Some(b) = settings.positive_from {
            extra.push(("no_negative_from_scale", format!("\"{}\"", b.text())));
        }
        // Issue #54, only when a scale was dropped (the default report is unchanged).
        if !self.dropped.is_empty() {
            let d: Vec<String> = self
                .dropped
                .iter()
                .map(|&(v, p)| obj(&[("scale_pixels", num(v)), ("psf_peak", num(p))]))
                .collect();
            extra.push(("dropped_scales", arr(&d)));
        }
        let mut fields = vec![
            ("shape", text(settings.shape.name())),
            ("scale_bias", num(settings.scale_bias)),
            ("sub_minor_gain", num(settings.sub_minor_gain)),
            ("max_scales", settings.max_scales.to_string()),
            (
                "scales_given",
                arr(&settings.scales.iter().map(|&v| num(v)).collect::<Vec<_>>()),
            ),
            ("divergence_limit", num(settings.divergence_limit)),
            ("theoretic_beam_rad", opt(beam_rad)),
            ("beam_pixels", num(self.beam_pixels)),
            ("end", text(&format!("{:?}", self.end))),
            ("sub_minor_loops", self.sub_minor_loops.to_string()),
            ("convolutions", self.convolutions.to_string()),
            ("convolvers_built", self.convolvers_built.to_string()),
            ("twice_convolved_psfs_built", self.twice_built.to_string()),
            ("cache_bytes", (2 * cache_each(settings)).to_string()),
            ("seconds", self.split.to_json()),
            ("scales", arr(&scales)),
        ];
        // Only with the Fourier resync: without it the report is as it was.
        if self.fourier_resync {
            fields.push(("fourier_resync", "true".to_string()));
        }
        if settings.minor_psf_n {
            fields.push(("minor_psf", text("n")));
        }
        if settings.single {
            fields.push(("single", "true".to_string()));
        }
        fields.extend(extra);
        obj(&fields)
    }

    /// WSClean's scale lines (`ConvolvePsfs`) and summary.
    pub fn print_scales(&self) {
        for &(v, p) in &self.dropped {
            println!(
                "warning: multiscale scale {v} px dropped: the PSF convolved with it has no positive peak ({p:e})"
            );
        }
        for s in &self.scales {
            println!(
                "multiscale: scale {} px, bias factor {:.4}, psf peak {:.6}, gain {:.6}, kernel peak {:.6e}, {} components, {:.6} Jy",
                s.scale.round(),
                s.bias,
                s.psf_peak,
                s.gain,
                s.kernel_peak,
                s.components,
                s.flux
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::clean_certified::{Complex, WgridMeasurement};

    /// #155: exercise the group and both row readers, with independent
    /// references for every convolved pixel and signed peak.
    #[test]
    fn shared_grids_and_inverse_peaks_match_full_maps() {
        fn check_map(job: &ScaleSearch<'_>, x: &[f64]) {
            use super::super::Precise;
            let n = job.window.n;
            let Some(c) = job.conv else { return };
            // Read every inverse pair, even the ones a
            // sparse mask didn't need for its peak.
            macro_rules! check {
                ($c:expr, $buf:expr) => {
                    assert_eq!(
                        $c.inverse_pairs($buf, None, |y, z| {
                            for (j, v) in z.iter().enumerate() {
                                assert_eq!(f64::from(v.re).to_bits(), x[y * n + j].to_bits());
                                if y + 1 < n {
                                    assert_eq!(
                                        f64::from(v.im).to_bits(),
                                        x[(y + 1) * n + j].to_bits()
                                    );
                                }
                            }
                        })
                        .count(),
                        n.div_ceil(2)
                    )
                };
            }
            match &c.0 {
                Precise::Single(c) => check!(c, &job.buf.single),
                Precise::Double(c) => check!(c, &job.buf.double),
            }
        }
        let scales = [0., 4., 6., 8., 10., 12., 14., 16.];
        let bits = |p: Peak| p.map(|(v, i)| (v.to_bits(), i));
        let mut state = 155_u64;
        for n in [33, 64, 135, 256] {
            let mask: Vec<_> = (0..n * n).map(|p| p % 37 == 3 && p / n % 7 == 2).collect();
            for single in [false, true] {
                let convs = scales.map(|s| {
                    (s != 0.).then(|| {
                        let (side, k) = shape_function(s, n, Shape::TaperedQuadratic);
                        Convolver::compact_in(n, side, &k, single).unwrap()
                    })
                });
                assert!(
                    convs[1..]
                        .windows(2)
                        .any(|w| w[0].as_ref().unwrap().grid() == w[1].as_ref().unwrap().grid())
                );
                let mut work = scales.map(|_| ConvolverBuffers::default());
                for weights in [&[1.][..], &[0.25, 0.15, 0.6]] {
                    let maps: Vec<Vec<_>> = weights
                        .iter()
                        .map(|_| {
                            (0..n * n)
                                .map(|p| {
                                    state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
                                    if weights.len() > 1 && (p / n) % 6 < 2 {
                                        -0.0
                                    } else {
                                        (state >> 11) as f64 / (1u64 << 52) as f64 - 1.0
                                    }
                                })
                                .collect()
                        })
                        .collect();
                    let input = integrate(&maps, weights);
                    let reference: Vec<_> = convs
                        .iter()
                        .map(|c| {
                            c.as_ref()
                                .map_or_else(|| input.clone(), |c| c.apply(&input))
                        })
                        .collect();
                    for mask in [None, Some(mask.as_slice())] {
                        let rows = scales.map(|s| {
                            mask.map(|m| {
                                let mut rows = Vec::new();
                                searched_rows(m, n, scale_border(s), &mut rows);
                                rows
                            })
                        });
                        for negative in [true, false] {
                            let mut results = scales.map(|_| (None, 0.));
                            let mut jobs: Vec<_> = work
                                .iter_mut()
                                .zip(&mut results)
                                .enumerate()
                                .map(|(i, (buf, found))| ScaleSearch {
                                    conv: convs[i].as_ref(),
                                    buf,
                                    found,
                                    window: SearchWindow {
                                        n,
                                        border: scale_border(scales[i]),
                                        negative,
                                        mask,
                                        rows: rows[i].as_deref(),
                                    },
                                })
                                .collect();
                            search_scales(&input, &mut jobs);
                            for (i, job) in jobs.iter().enumerate() {
                                let x = &reference[i];
                                let border = job.window.border;
                                let want = match mask {
                                    None => peak(x, n, border, negative),
                                    Some(m) => peak_masked(x, n, border, m, negative),
                                };
                                assert_eq!(
                                    bits(job.found.0),
                                    bits(want),
                                    "n={n}, scale {i}, single={single}, negative={negative}"
                                );
                                check_map(job, x);
                            }
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn peak_blocks_keep_raster_ties_and_signed_zero() {
        let n = 389;
        let mut row = vec![-0.0; n];
        let mask: Vec<_> = (0..n).map(|i| i % 5 != 0).collect();
        for (a, b) in [
            (-0., 0.),
            (-5., 5.),
            (5., -5.),
            (f64::NAN, -1.),
            (f64::INFINITY, f64::INFINITY),
        ] {
            row[127] = a;
            row[258] = b;
            row[n - 1] = b;
            for mask in [None, Some(mask.as_slice())] {
                for negative in [true, false] {
                    let w = SearchWindow {
                        n,
                        border: 0,
                        negative,
                        mask,
                        rows: None,
                    };
                    let (_, i) = match mask {
                        None => peak_row_scalar(&row, 0, 0, n, negative),
                        Some(m) => peak_masked_row_scalar(&row, m, 0, 0, n, negative),
                    };
                    let (v, p) = w.row(0, |x| row[x]).unwrap();
                    assert_eq!((v.to_bits(), p), (row[i].to_bits(), i));
                }
            }
        }
    }

    /// research/run-speed.md: the fused subtraction and maximum is bit for
    /// bit the per-channel loop and `sub_max`, serial and in tasks, with ties.
    #[test]
    fn subtract_and_max_is_the_loop_and_sub_max() {
        let mut state = 0x9e37_79b9_7f4a_7c15_u64;
        let mut next = move || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let n = 256;
        let kc = 3;
        let a = [0.2, 0.5, 0.3];
        let twice: Vec<Vec<f64>> = (0..kc)
            .map(|_| (0..n * n).map(|_| next()).collect())
            .collect();
        let half = (n / 2) as isize;
        for &np in &[1usize, 7, 2 * SUB_CHUNK, 2 * SUB_CHUNK + 1, 50_000] {
            for &negative in &[true, false] {
                let pos_xy: Vec<(isize, isize)> = (0..np)
                    .map(|i| ((i % n) as isize, ((i / n) % n) as isize))
                    .collect();
                // Rounded values make ties likely.
                let vals0: Vec<Vec<f64>> = (0..kc)
                    .map(|_| (0..np).map(|_| (next() * 8.0).round() / 8.0).collect())
                    .collect();
                for (values, centre) in [
                    ([0.0, 0.0, 0.0], (3isize, 5isize)),
                    ([0.25, -0.5, 0.125], (200, 17)),
                ] {
                    let mut want = vals0.clone();
                    for k in 0..kc {
                        for (v, &(x, y)) in want[k].iter_mut().zip(&pos_xy) {
                            let (px, py) = (x - centre.0 + half, y - centre.1 + half);
                            if px >= 0 && px < n as isize && py >= 0 && py < n as isize {
                                *v -= twice[k][py as usize * n + px as usize] * values[k];
                            }
                        }
                    }
                    let mut s1 = vec![0.0; np];
                    let expect = sub_max(&want, &a, &mut s1, negative);
                    let mut got = vals0.clone();
                    let mut s2 = vec![0.0; np];
                    let found = subtract_and_max(
                        &mut got, &twice, &pos_xy, centre, n, &values, &a, &mut s2, negative,
                    );
                    assert_eq!(found.0, expect.0, "np {np} negative {negative}");
                    assert_eq!(found.1.to_bits(), expect.1.to_bits());
                    for k in 0..kc {
                        assert!(
                            got[k]
                                .iter()
                                .zip(&want[k])
                                .all(|(x, y)| x.to_bits() == y.to_bits())
                        );
                    }
                }
            }
        }
    }

    /// research/run-speed.md P2: a shape convolved on its compact grid is
    /// the convolution on the 2n grid up to rounding.
    #[test]
    fn compact_grid_convolution_is_the_2n_one() {
        let n = 96;
        let mut state = 7u64;
        let mut next = move || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let input: Vec<f64> = (0..n * n).map(|_| next()).collect();
        for scale in [4.0, 20.0, 60.0, 150.0] {
            let (side, kernel) = shape_function(scale, n, Shape::TaperedQuadratic);
            let full = Convolver::new(n, &embed_kernel(n, side, &kernel))
                .unwrap()
                .apply(&input);
            let compact = Convolver::compact(n, side, &kernel).unwrap();
            assert!(compact.grid() <= 2 * n);
            let got = compact.apply(&input);
            let peak = full.iter().fold(0.0f64, |a, v| a.max(v.abs()));
            let err = full
                .iter()
                .zip(&got)
                .fold(0.0f64, |a, (x, y)| a.max((x - y).abs()));
            assert!(err <= 1e-12 * peak, "scale {scale}: {err} of {peak}");
        }
    }

    /// research/p10-fourier-minor.md: the beam after the shape, in one FFT
    /// pair with the shape's real 2n spectrum, is the beam convolution of the
    /// shape's compact convolution, up to rounding, for components inside the
    /// border, whole and band-limited beams; and the split forward/inverse
    /// 2n transforms (find_maxima form (b)) are the compact convolution.
    #[test]
    fn fourier_resync_is_the_beam_after_the_shape() {
        let n = 96;
        let m = 2 * n;
        let mut state = 11u64;
        let mut next = move || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let psf: Vec<f64> = (0..m * m)
            .map(|i| {
                let (y, x) = ((i / m) as f64 - n as f64, (i % m) as f64 - n as f64);
                (-(x * x + 0.6 * y * y) / 18.0).exp() + 1e-2 * next()
            })
            .collect();
        let input: Vec<f64> = (0..n * n).map(|_| next()).collect();
        let mut delta = vec![0.0; m * m];
        delta[n * m + n] = 1.0;
        let plain = Convolver::new(n, &delta).unwrap();
        for columns in [n + 1, 40] {
            let beam = Beam::from_double_band(n, &psf, 6, columns).unwrap();
            for scale in [0.0, 4.0, 9.6, 20.0, 41.0] {
                let (side, kernel) = shape_function(scale, n, Shape::TaperedQuadratic);
                let border = (scale * 0.5_f64).ceil() as usize;
                assert_eq!(side / 2, border, "scale {scale}");
                let mut comps = vec![0.0; n * n];
                for _ in 0..40 {
                    let y = border + ((next() + 0.5) * (n - 2 * border) as f64) as usize;
                    let x = border + ((next() + 0.5) * (n - 2 * border) as f64) as usize;
                    comps[y.min(n - border - 1) * n + x.min(n - border - 1)] = next();
                }
                let compact = Convolver::compact(n, side, &kernel).unwrap();
                let want = beam.convolve(&compact.apply(&comps));
                let (spec, im) = Convolver::real_spectrum(n, side, &kernel).unwrap();
                let re = spec.iter().fold(0.0f64, |a, v| a.max(v.abs()));
                assert!(im <= 1e-12 * re, "scale {scale}: imaginary {im} of {re}");
                let mut got = vec![0.0; n * n];
                beam.convolve_shaped_into(&comps, &spec, &mut got);
                let peak = want.iter().fold(0.0f64, |a, v| a.max(v.abs()));
                let err = want
                    .iter()
                    .zip(&got)
                    .fold(0.0f64, |a, (x, y)| a.max((x - y).abs()));
                assert!(
                    err <= 1e-12 * peak,
                    "scale {scale}, {columns} columns: {err} of {peak}"
                );
                // Form (b): forward once, inverse with the shape spectrum.
                let want = compact.apply(&input);
                let mut got = vec![0.0; n * n];
                plain.inverse_scaled(&plain.spectrum_of(&input), &spec, &mut got);
                let peak = want.iter().fold(0.0f64, |a, v| a.max(v.abs()));
                let err = want
                    .iter()
                    .zip(&got)
                    .fold(0.0f64, |a, (x, y)| a.max((x - y).abs()));
                assert!(err <= 1e-12 * peak, "scale {scale} (b): {err} of {peak}");
            }
        }
    }

    #[test]
    fn shapes_have_radlers_sides_and_unit_sum() {
        // Tapered quadratic: 2 ceil(s/2) + 1 pixels; Gaussian: a 12 sigma box.
        for (s, side) in [(0.0, 1), (4.0, 5), (5.0, 7), (9.6, 11), (40.0, 41)] {
            let (k, v) = shape_function(s, 1024, Shape::TaperedQuadratic);
            assert_eq!(k, side, "scale {s}");
            // radler's f32 kernel: unit sum to f32 rounding.
            assert!((v.iter().sum::<f64>() - 1.0).abs() < 1e-5);
            // Symmetric under both flips and the transpose.
            for y in 0..k {
                for x in 0..k {
                    assert!((v[y * k + x] - v[x * k + y]).abs() < 1e-15);
                    assert!((v[y * k + x] - v[(k - 1 - y) * k + x]).abs() < 1e-15);
                }
            }
        }
        let (k, v) = shape_function(16.0, 1024, Shape::Gaussian);
        // sigma = 3, box ceil(18) * 2 + 1 = 37.
        assert_eq!(k, 37);
        assert!((v.iter().sum::<f64>() - 1.0).abs() < 1e-5);
        let c = v[18 * k + 18];
        let one = v[18 * k + 19];
        assert!((one / c - (-1.0_f64 / 18.0).exp()).abs() < 1e-6);
        // Capped at the image side, odd.
        assert_eq!(shape_function(400.0, 64, Shape::Gaussian).0, 63);
        assert_eq!(shape_function(0.0, 64, Shape::Gaussian).0, 1);
        // The tapered quadratic's corners are outside the Hann window.
        let (k, v) = shape_function(10.0, 1024, Shape::TaperedQuadratic);
        assert_eq!(v[0], 0.0);
        assert!(v[(k / 2) * k + k / 2] > v[(k / 2) * k + k / 2 + 2]);
    }

    #[test]
    fn scales_and_bias_follow_radler() {
        let ms = MultiscaleSettings::default();
        // b = 2.5 pixels on 2048: 0, 10, 20, ..., 640 (1280 is not below 1024).
        let s = scale_list(2.5, 2048, &ms);
        assert_eq!(s, vec![0.0, 10.0, 20.0, 40.0, 80.0, 160.0, 320.0, 640.0]);
        let s = scale_list(
            2.5,
            2048,
            &MultiscaleSettings {
                max_scales: 3,
                ..ms.clone()
            },
        );
        assert_eq!(s, vec![0.0, 10.0, 20.0]);
        let s = scale_list(
            2.5,
            2048,
            &MultiscaleSettings {
                scales: vec![12.5, 0.0, 5.0, 5.0],
                ..ms.clone()
            },
        );
        assert_eq!(s, vec![0.0, 5.0, 5.0, 12.5]);
        // The first automatic scale is 4b: exponent log2(4b / 2b) = 1.
        assert_eq!(bias_factor(0.0, 2.5, 8, 0.6), 1.0);
        assert!((bias_factor(10.0, 2.5, 8, 0.6) - 1.0 / 0.6).abs() < 1e-15);
        assert!((bias_factor(20.0, 2.5, 8, 0.6) - 1.0 / 0.36).abs() < 1e-12);
        assert_eq!(bias_factor(10.0, 2.5, 1, 0.6), 1.0);
    }

    /// Issue #54: a scale whose PSF-convolved peak is not positive (here the
    /// PSF lowered by a constant, as sparse coverage without short spacings
    /// does at the largest automatic scale) is dropped with a warning; the run
    /// cleans on the others and reports the dropped scale.
    #[test]
    fn a_scale_without_a_positive_psf_peak_is_dropped() {
        let n = 64;
        let mut sky = vec![0.0; n * n];
        sky[30 * n + 33] = 1.0;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2] - 0.02;
            }
        }
        let shape = MultiscaleSettings::default().shape;
        let peak = |v: f64| {
            let (side, kernel) = shape_function(v, n, shape);
            circular_peak(&psf, n, &kernel, side)
        };
        assert!(
            peak(4.0) > 0.0 && peak(24.0) <= 0.0,
            "{} {}",
            peak(4.0),
            peak(24.0)
        );
        let settings = Settings {
            threshold: 1e-3,
            max_components: 2_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let ms = MultiscaleSettings {
            scales: vec![0.0, 4.0, 24.0],
            ..MultiscaleSettings::default()
        };
        let out =
            run_multiscale(&[(&m, &beam, &psf[..])], &[1.0], None, &settings, &ms, 0.1).unwrap();
        let kept: Vec<f64> = out.scales.iter().map(|s| s.scale).collect();
        assert_eq!(kept, vec![0.0, 4.0]);
        assert_eq!(out.dropped.len(), 1);
        assert_eq!(out.dropped[0].0, 24.0);
        assert!(out.dropped[0].1 <= 0.0);
        assert!(out.scales.iter().map(|s| s.components).sum::<usize>() > 0);
        let json = out.to_json(&ms, None);
        assert!(json.contains("\"dropped_scales\""), "{json}");
        // Scale 0 with no positive peak is still an error.
        let flat = vec![-1.0; n * n];
        let err = run_multiscale(&[(&m, &beam, &flat[..])], &[1.0], None, &settings, &ms, 0.1)
            .unwrap_err();
        assert!(err.contains("scale 0 has no positive peak"), "{err}");
    }

    /// `-no-negative`: every component, and so the model, is non-negative.
    #[test]
    fn no_negative_components() {
        let n = 64;
        let mut sky = vec![0.0; n * n];
        let (cx, cy, sigma) = (40.0, 24.0, 3.0);
        for y in 0..n {
            for x in 0..n {
                let d2 = (x as f64 - cx).powi(2) + (y as f64 - cy).powi(2);
                sky[y * n + x] = (-d2 / (2.0 * sigma * sigma)).exp();
            }
        }
        let total: f64 = sky.iter().sum();
        for v in &mut sky {
            *v *= 1.0 / total;
        }
        sky[18 * n + 14] += 0.5;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let settings = Settings {
            threshold: 2e-4,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let ms = MultiscaleSettings {
            scales: vec![0.0, 4.0, 8.0],
            allow_negative: false,
            ..MultiscaleSettings::default()
        };
        let out =
            run_multiscale(&[(&m, &beam, &psf[..])], &[1.0], None, &settings, &ms, 1.0).unwrap();
        let model = &out.joined.model[0];
        let low = model.iter().copied().fold(f64::INFINITY, f64::min);
        assert!(low >= -1e-12, "{low}");
        assert!(out.joined.integrated.steps.iter().all(|s| s.peak > 0.0));
        let sum: f64 = model.iter().sum();
        assert!((sum - 1.5).abs() < 0.05, "{sum}");
    }

    /// `-no-negative-from-scale` (issue #419): the scales at or above the
    /// bound pick no negative component and the smaller ones stay signed; a
    /// bound above every scale is the default to the bit, and a bound at the
    /// smallest non-zero scale with `-no-negative` is `-no-negative`.
    #[test]
    fn no_negative_from_scale() {
        let n = 64;
        let mut sky = vec![0.0; n * n];
        for (cx, cy, sigma, flux) in [(40.0, 24.0, 4.0, 1.0), (20.0, 44.0, 2.5, -0.3)] {
            let mut blob = vec![0.0; n * n];
            for y in 0..n {
                for x in 0..n {
                    let d2: f64 = (x as f64 - cx).powi(2) + (y as f64 - cy).powi(2);
                    blob[y * n + x] = (-d2 / (2.0 * sigma * sigma)).exp();
                }
            }
            let total: f64 = blob.iter().sum();
            for (v, b) in sky.iter_mut().zip(&blob) {
                *v += b * flux / total;
            }
        }
        sky[18 * n + 14] += 0.5;
        sky[50 * n + 50] -= 0.1;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let settings = Settings {
            threshold: 2e-4,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let run = |ms: &MultiscaleSettings| {
            run_multiscale(&[(&m, &beam, &psf[..])], &[1.0], None, &settings, ms, 2.0).unwrap()
        };
        let base = MultiscaleSettings {
            scales: vec![0.0, 4.0, 8.0],
            ..MultiscaleSettings::default()
        };
        let signed = run(&base);
        // Above every scale: the default, bit for bit.
        let above = run(&MultiscaleSettings {
            positive_from: Some(ScaleBound::Pixels(9.0)),
            ..base.clone()
        });
        assert_eq!(signed.joined.model, above.joined.model);
        assert_eq!(
            signed.joined.integrated.residual,
            above.joined.integrated.residual
        );
        // 2 beams of 2 pixels: scales 4 and 8 positive, scale 0 signed.
        let ms = MultiscaleSettings {
            positive_from: Some(ScaleBound::Beams(2.0)),
            ..base.clone()
        };
        let out = run(&ms);
        let steps = &out.joined.integrated.steps;
        let mut negative_compact = 0;
        for (step, &sc) in steps.iter().zip(&out.step_scales) {
            if sc == 0 {
                negative_compact += usize::from(step.peak < 0.0);
            } else {
                assert!(step.peak > 0.0, "scale {sc}: {}", step.peak);
            }
        }
        assert!(negative_compact > 0, "scale 0 must stay signed");
        let sum: f64 = out.joined.model[0].iter().sum();
        assert!((sum - 1.1).abs() < 0.05, "{sum}");
        // With -no-negative as well: every scale positive, as -no-negative alone.
        let all = MultiscaleSettings {
            allow_negative: false,
            ..base.clone()
        };
        let both = run(&MultiscaleSettings {
            allow_negative: false,
            ..ms.clone()
        });
        assert_eq!(run(&all).joined.model, both.joined.model);
        // Refused: zero, negative, not a number.
        for text in ["0", "-1", "0beams", "x", "beams"] {
            assert!(ScaleBound::parse(text).is_err(), "{text}");
        }
        assert_eq!(ScaleBound::parse("4beams"), Ok(ScaleBound::Beams(4.0)));
        assert_eq!(ScaleBound::parse("12.5"), Ok(ScaleBound::Pixels(12.5)));
        let bad = MultiscaleSettings {
            positive_from: Some(ScaleBound::Pixels(0.0)),
            ..base
        };
        assert!(
            run_multiscale(&[(&m, &beam, &psf[..])], &[1.0], None, &settings, &bad, 2.0).is_err()
        );
    }

    #[test]
    fn theoretic_beam_is_the_longest_weighted_baseline() {
        let freq = [1.0e9, 2.0e9];
        let uvw = [100.0, 0.0, 0.0, 300.0, 400.0, 0.0, 9000.0, 0.0, 0.0];
        // Row 1 channel 1 carries no weight; row 2 falls outside a small grid.
        let w = [1.0, 1.0, 1.0, 0.0, 1.0, 1.0];
        let lambda = |f: f64| 299_792_458.0 / f;
        let pixel = 1e-5;
        let got = theoretic_beam(&uvw, &freq, &w, 1024, pixel).unwrap();
        // Row 2: u/λ at 2 GHz = 60,000; x = 60,000 · 1e-5 · 1024 = 614 > 512.
        // At 1 GHz: 30,000 → 307, inside. Row 1 at 1 GHz: 500 m / λ.
        let want = 1.0 / (9000.0 / lambda(1e9)).max(500.0 / lambda(1e9));
        assert!((got - want).abs() < 1e-15 * want, "{got} {want}");
    }

    #[test]
    fn theoretic_beam_tests_v_on_the_second_axis() {
        // WSClean #208, fixed by !1068 (ca23d835, master 53e25d59): the y bound is v, not u.
        // Asymmetric coverage, max |u| = 500 m, max |v| = 9000 m. Row 1 has a
        // small u and a v outside the grid: v/λ at 1 GHz = 30,021, y = 30,021 ·
        // 2e-5 · 1024 = 615 > 512. The u-for-both rule kept it (9000 m baseline).
        let freq = [1.0e9];
        let uvw = [500.0, 0.0, 0.0, 10.0, 9000.0, 0.0];
        let w = [1.0, 1.0];
        let lambda = 299_792_458.0 / 1e9;
        let got = theoretic_beam(&uvw, &freq, &w, 1024, 2e-5).unwrap();
        let want = 1.0 / (500.0 / lambda);
        assert!((got - want).abs() < 1e-15 * want, "{got} {want}");
        // The same rows transposed (u outside, v small) were excluded before too.
        let uvw = [0.0, 500.0, 0.0, 9000.0, 10.0, 0.0];
        let got = theoretic_beam(&uvw, &freq, &w, 1024, 2e-5).unwrap();
        assert!((got - want).abs() < 1e-15 * want, "{got} {want}");
    }

    fn point_run(threshold: f64, limit: usize, mask_cycles: Option<usize>) -> Outcome {
        use crate::gemclean::mask::{AutoMask, Masking};
        let n = 32;
        let mut sky = vec![0.0; n * n];
        sky[n * (n / 2) + n / 2] = 1.0;
        let m = measurement(n, &sky);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let psf = m.psf_image(n).unwrap();
        let settings = Settings {
            threshold,
            max_components: limit,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let ms = MultiscaleSettings {
            scales: vec![0.0],
            ..MultiscaleSettings::default()
        };
        let mask = mask_cycles.map(|nmiter| Masking {
            auto: Some(AutoMask {
                sigma: None,
                absolute: Some(0.6),
                nmiter,
                single: false,
            }),
            ..Masking::default()
        });
        let out = run_multiscale_masked(
            &[(&m, &beam, &psf)],
            &[1.0],
            None,
            &settings,
            &ms,
            1.0,
            mask.as_ref(),
        )
        .unwrap();
        assert_eq!(out.end, MultiscaleEnd::Normal);
        assert_eq!(out.joined.integrated.target_threshold, threshold);
        out.joined.integrated
    }

    #[test]
    fn multiscale_final_cycle_budget() {
        let run = point_run(0.5, 1, None);
        assert_eq!(run.steps.len(), 1);
        assert!(run.residual_peak_abs() > run.target_threshold);
        assert_eq!(run.stop, StopReason::Components);
    }

    #[test]
    fn multiscale_threshold_on_last_component() {
        let run = point_run(0.95, 1, None);
        assert_eq!(run.steps.len(), 1);
        assert!(run.residual_peak_abs() < run.target_threshold);
        assert_eq!(run.stop, StopReason::Threshold);
    }

    #[test]
    fn multiscale_auto_component_budget() {
        let run = point_run(0.5, 1, Some(2));
        assert_eq!(run.steps.len(), 1);
        assert!(run.residual_peak_abs() > run.cycles[0].threshold);
        assert_eq!(run.stop, StopReason::Components);
        // The same cap in phase two, when the mask is already finished.
        let deep = point_run(1e-4, 20, Some(2));
        assert_eq!(deep.steps.len(), 20);
        assert_eq!(deep.cycles.len(), 2);
        assert!(deep.residual_peak_abs() > deep.target_threshold);
        assert_eq!(deep.stop, StopReason::Components);
    }

    #[test]
    fn multiscale_auto_mask_cycle_budget() {
        for nmiter in [0, 1] {
            let run = point_run(1e-4, 1000, Some(nmiter));
            assert_eq!(run.cycles.len(), 1 + nmiter);
            assert!(run.residual_peak_abs() > run.target_threshold);
            assert_eq!(run.stop, StopReason::CycleBudget);
        }
    }

    #[test]
    fn multiscale_final_countdown_budget() {
        let n = 32;
        let sky: Vec<f64> = (0..n * n)
            .map(|p| ((p * 73 % 127) as f64 - 63.0) / 64.0)
            .collect();
        let m = measurement(n, &sky);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let psf = m.psf_image(n).unwrap();
        let settings = Settings {
            threshold: 0.05,
            cycle_stop: CycleStop::PeakFraction(1.0),
            ..Settings::default()
        };
        // Every sub-minor loop targets the final level and spends one tick.
        let ms = MultiscaleSettings {
            scales: vec![0.0, 4.0, 8.0],
            sub_minor_gain: 1.0,
            ..MultiscaleSettings::default()
        };
        let out = run_multiscale(&[(&m, &beam, &psf)], &[1.0], None, &settings, &ms, 1.0).unwrap();
        let run = out.joined.integrated;
        assert_eq!(out.end, MultiscaleEnd::Normal);
        assert_eq!(out.sub_minor_loops, 8);
        assert!(run.residual_peak_abs() > run.target_threshold);
        assert_eq!(run.stop, StopReason::CycleBudget);
    }

    fn measurement(n: usize, model: &[f64]) -> WgridMeasurement {
        let mut state = 11u64;
        let mut next = move || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let nrow = 3000;
        let uvw: Vec<f64> = (0..3 * nrow)
            .map(|i| next() * if i % 3 == 2 { 20.0 } else { 6000.0 })
            .collect();
        let cell = 4e-5;
        let opts = crate::gemclean::sim::imaging_options();
        let empty = WgridMeasurement::new(
            uvw.clone(),
            vec![1.2e9],
            vec![Complex::new(0.0, 0.0); nrow],
            vec![1.0; nrow],
            n,
            cell,
            1e-9,
            opts,
        )
        .unwrap();
        let vis = empty.predict(model).unwrap();
        WgridMeasurement::new(uvw, vec![1.2e9], vis, vec![1.0; nrow], n, cell, 1e-9, opts).unwrap()
    }

    /// An extended Gaussian and a point: multiscale recovers both fluxes and
    /// cleans the Gaussian on its larger scales.
    #[test]
    fn recovers_an_extended_source() {
        let n = 64;
        let mut sky = vec![0.0; n * n];
        let (cx, cy, sigma) = (40.0, 24.0, 3.0);
        for y in 0..n {
            for x in 0..n {
                let d2 = (x as f64 - cx).powi(2) + (y as f64 - cy).powi(2);
                sky[y * n + x] = (-d2 / (2.0 * sigma * sigma)).exp();
            }
        }
        let total: f64 = sky.iter().sum();
        for v in &mut sky {
            *v *= 1.0 / total;
        }
        sky[18 * n + 14] += 0.5;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let settings = Settings {
            threshold: 2e-4,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let ms = MultiscaleSettings {
            scales: vec![0.0, 4.0, 8.0],
            ..MultiscaleSettings::default()
        };
        let out =
            run_multiscale(&[(&m, &beam, &psf[..])], &[1.0], None, &settings, &ms, 1.0).unwrap();
        let model = &out.joined.model[0];
        let near = |px: f64, py: f64, r: f64| {
            let mut s = 0.0;
            for y in 0..n {
                for x in 0..n {
                    if (x as f64 - px).hypot(y as f64 - py) <= r {
                        s += model[y * n + x];
                    }
                }
            }
            s
        };
        let g = near(cx, cy, 10.0);
        let p = near(14.0, 18.0, 3.0);
        let total: f64 = model.iter().sum();
        let report: Vec<(f64, usize, f64)> = out
            .scales
            .iter()
            .map(|s| (s.scale, s.components, s.flux))
            .collect();
        let why = format!(
            "Gaussian {g}, point {p}, total {total}, scales {report:?}, cycles {}",
            out.joined.integrated.cycles.len()
        );
        assert!((g - 1.0).abs() < 0.03, "{why}");
        assert!((p - 0.5).abs() < 0.02, "{why}");
        assert!(out.scales.iter().skip(1).any(|s| s.components > 0));
        assert_eq!(out.joined.integrated.stop, StopReason::Threshold);
        // One channel of weight one: the integrated run is the channel's.
        assert_eq!(out.joined.integrated.model, out.joined.model[0]);
        assert_eq!(out.joined.integrated.residual, out.joined.residual[0]);
        // The image-domain prediction of the first cycle is close to exact.
        let c = &out.joined.integrated.cycles[0];
        assert!(c.gap_relative.abs() < 1e-3, "{}", c.gap_relative);
    }

    /// research/speed-research-2.md, section 8: `trace` leaves the run as it is
    /// (bits, counts), and between two lines of a cycle no scale's peak moves
    /// by more than `kappa` times the flux cleaned.
    #[test]
    fn the_trace_leaves_the_run_alone_and_kappa_bounds_the_peaks() {
        let n = 64;
        let mut sky = vec![0.0; n * n];
        for y in 0..n {
            for x in 0..n {
                let d2 = (x as f64 - 40.0).powi(2) + (y as f64 - 24.0).powi(2);
                sky[y * n + x] = 0.02 * (-d2 / 18.0).exp();
            }
        }
        sky[18 * n + 14] += 0.5;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let settings = Settings {
            threshold: 2e-4,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let path = std::env::temp_dir().join(format!("snel-trace-{}.jsonl", std::process::id()));
        let run = |trace: Option<std::path::PathBuf>| {
            let ms = MultiscaleSettings {
                scales: vec![0.0, 4.0, 8.0],
                trace,
                ..MultiscaleSettings::default()
            };
            run_multiscale(&[(&m, &beam, &psf[..])], &[1.0], None, &settings, &ms, 1.0).unwrap()
        };
        let plain = run(None);
        let traced = run(Some(path.clone()));
        let text = std::fs::read_to_string(&path).unwrap();
        std::fs::remove_file(&path).unwrap();
        assert_eq!(plain.joined.model, traced.joined.model);
        assert_eq!(plain.joined.residual, traced.joined.residual);
        let picks = |o: &Multiscale| -> Vec<(usize, f64)> {
            let steps = &o.joined.integrated.steps;
            steps.iter().map(|st| (st.pixel, st.peak)).collect()
        };
        assert_eq!(picks(&plain), picks(&traced));
        assert_eq!(plain.convolutions, traced.convolutions);
        assert_eq!(plain.convolvers_built, traced.convolvers_built);
        assert_eq!(plain.twice_built, traced.twice_built);
        let loops: usize = plain.scales.iter().map(|s| s.work.loops).sum();
        assert_eq!(loops, plain.sub_minor_loops);

        // `"key": value` of a line, the value up to its closing bracket.
        fn field<'a>(line: &'a str, key: &str) -> Option<&'a str> {
            let at = line.find(&format!("\"{key}\": "))? + key.len() + 4;
            let rest = &line[at..];
            let end = if rest.starts_with("[[") {
                rest.find("]]")? + 2
            } else if rest.starts_with('[') {
                rest.find(']')? + 1
            } else {
                rest.find([',', '}'])?
            };
            Some(&rest[..end])
        }
        fn numbers(v: &str) -> Vec<f64> {
            v.split(|c: char| "[], ".contains(c))
                .filter(|t| !t.is_empty())
                .map(|t| t.parse().unwrap())
                .collect()
        }
        let mut lines = text.lines();
        let head = lines.next().unwrap();
        let kappa = numbers(field(head, "kappa").unwrap());
        let count = 3;
        assert_eq!(kappa.len(), count * count);
        // Scale 0 with itself: the PSF's peak.
        assert!((kappa[0] - 1.0).abs() < 1e-9, "{}", kappa[0]);
        let mut before: Option<(String, Vec<f64>)> = None;
        let mut checked = 0;
        for line in lines {
            let cycle = field(line, "cycle").unwrap().to_string();
            let free = numbers(field(line, "free").unwrap());
            assert_eq!(free, numbers(field(line, "exact").unwrap()));
            let stored = numbers(field(line, "stored").unwrap());
            let active: Vec<&str> = field(line, "active")
                .unwrap()
                .trim_matches(['[', ']'])
                .split(", ")
                .collect();
            for j in 0..count {
                if active[j] == "true" {
                    assert_eq!(stored[j], free[j], "{line}");
                }
            }
            if let (Some(flux), Some((c, b))) = (field(line, "abs_flux"), &before)
                && *c == cycle
            {
                let flux: f64 = flux.parse().unwrap();
                let sel: usize = field(line, "scale").unwrap().parse().unwrap();
                for j in 0..count {
                    let moved = (free[j].abs() - b[j].abs()).abs();
                    let bound = kappa[sel * count + j] * flux;
                    assert!(
                        moved <= bound * (1.0 + 1e-9) + 1e-12,
                        "{moved} {bound} {line}"
                    );
                }
                checked += 1;
            }
            before = Some((cycle, free));
        }
        assert_eq!(checked, plain.sub_minor_loops);
    }

    /// Two points and a box mask around one (task G4): Högbom and multiscale
    /// put every component inside the box, and the point outside stays in
    /// the residual.
    #[test]
    fn a_fits_mask_confines_the_components() {
        use crate::gemclean::mask::Masking;
        let n = 64;
        let mut sky = vec![0.0; n * n];
        sky[20 * n + 40] = 1.0;
        sky[44 * n + 18] = 0.6;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        // An asymmetric box around the first point only.
        let mut fits = vec![false; n * n];
        for y in 16..27 {
            for x in 35..43 {
                fits[y * n + x] = true;
            }
        }
        let masking = Masking {
            seed: None,
            fits: Some(fits.clone()),
            auto: None,
            fits_after_auto: false,
        };
        let settings = Settings {
            threshold: 1e-3,
            max_components: 5_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let (h, _) =
            crate::gemclean::run_masked(&m, &beam, &settings, None, None, Some(&masking)).unwrap();
        assert!(!h.steps.is_empty());
        assert!(h.steps.iter().all(|st| fits[st.pixel]));
        let flux: f64 = h.model.iter().sum();
        assert!((flux - 1.0).abs() < 0.2, "{flux}");
        assert!(h.residual[44 * n + 18].abs() > 0.4);
        let ms = MultiscaleSettings {
            scales: vec![0.0, 4.0],
            ..MultiscaleSettings::default()
        };
        let out = run_multiscale_masked(
            &[(&m, &beam, &psf[..])],
            &[1.0],
            None,
            &settings,
            &ms,
            1.0,
            Some(&masking),
        )
        .unwrap();
        let steps = &out.joined.integrated.steps;
        assert!(!steps.is_empty() && steps.iter().all(|st| fits[st.pixel]));
        assert!(out.joined.residual[0][44 * n + 18].abs() > 0.4);
    }

    /// Issue #35 (`research/gemclean-ms-mask.md` section 6): extended emission
    /// inside a FITS mask and outside it. At every scale the component centres
    /// stay inside the mask, single and joined channels, with and without the
    /// automatic mask. The model reaches outside the mask only within the
    /// largest used shape's half-side (radler's behaviour: the shapes are not
    /// clipped), and the blob outside stays in the residual.
    #[test]
    fn a_fits_mask_confines_the_centres_at_every_scale() {
        use crate::gemclean::mask::{AutoMask, Masking};
        let n = 96;
        let mut sky = vec![0.0; n * n];
        let mut blob = |cx: f64, cy: f64, sigma: f64, flux: f64| {
            let mut w = vec![0.0; n * n];
            for y in 0..n {
                for x in 0..n {
                    let r2 = (x as f64 - cx).powi(2) + (y as f64 - cy).powi(2);
                    w[y * n + x] = (-0.5 * r2 / (sigma * sigma)).exp();
                }
            }
            let s: f64 = w.iter().sum();
            for (v, wi) in sky.iter_mut().zip(&w) {
                *v += flux * wi / s;
            }
        };
        blob(26.0, 30.0, 1.5, 0.5);
        blob(34.0, 38.0, 5.0, 1.0);
        blob(66.0, 62.0, 5.0, 1.0);
        sky[28 * n + 38] += 0.3;
        let m = measurement(n, &sky);
        let (dirty, _) = m.residual(&vec![0.0; n * n]).unwrap();
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        // A box around the first two blobs and the point only.
        let (x0, x1, y0, y1) = (18isize, 45isize, 21isize, 48isize);
        let mut fits = vec![false; n * n];
        for y in y0..y1 {
            for x in x0..x1 {
                fits[y as usize * n + x as usize] = true;
            }
        }
        let settings = Settings {
            threshold: 2e-3,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let ms = MultiscaleSettings {
            scales: vec![0.0, 4.0, 8.0, 16.0],
            ..MultiscaleSettings::default()
        };
        let auto = AutoMask {
            sigma: None,
            absolute: Some(0.02),
            nmiter: 2,
            single: false,
        };
        let channels = [(&m, &beam, &psf[..]), (&m, &beam, &psf[..])];
        for (k, auto) in [(1, None), (2, None), (1, Some(auto)), (2, Some(auto))] {
            let masking = Masking {
                seed: None,
                fits: Some(fits.clone()),
                auto,
                fits_after_auto: false,
            };
            let out = run_multiscale_masked(
                &channels[..k],
                &vec![1.0; k],
                None,
                &settings,
                &ms,
                1.0,
                Some(&masking),
            )
            .unwrap();
            let case = format!("{k} channel(s), auto mask {}", auto.is_some());
            let steps = &out.joined.integrated.steps;
            assert!(!steps.is_empty(), "{case}");
            let outside = steps.iter().filter(|st| !fits[st.pixel]).count();
            assert_eq!(outside, 0, "{case}: centres outside the mask");
            let used: Vec<&ScaleReport> = out
                .scales
                .iter()
                .filter(|s| s.scale > 0.0 && s.components > 0)
                .collect();
            assert!(used.len() >= 2, "{case}: {:?}", out.scales);
            // The model outside the mask lies within the largest used shape's
            // half-side of the box (FFT round-off aside).
            let reach = used.iter().map(|s| s.kernel_side / 2).max().unwrap() as isize;
            let model = &out.joined.integrated.model;
            let peak = model.iter().fold(0.0_f64, |a, v| a.max(v.abs()));
            for y in 0..n as isize {
                for x in 0..n as isize {
                    let p = y as usize * n + x as usize;
                    if model[p].abs() <= 1e-9 * peak || fits[p] {
                        continue;
                    }
                    let near = (x0 - reach..x1 + reach).contains(&x)
                        && (y0 - reach..y1 + reach).contains(&y);
                    assert!(near, "{case}: model {} at ({x}, {y})", model[p]);
                }
            }
            for r in &out.joined.residual {
                assert!(r[62 * n + 66] > 0.5 * dirty[62 * n + 66], "{case}");
            }
        }
    }

    /// `-fits-mask-scales` (`research/mask-scales.md`): a scale's components
    /// only where its whole shape lies in the mask, so the model outside the
    /// mask is FFT round-off, and scales above 0 are still used.
    #[test]
    fn a_scale_bounding_mask_keeps_the_model_inside() {
        use crate::gemclean::mask::Masking;
        let n = 96;
        let mut sky = vec![0.0; n * n];
        for (cx, cy, sigma, flux) in [(34.0, 38.0, 3.0, 1.0), (66.0, 62.0, 5.0, 1.0)] {
            let mut w = vec![0.0; n * n];
            for y in 0..n {
                for x in 0..n {
                    let r2 = (x as f64 - cx).powi(2) + (y as f64 - cy).powi(2);
                    w[y * n + x] = (-0.5 * r2 / (sigma * sigma)).exp();
                }
            }
            let sum: f64 = w.iter().sum();
            for (v, wi) in sky.iter_mut().zip(&w) {
                *v += flux * wi / sum;
            }
        }
        sky[28 * n + 38] += 0.3;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        // A disc, so that the erosion is tested off the axes too.
        let fits: Vec<bool> = (0..n * n)
            .map(|p| {
                let (y, x) = ((p / n) as f64, (p % n) as f64);
                (x - 33.0).powi(2) + (y - 35.0).powi(2) <= 16.0 * 16.0
            })
            .collect();
        let settings = Settings {
            threshold: 2e-3,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        for single in [false, true] {
            let ms = MultiscaleSettings {
                scales: vec![0.0, 4.0, 8.0, 16.0],
                mask_bounds_scales: true,
                single,
                ..MultiscaleSettings::default()
            };
            let masking = Masking {
                seed: None,
                fits: Some(fits.clone()),
                auto: None,
                fits_after_auto: false,
            };
            let out = run_multiscale_masked(
                &[(&m, &beam, &psf[..])],
                &[1.0],
                None,
                &settings,
                &ms,
                1.0,
                Some(&masking),
            )
            .unwrap();
            assert!(
                out.scales.iter().any(|s| s.scale > 0.0 && s.components > 0),
                "{:?}",
                out.scales
            );
            let model = &out.joined.integrated.model;
            let peak = model.iter().fold(0.0_f64, |a, v| a.max(v.abs()));
            let tolerance = if single { 1e-5 } else { 1e-9 };
            for (p, v) in model.iter().enumerate() {
                assert!(
                    fits[p] || v.abs() <= tolerance * peak,
                    "single {single}: model {v} at ({}, {})",
                    p % n,
                    p / n
                );
            }
        }
    }

    /// The automatic mask: phase 1 cleans to the mask threshold, the switch
    /// is recorded, phase 2 cleans deeper inside the mask only.
    #[test]
    fn the_auto_mask_switches_and_stays_inside() {
        use crate::gemclean::mask::{AutoMask, Masking};
        let n = 64;
        let mut sky = vec![0.0; n * n];
        sky[20 * n + 40] = 1.0;
        sky[44 * n + 18] = 0.05;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let masking = Masking {
            seed: None,
            fits: None,
            auto: Some(AutoMask {
                sigma: None,
                absolute: Some(0.1),
                nmiter: 2,
                single: false,
            }),
            fits_after_auto: false,
        };
        let settings = Settings {
            threshold: 1e-3,
            max_components: 5_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let (h, auto) =
            crate::gemclean::run_masked(&m, &beam, &settings, None, None, Some(&masking)).unwrap();
        let auto = auto.unwrap();
        let fin = auto.finishing.expect("the mask threshold is reached");
        // The 0.05 Jy point is below the mask threshold: never cleaned.
        let far = h
            .steps
            .iter()
            .filter(|st| {
                let (x, y) = (st.pixel % n, st.pixel / n);
                (x as isize - 18).abs() < 4 && (y as isize - 44).abs() < 4
            })
            .count();
        assert_eq!(far, 0);
        assert!(h.cycles.len() <= fin + 2);
        assert!((h.model.iter().sum::<f64>() - 1.0).abs() < 0.01);
    }

    /// `-fits-mask-after-auto` (#551) with multiscale: a point outside the
    /// FITS mask above the auto-mask threshold is cleaned in the unmasked
    /// phase 1; a faint point inside the FITS mask, below that threshold, is
    /// cleaned in phase 2, which the automatic masks alone never reach.
    #[test]
    fn fits_mask_after_auto_multiscale() {
        use crate::gemclean::mask::{AutoMask, Masking};
        let n = 64;
        let (p1, p2, p3) = (20 * n + 40, 44 * n + 18, 24 * n + 30);
        let mut sky = vec![0.0; n * n];
        sky[p1] = 1.0;
        sky[p2] = 0.3;
        sky[p3] = 0.03;
        let m = measurement(n, &sky);
        let psf2n = m.psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let mut fits = vec![false; n * n];
        for y in 14..30 {
            for x in 24..48 {
                fits[y * n + x] = true; // p1 and p3, not p2
            }
        }
        let settings = Settings {
            threshold: 1e-3,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let ms = MultiscaleSettings {
            scales: vec![0.0, 4.0],
            ..MultiscaleSettings::default()
        };
        let run = |fits_on: bool, after: bool| {
            let masking = Masking {
                seed: None,
                fits: fits_on.then(|| fits.clone()),
                auto: Some(AutoMask {
                    sigma: None,
                    absolute: Some(0.1),
                    nmiter: 2,
                    single: false,
                }),
                fits_after_auto: after,
            };
            let out = run_multiscale_masked(
                &[(&m, &beam, &psf[..])],
                &[1.0],
                None,
                &settings,
                &ms,
                1.0,
                Some(&masking),
            )
            .unwrap();
            out.joined.model[0].clone()
        };
        let near = |model: &[f64], p: usize| {
            let (x0, y0) = ((p % n) as isize, (p / n) as isize);
            (0..n * n)
                .filter(|q| ((q % n) as isize - x0).abs() < 3 && ((q / n) as isize - y0).abs() < 3)
                .map(|q| model[q])
                .sum::<f64>()
        };
        let before = run(true, false);
        let after = run(true, true);
        let auto_only = run(false, false);
        assert_eq!(
            near(&before, p2),
            0.0,
            "phase 1 inside the FITS mask misses p2"
        );
        assert!(near(&after, p2) > 0.1, "the unmasked phase 1 cleans p2");
        assert_eq!(
            near(&auto_only, p3),
            0.0,
            "the automatic masks alone miss p3"
        );
        assert!(
            near(&after, p3) > 0.01,
            "phase 2 cleans inside the FITS mask"
        );
        assert_eq!(run(false, true), auto_only, "no FITS mask: no change");
    }

    /// research/p10-fourier-minor.md: a joined two-channel multiscale run with
    /// `fourier_resync` is the default run up to rounding (the same components,
    /// models and residuals within 1e-9 of their peaks), with and without the
    /// automatic mask; a Gaussian shape is refused.
    #[test]
    fn the_fourier_resync_run_is_the_default_run() {
        use crate::gemclean::mask::{AutoMask, Masking};
        let n = 64;
        let mut sky = vec![0.0; n * n];
        for y in 0..n {
            for x in 0..n {
                let d2 = (x as f64 - 40.0).powi(2) + (y as f64 - 24.0).powi(2);
                sky[y * n + x] = 0.1 * (-d2 / 18.0).exp();
            }
        }
        sky[18 * n + 14] += 0.5;
        let skies = [
            sky.clone(),
            sky.iter().map(|v| 0.8 * v).collect::<Vec<f64>>(),
        ];
        let ms_m: Vec<_> = skies.iter().map(|s| measurement(n, s)).collect();
        let psf2n = ms_m[0].psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let channels: Vec<_> = ms_m.iter().map(|m| (m, &beam, &psf[..])).collect();
        let settings = Settings {
            threshold: 2e-4,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        let auto = Masking {
            seed: None,
            fits: None,
            auto: Some(AutoMask {
                sigma: None,
                absolute: Some(0.05),
                nmiter: 2,
                single: false,
            }),
            fits_after_auto: false,
        };
        for masking in [None, Some(&auto)] {
            let run = |fourier: bool| {
                let ms = MultiscaleSettings {
                    scales: vec![0.0, 4.0, 8.0],
                    fourier_resync: if fourier {
                        FourierResync::On
                    } else {
                        FourierResync::Off
                    },
                    ..MultiscaleSettings::default()
                };
                let mut s = settings;
                if masking.is_some() {
                    s.auto_threshold = None;
                }
                run_multiscale_masked(&channels, &[1.0, 0.7], None, &s, &ms, 1.0, masking).unwrap()
            };
            let (a, b) = (run(false), run(true));
            assert_eq!(
                a.joined.integrated.cycles.len(),
                b.joined.integrated.cycles.len()
            );
            assert!(a.scales.iter().skip(1).any(|s| s.components > 0));
            if masking.is_none() {
                // The same picks: models and residuals equal up to rounding.
                assert_eq!(
                    a.joined.integrated.steps.len(),
                    b.joined.integrated.steps.len()
                );
                for (x, y) in a
                    .joined
                    .model
                    .iter()
                    .chain(&a.joined.residual)
                    .zip(b.joined.model.iter().chain(&b.joined.residual))
                {
                    let peak = x.iter().fold(0.0f64, |m, v| m.max(v.abs()));
                    let err = x
                        .iter()
                        .zip(y)
                        .fold(0.0f64, |m, (p, q)| m.max((p - q).abs()));
                    assert!(err <= 1e-9 * peak, "{err} of {peak}");
                }
            } else {
                // With the auto-mask a sub-minor loop's end is a tie by
                // construction (the value left at the picked pixel against
                // (1 − sub-minor gain) of the loop's peak), which rounding
                // decides: here a pick flips in cycle 3. P2's end-to-end
                // criteria (research/run-speed.md 7) instead.
                let (ca, cb) = (
                    a.joined.integrated.steps.len(),
                    b.joined.integrated.steps.len(),
                );
                assert!(ca.abs_diff(cb) * 50 <= ca, "{ca} against {cb}");
                let fa: f64 = a.joined.integrated.model.iter().sum();
                let fb: f64 = b.joined.integrated.model.iter().sum();
                assert!((fa - fb).abs() <= 1e-3 * fa.abs(), "{fa} against {fb}");
            }
        }
        let gaussian = MultiscaleSettings {
            scales: vec![0.0, 4.0],
            shape: Shape::Gaussian,
            fourier_resync: FourierResync::On,
            ..MultiscaleSettings::default()
        };
        let err =
            run_multiscale(&channels, &[1.0, 0.7], None, &settings, &gaussian, 1.0).unwrap_err();
        assert!(err.contains("tapered-quadratic"), "{err}");
        // Not asked for: the Gaussian run is the per-loop resync's, to the bit, and
        // a tapered-quadratic run is the Fourier one's.
        let bits = |ms: &MultiscaleSettings, fourier: bool| -> Vec<u64> {
            let r = run_multiscale(&channels, &[1.0, 0.7], None, &settings, ms, 1.0).unwrap();
            assert_eq!(r.fourier_resync, fourier);
            // Only a Fourier run says so in its report.
            assert_eq!(r.to_json(ms, None).contains("fourier_resync"), fourier);
            let it = r.joined.model.iter().chain(&r.joined.residual);
            it.flatten().map(|v| v.to_bits()).collect()
        };
        for (shape, fourier, same) in [
            (Shape::Gaussian, false, FourierResync::Off),
            (Shape::TaperedQuadratic, true, FourierResync::On),
        ] {
            let with = |fourier_resync| MultiscaleSettings {
                shape,
                fourier_resync,
                ..gaussian.clone()
            };
            let auto = bits(&with(FourierResync::Auto), fourier);
            assert!(auto == bits(&with(same), fourier));
        }
    }

    /// The default falls back with a line, the explicit option is an error, the
    /// off switch says nothing (research/p10-fourier-minor.md, section 9).
    #[test]
    fn the_fourier_resync_falls_back_only_when_not_asked_for() {
        use FourierResync::{Auto, Off, On};
        let tq = Shape::TaperedQuadratic;
        // Scale 8: border 4; a side of 9 fits, 11 does not.
        for (option, shape, side, want) in [
            (Auto, tq, 9, Some(true)),
            (On, tq, 9, Some(true)),
            (Off, tq, 9, Some(false)),
            (Auto, tq, 11, Some(false)),
            (On, tq, 11, None),
            (Off, tq, 11, Some(false)),
            (Auto, Shape::Gaussian, 9, Some(false)),
            (On, Shape::Gaussian, 9, None),
            (Off, Shape::Gaussian, 9, Some(false)),
        ] {
            let ms = MultiscaleSettings {
                fourier_resync: option,
                shape,
                ..MultiscaleSettings::default()
            };
            let got = resolve_fourier(&ms, [(0.0, 1), (8.0, side)]);
            match want {
                None => assert!(got.unwrap_err().contains("-multiscale-fourier-resync")),
                Some(on) => {
                    let (used, line) = got.unwrap();
                    assert_eq!(used, on);
                    assert_eq!(line.is_some(), option == Auto && !on);
                }
            }
        }
        // The tapered quadratic never passes its border.
        let ms = MultiscaleSettings::default();
        for scale in [0.5, 1.0, 5.0458, 10.0917, 20.1834, 645.8695] {
            let (side, _) = shape_function(scale, 4096, tq);
            assert!(resolve_fourier(&ms, [(scale, side)]).unwrap().0);
        }
    }

    /// research/conv-channel-parallel.md: the channels' convolutions run at
    /// once, so the thread count must not change a bit. Three channels (two
    /// sharing a beam, so no beam lock may be taken), both resync paths, one
    /// thread against four.
    #[test]
    fn channels_at_once_fit_the_budget() {
        let (n, hold) = (100, 12_345);
        let lane = lane_bytes(n);
        assert_eq!(lane, 8 * n * n + 16 * n * (n + 1));
        assert_eq!(loop_bytes(n, 4), 31 * 8 * n * n);
        assert_eq!(channels_at_once(None, n, 8, hold), 8);
        assert_eq!(channels_at_once(Some(hold + 3 * lane + 1), n, 8, hold), 3);
        assert_eq!(channels_at_once(Some(hold + 20 * lane), n, 8, hold), 8);
        assert_eq!(channels_at_once(Some(hold + lane - 1), n, 8, hold), 1);
        assert_eq!(channels_at_once(Some(0), n, 8, hold), 1);
        assert_eq!(maxima_at_once(None, n, hold, 8), None);
        assert_eq!(maxima_at_once(Some(0), n, hold, 1), Some(1));
        assert_eq!(maxima_at_once(Some(hold + 11 * lane), n, hold, 8), Some(3));
        let ms = MultiscaleSettings {
            fourier_resync: FourierResync::Off,
            ..MultiscaleSettings::default()
        };
        assert_eq!(
            cache_hold(&ms, n, 2, 3, convolver_bytes(n, 21)),
            // n + 10 + 1 = 111, on 112 = 2^4 7.
            3 * (112 * 57 * 16) + 3 * 2 * n * n * 8
        );
        // The twice-convolved PSFs take what the other caches leave: at 4800²
        // and six channels with 7 GB, five of nine instead of three.
        let big = MultiscaleSettings {
            cache: Some(7_543_815_452),
            ..MultiscaleSettings::default()
        };
        let conv = convolver_bytes(4800, 1657);
        let (c, t, f) = cache_capacities(&big, 4800, 6, 9, conv);
        assert_eq!((c, f), (9, 9));
        assert_eq!(t, 5);
        assert!(cache_hold(&big, 4800, 6, 9, conv) <= 3 * cache_each(&big));
        let capped = MultiscaleSettings {
            cache: Some(2000),
            ..MultiscaleSettings::default()
        };
        // A cache holds the item in use even where its budget is smaller.
        assert_eq!(
            cache_hold(&capped, n, 2, 3, 700),
            700 + 2 * n * n * 8 + shape2n_bytes(n, false)
        );
    }

    #[test]
    fn channels_at_once_give_the_same_bits_on_any_thread_count() {
        let n = 64;
        let mut sky = vec![0.0; n * n];
        for y in 0..n {
            for x in 0..n {
                let d2 = (x as f64 - 40.0).powi(2) + (y as f64 - 24.0).powi(2);
                sky[y * n + x] = 0.1 * (-d2 / 18.0).exp();
            }
        }
        sky[18 * n + 14] += 0.5;
        let skies = [
            sky.clone(),
            sky.iter().map(|v| 0.8 * v).collect::<Vec<f64>>(),
            sky.iter().map(|v| 0.6 * v).collect::<Vec<f64>>(),
        ];
        let ms_m: Vec<_> = skies.iter().map(|s| measurement(n, s)).collect();
        let psf2n = ms_m[0].psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let beam2 = Beam::from_double(n, &psf2n, 8).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let beams = [&beam, &beam2, &beam];
        let channels: Vec<_> = ms_m
            .iter()
            .zip(beams)
            .map(|(m, b)| (m, b, &psf[..]))
            .collect();
        let settings = Settings {
            threshold: 2e-4,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            ..Settings::default()
        };
        for fourier in [false, true] {
            // Channels at once: all (no budget), or one or two by a budget
            // that holds the caches and that many lanes
            // (research/gemclean-memlimit.md, section 8).
            let run = |threads: usize, width: Option<usize>| {
                let mut ms = MultiscaleSettings {
                    scales: vec![0.0, 4.0, 8.0],
                    fourier_resync: if fourier {
                        FourierResync::On
                    } else {
                        FourierResync::Off
                    },
                    ..MultiscaleSettings::default()
                };
                ms.budget = width.map(|w| {
                    let side = shape_function(8.0, n, ms.shape).0;
                    cache_hold(&ms, n, 3, 3, convolver_bytes(n, side)) + w * lane_bytes(n)
                });
                rayon::ThreadPoolBuilder::new()
                    .num_threads(threads)
                    .build()
                    .unwrap()
                    .install(|| {
                        run_multiscale(&channels, &[1.0, 0.7, 0.5], None, &settings, &ms, 1.0)
                            .unwrap()
                    })
            };
            let a = run(1, None);
            assert_eq!(a.channels_at_once, 3);
            assert!(a.scales.iter().skip(1).any(|s| s.components > 0));
            let bits = |r: &Multiscale| -> Vec<u64> {
                r.joined
                    .model
                    .iter()
                    .chain(&r.joined.residual)
                    .flatten()
                    .map(|v| v.to_bits())
                    .collect()
            };
            for (threads, width) in [(4, None), (1, Some(1)), (4, Some(1)), (4, Some(2))] {
                let b = run(threads, width);
                assert_eq!(b.channels_at_once, width.unwrap_or(3));
                assert_eq!(a.convolutions, b.convolutions);
                assert_eq!(a.convolvers_built, b.convolvers_built);
                assert_eq!(a.twice_built, b.twice_built);
                assert_eq!(
                    a.joined.integrated.steps.len(),
                    b.joined.integrated.steps.len()
                );
                assert!(
                    bits(&a) == bits(&b),
                    "fourier {fourier}, threads {threads}, width {width:?}"
                );
            }
        }
    }

    /// research/find-maxima-parallel.md: the scales' convolutions and peak
    /// scans in `find_maxima` run at once, in groups the convolver cache
    /// holds. Against the serial loop they replaced: the same picks, models,
    /// residuals, convolution and build counts, without a mask, with a FITS
    /// mask (also bounding the scales, `-fits-mask-scales`) and with the
    /// automatic mask (both phases), with and without
    /// negative components, in f64 and in f32 (`single`), with the Fourier
    /// resync and without, a cache of one, two and all convolvers, one
    /// thread and four.
    #[test]
    fn scales_at_once_give_the_serial_loops_bits() {
        use crate::gemclean::mask::{AutoMask, Masking};
        let n = 64;
        let mut sky = vec![0.0; n * n];
        for y in 0..n {
            for x in 0..n {
                let d2 = (x as f64 - 40.0).powi(2) + (y as f64 - 24.0).powi(2);
                sky[y * n + x] = 0.1 * (-d2 / 18.0).exp();
            }
        }
        sky[18 * n + 14] += 0.5;
        sky[44 * n + 30] -= 0.2;
        let skies = [
            sky.clone(),
            sky.iter().map(|v| 0.7 * v).collect::<Vec<f64>>(),
        ];
        let ms_m: Vec<_> = skies.iter().map(|s| measurement(n, s)).collect();
        let psf2n = ms_m[0].psf_image(2 * n).unwrap();
        let beam = Beam::from_double(n, &psf2n, 16).unwrap();
        let mut psf = vec![0.0; n * n];
        for i in 0..n {
            for j in 0..n {
                psf[i * n + j] = psf2n[(i + n / 2) * 2 * n + j + n / 2];
            }
        }
        let channels: Vec<_> = ms_m.iter().map(|m| (m, &beam, &psf[..])).collect();
        let fits: Vec<bool> = (0..n * n)
            .map(|p| (8..56).contains(&(p / n)) && (6..50).contains(&(p % n)))
            .collect();
        // The last: the FITS mask again, with `mask_bounds_scales`.
        let maskings = [
            None,
            Some(Masking {
                fits: Some(fits.clone()),
                auto: None,
                seed: None,
                fits_after_auto: false,
            }),
            Some(Masking {
                fits: None,
                auto: Some(AutoMask {
                    sigma: None,
                    absolute: Some(0.05),
                    nmiter: 2,
                    single: false,
                }),
                seed: None,
                fits_after_auto: false,
            }),
            Some(Masking {
                fits: Some(fits),
                auto: None,
                seed: None,
                fits_after_auto: false,
            }),
        ];
        let settings = Settings {
            threshold: 2e-4,
            max_components: 20_000,
            cycle_stop: CycleStop::PeakFraction(0.8),
            max_major: 4,
            ..Settings::default()
        };
        // A convolver as the caches count it: the widest scale's.
        let scales = [0.0, 4.0, 8.0, 16.0];
        let widest = scales
            .iter()
            .map(|&v| shape_function(v, n, Shape::TaperedQuadratic).0)
            .max()
            .unwrap();
        let one = convolver_bytes(n, widest);
        // With a budget: nothing to spare (one scale at once), and the
        // caches, both channels' lanes and two scales' maps. The convolvers
        // the cache holds: one, two, all.
        let caches = [
            (Some(2 * one), None, 1),
            (Some(4 * one), None, 2),
            (None, None, 4),
            (None, Some(0), 4),
            (None, Some(4), 4),
        ];
        let arms = maskings.iter().enumerate().flat_map(|(mi, masking)| {
            [true, false].into_iter().flat_map(move |negative| {
                [false, true].into_iter().flat_map(move |single| {
                    [FourierResync::Auto, FourierResync::Off]
                        .into_iter()
                        .map(move |fourier| (mi, masking, negative, single, fourier))
                })
            })
        });
        for (mi, masking, negative, single, fourier) in arms {
            {
                for (cache, spare, held) in caches {
                    let mut ms = MultiscaleSettings {
                        scales: scales.to_vec(),
                        allow_negative: negative,
                        cache,
                        single,
                        fourier_resync: fourier,
                        mask_bounds_scales: mi == 3,
                        ..MultiscaleSettings::default()
                    };
                    assert_eq!(cache_capacities(&ms, n, 2, 4, one).0, held);
                    ms.budget = spare.map(|w| cache_hold(&ms, n, 2, 4, one) + w * lane_bytes(n));
                    let run = |threads: usize, serial: bool| {
                        rayon::ThreadPoolBuilder::new()
                            .num_threads(threads)
                            .build()
                            .unwrap()
                            .install(|| {
                                SERIAL_MAXIMA.with(|c| c.set(serial));
                                SKIPPED_PAIRS.with(|c| c.set(0));
                                SKIPPED_SCALES.with(|c| c.set(0));
                                let out = run_multiscale_masked(
                                    &channels,
                                    &[1.0, 0.6],
                                    None,
                                    &settings,
                                    &ms,
                                    1.0,
                                    masking.as_ref(),
                                )
                                .unwrap();
                                SERIAL_MAXIMA.with(|c| c.set(false));
                                (
                                    out,
                                    SKIPPED_PAIRS.with(|c| c.get()),
                                    SKIPPED_SCALES.with(|c| c.get()),
                                )
                            })
                    };
                    let case = format!(
                        "masking {mi}, negative {negative}, single {single}, {fourier:?}, cache {cache:?}, spare {spare:?}"
                    );
                    let reference = run(1, true).0;
                    assert!(
                        reference.scales.iter().skip(1).any(|s| s.components > 0),
                        "{case}"
                    );
                    let picks = |r: &Multiscale| -> Vec<(usize, u64)> {
                        r.joined
                            .integrated
                            .steps
                            .iter()
                            .map(|st| (st.pixel, st.peak.to_bits()))
                            .collect()
                    };
                    let bits = |r: &Multiscale| -> Vec<u64> {
                        r.joined
                            .model
                            .iter()
                            .chain(&r.joined.residual)
                            .flatten()
                            .map(|v| v.to_bits())
                            .collect()
                    };
                    for threads in [1, 4] {
                        let (got, skipped, whole) = run(threads, false);
                        // Issue #412: the masked arms skip row pairs, and the
                        // bits below are those of the serial loop's full
                        // convolutions.
                        assert_eq!(skipped > 0, mi > 0, "{case}: {skipped} pairs skipped");
                        // Issue #432: the automatic masks of scales that
                        // cleaned nothing are empty, and those scales'
                        // convolutions are skipped whole (5 here).
                        assert_eq!(whole > 0, mi == 2, "{case}: {whole} scales skipped");
                        let case = format!("{case}, {threads} thread(s)");
                        assert_eq!(got.convolutions, reference.convolutions, "{case}");
                        assert_eq!(got.convolvers_built, reference.convolvers_built, "{case}");
                        assert_eq!(got.twice_built, reference.twice_built, "{case}");
                        assert_eq!(got.sub_minor_loops, reference.sub_minor_loops, "{case}");
                        assert!(picks(&got) == picks(&reference), "{case}");
                        assert!(bits(&got) == bits(&reference), "{case}");
                    }
                }
            }
        }
    }

    #[test]
    fn sse2_and_avx2_give_identical_bits() {
        assert!(matches!(level_name(), "avx2" | "scalar"));
        let mut seed = 0x5520_65c1_u64;
        let mut next = || -> f64 {
            seed = seed
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            ((seed >> 11) as f64) / ((1u64 << 52) as f64) - 1.0
        };

        let n = 48usize;
        let npix = n * n;
        let mut img: Vec<f64> = (0..npix).map(|_| next() * 5.0).collect();
        // Force an exact tie across two pixels inside the border.
        img[10 * n + 12] = -9.25;
        img[14 * n + 7] = 9.25;
        let mask: Vec<bool> = (0..npix).map(|i| i % 3 != 1).collect();
        let (lo, hi) = (4usize, n - 4);

        let m: Vec<f64> = (0..npix + 37).map(|_| next() * 2.0).collect();
        let b: Vec<f64> = (0..npix + 37).map(|_| next() * 2.0).collect();
        let r: Vec<f64> = (0..npix + 37).map(|_| next() * 2.0).collect();
        let w: Vec<f64> = (0..npix + 37).map(|_| next() * 2.0).collect();
        let dot_sc = ordered_dot_chunk_scalar(&m, &b, &r, &w);

        let nchan = 5usize;
        let a: Vec<f64> = vec![0.15, 0.25, 0.20, 0.30, 0.10];
        let mut channels: Vec<Vec<f64>> = (0..nchan)
            .map(|_| (0..npix + 19).map(|_| next() * 3.0).collect())
            .collect();
        channels[0][0] = -0.0;
        let mut int_ref = vec![0.0; channels[0].len()];
        for (i, o) in int_ref.iter_mut().enumerate() {
            let mut s = 0.0;
            for (ch, &ak) in channels.iter().zip(&a) {
                s += ak * ch[i];
            }
            *o = s;
        }
        let mut int_sc = vec![0.0; channels[0].len()];
        integrate_chunk_scalar(&channels, &a, 0, &mut int_sc);
        assert_eq!(
            int_ref.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
            int_sc.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
        );

        let np = 311usize;
        let pos_xy: Vec<(isize, isize)> = (0..np)
            .map(|i| {
                (
                    (i * 7 % (n + 6)) as isize - 3,
                    (i * 11 % (n + 6)) as isize - 3,
                )
            })
            .collect();
        let centre = (21isize, 19isize);
        let comp_vals: Vec<f64> = (0..nchan).map(|_| next() * 0.4).collect();
        let twice64: Vec<Vec<f64>> = (0..nchan)
            .map(|_| (0..npix).map(|_| next()).collect())
            .collect();
        let twice32: Vec<Vec<f32>> = twice64
            .iter()
            .map(|t| t.iter().map(|&v| v as f32).collect())
            .collect();
        let base_vals: Vec<Vec<f64>> = (0..nchan)
            .map(|_| (0..np).map(|_| next() * 4.0).collect())
            .collect();

        #[cfg(target_arch = "x86_64")]
        if std::is_x86_feature_detected!("avx2") {
            let dot_av = unsafe { ordered_dot_chunk_avx2(&m, &b, &r, &w) };
            assert_eq!(dot_sc.to_bits(), dot_av.to_bits());

            let mut int_av = vec![0.0; channels[0].len()];
            unsafe { integrate_chunk_avx2(&channels, &a, 0, &mut int_av) };
            assert_eq!(
                int_sc.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                int_av.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
            );

            for negative in [false, true] {
                for row in lo..hi {
                    let p_sc = peak_row_scalar(&img, row * n, lo, hi, negative);
                    let p_av = unsafe { peak_row_avx2(&img, row * n, lo, hi, negative) };
                    assert_eq!((p_sc.0.to_bits(), p_sc.1), (p_av.0.to_bits(), p_av.1));

                    let pm_sc = peak_masked_row_scalar(&img, &mask, row * n, lo, hi, negative);
                    let pm_av =
                        unsafe { peak_masked_row_avx2(&img, &mask, row * n, lo, hi, negative) };
                    assert_eq!((pm_sc.0.to_bits(), pm_sc.1), (pm_av.0.to_bits(), pm_av.1));
                }

                let mut sm_buf_sc = vec![0.0; np];
                let mut sm_buf_av = vec![0.0; np];
                let (idx_sc, val_sc) = sub_max_scalar(&base_vals, &a, &mut sm_buf_sc, negative);
                let (idx_av, val_av) =
                    unsafe { sub_max_avx2(&base_vals, &a, &mut sm_buf_av, negative) };
                assert_eq!((idx_sc, val_sc.to_bits()), (idx_av, val_av.to_bits()));
                assert_eq!(
                    sm_buf_sc.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                    sm_buf_av.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
                );

                // Both f64 and f32 `twice` paths in `subtract_and_max_chunk`.
                let (mut v64_sc, mut v64_av) = (base_vals.clone(), base_vals.clone());
                let (mut out64_sc, mut out64_av) = (vec![0.0; np], vec![0.0; np]);
                let ptrs_sc: Vec<Shared> =
                    v64_sc.iter_mut().map(|v| Shared(v.as_mut_ptr())).collect();
                let ptrs_av: Vec<Shared> =
                    v64_av.iter_mut().map(|v| Shared(v.as_mut_ptr())).collect();
                let b64_sc = unsafe {
                    subtract_and_max_chunk_scalar(
                        &ptrs_sc,
                        &twice64,
                        &pos_xy,
                        centre,
                        n,
                        &comp_vals,
                        &a,
                        0,
                        &mut out64_sc,
                        negative,
                    )
                };
                let b64_av = unsafe {
                    subtract_and_max_chunk_avx2(
                        &ptrs_av,
                        &twice64,
                        &pos_xy,
                        centre,
                        n,
                        &comp_vals,
                        &a,
                        0,
                        &mut out64_av,
                        negative,
                    )
                };
                assert_eq!(
                    (b64_sc.0.to_bits(), b64_sc.1),
                    (b64_av.0.to_bits(), b64_av.1)
                );
                assert_eq!(
                    out64_sc.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                    out64_av.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
                );
                for (cs, ca) in v64_sc.iter().zip(&v64_av) {
                    assert_eq!(
                        cs.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                        ca.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
                    );
                }

                let (mut v32_sc, mut v32_av) = (base_vals.clone(), base_vals.clone());
                let (mut out32_sc, mut out32_av) = (vec![0.0; np], vec![0.0; np]);
                let ptrs32_sc: Vec<Shared> =
                    v32_sc.iter_mut().map(|v| Shared(v.as_mut_ptr())).collect();
                let ptrs32_av: Vec<Shared> =
                    v32_av.iter_mut().map(|v| Shared(v.as_mut_ptr())).collect();
                let b32_sc = unsafe {
                    subtract_and_max_chunk_scalar(
                        &ptrs32_sc,
                        &twice32,
                        &pos_xy,
                        centre,
                        n,
                        &comp_vals,
                        &a,
                        0,
                        &mut out32_sc,
                        negative,
                    )
                };
                let b32_av = unsafe {
                    subtract_and_max_chunk_avx2(
                        &ptrs32_av,
                        &twice32,
                        &pos_xy,
                        centre,
                        n,
                        &comp_vals,
                        &a,
                        0,
                        &mut out32_av,
                        negative,
                    )
                };
                assert_eq!(
                    (b32_sc.0.to_bits(), b32_sc.1),
                    (b32_av.0.to_bits(), b32_av.1)
                );
                assert_eq!(
                    out32_sc.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                    out32_av.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
                );
                for (cs, ca) in v32_sc.iter().zip(&v32_av) {
                    assert_eq!(
                        cs.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                        ca.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
                    );
                }
            }
        }
    }
}
