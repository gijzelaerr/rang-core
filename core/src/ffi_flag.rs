// SPDX-License-Identifier: MIT
//! C ABI for the Tricolour port (`sumthreshold`), loaded through ctypes by
//! `python/snel/core_flag.py`. Same conventions as `ffi.rs`: borrowed
//! buffers described by explicit lengths, 0 on success, 1 on invalid
//! arguments, 2 on a panic.

use rayon::prelude::*;

use crate::sumthreshold::{
    self, Context, Step, SumThresholdParams, Window, polarised_intensity, polarised_map,
};

/// Width of one encoded strategy step in doubles.
pub const STEP_WIDTH: usize = 33;

/// Borrowed inputs for `snelkat_core_flag_rows`.
#[repr(C)]
pub struct FlagInputs {
    pub nrow: usize,
    pub nchan: usize,
    pub ncorr: usize,
    pub nant: usize,
    pub nbl: usize,
    pub ntime: usize,
    pub nmasks: usize,
    pub nsteps: usize,
    /// Interleaved complex64, `nrow * nchan * ncorr * 2`.
    pub data: *const f32,
    /// Input flags, `nrow * nchan * ncorr`.
    pub flags: *const u8,
    /// Window baseline index per row, `nrow`.
    pub baseline_index: *const u32,
    /// Window time index per row, `nrow`.
    pub time_index: *const u32,
    /// `(antenna1, antenna2)` per window baseline, `nbl * 2`.
    pub baselines: *const u32,
    /// ECEF positions, `nant * 3`.
    pub antenna_position: *const f64,
    pub chan_freq: *const f64,
    pub chan_width: *const f64,
    /// Casacore correlation codes, `ncorr`.
    pub corr_type: *const i32,
    /// Masked channel frequencies of every mask, concatenated.
    pub mask_freqs: *const f64,
    /// `nmasks + 1` offsets into `mask_freqs`.
    pub mask_offsets: *const usize,
    /// `nsteps * STEP_WIDTH` doubles, see `decode_steps`.
    pub steps: *const f64,
}

/// Caller-owned outputs; null skips that product.
#[repr(C)]
pub struct FlagOutputs {
    /// `nrow * nchan * ncorr`, the window flag broadcast over correlations.
    pub flags: *mut u8,
    /// Polarised-intensity window as interleaved complex64,
    /// `nbl * ntime * nchan * 2`, or null.
    pub intensity: *mut f32,
    /// Window flags after every step, `nsteps * nbl * ntime * nchan`, or null.
    pub stages: *mut u8,
}

unsafe fn slice<'a, T>(ptr: *const T, len: usize) -> Option<&'a [T]> {
    if ptr.is_null() {
        None
    } else {
        // SAFETY: the caller guarantees `len` live, aligned elements.
        Some(unsafe { std::slice::from_raw_parts(ptr, len) })
    }
}

unsafe fn slice_mut<'a, T>(ptr: *mut T, len: usize) -> Option<&'a mut [T]> {
    if ptr.is_null() {
        None
    } else {
        // SAFETY: the caller guarantees `len` live, aligned, unaliased elements.
        Some(unsafe { std::slice::from_raw_parts_mut(ptr, len) })
    }
}

/// Decode the flat step table. Codes: 0 `flag_nans_zeros`;
/// 1 `apply_static_mask` [or, uv_low, uv_high]; 2 `sum_threshold`
/// [outlier_nsigma, n_time, 8 time windows, n_freq, 8 freq windows,
/// background_reject, background_iterations, spike_width_time,
/// spike_width_freq, time_extend, freq_extend, freq_chunks, average_freq,
/// flag_all_time_frac, flag_all_freq_frac, rho, num_major_iterations,
/// input_flags_missing (issue #181)];
/// 3 `uvcontsub_flagger` [major_cycles, or_original_from_cycle,
/// taylor_degrees, sigma, numpy_transform (issue #185)]; 4 `flag_autos`; 5 `combine_with_input_flags`;
/// 6 `unflag`; 7 `antenna_outliers` [nsigma, min_baselines, freq_extend]
/// (issue #186).
pub fn decode_steps(table: &[f64]) -> Option<Vec<Step>> {
    let mut steps = Vec::new();
    for row in table.as_chunks::<STEP_WIDTH>().0 {
        let step = match row[0] as i64 {
            0 => Step::FlagNansZeros,
            1 => Step::StaticMask {
                or: row[1] != 0.0,
                uv_low: row[2],
                uv_high: row[3],
            },
            2 => {
                let n_time = row[2] as usize;
                let n_freq = row[11] as usize;
                if n_time > 8 || n_freq > 8 {
                    return None;
                }
                Step::SumThreshold(SumThresholdParams {
                    outlier_nsigma: row[1],
                    windows_time: row[3..3 + n_time].iter().map(|&w| w as i64).collect(),
                    windows_freq: row[12..12 + n_freq].iter().map(|&w| w as i64).collect(),
                    background_reject: row[20],
                    background_iterations: row[21] as i64,
                    spike_width_time: row[22],
                    spike_width_freq: row[23],
                    time_extend: row[24] as usize,
                    freq_extend: row[25] as usize,
                    freq_chunks: row[26] as usize,
                    average_freq: row[27] as usize,
                    flag_all_time_frac: row[28],
                    flag_all_freq_frac: row[29],
                    rho: row[30],
                    num_major_iterations: row[31] as usize,
                    input_flags_missing: row[32] != 0.0,
                })
            }
            3 => Step::UvContSub {
                major_cycles: row[1] as usize,
                or_original_from_cycle: row[2] as usize,
                taylor_degrees: row[3] as usize,
                sigma: row[4],
                numpy_transform: row[5] != 0.0,
            },
            4 => Step::FlagAutos,
            5 => Step::CombineWithInputFlags,
            6 => Step::Unflag,
            7 => Step::AntennaOutliers(crate::antenna_outliers::AntennaOutlierParams {
                nsigma: row[1],
                min_baselines: row[2] as usize,
                freq_extend: row[3] as usize,
            }),
            _ => return None,
        };
        steps.push(step);
    }
    Some(steps)
}

