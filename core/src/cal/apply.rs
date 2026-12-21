// SPDX-License-Identifier: GPL-3.0-or-later
// Follows CASA's C++ source in part (Copyright (C) Associated
// Universities, Inc. Washington DC, USA; (L)GPL version 2 or later), and
// casacore 3.7.1's `Interpolate1D.tcc` and CASA's `CTTimeInterp1.cc`:
// notices in THIRD-PARTY-NOTICES.txt.
//! Apply (correct) and corrupt a chunk of visibilities by calibration terms
//! (task C4a, `research/c4a-apply.md`; C1 step 2,
//! `research/c1-calibration-chain.md` section 3.1).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//!
//! The model is `snel.formats.caltable.correct`, frozen by DF-IO from CASA's
//! sources and measured against `applycal` (`research/dfio-formats.md`),
//! ported step for step:
//!
//! - terms are sorted by CASA's `VisCal::Type` key `B, K (KCROSS), G, J, D,
//!   X, C, P, E, T, F`; `correct` applies them in that order,
//!   `V <- J_p^-1 V J_q^-H`, and `corrupt` in the reverse order as the exact
//!   inverse;
//! - per (antenna, data time) the term's solutions are interpolated in time
//!   (`linear` or `nearest`, float32, times relative to `floor(t0 - 1)`,
//!   complex parameters as amplitude and float32-tracked phase), then
//!   resampled to the data channels (`linear`: flagged solution channels
//!   bridged, phase unwrapped, nearest beyond the end channels; `nearest`:
//!   the nearest unflagged solution channel);
//! - K is `exp(2 pi i tau[ns] (nu - nu_ref)[GHz])`, T one parameter on both
//!   receptors, B and G diagonal per receptor, Df CASA's linear
//!   approximation (`XY -= d_x,p YY + conj(d_y,q) XX`,
//!   `YX -= d_y,p XX + conj(d_x,q) YY`, parallel hands unchanged);
//! - flags as `applymode='calflag'`: a diagonal term flags the correlations
//!   of a flagged receptor; under that flag the bad receptor's element is 1
//!   and the other side is still applied (`JonesDiag::setMatByOk`; task C4b,
//!   `research/c4b-apply-ms.md`, found C4a skipped both sides). Df follows
//!   CASA's `JonesGenLin` (`Jones.cc`, read after run -01 of
//!   `research/c4a-apply.md` found the difference): XY is flagged when
//!   `d_x,p` or `d_y,q` is bad or XX or YY is flagged, YX likewise with
//!   `d_y,p`, `d_x,q`; the parallel hands are never flagged by Df; and when
//!   either leakage of an antenna is bad both are replaced by -1 in the
//!   formula above (`setMatByOk` sets both inverted elements to 1), so an
//!   unflagged cross hand of that antenna is corrected with that value, as
//!   CASA writes it. `caltable.correct` flags all four correlations instead.
//!   Flags are computed in correct order for both directions.
//! - DfLLS (issue #97, `research/polcal-strategies-97.md`): CASA's `Dflls`
//!   table is a general Jones `[[1, d_x], [d_y, 1]]` applied by its full
//!   inverse, `V <- J_p^-1 V J_q^-H` (`J_p V J_q^H` to corrupt), measured
//!   against CASA 6.7.6 `applycal` to float32 rounding; the general rule
//!   flags all four correlations when a leakage of either antenna is bad or
//!   any correlation of the cell is flagged, and a bad antenna is the
//!   identity (`Jones::flagRight`, `flagLeft`, `setMatByOk`).
//!
//! KCROSS and Xf (task C6, `research/c6-polterms.md`): KCROSS is K's form
//! with the table's pivot (`KcrossJones : KJones`; CASA writes the delay in
//! the first parameter and 0 in the second, so Y is 1), flagged per
//! receptor; Xf is `diag(x, 1)` with one parameter per channel, and a flagged
//! parameter flags both receptors (`XJones::calcAllJones` sets both diagonal
//! elements' OK from the one parameter). P has its place in the order but is
//! not a table: it is refused here and applied by `cal::parang`.
//!
//! `apply_jones` (task C4b) applies a general 2x2 term on its own solution
//! bins, as QuartiCal's `complex` gains are solved: per row a time bin, per
//! channel a frequency bin, `G_p^-1 V G_q^-H` in float64, with CASA's
//! general-Jones flag rule (`Jones::flagRight` then `flagLeft`: a bad gain of
//! either antenna, or any flagged correlation of the cell, flags all four)
//! and `Jones::setMatByOk` (a bad side is the identity).
//!
//! Every output cell depends only on its own inputs: the per-(term,
//! antenna, time) tables are filled in parallel without reductions and rows
//! are corrected in parallel, so the output is bit-identical for every
//! thread count.

use rayon::prelude::*;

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

/// A calibration term type. The FFI codes are the discriminants.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    B = 0,
    K = 1,
    KCross = 2,
    G = 3,
    T = 4,
    Df = 5,
    Xf = 6,
    P = 7,
    /// CASA's `DfLLS Jones` (issue #97): `[[1, d_x], [d_y, 1]]` as a
    /// general Jones, applied by its full inverse.
    DfLls = 8,
}

impl Kind {
    pub fn from_code(code: u32) -> Option<Kind> {
        Some(match code {
            0 => Kind::B,
            1 => Kind::K,
            2 => Kind::KCross,
            3 => Kind::G,
            4 => Kind::T,
            5 => Kind::Df,
            6 => Kind::Xf,
            7 => Kind::P,
            8 => Kind::DfLls,
            _ => return None,
        })
    }

    /// CASA's `VisCal::Type` (`VisCal.h`): B 0, K 1 (KCROSS too), G 2, J 3,
    /// D 4, X 5, C 6, P 7, E 8, T 9, F 10.
    pub fn type_key(self) -> u8 {
        match self {
            Kind::B => 0,
            Kind::K | Kind::KCross => 1,
            Kind::G => 2,
            Kind::Df | Kind::DfLls => 4,
            Kind::Xf => 5,
            Kind::P => 7,
            Kind::T => 9,
        }
    }

    /// Parameters per solution channel in the table.
    pub fn npar(self) -> usize {
        match self {
            Kind::T | Kind::Xf | Kind::P => 1,
            _ => 2,
        }
    }

    /// FPARAM (float) rather than CPARAM (complex).
    pub fn float_param(self) -> bool {
        matches!(self, Kind::K | Kind::KCross)
    }

    fn not_yet(self) -> Option<&'static str> {
        match self {
            Kind::P => Some(
                "P (parallactic angle) is not a table: rotate with cal::parang \
                 (snel.cal_pol, task C6) after the tables",
            ),
            _ => None,
        }
    }
}

/// Time or frequency interpolation. FFI codes 0, 1, 2 and 3.
///
/// `LinearValid` (time only; snelkat's, not CASA's; `research/calinterp-edge.md`)
/// is `Linear` with the flagged slots left out per solution channel and
/// parameter: between the nearest unflagged slots on each side, the one
/// unflagged slot beyond the ends, flagged only where no slot is unflagged.
/// Where whole slots are flagged it equals CASA's `linear` on the table with
/// those rows deleted. `NearestValid` (time only; snelkat's; issue #446) is
/// `Nearest` the same way: the nearest unflagged slot per solution channel
/// and parameter, the earlier one on a tie (CASA's `nearest` moves to the
/// later slot only when it is strictly nearer, `CTTimeInterp1::
/// findTimeRegistration`), flagged only where no slot is unflagged.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Interp {
    Linear = 0,
    Nearest = 1,
    LinearValid = 2,
    NearestValid = 3,
}

impl Interp {
    pub fn from_code(code: u32) -> Option<Interp> {
        match code {
            0 => Some(Interp::Linear),
            1 => Some(Interp::Nearest),
            2 => Some(Interp::LinearValid),
            3 => Some(Interp::NearestValid),
            _ => None,
        }
    }
}

/// Correct (`applycal`) or corrupt (the exact inverse). FFI codes 0 and 1.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Direction {
    Correct = 0,
    Corrupt = 1,
}

/// One term: a table's rows for one field and window, grouped per antenna.
pub struct Term<'a> {
    pub kind: Kind,
    pub time_interp: Interp,
    pub freq_interp: Interp,
    /// `nant + 1` offsets: antenna `a`'s slots are
    /// `slot_start[a]..slot_start[a + 1]`, sorted by time.
    pub slot_start: &'a [usize],
    /// Solution time of each slot (s).
    pub slot_time: &'a [f64],
    pub nchan_sol: usize,
    pub npar: usize,
    /// `(slot, chan_sol, par)` floats (K), or the same interleaved re, im
    /// (complex terms).
    pub params: &'a [f32],
    /// `(slot, chan_sol, par)`, 0 or 1.
    pub flags: &'a [u8],
    /// The table window's CHAN_FREQ (Hz).
    pub sol_freq: &'a [f64],
    /// K's delay pivot (Hz): the window's `CHAN_FREQ[nchan // 2]`.
    pub k_ref_freq: f64,
}

/// One chunk of visibilities of one window.
pub struct Chunk<'a> {
    pub nrow: usize,
    pub nchan: usize,
    pub nant: usize,
    /// Interleaved complex64 `(row, chan, 4)`, XX, XY, YX, YY.
    pub data: &'a [f32],
    /// FLAG `(row, chan, 4)`, 0 or 1.
    pub flags: &'a [u8],
    pub time: &'a [f64],
    pub antenna1: &'a [u32],
    pub antenna2: &'a [u32],
    /// The window's CHAN_FREQ (Hz), at least `first_chan + nchan` values:
    /// the data hold its channels `first_chan..first_chan + nchan`. Each
    /// term's table is resampled to the whole window, as for a chunk of every
    /// channel, so a channel window is corrected exactly as the same channels
    /// of the whole band (research/sliced-read.md).
    pub freq: &'a [f64],
    /// The first channel of the window the data hold.
    pub first_chan: usize,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
struct C {
    re: f64,
    im: f64,
}

impl C {
    const ONE: C = C { re: 1.0, im: 0.0 };
    #[inline(always)]
    fn new(re: f64, im: f64) -> C {
        C { re, im }
    }
    #[inline(always)]
    fn conj(self) -> C {
        C::new(self.re, -self.im)
    }
    #[inline(always)]
    fn mul(self, o: C) -> C {
        C::new(
            self.re * o.re - self.im * o.im,
            self.re * o.im + self.im * o.re,
        )
    }
    #[inline(always)]
    fn add(self, o: C) -> C {
        C::new(self.re + o.re, self.im + o.im)
    }
    #[inline(always)]
    fn sub(self, o: C) -> C {
        C::new(self.re - o.re, self.im - o.im)
    }
    /// NumPy's complex128 division (Smith's method, `loops.c.src`).
    #[inline(always)]
    fn div(self, o: C) -> C {
        let (ar, ai, br, bi) = (self.re, self.im, o.re, o.im);
        if br.abs() >= bi.abs() {
            if br == 0.0 && bi == 0.0 {
                return C::new(ar / br.abs(), ai / br.abs());
            }
            let rat = bi / br;
            let scl = 1.0 / (br + bi * rat);
            C::new((ar + ai * rat) * scl, (ai - ar * rat) * scl)
        } else {
            let rat = br / bi;
            let scl = 1.0 / (bi + br * rat);
            C::new((ar * rat + ai) * scl, (ai * rat - ar) * scl)
        }
    }
}

/// The two receptors' values and flags of one term at one (antenna, time,
/// channel). For Df the values are the leakages `d_x, d_y`.
#[derive(Clone, Copy, Debug, Default)]
struct Rec {
    v: [C; 2],
    f: [bool; 2],
}

fn err<T>(message: impl Into<String>) -> Result<T, String> {
    Err(message.into())
}

/// Check every length and index; the first problem as a message.
pub fn check(chunk: &Chunk, terms: &[Term]) -> Result<(), String> {
    let cells = chunk
        .nrow
        .checked_mul(chunk.nchan)
        .ok_or("cell count overflows")?;
    if chunk.data.len() != 8 * cells || chunk.flags.len() != 4 * cells {
        return err("data must be (row, chan, 4) complex64 and flags (row, chan, 4)");
    }
    if chunk.time.len() != chunk.nrow
        || chunk.antenna1.len() != chunk.nrow
        || chunk.antenna2.len() != chunk.nrow
    {
        return err("time, antenna1 and antenna2 must have one value per row");
    }
    if chunk
        .first_chan
        .checked_add(chunk.nchan)
        .is_none_or(|end| end > chunk.freq.len())
    {
        return err("freq must have one value per channel of the window");
    }
    if chunk.freq.iter().any(|f| !f.is_finite()) || chunk.time.iter().any(|t| !t.is_finite()) {
        return err("freq and time must be finite");
    }
    for (&a, &b) in chunk.antenna1.iter().zip(chunk.antenna2) {
        if a as usize >= chunk.nant || b as usize >= chunk.nant {
            return err(format!(
                "antenna index {} or {} not below nant {}",
                a, b, chunk.nant
            ));
        }
    }
    for (i, t) in terms.iter().enumerate() {
        if let Some(message) = t.kind.not_yet() {
            return err(format!("term {i}: {message}"));
        }
        if t.npar != t.kind.npar() {
            return err(format!(
                "term {i}: {:?} has {} parameters per channel, not {}",
                t.kind,
                t.kind.npar(),
                t.npar
            ));
        }
        if t.slot_start.len() != chunk.nant + 1 || t.slot_start[0] != 0 {
            return err(format!(
                "term {i}: slot_start must hold nant + 1 offsets from 0"
            ));
        }
        if t.slot_start.windows(2).any(|w| w[1] < w[0]) {
            return err(format!("term {i}: slot_start must not decrease"));
        }
        let nslot = t.slot_start[chunk.nant];
        if t.slot_time.len() != nslot {
            return err(format!("term {i}: slot_time must hold {nslot} times"));
        }
        if t.slot_time.iter().any(|x| !x.is_finite()) {
            return err(format!("term {i}: slot times must be finite"));
        }
        for a in 0..chunk.nant {
            let s = &t.slot_time[t.slot_start[a]..t.slot_start[a + 1]];
            if s.windows(2).any(|w| w[1] < w[0]) {
                return err(format!(
                    "term {i}: antenna {a}'s slots are not sorted by time"
                ));
            }
        }
        if t.nchan_sol == 0 || t.sol_freq.len() != t.nchan_sol {
            return err(format!(
                "term {i}: sol_freq must hold nchan_sol > 0 frequencies"
            ));
        }
        if t.sol_freq.iter().any(|f| !f.is_finite()) || !t.k_ref_freq.is_finite() {
            return err(format!("term {i}: solution frequencies must be finite"));
        }
        let ncell = nslot * t.nchan_sol * t.npar;
        let nfloat = if t.kind.float_param() { 1 } else { 2 };
        if t.params.len() != ncell * nfloat || t.flags.len() != ncell {
            return err(format!(
                "term {i}: params must hold {} floats and flags {} values",
                ncell * nfloat,
                ncell
            ));
        }
    }
    Ok(())
}

/// One antenna's solutions as float32 series `(slot, chan_sol, par, nf)`:
/// complex parameters as amplitude and phase (`atan2`, not tracked), float
/// parameters as they are. CASA tracks phases only over the rows it reads
/// for one interpolation (`CTTimeInterp1::interpolate` reads the bracketing
/// pair, or one row for `nearest` and exact times, through
/// `fparamArray(rows)`), so tracking is done per pair in `interpolate_time`
/// (task C4b, research/c4b-apply-ms.md; C4a tracked along the whole series).
fn series(t: &Term, ant: usize) -> Vec<f32> {
    let (s0, s1) = (t.slot_start[ant], t.slot_start[ant + 1]);
    let per = t.nchan_sol * t.npar;
    if t.kind.float_param() {
        return t.params[s0 * per..s1 * per].to_vec();
    }
    let n = s1 - s0;
    let mut out = vec![0f32; n * per * 2];
    for s in 0..n {
        for k in 0..per {
            let base = 2 * ((s0 + s) * per + k);
            let (re, im) = (t.params[base], t.params[base + 1]);
            out[2 * (s * per + k)] = re.hypot(im);
            out[2 * (s * per + k) + 1] = im.atan2(re);
        }
    }
    out
}

/// `RIorAPArray::trackPhase` (`RIorAParray.cc`) of `cur` after `prev`:
/// float phases compared with the previous one's plus or minus pi in
/// double, each 2 pi step rounded back to float (run -03 of
/// research/c4a-apply.md found `caltable._track_phase`'s float32 whole
/// turns can differ by an ulp).
fn track(prev: f32, cur: f32) -> f32 {
    use std::f64::consts::{PI, TAU};
    let prev = f64::from(prev);
    let mut cur = cur;
    if f64::from(cur) > prev {
        while f64::from(cur) > prev + PI {
            cur = (f64::from(cur) - TAU) as f32;
        }
    }
    if f64::from(cur) < prev {
        while f64::from(cur) < prev - PI {
            cur = (f64::from(cur) + TAU) as f32;
        }
    }
    cur
}

/// `caltable._interpolate` at one time: the values `(chan_sol, par, nf)`
/// and flags `(chan_sol, par)` of an antenna's series.
fn interpolate_time(
    t: &Term,
    times: &[f64],
    vals: &[f32],
    flags: &[u8],
    at: f64,
    out: &mut [f32],
    oflag: &mut [bool],
) {
    if matches!(t.time_interp, Interp::LinearValid | Interp::NearestValid) {
        interpolate_valid(t, times, vals, flags, at, out, oflag);
        return;
    }
    let n = times.len();
    let per_f = oflag.len();
    let per_v = out.len();
    let reference = (times[0] - 1.0).floor();
    let rel = |x: f64| (x - reference) as f32;
    let x = rel(at);
    let take = |i: usize, out: &mut [f32], oflag: &mut [bool]| {
        out.copy_from_slice(&vals[i * per_v..(i + 1) * per_v]);
        for (o, &f) in oflag.iter_mut().zip(&flags[i * per_f..(i + 1) * per_f]) {
            *o = f != 0;
        }
    };
    if t.time_interp == Interp::Nearest {
        let mut best = 0;
        let mut best_d = (rel(times[0]) - x).abs();
        for (i, &ti) in times.iter().enumerate().skip(1) {
            let d = (rel(ti) - x).abs();
            if d < best_d {
                best = i;
                best_d = d;
            }
        }
        take(best, out, oflag);
        return;
    }
    let first = rel(times[0]);
    let last = rel(times[n - 1]);
    let (i, exact) = if n == 1 || x <= first {
        (0, true)
    } else if x >= last {
        (n - 1, true)
    } else {
        // searchsorted(side='right') - 1 over the float32 relative times.
        let i = times.partition_point(|&ti| rel(ti) <= x) - 1;
        (i, rel(times[i]) == x)
    };
    if exact {
        take(i, out, oflag);
        return;
    }
    let (x0, x1) = (rel(times[i]), rel(times[i + 1]));
    let dx = x - x0;
    let span = x1 - x0;
    let complex = !t.kind.float_param();
    // casacore 3.7.1 `Interpolate1D<Float, Array<Float>>` linear (read in
    // `rang-casacore-cpp:3.7.1`, `Interpolate1D.tcc`):
    // `y1 + ((x - x1) / (x2 - x1)) * (y2 - y1)` in float (task C4b; C4a used
    // `caltable.py`'s `y0 + (x - x0) (y1 - y0) / (x1 - x0)`).
    let frac = dx / span;
    for k in 0..per_v {
        let y0 = vals[i * per_v + k];
        let mut y1 = vals[(i + 1) * per_v + k];
        if complex && k % 2 == 1 {
            y1 = track(y0, y1); // the phase of the pair, tracked
        }
        out[k] = y0 + frac * (y1 - y0);
    }
    for k in 0..per_f {
        oflag[k] = flags[i * per_f + k] != 0 || flags[(i + 1) * per_f + k] != 0;
    }
}

