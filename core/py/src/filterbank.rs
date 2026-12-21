// SPDX-License-Identifier: MIT
//! `snel._core.filterbank_header` and `filterbank_read`: the SIGPROC
//! filterbank reader of `snelkat_core::filterbank` (product B0,
//! `research/bf-timeseries-scope.md`), for `snel.filterbank`.
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.
//!
//! A file that is not a readable filterbank raises ValueError.

use crate::detach;
use numpy::{IntoPyArray, PyArray1};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyList;
use snelkat_core::filterbank::{self, Header, Value};
use std::path::PathBuf;

fn entries<'py>(py: Python<'py>, h: &Header) -> PyResult<Bound<'py, PyList>> {
    let list = PyList::empty(py);
    for (k, v) in &h.entries {
        let value = match v {
            Value::Int(i) => i.into_pyobject(py)?.into_any(),
            Value::Float(f) => f.into_pyobject(py)?.into_any(),
            Value::Str(s) => s.into_pyobject(py)?.into_any(),
        };
        list.append((k, value))?;
    }
    Ok(list)
}

/// The header of `path`: (entries as (keyword, value) in file order, header
/// bytes, whole samples in the file, bytes of a trailing partial sample).
#[pyfunction]
pub fn filterbank_header<'py>(
    py: Python<'py>,
    path: PathBuf,
) -> PyResult<(Bound<'py, PyList>, u64, u64, u64)> {
    let (h, nsamples, trailing) =
        detach(py, || filterbank::read_header(&path)).map_err(PyValueError::new_err)?;
    Ok((entries(py, &h)?, h.header_bytes, nsamples, trailing))
}

/// `count` samples (all when None) from sample `start` of `path`: (samples
/// read, float32 values of `samples * nifs * nchans`, row-major).
#[pyfunction]
#[pyo3(signature = (path, start=0, count=None))]
pub fn filterbank_read<'py>(
    py: Python<'py>,
    path: PathBuf,
    start: u64,
    count: Option<u64>,
) -> PyResult<(u64, Bound<'py, PyArray1<f32>>)> {
    let (_, n, values) =
        detach(py, || filterbank::read(&path, start, count)).map_err(PyValueError::new_err)?;
    Ok((n, values.into_pyarray(py)))
}