/// Run Tricolour's `polarisation` flagging strategy on rows: polarised
/// intensity per visibility, input flags ORed over correlations, windows
/// packed by baseline and time, the strategy steps, and the window flag
/// written to every correlation of each row.
///
/// # Safety
/// Every non-null pointer must reference live, aligned, nonoverlapping
/// buffers of the lengths documented on `FlagInputs` and `FlagOutputs`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn snelkat_core_flag_rows(
    inputs: *const FlagInputs,
    outputs: *mut FlagOutputs,
) -> i32 {
    let result = std::panic::catch_unwind(|| {
        // SAFETY: the caller passes valid struct pointers.
        let (i, o) = unsafe {
            match (inputs.as_ref(), outputs.as_mut()) {
                (Some(i), Some(o)) => (i, o),
                _ => return 1,
            }
        };
        let cells = i.nrow.saturating_mul(i.nchan).saturating_mul(i.ncorr);
        let plane = i.ntime.saturating_mul(i.nchan);
        let window_len = i.nbl.saturating_mul(plane);
        // SAFETY: lengths follow the documented contract.
        let (
            Some(data),
            Some(flags),
            Some(baseline_index),
            Some(time_index),
            Some(baselines),
            Some(antenna_position),
            Some(chan_freq),
            Some(chan_width),
            Some(corr_type),
            Some(mask_offsets),
            Some(steps),
            Some(out_flags),
        ) = (unsafe {
            (
                slice(i.data, 2 * cells),
                slice(i.flags, cells),
                slice(i.baseline_index, i.nrow),
                slice(i.time_index, i.nrow),
                slice(i.baselines, 2 * i.nbl),
                slice(i.antenna_position, 3 * i.nant),
                slice(i.chan_freq, i.nchan),
                slice(i.chan_width, i.nchan),
                slice(i.corr_type, i.ncorr),
                slice(i.mask_offsets, i.nmasks + 1),
                slice(i.steps, i.nsteps * STEP_WIDTH),
                slice_mut(o.flags, cells),
            )
        })
        else {
            return 1;
        };
        let total_mask = *mask_offsets.last().unwrap_or(&0);
        // SAFETY: as above.
        let mask_freqs = unsafe { slice(i.mask_freqs, total_mask) }.unwrap_or(&[]);
        if mask_offsets.windows(2).any(|w| w[0] > w[1]) || mask_freqs.len() < total_mask {
            return 1;
        }
        let masks: Vec<&[f64]> = (0..i.nmasks)
            .map(|m| &mask_freqs[mask_offsets[m]..mask_offsets[m + 1]])
            .collect();
        let Some(steps) = decode_steps(steps) else {
            return 1;
        };
        let pairs: Vec<(usize, usize)> = baselines
            .as_chunks::<2>()
            .0
            .iter()
            .map(|b| (b[0] as usize, b[1] as usize))
            .collect();
        if pairs.iter().any(|&(a1, a2)| a1 >= i.nant || a2 >= i.nant)
            || baseline_index.iter().any(|&b| b as usize >= i.nbl)
            || time_index.iter().any(|&t| t as usize >= i.ntime)
        {
            return 1;
        }
        let stokes_pol = polarised_map(corr_type);
        if stokes_pol.is_empty() {
            return 1;
        }
        // Pack: defaults NaN and flagged, later rows overwrite earlier ones.
        // The last row of each (baseline, time) slot is found serially, then
        // the slots are filled in parallel from their own row (task P7: the
        // serial pack/unpack was 13-20 % of a call, research/p3-sumthreshold.md);
        // each cell is computed exactly as before, so the window is identical.
        let mut owner = vec![usize::MAX; i.nbl.saturating_mul(i.ntime)];
        for r in 0..i.nrow {
            owner[baseline_index[r] as usize * i.ntime + time_index[r] as usize] = r;
        }
        let mut window = Window {
            nbl: i.nbl,
            ntime: i.ntime,
            nchan: i.nchan,
            re: vec![f32::NAN; window_len],
            im: vec![f32::NAN; window_len],
        };
        let mut input_flags = vec![true; window_len];
        let (nchan, ncorr) = (i.nchan, i.ncorr);
        let chunk = nchan.max(1);
        window
            .re
            .par_chunks_mut(chunk)
            .zip(window.im.par_chunks_mut(chunk))
            .zip(input_flags.par_chunks_mut(chunk))
            .zip(owner.par_iter())
            .for_each_init(
                || vec![(0f32, 0f32); ncorr],
                |vis, (((re, im), input), &r)| {
                    if r == usize::MAX {
                        return;
                    }
                    for f in 0..nchan {
                        let cell = (r * nchan + f) * ncorr;
                        let mut any = false;
                        for c in 0..ncorr {
                            vis[c] = (data[2 * (cell + c)], data[2 * (cell + c) + 1]);
                            any |= flags[cell + c] != 0;
                        }
                        re[f] = polarised_intensity(vis, &stokes_pol);
                        im[f] = 0.0;
                        input[f] = any;
                    }
                },
            );
        // SAFETY: as above.
        if let Some(out) = unsafe { slice_mut(o.intensity, 2 * window_len) } {
            out.par_chunks_mut(2)
                .zip(window.re.par_iter().zip(window.im.par_iter()))
                .for_each(|(pair, (&re, &im))| {
                    pair[0] = re;
                    pair[1] = im;
                });
        }
        // SAFETY: as above.
        let stages = unsafe { slice_mut(o.stages, i.nsteps * window_len) };
        let ctx = Context {
            baselines: &pairs,
            antenna_position,
            chan_freq,
            chan_width,
            masks: &masks,
        };
        let mut stage_sink = stages;
        let final_flags =
            sumthreshold::apply_strategies(&ctx, &window, &input_flags, &steps, |index, flags| {
                if let Some(stages) = stage_sink.as_deref_mut() {
                    for (dst, &src) in stages[index * window_len..(index + 1) * window_len]
                        .iter_mut()
                        .zip(flags)
                    {
                        *dst = src as u8;
                    }
                }
            });
        // Unpack: every row reads its slot; rows write disjoint outputs.
        out_flags
            .par_chunks_mut((nchan * ncorr).max(1))
            .enumerate()
            .for_each(|(r, row)| {
                let base = baseline_index[r] as usize * plane + time_index[r] as usize * nchan;
                for f in 0..nchan {
                    let value = final_flags[base + f] as u8;
                    row[f * ncorr..(f + 1) * ncorr].fill(value);
                }
            });
        0
    });
    result.unwrap_or(2)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decode_steps_reads_known_codes_and_refuses_the_rest() {
        // Correctness audit 2026-11-13: the step table had no direct test.
        let mut table = vec![0.0; 7 * STEP_WIDTH];
        for (k, row) in table.as_chunks_mut::<STEP_WIDTH>().0.iter_mut().enumerate() {
            row[0] = k as f64;
        }
        // Code 2 (sum_threshold) with two time and three frequency windows.
        let st = &mut table[2 * STEP_WIDTH..3 * STEP_WIDTH];
        st[2] = 2.0;
        st[3..5].copy_from_slice(&[1.0, 2.0]);
        st[11] = 3.0;
        st[12..15].copy_from_slice(&[1.0, 2.0, 4.0]);
        let steps = decode_steps(&table).unwrap();
        assert_eq!(steps.len(), 7);
        assert!(matches!(steps[0], Step::FlagNansZeros));
        match &steps[2] {
            Step::SumThreshold(p) => {
                assert_eq!(p.windows_time, vec![1, 2]);
                assert_eq!(p.windows_freq, vec![1, 2, 4]);
            }
            _ => panic!("code 2 is sum_threshold"),
        }
        assert!(matches!(steps[6], Step::Unflag));
        assert_eq!(decode_steps(&[]).unwrap().len(), 0);
        // Code 7 (antenna_outliers, issue #186).
        let mut ao = vec![0.0; STEP_WIDTH];
        ao[..4].copy_from_slice(&[7.0, 5.5, 4.0, 2.0]);
        let steps = decode_steps(&ao).unwrap();
        assert_eq!(
            steps[0],
            Step::AntennaOutliers(crate::antenna_outliers::AntennaOutlierParams {
                nsigma: 5.5,
                min_baselines: 4,
                freq_extend: 2,
            })
        );
        let mut unknown = vec![0.0; STEP_WIDTH];
        unknown[0] = 8.0;
        assert!(decode_steps(&unknown).is_none());
        unknown[0] = -1.0;
        assert!(decode_steps(&unknown).is_none());
        // More than eight windows would read past the row's window slots.
        let mut wide = vec![0.0; STEP_WIDTH];
        wide[0] = 2.0;
        wide[2] = 9.0;
        assert!(decode_steps(&wide).is_none());
    }
}