/// `Interp::LinearValid` at one time (`research/calinterp-edge.md` section
/// 2): per solution channel and parameter, `interpolate_time`'s `linear` over
/// that element's unflagged slots only, unflagged; over every slot, flagged,
/// when none is unflagged. Times are relative to `floor(t_r - 1)`, `t_r` the
/// first slot with any unflagged element (CASA's reference for a table whose
/// flagged rows are deleted), the first slot when there is none.
/// `Interp::NearestValid` takes `nearest` over the same slots instead (the
/// first of equal float32 distances: ties go to the earlier slot).
fn interpolate_valid(
    t: &Term,
    times: &[f64],
    vals: &[f32],
    flags: &[u8],
    at: f64,
    out: &mut [f32],
    oflag: &mut [bool],
) {
    let n = times.len();
    let per_f = oflag.len();
    let per_v = out.len();
    let nf = per_v / per_f;
    let r0 = (0..n)
        .find(|&i| flags[i * per_f..(i + 1) * per_f].contains(&0))
        .unwrap_or(0);
    let reference = (times[r0] - 1.0).floor();
    let rel: Vec<f32> = times.iter().map(|&x| (x - reference) as f32).collect();
    let x = (at - reference) as f32;
    let complex = !t.kind.float_param();
    let mut idx: Vec<usize> = Vec::with_capacity(n);
    for e in 0..per_f {
        idx.clear();
        idx.extend((0..n).filter(|&i| flags[i * per_f + e] == 0));
        let none = idx.is_empty();
        if none {
            idx.extend(0..n);
        }
        oflag[e] = none;
        let base = e * nf;
        if t.time_interp == Interp::NearestValid {
            let mut best = idx[0];
            let mut best_d = (rel[best] - x).abs();
            for &i in &idx[1..] {
                let d = (rel[i] - x).abs();
                if d < best_d {
                    best = i;
                    best_d = d;
                }
            }
            out[base..base + nf]
                .copy_from_slice(&vals[best * per_v + base..best * per_v + base + nf]);
            continue;
        }
        let m = idx.len();
        let (j, exact) = if m == 1 || x <= rel[idx[0]] {
            (0, true)
        } else if x >= rel[idx[m - 1]] {
            (m - 1, true)
        } else {
            let j = idx.partition_point(|&i| rel[i] <= x) - 1;
            (j, rel[idx[j]] == x)
        };
        if exact {
            let i = idx[j];
            out[base..base + nf].copy_from_slice(&vals[i * per_v + base..i * per_v + base + nf]);
            continue;
        }
        let (i0, i1) = (idx[j], idx[j + 1]);
        let frac = (x - rel[i0]) / (rel[i1] - rel[i0]);
        for q in 0..nf {
            let y0 = vals[i0 * per_v + base + q];
            let mut y1 = vals[i1 * per_v + base + q];
            if complex && q == 1 {
                y1 = track(y0, y1);
            }
            out[base + q] = y0 + frac * (y1 - y0);
        }
    }
}

/// `caltable._resample_freq` (`linear`) or the nearest unflagged channel
/// (`nearest`): per parameter, the values `(nchan, par, nf)` and flags
/// `(nchan, par)` at the data channels `fout[c0..c0 + nchan]` (`nchan` as
/// `oflag` holds) from the time-interpolated `(chan_sol, par, nf)` values.
/// GHz abscissae; `fout` is the window's whole band, so a channel's value
/// does not depend on the slice (issue #476).
#[allow(clippy::too_many_arguments)]
fn resample_freq(
    t: &Term,
    fin: &[f64],
    fout: &[f64],
    c0: usize,
    vals: &[f32],
    flags: &[bool],
    nf: usize,
    good: &mut Vec<usize>,
    y: &mut Vec<f32>,
    out: &mut [f32],
    oflag: &mut [bool],
) {
    let npar = t.npar;
    let nout = oflag.len() / npar;
    for p in 0..npar {
        good.clear();
        good.extend((0..t.nchan_sol).filter(|&c| !flags[c * npar + p]));
        if good.is_empty() {
            for c in 0..nout {
                oflag[c * npar + p] = true;
                for q in 0..nf {
                    out[(c * npar + p) * nf + q] = 0.0;
                }
            }
            continue;
        }
        for c in 0..nout {
            oflag[c * npar + p] = false;
        }
        // Over the whole band, whatever slice is filled, so that a channel
        // gets the same value in every slice.
        let same = good.len() == fout.len()
            && good
                .iter()
                .zip(fout)
                .all(|(&g, &f)| (f - fin[g]).abs() <= 1e-10);
        let m = good.len();
        let (lo, hi) = (fin[good[0]], fin[good[m - 1]]);
        for q in 0..nf {
            y.clear();
            y.extend(good.iter().map(|&g| vals[(g * npar + p) * nf + q]));
            if same {
                for c in 0..nout {
                    out[(c * npar + p) * nf + q] = y[c0 + c];
                }
                continue;
            }
            if !t.kind.float_param() && q == 1 {
                // Unwrap the phase in float32 as `CTPatchedInterp::
                // resampleInFreq` does, for both modes: the difference of two
                // floats compared with pi, each 2 pi step rounded back to
                // float. Large unwrapped phases lose precision there, and the
                // result must lose it the same way (runs -03 and -04 of
                // research/c4a-apply.md; `caltable.py` unwraps in float64 and
                // casts once, and only for `linear`).
                for i in 1..y.len() {
                    let prev = y[i - 1];
                    while f64::from(y[i] - prev) > std::f64::consts::PI {
                        y[i] = (f64::from(y[i]) - std::f64::consts::TAU) as f32;
                    }
                    while f64::from(y[i] - prev) < -std::f64::consts::PI {
                        y[i] = (f64::from(y[i]) + std::f64::consts::TAU) as f32;
                    }
                }
            }
            // Nearest beyond the end channels, then casacore's
            // `InterpolateArray1D<Double, Float>` inside (`InterpolateArray1D.tcc`
            // of casacore 3.7.1): `frac = (x - x1) / (x2 - x1)` in double,
            // `y1 + frac * (y2 - y1)` with the difference in float.
            let (lo_v, hi_v) = (y[0], y[m - 1]);
            for (c, &x) in fout[c0..c0 + nout].iter().enumerate() {
                let r = if x >= hi {
                    hi_v
                } else if x <= lo {
                    lo_v
                } else {
                    let i = good.partition_point(|&g| fin[g] <= x) - 1;
                    let i = i.min(m - 2);
                    let (x0, x1) = (fin[good[i]], fin[good[i + 1]]);
                    if t.freq_interp == Interp::Nearest {
                        // Ties to the lower channel, as casacore.
                        if (x1 - x).abs() < (x0 - x).abs() {
                            y[i + 1]
                        } else {
                            y[i]
                        }
                    } else {
                        let frac = (x - x0) / (x1 - x0);
                        (f64::from(y[i]) + frac * f64::from(y[i + 1] - y[i])) as f32
                    }
                };
                out[(c * npar + p) * nf + q] = r;
            }
        }
    }
}

/// The per-receptor values of one term at one (antenna, time) for the data
/// channels `fout_ghz[c0..c0 + out.len()]` of the window's band. An antenna
/// without solutions is flagged (values 1), as `caltable.jones_terms`.
#[allow(clippy::too_many_arguments)]
fn fill(
    t: &Term,
    ant: usize,
    series_vals: &[f32],
    at: f64,
    fin_ghz: &[f64],
    fout_ghz: &[f64],
    c0: usize,
    k_ref_ghz: f64,
    out: &mut [Rec],
) {
    let (s0, s1) = (t.slot_start[ant], t.slot_start[ant + 1]);
    if s0 == s1 {
        for r in out.iter_mut() {
            *r = Rec {
                v: [C::ONE; 2],
                f: [true; 2],
            };
        }
        return;
    }
    let nf = if t.kind.float_param() { 1 } else { 2 };
    let per_f = t.nchan_sol * t.npar;
    let mut tv = vec![0f32; per_f * nf];
    let mut tf = vec![false; per_f];
    interpolate_time(
        t,
        &t.slot_time[s0..s1],
        series_vals,
        &t.flags[s0 * per_f..s1 * per_f],
        at,
        &mut tv,
        &mut tf,
    );
    let nout = out.len();
    let mut fv = vec![0f32; nout * t.npar * nf];
    let mut ff = vec![false; nout * t.npar];
    let (mut good, mut y) = (Vec::new(), Vec::new());
    resample_freq(
        t, fin_ghz, fout_ghz, c0, &tv, &tf, nf, &mut good, &mut y, &mut fv, &mut ff,
    );
    let npar = t.npar;
    for (c, r) in out.iter_mut().enumerate() {
        let par = |p: usize| -> C {
            let base = (c * npar + p) * nf;
            if nf == 1 {
                C::new(f64::from(fv[base]), 0.0)
            } else {
                let (a, ph) = (fv[base], fv[base + 1]);
                C::new(f64::from(a * ph.cos()), f64::from(a * ph.sin()))
            }
        };
        let flag = |p: usize| ff[c * npar + p];
        *r = match t.kind {
            Kind::K | Kind::KCross => {
                let dnu = fout_ghz[c0 + c] - k_ref_ghz;
                let v: [C; 2] = std::array::from_fn(|p| {
                    let phase = std::f64::consts::TAU * par(p).re * dnu;
                    C::new(phase.cos(), phase.sin())
                });
                Rec {
                    v,
                    f: [flag(0), flag(1)],
                }
            }
            Kind::T => Rec {
                v: [par(0), par(0)],
                f: [flag(0), flag(0)],
            },
            Kind::Xf => Rec {
                v: [par(0), C::ONE],
                f: [flag(0), flag(0)],
            },
            _ => Rec {
                v: [par(0), par(1)],
                f: [flag(0), flag(1)],
            },
        };
    }
}

/// Correct or corrupt `chunk` by `terms` into `out_data` (interleaved
/// complex64, as `data`) and `out_flags` (input flags OR the terms' flags).
/// `threads` 0 uses the current rayon pool.
pub fn apply(
    chunk: &Chunk,
    terms: &[Term],
    direction: Direction,
    threads: usize,
    out_data: &mut [f32],
    out_flags: &mut [u8],
) -> Result<(), String> {
    check(chunk, terms)?;
    if out_data.len() != chunk.data.len() || out_flags.len() != chunk.flags.len() {
        return err("outputs must have the shapes of data and flags");
    }
    if threads == 0 {
        run(chunk, terms, direction, out_data, out_flags);
        return Ok(());
    }
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads)
        .build()
        .map_err(|e| e.to_string())?;
    pool.install(|| run(chunk, terms, direction, out_data, out_flags));
    Ok(())
}

/// One term's values for a chunk (issue #476): one row of Recs per
/// (antenna, time) pair in use, except that an antenna with at most one slot
/// has a single row for all its times (time interpolation of one slot, or of
/// none, does not depend on the time), and only the chunk's `nchan` channels
/// of the window are filled, or one channel for a channel-invariant term (one
/// solution channel and not K or KCROSS, whose phase is per channel: the
/// frequency resampling of one channel is that channel's value, or flagged,
/// on every channel). The Recs are those of the full-band table built per
/// pair, value for value.
struct Table {
    recs: Vec<Rec>,
    /// The row of each (antenna, time) pair.
    row: Vec<usize>,
    /// Recs per row: `nchan`, or 1 for a channel-invariant term.
    width: usize,
    /// Rec step per data channel: 1, or 0 for a channel-invariant term.
    step: usize,
}

impl Table {
    fn new(
        t: &Term,
        nant: usize,
        pairs: &[(usize, f64)],
        fout_ghz: &[f64],
        first: usize,
        nchan: usize,
    ) -> Table {
        let invariant = t.nchan_sol == 1 && !t.kind.float_param();
        let (width, step) = if invariant { (1, 0) } else { (nchan, 1) };
        let one_row = |a: usize| t.slot_start[a + 1] - t.slot_start[a] <= 1;
        let mut ant_row = vec![usize::MAX; nant];
        let mut reps: Vec<(usize, f64)> = Vec::new();
        let row: Vec<usize> = pairs
            .iter()
            .map(|&(a, at)| {
                if one_row(a) && ant_row[a] != usize::MAX {
                    return ant_row[a];
                }
                reps.push((a, at));
                if one_row(a) {
                    ant_row[a] = reps.len() - 1;
                }
                reps.len() - 1
            })
            .collect();
        let fin_ghz: Vec<f64> = t.sol_freq.iter().map(|f| f / 1e9).collect();
        let k_ref_ghz = t.k_ref_freq / 1e9;
        let mut needed = vec![false; nant];
        for &(a, _) in &reps {
            needed[a] = true;
        }
        let ser: Vec<Vec<f32>> = (0..nant)
            .into_par_iter()
            .map(|a| if needed[a] { series(t, a) } else { Vec::new() })
            .collect();
        let mut recs = vec![Rec::default(); reps.len() * width];
        recs.par_chunks_mut(width)
            .zip(reps.par_iter())
            .for_each(|(out, &(a, at))| {
                fill(t, a, &ser[a], at, &fin_ghz, fout_ghz, first, k_ref_ghz, out)
            });
        Table {
            recs,
            row,
            width,
            step,
        }
    }
}

fn run(
    chunk: &Chunk,
    terms: &[Term],
    direction: Direction,
    out_data: &mut [f32],
    out_flags: &mut [u8],
) {
    let (nrow, nchan, nant) = (chunk.nrow, chunk.nchan, chunk.nant);
    // Unique row times (exact), and the (antenna, time) pairs in use.
    let mut times: Vec<f64> = chunk.time.to_vec();
    times.sort_by(|a, b| a.total_cmp(b));
    times.dedup();
    let ntime = times.len();
    let tindex: Vec<usize> = chunk
        .time
        .iter()
        .map(|t| times.partition_point(|x| x < t))
        .collect();
    let mut used = vec![false; nant * ntime];
    for r in 0..nrow {
        used[chunk.antenna1[r] as usize * ntime + tindex[r]] = true;
        used[chunk.antenna2[r] as usize * ntime + tindex[r]] = true;
    }
    let mut pair = vec![usize::MAX; nant * ntime];
    let mut pairs = Vec::new();
    for (k, &u) in used.iter().enumerate() {
        if u {
            pair[k] = pairs.len();
            pairs.push((k / ntime, times[k % ntime]));
        }
    }
    // Terms in VisCal order (stable for equal keys).
    let mut order: Vec<usize> = (0..terms.len()).collect();
    order.sort_by_key(|&i| terms[i].kind.type_key());
    if direction == Direction::Corrupt {
        order.reverse();
    }
    if nchan == 0 {
        return;
    }
    let fout_ghz: Vec<f64> = chunk.freq.iter().map(|f| f / 1e9).collect();
    let first = chunk.first_chan;
    let tables: Vec<Table> = order
        .iter()
        .map(|&i| Table::new(&terms[i], nant, &pairs, &fout_ghz, first, nchan))
        .collect();
    let kinds: Vec<Kind> = order.iter().map(|&i| terms[i].kind).collect();
    // Issue #516: per row, per tile of channels, one pass per term over the
    // tile with the term's kind, its step and the direction matched outside
    // the channel loop; values stay in f64 between terms, as in the loop per
    // channel. Every cell sees the same operations on the same values in the
    // same order as there (`row_per_channel`, kept for the tests), so the
    // output is the same bit for bit.
    let flag_order: Vec<usize> = match direction {
        Direction::Correct => (0..kinds.len()).collect(),
        Direction::Corrupt => (0..kinds.len()).rev().collect(),
    };
    out_data
        .par_chunks_mut(8 * nchan.max(1))
        .zip(out_flags.par_chunks_mut(4 * nchan.max(1)))
        .enumerate()
        .for_each(|(r, (od, of))| {
            let p1 = pair[chunk.antenna1[r] as usize * ntime + tindex[r]];
            let p2 = pair[chunk.antenna2[r] as usize * ntime + tindex[r]];
            // Each term's first Rec of both antennas in this row, and the
            // step per channel (0 for a channel-invariant term).
            let at: Vec<(usize, usize, usize)> = tables
                .iter()
                .map(|t| (t.row[p1] * t.width, t.row[p2] * t.width, t.step))
                .collect();
            let base = r * nchan;
            run_row(
                chunk,
                &tables,
                &kinds,
                &flag_order,
                &at,
                direction,
                base,
                nchan,
                od,
                of,
            );
        });
}

#[inline(always)]
#[allow(clippy::too_many_arguments)]
fn run_row_body(
    chunk: &Chunk,
    tables: &[Table],
    kinds: &[Kind],
    flag_order: &[usize],
    at: &[(usize, usize, usize)],
    direction: Direction,
    base: usize,
    nchan: usize,
    od: &mut [f32],
    of: &mut [u8],
) {
    let mut v = [[C::default(); 4]; TILE];
    let mut f = [[false; 4]; TILE];
    let mut c0 = 0;
    while c0 < nchan {
        let n = TILE.min(nchan - c0);
        let (v, f) = (&mut v[..n], &mut f[..n]);
        for (j, (vj, fj)) in v.iter_mut().zip(f.iter_mut()).enumerate() {
            let cell = base + c0 + j;
            *vj = std::array::from_fn(|k| {
                C::new(
                    f64::from(chunk.data[8 * cell + 2 * k]),
                    f64::from(chunk.data[8 * cell + 2 * k + 1]),
                )
            });
            *fj = std::array::from_fn(|k| chunk.flags[4 * cell + k] != 0);
        }
        // Flags, in VisCal (correct) order for both directions.
        for &k in flag_order {
            let (bp, bq, step) = at[k];
            let recs = &tables[k].recs[..];
            if kinds[k] == Kind::Df {
                flag_df(f, recs, bp + c0 * step, bq + c0 * step, step);
            } else if kinds[k] == Kind::DfLls {
                flag_general(f, recs, bp + c0 * step, bq + c0 * step, step);
            } else {
                flag_diag(f, recs, bp + c0 * step, bq + c0 * step, step);
            }
        }
        for (k, &kind) in kinds.iter().enumerate() {
            let (bp, bq, step) = at[k];
            let recs = &tables[k].recs[..];
            let (bp, bq) = (bp + c0 * step, bq + c0 * step);
            if kind == Kind::DfLls {
                match direction {
                    Direction::Correct => apply_dflls::<true>(v, recs, bp, bq, step),
                    Direction::Corrupt => apply_dflls::<false>(v, recs, bp, bq, step),
                }
                continue;
            }
            match (kind == Kind::Df, direction) {
                (true, Direction::Correct) => apply_df::<true>(v, recs, bp, bq, step),
                (true, Direction::Corrupt) => apply_df::<false>(v, recs, bp, bq, step),
                (false, Direction::Correct) => apply_diag::<true>(v, recs, bp, bq, step),
                (false, Direction::Corrupt) => apply_diag::<false>(v, recs, bp, bq, step),
            }
        }
        for (j, (vj, fj)) in v.iter().zip(f.iter()).enumerate() {
            let c = c0 + j;
            for k in 0..4 {
                od[8 * c + 2 * k] = vj[k].re as f32;
                od[8 * c + 2 * k + 1] = vj[k].im as f32;
                of[4 * c + k] = u8::from(fj[k]);
            }
        }
        c0 += n;
    }
}

