// SPDX-License-Identifier: GPL-3.0-or-later AND LGPL-3.0-only
//! Joined-channel deconvolution for gemclean: WSClean's `-join-channels`
//! with GeMClean's minor step (`research/g3-spectral.md`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//! Parts follow radler 76fe4474 (LGPL-3.0-only, `// SPDX-License-Identifier:
//! LGPL-3.0-only` in each file read), conveyed under the GPL, version 3, as
//! LGPL-3.0 section 2(b) allows: notice in THIRD-PARTY-NOTICES.txt.
//!
//! As in radler's `GenericClean::ExecuteMajorIteration` and
//! `SubMinorLoop::Run` (WSClean 3.7), the peak is found on the integrated
//! residual, the weighted mean of the channel residuals with the channel
//! weights (`ImageSet::GetLinearIntegratedWithNormalChannels`); each channel's
//! component is the gain times its own residual at the peak (here its exact
//! value for its own beam, over that beam's peak), replaced by the spectral fit
//! when there is one (`PerformSpectralFit`), and each channel subtracts its
//! own beam. The threshold, the major-cycle rule, `τ`, the drift and the
//! measured stale level read the integrated values. Each channel keeps its
//! working map and its components since the last resync, so that its exact
//! value at the pick is the same gather as in [`super::run`]; with one channel
//! of weight one the picks and components are those of [`super::run`].

use super::narrow::{self, Image};
use super::scratch::TempFile;
use super::spectral::PolynomialFit;
use super::{
    Beam, Cycle, CycleStop, MinorStop, Outcome, Resyncs, Settings, Since, StopReason, Timings,
    Work, Working, effective_threshold, kernels, memory,
};
use crate::clean::{CleanStep, argmax_abs};
use crate::clean_certified::Measurement;
use kernels::Level;
use rayon::prelude::*;
use std::sync::Arc;
use std::time::Instant;

/// The outcome of [`run_joined`].
#[derive(Clone, Debug)]
pub struct Joined {
    /// The integrated run: its images are the weighted means of the channels'
    /// (dirty, model, residual), its misfits the weighted means of theirs, its
    /// steps the integrated exact peaks.
    pub integrated: Outcome,
    /// Per channel.
    pub dirty: Vec<Vec<f64>>,
    pub model: Vec<Vec<f64>>,
    pub residual: Vec<Vec<f64>>,
    pub q_final: Vec<f64>,
    /// The automatic mask's record (task G4).
    pub auto: Option<super::mask::AutoState>,
    /// The automatic mask once made: radler's Högbom mask, the union of
    /// every entry's (channel's and polarisation's) nonzero model pixels.
    pub auto_mask: Option<Vec<bool>>,
}

/// [`Joined`] with the images in the form they are held in
/// (research/iquv-mem2.md): residuals and dirty images at their own width,
/// models at their touched pixels. [`JoinedCompact::expand`] gives the same
/// values as `f64` images.
pub(crate) struct JoinedCompact {
    pub integrated: Outcome,
    /// Empty when the dirty images were left in the spill file.
    pub dirty: Vec<Image>,
    pub model: Vec<Image>,
    pub residual: Vec<Image>,
    pub q_final: Vec<f64>,
    pub auto: Option<super::mask::AutoState>,
    pub auto_mask: Option<Vec<bool>>,
}

impl JoinedCompact {
    fn expand(self) -> Result<Joined, String> {
        let wide = |v: Vec<Image>| -> Result<Vec<Vec<f64>>, String> {
            v.into_iter().map(Image::into_vec).collect()
        };
        Ok(Joined {
            integrated: self.integrated,
            dirty: wide(self.dirty)?,
            model: wide(self.model)?,
            residual: wide(self.residual)?,
            q_final: self.q_final,
            auto: self.auto,
            auto_mask: self.auto_mask,
        })
    }
}

/// `Σ a_k x_k` per pixel, in channel order.
fn integrate(images: &[Vec<f64>], a: &[f64]) -> Vec<f64> {
    let mut out = vec![0.0; images[0].len()];
    out.par_iter_mut().enumerate().for_each(|(i, o)| {
        let mut s = 0.0;
        for (img, &ak) in images.iter().zip(a) {
            s += ak * img[i];
        }
        *o = s;
    });
    out
}

/// `r −= c b(· − x_p)` within the patch, on a plain map: the per-entry
/// subtraction [`subtract_step`] replaced (issue #487), kept as its reference.
#[cfg(test)]
fn subtract_patch(level: Level, r: &mut [f64], n: usize, beam: &Beam, p: usize, c: f64) {
    let h = beam.patch;
    let (px, py) = (p % n, p / n);
    let (y0, y1) = (py.saturating_sub(h), (py + h).min(n - 1));
    let (x0, x1) = (px.saturating_sub(h), (px + h).min(n - 1));
    let pw = 2 * h + 1;
    let len = x1 - x0 + 1;
    for y in y0..=y1 {
        let b0 = (y + h - py) * pw + (x0 + h - px);
        kernels::sub_scaled(
            level,
            &mut r[y * n + x0..y * n + x0 + len],
            &beam.patch_values[b0..b0 + len],
            c,
        );
    }
}

/// One joined step's subtraction (issue #487): `maps[k] −= values[k]
/// b_k(· − x_p)` for every entry and the integrated working map `r̃ −= Σ_k
/// coef[k] b_k(· − x_p)` in entry order. Bit for bit the `2 kc` patch
/// passes it replaced (`subtract_patch` on each map, then
/// [`Working::subtract_patch`] per entry): every array element takes the
/// same operations in the same order, and the tile bounds are raised entry
/// by entry. With at least `par_min` patch pixels in all, the entries' maps
/// go over the threads beside the working map's row bands.
#[allow(clippy::too_many_arguments)]
fn subtract_step(
    level: Level,
    maps: &mut [Vec<f64>],
    work: &mut Working,
    beams: &[&Beam],
    n: usize,
    p: usize,
    values: &[f64],
    coef: &[f64],
    par_min: usize,
) {
    let area = |b: &Beam| {
        let h = b.patch;
        let (px, py) = (p % n, p / n);
        let rows = (py + h).min(n - 1) - py.saturating_sub(h) + 1;
        let cols = (px + h).min(n - 1) - px.saturating_sub(h) + 1;
        rows * cols
    };
    let total: usize = 2 * beams.iter().map(|b| area(b)).sum::<usize>();
    let one_map = |(m, (b, c)): (&mut Vec<f64>, (&&Beam, &f64))| {
        super::subtract_patch_rows(level, m, n, &[*b], p, &[*c], par_min);
    };
    if total >= par_min && rayon::current_num_threads() > 1 {
        rayon::join(
            || {
                maps.par_iter_mut()
                    .zip(beams.par_iter().zip(values.par_iter()))
                    .for_each(one_map)
            },
            || work.subtract_patches(beams, p, coef, par_min),
        );
    } else {
        maps.iter_mut()
            .zip(beams.iter().zip(values.iter()))
            .for_each(one_map);
        work.subtract_patches(beams, p, coef, par_min);
    }
}

struct State<'a> {
    beams: Vec<&'a Beam>,
    a: Vec<f64>,
    delta: Vec<f64>,
    /// One work space for every beam's resync convolution: the entries are
    /// convolved one after another (research/gemclean-memory3.md, arm A).
    conv_work: super::ConvolverBuffers,
}

/// The entries' models, held at the pixels a component has gone to
/// (research/gemclean-memory3.md, arm B). Every component goes into every
/// entry at the same pixel, so the pixels are shared; each entry's value at
/// a pixel starts at `0.0` and takes the same additions as the dense image's
/// element, so [`Models::dense`] is that image, bit for bit.
struct Models {
    /// Per pixel: its slot in `pixels`, or `u32::MAX` while untouched.
    slot: Vec<u32>,
    pixels: Vec<usize>,
    /// `values[k][j]`: entry `k`'s model at `pixels[j]`.
    values: Vec<Vec<f64>>,
}

impl Models {
    fn new(pixels: usize, entries: usize) -> Models {
        Models {
            slot: vec![u32::MAX; pixels],
            pixels: Vec::new(),
            values: vec![Vec::new(); entries],
        }
    }

    /// Entry `k`'s model at pixel `p`.
    fn get(&self, k: usize, p: usize) -> f64 {
        match self.slot[p] {
            u32::MAX => 0.0,
            j => self.values[k][j as usize],
        }
    }

    /// `m_k[p] += c`.
    fn add(&mut self, k: usize, p: usize, c: f64) {
        let j = match self.slot[p] {
            u32::MAX => {
                let j = self.pixels.len();
                self.slot[p] = u32::try_from(j).expect("fewer model pixels than 2^32 - 1");
                self.pixels.push(p);
                for v in &mut self.values {
                    v.push(0.0);
                }
                j
            }
            j => j as usize,
        };
        self.values[k][j] += c;
    }

