// SPDX-License-Identifier: MIT
//! `p10_bench <n> <channels> <reps>`: the go/no-go micro-bench of P10
//! (research/p10-fourier-minor.md section 3). Per sub-minor loop, today's
//! resync (a compact shape convolution, the model, `diff`, a `2n` beam
//! convolution and `map = residual − B diff` per channel) against the
//! Fourier resync (one `2n` FFT pair with `B̂ Ŝ` per channel, `map −= …`), and
//! find_maxima as compact convolutions (a) against one forward `2n` FFT and
//! one inverse per scale (b); with the operator parity of both.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.

use rayon::prelude::*;
use snelkat_core::gemclean::multiscale::{Shape, shape_function};
use snelkat_core::gemclean::{Beam, Convolver};
use std::time::Instant;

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

fn psf2n(n: usize, k: usize, rng: &mut Rng) -> Vec<f64> {
    let m = 2 * n;
    let sigma = 2.0 + 0.1 * k as f64;
    let mut p = vec![0.0; m * m];
    for y in 0..m {
        for x in 0..m {
            let (dy, dx) = (y as f64 - n as f64, x as f64 - n as f64);
            let r2 = (dx * dx + 0.7 * dy * dy) / (2.0 * sigma * sigma);
            p[y * m + x] = (-r2).exp() + 1e-3 * (rng.next() - 0.5);
        }
    }
    p[n * m + n] = 1.0;
    p
}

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

fn max_abs(x: &[f64]) -> f64 {
    x.par_iter().map(|v| v.abs()).reduce(|| 0.0, f64::max)
}

fn max_diff(x: &[f64], y: &[f64]) -> f64 {
    x.par_iter()
        .zip(y.par_iter())
        .map(|(a, b)| (a - b).abs())
        .reduce(|| 0.0, f64::max)
}

/// `Σ` of `terms` with Neumaier's compensation.
fn neumaier(terms: impl Iterator<Item = f64>) -> f64 {
    let (mut s, mut c) = (0.0_f64, 0.0_f64);
    for t in terms {
        let u = s + t;
        c += if s.abs() >= t.abs() {
            (s - u) + t
        } else {
            (t - u) + s
        };
        s = u;
    }
    s + c
}

/// `p10_bench diag <n> <scale>`: which arm carries the parity difference at
/// a large scale. One channel; both resync arms against a compensated direct
/// sum `Σ_c Σ_e C(c) S(e) B(p − c − e)` at the pixels of the largest arm
/// difference, the increment's peak and a few others.
fn diag(n: usize, scale: f64) -> Result<(), String> {
    let mut rng = Rng(0x2545_f491_4f6c_dd1d);
    let beam = Beam::from_double(n, &psf2n(n, 0, &mut rng), 64)?;
    let (side, k) = shape_function(scale, n, Shape::TaperedQuadratic);
    let h = side / 2;
    let border = (scale * 0.5_f64).ceil() as usize;
    let (lo, hi) = (border, n - border);
    let comps: Vec<(usize, usize, f64)> = (0..300)
        .map(|_| {
            let y = lo + ((rng.next() * (hi - lo) as f64) as usize).min(hi - lo - 1);
            let x = lo + ((rng.next() * (hi - lo) as f64) as usize).min(hi - lo - 1);
            (y, x, 0.01 * (rng.next() - 0.3))
        })
        .collect();
    let mut c = vec![0.0; n * n];
    for &(y, x, v) in &comps {
        c[y * n + x] += v;
    }
    let compact = Convolver::compact(n, side, &k)?;
    let a = beam.convolve(&compact.apply(&c));
    let (spec, _) = Convolver::real_spectrum(n, side, &k)?;
    let mut b = vec![0.0; n * n];
    beam.convolve_shaped_into(&c, &spec, &mut b);
    let peak = max_abs(&a);
    let (mut worst, mut at) = (0.0_f64, 0usize);
    for i in 0..n * n {
        let d = (a[i] - b[i]).abs();
        if d > worst {
            worst = d;
            at = i;
        }
    }
    let ipeak = (0..n * n).fold(0, |m, i| if a[i].abs() > a[m].abs() { i } else { m });
    let mut pixels = vec![at, ipeak];
    for _ in 0..4 {
        pixels.push(((rng.next() * (n * n) as f64) as usize).min(n * n - 1));
    }
    println!(
        "diag n {n} scale {scale} side {side}: peak {peak:.3e}, max |a − b| / peak {:.2e}",
        worst / peak
    );
    // S * C on the n × n image (exactly inside the image: every shape fits),
    // then B, both by compensated direct sums at the chosen pixels.
    for &p in &pixels {
        let (py, px) = ((p / n) as isize, (p % n) as isize);
        let partial: Vec<f64> = comps
            .par_iter()
            .map(|&(cy, cx, v)| {
                neumaier((0..side * side).map(|e| {
                    let (ey, ex) = ((e / side) as isize, (e % side) as isize);
                    let (qy, qx) = (cy as isize + ey - h as isize, cx as isize + ex - h as isize);
                    v * k[e] * beam.at(px - qx, py - qy)
                }))
            })
            .collect();
        let exact = neumaier(partial.into_iter());
        println!(
            "pixel {p}: today − direct {:.2e}, Fourier − direct {:.2e} (of the peak)",
            (a[p] - exact) / peak,
            (b[p] - exact) / peak
        );
    }
    Ok(())
}

