// SPDX-License-Identifier: MIT
//! `snel._core.gemclean_main`: GeMClean's command line inside the extension,
//! for the wheel's console script `gemclean` (task G8, `research/g8-wheel.md`);
//! `gemclean_main_source` and `gemclean_inputs`: the same with GeMClean's
//! input read from a Python object, an MSv4 store's rows
//! (`snel.msv4.ImageSource`, `research/msv4-image.md`).
//!
//! Copyright (C) 2026 Gijs Molenaar. Licensed under the MIT License;
//! see `LICENSES/MIT.txt`.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyDict};
use snelkat_core::gemclean::input::{self, RowSource, Selection, SourceBand};
use snelkat_core::ms::{ColumnData, DataType};
use std::io::Write;
use std::path::Path;
use std::sync::Arc;

/// Run gemclean with `args` (without the program name), the GIL released;
/// returns the binary's exit code: 0, 2 on an error (the message on stderr),
/// 101 on a panic (the default hook has printed it). Rust's stdout and
/// stderr are flushed before returning.
#[pyfunction]
pub fn gemclean_main(py: Python<'_>, args: Vec<String>) -> i32 {
    py.detach(|| {
        let code =
            std::panic::catch_unwind(|| snelkat_core::gemclean::cli::main(&args)).unwrap_or(101);
        let _ = std::io::stdout().flush();
        let _ = std::io::stderr().flush();
        code
    })
}

/// A Python object as GeMClean's input (`input::RowSource`): methods
/// `nrows()`, `has_column(name)`, `read(name, start, count)` returning
/// (dtype code, bytes) with codes `i4`, `f8`, `f4`, `c8`, `b1`,
/// `band(ddid)` returning (frequencies, widths, correlation codes),
/// `nfields()` and `phase_dir(field)`. Each call takes the GIL.
struct PySource(Py<PyAny>);

fn py_err(e: PyErr) -> String {
    Python::attach(|py| {
        let name = e
            .get_type(py)
            .name()
            .map(|n| n.to_string())
            .unwrap_or_else(|_| "error".into());
        format!("{name}: {}", e.value(py))
    })
}

impl RowSource for PySource {
    fn nrows(&self) -> Result<u64, String> {
        Python::attach(|py| self.0.bind(py).call_method0("nrows")?.extract::<u64>()).map_err(py_err)
    }

    fn has_column(&self, name: &str) -> bool {
        Python::attach(|py| {
            self.0
                .bind(py)
                .call_method1("has_column", (name,))
                .and_then(|v| v.extract::<bool>())
                .unwrap_or(false)
        })
    }

