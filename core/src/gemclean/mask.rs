// SPDX-License-Identifier: GPL-3.0-or-later AND LGPL-3.0-only
//! Clean masks for gemclean (task G4, `research/g4-masks.md`): WSClean 3.7's
//! `-fits-mask` and radler's automatic mask (`-auto-mask`, `-abs-auto-mask`,
//! `-auto-mask-nmiter`, the default `dual` major-iteration mode and `single`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//! Parts follow radler 76fe4474 (LGPL-3.0-only, `// SPDX-License-Identifier:
//! LGPL-3.0-only` in each file read), conveyed under the GPL, version 3, as
//! LGPL-3.0 section 2(b) allows: notice in THIRD-PARTY-NOTICES.txt.
//!
//! Read in radler `76fe4474c31c` (`radler.cc`, `Radler::Perform`,
//! `SetAutoMaskMode`, `ReadMask`; `math/gain_calculations.h`,
//! `CalculateContinuedLoopGain`) and aocommon `aa4d6a47b864`
//! (`Image::MedianAndStdDevFromMAD`):
//!
//! - **The FITS mask**: a pixel is in the mask when its value is nonzero
//!   (NaN included, as `mask_data[i] != 0.0`). One plane only here.
//! - **Phase 1** (mask construction): every major iteration estimates the
//!   noise `σ` of the integrated residual (1.48260221850560 MAD, single
//!   precision, finite pixels, even counts averaged) and cleans to
//!   `max(σ · auto_mask, abs_auto_mask, abs_threshold)`, inside the FITS mask
//!   if there is one.
//! - **The switch**: a major iteration whose minor loop ends without wanting
//!   another (the threshold was reached, nothing was cleaned, the budget was
//!   spent) finishes the mask. In `dual` mode the same major iteration then
//!   continues with the mask at the final threshold and the continued gain
//!   `max(0, 1 − (1 − mgain) / (1 − achieved))`, `achieved = 1 − |end / start|`
//!   of its first minor loop; a phase-1 iteration that hands back normally
//!   also continues inside the mask so far, at `mgain`.
//!   In `single` mode (radler's `kNormal`, issue #541) there is no continued
//!   loop: every major iteration ends after its first minor loop, and the
//!   final threshold is set at the next iteration's start (with
//!   `-auto-threshold` only).
//! - **Phase 2**: the minor-loop gain doubles (`min(1, 2 · gain)`), the
//!   cleaning stays inside the mask, and at most `auto_mask_nmiter` more
//!   major iterations follow the one that finished the mask. The CLI allows
//!   12 by default for fast Högbom sub-minor loops and 2 otherwise.
//! - **The Högbom mask** is the set of nonzero model pixels at the first
//!   moment the mask is used, and is not updated after that
//!   (`auto_mask_.empty()` guards its construction). Multiscale keeps one
//!   mask per scale instead, the component centres it cleaned while tracking.

use super::{MinorStop, StopReason};
use std::path::Path;

/// `-auto-mask`, `-abs-auto-mask` and `-auto-mask-nmiter`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AutoMask {
    /// `-auto-mask <sigma>`.
    pub sigma: Option<f64>,
    /// `-abs-auto-mask <Jy>`.
    pub absolute: Option<f64>,
    /// `-auto-mask-nmiter` after the CLI resolves the sub-minor route.
    pub nmiter: usize,
    /// `-major-iteration-mode single` (radler's `kNormal`): no continued
    /// minor loop inside the mask; `dual` (false) is the default.
    pub single: bool,
}

/// The masks of a run.
#[derive(Clone, Debug, Default)]
pub struct Masking {
    /// `-fits-mask`, `n × n` in the gridder's order.
    pub fits: Option<Vec<bool>>,
    pub auto: Option<AutoMask>,
    /// The automatic masks of an earlier run, which this run's continue
    /// (`-start-model` with `<prefix>-masks.fits`); read with `auto` only.
    pub seed: Option<MaskSeed>,
    /// `-fits-mask-after-auto` (#551, research/shallow-mask-551.md): with
    /// `fits` and `auto`, phase 1 runs without the FITS mask and phase 2
    /// cleans inside the automatic mask OR the FITS mask.
    pub fits_after_auto: bool,
}

/// `a` OR `b`, pixel by pixel.
pub fn union(a: &[bool], b: &[bool]) -> Vec<bool> {
    a.iter().zip(b).map(|(x, y)| *x || *y).collect()
}

impl Masking {
    pub fn is_active(&self) -> bool {
        self.fits.is_some() || self.auto.is_some()
    }

    /// The seed of a run without scales (Högbom): its one plane.
    pub fn plain_seed(&self) -> Result<Option<&[bool]>, String> {
        match &self.seed {
            None => Ok(None),
            Some(seed) => {
                seed.check(&[0.0])?;
                Ok(Some(&seed.planes[0]))
            }
        }
    }
}

