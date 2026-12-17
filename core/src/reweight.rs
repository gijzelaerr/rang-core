// SPDX-License-Identifier: GPL-3.0-or-later
// Follows CASA statwt's rules as read in casa6's source (LGPL-2.0-or-later);
// casadocs' statwt page states the same rules (research/mit-relicense-audit.md,
// update 2026-11-26).
//! Empirical visibility variances per block (issue #55, research/apply-reweight.md):
//! the statistics of a statwt-like re-weighting stage. For every block of one
//! group of rows (a baseline within a time block) and `chanbin` channels, the
//! variance of the real and of the imaginary parts of the valid samples, and their
//! mean, `(var_re + var_im) / 2`, as CASA's `statwt` computes it
//! (`StatWtVarianceAndWeightCalculator::computeVariance`, divisor N). `Classic` is
//! statwt's estimator; `Mad` the Gaussian-scaled median absolute deviation,
//! `(1.4826 MAD)^2`, robust to RFI residue; `Clipped` (issue #48,
//! `research/weights-48.md`) an iteratively clipped variance of the complex
//! samples with the exact truncation factor of a circular Gaussian: as efficient
//! as `Classic` on Gaussian noise, and outliers above 3 sigma in amplitude
//! removed whole.

use rayon::prelude::*;

/// The estimator of a block's variance.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Statistic {
    Classic,
    Mad,
    Clipped,
}

/// MAD to standard deviation for Gaussian data.
pub const MAD_SCALE: f64 = 1.4826;

/// `Clipped`'s threshold on `u = |z - m|^2 / (2 v)`, which is Exp(1) for a
/// circular complex Gaussian of per-part variance `v`: 9, 3 sigma in amplitude.
pub const CLIP: f64 = 9.0;
/// `Clipped`'s most passes.
pub const CLIP_PASSES: usize = 20;

/// `E[u | u <= c]` for `u ~ Exp(1)`: `1 - c e^-c / (1 - e^-c)`, the factor by
/// which a mean of `u` over the kept samples underestimates 1.
pub fn truncation_factor(c: f64) -> f64 {
    let e = (-c).exp();
    1.0 - c * e / (1.0 - e)
}

#[derive(Default)]
struct Scratch {
    zr: Vec<f64>,
    zi: Vec<f64>,
    dev: Vec<f64>,
    keep: Vec<bool>,
}

#[derive(Default)]
struct WorkerScratch {
    re: Vec<f64>,
    im: Vec<f64>,
    stats: Scratch,
}

/// The clipped variance (per part) of the samples `(re, im)`: start from the
/// per-part medians and the MAD variance; keep `u <= CLIP`; the centre is the
/// kept samples' mean and the variance their mean `|z - m|^2 / 2` divided by
/// `truncation_factor(CLIP)`; repeat until the kept set does not change (at
/// most `CLIP_PASSES`). Falls back to `classic` when the MAD is 0 or fewer
/// than two samples are kept.
fn clipped_with_scratch(re: &mut [f64], im: &mut [f64], scratch: &mut Scratch) -> f64 {
    let n = re.len();
    scratch.zr.clear();
    scratch.zr.extend_from_slice(re);
    scratch.zi.clear();
    scratch.zi.extend_from_slice(im);
    let mut mr = median(re);
    let mut mi = median(im);
    let mut v = 0.5
        * (mad_from_median(re, mr, &mut scratch.dev) + mad_from_median(im, mi, &mut scratch.dev));
    if v.is_nan() || v <= 0.0 {
        return 0.5 * (classic(&scratch.zr) + classic(&scratch.zi));
    }
    let k = truncation_factor(CLIP);
    scratch.keep.clear();
    scratch.keep.resize(n, false);
    for pass in 0..CLIP_PASSES {
        let limit = CLIP * 2.0 * v;
        let mut changed = false;
        let mut kept = 0usize;
        for i in 0..n {
            let (dr, di) = (scratch.zr[i] - mr, scratch.zi[i] - mi);
            let k_i = dr * dr + di * di <= limit;
            changed |= k_i != scratch.keep[i];
            scratch.keep[i] = k_i;
            kept += k_i as usize;
        }
        if kept < 2 {
            return 0.5 * (classic(&scratch.zr) + classic(&scratch.zi));
        }
        if pass > 0 && !changed {
            break;
        }
        let nk = kept as f64;
        let (mut sr, mut si) = (0.0, 0.0);
        for i in 0..n {
            if scratch.keep[i] {
                sr += scratch.zr[i];
                si += scratch.zi[i];
            }
        }
        mr = sr / nk;
        mi = si / nk;
        let mut ss = 0.0;
        for i in 0..n {
            if scratch.keep[i] {
                let (dr, di) = (scratch.zr[i] - mr, scratch.zi[i] - mi);
                ss += dr * dr + di * di;
            }
        }
        v = ss / (2.0 * nk) / k;
        if v.is_nan() || v <= 0.0 {
            return 0.5 * (classic(&scratch.zr) + classic(&scratch.zi));
        }
    }
    v
}

