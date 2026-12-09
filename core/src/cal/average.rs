// SPDX-License-Identifier: MIT
//! The weighted sums of CASA's time pre-averaging (task E2,
//! `calibrate.average_time`; `rang.cal_chunks._load_averaged`), for one
//! block of source rows: research/run-speed.md H2.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! The arithmetic is NumPy's of the Python path, operation for operation, so
//! the sums are bit for bit those it gave: a cell is used when neither it nor
//! its row is flagged; `w` is its weight (as f64) or 0; `w d` is NumPy's
//! complex product of `w + 0i` and `d` (or 0): `(w d_r - 0 d_i, w d_i + 0
//! d_r)`; per target, the block's rows (in their order, a stable sort) are
//! reduced as `np.add.reduceat` reduces a segment: the first value plus
//! NumPy's pairwise sum of the rest (`pairwise_real`, `pairwise_complex`;
//! checked against NumPy 2.5 for every segment length to 80 and several
//! larger), and that partial sum is added to the running sum
//! (`sum[targets] += partial`). The targets
//! run in parallel; each one's order is fixed, so the thread count changes
//! no bit.

use rayon::prelude::*;

/// One block of `nrow` source rows of `ncell` cells (channels × correlations).
pub struct Block<'a> {
    pub nrow: usize,
    pub ncell: usize,
    /// complex64 as f32 pairs, `2 nrow ncell`; None: no data summed.
    pub data: Option<&'a [f32]>,
    /// complex64 as f32 pairs, `2 nrow ncell`.
    pub model: &'a [f32],
    /// `nrow ncell`.
    pub weights: &'a [f32],
    /// `nrow ncell`, non-zero flagged.
    pub flag: &'a [u8],
    /// `nrow`, non-zero: the row contributes nothing.
    pub skip: &'a [u8],
    /// `nrow`: each row's target (averaged row) in `0..ntarget`.
    pub target: &'a [i64],
}

/// The running sums of `ntarget` averaged rows.
pub struct Sums<'a> {
    pub ntarget: usize,
    /// `ntarget ncell`.
    pub sw: &'a mut [f64],
    /// complex128 as f64 pairs, `2 ntarget ncell`; None with no data.
    pub swd: Option<&'a mut [f64]>,
    /// complex128 as f64 pairs, `2 ntarget ncell`.
    pub swm: &'a mut [f64],
}

fn check(b: &Block, s: &Sums) -> Result<(), String> {
    let cells = b.nrow * b.ncell;
    let out = s.ntarget * b.ncell;
    let bad =
        |what: &str, got: usize, want: usize| Err(format!("{what} holds {got} values, not {want}"));
    if let Some(d) = b.data
        && d.len() != 2 * cells
    {
        return bad("data", d.len(), 2 * cells);
    }
    if b.model.len() != 2 * cells {
        return bad("model", b.model.len(), 2 * cells);
    }
    if b.weights.len() != cells {
        return bad("weights", b.weights.len(), cells);
    }
    if b.flag.len() != cells {
        return bad("flag", b.flag.len(), cells);
    }
    if b.skip.len() != b.nrow {
        return bad("skip", b.skip.len(), b.nrow);
    }
    if b.target.len() != b.nrow {
        return bad("target", b.target.len(), b.nrow);
    }
    if s.sw.len() != out {
        return bad("sw", s.sw.len(), out);
    }
    if s.swm.len() != 2 * out {
        return bad("swm", s.swm.len(), 2 * out);
    }
    match (&s.swd, b.data) {
        (Some(d), Some(_)) if d.len() != 2 * out => return bad("swd", d.len(), 2 * out),
        (Some(_), None) | (None, Some(_)) => {
            return Err("data and swd are given together or not at all".into());
        }
        _ => {}
    }
    if b.target.iter().any(|&t| t < 0 || t as usize >= s.ntarget) {
        return Err(format!("a target outside 0..{}", s.ntarget));
    }
    Ok(())
}

