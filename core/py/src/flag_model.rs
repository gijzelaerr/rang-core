// SPDX-License-Identifier: MIT
//! `snel._core.subtract_smooth_model`: `snelkat_core::flag_model` for
//! `snel.core_flag.subtract_calibrator_model` (research/cal-avg-flag.md).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! `data` is a C-contiguous complex64 `(row, chan, corr)` array viewed as
//! float32 and changed in place; `flags` uint8 of the same cells;
//! `baseline_index` uint32 per row. A bad argument raises ValueError.

use crate::{Ro, Rw, c_slice, c_slice_mut, detach};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use snelkat_core::flag_model::subtract_smooth_model as kernel;

/// Subtract the per-baseline smooth model in place; returns the cells changed.
#[pyfunction]
#[pyo3(signature = (data, flags, nrow, nchan, ncorr, baseline_index, nbl, width))]
#[allow(clippy::too_many_arguments)]
pub fn subtract_smooth_model(
    py: Python<'_>,
    mut data: Rw<'_, f32>,
    flags: Ro<'_, u8>,
    nrow: usize,
    nchan: usize,
    ncorr: usize,
    baseline_index: Ro<'_, u32>,
    nbl: usize,
    width: usize,
) -> PyResult<usize> {
    let flags = c_slice(&flags, "flags")?;
    let baseline_index = c_slice(&baseline_index, "baseline_index")?;
    let data = c_slice_mut(&mut data, "data")?;
    detach(py, || {
        kernel(data, flags, nrow, nchan, ncorr, baseline_index, nbl, width)
    })
    .map_err(PyValueError::new_err)
}