/// The automatic masks of a run as they stand at its end (`-save-masks`,
/// research/selfcal-warm-start.md): one plane per scale in the gridder's
/// order, the component centres cleaned while the masks were tracked
/// (multiscale); one plane of scale 0, the model's nonzero pixels (Högbom).
/// A run that never came to use its masks saves what it would have used.
#[derive(Clone, Debug, PartialEq)]
pub struct MaskSeed {
    /// The scales in pixels.
    pub scales: Vec<f64>,
    pub planes: Vec<Vec<bool>>,
}

/// Scales of a seed and of a run agree within this fraction (the automatic
/// scales follow the theoretic beam, which follows the flags).
pub const SEED_SCALE_TOLERANCE: f64 = 0.01;

impl MaskSeed {
    /// Refuse a seed whose scales are not this run's.
    pub fn check(&self, scales: &[f64]) -> Result<(), String> {
        let same = self.scales.len() == scales.len()
            && self.planes.len() == scales.len()
            && self
                .scales
                .iter()
                .zip(scales)
                .all(|(a, b)| (a - b).abs() <= SEED_SCALE_TOLERANCE * a.abs().max(b.abs()));
        if same {
            Ok(())
        } else {
            Err(format!(
                "the start masks have scales {:?} px, this run {:?} px: the automatic masks \
                 of another scale list cannot be continued",
                self.scales, scales
            ))
        }
    }
}

/// `mask` with the seed's pixels added.
pub fn seeded(mut mask: Vec<bool>, seed: Option<&[bool]>) -> Vec<bool> {
    if let Some(seed) = seed {
        for (m, &s) in mask.iter_mut().zip(seed) {
            *m |= s;
        }
    }
    mask
}

fn masks_float(cards: &super::fits::RawCards, key: &str, path: &Path) -> Result<f64, String> {
    cards
        .iter()
        .find(|(k, _)| k == key)
        .and_then(|(_, v)| v.trim().replace(['D', 'd'], "E").parse::<f64>().ok())
        .ok_or_else(|| format!("{}: no numeric {key}", path.display()))
}

/// Write `<name>-masks.fits`: BITPIX 8, one plane per scale (1 inside the
/// mask), the image geometry and `SCALEnnn` (pixels) in the header.
pub fn write_masks(
    path: &Path,
    n: usize,
    scale: f64,
    phase_dir: (f64, f64),
    masks: &MaskSeed,
) -> Result<(), String> {
    use super::fits::{self, Value, card};
    let planes: Vec<Vec<u8>> = masks
        .planes
        .iter()
        .map(|p| {
            let mut out = vec![0u8; n * n];
            for y in 0..n {
                for x in 0..n {
                    out[y * n + x] = u8::from(p[x * n + y]);
                }
            }
            out
        })
        .collect();
    let keep = ["CTYPE1", "CRPIX1", "CRVAL1", "CDELT1", "CUNIT1"];
    let keep2 = ["CTYPE2", "CRPIX2", "CRVAL2", "CDELT2", "CUNIT2"];
    let mut cards: Vec<fits::Card> =
        fits::wcs_cards_band(phase_dir.0, phase_dir.1, n, scale, 0.0, 0.0)
            .into_iter()
            .filter(|(k, _, _)| keep.contains(&k.as_str()) || keep2.contains(&k.as_str()))
            .collect();
    cards.push(card(
        "CTYPE3",
        Value::Str("SCALE".into()),
        "one plane per scale",
    ));
    cards.push(card(
        "BTYPE",
        Value::Str("Mask".into()),
        "gemclean's automatic masks",
    ));
    cards.push(card("NSCALES", Value::Int(masks.scales.len() as i64), ""));
    for (i, &s) in masks.scales.iter().enumerate() {
        cards.push(card(&format!("SCALE{i:03}"), Value::Float(s), "pixels"));
    }
    cards.push(card("ORIGIN", Value::Str("gemclean (snelkat)".into()), ""));
    fits::write_planes_u8(path, n, n, &planes, &cards)
}

