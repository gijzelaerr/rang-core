// SPDX-License-Identifier: MIT
//! The `antenna_outliers` strategy task (issue #186, research/antenna-outliers-186.md):
//! scan-long antenna-local RFI found by comparing each antenna's baselines with the array's,
//! channel by channel.
//!
//! 1. `s[b, c]`: the median over b's unflagged dumps of |w| at channel c (at least
//!    [`MIN_TIMES`] dumps).
//! 2. `r[b, c] = s[b, c] / median_c s[b, ·]`.
//! 3. `z[b, c]`: `r` less its median over the baselines at c, over 1.4826 times their MAD (at
//!    least [`MIN_CHANNEL_BASELINES`] baselines and a MAD above 0).
//! 4. `Z[a, c]`: the median of `z[b, c]` over antenna a's baselines (at least `min_baselines`).
//! 5. `Z[a, c] > nsigma`: every dump of every baseline of a is flagged at c and at
//!    `freq_extend` channels either side.
//!
//! Autocorrelations are left out. Only the flags this returns are new; the caller ORs them in.

use crate::sumthreshold::Window;

/// The fewest unflagged dumps a baseline's channel needs for its median.
pub const MIN_TIMES: usize = 3;
/// The fewest baselines a channel needs for its median and MAD.
pub const MIN_CHANNEL_BASELINES: usize = 6;

/// The task's settings (strategy kwargs).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AntennaOutlierParams {
    pub nsigma: f64,
    pub min_baselines: usize,
    pub freq_extend: usize,
}

impl Default for AntennaOutlierParams {
    fn default() -> Self {
        AntennaOutlierParams {
            nsigma: 5.0,
            min_baselines: 3,
            freq_extend: 0,
        }
    }
}

/// Median of `v` (which is reordered); NaN when empty.
fn median(v: &mut [f64]) -> f64 {
    let n = v.len();
    if n == 0 {
        return f64::NAN;
    }
    let (lower, &mut upper, _) = v.select_nth_unstable_by(n / 2, f64::total_cmp);
    if n % 2 == 1 {
        upper
    } else {
        let low = lower.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        0.5 * (low + upper)
    }
}

