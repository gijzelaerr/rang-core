// SPDX-License-Identifier: GPL-3.0-or-later
// Follows CASA's C++ source in part (Copyright (C) Associated
// Universities, Inc. Washington DC, USA; (L)GPL version 2 or later):
// notices in THIRD-PARTY-NOTICES.txt.
//! The leakage term Df (task C6, `research/c6-polterms.md`; C1 term T11,
//! `research/c1-calibration-chain.md` section 1.4).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the GNU General Public
//! License, version 3 or (at your option) any later version; see `LICENSE`.
//!
//! CASA's `polcal(poltype='Df')` fits CASA's linearised D (`Jones::GenLinear`;
//! the parallel hands get weight 0 in `DJones::guessPar`) to the cross hands
//! by `VisCalSolver2`. The model is linear in the leakages:
//!
//! ```text
//! V_XY - M_XY = d_x,p M_YY + conj(d_y,q) M_XX
//! V_YX - M_YX = d_y,p M_XX + conj(d_x,q) M_YY
//! ```
//!
//! (`M` the model corrupted by the higher terms and P), so this module solves
//! the weighted least-squares problem directly, per solution interval and
//! channel: real normal equations over `(Re, Im)` of `d_x`, `d_y` of every
//! antenna, accumulated over unflagged, non-autocorrelation cross-hand cells
//! with positive weight, and solved by Cholesky. Written from the equations;
//! no CASA or QuartiCal code is copied.
//!
//! - **Gauge.** When `M_XX = M_YY` in every cell (an unpolarised calibrator,
//!   CARACal's strategy 1) the cost is unchanged by `d_x -> d_x + z`,
//!   `d_y -> d_y - conj(z)` for all antennas. CASA then references the
//!   solution subtractively (`SolvableVisJones::applyRefAnt`, case D:
//!   `d_x,p -= d_x,r`, `d_y,p += conj(d_x,r)`), which removes exactly that
//!   freedom; solving with `d_x,r = 0` held fixed gives the same referenced
//!   values. With `gauge` set, the first antenna of `refants` that keeps data
//!   in the channel has its `d_x` fixed at 0; the antenna used is returned.
//!   Without it every parameter is free and the caller references. More
//!   generally the cost is unchanged by `d_x -> d_x + z`, `d_y -> d_y -
//!   conj(z) rho` whenever `rho = M_YY / M_XX` is the same real number in
//!   every cell, so a polarised calibrator needs a rotating model
//!   (parallactic coverage); `rang.cal_pol.df` refuses a constant `rho != 1`.
//! - **`minblperant`** (`verifyConstraints`): per interval and channel, an
//!   antenna is used only if it has at least `minblperant` baselines with a
//!   usable cross-hand cell to other used antennas; eliminations repeat until
//!   none changes. Eliminated antennas are flagged.
//! - **Errors.** The covariance of the free parameters is `N^-1` (exact for
//!   weights `1/sigma^2`); returned per parameter as the variances of the
//!   real and imaginary parts, with the interval's `chi2` and its number of
//!   real equations, so that the caller can scale them.
//!
//! Channels are solved in parallel, each accumulating its rows in a fixed
//! order, so the result does not depend on the thread count.
//!
//! The order of the floating-point operations is part of the result:
//! every entry of the normal equations receives its addends in row order
//! (per row XY then YX, real then imaginary equation), and the
//! factorisation and substitutions subtract their products per entry in
//! ascending order, with no fused multiply-add. Issue #509 changed the
//! loops around those operations, not the operations
//! (`research/results/df-chol-509/README.md`); the tests keep the earlier
//! solve as `reference` and compare bit for bit. Issue #518 added vector
//! bodies of the factorisation and of the diagonal of the inverse for
//! x86-64 (`leakage_simd.rs`: AVX2 or AVX-512F, chosen at run time), which
//! keep those operations too; other CPUs, aarch64 among them, run the
//! scalar bodies below (`research/results/df-simd-518/README.md`). It also
//! reads the cells of a few adjacent channels in one pass over the rows
//! (`gather`) before accumulating each channel from the copy.

use rayon::prelude::*;

use crate::wgridder::prefetch;

#[cfg(target_arch = "x86_64")]
#[path = "leakage_simd.rs"]
mod simd;

/// The instruction set of the factorisation and of the diagonal of the
/// inverse. Every level gives the same bits.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
#[cfg_attr(not(target_arch = "x86_64"), allow(dead_code))]
enum Level {
    Scalar,
    Avx2,
    Avx512,
}

/// The best level this CPU has (always `Scalar` off x86-64).
fn detected() -> Level {
    static LEVEL: std::sync::OnceLock<Level> = std::sync::OnceLock::new();
    *LEVEL.get_or_init(|| {
        #[cfg(target_arch = "x86_64")]
        {
            if std::is_x86_feature_detected!("avx512f") {
                return Level::Avx512;
            }
            if std::is_x86_feature_detected!("avx2") {
                return Level::Avx2;
            }
        }
        Level::Scalar
    })
}

/// The name of [`detected`] for receipts (issue 315).
pub fn level_name() -> &'static str {
    match detected() {
        Level::Scalar => "scalar",
        Level::Avx2 => "avx2",
        Level::Avx512 => "avx512",
    }
}

/// How many rows ahead the passes over an interval's rows prefetch the
/// cells of a channel: they stride by a whole row of channels, which the
/// hardware prefetchers do not follow.
const PREFETCH_AHEAD: usize = 8;

/// The same for the pass that gathers a tile of channels (a row's cells of
/// a tile are several cache lines; not tuned).
const GATHER_AHEAD: usize = 2;

/// One Df solve's inputs (see `crosshand::Problem` for the layouts).
pub struct Problem<'a> {
    pub nrow: usize,
    pub nchan: usize,
    pub ntime: usize,
    pub nant: usize,
    pub data: &'a [f32],
    pub model: &'a [f32],
    pub weight: &'a [f32],
    pub flag: &'a [u8],
    pub flag_row: &'a [u8],
    pub antenna1: &'a [u32],
    pub antenna2: &'a [u32],
    pub time_bin: &'a [u32],
}

pub struct Settings<'a> {
    pub minblperant: usize,
    /// Fix the gauge (`d_x = 0`) on the first usable of `refants`.
    pub gauge: bool,
    pub refants: &'a [usize],
}

/// Per `(interval, chan, ant, 2)`: `d` (re, im interleaved), flags,
/// variances of the real and imaginary parts; per `(interval, chan)` the
/// chi-squared, the number of real equations and of free parameters, and
/// the gauge antenna (-1: none).
pub struct Solution {
    pub d: Vec<f64>,
    pub flag: Vec<bool>,
    pub var_re: Vec<f64>,
    pub var_im: Vec<f64>,
    pub chi2: Vec<f64>,
    pub neq: Vec<u64>,
    pub npar: Vec<u64>,
    pub gauge_antenna: Vec<i64>,
}

fn check(p: &Problem) -> Result<(), String> {
    let cells = p.nrow.checked_mul(p.nchan).ok_or("cell count overflows")?;
    if p.data.len() != 8 * cells || p.model.len() != 8 * cells {
        return Err("data and model must be (row, chan, 4) complex64".into());
    }
    if p.weight.len() != 4 * cells || p.flag.len() != 4 * cells {
        return Err("weight and flag must be (row, chan, 4)".into());
    }
    if p.flag_row.len() != p.nrow
        || p.antenna1.len() != p.nrow
        || p.antenna2.len() != p.nrow
        || p.time_bin.len() != p.nrow
    {
        return Err("flag_row, antenna1, antenna2 and time_bin need one value per row".into());
    }
    if p.time_bin.iter().any(|&t| t as usize >= p.ntime) {
        return Err("time_bin out of range".into());
    }
    if p.antenna1
        .iter()
        .chain(p.antenna2)
        .any(|&a| a as usize >= p.nant)
    {
        return Err("antenna index out of range".into());
    }
    Ok(())
}

fn c(v: &[f32], i: usize) -> (f64, f64) {
    (f64::from(v[2 * i]), f64::from(v[2 * i + 1]))
}