/// NumPy's `np.add.reduce` of one segment along the reduced axis
/// (`np.add.reduceat`): the first value, plus the pairwise sum of the rest.
fn segment_real(a: &[f64]) -> f64 {
    match a.len() {
        0 => 0.0,
        1 => a[0],
        _ => a[0] + pairwise_real(&a[1..]),
    }
}

/// The complex [`segment_real`]: real and imaginary parts as NumPy's
/// complex pairwise sum takes them.
fn segment_complex(re: &[f64], im: &[f64]) -> (f64, f64) {
    match re.len() {
        0 => (0.0, 0.0),
        1 => (re[0], im[0]),
        _ => {
            let (r, i) = pairwise_complex(&re[1..], &im[1..]);
            (re[0] + r, im[0] + i)
        }
    }
}

/// NumPy's `pairwise_sum` of doubles: under 8 values in order from -0, up
/// to 128 in eight running sums combined as a tree, larger halves (cut at a
/// multiple of 8) summed apart.
fn pairwise_real(a: &[f64]) -> f64 {
    let n = a.len();
    if n < 8 {
        let mut res = -0.0;
        for &x in a {
            res += x;
        }
        res
    } else if n <= 128 {
        let mut r = [a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7]];
        let end = n - n % 8;
        let mut i = 8;
        while i < end {
            for k in 0..8 {
                r[k] += a[i + k];
            }
            i += 8;
        }
        let mut res = ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]));
        while i < n {
            res += a[i];
            i += 1;
        }
        res
    } else {
        let mut n2 = n / 2;
        n2 -= n2 % 8;
        pairwise_real(&a[..n2]) + pairwise_real(&a[n2..])
    }
}

/// NumPy's complex `pairwise_sum`, counted in doubles (two per value): four
/// values per block of eight doubles.
fn pairwise_complex(re: &[f64], im: &[f64]) -> (f64, f64) {
    let n = 2 * re.len();
    if n < 8 {
        let (mut rr, mut ri) = (-0.0, -0.0);
        for (&x, &y) in re.iter().zip(im) {
            rr += x;
            ri += y;
        }
        (rr, ri)
    } else if n <= 128 {
        let mut r = [re[0], im[0], re[1], im[1], re[2], im[2], re[3], im[3]];
        let end = n - n % 8;
        let mut i = 8;
        while i < end {
            for k in 0..4 {
                r[2 * k] += re[i / 2 + k];
                r[2 * k + 1] += im[i / 2 + k];
            }
            i += 8;
        }
        let mut rr = (r[0] + r[2]) + (r[4] + r[6]);
        let mut ri = (r[1] + r[3]) + (r[5] + r[7]);
        while i < n {
            rr += re[i / 2];
            ri += im[i / 2];
            i += 2;
        }
        (rr, ri)
    } else {
        let mut n2 = n / 2;
        n2 -= n2 % 8;
        let h = n2 / 2;
        let (a, b) = pairwise_complex(&re[..h], &im[..h]);
        let (c, d) = pairwise_complex(&re[h..], &im[h..]);
        (a + c, b + d)
    }
}

