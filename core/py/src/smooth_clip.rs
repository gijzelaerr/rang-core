// SPDX-License-Identifier: MIT
//! `snel._core.smooth_clip` and `snel._core.smooth_clip_link`: the 3-D
//! source masks of `snelkat_core::smooth_clip` (issue #212), for
//! `snel.line_mask`.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! `cube` is a C-contiguous float32 `(z, y, x)` array, `mask` a uint8 one of
//! the same size, OR-ed in place. A bad argument raises ValueError.

use crate::{Ro, Rw, c_slice, c_slice_mut, detach};
use numpy::{IntoPyArray, PyArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use snelkat_core::smooth_clip::{FluxRange, Settings, Statistic, link, smooth_clip as run};

/// Smooth+clip `cube` into `mask` and return one dict per kernel
/// (fwhm_xy, width_z, rms, added).
#[pyfunction]
#[pyo3(signature = (
    cube, mask, nz, ny, nx, kernels_xy, kernels_z, threshold, replacement,
    statistic, flux_range, sample, boxcar_f64 = false
))]
#[allow(clippy::too_many_arguments)]
pub fn smooth_clip<'py>(
    py: Python<'py>,
    cube: Ro<'py, f32>,
    mut mask: Rw<'py, u8>,
    nz: usize,
    ny: usize,
    nx: usize,
    kernels_xy: Vec<f64>,
    kernels_z: Vec<usize>,
    threshold: f64,
    replacement: f64,
    statistic: &str,
    flux_range: &str,
    sample: usize,
    boxcar_f64: bool,
) -> PyResult<Vec<Bound<'py, PyDict>>> {
    let statistic = match statistic {
        "std" => Statistic::Std,
        "mad" => Statistic::Mad,
        other => {
            return Err(PyValueError::new_err(format!(
                "statistic {other:?}: std or mad"
            )));
        }
    };
    let flux_range = match flux_range {
        "negative" => FluxRange::Negative,
        "positive" => FluxRange::Positive,
        "full" => FluxRange::Full,
        other => {
            return Err(PyValueError::new_err(format!(
                "flux_range {other:?}: negative, positive or full"
            )));
        }
    };
    let settings = Settings {
        kernels_xy,
        kernels_z,
        threshold,
        replacement,
        statistic,
        flux_range,
        sample,
        boxcar_f64,
    };
    let cube = c_slice(&cube, "cube")?;
    let mask = c_slice_mut(&mut mask, "mask")?;
    let records =
        detach(py, || run(cube, nz, ny, nx, &settings, mask)).map_err(PyValueError::new_err)?;
    records
        .into_iter()
        .map(|r| {
            let d = PyDict::new(py);
            d.set_item("fwhm_xy", r.fwhm_xy)?;
            d.set_item("width_z", r.width_z)?;
            d.set_item("rms", r.rms)?;
            d.set_item("added", r.added)?;
            Ok(d)
        })
        .collect()
}

/// Link the mask into sources: (labels as a flat uint32 array, count).
#[pyfunction]
#[pyo3(signature = (cube, mask, nz, ny, nx, radius, min_xy, min_z, keep_negative))]
#[allow(clippy::too_many_arguments)]
pub fn smooth_clip_link<'py>(
    py: Python<'py>,
    cube: Ro<'py, f32>,
    mask: Ro<'py, u8>,
    nz: usize,
    ny: usize,
    nx: usize,
    radius: (usize, usize, usize),
    min_xy: usize,
    min_z: usize,
    keep_negative: bool,
) -> PyResult<(Bound<'py, PyArray1<u32>>, u32)> {
    let cube = c_slice(&cube, "cube")?;
    let mask = c_slice(&mask, "mask")?;
    let (labels, n) = detach(py, || {
        link(cube, mask, nz, ny, nx, radius, min_xy, min_z, keep_negative)
    })
    .map_err(PyValueError::new_err)?;
    Ok((labels.into_pyarray(py), n))
}
