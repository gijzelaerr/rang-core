// SPDX-License-Identifier: MIT
//! A smooth per-baseline model removed from calibrator visibilities before
//! Tricolour flags them (`flag.calibrator_model: smooth`,
//! research/cal-avg-flag.md).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! Tricolour's `polarisation` strategy thresholds the polarised intensity
//! relative to its own noise. On an uncalibrated calibrator the polarised
//! intensity holds Stokes I leaked through the antennas' different X and Y
//! gains, with the bandpass in it; channel averaging lowers the noise and not
//! that structure, so the noise-relative thresholds flag the band. Per
//! baseline and correlation the model here is rank one, `a(t) S(f)`:
//!
//! - `S0(f)`: the median over the scan's unflagged times of the real and of
//!   the imaginary part;
//! - `S(f)`: a centred running median of `S0` over `width` channels (real and
//!   imaginary parts apart; channels without a value are skipped), so that a
//!   feature narrower than half the window stays out of the model;
//! - `a(t)`: per row, the median over unflagged channels of `V / S`, real and
//!   imaginary parts apart.
//!
//! The model is subtracted from every cell of the baseline that is not an
//! exact zero (an exact zero is a cell the averaging left empty, which
//! Tricolour's `flag_nans_zeros` flags) and where the model exists. Medians
//! follow NumPy's: the mean of the two middle values for an even count, in
//! double precision, rounded to float32.
//!
//! Known limits (research/cal-avg-flag.md section 8): the running-median
//! window is truncated, not centred, within `width / 2` channels of the band
//! edges, so the model is biased there; and real and imaginary medians taken
//! apart are exact for a rank-one baseline only while the gain phase does not
//! wind over the scan (1 rad of winding leaves a few per cent of |V|).

use rayon::prelude::*;

/// Median of `values` (NaN-free), in place; NaN for an empty slice.
fn median(values: &mut [f32]) -> f32 {
    let n = values.len();
    if n == 0 {
        return f32::NAN;
    }
    let mid = n / 2;
    let (_, hi, _) = values.select_nth_unstable_by(mid, |a, b| a.total_cmp(b));
    let hi = *hi;
    if n % 2 == 1 {
        return hi;
    }
    let lo = values[..mid]
        .iter()
        .copied()
        .fold(f32::NEG_INFINITY, f32::max);
    ((lo as f64 + hi as f64) * 0.5) as f32
}

/// Centred running median over `width` (odd) of the finite values of `x`.
fn running_median(x: &[f32], width: usize, scratch: &mut Vec<f32>) -> Vec<f32> {
    let h = width / 2;
    let n = x.len();
    (0..n)
        .map(|f| {
            scratch.clear();
            let lo = f.saturating_sub(h);
            let hi = (f + h + 1).min(n);
            scratch.extend(x[lo..hi].iter().copied().filter(|v| v.is_finite()));
            median(scratch)
        })
        .collect()
}

