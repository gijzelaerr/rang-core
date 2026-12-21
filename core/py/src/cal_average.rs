// SPDX-License-Identifier: MIT
//! `snel._core.cal_average_accumulate`: one block's weighted sums of the
//! time pre-averaging (`snelkat_core::cal::average`, research/run-speed.md H2),
//! for `snel.cal_chunks._load_averaged`; `cal_average_accumulate_gauge`
//! the sums of Df's gauge model (issue #80).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! Complex arrays are complex64 (inputs) or complex128 (sums) viewed as
//! float pairs; every array must be C-contiguous with the length
//! `snelkat_core::cal::average::Block` and `Sums` state (a ValueError says
//! which is not).

use crate::{Ro, Rw, c_slice, c_slice_mut, detach};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use snelkat_core::cal::average::{Block, Sums, accumulate, accumulate_gauge};

/// Add the block's sums to `sw`, `swm`, (with `data`) `swd`, and (with
/// `seen`) the unflagged sample mask `seen`.
#[pyfunction]
#[pyo3(signature = (nrow, ncell, ntarget, data, model, weights, flag, skip, target, sw, swd, swm, seen=None))]
#[allow(clippy::too_many_arguments)]
pub fn cal_average_accumulate(
    py: Python<'_>,
    nrow: usize,
    ncell: usize,
    ntarget: usize,
    data: Option<Ro<'_, f32>>,
    model: Ro<'_, f32>,
    weights: Ro<'_, f32>,
    flag: Ro<'_, u8>,
    skip: Ro<'_, u8>,
    target: Ro<'_, i64>,
    mut sw: Rw<'_, f64>,
    swd: Option<Rw<'_, f64>>,
    mut swm: Rw<'_, f64>,
    seen: Option<Rw<'_, u8>>,
) -> PyResult<()> {
    let data = match &data {
        Some(d) => Some(c_slice(d, "data")?),
        None => None,
    };
    let b = Block {
        nrow,
        ncell,
        data,
        model: c_slice(&model, "model")?,
        weights: c_slice(&weights, "weights")?,
        flag: c_slice(&flag, "flag")?,
        skip: c_slice(&skip, "skip")?,
        target: c_slice(&target, "target")?,
    };
    let mut swd = swd;
    let swd = match swd.as_mut() {
        Some(d) => Some(c_slice_mut(d, "swd")?),
        None => None,
    };
    let mut seen = seen;
    let seen = match seen.as_mut() {
        Some(sn) => Some(c_slice_mut(sn, "seen")?),
        None => None,
    };
    let mut s = Sums {
        ntarget,
        sw: c_slice_mut(&mut sw, "sw")?,
        swd,
        swm: c_slice_mut(&mut swm, "swm")?,
        seen,
    };
    detach(py, || accumulate(&b, &mut s)).map_err(PyValueError::new_err)
}

/// Add the block's sums of Df's gauge model to `sg` and `swg` (issue #80,
/// `snel.cal_chunks.accumulate_gauge`): cells are (channel, 4
/// correlations), `snelkat_core::cal::average::accumulate_gauge`.
#[pyfunction]
#[pyo3(signature = (nrow, ncell, ntarget, model, weights, flag, skip, target, sg, swg))]
#[allow(clippy::too_many_arguments)]
pub fn cal_average_accumulate_gauge(
    py: Python<'_>,
    nrow: usize,
    ncell: usize,
    ntarget: usize,
    model: Ro<'_, f32>,
    weights: Ro<'_, f32>,
    flag: Ro<'_, u8>,
    skip: Ro<'_, u8>,
    target: Ro<'_, i64>,
    mut sg: Rw<'_, f64>,
    mut swg: Rw<'_, f64>,
) -> PyResult<()> {
    let b = Block {
        nrow,
        ncell,
        data: None,
        model: c_slice(&model, "model")?,
        weights: c_slice(&weights, "weights")?,
        flag: c_slice(&flag, "flag")?,
        skip: c_slice(&skip, "skip")?,
        target: c_slice(&target, "target")?,
    };
    let mut s = Sums {
        ntarget,
        sw: c_slice_mut(&mut sg, "sg")?,
        swd: None,
        swm: c_slice_mut(&mut swg, "swg")?,
        seen: None,
    };
    detach(py, || accumulate_gauge(&b, &mut s)).map_err(PyValueError::new_err)
}