fn classic(x: &[f64]) -> f64 {
    let n = x.len() as f64;
    let mean = x.iter().sum::<f64>() / n;
    x.iter().map(|v| (v - mean) * (v - mean)).sum::<f64>() / n
}

fn median(x: &mut [f64]) -> f64 {
    let n = x.len();
    let mid = n / 2;
    let (lo, &mut hi, _) = x.select_nth_unstable_by(mid, |a, b| a.total_cmp(b));
    if n % 2 == 1 {
        hi
    } else {
        let prev = lo
            .iter()
            .copied()
            .max_by(|a, b| a.total_cmp(b))
            .expect("even non-empty slice has lower half");
        0.5 * (prev + hi)
    }
}

fn mad_from_median(x: &[f64], m: f64, dev: &mut Vec<f64>) -> f64 {
    dev.clear();
    dev.extend(x.iter().map(|&v| (v - m).abs()));
    let s = MAD_SCALE * median(dev);
    s * s
}

fn mad_with_scratch(x: &mut [f64], dev: &mut Vec<f64>) -> f64 {
    let m = median(x);
    mad_from_median(x, m, dev)
}

fn block_variance_finite(
    re: &mut [f64],
    im: &mut [f64],
    statistic: Statistic,
    scratch: &mut Scratch,
) -> Option<f64> {
    if re.is_empty() {
        return None;
    }
    let (vr, vi) = match statistic {
        Statistic::Classic => (classic(re), classic(im)),
        Statistic::Mad => (
            mad_with_scratch(re, &mut scratch.dev),
            mad_with_scratch(im, &mut scratch.dev),
        ),
        Statistic::Clipped => return Some(clipped_with_scratch(re, im, scratch)),
    };
    Some(0.5 * (vr + vi))
}

/// One block's variance from its real and imaginary samples (`None` for none).
pub fn block_variance(re: &mut [f64], im: &mut [f64], statistic: Statistic) -> Option<f64> {
    let n = re.len().min(im.len());
    let mut k = 0usize;
    for i in 0..n {
        if re[i].is_finite() && im[i].is_finite() {
            if k != i {
                re[k] = re[i];
                im[k] = im[i];
            }
            k += 1;
        }
    }
    if k == 0 {
        return None;
    }
    let mut scratch = Scratch::default();
    block_variance_finite(&mut re[..k], &mut im[..k], statistic, &mut scratch)
}