/// Read `<prefix>-masks.fits` for a run of `n × n` pixels of `scale`
/// radians at `phase_dir`; another grid is refused.
pub fn read_masks(
    path: &Path,
    n: usize,
    scale: f64,
    phase_dir: (f64, f64),
) -> Result<MaskSeed, String> {
    let (cards, width, height, raw) = super::fits::read_planes_u8(path)?;
    if width != n || height != n {
        return Err(format!(
            "{}: masks of {width} x {height} pixels, but -size {n}",
            path.display()
        ));
    }
    let cdelt = masks_float(&cards, "CDELT2", path)?.to_radians();
    if (cdelt - scale).abs() > 1e-9 * scale {
        return Err(format!(
            "{}: pixels of {:.6} asec, but -scale {:.6} asec",
            path.display(),
            cdelt.to_degrees() * 3600.0,
            scale.to_degrees() * 3600.0
        ));
    }
    let ra = masks_float(&cards, "CRVAL1", path)?.to_radians();
    let dec = masks_float(&cards, "CRVAL2", path)?.to_radians();
    if super::predict::angle_gap(ra, phase_dir.0) > 1e-9 || (dec - phase_dir.1).abs() > 1e-9 {
        return Err(format!(
            "{}: the masks are not centred on the field's phase centre",
            path.display()
        ));
    }
    let count = masks_float(&cards, "NSCALES", path)? as usize;
    if count != raw.len() || count == 0 {
        return Err(format!(
            "{}: {} planes for {count} scales",
            path.display(),
            raw.len()
        ));
    }
    let scales = (0..count)
        .map(|i| masks_float(&cards, &format!("SCALE{i:03}"), path))
        .collect::<Result<Vec<_>, _>>()?;
    let planes = raw
        .iter()
        .map(|p| {
            let mut out = vec![false; n * n];
            for y in 0..n {
                for x in 0..n {
                    out[x * n + y] = p[y * n + x] != 0;
                }
            }
            out
        })
        .collect();
    Ok(MaskSeed { scales, planes })
}

/// One pass of the squared Euclidean distance transform (Felzenszwalb and
/// Huttenlocher 2012): `d[i] = min_j (f[j] + (i − j)²)`.
fn distance_pass(f: &[f64], d: &mut [f64], v: &mut [usize], z: &mut [f64]) {
    let n = f.len();
    let meet = |p: usize, q: usize| {
        ((f[q] + (q * q) as f64) - (f[p] + (p * p) as f64)) / (2.0 * (q as f64 - p as f64))
    };
    let mut k = 0;
    v[0] = 0;
    z[0] = f64::NEG_INFINITY;
    z[1] = f64::INFINITY;
    for q in 1..n {
        let mut s = meet(v[k], q);
        while s <= z[k] {
            k -= 1;
            s = meet(v[k], q);
        }
        k += 1;
        v[k] = q;
        z[k] = s;
        z[k + 1] = f64::INFINITY;
    }
    k = 0;
    for (q, out) in d.iter_mut().enumerate() {
        while z[k + 1] < q as f64 {
            k += 1;
        }
        let p = v[k];
        *out = f[p] + (q as f64 - p as f64).powi(2);
    }
}

/// "No pixel outside on this line" in [`distance_squared_to_outside`]:
/// finite, so the parabolas always meet, and far above any image's size.
const FAR: f64 = 1e20;

/// For every pixel of an `n × n` mask, the squared distance in pixels to the
/// nearest pixel outside it (0 outside; at least [`FAR`] when the mask is everything).
/// The image's edge is not outside.
pub fn distance_squared_to_outside(mask: &[bool], n: usize) -> Vec<f64> {
    use rayon::prelude::*;
    assert_eq!(mask.len(), n * n);
    // Along the rows, then along the columns.
    let mut rows = vec![0.0; n * n];
    rows.par_chunks_mut(n)
        .zip(mask.par_chunks(n))
        .for_each_init(
            || (vec![0.0; n], vec![0usize; n], vec![0.0; n + 1]),
            |(f, v, z), (out, m)| {
                for (x, &inside) in f.iter_mut().zip(m) {
                    *x = if inside { FAR } else { 0.0 };
                }
                distance_pass(f, out, v, z);
            },
        );
    let mut columns = vec![0.0; n * n];
    // Column x of `rows` to row x of `columns`, transformed.
    columns.par_chunks_mut(n).enumerate().for_each_init(
        || (vec![0.0; n], vec![0usize; n], vec![0.0; n + 1]),
        |(f, v, z), (x, out)| {
            for (y, value) in f.iter_mut().enumerate() {
                *value = rows[y * n + x];
            }
            distance_pass(f, out, v, z);
        },
    );
    // Back to row-major.
    let mut out = vec![0.0; n * n];
    out.par_chunks_mut(n).enumerate().for_each(|(y, row)| {
        for (x, value) in row.iter_mut().enumerate() {
            *value = columns[x * n + y];
        }
    });
    out
}

/// The centres scale shapes of half-width `reach` pixels may take so that the
/// whole shape lies in `mask`: where the nearest pixel outside is further
/// than `reach` (`distance`: [`distance_squared_to_outside`]).
pub fn eroded(mask: &[bool], distance: &[f64], r2: f64) -> Vec<bool> {
    mask.iter()
        .zip(distance)
        .map(|(&m, &d)| m && d > r2)
        .collect()
}

