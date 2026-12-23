// SPDX-License-Identifier: GPL-3.0-or-later AND LGPL-3.0-only
// Joined resync reference and microbenchmark (#632).

use super::tests::xorshift;
use super::*;

struct Case<'a> {
    state: State<'a>,
    maps: Vec<Vec<f64>>,
    work: Working,
    since: Vec<Since>,
    conv: Vec<f64>,
}

impl<'a> Case<'a> {
    fn new(n: usize, beams: &'a [Beam], tile: usize) -> Self {
        Self {
            state: State {
                beams: beams.iter().collect(),
                a: vec![0.31, 0.27, 0.42],
                delta: Vec::new(),
                conv_work: Default::default(),
            },
            maps: vec![vec![0.0; n * n]; beams.len()],
            work: Working::new(vec![0.0; n * n], n, kernels::level(), tile, true),
            since: (0..beams.len()).map(|_| Since::default()).collect(),
            conv: Vec::new(),
        }
    }

    /// The separate passes from 000d234f. Return seconds spent subtracting,
    /// integrating (including allocation and release) and refreshing tiles.
    fn reference(&mut self, models: &Models, touched: &Touched, residuals: &[Image]) -> [f64; 3] {
        let delta = &mut self.state.delta;
        let mut subtract = 0.0;
        for (k, r) in residuals.iter().enumerate() {
            delta.resize(models.slot.len(), 0.0);
            self.conv.resize(models.slot.len(), 0.0);
            touched.delta_into(k, models, delta);
            self.state.beams[k].convolver.apply_into_with(
                delta,
                &mut self.conv,
                &mut self.state.conv_work,
            );
            touched.clear(delta);
            let start = Instant::now();
            r.minus_into(&self.conv, &mut self.maps[k]).unwrap();
            subtract += start.elapsed().as_secs_f64();
            self.since[k].clear();
        }
        let start = Instant::now();
        self.work.r = integrate(&self.maps, &self.state.a);
        let tiles = Instant::now();
        self.work.refresh_all();
        [
            subtract,
            (tiles - start).as_secs_f64(),
            tiles.elapsed().as_secs_f64(),
        ]
    }

    fn resync(&mut self, models: &Models, touched: &Touched, residuals: &[Image]) {
        self.state
            .resync(
                &mut self.work,
                &mut self.maps,
                &mut self.since,
                models,
                touched,
                residuals,
            )
            .unwrap();
    }

    fn assert_same(&self, other: &Self) {
        let same = |a: &[f64], b: &[f64]| {
            assert_eq!(a.len(), b.len());
            for (i, (x, y)) in a.iter().zip(b).enumerate() {
                assert_eq!(x.to_bits(), y.to_bits(), "at pixel or tile {i}");
            }
        };
        for (x, y) in self.maps.iter().zip(&other.maps) {
            same(x, y);
        }
        same(&self.work.r, &other.work.r);
        same(&self.work.upper, &other.work.upper);
        assert_eq!(self.work.pixel, other.work.pixel);
        assert_eq!(self.work.stale, other.work.stale);
        assert_eq!(self.work.work, other.work.work);
    }
}

