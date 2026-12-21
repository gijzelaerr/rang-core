// SPDX-License-Identifier: MIT
//! In-place parallel-hand model division (`snel.cal_gain.model_divided`,
//! issue #569; task A3, `calibrate.casa_phase_weights`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! Each cell holds four correlations (`XX, XY, YX, YY`): `data` and `model`
//! are complex64 as eight `f32` values (`[re0, im0, ..., re3, im3]`),
//! `weights` four `f32` values and `flag` four `u8` bytes (non-zero flagged).
//! On the parallel hands (`0` and `3`), where a hand is unflagged and
//! `|M|^2 = M_r^2 + M_i^2 > 0` in `f64`, `data` becomes `R / M` by Smith's
//! complex division formula in `f64` (CACM 5(8):435, matching NumPy's
//! `complex128` division; cast back to `f32`), `model`
//! becomes `1 + 0i` and `weights` is multiplied by `(|M|^2 as f32)`; every
//! other parallel-hand cell gets `weights = +0.0` and `flag = 1`, leaving its
//! `data` and `model` untouched. Cross hands (`1` and `2`) are untouched.
//!
//! Every cell is independent of every other cell, and no fused multiply-add
//! contraction is used, so the output is bit-for-bit identical to the NumPy
//! reference (`snel.cal_gain._model_divided`) at every thread count and across
//! SSE2 and AVX2.

use rayon::prelude::*;

/// Cells per Rayon task (~1.3 MiB across `data`, `model`, `weights`, `flag`).
const PAR_BLOCK_CELLS: usize = 16_384;

/// Whether this CPU supports AVX2 runtime dispatch (issue #552; no FMA).
fn has_avx2() -> bool {
    static AVX2: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *AVX2.get_or_init(|| {
        #[cfg(target_arch = "x86_64")]
        {
            std::is_x86_feature_detected!("avx2")
        }
        #[cfg(not(target_arch = "x86_64"))]
        {
            false
        }
    })
}

#[inline(always)]
fn divide_hand(
    dr_slot: &mut f32,
    di_slot: &mut f32,
    mr_slot: &mut f32,
    mi_slot: &mut f32,
    w_slot: &mut f32,
    f_slot: &mut u8,
) {
    let mr = *mr_slot as f64;
    let mi = *mi_slot as f64;
    let a2 = mr * mr + mi * mi;
    if *f_slot == 0 && a2 > 0.0 {
        let dr = *dr_slot as f64;
        let di = *di_slot as f64;
        let abs_br = mr.abs();
        let abs_bi = mi.abs();
        let (xr, xi) = if abs_br >= abs_bi {
            let rat = mi / mr;
            let scl = 1.0 / (mr + mi * rat);
            ((dr + rat * di) * scl, (di - rat * dr) * scl)
        } else if abs_bi > abs_br {
            let rat = mr / mi;
            let scl = 1.0 / (mi + mr * rat);
            ((rat * dr + di) * scl, (rat * di - dr) * scl)
        } else {
            (f64::NAN, f64::NAN)
        };
        *dr_slot = xr as f32;
        *di_slot = xi as f32;
        *mr_slot = 1.0;
        *mi_slot = 0.0;
        *w_slot *= a2 as f32;
    } else {
        *w_slot = 0.0;
        *f_slot = 1;
    }
}