    fn read(&self, name: &str, start: u64, count: u64) -> Result<ColumnData, String> {
        let (code, bytes) = Python::attach(|py| -> PyResult<(String, Vec<u8>)> {
            let out = self.0.bind(py).call_method1("read", (name, start, count))?;
            let (code, data): (String, Bound<'_, PyBytes>) = out.extract()?;
            Ok((code, data.as_bytes().to_vec()))
        })
        .map_err(py_err)?;
        let dtype = match code.as_str() {
            "i4" => DataType::Int,
            "f8" => DataType::Double,
            "f4" => DataType::Float,
            "c8" => DataType::Complex,
            "b1" => DataType::Bool,
            other => return Err(format!("{name}: the source gave dtype {other:?}")),
        };
        Ok(ColumnData {
            dtype: Some(dtype),
            shape: Vec::new(),
            nrows: count,
            bytes,
            strings: Vec::new(),
        })
    }

    fn band(&self, ddid: i32) -> Result<SourceBand, String> {
        Python::attach(|py| self.0.bind(py).call_method1("band", (ddid,))?.extract())
            .map_err(py_err)
    }

    fn nfields(&self) -> Result<u64, String> {
        Python::attach(|py| self.0.bind(py).call_method0("nfields")?.extract::<u64>())
            .map_err(py_err)
    }

    fn phase_dir(&self, field: i32) -> Result<(f64, f64), String> {
        Python::attach(|py| {
            self.0
                .bind(py)
                .call_method1("phase_dir", (field,))?
                .extract()
        })
        .map_err(py_err)
    }
}

/// [`gemclean_main`] with GeMClean's input, the last argument's path, read
/// from `source` (a `snel.msv4.ImageSource`; research/msv4-image.md) for the
/// length of the run.
#[pyfunction]
pub fn gemclean_main_source(py: Python<'_>, args: Vec<String>, source: Py<PyAny>) -> PyResult<i32> {
    let path = args
        .last()
        .ok_or_else(|| PyValueError::new_err("gemclean: no input path"))?
        .clone();
    let source: Arc<dyn RowSource> = Arc::new(PySource(source));
    let _guard = input::register_source(Path::new(&path), source);
    Ok(gemclean_main(py, args))
}

/// The Stokes rows GeMClean reads (`input::read_ms`) and the channel widths
/// (`input::channel_widths`) of `path`, or of `source` registered under it,
/// for one column, field and polarisation (research/msv4-image.md I0): a
/// dict of `uvw`, `freq`, `widths` (float64 bytes), `vis` (complex64 bytes),
/// `weight` (float32 bytes), `flag_row` (bool bytes), `phase_dir`,
/// `rows_total`, `correlations`, `weight_spectrum` and `nonfinite` (rows with
/// non-finite UVW, unflagged non-finite DATA cells and weights; issue #381).
#[pyfunction]
#[pyo3(signature = (path, column, field, pol="I", unit_weights=false, scans=Vec::new(), source=None))]
#[allow(clippy::too_many_arguments)]
pub fn gemclean_inputs<'py>(
    py: Python<'py>,
    path: String,
    column: String,
    field: i32,
    pol: &str,
    unit_weights: bool,
    scans: Vec<i32>,
    source: Option<Py<PyAny>>,
) -> PyResult<Bound<'py, PyDict>> {
    let polarization = *snelkat_core::gemclean::stokes::parse_list(pol)
        .map_err(PyValueError::new_err)?
        .first()
        .ok_or_else(|| PyValueError::new_err("no polarisation"))?;
    let sel = Selection {
        data_column: column,
        field,
        polarization,
        scans,
        unit_weights,
        ..Selection::default()
    };
    let p = Path::new(&path);
    let _guard = source.map(|s| input::register_source(p, Arc::new(PySource(s))));
    let (data, widths) = py
        .detach(|| -> Result<_, String> {
            Ok((input::read_ms(p, &sel)?, input::channel_widths(p, &sel)?))
        })
        .map_err(PyValueError::new_err)?;
    let f64s = |v: &[f64]| v.iter().flat_map(|x| x.to_ne_bytes()).collect::<Vec<u8>>();
    let d = PyDict::new(py);
    d.set_item("uvw", PyBytes::new(py, &f64s(&data.uvw)))?;
    d.set_item("freq", PyBytes::new(py, &f64s(&data.freq)))?;
    d.set_item("widths", PyBytes::new(py, &f64s(&widths)))?;
    let vis: Vec<u8> = data
        .vis
        .iter()
        .flat_map(|c| c.re.to_ne_bytes().into_iter().chain(c.im.to_ne_bytes()))
        .collect();
    d.set_item("vis", PyBytes::new(py, &vis))?;
    let n = data.nonfinite;
    d.set_item("nonfinite", (n.uvw_rows, n.data_cells, n.weight_cells))?;
    let w: Vec<u8> = data.weight.iter().flat_map(|x| x.to_ne_bytes()).collect();
    d.set_item("weight", PyBytes::new(py, &w))?;
    let fr: Vec<u8> = data.flag_row.iter().map(|&f| f as u8).collect();
    d.set_item("flag_row", PyBytes::new(py, &fr))?;
    d.set_item("phase_dir", (data.phase_dir.0, data.phase_dir.1))?;
    d.set_item("rows_total", data.rows_total)?;
    d.set_item("correlations", data.correlations.clone())?;
    d.set_item("weight_spectrum", data.weight_spectrum)?;
    Ok(d)
}
