// SPDX-License-Identifier: MIT
//! The layout comparison of research/multiscale-resync.md §4.1 (#635).

use super::*;
use crate::gemclean::mask::{AutoMask, Masking};
use crate::gemclean::sim::Rng;
use std::cell::RefCell;

fn bits(image: &[f64]) -> Vec<u64> {
    image.iter().map(|v| v.to_bits()).collect()
}

#[derive(PartialEq)]
struct Update {
    scale: usize,
    maps: Vec<Vec<u64>>,
    integrated: Vec<u64>,
    peaks: Vec<(bool, usize, u64)>,
    masks: Vec<Vec<bool>>,
}

// Only the driver thread accesses this, before dispatch and after joining
// the lanes. Never set a process environment variable in a parallel test.
struct Capture {
    reference: bool,
    tiled: bool,
    updates: Vec<Update>,
}

thread_local! {
    static CAPTURE: RefCell<Option<Capture>> = const { RefCell::new(None) };
}

pub(super) fn reference_layout() -> Option<bool> {
    CAPTURE.with_borrow(|c| c.as_ref().map(|c| c.reference))
}

pub(super) fn record(run: &Run, scale: usize, maps: &[Vec<f64>], integrated: &[f64]) {
    CAPTURE.with_borrow_mut(|c| {
        if let Some(c) = c {
            let passes: usize = run
                .lanes
                .iter()
                .map(|lane| lane.work.single.tiled_passes + lane.work.double.tiled_passes)
                .sum();
            let expected = if c.tiled {
                (c.updates.len() + 1) * maps.len()
            } else {
                0
            };
            assert_eq!(passes, expected);
            c.updates.push(Update {
                scale,
                maps: maps.iter().map(|m| bits(m)).collect(),
                integrated: bits(integrated),
                peaks: run
                    .scales
                    .iter()
                    .map(|s| (s.active, s.pixel, s.value.to_bits()))
                    .collect(),
                masks: run.masks.clone(),
            });
        }
    });
}

fn compare(a: &Multiscale, b: &Multiscale) {
    assert_eq!(a.end, b.end);
    assert_ne!(b.end, MultiscaleEnd::Diverged);
    assert_eq!(a.step_scales, b.step_scales);
    assert_eq!(a.auto_masks, b.auto_masks);
    assert!(b.auto_masks.iter().flatten().any(|&hit| hit));
    assert_eq!(a.sub_minor_loops, b.sub_minor_loops);
    assert_eq!(a.convolutions, b.convolutions);
    assert_eq!(a.convolvers_built, b.convolvers_built);
    assert_eq!(a.twice_built, b.twice_built);
    assert_eq!(a.scales.len(), b.scales.len());
    for (x, y) in a.scales.iter().zip(&b.scales) {
        assert_eq!(x.scale.to_bits(), y.scale.to_bits());
        assert_eq!(x.components, y.components);
        assert_eq!(x.flux.to_bits(), y.flux.to_bits());
        assert_eq!(x.work.loops, y.work.loops);
        assert_eq!(x.work.positions, y.work.positions);
        assert_eq!(x.work.maxima, y.work.maxima);
        assert_eq!(x.work.twice_builds, y.work.twice_builds);
    }
    let (a, b) = (&a.joined, &b.joined);
    let (ma, mb) = (a.auto.as_ref().unwrap(), b.auto.as_ref().unwrap());
    assert_eq!(ma.finishing, mb.finishing);
    assert_eq!(ma.cycles, mb.cycles);
    assert_eq!(ma.masked_picks, mb.masked_picks);
    assert_eq!(ma.outside_picks, mb.outside_picks);
    assert_eq!(bits(&a.q_final), bits(&b.q_final));
    for (x, y) in a
        .model
        .iter()
        .chain(&a.residual)
        .zip(b.model.iter().chain(&b.residual))
    {
        assert_eq!(bits(x), bits(y));
    }
    let (a, b) = (&a.integrated, &b.integrated);
    assert_eq!(bits(&a.model), bits(&b.model));
    assert_eq!(bits(&a.residual), bits(&b.residual));
    assert_eq!(a.q_final.to_bits(), b.q_final.to_bits());
    assert_eq!(a.stop, b.stop);
    assert_eq!(a.steps.len(), b.steps.len());
    for (x, y) in a.steps.iter().zip(&b.steps) {
        assert_eq!(x.pixel, y.pixel);
        assert_eq!(x.peak.to_bits(), y.peak.to_bits());
    }
    assert_eq!(a.cycles.len(), b.cycles.len());
    for (x, y) in a.cycles.iter().zip(&b.cycles) {
        assert_eq!(x.stop, y.stop);
        assert_eq!(x.components, y.components);
        assert_eq!(x.resyncs, y.resyncs);
        assert_eq!(x.peak_start.to_bits(), y.peak_start.to_bits());
        assert_eq!(x.threshold.to_bits(), y.threshold.to_bits());
        assert_eq!(x.dq_exact.to_bits(), y.dq_exact.to_bits());
        assert_eq!(x.dq_predicted.to_bits(), y.dq_predicted.to_bits());
        assert_eq!(x.stale_linf.to_bits(), y.stale_linf.to_bits());
        assert_eq!(
            x.stale_per_flux_used.to_bits(),
            y.stale_per_flux_used.to_bits()
        );
    }
}