    /// Entry `k`'s model at its touched pixels: [`Models::dense`] when made
    /// dense.
    fn sparse(&self, k: usize) -> Image {
        Image::Sparse {
            len: self.slot.len(),
            pixels: self.pixels.clone(),
            values: self.values[k].clone(),
        }
    }

    /// Entry `k`'s model as an image.
    fn dense(&self, k: usize) -> Vec<f64> {
        let mut out = vec![0.0; self.slot.len()];
        for (&p, &v) in self.pixels.iter().zip(&self.values[k]) {
            out[p] = v;
        }
        out
    }

    /// `Σ_k a_k m_k` per pixel, summed in entry order from `0.0` at the
    /// touched pixels only (issue #487). Elsewhere every entry's model is
    /// `0.0` and the dense sum `0.0 + a_k · 0.0 + …` is `+0.0` for finite
    /// `a_k`, which a fresh image holds; with a non-finite coefficient the
    /// dense sum ([`Models::integrated_dense`]) is taken.
    fn integrated(&self, a: &[f64]) -> Vec<f64> {
        if !a.iter().all(|x| x.is_finite()) {
            return self.integrated_dense(a);
        }
        let mut out = vec![0.0; self.slot.len()];
        for (j, &p) in self.pixels.iter().enumerate() {
            let mut s = 0.0;
            for (v, &ak) in self.values.iter().zip(a) {
                s += ak * v[j];
            }
            out[p] = s;
        }
        out
    }

    /// `Σ_k a_k m_k` per pixel in entry order, one dense model at a time.
    fn integrated_dense(&self, a: &[f64]) -> Vec<f64> {
        let mut out = vec![0.0; self.slot.len()];
        for (k, &ak) in a.iter().enumerate() {
            let m = self.dense(k);
            out.par_iter_mut()
                .zip(m.par_iter())
                .for_each(|(s, &x)| *s += ak * x);
        }
        out
    }

    /// [`super::mask::from_models`] of the dense images: the pixels where any
    /// entry's model is finite and nonzero (zero elsewhere).
    fn mask(&self) -> Vec<bool> {
        let mut mask = vec![false; self.slot.len()];
        for (j, &p) in self.pixels.iter().enumerate() {
            if self.values.iter().any(|v| v[j].is_finite() && v[j] != 0.0) {
                mask[p] = true;
            }
        }
        mask
    }
}

/// The models at the start of a major cycle, kept only at the pixels the
/// cycle's components have touched (research/gemclean-memory.md): elsewhere
/// the model has not changed, so `m_k − m_k,major` is `a − a = 0.0` there,
/// the bits a zeroed image holds.
struct Touched {
    seen: Vec<bool>,
    pixels: Vec<usize>,
    /// `was[k][j]`: entry `k`'s model at `pixels[j]` when the cycle began.
    was: Vec<Vec<f64>>,
}

impl Touched {
    fn new(pixels: usize, entries: usize) -> Touched {
        Touched {
            seen: vec![false; pixels],
            pixels: Vec::new(),
            was: vec![Vec::new(); entries],
        }
    }

    /// Before the first change of pixel `p` in this cycle.
    fn note(&mut self, p: usize, models: &Models) {
        if !self.seen[p] {
            self.seen[p] = true;
            self.pixels.push(p);
            for (k, was) in self.was.iter_mut().enumerate() {
                was.push(models.get(k, p));
            }
        }
    }

    /// `m_k − m_k,major` into `delta`, which must hold `0.0` outside this
    /// cycle's touched pixels (issue #487: only those are written, not the
    /// whole image; [`Touched::clear`] restores it after use).
    fn delta_into(&self, k: usize, models: &Models, delta: &mut [f64]) {
        for (&p, &w) in self.pixels.iter().zip(&self.was[k]) {
            delta[p] = models.get(k, p) - w;
        }
    }

    /// The touched pixels of `delta` back to `0.0`: with them zero, a
    /// buffer [`Touched::delta_into`] wrote is all zero again, ready for any
    /// cycle's.
    fn clear(&self, delta: &mut [f64]) {
        for &p in &self.pixels {
            delta[p] = 0.0;
        }
    }

    /// The dense `delta_into` that zeroed every pixel first: the reference.
    #[cfg(test)]
    fn delta_into_dense(&self, k: usize, models: &Models, delta: &mut [f64]) {
        delta.par_iter_mut().for_each(|d| *d = 0.0);
        for (&p, &w) in self.pixels.iter().zip(&self.was[k]) {
            delta[p] = models.get(k, p) - w;
        }
    }
}

/// The dirty images of a run, kept in a file until the run ends
/// (research/gemclean-memory.md): the raw `f64` bits, so they come back as
/// they went. The residuals are held at their own width
/// (research/iquv-mem2.md) and written widened.
fn spill_write(path: &std::path::Path, images: &[Image]) -> Result<(), String> {
    use std::io::Write;
    let file = std::fs::File::create(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut out = std::io::BufWriter::with_capacity(1 << 22, file);
    for img in images {
        let values = img.dense()?;
        for chunk in values.chunks(1 << 16) {
            let bytes: Vec<u8> = chunk.iter().flat_map(|v| v.to_le_bytes()).collect();
            out.write_all(&bytes)
                .map_err(|e| format!("{}: {e}", path.display()))?;
        }
    }
    out.flush().map_err(|e| format!("{}: {e}", path.display()))
}

/// The `count` images of `len` pixels that [`run_joined_spill_kept`] left
/// in `path`, as they went (each at its own width again); the file is
/// removed.
pub(crate) fn spill_read(
    path: &std::path::Path,
    count: usize,
    len: usize,
) -> Result<Vec<Image>, String> {
    use std::io::Read;
    let file = std::fs::File::open(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut input = std::io::BufReader::with_capacity(1 << 22, file);
    let mut images = Vec::with_capacity(count);
    let mut bytes = vec![0u8; 8 * len];
    for _ in 0..count {
        input
            .read_exact(&mut bytes)
            .map_err(|e| format!("{}: {e}", path.display()))?;
        images.push(Image::from_vec(
            bytes
                .as_chunks::<8>()
                .0
                .iter()
                .map(|b| f64::from_le_bytes(*b))
                .collect(),
        ));
    }
    drop(input);
    std::fs::remove_file(path).map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(images)
}

/// One worker owns whole tile rows and whole inverse FFT pairs. The last
/// channel finishes the maxima in raster order, including ties and empty
/// masks, before the integrated rows leave the cache (#632).
struct ResyncBand<'a> {
    start: usize,
    residual: narrow::Values<'a>,
    map: &'a mut [f64],
    sum: &'a mut [f64],
    upper: &'a mut [f64],
    pixel: &'a mut [usize],
}

impl ResyncBand<'_> {
    fn put<R: Copy + Into<f64>>(
        &mut self,
        y: usize,
        pair: &[super::Complex<R>],
        first: bool,
        weight: f64,
    ) {
        let n = pair.len();
        let lo = y * n;
        let hi = (lo + 2 * n).min(self.map.len());
        let map = &mut self.map[lo..hi];
        let sum = &mut self.sum[lo..hi];
        match &self.residual {
            narrow::Values::Wide(r) => update_pair(map, sum, &r[lo..hi], pair, first, weight),
            narrow::Values::Narrow(r) => update_pair(map, sum, &r[lo..hi], pair, first, weight),
        }
    }

    fn refresh(&mut self, y: usize, n: usize, tile: usize, level: Level, mask: Option<&[bool]>) {
        let tiles = n.div_ceil(tile);
        for row in y..(y + 2).min(self.sum.len() / n) {
            let base = self.start + row * n;
            for (x, segment) in self.sum[row * n..(row + 1) * n].chunks(tile).enumerate() {
                let t = row / tile * tiles + x;
                let (best, pixel) = (&mut self.upper[t], &mut self.pixel[t]);
                let p = base + x * tile;
                if let Some(m) = mask {
                    if row.is_multiple_of(tile) {
                        (*best, *pixel) = (0.0, usize::MAX);
                    }
                    for (i, v) in segment.iter().enumerate() {
                        if m[p + i] && (*pixel == usize::MAX || v.abs() > *best) {
                            (*best, *pixel) = (v.abs(), p + i);
                        }
                    }
                } else {
                    if row.is_multiple_of(tile) {
                        (*best, *pixel) = (-1.0, p);
                    }
                    let v = kernels::max_abs_value(level, segment);
                    if v > *best {
                        *best = v;
                        *pixel = p + segment.iter().position(|x| x.abs() == v).unwrap_or(0);
                    }
                }
            }
        }
    }
}

