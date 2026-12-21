// SPDX-License-Identifier: MIT
//! The stage 0 measurements of research/speed-research-2.md (section 8).
//!
//! `stage0_bench fft <n> <m> <reps>`: an `n × n` real image convolved on an
//! `m × m` grid with a real spectrum (rows, then the half spectrum's columns
//! in blocks, the multiply, and back), once with `f64` transforms and once
//! with `f32` ones around `f64` images (the conversions are timed). A model
//! of [`snelkat_core::gemclean::Convolver`], not that code: it does not pack row
//! pairs or skip zero rows, so read the ratio, not the seconds.
//!
//! `stage0_bench twice <psf.fits> <scale>...`: the PSF convolved twice with
//! each scale's shape, kept on every `d`-th pixel and interpolated back
//! (bicubic, Catmull-Rom; and bilinear): the largest error over the image
//! against the twice-convolved PSF's peak.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.

use snelkat_core::gemclean::Convolver;
use snelkat_core::gemclean::multiscale::{Shape, shape_function};
use rayon::prelude::*;
use rustfft::num_complex::Complex;
use rustfft::num_traits::{Float, FromPrimitive, ToPrimitive};
use rustfft::{Fft, FftNum, FftPlanner};
use std::sync::Arc;
use std::time::Instant;

/// Columns transformed together, as the convolver's.
const BLOCK: usize = 8;

/// A small deterministic generator (xorshift64*), uniform in [0, 1).
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> f64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        (self.0.wrapping_mul(0x2545_f491_4f6c_dd1d) >> 11) as f64 / (1u64 << 53) as f64
    }
}

struct Plan<T: FftNum> {
    n: usize,
    m: usize,
    forward: Arc<dyn Fft<T>>,
    inverse: Arc<dyn Fft<T>>,
    /// `(m/2 + 1) × m`, by column: the real spectrum over `m²`.
    spectrum: Vec<T>,
}

impl<T: FftNum + Float + FromPrimitive + ToPrimitive> Plan<T> {
    fn new(n: usize, m: usize, spectrum: &[f64]) -> Plan<T> {
        let mut planner = FftPlanner::<T>::new();
        Plan {
            n,
            m,
            forward: planner.plan_fft_forward(m),
            inverse: planner.plan_fft_inverse(m),
            spectrum: spectrum.iter().map(|&v| T::from_f64(v).unwrap()).collect(),
        }
    }

    /// `out = input * kernel`, both `n × n` in `f64`.
    fn convolve(&self, input: &[f64], out: &mut [f64]) {
        let (n, m) = (self.n, self.m);
        let keep = m / 2 + 1;
        let zero = Complex::new(T::zero(), T::zero());
        // Rows: the image's rows, to half spectra.
        let mut rows = vec![zero; n * keep];
        rows.par_chunks_mut(keep)
            .zip(input.par_chunks(n))
            .for_each_init(
                || vec![zero; m],
                |buf, (spec, row)| {
                    for (b, &v) in buf.iter_mut().zip(row) {
                        *b = Complex::new(T::from_f64(v).unwrap(), T::zero());
                    }
                    buf[n..].fill(zero);
                    self.forward.process(buf);
                    spec.copy_from_slice(&buf[..keep]);
                },
            );
        // Columns in blocks: forward, the spectrum, inverse; rows 0..n kept.
        let blocks: Vec<Vec<Complex<T>>> = (0..keep.div_ceil(BLOCK))
            .into_par_iter()
            .map_init(
                || vec![zero; BLOCK * m],
                |buf, block| {
                    let c0 = block * BLOCK;
                    let h = BLOCK.min(keep - c0);
                    for j in 0..h {
                        let col = &mut buf[j * m..(j + 1) * m];
                        for (r, v) in col[..n].iter_mut().enumerate() {
                            *v = rows[r * keep + c0 + j];
                        }
                        col[n..].fill(zero);
                    }
                    self.forward.process(&mut buf[..h * m]);
                    for j in 0..h {
                        let s = &self.spectrum[(c0 + j) * m..(c0 + j + 1) * m];
                        for (v, &f) in buf[j * m..(j + 1) * m].iter_mut().zip(s) {
                            *v = *v * f;
                        }
                    }
                    self.inverse.process(&mut buf[..h * m]);
                    let mut kept = vec![zero; h * n];
                    for j in 0..h {
                        kept[j * n..(j + 1) * n].copy_from_slice(&buf[j * m..j * m + n]);
                    }
                    kept
                },
            )
            .collect();
        // Rows back, from the half spectrum.
        out.par_chunks_mut(n).enumerate().for_each_init(
            || vec![zero; m],
            |buf, (r, row)| {
                for c in 0..keep {
                    buf[c] = blocks[c / BLOCK][(c % BLOCK) * n + r];
                }
                for c in keep..m {
                    buf[c] = buf[m - c].conj();
                }
                self.inverse.process(buf);
                for (o, b) in row.iter_mut().zip(buf.iter()) {
                    *o = b.re.to_f64().unwrap();
                }
            },
        );
    }
}