// A diagonal normal operator supports odd sides too. Its major residual
// is independent of both FFT layouts.
struct Image {
    n: usize,
    sky: Vec<f64>,
}

impl Measurement for Image {
    fn side(&self) -> usize {
        self.n
    }
    fn gram_apply(&self, x: &[f64]) -> Result<Vec<f64>, String> {
        Ok(x.to_vec())
    }
    fn residual(&self, model: &[f64]) -> Result<(Vec<f64>, f64), String> {
        let r: Vec<_> = self.sky.iter().zip(model).map(|(x, y)| x - y).collect();
        let q = 0.5 * r.iter().map(|v| v * v).sum::<f64>();
        Ok((r, q))
    }
}

fn clean(n: usize, single: bool, shape: Shape, window: bool) {
    let mut rng = Rng(632);
    let images: Vec<_> = (0..3)
        .map(|k| {
            let mut sky: Vec<_> = (0..n * n)
                .map(|p| {
                    let dx = (p % n) as f64 - (n * 2 / 3) as f64;
                    let dy = (p / n) as f64 - (n / 3) as f64;
                    (0.12 + 0.02 * k as f64) * (-(dx * dx + dy * dy) / 14.0).exp()
                        + 1e-4 * rng.normal()
                })
                .collect();
            sky[(n * 2 / 3) * n + n / 3] += 0.6 - 0.04 * k as f64;
            sky[n * n - 1] -= 0.2;
            Image { n, sky }
        })
        .collect();
    let mut psf = vec![0.0; n * n];
    psf[(n / 2) * n + n / 2] = 1.0;
    let mut psf2 = vec![0.0; 4 * n * n];
    psf2[n * 2 * n + n] = 1.0;
    let beam = if window {
        Beam::convolving_window_in(n, &psf2, 0, single)
    } else {
        Beam::convolving_in(n, &psf2, 0, n + 1, single)
    }
    .unwrap();
    let channels: Vec<_> = images.iter().map(|m| (m, &beam, &psf[..])).collect();
    let weights = [1.0, 0.8, 0.5];
    let fit = PolynomialFit::new(2, vec![1.3e9, 1.4e9, 1.5e9], weights.to_vec());
    let s = Settings {
        threshold: 0.008,
        max_components: 300,
        max_major: 4,
        cycle_stop: CycleStop::PeakFraction(0.8),
        ..Settings::default()
    };
    let mask = Masking {
        fits: None,
        seed: None,
        fits_after_auto: false,
        auto: Some(AutoMask {
            sigma: None,
            absolute: Some(0.06),
            nmiter: 2,
            single: false,
        }),
    };
    for (kc, width, fit) in [
        (1, 1, None),
        (3, 1, None),
        (3, 3, None),
        (3, 1, Some(&fit)),
        (3, 3, Some(&fit)),
    ] {
        let ms = MultiscaleSettings {
            shape,
            single,
            minor_psf_n: window,
            scales: vec![0.0, 4.0, 8.0],
            budget: (width == 1).then_some(0),
            ..MultiscaleSettings::default()
        };
        let run = |reference| {
            let fourier = shape != Shape::Gaussian;
            CAPTURE.set(Some(Capture {
                reference,
                tiled: fourier && !window && !reference,
                updates: Vec::new(),
            }));
            let out = run_multiscale_masked(
                &channels[..kc],
                &weights[..kc],
                fit,
                &s,
                &ms,
                1.0,
                Some(&mask),
            )
            .unwrap();
            let updates = CAPTURE.take().unwrap().updates;
            assert_eq!(out.channels_at_once, width);
            assert_eq!(out.fourier_resync, fourier);
            assert_eq!(updates.len(), out.sub_minor_loops);
            assert!(out.step_scales.contains(&0));
            assert!(out.step_scales.iter().any(|&s| s != 0));
            (out, updates)
        };
        let (a, old) = run(true);
        let (b, new) = run(false);
        compare(&a, &b);
        for (i, (x, y)) in old.iter().zip(&new).enumerate() {
            assert!(
                x == y,
                "update {i}, n={n}, f32={single}, channels={kc}, lanes={width}"
            );
        }
    }
}