/// Widen before subtracting. Even the first term is added to +0.0, as
/// in `integrate` (a first product of -0.0 must not survive as -0.0).
fn update_pair<V: Copy + Into<f64>, R: Copy + Into<f64>>(
    map: &mut [f64],
    sum: &mut [f64],
    residual: &[V],
    pair: &[super::Complex<R>],
    first: bool,
    weight: f64,
) {
    let n = pair.len();
    for (y, ((map, sum), r)) in map
        .chunks_mut(n)
        .zip(sum.chunks_mut(n))
        .zip(residual.chunks(n))
        .enumerate()
    {
        for (((out, s), &v), z) in map.iter_mut().zip(sum).zip(r).zip(pair) {
            let conv = if y == 0 { z.re } else { z.im };
            let value = v.into() - conv.into();
            *out = value;
            *s = (if first { 0.0 } else { *s }) + weight * value;
        }
    }
}

impl State<'_> {
    /// Every channel's map made exact, `r̃_k = r_k − B_k (m_k − m_k,major)`,
    /// then the integrated map from them.
    #[allow(clippy::too_many_arguments)]
    fn resync(
        &mut self,
        work: &mut Working,
        maps: &mut [Vec<f64>],
        since: &mut [Since],
        models: &Models,
        touched: &Touched,
        residuals: &[Image],
    ) -> Result<(), String> {
        let (n, tile, level) = (work.n, work.tile.min(work.n), work.level);
        // An odd tile boundary can split a pair. Assign two tile rows then.
        let rows = if tile.is_multiple_of(2) { 1 } else { 2 };
        let height = rows * tile;
        let mask = work.mask.as_deref();
        self.delta.resize(models.slot.len(), 0.0);
        for k in 0..maps.len() {
            touched.delta_into(k, models, &mut self.delta);
            let last = k + 1 == maps.len();
            let bands = maps[k]
                .par_chunks_mut(height * n)
                .zip(work.r.par_chunks_mut(height * n))
                .zip(work.upper.par_chunks_mut(rows * work.tiles))
                .zip(work.pixel.par_chunks_mut(rows * work.tiles))
                .enumerate()
                .map(|(b, (((map, sum), upper), pixel))| {
                    let start = b * height * n;
                    let residual = residuals[k].band(start, map.len())?;
                    Ok(ResyncBand {
                        start,
                        residual,
                        map,
                        sum,
                        upper,
                        pixel,
                    })
                });
            macro_rules! apply {
                ($c:expr, $buffers:expr) => {
                    $c.apply_bands(&self.delta, $buffers, height, bands, |band, y, pair| {
                        band.put(y, pair, k == 0, self.a[k]);
                        if last {
                            band.refresh(y, n, tile, level, mask);
                        }
                    })
                };
            }
            let result = match &self.beams[k].convolver.0 {
                super::Precise::Double(c) => apply!(c, &mut self.conv_work.double),
                super::Precise::Single(c) => apply!(c, &mut self.conv_work.single),
            };
            touched.clear(&mut self.delta);
            result?;
            since[k].clear();
        }
        work.stale.fill(false);
        work.work.full_scans += 1;
        Ok(())
    }

    /// `-radler-residual` (#541): [`Self::resync`] with radler's
    /// `CorrectResidualDirty` convolution ([`super::radler_convolve`]).
    fn resync_radler(
        &mut self,
        work: &mut Working,
        maps: &mut [Vec<f64>],
        since: &mut [Since],
        models: &Models,
        touched: &Touched,
        residuals: &[Image],
    ) -> Result<(), String> {
        let delta = &mut self.delta;
        for k in 0..maps.len() {
            delta.resize(models.slot.len(), 0.0);
            touched.delta_into(k, models, delta);
            let conv = super::radler_convolve(delta, self.beams[k]);
            touched.clear(delta);
            residuals[k].minus_into(&conv, &mut maps[k])?;
            since[k].clear();
        }
        work.r = integrate(maps, &self.a);
        work.refresh_all();
        Ok(())
    }
}

/// Release entry `k`'s parked arrays after its residual, unless entry
/// `k + 1` reads the same ones next (research/iquv-mem.md).
fn release_unless_next_shares<M: Measurement>(
    entries: &[(&M, &Beam)],
    k: usize,
) -> Result<(), String> {
    let m = entries[k].0;
    match entries.get(k + 1) {
        Some((next, _)) if m.shares_parked(next) => Ok(()),
        _ => m.release(),
    }
}

/// Joined deconvolution of `channels` (a measurement and the beam from its
/// `2n` PSF each) with channel weights `weights` (WSClean's image weights),
/// and with the polynomial fit `fit` applied to every component's channel
/// values when given.
pub fn run_joined<M: Measurement>(
    channels: &[(&M, &Beam)],
    weights: &[f64],
    fit: Option<&PolynomialFit>,
    settings: &Settings,
) -> Result<Joined, String> {
    run_joined_pols(channels, 1, weights, 1.0, fit, settings)
}

/// [`run_joined`] over output channels and polarisations together
/// (`-join-polarizations`, task G9, `research/g9-stokes.md`): `entries` are
/// channel-major, `npol` polarisations per channel, `weights` one per channel.
/// As radler's `GetLinearIntegrated` with linked polarisations (the peak
/// finding of WSClean 3.7's default sub-minor loop), the integrated residual
/// is `norm Σ_k a_k Σ_p r_kp` with `a_k` the channel weights over their sum and
/// `norm` the polarisation normalisation ([`super::stokes::normalisation`]);
/// each entry's component is the gain times its own exact value over its
/// beam's peak, the fit is applied per polarisation over the channels, and
/// each entry subtracts its own beam. With one polarisation and `norm = 1`
/// this is [`run_joined`]'s arithmetic, operation for operation.
pub fn run_joined_pols<M: Measurement>(
    entries: &[(&M, &Beam)],
    npol: usize,
    weights: &[f64],
    norm: f64,
    fit: Option<&PolynomialFit>,
    settings: &Settings,
) -> Result<Joined, String> {
    run_joined_masked(entries, npol, weights, norm, fit, settings, None)
}

/// [`run_joined_pols`] with clean masks (task G4, `research/g4-masks.md`),
/// as [`super::run_masked`]: the masks act on the integrated residual, and
/// radler's Högbom mask is the union of the entries' nonzero model pixels.
///
/// With joined polarisations (`npol > 1`) this is radler's
/// `-join-polarizations -auto-mask` (radler `76fe4474c31c`, `radler.cc`
/// `Perform` and `SetAutoMaskMode`; `image_set.cc`
/// `GetLinearIntegratedWithNormalChannels`; `research/e2b-misses.md`, arm A5):
/// the noise of every major iteration is the MAD estimate of the linear
/// integrated residual `norm Σ_k a_k Σ_p r_kp` (all polarisations summed,
/// not Stokes I alone and not a squared sum), the mask threshold is that
/// noise times `-auto-mask`, the peaks are found in the same integrated
/// residual inside the mask, and the mask is the union over every channel
/// and polarisation of the nonzero model pixels.
pub fn run_joined_masked<M: Measurement>(
    entries: &[(&M, &Beam)],
    npol: usize,
    weights: &[f64],
    norm: f64,
    fit: Option<&PolynomialFit>,
    settings: &Settings,
    masking: Option<&super::mask::Masking>,
) -> Result<Joined, String> {
    run_joined_spilling(entries, npol, weights, norm, fit, settings, masking, None)
}

/// [`run_joined_masked`] with the dirty images kept in the file `spill`
/// (removed afterwards) while the run lasts, not in memory
/// (research/gemclean-memory.md). The outcome is the same, bit for bit.
#[allow(clippy::too_many_arguments)]
pub fn run_joined_spilling<M: Measurement>(
    entries: &[(&M, &Beam)],
    npol: usize,
    weights: &[f64],
    norm: f64,
    fit: Option<&PolynomialFit>,
    settings: &Settings,
    masking: Option<&super::mask::Masking>,
    spill: Option<&std::path::Path>,
) -> Result<Joined, String> {
    joined(
        entries, npol, weights, norm, fit, settings, masking, spill, true,
    )?
    .expand()
}

/// [`run_joined_spilling`] with the images in the form they are held in
/// (research/iquv-mem2.md), for a caller that keeps them compact: expanding
/// every entry's dirty, model and residual image to `f64` at once put them
/// all beside the measurements at the end of the run (issue #506). The same
/// values, bit for bit.
#[allow(clippy::too_many_arguments)]
pub(crate) fn run_joined_spilling_compact<M: Measurement>(
    entries: &[(&M, &Beam)],
    npol: usize,
    weights: &[f64],
    norm: f64,
    fit: Option<&PolynomialFit>,
    settings: &Settings,
    masking: Option<&super::mask::Masking>,
    spill: Option<&std::path::Path>,
) -> Result<JoinedCompact, String> {
    joined(
        entries, npol, weights, norm, fit, settings, masking, spill, true,
    )
}

