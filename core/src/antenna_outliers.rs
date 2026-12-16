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

use rayon::prelude::*;

use crate::sumthreshold::Window;

/// The fewest unflagged dumps a baseline's channel needs for its median.
pub const MIN_TIMES: usize = 3;
/// The fewest baselines a channel needs for its median and MAD.
pub const MIN_CHANNEL_BASELINES: usize = 6;
/// Channels accumulated together when scanning a baseline's time rows so the
/// working set (`CHAN_TILE * ntime * 8` bytes) stays in L1/L2 cache while
/// `window.re`, `window.im`, and `flags` stream row-sequentially.
const CHAN_TILE: usize = 32;
/// Tile side of the `[ncross, nchan] -> [nchan, ncross]` matrix transpose.
const TRANSPOSE_TILE: usize = 32;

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

/// Exact `f64::from(r).hypot(f64::from(i))`, avoiding libm `hypot` when
/// `i == 0.0` and `r` is not NaN (`core_flag` polarised-intensity windows
/// store `im = 0.0` everywhere).
#[inline(always)]
fn mag_f64(r: f32, i: f32) -> f64 {
    if i == 0.0 && !r.is_nan() {
        f64::from(r.abs())
    } else {
        f64::from(r).hypot(f64::from(i))
    }
}

/// Cache-tiled transpose of `src` (`rows x cols` row-major) into `dst`
/// (`cols x rows` row-major), parallelised over output row slabs.
fn transpose_f64(src: &[f64], rows: usize, cols: usize, dst: &mut [f64]) {
    dst.par_chunks_mut(TRANSPOSE_TILE * rows)
        .enumerate()
        .for_each(|(c_blk, dst_slab)| {
            let c0 = c_blk * TRANSPOSE_TILE;
            let c_len = (cols - c0).min(TRANSPOSE_TILE);
            for r0 in (0..rows).step_by(TRANSPOSE_TILE) {
                let r_end = (r0 + TRANSPOSE_TILE).min(rows);
                for r in r0..r_end {
                    let src_row = &src[r * cols + c0..r * cols + c0 + c_len];
                    for (dc, &val) in src_row.iter().enumerate() {
                        dst_slab[dc * rows + r] = val;
                    }
                }
            }
        });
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
    let ncross = cross.len();
    if ncross == 0 || nchan == 0 || ntime == 0 {
        return out;
    }
    // 1-2: per cross baseline and channel, the time median in channel tiles,
    // divided by the baseline's channel median, in parallel over baselines.
    let mut r_by_bl = vec![f64::NAN; ncross * nchan];
    r_by_bl.par_chunks_mut(nchan).enumerate().for_each_init(
        || (vec![0.0f64; CHAN_TILE * ntime], Vec::with_capacity(nchan)),
        |(cols, spectrum), (bi, r_row)| {
            let b = cross[bi];
            let base = b * plane;
            let re_b = &window.re[base..base + plane];
            let im_b = &window.im[base..base + plane];
            let fl_b = &flags[base..base + plane];
            for c0 in (0..nchan).step_by(CHAN_TILE) {
                let tile_w = (nchan - c0).min(CHAN_TILE);
                let mut counts = [0usize; CHAN_TILE];
                for t in 0..ntime {
                    let off = t * nchan + c0;
                    let fl_t = &fl_b[off..off + tile_w];
                    let re_t = &re_b[off..off + tile_w];
                    let im_t = &im_b[off..off + tile_w];
                    for k in 0..tile_w {
                        if !fl_t[k] && !re_t[k].is_nan() && !im_t[k].is_nan() {
                            let n = counts[k];
                            cols[k * ntime + n] = mag_f64(re_t[k], im_t[k]);
                            counts[k] = n + 1;
                        }
                    }
                }
                for (k, &n) in counts[..tile_w].iter().enumerate() {
                    if n >= MIN_TIMES {
                        r_row[c0 + k] = median(&mut cols[k * ntime..k * ntime + n]);
                    }
                }
            }
            spectrum.clear();
            spectrum.extend(r_row.iter().copied().filter(|v| v.is_finite()));
            let level = median(spectrum);
            for v in r_row.iter_mut() {
                *v = if level > 0.0 { *v / level } else { f64::NAN };
            }
        },
    );

    // Transpose `r` from `[ncross, nchan]` to `[nchan, ncross]` so Step 3 and
    // Step 4 read contiguous per-channel baseline slices.
    let mut r_by_ch = vec![f64::NAN; nchan * ncross];
    transpose_f64(&r_by_bl, ncross, nchan, &mut r_by_ch);
    drop(r_by_bl);

    // 3: per channel, a robust z over the cross baselines, in parallel over channels.
    let mut z_by_ch = vec![f64::NAN; nchan * ncross];
    z_by_ch
        .par_chunks_mut(ncross)
        .zip(r_by_ch.par_chunks(ncross))
        .for_each_init(
            || (Vec::with_capacity(ncross), Vec::with_capacity(ncross)),
            |(values, deviations), (z_ch, r_ch)| {
                values.clear();
                values.extend(r_ch.iter().copied().filter(|v| v.is_finite()));
                if values.len() < MIN_CHANNEL_BASELINES {
                    return;
                }
                let centre = median(values);
                deviations.clear();
                deviations.extend(values.iter().map(|v| (v - centre).abs()));
                let spread = 1.4826 * median(deviations);
                if spread.is_nan() || spread <= 0.0 {
                    return;
                }
                for (z_val, &v) in z_ch.iter_mut().zip(r_ch) {
                    if v.is_finite() {
                        *z_val = (v - centre) / spread;
                    }
                }
            },
        );
    drop(r_by_ch);

    // 4: per antenna, the median z over its cross baselines, in parallel over antennas.
    let nant = cross
        .iter()
        .map(|&b| baselines[b].0.max(baselines[b].1) + 1)
        .max()
        .unwrap_or(0);
    let mut of_antenna: Vec<Vec<usize>> = vec![Vec::new(); nant];
    for (bi, &b) in cross.iter().enumerate() {
        of_antenna[baselines[b].0].push(bi);
        of_antenna[baselines[b].1].push(bi);
    }
    let ant_hits: Vec<Option<Vec<bool>>> = of_antenna
        .par_iter()
        .map(|bls| {
            if bls.len() < p.min_baselines {
                return None;
            }
            let mut hit = vec![false; nchan];
            let mut values = Vec::with_capacity(bls.len());
            let mut any = false;
            for c in 0..nchan {
                let z_ch = &z_by_ch[c * ncross..(c + 1) * ncross];
                values.clear();
                values.extend(bls.iter().map(|&bi| z_ch[bi]).filter(|v| v.is_finite()));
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
            any.then_some(hit)
        })
        .collect();

    // 5: write the OR of each cross baseline's two antennas' channel masks across its dumps.
    if ant_hits.iter().any(Option::is_some) {
        out.par_chunks_mut(plane)
            .enumerate()
            .for_each(|(b, out_b)| {
                let (a1, a2) = baselines[b];
                if a1 == a2 {
                    return;
                }
                let h1 = ant_hits.get(a1).and_then(Option::as_deref);
                let h2 = ant_hits.get(a2).and_then(Option::as_deref);
                match (h1, h2) {
                    (None, None) => {}
                    (Some(h), None) | (None, Some(h)) => {
                        for row in out_b.chunks_exact_mut(nchan) {
                            row.copy_from_slice(h);
                        }
                    }
                    (Some(h1), Some(h2)) => {
                        let combined: Vec<bool> =
                            h1.iter().zip(h2).map(|(&x, &y)| x || y).collect();
                        for row in out_b.chunks_exact_mut(nchan) {
                            row.copy_from_slice(&combined);
                        }
                    }
                }
            });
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

    /// The pre-speedup serial implementation on `main`, kept verbatim as the
    /// bit-identity oracle.
    fn antenna_outliers_reference(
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
        let mut r = vec![f64::NAN; nbl * nchan];
        let mut col = Vec::with_capacity(ntime);
        let mut spectrum = Vec::with_capacity(nchan);
        for &b in &cross {
            let base = b * plane;
            for c in 0..nchan {
                col.clear();
                for t in 0..ntime {
                    let i = base + t * nchan + c;
                    if !flags[i] && !window.re[i].is_nan() && !window.im[i].is_nan() {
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

    #[test]
    fn mag_f64_matches_hypot_bit_for_bit() {
        let specials = [
            0.0f32,
            -0.0,
            f32::from_bits(1),
            f32::from_bits(0x8000_0001),
            f32::MIN_POSITIVE,
            -f32::MIN_POSITIVE,
            1.0,
            -1.0,
            42.125,
            -999.75,
            f32::MAX,
            f32::MIN,
            f32::INFINITY,
            f32::NEG_INFINITY,
            f32::NAN,
            f32::from_bits(0x7fc0_1234),
            f32::from_bits(0xffc0_5678),
        ];
        for &r in &specials {
            for &i in &specials {
                assert_eq!(
                    mag_f64(r, i).to_bits(),
                    f64::from(r).hypot(f64::from(i)).to_bits(),
                    "({r:?}, {i:?})"
                );
            }
        }
        let mut noise = Noise(9_186);
        for _ in 0..512 {
            let r = noise.next() * 100.0;
            let i = noise.next() * 100.0;
            for im in [0.0f32, -0.0, i] {
                assert_eq!(
                    mag_f64(r, im).to_bits(),
                    f64::from(r).hypot(f64::from(im)).to_bits()
                );
            }
        }
    }

    #[test]
    fn parallel_tiled_transposed_matches_reference_across_shapes_threads_and_nans() {
        for &(nant, ntime, nchan) in &[
            (8usize, 7usize, 1usize),
            (10, 15, 31),
            (10, 16, 32),
            (11, 19, 33),
            (14, 24, 97),
        ] {
            let (mut complex, bls) = setup(nant, ntime, nchan);
            let plane = ntime * nchan;
            // Inject two outlier antennas (so their shared baseline tests the
            // `(Some(h1), Some(h2))` combine branch), plus sparse flags and
            // unflagged NaNs/Infs.
            for (b, &(a1, a2)) in bls.iter().enumerate() {
                for t in 0..ntime {
                    for c in 0..nchan {
                        let i = b * plane + t * nchan + c;
                        if a1 != a2 && (a1 == 2 || a2 == 2) && c % 7 == 1 {
                            complex.re[i] *= 4.0;
                            complex.im[i] *= 4.0;
                        }
                        if a1 != a2 && (a1 == 5 || a2 == 5) && c % 5 == 0 {
                            complex.re[i] *= 5.0;
                            complex.im[i] *= 5.0;
                        }
                    }
                }
            }
            if complex.len() > 23 {
                complex.re[7] = f32::NAN;
                complex.im[13] = f32::NAN;
                complex.re[23] = f32::INFINITY;
            }
            let polarised = Window {
                nbl: complex.nbl,
                ntime,
                nchan,
                re: complex.re.iter().map(|v| v.abs()).collect(),
                im: vec![0.0; complex.len()],
            };
            let mut rng = Noise((nant * 37 + ntime * 11 + nchan) as u64);
            let flags: Vec<bool> = (0..complex.len()).map(|_| rng.next() > 0.7).collect();
            for (w_idx, win) in [&polarised, &complex].into_iter().enumerate() {
                for &ext in &[0usize, 2] {
                    let p = AntennaOutlierParams {
                        nsigma: 4.0,
                        min_baselines: 3,
                        freq_extend: ext,
                    };
                    let want = antenna_outliers_reference(win, &flags, &bls, &p);
                    for threads in [1, 2, 7] {
                        let pool = rayon::ThreadPoolBuilder::new()
                            .num_threads(threads)
                            .build()
                            .expect("thread pool");
                        let got = pool.install(|| antenna_outliers(win, &flags, &bls, &p));
                        assert_eq!(
                            got, want,
                            "shape {nant}x{ntime}x{nchan} w {w_idx} ext {ext} threads {threads}"
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn unflagged_nans_are_treated_as_missing() {
        let (nant, ntime, nchan) = (12usize, 12usize, 32usize);
        let (mut w, bls) = setup(nant, ntime, nchan);
        let plane = ntime * nchan;
        // Put unflagged NaNs on 6 of 12 dumps of every cross baseline of
        // antenna 3 at channel 7 (enough to pull an ordered-above-+inf median
        // to NaN or inflate a 5-of-12 dump median into a false outlier), and
        // on 10 of 12 dumps at channel 9 (leaving only 2 finite dumps < MIN_TIMES = 3,
        // even if those 2 finite dumps are huge).
        for (b, &(a1, a2)) in bls.iter().enumerate() {
            if a1 == a2 || (a1 != 3 && a2 != 3) {
                continue;
            }
            for t in 0..5 {
                w.re[b * plane + t * nchan + 7] = f32::NAN;
            }
            // High finite value on 1 dump at channel 7 that an upward-shifted
            // rank would promote toward the median if NaNs entered `col`.
            w.re[b * plane + 5 * nchan + 7] = 500.0;
            for t in 0..10 {
                w.im[b * plane + t * nchan + 9] = f32::NAN;
            }
            for t in 10..12 {
                w.re[b * plane + t * nchan + 9] = 500.0;
            }
        }
        let flags = vec![false; w.len()];
        let flags_nan_marked: Vec<bool> = (0..w.len())
            .map(|i| flags[i] || w.re[i].is_nan() || w.im[i].is_nan())
            .collect();
        let p = AntennaOutlierParams::default();
        let got = antenna_outliers(&w, &flags, &bls, &p);
        let want = antenna_outliers(&w, &flags_nan_marked, &bls, &p);
        assert_eq!(got, want);
        assert!(
            !got.iter().any(|&f| f),
            "missing NaNs and < MIN_TIMES finite dumps must not trigger false outliers"
        );
    }
}
