// SPDX-License-Identifier: MIT
//! `snel._core.lightcurve_dft`: the forced-photometry DFT of
//! `snelkat_core::lightcurve` (task TS-P1, `research/ts-p1.md`), for
//! `snel.lightcurve`.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! `uvw` is float64 `(nrow, 3)`, `freq` float64 `(nchan,)`, `vis` complex64
//! `(nrow, nchan)`, `weight` float32 `(nrow, nchan)` and `lm` float64
//! `(nsrc, 2)`, all C-contiguous. A bad argument raises ValueError.

use crate::{Ro, Rw, c_slice, c_slice_mut, detach};
use numpy::Complex32;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use snelkat_core::gemclean::stokes::{Pol, form_linear};
use snelkat_core::lightcurve::{dft_sums, dft_sums_grouped, dft_sums_with_groups};

/// The DFT sums of one interval: (numerator per position, weight sum,
/// samples with a nonzero weight).
#[pyfunction]
pub fn lightcurve_dft(
    py: Python<'_>,
    uvw: Ro<'_, f64>,
    freq: Ro<'_, f64>,
    vis: Ro<'_, Complex32>,
    weight: Ro<'_, f32>,
    lm: Ro<'_, f64>,
) -> PyResult<(Vec<f64>, f64, u64)> {
    let uvw = c_slice(&uvw, "uvw")?;
    let freq = c_slice(&freq, "freq")?;
    let vis = c_slice(&vis, "vis")?;
    let weight = c_slice(&weight, "weight")?;
    let lm = c_slice(&lm, "lm")?;
    // SAFETY: Complex32 is two f32 in re, im order (repr(C)).
    let flat: &[f32] =
        unsafe { std::slice::from_raw_parts(vis.as_ptr() as *const f32, 2 * vis.len()) };
    let sums =
        detach(py, || dft_sums(uvw, freq, flat, weight, lm)).map_err(PyValueError::new_err)?;
    Ok((sums.numerator, sums.weight_sum, sums.samples))
}

/// The DFT sums of one interval per channel group (task TS-P2,
/// `research/ts-p2.md`): (numerator per position and group, row-major by
/// position, weight sum per group, samples per group). `groups` must divide
/// the number of channels.
#[pyfunction]
pub fn lightcurve_dft_grouped(
    py: Python<'_>,
    uvw: Ro<'_, f64>,
    freq: Ro<'_, f64>,
    vis: Ro<'_, Complex32>,
    weight: Ro<'_, f32>,
    lm: Ro<'_, f64>,
    groups: usize,
) -> PyResult<(Vec<f64>, Vec<f64>, Vec<u64>)> {
    let uvw = c_slice(&uvw, "uvw")?;
    let freq = c_slice(&freq, "freq")?;
    let vis = c_slice(&vis, "vis")?;
    let weight = c_slice(&weight, "weight")?;
    let lm = c_slice(&lm, "lm")?;
    // SAFETY: Complex32 is two f32 in re, im order (repr(C)).
    let flat: &[f32] =
        unsafe { std::slice::from_raw_parts(vis.as_ptr() as *const f32, 2 * vis.len()) };
    let sums = detach(py, || dft_sums_grouped(uvw, freq, flat, weight, lm, groups))
        .map_err(PyValueError::new_err)?;
    Ok((sums.numerator, sums.weight_sum, sums.samples))
}

/// `lightcurve_dft` and `lightcurve_dft_grouped` of one interval in one pass
/// (issue #482): ((numerator per position, weight sum, samples), (numerator
/// per position and group, weight sum per group, samples per group)), each
/// bit-identical to its own function.
#[pyfunction]
#[allow(clippy::type_complexity)]
pub fn lightcurve_dft_with_groups(
    py: Python<'_>,
    uvw: Ro<'_, f64>,
    freq: Ro<'_, f64>,
    vis: Ro<'_, Complex32>,
    weight: Ro<'_, f32>,
    lm: Ro<'_, f64>,
    groups: usize,
) -> PyResult<((Vec<f64>, f64, u64), (Vec<f64>, Vec<f64>, Vec<u64>))> {
    let uvw = c_slice(&uvw, "uvw")?;
    let freq = c_slice(&freq, "freq")?;
    let vis = c_slice(&vis, "vis")?;
    let weight = c_slice(&weight, "weight")?;
    let lm = c_slice(&lm, "lm")?;
    // SAFETY: Complex32 is two f32 in re, im order (repr(C)).
    let flat: &[f32] =
        unsafe { std::slice::from_raw_parts(vis.as_ptr() as *const f32, 2 * vis.len()) };
    let (full, grouped) = detach(py, || {
        dft_sums_with_groups(uvw, freq, flat, weight, lm, groups)
    })
    .map_err(PyValueError::new_err)?;
    Ok((
        (full.numerator, full.weight_sum, full.samples),
        (grouped.numerator, grouped.weight_sum, grouped.samples),
    ))
}

/// Stokes `pol` ("Q", "U" or "V") cells of linear-feed data for the light
/// curves (`research/ts-v-62.md`), by `gemclean::stokes::form_linear`
/// (WSClean 3.7's `-pol V`: V = −i (XY − YX) / 2, weight
/// min(4 w_XY, 4 w_YX), zero when a hand is flagged or not finite). `data`
/// is complex64 `(..., 4)` in XX, XY, YX, YY order, `weights` float32 and
/// `flags` uint8 of the same shape; `vis` (complex64) and `weight`
/// (float32) receive `data.size / 4` cells.
#[pyfunction]
pub fn lightcurve_stokes(
    py: Python<'_>,
    pol: &str,
    data: Ro<'_, Complex32>,
    weights: Ro<'_, f32>,
    flags: Ro<'_, u8>,
    mut vis: Rw<'_, Complex32>,
    mut weight: Rw<'_, f32>,
) -> PyResult<()> {
    let pol = match pol {
        "Q" => Pol::Q,
        "U" => Pol::U,
        "V" => Pol::V,
        _ => {
            return Err(PyValueError::new_err(format!(
                "pol must be Q, U or V, not {pol:?}"
            )));
        }
    };
    let data = c_slice(&data, "data")?;
    let weights = c_slice(&weights, "weights")?;
    let flags = c_slice(&flags, "flags")?;
    let ncell = data.len() / 4;
    if data.len() % 4 != 0 {
        return Err(PyValueError::new_err(
            "data must hold four correlations per cell",
        ));
    }
    // SAFETY: Complex32 is two f32 in re, im order (repr(C)).
    let flat: &[f32] =
        unsafe { std::slice::from_raw_parts(data.as_ptr() as *const f32, 2 * data.len()) };
    let (v, w) = detach(py, || form_linear(pol, flat, weights, flags, ncell))
        .map_err(PyValueError::new_err)?;
    let vis = c_slice_mut(&mut vis, "vis")?;
    let weight = c_slice_mut(&mut weight, "weight")?;
    if vis.len() != ncell || weight.len() != ncell {
        return Err(PyValueError::new_err(
            "vis and weight must hold one value per cell",
        ));
    }
    for (k, out) in vis.iter_mut().enumerate() {
        *out = Complex32::new(v[2 * k], v[2 * k + 1]);
    }
    weight.copy_from_slice(&w);
    Ok(())
}