/// Subtract the smooth model in place. `data` is `(row, chan, corr)`
/// complex64 as interleaved float32, `flags` the same cells as bytes;
/// `baseline_index` gives each row's baseline in `0..nbl`. `width` is the
/// running-median window in channels (made odd, at least 1). Returns the
/// number of cells changed.
#[allow(clippy::too_many_arguments)]
pub fn subtract_smooth_model(
    data: &mut [f32],
    flags: &[u8],
    nrow: usize,
    nchan: usize,
    ncorr: usize,
    baseline_index: &[u32],
    nbl: usize,
    width: usize,
) -> Result<usize, String> {
    let cells = nrow
        .checked_mul(nchan)
        .and_then(|v| v.checked_mul(ncorr))
        .ok_or("size overflow")?;
    if data.len() != 2 * cells || flags.len() != cells || baseline_index.len() != nrow {
        return Err("data, flags and baseline_index must match nrow, nchan, ncorr".into());
    }
    if baseline_index.iter().any(|&b| b as usize >= nbl) {
        return Err("baseline_index out of range".into());
    }
    let width = width.max(1) | 1;
    let row_len = nchan * ncorr;
    // Rows of each baseline, in row order.
    let mut rows_of: Vec<Vec<usize>> = vec![Vec::new(); nbl];
    for (r, &b) in baseline_index.iter().enumerate() {
        rows_of[b as usize].push(r);
    }
    // Per baseline: the model of its rows, computed from a read-only view.
    let src: &[f32] = data;
    let models: Vec<Vec<(usize, Vec<f32>)>> = rows_of
        .par_iter()
        .map(|rows| {
            if rows.is_empty() {
                return Vec::new();
            }
            let mut out: Vec<(usize, Vec<f32>)> = rows
                .iter()
                .map(|&r| (r, vec![f32::NAN; 2 * row_len]))
                .collect();
            let mut col_re = Vec::with_capacity(rows.len());
            let mut col_im = Vec::with_capacity(rows.len());
            let mut scratch = Vec::with_capacity(width.max(nchan));
            let mut scratch_im = Vec::with_capacity(nchan);
            let valid = |r: usize, f: usize, c: usize| -> Option<(f32, f32)> {
                let cell = (r * nchan + f) * ncorr + c;
                let (re, im) = (src[2 * cell], src[2 * cell + 1]);
                if flags[cell] != 0 || !re.is_finite() || !im.is_finite() {
                    None
                } else {
                    Some((re, im))
                }
            };
            for c in 0..ncorr {
                let mut s0_re = vec![f32::NAN; nchan];
                let mut s0_im = vec![f32::NAN; nchan];
                for f in 0..nchan {
                    col_re.clear();
                    col_im.clear();
                    for &r in rows {
                        if let Some((re, im)) = valid(r, f, c) {
                            col_re.push(re);
                            col_im.push(im);
                        }
                    }
                    s0_re[f] = median(&mut col_re);
                    s0_im[f] = median(&mut col_im);
                }
                let s_re = running_median(&s0_re, width, &mut scratch);
                let s_im = running_median(&s0_im, width, &mut scratch);
                for (k, &r) in rows.iter().enumerate() {
                    scratch.clear();
                    scratch_im.clear();
                    for f in 0..nchan {
                        let (sr, si) = (s_re[f] as f64, s_im[f] as f64);
                        let den = sr * sr + si * si;
                        if den <= 0.0 || !den.is_finite() {
                            continue;
                        }
                        if let Some((re, im)) = valid(r, f, c) {
                            let (re, im) = (re as f64, im as f64);
                            scratch.push(((re * sr + im * si) / den) as f32);
                            scratch_im.push(((im * sr - re * si) / den) as f32);
                        }
                    }
                    let a_re = median(&mut scratch) as f64;
                    let a_im = median(&mut scratch_im) as f64;
                    let model = &mut out[k].1;
                    for f in 0..nchan {
                        let (sr, si) = (s_re[f] as f64, s_im[f] as f64);
                        let i = 2 * (f * ncorr + c);
                        model[i] = (a_re * sr - a_im * si) as f32;
                        model[i + 1] = (a_re * si + a_im * sr) as f32;
                    }
                }
            }
            out
        })
        .collect();
    let mut changed = 0usize;
    for per_bl in models {
        for (r, model) in per_bl {
            let row = &mut data[2 * r * row_len..2 * (r + 1) * row_len];
            for k in 0..row_len {
                let (mr, mi) = (model[2 * k], model[2 * k + 1]);
                let (re, im) = (row[2 * k], row[2 * k + 1]);
                if !mr.is_finite() || !mi.is_finite() || (re == 0.0 && im == 0.0) {
                    continue;
                }
                row[2 * k] = re - mr;
                row[2 * k + 1] = im - mi;
                changed += 1;
            }
        }
    }
    Ok(changed)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn median_follows_numpy() {
        assert!(median(&mut []).is_nan());
        assert_eq!(median(&mut [3.0, 1.0, 2.0]), 2.0);
        assert_eq!(median(&mut [4.0, 1.0, 3.0, 2.0]), 2.5);
    }

    #[test]
    fn running_median_skips_missing_values() {
        let x = [1.0, f32::NAN, 3.0, 10.0, 5.0];
        let mut s = Vec::new();
        let y = running_median(&x, 3, &mut s);
        assert_eq!(y, vec![1.0, 2.0, 6.5, 5.0, 7.5]);
    }

    /// A rank-one baseline (gain times spectrum, no phase winding) is
    /// removed exactly away from the band edges (truncated window) and from
    /// the channels whose time median a spike or a flagged cell shifts; a
    /// narrow spike stays, flagged-empty zeros stay zero.
    #[test]
    fn rank_one_is_removed_and_a_spike_stays() {
        let (ntime, nchan, ncorr, nbl) = (6usize, 32usize, 1usize, 2usize);
        let nrow = ntime * nbl;
        let mut data = vec![0f32; 2 * nrow * nchan * ncorr];
        let mut flags = vec![0u8; nrow * nchan * ncorr];
        let mut bl = Vec::new();
        for t in 0..ntime {
            for b in 0..nbl {
                let r = t * nbl + b;
                bl.push(b as u32);
                let a = (1.0 + 0.1 * t as f64, 0.05 * t as f64);
                for f in 0..nchan {
                    let s = (2.0 + 0.01 * f as f64 + b as f64, 0.3 - 0.01 * f as f64);
                    let v = (a.0 * s.0 - a.1 * s.1, a.0 * s.1 + a.1 * s.0);
                    data[2 * (r * nchan + f)] = v.0 as f32;
                    data[2 * (r * nchan + f) + 1] = v.1 as f32;
                }
            }
        }
        // a spike on one cell and an empty cell
        let spike = 2 * ((2 * nbl) * nchan + 10);
        data[spike] += 50.0;
        let empty = 2 * ((3 * nbl + 1) * nchan + 20);
        data[empty] = 0.0;
        data[empty + 1] = 0.0;
        flags[empty / 2] = 1;
        let n = subtract_smooth_model(&mut data, &flags, nrow, nchan, ncorr, &bl, nbl, 5).unwrap();
        assert_eq!(n, nrow * nchan * ncorr - 1);
        // Width 5 (h = 2): channels 0, 1, 30 and 31 see a truncated window;
        // the spike (baseline 0, channel 10) and the flagged cell (baseline
        // 1, channel 20) shift their channel's time median, which reaches
        // h channels either side through the running median. Every other
        // cell is exact to rounding, every cell within 0.05.
        let h = 2;
        for (i, v) in data.iter().enumerate() {
            if i == spike {
                assert!((v - 50.0).abs() < 0.1, "spike {v}");
                continue;
            }
            assert!(v.abs() < 0.05, "cell {i}: {v}");
            let (r, f) = (i / 2 / nchan, i / 2 % nchan);
            let near = |c: usize| f + h >= c && f <= c + h;
            let shifted = if r % nbl == 0 { near(10) } else { near(20) };
            if f >= h && f + h < nchan && !shifted {
                assert!(v.abs() < 1e-4, "cell {i} (channel {f}): {v}");
            }
        }
    }
}
