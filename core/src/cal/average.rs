// SPDX-License-Identifier: MIT
//! The weighted sums of CASA's time pre-averaging (task E2,
//! `calibrate.average_time`; `snel.cal_chunks._load_averaged`), for one
//! block of source rows: research/run-speed.md H2.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! The arithmetic is NumPy's of the Python path, operation for operation, so
//! the sums are bit for bit those it gave: a cell is used when neither it nor
//! its row is flagged; `w` is its weight (as f64) or 0; `w d` is NumPy's
//! complex product of `w + 0i` and `d` (or 0): `(w d_r - 0 d_i, w d_i + 0
//! d_r)`; per target, each of the block's rows (in their order, a stable
//! sort) is added to the running sum in turn, as `np.add.at` adds them
//! (issue #468). A target's sum is then the same sequential sum of its
//! source rows in row order however the rows are cut into blocks, so the
//! read block (`data.memory_limit_gb`) changes no bit. Until #468 the
//! block's rows were reduced pairwise first (`np.add.reduceat`) and the
//! partial sum added, which made the last bit depend on where blocks broke.
//! The targets run in parallel; each one's order is fixed, so the thread
//! count changes no bit either.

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
    /// `ntarget ncell` 0/1 bytes marking cells with at least one unflagged,
    /// unskipped sample, whatever its weight (issue #537); None when untracked.
    pub seen: Option<&'a mut [u8]>,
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
    if let Some(seen) = &s.seen
        && seen.len() != out
    {
        return bad("seen", seen.len(), out);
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

/// Add block `b`'s weighted sums (and, when `s.seen` is given, its unflagged
/// sample mask) to `s` (see the module notes).
pub fn accumulate(b: &Block, s: &mut Sums) -> Result<(), String> {
    check(b, s)?;
    let nc = b.ncell;
    if nc == 0 || s.ntarget == 0 || b.nrow == 0 {
        return Ok(());
    }
    let (count, rows) = rows_by_target(b.target, s.ntarget);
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
    let with_seen = s.seen.is_some();
    let empty_seen: &mut [u8] = &mut [];
    let seen_buf: &mut [u8] = match s.seen.as_deref_mut() {
        Some(sn) => sn,
        None => empty_seen,
    };
    let mut seen_chunks: Vec<&mut [u8]> = if with_seen {
        seen_buf.chunks_mut(nc).collect()
    } else {
        (0..s.ntarget).map(|_| &mut [][..]).collect()
    };
    s.sw.par_chunks_mut(nc)
        .zip(s.swm.par_chunks_mut(2 * nc))
        .zip(swd_chunks.par_iter_mut())
        .zip(seen_chunks.par_iter_mut())
        .enumerate()
        .for_each(|(t, (((sw, swm), swd), seen))| {
            // This target's rows in block order, each added to the running
            // sums in turn.
            for &r in &rows[count[t]..count[t + 1]] {
                let skip = b.skip[r] != 0;
                let base = r * nc;
                for j in 0..nc {
                    let i = base + j;
                    let used = !skip && b.flag[i] == 0;
                    if with_seen && used {
                        seen[j] = 1;
                    }
                    let wv = if used { b.weights[i] as f64 } else { 0.0 };
                    let (re, im) = if used {
                        (b.model[2 * i] as f64, b.model[2 * i + 1] as f64)
                    } else {
                        (0.0, 0.0)
                    };
                    sw[j] += wv;
                    swm[2 * j] += wv * re - 0.0 * im;
                    swm[2 * j + 1] += wv * im + 0.0 * re;
                    if let Some(d) = b.data {
                        let (re, im) = if used {
                            (d[2 * i] as f64, d[2 * i + 1] as f64)
                        } else {
                            (0.0, 0.0)
                        };
                        swd[2 * j] += wv * re - 0.0 * im;
                        swd[2 * j + 1] += wv * im + 0.0 * re;
                    }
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
/// research/df-gauge.md; `snel.cal_chunks.accumulate_gauge_numpy`) to `s.sw`
/// (`sg`) and `s.swm` (`swg`); `b.data` and `s.swd` must be None. Cells are
/// (channel, 4 correlations). Per cell, `used_k` (correlation `k` and its
/// row unflagged) gives `w_k` (its weight as f64, or 0); the shared weight
/// is `wg = 0.5 (w_0 + w_3)` where `used_0` and `used_3`, else 0, the same
/// on the four correlations (times 1, NumPy's `* np.ones(4)`); `wg m_k` is
/// NumPy's complex product of `wg + 0i` with the model as given (not zeroed
/// under a flag, so a NaN model there stays NaN, as in NumPy). Each row is
/// added to the running sums in turn as in [`accumulate`], bit for bit
/// NumPy's `np.add.at`.
pub fn accumulate_gauge(b: &Block, s: &mut Sums) -> Result<(), String> {
    check(b, s)?;
    if b.data.is_some() || s.swd.is_some() || s.seen.is_some() {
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
            for &r in &rows[count[t]..count[t + 1]] {
                let skip = b.skip[r] != 0;
                let base = r * nc;
                for c in 0..nchan {
                    let i0 = base + 4 * c;
                    let used0 = !skip && b.flag[i0] == 0;
                    let used3 = !skip && b.flag[i0 + 3] == 0;
                    let w0 = if used0 { b.weights[i0] as f64 } else { 0.0 };
                    let w3 = if used3 { b.weights[i0 + 3] as f64 } else { 0.0 };
                    let g = if used0 && used3 { 0.5 * (w0 + w3) } else { 0.0 } * 1.0;
                    for p in 0..4 {
                        let i = i0 + p;
                        let j = 4 * c + p;
                        let (re, im) = (b.model[2 * i] as f64, b.model[2 * i + 1] as f64);
                        sg[j] += g;
                        swg[2 * j] += g * re - 0.0 * im;
                        swg[2 * j + 1] += g * im + 0.0 * re;
                    }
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
        let (mut sw, mut swd, mut swm, mut seen) =
            (vec![0.0; 4], vec![0.0; 8], vec![0.0; 8], vec![0u8; 4]);
        let mut s = Sums {
            ntarget: 2,
            sw: &mut sw,
            swd: Some(&mut swd),
            swm: &mut swm,
            seen: Some(&mut seen),
        };
        accumulate(&b, &mut s).unwrap();
        // Target 1: rows 0 and 3 (row 2 skipped); cell 0 weights 1 + 7.
        assert_eq!(sw[2], 8.0);
        assert_eq!(sw[3], 0.0 + 8.0); // row 0 cell 1 flagged
        assert_eq!(sw[0], 3.0);
        assert_eq!(swd[0], 3.0 * (data[4] as f64));
        assert_eq!(seen, vec![1, 1, 1, 1]);
    }

    /// Pseudo-random f32 in [-1, 1) (a 64-bit LCG), for the block test.
    fn lcg(state: &mut u64) -> f32 {
        *state = state
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        ((*state >> 40) as f32) / (1u64 << 23) as f32 - 1.0
    }

    /// data, model, weights, flag, skip, target of the block test's rows.
    type Cols = (Vec<f32>, Vec<f32>, Vec<f32>, Vec<u8>, Vec<u8>, Vec<i64>);

    /// The sums of `nrow` rows accumulated in blocks of `step` rows (`gauge`:
    /// `accumulate_gauge`; `with_data` false: no data summed), as bits.
    #[allow(clippy::too_many_arguments)]
    fn sums_in_blocks(
        step: usize,
        nrow: usize,
        ncell: usize,
        ntarget: usize,
        cols: &Cols,
        with_data: bool,
        gauge: bool,
    ) -> Vec<u64> {
        let (data, model, weights, flag, skip, target) = cols;
        let out = ntarget * ncell;
        let (mut sw, mut swd, mut swm) = (vec![0.0; out], vec![0.0; 2 * out], vec![0.0; 2 * out]);
        let mut seen = vec![0u8; out];
        let mut r0 = 0;
        while r0 < nrow {
            let r1 = (r0 + step).min(nrow);
            let (c0, c1) = (r0 * ncell, r1 * ncell);
            let b = Block {
                nrow: r1 - r0,
                ncell,
                data: (with_data && !gauge).then(|| &data[2 * c0..2 * c1]),
                model: &model[2 * c0..2 * c1],
                weights: &weights[c0..c1],
                flag: &flag[c0..c1],
                skip: &skip[r0..r1],
                target: &target[r0..r1],
            };
            let mut s = Sums {
                ntarget,
                sw: &mut sw,
                swd: (with_data && !gauge).then_some(&mut swd[..]),
                swm: &mut swm,
                seen: (!gauge).then_some(&mut seen[..]),
            };
            if gauge {
                accumulate_gauge(&b, &mut s).unwrap();
            } else {
                accumulate(&b, &mut s).unwrap();
            }
            r0 = r1;
        }
        sw.iter()
            .chain(&swd)
            .chain(&swm)
            .map(|v| v.to_bits())
            .chain(seen.into_iter().map(u64::from))
            .collect()
    }

    #[test]
    fn one_block_equals_many_blocks_bit_for_bit() {
        // Issue #468: 6 targets of 40 rows each, interleaved as baselines
        // are in time, 3 channels of 4 correlations, some cells flagged and
        // some rows skipped; any cut into blocks gives the bits of one block.
        let (ntarget, per, ncell) = (6, 40, 12);
        let nrow = ntarget * per;
        let mut st = 0x5eed_u64;
        let mut cols = (
            (0..2 * nrow * ncell)
                .map(|_| lcg(&mut st) * 37.0)
                .collect::<Vec<_>>(),
            (0..2 * nrow * ncell)
                .map(|_| lcg(&mut st) * 5.0)
                .collect::<Vec<_>>(),
            (0..nrow * ncell)
                .map(|_| lcg(&mut st).abs() * 3.0 + 0.1)
                .collect::<Vec<_>>(),
            (0..nrow * ncell)
                .map(|_| (lcg(&mut st) > 0.8) as u8)
                .collect::<Vec<_>>(),
            (0..nrow)
                .map(|_| (lcg(&mut st) > 0.9) as u8)
                .collect::<Vec<_>>(),
            (0..nrow).map(|r| (r % ntarget) as i64).collect::<Vec<_>>(),
        );
        // Two targets out of turn, so a block holds a target's rows apart.
        cols.5.swap(7, 100);
        for (with_data, gauge) in [(true, false), (false, false), (false, true)] {
            let whole = sums_in_blocks(nrow, nrow, ncell, ntarget, &cols, with_data, gauge);
            for step in [1, 2, 3, 7, 13, 50, nrow - 1] {
                let got = sums_in_blocks(step, nrow, ncell, ntarget, &cols, with_data, gauge);
                assert!(
                    got == whole,
                    "blocks of {step} rows (data {with_data}, gauge {gauge}) differ from one block"
                );
            }
        }
    }

    #[test]
    fn seen_tracks_zero_weight_unflagged_cells_and_ignores_skipped_or_flagged() {
        // Cell 0: weight 0 unflagged -> seen = 1, sw = 0.
        // Cell 1: flagged in every unskipped row, unflagged in skipped row -> seen = 0.
        // Cell 2: unflagged in row 1 only -> seen = 1.
        let (nrow, ncell, ntarget) = (3, 3, 2);
        let data = vec![1.0f32; 2 * nrow * ncell];
        let model = vec![1.0f32; 2 * nrow * ncell];
        let weights = vec![
            0.0, 5.0, 0.0, // row 0 -> target 0 (unskipped)
            0.0, 5.0, 2.0, // row 1 -> target 0 (unskipped)
            4.0, 4.0, 4.0, // row 2 -> target 0 (skipped)
        ];
        let flag = vec![
            0, 1, 1, // row 0
            1, 1, 0, // row 1
            0, 0, 0, // row 2 (skipped: must not mark cell 1 or target 1)
        ];
        let skip = vec![0, 0, 1];
        let target = vec![0, 0, 0];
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
        let out = ntarget * ncell;
        let (mut sw, mut swd, mut swm) = (vec![0.0; out], vec![0.0; 2 * out], vec![0.0; 2 * out]);
        let mut seen = vec![0u8; out];
        let mut s = Sums {
            ntarget,
            sw: &mut sw,
            swd: Some(&mut swd),
            swm: &mut swm,
            seen: Some(&mut seen),
        };
        accumulate(&b, &mut s).unwrap();
        assert_eq!(sw, vec![0.0, 0.0, 2.0, 0.0, 0.0, 0.0]);
        assert_eq!(seen, vec![1, 0, 1, 0, 0, 0]);
    }
}