/// [`run_joined_spilling`] that leaves the dirty images in the file `spill`
/// (the outcome's `dirty` is empty), for the caller to read with
/// [`spill_read`] once it has dropped the measurements and beams
/// (`-reorder`, research/gemclean-memory2.md). The same values otherwise,
/// in the form they are held in (research/iquv-mem2.md).
#[allow(clippy::too_many_arguments)]
pub(crate) fn run_joined_spill_kept<M: Measurement>(
    entries: &[(&M, &Beam)],
    npol: usize,
    weights: &[f64],
    norm: f64,
    fit: Option<&PolynomialFit>,
    settings: &Settings,
    masking: Option<&super::mask::Masking>,
    spill: &std::path::Path,
) -> Result<JoinedCompact, String> {
    joined(
        entries,
        npol,
        weights,
        norm,
        fit,
        settings,
        masking,
        Some(spill),
        false,
    )
}

#[allow(clippy::too_many_arguments)]
fn joined<M: Measurement>(
    entries: &[(&M, &Beam)],
    npol: usize,
    weights: &[f64],
    norm: f64,
    fit: Option<&PolynomialFit>,
    settings: &Settings,
    masking: Option<&super::mask::Masking>,
    spill: Option<&std::path::Path>,
    read_back: bool,
) -> Result<JoinedCompact, String> {
    use super::mask;
    let channels = entries;
    if npol == 0 || entries.len() != weights.len() * npol {
        return Err("one weight per channel and npol entries per channel are needed".into());
    }
    let start = Instant::now();
    let s = settings;
    let kc = channels.len();
    let nch = weights.len();
    if kc == 0 {
        return Err("one weight per channel is needed".into());
    }
    if weights.iter().any(|&w| !(w > 0.0 && w.is_finite())) {
        return Err("every joined channel needs a positive weight".into());
    }
    if fit.is_some_and(|f| f.frequencies.len() != nch) {
        return Err("the fit needs one frequency per channel".into());
    }
    let n = channels[0].0.side();
    if channels.iter().any(|(m, b)| m.side() != n || b.n != n) {
        return Err("every channel's measurement and beam must have the image side".into());
    }
    if !(s.gain > 0.0 && s.gain < 2.0) {
        return Err("the gain must be in (0, 2)".into());
    }
    if matches!(s.cycle_stop, CycleStop::Certified { .. }) || s.audit {
        return Err("joined channels do not take the certified rule or -audit".into());
    }
    let wsum: f64 = weights.iter().sum();
    // One coefficient per entry: the channel's share times the polarisation
    // normalisation (exactly the share when npol = 1 and norm = 1).
    let a: Vec<f64> = (0..kc)
        .map(|e| {
            let share = weights[e / npol] / wsum;
            if norm == 1.0 { share } else { share * norm }
        })
        .collect();
    let level = s.level.unwrap_or_else(kernels::level);
    let mut st = State {
        beams: channels.iter().map(|c| c.1).collect(),
        a: a.clone(),
        delta: Vec::new(),
        conv_work: super::ConvolverBuffers::default(),
    };
    let mut timings = Timings::default();
    let mut models = Models::new(n * n, kc);
    let t = Instant::now();
    // With the dirty images kept in their file (`-reorder`), the residuals
    // of each major cycle wait in a temporary file of their own beside it,
    // and are read from it (research/iquv-mem2.md):
    // once per cycle for the working maps and the integrated map, and one
    // at a time in each resync. A cycle's file goes when its last residual
    // has been replaced.
    let residual_file = |cycle: usize| -> Result<Option<Arc<TempFile>>, String> {
        match spill {
            Some(path) if !read_back => Ok(Some(Arc::new(TempFile::create(
                path.with_extension(format!("residual-{cycle}.tmp")),
            )?))),
            _ => Ok(None),
        }
    };
    let keep = |r: Image, file: &Option<Arc<TempFile>>| -> Result<Image, String> {
        match file {
            Some(f) => r.filed(f),
            None => Ok(r),
        }
    };
    let generation = residual_file(0)?;
    let mut residuals = Vec::with_capacity(kc);
    let mut qs = Vec::with_capacity(kc);
    for (k, (m, _)) in channels.iter().enumerate() {
        let (r, q) = m.residual(&models.dense(k))?;
        // A parked plan goes back to its file until the next major cycle
        // (research/iquv-mem.md), unless the next entry shares it.
        release_unless_next_shares(channels, k)?;
        residuals.push(keep(Image::from_vec(r), &generation)?);
        qs.push(q);
    }
    timings.initial = t.elapsed().as_secs_f64();
    let dirty = match spill {
        Some(path) => {
            spill_write(path, &residuals)?;
            Vec::new()
        }
        None => residuals.clone(),
    };
    drop(generation);
    let mut residual_int = narrow::integrate(&residuals, &a)?;
    let dirty_int = residual_int.clone();
    let weighted = |q: &[f64]| q.iter().zip(&a).map(|(q, a)| a * q).sum::<f64>();
    let q0 = weighted(&qs);
    let mut q = q0;
    let mut fraction = s.major_fraction;
    let mut stale_per_flux = 0.0_f64;
    let mut steps: Vec<CleanStep> = Vec::new();
    let mut taus = Vec::new();
    let mut cycles: Vec<Cycle> = Vec::new();
    let mut resyncs_all = Resyncs::default();
    let mut correction_terms = 0u64;
    let mut work_all = Work::default();
    let mut values = vec![0.0; kc];
    let mut exact = vec![0.0; kc];
    let mut coef = vec![0.0; kc];
    let beams: Vec<&Beam> = channels.iter().map(|c| c.1).collect();
    let fits_mask = masking.and_then(|m| m.fits.clone());
    // #551: phase 1 unmasked, phase 2 inside the automatic mask OR the FITS mask.
    let after_auto = masking.is_some_and(|m| m.fits_after_auto && m.auto.is_some());
    let mut auto = match masking.and_then(|m| m.auto) {
        Some(am) => Some(mask::AutoState::new(
            am,
            s.auto_threshold,
            s.threshold,
            super::auto_mask_mgain(s.cycle_stop)?,
        )),
        None => None,
    };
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
            None => (effective_threshold(&residual_int, s), fits_mask.clone()),
            Some(am) => {
                let c = am.begin(index, &residual_int);
                if c.gain_doubled {
                    gain = (2.0 * s.gain).min(1.0);
                }
                if c.use_auto {
                    if auto_pixels.is_none() {
                        let found = mask::seeded(models.mask(), seed);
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
        target_threshold = auto.as_ref().map_or(threshold, |a| a.final_threshold);
        let peak = match &stage_mask {
            None => argmax_abs(&residual_int).1,
            Some(m) => mask::masked_peak(&residual_int, Some(m)).map_or(0.0, |p| p.1),
        };
        if auto.is_none() && peak.abs() < threshold {
            break StopReason::Threshold;
        }
        if steps.len() >= s.max_components {
            break StopReason::Components;
        }
        if cycles.len() >= s.max_major {
            break StopReason::MajorCycles;
        }
        let mut ct = Timings::default();
        let mut touched = Touched::new(n * n, kc);
        let mut work = Working::new(residual_int.clone(), n, level, s.tile, s.lazy_bounds);
        if stage_mask.is_some() {
            work.set_mask(stage_mask.as_deref());
        }
        let mut maps: Vec<Vec<f64>> = residuals
            .iter()
            .map(Image::to_vec)
            .collect::<Result<_, _>>()?;
        let mut since: Vec<Since> = (0..kc).map(|_| Since::default()).collect();
        let mut predicted = 0.0;
        let mut resyncs = Resyncs::default();
        let mut tau_min = f64::INFINITY;
        let mut abs_flux = 0.0_f64;
        let goal = fraction * q.max(0.0);
        let mut first_peak = peak.abs();
        let stale_used = stale_per_flux;
        let mut taken_before = steps.len();
        let cycle_taken = taken_before;
        let mut stop_rule = s.cycle_stop;
        // The clean mask in force (the record of picks reads it, not the
        // sub-minor set of `-fast-subminor`, issue #541).
        let mut in_force = stage_mask.clone();
        let mut sub: Option<super::SubMinor> = None;
        if s.subminor_set {
            let level = super::subminor_level(threshold, stop_rule, first_peak);
            let set = super::subminor_set(&work.r, in_force.as_deref(), level);
            let views: Vec<&[f64]> = maps.iter().map(Vec::as_slice).collect();
            sub = Some(super::SubMinor::new(&set, &views, n));
            work.set_mask(Some(&set));
        }
        let mut stage = 0;
        let mut last_r: f64;
        let minor_start = Instant::now();
        macro_rules! resync {
            () => {{
                let tr = Instant::now();
                st.resync(
                    &mut work, &mut maps, &mut since, &models, &touched, &residuals,
                )?;
                ct.resync += tr.elapsed().as_secs_f64();
            }};
        }
        let minor_stop = 'stages: loop {
            let stage_stop = loop {
                // With the sub-minor set, the pick and its values are radler's.
                let (p, rt, slot) = match &sub {
                    Some(t) => t.argmax(&a),
                    None => {
                        let (p, rt) = work.argmax();
                        (p, rt, usize::MAX)
                    }
                };
                if p == usize::MAX {
                    last_r = 0.0;
                    break MinorStop::Threshold;
                }
                let tc = Instant::now();
                let mut r = 0.0;
                for k in 0..kc {
                    if let Some(t) = &sub {
                        exact[k] = t.value(k, slot);
                        r += a[k] * exact[k];
                        continue;
                    }
                    let (beam, sk) = (channels[k].1, &since[k]);
                    let corr = if sk.keys.is_empty() || beam.f == 0.0 {
                        0.0
                    } else {
                        correction_terms += sk.keys.len() as u64;
                        kernels::gather_sum_table(
                            level,
                            beam.exterior.table(),
                            beam.base(p),
                            &sk.keys,
                            &sk.flux,
                        )
                    };
                    exact[k] = maps[k][p] - corr;
                    r += a[k] * exact[k];
                }
                ct.correction += tc.elapsed().as_secs_f64();
                last_r = r;
                let pending = since[0].steps;
                if r.abs() < threshold || r == 0.0 {
                    if pending == 0 {
                        break MinorStop::Threshold;
                    }
                    resync!();
                    resyncs.threshold += 1;
                    continue;
                }
                let mut e = 0.0;
                for k in 0..kc {
                    let beam = channels[k].1;
                    if sub.is_none() {
                        e += a[k] * (beam.f * beam.peak * since[k].abs_sum);
                    }
                }
                let tau = r.abs() / (rt.abs() + e);
                if tau < s.tau_min {
                    resync!();
                    resyncs.tau += 1;
                    continue;
                }
                if steps.len() >= s.max_components {
                    break MinorStop::Budget;
                }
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
                        CycleStop::Certified { .. }
                        | CycleStop::MisfitFraction
                        | CycleStop::Threshold => false,
                    };
                    if stop_here {
                        break MinorStop::PeakRule;
                    }
                }
                for k in 0..kc {
                    values[k] = gain * exact[k] / channels[k].1.peak;
                }
                if let Some(f) = fit {
                    if npol == 1 {
                        f.fit_and_evaluate(&mut values);
                    } else {
                        for p in 0..npol {
                            let mut one: Vec<f64> =
                                (0..nch).map(|k| values[k * npol + p]).collect();
                            f.fit_and_evaluate(&mut one);
                            for (k, v) in one.into_iter().enumerate() {
                                values[k * npol + p] = v;
                            }
                        }
                    }
                }
                touched.note(p, &models);
                for k in 0..kc {
                    let (beam, c) = (channels[k].1, values[k]);
                    abs_flux += a[k] * c.abs();
                    models.add(k, p, c);
                    // The misfit change of the step, −c r + c² b(0)/2, in general form:
                    // after a fit c is no longer γ r / b(0).
                    predicted -= a[k] * (c * exact[k] - 0.5 * c * c * beam.peak);
                    coef[k] = a[k] * c;
                    since[k].add(p, beam.key(p), c);
                }
                if let Some(t) = sub.as_mut() {
                    t.subtract(p, &beams, &values);
                }
                // Every entry's patch in one pass per map (issue #487).
                subtract_step(
                    level,
                    &mut maps,
                    &mut work,
                    &beams,
                    n,
                    p,
                    &values,
                    &coef,
                    super::PATCH_PAR_MIN,
                );
                steps.push(CleanStep { pixel: p, peak: r });
                if let Some(am) = auto.as_mut() {
                    am.record_pick(in_force.as_deref(), p);
                }
                taus.push(tau);
                tau_min = tau_min.min(tau);
                if s.cycle_stop == CycleStop::MisfitFraction && goal > 0.0 && -predicted >= goal {
                    break MinorStop::MajorFraction;
                }
                let drifted = (r - rt).abs() > s.drift * rt.abs();
                if drifted || since[0].steps >= s.resync_every {
                    resync!();
                    if drifted {
                        resyncs.drift += 1;
                    } else {
                        resyncs.every += 1;
                    }
                }
            };
            // The automatic mask (task G4), as in `run_masked`.
            if let Some(am) = auto.as_mut().filter(|_| stage == 0) {
                stage = 1;
                let did_work = steps.len() > taken_before;
                let end = mask::StageEnd::hogbom(stage_stop, did_work, first_peak, last_r);
                let (reason, cont) = am.end_stage(
                    index,
                    end,
                    index < s.max_major,
                    steps.len() < s.max_components,
                );
                auto_stop = reason;
                if let Some(k) = cont {
                    if since[0].steps > 0 {
                        resync!();
                    }
                    if s.radler_residual {
                        st.resync_radler(
                            &mut work, &mut maps, &mut since, &models, &touched, &residuals,
                        )?;
                    }
                    if auto_pixels.is_none() {
                        let found = mask::seeded(models.mask(), seed);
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
                        let level = super::subminor_level(threshold, stop_rule, first_peak);
                        let set = super::subminor_set(&work.r, in_force.as_deref(), level);
                        let views: Vec<&[f64]> = maps.iter().map(Vec::as_slice).collect();
                        sub = Some(super::SubMinor::new(&set, &views, n));
                        work.set_mask(Some(&set));
                    }
                    taken_before = steps.len();
                    continue 'stages;
                }
            }
            break stage_stop;
        };
        if since[0].steps > 0 {
            resync!();
        }
        ct.minor = minor_start.elapsed().as_secs_f64() - ct.resync;
        work_all.add(&work.work);
        // The working maps and the major-cycle models are rebuilt by the next
        // cycle; free them before the major cycle, and replace each residual
        // in place (research/gemclean-memory.md).
        drop(maps);
        drop(touched);
        memory::mark(&format!("cycle {}: minor", cycles.len() + 1));
        let tm = Instant::now();
        let generation = residual_file(cycles.len() + 1)?;
        for (k, (m, _)) in channels.iter().enumerate() {
            let (r, qk) = m.residual(&models.dense(k))?;
            release_unless_next_shares(channels, k)?;
            residuals[k] = keep(Image::from_vec(r), &generation)?;
            qs[k] = qk;
        }
        drop(generation);
        ct.major = tm.elapsed().as_secs_f64();
        let next_int = narrow::integrate(&residuals, &a)?;
        let q_next = weighted(&qs);
        let stale_linf = next_int
            .par_iter()
            .zip(work.r.par_iter())
            .map(|(x, y)| (x - y).abs())
            .reduce(|| 0.0, f64::max);
        if abs_flux > 0.0 {
            stale_per_flux = stale_linf / abs_flux;
        }
        let dq_exact = q_next - q;
        let gap = dq_exact - predicted;
        super::progress(cycles.len(), peak.abs(), threshold, steps.len(), start);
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
            bound_linf: 0.0,
            bound_violations: 0,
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
            if gap.abs() > (1.0 - s.theta) * predicted.abs() {
                fraction *= 0.5;
            } else {
                fraction = (fraction * 2.0).min(s.major_fraction);
            }
        }
        residual_int = next_int;
        q = q_next;
        if let Some(reason) = auto_stop {
            break reason;
        }
    };
    timings.total = start.elapsed().as_secs_f64();
    let dirty = match spill {
        Some(path) if read_back => spill_read(path, kc, n * n)?,
        _ => dirty,
    };
    // `Σ_k a_k m_k` per pixel in entry order, at the touched pixels.
    let model_int = models.integrated(&a);
    let models: Vec<Image> = (0..kc).map(|k| models.sparse(k)).collect();
    let f = channels.iter().map(|c| c.1.f).fold(0.0, f64::max);
    Ok(JoinedCompact {
        integrated: Outcome {
            dirty: dirty_int,
            model: model_int,
            residual: residual_int,
            q0,
            q_final: q,
            steps,
            taus,
            cycles,
            stop,
            target_threshold,
            f,
            patch: channels[0].1.patch,
            resyncs: resyncs_all,
            timings,
            correction_terms,
            work: work_all,
            audit_max_error: None,
            level,
        },
        dirty,
        model: models,
        // The last residuals back in memory: their file goes with this run.
        residual: residuals
            .into_iter()
            .map(Image::resident)
            .collect::<Result<_, _>>()?,
        q_final: qs,
        auto,
        auto_mask: auto_pixels,
    })
}