/// radler's noise estimate: `1.48260221850560 · MAD` of the finite pixels,
/// in single precision, the two middle values averaged for an even count.
pub fn radler_stddev(x: &[f64]) -> f64 {
    let mut copy: Vec<f32> = x
        .iter()
        .map(|&v| v as f32)
        .filter(|v| v.is_finite())
        .collect();
    if copy.is_empty() {
        return 0.0;
    }
    let len = copy.len();
    let mid = (len - 1) / 2;
    let even = len.is_multiple_of(2);
    let middle = |v: &mut [f32]| -> f32 {
        v.select_nth_unstable_by(mid, |a, b| a.total_cmp(b));
        let lo = v[mid];
        if even {
            let hi = v[mid + 1..].iter().copied().fold(f32::INFINITY, f32::min);
            (lo + hi) * 0.5
        } else {
            lo
        }
    };
    let median = middle(&mut copy);
    for v in copy.iter_mut() {
        *v = (*v - median).abs();
    }
    let mad = middle(&mut copy);
    f64::from(1.482_602_2_f32 * mad)
}

/// `CalculateContinuedLoopGain` for the `dual` strategy: the achieved gain
/// of the first minor loop and the gain of the continued one.
pub fn continued_gain(base: f64, start: f64, end: f64, finishing: bool) -> (f64, f64) {
    let achieved = (end != 0.0 && start != 0.0)
        .then(|| (1.0 - (end as f32 / start as f32).abs()).max(0.0_f32) as f64);
    if finishing {
        match achieved {
            Some(a) => (a, (1.0 - (1.0 - base) / (1.0 - a)).max(0.0)),
            None => (0.0, 0.0),
        }
    } else {
        (achieved.unwrap_or(0.0), base)
    }
}

/// How a major iteration's first minor loop ended, as radler sees it.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StageEnd {
    /// None for a hand-back at the major-cycle level. A stop in phase
    /// one finishes the mask and can still be followed by phase two.
    pub stop: Option<StopReason>,
    pub start_peak: f64,
    pub end_peak: f64,
}

impl StageEnd {
    pub(super) fn hogbom(stop: MinorStop, did_work: bool, start_peak: f64, end_peak: f64) -> Self {
        Self {
            stop: match stop {
                MinorStop::PeakRule if did_work => None,
                MinorStop::Budget => Some(StopReason::Components),
                _ => Some(StopReason::Threshold),
            },
            start_peak,
            end_peak: end_peak.abs(),
        }
    }
}

/// The continued minor loop of a major iteration.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Continuation {
    pub gain: f64,
    pub threshold: f64,
}

/// One major iteration of an auto-masked run, for the report.
#[derive(Clone, Debug, PartialEq)]
pub struct AutoCycle {
    pub index: usize,
    pub sigma: f64,
    pub threshold: f64,
    pub phase2: bool,
    pub continued: Option<Continuation>,
    pub achieved: f64,
}

/// radler's auto-mask state across major iterations.
#[derive(Clone, Debug)]
pub struct AutoState {
    pub cfg: AutoMask,
    /// `-auto-threshold` (radler's estimate) and `-abs-threshold`.
    pub auto_threshold: Option<f64>,
    pub abs_threshold: f64,
    /// `-mgain` (1 with `-minor-to-threshold`).
    pub mgain: f64,
    pub finished: bool,
    /// The 1-based major iteration that finished the mask.
    pub finishing: Option<usize>,
    /// The threshold radler's algorithm holds (`SetThreshold` persists).
    pub threshold: f64,
    pub(super) final_threshold: f64,
    sigma: f64,
    pub cycles: Vec<AutoCycle>,
    /// Picks made while a mask was in force, and those outside it (a check
    /// of the drivers: zero by construction).
    pub masked_picks: usize,
    pub outside_picks: usize,
}

/// What a major iteration starts with.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct CycleStart {
    pub threshold: f64,
    /// Clean inside the automatic mask (phase 2).
    pub use_auto: bool,
    /// The minor-loop gain factor (2 in phase 2, capped at gain 1).
    pub gain_doubled: bool,
}

impl AutoState {
    pub fn new(cfg: AutoMask, auto_threshold: Option<f64>, abs_threshold: f64, mgain: f64) -> Self {
        AutoState {
            cfg,
            auto_threshold,
            abs_threshold,
            mgain,
            finished: false,
            finishing: None,
            threshold: abs_threshold,
            final_threshold: abs_threshold,
            sigma: 0.0,
            cycles: Vec::new(),
            masked_picks: 0,
            outside_picks: 0,
        }
    }

    /// `Perform` up to `ExecuteMajorIteration`, for the 1-based iteration
    /// `index` on the integrated residual.
    pub fn begin(&mut self, index: usize, residual: &[f64]) -> CycleStart {
        let sigma = radler_stddev(residual);
        self.sigma = sigma;
        self.final_threshold = match self.auto_threshold {
            Some(k) => (sigma * k).max(self.abs_threshold),
            None => self.abs_threshold,
        };
        self.threshold = if self.finished {
            // Single mode and dual with zero gain had no continued loop
            // to install the final threshold when the mask finished (#675).
            self.final_threshold
        } else {
            let combined =
                (sigma * self.cfg.sigma.unwrap_or(0.0)).max(self.cfg.absolute.unwrap_or(0.0));
            combined.max(self.abs_threshold)
        };
        self.cycles.push(AutoCycle {
            index,
            sigma,
            threshold: self.threshold,
            phase2: self.finished,
            continued: None,
            achieved: 0.0,
        });
        CycleStart {
            threshold: self.threshold,
            use_auto: self.finished,
            gain_doubled: self.finished,
        }
    }

