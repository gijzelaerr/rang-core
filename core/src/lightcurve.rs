// SPDX-License-Identifier: MIT
//! Forced photometry by the exact direct Fourier transform, for the residual
//! snapshot light curves of task TS-P1 (`research/ts-p1.md`, section 3).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! For each position (l, m), with n = sqrt(1 - l² - m²), the flux of one
//! interval is
//!
//! ```text
//! S = Σ w Re[I exp(-2πi (u l + v m + w (n - 1)) ν / c)] / Σ w
//! ```
//!
//! over the rows and channels given, in float64, with no division by n: the
//! value of a dirty image pixel at (l, m) with natural weighting, as WSClean
//! and the exact gridder (`divide_by_n = false`) make it, and the inverse of
//! the component predictor (`crate::predict`, positive Fourier phase). The
//! sums run over fixed blocks of rows in parallel and are added in block
//! order, so the result does not depend on the thread count.
//!
//! The phase factor is evaluated by `Method`: `Direct` takes `sin` and `cos`
//! at every sample; `Recurrence` (the default, issue #482) takes them at the
//! first channel of every `SEGMENT` channels and steps across the segment,
//! as `crate::predict` does (here with the step's factor taken once per row
//! and position on an evenly spaced band), within `RECURRENCE_TOLERANCE` of `Direct`
//! (`research/results/lc-phasor-482/README.md`).

use rayon::prelude::*;

/// Speed of light in m/s.
pub const SPEED_OF_LIGHT: f64 = 299_792_458.0;
/// Rows per block of the parallel sum (fixed: results are bit-identical at
/// any thread count).
const BLOCK_ROWS: usize = 64;

/// How the phase factor `exp(-2πi (u l + v m + w (n - 1)) ν / c)` is
/// evaluated across the channels of one row and position.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Method {
    /// `sin` and `cos` at every sample: the kernels as they were before
    /// issue #482's recurrence, bit for bit.
    Direct,
    /// `sin` and `cos` at the first channel of every `SEGMENT` channels (the
    /// same expression as `Direct`, so those channels agree bit for bit),
    /// then `z(ν + dν) = z(ν) exp(i φ dν)` across the segment, within
    /// `RECURRENCE_TOLERANCE` of `Direct`. Terms are added to every sum in
    /// `Direct`'s order, so only the phase factor differs.
    Recurrence,
}

impl Method {
    /// `SNEL_LIGHTCURVE_METHOD`: `direct` selects `Direct`; unset, empty or
    /// `recurrence` selects `Recurrence`.
    pub fn from_env() -> Result<Self, String> {
        match crate::legacy::var("SNEL_LIGHTCURVE_METHOD").as_deref() {
            Err(_) | Ok("") | Ok("recurrence") => Ok(Method::Recurrence),
            Ok("direct") => Ok(Method::Direct),
            Ok(_) => Err("SNEL_LIGHTCURVE_METHOD must be direct or recurrence".into()),
        }
    }
}

/// Channels per recurrence segment (`crate::predict::SEGMENT`'s value): the
/// re-seeding interval. Each segment starts from a direct `sin_cos`, and a
/// channel's factor is then at most `LANES - 1 + SEGMENT / LANES - 1`
/// complex products from it. Segments start at fixed channel indices, so
/// the result does not depend on blocks or threads.
pub const SEGMENT: usize = 64;

/// Interleaved recurrence chains per segment (`SEGMENT` is a multiple):
/// each steps `LANES` channels at a time, so the products pipeline and a
/// chain holds at most `SEGMENT / LANES` products after the seeds.
const LANES: usize = 8;

/// The tolerance of `Recurrence` against `Direct`, for every sum:
/// `|S_rec - S_dir| <= RECURRENCE_TOLERANCE * Σ w |V| / Σ w`, the weighted
/// mean amplitude of the sum's samples (frozen in
/// `research/results/lc-phasor-482/README.md` before the code; 30 to 60
/// times below the rounding of one float32 visibility). Measured: the
/// phase factor itself within 5e-13 at phases to 1,400 rad, the sums within
/// 7e-15 of that amplitude on real data.
pub const RECURRENCE_TOLERANCE: f64 = 1e-9;

/// The phase error, in radians, a segment may take from channels that are
/// not exactly evenly spaced; a segment above it is evaluated directly for
/// that row and position (`crate::predict::PHASE_SLACK`'s value).
pub const PHASE_SLACK: f64 = 1e-11;

/// One fixed channel segment of the phase scale `-2π ν / c`: its channels,
/// the even step it is walked with, and the largest departure of its
/// channels from that grid. The step is the band's (first to last channel
/// over the channel count) where the segment follows it to within the
/// rounding of the scale values (4 ulp), so an evenly spaced band has one
/// step and the step's phase factor is taken once per row and position;
/// otherwise the segment's own (its first to its last channel).
struct Segment {
    start: usize,
    end: usize,
    step: f64,
    departure: f64,
}

fn segments(scale: &[f64], length: usize) -> Vec<Segment> {
    let nchan = scale.len();
    let band = if nchan > 1 {
        (scale[nchan - 1] - scale[0]) / (nchan - 1) as f64
    } else {
        0.0
    };
    (0..nchan)
        .step_by(length)
        .map(|start| {
            let end = (start + length).min(nchan);
            let departure = |step: f64| {
                (start..end)
                    .map(|j| (scale[j] - (scale[start] + (j - start) as f64 * step)).abs())
                    .fold(0.0, f64::max)
            };
            let rounding = 4.0 * f64::EPSILON * scale[start].abs().max(scale[end - 1].abs());
            let (step, departure) = if departure(band) <= rounding {
                (band, departure(band))
            } else {
                let own = if end - start > 1 {
                    (scale[end - 1] - scale[start]) / (end - 1 - start) as f64
                } else {
                    0.0
                };
                (own, departure(own))
            };
            Segment {
                start,
                end,
                step,
                departure,
            }
        })
        .collect()
}

/// The arguments of one kernel call after validation: `scale` is
/// `-2π ν / c` per channel and `nm1` is `n - 1` per position.
struct Inputs<'a> {
    uvw: &'a [f64],
    scale: &'a [f64],
    vis: &'a [f32],
    weight: &'a [f32],
    lm: &'a [f64],
    nm1: &'a [f64],
}

/// The phase factor of one step and of `LANES` steps for one row and
/// position, kept from segment to segment while the step is the same.
#[derive(Clone, Copy)]
struct Step {
    /// The bits of the step it was taken for (`None`: not taken yet).
    of: Option<u64>,
    one: (f64, f64),
    lanes: (f64, f64),
}

impl Step {
    const NONE: Step = Step {
        of: None,
        one: (1.0, 0.0),
        lanes: (1.0, 0.0),
    };