fn divide_block_scalar(data: &mut [f32], model: &mut [f32], weights: &mut [f32], flag: &mut [u8]) {
    for (((d, m), w), f) in data
        .as_chunks_mut::<8>()
        .0
        .iter_mut()
        .zip(model.as_chunks_mut::<8>().0.iter_mut())
        .zip(weights.as_chunks_mut::<4>().0.iter_mut())
        .zip(flag.as_chunks_mut::<4>().0.iter_mut())
    {
        let [dr0, di0, _, _, _, _, dr3, di3] = d;
        let [mr0, mi0, _, _, _, _, mr3, mi3] = m;
        let [w0, _, _, w3] = w;
        let [f0, _, _, f3] = f;
        divide_hand(dr0, di0, mr0, mi0, w0, f0);
        divide_hand(dr3, di3, mr3, mi3, w3, f3);
    }
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn divide_block_avx2(
    data: &mut [f32],
    model: &mut [f32],
    weights: &mut [f32],
    flag: &mut [u8],
) {
    divide_block_scalar(data, model, weights, flag);
}

#[inline]
fn divide_block(data: &mut [f32], model: &mut [f32], weights: &mut [f32], flag: &mut [u8]) {
    #[cfg(target_arch = "x86_64")]
    if has_avx2() {
        // SAFETY: guarded by `is_x86_feature_detected!("avx2")`.
        unsafe {
            divide_block_avx2(data, model, weights, flag);
        }
        return;
    }
    divide_block_scalar(data, model, weights, flag);
}

/// Divide parallel hands `0` and `3` of `ncell` four-correlation cells by
/// `model` in place. Returns `Err` when any slice length does not match
/// `ncell` (`8 * ncell` for `data` and `model`, `4 * ncell` for `weights` and
/// `flag`).
pub fn model_divided(
    ncell: usize,
    data: &mut [f32],
    model: &mut [f32],
    weights: &mut [f32],
    flag: &mut [u8],
) -> Result<(), String> {
    let want_c = ncell
        .checked_mul(8)
        .ok_or_else(|| "ncell * 8 overflows".to_string())?;
    let want_r = ncell * 4;
    let bad =
        |what: &str, got: usize, want: usize| Err(format!("{what} holds {got} values, not {want}"));
    if data.len() != want_c {
        return bad("data", data.len(), want_c);
    }
    if model.len() != want_c {
        return bad("model", model.len(), want_c);
    }
    if weights.len() != want_r {
        return bad("weights", weights.len(), want_r);
    }
    if flag.len() != want_r {
        return bad("flag", flag.len(), want_r);
    }
    if ncell == 0 {
        return Ok(());
    }
    if ncell <= PAR_BLOCK_CELLS {
        divide_block(data, model, weights, flag);
        return Ok(());
    }
    data.par_chunks_mut(8 * PAR_BLOCK_CELLS)
        .zip(model.par_chunks_mut(8 * PAR_BLOCK_CELLS))
        .zip(weights.par_chunks_mut(4 * PAR_BLOCK_CELLS))
        .zip(flag.par_chunks_mut(4 * PAR_BLOCK_CELLS))
        .for_each(|(((d, m), w), f)| {
            divide_block(d, m, w, f);
        });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bits(xs: &[f32]) -> Vec<u32> {
        xs.iter().map(|x| x.to_bits()).collect()
    }

    fn special_values() -> Vec<f32> {
        vec![
            0.0,
            -0.0,
            f32::from_bits(1),
            -f32::from_bits(1),
            1e-30,
            -1e-30,
            1.25,
            -2.5,
            3e38,
            -3e38,
            f32::INFINITY,
            f32::NEG_INFINITY,
            f32::from_bits(0x7fc0_0000),
            f32::from_bits(0xffc0_0000),
        ]
    }

    fn sample_arrays(ncell: usize) -> (Vec<f32>, Vec<f32>, Vec<f32>, Vec<u8>) {
        let vals = special_values();
        let nv = vals.len();
        let mut data = vec![0.0f32; 8 * ncell];
        let mut model = vec![0.0f32; 8 * ncell];
        let mut weights = vec![0.0f32; 4 * ncell];
        let mut flag = vec![0u8; 4 * ncell];
        for i in 0..ncell {
            for c in 0..4 {
                let k = i * 4 + c;
                data[2 * k] = vals[(k * 3 + 1) % nv];
                data[2 * k + 1] = vals[(k * 5 + 2) % nv];
                model[2 * k] = vals[(k * 7 + 3) % nv];
                model[2 * k + 1] = vals[(k * 11 + 4) % nv];
                weights[k] = vals[(k * 13 + 5) % nv];
                flag[k] = u8::from(k % 5 == 0);
            }
        }
        (data, model, weights, flag)
    }

    #[test]
    fn length_checks_and_empty_input() {
        assert!(model_divided(0, &mut [], &mut [], &mut [], &mut []).is_ok());
        assert!(
            model_divided(1, &mut [0.0; 7], &mut [0.0; 8], &mut [0.0; 4], &mut [0; 4]).is_err()
        );
        assert!(
            model_divided(1, &mut [0.0; 8], &mut [0.0; 7], &mut [0.0; 4], &mut [0; 4]).is_err()
        );
        assert!(
            model_divided(1, &mut [0.0; 8], &mut [0.0; 8], &mut [0.0; 3], &mut [0; 4]).is_err()
        );
        assert!(
            model_divided(1, &mut [0.0; 8], &mut [0.0; 8], &mut [0.0; 4], &mut [0; 3]).is_err()
        );
    }

    #[test]
    fn cross_hands_and_flagged_or_zero_model_preserve_bits() {
        let neg_nan = f32::from_bits(0xffc0_0123);
        let sub = f32::from_bits(7);
        let mut data = vec![
            4.0,
            -2.0,
            -0.0,
            neg_nan,
            sub,
            f32::NEG_INFINITY,
            3.0,
            6.0, // cell 0
            5.0,
            -7.0,
            1.0,
            2.0,
            3.0,
            4.0,
            neg_nan,
            -0.0, // cell 1
        ];
        let mut model = vec![
            2.0,
            0.0,
            0.0,
            0.0,
            f32::NAN,
            0.0,
            1e-30,
            0.0, // cell 0: hand 0 normal, hand 3 sub-f32 |M|^2
            0.0,
            -0.0,
            9.0,
            9.0,
            8.0,
            8.0,
            1.0,
            f32::NAN, // cell 1: hand 0 zero model, hand 3 NaN model
        ];
        let mut weights = vec![
            2.5, -0.0, 7.0, 3.0, // cell 0
            -0.0, 4.0, 5.0, 9.0, // cell 1
        ];
        let mut flag = vec![
            0, 0, 1, 0, // cell 0
            0, 1, 0, 0, // cell 1
        ];
        let orig_data = bits(&data);
        let orig_model = bits(&model);
        let orig_weights = bits(&weights);

        model_divided(2, &mut data, &mut model, &mut weights, &mut flag).unwrap();

        // Cell 0 hand 0: (4 - 2i) / 2 = 2 - 1i, model = 1 + 0i, weight = 2.5 * 4 = 10, flag = 0.
        assert_eq!((data[0], data[1]), (2.0, -1.0));
        assert_eq!((model[0], model[1]), (1.0, 0.0));
        assert_eq!(weights[0], 10.0);
        assert_eq!(flag[0], 0);

        // Cell 0 cross hands (1, 2) untouched bit-for-bit.
        assert_eq!(&bits(&data)[2..6], &orig_data[2..6]);
        assert_eq!(&bits(&model)[2..6], &orig_model[2..6]);
        assert_eq!(&bits(&weights)[1..3], &orig_weights[1..3]);
        assert_eq!(&flag[1..3], &[0, 1]);

        // Cell 0 hand 3: |1e-30|^2 = 1e-60 > 0 in f64 (ok!), but rounds to 0.0f32 for weight.
        assert_eq!((data[6], data[7]), (3e30_f64 as f32, 6e30_f64 as f32));
        assert_eq!((model[6], model[7]), (1.0, 0.0));
        assert_eq!(weights[3].to_bits(), 0.0f32.to_bits());
        assert_eq!(flag[3], 0);

        // Cell 1 hands 0 (zero model) and 3 (NaN model): flagged with +0.0 weight; data & model bits untouched.
        assert_eq!(&bits(&data)[8..10], &orig_data[8..10]);
        assert_eq!(&bits(&model)[8..10], &orig_model[8..10]);
        assert_eq!(weights[4].to_bits(), 0.0f32.to_bits());
        assert_eq!(flag[4], 1);

        assert_eq!(&bits(&data)[14..16], &orig_data[14..16]);
        assert_eq!(&bits(&model)[14..16], &orig_model[14..16]);
        assert_eq!(weights[7].to_bits(), 0.0f32.to_bits());
        assert_eq!(flag[7], 1);
    }

    #[test]
    fn bit_identical_across_thread_counts_and_simd() {
        let ncell = 2 * PAR_BLOCK_CELLS + 777;
        let base = sample_arrays(ncell);

        let mut ref_d = base.0.clone();
        let mut ref_m = base.1.clone();
        let mut ref_w = base.2.clone();
        let mut ref_f = base.3.clone();
        divide_block_scalar(&mut ref_d, &mut ref_m, &mut ref_w, &mut ref_f);

        #[cfg(target_arch = "x86_64")]
        if std::is_x86_feature_detected!("avx2") {
            let (mut d, mut m, mut w, mut f) = base.clone();
            unsafe {
                divide_block_avx2(&mut d, &mut m, &mut w, &mut f);
            }
            assert_eq!(bits(&d), bits(&ref_d));
            assert_eq!(bits(&m), bits(&ref_m));
            assert_eq!(bits(&w), bits(&ref_w));
            assert_eq!(f, ref_f);
        }

        for threads in [1, 2, 3, 4, 8] {
            let (mut d, mut m, mut w, mut f) = base.clone();
            let pool = rayon::ThreadPoolBuilder::new()
                .num_threads(threads)
                .build()
                .unwrap();
            pool.install(|| model_divided(ncell, &mut d, &mut m, &mut w, &mut f).unwrap());
            assert_eq!(bits(&d), bits(&ref_d), "data mismatch at threads={threads}");
            assert_eq!(
                bits(&m),
                bits(&ref_m),
                "model mismatch at threads={threads}"
            );
            assert_eq!(
                bits(&w),
                bits(&ref_w),
                "weights mismatch at threads={threads}"
            );
            assert_eq!(f, ref_f, "flag mismatch at threads={threads}");
        }
    }
}