#[allow(clippy::too_many_arguments)]
fn run_row_scalar(
    chunk: &Chunk,
    tables: &[Table],
    kinds: &[Kind],
    flag_order: &[usize],
    at: &[(usize, usize, usize)],
    direction: Direction,
    base: usize,
    nchan: usize,
    od: &mut [f32],
    of: &mut [u8],
) {
    run_row_body(
        chunk, tables, kinds, flag_order, at, direction, base, nchan, od, of,
    );
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
#[allow(clippy::too_many_arguments)]
unsafe fn run_row_avx2(
    chunk: &Chunk,
    tables: &[Table],
    kinds: &[Kind],
    flag_order: &[usize],
    at: &[(usize, usize, usize)],
    direction: Direction,
    base: usize,
    nchan: usize,
    od: &mut [f32],
    of: &mut [u8],
) {
    run_row_body(
        chunk, tables, kinds, flag_order, at, direction, base, nchan, od, of,
    );
}

#[allow(clippy::too_many_arguments)]
fn run_row(
    chunk: &Chunk,
    tables: &[Table],
    kinds: &[Kind],
    flag_order: &[usize],
    at: &[(usize, usize, usize)],
    direction: Direction,
    base: usize,
    nchan: usize,
    od: &mut [f32],
    of: &mut [u8],
) {
    #[cfg(target_arch = "x86_64")]
    if has_avx2() {
        // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
        unsafe {
            run_row_avx2(
                chunk, tables, kinds, flag_order, at, direction, base, nchan, od, of,
            )
        };
        return;
    }
    run_row_scalar(
        chunk, tables, kinds, flag_order, at, direction, base, nchan, od, of,
    );
}

/// Channels per tile of `run`'s per-term passes (issue #516): 64 cells of
/// four f64 complex values (4 KiB) and their flags stay in L1.
const TILE: usize = 64;

/// The correlations and the receptors (antenna 1's, antenna 2's) they take.
const POLS: [(usize, usize); 4] = [(0, 0), (0, 1), (1, 0), (1, 1)];

/// A diagonal term's flags over a tile: `f[k] |= gp.f[a] || gq.f[b]`.
/// `bp`, `bq` are the tile's first Recs, `step` 0 or 1.
#[inline(always)]
fn flag_diag(f: &mut [[bool; 4]], recs: &[Rec], bp: usize, bq: usize, step: usize) {
    if step == 0 {
        let (gp, gq) = (recs[bp], recs[bq]);
        let bad: [bool; 4] = std::array::from_fn(|k| gp.f[POLS[k].0] || gq.f[POLS[k].1]);
        if bad == [false; 4] {
            return;
        }
        for fj in f.iter_mut() {
            for k in 0..4 {
                fj[k] |= bad[k];
            }
        }
        return;
    }
    let (rp, rq) = (&recs[bp..bp + f.len()], &recs[bq..bq + f.len()]);
    for ((fj, gp), gq) in f.iter_mut().zip(rp).zip(rq) {
        for (k, &(a, b)) in POLS.iter().enumerate() {
            fj[k] |= gp.f[a] || gq.f[b];
        }
    }
}

/// Df's flags over a tile: `JonesGenLin::flagRight` then `flagLeft`
/// (`Jones.cc`): a cross hand is flagged by a bad leakage it uses or by a
/// flagged parallel hand, input flags included; Df never flags XX or YY.
#[inline(always)]
fn flag_df(f: &mut [[bool; 4]], recs: &[Rec], bp: usize, bq: usize, step: usize) {
    for (j, fj) in f.iter_mut().enumerate() {
        let (gp, gq) = (&recs[bp + j * step], &recs[bq + j * step]);
        fj[1] |= gp.f[0] || fj[3] || gq.f[1] || fj[0];
        fj[2] |= gp.f[1] || fj[0] || gq.f[0] || fj[3];
    }
}

/// Smith's complex division by one divisor (`C::div`, NumPy's complex128
/// division) with its branch, ratio and scale worked out once (issue #516):
/// `Divisor::new(o).div(a)` is `a.div(o)` bit for bit, NaN and zero
/// divisors included.
#[derive(Clone, Copy, Debug)]
enum Divisor {
    /// `o == 0`: divide both parts by `|o.re|` (0).
    Zero(f64),
    /// `|o.re| >= |o.im|`.
    Re { rat: f64, scl: f64 },
    /// `|o.re| < |o.im|`, or NaN.
    Im { rat: f64, scl: f64 },
}

impl Divisor {
    #[inline(always)]
    fn new(o: C) -> Divisor {
        let (br, bi) = (o.re, o.im);
        if br.abs() >= bi.abs() {
            if br == 0.0 && bi == 0.0 {
                return Divisor::Zero(br.abs());
            }
            let rat = bi / br;
            let scl = 1.0 / (br + bi * rat);
            Divisor::Re { rat, scl }
        } else {
            let rat = br / bi;
            let scl = 1.0 / (bi + br * rat);
            Divisor::Im { rat, scl }
        }
    }

    #[inline(always)]
    fn div(self, a: C) -> C {
        let (ar, ai) = (a.re, a.im);
        match self {
            Divisor::Zero(d) => C::new(ar / d, ai / d),
            Divisor::Re { rat, scl } => C::new((ar + ai * rat) * scl, (ai - ar * rat) * scl),
            Divisor::Im { rat, scl } => C::new((ar * rat + ai) * scl, (ai * rat - ar) * scl),
        }
    }
}

/// A diagonal term's element product `g_a conj(g_b)` for one correlation,
/// `None` when both receptors are flagged. `JonesDiag::setMatByOk`: a bad
/// receptor is 1 on its own side only; the other side is still applied, as
/// CASA writes it (task C4b, research/c4b-apply-ms.md).
#[inline(always)]
fn diag_gain(gp: &Rec, gq: &Rec, a: usize, b: usize) -> Option<C> {
    if gp.f[a] && gq.f[b] {
        return None;
    }
    let ga = if gp.f[a] { C::ONE } else { gp.v[a] };
    let gb = if gq.f[b] { C::ONE } else { gq.v[b] };
    Some(ga.mul(gb.conj()))
}

/// A diagonal term over a tile: `V / g` (correct) or `V g` (corrupt) per
/// correlation. A channel-invariant term (`step` 0) forms its four products,
/// and for correct their divisors, once for the tile.
#[inline(always)]
fn apply_diag<const CORRECT: bool>(
    v: &mut [[C; 4]],
    recs: &[Rec],
    bp: usize,
    bq: usize,
    step: usize,
) {
    if step == 0 {
        let (gp, gq) = (recs[bp], recs[bq]);
        let g: [Option<C>; 4] = std::array::from_fn(|k| diag_gain(&gp, &gq, POLS[k].0, POLS[k].1));
        if CORRECT {
            let d: [Option<Divisor>; 4] = std::array::from_fn(|k| g[k].map(Divisor::new));
            for vj in v.iter_mut() {
                for k in 0..4 {
                    if let Some(d) = d[k] {
                        vj[k] = d.div(vj[k]);
                    }
                }
            }
        } else {
            for vj in v.iter_mut() {
                for k in 0..4 {
                    if let Some(g) = g[k] {
                        vj[k] = vj[k].mul(g);
                    }
                }
            }
        }
        return;
    }
    let (rp, rq) = (&recs[bp..bp + v.len()], &recs[bq..bq + v.len()]);
    for ((vj, gp), gq) in v.iter_mut().zip(rp).zip(rq) {
        for (k, &(a, b)) in POLS.iter().enumerate() {
            if let Some(g) = diag_gain(gp, gq, a, b) {
                vj[k] = if CORRECT { vj[k].div(g) } else { vj[k].mul(g) };
            }
        }
    }
}

/// Df's leakages as applied: `JonesGenLin::setMatByOk` after `invert`: when
/// either leakage of an antenna is bad, both inverted elements become 1,
/// which is d = -1 in the formula of `apply_df`.
#[inline(always)]
fn leak(r: &Rec) -> [C; 2] {
    if r.f[0] || r.f[1] {
        [C::new(-1.0, 0.0); 2]
    } else {
        r.v
    }
}

/// Df over a tile: `XY -/+= d_x,p YY + conj(d_y,q) XX`,
/// `YX -/+= d_y,p XX + conj(d_x,q) YY` (minus to correct).
#[inline(always)]
fn apply_df<const CORRECT: bool>(
    v: &mut [[C; 4]],
    recs: &[Rec],
    bp: usize,
    bq: usize,
    step: usize,
) {
    for (j, vj) in v.iter_mut().enumerate() {
        let (dp, dq) = (leak(&recs[bp + j * step]), leak(&recs[bq + j * step]));
        let (xx, yy) = (vj[0], vj[3]);
        let dxy = dp[0].mul(yy).add(dq[1].conj().mul(xx));
        let dyx = dp[1].mul(xx).add(dq[0].conj().mul(yy));
        if CORRECT {
            vj[1] = vj[1].sub(dxy);
            vj[2] = vj[2].sub(dyx);
        } else {
            vj[1] = vj[1].add(dxy);
            vj[2] = vj[2].add(dyx);
        }
    }
}

/// A general term's flags over a tile (DfLLS, issue #97): `Jones::flagRight`
/// then `flagLeft` for a general Jones: all four correlations when either
/// leakage of either antenna is bad or any correlation is flagged.
#[inline(always)]
fn flag_general(f: &mut [[bool; 4]], recs: &[Rec], bp: usize, bq: usize, step: usize) {
    for (j, fj) in f.iter_mut().enumerate() {
        let (gp, gq) = (&recs[bp + j * step], &recs[bq + j * step]);
        if gp.f[0] || gp.f[1] || gq.f[0] || gq.f[1] || fj.iter().any(|&x| x) {
            *fj = [true; 4];
        }
    }
}

/// DfLLS's Jones of one antenna, `[[1, d_x], [d_y, 1]]` row-major, or its
/// inverse to correct; the identity when either leakage is bad
/// (`Jones::setMatByOk` for a general Jones).
#[inline(always)]
fn dflls_jones<const CORRECT: bool>(r: &Rec) -> [C; 4] {
    let zero = C::default();
    if r.f[0] || r.f[1] {
        return [C::ONE, zero, zero, C::ONE];
    }
    let (dx, dy) = (r.v[0], r.v[1]);
    if !CORRECT {
        return [C::ONE, dx, dy, C::ONE];
    }
    let det = Divisor::new(C::ONE.sub(dx.mul(dy)));
    [
        det.div(C::ONE),
        det.div(zero.sub(dx)),
        det.div(zero.sub(dy)),
        det.div(C::ONE),
    ]
}

/// `a V b^H` for 2x2 matrices stored row-major (XX, XY, YX, YY).
#[inline(always)]
fn sandwich(a: &[C; 4], v: &[C; 4], b: &[C; 4]) -> [C; 4] {
    let av = [
        a[0].mul(v[0]).add(a[1].mul(v[2])),
        a[0].mul(v[1]).add(a[1].mul(v[3])),
        a[2].mul(v[0]).add(a[3].mul(v[2])),
        a[2].mul(v[1]).add(a[3].mul(v[3])),
    ];
    [
        av[0].mul(b[0].conj()).add(av[1].mul(b[1].conj())),
        av[0].mul(b[2].conj()).add(av[1].mul(b[3].conj())),
        av[2].mul(b[0].conj()).add(av[3].mul(b[1].conj())),
        av[2].mul(b[2].conj()).add(av[3].mul(b[3].conj())),
    ]
}

/// DfLLS over a tile: `J_p^-1 V J_q^-H` (correct) or `J_p V J_q^H`.
#[inline(always)]
fn apply_dflls<const CORRECT: bool>(
    v: &mut [[C; 4]],
    recs: &[Rec],
    bp: usize,
    bq: usize,
    step: usize,
) {
    for (j, vj) in v.iter_mut().enumerate() {
        let jp = dflls_jones::<CORRECT>(&recs[bp + j * step]);
        let jq = dflls_jones::<CORRECT>(&recs[bq + j * step]);
        *vj = sandwich(&jp, vj, &jq);
    }
}

/// One term's CASA `calcWtScale` at one (antenna, time), per receptor (task
/// calwt-terms, `research/calwt-terms.md` section 2): for B, G and T the
/// mean of the squared amplitude over the solution channels unflagged after
/// time interpolation (`BJones::calcWtScale`, as `snel.applycal._b_scale`;
/// for a one-channel G or T this is `|g|^2`, 1 under a flag), 1 when no
/// channel is unflagged or the antenna has no solutions. K, KCROSS, Xf, Df
/// and P force `calWt` off in CASA and scale by 1.
fn wt_scale(t: &Term, ant: usize, series_vals: &[f32], at: f64) -> [f64; 2] {
    if !matches!(t.kind, Kind::B | Kind::G | Kind::T) {
        return [1.0; 2];
    }
    let (s0, s1) = (t.slot_start[ant], t.slot_start[ant + 1]);
    if s0 == s1 {
        return [1.0; 2];
    }
    let per_f = t.nchan_sol * t.npar;
    let mut tv = vec![0f32; per_f * 2];
    let mut tf = vec![false; per_f];
    interpolate_time(
        t,
        &t.slot_time[s0..s1],
        series_vals,
        &t.flags[s0 * per_f..s1 * per_f],
        at,
        &mut tv,
        &mut tf,
    );
    std::array::from_fn(|h| {
        let p = if t.npar == 1 { 0 } else { h };
        let (mut sum, mut n) = (0f64, 0usize);
        for c in 0..t.nchan_sol {
            let k = c * t.npar + p;
            if !tf[k] {
                let a = f64::from(tv[2 * k]);
                sum += a * a;
                n += 1;
            }
        }
        if n > 0 { sum / n as f64 } else { 1.0 }
    })
}

/// CASA's `calwt` weight factor of a solve (task calwt-terms,
/// `research/calwt-terms.md` section 2): per row and correlation (XX, XY,
/// YX, YY) `F(p, h) F(q, h')` into `out` (`4 nrow` values), `F(a, h)` the
/// product over `terms` of each term's `wt_scale` at the row's time. The
/// caller passes the tables that correct the data of the solve; kinds that
/// do not scale weights give 1. Only `chunk.time`, `antenna1`, `antenna2`
/// and `nant` are read (`nchan` may be 0). Per-(antenna, time) scales are
/// computed once for the unique times in use: memory `O(nrow + ntime nant)`.
pub fn calwt_scale(
    chunk: &Chunk,
    terms: &[Term],
    threads: usize,
    out: &mut [f64],
) -> Result<(), String> {
    check(chunk, terms)?;
    if out.len() != 4 * chunk.nrow {
        return err("out must hold 4 values per row");
    }
    let body = |out: &mut [f64]| {
        let (nrow, nant) = (chunk.nrow, chunk.nant);
        let mut times: Vec<f64> = chunk.time.to_vec();
        times.sort_by(|a, b| a.total_cmp(b));
        times.dedup();
        let ntime = times.len();
        let tindex: Vec<usize> = chunk
            .time
            .iter()
            .map(|t| times.partition_point(|x| x < t))
            .collect();
        let mut used = vec![false; nant * ntime];
        for r in 0..nrow {
            used[chunk.antenna1[r] as usize * ntime + tindex[r]] = true;
            used[chunk.antenna2[r] as usize * ntime + tindex[r]] = true;
        }
        let series_all: Vec<Vec<Vec<f32>>> = terms
            .iter()
            .map(|t| (0..nant).into_par_iter().map(|a| series(t, a)).collect())
            .collect();
        let scale: Vec<[f64; 2]> = (0..nant * ntime)
            .into_par_iter()
            .map(|k| {
                if !used[k] {
                    return [1.0; 2];
                }
                let (a, at) = (k / ntime, times[k % ntime]);
                let mut s = [1.0f64; 2];
                for (t, ser) in terms.iter().zip(&series_all) {
                    let w = wt_scale(t, a, &ser[a], at);
                    s[0] *= w[0];
                    s[1] *= w[1];
                }
                s
            })
            .collect();
        out.par_chunks_mut(4).enumerate().for_each(|(r, o)| {
            let sp = scale[chunk.antenna1[r] as usize * ntime + tindex[r]];
            let sq = scale[chunk.antenna2[r] as usize * ntime + tindex[r]];
            o[0] = sp[0] * sq[0];
            o[1] = sp[0] * sq[1];
            o[2] = sp[1] * sq[0];
            o[3] = sp[1] * sq[1];
        });
    };
    if threads == 0 {
        body(out);
        return Ok(());
    }
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads)
        .build()
        .map_err(|e| e.to_string())?;
    pool.install(|| body(out));
    Ok(())
}

/// A general 2x2 term on its own solution bins (task C4b): the gains of
/// `snel.core.solve_complex`, `(time_bin, freq_bin, antenna, 2, 2)`.
pub struct BinnedJones<'a> {
    pub ntime_bins: usize,
    pub nfreq_bins: usize,
    /// Interleaved complex128 `(t, f, ant, 2, 2)`, row-major elements
    /// `[[XX, XY], [YX, YY]]`.
    pub gains: &'a [f64],
    /// `(t, f, ant)`: nonzero where the gain is valid.
    pub valid: &'a [u8],
    /// The time bin of each row and the frequency bin of each channel.
    pub time_bin: &'a [u32],
    pub freq_bin: &'a [u32],
}

type M2 = [C; 4];

/// The inverse of a 2x2 matrix, or None when it is singular or not finite.
#[inline(always)]
fn inverse(m: &M2) -> Option<M2> {
    let det = m[0].mul(m[3]).sub(m[1].mul(m[2]));
    if !(det.re.is_finite() && det.im.is_finite()) || (det.re == 0.0 && det.im == 0.0) {
        return None;
    }
    let one = C::ONE;
    let r = one.div(det);
    let neg = |c: C| C::new(-c.re, -c.im);
    Some([m[3].mul(r), neg(m[1]).mul(r), neg(m[2]).mul(r), m[0].mul(r)])
}