    /// (re, im) of `exp(i base step)` and of its `LANES`-th power (by three
    /// squarings).
    #[inline]
    fn get(&mut self, base: f64, step: f64) -> ((f64, f64), (f64, f64)) {
        if self.of != Some(step.to_bits()) {
            let (si, sr) = (base * step).sin_cos();
            let square = |(r, i): (f64, f64)| (r * r - i * i, 2.0 * r * i);
            self.of = Some(step.to_bits());
            self.one = (sr, si);
            self.lanes = square(square(square((sr, si))));
        }
        (self.one, self.lanes)
    }
}

/// `cos` and `sin` of `scale[c] * base` for the channels of `seg`, into
/// `cos[..n]` and `sin[..n]`: by recurrence from the first channel's direct
/// value, or directly when the segment's channels are not evenly spaced
/// within `PHASE_SLACK` for this `base` (or anything is not finite).
#[inline]
fn segment_phasors(
    scale: &[f64],
    seg: &Segment,
    base: f64,
    step: &mut Step,
    cos: &mut [f64],
    sin: &mut [f64],
) {
    let nu = &scale[seg.start..seg.end];
    let n = nu.len();
    let (cos, sin) = (&mut cos[..n], &mut sin[..n]);
    // False for a NaN product (a non-finite coordinate or frequency), which
    // goes the direct way, as `Direct` would treat it.
    let even = base.abs() * seg.departure <= PHASE_SLACK;
    if !even {
        for ((c, s), sc) in cos.iter_mut().zip(sin.iter_mut()).zip(nu) {
            (*s, *c) = (sc * base).sin_cos();
        }
        return;
    }
    // LANES independent chains (channels j, j + 1, ...), each stepping LANES
    // channels, so the products pipeline (`predict_block_recurrence`).
    let ((sr, si), (snr, sni)) = step.get(base, seg.step);
    let (mut zr, mut zi) = ([0.0; LANES], [0.0; LANES]);
    (zi[0], zr[0]) = (nu[0] * base).sin_cos();
    for k in 1..LANES {
        zr[k] = zr[k - 1] * sr - zi[k - 1] * si;
        zi[k] = zr[k - 1] * si + zi[k - 1] * sr;
    }
    let (cos_full, cos_tail) = cos.as_chunks_mut::<LANES>();
    let (sin_full, sin_tail) = sin.as_chunks_mut::<LANES>();
    for (c, s) in cos_full.iter_mut().zip(sin_full) {
        *c = zr;
        *s = zi;
        for k in 0..LANES {
            let r = zr[k] * snr - zi[k] * sni;
            zi[k] = zr[k] * sni + zi[k] * snr;
            zr[k] = r;
        }
    }
    // The last `n mod LANES` channels, from copies: an index that varies at
    // run time into `zr` and `zi` themselves would keep both in memory in
    // the loop above (issue #445).
    let (tr, ti) = (zr, zi);
    for (k, (c, s)) in cos_tail.iter_mut().zip(sin_tail).enumerate() {
        (*c, *s) = (tr[k], ti[k]);
    }
}

/// The full-band and (with `groups` > 0) per-group sums of `Recurrence`, in
/// segments of `length` channels. Each sum receives its terms in `Direct`'s
/// order: rows in fixed blocks, channels ascending, blocks in block order.
/// Per row and segment the samples are copied to float64 once, a sample
/// without weight as zeros: its term is then a zero, which leaves a sum's
/// bits as they are (a sum that starts at +0.0 is never -0.0), so a flagged
/// NaN never enters the arithmetic and no branch is needed per position.
fn recurrence_sums(
    inp: &Inputs,
    groups: usize,
    length: usize,
) -> Result<(DftSums, GroupedSums), String> {
    let nchan = inp.scale.len();
    let nrow = inp.uvw.len() / 3;
    let nsrc = inp.nm1.len();
    let segs = segments(inp.scale, length);
    // Channels per group and each channel's group; without groups
    // (`groups` = 0) neither is used.
    let per = nchan.checked_div(groups).unwrap_or(0);
    let group_of: Vec<usize> = match nchan.checked_div(groups) {
        Some(per) => (0..nchan).map(|c| c / per).collect(),
        None => Vec::new(),
    };
    let empty = || {
        (
            DftSums {
                numerator: vec![0.0; nsrc],
                weight_sum: 0.0,
                samples: 0,
            },
            GroupedSums {
                groups,
                numerator: vec![0.0; nsrc * groups],
                weight_sum: vec![0.0; groups],
                samples: vec![0; groups],
            },
        )
    };
    let blocks: Vec<Result<(DftSums, GroupedSums), String>> = (0..nrow.div_ceil(BLOCK_ROWS))
        .into_par_iter()
        .map(|b| {
            let (mut full, mut grouped) = empty();
            let mut base = vec![0.0; nsrc];
            let (mut wt, mut re, mut im) =
                (vec![0.0; length], vec![0.0; length], vec![0.0; length]);
            let (mut cos, mut sin) = (vec![0.0; length], vec![0.0; length]);
            let mut steps = vec![Step::NONE; nsrc];
            for r in b * BLOCK_ROWS..((b + 1) * BLOCK_ROWS).min(nrow) {
                let (u, v, w) = (inp.uvw[3 * r], inp.uvw[3 * r + 1], inp.uvw[3 * r + 2]);
                for (s, x) in base.iter_mut().enumerate() {
                    *x = u * inp.lm[2 * s] + v * inp.lm[2 * s + 1] + w * inp.nm1[s];
                }
                steps.fill(Step::NONE);
                for seg in &segs {
                    let n = seg.end - seg.start;
                    let mut any = false;
                    for j in 0..n {
                        let c = seg.start + j;
                        let k = r * nchan + c;
                        let x = inp.weight[k] as f64;
                        if x == 0.0 {
                            (wt[j], re[j], im[j]) = (0.0, 0.0, 0.0);
                            continue;
                        }
                        let (a, b) = (inp.vis[2 * k] as f64, inp.vis[2 * k + 1] as f64);
                        if !(a.is_finite() && b.is_finite() && x.is_finite()) {
                            return Err(format!("row {r} channel {c}: non-finite sample"));
                        }
                        (wt[j], re[j], im[j]) = (x, a, b);
                        any = true;
                        full.weight_sum += x;
                        full.samples += 1;
                        if groups > 0 {
                            grouped.weight_sum[group_of[c]] += x;
                            grouped.samples[group_of[c]] += 1;
                        }
                    }
                    if !any {
                        continue;
                    }
                    for (s, &phase) in base.iter().enumerate() {
                        segment_phasors(inp.scale, seg, phase, &mut steps[s], &mut cos, &mut sin);
                        let (cos, sin) = (&cos[..n], &sin[..n]);
                        let (wt, re, im) = (&wt[..n], &re[..n], &im[..n]);
                        let mut acc = full.numerator[s];
                        if groups > 0 {
                            let gsum = &mut grouped.numerator[s * groups..(s + 1) * groups];
                            // One run of channels per group, its sum in a
                            // register: the same additions in the same
                            // order, without a store per sample.
                            let mut j = 0;
                            while j < n {
                                let g = group_of[seg.start + j];
                                let end = n.min((g + 1) * per - seg.start);
                                let mut group = gsum[g];
                                for j in j..end {
                                    let term = wt[j] * (re[j] * cos[j] - im[j] * sin[j]);
                                    acc += term;
                                    group += term;
                                }
                                gsum[g] = group;
                                j = end;
                            }
                        } else {
                            for j in 0..n {
                                acc += wt[j] * (re[j] * cos[j] - im[j] * sin[j]);
                            }
                        }
                        full.numerator[s] = acc;
                    }
                }
            }
            Ok((full, grouped))
        })
        .collect();
    let (mut full, mut grouped) = empty();
    for block in blocks {
        let (f, g) = block?;
        for (t, n) in full.numerator.iter_mut().zip(&f.numerator) {
            *t += n;
        }
        full.weight_sum += f.weight_sum;
        full.samples += f.samples;
        for (t, n) in grouped.numerator.iter_mut().zip(&g.numerator) {
            *t += n;
        }
        for (t, n) in grouped.weight_sum.iter_mut().zip(&g.weight_sum) {
            *t += n;
        }
        for (t, n) in grouped.samples.iter_mut().zip(&g.samples) {
            *t += n;
        }
    }
    Ok((full, grouped))
}

