// SPDX-License-Identifier: MIT
//! Smooth+clip 3-D source masks (issue #212, spectral-line step L9;
//! `research/l1-line-gate.md`), a clean-room implementation of the
//! algorithm of Serra et al. (2012, PASA 29, 296) as SoFiA-2's `scfind`
//! and `linker` describe it in their user documentation, for clean masks of
//! line cubes (owner decision D2: MIT, every platform; SoFiA-2 2.7.1 stays
//! the oracle and the catalogue tool).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! The cube is C-ordered `(z, y, x)` float32; NaN is blank. For every
//! spatial kernel (a Gaussian of FWHM in pixels, 0 = none) and, inside it,
//! every spectral kernel (a boxcar of odd width in channels, 0 = none):
//!
//! 1. copy the cube; voxels already in the mask become `±replacement ×
//!    rms0` (their sign kept; `rms0` the noise of the unsmoothed cube), so
//!    bright sources do not spread through the smoothing (skipped when the
//!    replacement is negative and for the unsmoothed kernel);
//! 2. smooth: the Gaussian as `n` passes of a boxcar along x then along y
//!    (radius and `n` from 3 to 6 chosen so that the boxcars' variance is
//!    nearest σ²), the boxcar along z; blanks count as 0 and stay blank,
//!    outside the cube is 0;
//! 3. measure the noise of the smoothed cube (`std`: √(Σx²/n) about 0;
//!    `mad`: 1.4826 × the median of |x|) over the finite voxels of the flux
//!    range (negative, positive or full), sampling every `cadence`-th voxel;
//! 4. add to the mask every finite voxel with |value| > threshold × noise.
//!
//! `link` then joins mask voxels closer than a box of radius `(rx, ry, rz)`
//! into sources and keeps those whose bounding box spans at least
//! `min_xy` pixels in x and in y and `min_z` channels, and, unless
//! `keep_negative`, whose summed flux in the unsmoothed cube is positive.

use rayon::prelude::*;