/// Add block `b`'s weighted sums to `s` (see the module notes).
pub fn accumulate(b: &Block, s: &mut Sums) -> Result<(), String> {
    check(b, s)?;
    let nc = b.ncell;
    // Each target's rows, in block order (a stable counting sort).
    let mut count = vec![0usize; s.ntarget + 1];
    for &t in b.target {
        count[t as usize + 1] += 1;
    }
    for i in 0..s.ntarget {
        count[i + 1] += count[i];
    }
    let mut rows = vec![0usize; b.nrow];
    let mut fill = count.clone();
    for (r, &t) in b.target.iter().enumerate() {
        rows[fill[t as usize]] = r;
        fill[t as usize] += 1;
    }
    let with_data = b.data.is_some();
    let empty: &mut [f64] = &mut [];
    let swd: &mut [f64] = match s.swd.as_deref_mut() {
        Some(d) => d,
        None => empty,
    };
    let mut swd_chunks: Vec<&mut [f64]> = if with_data {
        swd.chunks_mut(2 * nc).collect()
    } else {
        (0..s.ntarget).map(|_| &mut [][..]).collect()
    };
    s.sw.par_chunks_mut(nc)
        .zip(s.swm.par_chunks_mut(2 * nc))
        .zip(swd_chunks.par_iter_mut())
        .enumerate()
        .for_each(|(t, ((sw, swm), swd))| {
            let mine = &rows[count[t]..count[t + 1]];
            if mine.is_empty() {
                return;
            }
            let m = mine.len();
            // The block's values of this target, per cell (cell-major).
            let mut w = vec![0.0f64; nc * m];
            let mut mr = vec![0.0f64; nc * m];
            let mut mi = vec![0.0f64; nc * m];
            let (mut dr, mut di) = if with_data {
                (vec![0.0f64; nc * m], vec![0.0f64; nc * m])
            } else {
                (Vec::new(), Vec::new())
            };
            for (k, &r) in mine.iter().enumerate() {
                let skip = b.skip[r] != 0;
                let base = r * nc;
                for j in 0..nc {
                    let i = base + j;
                    let used = !skip && b.flag[i] == 0;
                    let wv = if used { b.weights[i] as f64 } else { 0.0 };
                    let (re, im) = if used {
                        (b.model[2 * i] as f64, b.model[2 * i + 1] as f64)
                    } else {
                        (0.0, 0.0)
                    };
                    let at = j * m + k;
                    w[at] = wv;
                    mr[at] = wv * re - 0.0 * im;
                    mi[at] = wv * im + 0.0 * re;
                    if let Some(d) = b.data {
                        let (re, im) = if used {
                            (d[2 * i] as f64, d[2 * i + 1] as f64)
                        } else {
                            (0.0, 0.0)
                        };
                        dr[at] = wv * re - 0.0 * im;
                        di[at] = wv * im + 0.0 * re;
                    }
                }
            }
            for j in 0..nc {
                let cell = j * m..(j + 1) * m;
                sw[j] += segment_real(&w[cell.clone()]);
                let (re, im) = segment_complex(&mr[cell.clone()], &mi[cell.clone()]);
                swm[2 * j] += re;
                swm[2 * j + 1] += im;
                if with_data {
                    let (re, im) = segment_complex(&dr[cell.clone()], &di[cell]);
                    swd[2 * j] += re;
                    swd[2 * j + 1] += im;
                }
            }
        });
    Ok(())
}

/// The sorted rows of each target (a stable counting sort of `target`):
/// `(count, rows)`, target `t`'s rows `rows[count[t]..count[t + 1]]`.
fn rows_by_target(target: &[i64], ntarget: usize) -> (Vec<usize>, Vec<usize>) {
    let mut count = vec![0usize; ntarget + 1];
    for &t in target {
        count[t as usize + 1] += 1;
    }
    for i in 0..ntarget {
        count[i + 1] += count[i];
    }
    let mut rows = vec![0usize; target.len()];
    let mut fill = count.clone();
    for (r, &t) in target.iter().enumerate() {
        rows[fill[t as usize]] = r;
        fill[t as usize] += 1;
    }
    (count, rows)
}