    /// After the first minor loop of iteration `index`: the run's stop reason
    /// (None for another major iteration), and the continued minor loop if any.
    /// `more_majors` and `more_components` are the `-nmiter` and `-niter`
    /// budgets left after this iteration.
    pub fn end_stage(
        &mut self,
        index: usize,
        end: StageEnd,
        more_majors: bool,
        more_components: bool,
    ) -> (Option<StopReason>, Option<Continuation>) {
        let finished_now = end.stop.is_some() && !self.finished;
        if finished_now {
            self.finished = true;
            self.finishing = Some(index);
        }
        // A completed deep loop needs no further iteration. Otherwise a
        // budget can veto the hand-back, including at the phase switch.
        let stop = if !finished_now && end.stop.is_some() {
            end.stop
        } else if !more_components {
            Some(StopReason::Components)
        } else if !more_majors {
            Some(StopReason::MajorCycles)
        } else if self.finishing.is_some_and(|i| index - i >= self.cfg.nmiter) {
            Some(StopReason::CycleBudget)
        } else {
            None
        };
        let mut cont = None;
        // radler skips the continued loop in `kNormal` (`single`).
        if !self.cfg.single && stop.is_none() && (!self.finished || finished_now) {
            let (achieved, gain) =
                continued_gain(self.mgain, end.start_peak, end.end_peak, finished_now);
            if let Some(c) = self.cycles.last_mut() {
                c.achieved = achieved;
            }
            if gain != 0.0 {
                if finished_now {
                    self.threshold = self.final_threshold;
                }
                cont = Some(Continuation {
                    gain,
                    threshold: self.threshold,
                });
            }
        }
        if let Some(c) = self.cycles.last_mut() {
            c.continued = cont;
        }
        (stop, cont)
    }

    /// Count one pick at `pixel` against the mask in force.
    pub fn record_pick(&mut self, mask: Option<&[bool]>, pixel: usize) {
        if let Some(m) = mask {
            self.masked_picks += 1;
            if !m[pixel] {
                self.outside_picks += 1;
            }
        }
    }

    pub fn to_json(&self) -> String {
        use super::json::{arr, num, obj, opt};
        let cycles: Vec<String> = self
            .cycles
            .iter()
            .map(|c| {
                obj(&[
                    ("index", c.index.to_string()),
                    ("sigma", num(c.sigma)),
                    ("threshold", num(c.threshold)),
                    ("phase2", c.phase2.to_string()),
                    ("achieved", num(c.achieved)),
                    ("continued_gain", opt(c.continued.map(|k| k.gain))),
                    ("continued_threshold", opt(c.continued.map(|k| k.threshold))),
                ])
            })
            .collect();
        obj(&[
            ("auto_mask_sigma", opt(self.cfg.sigma)),
            ("abs_auto_mask", opt(self.cfg.absolute)),
            ("auto_mask_nmiter", self.cfg.nmiter.to_string()),
            ("finishing_iteration", opt(self.finishing.map(|i| i as f64))),
            ("masked_picks", self.masked_picks.to_string()),
            ("outside_picks", self.outside_picks.to_string()),
            ("cycles", arr(&cycles)),
        ])
    }
}

/// The mask of `Masking`: the nonzero pixels of every model, union.
pub fn from_models(models: &[&[f64]]) -> Vec<bool> {
    let n2 = models.first().map_or(0, |m| m.len());
    let mut mask = vec![false; n2];
    for m in models {
        for (k, &v) in m.iter().enumerate() {
            if v.is_finite() && v != 0.0 {
                mask[k] = true;
            }
        }
    }
    mask
}

/// The signed value of the largest `|x|` inside `mask` (everywhere without
/// one), first in raster order; `None` when the mask is empty.
pub fn masked_peak(x: &[f64], mask: Option<&[bool]>) -> Option<(usize, f64)> {
    let mut best: Option<(usize, f64)> = None;
    for (k, &v) in x.iter().enumerate() {
        if mask.is_some_and(|m| !m[k]) {
            continue;
        }
        if best.is_none_or(|(_, b)| v.abs() > b.abs()) {
            best = Some((k, v));
        }
    }
    best
}