/// Include an odd last row, odd tile boundaries through row pairs, empty
/// tiles, equal absolute peaks and stale buffers from the previous call.
#[test]
fn resync_matches_separate_passes() {
    let mut next = xorshift(632);
    let path = std::env::temp_dir().join(format!("snel-632-{}.tmp", std::process::id()));
    let file = Arc::new(TempFile::create(path).unwrap());
    for n in [33, 64] {
        let len = n * n;
        let beams: Vec<_> = [(n + 1, false), (7, true), (n / 2, false)]
            .into_iter()
            .map(|(columns, single)| {
                let mut psf: Vec<_> = (0..4 * len).map(|_| next()).collect();
                psf[2 * len + n] = 1.0;
                Beam::convolving_in(n, &psf, 3, columns, single).unwrap()
            })
            .collect();
        let residuals = [
            Image::Wide((0..len).map(|_| next()).collect()),
            Image::Narrow((0..len).map(|_| next() as f32).collect()),
            Image::Wide((0..len).map(|_| next()).collect()),
        ];
        let filed: Vec<_> = residuals
            .iter()
            .cloned()
            .map(|r| r.filed(&file).unwrap())
            .collect();
        let tie = vec![
            Image::Narrow(
                (0..len)
                    .map(|i| match i {
                        2 | 10 => -1.0,
                        _ if i == len - 1 => 1.0,
                        _ => -0.0,
                    })
                    .collect()
            );
            3
        ];
        let masks = [
            None,
            Some(vec![false; len]),
            Some((0..len).map(|i| i / n == 0 || i == len - 1).collect()),
            Some((0..len).map(|_| next() > 0.1).collect()),
        ];
        for (threads, tile) in [(1, 8), (4, 5), (4, 1), (2, n + 1)] {
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .unwrap();
            pool.install(|| {
                let mut old = Case::new(n, &beams, tile);
                let mut new = Case::new(n, &beams, tile);
                let allocation = new.work.r.as_ptr();
                for count in [1, len / 8, len, 0] {
                    let mut models = Models::new(len, 3);
                    let mut touched = Touched::new(len, 3);
                    for i in 0..count {
                        let p = (len - 1 + i * 37) % len;
                        models.add(1, p, next());
                        touched.note(p, &models);
                        for k in 0..3 {
                            models.add(k, p, next());
                        }
                    }
                    for mask in &masks {
                        let r = match count {
                            0 => &tie[..],
                            1 => &filed[..],
                            _ => &residuals[..],
                        };
                        for case in [&mut old, &mut new] {
                            case.work.mask.clone_from(mask);
                            case.work.stale.fill(true);
                            case.work.r.fill(f64::NAN);
                            for s in &mut case.since {
                                s.add(0, 1, 0.1);
                            }
                        }
                        old.reference(&models, &touched, r);
                        new.resync(&models, &touched, r);
                        old.assert_same(&new);
                        assert_eq!(new.work.r.as_ptr(), allocation);
                        assert!(new.since.iter().all(|s| s.steps == 0 && s.keys.is_empty()));
                        let (p, v) = old.work.argmax();
                        let (q, w) = new.work.argmax();
                        assert_eq!((p, v.to_bits()), (q, w.to_bits()));
                    }
                }
            });
        }
    }
}

/// Run the release test binary with `--ignored --nocapture resync_2048`
/// on an idle host. Exclude setup and the first call of each arm.
#[test]
#[ignore = "2048² joined resync timing, 1 and 16 threads"]
fn resync_2048() {
    let n = 2048;
    let mut next = xorshift(632);
    let beams: Vec<_> = (0..3)
        .map(|_| {
            let mut psf: Vec<_> = (0..4 * n * n).map(|_| next() * 0.01).collect();
            psf[n * 2 * n + n] = 1.0;
            Beam::convolving(n, &psf, 32, n + 1).unwrap()
        })
        .collect();
    let residuals: Vec<_> = (0..3)
        .map(|_| Image::Narrow((0..n * n).map(|_| next() as f32).collect()))
        .collect();
    let mut models = Models::new(n * n, 3);
    let mut touched = Touched::new(n * n, 3);
    while touched.pixels.len() < 256 {
        let p = ((next() + 0.5) * (n * n) as f64) as usize;
        touched.note(p, &models);
        for k in 0..3 {
            models.add(k, p, next());
        }
    }
    println!(
        "threads,round,arm,total_ms,forward_ms,columns_ms,remaining_ms,subtract_ms,integrate_ms,tiles_ms"
    );
    for threads in [1, 16] {
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(threads)
            .build()
            .unwrap();
        pool.install(|| {
            let mut old = Case::new(n, &beams, 64);
            let mut new = Case::new(n, &beams, 64);
            old.reference(&models, &touched, &residuals);
            new.resync(&models, &touched, &residuals);
            old.assert_same(&new);
            for round in 1..=10 {
                for reference in [round % 2 == 1, round % 2 == 0] {
                    let (arm, case) = if reference {
                        ("reference", &mut old)
                    } else {
                        ("resync", &mut new)
                    };
                    case.state.conv_work.double.spectral_seconds = [0.0; 2];
                    let start = Instant::now();
                    let [sub, sum, tiles] = if reference {
                        case.reference(&models, &touched, &residuals)
                    } else {
                        case.resync(&models, &touched, &residuals);
                        [0.0; 3]
                    };
                    let total = start.elapsed().as_secs_f64();
                    let [fwd, cols] = case.state.conv_work.double.spectral_seconds;
                    let rest = total - fwd - cols - sub - sum - tiles;
                    print!("{threads},{round},{arm}");
                    for v in [total, fwd, cols, rest, sub, sum, tiles] {
                        print!(",{:.3}", 1e3 * v);
                    }
                    println!();
                }
            }
            old.assert_same(&new);
        });
    }
}