/// The sums of one interval: `numerator[s] = Σ w Re[...]` per position, the
/// weight sum and the count of samples with a nonzero weight.
#[derive(Clone, Debug, PartialEq)]
pub struct DftSums {
    pub numerator: Vec<f64>,
    pub weight_sum: f64,
    pub samples: u64,
}

impl DftSums {
    /// The fluxes `numerator / weight_sum` (NaN when no sample has weight).
    pub fn fluxes(&self) -> Vec<f64> {
        self.numerator
            .iter()
            .map(|n| {
                if self.weight_sum > 0.0 {
                    n / self.weight_sum
                } else {
                    f64::NAN
                }
            })
            .collect()
    }
}

/// The DFT sums of `nrow` rows: `uvw` (nrow × 3, metres), `freq` (nchan, Hz),
/// `vis` (nrow × nchan complex, interleaved re, im), `weight` (nrow × nchan;
/// zero for a flagged or unselected sample) and `lm` (nsrc × 2, direction
/// cosines). A non-finite visibility with a nonzero weight is an error.
/// The phase factor is evaluated by `Method::from_env`.
pub fn dft_sums(
    uvw: &[f64],
    freq: &[f64],
    vis: &[f32],
    weight: &[f32],
    lm: &[f64],
) -> Result<DftSums, String> {
    dft_sums_method(uvw, freq, vis, weight, lm, Method::from_env()?)
}

/// `dft_sums` with the phase factor by `method`.
pub fn dft_sums_method(
    uvw: &[f64],
    freq: &[f64],
    vis: &[f32],
    weight: &[f32],
    lm: &[f64],
    method: Method,
) -> Result<DftSums, String> {
    let nchan = freq.len();
    if !uvw.len().is_multiple_of(3) {
        return Err("uvw must hold nrow × 3 values".into());
    }
    let nrow = uvw.len() / 3;
    if vis.len() != 2 * nrow * nchan || weight.len() != nrow * nchan {
        return Err(format!(
            "vis must hold 2 × {nrow} × {nchan} and weight {nrow} × {nchan} values"
        ));
    }
    if !lm.len().is_multiple_of(2) {
        return Err("lm must hold nsrc × 2 values".into());
    }
    let nsrc = lm.len() / 2;
    let mut nm1 = Vec::with_capacity(nsrc);
    for s in 0..nsrc {
        let (l, m) = (lm[2 * s], lm[2 * s + 1]);
        let r2 = l * l + m * m;
        if !(l.is_finite() && m.is_finite()) || r2 >= 1.0 {
            return Err(format!("position {s}: l² + m² must be below one"));
        }
        // n - 1 without cancellation.
        nm1.push(-r2 / ((1.0 - r2).sqrt() + 1.0));
    }
    let scale: Vec<f64> = freq
        .iter()
        .map(|f| -2.0 * std::f64::consts::PI * f / SPEED_OF_LIGHT)
        .collect();
    if method == Method::Recurrence {
        let inp = Inputs {
            uvw,
            scale: &scale,
            vis,
            weight,
            lm,
            nm1: &nm1,
        };
        return recurrence_sums(&inp, 0, SEGMENT).map(|sums| sums.0);
    }
    let blocks: Vec<Result<DftSums, String>> = (0..nrow.div_ceil(BLOCK_ROWS))
        .into_par_iter()
        .map(|b| {
            let mut out = DftSums {
                numerator: vec![0.0; nsrc],
                weight_sum: 0.0,
                samples: 0,
            };
            for r in b * BLOCK_ROWS..((b + 1) * BLOCK_ROWS).min(nrow) {
                let (u, v, w) = (uvw[3 * r], uvw[3 * r + 1], uvw[3 * r + 2]);
                let base: Vec<f64> = (0..nsrc)
                    .map(|s| u * lm[2 * s] + v * lm[2 * s + 1] + w * nm1[s])
                    .collect();
                for (c, sc) in scale.iter().enumerate() {
                    let k = r * nchan + c;
                    let wt = weight[k] as f64;
                    if wt == 0.0 {
                        continue;
                    }
                    let (re, im) = (vis[2 * k] as f64, vis[2 * k + 1] as f64);
                    if !(re.is_finite() && im.is_finite() && wt.is_finite()) {
                        return Err(format!("row {r} channel {c}: non-finite sample"));
                    }
                    out.weight_sum += wt;
                    out.samples += 1;
                    for (s, b) in base.iter().enumerate() {
                        let (sin, cos) = (sc * b).sin_cos();
                        out.numerator[s] += wt * (re * cos - im * sin);
                    }
                }
            }
            Ok(out)
        })
        .collect();
    let mut total = DftSums {
        numerator: vec![0.0; nsrc],
        weight_sum: 0.0,
        samples: 0,
    };
    for block in blocks {
        let block = block?;
        for (t, n) in total.numerator.iter_mut().zip(&block.numerator) {
            *t += n;
        }
        total.weight_sum += block.weight_sum;
        total.samples += block.samples;
    }
    Ok(total)
}

/// The DFT sums of one interval per channel group (task TS-P2,
/// `research/ts-p2.md` section 2): `numerator[s * groups + g]` per position s
/// and group g, `weight_sum[g]` and `samples[g]`. Group g holds the channels
/// g·K to (g + 1)·K − 1, K = nchan / groups (`groups` must divide nchan).
#[derive(Clone, Debug, PartialEq)]
pub struct GroupedSums {
    pub groups: usize,
    pub numerator: Vec<f64>,
    pub weight_sum: Vec<f64>,
    pub samples: Vec<u64>,
}

