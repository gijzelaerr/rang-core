// SPDX-License-Identifier: MIT
//! Times GeMClean's FFT convolutions on the CPU (`Convolver`) and on the GPU
//! (`gpu::convolve`), and their difference (research/p12-gpu-conv.md).
//! `gpu_conv_bench [n] [reps] [f64|f32]`.

use rang_core::gemclean::Convolver;
use rang_core::gpu::Precision;
use rang_core::gpu::convolve::Engine;
use std::time::Instant;

fn image(n: usize, seed: u64) -> Vec<f64> {
    let mut s = seed;
    (0..n * n)
        .map(|_| {
            s = s
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            ((s >> 11) as f64 / (1u64 << 53) as f64) - 0.5
        })
        .collect()
}

fn shape(side: usize) -> Vec<f64> {
    let h = (side / 2) as f64;
    let mut k = vec![0.0; side * side];
    for y in 0..side {
        for x in 0..side {
            let r = (((y as f64 - h).powi(2) + (x as f64 - h).powi(2)).sqrt()) / (h + 0.5);
            if r < 1.0 {
                k[y * side + x] = 1.0 - r * r;
            }
        }
    }
    let s: f64 = k.iter().sum();
    k.iter().map(|v| v / s).collect()
}

fn psf2n(n: usize) -> Vec<f64> {
    let m = 2 * n;
    let noise = image(m, 99);
    let mut p = vec![0.0; m * m];
    for y in 0..m {
        for x in 0..m {
            let (dy, dx) = (y as f64 - n as f64, x as f64 - n as f64);
            let r2 = dx * dx + dy * dy;
            p[y * m + x] =
                (-r2 / 8.0).exp() + 1e-3 * noise[y * m + x] * (-r2 / (n as f64).powi(2)).exp();
        }
    }
    p
}

fn max_rel(a: &[f64], b: &[f64]) -> f64 {
    let peak = b.iter().fold(0.0_f64, |m, v| m.max(v.abs()));
    a.iter()
        .zip(b)
        .fold(0.0_f64, |m, (x, y)| m.max((x - y).abs()))
        / peak
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let n: usize = args.get(1).map_or(6144, |a| a.parse().unwrap());
    let reps: usize = args.get(2).map_or(3, |a| a.parse().unwrap());
    let precision = Precision::parse(args.get(3).map_or("f64", |s| s.as_str())).unwrap();
    println!(
        "n {n}, reps {reps}, {precision:?}, rayon threads {}",
        rayon::current_num_threads()
    );
    println!(
        "adapter: {}",
        rang_core::gpu::adapter_description().unwrap()
    );
    let engine = Engine::new(precision).unwrap();
    println!("{}", engine.limits());
    let a = image(n, 1);
    let b = image(n, 2);
    let mut cases: Vec<(String, Convolver)> = Vec::new();
    for side in [13usize, 89, 649] {
        cases.push((
            format!("shape {side}"),
            Convolver::compact(n, side, &shape(side)).unwrap(),
        ));
    }
    let t = Instant::now();
    cases.push(("beam 2n".into(), Convolver::new(n, &psf2n(n)).unwrap()));
    println!("beam build {:.2} s", t.elapsed().as_secs_f64());
    for (name, conv) in &cases {
        let m = conv.grid();
        let t = Instant::now();
        let mut cpu = Vec::new();
        for _ in 0..reps {
            cpu = conv.apply(&a);
        }
        let cpu_s = t.elapsed().as_secs_f64() / reps as f64;
        let cpu_b = conv.apply(&b);
        let (half, keep) = conv.half_spectrum();
        let t = Instant::now();
        let spec = match engine.spectrum(n, m, keep, half) {
            Ok(s) => s,
            Err(e) => {
                println!("{name:10} m {m:6}: cpu {cpu_s:.3} s | gpu: {e}");
                continue;
            }
        };
        let spec_s = t.elapsed().as_secs_f64();
        // warm-up
        let _ = engine.convolve(&spec, None, &a, None).unwrap();
        let before = engine.timings();
        let t = Instant::now();
        let mut gpu = Vec::new();
        for _ in 0..reps {
            gpu = engine.convolve(&spec, None, &a, None).unwrap().0;
        }
        let one_s = t.elapsed().as_secs_f64() / reps as f64;
        let after = engine.timings();
        let t = Instant::now();
        let mut pair = (Vec::new(), None);
        for _ in 0..reps {
            pair = engine.convolve(&spec, None, &a, Some(&b)).unwrap();
        }
        let pair_s = t.elapsed().as_secs_f64() / reps as f64;
        // Alongside the CPU: `group` channels, one on the GPU while the CPU
        // convolves the other group - 1 (a fixed split), against all on the CPU.
        let group: usize = std::env::var("GROUP")
            .ok()
            .map_or(4, |g| g.parse().unwrap());
        let t = Instant::now();
        for _ in 0..group {
            let _ = conv.apply(&a);
        }
        let all_cpu = t.elapsed().as_secs_f64();
        let t = Instant::now();
        let mut gpu_alone = 0.0;
        std::thread::scope(|scope| {
            let h = scope.spawn(|| {
                let t = Instant::now();
                let _ = engine.convolve(&spec, None, &b, None).unwrap();
                t.elapsed().as_secs_f64()
            });
            for _ in 0..group - 1 {
                let _ = conv.apply(&a);
            }
            gpu_alone = h.join().unwrap();
        });
        let mixed = t.elapsed().as_secs_f64();
        println!(
            "{name:10} alongside: {group} on cpu {all_cpu:.3} s | {} on cpu + 1 on gpu {mixed:.3} s (gpu call {gpu_alone:.3} s) | saving {:+.1} %",
            group - 1,
            100.0 * (all_cpu - mixed) / all_cpu
        );
        let r = reps as f64;
        println!(
            "{name:10} m {m:6} keep {keep:5}: cpu {cpu_s:.3} s | gpu one {one_s:.3} s (up {:.3} compute {:.3} down {:.3}) | gpu pair {pair_s:.3} s = {:.3}/image | spectrum upload {spec_s:.3} s | err one {:.1e} pair {:.1e} {:.1e}",
            (after.upload_s - before.upload_s) / r,
            (after.compute_s - before.compute_s) / r,
            (after.download_s - before.download_s) / r,
            pair_s / 2.0,
            max_rel(&gpu, &cpu),
            max_rel(&pair.0, &cpu),
            max_rel(pair.1.as_ref().unwrap(), &cpu_b),
        );
    }
}