/// The two real equations of one cross-hand cell, from the real and the
/// imaginary part: the four parameters both contain, and their
/// coefficients in each. Parameters of antenna `a`: `4a` Re d_x, `4a + 1`
/// Im d_x, `4a + 2` Re d_y, `4a + 3` Im d_y.
fn equations(
    hand: usize,
    p: usize,
    q: usize,
    mxx: (f64, f64),
    myy: (f64, f64),
) -> ([usize; 4], [f64; 4], [f64; 4]) {
    let (b_r, b_i) = mxx;
    let (a_r, a_i) = myy;
    if hand == 0 {
        // XY: d_x,p M_YY + conj(d_y,q) M_XX.
        (
            [4 * p, 4 * p + 1, 4 * q + 2, 4 * q + 3],
            [a_r, -a_i, b_r, b_i],
            [a_i, a_r, b_i, -b_r],
        )
    } else {
        // YX: d_y,p M_XX + conj(d_x,q) M_YY.
        (
            [4 * p + 2, 4 * p + 3, 4 * q, 4 * q + 1],
            [b_r, -b_i, a_r, a_i],
            [b_i, b_r, a_i, -a_r],
        )
    }
}

/// In-place Cholesky of the `n x n` row-major SPD matrix, read from its
/// lower triangle only; false if not positive definite. On success the
/// lower triangle holds `L` and the strict upper triangle `L^T` (row `k`
/// of the upper triangle is column `k` of `L`, contiguous), which the
/// substitutions below read.
///
/// Row by row, in axpy form (issue #509): once `l_ik` is known, row `i`
/// has `l_ik * l_jk` subtracted for every `j` in `k + 1..=i` in a pass
/// over row `k` of the upper triangle, four steps `k` to a pass. Each
/// entry `(i, j)` so receives the subtractions `l_ik * l_jk` for
/// `k = 0..j` in ascending `k`, one rounded multiply and one rounded
/// subtract each, and is then divided by `l_jj`: the operations, in the
/// order, of the dot-product form (`s -= l_ik * l_jk` over `k`, then
/// `s / l_jj`), so every bit of `L` is the same; but a pass is
/// independent per entry and vectorises, where the dot product was one
/// chain of dependent subtractions. Rust never fuses the multiply and the
/// subtract.
fn cholesky(a: &mut [f64], n: usize) -> bool {
    for i in 0..n {
        let (head, tail) = a.split_at_mut(i * n);
        let row = &mut tail[..=i];
        let mut k = 0;
        while k + 4 <= i {
            let l0 = row[k] / head[k * n + k];
            let u0 = &head[k * n..];
            let l1 = (row[k + 1] - l0 * u0[k + 1]) / head[(k + 1) * n + k + 1];
            let u1 = &head[(k + 1) * n..];
            let l2 = ((row[k + 2] - l0 * u0[k + 2]) - l1 * u1[k + 2]) / head[(k + 2) * n + k + 2];
            let u2 = &head[(k + 2) * n..];
            let l3 = (((row[k + 3] - l0 * u0[k + 3]) - l1 * u1[k + 3]) - l2 * u2[k + 3])
                / head[(k + 3) * n + k + 3];
            row[k] = l0;
            row[k + 1] = l1;
            row[k + 2] = l2;
            row[k + 3] = l3;
            head[k * n + i] = l0;
            head[(k + 1) * n + i] = l1;
            head[(k + 2) * n + i] = l2;
            head[(k + 3) * n + i] = l3;
            let (h0, rest) = head[k * n..].split_at(n);
            let (h1, rest) = rest.split_at(n);
            let (h2, rest) = rest.split_at(n);
            let r = &mut row[k + 4..];
            let m = r.len();
            let u0 = &h0[k + 4..][..m];
            let u1 = &h1[k + 4..][..m];
            let u2 = &h2[k + 4..][..m];
            let u3 = &rest[k + 4..][..m];
            for j in 0..m {
                r[j] = (((r[j] - l0 * u0[j]) - l1 * u1[j]) - l2 * u2[j]) - l3 * u3[j];
            }
            k += 4;
        }
        while k < i {
            let l = row[k] / head[k * n + k];
            row[k] = l;
            head[k * n + i] = l;
            let upper = &head[k * n + k + 1..=k * n + i];
            for (r, &u) in row[k + 1..].iter_mut().zip(upper) {
                *r -= l * u;
            }
            k += 1;
        }
        let d = row[i];
        if d <= 0.0 || !d.is_finite() {
            return false;
        }
        row[i] = d.sqrt();
    }
    true
}

/// Solve `L L^T x = b` in place, `l` as `cholesky` leaves it. Forward:
/// `b_i` loses `l_ik * b_k` in ascending `k` (an axpy per finished `b_k`
/// over row `k` of the upper triangle: the same operations per entry as
/// the dot product over row `i`). Backward: the dot product over row `i`
/// of the upper triangle, in ascending `k`.
fn cholesky_solve(l: &[f64], n: usize, b: &mut [f64]) {
    for k in 0..n {
        let z = b[k] / l[k * n + k];
        b[k] = z;
        let upper = &l[k * n + k + 1..(k + 1) * n];
        for (v, &u) in b[k + 1..].iter_mut().zip(upper) {
            *v -= u * z;
        }
    }
    for i in (0..n).rev() {
        let mut s = b[i];
        let upper = &l[i * n + i + 1..(i + 1) * n];
        for (&u, &v) in upper.iter().zip(&b[i + 1..]) {
            s -= u * v;
        }
        b[i] = s / l[i * n + i];
    }
}

/// `diag((L L^T)^-1)` into `diag`, `l` as `cholesky` leaves it: entry `i`
/// is `|L^-1 e_i|^2`, and `L^-1 e_i` is zero above row `i`, so each column
/// needs forward substitution on rows `i..n` only (about `n^3 / 6`
/// multiply-adds in all; issue #485). The substitution runs column by
/// column, axpys over rows of the upper triangle (four columns to a pass
/// since issue #509), with the same operations per entry, in the same
/// order, as a forward substitution on `e_i`; the squares are summed in
/// row order. `acc` is scratch.
fn inverse_diagonal(l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
    acc.clear();
    acc.resize(n, 0.0);
    diag.clear();
    diag.resize(n, 0.0);
    for (i, d) in diag.iter_mut().enumerate() {
        acc[i..].iter_mut().for_each(|v| *v = 0.0);
        acc[i] = 1.0;
        let mut sum = 0f64;
        let mut j = i;
        while j + 4 <= n {
            let (u0, rest) = l[j * n..].split_at(n);
            let (u1, rest) = rest.split_at(n);
            let (u2, rest) = rest.split_at(n);
            let u3 = &rest[..n];
            let z0 = acc[j] / u0[j];
            sum += z0 * z0;
            let z1 = (acc[j + 1] - u0[j + 1] * z0) / u1[j + 1];
            sum += z1 * z1;
            let z2 = ((acc[j + 2] - u0[j + 2] * z0) - u1[j + 2] * z1) / u2[j + 2];
            sum += z2 * z2;
            let z3 =
                (((acc[j + 3] - u0[j + 3] * z0) - u1[j + 3] * z1) - u2[j + 3] * z2) / u3[j + 3];
            sum += z3 * z3;
            let a = &mut acc[j + 4..];
            let m = a.len();
            let u0 = &u0[j + 4..][..m];
            let u1 = &u1[j + 4..][..m];
            let u2 = &u2[j + 4..][..m];
            let u3 = &u3[j + 4..][..m];
            for t in 0..m {
                a[t] = (((a[t] - u0[t] * z0) - u1[t] * z1) - u2[t] * z2) - u3[t] * z3;
            }
            j += 4;
        }
        while j < n {
            let z = acc[j] / l[j * n + j];
            sum += z * z;
            let upper = &l[j * n + j + 1..(j + 1) * n];
            for (a, &u) in acc[j + 1..].iter_mut().zip(upper) {
                *a -= u * z;
            }
            j += 1;
        }
        *d = sum;
    }
}

/// `cholesky` at `level` (lowered to what the CPU has). The upper triangle
/// and the diagonal are the same bits at every level; the strict lower
/// triangle is `L` only at `Scalar` and scratch otherwise.
fn cholesky_at(level: Level, a: &mut [f64], n: usize) -> bool {
    match level.min(detected()) {
        #[cfg(target_arch = "x86_64")]
        // SAFETY: `detected` found AVX-512F on this CPU.
        Level::Avx512 => unsafe { simd::avx512::cholesky(a, n) },
        #[cfg(target_arch = "x86_64")]
        // SAFETY: `detected` found AVX2 on this CPU.
        Level::Avx2 => unsafe { simd::avx2::cholesky(a, n) },
        _ => cholesky(a, n),
    }
}

/// `inverse_diagonal` at `level` (lowered to what the CPU has): the same
/// bits at every level.
fn inverse_diagonal_at(level: Level, l: &[f64], n: usize, acc: &mut Vec<f64>, diag: &mut Vec<f64>) {
    match level.min(detected()) {
        #[cfg(target_arch = "x86_64")]
        // SAFETY: `detected` found AVX-512F on this CPU.
        Level::Avx512 => unsafe { simd::avx512::inverse_diagonal(l, n, acc, diag) },
        #[cfg(target_arch = "x86_64")]
        // SAFETY: `detected` found AVX2 on this CPU.
        Level::Avx2 => unsafe { simd::avx2::inverse_diagonal(l, n, acc, diag) },
        _ => inverse_diagonal(l, n, acc, diag),
    }
}