impl GroupedSums {
    /// `(nsrc × groups)` fluxes, row-major by position (NaN where a group has
    /// no weighted sample).
    pub fn fluxes(&self) -> Vec<f64> {
        self.numerator
            .iter()
            .enumerate()
            .map(|(k, n)| {
                let w = self.weight_sum[k % self.groups];
                if w > 0.0 { n / w } else { f64::NAN }
            })
            .collect()
    }
}

/// `dft_sums` per channel group: the same arguments plus `groups`, the sums
/// over fixed blocks of rows in parallel, added in block order (bit-identical
/// at any thread count). `dft_sums` itself is unchanged, so P1's outputs do
/// not move.
pub fn dft_sums_grouped(
    uvw: &[f64],
    freq: &[f64],
    vis: &[f32],
    weight: &[f32],
    lm: &[f64],
    groups: usize,
) -> Result<GroupedSums, String> {
    dft_sums_grouped_method(uvw, freq, vis, weight, lm, groups, Method::from_env()?)
}

/// `dft_sums_grouped` with the phase factor by `method`.
pub fn dft_sums_grouped_method(
    uvw: &[f64],
    freq: &[f64],
    vis: &[f32],
    weight: &[f32],
    lm: &[f64],
    groups: usize,
    method: Method,
) -> Result<GroupedSums, String> {
    let nchan = freq.len();
    if groups == 0 || nchan == 0 || !nchan.is_multiple_of(groups) {
        return Err(format!(
            "channel groups ({groups}) must divide the channels ({nchan})"
        ));
    }
    if !uvw.len().is_multiple_of(3) {
        return Err("uvw must hold nrow × 3 values".into());
    }
    let nrow = uvw.len() / 3;
    if vis.len() != 2 * nrow * nchan || weight.len() != nrow * nchan {
        return Err(format!(
            "vis must hold 2 × {nrow} × {nchan} and weight {nrow} × {nchan} values"
        ));
    }
    if !lm.len().is_multiple_of(2) {
        return Err("lm must hold nsrc × 2 values".into());
    }
    let nsrc = lm.len() / 2;
    let per = nchan / groups;
    let mut nm1 = Vec::with_capacity(nsrc);
    for s in 0..nsrc {
        let (l, m) = (lm[2 * s], lm[2 * s + 1]);
        let r2 = l * l + m * m;
        if !(l.is_finite() && m.is_finite()) || r2 >= 1.0 {
            return Err(format!("position {s}: l² + m² must be below one"));
        }
        nm1.push(-r2 / ((1.0 - r2).sqrt() + 1.0));
    }
    let scale: Vec<f64> = freq
        .iter()
        .map(|f| -2.0 * std::f64::consts::PI * f / SPEED_OF_LIGHT)
        .collect();
    if method == Method::Recurrence {
        let inp = Inputs {
            uvw,
            scale: &scale,
            vis,
            weight,
            lm,
            nm1: &nm1,
        };
        return recurrence_sums(&inp, groups, SEGMENT).map(|sums| sums.1);
    }
    let empty = || GroupedSums {
        groups,
        numerator: vec![0.0; nsrc * groups],
        weight_sum: vec![0.0; groups],
        samples: vec![0; groups],
    };
    let blocks: Vec<Result<GroupedSums, String>> = (0..nrow.div_ceil(BLOCK_ROWS))
        .into_par_iter()
        .map(|b| {
            let mut out = empty();
            for r in b * BLOCK_ROWS..((b + 1) * BLOCK_ROWS).min(nrow) {
                let (u, v, w) = (uvw[3 * r], uvw[3 * r + 1], uvw[3 * r + 2]);
                let base: Vec<f64> = (0..nsrc)
                    .map(|s| u * lm[2 * s] + v * lm[2 * s + 1] + w * nm1[s])
                    .collect();
                for (c, sc) in scale.iter().enumerate() {
                    let k = r * nchan + c;
                    let wt = weight[k] as f64;
                    if wt == 0.0 {
                        continue;
                    }
                    let (re, im) = (vis[2 * k] as f64, vis[2 * k + 1] as f64);
                    if !(re.is_finite() && im.is_finite() && wt.is_finite()) {
                        return Err(format!("row {r} channel {c}: non-finite sample"));
                    }
                    let g = c / per;
                    out.weight_sum[g] += wt;
                    out.samples[g] += 1;
                    for (s, b) in base.iter().enumerate() {
                        let (sin, cos) = (sc * b).sin_cos();
                        out.numerator[s * groups + g] += wt * (re * cos - im * sin);
                    }
                }
            }
            Ok(out)
        })
        .collect();
    let mut total = empty();
    for block in blocks {
        let block = block?;
        for (t, n) in total.numerator.iter_mut().zip(&block.numerator) {
            *t += n;
        }
        for (t, n) in total.weight_sum.iter_mut().zip(&block.weight_sum) {
            *t += n;
        }
        for (t, n) in total.samples.iter_mut().zip(&block.samples) {
            *t += n;
        }
    }
    Ok(total)
}

/// `dft_sums` and `dft_sums_grouped` of one interval in one pass (issue
/// #482): each sample's phase factor is evaluated once and its term added to
/// the full-band sum and to its group's sum, each in the order its own
/// kernel adds it (rows in fixed blocks, channels ascending, blocks added in
/// block order). Both results are therefore bit-identical to the two
/// separate kernels at any thread count; the full-band sums are never formed
/// from the group sums, which would round differently.
pub fn dft_sums_with_groups(
    uvw: &[f64],
    freq: &[f64],
    vis: &[f32],
    weight: &[f32],
    lm: &[f64],
    groups: usize,
) -> Result<(DftSums, GroupedSums), String> {
    dft_sums_with_groups_method(uvw, freq, vis, weight, lm, groups, Method::from_env()?)
}