/// The new flags (`nbl * ntime * nchan`, the window's order) of one `antenna_outliers` step on
/// `window` with the running `flags`; `baselines` gives each window baseline's antennas.
pub fn antenna_outliers(
    window: &Window,
    flags: &[bool],
    baselines: &[(usize, usize)],
    p: &AntennaOutlierParams,
) -> Vec<bool> {
    let (nbl, ntime, nchan) = (window.nbl, window.ntime, window.nchan);
    let plane = ntime * nchan;
    let mut out = vec![false; window.len()];
    let cross: Vec<usize> = (0..nbl)
        .filter(|&b| baselines[b].0 != baselines[b].1)
        .collect();
    if cross.is_empty() || nchan == 0 || ntime == 0 {
        return out;
    }
    // 1-2: per baseline and channel, the time median, then over the baseline's channel median.
    let mut r = vec![f64::NAN; nbl * nchan];
    let mut col = Vec::with_capacity(ntime);
    let mut spectrum = Vec::with_capacity(nchan);
    for &b in &cross {
        let base = b * plane;
        for c in 0..nchan {
            col.clear();
            for t in 0..ntime {
                let i = base + t * nchan + c;
                if !flags[i] {
                    col.push(f64::from(window.re[i]).hypot(f64::from(window.im[i])));
                }
            }
            if col.len() >= MIN_TIMES {
                r[b * nchan + c] = median(&mut col);
            }
        }
        spectrum.clear();
        spectrum.extend(
            r[b * nchan..(b + 1) * nchan]
                .iter()
                .copied()
                .filter(|v| v.is_finite()),
        );
        let level = median(&mut spectrum);
        for v in &mut r[b * nchan..(b + 1) * nchan] {
            *v = if level > 0.0 { *v / level } else { f64::NAN };
        }
    }
    // 3: per channel, a robust z over the baselines.
    let mut z = vec![f64::NAN; nbl * nchan];
    let mut values = Vec::with_capacity(cross.len());
    let mut deviations = Vec::with_capacity(cross.len());
    for c in 0..nchan {
        values.clear();
        values.extend(
            cross
                .iter()
                .map(|&b| r[b * nchan + c])
                .filter(|v| v.is_finite()),
        );
        if values.len() < MIN_CHANNEL_BASELINES {
            continue;
        }
        let centre = median(&mut values);
        deviations.clear();
        deviations.extend(values.iter().map(|v| (v - centre).abs()));
        let spread = 1.4826 * median(&mut deviations);
        if spread.is_nan() || spread <= 0.0 {
            continue;
        }
        for &b in &cross {
            let v = r[b * nchan + c];
            if v.is_finite() {
                z[b * nchan + c] = (v - centre) / spread;
            }
        }
    }
    // 4-5: per antenna, the median z over its baselines; outliers flag the antenna's baselines.
    let nant = cross
        .iter()
        .map(|&b| baselines[b].0.max(baselines[b].1) + 1)
        .max()
        .unwrap_or(0);
    let mut of_antenna: Vec<Vec<usize>> = vec![Vec::new(); nant];
    for &b in &cross {
        of_antenna[baselines[b].0].push(b);
        of_antenna[baselines[b].1].push(b);
    }
    let mut hit = vec![false; nchan];
    for bls in &of_antenna {
        if bls.len() < p.min_baselines {
            continue;
        }
        hit.fill(false);
        let mut any = false;
        for c in 0..nchan {
            values.clear();
            values.extend(
                bls.iter()
                    .map(|&b| z[b * nchan + c])
                    .filter(|v| v.is_finite()),
            );
            if values.len() < p.min_baselines {
                continue;
            }
            if median(&mut values) > p.nsigma {
                let lo = c.saturating_sub(p.freq_extend);
                let hi = (c + p.freq_extend).min(nchan - 1);
                hit[lo..=hi].fill(true);
                any = true;
            }
        }
        if !any {
            continue;
        }
        for &b in bls {
            for t in 0..ntime {
                let row = &mut out[b * plane + t * nchan..b * plane + (t + 1) * nchan];
                for (o, &h) in row.iter_mut().zip(&hit) {
                    *o |= h;
                }
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A deterministic noise source (xorshift), uniform in [-1, 1).
    struct Noise(u64);

    impl Noise {
        fn next(&mut self) -> f32 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            (self.0 >> 40) as f32 / (1u64 << 23) as f32 - 1.0
        }
    }

    fn setup(nant: usize, ntime: usize, nchan: usize) -> (Window, Vec<(usize, usize)>) {
        let mut baselines = Vec::new();
        for a in 0..nant {
            for b in a..nant {
                baselines.push((a, b));
            }
        }
        let nbl = baselines.len();
        let mut noise = Noise(186);
        let n = nbl * ntime * nchan;
        let re = (0..n).map(|_| noise.next()).collect();
        let im = (0..n).map(|_| noise.next()).collect();
        (
            Window {
                nbl,
                ntime,
                nchan,
                re,
                im,
            },
            baselines,
        )
    }

    #[test]
    fn flags_the_antenna_with_scan_long_rfi_and_nothing_else() {
        let (nant, ntime, nchan) = (12, 20, 40);
        let (mut w, bls) = setup(nant, ntime, nchan);
        let plane = ntime * nchan;
        // Antenna 5, channels 10..20, every dump, on all its cross baselines: twice the noise.
        // Baseline (2, 7) alone at channels 30..33: an outlier on one baseline only.
        for (b, &(a1, a2)) in bls.iter().enumerate() {
            for t in 0..ntime {
                for c in 0..nchan {
                    let i = b * plane + t * nchan + c;
                    if a1 != a2 && (a1 == 5 || a2 == 5) && (10..20).contains(&c) {
                        w.re[i] *= 3.0;
                        w.im[i] *= 3.0;
                    }
                    if (a1, a2) == (2, 7) && (30..33).contains(&c) {
                        w.re[i] *= 10.0;
                    }
                }
            }
        }
        let flags = vec![false; w.len()];
        let p = AntennaOutlierParams::default();
        let out = antenna_outliers(&w, &flags, &bls, &p);
        for (b, &(a1, a2)) in bls.iter().enumerate() {
            let on = a1 != a2 && (a1 == 5 || a2 == 5);
            for t in 0..ntime {
                for c in 0..nchan {
                    let want = on && (10..20).contains(&c);
                    assert_eq!(
                        out[b * plane + t * nchan + c],
                        want,
                        "bl {a1}-{a2} t {t} c {c}"
                    );
                }
            }
        }
        // freq_extend widens the band by one channel each side.
        let wide = antenna_outliers(
            &w,
            &flags,
            &bls,
            &AntennaOutlierParams {
                freq_extend: 1,
                ..p
            },
        );
        let b = bls.iter().position(|&x| x == (0, 5)).unwrap();
        let row = &wide[b * plane..b * plane + nchan];
        assert!(row[9] && row[20] && !row[8] && !row[21]);
        // Flagged dumps are left out of the medians: with the antenna's band flagged at every
        // dump, nothing is found.
        let mut flagged = flags.clone();
        for (f, o) in flagged.iter_mut().zip(&out) {
            *f |= *o;
        }
        assert!(!antenna_outliers(&w, &flagged, &bls, &p).iter().any(|&f| f));
    }

    #[test]
    fn noise_alone_flags_nothing() {
        let (w, bls) = setup(16, 30, 64);
        let out = antenna_outliers(&w, &vec![false; w.len()], &bls, &Default::default());
        assert!(!out.iter().any(|&f| f));
    }
}