fn fft(args: &[String]) -> Result<(), String> {
    let number = |i: usize| -> Result<usize, String> {
        args.get(i)
            .and_then(|v| v.parse().ok())
            .ok_or_else(|| "fft <n> <m> <reps>".to_string())
    };
    let (n, m, reps) = (number(0)?, number(1)?, number(2)?);
    if m < n || reps == 0 {
        return Err("m >= n and reps >= 1 are needed".into());
    }
    let keep = m / 2 + 1;
    // A Gaussian's spectrum (real, positive), unit at zero frequency and
    // scaled so the inverse pair's m² is taken out.
    let sigma = m as f64 / 40.0;
    let mut spectrum = vec![0.0; keep * m];
    spectrum.par_chunks_mut(m).enumerate().for_each(|(c, col)| {
        for (r, v) in col.iter_mut().enumerate() {
            let fr = r.min(m - r) as f64;
            let fc = c as f64;
            *v = (-(fr * fr + fc * fc) / (2.0 * sigma * sigma)).exp() / (m * m) as f64;
        }
    });
    let mut rng = Rng(0x9e37_79b9_7f4a_7c15);
    let mut input = vec![0.0; n * n];
    for v in &mut input {
        *v = rng.next() - 0.5;
    }
    // Some bright pixels: the dynamic range of a residual.
    for k in 0..50 {
        input[(k * 7919 + 13) % (n * n)] = 1e3 * (1.0 + k as f64);
    }
    let double = Plan::<f64>::new(n, m, &spectrum);
    let single = Plan::<f32>::new(n, m, &spectrum);
    let mut out64 = vec![0.0; n * n];
    let mut out32 = vec![0.0; n * n];
    let time = |f: &mut dyn FnMut()| -> f64 {
        f();
        let mut best = f64::INFINITY;
        let mut sum = 0.0;
        for _ in 0..reps {
            let t = Instant::now();
            f();
            let s = t.elapsed().as_secs_f64();
            best = best.min(s);
            sum += s;
        }
        println!("    best {best:.4} s, mean {:.4} s", sum / reps as f64);
        best
    };
    println!(
        "fft: n {n}, m {m}, {reps} reps after one warm-up, {} threads",
        rayon::current_num_threads()
    );
    println!("  f64:");
    let t64 = time(&mut || double.convolve(&input, &mut out64));
    println!("  f32 (f64 images):");
    let t32 = time(&mut || single.convolve(&input, &mut out32));
    let peak = out64.iter().fold(0.0_f64, |a, v| a.max(v.abs()));
    let rms = (out64.iter().map(|v| v * v).sum::<f64>() / out64.len() as f64).sqrt();
    let err = out64
        .iter()
        .zip(&out32)
        .fold(0.0_f64, |a, (x, y)| a.max((x - y).abs()));
    println!(
        "  ratio f64/f32 {:.3}; max |f32 - f64| {err:.3e}, {:.3e} of the peak, {:.3e} of the rms",
        t64 / t32,
        err / peak,
        err / rms
    );
    Ok(())
}

/// Catmull-Rom weights at fraction `t` for samples -1, 0, 1, 2.
fn cubic(t: f64) -> [f64; 4] {
    let (t2, t3) = (t * t, t * t * t);
    [
        0.5 * (-t3 + 2.0 * t2 - t),
        0.5 * (3.0 * t3 - 5.0 * t2 + 2.0),
        0.5 * (-3.0 * t3 + 4.0 * t2 + t),
        0.5 * (t3 - t2),
    ]
}