/// Read a FITS mask of `n × n` pixels, one frequency and one Stokes plane
/// (BITPIX 8, 16, 32, 64, −32 or −64, with BSCALE and BZERO), into the
/// gridder's order: true where the value is nonzero (NaN included).
pub fn read_fits_mask(path: &Path, n: usize) -> Result<Vec<bool>, String> {
    let bytes = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut cards: Vec<(String, String)> = Vec::new();
    let mut pos = 0;
    loop {
        if pos + 80 > bytes.len() {
            return Err(format!("{}: no END card", path.display()));
        }
        // FITS headers are ASCII; a stray byte becomes '?' so the card stays
        // 80 one-byte characters and the slices below cannot split one
        // (a lossy UTF-8 decode made them panic; research/correctness-audit-2026-11-13.md).
        let text: String = bytes[pos..pos + 80]
            .iter()
            .map(|&b| if b.is_ascii() { b as char } else { '?' })
            .collect();
        pos += 80;
        let key = text.get(..8).unwrap_or("").trim().to_string();
        if key == "END" {
            break;
        }
        if text.len() > 10 && &text[8..10] == "= " {
            let rest = &text[10..];
            let value = if rest.trim_start().starts_with('\'') {
                let start = rest.find('\'').unwrap() + 1;
                let end = rest[start..].find('\'').map_or(rest.len(), |e| start + e);
                rest[start..end].trim_end().to_string()
            } else {
                rest.split('/').next().unwrap_or("").trim().to_string()
            };
            cards.push((key, value));
        }
    }
    let get = |k: &str| cards.iter().find(|(key, _)| key == k).map(|c| c.1.clone());
    let num = |k: &str, default: f64| -> Result<f64, String> {
        match get(k) {
            None => Ok(default),
            Some(v) => v
                .replace('D', "E")
                .parse()
                .map_err(|_| format!("{}: {k} = {v:?} is not a number", path.display())),
        }
    };
    let naxis = num("NAXIS", 0.0)? as usize;
    let (w, h) = (num("NAXIS1", 0.0)? as usize, num("NAXIS2", 0.0)? as usize);
    if naxis < 2 || w != n || h != n {
        return Err(format!(
            "{}: the mask is {w} × {h}, the image {n} × {n}: Specified Fits file mask did \
             not have same dimensions as output image",
            path.display()
        ));
    }
    for k in 3..=naxis {
        if num(&format!("NAXIS{k}"), 1.0)? != 1.0 {
            return Err(format!(
                "{}: NAXIS{k} is not 1: masks with several planes (one per output channel) are \
                 not implemented (research/g4-masks.md)",
                path.display()
            ));
        }
    }
    let bitpix = num("BITPIX", 0.0)? as i64;
    if ![8, 16, 32, 64, -32, -64].contains(&bitpix) {
        return Err(format!(
            "{}: BITPIX {bitpix} is not supported",
            path.display()
        ));
    }
    let (bscale, bzero) = (num("BSCALE", 1.0)?, num("BZERO", 0.0)?);
    let size = (bitpix.unsigned_abs() / 8) as usize;
    let start = pos.div_ceil(2880) * 2880;
    let end = n
        .checked_mul(n)
        .and_then(|px| px.checked_mul(size))
        .and_then(|len| start.checked_add(len))
        .ok_or_else(|| format!("{}: image dimensions overflow", path.display()))?;
    let raw = bytes
        .get(start..end)
        .ok_or_else(|| format!("{}: truncated data", path.display()))?;
    let value = |c: &[u8]| -> f64 {
        let v = match bitpix {
            8 => f64::from(c[0]),
            16 => f64::from(i16::from_be_bytes([c[0], c[1]])),
            32 => f64::from(i32::from_be_bytes(c.try_into().unwrap())),
            64 => i64::from_be_bytes(c.try_into().unwrap()) as f64,
            -32 => f64::from(f32::from_be_bytes(c.try_into().unwrap())),
            _ => f64::from_be_bytes(c.try_into().unwrap()),
        };
        v * bscale + bzero
    };
    // FITS order (x fast) to the gridder's order: grid[x * n + y] = fits[y * n + x].
    let mut mask = vec![false; n * n];
    for (k, c) in raw.chunks_exact(size).enumerate() {
        let (y, x) = (k / n, k % n);
        mask[x * n + y] = value(c) != 0.0;
    }
    Ok(mask)
}

#[cfg(test)]
mod tests {
    #[test]
    fn saved_masks_read_back_and_other_grids_or_scales_are_refused() {
        // research/selfcal-warm-start.md, section 3a.
        let n = 6;
        let mut a = vec![false; n * n];
        a[n + 4] = true; // x = 1, y = 4: not symmetric
        let mut b = vec![false; n * n];
        b[3 * n] = true;
        let masks = MaskSeed {
            scales: vec![0.0, 7.25],
            planes: vec![a, b],
        };
        let path = std::env::temp_dir().join(format!("snel-masks-{}.fits", std::process::id()));
        let (scale, centre) = (1e-5, (4.0, -0.6));
        write_masks(&path, n, scale, centre, &masks).unwrap();
        assert_eq!(read_masks(&path, n, scale, centre).unwrap(), masks);
        assert!(read_masks(&path, 8, scale, centre).is_err());
        assert!(read_masks(&path, n, 1.1e-5, centre).is_err());
        assert!(read_masks(&path, n, scale, (4.0, -0.6001)).is_err());
        std::fs::remove_file(&path).unwrap();
        assert!(masks.check(&[0.0, 7.3]).is_ok());
        assert!(masks.check(&[0.0, 7.5]).is_err());
        assert!(masks.check(&[0.0]).is_err());
        let masking = Masking {
            seed: Some(masks),
            ..Masking::default()
        };
        assert!(masking.plain_seed().is_err());
        assert_eq!(
            seeded(vec![true, false], Some(&[false, false])),
            [true, false]
        );
        assert_eq!(
            seeded(vec![false, false], Some(&[false, true])),
            [false, true]
        );
    }