/// Add block `b`'s sums of Df's gauge model (issue #80,
/// research/df-gauge.md; `rang.cal_chunks.accumulate_gauge_numpy`) to `s.sw`
/// (`sg`) and `s.swm` (`swg`); `b.data` and `s.swd` must be None. Cells are
/// (channel, 4 correlations). Per cell, `used_k` (correlation `k` and its
/// row unflagged) gives `w_k` (its weight as f64, or 0); the shared weight
/// is `wg = 0.5 (w_0 + w_3)` where `used_0` and `used_3`, else 0, the same
/// on the four correlations (times 1, NumPy's `* np.ones(4)`); `wg m_k` is
/// NumPy's complex product of `wg + 0i` with the model as given (not zeroed
/// under a flag, so a NaN model there stays NaN, as in NumPy). The sums are
/// reduced per target as in [`accumulate`], bit for bit NumPy's.
pub fn accumulate_gauge(b: &Block, s: &mut Sums) -> Result<(), String> {
    check(b, s)?;
    if b.data.is_some() || s.swd.is_some() {
        return Err("the gauge sums take no data".into());
    }
    if !b.ncell.is_multiple_of(4) {
        return Err(format!(
            "{} cells are not whole 4-correlation cells",
            b.ncell
        ));
    }
    let nc = b.ncell;
    let nchan = nc / 4;
    let (count, rows) = rows_by_target(b.target, s.ntarget);
    s.sw.par_chunks_mut(nc)
        .zip(s.swm.par_chunks_mut(2 * nc))
        .enumerate()
        .for_each(|(t, (sg, swg))| {
            let mine = &rows[count[t]..count[t + 1]];
            if mine.is_empty() {
                return;
            }
            let m = mine.len();
            // Per channel the shared weight; per cell the product (cell-major).
            let mut wg = vec![0.0f64; nchan * m];
            let mut mr = vec![0.0f64; nc * m];
            let mut mi = vec![0.0f64; nc * m];
            for (k, &r) in mine.iter().enumerate() {
                let skip = b.skip[r] != 0;
                let base = r * nc;
                for c in 0..nchan {
                    let i0 = base + 4 * c;
                    let used0 = !skip && b.flag[i0] == 0;
                    let used3 = !skip && b.flag[i0 + 3] == 0;
                    let w0 = if used0 { b.weights[i0] as f64 } else { 0.0 };
                    let w3 = if used3 { b.weights[i0 + 3] as f64 } else { 0.0 };
                    let g = if used0 && used3 { 0.5 * (w0 + w3) } else { 0.0 } * 1.0;
                    wg[c * m + k] = g;
                    for p in 0..4 {
                        let i = i0 + p;
                        let (re, im) = (b.model[2 * i] as f64, b.model[2 * i + 1] as f64);
                        let at = (4 * c + p) * m + k;
                        mr[at] = g * re - 0.0 * im;
                        mi[at] = g * im + 0.0 * re;
                    }
                }
            }
            for c in 0..nchan {
                let sum = segment_real(&wg[c * m..(c + 1) * m]);
                for p in 0..4 {
                    let j = 4 * c + p;
                    sg[j] += sum;
                    let cell = j * m..(j + 1) * m;
                    let (re, im) = segment_complex(&mr[cell.clone()], &mi[cell]);
                    swg[2 * j] += re;
                    swg[2 * j + 1] += im;
                }
            }
        });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sums_rows_per_target_in_order() {
        // Two targets; row 2 is skipped, cell (0, 1) flagged.
        let (nrow, ncell) = (4, 2);
        let data: Vec<f32> = (0..2 * nrow * ncell)
            .map(|v| v as f32 * 0.5 - 3.0)
            .collect();
        let model = data.iter().map(|v| v * 2.0).collect::<Vec<_>>();
        let weights = vec![1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0];
        let flag = vec![0, 1, 0, 0, 0, 0, 0, 0];
        let skip = vec![0, 0, 1, 0];
        let target = vec![1, 0, 1, 1];
        let b = Block {
            nrow,
            ncell,
            data: Some(&data),
            model: &model,
            weights: &weights,
            flag: &flag,
            skip: &skip,
            target: &target,
        };
        let (mut sw, mut swd, mut swm) = (vec![0.0; 4], vec![0.0; 8], vec![0.0; 8]);
        let mut s = Sums {
            ntarget: 2,
            sw: &mut sw,
            swd: Some(&mut swd),
            swm: &mut swm,
        };
        accumulate(&b, &mut s).unwrap();
        // Target 1: rows 0 and 3 (row 2 skipped); cell 0 weights 1 + 7.
        assert_eq!(sw[2], 8.0);
        assert_eq!(sw[3], 0.0 + 8.0); // row 0 cell 1 flagged
        assert_eq!(sw[0], 3.0);
        assert_eq!(swd[0], 3.0 * (data[4] as f64));
    }
}