/// `full` (n × n) kept on every `d`-th pixel from `origin` (the centre is a
/// sample) and interpolated back: the largest absolute error, bicubic and
/// bilinear. Samples outside the image are the edge's.
fn decimation_error(full: &[f64], n: usize, d: usize) -> (f64, f64) {
    let origin = (n / 2) % d;
    let count = (n - 1 - origin) / d + 1;
    let mut small = vec![0.0; count * count];
    for y in 0..count {
        for x in 0..count {
            small[y * count + x] = full[(origin + y * d) * n + origin + x * d];
        }
    }
    let at = |y: isize, x: isize| -> f64 {
        let y = y.clamp(0, count as isize - 1) as usize;
        let x = x.clamp(0, count as isize - 1) as usize;
        small[y * count + x]
    };
    // Only where the samples surround the pixel.
    let last = origin + (count - 1) * d;
    (origin..=last)
        .into_par_iter()
        .map(|y| {
            let (iy, ty) = ((y - origin) / d, ((y - origin) % d) as f64 / d as f64);
            let wy = cubic(ty);
            let mut worst = (0.0_f64, 0.0_f64);
            for x in origin..=last {
                let (ix, tx) = ((x - origin) / d, ((x - origin) % d) as f64 / d as f64);
                let wx = cubic(tx);
                let mut c = 0.0;
                for (a, &wa) in wy.iter().enumerate() {
                    let mut row = 0.0;
                    for (b, &wb) in wx.iter().enumerate() {
                        row += wb * at(iy as isize + a as isize - 1, ix as isize + b as isize - 1);
                    }
                    c += wa * row;
                }
                let (iy, ix) = (iy as isize, ix as isize);
                let l = (1.0 - ty) * ((1.0 - tx) * at(iy, ix) + tx * at(iy, ix + 1))
                    + ty * ((1.0 - tx) * at(iy + 1, ix) + tx * at(iy + 1, ix + 1));
                let v = full[y * n + x];
                worst = (worst.0.max((c - v).abs()), worst.1.max((l - v).abs()));
            }
            worst
        })
        .reduce(|| (0.0, 0.0), |a, b| (a.0.max(b.0), a.1.max(b.1)))
}

fn twice(args: &[String]) -> Result<(), String> {
    let path = args.first().ok_or("twice <psf.fits> <scale>...")?;
    let (_, psf) = snelkat_core::gemclean::fits::read(std::path::Path::new(path))?;
    let n = (psf.len() as f64).sqrt().round() as usize;
    if n * n != psf.len() {
        return Err(format!(
            "{path}: {} pixels are not a square image",
            psf.len()
        ));
    }
    println!("twice: {path}, n {n}");
    println!("scale d bytes_ratio cubic_error_of_peak linear_error_of_peak f32_error_of_peak");
    for scale in &args[1..] {
        let scale: f64 = scale.parse().map_err(|_| format!("{scale}: not a scale"))?;
        let twice = if scale == 0.0 {
            psf.clone()
        } else {
            let (side, kernel) = shape_function(scale, n, Shape::TaperedQuadratic);
            let conv = Convolver::compact(n, side, &kernel)?;
            conv.apply(&conv.apply(&psf))
        };
        let peak = twice.iter().fold(0.0_f64, |a, v| a.max(v.abs()));
        let single = twice
            .iter()
            .fold(0.0_f64, |a, &v| a.max((v - f64::from(v as f32)).abs()));
        let mut steps = vec![2usize, 4, 8, 16, 32, 64];
        let own = (scale / 6.0).round() as usize;
        if own >= 2 && !steps.contains(&own) {
            steps.push(own);
            steps.sort_unstable();
        }
        for d in steps {
            if scale == 0.0 || d as f64 > scale {
                continue;
            }
            let (c, l) = decimation_error(&twice, n, d);
            println!(
                "{scale} {d} {:.5} {:.3e} {:.3e} {:.3e}",
                1.0 / (d * d) as f64,
                c / peak,
                l / peak,
                single / peak
            );
        }
        if scale == 0.0 {
            println!("{scale} 1 1 0 0 {:.3e}", single / peak);
        }
    }
    Ok(())
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let done = match args.first().map(String::as_str) {
        Some("fft") => fft(&args[1..]),
        Some("twice") => twice(&args[1..]),
        _ => Err("stage0_bench fft <n> <m> <reps> | twice <psf.fits> <scale>...".into()),
    };
    if let Err(e) = done {
        eprintln!("{e}");
        std::process::exit(1);
    }
}