    #[test]
    fn the_distance_transform_is_the_brute_force_one() {
        let n = 23;
        let mut mask = vec![false; n * n];
        for y in 0..n {
            for x in 0..n {
                let (dx, dy) = (x as f64 - 9.0, y as f64 - 12.0);
                mask[y * n + x] = dx * dx + dy * dy <= 49.0 || (x > 17 && y < 4);
            }
        }
        let got = super::distance_squared_to_outside(&mask, n);
        for y in 0..n {
            for x in 0..n {
                let mut want = f64::INFINITY;
                for v in 0..n {
                    for u in 0..n {
                        if !mask[v * n + u] {
                            let d = (x as f64 - u as f64).powi(2) + (y as f64 - v as f64).powi(2);
                            want = want.min(d);
                        }
                    }
                }
                assert_eq!(got[y * n + x], want, "{x} {y}");
            }
        }
        // A shape of half-width 3 fits where the nearest outside pixel is
        // more than 3 away.
        let inside = super::eroded(&mask, &got, 9.0);
        assert!(inside[12 * n + 9] && !inside[12 * n + 15] && !inside[n + 20]);
        assert!(super::distance_squared_to_outside(&[true; 9], 3)[4] >= 1e19);
    }

    use super::*;

    #[test]
    fn stddev_is_radlers_mad() {
        // Median 2.5 (even count averaged), deviations 1.5, 0.5, 0.5, 1.5:
        // MAD 1.0.
        let s = radler_stddev(&[1.0, 2.0, 3.0, 4.0, f64::NAN]);
        assert!((s - 1.482_602_2).abs() < 1e-6);
        assert_eq!(radler_stddev(&[]), 0.0);
    }

    #[test]
    fn continued_gain_follows_radler() {
        // A phase-1 iteration continues at mgain.
        assert_eq!(continued_gain(0.8, 1.0, 0.2, false).1, 0.8);
        // The finishing iteration took the peak from 1 to 0.5 (achieved 0.5):
        // 1 - 0.2 / 0.5 = 0.6.
        let (a, g) = continued_gain(0.8, 1.0, 0.5, true);
        assert!((a - 0.5).abs() < 1e-7 && (g - 0.6).abs() < 1e-6);
        // Deeper than mgain already: no continuation.
        assert_eq!(continued_gain(0.8, 1.0, 0.1, true).1, 0.0);
    }

    #[test]
    fn state_machine_switches_and_counts() {
        let cfg = AutoMask {
            sigma: Some(5.0),
            absolute: None,
            nmiter: 2,
            single: false,
        };
        let mut st = AutoState::new(cfg, Some(1.0), 0.0, 0.8);
        let noise: Vec<f64> = (0..101).map(|i| (i as f64 - 50.0) * 1e-3).collect();
        let c = st.begin(1, &noise);
        assert!(!c.use_auto && c.threshold > 0.0);
        let hand_back = StageEnd {
            stop: None,
            start_peak: 1.0,
            end_peak: 0.2,
        };
        let (stop, cont) = st.end_stage(1, hand_back, true, true);
        assert!(stop.is_none() && cont.is_some_and(|k| k.gain == 0.8));
        st.begin(2, &noise);
        let reached = StageEnd {
            stop: Some(StopReason::Threshold),
            start_peak: 1.0,
            end_peak: 0.5,
        };
        let (stop, cont) = st.end_stage(2, reached, true, true);
        assert!(stop.is_none() && st.finishing == Some(2));
        assert!(cont.is_some_and(|k| (k.gain - 0.6).abs() < 1e-6));
        let c3 = st.begin(3, &noise);
        assert!(c3.use_auto && c3.threshold < c.threshold);
        assert!(st.end_stage(3, hand_back, true, true).0.is_none());
        st.begin(4, &noise);
        // Two iterations after the finishing one: the run ends.
        assert_eq!(
            st.end_stage(4, hand_back, true, true).0,
            Some(StopReason::CycleBudget)
        );
    }