#[inline(always)]
fn mat_mul(a: &M2, b: &M2) -> M2 {
    [
        a[0].mul(b[0]).add(a[1].mul(b[2])),
        a[0].mul(b[1]).add(a[1].mul(b[3])),
        a[2].mul(b[0]).add(a[3].mul(b[2])),
        a[2].mul(b[1]).add(a[3].mul(b[3])),
    ]
}

#[inline(always)]
fn adjoint(a: &M2) -> M2 {
    [a[0].conj(), a[2].conj(), a[1].conj(), a[3].conj()]
}

#[inline(always)]
fn binned_mats_chunk_body(
    gains: &[f64],
    valid: &[u8],
    s0: usize,
    direction: Direction,
    out: &mut [Option<M2>],
) {
    for (j, slot) in out.iter_mut().enumerate() {
        let s = s0 + j;
        if valid[s] == 0 {
            *slot = None;
            continue;
        }
        let g = &gains[8 * s..8 * s + 8];
        let m: M2 = std::array::from_fn(|k| C::new(g[2 * k], g[2 * k + 1]));
        *slot = inverse(&m).map(|inv| match direction {
            Direction::Correct => inv,
            Direction::Corrupt => m,
        });
    }
}

fn binned_mats_chunk_scalar(
    gains: &[f64],
    valid: &[u8],
    s0: usize,
    direction: Direction,
    out: &mut [Option<M2>],
) {
    binned_mats_chunk_body(gains, valid, s0, direction, out);
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn binned_mats_chunk_avx2(
    gains: &[f64],
    valid: &[u8],
    s0: usize,
    direction: Direction,
    out: &mut [Option<M2>],
) {
    binned_mats_chunk_body(gains, valid, s0, direction, out);
}

/// Per solution of a binned term: the matrix applied on each side (the
/// inverse to correct, the gain to corrupt), or None when the gain is
/// invalid, singular or not finite.
fn binned_mats(gains: &[f64], valid: &[u8], nsol: usize, direction: Direction) -> Vec<Option<M2>> {
    let mut out = vec![None; nsol];
    out.par_chunks_mut(TILE).enumerate().for_each(|(b, chunk)| {
        let s0 = b * TILE;
        #[cfg(target_arch = "x86_64")]
        if has_avx2() {
            // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
            unsafe { binned_mats_chunk_avx2(gains, valid, s0, direction, chunk) };
            return;
        }
        binned_mats_chunk_scalar(gains, valid, s0, direction, chunk);
    });
    out
}

/// One cell (four interleaved complex64 correlations) through the two
/// sides, in float64, cast back to complex64 into `out` (which may hold the
/// same values as `d`); a bad side (None) is the identity.
#[inline(always)]
fn apply_cell(mp: Option<M2>, mq: Option<M2>, d: &[f32], out: &mut [f32]) {
    let mut v: M2 = std::array::from_fn(|k| C::new(f64::from(d[2 * k]), f64::from(d[2 * k + 1])));
    if let Some(p) = mp {
        v = mat_mul(&p, &v);
    }
    if let Some(q) = mq {
        v = mat_mul(&v, &adjoint(&q));
    }
    for k in 0..4 {
        out[2 * k] = v[k].re as f32;
        out[2 * k + 1] = v[k].im as f32;
    }
}

/// A binned term prepared once for many rows (P9's apply half,
/// `research/p9-selfcal-io.md` section 6): GeMClean's reader corrects the
/// rows it reads with it, with [`apply_jones`]'s arithmetic (the same
/// per-solution matrices and the same per-cell code), so each value equals
/// the one `apply_jones` writes to a column. Flags are not touched here: the
/// caller's FLAG already holds `apply_jones`'s flags.
pub struct PreparedJones {
    mats: Vec<Option<M2>>,
    pub ntime_bins: usize,
    pub nfreq_bins: usize,
    pub nant: usize,
}

impl PreparedJones {
    /// `gains` interleaved complex128 `(t, f, ant, 2, 2)` and `valid`
    /// `(t, f, ant)`, as [`BinnedJones`] holds them.
    pub fn new(
        ntime_bins: usize,
        nfreq_bins: usize,
        nant: usize,
        gains: &[f64],
        valid: &[u8],
        direction: Direction,
    ) -> Result<PreparedJones, String> {
        let nsol = ntime_bins * nfreq_bins * nant;
        if gains.len() != 8 * nsol || valid.len() != nsol {
            return err(
                "gains must be (time_bin, freq_bin, antenna, 2, 2) and valid (time_bin, freq_bin, antenna)",
            );
        }
        Ok(PreparedJones {
            mats: binned_mats(gains, valid, nsol, direction),
            ntime_bins,
            nfreq_bins,
            nant,
        })
    }

    /// Correct one row in place: `data` interleaved complex64 `(chan, 4)`,
    /// `freq_bin` one bin per channel. The caller checks the indices.
    pub fn apply_row(
        &self,
        time_bin: usize,
        freq_bin: &[u32],
        a1: usize,
        a2: usize,
        data: &mut [f32],
    ) {
        #[cfg(target_arch = "x86_64")]
        if has_avx2() {
            // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
            unsafe {
                prepared_apply_row_avx2(
                    &self.mats,
                    self.nfreq_bins,
                    self.nant,
                    time_bin,
                    freq_bin,
                    a1,
                    a2,
                    data,
                )
            };
            return;
        }
        prepared_apply_row_scalar(
            &self.mats,
            self.nfreq_bins,
            self.nant,
            time_bin,
            freq_bin,
            a1,
            a2,
            data,
        );
    }
}

#[inline(always)]
#[allow(clippy::too_many_arguments)]
fn prepared_apply_row_body(
    mats: &[Option<M2>],
    nfreq_bins: usize,
    nant: usize,
    time_bin: usize,
    freq_bin: &[u32],
    a1: usize,
    a2: usize,
    data: &mut [f32],
) {
    for (c, &fb) in freq_bin.iter().enumerate() {
        let base = (time_bin * nfreq_bins + fb as usize) * nant;
        let cell = &mut data[8 * c..8 * c + 8];
        let d: [f32; 8] = std::array::from_fn(|k| cell[k]);
        apply_cell(mats[base + a1], mats[base + a2], &d, cell);
    }
}

#[allow(clippy::too_many_arguments)]
fn prepared_apply_row_scalar(
    mats: &[Option<M2>],
    nfreq_bins: usize,
    nant: usize,
    time_bin: usize,
    freq_bin: &[u32],
    a1: usize,
    a2: usize,
    data: &mut [f32],
) {
    prepared_apply_row_body(mats, nfreq_bins, nant, time_bin, freq_bin, a1, a2, data);
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
#[allow(clippy::too_many_arguments)]
unsafe fn prepared_apply_row_avx2(
    mats: &[Option<M2>],
    nfreq_bins: usize,
    nant: usize,
    time_bin: usize,
    freq_bin: &[u32],
    a1: usize,
    a2: usize,
    data: &mut [f32],
) {
    prepared_apply_row_body(mats, nfreq_bins, nant, time_bin, freq_bin, a1, a2, data);
}

#[inline(always)]
#[allow(clippy::too_many_arguments)]
fn apply_jones_row_body(
    chunk: &Chunk,
    term: &BinnedJones,
    mats: &[Option<M2>],
    r: usize,
    od: &mut [f32],
    of: &mut [u8],
) {
    let (nchan, nant) = (chunk.nchan, chunk.nant);
    let tb = term.time_bin[r] as usize;
    let a1 = chunk.antenna1[r] as usize;
    let a2 = chunk.antenna2[r] as usize;
    for c in 0..nchan {
        let cell = r * nchan + c;
        let base = (tb * term.nfreq_bins + term.freq_bin[c] as usize) * nant;
        let mp = mats[base + a1];
        let mq = mats[base + a2];
        let any = (0..4).any(|k| chunk.flags[4 * cell + k] != 0);
        let flag = any || mp.is_none() || mq.is_none();
        apply_cell(
            mp,
            mq,
            &chunk.data[8 * cell..8 * cell + 8],
            &mut od[8 * c..8 * c + 8],
        );
        for k in 0..4 {
            of[4 * c + k] = u8::from(flag);
        }
    }
}

fn apply_jones_row_scalar(
    chunk: &Chunk,
    term: &BinnedJones,
    mats: &[Option<M2>],
    r: usize,
    od: &mut [f32],
    of: &mut [u8],
) {
    apply_jones_row_body(chunk, term, mats, r, od, of);
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn apply_jones_row_avx2(
    chunk: &Chunk,
    term: &BinnedJones,
    mats: &[Option<M2>],
    r: usize,
    od: &mut [f32],
    of: &mut [u8],
) {
    apply_jones_row_body(chunk, term, mats, r, od, of);
}

/// Correct (`V <- G_p^-1 V G_q^-H`) or corrupt (`V <- G_p V G_q^H`)
/// `chunk` by one binned general term into `out_data` and `out_flags`
/// (input flags OR the term's). A gain that is invalid, singular or not
/// finite is bad: its side is the identity and the cell is flagged. CASA's
/// `Jones::flagRight` then `flagLeft` flag a correlation when any
/// correlation of the cell is flagged or either side is bad, so a cell is
/// flagged in all four or none. `chunk.time` and `chunk.freq` are not used.
pub fn apply_jones(
    chunk: &Chunk,
    term: &BinnedJones,
    direction: Direction,
    threads: usize,
    out_data: &mut [f32],
    out_flags: &mut [u8],
) -> Result<(), String> {
    let (nrow, nchan, nant) = (chunk.nrow, chunk.nchan, chunk.nant);
    let cells = nrow * nchan;
    if chunk.data.len() != 8 * cells || chunk.flags.len() != 4 * cells {
        return err("data must be (row, chan, 4) complex64 and flags (row, chan, 4)");
    }
    if chunk.antenna1.len() != nrow || chunk.antenna2.len() != nrow {
        return err("antenna1 and antenna2 must have one value per row");
    }
    if term.time_bin.len() != nrow || term.freq_bin.len() != nchan {
        return err("time_bin must have one value per row and freq_bin one per channel");
    }
    let nsol = term.ntime_bins * term.nfreq_bins * nant;
    if term.gains.len() != 8 * nsol || term.valid.len() != nsol {
        return err(
            "gains must be (time_bin, freq_bin, antenna, 2, 2) and valid (time_bin, freq_bin, antenna)",
        );
    }
    if out_data.len() != chunk.data.len() || out_flags.len() != chunk.flags.len() {
        return err("outputs must have the shapes of data and flags");
    }
    if chunk
        .antenna1
        .iter()
        .chain(chunk.antenna2)
        .any(|&a| a as usize >= nant)
    {
        return err("an antenna index is not below nant");
    }
    if term.time_bin.iter().any(|&t| t as usize >= term.ntime_bins)
        || term.freq_bin.iter().any(|&f| f as usize >= term.nfreq_bins)
    {
        return err("a time or frequency bin is out of range");
    }
    let mats = binned_mats(term.gains, term.valid, nsol, direction);
    let body = |out_data: &mut [f32], out_flags: &mut [u8]| {
        out_data
            .par_chunks_mut(8 * nchan.max(1))
            .zip(out_flags.par_chunks_mut(4 * nchan.max(1)))
            .enumerate()
            .for_each(|(r, (od, of))| {
                #[cfg(target_arch = "x86_64")]
                if has_avx2() {
                    // SAFETY: `has_avx2` checked `is_x86_feature_detected!("avx2")`.
                    unsafe { apply_jones_row_avx2(chunk, term, &mats, r, od, of) };
                    return;
                }
                apply_jones_row_scalar(chunk, term, &mats, r, od, of);
            });
    };
    if threads == 0 {
        body(out_data, out_flags);
        return Ok(());
    }
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(threads)
        .build()
        .map_err(|e| e.to_string())?;
    pool.install(|| body(out_data, out_flags));
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A seeded xorshift generator (no crate), values in [-1, 1).
    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> f64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            (self.0 >> 11) as f64 / (1u64 << 52) as f64 - 1.0
        }
    }

    struct Owned {
        kind: Kind,
        time_interp: Interp,
        freq_interp: Interp,
        slot_start: Vec<usize>,
        slot_time: Vec<f64>,
        nchan_sol: usize,
        params: Vec<f32>,
        flags: Vec<u8>,
        sol_freq: Vec<f64>,
    }

    impl Owned {
        fn term(&self) -> Term<'_> {
            Term {
                kind: self.kind,
                time_interp: self.time_interp,
                freq_interp: self.freq_interp,
                slot_start: &self.slot_start,
                slot_time: &self.slot_time,
                nchan_sol: self.nchan_sol,
                npar: self.kind.npar(),
                params: &self.params,
                flags: &self.flags,
                sol_freq: &self.sol_freq,
                k_ref_freq: self.sol_freq[self.nchan_sol / 2],
            }
        }
    }

    const NANT: usize = 6;
    const NTIME: usize = 20;
    const NCHAN: usize = 64;

    fn freqs(n: usize) -> Vec<f64> {
        (0..n)
            .map(|c| 1.0e9 + 1.0e9 * c as f64 / n as f64)
            .collect()
    }

    fn make_term(rng: &mut Rng, kind: Kind, nslot: usize, nchan_sol: usize) -> Owned {
        let npar = kind.npar();
        let mut params = Vec::new();
        let mut flags = Vec::new();
        let mut slot_time = Vec::new();
        for _a in 0..NANT {
            for s in 0..nslot {
                slot_time.push(100.0 + 8.0 * NTIME as f64 * (s as f64 + 0.5) / nslot as f64);
                for c in 0..nchan_sol {
                    for p in 0..npar {
                        match kind {
                            Kind::K => params.push((5.0 * rng.next()) as f32),
                            Kind::Df | Kind::DfLls => {
                                params.push((0.05 * rng.next()) as f32);
                                params.push((0.05 * rng.next()) as f32);
                            }
                            _ => {
                                let amp = 1.0 + 0.2 * rng.next();
                                let ph = 3.0 * rng.next();
                                params.push((amp * ph.cos()) as f32);
                                params.push((amp * ph.sin()) as f32);
                            }
                        }
                        let flagged = (kind == Kind::G && s == 1 && p == 1)
                            || (kind == Kind::B && (4..7).contains(&c))
                            || (matches!(kind, Kind::Df | Kind::DfLls) && c == 9);
                        flags.push(u8::from(flagged));
                    }
                }
            }
        }
        Owned {
            kind,
            time_interp: Interp::Linear,
            freq_interp: Interp::Linear,
            slot_start: (0..=NANT).map(|a| a * nslot).collect(),
            slot_time,
            nchan_sol,
            params,
            flags,
            sol_freq: freqs(nchan_sol),
        }
    }

    struct Vis {
        data: Vec<f32>,
        flags: Vec<u8>,
        time: Vec<f64>,
        a1: Vec<u32>,
        a2: Vec<u32>,
        freq: Vec<f64>,
    }

    impl Vis {
        fn chunk(&self) -> Chunk<'_> {
            Chunk {
                nrow: self.time.len(),
                nchan: NCHAN,
                nant: NANT,
                data: &self.data,
                flags: &self.flags,
                time: &self.time,
                antenna1: &self.a1,
                antenna2: &self.a2,
                freq: &self.freq,
                first_chan: 0,
            }
        }
    }

    fn vis(rng: &mut Rng) -> Vis {
        let (mut time, mut a1, mut a2) = (Vec::new(), Vec::new(), Vec::new());
        for t in 0..NTIME {
            for p in 0..NANT {
                for q in p + 1..NANT {
                    time.push(100.0 + 8.0 * t as f64 + 4.0);
                    a1.push(p as u32);
                    a2.push(q as u32);
                }
            }
        }
        let n = time.len() * NCHAN;
        let data = (0..8 * n).map(|_| (10.0 * rng.next()) as f32).collect();
        let flags = (0..4 * n).map(|_| u8::from(rng.next() > 0.9)).collect();
        Vis {
            data,
            flags,
            time,
            a1,
            a2,
            freq: freqs(NCHAN),
        }
    }

    fn terms(rng: &mut Rng) -> Vec<Owned> {
        vec![
            make_term(rng, Kind::G, 5, 1),
            make_term(rng, Kind::Df, 1, NCHAN),
            make_term(rng, Kind::K, 1, 1),
            make_term(rng, Kind::B, 1, 16),
            make_term(rng, Kind::DfLls, 1, NCHAN),
        ]
    }

    fn run_with(v: &Vis, t: &[Owned], dir: Direction, threads: usize) -> (Vec<f32>, Vec<u8>) {
        let terms: Vec<Term> = t.iter().map(Owned::term).collect();
        let mut od = vec![0f32; v.data.len()];
        let mut of = vec![0u8; v.flags.len()];
        apply(&v.chunk(), &terms, dir, threads, &mut od, &mut of).unwrap();
        (od, of)
    }

    #[test]
    fn bit_identical_across_thread_counts() {
        let mut rng = Rng(20261106);
        let v = vis(&mut rng);
        let mut t = terms(&mut rng);
        for (time_interp, freq_interp) in [
            (Interp::Linear, Interp::Linear),
            (Interp::Nearest, Interp::Nearest),
        ] {
            for o in t.iter_mut() {
                o.time_interp = time_interp;
                o.freq_interp = freq_interp;
            }
            for dir in [Direction::Correct, Direction::Corrupt] {
                let (d1, f1) = run_with(&v, &t, dir, 1);
                for threads in [2, 4, 16] {
                    let (d, f) = run_with(&v, &t, dir, threads);
                    assert!(d.iter().zip(&d1).all(|(a, b)| a.to_bits() == b.to_bits()));
                    assert_eq!(f, f1);
                }
            }
        }
    }

    #[test]
    fn round_trip_class_c() {
        let mut rng = Rng(20261106);
        let v = vis(&mut rng);
        let t = terms(&mut rng);
        let (cd, cf) = run_with(&v, &t, Direction::Corrupt, 0);
        let back = Vis {
            data: cd,
            flags: v.flags.clone(),
            time: v.time.clone(),
            a1: v.a1.clone(),
            a2: v.a2.clone(),
            freq: v.freq.clone(),
        };
        let (rd, rf) = run_with(&back, &t, Direction::Correct, 0);
        assert_eq!(cf, rf);
        assert!(rf.iter().zip(&v.flags).all(|(&o, &i)| o >= i));
        assert!(rf.contains(&1) && rf.contains(&0));
        let eps = f64::from(f32::EPSILON);
        let mut compared = 0;
        for cell in 0..v.time.len() * NCHAN {
            let orig: Vec<(f64, f64)> = (0..4)
                .map(|k| {
                    (
                        f64::from(v.data[8 * cell + 2 * k]),
                        f64::from(v.data[8 * cell + 2 * k + 1]),
                    )
                })
                .collect();
            let scale = orig.iter().map(|(a, b)| a.hypot(*b)).fold(0.0, f64::max);
            for k in 0..4 {
                if rf[4 * cell + k] != 0 {
                    continue;
                }
                let (gr, gi) = (
                    f64::from(rd[8 * cell + 2 * k]),
                    f64::from(rd[8 * cell + 2 * k + 1]),
                );
                let e = (gr - orig[k].0).hypot(gi - orig[k].1);
                let mag = orig[k].0.hypot(orig[k].1);
                assert!(
                    e <= 1e-6 * mag || e <= 11.0 * eps * scale,
                    "cell {cell} corr {k}: error {e}, scale {scale}"
                );
                compared += 1;
            }
        }
        assert!(compared > 1000);
    }

    #[test]
    fn diagonal_g_by_hand() {
        let freq = [1.4e9];
        let data = [2.0f32, 1.0, 0.5, 0.5, 0.25, -0.5, 3.0, 0.0];
        let flags = [0u8; 4];
        let chunk = Chunk {
            nrow: 1,
            nchan: 1,
            nant: 2,
            data: &data,
            flags: &flags,
            time: &[10.0],
            antenna1: &[0],
            antenna2: &[1],
            freq: &freq,
            first_chan: 0,
        };
        // g_0 = (2, 1j), g_1 = (1, 1 + 1j), one slot each.
        let params = [2.0f32, 0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0];
        let tflags = [0u8; 4];
        let term = Term {
            kind: Kind::G,
            time_interp: Interp::Linear,
            freq_interp: Interp::Linear,
            slot_start: &[0, 1, 2],
            slot_time: &[10.0, 10.0],
            nchan_sol: 1,
            npar: 2,
            params: &params,
            flags: &tflags,
            sol_freq: &freq,
            k_ref_freq: freq[0],
        };
        let mut od = [0f32; 8];
        let mut of = [0u8; 4];
        apply(&chunk, &[term], Direction::Correct, 0, &mut od, &mut of).unwrap();
        let g0 = [C::new(2.0, 0.0), C::new(0.0, 1.0)];
        let g1 = [C::new(1.0, 0.0), C::new(1.0, 1.0)];
        for (k, (a, b)) in [(0, 0), (0, 1), (1, 0), (1, 1)].into_iter().enumerate() {
            let v = C::new(f64::from(data[2 * k]), f64::from(data[2 * k + 1]));
            let want = v.div(g0[a].mul(g1[b].conj()));
            assert!((f64::from(od[2 * k]) - want.re).abs() < 1e-6);
            assert!((f64::from(od[2 * k + 1]) - want.im).abs() < 1e-6);
        }
        assert_eq!(of, [0; 4]);
    }

    #[test]
    fn p_is_refused_as_a_table() {
        let mut rng = Rng(1);
        let v = vis(&mut rng);
        let mut t = make_term(&mut rng, Kind::G, 1, 1);
        t.kind = Kind::P;
        let terms = [t.term()];
        let mut od = vec![0f32; v.data.len()];
        let mut of = vec![0u8; v.flags.len()];
        let e = apply(&v.chunk(), &terms, Direction::Correct, 0, &mut od, &mut of).unwrap_err();
        assert!(e.contains("parang"), "{e}");
    }

    /// One-row, one-time term of `kind` over `NANT` antennas (task C6).
    fn one_slot(kind: Kind, params: Vec<f32>, flags: Vec<u8>, sol_freq: Vec<f64>) -> Owned {
        Owned {
            kind,
            time_interp: Interp::Nearest,
            freq_interp: Interp::Linear,
            slot_start: (0..=NANT).collect(),
            slot_time: vec![150.0; NANT],
            nchan_sol: sol_freq.len(),
            params,
            flags,
            sol_freq,
        }
    }

    #[test]
    fn kcross_is_a_delay_on_x_only() {
        // CASA's Kcross table: the delay in the first parameter, 0 in the
        // second; every antenna holds the array value.
        let mut rng = Rng(5);
        let v = vis(&mut rng);
        let tau = 3.25f32;
        let mid = [1.5e9];
        let params = (0..NANT).flat_map(|_| [tau, 0.0]).collect();
        let t = one_slot(Kind::KCross, params, vec![0; 2 * NANT], mid.to_vec());
        let mut od = vec![0f32; v.data.len()];
        let mut of = vec![0u8; v.flags.len()];
        apply(
            &v.chunk(),
            &[t.term()],
            Direction::Correct,
            0,
            &mut od,
            &mut of,
        )
        .unwrap();
        for cell in 0..v.time.len() * NCHAN {
            let c = cell % NCHAN;
            let ph = std::f64::consts::TAU * f64::from(tau) * (v.freq[c] - mid[0]) / 1e9;
            let kx = C::new(ph.cos(), ph.sin());
            // XX: k conj(k) = 1; XY: k_x; YX: conj(k_x); YY: 1.
            let g = [C::ONE, kx, kx.conj(), C::ONE];
            for (k, gk) in g.iter().enumerate() {
                let d = C::new(
                    f64::from(v.data[8 * cell + 2 * k]),
                    f64::from(v.data[8 * cell + 2 * k + 1]),
                );
                let want = d.div(*gk);
                let got = C::new(
                    f64::from(od[8 * cell + 2 * k]),
                    f64::from(od[8 * cell + 2 * k + 1]),
                );
                assert!((got.re - want.re).abs() < 1e-4 && (got.im - want.im).abs() < 1e-4);
            }
            for k in 0..4 {
                assert_eq!(of[4 * cell + k], v.flags[4 * cell + k]);
            }
        }
    }

    #[test]
    fn xf_is_diag_x_one_and_its_flag_flags_both_receptors() {
        let mut rng = Rng(6);
        let v = vis(&mut rng);
        let x: Vec<C> = (0..NCHAN)
            .map(|c| {
                let a = 0.5 + 0.01 * c as f64;
                C::new(a.cos(), a.sin())
            })
            .collect();
        let mut params = Vec::new();
        let mut flags = Vec::new();
        // Channel 9 flagged everywhere (bridged in frequency, as CASA does);
        // antenna 2 flagged in every channel (both receptors flagged).
        for a in 0..NANT {
            for (c, xc) in x.iter().enumerate() {
                params.push(xc.re as f32);
                params.push(xc.im as f32);
                flags.push(u8::from(c == 9 || a == 2));
            }
        }
        let t = one_slot(Kind::Xf, params, flags, v.freq.clone());
        for dir in [Direction::Correct, Direction::Corrupt] {
            let mut od = vec![0f32; v.data.len()];
            let mut of = vec![0u8; v.flags.len()];
            apply(&v.chunk(), &[t.term()], dir, 0, &mut od, &mut of).unwrap();
            for cell in 0..v.time.len() * NCHAN {
                let (row, c) = (cell / NCHAN, cell % NCHAN);
                let bad = v.a1[row] == 2 || v.a2[row] == 2;
                let xc = C::new(f64::from(x[c].re as f32), f64::from(x[c].im as f32));
                let g = [C::ONE, xc, xc.conj(), C::ONE];
                for (k, gk) in g.iter().enumerate() {
                    let fl = v.flags[4 * cell + k] != 0 || bad;
                    assert_eq!(of[4 * cell + k] != 0, fl, "cell {cell} corr {k}");
                    if bad {
                        continue;
                    }
                    let d = C::new(
                        f64::from(v.data[8 * cell + 2 * k]),
                        f64::from(v.data[8 * cell + 2 * k + 1]),
                    );
                    let want = match dir {
                        Direction::Correct => d.div(*gk),
                        Direction::Corrupt => d.mul(*gk),
                    };
                    let got = C::new(
                        f64::from(od[8 * cell + 2 * k]),
                        f64::from(od[8 * cell + 2 * k + 1]),
                    );
                    assert!((got.re - want.re).abs() < 1e-4 && (got.im - want.im).abs() < 1e-4);
                }
            }
        }
    }

    #[test]
    fn one_sided_diagonal_flag_applies_the_other_side() {
        // `JonesDiag::setMatByOk` (task C4b): g_0's X receptor bad, so XX
        // and XY are flagged and divided by conj(g_1) only.
        let freq = [1.4e9];
        let data = [2.0f32, 1.0, 0.5, 0.5, 0.25, -0.5, 3.0, 0.0];
        let flags = [0u8; 4];
        let chunk = Chunk {
            nrow: 1,
            nchan: 1,
            nant: 2,
            data: &data,
            flags: &flags,
            time: &[10.0],
            antenna1: &[0],
            antenna2: &[1],
            freq: &freq,
            first_chan: 0,
        };
        let params = [2.0f32, 0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0];
        let tflags = [1u8, 0, 0, 0];
        let term = Term {
            kind: Kind::G,
            time_interp: Interp::Linear,
            freq_interp: Interp::Linear,
            slot_start: &[0, 1, 2],
            slot_time: &[10.0, 10.0],
            nchan_sol: 1,
            npar: 2,
            params: &params,
            flags: &tflags,
            sol_freq: &freq,
            k_ref_freq: freq[0],
        };
        for dir in [Direction::Correct, Direction::Corrupt] {
            let mut od = [0f32; 8];
            let mut of = [0u8; 4];
            let terms = [Term { ..term }];
            apply(&chunk, &terms, dir, 0, &mut od, &mut of).unwrap();
            let g0 = [C::ONE, C::new(0.0, 1.0)];
            let g1 = [C::new(1.0, 0.0), C::new(1.0, 1.0)];
            for (k, (a, b)) in [(0, 0), (0, 1), (1, 0), (1, 1)].into_iter().enumerate() {
                let v = C::new(f64::from(data[2 * k]), f64::from(data[2 * k + 1]));
                let g = g0[a].mul(g1[b].conj());
                let want = if dir == Direction::Correct {
                    v.div(g)
                } else {
                    v.mul(g)
                };
                assert!((f64::from(od[2 * k]) - want.re).abs() < 1e-6);
                assert!((f64::from(od[2 * k + 1]) - want.im).abs() < 1e-6);
            }
            assert_eq!(of, [1, 1, 0, 0]);
        }
    }

    fn jones_case(rng: &mut Rng, nt: usize, nf: usize) -> (Vec<f64>, Vec<u8>, Vec<u32>, Vec<u32>) {
        let nsol = nt * nf * NANT;
        let mut gains = Vec::with_capacity(8 * nsol);
        for _ in 0..nsol {
            for k in 0..4 {
                let diag = k == 0 || k == 3;
                gains.push(if diag {
                    1.0 + 0.3 * rng.next()
                } else {
                    0.1 * rng.next()
                });
                gains.push(0.3 * rng.next());
            }
        }
        let valid = (0..nsol).map(|_| u8::from(rng.next() > -0.8)).collect();
        let ntime = NTIME * NANT * (NANT - 1) / 2;
        let tb = (0..ntime).map(|r| ((r / 15) * nt / NTIME) as u32).collect();
        let fb = (0..NCHAN).map(|c| (c * nf / NCHAN) as u32).collect();
        (gains, valid, tb, fb)
    }

    #[test]
    fn jones_round_trip_threads_and_flags() {
        let mut rng = Rng(20261109);
        let v = vis(&mut rng);
        let (gains, valid, tb, fb) = jones_case(&mut rng, 5, 4);
        let term = BinnedJones {
            ntime_bins: 5,
            nfreq_bins: 4,
            gains: &gains,
            valid: &valid,
            time_bin: &tb,
            freq_bin: &fb,
        };
        let run = |dir, threads, chunk: &Chunk| {
            let mut od = vec![0f32; chunk.data.len()];
            let mut of = vec![0u8; chunk.flags.len()];
            apply_jones(chunk, &term, dir, threads, &mut od, &mut of).unwrap();
            (od, of)
        };
        let (c1, f1) = run(Direction::Correct, 1, &v.chunk());
        for threads in [2, 4, 16] {
            let (c, f) = run(Direction::Correct, threads, &v.chunk());
            assert_eq!(c, c1);
            assert_eq!(f, f1);
        }
        // Flags: all four or none per cell, and the input flags kept.
        for (cell, f) in f1.chunks(4).enumerate() {
            assert!(f.iter().all(|&x| x == f[0]));
            assert!(v.flags[4 * cell..4 * cell + 4].iter().all(|&x| x <= f[0]));
        }
        // Round trip on the cells whose gains are both valid.
        let corrupt = Vis {
            data: c1.clone(),
            flags: v.flags.clone(),
            time: v.time.clone(),
            a1: v.a1.clone(),
            a2: v.a2.clone(),
            freq: v.freq.clone(),
        };
        let (back, fb2) = run(Direction::Corrupt, 0, &corrupt.chunk());
        assert_eq!(fb2, f1);
        let mut compared = 0;
        for r in 0..v.time.len() {
            for (c, &f) in fb.iter().enumerate() {
                let base = (tb[r] as usize * 4 + f as usize) * NANT;
                if valid[base + v.a1[r] as usize] == 0 || valid[base + v.a2[r] as usize] == 0 {
                    continue;
                }
                let cell = r * NCHAN + c;
                let scale = (0..8)
                    .map(|k| v.data[8 * cell + k].abs())
                    .fold(0f32, f32::max);
                for k in 0..8 {
                    let d = (back[8 * cell + k] - v.data[8 * cell + k]).abs();
                    assert!(d <= 1e-5 * scale.max(1.0), "{d}");
                }
                compared += 1;
            }
        }
        assert!(compared > 1000);
    }

    #[test]
    fn prepared_jones_rows_equal_apply_jones_bit_for_bit() {
        // P9's apply half: GeMClean's reader corrects rows in place with
        // `PreparedJones`; the values must be those `apply_jones` writes.
        let mut rng = Rng(20261201);
        let v = vis(&mut rng);
        let (gains, valid, tb, fb) = jones_case(&mut rng, 5, 4);
        let term = BinnedJones {
            ntime_bins: 5,
            nfreq_bins: 4,
            gains: &gains,
            valid: &valid,
            time_bin: &tb,
            freq_bin: &fb,
        };
        let chunk = v.chunk();
        let mut od = vec![0f32; chunk.data.len()];
        let mut of = vec![0u8; chunk.flags.len()];
        apply_jones(&chunk, &term, Direction::Correct, 0, &mut od, &mut of).unwrap();
        let prepared = PreparedJones::new(5, 4, NANT, &gains, &valid, Direction::Correct).unwrap();
        let mut data = v.data.clone();
        for (r, row) in data.chunks_mut(8 * NCHAN).enumerate() {
            prepared.apply_row(tb[r] as usize, &fb, v.a1[r] as usize, v.a2[r] as usize, row);
        }
        assert_eq!(
            data.iter().map(|x| x.to_bits()).collect::<Vec<_>>(),
            od.iter().map(|x| x.to_bits()).collect::<Vec<_>>()
        );
        assert!(PreparedJones::new(5, 4, NANT, &gains[8..], &valid, Direction::Correct).is_err());
    }

    #[test]
    fn jones_by_hand() {
        let data = [1.0f32, 0.0, 0.2, 0.1, 0.3, -0.1, 2.0, 0.0];
        let chunk = Chunk {
            nrow: 1,
            nchan: 1,
            nant: 2,
            data: &data,
            flags: &[0, 0, 0, 0],
            time: &[0.0],
            antenna1: &[0],
            antenna2: &[1],
            freq: &[1e9],
            first_chan: 0,
        };
        // G_0 = [[2, 0.5], [0, 1]], G_1 = [[1, 0], [1i, 1]].
        let gains = [
            2.0, 0.0, 0.5, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0,
        ];
        let term = BinnedJones {
            ntime_bins: 1,
            nfreq_bins: 1,
            gains: &gains,
            valid: &[1, 1],
            time_bin: &[0],
            freq_bin: &[0],
        };
        let mut od = [0f32; 8];
        let mut of = [0u8; 4];
        apply_jones(&chunk, &term, Direction::Correct, 0, &mut od, &mut of).unwrap();
        let g0: M2 = [C::new(2.0, 0.0), C::new(0.5, 0.0), C::new(0.0, 0.0), C::ONE];
        let g1: M2 = [C::ONE, C::new(0.0, 0.0), C::new(0.0, 1.0), C::ONE];
        let v: M2 =
            std::array::from_fn(|k| C::new(f64::from(data[2 * k]), f64::from(data[2 * k + 1])));
        let want = mat_mul(
            &mat_mul(&inverse(&g0).unwrap(), &v),
            &adjoint(&inverse(&g1).unwrap()),
        );
        // G_p (G_p^-1 V G_q^-H) G_q^H = V checks the inverse itself.
        let again = mat_mul(&mat_mul(&g0, &want), &adjoint(&g1));
        for k in 0..4 {
            assert!((f64::from(od[2 * k]) - want[k].re).abs() < 1e-6);
            assert!((f64::from(od[2 * k + 1]) - want[k].im).abs() < 1e-6);
            assert!((again[k].re - v[k].re).abs() < 1e-12 && (again[k].im - v[k].im).abs() < 1e-12);
        }
        assert_eq!(of, [0; 4]);
        // A bad side is the identity and flags all four.
        let term = BinnedJones {
            valid: &[1, 0],
            ..term
        };
        apply_jones(&chunk, &term, Direction::Correct, 0, &mut od, &mut of).unwrap();
        let want = mat_mul(&inverse(&g0).unwrap(), &v);
        for k in 0..4 {
            assert!((f64::from(od[2 * k]) - want[k].re).abs() < 1e-6);
        }
        assert_eq!(of, [1; 4]);
    }

    #[test]
    fn viscal_order_puts_t_after_p() {
        assert!(Kind::T.type_key() > Kind::P.type_key());
        assert!(Kind::Df.type_key() > Kind::G.type_key());
        assert!(Kind::B.type_key() < Kind::K.type_key());
        assert_eq!(Kind::K.type_key(), Kind::KCross.type_key());
    }

    /// `calwt_scale` (task calwt-terms): the product of B's channel mean of
    /// |B|^2 over unflagged solution channels and G's |g|^2 (1 under a
    /// flag), per receptor; K and Df scale by 1; bit-identical across
    /// thread counts.
    #[test]
    fn calwt_scale_is_casa_calcwtscale() {
        let mut rng = Rng(20261118);
        let v = vis(&mut rng);
        let t = terms(&mut rng);
        let list: Vec<Term> = t.iter().map(Owned::term).collect();
        let nrow = v.time.len();
        let mut out = vec![0f64; 4 * nrow];
        calwt_scale(&v.chunk(), &list, 1, &mut out).unwrap();
        for threads in [2, 8] {
            let mut o = vec![0f64; 4 * nrow];
            calwt_scale(&v.chunk(), &list, threads, &mut o).unwrap();
            assert!(o.iter().zip(&out).all(|(a, b)| a.to_bits() == b.to_bits()));
        }
        // Reference: G (term 0) and B (term 3) only.
        let f = |a: usize, at: f64, h: usize| -> f64 {
            let mut s = 1.0;
            for (i, o) in t.iter().enumerate() {
                let term = o.term();
                let w = wt_scale(&term, a, &series(&term, a), at);
                match i {
                    0 | 3 => s *= w[h],
                    _ => assert_eq!(w, [1.0, 1.0]),
                }
            }
            s
        };
        for r in 0..nrow {
            let (p, q, at) = (v.a1[r] as usize, v.a2[r] as usize, v.time[r]);
            for (k, (h1, h2)) in [(0, 0), (0, 1), (1, 0), (1, 1)].into_iter().enumerate() {
                let want = f(p, at, h1) * f(q, at, h2);
                assert!((out[4 * r + k] - want).abs() <= 1e-12 * want);
            }
        }
        // B alone, one antenna and time, by hand: the unflagged channels.
        let b = t[3].term();
        let (a, at) = (2usize, v.time[0]);
        let per = b.nchan_sol * 2;
        let base = b.slot_start[a] * per;
        for h in 0..2 {
            let (mut sum, mut n) = (0f64, 0);
            for c in 0..b.nchan_sol {
                let k = c * 2 + h;
                if b.flags[base + k] == 0 {
                    let (re, im) = (b.params[2 * (base + k)], b.params[2 * (base + k) + 1]);
                    let amp = f64::from(re.hypot(im));
                    sum += amp * amp;
                    n += 1;
                }
            }
            let got = wt_scale(&b, a, &series(&b, a), at)[h];
            assert!(
                (got - sum / n as f64).abs() <= 1e-6 * got,
                "{got} {}",
                sum / n as f64
            );
        }
    }

    /// `o` without the slots `drop(antenna, slot)` (a table with rows deleted).
    fn without_slots(o: &Owned, drop: impl Fn(usize, usize) -> bool) -> Owned {
        let per = o.nchan_sol * o.kind.npar();
        let nfl = if o.kind.float_param() { 1 } else { 2 };
        let (mut start, mut time, mut params, mut flags) = (vec![0], vec![], vec![], vec![]);
        for a in 0..NANT {
            for (j, s) in (o.slot_start[a]..o.slot_start[a + 1]).enumerate() {
                if drop(a, j) {
                    continue;
                }
                time.push(o.slot_time[s]);
                params.extend_from_slice(&o.params[s * per * nfl..(s + 1) * per * nfl]);
                flags.extend_from_slice(&o.flags[s * per..(s + 1) * per]);
            }
            start.push(time.len());
        }
        Owned {
            kind: o.kind,
            time_interp: o.time_interp,
            freq_interp: o.freq_interp,
            slot_start: start,
            slot_time: time,
            nchan_sol: o.nchan_sol,
            params,
            flags,
            sol_freq: o.sol_freq.clone(),
        }
    }

    fn same_bits(a: &[f32], b: &[f32]) -> bool {
        a.len() == b.len() && a.iter().zip(b).all(|(x, y)| x.to_bits() == y.to_bits())
    }

    #[test]
    fn linear_valid_is_linear_without_flags() {
        let mut rng = Rng(20261205);
        let v = vis(&mut rng);
        let mut t = terms(&mut rng);
        for o in t.iter_mut() {
            o.flags.iter_mut().for_each(|f| *f = 0);
        }
        let lin = run_with(&v, &t, Direction::Correct, 0);
        for o in t.iter_mut() {
            o.time_interp = Interp::LinearValid;
        }
        let val = run_with(&v, &t, Direction::Correct, 0);
        assert!(same_bits(&lin.0, &val.0));
        assert_eq!(lin.1, val.1);
    }

    /// Whole slots flagged: `LinearValid` on the table equals `Linear` on the
    /// table with those slots deleted, bit for bit (the kernel form of O2 in
    /// research/calinterp-edge.md), and every thread count gives the same.
    #[test]
    fn linear_valid_is_linear_with_flagged_slots_deleted() {
        let mut rng = Rng(20261205);
        let v = vis(&mut rng);
        let mut g = make_term(&mut rng, Kind::G, 7, 1);
        let mut b = make_term(&mut rng, Kind::B, 4, 16);
        let bad = |a: usize, s: usize| match a {
            0 => s == 0,           // the first slot (the time reference moves)
            1 => s == 3,           // a middle slot
            2 => s == 6,           // the last slot
            3 => s == 2 || s == 3, // two neighbours
            4 => (1..6).contains(&s),
            _ => false,
        };
        for o in [&mut g, &mut b] {
            let per = o.nchan_sol * o.kind.npar();
            o.flags.iter_mut().for_each(|f| *f = 0);
            for a in 0..NANT {
                for (j, s) in (o.slot_start[a]..o.slot_start[a + 1]).enumerate() {
                    if bad(a, j) {
                        o.flags[s * per..(s + 1) * per]
                            .iter_mut()
                            .for_each(|f| *f = 1);
                    }
                }
            }
        }
        let deleted = vec![without_slots(&g, bad), without_slots(&b, bad)];
        let want = run_with(&v, &deleted, Direction::Correct, 0);
        g.time_interp = Interp::LinearValid;
        b.time_interp = Interp::LinearValid;
        let t = vec![g, b];
        let got = run_with(&v, &t, Direction::Correct, 0);
        assert!(same_bits(&got.0, &want.0));
        assert_eq!(got.1, want.1);
        // No term flag remains: every antenna keeps an unflagged slot.
        assert!(got.1.iter().zip(&v.flags).all(|(&o, &i)| o == i));
        for threads in [2, 7] {
            let again = run_with(&v, &t, Direction::Correct, threads);
            assert!(same_bits(&again.0, &got.0));
            assert_eq!(again.1, got.1);
        }
        // `Linear` on the flagged table flags cells there.
        let lin: Vec<Owned> = t
            .iter()
            .map(|o| Owned {
                time_interp: Interp::Linear,
                ..without_slots(o, |_, _| false)
            })
            .collect();
        let l = run_with(&v, &lin, Direction::Correct, 0);
        assert!(l.1.iter().zip(&v.flags).any(|(&o, &i)| o > i));
    }

    /// Per receptor: a flagged X slot is bridged on X alone, Y is `Linear`'s;
    /// an antenna without any unflagged slot stays flagged.
    #[test]
    fn linear_valid_per_receptor_and_all_flagged() {
        let mut rng = Rng(20261205);
        let mut g = make_term(&mut rng, Kind::G, 5, 1);
        g.flags.iter_mut().for_each(|f| *f = 0);
        let per = 2;
        let s1 = g.slot_start[1] + 2; // antenna 1, slot 2, X
        g.flags[s1 * per] = 1;
        for s in g.slot_start[5]..g.slot_start[6] {
            g.flags[s * per] = 1;
            g.flags[s * per + 1] = 1;
        }
        g.time_interp = Interp::LinearValid;
        let t = g.term();
        let ser1 = series(&t, 1);
        let x_only = without_slots(&g, |a, s| a == 1 && s == 2);
        let tx = x_only.term();
        let ser1x = series(&tx, 1);
        let lin = Owned {
            time_interp: Interp::Linear,
            ..without_slots(&g, |_, _| false)
        };
        let tl = lin.term();
        for at in [100.0, 150.0, 170.0, 191.5, 230.0, 400.0] {
            let mut out = [0f32; 4];
            let mut fl = [false; 2];
            let (s0, s1e) = (t.slot_start[1], t.slot_start[2]);
            interpolate_time(
                &t,
                &t.slot_time[s0..s1e],
                &ser1,
                &t.flags[s0 * per..s1e * per],
                at,
                &mut out,
                &mut fl,
            );
            assert_eq!(fl, [false, false]);
            // X equals the table without that slot.
            let mut ox = [0f32; 4];
            let mut fx = [false; 2];
            let (x0, x1) = (tx.slot_start[1], tx.slot_start[2]);
            interpolate_time(
                &tx,
                &tx.slot_time[x0..x1],
                &ser1x,
                &tx.flags[x0 * per..x1 * per],
                at,
                &mut ox,
                &mut fx,
            );
            assert_eq!(
                out[..2].iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                ox[..2].iter().map(|v| v.to_bits()).collect::<Vec<_>>()
            );
            // Y equals `Linear` on the whole table.
            let mut oy = [0f32; 4];
            let mut fy = [false; 2];
            interpolate_time(
                &tl,
                &tl.slot_time[s0..s1e],
                &ser1,
                &tl.flags[s0 * per..s1e * per],
                at,
                &mut oy,
                &mut fy,
            );
            assert_eq!(
                out[2..].iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
                oy[2..].iter().map(|v| v.to_bits()).collect::<Vec<_>>()
            );
            // Antenna 5: nothing unflagged, flagged.
            let (a0, a1) = (t.slot_start[5], t.slot_start[6]);
            let ser5 = series(&t, 5);
            interpolate_time(
                &t,
                &t.slot_time[a0..a1],
                &ser5,
                &t.flags[a0 * per..a1 * per],
                at,
                &mut out,
                &mut fl,
            );
            assert_eq!(fl, [true, true]);
        }
    }

    #[test]
    fn nearest_valid_is_nearest_without_flags() {
        let mut rng = Rng(20261210);
        let v = vis(&mut rng);
        let mut t = terms(&mut rng);
        for o in t.iter_mut() {
            o.flags.iter_mut().for_each(|f| *f = 0);
            o.time_interp = Interp::Nearest;
        }
        let near = run_with(&v, &t, Direction::Correct, 0);
        for o in t.iter_mut() {
            o.time_interp = Interp::NearestValid;
        }
        let val = run_with(&v, &t, Direction::Correct, 0);
        assert!(same_bits(&near.0, &val.0));
        assert_eq!(near.1, val.1);
    }

    /// Whole slots flagged (leading, middle, trailing, runs): `NearestValid`
    /// on the table equals `Nearest` on the table with those slots deleted,
    /// bit for bit, at every thread count; `Nearest` on the flagged table
    /// flags cells (issue #446).
    #[test]
    fn nearest_valid_is_nearest_with_flagged_slots_deleted() {
        let mut rng = Rng(20261210);
        let v = vis(&mut rng);
        let mut g = make_term(&mut rng, Kind::G, 7, 1);
        let mut b = make_term(&mut rng, Kind::B, 4, 16);
        let bad = |a: usize, s: usize| match a {
            0 => s == 0,                     // the first slot (the time reference moves)
            1 => s == 3,                     // a middle slot
            2 => s >= 2,                     // every slot from the third on: trailing
            3 => s == 0 || s == 1 || s == 3, // leading run and a middle slot
            4 => (1..6).contains(&s),
            _ => false,
        };
        for o in [&mut g, &mut b] {
            let per = o.nchan_sol * o.kind.npar();
            o.flags.iter_mut().for_each(|f| *f = 0);
            for a in 0..NANT {
                for (j, s) in (o.slot_start[a]..o.slot_start[a + 1]).enumerate() {
                    if bad(a, j) {
                        o.flags[s * per..(s + 1) * per]
                            .iter_mut()
                            .for_each(|f| *f = 1);
                    }
                }
            }
        }
        let deleted: Vec<Owned> = [&g, &b]
            .iter()
            .map(|o| Owned {
                time_interp: Interp::Nearest,
                ..without_slots(o, bad)
            })
            .collect();
        let want = run_with(&v, &deleted, Direction::Correct, 0);
        g.time_interp = Interp::NearestValid;
        b.time_interp = Interp::NearestValid;
        let t = vec![g, b];
        let got = run_with(&v, &t, Direction::Correct, 0);
        assert!(same_bits(&got.0, &want.0));
        assert_eq!(got.1, want.1);
        assert!(got.1.iter().zip(&v.flags).all(|(&o, &i)| o == i));
        for threads in [2, 7] {
            let again = run_with(&v, &t, Direction::Correct, threads);
            assert!(same_bits(&again.0, &got.0));
            assert_eq!(again.1, got.1);
        }
        let near: Vec<Owned> = t
            .iter()
            .map(|o| Owned {
                time_interp: Interp::Nearest,
                ..without_slots(o, |_, _| false)
            })
            .collect();
        let n = run_with(&v, &near, Direction::Correct, 0);
        assert!(n.1.iter().zip(&v.flags).any(|(&o, &i)| o > i));
    }

    /// Per receptor: a flagged X slot is skipped on X alone, Y is `Nearest`'s
    /// on the whole table; an antenna without any unflagged slot is flagged.
    #[test]
    fn nearest_valid_per_receptor_and_all_flagged() {
        let mut rng = Rng(20261210);
        let mut g = make_term(&mut rng, Kind::G, 5, 1);
        g.flags.iter_mut().for_each(|f| *f = 0);
        let per = 2;
        let s1 = g.slot_start[1] + 2; // antenna 1, slot 2, X
        g.flags[s1 * per] = 1;
        for s in g.slot_start[5]..g.slot_start[6] {
            g.flags[s * per] = 1;
            g.flags[s * per + 1] = 1;
        }
        g.time_interp = Interp::NearestValid;
        let t = g.term();
        let ser1 = series(&t, 1);
        let x_only = Owned {
            time_interp: Interp::Nearest,
            ..without_slots(&g, |a, s| a == 1 && s == 2)
        };
        let tx = x_only.term();
        let ser1x = series(&tx, 1);
        let near = Owned {
            time_interp: Interp::Nearest,
            ..without_slots(&g, |_, _| false)
        };
        let tn = near.term();
        let (s0, s1e) = (t.slot_start[1], t.slot_start[2]);
        let (x0, x1) = (tx.slot_start[1], tx.slot_start[2]);
        let (a0, a1) = (t.slot_start[5], t.slot_start[6]);
        let ser5 = series(&t, 5);
        let bits = |v: &[f32]| v.iter().map(|x| x.to_bits()).collect::<Vec<_>>();
        for at in [50.0, 100.0, 150.0, 170.0, 191.5, 230.0, 400.0] {
            let mut out = [0f32; 4];
            let mut fl = [false; 2];
            interpolate_time(
                &t,
                &t.slot_time[s0..s1e],
                &ser1,
                &t.flags[s0 * per..s1e * per],
                at,
                &mut out,
                &mut fl,
            );
            assert_eq!(fl, [false, false]);
            let mut ox = [0f32; 4];
            let mut fx = [false; 2];
            interpolate_time(
                &tx,
                &tx.slot_time[x0..x1],
                &ser1x,
                &tx.flags[x0 * per..x1 * per],
                at,
                &mut ox,
                &mut fx,
            );
            assert_eq!(bits(&out[..2]), bits(&ox[..2]));
            let mut oy = [0f32; 4];
            let mut fy = [false; 2];
            interpolate_time(
                &tn,
                &tn.slot_time[s0..s1e],
                &ser1,
                &tn.flags[s0 * per..s1e * per],
                at,
                &mut oy,
                &mut fy,
            );
            assert_eq!(bits(&out[2..]), bits(&oy[2..]));
            interpolate_time(
                &t,
                &t.slot_time[a0..a1],
                &ser5,
                &t.flags[a0 * per..a1 * per],
                at,
                &mut out,
                &mut fl,
            );
            assert_eq!(fl, [true, true]);
        }
    }

    /// A time halfway between two slots takes the earlier one, as `Nearest`
    /// (CASA moves to the later slot only when it is strictly nearer); with
    /// the earlier slot's X flagged, X takes the later one.
    #[test]
    fn nearest_valid_tie_goes_to_the_earlier_slot() {
        let mut rng = Rng(20261210);
        let mut g = make_term(&mut rng, Kind::G, 2, 1);
        g.flags.iter_mut().for_each(|f| *f = 0);
        let per = 2;
        let mid = 0.5 * (g.slot_time[0] + g.slot_time[1]);
        for mode in [Interp::Nearest, Interp::NearestValid] {
            g.time_interp = mode;
            let t = g.term();
            let ser = series(&t, 0);
            let mut out = [0f32; 4];
            let mut fl = [false; 2];
            interpolate_time(
                &t,
                &t.slot_time[0..2],
                &ser,
                &t.flags[0..2 * per],
                mid,
                &mut out,
                &mut fl,
            );
            assert_eq!(out, ser[..4]);
            assert_eq!(fl, [false, false]);
        }
        g.flags[0] = 1; // slot 0, X
        g.time_interp = Interp::NearestValid;
        let t = g.term();
        let ser = series(&t, 0);
        let mut out = [0f32; 4];
        let mut fl = [false; 2];
        interpolate_time(
            &t,
            &t.slot_time[0..2],
            &ser,
            &t.flags[0..2 * per],
            mid,
            &mut out,
            &mut fl,
        );
        assert_eq!(out[..2], ser[4..6]);
        assert_eq!(out[2..], ser[2..4]);
        assert_eq!(fl, [false, false]);
    }
    /// `run` as it was before issue #476, kept as the reference: one full-band
    /// table of `pairs x nband` Recs per term, filled for every (antenna,
    /// time) pair, of which the rows read channels `first..first + nchan`.
    fn run_full_band(
        chunk: &Chunk,
        terms: &[Term],
        direction: Direction,
        out_data: &mut [f32],
        out_flags: &mut [u8],
    ) {
        let (nrow, nchan, nant) = (chunk.nrow, chunk.nchan, chunk.nant);
        // Unique row times (exact), and the (antenna, time) pairs in use.
        let mut times: Vec<f64> = chunk.time.to_vec();
        times.sort_by(|a, b| a.total_cmp(b));
        times.dedup();
        let ntime = times.len();
        let tindex: Vec<usize> = chunk
            .time
            .iter()
            .map(|t| times.partition_point(|x| x < t))
            .collect();
        let mut used = vec![false; nant * ntime];
        for r in 0..nrow {
            used[chunk.antenna1[r] as usize * ntime + tindex[r]] = true;
            used[chunk.antenna2[r] as usize * ntime + tindex[r]] = true;
        }
        let mut pair = vec![usize::MAX; nant * ntime];
        let mut pairs = Vec::new();
        for (k, &u) in used.iter().enumerate() {
            if u {
                pair[k] = pairs.len();
                pairs.push((k / ntime, times[k % ntime]));
            }
        }
        // Terms in VisCal order (stable for equal keys).
        let mut order: Vec<usize> = (0..terms.len()).collect();
        order.sort_by_key(|&i| terms[i].kind.type_key());
        if direction == Direction::Corrupt {
            order.reverse();
        }
        let fout_ghz: Vec<f64> = chunk.freq.iter().map(|f| f / 1e9).collect();
        let (nband, first) = (chunk.freq.len(), chunk.first_chan);
        let tables: Vec<Vec<Rec>> = order
            .iter()
            .map(|&i| {
                let t = &terms[i];
                let fin_ghz: Vec<f64> = t.sol_freq.iter().map(|f| f / 1e9).collect();
                let k_ref_ghz = t.k_ref_freq / 1e9;
                let ser: Vec<Vec<f32>> = (0..nant).into_par_iter().map(|a| series(t, a)).collect();
                let mut table = vec![Rec::default(); pairs.len() * nband];
                table
                    .par_chunks_mut(nband.max(1))
                    .zip(pairs.par_iter())
                    .for_each(|(out, &(a, at))| {
                        fill(t, a, &ser[a], at, &fin_ghz, &fout_ghz, 0, k_ref_ghz, out)
                    });
                table
            })
            .collect();
        let kinds: Vec<Kind> = order.iter().map(|&i| terms[i].kind).collect();
        const POLS: [(usize, usize); 4] = [(0, 0), (0, 1), (1, 0), (1, 1)];
        out_data
            .par_chunks_mut(8 * nchan.max(1))
            .zip(out_flags.par_chunks_mut(4 * nchan.max(1)))
            .enumerate()
            .for_each(|(r, (od, of))| {
                let p1 = pair[chunk.antenna1[r] as usize * ntime + tindex[r]];
                let p2 = pair[chunk.antenna2[r] as usize * ntime + tindex[r]];
                for c in 0..nchan {
                    let cell = r * nchan + c;
                    let mut v: [C; 4] = std::array::from_fn(|k| {
                        C::new(
                            f64::from(chunk.data[8 * cell + 2 * k]),
                            f64::from(chunk.data[8 * cell + 2 * k + 1]),
                        )
                    });
                    let mut f: [bool; 4] = std::array::from_fn(|k| chunk.flags[4 * cell + k] != 0);
                    // Flags, in VisCal (correct) order for both directions, so
                    // that corrupt and correct flag the same cells.
                    let mut flag_term = |table: &[Rec], kind: Kind| {
                        let gp = table[p1 * nband + first + c];
                        let gq = table[p2 * nband + first + c];
                        if kind == Kind::Df {
                            // `JonesGenLin::flagRight` then `flagLeft`
                            // (`Jones.cc`): a cross hand is flagged by a bad
                            // leakage it uses or by a flagged parallel hand,
                            // input flags included; Df never flags XX or YY.
                            f[1] |= gp.f[0] || f[3] || gq.f[1] || f[0];
                            f[2] |= gp.f[1] || f[0] || gq.f[0] || f[3];
                        } else if kind == Kind::DfLls {
                            if gp.f[0] || gp.f[1] || gq.f[0] || gq.f[1] || f.iter().any(|&x| x) {
                                f = [true; 4];
                            }
                        } else {
                            for (k, &(a, b)) in POLS.iter().enumerate() {
                                f[k] |= gp.f[a] || gq.f[b];
                            }
                        }
                    };
                    if direction == Direction::Correct {
                        for (table, &kind) in tables.iter().zip(&kinds) {
                            flag_term(table, kind);
                        }
                    } else {
                        for (table, &kind) in tables.iter().zip(&kinds).rev() {
                            flag_term(table, kind);
                        }
                    }
                    for (table, &kind) in tables.iter().zip(&kinds) {
                        let gp = table[p1 * nband + first + c];
                        let gq = table[p2 * nband + first + c];
                        if kind == Kind::DfLls {
                            v = match direction {
                                Direction::Correct => sandwich(
                                    &dflls_jones::<true>(&gp),
                                    &v,
                                    &dflls_jones::<true>(&gq),
                                ),
                                Direction::Corrupt => sandwich(
                                    &dflls_jones::<false>(&gp),
                                    &v,
                                    &dflls_jones::<false>(&gq),
                                ),
                            };
                            continue;
                        }
                        if kind == Kind::Df {
                            // `JonesGenLin::setMatByOk` after `invert`: when either
                            // leakage of an antenna is bad, both inverted elements
                            // become 1, which is d = -1 in this formula.
                            let leak = |r: &Rec| {
                                if r.f[0] || r.f[1] {
                                    [C::new(-1.0, 0.0); 2]
                                } else {
                                    r.v
                                }
                            };
                            let (dp, dq) = (leak(&gp), leak(&gq));
                            let (xx, yy) = (v[0], v[3]);
                            let dxy = dp[0].mul(yy).add(dq[1].conj().mul(xx));
                            let dyx = dp[1].mul(xx).add(dq[0].conj().mul(yy));
                            if direction == Direction::Correct {
                                v[1] = v[1].sub(dxy);
                                v[2] = v[2].sub(dyx);
                            } else {
                                v[1] = v[1].add(dxy);
                                v[2] = v[2].add(dyx);
                            }
                            continue;
                        }
                        for (k, &(a, b)) in POLS.iter().enumerate() {
                            // `JonesDiag::setMatByOk`: a bad receptor is 1 on its
                            // own side only; the other side is still applied, as
                            // CASA writes it (task C4b, research/c4b-apply-ms.md).
                            if gp.f[a] && gq.f[b] {
                                continue;
                            }
                            let ga = if gp.f[a] { C::ONE } else { gp.v[a] };
                            let gb = if gq.f[b] { C::ONE } else { gq.v[b] };
                            let g = ga.mul(gb.conj());
                            v[k] = match direction {
                                Direction::Correct => v[k].div(g),
                                Direction::Corrupt => v[k].mul(g),
                            };
                        }
                    }
                    for k in 0..4 {
                        od[8 * c + 2 * k] = v[k].re as f32;
                        od[8 * c + 2 * k + 1] = v[k].im as f32;
                        of[4 * c + k] = u8::from(f[k]);
                    }
                }
            });
    }

    fn reference(c: &Chunk, terms: &[Term], dir: Direction, threads: usize) -> (Vec<f32>, Vec<u8>) {
        let mut od = vec![0f32; c.data.len()];
        let mut of = vec![0u8; c.flags.len()];
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(threads)
            .build()
            .unwrap();
        pool.install(|| run_full_band(c, terms, dir, &mut od, &mut of));
        (od, of)
    }

    /// A term with `slots[a]` slots for antenna `a` at irregular times inside
    /// and around the data's, about one element in eight flagged, and all of
    /// antenna 1's when `flag_ant_1`.
    fn uneven_term(
        rng: &mut Rng,
        kind: Kind,
        slots: &[usize; NANT],
        nchan_sol: usize,
        flagged: bool,
        flag_ant_1: bool,
    ) -> Owned {
        let npar = kind.npar();
        let nf = if kind.float_param() { 1 } else { 2 };
        let (mut params, mut flags, mut slot_time) = (Vec::new(), Vec::new(), Vec::new());
        let mut slot_start = vec![0];
        for (a, &n) in slots.iter().enumerate() {
            let mut t = 90.0 + 10.0 * rng.next();
            for _ in 0..n {
                slot_time.push(t);
                t += 200.0 / n as f64 * (0.6 + 0.3 * rng.next().abs());
                for _ in 0..nchan_sol * npar {
                    if nf == 1 {
                        params.push((5.0 * rng.next()) as f32);
                    } else {
                        let amp = 1.0 + 0.3 * rng.next();
                        let ph = 3.1 * rng.next();
                        params.push((amp * ph.cos()) as f32);
                        params.push((amp * ph.sin()) as f32);
                    }
                    let f = flagged && (rng.next() > 0.75 || (flag_ant_1 && a == 1));
                    flags.push(u8::from(f));
                }
            }
            slot_start.push(slot_start[a] + n);
        }
        Owned {
            kind,
            time_interp: Interp::Linear,
            freq_interp: Interp::Linear,
            slot_start,
            slot_time,
            nchan_sol,
            params,
            flags,
            sol_freq: freqs(nchan_sol),
        }
    }

    /// Rows of every baseline of the antennas in `ants` at `NTIME` times, the
    /// data and flags of `nchan` channels.
    fn rows(rng: &mut Rng, ants: &[u32], nchan: usize) -> Vis {
        let (mut time, mut a1, mut a2) = (Vec::new(), Vec::new(), Vec::new());
        for t in 0..NTIME {
            for (i, &p) in ants.iter().enumerate() {
                for &q in &ants[i + 1..] {
                    // Two baselines miss a time each, so that some (antenna,
                    // time) pairs come from one row only.
                    if (t == 3 && p == 0 && q == 2) || (t == 7 && q == 5) {
                        continue;
                    }
                    time.push(100.0 + 8.0 * t as f64 + 4.0);
                    a1.push(p);
                    a2.push(q);
                }
            }
        }
        let n = time.len() * nchan;
        Vis {
            data: (0..8 * n).map(|_| (10.0 * rng.next()) as f32).collect(),
            flags: (0..4 * n).map(|_| u8::from(rng.next() > 0.9)).collect(),
            time,
            a1,
            a2,
            freq: freqs(NCHAN),
        }
    }

    /// Issue #476: the tables of one row per (antenna, time) or per
    /// single-slot antenna, one Rec for a channel-invariant term and the
    /// chunk's channels only, against the full-band tables, bit for bit, at
    /// 1, 2 and 8 threads, both directions, every interpolation, the whole
    /// band and channel windows of it.
    #[test]
    fn compact_tables_equal_full_band_tables_bit_for_bit() {
        let mut rng = Rng(20261212);
        const MIXED: [usize; NANT] = [0, 1, 5, 1, 3, 2];
        const ONE: [usize; NANT] = [1; NANT];
        const MANY: [usize; NANT] = [4, 4, 4, 4, 4, 4];
        // Each set is applied as one chain.
        let sets: Vec<Vec<Owned>> = vec![
            // Channel-invariant G and T (one solution channel), slot counts 0,
            // 1 and many per antenna; K on one channel is not invariant.
            vec![
                uneven_term(&mut rng, Kind::G, &MIXED, 1, true, false),
                uneven_term(&mut rng, Kind::T, &MIXED, 1, true, false),
                uneven_term(&mut rng, Kind::K, &MIXED, 1, false, false),
            ],
            // Every antenna one slot: invariant in time and in channel.
            vec![
                uneven_term(&mut rng, Kind::G, &ONE, 1, true, true),
                uneven_term(&mut rng, Kind::T, &ONE, 1, false, false),
                uneven_term(&mut rng, Kind::K, &ONE, 1, true, false),
                uneven_term(&mut rng, Kind::KCross, &ONE, 1, false, false),
            ],
            // Per-channel terms on the data's channels without flags (the
            // copy branch of the frequency resampling) and with them.
            vec![
                uneven_term(&mut rng, Kind::B, &ONE, NCHAN, false, false),
                uneven_term(&mut rng, Kind::Df, &ONE, NCHAN, true, false),
                uneven_term(&mut rng, Kind::Xf, &ONE, NCHAN, true, false),
                uneven_term(&mut rng, Kind::G, &MANY, 1, false, false),
            ],
            // Per-channel terms on other channels than the data's, and a G
            // and a T of a few channels (not invariant).
            vec![
                uneven_term(&mut rng, Kind::B, &MIXED, 16, true, true),
                uneven_term(&mut rng, Kind::G, &MANY, 4, true, false),
                uneven_term(&mut rng, Kind::T, &MIXED, 3, true, false),
                uneven_term(&mut rng, Kind::Xf, &MIXED, 24, true, false),
                uneven_term(&mut rng, Kind::Df, &MIXED, NCHAN, false, false),
                uneven_term(&mut rng, Kind::KCross, &MIXED, 1, true, false),
            ],
        ];
        // (first channel, channels): the whole band, windows inside it and
        // at both ends, one channel.
        let windows = [(0, NCHAN), (5, 11), (0, 7), (NCHAN - 9, 9), (40, 1)];
        // Every antenna, and antenna 3 in no row.
        let arrays: [&[u32]; 2] = [&[0, 1, 2, 3, 4, 5], &[0, 1, 2, 4, 5]];
        let interps = [
            (Interp::Linear, Interp::Linear),
            (Interp::Nearest, Interp::Nearest),
            (Interp::LinearValid, Interp::Nearest),
            (Interp::NearestValid, Interp::Linear),
        ];
        let mut sets = sets;
        for (first, nchan) in windows {
            for ants in arrays {
                let v = rows(&mut rng, ants, nchan);
                let chunk = Chunk {
                    nrow: v.time.len(),
                    nchan,
                    nant: NANT,
                    data: &v.data,
                    flags: &v.flags,
                    time: &v.time,
                    antenna1: &v.a1,
                    antenna2: &v.a2,
                    freq: &v.freq,
                    first_chan: first,
                };
                for set in sets.iter_mut() {
                    for (time_interp, freq_interp) in interps {
                        for o in set.iter_mut() {
                            o.time_interp = time_interp;
                            o.freq_interp = freq_interp;
                        }
                        let terms: Vec<Term> = set.iter().map(Owned::term).collect();
                        for dir in [Direction::Correct, Direction::Corrupt] {
                            let (rd, rf) = reference(&chunk, &terms, dir, 1);
                            for threads in [1, 2, 8] {
                                let mut od = vec![0f32; v.data.len()];
                                let mut of = vec![0u8; v.flags.len()];
                                apply(&chunk, &terms, dir, threads, &mut od, &mut of).unwrap();
                                assert!(
                                    same_bits(&od, &rd),
                                    "data: window {first}+{nchan}, {} antennas, \
                                     {time_interp:?}/{freq_interp:?}, {dir:?}, {threads} threads",
                                    ants.len()
                                );
                                assert_eq!(of, rf);
                                let (d, f) = reference(&chunk, &terms, dir, threads);
                                assert!(same_bits(&d, &rd));
                                assert_eq!(f, rf);
                            }
                        }
                    }
                }
            }
        }
    }

    /// Issue #476: what the compact tables hold. A channel-invariant term has
    /// one Rec per row, an antenna with one slot or none one row for all its
    /// times, and a per-channel term the chunk's channels only.
    #[test]
    fn compact_table_sizes() {
        let mut rng = Rng(476);
        const SLOTS: [usize; NANT] = [0, 1, 5, 1, 3, 2];
        let pairs: Vec<(usize, f64)> = (0..NANT)
            .flat_map(|a| (0..NTIME).map(move |t| (a, 104.0 + 8.0 * t as f64)))
            .collect();
        let fout: Vec<f64> = freqs(NCHAN).iter().map(|f| f / 1e9).collect();
        // Antennas 0, 1 and 3: one row each; 2, 4 and 5: one per time.
        let nrows = 3 + 3 * NTIME;
        let g = uneven_term(&mut rng, Kind::G, &SLOTS, 1, true, false);
        let table = Table::new(&g.term(), NANT, &pairs, &fout, 5, 11);
        assert_eq!((table.width, table.step), (1, 0));
        assert_eq!(table.recs.len(), nrows);
        assert_eq!(table.row.len(), pairs.len());
        assert_eq!(table.row[NTIME], table.row[2 * NTIME - 1]);
        assert_ne!(table.row[2 * NTIME], table.row[2 * NTIME + 1]);
        for kind in [Kind::K, Kind::KCross] {
            let k = uneven_term(&mut rng, kind, &SLOTS, 1, false, false);
            let table = Table::new(&k.term(), NANT, &pairs, &fout, 5, 11);
            assert_eq!((table.width, table.step), (11, 1));
            assert_eq!(table.recs.len(), nrows * 11);
        }
        let b = uneven_term(&mut rng, Kind::B, &[1; NANT], 16, true, false);
        let table = Table::new(&b.term(), NANT, &pairs, &fout, 5, 11);
        assert_eq!(table.recs.len(), NANT * 11);
    }

    /// The same bits, or both NaN: Rust leaves the sign and payload of a NaN
    /// that arithmetic returns unspecified (the compiler may swap the
    /// operands of `+` and `*`, and x86 returns the first operand's NaN), so
    /// two compilations of one expression may differ there.
    fn same_or_nan(a: f32, b: f32) -> bool {
        a.to_bits() == b.to_bits() || (a.is_nan() && b.is_nan())
    }

    /// Issue #516: `Divisor` is `C::div` bit for bit, on zeros of both signs,
    /// subnormal, huge, infinite and NaN parts and random values.
    #[test]
    fn divisor_equals_complex_div_bit_for_bit() {
        let mut rng = Rng(516);
        let mut parts = vec![
            0.0,
            -0.0,
            1.0,
            -1.0,
            1e-310,
            -3e-320,
            1e300,
            -1e300,
            f64::INFINITY,
            f64::NEG_INFINITY,
            f64::NAN,
            f64::MIN_POSITIVE,
        ];
        parts.extend((0..12).map(|_| 10.0 * rng.next()));
        let (mut n, mut nan_bits) = (0, 0);
        for &br in &parts {
            for &bi in &parts {
                let o = C::new(br, bi);
                let d = Divisor::new(o);
                for &ar in &parts {
                    for &ai in &parts {
                        let a = C::new(ar, ai);
                        let (want, got) = (a.div(o), d.div(a));
                        let same = |x: f64, y: f64| {
                            x.to_bits() == y.to_bits() || (x.is_nan() && y.is_nan())
                        };
                        assert!(
                            same(want.re, got.re) && same(want.im, got.im),
                            "({ar}, {ai}) / ({br}, {bi})"
                        );
                        nan_bits += usize::from(want.re.to_bits() != got.re.to_bits())
                            + usize::from(want.im.to_bits() != got.im.to_bits());
                        n += 1;
                    }
                }
            }
        }
        assert_eq!(n, 24usize.pow(4));
        eprintln!("divisor: {n} quotients, {nan_bits} NaN parts with other bits");
    }

    /// Issue #516: the per-term passes over tiles of channels against the
    /// loop per channel (`run_full_band`), bit for bit: chunks of 1 to 200
    /// channels (one tile, a tile and one, several with a remainder) at
    /// several first channels, both directions, 1, 2 and 8 threads, zero,
    /// infinite and NaN gains among the solutions, NaN and infinite data,
    /// Df with flagged parallel hands, two terms of one kind, invariant and
    /// per-channel terms of every kind.
    #[test]
    fn per_term_passes_equal_per_channel_loop_bit_for_bit() {
        const NB: usize = 200;
        let mut rng = Rng(20261214);
        const MIXED: [usize; NANT] = [0, 1, 5, 1, 3, 2];
        const ONE: [usize; NANT] = [1; NANT];
        const MANY: [usize; NANT] = [4, 4, 4, 4, 4, 4];
        // Zero, infinite and NaN values in about one solution element in
        // twelve (both parts of a complex one).
        let poison = |o: &mut Owned, rng: &mut Rng| {
            let nf = if o.kind.float_param() { 1 } else { 2 };
            for e in 0..o.params.len() / nf {
                let x = rng.next();
                let value = if x > 0.94 {
                    0.0
                } else if x > 0.93 {
                    f32::INFINITY
                } else if x > 0.92 {
                    f32::NAN
                } else {
                    continue;
                };
                for p in 0..nf {
                    o.params[nf * e + p] = value;
                }
            }
        };
        let mut sets: Vec<Vec<Owned>> = vec![
            // The whole-band chain of #476's bench: K B G T Df.
            vec![
                uneven_term(&mut rng, Kind::K, &ONE, 1, false, false),
                uneven_term(&mut rng, Kind::B, &ONE, NB, true, false),
                uneven_term(&mut rng, Kind::G, &MANY, 1, true, false),
                uneven_term(&mut rng, Kind::T, &MIXED, 1, true, true),
                uneven_term(&mut rng, Kind::Df, &ONE, NB, true, false),
            ],
            // Two G (one invariant, one per channel), Xf, KCROSS, Df on one
            // channel (invariant), T.
            vec![
                uneven_term(&mut rng, Kind::G, &MIXED, 1, true, false),
                uneven_term(&mut rng, Kind::G, &ONE, 7, true, true),
                uneven_term(&mut rng, Kind::Xf, &MIXED, 24, true, false),
                uneven_term(&mut rng, Kind::KCross, &MIXED, 1, true, false),
                uneven_term(&mut rng, Kind::Df, &MANY, 1, true, false),
                uneven_term(&mut rng, Kind::T, &ONE, 1, false, false),
            ],
            // Unflagged invariant G and T only (the fast paths without flags).
            vec![
                uneven_term(&mut rng, Kind::G, &MANY, 1, false, false),
                uneven_term(&mut rng, Kind::T, &MANY, 1, false, false),
            ],
        ];
        // The same chains with zero, infinite and NaN gains.
        let mut poisoned: Vec<Vec<Owned>> = vec![
            vec![
                uneven_term(&mut rng, Kind::K, &ONE, 1, false, false),
                uneven_term(&mut rng, Kind::B, &ONE, NB, true, false),
                uneven_term(&mut rng, Kind::G, &MANY, 1, true, false),
                uneven_term(&mut rng, Kind::T, &MIXED, 1, false, false),
                uneven_term(&mut rng, Kind::Df, &ONE, NB, true, false),
            ],
            vec![
                uneven_term(&mut rng, Kind::G, &ONE, 1, false, false),
                uneven_term(&mut rng, Kind::T, &ONE, 1, false, false),
            ],
        ];
        for set in poisoned.iter_mut() {
            for o in set.iter_mut() {
                poison(o, &mut rng);
            }
        }
        sets.extend(poisoned);
        let windows = [
            (0, 1),
            (17, 1),
            (3, 63),
            (0, 64),
            (7, 65),
            (0, 130),
            (0, NB),
            (130, 70),
        ];
        // NaN outputs whose bits differ, per chain, for finite and for
        // non-finite data.
        let (mut cases, mut values, mut nan_bits) = (0, 0, [[0usize; 2]; 5]);
        for (w, (first, nchan)) in windows.into_iter().enumerate() {
            let mut v = rows(&mut rng, &[0, 1, 2, 3, 4, 5], nchan);
            v.freq = freqs(NB);
            if w % 2 == 1 {
                // NaN and infinite data in a few cells.
                for (i, x) in v.data.iter_mut().enumerate() {
                    if i % 97 == 5 {
                        *x = f32::NAN;
                    } else if i % 89 == 7 {
                        *x = f32::NEG_INFINITY;
                    }
                }
            }
            let chunk = Chunk {
                nrow: v.time.len(),
                nchan,
                nant: NANT,
                data: &v.data,
                flags: &v.flags,
                time: &v.time,
                antenna1: &v.a1,
                antenna2: &v.a2,
                freq: &v.freq,
                first_chan: first,
            };
            for (s, set) in sets.iter().enumerate() {
                let terms: Vec<Term> = set.iter().map(Owned::term).collect();
                for dir in [Direction::Correct, Direction::Corrupt] {
                    let (rd, rf) = reference(&chunk, &terms, dir, 1);
                    for threads in [1, 2, 8] {
                        let mut od = vec![0f32; v.data.len()];
                        let mut of = vec![0u8; v.flags.len()];
                        apply(&chunk, &terms, dir, threads, &mut od, &mut of).unwrap();
                        if let Some(i) = (0..od.len()).find(|&i| !same_or_nan(od[i], rd[i])) {
                            panic!(
                                "data: window {first}+{nchan}, {dir:?}, {threads} threads, set {s}, \
                                 value {i}: {} ({:#x}) against {} ({:#x}), input {}",
                                od[i],
                                od[i].to_bits(),
                                rd[i],
                                rd[i].to_bits(),
                                v.data[i]
                            );
                        }
                        assert_eq!(of, rf, "flags: window {first}+{nchan}, {dir:?}");
                        nan_bits[s][w % 2] += od
                            .iter()
                            .zip(&rd)
                            .filter(|(a, b)| a.to_bits() != b.to_bits())
                            .count();
                        values += od.len();
                        cases += 1;
                    }
                }
            }
        }
        assert_eq!(cases, windows.len() * 5 * 2 * 3);
        eprintln!(
            "per-term passes: {cases} cases, {values} values, NaN with other bits per chain {nan_bits:?}"
        );
        // Finite solutions and finite data give the same bits everywhere.
        for chain in &nan_bits[..3] {
            assert_eq!(chain[0], 0);
        }
    }

    /// The loop per channel's work on one cell for one term, as `run` did it
    /// before issue #516 (and `run_full_band` still does): flags, then values.
    fn cell_flags_old(f: &mut [bool; 4], kind: Kind, gp: Rec, gq: Rec) {
        if kind == Kind::Df {
            f[1] |= gp.f[0] || f[3] || gq.f[1] || f[0];
            f[2] |= gp.f[1] || f[0] || gq.f[0] || f[3];
        } else {
            for (k, &(a, b)) in POLS.iter().enumerate() {
                f[k] |= gp.f[a] || gq.f[b];
            }
        }
    }

    fn cell_values_old(v: &mut [C; 4], kind: Kind, gp: Rec, gq: Rec, direction: Direction) {
        if kind == Kind::Df {
            let leak = |r: &Rec| {
                if r.f[0] || r.f[1] {
                    [C::new(-1.0, 0.0); 2]
                } else {
                    r.v
                }
            };
            let (dp, dq) = (leak(&gp), leak(&gq));
            let (xx, yy) = (v[0], v[3]);
            let dxy = dp[0].mul(yy).add(dq[1].conj().mul(xx));
            let dyx = dp[1].mul(xx).add(dq[0].conj().mul(yy));
            if direction == Direction::Correct {
                v[1] = v[1].sub(dxy);
                v[2] = v[2].sub(dyx);
            } else {
                v[1] = v[1].add(dxy);
                v[2] = v[2].add(dyx);
            }
            return;
        }
        for (k, &(a, b)) in POLS.iter().enumerate() {
            if gp.f[a] && gq.f[b] {
                continue;
            }
            let ga = if gp.f[a] { C::ONE } else { gp.v[a] };
            let gb = if gq.f[b] { C::ONE } else { gq.v[b] };
            let g = ga.mul(gb.conj());
            v[k] = match direction {
                Direction::Correct => v[k].div(g),
                Direction::Corrupt => v[k].mul(g),
            };
        }
    }

    /// Issue #97: DfLLS corrects by the full inverse of `[[1, d_x], [d_y,
    /// 1]]` on each side, and corrupting undoes it; a bad leakage flags all
    /// four correlations and leaves that side unapplied.
    #[test]
    fn dflls_is_the_full_inverse() {
        let dp = Rec {
            v: [C::new(0.05, -0.02), C::new(-0.03, 0.04)],
            f: [false; 2],
        };
        let dq = Rec {
            v: [C::new(-0.01, 0.06), C::new(0.02, 0.01)],
            f: [false; 2],
        };
        let v0 = [
            C::new(10.0, 1.0),
            C::new(0.4, -0.3),
            C::new(-0.2, 0.5),
            C::new(9.0, -2.0),
        ];
        let recs = [dp, dq];
        let mut v = [v0];
        apply_dflls::<true>(&mut v, &recs, 0, 1, 0);
        // J_p (corrected) J_q^H gives the data back.
        let back = sandwich(
            &dflls_jones::<false>(&dp),
            &v[0],
            &dflls_jones::<false>(&dq),
        );
        for k in 0..4 {
            assert!((back[k].re - v0[k].re).abs() < 1e-12 && (back[k].im - v0[k].im).abs() < 1e-12);
        }
        apply_dflls::<false>(&mut v, &recs, 0, 1, 0);
        for k in 0..4 {
            assert!((v[0][k].re - v0[k].re).abs() < 1e-12 && (v[0][k].im - v0[k].im).abs() < 1e-12);
        }
        let bad = Rec {
            v: dp.v,
            f: [false, true],
        };
        let mut f = [[false; 4]];
        flag_general(&mut f, &[bad, dq], 0, 1, 0);
        assert_eq!(f[0], [true; 4]);
        let mut f = [[false, false, true, false]];
        flag_general(&mut f, &recs, 0, 1, 0);
        assert_eq!(f[0], [true; 4]);
        assert_eq!(
            dflls_jones::<true>(&bad),
            [C::ONE, C::default(), C::default(), C::ONE]
        );
        assert_eq!(Kind::from_code(8), Some(Kind::DfLls));
        assert_eq!(Kind::DfLls.type_key(), Kind::Df.type_key());
    }

    /// Issue #516: the passes over a tile against the per-cell code, in f64
    /// (before the f32 store, which hides most rounding differences), every
    /// bit: diagonal and Df, step 0 and 1, both directions, receptor flags
    /// on one side, both sides and none, accumulated input flags, tiles of
    /// 1 to TILE cells, finite values only.
    #[test]
    fn tile_passes_equal_per_cell_code_in_f64() {
        let mut rng = Rng(51614);
        let rec = |rng: &mut Rng| Rec {
            v: std::array::from_fn(|_| C::new(2.0 * rng.next(), 2.0 * rng.next())),
            f: std::array::from_fn(|_| rng.next() > 0.6),
        };
        let mut n = 0;
        for len in [1, 2, 17, TILE] {
            for step in [0, 1] {
                for kind in [Kind::G, Kind::Df] {
                    for direction in [Direction::Correct, Direction::Corrupt] {
                        for _ in 0..20 {
                            let nrec = if step == 0 { 1 } else { len };
                            let recs: Vec<Rec> = (0..2 * nrec).map(|_| rec(&mut rng)).collect();
                            let (bp, bq) = (0, nrec);
                            let v0: Vec<[C; 4]> = (0..len)
                                .map(|_| {
                                    std::array::from_fn(|_| {
                                        C::new(9.0 * rng.next(), 9.0 * rng.next())
                                    })
                                })
                                .collect();
                            let f0: Vec<[bool; 4]> = (0..len)
                                .map(|_| std::array::from_fn(|_| rng.next() > 0.7))
                                .collect();
                            let (mut v, mut f) = (v0.clone(), f0.clone());
                            if kind == Kind::Df {
                                flag_df(&mut f, &recs, bp, bq, step);
                                match direction {
                                    Direction::Correct => {
                                        apply_df::<true>(&mut v, &recs, bp, bq, step)
                                    }
                                    Direction::Corrupt => {
                                        apply_df::<false>(&mut v, &recs, bp, bq, step)
                                    }
                                }
                            } else {
                                flag_diag(&mut f, &recs, bp, bq, step);
                                match direction {
                                    Direction::Correct => {
                                        apply_diag::<true>(&mut v, &recs, bp, bq, step)
                                    }
                                    Direction::Corrupt => {
                                        apply_diag::<false>(&mut v, &recs, bp, bq, step)
                                    }
                                }
                            }
                            for j in 0..len {
                                let (gp, gq) = (recs[bp + j * step], recs[bq + j * step]);
                                let (mut vo, mut fo) = (v0[j], f0[j]);
                                cell_flags_old(&mut fo, kind, gp, gq);
                                cell_values_old(&mut vo, kind, gp, gq, direction);
                                assert_eq!(f[j], fo);
                                for k in 0..4 {
                                    assert_eq!(
                                        (v[j][k].re.to_bits(), v[j][k].im.to_bits()),
                                        (vo[k].re.to_bits(), vo[k].im.to_bits()),
                                        "{kind:?} step {step} {direction:?} len {len} cell {j} corr {k}"
                                    );
                                }
                                n += 1;
                            }
                        }
                    }
                }
            }
        }
        assert_eq!(n, 20 * 2 * 2 * 2 * (1 + 2 + 17 + TILE));
    }

    #[test]
    fn sse2_and_avx2_give_identical_bits() {
        assert!(matches!(level_name(), "avx2" | "scalar"));
        let mut rng = Rng(0x5520_c4a1);
        let (nrow, nchan, nant) = (5usize, TILE + 23, 4usize);
        let data: Vec<f32> = (0..8 * nrow * nchan)
            .map(|_| (rng.next() * 3.0) as f32)
            .collect();
        let flags: Vec<u8> = (0..4 * nrow * nchan)
            .map(|_| u8::from(rng.next() > 0.75))
            .collect();
        let time: Vec<f64> = (0..nrow).map(|r| 100.0 + r as f64 * 8.0).collect();
        let a1: Vec<u32> = (0..nrow).map(|r| (r % nant) as u32).collect();
        let a2: Vec<u32> = (0..nrow).map(|r| ((r + 1) % nant) as u32).collect();
        let freq: Vec<f64> = (0..nchan).map(|c| 1.0e9 + c as f64 * 1.0e6).collect();
        let chunk = Chunk {
            nrow,
            nchan,
            nant,
            data: &data,
            flags: &flags,
            time: &time,
            antenna1: &a1,
            antenna2: &a2,
            freq: &freq,
            first_chan: 0,
        };

        let make_rec = |rng: &mut Rng| -> Rec {
            Rec {
                v: std::array::from_fn(|_| {
                    if rng.next() > 0.9 {
                        C::new(0.0, 0.0)
                    } else {
                        C::new(rng.next() * 1.5, rng.next() * 1.5)
                    }
                }),
                f: std::array::from_fn(|_| rng.next() > 0.8),
            }
        };
        let kinds = vec![Kind::B, Kind::K, Kind::G, Kind::Df, Kind::Xf, Kind::DfLls];
        let tables: Vec<Table> = kinds
            .iter()
            .enumerate()
            .map(|(idx, _)| {
                let step = usize::from(idx % 2 == 0);
                let width = if step == 1 { nchan } else { 1 };
                let recs: Vec<Rec> = (0..nant * width).map(|_| make_rec(&mut rng)).collect();
                Table {
                    recs,
                    row: (0..nant).collect(),
                    width,
                    step,
                }
            })
            .collect();

        for direction in [Direction::Correct, Direction::Corrupt] {
            let flag_order: Vec<usize> = match direction {
                Direction::Correct => (0..kinds.len()).collect(),
                Direction::Corrupt => (0..kinds.len()).rev().collect(),
            };
            for r in 0..nrow {
                let p1 = a1[r] as usize;
                let p2 = a2[r] as usize;
                let at: Vec<(usize, usize, usize)> = tables
                    .iter()
                    .map(|t| (t.row[p1] * t.width, t.row[p2] * t.width, t.step))
                    .collect();
                let (mut od_sc, mut of_sc) = (vec![0.0f32; 8 * nchan], vec![0u8; 4 * nchan]);
                run_row_scalar(
                    &chunk,
                    &tables,
                    &kinds,
                    &flag_order,
                    &at,
                    direction,
                    r * nchan,
                    nchan,
                    &mut od_sc,
                    &mut of_sc,
                );
                #[cfg(target_arch = "x86_64")]
                if std::is_x86_feature_detected!("avx2") {
                    let (mut od_av, mut of_av) = (vec![0.0f32; 8 * nchan], vec![0u8; 4 * nchan]);
                    unsafe {
                        run_row_avx2(
                            &chunk,
                            &tables,
                            &kinds,
                            &flag_order,
                            &at,
                            direction,
                            r * nchan,
                            nchan,
                            &mut od_av,
                            &mut of_av,
                        )
                    };
                    let sc_bits: Vec<u32> = od_sc.iter().map(|x| x.to_bits()).collect();
                    let av_bits: Vec<u32> = od_av.iter().map(|x| x.to_bits()).collect();
                    assert_eq!(sc_bits, av_bits);
                    assert_eq!(of_sc, of_av);
                }
            }
        }

        // BinnedJones: binned_mats_chunk, prepared_apply_row, apply_jones_row.
        let (ntb, nfb) = (2usize, 3usize);
        let nsol = ntb * nfb * nant;
        let mut gains: Vec<f64> = (0..8 * nsol).map(|_| rng.next() * 2.0).collect();
        // Inject a singular 2x2 gain at s = 1.
        gains[8..16].copy_from_slice(&[1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0]);
        let valid: Vec<u8> = (0..nsol).map(|s| u8::from(s % 5 != 2)).collect();
        let time_bin: Vec<u32> = (0..nrow).map(|r| (r % ntb) as u32).collect();
        let freq_bin: Vec<u32> = (0..nchan).map(|c| (c % nfb) as u32).collect();
        let term = BinnedJones {
            ntime_bins: ntb,
            nfreq_bins: nfb,
            gains: &gains,
            valid: &valid,
            time_bin: &time_bin,
            freq_bin: &freq_bin,
        };
        let mat_bits = |m: &Option<M2>| -> Option<[u64; 8]> {
            m.map(|x| {
                [
                    x[0].re.to_bits(),
                    x[0].im.to_bits(),
                    x[1].re.to_bits(),
                    x[1].im.to_bits(),
                    x[2].re.to_bits(),
                    x[2].im.to_bits(),
                    x[3].re.to_bits(),
                    x[3].im.to_bits(),
                ]
            })
        };
        for direction in [Direction::Correct, Direction::Corrupt] {
            let mut mats_sc = vec![None; nsol];
            binned_mats_chunk_scalar(&gains, &valid, 0, direction, &mut mats_sc);
            #[cfg(target_arch = "x86_64")]
            if std::is_x86_feature_detected!("avx2") {
                let mut mats_av = vec![None; nsol];
                unsafe { binned_mats_chunk_avx2(&gains, &valid, 0, direction, &mut mats_av) };
                let b_sc: Vec<_> = mats_sc.iter().map(mat_bits).collect();
                let b_av: Vec<_> = mats_av.iter().map(mat_bits).collect();
                assert_eq!(b_sc, b_av);

                for r in 0..nrow {
                    let mut p_sc = data[8 * r * nchan..8 * (r + 1) * nchan].to_vec();
                    let mut p_av = p_sc.clone();
                    prepared_apply_row_scalar(
                        &mats_sc,
                        nfb,
                        nant,
                        time_bin[r] as usize,
                        &freq_bin,
                        a1[r] as usize,
                        a2[r] as usize,
                        &mut p_sc,
                    );
                    unsafe {
                        prepared_apply_row_avx2(
                            &mats_av,
                            nfb,
                            nant,
                            time_bin[r] as usize,
                            &freq_bin,
                            a1[r] as usize,
                            a2[r] as usize,
                            &mut p_av,
                        )
                    };
                    assert_eq!(
                        p_sc.iter().map(|x| x.to_bits()).collect::<Vec<_>>(),
                        p_av.iter().map(|x| x.to_bits()).collect::<Vec<_>>()
                    );

                    let (mut jd_sc, mut jf_sc) = (vec![0.0f32; 8 * nchan], vec![0u8; 4 * nchan]);
                    let (mut jd_av, mut jf_av) = (vec![0.0f32; 8 * nchan], vec![0u8; 4 * nchan]);
                    apply_jones_row_scalar(&chunk, &term, &mats_sc, r, &mut jd_sc, &mut jf_sc);
                    unsafe {
                        apply_jones_row_avx2(&chunk, &term, &mats_av, r, &mut jd_av, &mut jf_av)
                    };
                    assert_eq!(
                        jd_sc.iter().map(|x| x.to_bits()).collect::<Vec<_>>(),
                        jd_av.iter().map(|x| x.to_bits()).collect::<Vec<_>>()
                    );
                    assert_eq!(jf_sc, jf_av);
                }
            }
        }
    }
}