/// `dft_sums_with_groups` with the phase factor by `method`.
pub fn dft_sums_with_groups_method(
    uvw: &[f64],
    freq: &[f64],
    vis: &[f32],
    weight: &[f32],
    lm: &[f64],
    groups: usize,
    method: Method,
) -> Result<(DftSums, GroupedSums), String> {
    let nchan = freq.len();
    if groups == 0 || nchan == 0 || !nchan.is_multiple_of(groups) {
        return Err(format!(
            "channel groups ({groups}) must divide the channels ({nchan})"
        ));
    }
    if !uvw.len().is_multiple_of(3) {
        return Err("uvw must hold nrow × 3 values".into());
    }
    let nrow = uvw.len() / 3;
    if vis.len() != 2 * nrow * nchan || weight.len() != nrow * nchan {
        return Err(format!(
            "vis must hold 2 × {nrow} × {nchan} and weight {nrow} × {nchan} values"
        ));
    }
    if !lm.len().is_multiple_of(2) {
        return Err("lm must hold nsrc × 2 values".into());
    }
    let nsrc = lm.len() / 2;
    let per = nchan / groups;
    let mut nm1 = Vec::with_capacity(nsrc);
    for s in 0..nsrc {
        let (l, m) = (lm[2 * s], lm[2 * s + 1]);
        let r2 = l * l + m * m;
        if !(l.is_finite() && m.is_finite()) || r2 >= 1.0 {
            return Err(format!("position {s}: l² + m² must be below one"));
        }
        nm1.push(-r2 / ((1.0 - r2).sqrt() + 1.0));
    }
    let scale: Vec<f64> = freq
        .iter()
        .map(|f| -2.0 * std::f64::consts::PI * f / SPEED_OF_LIGHT)
        .collect();
    if method == Method::Recurrence {
        let inp = Inputs {
            uvw,
            scale: &scale,
            vis,
            weight,
            lm,
            nm1: &nm1,
        };
        return recurrence_sums(&inp, groups, SEGMENT);
    }
    let empty = || {
        (
            DftSums {
                numerator: vec![0.0; nsrc],
                weight_sum: 0.0,
                samples: 0,
            },
            GroupedSums {
                groups,
                numerator: vec![0.0; nsrc * groups],
                weight_sum: vec![0.0; groups],
                samples: vec![0; groups],
            },
        )
    };
    let blocks: Vec<Result<(DftSums, GroupedSums), String>> = (0..nrow.div_ceil(BLOCK_ROWS))
        .into_par_iter()
        .map(|b| {
            let (mut full, mut grouped) = empty();
            for r in b * BLOCK_ROWS..((b + 1) * BLOCK_ROWS).min(nrow) {
                let (u, v, w) = (uvw[3 * r], uvw[3 * r + 1], uvw[3 * r + 2]);
                let base: Vec<f64> = (0..nsrc)
                    .map(|s| u * lm[2 * s] + v * lm[2 * s + 1] + w * nm1[s])
                    .collect();
                for (c, sc) in scale.iter().enumerate() {
                    let k = r * nchan + c;
                    let wt = weight[k] as f64;
                    if wt == 0.0 {
                        continue;
                    }
                    let (re, im) = (vis[2 * k] as f64, vis[2 * k + 1] as f64);
                    if !(re.is_finite() && im.is_finite() && wt.is_finite()) {
                        return Err(format!("row {r} channel {c}: non-finite sample"));
                    }
                    let g = c / per;
                    full.weight_sum += wt;
                    full.samples += 1;
                    grouped.weight_sum[g] += wt;
                    grouped.samples[g] += 1;
                    for (s, b) in base.iter().enumerate() {
                        let (sin, cos) = (sc * b).sin_cos();
                        let term = wt * (re * cos - im * sin);
                        full.numerator[s] += term;
                        grouped.numerator[s * groups + g] += term;
                    }
                }
            }
            Ok((full, grouped))
        })
        .collect();
    let (mut full, mut grouped) = empty();
    for block in blocks {
        let (f, g) = block?;
        for (t, n) in full.numerator.iter_mut().zip(&f.numerator) {
            *t += n;
        }
        full.weight_sum += f.weight_sum;
        full.samples += f.samples;
        for (t, n) in grouped.numerator.iter_mut().zip(&g.numerator) {
            *t += n;
        }
        for (t, n) in grouped.weight_sum.iter_mut().zip(&g.weight_sum) {
            *t += n;
        }
        for (t, n) in grouped.samples.iter_mut().zip(&g.samples) {
            *t += n;
        }
    }
    Ok((full, grouped))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Issue #482: the one-pass kernel against the two separate kernels (the
    /// old path), bit for bit, at 1, 2 and 8 threads.
    #[test]
    fn one_pass_sums_equal_the_two_kernels_bit_for_bit_at_1_2_and_8_threads() {
        let nrow = 1000 + 37; // not a multiple of the 64-row block
        let nchan = 24;
        let freq: Vec<f64> = (0..nchan).map(|k| 0.58e9 + 0.53e6 * k as f64).collect();
        let uvw = uvw(nrow);
        let vis: Vec<f32> = (0..2 * nrow * nchan)
            .map(|k| ((k * 7919) % 1009) as f32 * 1e-3 - 0.5)
            .collect();
        let mut weight: Vec<f32> = (0..nrow * nchan)
            .map(|k| 0.25 + ((k * 31) % 17) as f32 * 0.37)
            .collect();
        for k in (0..weight.len()).step_by(7) {
            weight[k] = 0.0;
        }
        for c in 0..nchan {
            weight[5 * nchan + c] = 0.0; // a row without weight
        }
        let lm = [0.01, 0.002, -0.003, 0.004, 0.0, 0.0];
        let pool = |n| {
            rayon::ThreadPoolBuilder::new()
                .num_threads(n)
                .build()
                .unwrap()
        };
        for groups in [1, 3, 8, 24] {
            let old = pool(1).install(|| {
                (
                    dft_sums(&uvw, &freq, &vis, &weight, &lm).unwrap(),
                    dft_sums_grouped(&uvw, &freq, &vis, &weight, &lm, groups).unwrap(),
                )
            });
            for threads in [1, 2, 8] {
                let new = pool(threads).install(|| {
                    dft_sums_with_groups(&uvw, &freq, &vis, &weight, &lm, groups).unwrap()
                });
                let bits = |v: &[f64]| v.iter().map(|x| x.to_bits()).collect::<Vec<_>>();
                assert_eq!(bits(&new.0.numerator), bits(&old.0.numerator));
                assert_eq!(new.0.weight_sum.to_bits(), old.0.weight_sum.to_bits());
                assert_eq!(new.0.samples, old.0.samples);
                assert_eq!(bits(&new.1.numerator), bits(&old.1.numerator));
                assert_eq!(bits(&new.1.weight_sum), bits(&old.1.weight_sum));
                assert_eq!(new.1.samples, old.1.samples);
                // The old kernels at this thread count, too.
                let again = pool(threads).install(|| {
                    (
                        dft_sums(&uvw, &freq, &vis, &weight, &lm).unwrap(),
                        dft_sums_grouped(&uvw, &freq, &vis, &weight, &lm, groups).unwrap(),
                    )
                });
                assert_eq!(again, old);
            }
        }
    }

    /// The case of the recurrence tests: `nrow` rows of up to 3 km, an even
    /// UHF grid of `nchan` channels, weights with zeros (every 7th sample, a
    /// whole row, the middle of a segment) and a NaN under a zero weight.
    fn recurrence_case(nrow: usize, nchan: usize) -> (Vec<f64>, Vec<f64>, Vec<f32>, Vec<f32>) {
        let freq: Vec<f64> = (0..nchan)
            .map(|k| 544e6 + 544e6 / 1024.0 * k as f64)
            .collect();
        let uvw = uvw(nrow);
        let mut vis: Vec<f32> = (0..2 * nrow * nchan)
            .map(|k| ((k * 7919) % 1009) as f32 * 1e-3 - 0.5)
            .collect();
        let mut weight: Vec<f32> = (0..nrow * nchan)
            .map(|k| 0.25 + ((k * 31) % 17) as f32 * 0.37)
            .collect();
        for k in (0..weight.len()).step_by(7) {
            weight[k] = 0.0;
        }
        for c in 0..nchan {
            weight[5 * nchan + c] = 0.0; // a row without weight
        }
        for c in nchan / 3..nchan / 2 {
            weight[9 * nchan + c] = 0.0; // a run inside a row
        }
        vis[2 * 7] = f32::NAN; // sample 7 has no weight
        vis[2 * (5 * nchan) + 1] = f32::INFINITY;
        (uvw, freq, vis, weight)
    }

    /// Positions out to 0.02 rad (phases above 1,000 rad at 3 km).
    const RECURRENCE_LM: [f64; 8] = [0.01, 0.002, -0.003, 0.004, 0.0, 0.0, 0.02, -0.015];

    /// `Σ w |V| / Σ w` of the full band and of each of `groups` groups: the
    /// scale of `RECURRENCE_TOLERANCE`.
    fn amplitudes(vis: &[f32], weight: &[f32], nchan: usize, groups: usize) -> (f64, Vec<f64>) {
        let per = nchan / groups;
        let (mut num, mut den) = (vec![0.0; groups], vec![0.0; groups]);
        for (k, &w) in weight.iter().enumerate() {
            if w != 0.0 {
                let g = (k % nchan) / per;
                num[g] += w as f64 * (vis[2 * k] as f64).hypot(vis[2 * k + 1] as f64);
                den[g] += w as f64;
            }
        }
        let full = num.iter().sum::<f64>() / den.iter().sum::<f64>();
        (full, num.iter().zip(&den).map(|(n, d)| n / d).collect())
    }

    /// The largest `|S_a - S_b| / A` over the full-band and group sums.
    fn worst(a: &(DftSums, GroupedSums), b: &(DftSums, GroupedSums), amp: &(f64, Vec<f64>)) -> f64 {
        let groups = a.1.groups;
        let mut worst: f64 = 0.0;
        for (x, y) in a.0.numerator.iter().zip(&b.0.numerator) {
            worst = worst.max((x - y).abs() / a.0.weight_sum / amp.0);
        }
        for (k, (x, y)) in a.1.numerator.iter().zip(&b.1.numerator).enumerate() {
            let g = k % groups;
            worst = worst.max((x - y).abs() / a.1.weight_sum[g] / amp.1[g]);
        }
        worst
    }

    fn bits(s: &(DftSums, GroupedSums)) -> Vec<u64> {
        (s.0.numerator.iter())
            .chain(&s.1.numerator)
            .chain(&s.1.weight_sum)
            .map(|x| x.to_bits())
            .chain([s.0.weight_sum.to_bits(), s.0.samples])
            .chain(s.1.samples.iter().copied())
            .collect()
    }

    /// Issue #482, the recurrence: within `RECURRENCE_TOLERANCE` of `Direct`
    /// for channel counts of one channel, one segment, segments with a tail
    /// and many segments; weight sums and sample counts bit for bit; the
    /// three kernels one result; the same bits at 1, 2 and 8 threads.
    #[test]
    fn recurrence_within_tolerance_of_direct_and_thread_independent() {
        let nrow = 300 + 37;
        let pool = |n| {
            rayon::ThreadPoolBuilder::new()
                .num_threads(n)
                .build()
                .unwrap()
        };
        for (nchan, groups) in [
            (1, 1),
            (3, 3),
            (24, 4),
            (64, 4),
            (65, 5),
            (130, 2),
            (1024, 16),
        ] {
            let (uvw, freq, vis, weight) = recurrence_case(nrow, nchan);
            let lm = RECURRENCE_LM;
            let run = |m| dft_sums_with_groups_method(&uvw, &freq, &vis, &weight, &lm, groups, m);
            let direct = run(Method::Direct).unwrap();
            let rec = pool(1).install(|| run(Method::Recurrence).unwrap());
            assert_eq!(rec.0.weight_sum.to_bits(), direct.0.weight_sum.to_bits());
            assert_eq!(rec.0.samples, direct.0.samples);
            assert_eq!(rec.1.samples, direct.1.samples);
            for (a, b) in rec.1.weight_sum.iter().zip(&direct.1.weight_sum) {
                assert_eq!(a.to_bits(), b.to_bits());
            }
            let amp = amplitudes(&vis, &weight, nchan, groups);
            let w = worst(&rec, &direct, &amp);
            println!("nchan {nchan} groups {groups}: max |dS| / A = {w:.3e}");
            assert!(w <= RECURRENCE_TOLERANCE, "{nchan}: {w}");
            if nchan == 1 {
                // The seed is `Direct`'s own expression.
                assert_eq!(bits(&rec), bits(&direct));
            }
            let m = Method::Recurrence;
            let alone = dft_sums_method(&uvw, &freq, &vis, &weight, &lm, m).unwrap();
            let by_group =
                dft_sums_grouped_method(&uvw, &freq, &vis, &weight, &lm, groups, m).unwrap();
            assert_eq!(bits(&(alone, by_group)), bits(&rec));
            for threads in [2, 8] {
                let again = pool(threads).install(|| run(Method::Recurrence).unwrap());
                assert_eq!(bits(&again), bits(&rec), "{nchan} at {threads} threads");
            }
        }
    }

    /// The error against the chain length (the re-seeding interval): 16, 64
    /// (`SEGMENT`), 256 and the full band of 1,024 channels in one chain.
    /// Run with `--nocapture` for the figures of the note.
    #[test]
    fn recurrence_error_against_the_chain_length() {
        let (nrow, nchan, groups) = (300 + 37, 1024, 16);
        let (uvw, freq, vis, weight) = recurrence_case(nrow, nchan);
        let lm = RECURRENCE_LM;
        let direct =
            dft_sums_with_groups_method(&uvw, &freq, &vis, &weight, &lm, groups, Method::Direct)
                .unwrap();
        let amp = amplitudes(&vis, &weight, nchan, groups);
        let nm1: Vec<f64> = (0..lm.len() / 2)
            .map(|s| {
                let r2 = lm[2 * s] * lm[2 * s] + lm[2 * s + 1] * lm[2 * s + 1];
                -r2 / ((1.0 - r2).sqrt() + 1.0)
            })
            .collect();
        let scale: Vec<f64> = freq
            .iter()
            .map(|f| -2.0 * std::f64::consts::PI * f / SPEED_OF_LIGHT)
            .collect();
        let inp = Inputs {
            uvw: &uvw,
            scale: &scale,
            vis: &vis,
            weight: &weight,
            lm: &lm,
            nm1: &nm1,
        };
        for length in [1, 16, 64, 256, 1024] {
            let rec = recurrence_sums(&inp, groups, length).unwrap();
            let w = worst(&rec, &direct, &amp);
            println!("chain of {length} channels: max |dS| / A = {w:.3e}");
            assert!(w <= RECURRENCE_TOLERANCE, "{length}: {w}");
            if length == 1 {
                // Every channel a seed: `Direct`, bit for bit (zero terms
                // for the samples without weight included).
                assert_eq!(bits(&rec), bits(&direct));
            }
        }
        // The phase factor itself: |z_rec - z_dir| at the end of each
        // chain, for phases up to 1,400 rad.
        for length in [16, 64, 256, 1024] {
            let (mut cos, mut sin) = (vec![0.0; length], vec![0.0; length]);
            let mut worst: f64 = 0.0;
            for seg in segments(&scale, length) {
                for k in 0..200 {
                    let base = 0.307 * k as f64 - 1.0;
                    let mut step = Step::NONE;
                    segment_phasors(&scale, &seg, base, &mut step, &mut cos, &mut sin);
                    for j in 0..seg.end - seg.start {
                        let (s, c) = (scale[seg.start + j] * base).sin_cos();
                        worst = worst.max((cos[j] - c).hypot(sin[j] - s));
                    }
                }
            }
            println!("chain of {length} channels: max |dz| = {worst:.3e}");
            assert!(worst <= RECURRENCE_TOLERANCE, "{length}: {worst}");
        }
    }

    /// Uneven channels go the direct way (bit for bit `Direct`, also where
    /// only one segment is uneven and for a non-finite coordinate); a
    /// reversed even grid stays within the tolerance.
    #[test]
    fn recurrence_falls_back_on_uneven_channels() {
        let (nrow, nchan, groups) = (100 + 37, 132, 2); // segments of 64, 64 and 4
        let (mut uvw, mut freq, vis, weight) = recurrence_case(nrow, nchan);
        let lm = RECURRENCE_LM;
        let both = |uvw: &[f64], freq: &[f64]| {
            let run = |m| dft_sums_with_groups_method(uvw, freq, &vis, &weight, &lm, groups, m);
            (
                run(Method::Direct).unwrap(),
                run(Method::Recurrence).unwrap(),
            )
        };
        let amp = amplitudes(&vis, &weight, nchan, groups);
        freq.reverse();
        let (direct, rec) = both(&uvw, &freq);
        assert!(worst(&rec, &direct, &amp) <= RECURRENCE_TOLERANCE);
        assert_ne!(bits(&rec), bits(&direct)); // the recurrence did run
        // One channel of the second segment 1 Hz off the grid: 3 km x 0.02
        // x 2 pi / c x 1 Hz is 1e-6 rad, above the slack, for most rows.
        freq[70] += 1.0;
        let (direct, rec) = both(&uvw, &freq);
        assert!(worst(&rec, &direct, &amp) <= RECURRENCE_TOLERANCE);
        // Two even halves with different steps (the band's step fits no
        // segment, each takes its own).
        let mut two: Vec<f64> = (0..nchan).map(|k| 544e6 + 0.5e6 * k as f64).collect();
        for (k, f) in two.iter_mut().enumerate().skip(64) {
            *f += 0.25e6 * (k - 63) as f64;
        }
        let scale: Vec<f64> = two
            .iter()
            .map(|f| -2.0 * std::f64::consts::PI * f / SPEED_OF_LIGHT)
            .collect();
        let segs = segments(&scale, SEGMENT);
        assert!(segs[0].step != segs[1].step);
        assert!(segs.iter().all(|s| s.departure < 1e-13));
        let (direct, rec) = both(&uvw, &two);
        assert!(worst(&rec, &direct, &amp) <= RECURRENCE_TOLERANCE);
        assert_ne!(bits(&rec), bits(&direct));
        // Every segment uneven: `Direct` for every position but the phase
        // centre, whose phase is zero either way.
        for (k, f) in freq.iter_mut().enumerate() {
            *f *= 1.0 + 1e-4 * ((k * 37) % 11) as f64;
        }
        let (direct, rec) = both(&uvw, &freq);
        assert_eq!(bits(&rec), bits(&direct));
        // A NaN coordinate: NaN sums both ways, in the same places.
        uvw[3 * 11] = f64::NAN;
        let (direct, rec) = both(&uvw, &freq);
        assert_eq!(bits(&rec), bits(&direct));
        assert!(direct.0.numerator.iter().all(|x| x.is_nan()));
    }

    /// Both methods refuse the same non-finite sample with the same words,
    /// and neither lets a NaN under a zero weight into a sum.
    #[test]
    fn recurrence_refuses_what_direct_refuses() {
        let (uvw, freq, mut vis, weight) = recurrence_case(100, 130);
        let lm = RECURRENCE_LM;
        for m in [Method::Direct, Method::Recurrence] {
            let s = dft_sums_method(&uvw, &freq, &vis, &weight, &lm, m).unwrap();
            assert!(s.numerator.iter().all(|x| x.is_finite()));
        }
        vis[2 * (40 * 130 + 100)] = f32::NAN; // weight 0.25 + ...: not zero
        assert!(weight[40 * 130 + 100] != 0.0);
        let d = dft_sums_method(&uvw, &freq, &vis, &weight, &lm, Method::Direct).unwrap_err();
        let r = dft_sums_method(&uvw, &freq, &vis, &weight, &lm, Method::Recurrence).unwrap_err();
        assert_eq!(d, r);
        assert_eq!(d, "row 40 channel 100: non-finite sample");
    }

    #[test]
    fn one_pass_sums_refuse_what_the_two_kernels_refuse() {
        let freq = [1.0e9, 1.1e9, 1.2e9, 1.3e9];
        let uvw = uvw(10);
        let mut vis = predicted(&uvw, &freq, 0.0, 0.0, 1.0);
        let weight = vec![1.0f32; 40];
        let lm = [0.0, 0.0];
        assert!(dft_sums_with_groups(&uvw, &freq, &vis, &weight, &lm, 3).is_err());
        assert!(dft_sums_with_groups(&uvw, &freq, &vis, &weight, &lm, 0).is_err());
        assert!(dft_sums_with_groups(&uvw, &freq, &vis, &weight, &[1.0, 0.5], 2).is_err());
        assert!(dft_sums_with_groups(&uvw[..4], &freq, &vis, &weight, &lm, 2).is_err());
        vis[6] = f32::NAN;
        let one = dft_sums_with_groups(&uvw, &freq, &vis, &weight, &lm, 2).unwrap_err();
        assert_eq!(one, dft_sums(&uvw, &freq, &vis, &weight, &lm).unwrap_err());
    }

    #[test]
    fn grouped_sums_add_up_to_the_ungrouped_ones_and_follow_the_spectrum() {
        let freq: Vec<f64> = (0..8).map(|k| 0.9e9 + 0.1e9 * k as f64).collect();
        let uvw = uvw(200);
        let (l, m) = (0.003, 0.002);
        // A source whose flux doubles in the upper half of the band.
        let lo = predicted(&uvw, &freq, l, m, 1.0);
        let hi = predicted(&uvw, &freq, l, m, 2.0);
        let vis: Vec<f32> = (0..lo.len())
            .map(|k| if (k / 2) % 8 < 4 { lo[k] } else { hi[k] })
            .collect();
        let mut weight = vec![1.0f32; 200 * 8];
        weight[5] = 0.0;
        let lm = [l, m, 0.0, 0.0];
        let g = dft_sums_grouped(&uvw, &freq, &vis, &weight, &lm, 2).unwrap();
        let f = g.fluxes();
        assert!(
            (f[0] - 1.0).abs() < 1e-6 && (f[1] - 2.0).abs() < 1e-6,
            "{f:?}"
        );
        let one = dft_sums(&uvw, &freq, &vis, &weight, &lm).unwrap();
        assert_eq!(g.samples.iter().sum::<u64>(), one.samples);
        assert_eq!(g.weight_sum.iter().sum::<f64>(), one.weight_sum);
        for s in 0..2 {
            let num: f64 = g.numerator[2 * s] + g.numerator[2 * s + 1];
            let scale = one.numerator[s].abs().max(1.0);
            assert!((num - one.numerator[s]).abs() <= 1e-9 * scale);
        }
        let single = dft_sums_grouped(&uvw, &freq, &vis, &weight, &lm, 1).unwrap();
        assert_eq!(single.weight_sum[0], one.weight_sum);
    }

    #[test]
    fn grouped_sums_refuse_a_bad_grouping_and_leave_an_empty_group_nan() {
        let freq = [1.0e9, 1.1e9, 1.2e9, 1.3e9];
        let uvw = uvw(10);
        let vis = predicted(&uvw, &freq, 0.0, 0.0, 1.0);
        let mut weight = vec![1.0f32; 40];
        assert!(dft_sums_grouped(&uvw, &freq, &vis, &weight, &[0.0, 0.0], 3).is_err());
        assert!(dft_sums_grouped(&uvw, &freq, &vis, &weight, &[0.0, 0.0], 0).is_err());
        for r in 0..10 {
            weight[4 * r + 2] = 0.0;
            weight[4 * r + 3] = 0.0;
        }
        let g = dft_sums_grouped(&uvw, &freq, &vis, &weight, &[0.0, 0.0], 2).unwrap();
        let f = g.fluxes();
        assert!((f[0] - 1.0).abs() < 1e-6 && f[1].is_nan(), "{f:?}");
        assert_eq!(g.samples, vec![20, 0]);
    }

    #[test]
    fn grouped_sums_independent_of_the_thread_count() {
        let freq = [1.0e9, 1.3e9, 1.5e9, 1.7e9];
        let uvw = uvw(1000);
        let vis: Vec<f32> = (0..8000)
            .map(|k| ((k * 7919) % 1000) as f32 * 1e-3)
            .collect();
        let weight = vec![1.0f32; 4000];
        let lm = [0.01, 0.002, -0.003, 0.004];
        let run = |n| {
            rayon::ThreadPoolBuilder::new()
                .num_threads(n)
                .build()
                .unwrap()
                .install(|| dft_sums_grouped(&uvw, &freq, &vis, &weight, &lm, 2).unwrap())
        };
        assert_eq!(run(1), run(4));
    }

    /// A point source of flux `s` at (l, m) as the predictor writes it.
    fn predicted(uvw: &[f64], freq: &[f64], l: f64, m: f64, s: f64) -> Vec<f32> {
        let n = (1.0 - l * l - m * m).sqrt();
        let mut out = Vec::new();
        for r in 0..uvw.len() / 3 {
            for f in freq {
                let p = 2.0 * std::f64::consts::PI * f / SPEED_OF_LIGHT
                    * (uvw[3 * r] * l + uvw[3 * r + 1] * m + uvw[3 * r + 2] * (n - 1.0));
                out.push((s * p.cos()) as f32);
                out.push((s * p.sin()) as f32);
            }
        }
        out
    }

    fn uvw(nrow: usize) -> Vec<f64> {
        (0..nrow)
            .flat_map(|r| {
                let a = r as f64 * 0.7;
                [3000.0 * a.cos(), 2500.0 * a.sin(), 40.0 * (r as f64 - 20.0)]
            })
            .collect()
    }

    #[test]
    fn recovers_a_predicted_point_source_and_nothing_elsewhere_on_average() {
        let freq = [0.9e9, 1.2e9, 1.6e9];
        let uvw = uvw(300);
        let (l, m) = (0.004, -0.007);
        let vis = predicted(&uvw, &freq, l, m, 2.5);
        let weight = vec![1.0f32; 300 * 3];
        let sums = dft_sums(&uvw, &freq, &vis, &weight, &[l, m, 0.0, 0.0]).unwrap();
        let flux = sums.fluxes();
        assert!((flux[0] - 2.5).abs() < 1e-6, "{flux:?}");
        assert!(flux[1].abs() < 0.5, "{flux:?}");
        assert_eq!(sums.samples, 900);
        assert_eq!(sums.weight_sum, 900.0);
    }

    #[test]
    fn weights_and_flags_enter_the_sums() {
        let freq = [1.0e9, 1.4e9];
        let uvw = uvw(10);
        let mut vis = predicted(&uvw, &freq, 0.0, 0.0, 1.0);
        let mut weight = vec![2.0f32; 20];
        weight[3] = 0.0;
        vis[6] = f32::NAN; // flagged sample: ignored
        let sums = dft_sums(&uvw, &freq, &vis, &weight, &[0.0, 0.0]).unwrap();
        assert_eq!(sums.samples, 19);
        assert_eq!(sums.weight_sum, 38.0);
        assert!((sums.fluxes()[0] - 1.0).abs() < 1e-6);
        weight[3] = 1.0;
        assert!(dft_sums(&uvw, &freq, &vis, &weight, &[0.0, 0.0]).is_err());
    }

    #[test]
    fn independent_of_the_thread_count() {
        let freq = [1.0e9, 1.3e9, 1.7e9];
        let uvw = uvw(1000);
        let vis: Vec<f32> = (0..6000)
            .map(|k| ((k * 7919) % 1000) as f32 * 1e-3)
            .collect();
        let weight = vec![1.0f32; 3000];
        let lm = [0.01, 0.002, -0.003, 0.004];
        let one = rayon::ThreadPoolBuilder::new()
            .num_threads(1)
            .build()
            .unwrap()
            .install(|| dft_sums(&uvw, &freq, &vis, &weight, &lm).unwrap());
        let four = rayon::ThreadPoolBuilder::new()
            .num_threads(4)
            .build()
            .unwrap()
            .install(|| dft_sums(&uvw, &freq, &vis, &weight, &lm).unwrap());
        assert_eq!(one, four);
    }

    #[test]
    fn refuses_bad_shapes_and_positions() {
        assert!(dft_sums(&[0.0; 4], &[1e9], &[0.0; 2], &[1.0], &[0.0, 0.0]).is_err());
        assert!(dft_sums(&[0.0; 3], &[1e9], &[0.0; 2], &[1.0], &[1.0, 0.5]).is_err());
        let empty = dft_sums(&[0.0; 3], &[1e9], &[0.0; 2], &[0.0], &[0.0, 0.0]).unwrap();
        assert!(empty.fluxes()[0].is_nan());
    }
}