/// The bytes of gathered cells and masks a tile may hold, and the most
/// channels it may have (issue #518: on #485's bench wider tiles and
/// larger buffers were slower with many dumps to an interval).
const TILE_BYTES: usize = 4 << 20;
const TILE_CHANNELS: usize = 4;

/// The channels to a tile for an interval of `nr` rows; 1 leaves the cells
/// where they are.
fn tile_width(nr: usize) -> usize {
    let per_channel = nr.max(1) * (std::mem::size_of::<Cell>() + 1);
    (TILE_BYTES / per_channel).clamp(1, TILE_CHANNELS)
}

/// One worker thread's buffers, kept between channels (the normal matrix
/// of 64 antennas is 516 KB, above the size at which an allocator maps
/// and unmaps fresh pages per allocation).
#[derive(Default)]
struct Scratch {
    /// Per row of the interval: bit 0 the XY cell is usable, bit 1 the YX.
    mask: Vec<u8>,
    nm: Vec<f64>,
    rhs: Vec<f64>,
    x: Vec<f64>,
    acc: Vec<f64>,
    diag: Vec<f64>,
}

/// The cross-hand cells of one row and channel, copied out of the row
/// order of the inputs (issue #518): the model's four correlations, the
/// data's XY and YX, their weights.
#[derive(Clone, Copy, Default)]
#[repr(C)]
struct Cell {
    model: [f32; 8],
    data: [f32; 4],
    weight: [f32; 2],
}

/// A tile of consecutive channels of one interval, gathered: per channel
/// of the tile, the rows' masks and cells.
#[derive(Default)]
struct Tile {
    mask: Vec<u8>,
    cells: Vec<Cell>,
}

/// Copy the cross-hand cells of the channels `c0..c1` of `rows` into `tile`,
/// one pass over the rows: a row's channels are adjacent in the inputs,
/// where one channel's cells are a whole row of channels apart. The
/// accumulation then reads a channel's cells in row order from the tile;
/// the numbers and their order are the ones it reads in place.
fn gather(p: &Problem, rows: &[usize], c0: usize, c1: usize, tile: &mut Tile) {
    let (nr, width, nchan) = (rows.len(), c1 - c0, p.nchan);
    tile.mask.clear();
    tile.mask.resize(width * nr, 0);
    tile.cells.clear();
    tile.cells.resize(width * nr, Cell::default());
    for (i, &r) in rows.iter().enumerate() {
        if let Some(&ahead) = rows.get(i + GATHER_AHEAD) {
            let cell = ahead * nchan + c0;
            for k in (0..width).step_by(2) {
                prefetch(p.data.as_ptr().wrapping_add(8 * (cell + k)));
                prefetch(p.model.as_ptr().wrapping_add(8 * (cell + k)));
            }
            for k in (0..width).step_by(4) {
                prefetch(p.weight.as_ptr().wrapping_add(4 * (cell + k)));
            }
            prefetch(p.flag.as_ptr().wrapping_add(4 * cell));
        }
        for k in 0..width {
            let cell = r * nchan + c0 + k;
            let usable = |h: usize| p.flag[4 * cell + h] == 0 && p.weight[4 * cell + h] > 0.0;
            tile.mask[k * nr + i] = u8::from(usable(1)) | u8::from(usable(2)) << 1;
            let (m, d) = (
                &p.model[8 * cell..8 * cell + 8],
                &p.data[8 * cell + 2..8 * cell + 6],
            );
            tile.cells[k * nr + i] = Cell {
                model: [m[0], m[1], m[2], m[3], m[4], m[5], m[6], m[7]],
                data: [d[0], d[1], d[2], d[3]],
                weight: [p.weight[4 * cell + 1], p.weight[4 * cell + 2]],
            };
        }
    }
}

struct ChanOut {
    d: Vec<[f64; 4]>,
    ok: Vec<bool>,
    var: Vec<[f64; 4]>,
    chi2: f64,
    neq: u64,
    npar: u64,
    gauge: i64,
}

fn solve_channel(
    p: &Problem,
    s: &Settings,
    rows: &[usize],
    chan: usize,
    sc: &mut Scratch,
    level: Level,
    gathered: Option<(&[u8], &[Cell])>,
) -> ChanOut {
    let na = p.nant;
    let nchan = p.nchan;
    // Usable cross-hand cells per row (XY, YX), read once.
    sc.mask.clear();
    if gathered.is_none() {
        sc.mask.extend(rows.iter().enumerate().map(|(i, &r)| {
            if let Some(&ahead) = rows.get(i + PREFETCH_AHEAD) {
                let cell = ahead * nchan + chan;
                prefetch(p.flag.as_ptr().wrapping_add(4 * cell + 1));
                prefetch(p.weight.as_ptr().wrapping_add(4 * cell + 1));
            }
            let cell = r * nchan + chan;
            let usable = |k: usize| p.flag[4 * cell + k] == 0 && p.weight[4 * cell + k] > 0.0;
            u8::from(usable(1)) | u8::from(usable(2)) << 1
        }));
    }
    let mask = gathered.map_or(&sc.mask[..], |g| g.0);
    let cells = gathered.map(|g| g.1);
    // minblperant, iterated.
    let mut used = vec![true; na];
    loop {
        let mut count = vec![0usize; na];
        for (&r, &m) in rows.iter().zip(mask) {
            let (a, b) = (p.antenna1[r] as usize, p.antenna2[r] as usize);
            if used[a] && used[b] && m != 0 {
                count[a] += 1;
                count[b] += 1;
            }
        }
        let mut changed = false;
        for a in 0..na {
            if used[a] && count[a] < s.minblperant.max(1) {
                used[a] = false;
                changed = true;
            }
        }
        if !changed {
            break;
        }
    }
    let gauge: i64 = if s.gauge {
        s.refants
            .iter()
            .copied()
            .find(|&r| r < na && used[r])
            .map_or(-1, |r| r as i64)
    } else {
        -1
    };
    // Free parameters: those of used antennas, minus the gauge antenna's d_x.
    let mut index = vec![usize::MAX; 4 * na];
    let mut n = 0;
    for a in 0..na {
        if !used[a] {
            continue;
        }
        for k in 0..4 {
            if gauge == a as i64 && k < 2 {
                continue;
            }
            index[4 * a + k] = n;
            n += 1;
        }
    }
    let mut out = ChanOut {
        d: vec![[0.0; 4]; na],
        ok: vec![false; na],
        var: vec![[0.0; 4]; na],
        chi2: 0.0,
        neq: 0,
        npar: n as u64,
        gauge,
    };
    if n == 0 || (s.gauge && gauge < 0) {
        return out;
    }
    // The normal matrix's lower triangle only: `cholesky` reads no other
    // entry, and an entry `(i, j)` of it receives the addends it always
    // did, `(w c_i) c_j` with `i` the row, in the same order.
    sc.nm.resize(n * n, 0.0);
    let nm = &mut sc.nm[..n * n];
    for i in 0..n {
        nm[i * n..=i * n + i].fill(0.0);
    }
    sc.rhs.clear();
    sc.rhs.resize(n, 0.0);
    let rhs = &mut sc.rhs;
    let mut yy = 0f64;
    for (i, (&r, &usable)) in rows.iter().zip(mask).enumerate() {
        if cells.is_none()
            && let Some(&ahead) = rows.get(i + PREFETCH_AHEAD)
        {
            let cell = ahead * nchan + chan;
            prefetch(p.data.as_ptr().wrapping_add(8 * cell + 2));
            prefetch(p.model.as_ptr().wrapping_add(8 * cell));
            prefetch(p.model.as_ptr().wrapping_add(8 * cell + 7));
            prefetch(p.weight.as_ptr().wrapping_add(4 * cell + 1));
        }
        if usable == 0 {
            continue;
        }
        let (a, b) = (p.antenna1[r] as usize, p.antenna2[r] as usize);
        if !(used[a] && used[b]) {
            continue;
        }
        let cell = r * nchan + chan;
        let (mxx, myy) = match cells {
            Some(cs) => (c(&cs[i].model, 0), c(&cs[i].model, 3)),
            None => (c(p.model, 4 * cell), c(p.model, 4 * cell + 3)),
        };
        for h in 0..2 {
            if usable & (1 << h) == 0 {
                continue;
            }
            let k = 1 + h;
            let (v, m, w) = match cells {
                Some(cs) => (c(&cs[i].data, h), c(&cs[i].model, k), cs[i].weight[h]),
                None => (
                    c(p.data, 4 * cell + k),
                    c(p.model, 4 * cell + k),
                    p.weight[4 * cell + k],
                ),
            };
            let y = (v.0 - m.0, v.1 - m.1);
            let w = f64::from(w);
            // Both equations in one visit of each entry: it receives the
            // real equation's addend, then the imaginary one's, as when
            // the equations were accumulated one after the other.
            let (params, re, im) = equations(h, a, b, mxx, myy);
            out.neq += 2;
            yy += w * y.0 * y.0;
            yy += w * y.1 * y.1;
            let free = params.map(|i| index[i]);
            for (t, &ii) in free.iter().enumerate() {
                // A fixed parameter's index is usize::MAX.
                if ii == usize::MAX {
                    continue;
                }
                let (w_re, w_im) = (w * re[t], w * im[t]);
                rhs[ii] = (rhs[ii] + w_re * y.0) + w_im * y.1;
                let row = &mut nm[ii * n..=ii * n + ii];
                for (u, &jj) in free.iter().enumerate() {
                    if jj <= ii {
                        row[jj] = (row[jj] + w_re * re[u]) + w_im * im[u];
                    }
                }
            }
        }
    }
    if !cholesky_at(level, nm, n) {
        return out;
    }
    sc.x.clear();
    sc.x.extend_from_slice(rhs);
    let x = &mut sc.x;
    cholesky_solve(nm, n, x);
    // chi2 = y'Wy - x'b at the least-squares solution.
    let xb: f64 = x.iter().zip(rhs.iter()).map(|(a, b)| a * b).sum();
    out.chi2 = (yy - xb).max(0.0);
    // Diagonal of N^-1.
    inverse_diagonal_at(level, nm, n, &mut sc.acc, &mut sc.diag);
    let diag = &sc.diag;
    for a in 0..na {
        if !used[a] {
            continue;
        }
        out.ok[a] = true;
        for k in 0..4 {
            let i = index[4 * a + k];
            if i != usize::MAX {
                out.d[a][k] = x[i];
                out.var[a][k] = diag[i];
            }
        }
    }
    out
}