/// 1.4826: the MAD of a normal distribution's standard deviation.
pub const MAD_TO_STD: f64 = 1.482_602_218_505_602;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Statistic {
    Std,
    Mad,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FluxRange {
    Negative,
    Positive,
    Full,
}

#[derive(Clone, Debug)]
pub struct Settings {
    pub kernels_xy: Vec<f64>,
    pub kernels_z: Vec<usize>,
    pub threshold: f64,
    pub replacement: f64,
    pub statistic: Statistic,
    pub flux_range: FluxRange,
    /// Voxels sampled for the noise (SoFiA-2: 1e6); 0 samples them all.
    pub sample: usize,
    /// Keep the boxcars' running sums in float64 and write float32(sum /
    /// width) (#547, research/line-precision-547.md); false keeps the
    /// float32 running mean, byte for byte.
    pub boxcar_f64: bool,
}

/// What one kernel did: its noise and the voxels it added to the mask.
#[derive(Clone, Debug, PartialEq)]
pub struct KernelRecord {
    pub fwhm_xy: f64,
    pub width_z: usize,
    pub rms: f64,
    pub added: u64,
}

/// The boxcar radius and pass count whose variance is nearest `sigma`²
/// for 3 to 6 passes: radius r and n passes give n r (r + 1) / 3.
pub fn boxcar_for_gaussian(sigma: f64) -> (usize, usize) {
    let mut best = f64::INFINITY;
    let (mut radius, mut passes) = (0usize, 0usize);
    for n in 3..=6usize {
        let r = (3.0 * sigma * sigma / n as f64 + 0.25).sqrt() - 0.5;
        let diff = (r - (r + 0.5).floor()).abs();
        if diff < best {
            best = diff;
            passes = n;
            radius = (r + 0.5).floor() as usize;
        }
    }
    (radius, passes)
}

/// One boxcar of radius `r` over `line` in place (blanks as 0, zeros
/// outside), by the running sum from the end, in float32.
pub fn boxcar_1d(line: &mut [f32], r: usize, work: &mut Vec<f32>) {
    let n = line.len();
    if r == 0 || n == 0 {
        return;
    }
    let width = 2 * r + 1;
    let inv = 1.0f32 / width as f32;
    work.clear();
    work.resize(n + 2 * r, 0.0);
    for (i, v) in line.iter().enumerate() {
        work[r + i] = if v.is_nan() { 0.0 } else { *v };
    }
    let mut acc = 0.0f32;
    for k in 0..width {
        acc += work[n - 1 + k];
    }
    line[n - 1] = acc * inv;
    for i in (0..n - 1).rev() {
        line[i] = line[i + 1] + (work[i] - work[width + i]) * inv;
    }
}

/// `boxcar_1d` with the running sum in float64: each output is
/// float32(sum / width) of the window's float32 inputs (blanks as 0, zeros
/// outside), so it does not drift along the line (#547).
pub fn boxcar_1d_f64(line: &mut [f32], r: usize, work: &mut Vec<f32>) {
    let n = line.len();
    if r == 0 || n == 0 {
        return;
    }
    let width = 2 * r + 1;
    let w = width as f64;
    work.clear();
    work.resize(n + 2 * r, 0.0);
    for (i, v) in line.iter().enumerate() {
        work[r + i] = if v.is_nan() { 0.0 } else { *v };
    }
    let mut acc = 0.0f64;
    for k in 0..width {
        acc += f64::from(work[n - 1 + k]);
    }
    line[n - 1] = (acc / w) as f32;
    for i in (0..n - 1).rev() {
        acc += f64::from(work[i]) - f64::from(work[width + i]);
        line[i] = (acc / w) as f32;
    }
}

/// `boxcar_1d` or, with `f64`, `boxcar_1d_f64`.
fn boxcar(line: &mut [f32], r: usize, work: &mut Vec<f32>, f64: bool) {
    if f64 {
        boxcar_1d_f64(line, r, work);
    } else {
        boxcar_1d(line, r, work);
    }
}

fn fwhm_to_sigma(fwhm: f64) -> f64 {
    fwhm / (8.0 * std::f64::consts::LN_2).sqrt()
}

/// The Gaussian of `fwhm` pixels on every plane of `cube` (z, y, x).
fn smooth_xy(cube: &mut [f32], ny: usize, nx: usize, fwhm: f64, f64acc: bool) {
    let (r, passes) = boxcar_for_gaussian(fwhm_to_sigma(fwhm));
    if r == 0 || ny == 0 || nx == 0 {
        return;
    }
    const COL_TILE: usize = 16;
    cube.par_chunks_mut(nx * ny).for_each_init(
        || (Vec::new(), vec![0.0f32; COL_TILE * ny]),
        |(work, cols_buf), plane| {
            for row in plane.chunks_mut(nx) {
                for _ in 0..passes {
                    boxcar(row, r, work, f64acc);
                }
            }
            for x0 in (0..nx).step_by(COL_TILE) {
                let w = (nx - x0).min(COL_TILE);
                for y in 0..ny {
                    let src = &plane[y * nx + x0..y * nx + x0 + w];
                    for s in 0..w {
                        cols_buf[s * ny + y] = src[s];
                    }
                }
                for s in 0..w {
                    let col = &mut cols_buf[s * ny..(s + 1) * ny];
                    for _ in 0..passes {
                        boxcar(col, r, work, f64acc);
                    }
                }
                for y in 0..ny {
                    let dst = &mut plane[y * nx + x0..y * nx + x0 + w];
                    for s in 0..w {
                        dst[s] = cols_buf[s * ny + y];
                    }
                }
            }
        },
    );
}

/// Floats in one wave of `smooth_z`'s pixel-major buffer (64 MiB).
const SMOOTH_Z_WAVE: usize = 16 << 20;

/// The boxcar of `width` channels (odd) along z, through a pixel-major copy
/// of one wave of pixels at a time (about `SMOOTH_Z_WAVE` floats, at least
/// one spectrum), so the copy is bounded rather than the whole cube. Each
/// spectrum is smoothed alone, so the bytes do not depend on the wave
/// (#547).
fn smooth_z(cube: &mut [f32], nz: usize, npix: usize, width: usize, f64acc: bool) {
    let wave = (SMOOTH_Z_WAVE / nz.max(1)).max(1);
    smooth_z_waves(cube, nz, npix, width, wave, f64acc);
}

fn smooth_z_waves(
    cube: &mut [f32],
    nz: usize,
    npix: usize,
    width: usize,
    wave: usize,
    f64acc: bool,
) {
    let r = width / 2;
    if r == 0 || nz == 0 || npix == 0 {
        return;
    }
    let wave = wave.min(npix);
    let mut spectra = vec![0.0f32; wave * nz];
    for p0 in (0..npix).step_by(wave) {
        let w = wave.min(npix - p0);
        {
            let src: &[f32] = cube;
            spectra[..w * nz]
                .par_chunks_mut(nz)
                .enumerate()
                .for_each_init(Vec::new, |work, (q, spec)| {
                    for z in 0..nz {
                        spec[z] = src[z * npix + p0 + q];
                    }
                    boxcar(spec, r, work, f64acc);
                });
        }
        let spectra = &spectra;
        cube.par_chunks_mut(npix)
            .enumerate()
            .for_each(|(z, plane)| {
                for (q, v) in plane[p0..p0 + w].iter_mut().enumerate() {
                    *v = spectra[q * nz + z];
                }
            });
    }
}

/// Every `cadence`-th voxel for about `sample` voxels (all when `sample`
/// is 0 or the cube is smaller); not a multiple of `nx`, so that the
/// samples do not fall in one column.
pub fn cadence(len: usize, nx: usize, sample: usize) -> usize {
    if sample == 0 {
        return 1;
    }
    let mut c = len / sample;
    if c <= 1 {
        return 1;
    }
    if nx > 1 && c.is_multiple_of(nx) {
        c -= 1;
    }
    c
}

/// The noise of `data` about 0 by `statistic` over `range`, every
/// `step`-th voxel; NaN when no voxel qualifies.
pub fn noise(data: &[f32], step: usize, statistic: Statistic, range: FluxRange) -> f64 {
    let keep = |v: f32| {
        v.is_finite()
            && match range {
                FluxRange::Negative => v < 0.0,
                FluxRange::Positive => v > 0.0,
                FluxRange::Full => true,
            }
    };
    let picked = data
        .iter()
        .step_by(step.max(1))
        .copied()
        .filter(|v| keep(*v));
    match statistic {
        Statistic::Std => {
            let (mut sum, mut n) = (0.0f64, 0u64);
            for v in picked {
                sum += f64::from(v) * f64::from(v);
                n += 1;
            }
            if n == 0 {
                f64::NAN
            } else {
                (sum / n as f64).sqrt()
            }
        }
        Statistic::Mad => {
            let mut a: Vec<f32> = picked.map(f32::abs).collect();
            if a.is_empty() {
                return f64::NAN;
            }
            let n = a.len();
            let mid = n / 2;
            let (_, upper, _) = a.select_nth_unstable_by(mid, f32::total_cmp);
            let upper = f64::from(*upper);
            let median = if n % 2 == 1 {
                upper
            } else {
                let lower = a[..mid].iter().copied().fold(f32::MIN, f32::max);
                0.5 * (f64::from(lower) + upper)
            };
            MAD_TO_STD * median
        }
    }
}

/// Smooth+clip over every kernel pair, OR-ing into `mask` (0 or 1, the
/// cube's shape; may hold a prior mask). Returns one record per kernel.
pub fn smooth_clip(
    cube: &[f32],
    nz: usize,
    ny: usize,
    nx: usize,
    s: &Settings,
    mask: &mut [u8],
) -> Result<Vec<KernelRecord>, String> {
    let len = nz
        .checked_mul(ny)
        .and_then(|v| v.checked_mul(nx))
        .ok_or("the cube's size overflows")?;
    if cube.len() != len || mask.len() != len {
        return Err(format!(
            "cube and mask must hold {len} voxels, not {} and {}",
            cube.len(),
            mask.len()
        ));
    }
    if s.kernels_xy.is_empty() || s.kernels_z.is_empty() {
        return Err("at least one spatial and one spectral kernel".into());
    }
    if s.kernels_xy.iter().any(|k| !k.is_finite() || *k < 0.0) {
        return Err("spatial kernels are FWHM in pixels, 0 or more".into());
    }
    if s.kernels_z.iter().any(|k| *k != 0 && k % 2 == 0) {
        return Err("spectral kernels are odd widths in channels, or 0".into());
    }
    if !(s.threshold.is_finite() && s.threshold > 0.0) {
        return Err("the threshold must be positive".into());
    }
    let step = cadence(len, nx, s.sample);
    let rms0 = noise(cube, step, s.statistic, s.flux_range);
    if !rms0.is_finite() || rms0 <= 0.0 {
        return Err("the cube has no noise to measure (blank or constant)".into());
    }
    let npix = ny * nx;
    let mut out = Vec::new();
    let mut work: Vec<f32> = Vec::new();
    for &fwhm in &s.kernels_xy {
        for &width in &s.kernels_z {
            let smoothed = fwhm > 0.0 || width > 1;
            let data: &[f32] = if smoothed {
                if work.is_empty() {
                    work.resize(len, 0.0);
                }
                if s.replacement >= 0.0 {
                    let value = (s.replacement * rms0) as f32;
                    work.par_iter_mut()
                        .zip(cube.par_iter())
                        .zip(mask.par_iter())
                        .for_each(|((w, &c), &m)| {
                            *w = if m != 0 && c.is_finite() {
                                value.copysign(c)
                            } else {
                                c
                            };
                        });
                } else {
                    work.copy_from_slice(cube);
                }
                if fwhm > 0.0 {
                    smooth_xy(&mut work, ny, nx, fwhm, s.boxcar_f64);
                }
                if width > 1 {
                    smooth_z(&mut work, nz, npix, width, s.boxcar_f64);
                }
                work.par_iter_mut().zip(cube.par_iter()).for_each(|(v, c)| {
                    if c.is_nan() {
                        *v = f32::NAN;
                    }
                });
                &work
            } else {
                cube
            };
            let rms = noise(data, step, s.statistic, s.flux_range);
            let mut added = 0u64;
            if rms.is_finite() && rms > 0.0 {
                let limit = s.threshold * rms;
                added = mask
                    .par_iter_mut()
                    .zip(data.par_iter())
                    .map(|(m, v)| {
                        if *m == 0 && v.is_finite() && f64::from(v.abs()) > limit {
                            *m = 1;
                            1u64
                        } else {
                            0
                        }
                    })
                    .sum();
            }
            out.push(KernelRecord {
                fwhm_xy: fwhm,
                width_z: width,
                rms,
                added,
            });
        }
    }
    Ok(out)
}

fn find(parent: &mut [u32], mut i: u32) -> u32 {
    while parent[i as usize] != i {
        let p = parent[i as usize];
        parent[i as usize] = parent[p as usize];
        i = p;
    }
    i
}

/// Join the voxels of `mask` closer than the box `(rz, ry, rx)` into
/// sources, number them 1, 2, ... in the order of their first voxel and
/// drop (set to 0) those smaller than `min_xy` × `min_xy` × `min_z` in
/// bounding box or, unless `keep_negative`, with a summed flux in `cube`
/// that is not positive. Returns the labels (u32, 0 outside) and the
/// number of sources kept.
#[allow(clippy::too_many_arguments)]
pub fn link(
    cube: &[f32],
    mask: &[u8],
    nz: usize,
    ny: usize,
    nx: usize,
    radius: (usize, usize, usize),
    min_xy: usize,
    min_z: usize,
    keep_negative: bool,
) -> Result<(Vec<u32>, u32), String> {
    let len = nz
        .checked_mul(ny)
        .and_then(|v| v.checked_mul(nx))
        .ok_or("the cube's size overflows")?;
    if cube.len() != len || mask.len() != len {
        return Err("cube and mask must have the same shape".into());
    }
    let (rz, ry, rx) = radius;
    // `index` stores `k + 1` at masked voxels and `0` elsewhere, then is
    // overwritten in place at masked voxels with the final `0` / `1..=next`
    // source labels so only one `len`-element `Vec<u32>` is allocated.
    let mut index = vec![0u32; len];
    let mut voxels: Vec<usize> = Vec::new();
    for (i, m) in mask.iter().enumerate() {
        if *m != 0 {
            if voxels.len() >= u32::MAX as usize - 1 {
                return Err("too many mask voxels".into());
            }
            index[i] = (voxels.len() + 1) as u32;
            voxels.push(i);
        }
    }
    let nv = voxels.len();
    let mut parent: Vec<u32> = (0..nv as u32).collect();
    let npix = ny * nx;
    for (k, &i) in voxels.iter().enumerate() {
        let z = i / npix;
        let y = (i / nx) % ny;
        let x = i % nx;
        // Neighbours earlier in C order are enough: each pair is met once.
        for dz in 0..=rz.min(z) {
            let zz = z - dz;
            let ylo = y.saturating_sub(ry);
            let yhi = if dz == 0 { y } else { (y + ry).min(ny - 1) };
            for yy in ylo..=yhi {
                let xlo = x.saturating_sub(rx);
                let xhi = if dz == 0 && yy == y {
                    if x == 0 {
                        continue;
                    }
                    x - 1
                } else {
                    (x + rx).min(nx - 1)
                };
                let row_base = (zz * ny + yy) * nx;
                for xx in xlo..=xhi {
                    let jp1 = index[row_base + xx];
                    if jp1 != 0 {
                        let a = find(&mut parent, k as u32);
                        let b = find(&mut parent, jp1 - 1);
                        if a != b {
                            let (lo, hi) = if a < b { (a, b) } else { (b, a) };
                            parent[hi as usize] = lo;
                        }
                    }
                }
            }
        }
    }
    // Per root: bounding box and flux.
    #[derive(Clone, Copy)]
    struct Src {
        lo: [usize; 3],
        hi: [usize; 3],
        flux: f64,
    }
    let mut stats = vec![
        Src {
            lo: [usize::MAX; 3],
            hi: [0; 3],
            flux: 0.0,
        };
        nv
    ];
    for (k, &i) in voxels.iter().enumerate() {
        let root = find(&mut parent, k as u32) as usize;
        let p = [i / npix, (i / nx) % ny, i % nx];
        let v = cube[i];
        let e = &mut stats[root];
        if e.lo[0] == usize::MAX {
            e.lo = p;
            e.hi = p;
        } else {
            for (d, &q) in p.iter().enumerate() {
                e.lo[d] = e.lo[d].min(q);
                e.hi[d] = e.hi[d].max(q);
            }
        }
        if v.is_finite() {
            e.flux += f64::from(v);
        }
    }
    let mut label = vec![u32::MAX; nv];
    let mut next = 0u32;
    for k in 0..nv {
        let root = find(&mut parent, k as u32) as usize;
        if label[root] != u32::MAX {
            continue;
        }
        let s = &stats[root];
        let ok = s.hi[0] - s.lo[0] + 1 >= min_z
            && s.hi[1] - s.lo[1] + 1 >= min_xy
            && s.hi[2] - s.lo[2] + 1 >= min_xy
            && (keep_negative || s.flux > 0.0);
        let id = if ok {
            next += 1;
            next
        } else {
            0
        };
        label[root] = id;
    }
    for (k, &i) in voxels.iter().enumerate() {
        let root = find(&mut parent, k as u32) as usize;
        index[i] = label[root];
    }
    Ok((index, next))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn boxcar_variance_is_nearest() {
        for sigma in [1.5, 2.5, 4.0, 10.0] {
            let (r, n) = boxcar_for_gaussian(sigma);
            let var = n as f64 * (r * (r + 1)) as f64 / 3.0;
            assert!((var.sqrt() - sigma).abs() / sigma < 0.25, "{sigma} {r} {n}");
            assert!((3..=6).contains(&n));
        }
    }

    #[test]
    fn boxcar_matches_a_direct_sum() {
        let mut line: Vec<f32> = (0..20).map(|i| ((i * 7) % 5) as f32 - 1.5).collect();
        line[4] = f32::NAN;
        let src = line.clone();
        let mut work = Vec::new();
        boxcar_1d(&mut line, 2, &mut work);
        for (i, got) in line.iter().enumerate() {
            let mut s = 0.0f64;
            for k in -2i64..=2 {
                let j = i as i64 + k;
                if (0..20).contains(&j) && !src[j as usize].is_nan() {
                    s += f64::from(src[j as usize]);
                }
            }
            assert!((f64::from(*got) - s / 5.0).abs() < 1e-5, "{i}");
        }
    }

    /// float32 ulps between `a` and `b` (same sign assumed near 0).
    fn ulps(a: f32, b: f32) -> u32 {
        let key = |v: f32| {
            let i = v.to_bits() as i32;
            if i < 0 { i32::MIN - i } else { i }
        };
        (key(a) as i64 - key(b) as i64).unsigned_abs() as u32
    }

    #[test]
    fn boxcar_f64_is_within_one_ulp_of_the_exact_mean() {
        // research/line-precision-547.md rule B2; the float32 path's error
        // is printed for the note (rule B3).
        let mut state = 0x9e37_79b9_7f4a_7c15u64;
        let mut normal = || {
            let mut u = || {
                state ^= state << 13;
                state ^= state >> 7;
                state ^= state << 17;
                (state >> 11) as f64 / (1u64 << 53) as f64
            };
            let (a, b) = (u().max(1e-300), u());
            (-2.0 * a.ln()).sqrt() * (2.0 * std::f64::consts::PI * b).cos()
        };
        let mut work = Vec::new();
        for n in [64usize, 512, 4096, 32768] {
            for nan in [false, true] {
                let line: Vec<f32> = (0..n)
                    .map(|i| {
                        if nan && i % 101 == 7 {
                            f32::NAN
                        } else {
                            (100.0 + normal()) as f32
                        }
                    })
                    .collect();
                for r in [1usize, 4, 25] {
                    let width = 2 * r + 1;
                    let exact: Vec<f32> = (0..n)
                        .map(|i| {
                            let lo = i.saturating_sub(r);
                            let sum: f64 = line[lo..(i + r + 1).min(n)]
                                .iter()
                                .filter(|v| !v.is_nan())
                                .map(|v| f64::from(*v))
                                .sum();
                            (sum / width as f64) as f32
                        })
                        .collect();
                    let mut got = line.clone();
                    boxcar_1d_f64(&mut got, r, &mut work);
                    let worst = (0..n).map(|i| ulps(got[i], exact[i])).max().unwrap();
                    assert!(worst <= 1, "f64 n {n} r {r} nan {nan}: {worst} ulps");
                    let mut old = line.clone();
                    boxcar_1d(&mut old, r, &mut work);
                    let worst32 = (0..n).map(|i| ulps(old[i], exact[i])).max().unwrap();
                    println!("B3 n {n} r {r} nan {nan}: f32 path {worst32} ulps, f64 path {worst}");
                }
            }
        }
    }

    #[test]
    fn smooth_z_waves_are_byte_identical() {
        let (nz, npix) = (13, 37);
        let cube: Vec<f32> = (0..nz * npix)
            .map(|i| {
                if i % 29 == 3 {
                    f32::NAN
                } else {
                    ((i * 7919) % 1009) as f32 / 97.0 - 5.0
                }
            })
            .collect();
        let mut whole = cube.clone();
        smooth_z_waves(&mut whole, nz, npix, 5, npix, false);
        for wave in [1, 2, 5, 36, 100] {
            let mut got = cube.clone();
            smooth_z_waves(&mut got, nz, npix, 5, wave, false);
            let same = got
                .iter()
                .zip(&whole)
                .all(|(a, b)| a.to_bits() == b.to_bits());
            assert!(same, "wave {wave}");
        }
        let mut direct = cube.clone();
        smooth_z(&mut direct, nz, npix, 5, false);
        assert!(
            direct
                .iter()
                .zip(&whole)
                .all(|(a, b)| a.to_bits() == b.to_bits())
        );
    }

    #[test]
    fn noise_statistics() {
        let data = [-3.0f32, -1.0, 2.0, f32::NAN, -2.0, 5.0];
        let std = noise(&data, 1, Statistic::Std, FluxRange::Negative);
        assert!((std - ((9.0 + 1.0 + 4.0) / 3.0f64).sqrt()).abs() < 1e-12);
        let mad = noise(&data, 1, Statistic::Mad, FluxRange::Full);
        // |x| = 3, 1, 2, 2, 5: median 2.
        assert!((mad - 2.0 * MAD_TO_STD).abs() < 1e-12);
        let even = noise(
            &[1.0f32, -2.0, 3.0, -4.0],
            1,
            Statistic::Mad,
            FluxRange::Full,
        );
        assert!((even - 2.5 * MAD_TO_STD).abs() < 1e-12);
    }

    #[test]
    fn link_joins_and_filters() {
        let (nz, ny, nx) = (3, 4, 5);
        let mut mask = vec![0u8; nz * ny * nx];
        let cube = vec![1.0f32; nz * ny * nx];
        // Two voxels diagonal in (z, y, x): one source at radius 1.
        mask[0] = 1;
        mask[(ny + 1) * nx + 1] = 1;
        // A voxel two pixels away in x from the first: a second source.
        mask[3] = 1;
        let (lab, n) = link(&cube, &mask, nz, ny, nx, (1, 1, 1), 1, 1, false).unwrap();
        assert_eq!(n, 2);
        assert_eq!(lab[0], lab[(ny + 1) * nx + 1]);
        assert_ne!(lab[0], lab[3]);
        let (_, n) = link(&cube, &mask, nz, ny, nx, (1, 1, 1), 2, 2, false).unwrap();
        assert_eq!(n, 1);
        let neg = vec![-1.0f32; nz * ny * nx];
        let (_, n) = link(&neg, &mask, nz, ny, nx, (1, 1, 1), 1, 1, false).unwrap();
        assert_eq!(n, 0);
        let (_, n) = link(&neg, &mask, nz, ny, nx, (1, 1, 1), 1, 1, true).unwrap();
        assert_eq!(n, 2);
        let err = link(&[], &[], usize::MAX, 2, 2, (1, 1, 1), 1, 1, false).unwrap_err();
        assert!(err.contains("overflows"), "{err}");
    }
}