    #[test]
    fn single_mode_never_continues() {
        // radler's kNormal (#541): the same switch, thresholds and stops as
        // dual, but no continued minor loop, and the final threshold only at
        // the next iteration's start.
        let cfg = AutoMask {
            sigma: Some(5.0),
            absolute: None,
            nmiter: 2,
            single: true,
        };
        let mut st = AutoState::new(cfg, Some(1.0), 0.0, 0.8);
        let noise: Vec<f64> = (0..101).map(|i| (i as f64 - 50.0) * 1e-3).collect();
        let c = st.begin(1, &noise);
        let hand_back = StageEnd {
            stop: None,
            start_peak: 1.0,
            end_peak: 0.2,
        };
        let (stop, cont) = st.end_stage(1, hand_back, true, true);
        assert!(stop.is_none() && cont.is_none());
        st.begin(2, &noise);
        let reached = StageEnd {
            stop: Some(StopReason::Threshold),
            start_peak: 1.0,
            end_peak: 0.5,
        };
        let (stop, cont) = st.end_stage(2, reached, true, true);
        assert!(stop.is_none() && cont.is_none() && st.finishing == Some(2));
        assert_eq!(st.threshold, c.threshold);
        let c3 = st.begin(3, &noise);
        assert!(c3.use_auto && c3.gain_doubled && c3.threshold < c.threshold);
        assert!(st.end_stage(3, hand_back, true, true).0.is_none());
        st.begin(4, &noise);
        assert_eq!(
            st.end_stage(4, hand_back, true, true).0,
            Some(StopReason::CycleBudget)
        );
    }

    #[test]
    fn fits_masks_read_refuse_and_never_panic() {
        // Correctness audit 2026-11-13: read_fits_mask had no direct test,
        // and a non-ASCII header byte could panic it.
        use crate::gemclean::fits::{self, Value, card, wcs_cards};
        let dir = std::env::temp_dir().join(format!("gemclean-mask-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let n = 4;
        let mut pixels = vec![0.0; n * n];
        // FITS (x = 3, y = 1): the gridder's index x * n + y.
        pixels[n + 3] = 1.0;
        let mut cards = wcs_cards(1.0, -0.5, n, 1e-5, &[1e9]);
        cards.push(card("ORIGIN", Value::Str("x".into()), ""));
        let path = dir.join("m.fits");
        fits::write(&path, n, n, &pixels, -32, &cards).unwrap();
        let mask = read_fits_mask(&path, n).unwrap();
        assert_eq!(mask.iter().filter(|&&m| m).count(), 1);
        assert!(mask[3 * n + 1]);
        // The wrong size is an error, not a panic.
        assert!(
            read_fits_mask(&path, 8)
                .unwrap_err()
                .contains("same dimensions")
        );
        // An all-zero mask reads as all-false, as WSClean 3.7 / Radler ReadMask (#570).
        let empty = dir.join("e.fits");
        fits::write(&empty, n, n, &[0.0; 16], -32, &cards).unwrap();
        assert_eq!(read_fits_mask(&empty, n).unwrap(), vec![false; n * n]);
        // A non-ASCII byte at a card's value indicator.
        let mut bytes = std::fs::read(&path).unwrap();
        let at = (0..bytes.len() / 80)
            .map(|c| c * 80)
            .find(|&o| bytes[o..o + 8].starts_with(b"ORIGIN"))
            .unwrap();
        bytes[at + 8] = 0xC3;
        std::fs::write(&path, &bytes).unwrap();
        assert!(read_fits_mask(&path, n).unwrap()[3 * n + 1]);
        // A truncated file.
        std::fs::write(&path, &bytes[..2880]).unwrap();
        assert!(read_fits_mask(&path, n).is_err());
        // Unsupported BITPIX (0 or 128) is refused before payload slicing or chunks_exact.
        let header_end = ((0..bytes.len() / 80)
            .map(|c| c * 80)
            .find(|&o| bytes[o..o + 8].starts_with(b"END "))
            .unwrap()
            + 80)
            .div_ceil(2880)
            * 2880;
        for bad_bp in [0i64, 128] {
            let mut bad = bytes[..header_end].to_vec();
            let at_bp = (0..bad.len() / 80)
                .map(|c| c * 80)
                .find(|&o| bad[o..o + 8].starts_with(b"BITPIX"))
                .unwrap();
            bad[at_bp..at_bp + 80]
                .copy_from_slice(format!("{:<8}= {:>20}{:<50}", "BITPIX", bad_bp, "").as_bytes());
            std::fs::write(&path, &bad).unwrap();
            assert!(
                read_fits_mask(&path, n)
                    .unwrap_err()
                    .contains(&format!("BITPIX {bad_bp} is not supported"))
            );
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn masked_peak_respects_the_mask() {
        let x = [5.0, -7.0, 1.0, 3.0];
        assert_eq!(masked_peak(&x, None), Some((1, -7.0)));
        assert_eq!(
            masked_peak(&x, Some(&[true, false, false, true])),
            Some((0, 5.0))
        );
        assert_eq!(masked_peak(&x, Some(&[false; 4])), None);
    }
}