#[test]
fn multiscale_update_and_final_bits() {
    for n in [33, 64] {
        for single in [false, true] {
            clean(n, single, Shape::TaperedQuadratic, false);
        }
    }
}

#[test]
fn gaussian_and_window_keep_the_row_layout() {
    clean(64, true, Shape::Gaussian, false);
    clean(64, true, Shape::TaperedQuadratic, true);
}

#[test]
fn reused_lanes_dense_sparse_and_signed_zero_bits() {
    for n in [33, 64] {
        for single in [false, true] {
            let mut rng = Rng(632);
            let mut psf: Vec<_> = (0..4 * n * n).map(|_| 0.01 * rng.normal()).collect();
            psf[2 * n * n + n] = 1.0;
            let beam = Beam::convolving_in(n, &psf, 0, n + 1, single).unwrap();
            let (side, kernel) = shape_function(8.0, n, Shape::TaperedQuadratic);
            let shape = ShapeSpectrum::new(
                Convolver::real_spectrum(n, side, &kernel).unwrap().0,
                single,
            );
            for (kc, width) in [(1, 1), (3, 1), (3, 3)] {
                let weights: &[f64] = if kc == 1 { &[1.0] } else { &[0.5, 0.3, 0.2] };
                let lanes = || (0..width).map(|_| Lane::default()).collect::<Vec<_>>();
                let (mut old, mut new) = (lanes(), lanes());
                let mut maps = vec![vec![-0.0; n * n]; kc];
                let mut reference = maps.clone();
                // Repeat all three inputs with and without a shape. Force
                // the last unpaired row to transform on the sparse pass.
                enum Input {
                    Zeros,
                    Dense,
                    Sparse,
                }
                use Input::*;
                for (step, kind) in [Zeros, Dense, Sparse, Zeros, Dense, Sparse]
                    .into_iter()
                    .enumerate()
                {
                    let input: Vec<Vec<f64>> = (0..kc)
                        .map(|k| {
                            (0..n * n)
                                .map(|p| match kind {
                                    Dense => rng.normal(),
                                    Sparse if p == k || p == n * n - 1 - k => rng.normal(),
                                    _ if p % 2 == 0 => -0.0,
                                    _ => 0.0,
                                })
                                .collect()
                        })
                        .collect();
                    let factor = (step % 2 == 1).then(|| shape.factor());
                    for (out, tiled, lanes) in [
                        (&mut reference, false, &mut old),
                        (&mut maps, true, &mut new),
                    ] {
                        by_lanes(out, lanes, |k, map, lane| {
                            beam.convolve_combine_with(
                                &input[k],
                                factor,
                                map,
                                Combine::Sub { tiled },
                                &mut lane.work,
                            );
                        });
                    }
                    for (x, y) in reference.iter().zip(&maps) {
                        assert_eq!(bits(x), bits(y));
                    }
                    assert_eq!(
                        bits(&integrate(&reference, weights)),
                        bits(&integrate(&maps, weights))
                    );
                }
            }
        }
    }
}