/// Solve Df per interval and channel.
pub fn solve(p: &Problem, s: &Settings) -> Result<Solution, String> {
    solve_at(p, s, detected())
}

/// `solve` with the factorisation and the diagonal of the inverse at
/// `level`.
fn solve_at(p: &Problem, s: &Settings, level: Level) -> Result<Solution, String> {
    solve_with(p, s, level, None)
}

/// `solve_at` with `tile` channels gathered at a time (1: none; `None`:
/// `tile_width` of each interval). The result is the same bits for every
/// width.
fn solve_with(
    p: &Problem,
    s: &Settings,
    level: Level,
    tile: Option<usize>,
) -> Result<Solution, String> {
    check(p)?;
    let (nt, nc, na) = (p.ntime, p.nchan, p.nant);
    let mut rows = vec![Vec::new(); nt];
    for r in 0..p.nrow {
        if p.flag_row[r] == 0 && p.antenna1[r] != p.antenna2[r] {
            rows[p.time_bin[r] as usize].push(r);
        }
    }
    // Channels in tiles, per interval; a tile is one job. With few
    // channels the tiles narrow until every thread has several jobs.
    let fair = (nt * nc / (4 * rayon::current_num_threads().max(1))).max(1);
    let jobs: Vec<(usize, usize, usize, bool)> = (0..nt)
        .flat_map(|t| {
            let width = tile
                .unwrap_or_else(|| tile_width(rows[t].len()).min(fair))
                .max(1);
            (0..nc)
                .step_by(width)
                .map(move |c| (t, c, (c + width).min(nc), width > 1))
        })
        .collect();
    let outs: Vec<ChanOut> = jobs
        .par_iter()
        .map_init(
            || (Scratch::default(), Tile::default()),
            |(sc, tile), &(t, c0, c1, gathered)| {
                let rows = &rows[t];
                if !gathered {
                    return vec![solve_channel(p, s, rows, c0, sc, level, None)];
                }
                gather(p, rows, c0, c1, tile);
                let nr = rows.len();
                (c0..c1)
                    .map(|c| {
                        let k = c - c0;
                        let g = (
                            &tile.mask[k * nr..(k + 1) * nr],
                            &tile.cells[k * nr..(k + 1) * nr],
                        );
                        solve_channel(p, s, rows, c, sc, level, Some(g))
                    })
                    .collect()
            },
        )
        .flatten_iter()
        .collect();
    let mut sol = Solution {
        d: vec![0.0; nt * nc * na * 4],
        flag: vec![true; nt * nc * na * 2],
        var_re: vec![0.0; nt * nc * na * 2],
        var_im: vec![0.0; nt * nc * na * 2],
        chi2: vec![0.0; nt * nc],
        neq: vec![0; nt * nc],
        npar: vec![0; nt * nc],
        gauge_antenna: vec![-1; nt * nc],
    };
    for (j, o) in outs.iter().enumerate() {
        sol.chi2[j] = o.chi2;
        sol.neq[j] = o.neq;
        sol.npar[j] = o.npar;
        sol.gauge_antenna[j] = o.gauge;
        for a in 0..na {
            let base = j * na + a;
            for h in 0..2 {
                sol.d[4 * base + 2 * h] = o.d[a][2 * h];
                sol.d[4 * base + 2 * h + 1] = o.d[a][2 * h + 1];
                sol.flag[2 * base + h] = !o.ok[a];
                sol.var_re[2 * base + h] = o.var[a][2 * h];
                sol.var_im[2 * base + h] = o.var[a][2 * h + 1];
            }
        }
    }
    Ok(sol)
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Lcg(u64);
    impl Lcg {
        fn next(&mut self) -> f64 {
            self.0 = self
                .0
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            ((self.0 >> 11) as f64) / ((1u64 << 53) as f64) - 0.5
        }
    }

    struct Sim {
        data: Vec<f32>,
        model: Vec<f32>,
        weight: Vec<f32>,
        flag: Vec<u8>,
        flag_row: Vec<u8>,
        a1: Vec<u32>,
        a2: Vec<u32>,
        tb: Vec<u32>,
        d: Vec<[(f64, f64); 2]>,
    }

    fn cmul(a: (f64, f64), b: (f64, f64)) -> (f64, f64) {
        (a.0 * b.0 - a.1 * b.1, a.0 * b.1 + a.1 * b.0)
    }
    fn conj(a: (f64, f64)) -> (f64, f64) {
        (a.0, -a.1)
    }

    /// `nant` antennas, `nchan` channels, `ntime` integrations; model I = 2
    /// and Stokes Q = q cos(0.7 r) per row r (0: unpolarised; a rotating
    /// Q breaks the gauge), U = 0.3 in the cross hands.
    fn sim(nant: usize, nchan: usize, ntime: usize, q: f64, seed: u64) -> Sim {
        let mut rng = Lcg(seed);
        let d: Vec<[(f64, f64); 2]> = (0..nant)
            .map(|_| {
                [
                    (0.04 * rng.next(), 0.04 * rng.next()),
                    (0.04 * rng.next(), 0.04 * rng.next()),
                ]
            })
            .collect();
        let (mut a1, mut a2) = (Vec::new(), Vec::new());
        for _ in 0..ntime {
            for p in 0..nant {
                for qq in p + 1..nant {
                    a1.push(p as u32);
                    a2.push(qq as u32);
                }
            }
        }
        let nrow = a1.len();
        let (mut data, mut model) = (Vec::new(), Vec::new());
        for r in 0..nrow {
            let (p, qa) = (a1[r] as usize, a2[r] as usize);
            for _ in 0..nchan {
                let qr = q * (0.7 * r as f64).cos();
                let m = [(2.0 + qr, 0.0), (0.3, 0.0), (0.3, 0.0), (2.0 - qr, 0.0)];
                let mut v = m;
                let xy = cmul(d[p][0], m[3]);
                let xy2 = cmul(conj(d[qa][1]), m[0]);
                v[1] = (m[1].0 + xy.0 + xy2.0, m[1].1 + xy.1 + xy2.1);
                let yx = cmul(d[p][1], m[0]);
                let yx2 = cmul(conj(d[qa][0]), m[3]);
                v[2] = (m[2].0 + yx.0 + yx2.0, m[2].1 + yx.1 + yx2.1);
                for k in 0..4 {
                    data.extend([v[k].0 as f32, v[k].1 as f32]);
                    model.extend([m[k].0 as f32, m[k].1 as f32]);
                }
            }
        }
        Sim {
            weight: vec![1.0; 4 * nrow * nchan],
            flag: vec![0; 4 * nrow * nchan],
            flag_row: vec![0; nrow],
            tb: vec![0; nrow],
            data,
            model,
            a1,
            a2,
            d,
        }
    }

    fn problem(s: &Sim, nant: usize, nchan: usize) -> Problem<'_> {
        Problem {
            nrow: s.a1.len(),
            nchan,
            ntime: 1,
            nant,
            data: &s.data,
            model: &s.model,
            weight: &s.weight,
            flag: &s.flag,
            flag_row: &s.flag_row,
            antenna1: &s.a1,
            antenna2: &s.a2,
            time_bin: &s.tb,
        }
    }

    #[test]
    fn unpolarised_recovers_casa_referenced_leakages() {
        let (na, nc) = (7, 3);
        let s = sim(na, nc, 2, 0.0, 11);
        let sol = solve(
            &problem(&s, na, nc),
            &Settings {
                minblperant: 4,
                gauge: true,
                refants: &[2],
            },
        )
        .unwrap();
        let r = 2;
        for c in 0..nc {
            assert_eq!(sol.gauge_antenna[c], 2);
            for a in 0..na {
                let base = c * na + a;
                // CASA's referenced truth: d_x - d_x,r and d_y + conj(d_x,r).
                let want_x = (s.d[a][0].0 - s.d[r][0].0, s.d[a][0].1 - s.d[r][0].1);
                let want_y = (s.d[a][1].0 + s.d[r][0].0, s.d[a][1].1 - s.d[r][0].1);
                let got_x = (sol.d[4 * base], sol.d[4 * base + 1]);
                let got_y = (sol.d[4 * base + 2], sol.d[4 * base + 3]);
                for (g, w) in [(got_x, want_x), (got_y, want_y)] {
                    assert!(
                        (g.0 - w.0).abs() < 1e-6 && (g.1 - w.1).abs() < 1e-6,
                        "{a} {g:?} {w:?}"
                    );
                }
                assert!(!sol.flag[2 * base]);
            }
        }
    }

    #[test]
    fn polarised_recovers_the_raw_leakages_without_a_gauge() {
        let (na, nc) = (6, 2);
        let s = sim(na, nc, 1, 0.4, 3);
        let sol = solve(
            &problem(&s, na, nc),
            &Settings {
                minblperant: 4,
                gauge: false,
                refants: &[0],
            },
        )
        .unwrap();
        for a in 0..na {
            for h in 0..2 {
                let got = (sol.d[4 * a + 2 * h], sol.d[4 * a + 2 * h + 1]);
                let want = s.d[a][h];
                assert!((got.0 - want.0).abs() < 1e-5 && (got.1 - want.1).abs() < 1e-5);
            }
        }
    }

    #[test]
    fn minblperant_flags_an_antenna_with_too_few_baselines() {
        let (na, nc) = (6, 1);
        let mut s = sim(na, nc, 1, 0.0, 5);
        // Antenna 5 keeps only its baselines to 0, 1, 2 (three).
        for r in 0..s.a1.len() {
            let (p, q) = (s.a1[r], s.a2[r]);
            if (p == 5 || q == 5) && ![0, 1, 2].contains(&(if p == 5 { q } else { p })) {
                s.flag_row[r] = 1;
            }
        }
        let sol = solve(
            &problem(&s, na, nc),
            &Settings {
                minblperant: 4,
                gauge: true,
                refants: &[0],
            },
        )
        .unwrap();
        assert!(sol.flag[2 * 5] && sol.flag[2 * 5 + 1]);
        assert!(!sol.flag[0]);
    }

    /// Per element `|new - old| <= tol * |old|`, exact zeros kept
    /// (`research/results/df-solve-485`, frozen before measuring).
    fn within(new: &[f64], old: &[f64], tol: f64) -> f64 {
        assert_eq!(new.len(), old.len());
        let mut worst = 0f64;
        for (&a, &b) in new.iter().zip(old) {
            if b == 0.0 {
                assert_eq!(a, 0.0);
                continue;
            }
            let r = (a - b).abs() / b.abs();
            assert!(r <= tol, "{a} {b} {r}");
            worst = worst.max(r);
        }
        worst
    }

    #[test]
    fn df_solve_keeps_solutions_and_errors_on_64_antennas() {
        // 64 antennas, gauge fixed: n = 254 free parameters per channel.
        let (na, nc) = (64, 3);
        let mut s = sim(na, nc, 1, 0.0, 485);
        let mut rng = Lcg(7);
        for (w, f) in s.weight.iter_mut().zip(&mut s.flag) {
            *w = (1.0 + rng.next()) as f32;
            if rng.next() > 0.45 {
                *f = 1;
            }
        }
        let st = Settings {
            minblperant: 4,
            gauge: true,
            refants: &[0],
        };
        let new = solve(&problem(&s, na, nc), &st).unwrap();
        let old = reference::solve_with(
            &problem(&s, na, nc),
            &st,
            reference::inverse_diagonal_full_solves,
        )
        .unwrap();
        assert!(new.npar.iter().all(|&n| n == 254));
        assert_eq!(new.d, old.d);
        assert_eq!(new.flag, old.flag);
        assert_eq!(new.chi2, old.chi2);
        assert_eq!(new.neq, old.neq);
        assert_eq!(new.npar, old.npar);
        assert_eq!(new.gauge_antenna, old.gauge_antenna);
        let wr = within(&new.var_re, &old.var_re, 1e-12);
        let wi = within(&new.var_im, &old.var_im, 1e-12);
        eprintln!("Df 64 antennas: worst relative var difference {wr:e} {wi:e}");
    }

    #[test]
    fn threads_are_bit_identical() {
        let (na, nc) = (8, 4);
        let s = sim(na, nc, 2, 0.0, 9);
        let st = Settings {
            minblperant: 4,
            gauge: true,
            refants: &[0],
        };
        let one = rayon::ThreadPoolBuilder::new()
            .num_threads(1)
            .build()
            .unwrap();
        let a = one.install(|| solve(&problem(&s, na, nc), &st).unwrap());
        let b = solve(&problem(&s, na, nc), &st).unwrap();
        assert_eq!(a.d, b.d);
        assert_eq!(a.var_re, b.var_re);
    }

    /// SPD `B B^T + n I` with `B` from the module's LCG, full and symmetric.
    fn spd(n: usize, rng: &mut Lcg) -> Vec<f64> {
        let b: Vec<f64> = (0..n * n).map(|_| rng.next()).collect();
        let mut a = vec![0f64; n * n];
        for i in 0..n {
            for j in 0..n {
                let mut s = 0.0;
                for k in 0..n {
                    s += b[i * n + k] * b[j * n + k];
                }
                a[i * n + j] = s + if i == j { n as f64 } else { 0.0 };
            }
        }
        a
    }

    fn bits(v: &[f64]) -> Vec<u64> {
        v.iter().map(|x| x.to_bits()).collect()
    }

    #[test]
    fn inverse_diagonal_is_the_full_solves_one_on_random_spd_matrices() {
        let mut rng = Lcg(485);
        for n in [8usize, 64, 254] {
            let mut a = spd(n, &mut rng);
            assert!(cholesky(&mut a, n));
            let (mut acc, mut new) = (Vec::new(), Vec::new());
            inverse_diagonal(&a, n, &mut acc, &mut new);
            let old = reference::inverse_diagonal_full_solves(&a, n);
            let worst = within(&new, &old, 1e-12);
            eprintln!("n = {n}: worst relative difference {worst:e}");
            // And against the explicit inverse's diagonal, column by column.
            for i in 0..n {
                let mut e = vec![0f64; n];
                e[i] = 1.0;
                reference::cholesky_solve(&a, n, &mut e);
                assert!((new[i] - e[i]).abs() <= 1e-12 * e[i].abs());
            }
        }
    }

    /// Issue #509: the axpy-form factorisation and substitutions against
    /// the dot-product forms they replace, bit for bit, on matrices of the
    /// sizes in use (254: 64 antennas with the gauge fixed).
    #[test]
    fn cholesky_and_substitutions_keep_every_bit() {
        let mut rng = Lcg(509);
        for n in (1usize..=13).chain([64, 254]) {
            let a = spd(n, &mut rng);
            let mut old = a.clone();
            assert!(reference::cholesky(&mut old, n));
            // The new form must not read the upper triangle: poison it.
            let mut new = a.clone();
            for i in 0..n {
                for j in i + 1..n {
                    new[i * n + j] = f64::NAN;
                }
            }
            assert!(cholesky(&mut new, n));
            for i in 0..n {
                for j in 0..=i {
                    assert_eq!(new[i * n + j].to_bits(), old[i * n + j].to_bits());
                    // The upper triangle is L^T.
                    assert_eq!(new[j * n + i].to_bits(), old[i * n + j].to_bits());
                }
            }
            let b: Vec<f64> = (0..n).map(|_| rng.next()).collect();
            let (mut x_old, mut x_new) = (b.clone(), b);
            reference::cholesky_solve(&old, n, &mut x_old);
            cholesky_solve(&new, n, &mut x_new);
            assert_eq!(bits(&x_new), bits(&x_old), "solve, n = {n}");
            let (mut acc, mut diag) = (vec![7.0; 3], vec![7.0; 300]);
            inverse_diagonal(&new, n, &mut acc, &mut diag);
            let diag_old = reference::inverse_diagonal(&old, n);
            assert_eq!(bits(&diag), bits(&diag_old), "diagonal, n = {n}");
        }
    }

    #[test]
    fn cholesky_fails_where_the_dot_product_form_fails() {
        let mut rng = Lcg(5090);
        let n = 64;
        let a = spd(n, &mut rng);
        let run = |a: &[f64]| {
            let (mut old, mut new) = (a.to_vec(), a.to_vec());
            (reference::cholesky(&mut old, n), cholesky(&mut new, n))
        };
        assert_eq!(run(&a), (true, true));
        // A negative, a zero, a NaN and an infinite pivot; an off-diagonal
        // entry that makes a later pivot negative; one that is NaN.
        for (i, j, v) in [
            (0, 0, -1.0),
            (17, 17, -1.0),
            (63, 63, 0.0),
            (30, 30, f64::NAN),
            (31, 31, f64::INFINITY),
            (40, 3, 1e3),
            (40, 3, f64::NAN),
        ] {
            let mut bad = a.clone();
            bad[i * n + j] = v;
            bad[j * n + i] = v;
            assert_eq!(run(&bad), (false, false), "{i} {j} {v}");
        }
    }

    /// The levels this CPU can run.
    fn levels() -> Vec<Level> {
        [Level::Scalar, Level::Avx2, Level::Avx512]
            .into_iter()
            .filter(|&l| l <= detected())
            .collect()
    }

    /// Issue #518: every level this CPU has against the dot-product
    /// forms, bit for bit: `L^T` in the upper triangle (the input's upper
    /// triangle poisoned), the solve from it and the diagonal of the
    /// inverse, at every size up to 41 (all remainders of the blocks of
    /// 8, 4, 2 and 1 columns and of the vectors of 4 and 8 rows) and
    /// at the sizes in use; and the same verdict on matrices that are not
    /// positive definite, with the bad pivot in a first, a middle and a
    /// last block.
    #[test]
    fn vector_levels_keep_every_bit() {
        eprintln!("levels on this CPU: {:?}", levels());
        let mut rng = Lcg(518);
        for n in (1usize..=41).chain([61, 64, 127, 254]) {
            let a = spd(n, &mut rng);
            let mut old = a.clone();
            assert!(reference::cholesky(&mut old, n));
            let diag_old = reference::inverse_diagonal(&old, n);
            let b: Vec<f64> = (0..n).map(|_| rng.next()).collect();
            let mut x_old = b.clone();
            reference::cholesky_solve(&old, n, &mut x_old);
            for level in levels() {
                let mut new = a.clone();
                for i in 0..n {
                    for j in i + 1..n {
                        new[i * n + j] = f64::NAN;
                    }
                }
                assert!(cholesky_at(level, &mut new, n));
                for i in 0..n {
                    for j in 0..=i {
                        assert_eq!(
                            new[j * n + i].to_bits(),
                            old[i * n + j].to_bits(),
                            "{level:?}, n = {n}, entry {i} {j}"
                        );
                    }
                }
                let mut x = b.clone();
                cholesky_solve(&new, n, &mut x);
                assert_eq!(bits(&x), bits(&x_old), "solve, {level:?}, n = {n}");
                let (mut acc, mut diag) = (vec![7.0; 3], vec![7.0; 300]);
                inverse_diagonal_at(level, &new, n, &mut acc, &mut diag);
                assert_eq!(bits(&diag), bits(&diag_old), "diagonal, {level:?}, n = {n}");
            }
        }
        for n in [64usize, 254] {
            let a = spd(n, &mut rng);
            for (i, j, v) in [
                (0, 0, -1.0),
                (17, 17, -1.0),
                (n - 1, n - 1, 0.0),
                (30, 30, f64::NAN),
                (31, 31, f64::INFINITY),
                (40, 3, 1e3),
                (40, 3, f64::NAN),
                (n - 2, 5, f64::INFINITY),
                (n - 1, n - 3, 1e3),
                (n / 2, n / 2 - 1, -1e3),
            ] {
                let mut bad = a.clone();
                bad[i * n + j] = v;
                bad[j * n + i] = v;
                let mut old = bad.clone();
                assert!(!reference::cholesky(&mut old, n), "{n} {i} {j} {v}");
                for level in levels() {
                    let mut new = bad.clone();
                    assert!(
                        !cholesky_at(level, &mut new, n),
                        "{level:?} {n} {i} {j} {v}"
                    );
                }
            }
        }
    }

    fn assert_same(new: &Solution, old: &Solution, what: &str) {
        assert_eq!(bits(&new.d), bits(&old.d), "d: {what}");
        assert_eq!(new.flag, old.flag, "flag: {what}");
        assert_eq!(bits(&new.var_re), bits(&old.var_re), "var_re: {what}");
        assert_eq!(bits(&new.var_im), bits(&old.var_im), "var_im: {what}");
        assert_eq!(bits(&new.chi2), bits(&old.chi2), "chi2: {what}");
        assert_eq!(new.neq, old.neq, "neq: {what}");
        assert_eq!(new.npar, old.npar, "npar: {what}");
        assert_eq!(new.gauge_antenna, old.gauge_antenna, "gauge: {what}");
    }

    /// Issue #509: the whole solve against the pre-#509 one (kept below as
    /// `reference`), every output bit for bit, the variances included:
    /// random weights (some zero or negative), flagged cells and rows,
    /// antennas that `minblperant` eliminates, baselines in either antenna
    /// order, several intervals, the gauge on and off, an unpolarised and
    /// a rotating model, and a matrix that is not positive definite.
    #[test]
    fn solve_keeps_every_bit_of_the_reference_solve() {
        let mut flagged_some = false;
        let mut failed_some = false;
        for (case, &(na, nc, nt, q, gauge, cut)) in [
            (12usize, 5usize, 4usize, 0.0, true, 0.3),
            (12, 5, 4, 0.0, false, 0.3),
            (12, 5, 4, 0.4, false, 0.3),
            (12, 3, 2, 0.4, true, 0.45),
            (9, 37, 3, 0.0, true, 0.1),
            (64, 2, 2, 0.0, true, 0.45),
            (64, 2, 1, 0.3, false, 0.48),
        ]
        .iter()
        .enumerate()
        {
            let mut s = sim(na, nc, nt, q, 509 + case as u64);
            let mut rng = Lcg(77 + case as u64);
            for (w, f) in s.weight.iter_mut().zip(&mut s.flag) {
                *w = (1.0 + rng.next()) as f32;
                let u = rng.next();
                if u > cut {
                    *f = 1;
                } else if u < -0.48 {
                    *w = 0.0;
                } else if u < -0.47 {
                    *w = -1.0;
                }
            }
            let nbl = na * (na - 1) / 2;
            let nrow = s.a1.len();
            for r in 0..nrow {
                // Two intervals: the first and the later dumps.
                s.tb[r] = u32::from(r / nbl > 0);
                if rng.next() > 0.47 {
                    s.flag_row[r] = 1;
                }
                if rng.next() > 0.3 {
                    std::mem::swap(&mut s.a1[r], &mut s.a2[r]);
                }
                // Antenna 1 keeps three baselines in the first dump and
                // antenna 2 none in the later ones: minblperant drops them.
                let (a, b) = (s.a1[r].min(s.a2[r]), s.a1[r].max(s.a2[r]));
                if (r < nbl && (a == 1 || b == 1) && a + b > 4) || (r >= nbl && (a == 2 || b == 2))
                {
                    s.flag_row[r] = 1;
                }
            }
            let mut p = problem(&s, na, nc);
            p.ntime = 2;
            let st = Settings {
                minblperant: 4,
                gauge,
                refants: &[2, 1, 0],
            };
            let new = solve(&p, &st).unwrap();
            let old = reference::solve_with(&p, &st, reference::inverse_diagonal).unwrap();
            assert_same(&new, &old, &format!("case {case}"));
            for level in levels() {
                let at = solve_at(&p, &st, level).unwrap();
                assert_same(&at, &old, &format!("case {case}, {level:?}"));
            }
            // Issue #518: the cells read in place (1) and gathered in
            // tiles of 2 to 5 channels and of all of them.
            for tile in [1usize, 2, 3, 4, 5, nc] {
                let at = solve_with(&p, &st, Level::Scalar, Some(tile)).unwrap();
                assert_same(&at, &old, &format!("case {case}, tile {tile}"));
            }
            flagged_some |= new.flag.iter().any(|&f| f) && new.flag.iter().any(|&f| !f);
            failed_some |= new
                .npar
                .iter()
                .zip(new.flag.chunks(2 * na))
                .any(|(&n, f)| n > 0 && f.iter().all(|&f| f));
            if gauge {
                // The first reference antenna is eliminated in the later
                // interval, so the gauge moves to the next.
                assert!(new.gauge_antenna.contains(&2) && new.gauge_antenna.contains(&1));
            }
        }
        assert!(flagged_some);
        // The unpolarised model without a gauge is singular: whichever way
        // the factorisation goes, both paths go the same way (asserted
        // above); here only that a failure is among the cases, if any.
        eprintln!("a factorisation failed in some case: {failed_some}");
    }

    /// Timings of the kernels at n = 254 and of the solve on 64 antennas
    /// (`cargo test --release --lib cal::leakage -- --ignored --nocapture`).
    #[test]
    #[ignore]
    fn timings_of_the_kernels() {
        use std::time::Instant;
        let n = 254;
        let mut rng = Lcg(1);
        let a = spd(n, &mut rng);
        let reps = 200;
        let time = |f: &mut dyn FnMut()| {
            let t = Instant::now();
            for _ in 0..reps {
                f();
            }
            t.elapsed().as_secs_f64() * 1e6 / f64::from(reps)
        };
        let mut w = a.clone();
        let t_old = time(&mut || {
            w.copy_from_slice(&a);
            assert!(reference::cholesky(&mut w, n));
        });
        let l_old = w.clone();
        let t_new = time(&mut || {
            w.copy_from_slice(&a);
            assert!(cholesky(&mut w, n));
        });
        let l_new = w.clone();
        let t_copy = time(&mut || w.copy_from_slice(&a));
        eprintln!("cholesky: {t_old:.0} -> {t_new:.0} us (copy {t_copy:.0})");
        let t_old = time(&mut || {
            std::hint::black_box(reference::inverse_diagonal(&l_old, n));
        });
        let (mut acc, mut diag) = (Vec::new(), Vec::new());
        let t_new = time(&mut || inverse_diagonal(&l_new, n, &mut acc, &mut diag));
        eprintln!("inverse diagonal: {t_old:.0} -> {t_new:.0} us");
        for level in levels() {
            let mut best = (f64::MAX, f64::MAX);
            for _ in 0..5 {
                let t_chol = time(&mut || {
                    w.copy_from_slice(&a);
                    assert!(cholesky_at(level, &mut w, n));
                });
                let t_diag =
                    time(&mut || inverse_diagonal_at(level, &l_new, n, &mut acc, &mut diag));
                best = (best.0.min(t_chol), best.1.min(t_diag));
            }
            eprintln!(
                "{level:?}: cholesky {:.0} us (with the copy), inverse diagonal {:.0} us",
                best.0, best.1
            );
        }
        let b: Vec<f64> = (0..n).map(|_| rng.next()).collect();
        let mut x = b.clone();
        let t_old = time(&mut || {
            x.copy_from_slice(&b);
            reference::cholesky_solve(&l_old, n, &mut x);
        });
        let t_new = time(&mut || {
            x.copy_from_slice(&b);
            cholesky_solve(&l_new, n, &mut x);
        });
        eprintln!("solve: {t_old:.1} -> {t_new:.1} us");
        let one = rayon::ThreadPoolBuilder::new()
            .num_threads(1)
            .build()
            .unwrap();
        for (nt, nc) in [(1usize, 64usize), (4, 16), (16, 4), (16, 64)] {
            let s = sim(64, nc, nt, 0.0, 3);
            let p = problem(&s, 64, nc);
            let st = Settings {
                minblperant: 4,
                gauge: true,
                refants: &[0],
            };
            let best = |f: &(dyn Fn() -> Solution + Sync)| {
                let mut t_best = f64::MAX;
                let mut sol = None;
                for _ in 0..3 {
                    let t = Instant::now();
                    sol = Some(one.install(f));
                    t_best = t_best.min(t.elapsed().as_secs_f64() * 1e3 / nc as f64);
                }
                (sol.unwrap(), t_best)
            };
            let (old, t_old) =
                best(&|| reference::solve_with(&p, &st, reference::inverse_diagonal).unwrap());
            let (new, t_new) = best(&|| solve(&p, &st).unwrap());
            assert_same(&new, &old, "timing");
            for level in levels() {
                let (at, t_at) = best(&|| solve_at(&p, &st, level).unwrap());
                assert_same(&at, &old, "timing");
                eprintln!("  {level:?}: {t_at:.3} ms per channel");
            }
            for tile in [1usize, 2, 4, 8] {
                let (at, t_at) = best(&|| solve_with(&p, &st, detected(), Some(tile)).unwrap());
                assert_same(&at, &old, "timing");
                eprintln!("  tiles of {tile}: {t_at:.3} ms per channel");
            }
            eprintln!(
                "solve, {nt} dumps x {nc} channels, 1 thread: {t_old:.3} -> {t_new:.3} ms per channel"
            );
        }
    }

    /// The solve as it was before issue #509, kept to compare against:
    /// dot-product Cholesky and substitutions, the whole normal matrix
    /// accumulated, the cells' flags and weights read in every pass, fresh
    /// buffers per channel. `inverse_diagonal_full_solves` is the diagonal
    /// before issue #485.
    mod reference {
        use super::super::{ChanOut, Problem, Settings, Solution, c, check};
        use rayon::prelude::*;

        /// The real equation rows of one cross-hand cell: up to four
        /// `(parameter index, coefficient)` pairs and the right-hand side, for the
        /// real and the imaginary part. Parameters of antenna `a`: `4a` Re d_x,
        /// `4a + 1` Im d_x, `4a + 2` Re d_y, `4a + 3` Im d_y.
        type Row = ([(usize, f64); 4], f64);

        fn equations(
            hand: usize,
            p: usize,
            q: usize,
            mxx: (f64, f64),
            myy: (f64, f64),
            y: (f64, f64),
        ) -> [Row; 2] {
            let (b_r, b_i) = mxx;
            let (a_r, a_i) = myy;
            if hand == 0 {
                // XY: d_x,p M_YY + conj(d_y,q) M_XX.
                [
                    (
                        [
                            (4 * p, a_r),
                            (4 * p + 1, -a_i),
                            (4 * q + 2, b_r),
                            (4 * q + 3, b_i),
                        ],
                        y.0,
                    ),
                    (
                        [
                            (4 * p, a_i),
                            (4 * p + 1, a_r),
                            (4 * q + 2, b_i),
                            (4 * q + 3, -b_r),
                        ],
                        y.1,
                    ),
                ]
            } else {
                // YX: d_y,p M_XX + conj(d_x,q) M_YY.
                [
                    (
                        [
                            (4 * p + 2, b_r),
                            (4 * p + 3, -b_i),
                            (4 * q, a_r),
                            (4 * q + 1, a_i),
                        ],
                        y.0,
                    ),
                    (
                        [
                            (4 * p + 2, b_i),
                            (4 * p + 3, b_r),
                            (4 * q, a_i),
                            (4 * q + 1, -a_r),
                        ],
                        y.1,
                    ),
                ]
            }
        }

        /// In-place Cholesky of the `n x n` row-major SPD matrix; false if not
        /// positive definite.
        pub fn cholesky(a: &mut [f64], n: usize) -> bool {
            for j in 0..n {
                let mut d = a[j * n + j];
                for k in 0..j {
                    d -= a[j * n + k] * a[j * n + k];
                }
                if d <= 0.0 || !d.is_finite() {
                    return false;
                }
                let d = d.sqrt();
                a[j * n + j] = d;
                for i in j + 1..n {
                    let mut s = a[i * n + j];
                    for k in 0..j {
                        s -= a[i * n + k] * a[j * n + k];
                    }
                    a[i * n + j] = s / d;
                }
            }
            true
        }

        pub fn cholesky_solve(l: &[f64], n: usize, b: &mut [f64]) {
            for i in 0..n {
                let mut s = b[i];
                for k in 0..i {
                    s -= l[i * n + k] * b[k];
                }
                b[i] = s / l[i * n + i];
            }
            for i in (0..n).rev() {
                let mut s = b[i];
                for k in i + 1..n {
                    s -= l[k * n + i] * b[k];
                }
                b[i] = s / l[i * n + i];
            }
        }

        /// `diag((L L^T)^-1)` from the Cholesky factor `l` (row-major, lower):
        /// entry `i` is `|L^-1 e_i|^2`, and `L^-1 e_i` is zero above row `i`, so
        /// each column needs forward substitution on rows `i..n` only (about
        /// `n^3 / 6` multiply-adds in all, against `n^3` for `n` full
        /// `cholesky_solve`s; issue #485). The substitution runs column by column
        /// (an axpy over a transposed copy of `L`, which vectorises) with the same
        /// operations per entry, in the same order, as `cholesky_solve`'s forward
        /// pass on `e_i`; the squares are summed in row order.
        pub fn inverse_diagonal(l: &[f64], n: usize) -> Vec<f64> {
            let mut lt = vec![0f64; n * n];
            for k in 0..n {
                for j in 0..=k {
                    lt[j * n + k] = l[k * n + j];
                }
            }
            let mut diag = vec![0f64; n];
            let mut acc = vec![0f64; n];
            for (i, d) in diag.iter_mut().enumerate() {
                acc[i..].iter_mut().for_each(|v| *v = 0.0);
                acc[i] = 1.0;
                let mut sum = 0f64;
                for j in i..n {
                    let z = acc[j] / lt[j * n + j];
                    sum += z * z;
                    let col = &lt[j * n + j + 1..(j + 1) * n];
                    for (a, &c) in acc[j + 1..].iter_mut().zip(col) {
                        *a -= c * z;
                    }
                }
                *d = sum;
            }
            diag
        }

        /// The diagonal function `solve_channel` uses.
        pub type DiagFn = fn(&[f64], usize) -> Vec<f64>;

        fn solve_channel(
            p: &Problem,
            s: &Settings,
            rows: &[usize],
            chan: usize,
            inverse_diag: DiagFn,
        ) -> ChanOut {
            let na = p.nant;
            let nchan = p.nchan;
            // Usable cross-hand cells per row (XY, YX).
            let usable = |r: usize, h: usize| -> bool {
                let cell = r * nchan + chan;
                let k = 1 + h;
                p.flag[4 * cell + k] == 0 && p.weight[4 * cell + k] > 0.0
            };
            // minblperant, iterated.
            let mut used = vec![true; na];
            loop {
                let mut count = vec![0usize; na];
                for &r in rows {
                    let (a, b) = (p.antenna1[r] as usize, p.antenna2[r] as usize);
                    if used[a] && used[b] && (usable(r, 0) || usable(r, 1)) {
                        count[a] += 1;
                        count[b] += 1;
                    }
                }
                let mut changed = false;
                for a in 0..na {
                    if used[a] && count[a] < s.minblperant.max(1) {
                        used[a] = false;
                        changed = true;
                    }
                }
                if !changed {
                    break;
                }
            }
            let gauge: i64 = if s.gauge {
                s.refants
                    .iter()
                    .copied()
                    .find(|&r| r < na && used[r])
                    .map_or(-1, |r| r as i64)
            } else {
                -1
            };
            // Free parameters: those of used antennas, minus the gauge antenna's d_x.
            let mut index = vec![usize::MAX; 4 * na];
            let mut n = 0;
            for a in 0..na {
                if !used[a] {
                    continue;
                }
                for k in 0..4 {
                    if gauge == a as i64 && k < 2 {
                        continue;
                    }
                    index[4 * a + k] = n;
                    n += 1;
                }
            }
            let mut out = ChanOut {
                d: vec![[0.0; 4]; na],
                ok: vec![false; na],
                var: vec![[0.0; 4]; na],
                chi2: 0.0,
                neq: 0,
                npar: n as u64,
                gauge,
            };
            if n == 0 || (s.gauge && gauge < 0) {
                return out;
            }
            let mut nm = vec![0f64; n * n];
            let mut rhs = vec![0f64; n];
            let mut yy = 0f64;
            for &r in rows {
                let (a, b) = (p.antenna1[r] as usize, p.antenna2[r] as usize);
                if !(used[a] && used[b]) {
                    continue;
                }
                let cell = r * nchan + chan;
                let mxx = c(p.model, 4 * cell);
                let myy = c(p.model, 4 * cell + 3);
                for h in 0..2 {
                    if !usable(r, h) {
                        continue;
                    }
                    let k = 1 + h;
                    let v = c(p.data, 4 * cell + k);
                    let m = c(p.model, 4 * cell + k);
                    let y = (v.0 - m.0, v.1 - m.1);
                    let w = f64::from(p.weight[4 * cell + k]);
                    for (coef, rhs_v) in equations(h, a, b, mxx, myy, y) {
                        out.neq += 1;
                        yy += w * rhs_v * rhs_v;
                        for &(i, ci) in &coef {
                            let ii = index[i];
                            if ii == usize::MAX {
                                continue;
                            }
                            rhs[ii] += w * ci * rhs_v;
                            for &(j, cj) in &coef {
                                let jj = index[j];
                                if jj != usize::MAX {
                                    nm[ii * n + jj] += w * ci * cj;
                                }
                            }
                        }
                    }
                }
            }
            let rhs0 = rhs.clone();
            if !cholesky(&mut nm, n) {
                return out;
            }
            let mut x = rhs;
            cholesky_solve(&nm, n, &mut x);
            // chi2 = y'Wy - x'b at the least-squares solution.
            let xb: f64 = x.iter().zip(&rhs0).map(|(a, b)| a * b).sum();
            out.chi2 = (yy - xb).max(0.0);
            // Diagonal of N^-1.
            let diag = inverse_diag(&nm, n);
            for a in 0..na {
                if !used[a] {
                    continue;
                }
                out.ok[a] = true;
                for k in 0..4 {
                    let i = index[4 * a + k];
                    if i != usize::MAX {
                        out.d[a][k] = x[i];
                        out.var[a][k] = diag[i];
                    }
                }
            }
            out
        }

        pub fn solve_with(
            p: &Problem,
            s: &Settings,
            inverse_diag: DiagFn,
        ) -> Result<Solution, String> {
            check(p)?;
            let (nt, nc, na) = (p.ntime, p.nchan, p.nant);
            let mut rows = vec![Vec::new(); nt];
            for r in 0..p.nrow {
                if p.flag_row[r] == 0 && p.antenna1[r] != p.antenna2[r] {
                    rows[p.time_bin[r] as usize].push(r);
                }
            }
            let jobs: Vec<(usize, usize)> =
                (0..nt).flat_map(|t| (0..nc).map(move |c| (t, c))).collect();
            let outs: Vec<ChanOut> = jobs
                .par_iter()
                .map(|&(t, c)| solve_channel(p, s, &rows[t], c, inverse_diag))
                .collect();
            let mut sol = Solution {
                d: vec![0.0; nt * nc * na * 4],
                flag: vec![true; nt * nc * na * 2],
                var_re: vec![0.0; nt * nc * na * 2],
                var_im: vec![0.0; nt * nc * na * 2],
                chi2: vec![0.0; nt * nc],
                neq: vec![0; nt * nc],
                npar: vec![0; nt * nc],
                gauge_antenna: vec![-1; nt * nc],
            };
            for (j, o) in outs.iter().enumerate() {
                sol.chi2[j] = o.chi2;
                sol.neq[j] = o.neq;
                sol.npar[j] = o.npar;
                sol.gauge_antenna[j] = o.gauge;
                for a in 0..na {
                    let base = j * na + a;
                    for h in 0..2 {
                        sol.d[4 * base + 2 * h] = o.d[a][2 * h];
                        sol.d[4 * base + 2 * h + 1] = o.d[a][2 * h + 1];
                        sol.flag[2 * base + h] = !o.ok[a];
                        sol.var_re[2 * base + h] = o.var[a][2 * h];
                        sol.var_im[2 * base + h] = o.var[a][2 * h + 1];
                    }
                }
            }
            Ok(sol)
        }

        /// The pre-#485 diagonal: component `i` of `n` full `cholesky_solve`s.
        pub fn inverse_diagonal_full_solves(l: &[f64], n: usize) -> Vec<f64> {
            let mut diag = vec![0f64; n];
            let mut e = vec![0f64; n];
            for (i, d) in diag.iter_mut().enumerate() {
                e.iter_mut().for_each(|v| *v = 0.0);
                e[i] = 1.0;
                cholesky_solve(l, n, &mut e);
                *d = e[i];
            }
            diag
        }
    }
}