/// Per group and channel block, the variance and the number of valid samples.
///
/// `values` holds `nrow * nchan` complex values as interleaved `f32` pairs,
/// `valid` `nrow * nchan` flags (nonzero: use the sample), `group` the block
/// group of each row (`< ngroup`). Blocks are `chanbin` channels from channel 0
/// (the last one shorter when `nchan` is not a multiple). A block with fewer than
/// `minsamp` valid samples gets variance NaN. Returns `(variance, count)`, each
/// `ngroup * nblock` in group-major order. Deterministic at every thread count:
/// each block's samples are taken in row then channel order.
#[allow(clippy::too_many_arguments)]
pub fn variances(
    values: &[f32],
    valid: &[u8],
    group: &[u32],
    ngroup: usize,
    nchan: usize,
    chanbin: usize,
    statistic: Statistic,
    minsamp: usize,
) -> Result<(Vec<f64>, Vec<u64>), &'static str> {
    let nrow = group.len();
    if chanbin == 0 {
        return Err("chanbin must be at least 1");
    }
    if values.len() != 2 * nrow * nchan || valid.len() != nrow * nchan {
        return Err("values must be nrow * nchan complex and valid nrow * nchan");
    }
    if group.iter().any(|&g| g as usize >= ngroup) {
        return Err("a group index is out of range");
    }
    let nblock = nchan.div_ceil(chanbin);
    if ngroup == 0 || nblock == 0 {
        return Ok((Vec::new(), Vec::new()));
    }
    let mut offsets = vec![0usize; ngroup + 1];
    for &g in group {
        offsets[g as usize + 1] += 1;
    }
    for g in 0..ngroup {
        offsets[g + 1] += offsets[g];
    }
    let mut cursor = offsets[..ngroup].to_vec();
    let mut flat_rows = vec![0usize; nrow];
    for (r, &g) in group.iter().enumerate() {
        let pos = &mut cursor[g as usize];
        flat_rows[*pos] = r;
        *pos += 1;
    }
    drop(cursor);
    let min_needed = minsamp.max(1);
    let mut var = vec![f64::NAN; ngroup * nblock];
    let mut count = vec![0u64; ngroup * nblock];
    var.par_chunks_mut(nblock)
        .zip(count.par_chunks_mut(nblock))
        .enumerate()
        .for_each_init(WorkerScratch::default, |ws, (g, (var_g, count_g))| {
            let rs = &flat_rows[offsets[g]..offsets[g + 1]];
            for b in 0..nblock {
                ws.re.clear();
                ws.im.clear();
                let (c0, c1) = (b * chanbin, ((b + 1) * chanbin).min(nchan));
                for &r in rs {
                    let row_base = r * nchan;
                    for c in c0..c1 {
                        let cell = row_base + c;
                        if valid[cell] != 0 {
                            let rv = values[2 * cell];
                            let iv = values[2 * cell + 1];
                            if rv.is_finite() && iv.is_finite() {
                                ws.re.push(rv as f64);
                                ws.im.push(iv as f64);
                            }
                        }
                    }
                }
                count_g[b] = ws.re.len() as u64;
                if ws.re.len() >= min_needed
                    && let Some(v) =
                        block_variance_finite(&mut ws.re, &mut ws.im, statistic, &mut ws.stats)
                {
                    var_g[b] = v;
                }
            }
        });
    Ok((var, count))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classic_is_the_population_variance_of_each_part_averaged() {
        let mut re = vec![1.0, 2.0, 3.0, 4.0];
        let mut im = vec![0.0, 0.0, 2.0, 2.0];
        let v = block_variance(&mut re, &mut im, Statistic::Classic).unwrap();
        assert!((v - 0.5 * (1.25 + 1.0)).abs() < 1e-15);
    }

    #[test]
    fn mad_ignores_an_outlier() {
        let mut re: Vec<f64> = (0..101).map(|i| ((i as f64) * 0.618).sin()).collect();
        let mut im = re.clone();
        let clean = block_variance(&mut re.clone(), &mut im.clone(), Statistic::Mad).unwrap();
        re[7] = 1e6;
        im[7] = -1e6;
        let dirty = block_variance(&mut re, &mut im, Statistic::Mad).unwrap();
        assert!((dirty / clean - 1.0).abs() < 0.1, "{clean} {dirty}");
    }

    /// A deterministic standard normal stream (Box-Muller on an LCG).
    fn normals(n: usize, seed: u64) -> Vec<f64> {
        let mut x = seed;
        let mut u = || {
            x = x
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            ((x >> 11) as f64 + 0.5) / (1u64 << 53) as f64
        };
        (0..n)
            .map(|_| (-2.0 * u().ln()).sqrt() * (2.0 * std::f64::consts::PI * u()).cos())
            .collect()
    }

    #[test]
    fn truncation_factor_matches_the_exponential_mean() {
        // E[u | u <= 9] by quadrature of u e^-u on [0, 9], over P(u <= 9).
        let (c, m) = (9.0f64, 200_000);
        let h = c / m as f64;
        let mut num = 0.0;
        for i in 0..m {
            let u = (i as f64 + 0.5) * h;
            num += u * (-u).exp() * h;
        }
        let expected = num / (1.0 - (-c).exp());
        assert!((truncation_factor(c) - expected).abs() < 1e-9);
        assert!((truncation_factor(CLIP) - 0.998_890).abs() < 1e-6);
    }

    #[test]
    fn clipped_is_unbiased_on_gaussian_noise_and_ignores_large_outliers() {
        let n = 200_000;
        let (mut re, mut im) = (normals(n, 1), normals(n, 2));
        for v in re.iter_mut().chain(im.iter_mut()) {
            *v *= 2.0; // per-part variance 4
        }
        let clean = block_variance(&mut re.clone(), &mut im.clone(), Statistic::Clipped).unwrap();
        let classic = block_variance(&mut re.clone(), &mut im.clone(), Statistic::Classic).unwrap();
        assert!((clean / 4.0 - 1.0).abs() < 0.01, "{clean}");
        assert!((clean / classic - 1.0).abs() < 0.002, "{clean} {classic}");
        for i in (0..n).step_by(100) {
            re[i] = 200.0; // 1 % of samples at 100 sigma
            im[i] = -200.0;
        }
        let dirty = block_variance(&mut re, &mut im, Statistic::Clipped).unwrap();
        assert!((dirty / clean - 1.0).abs() < 0.002, "{clean} {dirty}");
    }

    #[test]
    fn clipped_falls_back_to_classic_when_the_mad_is_zero() {
        let mut re = vec![1.0, 1.0, 1.0, 5.0];
        let mut im = vec![0.0; 4];
        let v = block_variance(&mut re.clone(), &mut im.clone(), Statistic::Clipped).unwrap();
        let c = block_variance(&mut re, &mut im, Statistic::Classic).unwrap();
        assert_eq!(v.to_bits(), c.to_bits());
    }

    #[test]
    fn blocks_groups_minsamp_and_threads() {
        let (nrow, nchan) = (6, 5);
        let values: Vec<f32> = (0..2 * nrow * nchan)
            .map(|i| ((i * 37 % 11) as f32) - 5.0)
            .collect();
        let mut valid = vec![1u8; nrow * nchan];
        valid[3] = 0;
        let group = vec![0, 1, 0, 1, 0, 1];
        let (var, count) =
            variances(&values, &valid, &group, 2, nchan, 2, Statistic::Classic, 2).unwrap();
        assert_eq!(var.len(), 2 * 3);
        assert_eq!(count, vec![6, 5, 3, 6, 6, 3]);
        let (strict, _) =
            variances(&values, &valid, &group, 2, nchan, 2, Statistic::Classic, 4).unwrap();
        assert!(strict[2].is_nan() && strict[5].is_nan() && !strict[0].is_nan());
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(1)
            .build()
            .unwrap();
        let (one, _) = pool.install(|| {
            variances(&values, &valid, &group, 2, nchan, 2, Statistic::Mad, 1).unwrap()
        });
        let (many, _) = variances(&values, &valid, &group, 2, nchan, 2, Statistic::Mad, 1).unwrap();
        assert_eq!(
            one.iter().map(|v| v.to_bits()).collect::<Vec<_>>(),
            many.iter().map(|v| v.to_bits()).collect::<Vec<_>>()
        );
        assert!(
            variances(
                &values,
                &valid,
                &[0, 2, 0, 0, 0, 0],
                2,
                nchan,
                2,
                Statistic::Mad,
                1
            )
            .is_err()
        );
    }

    #[test]
    fn nonfinite_unflagged_samples_are_ignored() {
        let mut values = vec![1.0f32, 0.0, 2.0, 0.0, 3.0, 0.0, 4.0, 0.0];
        let valid_clean = vec![1u8, 1, 1, 0];
        let mut values_nan = values.clone();
        values_nan[6] = f32::NAN;
        let valid_all = vec![1u8; 4];
        for stat in [Statistic::Classic, Statistic::Mad, Statistic::Clipped] {
            let (vc, cc) = variances(&values, &valid_clean, &[0], 1, 4, 4, stat, 1).unwrap();
            let (vn, cn) = variances(&values_nan, &valid_all, &[0], 1, 4, 4, stat, 1).unwrap();
            assert_eq!(cc, cn);
            assert_eq!(vc[0].to_bits(), vn[0].to_bits());
        }
        values.fill(f32::INFINITY);
        let (vi, ci) =
            variances(&values, &valid_all, &[0], 1, 4, 4, Statistic::Classic, 1).unwrap();
        assert_eq!(ci, vec![0]);
        assert!(vi[0].is_nan());
    }
}