fn main() -> Result<(), String> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() == 4 && args[1] == "diag" {
        let n: usize = args[2].parse().map_err(|e| format!("{e}"))?;
        let scale: f64 = args[3].parse().map_err(|e| format!("{e}"))?;
        return diag(n, scale);
    }
    if args.len() != 4 {
        return Err("usage: p10_bench <n> <channels> <reps> | diag <n> <scale>".into());
    }
    let n: usize = args[1].parse().map_err(|e| format!("{e}"))?;
    let kc: usize = args[2].parse().map_err(|e| format!("{e}"))?;
    let reps: usize = args[3].parse().map_err(|e| format!("{e}"))?;
    let threads = rayon::current_num_threads();
    println!("p10_bench n {n} channels {kc} reps {reps} threads {threads}");
    let mut rng = Rng(0x9e37_79b9_7f4a_7c15);
    let t = Instant::now();
    let beams: Vec<Beam> = (0..kc)
        .map(|k| Beam::from_double(n, &psf2n(n, k, &mut rng), 64))
        .collect::<Result<_, _>>()?;
    println!("beams built {:.1} s", t.elapsed().as_secs_f64());
    let a: Vec<f64> = vec![1.0 / kc as f64; kc];
    let residuals: Vec<Vec<f64>> = (0..kc)
        .map(|_| (0..n * n).map(|_| rng.next() - 0.5).collect())
        .collect();
    // S3's automatic scales (run-speed 7.1): 0, 21.6, 86.4 and 691 pixels.
    let scales = [0.0, 21.6, 86.4, 691.3];
    let mut kernels = Vec::new();
    for &s in &scales {
        let (side, k) = shape_function(s, n, Shape::TaperedQuadratic);
        let border = (s * 0.5_f64).ceil() as usize;
        let t = Instant::now();
        let compact = if s == 0.0 {
            None
        } else {
            Some(Convolver::compact(n, side, &k)?)
        };
        let t_compact = t.elapsed().as_secs_f64();
        let t = Instant::now();
        let spec = if s == 0.0 {
            None
        } else {
            let (sp, im) = Convolver::real_spectrum(n, side, &k)?;
            let re = sp.iter().fold(0.0_f64, |a, v| a.max(v.abs()));
            println!(
                "scale {s}: side {side}, border {border}, half {}, 2n spectrum max |im| / max |re| {:.2e}",
                side / 2,
                im / re
            );
            Some(sp)
        };
        let t_spec = t.elapsed().as_secs_f64();
        println!(
            "scale {s}: compact convolver build {t_compact:.3} s, 2n real spectrum build {t_spec:.3} s"
        );
        kernels.push((s, side, border, compact, spec));
    }
    // A delta kernel on the 2n grid: the plain 2n transforms of form (b).
    let plain = {
        let m = 2 * n;
        let mut d = vec![0.0; m * m];
        d[n * m + n] = 1.0;
        Convolver::new(n, &d)?
    };
    let comps = 300usize;
    let sum = |label: &str, v: &[f64]| {
        let mean = v.iter().sum::<f64>() / v.len() as f64;
        let min = v.iter().cloned().fold(f64::INFINITY, f64::min);
        println!("{label}: mean {mean:.4} s, min {min:.4} s over {}", v.len());
        mean
    };
    for (s, side, border, compact, spec) in &kernels {
        // Components as a sub-minor loop makes them: `comps` pixels inside the
        // border, values per channel.
        let lo = *border;
        let hi = n - *border;
        let positions: Vec<usize> = (0..comps)
            .map(|_| {
                let y = lo + ((rng.next() * (hi - lo) as f64) as usize).min(hi - lo - 1);
                let x = lo + ((rng.next() * (hi - lo) as f64) as usize).min(hi - lo - 1);
                y * n + x
            })
            .collect();
        let values: Vec<Vec<f64>> = (0..kc)
            .map(|_| (0..comps).map(|_| 0.01 * (rng.next() - 0.3)).collect())
            .collect();
        // Today's resync.
        let today = |maps: &mut Vec<Vec<f64>>, models: &mut Vec<Vec<f64>>, major: &[Vec<f64>]| {
            let mut conv_buf = vec![0.0; n * n];
            for k in 0..kc {
                conv_buf.fill(0.0);
                for (i, &p) in positions.iter().enumerate() {
                    conv_buf[p] = values[k][i];
                }
                let delta = match compact {
                    None => conv_buf.to_vec(),
                    Some(c) => c.apply(&conv_buf),
                };
                models[k]
                    .par_iter_mut()
                    .zip(delta.par_iter())
                    .for_each(|(m, d)| *m += d);
                let diff: Vec<f64> = models[k]
                    .par_iter()
                    .zip(major[k].par_iter())
                    .map(|(m, b)| m - b)
                    .collect();
                let bd = beams[k].convolve(&diff);
                maps[k]
                    .par_iter_mut()
                    .zip(residuals[k].par_iter())
                    .zip(bd.par_iter())
                    .for_each(|((w, r), b)| *w = r - b);
            }
            integrate(maps, &a)
        };
        // The Fourier resync.
        let fourier = |maps: &mut Vec<Vec<f64>>, buf: &mut Vec<f64>, bd: &mut Vec<f64>| {
            for k in 0..kc {
                for (i, &p) in positions.iter().enumerate() {
                    buf[p] = values[k][i];
                }
                match spec {
                    None => beams[k].convolve_into(buf, bd),
                    Some(sp) => beams[k].convolve_shaped_into(buf, sp, bd),
                }
                for &p in &positions {
                    buf[p] = 0.0;
                }
                maps[k]
                    .par_iter_mut()
                    .zip(bd.par_iter())
                    .for_each(|(w, b)| *w -= b);
            }
            integrate(maps, &a)
        };
        // Parity: one loop from a zero model, the maps' change.
        let zero = vec![vec![0.0; n * n]; kc];
        let mut maps_a = residuals.clone();
        let mut models = zero.clone();
        today(&mut maps_a, &mut models, &zero);
        let mut maps_b = residuals.clone();
        let mut buf = vec![0.0; n * n];
        let mut bd = vec![0.0; n * n];
        fourier(&mut maps_b, &mut buf, &mut bd);
        let mut worst = 0.0_f64;
        for k in 0..kc {
            let inc_a: Vec<f64> = residuals[k]
                .iter()
                .zip(&maps_a[k])
                .map(|(r, m)| r - m)
                .collect();
            let inc_b: Vec<f64> = residuals[k]
                .iter()
                .zip(&maps_b[k])
                .map(|(r, m)| r - m)
                .collect();
            worst = worst.max(max_diff(&inc_a, &inc_b) / max_abs(&inc_a));
        }
        println!("scale {s} (side {side}): resync parity max |Δ| / peak {worst:.2e}");
        let mut ta = Vec::new();
        let mut tb = Vec::new();
        for r in 0..=reps {
            let t = Instant::now();
            today(&mut maps_a, &mut models, &zero);
            let x = t.elapsed().as_secs_f64();
            let t = Instant::now();
            fourier(&mut maps_b, &mut buf, &mut bd);
            let y = t.elapsed().as_secs_f64();
            if r > 0 {
                ta.push(x);
                tb.push(y);
            }
        }
        let ma = sum(&format!("scale {s}: resync today, per loop ({kc} ch)"), &ta);
        let mb = sum(
            &format!("scale {s}: resync Fourier, per loop ({kc} ch)"),
            &tb,
        );
        println!("scale {s}: Fourier / today {:.3}", mb / ma);
        if let Some(c) = compact {
            let mut tm = Vec::new();
            let x = residuals[0].clone();
            for r in 0..=reps {
                let t = Instant::now();
                let _ = c.apply(&x);
                if r > 0 {
                    tm.push(t.elapsed().as_secs_f64());
                }
            }
            sum(
                &format!("scale {s}: one compact convolution (model build, find_maxima (a))"),
                &tm,
            );
        }
    }
    // find_maxima on the integrated map: (a) a compact convolution per
    // non-zero scale, (b) one forward 2n FFT and one inverse per scale.
    let work = integrate(&residuals, &a);
    let mut fa = Vec::new();
    let mut fb = Vec::new();
    // Each `inverse_scaled` call on its own, and the bits of what it gave
    // (FNV-1a over all calls of the first repetition; issue #480).
    let mut fi = Vec::new();
    let mut bits = 0xcbf2_9ce4_8422_2325_u64;
    let mut worst = 0.0_f64;
    let mut out = vec![0.0; n * n];
    for r in 0..=reps {
        let t = Instant::now();
        let conv_a: Vec<Vec<f64>> = kernels
            .iter()
            .filter_map(|k| k.3.as_ref().map(|c| c.apply(&work)))
            .collect();
        let x = t.elapsed().as_secs_f64();
        let t = Instant::now();
        let sp = plain.spectrum_of(&work);
        let mut i = 0;
        for k in &kernels {
            if let Some(f) = &k.4 {
                let ti = Instant::now();
                plain.inverse_scaled(&sp, f, &mut out);
                if r > 0 {
                    fi.push(ti.elapsed().as_secs_f64());
                }
                if r == 0 {
                    for v in &out {
                        bits = (bits ^ v.to_bits()).wrapping_mul(0x0000_0100_0000_01b3);
                    }
                    worst = worst.max(max_diff(&out, &conv_a[i]) / max_abs(&conv_a[i]));
                }
                i += 1;
            }
        }
        let y = t.elapsed().as_secs_f64();
        if r > 0 {
            fa.push(x);
            fb.push(y);
        }
    }
    println!("find_maxima (b) parity max |Δ| / peak {worst:.2e}");
    let ma = sum("find_maxima (a), 3 scales", &fa);
    let mb = sum("find_maxima (b), 3 scales", &fb);
    sum("inverse_scaled, one scale", &fi);
    println!("inverse_scaled output bits {bits:016x}");
    println!("find_maxima (b) / (a) {:.3}", mb / ma);
    Ok(())
}