#[cfg(test)]
mod resync_tests;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::clean_certified::{Complex, WgridMeasurement};
    use crate::gemclean::run;

    fn measurement(seed: u64, freq: f64, n: usize, sky: &[(usize, f64)]) -> WgridMeasurement {
        let mut state = seed;
        let mut next = move || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        };
        let nrow = 900;
        let uvw: Vec<f64> = (0..3 * nrow)
            .map(|i| next() * if i % 3 == 2 { 30.0 } else { 2400.0 })
            .collect();
        let cell = 4e-5;
        let opts = crate::gemclean::sim::imaging_options();
        let freqs = vec![freq];
        let empty = WgridMeasurement::new(
            uvw.clone(),
            freqs.clone(),
            vec![Complex::new(0.0, 0.0); nrow],
            vec![1.0; nrow],
            n,
            cell,
            1e-9,
            opts,
        )
        .unwrap();
        let mut model = vec![0.0; n * n];
        for &(p, f) in sky {
            model[p] = f;
        }
        let vis = empty.predict(&model).unwrap();
        let wgt: Vec<f64> = (0..nrow).map(|_| 1.0 + next()).collect();
        WgridMeasurement::new(uvw, freqs, vis, wgt, n, cell, 1e-9, opts).unwrap()
    }

    fn settings() -> Settings {
        Settings {
            threshold: 1e-3,
            max_components: 400,
            ..Settings::default()
        }
    }

    /// One channel of weight one: the picks, components and residual of
    /// [`run`], bit for bit.
    #[test]
    fn one_channel_is_the_single_run() {
        let n = 32;
        let m = measurement(5, 1.2e9, n, &[(10 * n + 12, 1.0), (20 * n + 7, -0.4)]);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let single = run(&m, &beam, &settings(), None).unwrap();
        let joined = run_joined(&[(&m, &beam)], &[2.5], None, &settings()).unwrap();
        assert_eq!(single.model, joined.model[0]);
        assert_eq!(single.model, joined.integrated.model);
        assert_eq!(single.residual, joined.residual[0]);
        assert_eq!(single.steps.len(), joined.integrated.steps.len());
        for (a, b) in single.steps.iter().zip(&joined.integrated.steps) {
            assert_eq!((a.pixel, a.peak), (b.pixel, b.peak));
        }
        assert_eq!(single.cycles.len(), joined.integrated.cycles.len());
        assert_eq!(single.stop, joined.integrated.stop);
    }

    /// Two polarisations of one channel joined (task G9): every
    /// polarisation's model recovers its own sky, a negative Q included,
    /// from components at the shared picks.
    #[test]
    fn two_polarisations_joined_recover_each_sky() {
        let n = 32;
        let (p1, p2) = (10 * n + 12, 21 * n + 20);
        let i = measurement(11, 1.2e9, n, &[(p1, 1.0), (p2, 0.4)]);
        let q = measurement(11, 1.2e9, n, &[(p1, -0.3), (p2, 0.2)]);
        let b = Beam::from_double(n, &i.psf_image(2 * n).unwrap(), 8).unwrap();
        let s = Settings {
            max_components: 2000,
            ..settings()
        };
        let j = run_joined_pols(&[(&i, &b), (&q, &b)], 2, &[1.0], 1.0, None, &s).unwrap();
        assert_eq!(j.integrated.stop, StopReason::Threshold);
        let flux = |m: &[f64], p: usize| {
            let (x, y) = ((p % n) as isize, (p / n) as isize);
            let mut sum = 0.0;
            for dy in -2..=2 {
                for dx in -2..=2 {
                    sum += m[((y + dy) as usize) * n + (x + dx) as usize];
                }
            }
            sum
        };
        for (m, want) in [(&j.model[0], [1.0, 0.4]), (&j.model[1], [-0.3, 0.2])] {
            assert!(
                (flux(m, p1) - want[0]).abs() < 0.02,
                "{} {}",
                flux(m, p1),
                want[0]
            );
            assert!(
                (flux(m, p2) - want[1]).abs() < 0.02,
                "{} {}",
                flux(m, p2),
                want[1]
            );
        }
        // Every Q component sits on a pick shared with I.
        assert!(
            j.model[0]
                .iter()
                .zip(&j.model[1])
                .all(|(a, b)| *b == 0.0 || *a != 0.0)
        );
        // One polarisation through run_joined_pols is run_joined.
        let one = run_joined_pols(&[(&i, &b)], 1, &[2.5], 1.0, None, &settings()).unwrap();
        let plain = run_joined(&[(&i, &b)], &[2.5], None, &settings()).unwrap();
        assert_eq!(one.model, plain.model);
        assert_eq!(one.residual, plain.residual);
    }

    /// The held form (issue #506) is the expanded run's values, bit for
    /// bit, with the dirty images spilled and read back.
    #[test]
    fn compact_outcome_widens_to_the_spilling_run() {
        let n = 32;
        let (p1, p2) = (10 * n + 12, 21 * n + 20);
        let i = measurement(11, 1.2e9, n, &[(p1, 1.0), (p2, 0.4)]);
        let q = measurement(11, 1.2e9, n, &[(p1, -0.3), (p2, 0.2)]);
        let b = Beam::from_double(n, &i.psf_image(2 * n).unwrap(), 8).unwrap();
        let pairs = [(&i, &b), (&q, &b)];
        let dir = std::env::temp_dir();
        let pid = std::process::id();
        let (sa, sb) = (
            dir.join(format!("snel-506-a-{pid}.spill")),
            dir.join(format!("snel-506-b-{pid}.spill")),
        );
        let s = settings();
        let wide = run_joined_spilling(&pairs, 2, &[1.0], 1.0, None, &s, None, Some(&sa)).unwrap();
        let held =
            run_joined_spilling_compact(&pairs, 2, &[1.0], 1.0, None, &s, None, Some(&sb)).unwrap();
        assert!(!sa.exists() && !sb.exists());
        let bits = |v: &[f64]| v.iter().map(|x| x.to_bits()).collect::<Vec<_>>();
        for (w, h) in [
            (&wide.dirty, &held.dirty),
            (&wide.model, &held.model),
            (&wide.residual, &held.residual),
        ] {
            assert_eq!(w.len(), 2);
            assert_eq!(h.len(), 2);
            for (w, h) in w.iter().zip(h) {
                assert_eq!(bits(w), bits(&h.to_vec().unwrap()));
            }
        }
        assert_eq!(bits(&wide.integrated.model), bits(&held.integrated.model));
        assert_eq!(
            bits(&wide.integrated.residual),
            bits(&held.integrated.residual)
        );
    }

    fn masked_settings() -> Settings {
        Settings {
            threshold: 0.0,
            auto_threshold: Some(1.0),
            cycle_stop: CycleStop::PeakFraction(0.8),
            max_components: 4000,
            max_major: 20,
            ..Settings::default()
        }
    }

    fn masking(sigma: f64) -> super::super::mask::Masking {
        super::super::mask::Masking {
            seed: None,
            fits: None,
            auto: Some(super::super::mask::AutoMask {
                sigma: Some(sigma),
                absolute: None,
                nmiter: 2,
                single: false,
            }),
            fits_after_auto: false,
        }
    }

    #[test]
    fn auto_component_budget() {
        let n = 32;
        let p = 10 * n + 12;
        let m = measurement(5, 1.2e9, n, &[(p, 1.0)]);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let s = Settings {
            max_components: 1,
            ..masked_settings()
        };
        let (out, state) =
            super::super::run_masked(&m, &beam, &s, None, None, Some(&masking(2.0))).unwrap();
        assert_eq!(out.target_threshold, state.unwrap().cycles[0].sigma);
        assert_eq!(out.steps.len(), 1);
        let peak = out.residual[p].abs();
        assert!(peak > out.cycles[0].threshold);
        assert_eq!(
            out.stop,
            StopReason::Components,
            "residual at source {peak}"
        );
    }

    #[test]
    fn auto_major_budget() {
        let n = 32;
        let p = 10 * n + 12;
        let m = measurement(5, 1.2e9, n, &[(p, 1.0)]);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let s = Settings {
            max_major: 1,
            threshold: 1e-4,
            auto_threshold: None,
            ..masked_settings()
        };
        let mk = masking(2.0);
        let j = run_joined_masked(&[(&m, &beam)], 1, &[1.0], 1.0, None, &s, Some(&mk)).unwrap();
        let out = j.integrated;
        assert_eq!(out.cycles.len(), 1);
        assert_eq!(out.target_threshold, s.threshold);
        let peak = out.residual[p].abs();
        assert!(peak > out.cycles[0].threshold);
        assert_eq!(
            out.stop,
            StopReason::MajorCycles,
            "residual at source {peak}"
        );
    }

    #[test]
    fn auto_mask_cycle_budget_single_and_joined() {
        let n = 32;
        let p = 10 * n + 12;
        let m = measurement(5, 1.2e9, n, &[(p, 1.0)]);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let s = Settings {
            threshold: 1e-4,
            auto_threshold: None,
            ..masked_settings()
        };
        let mut mk = masking(0.0);
        let am = mk.auto.as_mut().unwrap();
        am.absolute = Some(0.6);
        am.nmiter = 1;
        let (single, _) = super::super::run_masked(&m, &beam, &s, None, None, Some(&mk)).unwrap();
        let joined =
            run_joined_masked(&[(&m, &beam)], 1, &[1.0], 1.0, None, &s, Some(&mk)).unwrap();
        for out in [single, joined.integrated] {
            assert_eq!(out.cycles.len(), 2);
            assert_eq!(out.stop, StopReason::CycleBudget);
            assert_eq!(out.target_threshold, s.threshold);
            assert!(out.residual[p].abs() > out.target_threshold);
            assert!(out.to_json(None).contains("\"target_threshold\": 1e-4"));
        }
    }

    /// One entry through the masked joined run is [`super::super::run_masked`],
    /// bit for bit (research/e2b-misses.md, arm A5).
    #[test]
    fn one_entry_masked_is_run_masked() {
        let n = 32;
        let m = measurement(5, 1.2e9, n, &[(10 * n + 12, 1.0), (20 * n + 7, -0.4)]);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let s = masked_settings();
        let mk = masking(5.0);
        let (single, auto) =
            super::super::run_masked(&m, &beam, &s, None, None, Some(&mk)).unwrap();
        let j = run_joined_masked(&[(&m, &beam)], 1, &[2.5], 1.0, None, &s, Some(&mk)).unwrap();
        assert_eq!(single.model, j.model[0]);
        assert_eq!(single.residual, j.residual[0]);
        let (a, b) = (auto.unwrap(), j.auto.unwrap());
        assert_eq!(a.finishing, b.finishing);
        assert_eq!(a.cycles, b.cycles);
    }

    /// Joined polarisations with the automatic mask (research/e2b-misses.md
    /// arm A5), as radler: the noise is the MAD estimate of the integrated
    /// residual `norm Σ_p r_p` (I + Q + U + V, norm 1; Q + U, norm 1/2), the
    /// mask is every polarisation's nonzero model pixels, and no pick falls
    /// outside it once it is in force.
    #[test]
    fn joined_polarisations_auto_mask_follows_radler() {
        use super::super::mask;
        let n = 32;
        let (p1, p2, p3) = (10 * n + 12, 21 * n + 20, 5 * n + 25);
        let i = measurement(11, 1.2e9, n, &[(p1, 1.0), (p2, 0.4), (p3, 0.05)]);
        let q = measurement(11, 1.2e9, n, &[(p1, -0.3), (p2, 0.2)]);
        let u = measurement(11, 1.2e9, n, &[(p1, 0.1), (p3, 0.3)]);
        let v = measurement(11, 1.2e9, n, &[(p2, 0.02)]);
        let b = Beam::from_double(n, &i.psf_image(2 * n).unwrap(), 8).unwrap();
        let s = masked_settings();
        let mk = masking(5.0);
        for (set, norm) in [(vec![&i, &q, &u, &v], 1.0), (vec![&q, &u], 0.5)] {
            let pairs: Vec<(&WgridMeasurement, &Beam)> = set.iter().map(|m| (*m, &b)).collect();
            let np = pairs.len();
            let j = run_joined_masked(&pairs, np, &[1.0], norm, None, &s, Some(&mk)).unwrap();
            let auto = j.auto.as_ref().unwrap();
            // The first major iteration's noise: the integrated dirty image.
            let mut int = vec![0.0; n * n];
            for d in &j.dirty {
                for (o, x) in int.iter_mut().zip(d) {
                    *o += norm * x;
                }
            }
            assert_eq!(auto.cycles[0].sigma, mask::radler_stddev(&int));
            assert_eq!(auto.cycles[0].threshold, 5.0 * auto.cycles[0].sigma);
            assert!(auto.finishing.is_some());
            assert_eq!(auto.outside_picks, 0);
            assert!(auto.masked_picks > 0);
            // The mask is the union of every polarisation's model pixels.
            let refs: Vec<&[f64]> = j.model.iter().map(|m| m.as_slice()).collect();
            let union = mask::from_models(&refs);
            assert_eq!(j.auto_mask.as_ref().unwrap(), &union);
            // Every phase-2 pick is inside the mask.
            assert!(
                j.integrated
                    .steps
                    .iter()
                    .all(|st| j.auto_mask.as_ref().unwrap()[st.pixel])
            );
        }
    }

    /// `-fits-mask-after-auto` (#551, research/shallow-mask-551.md): phase 1
    /// cleans unmasked, so a source outside the FITS mask above the
    /// auto-mask threshold is cleaned; phase 2 cleans inside the automatic
    /// mask OR the FITS mask, so a faint source inside the FITS mask that
    /// phase 1 never reached is cleaned too. The Högbom route equals the
    /// joined one bit for bit, as without the flag.
    #[test]
    fn fits_mask_after_auto_unmasked_then_union() {
        let n = 32;
        let (p1, p2, p3) = (10 * n + 12, 21 * n + 22, 12 * n + 8);
        let m = measurement(5, 1.2e9, n, &[(p1, 1.0), (p2, 0.4), (p3, 0.03)]);
        let beam = Beam::from_double(n, &m.psf_image(2 * n).unwrap(), 8).unwrap();
        let s = masked_settings();
        let mut fits = vec![false; n * n];
        for y in 6..16 {
            for x in 5..16 {
                fits[y * n + x] = true; // p1 and p3, not p2
            }
        }
        let with = |after: bool, fits_on: bool| super::super::mask::Masking {
            fits: fits_on.then(|| fits.clone()),
            fits_after_auto: after,
            ..masking(5.0)
        };
        let run = |mk: &super::super::mask::Masking| {
            let (single, _) =
                super::super::run_masked(&m, &beam, &s, None, None, Some(mk)).unwrap();
            let j = run_joined_masked(&[(&m, &beam)], 1, &[2.5], 1.0, None, &s, Some(mk)).unwrap();
            assert_eq!(single.model, j.model[0]);
            assert_eq!(single.residual, j.residual[0]);
            single.model
        };
        let before = run(&with(false, true));
        let after = run(&with(true, true));
        let auto_only = run(&with(false, false));
        assert_eq!(before[p2], 0.0, "phase 1 inside the FITS mask misses p2");
        assert!(after[p2] > 0.0, "the unmasked phase 1 cleans p2");
        assert!(after[p3] != 0.0, "phase 2 cleans inside the FITS mask too");
        assert_eq!(
            auto_only[p3], 0.0,
            "the automatic mask alone never reaches p3"
        );
        // Without the flag nothing changes from the masks as they were.
        assert_eq!(run(&with(true, false)), auto_only);
    }

    /// Pools of 1, 2 and 8 threads (issue #487's bit-for-bit tests).
    fn pools() -> Vec<rayon::ThreadPool> {
        [1, 2, 8]
            .iter()
            .map(|&t| {
                rayon::ThreadPoolBuilder::new()
                    .num_threads(t)
                    .build()
                    .unwrap()
            })
            .collect()
    }

    pub(super) fn xorshift(seed: u64) -> impl FnMut() -> f64 {
        let mut state = seed;
        move || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state >> 11) as f64 / (1u64 << 53) as f64 - 0.5
        }
    }

    fn bits(v: &[f64]) -> Vec<u64> {
        v.iter().map(|x| x.to_bits()).collect()
    }

    /// Issue #487: the fused step (every entry's map and the working map in
    /// one pass each, row bands over the threads) is the `2 kc` per-entry
    /// patch passes it replaced, bit for bit: maps, working map, tile
    /// bounds, stale flags, tile pixels, work counts and the next argmax,
    /// at 1, 2 and 8 threads, every SIMD level, lazy and eager tiles, with
    /// and without a mask, serial and banded, for unequal patches and picks
    /// at the corners, edges and inside.
    #[test]
    fn fused_step_is_the_per_entry_passes_bit_for_bit() {
        let n = 48;
        let m1 = measurement(5, 1.2e9, n, &[(10 * n + 12, 1.0)]);
        let m2 = measurement(9, 1.6e9, n, &[(30 * n + 7, 0.5)]);
        let (psf1, psf2) = (m1.psf_image(2 * n).unwrap(), m2.psf_image(2 * n).unwrap());
        let owned = [
            Beam::from_double(n, &psf1, 8).unwrap(),
            Beam::from_double(n, &psf2, 5).unwrap(),
            Beam::from_double(n, &psf1, 13).unwrap(),
            Beam::from_double(n, &psf2, 8).unwrap(),
            Beam::from_double(n, &psf2, 30).unwrap(),
        ];
        let beams: Vec<&Beam> = owned.iter().collect();
        let kc = beams.len();
        let a = [0.31, 0.07, 0.25, 0.19, 0.18];
        let mut next = xorshift(487);
        let r0: Vec<f64> = (0..n * n).map(|_| next()).collect();
        let maps0: Vec<Vec<f64>> = (0..kc)
            .map(|_| (0..n * n).map(|_| next()).collect())
            .collect();
        let mask: Vec<bool> = (0..n * n).map(|_| next() > -0.3).collect();
        let mut picks = vec![
            0,
            n - 1,
            n * n - 1,
            (n - 1) * n,
            (n / 2) * n + n / 2,
            3 * n + 40,
        ];
        picks.extend((0..6).map(|_| ((next() + 0.5) * (n * n) as f64) as usize % (n * n)));
        let steps: Vec<Vec<f64>> = picks
            .iter()
            .map(|_| (0..kc).map(|_| 0.2 * next()).collect())
            .collect();
        let mut cases = 0;
        for pool in pools() {
            for level in [Level::Scalar, Level::Avx2, Level::Avx512] {
                for lazy in [true, false] {
                    for masked in [false, true] {
                        for par_min in [0, usize::MAX, super::super::PATCH_PAR_MIN] {
                            pool.install(|| {
                                let new_work = || {
                                    let mut w = Working::new(r0.clone(), n, level, 8, lazy);
                                    if masked {
                                        w.set_mask(Some(&mask));
                                    }
                                    w
                                };
                                let (mut w_old, mut w_new) = (new_work(), new_work());
                                let (mut m_old, mut m_new) = (maps0.clone(), maps0.clone());
                                for (&p, values) in picks.iter().zip(&steps) {
                                    let coef: Vec<f64> =
                                        (0..kc).map(|k| a[k] * values[k]).collect();
                                    for k in 0..kc {
                                        subtract_patch(
                                            level,
                                            &mut m_old[k],
                                            n,
                                            beams[k],
                                            p,
                                            values[k],
                                        );
                                        w_old.subtract_patch(beams[k], p, coef[k]);
                                    }
                                    subtract_step(
                                        level, &mut m_new, &mut w_new, &beams, n, p, values, &coef,
                                        par_min,
                                    );
                                    assert_eq!(bits(&w_old.r), bits(&w_new.r));
                                    assert_eq!(bits(&w_old.upper), bits(&w_new.upper));
                                    assert_eq!(w_old.stale, w_new.stale);
                                    assert_eq!(w_old.pixel, w_new.pixel);
                                    assert_eq!(w_old.work, w_new.work);
                                    let (po, vo) = w_old.argmax();
                                    let (pn, vn) = w_new.argmax();
                                    assert_eq!((po, vo.to_bits()), (pn, vn.to_bits()));
                                    assert_eq!(w_old.work, w_new.work);
                                }
                                for (o, w) in m_old.iter().zip(&m_new) {
                                    assert_eq!(bits(o), bits(w));
                                }
                            });
                            cases += 1;
                        }
                    }
                }
            }
        }
        assert_eq!(cases, 3 * 3 * 2 * 2 * 3);
    }

    /// Issue #487: the delta written at the touched pixels only, into one
    /// buffer reused across resyncs and across cycles whose touched pixels
    /// are not a superset of the last cycle's, is the dense delta bit for
    /// bit, and the buffer is all zero again after each use.
    #[test]
    fn sparse_delta_is_the_dense_delta_across_cycles() {
        let (n, kc) = (40, 3);
        let mut next = xorshift(7);
        for pool in pools() {
            pool.install(|| {
                let mut models = Models::new(n * n, kc);
                let mut buffer: Vec<f64> = Vec::new();
                let mut dense = vec![1.0; n * n];
                for cycle in 0..3 {
                    let mut touched = Touched::new(n * n, kc);
                    // Each cycle a different stretch of pixels, some shared.
                    let lo = cycle * 300;
                    for step in 0..60 {
                        let p = lo + (((next() + 0.5) * 500.0) as usize % 500);
                        touched.note(p, &models);
                        for k in 0..kc {
                            // An exact cancellation now and then (-0.0 and 0.0 deltas).
                            let c = if step % 17 == 5 { 0.0 } else { next() };
                            models.add(k, p, c);
                        }
                        if step % 20 == 19 {
                            for k in 0..kc {
                                buffer.resize(n * n, 0.0);
                                touched.delta_into(k, &models, &mut buffer);
                                touched.delta_into_dense(k, &models, &mut dense);
                                assert_eq!(bits(&buffer), bits(&dense));
                                touched.clear(&mut buffer);
                                assert!(buffer.iter().all(|x| x.to_bits() == 0));
                            }
                        }
                    }
                }
            });
        }
    }

    /// Issue #487: the integrated model summed at the touched pixels is the
    /// dense entry-by-entry sum, bit for bit, signed zeros and exact
    /// cancellations included, at 1, 2 and 8 threads.
    #[test]
    fn sparse_integrated_model_is_the_dense_sum() {
        let (n, kc) = (40, 4);
        let a = [0.4, 0.1, 0.3, 0.2];
        let mut next = xorshift(11);
        let mut models = Models::new(n * n, kc);
        for step in 0..200 {
            let p = ((next() + 0.5) * (n * n) as f64) as usize % (n * n);
            for k in 0..kc {
                let c = match step % 13 {
                    3 => -0.0,
                    7 => 0.0,
                    _ => next(),
                };
                models.add(k, p, c);
                if step % 29 == 4 {
                    models.add(k, p, -models.get(k, p));
                }
            }
        }
        for pool in pools() {
            pool.install(|| {
                assert_eq!(
                    bits(&models.integrated(&a)),
                    bits(&models.integrated_dense(&a))
                );
            });
        }
    }

    /// Issue #487: a joined run large enough for the step's banded and
    /// parallel subtraction (four entries, ±64 patches at 128²) gives the
    /// same bits at 1, 2 and 8 threads, and the single-thread run takes the
    /// serial path.
    #[test]
    fn joined_run_is_the_same_at_1_2_and_8_threads() {
        let n = 128;
        let (p1, p2) = (40 * n + 50, 90 * n + 70);
        let i = measurement(11, 1.2e9, n, &[(p1, 1.0), (p2, 0.4)]);
        let q = measurement(11, 1.2e9, n, &[(p1, -0.3), (p2, 0.2)]);
        let u = measurement(12, 1.4e9, n, &[(p1, 0.1)]);
        let v = measurement(13, 1.4e9, n, &[(p2, 0.05)]);
        let b1 = Beam::from_double(n, &i.psf_image(2 * n).unwrap(), 64).unwrap();
        let b2 = Beam::from_double(n, &u.psf_image(2 * n).unwrap(), 64).unwrap();
        let pairs = [(&i, &b1), (&q, &b1), (&u, &b2), (&v, &b2)];
        let s = Settings {
            max_components: 300,
            ..settings()
        };
        let runs: Vec<Joined> = pools()
            .iter()
            .map(|pool| {
                pool.install(|| run_joined_pols(&pairs, 2, &[1.0, 2.0], 1.0, None, &s).unwrap())
            })
            .collect();
        assert!(runs[0].integrated.steps.len() > 20);
        for r in &runs[1..] {
            assert_eq!(bits(&runs[0].integrated.model), bits(&r.integrated.model));
            assert_eq!(
                bits(&runs[0].integrated.residual),
                bits(&r.integrated.residual)
            );
            for k in 0..pairs.len() {
                assert_eq!(bits(&runs[0].model[k]), bits(&r.model[k]));
                assert_eq!(bits(&runs[0].residual[k]), bits(&r.residual[k]));
            }
            assert_eq!(runs[0].integrated.work, r.integrated.work);
        }
    }

    /// Two channels of one sky with a spectral slope: the joined run finds
    /// both sources in both channels, the fitted values lie on one line of
    /// the channel frequencies, and the integrated residual falls below the
    /// threshold.
    #[test]
    fn two_channels_with_a_linear_fit() {
        let n = 32;
        let (p1, p2) = (10 * n + 12, 21 * n + 20);
        let lo = measurement(7, 1.0e9, n, &[(p1, 1.2), (p2, 0.5)]);
        let hi = measurement(8, 1.5e9, n, &[(p1, 0.8), (p2, 0.6)]);
        let b_lo = Beam::from_double(n, &lo.psf_image(2 * n).unwrap(), 8).unwrap();
        let b_hi = Beam::from_double(n, &hi.psf_image(2 * n).unwrap(), 8).unwrap();
        let fit = PolynomialFit::new(2, vec![1.0e9, 1.5e9], vec![1.0, 1.0]);
        let s = Settings {
            max_components: 2000,
            ..settings()
        };
        let j = run_joined(&[(&lo, &b_lo), (&hi, &b_hi)], &[1.0, 1.0], Some(&fit), &s).unwrap();
        assert_eq!(j.integrated.stop, StopReason::Threshold);
        let flux = |m: &[f64], p: usize| {
            let (x, y) = ((p % n) as isize, (p / n) as isize);
            let mut sum = 0.0;
            for dy in -2..=2 {
                for dx in -2..=2 {
                    sum += m[((y + dy) as usize) * n + (x + dx) as usize];
                }
            }
            sum
        };
        for (p, want_lo, want_hi) in [(p1, 1.2, 0.8), (p2, 0.5, 0.6)] {
            let (got_lo, got_hi) = (flux(&j.model[0], p), flux(&j.model[1], p));
            assert!((got_lo - want_lo).abs() < 0.02, "{got_lo} {want_lo}");
            assert!((got_hi - want_hi).abs() < 0.02, "{got_hi} {want_hi}");
        }
        // Two channels and two terms: every component is fitted exactly, so the
        // models of the two channels are each other's linear images.
        assert!(
            j.model[0]
                .iter()
                .zip(&j.model[1])
                .all(|(a, b)| (a == &0.0) == (b == &0.0))
        );
    }
}
